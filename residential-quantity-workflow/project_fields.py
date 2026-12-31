"""Map raw captures to a reviewable projection of the dwelling contract.

See PROJECT-INIT.md. Layer names, aligned TEXT, same-plan wall axes and
title evidence suggest fields only. An owner is derived per row, never
chosen from the first of several rows. Nothing here authorizes a quantity.
"""
from collections import defaultdict
from decimal import Decimal as D, InvalidOperation
from itertools import combinations
import math
import re
from io import BytesIO
from intake_index import stage, index as survey_index

from auto_requests import _local_lines
from dwelling_input import load
from residential_identity import floor_id
from socket_budget import require


SOURCES = dict(electric="电气图册", section="建筑剖面", structure="结构层表",
               check="独立复核层表", plan="建筑平面", detail="户型详图")
RULES = dict(dd="弱电箱", pitch="相邻间距", living="客厅适用范围", bedside="床头", contract="合同")
TABLES = dict(section=3, structure=2, check=3)
LABELS = dict(project="内部项目登记号", building="楼栋", project_number="工程编号",
              floor="选定楼层", revision="图签版本", snapshot="原图快照摘要",
              dxf="电气采集摘要", plans="逐户边界", standard_floors="适用标准层",
              frame="图框层", device="设备层前缀", wire="线路层前缀", layer="图层后缀",
              living_layout="客厅规则的适用户型", alias_mm="别名匹配窗口 mm",
              room_search_mm="房间检索窗口 mm", neighbour_search_mm="相邻检索窗口 mm",
              pitch_mm="项目批准的短接中心距 mm", category="设备用途", part="部件",
              kind="计件分类", text="图例文字", child="子块标志", visible="可见标志",
              rating="额定值", sample="样例属性", sample_text="样例可见名")


def evidence(value, derivation, *, status=None, source=None, sheet=None, native_reference=None,
             location=None, alternatives=None, conflicts=None, review_required=True):
    return dict(value=value, status=status or ("candidate" if value is not None else "missing"),
                source=source, sheet=sheet, native_reference=native_reference or [],
                location=location, derivation=derivation, alternatives=alternatives or [],
                conflicts=conflicts or [], review_required=review_required)


def _observations(path):
    """Retain DXF pair alignment. Recognize only unambiguous visible Model-tagged records."""
    keys = {b"5",b"330",b"1",b"8",b"10",b"20",b"60",b"67",b"410"}
    kinds = {b"TEXT",b"INSERT",b"LINE",b"LWPOLYLINE"}
    with BytesIO(path.read_bytes()) as f:
        kind, row = None, {}
        for code, raw in zip(f, f, strict=True):
            code = code.strip()
            if code == b"0":
                if kind in kinds and (row.get(b"60",b"0"),row.get(b"67",b"0"),
                                      row.get(b"410",b"Model")) == (b"0",b"0",b"Model"):
                    yield kind,row
                kind, row = raw.strip(), {}
            elif kind in kinds and code in keys:
                # A polyline can have multiple vertices. No geometry is taken from it.
                if code in row and not (kind==b"LWPOLYLINE" and code in (b"10",b"20")):
                    kind = None
                row[code] = raw.strip()


def _schedules(texts, floor):
    sections, pairs, triples = [], [], []

    def append(group, *cells):
        group.append(dict(cells=[t["h"] for t in cells], owner=cells[0]["owner"],
                          texts=[t["text"] for t in cells],
                          location=[[str(t["x"]),str(t["y"])] for t in cells]))

    if floor_id(floor):
        for group in texts.values():
            for label in group:
                if label["text"] not in (floor,floor+"F"):
                    continue
                x,y = label["x"],label["y"]
                around = [t for t in group if t!=label and t["number"] is not None and
                          abs(t["x"]-x)<3000 and abs(t["y"]-y)<1000]
                for t in around:
                    if abs(t["x"]-x)>=2000 or abs(t["y"]-y)>=500:
                        continue
                    if label["text"]==floor+"F":
                        for height in around:
                            if height!=t and abs(height["y"]-y)<500 and height["number"]>0:
                                append(sections,label,t,height)
                    elif t["x"]>x and t["y"]<y:
                        append(pairs,label,t)
                        for top in around:
                            if (top["x"]>x and top["y"]>y and top["number"]>t["number"]
                                    and top["y"]-t["y"]<1000 and abs(top["x"]-t["x"])<500):
                                append(triples,label,t,top)
    return dict(section=sections,structure=pairs,check=triples)


def level_rows(path,floor):
    texts = defaultdict(list)
    layers = {key:defaultdict(list) for key in ("device","wire","precast")}
    with path.open("rb") as f:
        header=f.read(2048)
    encoding = "utf8" if re.search(rb"AC10(?:2[1-9]|3\d)",header) else "gb18030"
    for kind,row in _observations(path):
        h,owner = (row.get(k,b"").decode("ascii","replace") for k in (b"5",b"330"))
        if not all(re.fullmatch("[1-9A-F][0-9A-F]*",v) for v in (h,owner)):
            continue
        layer = row.get(b"8",b"").split(b"$")[-1].decode(encoding,"replace")
        for role,match in (("device",r"(?i)(?:E[-_])?(?:EQUIP|DEVICE|ELDEV|设备)[-_]"),
                           ("wire",r"(?i)(?:E[-_])?(?:WIRE|POWER|ELEC|线路)[-_]"),
                           ("precast",r"(?i)(?:PC[-_]|预制)")):
            if ((role=="device" and kind!=b"INSERT") or
                    (role=="wire" and kind not in (b"LINE",b"LWPOLYLINE"))):
                continue
            prefix = re.match(match,layer)
            if prefix:
                layers[role][prefix.group()].append([owner,h,layer])
        if kind!=b"TEXT":
            continue
        value = row.get(b"1",b"").decode("ascii","replace")
        if value!=floor+"F" and not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?",value):
            continue
        try:
            x,y = (D(row[k].decode("ascii")) for k in (b"10",b"20"))
            if x.is_finite() and y.is_finite():
                texts[owner].append(dict(h=h,owner=owner,text=value,x=x,y=y,
                                         number=None if value.endswith("F") else D(value)))
        except (KeyError,UnicodeError,InvalidOperation):
            continue
    return dict(_schedules(texts,floor),layers=layers)


def _row_field(row, name, index):
    value = row["owner"] if index is None else row["cells"][index]
    return evidence(value,"所选 TEXT 的同组 owner" if index is None else "原生 TEXT 同组、同层、方向与间距",
                    source=name, native_reference=[row["owner"],*row["cells"]], location=row["location"],
                    status="determined" if index is None else "candidate")


def table_fields(role,name,rows):
    items={}
    for index in [None,*range(TABLES[role])]:
        key = "/refs/"+role+("/owner" if index is None else f"/cells/{index}")
        options = [_row_field(row,name,index) for row in rows]
        if len(options)==1:
            item, = options
        elif options:
            item = evidence(None,"有多组原生文字，请选整行",source=name,status="conflict",
                            alternatives=options,conflicts=["需确认剖面或层表实例"])
        else:
            item = evidence(None,"补充所在表和层号，核对原图")
        items[key]=item
    return items


def _wall_axes(walls):
    """Two independent, identical local segments support an axis, never a dwelling assignment."""
    lines = []
    for name,doc in walls:
        grouped=defaultdict(list)
        for block,chain,line in _local_lines(doc):
            a,b = sorted(map(tuple,line["v"]))
            if all(type(x) in (int,float) and math.isfinite(x) for x in (*a,*b)):
                grouped[(block,a,b)].append([*chain,line["h"]])
        lines.append(grouped)
    axes = {}
    if len(lines)!=2 or walls[0][1]["sha"]==walls[1][1]["sha"]:
        return axes
    for key in sorted(lines[0].keys() & lines[1].keys()):
        if any(len(g[key])!=1 for g in lines):
            continue
        block,a,b = key
        for i,dim in enumerate("XY"):
            if a[i] == b[i]:
                axes[dim+str(len(axes)+1)] = evidence(
                    a[i],"同名块两源同段直墙，待核两图在该层的适用性",
                    source=[name for name,_ in walls], native_reference=[g[key][0] for g in lines],
                    location=[dim,block,list(a),list(b)])
    return axes


def wall_plans(entries,axes):
    """Materialize a reviewed vertex order. An axis pair denotes its selected midpoint."""
    def axis(token,direction):
        refs=token.split("+")
        require(1<=len(refs)<=2 and len(set(refs))==len(refs) and
                all(k in axes and axes[k]["location"][0]==direction for k in refs),
                "unresolved wall axis or axis direction")
        values = [axes[k]["value"] for k in refs]
        return values[0] if len(values)==1 else sum(values)/2

    plans=defaultdict(list)
    for layout,x,y in entries:
        require(layout and layout.strip()==layout,"invalid layout")
        plans[layout].append([axis(x,"X"),axis(y,"Y")])
    for poly in plans.values():
        require(len(poly)>=3 and len(set(map(tuple,poly)))==len(poly) and
                sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(poly,poly[1:]+poly[:1]))!=0,
                "incomplete dwelling polygon")
    return dict(plans)


def _discover(paths,atlas,floor):
    evidence_by_file, docs, issues = {}, {}, []
    options = {role:[] for role in SOURCES}
    device_drawing=[]
    for p in paths:
        try:
            if p.suffix.lower()==".json":
                doc=load(p)
                if type(doc) is dict and {"root","blocks","sha","errs"}<=doc.keys():
                    if set(doc)!={"root","blocks","file","sha","errs"}:
                        if (doc.get("role") not in ("plan","detail") or doc.get("floor")!=floor
                                or doc.get("unit")!="mm" or any(not doc.get(k) or
                                doc[k]!=atlas["fields"][k]["value"] for k in ("project","revision","building"))):
                            issues.append(p.name+" 墙面来源未与图签及选层绑定")
                            continue
                    if doc["errs"] or not list(_local_lines(doc)):
                        issues.append(p.name+" 缺少可复核同向直墙")
                        continue
                    docs[p.name]=doc
                    if doc.get("role"):
                        options[doc["role"]].append(p.name)
                        continue
                    name=doc["root"]["name"]
                    for role,pat in (("plan","标准层|平面|BZC|PLAN"),("detail","放大|详图|HXFDT|DETAIL")):
                        if re.search(pat,name,re.I):
                            options[role].append(p.name)
            elif p.suffix.lower()==".dxf":
                cache=survey_index()
                key=('layers',p,floor)
                if cache is not None and key in cache:
                    data=cache[key]
                else:
                    with stage("layer_candidates","正在读取图层与标高候选 · "+p.name):
                        data=level_rows(p,floor)
                evidence_by_file[p.name]=data
                layers=data["layers"]
                if any(s["source"]==p.name and s.get("role") in
                       ("动力","配电系统","防雷","照明","消防","弱电","定位","图例")
                       for s in atlas["sheets"]):
                    options["electric"].append(p.name)
                elif layers["device"] and layers["wire"]:
                    device_drawing.append(p.name)
                if data["section"]:
                    options["section"].append(p.name)
        except (KeyError,TypeError,ValueError,IndexError,ArithmeticError):
            issues.append(p.name+" 采集结构不支持或原生记录不完整")
    if not options["electric"]:
        options["electric"]=device_drawing
    # A number next to an isolated grid identifier is not a storey schedule.
    structural={k:v for k,v in evidence_by_file.items() if v["structure"] and
                (v["check"] or k not in options["section"]+options["electric"])}
    check=[k for k,v in structural.items() if v["check"] and v["layers"]["precast"]]
    options["check"]=check or [k for k,v in structural.items() if v["check"]]
    options["structure"]=[k for k in structural if k not in options["check"]] or list(structural)
    return options,evidence_by_file,docs,issues


def _choice(values,reason,source=None,refs=None):
    if len(values)==1:
        value,=values
        return evidence(value,reason,source=source or value,native_reference=refs)
    if values:
        return evidence(None,reason,source=source,status="conflict",alternatives=list(values),
                        conflicts=["多项竞争"],native_reference=refs)
    return evidence(None,reason,source=source)


def pointer(name):
    return name.replace("~","~0").replace("/","~1")


def suggest(paths,files,atlas,selection):
    fields={}
    for k,desc in LABELS.items():
        if k in ("project","snapshot","alias_mm","living_layout","room_search_mm",
                 "neighbour_search_mm","pitch_mm"):
            fields["/settings/"+k]=evidence(None,desc+"须独立登记或工程裁定")
    for k,desc in RULES.items():
        fields["/rules/"+k]=evidence(None,desc+"须提供已选规则来源并核实适用范围")
    options,by_file,docs,issues = _discover(paths,atlas,selection["floor"])
    hashes={row["name"]:row["sha256"] for row in files}
    sources={}
    for role,names in options.items():
        source = _choice(names,SOURCES[role]+"的图签、图层、层表或根块名称候选")
        if source["value"] and sum(source["value"] in choices for choices in options.values())>1:
            source=evidence(None,"同源竞争不同角色",status="conflict",alternatives=names,
                            conflicts=["请核对文件角色"])
        name=sources[role]=source["value"]
        fields[f"/sources/{role}/file"]=source
        fields[f"/sources/{role}/sha256"]=evidence(hashes.get(name),"候选角色对应文件的字节 SHA-256",
                                                  status="determined" if name else None,source=name)
    electric=sources["electric"]
    fields["/settings/dxf"]=evidence(hashes.get(electric),"重引电气采集物摘要",
                                     status="determined" if electric else None,source=electric)
    rows={}
    for role in TABLES:
        name=sources[role]
        rows[role]=by_file[name][role] if name else []
        fields.update(table_fields(role,name,rows[role]))
    for role in ("wire","device"):
        prefixes=by_file.get(electric,{}).get("layers",{}).get(role,{})
        text="插座" if role=="device" else "动力"
        relevant={p:[r for r in hits if text in r[2]] for p,hits in prefixes.items()}
        supported={p:rows for p,rows in relevant.items() if rows} or prefixes
        item=_choice(supported,"实体类型、图层前缀与"+text+"专业文字；其余前缀保留",electric,
                     [lst[0] for lst in supported.values()])
        item["alternatives"].extend(sorted(prefixes.keys()-supported.keys()))
        fields["/settings/layers/"+role]=item
    af=atlas["fields"]
    for k in ("building","revision","project_number"):
        fields["/settings/"+k]=af.get(k) or evidence(None,LABELS[k]+"缺图签")
    fields["/settings/layers/frame"]=af.get("layers",{}).get("frame") or evidence(None,"图框层待核")
    fields["/settings/floor"]=evidence(selection["floor"],"输入选择，不证明适用",
                                       source="--floor",status="confirmed",review_required=False)
    from project_atlas import _level
    standard = [s for s in atlas["sheets"] if s.get("floors",{}).get("standard")
                and not s["floors"]["special"] and s["source"]==electric
                and _level(s,selection["floor"])=="candidate"]
    fields["/settings/standard_floors"]=evidence(
        [selection["floor"]] if standard and all(rows.values()) else None,
        "标准层标题与所选层三表候选，须确认非特殊层及适用范围",source=electric,
        sheet=[s["sheet"] for s in standard])
    for model,parts in af.get("legend",{}).items():
        prefix="/settings/legend/"+pointer(model)+"/"
        for k in ("category","layer","part","kind","text","sample","child","visible","rating","sample_text"):
            if k in parts:
                fields[prefix+k]=parts[k]
            elif k in ("category","layer"):
                fields[prefix+k]=evidence(None,LABELS[k]+"须核对原图与适用条件")
    markers=atlas.get("markers",[])
    fields["/settings/plans"]=evidence(None,"选墙边或成对墙边中线，按户界顺序排列；户型文字仅供定位",
                                       alternatives=markers)
    walls=[(sources[k],docs[sources[k]]) for k in ("plan","detail") if sources[k]]
    axes=_wall_axes(walls)
    return dict(fields=fields,tables=rows,axes=axes,issues=issues)


def project(fields):
    """Projection only. Derive all executable values from the field records."""
    out = dict(sources={},refs={k:dict(cells=[None]*n) for k,n in TABLES.items()},
               settings=dict(layers={},legend={}), rules={})
    for ptr,f in sorted(fields.items()):
        parts=[x.replace("~1","/").replace("~0","~") for x in ptr[1:].split("/")]
        group=out
        for k in parts[:-1]:
            group=group.setdefault(k,{})
        key=parts[-1]
        group[int(key) if isinstance(group,list) else key]=f["value"]
    return out
