"""Build candidate household observations from a pinned electrical DXF.

A repeated model-space underlay supplies the translation, not service
authorization. Configuration contains project dialect and search polygons;
no circuit, device identifier, previously calculated row or installation count.
"""
from collections import Counter
from itertools import pairwise
import math
import re
from time import perf_counter

import contacts as ct
from cad_dxf import Drawing, first, num, point, vertices
from equipment_schedule import inventory
from power_schedule import _system
from socket_budget import digest, key_of, require


def category(title):
    for word, kind in (("图例","图例"),("说明","说明"),("配电系统","配电系统"),
                       ("定位","定位"),("梁平法","梁"),("配筋","板"),("板图","板"),
                       ("照明","照明"),("动力","动力"),("弱电","弱电"),("消防","消防"),
                       ("大样","大样"),("建筑","建筑"),("目录","目录")):
        if word in title:
            return kind
    return "其他"


def area(p,plans):
    """Classify an insertion, never extend its membership to adjacent devices."""
    x,y = p[:2]
    matches = []
    for layout,poly in plans.items():
        require(len(poly)>=3,"missing extent")
        inside = False
        for (a,b),(c,d) in pairwise(poly+poly[:1]):
            if min(a,c)<=x<=max(a,c) and min(b,d)<=y<=max(b,d) and (x-a)*(d-b)==(y-b)*(c-a):
                return "boundary"
            if (b>y)!=(d>y) and x<a+(c-a)*(y-b)/(d-b):
                inside = not inside
        if inside:
            matches.append(layout)
    require(len(matches)<=1,"overlapping dwelling extents")
    return matches[0] if matches else "boundary"



def wire_area(path,plans,curved=False):
    """Reject touches and excursions across concavities, including internal segments."""
    if curved:
        return "boundary"
    labels = {area(p,plans) for p in path}
    if len(labels)!=1 or "boundary" in labels:
        return "boundary"
    def side(a,b,c):
        return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    for a,b in pairwise(path):
        for poly in plans.values():
            for c,d in pairwise(poly+poly[:1]):
                if (all(max(min(a[i],b[i]),min(c[i],d[i]))<=min(max(a[i],b[i]),max(c[i],d[i]))
                        for i in (0,1)) and side(a,b,c)*side(a,b,d)<=0 and side(c,d,a)*side(c,d,b)<=0):
                    return "boundary"
    return next(iter(labels))


def _bounds(boundary):
    x,y = zip(*(p[:2] for p in boundary))
    return min(x),min(y),max(x),max(y)


def _inside(p,box):
    a,b,c,d = box
    return a<=p[0]<=c and b<=p[1]<=d


def _sheets(db,cfg):
    """Match the visible border corner to a unique title INSERT, not a nearby label."""
    raw = db.raw
    frames = {}
    borders = []
    for h in db.entities:
        r = raw[h]
        if first(r,0)!="INSERT" or first(r,8)!=cfg["layers"]["frame"]:
            continue
        fields = db.attributes(h)
        tags = {a["k"]:a["v"] for a in fields}
        if "图号" in tags:
            for k in ("图号","图名","版本","单位","子项名称","比例"):
                require(sum(a["k"]==k for a in fields)==1 and tags[k],"ambiguous title")
            from installation_evidence import normalized, SCOPE_FIELDS
            keys = [normalized(a["k"]) for a in fields]
            for k in ("工程编号", "专业", *SCOPE_FIELDS):
                require(keys.count(k)<=1,"competing title attributes")
            require(tags["图号"] not in frames,"ambiguous sheet")
            frames[tags["图号"]] = dict(frame=h,attrs=tags,category=category(tags["图名"]))
            continue
        for nested in db.members(db.definition(h),"INSERT"):
            for k in db.members(db.definition(nested),"LWPOLYLINE"):
                rect = raw[k]
                if first(rect,90)!="4" or not (int(first(rect,70,0))&1) or any(map(float,rect.get("42",()))):
                    continue
                corners = [ct.vector(ct._geometry._transform(p,[db.transform(h),db.transform(nested)]))
                           for p in vertices(rect)]
                if len({v[0] for v in corners})==len({v[1] for v in corners})==2 and len(set(map(tuple,corners)))==4:
                    borders.append(([h,nested,k],corners))
    used = set()
    for s in frames.values():
        target = point(raw[s["frame"]])
        matches = [(path,b) for path,b in borders if any(math.dist(p,target)<=ct.CONTACT_EPSILON for p in b)]
        # A title strip sometimes shares two corners with its enclosing frame.
        matches = [(path,b) for path,b in matches
                   if all(path[0]==other[0] and all(_inside(p,_bounds(b)) for p in vertices)
                          for other,vertices in matches)]
        if len(matches)!=1:
            s.update(inner=None,boundary=None)
            db.issues.add((s["frame"],"unresolved_border"))
            continue
        path,b = matches[0]
        require(path[0] not in used,"reused border")
        used.add(path[0])
        s.update(inner=path,boundary=b)
    return frames


def _model(db,h):
    v = db.tags(h)
    visible = v.get("$TEXT$")
    cells = [db.tags(k) for k in db.members(db.definition(h),"INSERT")]
    tags = [t.get("$TEXT$") for t in cells if t.get("$TEXT$")]
    return "DD" if visible=="DD" else v.get("A") or (tags[0] if len(tags)==1 else "?")


def _polygon_markers(db,underlay,plans):
    """Actual nested apartment markers, path-qualified even on mirrored floors."""
    paths, rooms = [], []
    def walk(defn,steps,parent):
        require(defn not in parent and len(steps)<ct.MAX_DEPTH,"cyclic underlay")
        for h in db.ch[defn]:
            if h in db.decoded and first(db.raw[h],91) in ("526","537") and not num(db.raw[h],60):
                _,text,p,_ = db.decoded[h]
                local = ct.vector(ct._geometry._transform(p+[0],steps))
                rooms.append(dict(path=[*parent,defn,h],local=local,value=text,area=area(local,plans)))
        for k in db.members(defn,"INSERT"):
            child = db.definition(k)
            for a in db.attributes(k):
                if a["k"]=="DPT.TYP." and a["flags"]=="0":
                    local = ct.vector(ct._geometry._transform(point(db.raw[a["h"]]),steps))
                    paths.append(dict(path=[*parent,defn,k,a["h"]],local=local,value=a["v"],area=area(local,plans)))
            if db.members(child,"INSERT") or db.members(child,"ACAD_PROXY_ENTITY"):
                try:
                    step = db.transform(k)
                except ValueError:
                    db.issues.add((k,"unresolved_underlay_transform"))
                    continue
                walk(child,[*steps,step],[*parent,defn,k])
    walk(db.definition(underlay),[],[underlay])
    assigned = [p for p in paths if p["area"]!="boundary"]
    require(Counter(p["area"] for p in assigned)==Counter(plans.keys())
            and all(p["area"]==p["value"] for p in assigned),"unconfirmed apartment marker")
    return paths,rooms


def _hits(parts,p):
    result = []
    for h,records in parts.items():
        for rec in records:
            err = Drawing.distance(p,rec)
            if err<=ct.CONTACT_EPSILON:
                result.append(dict(device=h,path=rec[0],error=err))
    return result


def symbol_hits(capture,sheet,point_xyz):
    """Physical point vs displayed geometry. Output contains no ports or grants."""
    return _hits(capture["_symbols"][sheet],ct.vector(point_xyz))


def _view(db,s,cfg,bg):
    a = s["attrs"]
    r = db.raw
    u = point(r[bg])[:2]
    box = _bounds(s["boundary"])
    require(db.transform(bg)["rotation"]==0 and db.transform(bg)["scale"]==[1,1,1]
            and db.transform(bg)["base"]==[0,0,0],"unconfirmed shared underlay transform")
    def local(pt):
        return [x-y for x,y in zip(pt,u)]
    scope = dict(project=cfg["project"],building=a["子项名称"],floor=cfg["floor"],revision=a["版本"],
                 sheet=a["图号"],frame=s["frame"],unit=a["单位"],snapshot=cfg["snapshot"],space="ModelSpace",
                 underlay=bg,origin=u,inner=s["inner"],boundary=s["boundary"],parent=[],layout="joint",
                 panel=None,panel_ref=None,dxf=cfg["dxf"])
    devices, wires, arrows, pieces, geometry = [],[],[],[],{}
    layers = cfg["layers"]
    for h in db.entities:
        obj = r[h]
        t = first(obj,0)
        if h in db.decoded:
            _,text,p,tips = db.decoded[h]
            if _inside(p,box) and len(tips)==1 and re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]*",text):
                arrows.append(dict(h=h,tip=tips[0]+[0],label=text))
            continue
        layer = first(obj,8)
        name = layer.split("$")[-1]
        equip = t=="INSERT" and name.startswith(layers["device"])
        wire = name.startswith(layers["wire"])
        if not (equip or wire):
            continue
        identity = dict(h=h,owner=db.owner(h),layer=layer,xd={k:v for k,v in obj.items() if int(k)>=1000})
        if equip:
            p = point(obj)
            if not _inside(p,box):
                continue
            model = _model(db,h)
            nested = [[k,db.definition(k),db.attributes(k)] for k in db.members(db.definition(h),"INSERT")]
            rule = cfg["legend"].get(model,{})
            kind = rule.get("kind","other")
            devices.append(dict(**identity,p=p,definition=db.definition(h),attributes=db.attributes(h),
                         area=area(local(p),cfg["plans"]),local=local(p),tag=db.tags(h).get("A",""),
                         kind=kind,transform=db.transform(h),nested=nested,installation_z=None))
            geometry[h] = list(db.geometry(h))
        elif wire and t in ("LWPOLYLINE","LINE"):
            v = vertices(obj)
            if not any(_inside(p,box) for p in v):
                continue
            require(all(_inside(p,box) for p in v),"path crosses frame")
            require(not int(first(obj,70,0))&1,"closed wire")
            pv = list(map(local,v))
            bulge = obj.get("42") if any(map(float,obj.get("42",[]))) else None
            wires.append(dict(**identity,area=wire_area(pv,cfg["plans"],bulge),v=v,local=pv,bulge=bulge))
        elif wire and _inside(point(obj),box):
            pieces.append([h,t])
    hits = [dict(edge=w["h"],end=i,at=p,**m) for w in wires
            for i,p in enumerate((w["v"][0],w["v"][-1])) for m in _hits(geometry,p)]
    return dict(scope=scope,devices=devices,wires=wires,hits=hits,arrows=arrows,rows=[],other=pieces),geometry


def _legend(db,sheets,cfg):
    """Resolve attribute / visible sample / co-row text. Repeated names are allowed."""
    from project_legend import restriction
    from installation_evidence import relevant, instructions
    samples = {}
    for sheet,s in sheets.items():
        if s["category"]!="图例" or not s["boundary"]:
            continue
        box = _bounds(s["boundary"])
        text = {h:(t.strip(),p) for h,(_,t,p,_) in db.decoded.items()
                if db.owner(h)==db.model and _inside(p,box) and not num(db.raw[h],60)}
        inserts = {h:point(db.raw[h]) for h in db.entities if first(db.raw[h],0)=="INSERT"
                   and _inside(point(db.raw[h]),box) and cfg["layers"]["device"] in first(db.raw[h],8)}
        ordinary={}
        exclusions=[p for t,p in text.values() if restriction(instructions(t))]
        for k in db.entities:
            entity=db.raw[k]
            if (first(entity,0) in ("TEXT","MTEXT") and not num(entity,60)
                    and _inside(point(entity),box)):
                raw="".join(entity.get("3",[]))+first(entity,1)
                if restriction(instructions(raw)):
                    exclusions.append(point(entity))
                if relevant(raw):
                    ordinary[k]=(raw,point(entity)[:2])
        for model,rule in cfg["legend"].items():
            for h,(label,(x,y)) in text.items():
                if label!=rule.get("text"):
                    continue
                symbols = [k for k,(u,v,_) in inserts.items() if 0<x-u<1700 and abs(v-y)<440
                           and db.tags(k).get("A")==rule.get("sample",rule.get("child"))
                           and db.tags(k).get("$TEXT$")==rule.get("sample_text",rule.get("visible"))]
                rating = [k for k,(t,(u,v)) in text.items() if t==rule.get("rating")
                          and 0<u-x<6000 and abs(v-y)<150]
                height = [k for k,(t,(u,v)) in text.items() if 10000<u-x<18000 and abs(v-y)<150
                          and re.fullmatch(r"底边距地[0-9]+(?:\.[0-9]+)?[m米]安装",t)]
                if not symbols or ("rating" in rule and not rating):
                    continue
                require(not any(0<=pos[0]-x<18000 and abs(pos[1]-y)<150 for pos in exclusions),
                        "restricted legend row requires separate review")
                require(model not in samples and len(symbols)==1 and len(rating)<=1 and len(height)<=1,
                        "competing legend row")
                notes=[[k,t,[u,v],[]] for cells in (text,ordinary) for k,(t,(u,v)) in cells.items()
                       if k!=h and k not in height and 0<=u-x<18000 and abs(v-y)<150 and relevant(t)]
                samples[model] = dict(notes=notes,sheet=sheet,symbol=symbols[0],attrs=db.attributes(symbols[0]),
                                 label=db.decoded[h],rating=[db.decoded[k] for k in rating],
                                 installation=[db.decoded[k] for k in height],
                                 height="底边"+text[height[0]][0][4:-3] if height else None)
    return samples


def _cards(db,views,location,cfg,legend):
    cards = []
    for d in views[location]["devices"]:
        if d["area"] not in (cfg["layout"],"boundary"):
            continue
        h = d["h"]
        model = _model(db,h)
        rule = cfg["legend"].get(model)
        sample = legend.get(model,{})
        if rule:
            require(d["layer"].endswith("-"+rule["layer"]),"model and layer disagree")
            if "child" in rule:
                require(len(d["nested"])==1 and db.tags(d["nested"][0][0]).get("A")==rule["child"]
                        and db.tags(d["nested"][0][0]).get("$TEXT$")==rule.get("visible"),
                        "conflicting nested symbol")
            require("text" not in rule or sample,"unresolved legend")
        else:
            db.issues.add((h,"uncatalogued_locator_symbol"))
            rule = {"category":"图符候选（仅原生标识）"}
        aliases = [dict(view=n,h=t["h"]) for n,v in views.items() if n!=location
                   for t in v["devices"] if t["area"]==d["area"] and model!="?"
                   and t["layer"].split("$")[-1]==d["layer"].split("$")[-1]
                   and math.dist(d["local"],t["local"])<=cfg["alias_mm"] and _model(db,t["h"])==model]
        cards.append(dict(id=h,native=key_of(d),category=rule["category"],model=model,
                     height=sample.get("height"),installation=None,room=None,system=None,circuit=None,
                     part=rule.get("part"),legend=key_of([rule,sample,d["attributes"],d["nested"]]),
                     contract=None,aliases=aliases))
    return cards


def _installation_pointers(db,views,geometry):
    from installation_evidence import box_supply, relevant
    by_sheet = {}
    for h,(_,text,p,tips) in db.decoded.items():
        if not tips or db.owner(h)!=db.model or num(db.raw[h],60) or not relevant(text):
            continue
        if box_supply(text) and len(tips)>1:
            continue
        for sheet,v in views.items():
            if not _inside(p,_bounds(v["scope"]["boundary"])):
                continue
            for tip in tips:
                ids = {m["device"] for m in _hits(geometry[sheet],tip+[0])}
                ids.update(d["h"] for d in v["devices"] if math.dist(d["p"][:2],tip)<=ct.CONTACT_EPSILON)
                for device in ids:
                    by_sheet.setdefault(sheet,{}).setdefault(device,[]).append(
                        dict(h=h,text=text,tip=tip,unique=len(ids)==len(tips)==1))
    return by_sheet


def _panel(db,views,geometry,location,power,standard,cfg):
    """The standard-plan arrow must land on or within a closed panel outline."""
    ref, = [d for d in views[standard]["devices"] if d["kind"]=="panel" and d["area"]==cfg["layout"]]
    panels = [ref["h"]]
    for target in (location,power):
        candidate, = [d for d in views[target]["devices"] if d["kind"]=="panel" and d["area"]==cfg["layout"]]
        signature = lambda q: (q["tag"],first(db.raw[q["h"]],2).split("$")[-1],q["transform"]["rotation"])
        require(signature(candidate)==signature(ref) and math.dist(candidate["local"],ref["local"])<=cfg["alias_mm"],
                "panel projection not reconciled")
        panels.append(candidate["h"])
    links = []
    parts = geometry[standard][ref["h"]]
    outline = {}
    for path,kind,segment in parts:
        if kind=="line" and first(db.raw[path[-1]],0) in ("POLYLINE","LWPOLYLINE"):
            outline.setdefault(tuple(path),[]).append(segment)
    for h,(_,label,p,tips) in db.decoded.items():
        if db.owner(h)!=db.model or num(db.raw[h],60) or len(tips)!=1 or not _inside(
                p,_bounds(views[standard]["scope"]["boundary"])):
            continue
        for path,lines in outline.items():
            # Some open symbols explicitly trace the first edge twice.
            if len(lines)==5 and lines[-1]==lines[0]:
                lines=lines[:4]
            if len(lines)!=4:
                continue
            poly = [a[:2] for a,b in lines]
            if (all(a[1]==b[1] or a[0]==b[0] for a,b in lines)
                    and all(seg[1]==nxt[0] for seg,nxt in pairwise(lines+lines[:1]))
                    and len(set(map(tuple,poly)))==4 and _inside(tips[0],_bounds(poly))):
                links.append(dict(views=[standard,location,power],panels=panels,member=list(path),
                                  annotation=h,panel=label,tip=tips[0]))
    require(len(links)==1,"panel name missing or competing")
    return links[0]


def schedule(db,sheets,layout,panel):
    """One uniquely labelled ModelSpace table. Row windows use the native text height."""
    r = db.raw
    candidates = [(s,k,h) for k,s in sheets.items() if s["category"]=="配电系统" and s["boundary"]
                  for h in db.entities if first(r[h],0)=="TEXT" and first(r[h],1)==panel
                  and _inside(point(r[h]),_bounds(s["boundary"]))]
    require(len(candidates)==1,"unresolved diagram")
    s,sheet,head = candidates[0]
    x,y,_ = point(r[head])
    step = num(r[head],40)
    bounds = _bounds(s["boundary"])
    require(step>0,"invalid heading")
    cells,labels = [],[]
    for h in db.entities:
        o = r[h]
        kind = first(o,0)
        if kind not in ("TEXT","INSERT") or not _inside(point(o),bounds):
            continue
        a,b,_ = point(o)
        if not (0<a-x<60*step and 0<y-b<40*step):
            continue
        if kind=="TEXT":
            value = first(o,1)
            cells.append((value,[h],a,b))
            if re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]*",value):
                labels.append((b,a,h,value))
        else:
            for child in db.members(db.definition(h),"TEXT"):
                p,q,_ = ct.vector(ct._geometry._transform(point(r[child]),[db.transform(h)]))
                cells.append((first(r[child],1),[h,db.definition(h),child],p,q))
    rows = []
    for y,x,h,label in sorted(labels,reverse=True):
        size = num(r[h],40)
        traces = {}
        for text,path,p,q in cells:
            if abs(q-y)<size/2 and abs(p-x)<30*size:
                require(text not in traces,"repeated row text")
                traces[text]=path
        breaker, = [name for name in traces if name.startswith(("RCB","MCB"))]
        purpose, = [name for name in traces if re.search("[一-龥]",name)]
        spec = [re.fullmatch(r"([A-Z]+)-([1-9][0-9]*)x([0-9.]+)-([A-Z]+[0-9]+)-WC(?:\s+(CC|FC))?",v)
                for v in traces.keys()-{label,breaker,purpose,"L.N.PE","CC","FC"}]
        require(not spec or len(spec)==1 and spec[0],"unsupported material text")
        pipe = count = model = section = method = None
        if spec:
            model,n,section,pipe,method = spec[0].groups()
            count = int(n)
            if not method:
                method, = traces.keys() & {"CC","FC"}
        source = key_of([head,r[head],{k:r[k] for ref in traces.values() for k in ref}])
        rows.append(dict(label=label,h=h,layout=layout,panel=panel,frame=s["frame"],sheet=sheet,
                    breaker=breaker,use="socket" if purpose in ("普通插座","普通插座+弱电箱电源") else purpose,purpose=purpose,
                    traces=traces,source=source,panel_h=head,n=count,model=model,size=section,
                    pipe=pipe,laying=method+"/WC" if method else None))
    _system(r,rows,layout,db.model)
    return rows


def capture(path,config):
    """Single household, independent of previously delivered requests or results."""
    cfg = config
    layout = cfg["layout"]
    require(layout in cfg["plans"] and type(cfg["standard_floors"]) is list
            and all(isinstance(v,str) and v for v in cfg["standard_floors"])
            and cfg["floor"] in cfg["standard_floors"]
            and digest(cfg["snapshot"]) and digest(cfg["dxf"])
            and type(cfg["alias_mm"]) in (int,float) and 0<cfg["alias_mm"]<math.inf,
            "unbound layout, level or source")
    start = perf_counter()
    db = Drawing(path,cfg["dxf"])
    require(not any(issue=="foreign_layout_text" for _,issue in db.issues),"ambiguous text layout")
    parsed = perf_counter()
    sheets = _sheets(db,cfg)
    require(sheets and all((a["子项名称"],a["工程编号"],a["版本"],a["单位"])==
            (cfg["building"],cfg["project_number"],cfg["revision"],"mm")
            for a in (s["attrs"] for s in sheets.values())),"unsupported project, revision or unit")
    targets = {n:f for n,f in sheets.items() if f["attrs"]["图名"].startswith(("户内","标准层"))}
    def sheet(role,category):
        n, = [n for n,f in targets.items() if f["category"]==category and f["attrs"]["图名"].startswith(role)]
        return n
    location,power,standard = sheet("户内","定位"),sheet("户内","动力"),sheet("标准层","动力")
    inserts = {h:point(db.raw[h]) for h in db.entities if first(db.raw[h],0)=="INSERT"}
    refs = {n:[h for h,p in inserts.items() if _inside(p,_bounds(s["boundary"]))]
            for n,s in targets.items()}
    shared = set.intersection(*[{db.definition(h) for h in ref} for ref in refs.values()])
    common, = [k for k in shared if db.members(k,"INSERT")]
    views,geometry,markers,rooms = {},{},{},{}
    indexed = perf_counter()
    for n,ref in refs.items():
        bg, = [h for h in ref if db.definition(h)==common]
        markers[n],rooms[n] = _polygon_markers(db,bg,cfg["plans"])
        views[n],geometry[n] = _view(db,targets[n],cfg,bg)
    extracted = perf_counter()
    legend = _legend(db,sheets,cfg)
    # Keep the existing application signature. Piece evidence is independently
    # reconstructed from the pinned DXF at survey, application and replay.
    notes = {k:v.pop("notes") for k,v in legend.items()}
    cards = _cards(db,views,location,cfg,legend)
    for k,v in legend.items():
        v["notes"] = notes[k]
    dwelling = cfg["floor"]+"F-"+layout
    inv = dict(views=list(views.values()),location=location,layout=layout,dwelling=dwelling,cards=cards)
    inventory(inv,key_of(inv))
    matched = perf_counter()
    panel = _panel(db,views,geometry,location,power,standard,cfg)
    rows = schedule(db,sheets,layout,panel["panel"])
    index = dict(sheets=sheets,rooms=rooms,apartment_markers=markers,plans=cfg["plans"],
                 pointers=_installation_pointers(db,views,geometry),alias_mm=cfg["alias_mm"],
                 legend=legend,panel_link=panel,scope=key_of(cfg),header=db.header,
                 entities=db.counts,omitted_model=db.omitted,issues=sorted(db.issues),
                 layouts=[dict(id=h,name=r["1"][-1],record=db.owner(h),active=db.owner(h)==db.model)
                          for h,r in db.raw.items() if first(r,0)=="LAYOUT"],
                 project=cfg["project"],snapshot=cfg["snapshot"],dxf=cfg["dxf"],
                 dwelling=dwelling,installation=None,service=None)
    timings = dict(read_parse=parsed-start,sheets=indexed-parsed,views=extracted-indexed,
                   inventory=matched-extracted,schedule=perf_counter()-matched)
    return dict(raw=db.raw,decoded=db.decoded,sheets=sheets,views=views,inventory=inv,
                location=location,power=power,cards=cards,rows=rows,index=index,timings=timings,
                owner=db.model,dwelling=dwelling,_symbols=geometry)
