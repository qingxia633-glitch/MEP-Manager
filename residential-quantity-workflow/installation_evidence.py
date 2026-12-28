"""Check consistency of bound diagram-piece observations, never grant installation.

A blank axis supplies no value. Do not infer a method from an elevation, a tag
or a room. Only the existing card format carries an implicit metre unit.
"""
from decimal import Decimal
import re

from legend_material import drawing_text


# A wall socket can be recessed or surface mounted. A pendant and a flush
# ceiling fixture share a support plane, but not a fixing method.
_SUSPENDED = r"吊装|吊灯|吊杆|吊链|吊线|线吊|链吊|杆吊|悬吊|悬挂|吊挂|吊管|吊式"
_EMBEDDED = r"嵌入|嵌装|嵌墙|嵌顶|嵌地|入墙|埋入"
_PLANE = (r"吸顶|贴顶|顶装|顶棚|嵌顶|顶板安装|装于顶板|天花|顶面安装|" + _SUSPENDED,
          r"壁装|壁挂(?!炉|采暖|空调)|壁灯|挂壁|墙(?!纸)|靠壁|附壁|侧壁|装于壁|装在壁",
          r"落地|贴地|地装|(?<!距)(?<!离)地面安装|地板安装|地埋|装于地面|嵌地")
_FIXING = (r"吸顶|贴顶", _SUSPENDED, _EMBEDDED)
_FINISH = (r"明式?安?装|明设|明安|外挂|表面安装|外露安装",
           r"暗式?安?装|暗设|暗安|" + _EMBEDDED)
_EDGE = (r"底边|底部|下缘|下沿|下边|下口", r"中心|中线|中点", r"顶边|顶部|上缘|上沿|上边|上口")
_DATUM = (r"距地|离地|距楼面|建筑完成面|地面完成面", r"板底|梁底|距顶|顶棚下", r"结构面|结构板面|结构楼面")
_AXES = (_PLANE, _FIXING, _FINISH, _EDGE, _DATUM)
_UNITS = "毫米|厘米|米|MM|CM|M"
_NUMBER = r"(?:\d+(?:\.\d+)?|\.\d+)"
_VALUE = re.compile(rf"(?<![\d.])([+-]?{_NUMBER})({_UNITS})(?![A-Z])")
_SCALE = {"毫米": -3, "MM": -3, "厘米": -2, "CM": -2, "米": 0, "M": 0}
_CARD = re.compile(rf"(?:图例)?(底边|中心|顶边)({_NUMBER})")
_SIZE = re.compile(rf"(?:外形尺寸|尺寸|面板|宽度?|直径|长度?|Φ)[:=]?{_NUMBER}(?:{_UNITS})?"
                   rf"(?:X{_NUMBER}(?:{_UNITS})?)*")
_HOLD = re.compile(r"取消|另定|另详|另行|详见|待|作废|现场|协商|深化|见图|改装|改用|改作|改接|改设|变更|移位|另议|另选|届时|后定|再定|由.+(?:定|确|选|商|审)")
_LEVEL = re.compile(r"[零〇一二三四五六七八九十百\d]+(?:层|F)|首层|标准层|地下|屋面|避难层|设备层")
_FLOOR_TAGS = ("楼层","楼层编号","层号","FLOOR","LEVEL","安装楼层","适用楼层")
_POSITION = re.compile("厨房|卫生间|卧室|客厅|走道|楼梯间|阳台|车库|弱电间|机房")
_LIMIT = re.compile(r"仅|适用|各层|限于|限定")
_LEVEL_PART = r"[零〇一二三四五六七八九十百\d]"
# Only a preceding numeric storey can make a hyphen a range separator.
_BASEMENT = re.compile(rf"(?:负|地下|地库|B|−|(?<!{_LEVEL_PART})(?<!{_LEVEL_PART}[层F])-)"
                       rf"{_LEVEL_PART}+(?:层|F|$|(?=[、,至到~—-]{_LEVEL_PART}+(?:层|F)))")
_REFERENCE = re.compile(r"距|离地|标高|安装高|高度|[底顶]边|中心|H[=:]|[上下][缘沿口]")
_CUE = re.compile(r"装|吊|嵌|明暗|基准|楼层|房间|参照|高度|位置|安装面|安装方式|做法|MOUNT|HEIGHT|ELEVATION")


# A restriction may consist solely of a remark, without any mounting verb.
_TRADE = re.compile(r"弱电(?!箱)|消防|火灾报警|给排水|暖通|通信系统")
_CHANGE = re.compile(r"预留|备用|取消|利旧|仅供|不计|不设|停用|拆除|免(?:予)?(?:装|设|安装|施工|实施)|除[^,。]{1,18}外|组合|共面板|插座.{0,10}开关|开关.{0,10}插座|灯具?带插座")
_SPECIAL = re.compile(r"(?:空调|油烟机|热水器|冰箱|洗衣机|消防|应急照明)专用")
_FEED = re.compile(r"(?<![A-Z0-9])(?:WL|WP|WAL|WE|WKL|AL)\d+(?![A-Z0-9])")
_SUBJECT = re.compile(r"插座|插孔|开关|接线盒|配电箱|灯|多媒体箱|暗盒")
_PURPOSE = ("用途", "设备用途", "供电用途")
_FLAGS = ("是否取消", "是否利旧", "是否预留")
_HOLES = re.compile(r"([一二三四五六七八九\d]+)孔")
_FEED_KEYS = ("回路", "回路编号", "供电回路", "电源回路", "CIRCUIT")


_EXECUTION = ("是否安装", "是否计入", "是否施工", "本次安装")
_NAMES = ("设备类型", "设备名称", "设备类别", "设备实体")
_SYSTEM = ("专业", "系统", "所属系统")
_METHOD = ("安装方式", "安装方法", "安装做法", "安装", "明暗", "装法")
_SURFACE = ("安装面", "安装位置", "安装部位")
_FIELDS = (*_PURPOSE, *_FLAGS, *_FEED_KEYS, *_FLOOR_TAGS, *_EXECUTION, *_NAMES, *_SYSTEM,
           *_METHOD, *_SURFACE, "孔数")
_INLINE = re.compile("(" + "|".join(sorted(_FIELDS, key=len, reverse=True)) + r")[:=]([^,;。]*)")


def foreign_system(text):
    return bool(_TRADE.search(normalized(text)))


def normalized(text):
    return re.sub(r"\s+", "", drawing_text(text))


def relevant(text):
    s = normalized(text)
    from project_legend import restriction
    return bool(restriction(s) or _LIMIT.search(s) or _BASEMENT.search(s) or _INLINE.search(s) or _HOLES.search(s)
                or _CHANGE.search(s) or _TRADE.search(s)
                or _SPECIAL.search(s) or _SUBJECT.search(s) or _FEED.search(s) or s in _FEED_KEYS or "回路" in s
                or _HOLD.search(s) or _LEVEL.search(s) or s in _FLOOR_TAGS or _CUE.search(s) or _VALUE.search(s) or _REFERENCE.search(s) or _POSITION.search(s)
                or any(re.search(pattern, s) for axis in _AXES for pattern in axis))


def attribute_text(key, value):
    """An ATTRIB value can be just a plane name, reference or unitless digits."""
    k, v = normalized(key), normalized(value)
    match = re.fullmatch(rf"(.+?)\(({_UNITS})\)", k)
    # The tag 设备用途 contains 备用 across a word boundary. Only its value
    # describes the service or a reservation. The typed check is independent.
    if k in _FLAGS + _EXECUTION:
        return "" if _compatible_attribute(k, v, "") else "待核"
    if k in _PURPOSE:
        return v
    if k in _FEED_KEYS:
        return "回路" + v
    if k in _FLOOR_TAGS:
        if re.fullmatch(r"[零〇一二三四五六七八九十百0-9]+",v):
            v += "层"
        return "适用" + v if _LEVEL.search(v) else "待核"
    if match and _REFERENCE.search(k) and re.fullmatch("[+-]?"+_NUMBER, v):
        return match[1] + v + match[2]
    if k in _METHOD and v in ("明", "暗", "壁", "吊"):
        return v + "装"
    if k in _SURFACE and v in ("顶", "壁", "地", "顶板", "地面"):
        return v + ("装" if len(v)==1 else "安装")
    if relevant(k):
        return k + ":" + v
    return v


def instructions(raw):
    """Parse the supported inline fields using the same units and booleans as ATTRIB."""
    def replace(pair):
        k, v = pair.groups()
        if not v or _INLINE.search(v):
            return "待核"
        if k in _SYSTEM and not _compatible_attribute(k, v, ""):
            return "待核"
        return attribute_text(k, v)
    return _INLINE.sub(replace, normalized(raw))


def in_scope(text, floor, *, required=False):
    text = instructions(text)
    # An enumeration shares one qualifier. Independently stated limits must
    # each hold, even when they arrive in the same drawing cell.
    text = re.sub(r"(?<=\d),(?=\d)", "、", text)
    parts = re.split("[,;。]", text)
    if len(parts) > 1:
        return ((not required or bool(_LEVEL.search(text))) and
                all(_clause_applies(p, floor) for p in parts if relevant(p)))
    return _clause_applies(text, floor, required)


def _clause_applies(text, floor, required=False):
    from project_atlas import _floors
    from project_legend import restriction
    if (_BASEMENT.search(text) or restriction(text) or _HOLD.search(text) or '或' in text or _TRADE.search(text)
            or _CHANGE.search(text) or _SPECIAL.search(text)):
        return False
    if not required and not _LEVEL.search(text):
        return not _LIMIT.search(text)
    # The atlas extracts storey numbers for discovery, including digits in
    # predicates. An observed operand alone is not an applicable storey.
    if re.search(r"[<>≤≥≠!]|[高低大小]于|以[上下外]|之[上下外]|超过|不足|至少|至多", text):
        return False
    level = _floors(text)
    if level["special"] or level["standard"] or not floor or not floor.isdecimal():
        return False
    return int(floor) in level["levels"] or any(a <= int(floor) <= b for a,b in level["ranges"])


def consistent(texts, floor=None):
    seen = [set() for _ in _AXES]
    heights, rooms, feeds = set(), set(), set()
    for raw in texts:
        if raw is None or raw == "":
            continue
        if not isinstance(raw, str):
            return False
        s = _SIZE.sub("", instructions(raw))
        # A separately named stand supports the device. It is not its bottom edge.
        s = re.sub(r"(?:立柱|支架|底座)落地", "", s)
        rooms.update(_POSITION.findall(s))
        feeds.update(_FEED.findall(s))
        if "回路" in s and not _FEED.search(s):
            return False
        if relevant(s) and not in_scope(s, floor):
            return False
        for values, axis in zip(seen, _AXES):
            values.update(i for i, pattern in enumerate(axis) if re.search(pattern, s))
        # A second bare number, range or inequality is not an exact elevation.
        measure = re.sub(r"IP\d+|[零〇一二三四五六七八九十百\d]+(?:[-至到~—][零〇一二三四五六七八九十百\d]+)?(?:层|F)", "", s)
        measure = _FEED.sub("", measure)
        if _REFERENCE.search(measure) and (re.search(r"[<>~～≤≥至到/约]|[高低大小]于|高过|超过|以上|以下|至少|至多|最多|左右", measure)
                                          or re.search(r"\d", _VALUE.sub("", measure))):
            return False
        for value, unit in _VALUE.findall(s):
            heights.add(Decimal(value + "E" + str(_SCALE[unit])))
    # A positive clearance to the device bottom and a floor mounting at
    # that same datum require clarification. Never infer a pedestal or z=0.
    if 2 in seen[0] and 0 in seen[3] and 0 in seen[4] and any(h > 0 for h in heights):
        return False
    return (all(len(values) <= 1 for values in seen) and len(rooms) <= 1 and len(feeds) <= 1
            and len(heights) <= 1 and all(h >= 0 for h in heights))


def card_height(text):
    match = _CARD.fullmatch(normalized(text)) if text else None
    return match[1]+"距地"+match[2]+"M" if match else text


def outlet_note(raw, height):
    """An exact restatement may support a point only, never a feed or short link."""
    s = normalized(raw)
    if not height or not _CARD.fullmatch(normalized(height)):
        return False
    return bool(re.fullmatch(rf"(?:(?:墙面|墙内)?暗装,?)?底边距地{_NUMBER}(?:{_UNITS})(?:安装)?", s)
                and consistent((card_height(height), s)))


def sheet_applies(attrs, floor):
    # A general title adds no storey evidence. An explicit limit must cover
    # this storey independently of the configured standard floor selection.
    for key, raw in attrs.items():
        key = normalized(key)
        if not raw or key not in ("图名","图名第一行","图名第二行",*_FLOOR_TAGS):
            continue
        title = key.startswith("图名")
        text = normalized(raw) if title else attribute_text(key,raw)
        # A configured standard plan is already verified by capture.
        if title and "非标准" not in text:
            text = text.replace("标准楼层","").replace("标准层","")
        if not in_scope(text, floor, required=not title):
            return False
    return True


def _same_subject(raw, category, *, explicit=False):
    """Do not infer matching service from a common noun such as 'outlet'."""
    from project_legend import semantics
    value = normalized(raw)
    if not explicit:
        value = ",".join(c for c in re.split("[,;。]", value) if not c.endswith("另列"))
        for field, part in _INLINE.findall(value):
            if not _compatible_attribute(field, part, category):
                return False
        if any(not _compatible_attribute("孔数", count, category) for count in _HOLES.findall(value)):
            return False
    if not explicit and not _SUBJECT.search(value):
        return True
    subject, expected = semantics(value), semantics(category)
    if subject["entity"] is None:
        return not explicit and not subject["entities"]
    if subject["entity"] != expected["entity"] or subject["status"] != "single":
        return False
    for term in ("厨房", "床头", "防水", "防溅", "应急", "普通"):
        if term in value and term not in category:
            return False
    return set(subject["service"]) <= set(expected["service"]) | {"照明"}


def _compatible_attribute(key, value, category):
    k, v = normalized(key), normalized(value)
    if k in _EXECUTION:
        return v in ("是","1","安装","YES","Y","TRUE")
    if k in _FLAGS:
        return v in ("否","0","NO","N","FALSE")
    if k in _NAMES:
        return _same_subject(v, category, explicit=True)
    if k in _PURPOSE:
        return v in category or ("灯" in category and v in ("照明","普通照明"))
    if k == "孔数":
        digits = str.maketrans("一二三四五六七八九", "123456789")
        allowed = _HOLES.findall(category.translate(digits))
        return len(allowed)==1 and v.removesuffix("孔").translate(digits)==allowed[0]
    if k in _SYSTEM:
        return v in ("强电","电气","动力","照明","POWER")
    return True


def matches(card, row, sample, devices, pointers, floor):
    texts = [card.get(k) for k in ("category", "installation", "room")]
    texts.extend(card_height(item.get("height")) for item in (card, row, sample))
    texts.append(row.get("installation"))
    for item in (card, row):
        if item.get("circuit"):
            texts.append("回路:" + str(item["circuit"]))
    if sample.get("label"):
        texts.append(sample["label"][1])
    for field in ("installation", "notes", "rating"):
        texts.extend(cell[1] for cell in sample.get(field, []))
    attrs = list(sample.get("attrs", []))
    for sheet, device in devices:
        texts.extend((device.get("installation"), device.get("height")))
        attrs.extend(device.get("attributes", []))
        for _, _, child in device.get("nested", []):
            attrs.extend(child)
        for note in pointers.get(sheet, {}).get(device["h"], []):
            if not note["unique"]:
                return False
            texts.append(note["text"])
    # The nested A name is a template signature, not a second device label.
    category = card.get("category", "")
    if any(not _same_subject(t, category) for t in texts if t and t != category):
        return False
    for a in attrs:
        if a["v"] and not _compatible_attribute(a["k"], a["v"], category):
            return False
        if normalized(a["k"]) in _FLAGS:
            continue
        if a["v"] and a["k"] != "A" and not _same_subject(a["v"], category):
            return False
        if a["v"] and (relevant(a["v"]) or relevant(a["k"])):
            texts.append(attribute_text(a["k"], a["v"]))
    return consistent(texts, floor)


def reference_matches(inventory, card, note, floor, index):
    """Bind one validated cabinet profile to every supplied projection."""
    links = [(inventory["location"],card["id"])]
    links.extend((a["view"],a["h"]) for a in card["aliases"])
    index = index or {}
    if card["model"] != "DD" and "panel_link" in index:
        panel = index["panel_link"]
        if not set(zip(panel["views"],panel["panels"],strict=True)) <= set(links):
            return False
    observed = []
    views = {v["scope"]["sheet"]:v for v in inventory["views"]}
    for sheet,h in links:
        devices = [d for d in views[sheet]["devices"] if d["h"]==h]
        if len(devices)!=1 or devices[0].get("installation_z") is not None:
            return False
        if index:
            page = index["sheets"][sheet]
            attrs = page["attrs"]
            if card["model"]=="DD" and page.get("category")=="弱电":
                # The DD enclosure is a height witness only. Its own weak-current
                # drawing is expected, but any storey or status limit still applies.
                attrs = dict(attrs, 图名=attrs["图名"].replace("弱电平面图","平面图"))
            if attrs["专业"]!="电气" or not sheet_applies(attrs, floor):
                return False
        observed.append((sheet,devices[0]))
    sample = index.get("legend",{}).get(card["model"],{})
    # _ports already checked the special card references against their source.
    return matches(dict(card,height=None), {"installation":note}, sample, observed,
                   index.get("pointers",{}), floor)


def check_endpoint(index, floor, devices, card, circuit, *, system=None):
    """Apply the same evidence even when the user selected no extra pieces."""
    legend = index["legend"].get(card["model"], {})
    sheets = [s for s, _ in devices]
    if system:
        sheets.append(system)
        sheets.extend(index.get("panel_link", {}).get("views", []))
    if legend:
        sheets.append(legend["sheet"])
    for sheet in sheets:
        attrs = index["sheets"][sheet]["attrs"]
        if attrs.get("专业")!="电气" or foreign_system(attrs["图名"]) or not sheet_applies(attrs, floor):
            return False
    return matches(card, {"circuit": circuit}, legend, devices, index["pointers"], floor)
