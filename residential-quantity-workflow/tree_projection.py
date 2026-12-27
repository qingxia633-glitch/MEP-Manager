"""Survey scope only. Exact XY contacts describe candidate nodes, never continuity."""
from decimal import Decimal as D, Context, localcontext
from collections import defaultdict

from dwelling_book import index_view, _end, _context, _local_xy, _station, _segment
from socket_budget import fields, require, key_of, digest, handle, text
from residential_identity import residence
from socket_events import number, _measures, _ordinary_nested


def trace(book, edges):
    q = book["observation"]
    s = q["scope"]
    require(type(edges) is list and edges and len(set(edges)) == len(edges), "duplicate route")
    wires = {w["h"]: w for w in q["wires"]}
    require(set(edges) <= wires.keys(), "foreign route")
    devices = {d["h"]: d for d in q["devices"]}
    junctions = {}
    for group in book["nodes"]:
        token = "%s:%d" % tuple(min(group))
        for h,i in group:
            junctions[h,i] = token
    rows, adj = {}, defaultdict(list)
    owner=wires[edges[0]]["owner"]
    require(handle(owner)==owner and owner not in {s["frame"],*s["parent"],*wires,*devices,
            *(x["h"] for x in q["arrows"]+q["rows"]),
            *(x["definition"] for x in devices.values()),
            *(attr["h"] for x in devices.values() for attr in x.get("attributes",[])),
            *(k for hit in q["hits"] for k in hit["path"]),
            *(k for d in devices.values() for i,b,a in d.get("nested",[]) for k in [i,b,*(v["h"] for v in a)])},
            "owner also declared as an entity")
    for h in sorted(edges):
        w = wires[h]
        points = w["v"]
        bulges = w.get("bulges")
        require(not w.get("bulge") and (bulges is None or type(bulges) is list
                and len(bulges) in (len(points),len(points)-1)
                and all(type(n) in (int,float) and n == 0 for n in bulges)), "unresolved curve")
        plane = D(str(points[0][2]))
        require(w["area"]==s["layout"],"route outside selected plan")
        _context(w,s,owner,plane)
        for hit in q["hits"]:
            if hit["edge"]==h:
                obj=devices[hit["device"]]
                require(obj["area"] in ("boundary",s["layout"]),"foreign device")
                _context(hit,s,owner if "owner" in hit else None,plane)
                _context(obj,s,owner,plane)
                _station(obj["p"],plane)
                if type(obj.get("local")) is list:
                    _local_xy(s.get("origin"),obj["p"],obj["local"])
        for p in points:
            _station(p,plane)
        if "local" in w:
            for pt,local in zip(points,w["local"],strict=True):
                _local_xy(s.get("origin"),pt,local)
        ends=[]
        for i,contacts in enumerate(book["contacts"][h]):
            node = junctions[h,i]
            if len(contacts) == 1:
                node = next(iter(contacts))
            elif contacts:
                node = "competing:"+h+":"+str(i)
            adj[node].append(h)
            ends.append(node)
        with localcontext(Context(prec=220)):
            length = sum(sum((x-y)**2 for x,y in zip(_end(a),_end(b))).sqrt()
                         for a,b in zip(points,points[1:])) / 1000
        rows[h] = dict(edge=h, ends=ends, native=w, witnesses=book["contacts"][h],
                       pointers=book["labels"][h], horizontal_m=str(length))
    return dict(edges=rows, incident=dict(adj), open=[n for n in adj if n not in devices
                and (len(adj[n]) == 1 or n.startswith("competing:"))],
                unallocated={d:[a for a in book["by_device"][d] if a[0] not in rows]
                             for d in adj if d in devices})


def observe(view,pin,edges):
    book = index_view(view,pin)
    result = trace(book,edges)
    with localcontext(Context(prec=220)):
        length = sum(D(v["horizontal_m"]) for v in result["edges"].values())
    return dict(result, view=pin, scope=book["observation"]["scope"], projected_m=str(length),
                material=None, installation_z=None, actual_connection=None, budget=None)


def compare_ends(view,pin,study,receipt):
    """Conditional per-port study, not a method for granting a feed or a circuit."""
    fields(study,"name layout edges ends source")
    require(key_of([pin,study])==receipt and digest(study["source"])
            and study["layout"]==view["scope"]["layout"],"foreign study")
    projection=observe(view,pin,study["edges"])
    require(study["ends"].keys()==projection["edges"].keys(),"missing endpoint inventory")
    devices={d["h"]:d for d in view["devices"]}
    estimates=[]
    with localcontext(Context(prec=220)):
        for h,row in projection["edges"].items():
            ends=study["ends"][h]
            require(type(ends) is list and len(ends)==2,"two ports required")
            for i,e in enumerate(ends):
                if e is None:
                    continue
                fields(e,"device role height_m finish_m slab_m source")
                d=e["device"]
                require(d in devices and d==row["ends"][i] and digest(e["source"])
                        and e["role"] in ("panel","five","CT","DD")
                        and (e["role"]=="panel")== (devices[d]["kind"]=="panel"),"unwitnessed endpoint")
                z = None
                if all(e[k] is not None for k in ("finish_m","slab_m","height_m")):
                    height=number(e["height_m"])
                    require(number(e["finish_m"])>=number(e["slab_m"]),"inverted floor build-up")
                    z=number(e["finish_m"])+height-number(e["slab_m"])
                    require(height>=0 and z>=0,"inverted FC assumption")
                estimates.append(dict(e,edge=h,index=i,area=devices[d]["area"],
                                      trial_vertical_m=None if z is None else str(z)))
    return dict(projection,study=receipt,end_scenarios=estimates,wire_m=None,pipe_m=None)


def restore_view(view,pin,study,receipt,record):
    rebuilt=compare_ends(view,pin,study,receipt)
    require(key_of(record)==key_of(rebuilt),"changed view replay")
    return rebuilt


def _height(note):
    import re
    match=re.fullmatch(r"底边距地([0-9]+(?:\.[0-9]+)?)m安装",note)
    require(match and number(match[1])>0,"ambiguous height")
    return match[1]


def bedside(evidence,pin):
    fields(evidence,"device legend view")
    d,r=evidence["device"],evidence["legend"]
    fields(r,"instance attrs sheet source scope labels")
    require(key_of(evidence)==pin and digest(r["source"]) and text(r["sheet"])
            and digest(r["scope"]) and r["scope"]==evidence["view"]
            and len(r["labels"])==3 and r["labels"][:2]==["单相二、三极床头柜插座","250V 10A"]
            and len(d["nested"])==1,"ambiguous symbol row")
    child,definition,attrs=d["nested"][0]
    ids=[d["h"],d["definition"],child,definition,r["instance"]]
    for group,owner in [(attrs,child),(r["attrs"],r["instance"])]:
        expected={"A":("1","空调插座"),"$TEXT$":("0","CT")}
        require(len(group)==2 and {a["k"] for a in group}==expected.keys(),"symbol attributes")
        for a in group:
            require((a["flags"],a["v"])==expected[a["k"]] and a.get("owner",owner)==owner,
                    "visibility or owner contradiction")
            ids.append(a["h"])
    require(all(handle(h)==h for h in ids) and len(set(ids))==len(ids),"competing symbol identity")
    return dict(device=d["h"],visible="CT",hidden="空调插座",role=r["labels"][0],
                height_m=_height(r["labels"][2]),source=pin,circuit=None,material=None)


def study(request,pin):
    """One conditional drawing comparison. No downstream circuit propagation."""
    import re
    from socket_budget import subject
    fields(request,"view pin group floor panel five ct weak source")
    require(digest(request["source"]) and key_of(request)==pin,"unbound drawing comparison")
    view,qpin,g=request["view"],request["pin"],request["group"]
    projection=compare_ends(view,qpin,g,key_of([qpin,g]))
    # Raw observations may overlap. A single trial must not debit them twice.
    intervals=[]
    for leg in projection["edges"].values():
        pts=[_end(p)[:2] for p in leg["native"]["v"]]
        for a,b in zip(pts,pts[1:]):
            _segment(a,b,intervals)
    devices={d["h"]:d for d in view["devices"]}
    scope=view["scope"]
    require(residence(scope,scope["layout"],scope["dwelling"]),"unverified dwelling")
    f=request["floor"]
    fields(f,"floor slab_m finish_m source")
    require(digest(f["source"]) and f["floor"]==scope["floor"],"wrong structure floor")
    slab,finish=number(f["slab_m"]),number(f["finish_m"])
    require(finish>=slab,"inverted floor build-up")
    require(all((e is not None)==bool(projection["edges"][h]["witnesses"][i])
                for h,pair in g["ends"].items() for i,e in enumerate(pair)), "missing contact interpretation")
    root=scope["panel_ref"]
    panel=request["panel"]
    source=None
    core=None
    if root in projection["incident"]:
        fields(panel,"profile note source row")
        start,=projection["incident"][root]
        first=subject(view,qpin,[start])
        require(digest(panel["source"]) and handle(panel["profile"])==panel["profile"]
                and key_of(panel["row"])==key_of(first["row"]),"unbound panel note")
        m=re.fullmatch(r"嵌墙暗装，底边距地([0-9.]+)m\s+参考尺寸（宽x高x厚）:([1-9]\d*)x([1-9]\d*)x[1-9]\d*（mm）",panel["note"])
        require(m and number(m[1])>0,"unknown dimensions")
        require(all(devices[root].get(k,"bottom")=="bottom" for k in ("reference","port")),
                "other panel entry")
        _measures(devices[root],"width",number(m[2])/1000)
        _measures(devices[root],"box_height",number(m[3])/1000)
        core=(number(m[2])+number(m[3]))/1000
        source=dict(first=start,arrow=first["arrow"],row=first["row"],profile=panel["profile"])
    else:
        require(panel is None,"detached panel allowance")
    roles={}
    with localcontext(Context(prec=220)):
        for e in projection["end_scenarios"]:
            h=e["device"]
            d=devices[h]
            role=e["role"]
            require(e["source"]==request["source"] and roles.setdefault(h,role)==role
                    and all(e[k]==f[k] for k in ("slab_m","finish_m")),"wrong endpoint basis")
            if h==root:
                height=m[1]
            elif role=="CT":
                x=dict(device=d,legend=request["ct"],view=scope["snapshot"])
                height=bedside(x,key_of(x))["height_m"]
            else:
                require(d["kind"]=="socket" and d["tag"]=="X1" and
                        (role=="DD")== (h in request["weak"]), "ambiguous ordinary outlet")
                for insert,_,attrs in d.get("nested",[]):
                    _ordinary_nested(d,insert,attrs)
                if role=="DD":
                    ref=request["weak"][h]
                    fields(ref,"leader installation source")
                    require(handle(ref["leader"])==ref["leader"] and digest(ref["source"]) and
                            ref["installation"]==["弱电箱电源","弱电箱内设置"],"unbound weak-box reference")
                    height=None
                else:
                    require(request["five"][:2]==["单相五孔暗装插座","250V 10A"]
                            and len(request["five"])==3,"foreign ordinary legend")
                    height=_height(request["five"][2])
            if height is not None:
                require(all(d.get(k,"bottom")=="bottom" for k in ("reference","port")),
                        "conflicting bottom reference")
            require(height==e["height_m"],"different mounting assumption")
            _measures(d,"finish",finish)
            _measures(d,"slab",slab)
            for k in ("height","bottom"):
                if height is None:
                    require(not {k+"_m",k+"_mm"} & d.keys(),"unreviewed interface reference")
                else:
                    _measures(d,k,number(height))
        known=sum((D(e["trial_vertical_m"]) for e in projection["end_scenarios"]
                   if e["trial_vertical_m"] is not None),D(0))
        partial=D(projection["projected_m"])+known
        return dict(projection,basis=pin,first=source,known_vertical_m=str(known),
                    if_flat_excluding_unbound_m=str(partial),if_three_cores_m=str(partial*3),
                    if_one_reserve_m=str(core) if core is not None else None,
                    if_three_reserves_m=str(core*3) if core is not None else None,
                    open_heights=sorted(h for h,r in roles.items() if r=="DD"),
                    actual_allowance=None,step_m=None,formal=None,procurement=None)
