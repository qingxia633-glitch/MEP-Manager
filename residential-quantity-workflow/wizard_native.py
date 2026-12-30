"""Rebuild a selected household from visible native records. See WIZARD.md."""
from itertools import pairwise
import math
import re

from cad_capture import _polygon_markers, wire_area
from wizard_units import drawing
from cad_dxf import first, num, point, vertices
from contacts import CONTACT_EPSILON as EPS, residual
from project_atlas import _contains, classify, _level
from project_legend import material, symbols
from project_registration import _matrix, _inverse, _apply, register
from socket_budget import require


def one(values, title):
    values = list(values)
    require(len(values)==1, f"{title}需唯一，当前找到 {len(values)} 项")
    return values[0]


def role(sheet):
    roles, floors = sheet["roles"], sheet["floors"]
    matches = [r for r in ("定位","图例","动力") if r in roles]
    if "系统" in sheet["types"] and re.search("配电|回路",sheet["normalized"]):
        matches.append("系统")
    if len(matches)!=1:
        return None
    if matches==["动力"] and (floors["special"] or floors["standard"] or
                              floors["levels"] or floors["ranges"]):
        return "楼层"
    return matches[0]


def accepts_floor(text, floor):
    return _level(dict(classify(text),floor=None),floor)=="candidate"


def position(p, rect):
    if len(rect)>4:
        from cad_capture import area
        if any(residual(p[:2],[a,b])[0]<=EPS for a,b in pairwise(rect+rect[:1])):
            return "boundary"
        return "inside" if area(p,{"inside":rect})=="inside" else "outside"
    for x,low,high in zip(p[:2],map(min,*rect),map(max,*rect)):
        if x<low-EPS or x>high+EPS:
            return "outside"
    if any(min(abs(x-lo),abs(x-hi))<=EPS for x,lo,hi in
           zip(p[:2],map(min,*rect),map(max,*rect))):
        return "boundary"
    return "inside"


def hit(tip, lines):
    hits = [i for i,line in enumerate(lines)
            if any(residual(tip, [a[:2],b[:2]])[0]<=EPS for a,b in pairwise(line["world"]))]
    return hits[0] if len(hits)==1 else None


def _rect(r):
    poly = [p[:2] for p in vertices(r)]
    require(first(r,70)=="1" and not num(r,38) and not any(map(float,r.get("42",[])))
            and len(poly)==4 and len(set(map(tuple,poly)))==4
            and all(a[0]==b[0] or a[1]==b[1] for a,b in pairwise(poly+poly[:1])),
            "户界须为同面闭合直角矩形")
    return poly


def _view(db,sheet,selection,handles,*,walls=None):
    inserts = [h for h in handles if first(db.raw[h],0)=="INSERT"]
    candidates = []
    for h in inserts:
        definition = db.definition(h)
        if not db.members(definition,"INSERT"):
            continue
        markers,rooms = _polygon_markers(db,h,{})
        for marker in markers:
            if marker["value"]==selection["layout"]:
                candidates.append((h,definition,marker,markers,rooms))
    h,definition,marker,markers,rooms = one(candidates,sheet["sheet"]+"户型标记及底图")
    tr = db.transform(h)
    require(abs(tr["scale"][0])==abs(tr["scale"][1])==1 and
            tr["base"][2]==tr["insertion"][2]==0,"底图比例或平面未核实")
    frame = {k:sheet[k] for k in ("source","sheet","sha256","revision","project",
                                 "project_number","discipline","unit")}
    frame.update(selection,**tr,instance=h)
    if hasattr(db,"native_cm"):
        frame.update(source_unit=sheet["unit"],unit="mm")
    if walls:
        from wizard_walls import outlines
        rects=outlines(db,definition,walls)
    else:
        rects = {k:_rect(db.raw[k]) for k in db.members(definition,"LWPOLYLINE")
                 if re.search(r"(?:^|[-_$])户界$",first(db.raw[k],8))}
    k,poly = one(((k,p) for k,p in rects.items() if position(marker["local"],p)=="inside"),
                 "包含所选标记的显式户界")
    require(len([m for m in markers if position(m["local"],poly)!="outside"])==1 and
            all(_contains(sheet["frame"]["boundary"],_apply(_matrix(frame),v)) for v in poly),
            "户界存在多户或超出图框")
    for other in rects.values():
        if other is not poly:
            require(any(max(min(a),min(b))>=min(max(a),max(b))
                        for a,b in zip(zip(*poly),zip(*other))),"存在重叠户界")
    devices=[]
    inverse = _inverse(_matrix(frame))
    for sym in symbols(db,sheet,inserts):
        local = _apply(inverse,sym["location"])
        state = position(local,poly)
        if state!="outside":
            devices.append(dict(sym,local=local,state=state,
                                definition=db.definition(sym["native_reference"][-1])))
    return dict(frame=frame,marker=marker,polygon=poly,boundary=[db.model,h,definition,k],
                rooms=[m for m in rooms if position(m["local"],poly)=="inside"],devices=devices)


def _align(db,views,axes,*,perimeter=None):
    base = views["定位"]
    block = base["frame"]["definition"]
    common = perimeter or []
    for h in ([] if perimeter else db.members(block,"LWPOLYLINE")):
        r = db.raw[h]
        if not re.search("WALL|墙",first(r,8),re.I) or first(r,70,"0")!="0" or any(map(float,r.get("42",[]))):
            continue
        pts = sorted(vertices(r))
        if not all(position(p,base["polygon"])=="inside" for p in pts):
            continue
        for key,axis in axes.items():
            if pts==axis["location"][2:]:
                common.append(dict(path=[block,h],axis=key,witness=axis))
    require(len(common)>=2 and len({c["axis"] for c in common})==len(common),
            "两份墙图与底图未提供至少两条独立同段直墙")
    controls = [dict(path=[*base["boundary"][2:],str(i)],local=p) for i,p in enumerate(base["polygon"])]
    transforms = {}
    for name in ("动力","楼层"):
        view = views[name]
        reg = register(base["frame"],[view["frame"]],controls)
        require(reg["status"]=="candidate" and base["boundary"][2:]==view["boundary"][2:]
                and base["marker"]["path"][1:]==view["marker"]["path"][1:],"三图底图或户型身份不一致")
        transforms[name]=reg
    devices=[]
    for sym in base["devices"]:
        if sym["state"]!="inside":
            continue
        aliases={}
        for name in (("动力",) if perimeter else ("动力","楼层")):
            target = one((v for v in views[name]["devices"] if v["state"]=="inside"
                          and v["signature"]==sym["signature"] and v["definition"]==sym["definition"]
                          and v["layer"]==sym["layer"] and math.dist(sym["local"],v["local"])<=EPS),
                         sym["model"]+" 在"+name+"图的同位图符")
            aliases[name]=target
        supports=[c["axis"] for c in common if residual(sym["local"],[
            p[:2] for p in c["witness"]["location"][2:]])[0]<=EPS]
        devices.append(dict(sym,aliases=aliases,axes=supports,installation=None,physical_port=None))
        if perimeter:
            devices[-1]["perimeter"]=[c["axis"] for c in common]
    for name in (("动力",) if perimeter else ("动力","楼层")):
        require(devices and len(devices)==len({tuple(v["aliases"][name]["native_reference"]) for v in devices})
                ==sum(v["state"]=="inside" for v in views[name]["devices"]),"设备视图有竞争或缺失")
    return devices,common,transforms


def _lines(db,view,handles,prefix,issues):
    lines = []
    inverse = _inverse(_matrix(view["frame"]))
    for h in handles:
        r = db.raw[h]
        if not first(r,8).split("$")[-1].startswith(prefix):
            continue
        if first(r,0) not in ("LINE","LWPOLYLINE") or int(first(r,70,0)) or any(map(float,r.get("42",[]))):
            issues.append("线路图层含未支持的图形 "+h)
            continue
        pts = vertices(r)
        require(len(pts)>1 and all(a!=b for a,b in pairwise(pts)) and all(p[2]==0 for p in pts),
                "线路存在零长度或非平面区段")
        local = [_apply(inverse,p) for p in pts]
        if any(position(p,view["polygon"])=="boundary" for p in local) or wire_area(
                local,{"selected":view["polygon"]})!="selected":
            issues.append("临界或户外线路未纳入 "+h)
            continue
        lines.append(dict(native_reference=[db.model,h],world=pts,local=local,layer=first(r,8),
                          sheet=view["frame"]["sheet"],leaders=[],circuit=None,pipe_axis=None))
    require(lines,"户内未找到动力线")
    return lines


def _notes(db,handles):
    return [dict(native_reference=[db.model,h],text=first(db.raw[h],1),location=point(db.raw[h]))
            for h in handles if first(db.raw[h],0)=="TEXT"]


def _schedule(db,notes,handles,sheets,selection,devices,lines,issues):
    scope=re.escape(selection["layout"])
    pattern=(rf"户型\s*{scope}\s+户配电箱\s*(\S+)\s+系统图见\s*"
             +re.escape(sheets["系统"]["sheet"])+r"\s+图例见\s*"+re.escape(sheets["图例"]["sheet"]))
    links={}
    names=set()
    for view in ("定位","动力","楼层"):
        refs=[n for n in notes[view] if re.search(rf"户型\s*{scope}\s+户配电箱",n["text"])]
        links[view]=one(refs,view+"图所选户的户箱与系统、图例索引")
        match=re.fullmatch(pattern,links[view]["text"])
        require(match,"户箱、系统或图例图号不一致")
        names.add(match[1])
    panel = one(names,"三图户箱名称")
    system=notes["系统"]
    heading=links["系统"]=one((n for n in system if n["text"]==panel),"系统图户箱标题")
    back=one((n for n in system if re.match(rf"{scope}\s*户\s*回路表",n["text"])),"系统图反向索引")
    require(re.fullmatch(rf"{scope}\s*户\s*回路表\s*对应\s*"+re.escape(sheets["动力"]["sheet"]),
                         back["text"]),"系统图反向索引与动力图不符")
    arrows = [(h,db.decoded[h][3]) for h in handles["楼层"]
              if h in db.decoded and db.decoded[h][1]==panel]
    arrow,tips = one(arrows,"楼层图户箱指向")
    tip = one(tips,"户箱引线端点")
    box=one((d for d in devices if math.dist(d["aliases"]["楼层"]["location"][:2],tip)<=EPS),
            "引线所指的户内配电箱")
    require(box.get("category")=="配电箱","户箱标记与图例不符")
    links.update(arrow=[db.model,arrow],reverse=back,panel=panel,device=box["native_reference"])
    rows={}
    for item in system:
        label=item["text"]
        if label==panel or not re.fullmatch(r"[A-Z]{1,4}[1-9][0-9]*",label):
            continue
        height=num(db.raw[item["native_reference"][-1]],40)
        y=item["location"][1]
        cells=sorted((n for n in system if abs(n["location"][1]-y)<height/2),
                     key=lambda n:n["location"][0])
        require(label not in rows and y<heading["location"][1] and len(cells)>1 and
                sum(bool(re.match("RCB|MCB",n["text"])) for n in cells)==1 and
                sum(bool(re.fullmatch(r"[A-Z]{1,4}[1-9][0-9]*",n["text"])) for n in cells)==1,
                "系统回路行缺失或存在竞争 "+label)
        rows[label]=dict(label=label,sheet=sheets["系统"]["sheet"],panel=panel,cells=cells,
                         material=material(" ".join(n["text"] for n in cells)),eligible=False)
    require(rows,"系统图缺少回路行")
    for h in handles["动力"]:
        if h not in db.decoded:
            continue
        _,text,base,tips=db.decoded[h]
        if not tips:
            continue
        index=hit(tips[0],lines) if len(tips)==1 else None
        if index is None:
            issues.append("引线无唯一落点 "+text)
        else:
            lines[index]["leaders"].append(dict(native_reference=[db.model,h],text=text,base=base,tip=tips[0]))
    for line in lines:
        labels=[l["text"] for l in line["leaders"]]
        if len(labels)==1 and labels[0] in rows:
            line["circuit"]=labels[0]
        else:
            issues.append("线路无唯一回路引线 "+line["native_reference"][-1])
    for row in rows.values():
        if row["material"]["uncertain"] or not all(row["material"][k] for k in ("wires","conduits")):
            issues.append(row["label"]+" 系统行规格或作用范围待核")
    return links,list(rows.values())


def _legend(devices,table,issues):
    selected={}
    for d in devices:
        model=d["model"]
        matches=[row for row in table if any(sample["tags"]==d["signature"] for sample in row["samples"])]
        d["legend_candidates"]=matches
        d["category"]=None
        if len(matches)==1 and matches[0]["status"]=="candidate":
            row=matches[0]
            d["category"]=row["parsed"]["semantic"]["entity"]
            if d["child"] and d["child"]!=row["text"]:
                issues.append(model+" 子块属性“"+d["child"]+"”与图例“"+row["text"]+"”并列待核")
            if re.search("候选|备用|预留|取消",row["text"]+row["parsed"]["design_note"]):
                issues.append(model+" "+row["text"]+"，施工用途待核")
            candidate=dict(text=row["text"],category=d["category"],layer=d["layer"],
                           source=row["native_reference"],mounting=row["mounting_cells"])
            require(model not in selected or selected[model]==candidate,"同型号图例存在多种解释")
            selected[model]=candidate
        if not d["category"]:
            issues.append(model+" 图例缺失或存在竞争")
    return selected


def observe(root,draft,sheets,*,devices_only=False,wall_review=False):
    p=draft["project"]
    source=p["sources"]["electric"]
    db=drawing(root/source["file"],source["sha256"])
    from wizard_evidence import survey_fields,wall_identities
    survey_fields(db)
    wall_identities(root,p["sources"])
    require(not db.issues,"存在未解代理、编码或布局问题")
    handles={}
    notes={}
    selection=draft["selection"]
    for name,sheet in sheets.items():
        require(sheet["space"]==db.model,"非模型空间图签")
        boundary=sheet["frame"]["boundary"]
        handles[name]=[]
        for h in db.entities:
            r=db.raw[h]
            if h in db.decoded:
                pos=db.decoded[h][2]
            elif first(r,0) in ("INSERT","TEXT","LINE","LWPOLYLINE"):
                pos=point(r)
            else:
                continue
            if _contains(boundary,pos):
                handles[name].append(h)
        notes[name]=_notes(db,handles[name])
        for n in notes[name]:
            if n["text"].startswith(sheet["title"]):
                suffix=n["text"][len(sheet["title"]):].strip()
                if suffix:
                    require(accepts_floor(suffix,selection["floor"]),"标题附注楼层与选择冲突")
    require(len(set().union(*handles.values()))==sum(map(len,handles.values())),"图幅对象重复归属")
    if wall_review:
        from wizard_walls import reviewed_symbols
        return reviewed_symbols(db,draft,sheets,handles,notes)
    views={k:_view(db,sheets[k],selection,handles[k]) for k in ("定位","动力","楼层")}
    devices,walls,registration=_align(db,views,draft["axes"])
    issues = ["边界图符未计入 "+v["model"] for v in views["定位"]["devices"] if v["state"]=="boundary"]
    if devices_only:
        issues.append("线路图层、原始归属或前缀未核实，仅调查独立设备")
        lines=[]
    else:
        lines=_lines(db,views["动力"],handles["动力"],p["settings"]["layers"]["wire"],issues)
    legend=_legend(devices,[r for r in draft["atlas"]["legend"] if
                    r["source"]==source["file"] and r["sheet"]==sheets["图例"]["sheet"]],issues)
    links,rows=_schedule(db,notes,handles,sheets,selection,devices,lines,issues)
    issues.extend(n["text"] for n in notes["动力"] if re.search("共用|交叉|断口|留白|取消|变更|待确认",n["text"]))
    return dict(views=views,walls=walls,registration=registration,sheets=sheets,notes=notes,
                devices=devices,lines=lines,legend=legend,panel=links,rows=rows,issues=issues)
