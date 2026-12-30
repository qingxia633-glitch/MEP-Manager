"""Local v1 text suggestions. A provider receives a copy, never a filesystem or approval API."""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from typing import Protocol

from dwelling_input import load
from legend_material import material
from project_legend import device


class Provider(Protocol):
    def __call__(self, source: dict) -> dict: ...


def _json(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":"))


def _require(ok):
    if not ok:
        raise ValueError("图纸语义候选的来源、文本或结构不一致，请重新识别")


def _label(v):
    return type(v) is str and bool(v.strip())


def _validate(s):
    _require(type(s) is dict and set(s)==set("text source sheet location native_reference sha256 scope".split()))
    _require(all(_label(s[k]) for k in ("text","source","sheet","sha256")) and
             re.fullmatch("[a-f0-9]{64}",s["sha256"]))
    _require(type(s["native_reference"]) is list and len(s["native_reference"])>=2 and
             all(_label(h) for h in s["native_reference"]))
    _require(type(s["location"]) is list and len(s["location"]) in (2,3) and
             all(type(n) in (int,float) and math.isfinite(n) for n in s["location"]))
    _require(type(s["scope"]) is dict and _label(s["scope"].get("project")) and
             set(s["scope"])<=set("project building revision floor layout dwelling snapshot circuit device segment material".split()) and
             all(type(k) is str and (v is None or _label(v)) for k,v in s["scope"].items()))


def _dimensions(raw):
    """Describe the literal axes of one observed cell. Do not apply neighbouring cells."""
    from installation_evidence import _AXES, instructions, foreign_system
    from project_atlas import _floors
    value=instructions(raw)
    names=(('surface',('顶面','墙面','地面')),('fixing',('吸顶','吊装','嵌入')),
           ('finish',('明装','暗装')),('edge',('底边','中心','顶边')),
           ('datum',('地面或完成面','板底或顶棚','结构面')),('cabinet',('箱内','箱外')))
    axes={key:[label for label,pattern in zip(labels,patterns,strict=True) if re.search(pattern,value)]
          for (key,labels),patterns in zip(names,_AXES,strict=True)}
    conflicts=['安装依据不一致 · '+'、'.join(items) for items in axes.values() if len(items)>1]
    disciplines=list(dict.fromkeys(re.findall('强电|弱电(?!箱)|消防|暖通|给排水|火灾报警|通信系统',value)))
    if foreign_system(value):
        conflicts.append('需核对专业及图纸范围')
    scope=dict(_floors(value),rooms=list(dict.fromkeys(re.findall(
        '厨房|卫生间|卧室|客厅|餐厅|走道|阳台|设备间|机房|书房|卧房|次卧|主卧',value))),
        disciplines=disciplines,exceptions=re.findall('除[^,。]{1,24}外|另有注明除外|其余同|同上|余同|均按',value))
    if len(scope['rooms'])>1 or '共用' in value:
        conflicts.append('多处共用，逐项核对范围')
    return dict(installation=axes,observed_scope=scope,conflicts=conflicts)


def _rules(source):
    raw=source["text"]
    d=device(raw)
    m=material(raw)
    s=re.sub(r"\s+","",m["normalized"])
    flags={key:re.findall(regex,s) for key,regex in (
        ("exception","同上|余同|同前|参见|详见|除|例外|仅|局部|其余|另|分别|均按|各按"),
        ("negation","不|未|非|无须|严禁|禁止"),("cancel","取消|作废|废止|拆除"),
        ("reserve","预留|备用|后期"),("change","变更|改为|改用|更改|调整"),
        ("construction","本期|本次|甲供|范围外|合同外|利旧|甲方|乙方"))}
    dimensions=_dimensions(raw)
    reasons=list(dimensions['conflicts'])
    if any(flags.values()) or m["reservation"]["observed"]:
        reasons.append("核对例外、施工范围和原说明")
    if m["uncertain"] or m["multiple"] or len(m["circuits"])>1:
        reasons.append("核对数量和适用范围")
    if d["semantic"]["status"]!="single" and (d["device_type"] or not (m["pipe_terms"] or m["wire_terms"])):
        reasons.append("主体不唯一或需核对上下文")
    # Require a reference or explicit mounting height. A body dimension is not an elevation.
    marks=re.findall(r"(?:距地|距完成面|距楼地面|安装高度|安装高)[=:]?(\d+(?:\.\d+)?)(MM|毫米|M|米)(?![A-Z])",s)
    if d["installation_height"] or marks or re.search(r"距地|距完成面|安装高度|(?:高|H)[=:]?\d+毫米",s):
        if (len(marks)!=1 or len(re.findall(r"\d+(?:\.\d+)?(?:MM|毫米|M|米)",s))!=1
                or re.search("到|为宜|上下|往[上下]|预埋孔|留洞|孔洞|以.+为准|建议|不低于|不得超过|至少|至多|宜|大约",s) or len(d["installation_height"])>1 or not d["semantic"]["entity"]
                or re.search(r"~|至|或|±|[+-]\d|[<>≤≥]|约|暂定|以上|以下|以内|以外|起|"
                             r"最[大小高低多少]|[上下]限|限高|大于|小于|超过|高于|低于|范围|左右",s)):
            reasons.append("高度参照或数值待核")
    height=None
    if marks and not reasons:
        n,u=marks[0]
        height=format(Decimal(n)*(1 if u in ("MM","毫米") else 1000),"f")
        if "." in height:
            height=height.rstrip("0").rstrip(".")
    return dict(version=1,source=source,device=d,material=m,height_mm=height,**dimensions,
                coordinate_space="原生父对象局部" if len(source["native_reference"])>2 else "原生对象空间",
                mounting_surface=re.findall("墙面|墙上|墙内|天花|顶板|地面|柱面",s),
                room=d["semantic"]["space"],floor=source["scope"].get("floor"),
                segment=source["scope"].get("segment"),conditions=flags,
                state="待核" if reasons else "候选",reason="；".join(reasons) or "仅据本条文字，需另核对象",
                applicability=None,review="未审核",eligible=False)


def simulate(source):
    """Offline protocol fixture. No inference or external services."""
    return json.loads(_json(_rules(source)))


def parse(source: dict, provider: Provider | None=None):
    _validate(source)
    expected=_rules(deepcopy(source))
    if provider is not None:
        observed=provider(deepcopy(source))
        # Compare JSON types too. A model never authorizes overrides, even on equal-looking numerics.
        _require(type(observed) is dict and _json(observed)==_json(expected))
    return dict(expected,provider="rules" if provider is None else "offline-mock" if provider is simulate else "external")


def _summary(c):
    d,m,s=c["device"],c["material"],c["source"]
    titles=list(d["device_type"])
    for w in m["wire_terms"]:
        titles.append(w["model"]+" "+str(w["count"] or "?")+"×"+str(w["section"] or "?"))
    for p in m["pipe_terms"]:
        titles.append(p["model"]+p["diameter"]+" "+str(p["count"] or "待核")+"根")
    if c["height_mm"]:
        titles.append("高度 "+c["height_mm"]+" mm")
    topic=d["semantic"]["entity"] or ("配管" if m["pipe_terms"] else "导线" if m["wire_terms"] else "说明")
    return dict(title=" / ".join(titles) or topic,topic=topic,state=c["state"],reason=c["reason"],
                key=sha256(_json(s).encode()).hexdigest(),candidate=c,
                **{k:s[k] for k in ("text","location","source","sheet")})


def replay_source(source):
    return _summary(parse(source))


def validate_row(row):
    _require(type(row) is dict and type(row.get("candidate")) is dict)
    candidate=row["candidate"]
    _require(_json(replay_source(candidate.get("source")))==_json(row))
    return candidate["source"]


def summarize(atlas):
    pins={f["name"]:f["sha256"] for f in atlas["files"]}
    _require(len(pins)==len(atlas["files"]))
    seen={}
    for item in atlas["materials"]+atlas["rules"]:
        if not item.get("sheet") or not item.get("scope",{}).get("project"):
            continue  # No usable source binding for this observation.
        s={k:item[k] for k in ("text","source","sheet","location","native_reference","scope")}
        _require(s["source"] in pins and item.get("sha256",pins[s["source"]])==pins[s["source"]]
                 and item.get("raw",s["text"])==s["text"]
                 and item.get("parsed",{}).get("name",s["text"])==s["text"])
        s["sha256"]=pins[s["source"]]
        row=_summary(parse(s))
        seen[row["key"]]=row
    return list(seen.values())


def summarize_from_trial(source: Path):
    """Display captured labels and raw system text only. Never grants package trust or replays quantity."""
    root=Path(source)
    manifest=load(root/"manifest.json")
    def read(name):
        p=root/name
        _require(not p.is_symlink() and sha256(p.read_bytes()).hexdigest()==manifest.get(name))
        return load(p)
    index=read("source_index.json")
    request=read("request.json")
    runtime=read("runtime.json")
    from route_intervals import key_of
    scope=request["scope"]
    elec=runtime["sources"]["electric"]
    _require(key_of(request)==runtime["binding"]["request"] and
             scope["dxf"]==index["dxf"]==elec["sha256"] and
             all(scope[k]==index[k] for k in ("project","snapshot","dwelling")) and
             all(scope[k]==v for k,v in runtime["binding"]["selection"].items()))
    context={k:scope[k] for k in ("project","building","revision","floor","layout","dwelling","snapshot")}
    rows=[]
    def record(sheet,text,location,path,circuit=None):
        _require(sheet in index["sheets"])
        rows.append(_summary(parse(dict(source=elec["file"],sheet=sheet,sha256=index["dxf"],
                                        text=text,location=location,native_reference=path,
                                        scope=dict(context,circuit=circuit)))))
    model,=[x["record"] for x in index["layouts"] if x["active"]]
    for row in request["schedule"]["rows"]:
        for text,path in row["traces"].items():
            raw=request["schedule"]["raw"][path[-1]]
            if raw.get("1")!=[text] or not material(text)["pipe_terms"]:
                continue
            _require(len(path) in (1,3) and raw["330"]==[model if len(path)==1 else path[-2]])
            record(row["sheet"],text,[float(raw[k][0]) for k in ("10","20","30") if k in raw],
                   [model,*path],row["label"])
    for entry in index["legend"].values():
        for cell in [entry["label"],*entry["rating"],*entry["installation"]]:
            if cell and _label(cell[1]):
                record(entry["sheet"],cell[1],cell[2],[model,cell[0]])
    return list({r["key"]:r for r in rows}.values())
