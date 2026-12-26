"""Source-scoped geometry and design evidence. No installed connectivity grants."""
from decimal import Decimal as D
from fractions import Fraction as F
from itertools import permutations
import re

from dwelling_inventory import require
from interval_geometry import Segment, segments, dot, sub, decimal, cross, at
from slab_sources import handle
from route_intervals import key_of

CONTACT = F(1,10**6)


def catalog(scope, edges):
    require(re.fullmatch("[0-9a-f]{64}",scope["snapshot"]) and handle(scope["owner"]), "unknown database")
    require(scope.get("unit","mm")=="mm" and int(scope["snapshot"],16)>0,"invalid trace context")
    rows = {}
    for edge in edges:
        require(type(edge.get("hidden",False)) is bool and all(
            k in scope and key_of(edge[k])==key_of(scope[k])
            for k in ("snapshot","drawing_id","project_id","space","parent_path","revision",
                      "floor","unit","building","frame","dwelling","sheet")
            if k in edge),"foreign or malformed observation")
        require(all(handle(edge[k])==handle(edge["h"]) for k in ("handle","native_handle") if k in edge)
                and edge.get("dwg_sha256",scope["snapshot"])==scope["snapshot"], "contradictory identity")
        if handle(edge["owner"])==handle(scope["owner"]):
            h = handle(edge["h"])
            require(h not in rows and h!=handle(scope["owner"]), "duplicate primitive")
            rows[h] = edge
    return rows


def touch(p,q):
    v = sub(p,q)
    return dot(v,v) <= CONTACT**2


def passes(p, segment):
    a,b = segment.a, segment.b
    if segment.sweep:
        v = sub(p[:2],segment.center)
        dr = decimal(dot(v,v)).sqrt()-decimal(segment.radius2).sqrt()
        return (touch(p,a) or touch(p,b) or
                dr**2+decimal((a[2]-p[2])**2)<=decimal(CONTACT**2)
                and 0<=segment.arc_parameter(p[:2])<=1)
    v = sub(b,a)
    return touch(p,at(a,b,max(0,min(1,dot(v,sub(p,a))/dot(v,v)))))


def _project(p, s):
    v = sub(s.b,s.a)
    return max(F(0),min(F(1),dot(v,sub(p,s.a))/dot(v,v)))


def _contact(s, t):
    """Station on the selected leg. A proper planar X is observation only."""
    points = set()
    for u,p in enumerate((s.a,s.b)):
        if passes(p,t):
            points.add(F(u))
    for p in (t.a,t.b):
        if passes(p,s):
            if not (touch(p,s.a) or touch(p,s.b)):
                points.add(s.arc_parameter(p[:2]) if s.sweep else _project(p,s))
    if points and not s.sweep and t.sweep and s.a[:2]!=s.b[:2]:
        for u in t.cuts(s.a[:2],s.b[:2]):
            p = t.point(u)
            v = _project(p,s)
            if touch(p,s.point(v)) and not any(touch(p,s.point(w)) for w in points):
                points.add(v)
    if points:
        return "contact" if len(points)==1 else "coincident_limits",sorted(points)
    if s.sweep:
        if t.sweep:
            # Arc pairs cannot authorize a material chain in this version.
            return "curve_pair_unresolved",[]
        kind, hits = _contact(t,s)
        return kind,[s.arc_parameter(t.point(v)[:2]) for v in hits]
    axis = sub(s.b,s.a)
    if t.sweep:
        if s.a[2]!=s.b[2]:
            return "inclined_curve_unresolved",[]
        c = (*t.center,t.a[2])
        foot = _project(c,s)
        if passes(s.point(foot),t):
            return "tangent",[foot]
        hits = [_project(t.point(u),s) for u in t.cuts(s.a[:2],s.b[:2])
                if touch(t.point(u),s.point(_project(t.point(u),s)))]
        return "cross" if hits else None,sorted(hits)
    # Closest points on 3D lines. End cases were handled above.
    v, w = sub(t.b,t.a), sub(t.a,s.a)
    a,b,c = dot(axis,axis),dot(axis,v),dot(v,v)
    d,e = dot(axis,w),dot(v,w)
    det = a*c-b*b
    if det:
        u,z = (d*c-b*e)/det,(d*b-a*e)/det
        if 0<u<1 and 0<z<1 and touch(s.point(u),t.point(z)):
            return ("cross" if cross(axis,v) else "contact"),[u]
    return None,[]


def _observe(rows, hs):
    geo = {h:segments(dict(e,hidden=False)) for h,e in rows.items()}
    out = []
    for i,h in enumerate(hs):
        for k,parts in sorted(geo.items()):
            if k in hs and hs.index(k)<=i:
                continue
            for m,s in enumerate(geo[h]):
                for n,t in enumerate(parts):
                    kind,limits = _contact(s,t)
                    if (kind=="contact" and hs[i+1:i+2]==[k] and
                            any(touch(s.point(limits[0]),a) and touch(a,b)
                                for a in (geo[h][0].a,geo[h][-1].b) for b in (parts[0].a,parts[-1].b))):
                        continue
                    if kind:
                        out.append(dict(leg=h,segment=m,other=k,part=n,kind=kind,
                                        hidden=rows[k].get("hidden",False),interval=list(map(str,limits))))
    return out


def trace(scope, legs, all_edges, proof=None, *, disposition=None, reviewed=()):
    rows = catalog(scope,all_edges)
    legs = list(legs)
    hs = [handle(v["h"]) for v in legs]
    require(len(hs)==len(set(hs))>=2 and all(rows[h]==v for h,v in zip(hs,legs)), "unknown trace")
    geo = {h:segments(e) for h,e in rows.items() if not e.get("hidden")}
    require(set(hs)<=geo.keys(),"invisible connector")
    ends = {h:[geo[h][0].a,geo[h][-1].b] for h in hs}
    direction, junctions = {}, []
    for a,b in zip(hs,hs[1:]):
        matches = [(i,j) for i,x in enumerate(ends[a]) for j,y in enumerate(ends[b]) if touch(x,y)]
        require(len(matches)==1, "missing join or retrace")
        i,j = matches[0]
        require(direction.setdefault(a,i)==i, "reused connection end")
        direction[b] = 1-j
        p = ends[a][i]
        incident = [h for h,path in geo.items() if any(passes(z,s) for s in path
                                                     for z in (p,ends[b][j]))]
        v = sub(ends[a][1-i],p)
        w = sub(ends[b][1-j],ends[b][j])
        require(not (len(geo[a])==len(geo[b])==1 and not geo[a][0].sweep and not geo[b][0].sweep
                     and cross(v,w)**2<=CONTACT**2*max(dot(v,v),dot(w,w)) and dot(v,w)>0), "backtracking overlap")
        junctions.append(dict(pair=[a,b],other=sorted(set(incident)-{a,b})))
    result = dict(scope=scope,order=hs,forward=[bool(direction[h]) for h in hs],junctions=junctions,
                  geometry_m=str(sum(s.length for h in hs for s in geo[h])/1000),
                  circuit=None,material=None,budget_m=None,installed=None)
    observations = _observe(rows,hs)
    fingerprint = key_of([scope,hs,rows,observations,proof])
    result.update(observations=observations,fingerprint=fingerprint)
    conflicts = [v for v in observations if v["kind"]!="cross"]
    if disposition is not None or conflicts:
        if not (conflicts and all(v["other"] not in hs for v in conflicts)
                and type(disposition) is dict and set(disposition)=={"decision","source","contacts"}
                and type(reviewed) in (list,tuple,set,frozenset)
                and all(type(v) is str and re.fullmatch("[a-f0-9]{64}",v) for v in reviewed)
                and len(reviewed)==len(set(reviewed)) and key_of(disposition) in reviewed
                and disposition.get("decision")=="separate_material"
                and disposition.get("contacts")==fingerprint
                and re.fullmatch("[a-f0-9]{64}",disposition.get("source",""))
                and int(disposition["source"],16)):
            return result
    if (type(proof) is not dict or set(proof)!=set(
            "scope parts circuit material cores full other_uses equipment source".split())
            or type(proof["parts"]) is not list or any(len(geo[h])!=1 or geo[h][0].sweep or geo[h][0].a[2]!=geo[h][0].b[2]
                         for h in hs)
            or any(j["other"] for j in junctions) or key_of(proof["scope"])!=key_of(scope)
            or proof["full"] is not True or proof["other_uses"]!=[] or proof["equipment"]!=[]
            or sorted(map(handle,proof["parts"])) != sorted(hs)
            or not re.fullmatch("[0-9a-f]{64}",proof["source"])
            or int(proof["source"],16)==0
            or not re.fullmatch("[A-Z]{1,3}[1-9][0-9]*",proof["circuit"])):
        return result
    result["circuit"] = proof["circuit"]
    wires = proof["cores"]
    if (proof["material"] in (["BV","2.5"],["BV","4"]) and type(wires) is list and wires and
            len(set(wires))==len(wires) and set(wires)<=set(("L","N","PE"))):
        result.update(material=proof["material"],conductors=wires)
    return result


def _join(geo, pair, tol):
    paths = [geo[h] for h in pair]
    require(all(len(g)==1 and not g[0].sweep and g[0].a[2]==g[0].b[2] for g in paths),
            "only planar line stubs")
    v,w = [g[0] for g in paths]
    ends = sorted((dot(sub(p,q),sub(p,q)),p,q,b,c)
                  for p,b in ((v.a,v.b),(v.b,v.a)) for q,c in ((w.a,w.b),(w.b,w.a)))
    d,p,q,b,c = ends[0]
    vec = sub(q,p)
    require(tol**2<d<ends[1][0] and p[2]==q[2] and all(
        dot(sub(x,y),vec)>0 and cross(sub(x,y),vec)**2<=tol**2*d
        for x,y in ((p,b),(c,q))), "overlap or change in direction")
    crossings = {}
    span = Segment(p,q,0)
    for h,parts in geo.items():
        if h in pair:
            continue
        for s in parts:
            kind,_ = _contact(span,s)
            require(kind in (None,"cross"), "ambiguous gap interior")
            for u in s.cuts(p[:2],q[:2]):
                point = s.point(u)
                t = dot(sub(point,p),vec)/d
                require(0<u<1 and 0<t<1 and h not in crossings and point[2]==p[2]
                        and not any(touch(point,z) for z in (p,q,s.a,s.b)), "ambiguous crossing")
                if s.sweep:
                    require(dot(sub(point,s.center),vec)!=0,"tangent contact")
                crossings[h] = str(t)
    require(crossings,"no crossing witness")
    return p,q,d,crossings


def breaks(scope, edges, pairs, tol=CONTACT):
    """One measured void per two cuts. No continuity or conductor assumption."""
    pairs = list(pairs)
    require(pairs and 0<tol<=CONTACT, "no extrapolation")
    rows = catalog(scope,edges)
    geo = {h:segments(dict(e,hidden=False)) for h,e in rows.items()}
    events,used = [],[]
    for pair in sorted(sorted(map(handle,hs)) for hs in pairs):
        require(len(set(pair))==len(pair)==2 and set(pair)<=geo.keys(),"unknown ends")
        p,q,d,crossings = _join(geo,pair,tol)
        require(not any(touch(a,b) for a in (p,q) for b in used),"reused end")
        used.extend([p,q])
        require(not any(rows[h].get("hidden") for h in [*pair,*crossings]), "invisible witness")
        events.append(dict(id=key_of([scope,pair,list(map(str,p+q))]),parts=pair,
                           crossers=sorted(crossings),station=crossings,mm=str(decimal(d).sqrt())))
    return dict(events=events,study_m=str(sum(D(e["mm"]) for e in events)/1000),recovery_m=None)


def decode(raw):
    """Limited group 525 layout, not a universal decoder or a tip ordering rule."""
    import struct
    import math
    require(raw.get("0")==["ACAD_PROXY_ENTITY"] and all(len(raw[k])==1 for k in ("5","330","93"))
            and raw["91"]==["525"] and raw["92"]==["8"]
            and raw.get("60",["0"])==["0"], "unsupported proxy")
    packed = bytes.fromhex("".join(raw["310"]))
    bits = int(raw["93"][0])
    require(packed[:8]==bytes([8])+bytes(7) and 398<=bits and len(packed)==8+(bits+7)//8, "wrong carrier")
    data = int.from_bytes(packed[8:],"big")

    def take(start, count):
        require(start+count*8<=bits,"incomplete payload")
        return ((data>>(8*(len(packed)-8-count)-start)) % (1<<(count*8))).to_bytes(count,"big")

    size = take(390,1)[0]
    pos = 408+8*size
    n,left = divmod(bits-pos-66,128)
    require(1<size and 1<=n<=8 and not left and take(398,size)[-1]==0,"unexpected proxy fields")
    text = take(398,size-1).decode("gb18030")
    require(text.isprintable(),"invalid text")
    pts = [list(struct.unpack("<dd",take(i,16))) for i in [186]+[pos+j*128 for j in range(n)]]
    require(all(math.isfinite(x) for p in pts for x in p) and len(set(map(tuple,pts)))==len(pts),
            "indeterminate arrow")
    return dict(h=raw["5"][0],owner=raw["330"][0],text=text,base=pts[0],tips=pts[1:])


def landings(scope, raw, edges):
    from panel_design import unique_landing
    arrow = decode(raw)
    plan = catalog(scope,edges)
    require(handle(arrow["owner"])==handle(scope["owner"]) and handle(arrow["h"])!=handle(scope["owner"])
            and handle(arrow["h"]) not in plan,
            "foreign or repeated annotation")
    plan = [dict(x,owner=arrow["owner"]) for x in plan.values()]
    parts = [unique_landing(dict(arrow,xy=p),plan) for p in arrow["tips"]]
    require(len(parts)==len(set(parts)),"repeat landing")
    return dict(arrow,parts=parts,
                snapshot=scope["snapshot"],source=key_of(raw))


def exchanges(labels, paths, systems, review=None):
    """Compare explicit alternatives for pre-reviewed rows. No circuit designation issued."""
    require(all(re.fullmatch("[A-Z]{1,3}[1-9][0-9]*",s) for s in labels)
            and len(labels)==len(set(labels)) and set(labels)==systems.keys() and
            len(labels) in {1,len(paths)} and 1<=len(paths)<=6 and
            len(set(map(handle,paths)))==len(paths),"incomplete correspondence")
    options = ([labels*len(paths)] if len(labels)==1 else permutations(labels))
    cases = [dict(zip(paths,order)) for order in options]
    first = systems[labels[0]]
    valid = (len(labels)==len(paths) and review and review["full"] is True and review["scope"]
             and review["bindings"]==paths and review["shared"]==review["other"]==[]
             and all(key_of(r)==key_of(first) for r in systems.values()) and all(x==first["use"] for x in paths.values())
             and first["use"] and first["wire"] in (["BV","4"],["BV","2.5"])
             and type(first["count"]) is int and first["count"]>0
             and first["pipe"] in ("RPE20","RPE25") and first["path"] in (["WC","CC"],["CC"]))
    return dict(possibilities=cases,invariant=first if valid else None,assignment=None,budget_m=None)


def purpose(roles, detail, terminals, scoped=()):
    """Classify independently scoped uses. Neither a wiring design nor an inferred connection."""
    allowed = {"power","control","supply_pe","local_bond","independent_bond"}
    hypotheses = set(scoped)
    require(len(roles)==2 and hypotheses<=allowed, "unrecognized design purpose")
    if (sorted(roles)==["bond_box","outlet"] and detail=="SEB"
            and set(terminals)=={"outlet","lamp"} and len(set(map(handle,terminals.values())))==2):
        hypotheses.add("local_bond")
    return dict(candidate=next(iter(hypotheses)) if len(hypotheses)==1 else None,
                alternatives=sorted(hypotheses),terminals=None,common_pipe=None,material=None,quantity=None,
                missing=["plan_terminal_map","material_by_interval","shared_path_review"])


def interior(scope, fragment, parent):
    """Strictly interior finite 3-D projection. Record observations; never adjust either bill."""
    require(len(catalog(scope,[fragment,parent]))==2, "different instance")
    small, = segments(fragment)
    host, = segments(parent)
    require(not small.sweep and not host.sweep,"signed line parameters only")
    axis = sub(host.b,host.a)
    t = sorted(dot(sub(p,host.a),axis)/dot(axis,axis) for p in (small.a,small.b))
    require(0<t[0]<t[1]<1 and all(passes(p,host) for p in (small.a,small.b)), "not interior")
    return dict(scope=scope,parts=[fragment["h"],parent["h"]],station=list(map(str,t)),
                mm=str(small.length),pipe=None,wire=None,deduction=None,duplicate=None)
