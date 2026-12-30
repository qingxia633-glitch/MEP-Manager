"""Read-only, drawing-first ModelSpace review. See REVIEW-CAD.md.

Geometry, including gap grouping, conveys no engineering admission.
"""
from collections import Counter, defaultdict
from itertools import combinations, pairwise
import hashlib
import json
import math
from pathlib import Path
import re

import contacts as ct
from cad_capture import _bounds, _inside, _model, _polygon_markers, _sheets, area, wire_area
from cad_dxf import Drawing, first, normal, num, point
from socket_budget import digest, key_of, require


def _drawing(path, pin):
    require(path.is_file() and not path.is_symlink() and digest(pin), "原图未锁定")
    db = Drawing(path, pin)
    db.pin = pin
    db.model_paths = {}
    db.layers = {first(r, 2): r for r in db.raw.values() if first(r, 0) == "LAYER"}
    # Grouped codes alone cannot locate a sparse bulge. Recover original vertex order.
    sparse = {h for h,r in db.raw.items() if first(r,0) == "LWPOLYLINE" and
              "42" in r and len(r["42"]) != len(r.get("10",[]))}
    if sparse:
        data = path.read_bytes()
        require(hashlib.sha256(data).hexdigest() == pin, "图纸在采集时改变")
        pairs = iter(data.splitlines())
        active = False
        for key,val in zip(pairs,pairs,strict=True):
            code = key.strip()
            if code == b"0":
                active = False
            elif code == b"5" and val.strip().decode("ascii") in sparse:
                raw = db.raw[val.strip().decode("ascii")]
                raw["42"] = []
                active = True
            elif active and code == b"10":
                raw["42"].append("0")
            elif active and code == b"42":
                require(raw["42"] and raw["42"][-1] == "0", "凸度位置冲突")
                raw["42"][-1] = val.strip().decode("ascii")
    return db


def _world(p, steps):
    return ct.vector(ct._geometry._transform(p, steps)) if steps else ct.vector(p)


def _arc(c, radius, start, sweep):
    require(math.isfinite(radius) and radius > 0 and 0 < abs(sweep) <= math.tau, "无效弧")
    n = max(2, math.ceil(abs(sweep)*16/math.pi))
    return [[c[0]+radius*math.cos(start+sweep*i/n),
             c[1]+radius*math.sin(start+sweep*i/n), c[2]] for i in range(n+1)]


def _path(db, h, steps):
    """WCS vertices, display points and exact circular lengths in model millimetres."""
    r = db.raw[h]
    kind = first(r,0)
    require(normal(r) == [0,0,1], "未解析对象平面")
    def factor():
        require(all(abs(s["scale"][0]) == abs(s["scale"][1]) for s in steps), "不等比弧")
        return math.prod(abs(s["scale"][0]) for s in steps)

    if kind in ("ARC","CIRCLE"):
        c, radius = point(r), num(r,40)
        start = math.radians(num(r,50))
        sweep = math.tau if kind == "CIRCLE" else math.radians((num(r,51)-num(r,50))%360)
        pts = [_world(p,steps) for p in _arc(c,radius,start,sweep)]
        return [pts[0],pts[-1]], pts, None, [radius*factor()*sweep], kind=="CIRCLE"

    closed = False
    if kind == "LINE":
        require(all(str(k) in r for k in (10,20,11,21)), "缺失线端")
        pts = [point(r),point(r,11)]
        bulges = [0,0]
    elif kind == "POLYLINE":
        require(not int(first(r,70,0)) & ~129 and not num(r,75), "拟合或三维多段线")
        vertices = [db.raw[v] for v in db.members(h,"VERTEX")]
        require(all(not num(v,70) and "10" in v and "20" in v for v in vertices), "多段线顶点待核")
        pts = [[num(v,10),num(v,20),num(r,30)] for v in vertices]
        bulges = [num(v,42) for v in vertices]
        closed = bool(int(first(r,70,0)) & 1)
    else:
        pts = [[float(x),float(y),num(r,38)] for x,y in zip(r["10"],r["20"],strict=True)]
        if kind == "LWPOLYLINE":
            require(len(pts)==int(first(r,90)) and not int(first(r,70,0)) & ~129, "多段线顶点错误")
            closed = bool(int(first(r,70,0)) & 1)
        bulges = list(map(float,r.get("42",[0]*len(pts))))
    require(len(pts)>=2 and len(pts)==len(bulges) and all(map(math.isfinite,bulges)), "未解析顶点或凸度")
    vertices = [_world(p,steps) for p in pts]
    lengths, display = [], [vertices[0]]
    for j in range(len(pts) if closed else len(pts)-1):
        k = (j+1)%len(pts)
        a,b,u = pts[j],pts[k],bulges[j]
        if u:
            dx,dy = b[0]-a[0], b[1]-a[1]
            shift = (1-u*u)/(4*u)
            center = [(a[0]+b[0])/2-dy*shift,(a[1]+b[1])/2+dx*shift,a[2]]
            radius = math.hypot(dx,dy)*(1+u*u)/(4*abs(u))
            start = math.atan2(a[1]-center[1],a[0]-center[0])
            sweep = 4*math.atan(u)
            display.extend(_world(p,steps) for p in _arc(center,radius,start,sweep)[1:-1])
            lengths.append(radius*factor()*abs(sweep))
        else:
            lengths.append(math.dist(vertices[j][:2],vertices[k][:2]))
        display.append(vertices[k])
    return vertices, display, bulges if any(bulges) else None, lengths, closed


def _intersects(points, box):
    x,y = zip(*(p[:2] for p in points))
    return max(x)>=box[0] and max(y)>=box[1] and min(x)<=box[2] and min(y)<=box[3]


def _layer_name(layer):
    return re.split(r"[|$]",layer)[-1].upper()


def _wire(layer):
    return bool(re.search(r"(?:^|[-_.])WIRE(?:[-_.]|$)", _layer_name(layer)))


def _colour(index):
    """Display palette, not a plot style. Preserve raw index as well as the RGB estimate."""
    import colorsys
    if 10 <= index < 250:
        hue, shade = divmod(index-10,10)
        rgb = colorsys.hsv_to_rgb(hue/24, .5 if shade%2 else 1, [255,165,127,76,38][shade//2])
        return "#" + "".join(f"{int(x):02x}" for x in rgb)
    if 250 <= index <= 255:
        return "#" + ("333333 505050 696969 828282 bebebe ffffff".split()[index-250])
    return ["", "#ff0000", "#ffff00", "#00ff00", "#00ffff", "#0000ff", "#ff00ff",
            "#ffffff", "#808080", "#c0c0c0"][index] if 1 <= index <= 9 else None


def _pen(row, rec, parent, layer, inactive):
    rec = rec or {}
    aci = int(first(row,62,256))
    source = row if "420" in row or aci != 256 else rec
    index = abs(int(first(source,62,7)))
    rgb = f"#{int(first(source,420))&0xffffff:06x}" if "420" in source else (
        parent.get("rgb", "#ffffff") if index==0 else _colour(index))
    kind = first(row,6,"BYLAYER")
    if kind.upper()=="BYBLOCK":
        kind = parent.get("type","CONTINUOUS")
    if kind.upper()=="BYLAYER":
        kind = first(rec,6,"CONTINUOUS")
    weight = int(first(row,370,-1))
    return dict(rgb=rgb,aci=aci,layer=layer,type=kind,off=bool(inactive),
                weight=parent.get("weight",-3) if weight==-2 else int(first(rec,370,-3))
                if weight==-1 else weight, true_colour="420" in source)


def _collect(db, v, box, plans, xrefs):
    origin = v["origin"]
    def local(p):
        return [p[0]-origin[0], p[1]-origin[1]]
    scope = [v[k] for k in ("project","floor","building","snapshot","sheet","frame","origin","dxf")]
    issues, symbols = Counter(), {}
    count = 0

    def trace(src,h,steps,path,layer,parent_off,parent):
        nonlocal count
        count += 1
        require(count < 500000, "单图框展开过多")
        r = src.raw[h]
        kind = first(r,0)
        name = first(r,8,"0")
        if name != "0":
            layer = name
        rec = src.layers.get(layer)
        inactive = parent_off or bool(num(r,60)) or (rec is not None and
                    (num(rec,62)<0 or bool(int(first(rec,70,0))&1)))
        pen = _pen(r,rec,parent or {},layer,inactive)
        full = [*path,h]
        if kind in ("BLOCK","ENDBLK","SEQEND","ATTDEF","VERTEX","LAYOUT","DICTIONARY","SORTENTSTABLE"):
            return
        if kind == "INSERT":
            p = _world(point(r),steps)
            definition = src.definition(h)
            block, = src.members(definition,"BLOCK")
            flags = int(first(src.raw[block],70,0))
            require(len(steps)<ct.MAX_DEPTH and (src.pin,definition) not in
                    [(s["file"],s["definition"]) for s in steps], "循环或过深块")
            step = src.transform(h) | {"file":src.pin}
            child = src
            if flags & 12:
                mode = "覆盖" if flags&8 else "附着"
                step["xref"] = mode
                target = xrefs.get((src.pin,definition))
                if not target or (flags&8 and src is not db):
                    issues["外参"+mode+"未展开 "+h] += 1
                    return
                child = target
                require(child.header["$INSUNITS"]==src.header["$INSUNITS"]=="4", "外参单位未核")
                step["target"] = child.pin
                definition = child.model
            if _inside(p,box) and _layer_name(name).startswith("EQUIP") and not inactive:
                device = "/".join(full)
                v["devices"].append(dict(id=device, uid=key_of([scope,full,step]), handle=h,
                        local=local(p), native=p, area=area(local(p),plans), model=_model(src,h), layer=layer))
                if not steps and child is src:
                    try:
                        symbols[device] = list(src.geometry(h))
                    except (ValueError, KeyError, ArithmeticError):
                        issues["设备图符接触未核 "+device] += 1
                else:
                    issues["嵌套设备接触待核"] += 1
            for k in src.members(h,"ATTRIB"):
                if not int(first(src.raw[k],70,0))&1:
                    visit(src,k,steps,full,layer,inactive,pen)
            for k in (child.entities if child is not src else src.ch[definition]):
                visit(child,k,steps+[step],full+[definition],layer,inactive,pen)
            return
        if kind in ("TEXT","MTEXT","ATTRIB","ACAD_PROXY_ENTITY"):
            if kind=="ACAD_PROXY_ENTITY":
                if h not in src.decoded:
                    issues["代理对象无法定位"] += 1
                    return
                _, text, pos, tips = src.decoded[h]
                p = _world(pos+[0],steps)
                if tips and _inside(p,box):
                    v["references"].append(dict(handle=h,path=full,kind="引线",local=[local(p)]+
                                          [local(_world(q+[0],steps)) for q in tips]))
            else:
                text = "".join(r.get("3",[]))+first(r,1)
                p = _world(point(r),steps)
            if _inside(p,box) and not inactive and text:
                height = num(r,40,0)*math.prod(abs(s["scale"][1]) for s in steps)
                angle = num(r,50)+math.degrees(sum(s["rotation"] for s in steps))
                v["texts"].append([*local(p),text,height or 150,angle])
                v["text_paths"].append(full)
                v["text_pens"].append(pen)
            return
        if kind not in ("LINE","LWPOLYLINE","POLYLINE","ARC","CIRCLE","LEADER"):
            if "10" in r and _inside(_world(point(r),steps),box):
                issues["未展开 "+kind] += 1
            return

        # Model-space geometry does not depend on the crop. Never share transformed insert paths.
        cache = getattr(src,'model_paths',None) if not steps else None
        if cache is None:
            shape = _path(src,h,steps)
        else:
            if h not in cache:
                cache[h] = _path(src,h,steps)
            shape = cache[h]
        native, display, bulge, lengths, closed = shape
        if not _intersects(display,box):
            return
        if inactive:
            issues["图层关闭或冻结，图形未展示"] += 1
        if rec is None:
            issues["缺图层定义 "+layer] += 1
        points = [local(p) for p in display]
        if _wire(layer) and kind not in ("LEADER","CIRCLE") and v["kind"]=="平面":
            curved = bool(bulge) or kind=="ARC"
            usable = all(_inside(p,box) for p in display) and not inactive and not closed and \
                     min(lengths)>0 and len({p[2] for p in native})==1 and rec is not None
            if not usable:
                issues["线路跨框、隐藏、闭合或几何待核 "+h] += 1
            line_id = key_of([scope,src.pin,steps,full,native,bulge,lengths,closed])
            v["lines"].append(dict(id=line_id,pen=pen,edge="/".join(full),sheet=v["sheet"],handle=h,
                    owner=src.owner(h),parent=path,steps=steps,layer=layer,kind=kind,local=points,
                    linetype=first(r,6,first(rec or {},6,"BYLAYER")),bulge=bulge,native=native,
                    area=wire_area(points,plans,curved),length=math.fsum(lengths)/1000,
                    segments_mm=lengths,curved=curved,usable=usable,closed=closed,
                    contacts=[[],[]],contact_evidence=[],group=line_id,branch=line_id,
                    xdata={k:arr for k,arr in r.items() if int(k)>=1000}))
        elif not inactive:
            v["strokes"].append(points)
            v["layers"].append(layer)
            v["pens"].append(pen)
            if kind=="LEADER" or (closed and layer=="0" and not steps):
                v["references"].append(dict(handle=h,path=full,kind=kind,local=points,length=math.fsum(lengths)/1000))

    def visit(src,h,steps,path,layer,inactive,parent=None):
        try:
            trace(src,h,steps,path,layer,inactive,parent)
        except (KeyError, ValueError, ArithmeticError, IndexError) as exc:
            issues["图元未解析 "+str(exc)[:50]] += 1
            if len(v["unresolved"])<100:
                v["unresolved"].append([*path,h])

    for h in db.entities:
        r = db.raw[h]
        # Test full bounds of model paths and qualify INSERTs by native anchor.
        if first(r,0)=="INSERT" and not _inside(point(r),box):
            continue
        visit(db,h,[],[],"0",False)
    for line in v["lines"]:
        for end,p in enumerate((line["native"][0],line["native"][-1])):
            for device,pieces in symbols.items():
                for piece in pieces:
                    try:
                        error = Drawing.distance(p,piece)
                    except (ValueError, ArithmeticError):
                        issues["设备接触精度不足"] += 1
                        continue
                    if error<=ct.CONTACT_EPSILON:
                        line["contacts"][end].append(device)
                        line["contact_evidence"].append(dict(end=end,device=device,path=piece[0],error=error))
            line["contacts"][end] = sorted(set(line["contacts"][end]))
    v["issues"] = [f"{why} × {n}" for why,n in issues.items()]

def _delta(a,b):
    return b[0]-a[0], b[1]-a[1]


def _cross(u,v):
    return u[0]*v[1]-u[1]*v[0]


def _distance(p,a,b):
    u = _delta(a,b)
    t = sum(x*y for x,y in zip(u,_delta(a,p))) / max(1e-20,sum(x*x for x in u))
    return math.dist(p,[x+max(0,min(t,1))*y for x,y in zip(a,u)])


def _group(lines,pairs,field):
    parent = {l["id"]:l["id"] for l in lines}
    def root(h):
        while parent[h]!=h:
            h = parent[h]
        return h
    for x,y in pairs:
        parent[root(x)] = root(y)
    components = defaultdict(list)
    for l in lines:
        components[root(l["id"])].append(l)
    for members in components.values():
        uid = key_of([field,sorted(l["id"] for l in members)])
        areas = {l["area"] for l in members} - {"boundary"}
        for l in members:
            l[field] = uid
            if field=="branch":
                l["branch_area"] = next(iter(areas)) if len(areas)==1 else "boundary"


def _connect(v):
    """Open, opposing, co-linear ends and a unique finite crossing. No electrical union."""
    lines = v["lines"]
    eps = ct.CONTACT_EPSILON
    ports, spans = [], []
    for l in lines:
        q = l["local"]
        spans.extend((l,a,b) for a,b in pairwise(q))
        for end,p in enumerate((q[0],q[-1])):
            ports.append((l,end,p,_delta(q[1] if end==0 else q[-2],p)))
    candidates, joins = [], []
    for (x,i,p,u),(y,j,q,w) in combinations(ports,2):
        length = math.dist(p,q)
        if x is y or length>4*v["scale"] or x["layer"]!=y["layer"]:
            continue
        if not (x["usable"] and y["usable"]) or x["parent"]!=y["parent"]:
            continue
        if x["native"][-i][2]!=y["native"][-j][2] or x["linetype"]!=y["linetype"]:
            continue
        tag = x["xdata"].get("1000")
        if tag != y["xdata"].get("1000"):
            continue
        occupied = x["contacts"][i] or y["contacts"][j]
        if length<=eps:
            if not occupied and not any(l not in (x,y) and _distance(p,a,b)<=eps for l,a,b in spans):
                joins.append((x["id"],y["id"]))
            continue
        d = _delta(p,q)
        if x["curved"] or y["curved"] or any(abs(_cross(direction,d))>1e-5*math.hypot(*direction)*length
              or sum(a*b for a,b in zip(direction,d))*sign<=0 for direction,sign in ((u,1),(w,-1))):
            continue
        hits = []
        for l,a,b in spans:
            if l is x or l is y:
                continue
            if min(_distance(p,a,b),_distance(q,a,b),_distance(a,p,q),_distance(b,p,q))<=eps:
                occupied = True
            z = _delta(a,b)
            den = _cross(d,z)
            if den:
                offset = _delta(p,a)
                t,s = _cross(offset,z)/den,_cross(offset,d)/den
                if 0<t<1 and 0<s<1:
                    hits.append((l,t))
        if any(_distance(dev["local"],p,q)<=length/2 for dev in v["devices"]):
            occupied = True
        ok = (not occupied and x["area"]==y["area"]!="boundary" and len(hits)==1
              and not hits[0][0]["curved"] and hits[0][0]["usable"] and abs(hits[0][1]-.5)<.02)
        candidates.append((x,i,y,j,hits,length,ok))
    used = Counter((l["id"],end) for x,i,y,j,_,_,_ in candidates for l,end in ((x,i),(y,j)))
    pairs = []
    for x,i,y,j,hits,length,ok in candidates:
        independent = any(other_ok and a["layer"]==x["layer"] and abs(width-length)<length*.02
                          and (a is not x or b is not y) for a,_,b,_,_,width,other_ok in candidates)
        confirmed = ok and independent and used[x["id"],i]==used[y["id"],j]==1
        source = sorted([[x["id"],i],[y["id"],j]])
        if confirmed:
            pairs.append((x["id"],y["id"]))
        v["gaps"].append(dict(id=key_of(["gap",source]),edges=[x["edge"],y["edge"]],ends=[i,j],
              length=length/1000, cross=hits[0][0]["edge"] if len(hits)==1 else None,
              status="confirmed" if confirmed else "pending",
              reason="同图重复避让、同户共线开放端、单一居中横穿，仅核图" if confirmed
              else "缺少同图对照、唯一横穿或端口存在竞争，待核"))
    _group(lines,pairs,"group")
    _group(lines,joins+pairs,"branch")
    groups = {l["edge"]:l["group"] for l in lines}
    for g in v["gaps"]:
        g["group"] = groups[g["edges"][0]] if g["status"]=="confirmed" else None

def _frame(db, *, sheet, frame, box, origin, scale, plans, title="", kind="平面",
           project=None, building=None, floor=None, snapshot=None, xrefs=None):
    require(type(scale) in (int,float) and 0 < scale < math.inf and len(origin)==2 and
            all(math.isfinite(v) for v in (*box,*origin)), "图纸比例或坐标待核")
    v = dict(sheet=sheet, frame=frame, origin=origin, scale=scale, title=title, kind=kind,
             snapshot=snapshot, project=project, building=building, floor=floor, dxf=db.pin, bounds=box,
             strokes=[], texts=[], lines=[], references=[], devices=[], gaps=[], rooms=[], markers=[],
             layers=[], pens=[], text_pens=[], text_paths=[], unresolved=[])
    _collect(db,v,box,plans,xrefs or {})
    _connect(v)
    return v


def inspect_frame(path, pin, *, xrefs=None, **frame):
    """Diagnostic frame with caller-selected view. Only explicit pinned Xrefs may be read."""
    db = _drawing(Path(path),pin)
    require(db.header["$INSUNITS"]=="4", "模型单位须为毫米")
    refs = {k:_drawing(Path(p),sha) for k,(p,sha) in (xrefs or {}).items()}
    return _frame(db,xrefs=refs,**frame)



def _architectural_parts(doc):
    """Only registered, visible straight walls and opening outlines, in local mm."""
    result = {}
    def walk(obj,path,offset=None):
        require(len(path)<ct.MAX_DEPTH and obj["h"] not in path, "建筑底图嵌套冲突")
        if not (obj["visible"] and obj["base"]==[0,0] and obj["r"]==0):
            return
        if obj["s"]==[-1,1] and offset is None and obj["p"][1]==0:
            offset = obj["p"][0]
        elif obj["s"]!=[1,1] or path and obj["p"]!=[0,0]:
            return
        chain = path+[obj["h"]]
        for member in doc["blocks"][obj["name"]]["items"]:
            if not member["visible"]:
                continue
            if member["t"]=="INSERT" and member["name"] in doc["blocks"]:
                walk(member,chain,offset)
            layer = _layer_name(member["l"])
            if layer not in ("A-WALL","A-WIND","A-DOOR") or member["t"] not in ("LINE","LWPOLYLINE"):
                continue
            raw = member["v"]
            if any(len(p) not in (2,3) or len(p)==3 and p[2] or not all(map(math.isfinite,p)) for p in raw):
                continue
            pts = tuple((x if offset is None else offset-x,y) for x,y,*_ in raw)
            if member.get("closed"):
                pts += pts[:1]
            result[(obj["name"],layer,pts,offset)] = chain+[member["h"]]
    require(not doc["errs"] and digest(doc["sha"]), "建筑采集未通过")
    walk(doc["root"],[])
    return result


def _architecture(inputs,sources):
    drawings = []
    roots = []
    for k in ("plan","detail"):
        name = sources[k]["file"]
        require(re.fullmatch(r"[\w-]+\.json",name,re.I), "建筑图来源不明")
        path = Path(inputs)/name
        require(path.is_file() and not path.is_symlink(), "建筑图缺件")
        payload = path.read_bytes()
        require(hashlib.sha256(payload).hexdigest()==sources[k]["sha256"], "建筑图版本变更")
        doc = json.loads(payload)
        roots.append(doc["sha"])
        drawings.append(_architectural_parts(doc))
    require(roots[0]!=roots[1], "建筑来源重复")
    a,b = drawings
    common = [k for k in a if k in b]
    require(common, "建筑图定位冲突")
    return dict(sha=roots, paths=[[a[k],b[k]] for k in common]), common


def _mirror(db,underlay,architecture):
    """A shared native block reflected horizontally. Require independent registration."""
    offsets = {(name,offset) for name,_,_,offset in architecture if offset is not None}
    pairs = []
    def walk(h,path):
        parent = db.definition(h)
        require(len(path)<2*ct.MAX_DEPTH and parent not in path,"底图循环")
        members = db.members(parent,"INSERT")
        for child in members:
            name = first(db.raw[child],2)
            if name not in db.defs:
                continue
            try:
                transform = db.transform(child)
            except ValueError:
                continue
            if transform["base"]!=[0,0,0] or transform["rotation"]!=0:
                continue
            if transform["scale"]==[1,1,1] and transform["insertion"]==[0,0,0]:
                walk(child,[*path,h,parent])
                continue
            dx,y,z = transform["insertion"]
            if ((name,dx) not in offsets or transform["scale"]!=[-1,1,1] or y or z):
                continue
            for source in members:
                if db.definition(source)!=db.definition(child):
                    continue
                ref = db.transform(source)
                if (ref["insertion"]==ref["base"]==[0,0,0] and ref["rotation"]==0 and
                        ref["scale"]==[1,1,1]):
                    pairs.append(dict(axis=dx/2,offset=dx,source=[*path,h,parent,source,db.definition(source)],
                                      target=[*path,h,parent,child,db.definition(child)],name=name))
    walk(underlay,[])
    return pairs[0] if len(pairs)==1 else None

def scan(inputs, book):
    """Reacquire the registered project. No mapping or quantity paths are consumed."""
    def read(name):
        p = Path(book)/name
        require(p.is_file() and not p.is_symlink(), "缺少图纸登记")
        return json.loads(p.read_bytes())
    index = read("source_index.json")
    scope = read("space.json")["scope"]
    require(all(scope[k]==index[k] for k in ("snapshot","project","dxf","dwelling")) and
            scope["space"]=="ModelSpace" and scope["unit"]=="mm" and digest(scope["snapshot"]),
            "图纸登记与当前项目不一致")
    db = _drawing(Path(inputs)/"E.dxf",scope["dxf"])
    layer = first(db.raw[scope["frame"]],8)
    sheets = _sheets(db, {"layers":{"frame":layer}})
    require(sheets==index["sheets"] and scope["frame"]==sheets[scope["sheet"]]["frame"] and
            all((s["attrs"]["子项名称"],s["attrs"]["版本"],s["attrs"]["单位"])==
                (scope["building"],scope["revision"],"mm") for s in sheets.values()),
            "图框、版次、楼栋或单位冲突")
    plans = index["plans"]
    views = []
    issues = ["仅检查已登记模型空间平面和配电系统图，框外插入、布局、未展开对象及未载入图层待核"]
    try:
        registry, architecture = _architecture(inputs,read("runtime.json")["sources"])
    except (OSError,ValueError,KeyError,TypeError):
        registry,architecture = None,[]
        issues.append("建筑墙体或门窗采集不全，未叠加建筑参照")
    targets = set(index["apartment_markers"])
    require(targets == {s for s,f in sheets.items() if f["attrs"]["图名"].startswith(("标准层","户内"))},
            "登记平面缺失")
    for sheet,s in sheets.items():
        plan = sheet in targets
        if not plan and s["category"]!="配电系统":
            continue
        if not s["boundary"]:
            issues.append(sheet+" 图框不完整")
            continue
        box = _bounds(s["boundary"])
        attrs = s["attrs"]
        title = attrs["图名"]
        markers, rooms = [], []
        if plan:
            underlay, = {m["path"][0] for m in index["apartment_markers"][sheet]}
            transform = db.transform(underlay)
            origin = transform["insertion"][:2]
            require(underlay in db.entities and _inside(origin,box) and transform["scale"]==[1,1,1]
                    and transform["base"]==[0,0,0] and transform["rotation"]==0, "底图变换未核")
            if sheet==scope["sheet"]:
                require(origin==scope["origin"] and underlay==scope["underlay"], "底图登记冲突")
            markers,rooms = _polygon_markers(db,underlay,plans)
            require(markers==index["apartment_markers"][sheet], "户型标记冲突")
        else:
            origin = list(box[:2])
        ratio = re.fullmatch(r"1[:：](\d+(?:\.\d+)?)",attrs["比例"])
        if plan and not ratio:
            issues.append(sheet+" 比例不明，断口待核")
        view = _frame(db,sheet=sheet,frame=s["frame"],box=box,origin=origin,
                      scale=float(ratio[1]) if ratio else 1,plans=plans,title=title,
                      kind="平面" if plan else "系统",
                      **{k:scope[k] for k in ("project","floor","building","snapshot")})
        view["markers"] = [m for m in markers if _inside([a+b for a,b in zip(m["local"],origin)],box)]
        view["rooms"] = [dict(name=m["value"],local=m["local"][:2],area=m["area"],path=m["path"])
                         for m in rooms if _inside([a+b for a,b in zip(m["local"],origin)],box)]
        view["mirror"] = _mirror(db,underlay,architecture) if plan and architecture else None
        if plan and architecture:
            view["architecture_start"] = len(view["strokes"])
            for _,layer,pts,_ in architecture:
                view["strokes"].append([list(p) for p in pts])
                view["layers"].append("建筑参照/"+layer)
                view["pens"].append(dict(layer="建筑参照/"+layer, rgb=None, reference=True))
            view["issues"].append("墙体、门窗含建筑双图一致直段参照，未解析门扇弧")
        views.append(view)
        issues.extend(sheet+" "+s for s in view["issues"])
    return dict(views=views,snapshot=scope["snapshot"],dxf=db.pin,issues=issues,plans=plans,
                architecture=registry,complete=False,formal=None)


def audit(view, mapped_ids):
    """Return disconnected omissions. Duplicate or foreign mappings are invalid."""
    objects = {l["id"]:l for l in view["lines"]}
    ids = list(mapped_ids)
    require(len(objects)==len(view["lines"]) and len(ids)==len(set(ids))
            and set(ids)<=objects.keys(), "图线映射重复或跨图")
    missing = defaultdict(list)
    for uid in sorted(objects.keys()-set(ids)):
        missing[objects[uid]["branch"]].append(uid)
    return list(missing.values())
