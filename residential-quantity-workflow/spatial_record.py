"""Optional design-space record v1. No generation of installed pipe geometry."""
from copy import deepcopy
from decimal import Context, Decimal as D, localcontext
from fractions import Fraction as F
from math import isfinite

from delivery_ledger import digest
from dwelling_inventory import require
from interval_geometry import decimal, segments
from residential_identity import event_ref, floor_id, private_name, text
from route_intervals import key_of
from slab_sources import handle


def _number(n):
    require(type(n) in (str,int,float) and (type(n) is not float or isfinite(n)), "invalid coordinate")
    v = D.from_float(n) if type(n) is float else D(n)
    require(v.is_finite(),"non-finite measure")
    return v


def _pair(x):
    require(type(x) is list and len(x)==2, "expected coordinate pair")
    return x


def _native_source(raw):
    if raw["t"]=="LWPOLYLINE":
        require(("z" not in raw or all(_number(raw["z"])==_number(p[2]) for p in raw["v"]))
                and (len(raw["bulges"])<len(raw["v"]) or _number(raw["bulges"][-1])==0),
                "conflicting plane or final bulge")
    if "raw_codes" not in raw:
        return
    # Only the captured open flat DXF polyline layout is supported here. Group
    # text is rounded; compare serialization, never move or connect the points.
    codes=raw["raw_codes"]
    require(type(codes) is dict and raw["t"]=="LWPOLYLINE" and codes.get("0")==[raw["t"]]
            and all(type(x) is list for x in codes.values())
            and all(k in codes and len(codes[k])==1 and handle(codes[k][0])==handle(raw[name])
                    for k,name in (("5","h"),("330","owner")))
            and codes.get("8",[raw.get("l")])==[raw.get("l")]
            and codes.get("90",[str(len(raw["v"]))])==[str(len(raw["v"]))]
            and len(codes.get("38",[0]))==1 and "42" not in codes
            and all(codes.get(k,[v])==[v] for k,v in {
                "67":"0","410":"Model","60":"0","210":"0","220":"0","230":"1"}.items())
            and codes.get("70",["0"]) in (["0"],["128"])
            and all(_number(b)==0 for b in raw["bulges"])
            and all(_number(p[2])==_number(codes.get("38",[0])[0]) for p in raw["v"]),
            "different DXF source or unsupported raw layout")
    for i,k in enumerate(("10","20")):
        require(len(codes.get(k,[]))==len(raw["v"]) and
                all(abs(_number(x)-_number(p[i]))<=D("1e-9") for x,p in zip(codes[k],raw["v"])),
                "different DXF vertices")


def _frame(s):
    require(set(s)==set("project_id building floor dwelling drawing_id snapshot revision frame parent_path space unit datum".split())
            and s["space"]=="ModelSpace" and digest(s["snapshot"]) and handle(s["frame"]) and s["unit"] in ("mm","m")
            and type(s["parent_path"]) is list
            and len(set(map(handle,s["parent_path"]+[s["frame"]])))==len(s["parent_path"])+1
            and floor_id(s["floor"]) and private_name(s["dwelling"])
            and all(text(x) for k,x in s.items() if k!="parent_path"), "missing frame identity")


def _canonical(scope):
    return dict(scope,frame=handle(scope["frame"]),parent_path=list(map(handle,scope["parent_path"])))


def _registration(s, reg):
    if reg is None:
        return lambda p:list(map(str,p[:2])),1,D(0)
    require(set(reg)=={"source","target","axes","offset_mm","datum_delta_m","proof"}
            and key_of(reg["source"])==key_of(s) and digest(reg["proof"]), "foreign registration")
    target=reg["target"]
    _frame(target)
    require(all(s[k]==target[k] for k in ("project_id","building","floor","dwelling"))
            and target["unit"]=="mm" and any(_canonical(target)[k]!=_canonical(s)[k]
                for k in ("snapshot","frame","parent_path")), "incompatible registration")
    (a,b),(c,d)=([_number(v) for v in _pair(pair)] for pair in _pair(reg["axes"]))
    x,y=map(_number,_pair(reg["offset_mm"]))
    det=a*d-b*c
    require(abs(a*a+b*b-1)<=D("1e-14") and abs(c*c+d*d-1)<=D("1e-14")
            and abs(a*c+b*d)<=D("1e-14"), "non-rigid transformation")
    return (lambda p:[str(a*p[0]+b*p[1]+x),str(c*p[0]+d*p[1]+y)]),(-1 if det<0 else 1),_number(reg["datum_delta_m"])


def _design(s, h, plan, transform, datum):
    require(set(plan)==set("scope route xy_mm top_m steps vertical extras source wire_count".split())
            and digest(plan["source"]) and key_of(plan["scope"])==key_of(s) and handle(plan["route"])==h
            and type(plan["steps"]) is list and type(plan["extras"]) is list,"unbound design path")
    a,b=([_number(n) for n in _pair(point)] for point in _pair(plan["xy_mm"]))
    require(len(a)==len(b)==2 and a!=b, "expected directed distinct XY pair")
    length=sum((v-u)**2 for u,v in zip(a,b)).sqrt()/1000
    start=z=None if plan["top_m"] is None else _number(plan["top_m"])+datum
    legs=[]
    rise=drop=reserve=D(0)
    last=F(0)
    known=True

    def point(t, level):
        pos=[u+decimal(t)*(v-u) for u,v in zip(a,b)]
        return transform(pos)+[None if level is None else str(level)]

    def span(u,v,level):
        if v>u:
            legs.append(dict(kind="plan",a=point(u,level),b=point(v,level),m=str(length*decimal(v-u))))

    for e in plan["steps"]:
        require(z is not None and set(e)=={"interval","from_m","to_m","source"}
                and digest(e["source"]) and z==_number(e["from_m"])+datum, "unbound level")
        require(all(type(x) is str for x in _pair(e["interval"])),"invalid step interval")
        u,v=map(F,e["interval"])
        require(last<u<=v<1, "ambiguous or repeated transition")
        after=_number(e["to_m"])+datum
        span(last,u,z)
        rise+=abs(after-z)
        if u==v:
            legs.append(dict(kind="step",a=point(u,z),b=point(u,after),m=str(abs(after-z))))
        else:
            span(u,v,None)
            known=False
        last,z=v,after
    span(last,F(1),z)
    vert=plan["vertical"]
    if vert is not None:
        i=vert["end"]
        require(start is not None and set(vert)=={"end","device","to_m","source"}
                and digest(vert["source"]) and handle(vert["device"])!=h and type(i) is int and i in (0,1),
                "unbound endpoint")
        high=z if i else start
        low=_number(vert["to_m"])+datum
        drop=high-low
        require(drop>0,"inverted endpoint")
        levels=(high,low) if i else (low,high)
        legs.insert(len(legs) if i else 0,dict(kind="endpoint",a=point(F(i),levels[0]),
                    b=point(F(i),levels[1]),device=vert["device"],m=str(drop)))
    ids=set()
    count=plan["wire_count"]
    require(count is None or type(count) is int and count>0, "invalid count")
    for item in plan["extras"]:
        require(set(item)=={"id","m","source"} and digest(item["source"]) and count and
                event_ref(item["id"]) and item["id"] not in ids and _number(item["m"])>0,
                "unbound or repeated budget item")
        ids.add(item["id"])
        reserve+=_number(item["m"])
    axis=length+drop+rise
    return dict(basis=plan,segments=legs,horizontal_m=str(length),endpoint_m=str(drop),step_m=str(rise),
                located=known and start is not None,geometry_m=str(axis),additive_wire_m=str(reserve),
                physical_pipe=None,wire_m=None if count is None else str(axis*count+reserve))


def recover(request, pin):
    """Original directed WCS geometry plus optional single straight budget reference, never a measured centreline."""
    doc=deepcopy(request)
    require(key_of(doc)==pin and set(doc)=={"version","native","scope","source","registration","design"}
            and digest(doc["source"]) and type(doc["version"]) is int and doc["version"]==1,
            "unsupported sidecar request")
    s,raw=doc["scope"],doc["native"]
    _frame(s)
    h,owner=handle(raw["h"]),handle(raw["owner"])
    reserved=set(map(handle,s["parent_path"]+[s["frame"]]))
    require(h!=owner and not {h,owner}.intersection(reserved)
            and raw.get("storey","L"+s["floor"])=="L"+s["floor"]
            and raw.get("floor_row",s["floor"])==s["floor"] and "structural_floor" not in raw
            and raw.get("sheet",s["drawing_id"])==s["drawing_id"]
            and raw.get("project",s["project_id"])==s["project_id"]
            and all(key_of(raw[k])==key_of(s[k]) for k in s.keys() & raw.keys())
            and all(handle(raw[k])==h for k in ("handle","native_handle") if k in raw)
            and raw.get("dwg_sha256",s["snapshot"])==s["snapshot"], "native identity")
    with localcontext(Context(prec=160)):
        transform,sign,datum=_registration(s,doc["registration"])
        factor=1000 if s["unit"]=="m" else 1
        def xyz(p):
            return transform([decimal(v)*factor for v in p[:2]])+[str(decimal(p[2])*factor)]
        geo=segments(raw)
        _native_source(raw)
        original=[]
        for g in geo:
            leg=dict(a=xyz(g.a),b=xyz(g.b),m=str(g.length*factor/1000))
            if g.sweep:
                leg.update(center_mm=transform([decimal(v)*factor for v in g.center[:2]]),
                           sweep=sign*g.sweep,radius_mm=str(decimal(g.radius2).sqrt()*factor))
            original.append(leg)
        design=None
        if doc["design"] is not None:
            require(len(geo)==1 and not geo[0].sweep and geo[0].a[2]==geo[0].b[2],
                    "cannot replace turns, arc or existing vertical")
            vertical=doc["design"]["vertical"]
            require(vertical is None or handle(vertical["device"]) not in reserved|{owner},"invalid device role")
            design=_design(s,h,doc["design"],transform,datum)
        canon=_canonical(s)
        return dict(version=1,id=key_of([canon,owner,h]),scope=s,source=doc["source"],basis=pin,
                    native=raw,original_segments=original,registration=doc["registration"],
                    native_m=str(sum(g.length for g in geo)*factor/1000),design=design,
                    units=dict(original="model mm, z not elevation",design="xy mm, z relative m"),
                    installed_axis=None,outside_diameter=None,formal=None,procurement=None)

def occupancy(scope, movements, proofs, links, pin):
    """Reconcile explicit pipe-to-bundle links on already reviewed atomic axes."""
    from delivery_ledger import audit
    scope,rows,groups,links=deepcopy((scope,movements,proofs,links))
    require(all(type(v) is list for v in (rows,groups,links)) and
            key_of([scope,rows,groups,links])==pin, "unbound occupancy")
    ledger=audit(scope,rows,pins=list(map(key_of,rows+groups)),groups=groups)
    pipes={x["physical"]:x for x in ledger["events"] if x["stock"]=="pipe"}
    bundles={key_of(x):x for x in ledger["events"] if x["stock"] in ("wire","cable") and x["kind"]!="reserve"}
    result={k:dict(pipe=p,occupants=[]) for k,p in pipes.items()}
    for claim in links:
        require(set(claim)=={"pipe","bundle","source"} and digest(claim["source"])
                and claim["pipe"] in pipes and claim["bundle"] in bundles,"unknown or repeated link")
        p=pipes[claim["pipe"]]
        b=bundles.pop(claim["bundle"])
        require(b["axis"]==p["axis"] and b["kind"]==p["kind"] and D(b["m"])==D(p["m"]),
                "unrelated path")
        def identity(event):
            return sorted(map(handle,event["owner"].split("+")))
        for member in [p,*p.get("shared",[])]:
            if identity(member)==identity(b):
                require(sorted(map(F,b["interval"]))==sorted(map(F,member["interval"])),
                        "bundle outside assigned interval")
        result[claim["pipe"]]["occupants"].append(dict(bundle=b,evidence=claim["source"]))
    return dict(review=pin,pipes=result,unassigned=list(bundles.values()),installed=None,formal=None)
