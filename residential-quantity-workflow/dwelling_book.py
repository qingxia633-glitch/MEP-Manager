"""Read-only dwelling observation index. Nothing here decides physical continuity."""
from collections import defaultdict
from fractions import Fraction
from copy import deepcopy
from decimal import Decimal as D, Context, localcontext
import math
import re

from contacts import CONTACT_EPSILON, residual, vector
from delivery_ledger import digest
from dwelling_inventory import require
from route_intervals import key_of
from slab_sources import handle


def _text(value):
    return type(value) is str and value and value.strip()==value


def _point(v):
    require(type(v) is list and len(v)==3,"missing native vector")
    return vector(v)


def _key(h):
    require(type(h) is str and h==handle(h) and h!="0","expected canonical handle")
    return h


def _index(entities,occupied):
    index={}
    require(type(entities) is list,"missing observations")
    for entity in entities:
        h=_key(entity["h"])
        require(h not in occupied,"native identity collision")
        index[h]=entity
        occupied.add(h)
    return index


def _end(p):
    return tuple(D(str(n)) for n in p)


def index_view(request,pin):
    """One pinned model-space view. Both arrow and endpoint indices are many-to-many."""
    q=deepcopy(request)
    s=q["scope"]
    require(key_of(q)==pin and s["unit"]=="mm" and digest(s["snapshot"])
            and s.get("space")=="ModelSpace"
            and all(_text(s[k]) for k in ("sheet","project","building","floor","revision","layout"))
            and type(s["parent"]) is list,"unbound view")
    used=set(map(_key,[s["frame"],*s["parent"]]))
    require(len(used)==len(s["parent"])+1,"cyclic view")
    devices=_index(q["devices"],used)
    edges=_index(q["wires"],used)
    arrows=_index(q["arrows"],used)
    rows=_index(q["rows"],used)
    require(not used.intersection({_key(d["definition"]) for d in devices.values()}),
            "definition used as entity")
    by_device={h:[] for h in devices}
    for d in devices.values():
        _point(d["p"])
        require(_text(d["kind"]) and _text(d.get("area")),"untyped insertion")
    contacts={h:[{},{}] for h in edges}
    nodes=defaultdict(list)
    lines={}
    for h,e in edges.items():
        v=e["v"]
        require(type(v) is list and len(v)>1 and _text(e.get("area")) and _text(e["layer"])
                and type(e["xd"]) is dict,"missing route data")
        points=list(map(_point,v))
        for i in (0,1):
            nodes[_end(v[-i])].append([h,i])
        lines[h]=list(zip(points,points[1:]))
        require(all(a!=b for a,b in lines[h]),"degenerate route")
    definitions={d['definition'] for d in devices.values()}
    members={}
    for hit in q["hits"]:
        h,i,d=hit["edge"],hit["end"],hit["device"]
        require(h in edges and d in devices and type(i) is int and i in (0,1)
                and _point(hit["at"])==_point(edges[h]["v"][-i])
                and type(hit["error"]) in (float,int) and 0<=hit["error"]<=CONTACT_EPSILON,
                "foreign contact")
        path=hit["path"]
        require(type(path) is list and len(path)>=3 and path[:2]==[d,devices[d]["definition"]]
                and len(set(map(_key,path)))==len(path) and used.isdisjoint(path[1:]),
                "foreign symbol witness")
        require(len(path)%2==1,"expected instance/definition pairs and member")
        definitions.update(path[1::2])
        for j in range(2,len(path),2):
            role=path[j-1],path[j+1] if j+1<len(path) else None
            require(members.setdefault(path[j],role)==role,"member identity collision")
        contacts[h][i].setdefault(d,[]).append(path)
        if [h,i] not in by_device[d]:
            by_device[d].append([h,i])
    require(definitions.isdisjoint(members),"member also declared as definition")
    labels={h:[] for h in edges}
    spans={h:[] for h in rows}
    targets={}
    for k,a in arrows.items():
        tip=_point(a["tip"])
        require(_text(a["label"]),"missing legend")
        hits=sorted(h for h,pairs in lines.items() if not edges[h].get("bulge")
                    and any(residual(tip,pair)[0]<=CONTACT_EPSILON for pair in pairs))
        targets[k]=hits
        for h in hits:
            labels[h].append(k)
        for t,r in rows.items():
            if (r["layout"],r["panel"],r["label"])==(s["layout"],s["panel"],a["label"]):
                spans[t].append(k)
    for group in (labels,by_device,spans,nodes):
        for values in group.values():
            values.sort()
    return dict(unresolved_curves=sorted(h for h,e in edges.items() if e.get("bulge")),
                observation=q,contacts=contacts,by_device=by_device,labels=labels,
                nodes=[nodes[k] for k in sorted(nodes)],targets=targets,spans=spans,
                formal=None,connection=None,installation_z=None)


def _context(x, scope, owner, plane):
    context = dict(scope,parent_path=scope["parent"],project_id=scope["project"],
                   drawing_id=scope["sheet"],dwg_sha256=scope["snapshot"])
    require(x.get("owner")==owner and (owner is None or handle(owner)==owner)
            and all(key_of(context[k])==key_of(x[k]) for k in context.keys() & x.keys())
            and D(str(x.get("z",plane)))==plane, "inconsistent native context")
    if "transform" in x:
        tr=x["transform"]
        require(tr["handle"]==x["h"] and tr["definition"]==x["definition"]
                and _point(tr["insertion"])==_point(x["p"]) and tr["insertion"]==x["p"] and all(_point(tr["scale"]))
                and _point(tr["normal"])==[0,0,1] and _point(tr["base"]) is not None
                and type(tr["rotation"]) in (int,float) and math.isfinite(tr["rotation"]), "inconsistent insertion")


def _local_xy(origin,point,local):
    require(type(origin) is list and type(local) is list and len(origin)==len(local)==2
            and all(type(a) in (int,float) and type(b) in (int,float) and math.isfinite(a)
                    and math.isfinite(b) and abs(D(str(a))+D(str(b))-D(str(x)))<=D(str(CONTACT_EPSILON))
                    for a,b,x in zip(origin,local,point)), "wrong local coordinate")


def _station(p, z):
    require(D(str(p[2])) == z, "non-continuous native plane")
    return tuple(Fraction(str(c)) for c in p[:2])


def _segment(a, b, segments):
    for c, d in segments:
        if all((b[0]-a[0])*(p[1]-a[1]) == (b[1]-a[1])*(p[0]-a[0]) for p in (c,d)):
            require(max(min(a,b), min(c,d)) >= min(max(a,b), max(c,d)),
                    "repeated projection interval")
    segments.append((a,b))


def socket_trial(request,pin,chain):
    """Ordered panel-outward chain. Test only the stated system-row alternative."""
    book=index_view(request,pin)
    q=book["observation"]
    s=q["scope"]
    require(type(chain) in (list,tuple),"ordered components required")
    for e in q["wires"]:
        values=e.get("bulges")
        require(not e.get("bulge") and (values is None or type(values) is list
                and len(values) in (len(e["v"]),len(e["v"])-1)
                and all(type(n) in (int,float) and n==0 for n in values)),
                "unresolved curved competitors")
    path=tuple(chain)
    require(path and len(set(path))==len(path),"invalid path")
    devices={d["h"]:d for d in q["devices"]}
    wires={w["h"]:w for w in q["wires"]}
    panel=s["panel_ref"]
    require(panel in devices and devices[panel]["kind"]=="panel" and _text(s["panel"])
            and set(path)<=set(wires),"unlocated panel or route")
    marked=book["labels"][path[0]]
    require(len(marked)==1 and book["targets"][marked[0]]==[path[0]]
            and not any(book["labels"][h] for h in path[1:]),"missing or competing pointer")
    rows=[r for r in q["rows"] if marked[0] in book["spans"][r["h"]]]
    require(len(rows)==1,"ambiguous or unmapped circuit")
    row=rows[0]
    require(row["use"]=="socket" and type(row["n"]) is int and row["n"]>0
            and _text(row["model"]) and _text(row["size"]) and digest(row["source"]),
            "missing system assumption")
    start=("device",panel)
    seen=set()
    legs=[]
    with localcontext(Context(prec=220)):
        length=D(0)
        plane = D(str(devices[panel]["p"][2]))
        owner = devices[panel].get("owner")
        require(owner not in set(devices)|set(wires)|{d["definition"] for d in devices.values()}
                and owner not in [s["frame"],*s["parent"]], "owner used as entity")
        for src in q["hits"]+q["arrows"]:
            if src.get("edge") in path or src.get("h") in marked:
                _context(src,s,owner if "owner" in src else None,plane)
        require(all(row[k]==s[k] for k in ("project","building","floor","dwelling") if k in row),
                "different system scope")
        segments = []
        for h in path:
            w=wires[h]
            v=w["v"]
            require(not w.get("bulge") and w["area"]==s["layout"]
                    and all(p[2]==v[0][2] for p in v),"unsupported route")
            _context(w,s,devices[panel].get("owner"),plane)
            if "local" in w:
                require(type(w["local"]) is list and len(w["local"])==len(v),"partial local path")
                for point,local in zip(v,w["local"]):
                    _local_xy(s.get("origin"),point,local)
            xy = [_station(p, plane) for p in v]
            for a,b in zip(xy,xy[1:]):
                _segment(a,b,segments)
            ends=[]
            for i,options in enumerate(book["contacts"][h]):
                node=next(n for n in book["nodes"] if [h,i] in n)
                if options:
                    require(len(options)==1,"competing device contacts")
                    d=next(iter(options))
                    require({k for e,j in node for k in book["contacts"][e][j]}=={d},
                            "competing devices at node")
                    _context(devices[d],s,devices[panel].get("owner"),plane)
                    _station(devices[d]["p"], plane)
                    require(devices[d]["area"]==s["layout"] and
                            (devices[d]["kind"]=="socket" or d==panel),"unrelated device")
                    ends.append(("device",d))
                else:
                    require(len(node)==2 and all(not book["contacts"][e][j] for e,j in node),
                            "unbound or branching junction")
                    ends.append(("point",_end(v[-i])))
            require(ends.count(start)==1 and start not in seen,"disconnected or repeated station")
            seen.add(start)
            direction=ends.index(start)
            start=ends[1-direction]
            m=sum(sum((x-y)**2 for x,y in zip(_end(a),_end(b))).sqrt()
                  for a,b in zip(v,v[1:]))/1000
            legs.append(dict(route=h,reverse=bool(direction),m=str(m),native=w))
            length+=m
        require(start[0]=="device" and start not in seen,"open or cyclic path")
        return dict(source=pin,row=row,legs=legs,projected_m=str(length),
                    wire_scenario_m=str(length*row["n"]),installation_z=None,material=None,
                    budget=None,connection=None,formal=None)


def partition(rows,pin):
    """Inventory diagnostics only. Include null lines in deficit counts, never in sums."""
    require(type(rows) is list and rows and key_of(rows)==pin,"unbound ledger")
    totals={k:{} for k in ("stock","floor","layout","room","service","panel_use")}
    seen=set()
    missing=0
    with localcontext(Context(prec=220)):
        for r in rows:
            required="stage scenario item unit layout floor event".split()
            require(all(_text(r[k]) for k in required) and digest(r["source"])
                    and r["stage"] in {"approved","isolated","section","research","conflict",
                                       "missing","excluded","unexamined","observation"}
                    and all(r[k] is None or _text(r[k]) for k in
                            ("room","circuit","panel","use","model","size")),"invalid ledger fields")
            unit={"wire":"single_m","pipe":"pipe_m","device":"count","row":"row","cable":"cable_m"}
            require(unit.get(r["item"])==r["unit"],"incompatible quantity")
            key=(r["stage"],r["scenario"],r["item"],r["event"])
            require(key not in seen,"repeated material allocation")
            seen.add(key)
            amount=r["amount"]
            if amount is None:
                missing+=1
                continue
            require(r["stage"] not in {"conflict","missing","unexamined"} and
                    type(amount) is str and re.fullmatch(r"[0-9]{1,12}(?:[.][0-9]{1,180})?",amount)
                    and (D(amount)==0)==(r["stage"]=="excluded"),"unknown or invalid amount")
            if r["unit"] in ("count","row"):
                require(amount=="1","expected one observation per object")
            else:
                require(_text(r["model"]) and _text(r["size"]) and r["stage"]!="observation",
                        "untyped material")
            base=[*key[:3],r["unit"],r["model"],r["size"]]
            for group,extra in (("stock",[]),("floor",["floor"]),("layout",["layout"]),
                                ("room",["room"]),("panel_use",["panel","use"]),
                                ("service",["panel","circuit","use"])):
                k=key_of(base+[r[field] for field in extra])
                totals[group][k]=str(D(totals[group].get(k,"0"))+D(amount))
        totals["open"]=missing
        return totals
