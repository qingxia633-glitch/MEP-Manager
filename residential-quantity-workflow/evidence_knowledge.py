"""Read-only literal evidence for the drawing review. See EVIDENCE-KNOWLEDGE.md."""
from copy import deepcopy
from collections import Counter
import re
from typing import Protocol

from dwelling_input import digest_file, load
from init_project import _regular
from semantic_candidates import replay_source, validate_row
from socket_budget import require


class LocalFocus(Protocol):
    """Trusted local adapter, untrusted output. No default service or model."""
    def __call__(self, request: dict) -> dict: ...


# Literal matches only. Keep original offsets, including CAD line breaks.
_MODEL = r"(?:(?:WDZ[A-D]?N?|NH|ZR|ZN)-)?(?:BYJ|BVR|BV|RVV|RYJS|RVS|YJY|YJV|RYJ|KYJY|RYJYSP|RYJY)"
_PIPE = r"PVC|RPE|JDG|PC|SC"
_PATH = r"CC|FC|WC|WS|CT|CE|SCE|WE|BE|BC"
_SPEC = re.compile(
    rf" *(?P<model>{_MODEL})[- ]+(?P<count>[1-9][0-9]{{0,4}}) *[X×*] *"
    rf"(?P<section>(?:[1-9][0-9]*|0)(?:\.[0-9]+)?)"
    rf"[- ]+(?P<pipe>{_PIPE})(?P<diameter>[1-9][0-9]{{0,3}})"
    rf"(?P<laying>(?:[ ,-]+(?:{_PATH}))*) *", re.I | re.ASCII)

_PATTERNS = {
    "图例说明": r"图例|设备材料表|主要材料表|图符|符号说明",
    "设计说明": r"设计总?说明|本设计|本工程|本项目|设计范围|设计依据|^\d+(?:\.\d+)+\.(?=[\u4e00-\u9fff])",
    "材料规格": rf"(?<![A-Z0-9])(?:{_MODEL})(?![A-Z])|(?:{_PIPE})[ -]?[0-9]+|[0-9]+芯光纤|CAT\.?[0-9][A-Z]?",
    "回路用途": r"回路|(?<![A-Z0-9])(?:W[A-Z]{0,3}|LA|AL|LP)-?[1-9][0-9]*(?![A-Z0-9])|供电|电源|用电|负载|进线|出线",
    "空间范围": r"走道|楼梯间?|厨房|卫生间|卧室|阳台|前室|露台|设备平台|走廊|门厅|电梯间|客厅|浴室|管道井|竖井",
    "接地与等电位": r"等电位|接地|保护导体|接地体",
    "设备": r"插座|开关|(?:配电|弱电|控制|模块|接线|电)箱|接线盒|底盒|面板|探[ 　]*测[ 　]*器|灯具?|空调室外机|洗衣机|冰箱|油烟机|壁挂炉|浴霸",
    "安装高度": r"(?:距(?:离|本层)?(?:地面?|完成面|楼地面|地坪|顶板|板底)|安装高(?:度)?|顶板下|离地|距楼面|(?<![A-Z])H[=:：])"
              r"[ :为=]*(?:[≥≤±约]?\d+(?:\.\d+)?(?:MM|毫米|米|M)?)?",
    "明暗装": r"明暗[：:][ 　]*[明暗]|[明暗](?:装|挂|敷|设|埋)",
    "敷设": rf"沿(?:地面?|顶板?|墙)|敷设|埋地|穿管|(?<![A-Z0-9])(?:{_PATH})(?![A-Z0-9])",
    "否定预留": r"(?:不(?:需(?:要)?|再|得|作|做|设|予|用|必|应|允许|宜|准|进行)?|无[须需]?|未|禁止|严禁|取消原?)"
              r"(?:另行)?[ 　]*(?:预留(?:空管|备用)?|空管|备用)|预留(?:空管|管|回路|接线盒)?[ 　]*已?(?:取消|作废)",
    "预留": r"预留|备用|空管|预埋",
    "例外": r"除[^。；\r\n]{1,36}?外|另有注明|例外|局部|特殊|另有说明",
    "引用": r"其余同|余同|同上|同前|详见|参见|另详|见图|见[^\n，。]{0,10}(?:系统图|材料表|图例|大样)|详[^\n，。]{0,6}(?:图|表|施)",
    "条件": r"未(?:注明|标注|标明)|如无|若|仅|均按|分别|共用|或|至少|不得|不低于|不大于|不高于|及以上|以下|[±~～≥≤]|以[^。；\r\n]{1,36}?为准",
    "施工范围": r"后期|本次|本期|甲方|乙方|利旧|不计|不穿线|作废|取消|变更|改用|改为|拆除|另包|由[^。；\n]{1,18}(?:负责|施工|实施|安装|设计)",
    "跨行或跨栏": r"\r?\n|\\P|\t|\|",
}
_MATCHES = {k: re.compile(v, re.I) for k, v in _PATTERNS.items()}
_GUIDE = {
    "否定预留": "核对否定对象，不能据此认定已穿线",
    "预留": "核对预留对象、施工阶段及是否穿线",
    "引用": "查找被引用的原说明和确切范围",
    "例外": "核对局部例外，暂停套用通用说明",
    "多对象": "逐个确认设备与条件的对应关系",
    "跨行或跨栏": "回看原图中的行列关系，分开核对",
    "条件": "核对条件、阈值或多选项",
    "施工范围": "核对合同边界和当前图版",
    "安装高度": "核对单位、参照面、安装基点和真实接口",
}


def _extract(text):
    evidence = []
    negative = []
    devices = set()
    for topic, pattern in _MATCHES.items():
        for match in pattern.finditer(text):
            if topic == "否定预留":
                negative.append(match.span())
            if topic == "预留" and any(a <= match.start() < b for a, b in negative):
                continue
            if topic == "设备":
                devices.add(match[0])
            evidence.append(dict(topic=topic, start=match.start(), end=match.end(), quote=match[0]))
    topics = list(dict.fromkeys(e["topic"] for e in evidence))
    if len(devices) > 1:
        topics.append("多对象")
    match = _SPEC.fullmatch(text)
    literal = match.groupdict() if match and re.search("[1-9]", match["section"]) else None
    return topics, evidence, literal


def _focus(provider, key, text, evidence):
    # The model may select or rank literal evidence. Explanations are rendered locally.
    request = dict(version="focus/1", key=key, text=text, topics=list(_PATTERNS))
    reply = provider(request)
    problem = "本地模型返回了原文以外的信息，未采用"
    require(type(reply) is dict and set(reply) == {"version", "key", "focus"}
            and reply["version"] == "focus/1" and reply["key"] == key
            and type(reply["focus"]) is list and len(reply["focus"]) <= 8, problem)
    focus = []
    for part in reply["focus"]:
        require(type(part) is dict and type(part.get("start")) is type(part.get("end")) is int
                and type(part.get("topic")) is type(part.get("quote")) is str
                and part in evidence and part not in focus, problem)
        focus.append(deepcopy(part))
    return focus


def explain_rows(rows, *, provider: LocalFocus | None = None):
    """Join to local human history via the original row key. No write or approval API."""
    seen = set()
    result = []
    for row in rows:
        s = deepcopy(validate_row(row))
        identity = (s["sha256"], tuple(s["native_reference"]))
        require(identity not in seen, "同一原生实体出现多次，请核对图幅和适用对象")
        seen.add(identity)
        text = s["text"]
        topics, evidence, literal = _extract(text)
        focus = [] if provider is None else _focus(provider, row["key"], text, evidence)
        conflicts = list(row["candidate"]["conflicts"])
        warnings = conflicts + [msg for topic, msg in _GUIDE.items() if topic in topics]
        if not s["scope"].get("revision"):
            warnings.append("版次待核")
        if not warnings:
            warnings.append("须核对所指回路、对象及适用范围" if topics else "需看上下文，不能单用此片段")
        summary = ("、".join(topics) or "未归类") + " · " + "。".join(warnings)
        if literal:
            summary = (literal["model"] + " " + literal["count"] + "×" + literal["section"]
                       + " / " + literal["pipe"] + literal["diameter"] + " · " + summary)
        result.append(dict(version="knowledge/1", key=row["key"], source=s,
                           topics=topics, evidence=evidence, literal=literal,
                           summary=summary, warnings=warnings, conflicts=conflicts,
                           baseline=row["state"], model="NOT_RUN" if provider is None else "adapter",
                           focus=focus, applicability=None, eligible=False,
                           invalidation="原文、图版、对象或条件改变后重新核图"))
    return result


def explain_survey(survey, *, provider: LocalFocus | None = None):
    """Reparse the text of a survey projection, never use its claimed interpretations."""
    obs = survey["discovery"]
    require(obs["version"] == "drawing-observations/1" and obs["quantity_allowed"] is False
            and type(obs["annotations"]) is list, "请重新调查图纸说明")
    files = survey["files"]
    pins = {item["name"]: item["sha256"] for item in files if item["kind"] == "dxf"}
    require(len({f["name"].casefold() for f in files}) == len(files)
            and len(set(pins.values())) == len(pins), "图纸重复，不能合并说明")
    rows = []
    for item in obs["annotations"]:
        require(item["source"] in pins and item["applicable"] is None, "图纸来源或适用状态有误")
        s = {k: item[k] for k in ("source", "sheet", "text", "location", "native_reference", "scope")}
        s["sha256"] = pins[s["source"]]
        rows.append(replay_source(s))
    return explain_rows(rows, provider=provider)


def _preview(path, kind):
    if kind == "dwg":
        with path.open("rb") as stream:
            header = stream.read(6)
        if re.fullmatch(rb"AC\d{4}", header):
            return "仅登记", header.decode() + " 文件头，未直读图元。需核对授权转换副本"
    elif kind == "json":
        d = load(path)
        if (type(d) is dict and type(d.get("blocks")) is dict and type(d.get("root")) is dict
                and d["root"].get("t") == "INSERT" and d["root"].get("name") in d["blocks"]
                and type(d.get("sha")) is str and re.fullmatch("[a-f0-9]{64}", d["sha"])
                and d.get("errs") == []):
            return "采集候选", "已有墙图采集，需另核原图版本、范围及变换"
    else:
        with path.open("rb") as stream:
            header = stream.read(65536).replace(b"\r\n", b"\n").split(b"ENDSEC", 1)[0]
        values = re.findall(rb"\n\$ACADVER\n *1\n *(AC\d+)\n", header)
        if values == [b"AC1021"]:
            return "图册候选", "AC1021 只预读索引，核对图签及层表"
        if values == [b"AC1018"]:
            return "预读", "AC1018 仍需独立检查图元、单位、外参与图幅。转换来源未核"
    return "阻断", "格式、版本或采集内容不完整，请重选资料"


def entry_status(paths, files):
    require(len(paths) == len(files) > 0 and len({p.name.casefold() for p in paths}) == len(paths),
            "导入清单不完整或文件重名")
    counts = Counter(f["sha256"] for f in files)
    result = []
    for path, f in zip(paths, files):
        _regular(path)
        kind = path.suffix[1:].lower()
        require(kind in ("dwg", "dxf", "json") and path.name == f["name"] and kind == f["kind"]
                and path.stat().st_size == f["bytes"], "图纸类型或版本发生变化")
        try:
            state, reason = _preview(path, kind)
        except (TypeError, ValueError, RecursionError):
            state, reason = "阻断", "无法核实文件结构"
        require(digest_file(path) == f["sha256"], "图纸内容发生变化")
        if counts[f["sha256"]] > 1:
            state, reason = "阻断", "同一文件重复导入，请保留一个副本"
        result.append(dict(file=path.name, channel="既有采集" if kind == "json" else kind.upper(),
                           state=state, reason=reason, eligible=False))
    return result


def audit_conversion(dwg, copy, receipt, reference, reference_sha256):
    from conversion_evidence import compare
    return compare(dwg, copy, receipt, reference, reference_sha256)
