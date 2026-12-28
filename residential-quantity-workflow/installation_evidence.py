"""Check consistency of bound diagram-piece observations, never grant installation.

A blank axis supplies no value. Do not infer a method from an elevation, a tag
or a room. Only the existing card format carries an implicit metre unit.
"""
from decimal import Decimal
import re

from legend_material import _CIRCUIT as _FEED, drawing_text


# A wall socket can be recessed or surface mounted. A pendant and a flush
# ceiling fixture share a support plane, but not a fixing method.
_SUSPENDED = r"吊装|吊灯|吊杆|吊链|吊线|线吊|链吊|杆吊|悬吊|悬挂|吊挂|吊管|吊式"
_EMBEDDED = r"嵌入|嵌装|嵌墙|嵌顶|嵌地|入墙|埋入"
_PLANE = (r"吸顶|贴顶|顶装|顶棚|嵌顶|顶板安装|装于顶板|天花|顶面安装|" + _SUSPENDED,
          r"壁装|壁式安装|壁挂(?!炉|采暖|空调)|壁灯|挂壁|墙(?!纸)|靠壁|附壁|侧壁|装于壁|装在壁",
          r"落地|贴地|地装|(?<!距)(?<!离)地面安装|地板安装|地埋|装于地面|嵌地")
_FIXING = (r"吸顶|贴顶", _SUSPENDED, _EMBEDDED)
_FINISH = (r"明式?安?装|明敷安装|明设|明安|外挂|表面安装|外露安装",
           r"暗式?安?装|暗设|暗安|" + _EMBEDDED)
_EDGE = (r"箱底|底边|底部|下缘|下沿|下边|下口|下端", r"中心|中线|中点", r"箱顶|顶边|顶部|上缘|上沿|上边|上口|上端")
_DATUM = (r"距地|离地|距楼面|建筑完成面|地面完成面", r"板底|梁底|距顶|顶棚下", r"结构面|结构板面|结构楼面|结构地面|结构板顶")
_BOX = (r"箱(?:体)?内", r"箱(?:体)?外")
_AXES = (_PLANE, _FIXING, _FINISH, _EDGE, _DATUM, _BOX)
_UNITS = "毫米|厘米|米|MM|CM|M"
_NUMBER = r"(?:\d+(?:\.\d+)?|\.\d+)"
_VALUE = re.compile(rf"(?<![\d.])([+-]?{_NUMBER})({_UNITS})(?![A-Z])")
_SCALE = {"毫米": -3, "MM": -3, "厘米": -2, "CM": -2, "米": 0, "M": 0}
_CARD = re.compile(rf"(?:图例)?(底边|中心|顶边)({_NUMBER})")
_SIZE = re.compile(rf"(?:外形尺寸|尺寸|面板|宽度?|直径|长度?|Φ)[:=]?[长宽高厚]?{_NUMBER}(?:{_UNITS})?"
                   rf"(?:X[长宽高厚]?{_NUMBER}(?:{_UNITS})?)*")
_HOLD = re.compile(r"缓装|停工|缓建|无[需须]|毋须|取消|另定|另详|另行|详见|待|作废|现场|协商|深化|见图|改装|改用|改作|改接|改设|变更|移位|另议|另选|届时|后定|再定|由.+(?:定|确|选|商|审)")
_LEVEL = re.compile(r"[零〇一二三四五六七八九十百\d]+(?:层|F)|首层|标准层|地下|屋面|避难层|设备层")
_FLOOR_TAGS = ("楼层","楼层编号","层号","FLOOR","LEVEL","安装楼层","适用楼层")
_POSITION = re.compile("厨房|卫生间|卧室|客厅|走道|楼梯间|阳台|车库|弱电间|机房")
_LIMIT = re.compile(r"只限|除外|仅|适用|各层|限于|限定")
_LEVEL_PART = r"[零〇一二三四五六七八九十百\d]"
# Only a preceding numeric storey can make a hyphen a range separator.
_BASEMENT = re.compile(rf"(?:负第?|地下|地库|B|−|(?<!{_LEVEL_PART})(?<!{_LEVEL_PART}[层F])-)"
                       rf"{_LEVEL_PART}+(?:层|F|$|(?=[、,至到~—-]{_LEVEL_PART}+(?:层|F)))")
_REFERENCE = re.compile(r"距|离地|标高|安装高|高度|[底顶]边|中心|H[=:]|[上下][缘沿口]")
_CUE = re.compile(r"装|吊|嵌|明暗|基准|楼层|房间|参照|高度|位置|安装面|安装方式|做法|MOUNT|HEIGHT|ELEVATION")


# A restriction may consist solely of a remark, without any mounting verb.
_TRADE = re.compile(r"弱电(?!箱)|消防|火灾报警|给排水|暖通|通信系统")
_CHANGE = re.compile(r"预留|备用|取消|利旧|仅供|不计|不设|停用|拆除|免(?:予)?(?:装|设|安装|施工|实施)|除[^,。]{1,18}外|组合|共面板|插座.{0,10}开关|开关.{0,10}插座|灯具?带插座")
_SPECIAL = re.compile(r"(?:空调|油烟机|热水器|冰箱|洗衣机|消防|应急照明)(?:专用|使用)|用于应急照明")
_QUALIFIER = re.compile(r"厨房|床头|防水|防溅(?!面板)|应急|洗衣机|空调|冰箱|油烟机|热水器|检修")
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



def box_supply(text):
    # This relationship has its own multi-tip owner and arrow validation.
    return text.splitlines() == ["弱电箱电源", "弱电箱内设置"]


def foreign_system(text):
    return bool(_TRADE.search(normalized(text)))


def normalized(text):
    return re.sub(r"\s+", "", drawing_text(text))


def relevant(text):
    s = normalized(text)
    from project_legend import restriction
    return bool(restriction(s) or _LIMIT.search(s) or _BASEMENT.search(s) or _ASSIGN.search(s) or _HOLES.search(s)
                or _CHANGE.search(s) or _TRADE.search(s)
                or _SPECIAL.search(s) or _QUALIFIER.search(s) or _SUBJECT.search(s) or _FEED.search(s) or s in _FEED_KEYS or "回路" in s
                or _HOLD.search(s) or _LEVEL.search(s) or s in _TYPED or _CUE.search(s)
                or any(k in s for k in _FLOOR_TAGS) or re.search(_LEVEL_PART+"楼", s)
                or _VALUE.search(s) or _REFERENCE.search(s) or _POSITION.search(s)
                or _UNIT_FIELD.search(s) or any(_mounting(x) != x for x in _SEPARATOR.split(s) if x)
                or any(re.search(pattern, s) for axis in _AXES for pattern in axis))


_HEIGHT = ("安装高度", "标高", "高度", "底边距地", "中心距地", "顶边距地", "H")
_REFERENCE_KEYS = ("安装参照", "高度参照", "参照边", "标高基准", "高度基准")
_TYPED = (*_FIELDS, *_HEIGHT, *_REFERENCE_KEYS, "安装房间", "房间", "固定方式")
_ASSIGN = re.compile("(" + "|".join(sorted(_TYPED, key=len, reverse=True)) + r")(?:[:=]|为)")
_UNIT_FIELD = re.compile(rf"({'|'.join(_HEIGHT)})\(({_UNITS})\)")
_SHORT = {"明":"明装", "暗":"暗装", "顶":"顶装", "壁":"壁装", "地":"地装", "吊":"吊装",
          "顶板":"顶板安装", "地面":"地面安装", "地板":"地板安装", "顶面":"顶面安装"}
_MOUNT = (*_METHOD, *_SURFACE, "固定方式")
_MOUNT_WORD = re.compile("|".join(p for axis in _AXES[:3] for p in axis))
_UNKNOWN = re.compile(r"未知|不详|不明|未定|待核|[?]|不确定|另选|待选")
_SEPARATOR = re.compile(r"[,;。()、/【】\[\]]+")
_SPAN = rf"{_LEVEL_PART}+(?:[层F]?[-至到~—]{_LEVEL_PART}+)?"
_FIELD_LIST = re.compile(rf"((?:{'|'.join(_FLOOR_TAGS)})[:=为]{_SPAN}(?:[,、/]{_SPAN})+)(?=$|[;。()]|[,、/](?!{_LEVEL_PART}))")
_PREDICATE = re.compile(r"[<>≤≥≠!]|[高低大小]于|[以之][上下外]|超过|不足|至少|至多|不含|不包括|除.+外|不适用|限于第?$")
_LIST = re.compile(rf"(?<![\d.])(?:{_SPAN}[层F]?[,、/])+{_SPAN}[层F](?!专用|除外|限定|适用)")
_UNCERTAIN = re.compile(r"[<>≤≥≠]|最[大小低高]|至少|至多|以上|以下|以内|以外|起算|起$|上下浮动|[±≈]")


def _field_value(k, v):
    """Interpret one typed atom. Absence is different from an unreadable assertion."""
    if not v or _UNKNOWN.search(v):
        return "待核"
    if k in _FLAGS + _EXECUTION + _SYSTEM or (k == "安装" and v in ("是", "否", "1", "0")):
        return "" if _compatible_attribute("是否安装" if k == "安装" else k, v, "") else "待核"
    if k in _FLOOR_TAGS:
        if re.fullmatch(_LEVEL_PART+"+", v):
            v += "层"
        return "适用"+v if _LEVEL.search(v) else "待核"
    if k == "孔数":
        return v if v.endswith("孔") else v+"孔"
    if k in _FEED_KEYS:
        return "回路"+v if _FEED.search(v) else "待核"
    if k in _MOUNT:
        if not (_MOUNT_WORD.search(v) or (k == "安装位置" and _POSITION.search(v))):
            return "待核"
    if k in _HEIGHT:
        return k+":"+v if _VALUE.search(v) else "待核"
    if k in _REFERENCE_KEYS:
        return v if any(re.search(p,v) for p in _EDGE+_DATUM) else "待核"
    if k in ("安装房间", "房间") and not _POSITION.search(v):
        return "待核"
    return v


_RATING = re.compile(rf"(?:额定)?(?:电压|电流|功率|频率)?[:=为]?(?:交流|直流|AC|DC)?(?:IP\d{{2}}|{_NUMBER}(?:V|A|W|HZ|伏特?|安培?(?!装)|瓦特?|赫兹))")
_BOOLS = {"是","否","0","1","YES","NO","Y","N","TRUE","FALSE"}


_TERM = re.compile(_MOUNT_WORD.pattern + "|" + "|".join(sorted(_SHORT, key=len, reverse=True)))


_RUN = re.compile(r"(?:"+_TERM.pattern+r")(?:[·+~]*(?:"+_TERM.pattern+r"))*")


def _mounting(text):
    """Expand only a run of mounting terms, never the 明 in 照明."""
    # Strip rating tokens only. Preserve all surrounding words,
    # so a separate condition or scope cannot disappear with the annotation.
    value = _RATING.sub("", text).strip("·+~")
    result, start = [], 0
    for run in _RUN.finditer(value):
        tokens = [x[0] for x in _TERM.finditer(run[0])]
        if len(tokens)==1 and run[0]!=value:
            continue
        result.append(value[start:run.start()])
        for i,t in enumerate(tokens):
            noun = not i and t=="明" and run.start() and value[run.start()-1] in "照说"
            result.append(t if noun else _SHORT.get(t,t))
        start = run.end()
    if not start:
        return text
    return "".join(result)+value[start:]


def _unit_clause(m):
    # Keep each number attached to the unit of its own heading.
    return m[1] + ":" + re.sub(rf"[+-]?{_NUMBER}", lambda n: n[0]+m[2], m[3])


_UNIT_CLAUSE = re.compile(_UNIT_FIELD.pattern + rf"[:=为]([+-]?{_NUMBER}(?:[/、,][+-]?{_NUMBER})*)(?![.\dA-Z])")


def _atoms(raw, tag=""):
    """Yield field, original value and meaning; do not discard an enclosing field.

    CAD breaks and brackets delimit independent facts. A list of storeys with
    one qualifier is a union; separately qualified lists must all apply.
    """
    text = normalized(re.sub(r"\\P|[\r\n]+", ";", raw)).replace("−","-")
    text = _UNIT_CLAUSE.sub(_unit_clause, text)
    # A unit header left over after exact assignments is not a height.
    # In particular, never split "H(mm)>..." into three innocuous fragments.
    text = _UNIT_FIELD.sub("待核", text)
    text = re.sub(r"(?<="+_LEVEL_PART+r")楼(?!层)", "层", text)
    text = re.sub(r"(?<=[层F])(?:并且|且|并|同时|但|中|范围内)?(?=仅|只限|限于|限定|适用[于第0-9])", ";", text)
    text = re.sub(r"(?<=[明暗吊壁顶地装板面])\+(?=[^0-9.])", ";", text)
    # A slash in a nameplate (AC220V/50Hz) does not end an installation field.
    text = re.sub(r"(?<=[VAW])/(?=\d+(?:HZ|[VAW]))", "+", text)
    key = normalized(tag)
    units = re.fullmatch(rf"(.+?)\(({_UNITS})\)", key)
    if units and (_REFERENCE.search(key) or units[1] in _HEIGHT):
        key = units[1]
    if key not in _TYPED and _REFERENCE.search(key):
        text = key + ":" + text
    # Split a numeric nameplate from the preceding floor list before
    # distinguishing a list of storeys from several scoped predicates.
    text = re.sub(r"[,、/](?="+_RATING.pattern+r")", ";", text)
    if key in _FLOOR_TAGS and re.fullmatch(rf"{_SPAN}(?:[,、/]{_SPAN})+", text):
        text += "层"
    if key in _FLOOR_TAGS and re.match(rf"{_SPAN}(?:[,、/]{_SPAN})+(?=[;。()])", text):
        text = key + ":" + text
        key = ""
    text = _FIELD_LIST.sub(r"\1层", text)
    text = _LIST.sub(lambda m: re.sub(r"[,、/]", "\x1f", m[0]), text)
    pending = key if key in _TYPED else ""
    prior = ""
    storey = key in _FLOOR_TAGS or bool(_LEVEL.search(text)) or any(k in text for k in _FLOOR_TAGS)
    if storey and _PREDICATE.search(text):
        yield "", text, "待核"
        return
    # Preserve the distinction between a free note and a field value. Never
    # match a single 明 in 照明 or 地面 in a clearance reference.
    for chunk in _SEPARATOR.split(text):
        if not chunk:
            continue
        parts = _ASSIGN.split(chunk.replace("\x1f","、"))
        for i in range(0,len(parts),2):
            if i:
                if pending:
                    yield pending, "", "待核"
                pending = parts[i-1]
            raw_value = parts[i]
            if not raw_value:
                continue
            k, pending = pending, ""
            value = raw_value
            if not k and prior:
                if prior in _FLAGS + _EXECUTION + ("安装",) and value in _BOOLS:
                    k = prior
                if prior in _HEIGHT and re.fullmatch("[+-]?"+_NUMBER, value):
                    k = prior
                if prior in _FLOOR_TAGS + ("孔数",) and re.fullmatch(_LEVEL_PART+"+", value):
                    k = prior
                if prior in _PURPOSE and (_QUALIFIER.search(value) or value in ("照明","普通","普通照明","动力")):
                    k = prior
            if k:
                prior = k
            if not k and storey and re.fullmatch(_SPAN+"[层F]?", value):
                value = "适用"+value+("" if _LEVEL.search(value) else "层")
            if units and k == units[1] and re.fullmatch("[+-]?"+_NUMBER, value):
                value += units[2]
            if k in _MOUNT or not k:
                value = _mounting(value)
            if k:
                yield k, raw_value, _field_value(k, value)
            else:
                yield "", raw_value, value
    if pending:
        yield pending, "", "待核"


def attribute_text(key, value):
    return ",".join(t for _, _, t in _atoms(value, key) if t)


def instructions(raw):
    return attribute_text("",raw)


def in_scope(text, floor, *, required=False):
    return _scope(instructions(text), floor, required)


def _scope(text, floor, required=False):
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
        return not (_LIMIT.search(text) or any(k in text for k in _FLOOR_TAGS))
    # The atlas extracts storey numbers for discovery, including digits in
    # predicates. An observed operand alone is not an applicable storey.
    if _PREDICATE.search(text):
        return False
    text = re.sub(rf"({_LEVEL_PART}+)(?=、)", r"\1层", text)
    # Never admit an intersection by unioning a second scoped range.
    groups = re.findall(_SPAN+"[层F]", text)
    if len(groups) > 1 and "、".join(groups) not in text:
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
        if relevant(s) and not _scope(s, floor):
            return False
        for values, axis in zip(seen, _AXES):
            values.update(i for i, pattern in enumerate(axis) if re.search(pattern, s))
        # A second bare number, range or inequality is not an exact elevation.
        measure = re.sub(r"IP\d+|[零〇一二三四五六七八九十百\d]+(?:[-至到~—][零〇一二三四五六七八九十百\d]+)?(?:层|F)", "", s)
        measure = _HOLES.sub("", _FEED.sub("", measure))
        measure = re.sub(rf"{_LEVEL_PART}+(?=、)", "", _RATING.sub("", measure))
        if _VALUE.search(measure) and _UNCERTAIN.search(measure):
            return False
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


SCOPE_FIELDS = ("图名", "图名第一行", "图名第二行", *_FLOOR_TAGS)


def plan_title(attrs):
    name = normalized(attrs["图名"])
    if not ("平面" in name or re.fullmatch(r"(?:户内|标准层|设备)?(?:定位|动力|照明|照明动力|弱电)图?", name)):
        return False
    return not any(re.search("系统|原理|详图|大样|示意|单线图|接线|立面|剖面|材料表", normalized(attrs.get(k,"")))
                   for k in ("图名","图名第一行","图名第二行"))



def sheet_applies(attrs, floor):
    # A general title adds no storey evidence. An explicit limit must cover
    # this storey independently of the configured standard floor selection.
    for key, raw in attrs.items():
        key = normalized(key)
        if not raw or key not in SCOPE_FIELDS:
            continue
        title = key.startswith("图名")
        text = normalized(raw) if title else attribute_text(key,raw)
        # A configured standard plan is already verified by capture.
        if title and "非标准" not in text:
            text = text.replace("标准楼层","").replace("标准层","")
        if not _scope(instructions(text) if title else text, floor, required=not title):
            return False
    return True


def _same_subject(raw, category, *, explicit=False):
    """Do not infer matching service from a common noun such as 'outlet'."""
    from project_legend import semantics
    value = normalized(raw)
    if not set(_QUALIFIER.findall(value)) <= set(_QUALIFIER.findall(category)):
        return False
    if not explicit:
        facts = []
        for field, part, meaning in _atoms(raw):
            if meaning and _SUBJECT.search(meaning) and meaning not in facts:
                facts.append(meaning)
            if field and not _compatible_attribute(field, part, category):
                return False
        value = ",".join(facts)
        if any(not _compatible_attribute("孔数", count, category) for count in _HOLES.findall(normalized(raw))):
            return False
    if not explicit and not _SUBJECT.search(value):
        return True
    subject, expected = semantics(value), semantics(category)
    if subject["entity"] is None:
        return not explicit and not subject["entities"]
    if subject["entity"] != expected["entity"] or subject["status"] != "single":
        return False
    if "普通" in value and "普通" not in category:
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
        return bool(v) and v in category or ("灯" in category and v in ("照明","普通照明"))
    if k == "孔数":
        digits = str.maketrans("一二三四五六七八九", "123456789")
        allowed = _HOLES.findall(category.translate(digits))
        return len(allowed)==1 and v.removesuffix("孔").translate(digits)==allowed[0]
    if k in _SYSTEM:
        return v in ("强电","电气","动力","照明","POWER")
    return True


def projections(inventory, card):
    """Follow all declared links, never merge projected handles across sheets."""
    views = {v["scope"]["sheet"]: v for v in inventory["views"]}
    links = [(inventory["location"], card["id"])]
    links.extend((a["view"], a["h"]) for a in card["aliases"])
    for sheet, h in links:
        device, = [d for d in views[sheet]["devices"] if d["h"] == h]
        yield sheet, device


def matches(card, row, sample, devices, pointers, floor, *, basis=()):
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
    def applicable(value):
        if not value or "插座" not in category:
            return value
        # Separate items cannot contribute a mounting method to this outlet.
        value = re.sub(r"\\P|[\r\n]+", ";", value)
        return re.sub(r"(^|[,，;；。()（）])(?:明装开关|暗装开关|开关|床头灯|壁挂空调插座)另列(?=$|[,，;；。()（）])",
                      r"\1", value)
    texts = [applicable(t) for t in texts]
    if any(not _same_subject(t, category) for t in texts if t and t != category):
        return False
    for a in attrs:
        if not a["v"] or not (relevant(a["v"]) or relevant(a["k"])):
            continue
        for field, part, meaning in _atoms(a["v"], a["k"]):
            if field and not _compatible_attribute(field, part, category):
                return False
            meaning = applicable(meaning)
            if a["k"] != "A" and not _same_subject(meaning, category):
                return False
            texts.append(meaning)
    return consistent([*texts, *basis], floor)


def reference_matches(inventory, card, note, floor, index):
    """Bind one validated cabinet profile to every supplied projection."""
    links = [(inventory["location"],card["id"])]
    links.extend((a["view"],a["h"]) for a in card["aliases"])
    index = index or {}
    if card["model"] != "DD" and "panel_link" in index:
        panel = index["panel_link"]
        if not set(zip(panel["views"],panel["panels"],strict=True)) <= set(links):
            return False
    observed = list(projections(inventory, card))
    for sheet, device in observed:
        if device.get("installation_z") is not None:
            return False
        if index:
            page = index["sheets"][sheet]
            attrs = page["attrs"]
            if card["model"]=="DD" and page.get("category")=="弱电":
                # The DD enclosure is a height witness only. Its own weak-current
                # drawing is expected, but any storey or status limit still applies.
                attrs = dict(attrs, 图名=attrs["图名"].replace("弱电平面图","平面图"))
            if attrs["专业"]!="电气" or not plan_title(attrs) or not sheet_applies(attrs, floor):
                return False
    sample = index.get("legend",{}).get(card["model"],{})
    # _ports already checked the special card references against their source.
    return matches(dict(card,height=None), {"installation":note}, sample, observed,
                   index.get("pointers",{}), floor)


def check_endpoint(index, floor, devices, card, circuit, *, system=None, basis=()):
    """Apply the same evidence even when the user selected no extra pieces."""
    if any(d.get("installation_z") is not None for _, d in devices):
        return False
    if index is None:
        return matches(card, {"circuit": circuit}, {}, devices, {}, floor, basis=basis)
    legend = index["legend"].get(card["model"], {})
    sheets = [s for s, _ in devices]
    if any(not plan_title(index["sheets"][s]["attrs"]) for s in sheets):
        return False
    if system:
        sheets.append(system)
        sheets.extend(index.get("panel_link", {}).get("views", []))
    if legend:
        sheets.append(legend["sheet"])
    for sheet in sheets:
        attrs = index["sheets"][sheet]["attrs"]
        if attrs.get("专业")!="电气" or foreign_system(attrs["图名"]) or not sheet_applies(attrs, floor):
            return False
    return matches(card, {"circuit": circuit}, legend, devices, index["pointers"], floor, basis=basis)
