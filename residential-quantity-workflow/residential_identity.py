"""Identity checks for reviewed projections. Never manufacture an alias or a placement."""
import re
import unicodedata

from route_intervals import key_of


# Reserved states can invalidate an opaque reference. They never establish a role.
_STATE = re.compile(
    r"(?:un(?:known|resolved|assigned|confirmed|verified|allocated|defined|certain|clear)|"
    r"none|null|nil|tbd|tbc|pending|placeholder|n/?a|not(?:set|assigned|verified|confirmed|known)|"
    r"(?:尚?未(?:知|决|定|明|核|查|确认|复核|分配|划分|明确|确定|定位|解析|提供|审核|绑定|指定|验证|落实|设置|填写|标注|归属|识别)|尚?待|不[可]?确|不明|不详|无数据|暂缺|无依据).*|无|n\.?a\.|"
    r"not(?:resolved|allocated|available|applicable|specified|determined|defined))"
)
_AREA = re.compile(r"户界|临界|边界|公[共区用]|平台|共用|共享|共有|非住宅|非居住|公摊|(?<![a-z])(?:boundary|joint|common|public|platform|shared|(?:non|not)[-_ ]?residential)(?![a-z])")


def description(s):
    if (type(s) is not str or not s or s.strip() != s
            or any(unicodedata.category(c)[0] == "C" or c in "\u2028\u2029" for c in s)):
        return False
    normalized = unicodedata.normalize("NFKC", s).casefold()
    return (any(c.isalnum() for c in normalized)
            and not _STATE.fullmatch(normalized.replace(" ", ""))
            and not any(_STATE.fullmatch(v) for v in re.split(r"[\s:_-]+", normalized)))


def text(s):
    return description(s) and unicodedata.normalize("NFKC", s) == s


def event_ref(s):
    return text(s) and all(text(part) for part in s.split(":"))


def private_name(s):
    return text(s) and not (_AREA.search(s.casefold()) or _AREA.search(s.casefold().replace(" ", "")))


def floor_id(s):
    """Printed ordinary above-ground row number. Special levels have no mapping here."""
    return type(s) is str and re.fullmatch("[1-9][0-9]*", s) is not None


def residence(scope, layout, dwelling, *, locator=False):
    """Require a reviewed unit at this placement, separately from the displayed area."""
    floor = scope.get("floor")
    if not (floor_id(floor) and private_name(layout) and private_name(dwelling)
            and scope.get("layout") == layout and scope.get("dwelling", dwelling) == dwelling
            and all(text(scope.get(k)) for k in ("project","building","sheet","revision"))):
        return False
    if "residence" in scope:
        rec = scope["residence"]
        origin = {k:v for k,v in scope.items() if k != "residence"}
        return (type(rec) is dict and set(rec) == {"role","status","source","unit","location"}
                and rec["role"] == "private_dwelling" and rec["status"] == "reviewed"
                and type(rec["source"]) is str and re.fullmatch("[0-9a-f]{64}", rec["source"])
                and int(rec["source"],16) and rec["source"] != scope["snapshot"]
                and floor_id(rec["unit"])
                and rec["location"] == key_of([origin, dwelling, rec["unit"]]))
    # Legacy issued views use a facing + unit designation or floor + plan code.
    facing = layout in ("west","east","north","south","northwest","northeast","southwest","southeast")
    if locator and re.fullmatch("[A-Z]", dwelling):
        return facing or floor_id(layout)
    if facing:
        return dwelling in (layout+"-unit", layout+"-up")
    return floor_id(layout) and dwelling == floor+"F-"+layout
