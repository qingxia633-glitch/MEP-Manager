"""Radial WL2 ports. Validate the declared incidence independently of traversal."""
from decimal import Decimal as D

from dwelling_book import _context, _segment, _station, _local_xy
from socket_budget import ordinary_service, fields, key_of, require, digest, handle
from socket_events import _box_key, _exclusive, _groups, _route_claims, number
from tree_projection import trace


def _walks(paths, root, raw):
    require(type(paths) is list and paths and all(type(p) is list and p and
            len(p)==len(set(p)) for p in paths), "missing walk or repeated segment")
    result, parent, leaves, outgoing = {}, {}, set(), set()
    for path in sorted(paths):
        node=root
        for h in path:
            leg=raw["edges"][h]
            a,b=leg["ends"]
            require(a!=b and node in (a,b), "disconnected or loop")
            end=b if node==a else a
            require(end!=root and parent.setdefault(end,h)==h,"multiple paths or roots")
            require(result.setdefault(h,(node,end))==(node,end),"opposite use of a segment")
            outgoing.add(node)
            node=end
        require(node not in leaves, "duplicated branch")
        leaves.add(node)
    require(leaves.isdisjoint(outgoing) and len(raw["incident"][root])==1, "incomplete branch or multiple feeds")
    return result


def _same_service(s, records):
    local=any(x.get("area")==s["layout"] or x.get("dwelling")==s["dwelling"]
              or x.get("scope")==s["dwelling"] or
              "panel_ref" in x and handle(x["panel_ref"])==s["panel_ref"] for x in records)
    return local and any(x.get(k)=="WL2" or "WL2" in x.get("xd",{}).get("1000",[])
                         for x in records for k in ("service","circuit","label"))


def _native_service(record):
    if not record.get("xd",{}):
        require(record.get("xd",{})=={}, "unknown native service")
        return
    names,values=record["xd"]["1001"],record["xd"]["1000"]
    expected=dict(linenum="WL2",ltype="BV",ldm="25",lmeth="RPE",linst="FC",lnoar="3x4")
    require(set(record["xd"])=={"1001","1000"} and type(names) is type(values) is list
            and len(names)==len(set(names)) and len(names)==len(values)
            and all(k in expected and expected[k]==v for k,v in zip(names,values)),
            "unreviewed native service override")


def _continuous(view,book,devices,raw,walks,source):
    s=view["scope"]
    root=s["panel_ref"]
    owner=devices[root]["owner"]
    plane=D(str(devices[root]["p"][2]))
    segments=[]
    interiors=set()
    stations={}
    for h,leg in raw["edges"].items():
        w=leg["native"]
        require(w["area"]==s["layout"] and w["owner"]==owner and
                (h==source or not leg["pointers"]), "mixed circuit or household")
        points=[_station(p,plane) for p in w["v"]]
        # A projected schedule cannot silently replace a contrary native route.
        _native_service(w)
        require(len(set(points))==len(points),"repeated vertex")
        interiors.update(points[1:-1])
        for i in (0,1):
            n=leg["ends"][i]
            require(stations.setdefault(points[-i],n)==n,"different identities at common end")
        for a,b in zip(points,points[1:]):
            _segment(a,b,segments)
    if "boundary" in s:
        frame=s["boundary"]
        xs,ys=({p[i] for p in frame} for i in (0,1))
        require(len(frame)==len({tuple(p[:2]) for p in frame})==4 and len(xs)==len(ys)==2
                and all(min(xs)<=p[0]<=max(xs) and min(ys)<=p[1]<=max(ys)
                        for p in [*(d["p"] for d in devices.values()),
                                  *(p for e in raw["edges"].values() for p in e["native"]["v"])]),
                "different observation frame")
    for w in view["wires"]:
        if w["h"] in walks:
            continue
        linked=[w,*[r for r in view["hits"] if r["edge"]==w["h"]]]
        linked.extend(devices[r["device"]] for r in linked[1:])
        linked.extend(r for r in view["arrows"] if r["h"] in book["labels"][w["h"]])
        require(not _same_service(s,linked),"unassigned circuit branch")
    for k in ("hits","arrows"):
        for r in view[k]:
            if r.get("edge") in walks or r.get("h") in raw["edges"][source]["pointers"]:
                _context(r,s,owner if "owner" in r else None,plane)
    for h in raw["incident"].keys() & devices.keys():
        d=devices[h]
        require(d["area"]==s["layout"] and d["kind"]==("panel" if h==root else "socket")
                and (h==root or not raw["unallocated"][h]), "other service at socket")
        require(all(d.get(k,[])==[] for k in ("prior","occupied","openings","conflicts")),
                "conflicting terminal")
        require(all(d.get(k,"WL2")=="WL2" for k in ("service","circuit"))
                and d.get("stock",["BV","4","3","RPE25"])==["BV","4","3","RPE25"],
                "different terminal service")
        _context(d,s,owner,plane)
        _station(d["p"],plane)
        if type(d.get("local")) is list:
            _local_xy(s.get("origin"),d["p"],d["local"])
    # An interior crossing is not a splice. Endpoints in the interior require a split.
    require(interiors.isdisjoint(stations),"unreviewed intermediate contact")
    for p in stations:
        for a,b in segments:
            if min(a,b)<p<max(a,b):
                require((p[0]-a[0])*(b[1]-a[1])!=(p[1]-a[1])*(b[0]-a[0]),"unsplit contact")
    require(not book["unresolved_curves"] and all(w.get("bulges") is None or
            type(w["bulges"]) is list and len(w["bulges"]) in (len(w["v"]),len(w["v"])-1)
            and all(type(n) in (int,float) and n==0 for n in w["bulges"]) for w in view["wires"]),
            "unresolved curved path")


def _terminals(plan,raw,root,devices,oriented):
    nodes=raw["incident"]
    places=plan["devices"]
    require(places.keys()==plan["ports"].keys()==nodes.keys() & devices.keys()
            and plan["joints"].keys()==nodes.keys()-places.keys(),"incomplete device or junction set")
    ports,boxes={},set()
    for h,edges in nodes.items():
        joint=h not in places
        rec=plan["joints" if joint else "ports"][h]
        fields(rec,"box kind edges source")
        require(digest(rec["source"]) and type(rec["edges"]) is list and sorted(rec["edges"])==edges,
                "unreviewed port set")
        if joint:
            require(len(edges)>=2 and rec["kind"]==("bend" if len(edges)==2 else "junction"),
                    "open end or missing junction")
            if rec["kind"]=="bend":
                require(rec["box"] is None, "bend is not a splice")
                continue
        else:
            role="bottom" if h==root else "parallel" if len(edges)>1 else "terminal"
            require(rec["kind"]==role and devices[h].get("box",rec["box"])==rec["box"],
                    "unbound port or unreviewed PE continuity")
            ports[h]=[[e,"out" if h==oriented[e][0] else "in"] for e in edges]
        box=_box_key(rec["box"])
        require(box not in boxes,"enclosure in use")
        boxes.add(box)
    return ports,boxes


def _adjacency(q,plan,ports,boxes):
    pitch=plan["pitch"]
    if pitch is not None:
        fields(pitch,"source mm extents")
        require(digest(pitch["source"]) and number(pitch["mm"])>0,"invalid project pitch")
    devices={d["h"]:d for d in q["devices"]}
    used=set()
    for g in plan["groups"]:
        members=g["members"]
        require(len(members)>=2,"empty assembly")
        first=members[0]["h"]
        require(first in ports and members[0]["box"]==plan["ports"][first]["box"],"wrong arrival enclosure")
        for member in members[1:]:
            k=member["h"]
            box=_box_key(member["box"])
            require(box not in boxes and k in devices and devices[k].get("box",member["box"])==member["box"],
                    "duplicate adjacent box")
            boxes.add(box)
        require(g["inventory"]==key_of(q),"different installation inventory")
        require(not any(k in devices[m["h"]] for m in members for k in ("conduit","bundle")),
                "previous material claim")
        points=[devices[d["h"]]["p"] for d in members]
        projected=[_station(pt,D(str(points[0][2]))) for pt in points]
        legs=[]
        for w in q["wires"]:
            pts=[_station(pt,D(str(pt[2]))) for pt in w["v"]]
            legs.extend(zip(pts,pts[1:]))
        for u,v in zip(projected,projected[1:]):
            _segment(u,v,legs)
        if g["reason"]=="dimension":
            require(pitch is None or g["spacing"]!=key_of(pitch),"unverified explicit spacing")
            continue
        require(g["reason"] in ("assembly","reviewed_symbols") and pitch is not None and g["spacing"]==key_of(pitch),
                "missing reviewed neighbour relation")
        # The approved assembly supplies extent independent of the price parameter.
        x,y=points[0][:2]
        dx,dy=D(str(points[1][0]))-D(str(x)),D(str(points[1][1]))-D(str(y))
        last=radius=None
        for i,(point,member) in enumerate(zip(points,members)):
            px,py=D(str(point[0]))-D(str(x)),D(str(point[1]))-D(str(y))
            along=px*dx+py*dy
            obj=devices[member["h"]]
            require(not {"station_m","station_mm","spacing_source"} & obj.keys()
                    and number(member["station_mm"])==i*number(pitch["mm"]) and dx*py==dy*px
                    and (last is None or along>last), "different wall alignment or existing dimension")
            width=number(pitch["extents"][member["h"]])
            require(width>0, "missing graphic extent")
            if last is not None:
                distance2=(px-prev_x)**2+(py-prev_y)**2
                require(distance2<=((width+radius)/2)**2,"independent symbol envelopes")
            prev_x,prev_y,radius=px,py,width
            used.add(member["h"])
            last=along
    require(pitch is None or used and used==pitch["extents"].keys(),"unused pitch")
    for item in q["wires"]+q["hits"]+q["devices"]+q["arrows"]+q["rows"]:
        if "box" in item and item.get("h") not in ports and item.get("h") not in {
                d["h"] for g in plan["groups"] for d in g["members"]}:
            require(_box_key(item["box"]) not in boxes, "outside enclosure in use")
        for k in ("prior","conflicts","occupied"):
            for claim in item.get(k,[]):
                if "box" in claim:
                    require(_box_key(claim["box"]) not in boxes, "previous occupancy")


def topology(t):
    q,p=t["view"],t["plan"]
    fields(t,"version view paths view_pin plan row rule")
    fields(p,"devices ports joints levels stock groups pitch allowance prior sources gaps conflicts")
    require(type(t["version"]) is int and t["version"]==1 and digest(t["rule"]) and digest(p["sources"])
            and p["prior"]==p["gaps"]==p["conflicts"]==[], "unsupported scenario or prior events")
    s=q["scope"]
    root=s["panel_ref"]
    matches=[r for r in q["rows"] if r["h"]==t["row"]]
    require(len(matches)==1,"unknown outfeed")
    row=matches[0]
    book,devices=ordinary_service(q,t["view_pin"],row)
    require(row["use"]=="socket" and row["panel"]==s["panel"] and row["layout"]==s["layout"]
            and type(row["n"]) is int and digest(row["source"]) and
            s["panel_ref"] in devices and devices[root]["kind"]=="panel","foreign box or circuit")
    require(p["stock"].keys()==p["levels"].keys()=={h for path in t["paths"] for h in path},
            "incomplete membership")
    raw=trace(book,list(p["stock"]))
    paths=_walks(t["paths"],root,raw)
    source=raw["incident"][root][0]
    labels=book["labels"][source]
    require(len(labels)==1 and book["targets"][labels[0]]==[source]
            and book["spans"][t["row"]]==labels and
            sum(labels[0] in c for c in book["spans"].values())==1,"ambiguous or missing plan pointer")
    _continuous(q,book,devices,raw,paths,source)
    ports,boxes=_terminals(p,raw,root,devices,paths)
    for x in q["wires"]+q["devices"]+q["hits"]+q["arrows"]+q["rows"]:
        for k in ("conduit","bundle","pipe_id","bundle_id"):
            if k in x:
                field="conduit" if k=="pipe_id" else k.removesuffix("_id")
                require(_box_key(x[k]) not in {_box_key(v[field]) for v in p["stock"].values()},
                        "prior material interval claim")
    _adjacency(q,p,ports,boxes)
    _exclusive(q,paths,p["devices"])
    f=dict(ports=ports,sections=[dict(h=h) for h in paths],subject=dict(row=row,arrow=labels[0]))
    _route_claims(q,paths,f,p["devices"],p["groups"])
    involved=set(ports)|{d["h"] for g in p["groups"] for d in g["members"]}
    for h in involved:
        _native_service(devices[h])
    for h in devices.keys()-involved:
        require(not _same_service(s,[devices[h]]),"unserved circuit device")
    walls=_groups(q,book,f,p["devices"],p["groups"],partial=True)
    return raw,paths,ports,boxes,walls
