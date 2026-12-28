"""Fresh survey observations only. No approved quantities or guessed device ports.

See CONTINUITY.md for scope, invariants, failure states and acceptance.
"""
from collections import Counter, defaultdict
from decimal import Decimal as D, Context, localcontext
from fractions import Fraction
from itertools import combinations, pairwise, permutations
import math
import re

from auto_requests import _local_lines, _trace
from cad_capture import area
from legend_material import reservation
from cad_dxf import first, point
from contacts import CONTACT_EPSILON as EPS, residual
from dwelling_book import _end, _segment, index_view
from interval_geometry import at, cross, dot, line_cuts, sub
from power_components import _bindings
from power_schedule import _path
from socket_budget import key_of, require


def _projections(local, walls):
    """Finite projection. A nearest face can be unique and still not a contact."""
    out = []
    for doc in walls:
        choices = sorted(((residual(local+[0],w["v"]),name,path,w)
                          for name,path,w in _local_lines(doc)),key=lambda t:t[0][0])
        if not choices:
            continue
        (delta,t),name,path,w = choices[0]
        a,b = w["v"]
        u = sub(b[:2],a)
        runner = choices[1][0][0] if len(choices)>1 else None
        rivals = [p+[v["h"]] for (d,_),_,p,v in choices[1:] if d<=delta+EPS]
        out.append(dict(snapshot=doc["sha"],block=name,path=path+[w["h"]],wall=w,
                        projected_mm=list(at(a,b,t)[:2]),residual_mm=delta,runner_up_mm=runner,
                        unique=not rivals,interior=0<t<1,competitors=rivals,
                        runner_up_path=choices[1][2]+[choices[1][3]["h"]] if runner is not None else None,
                        axis="x" if u[1]==0 else "y" if u[0]==0 else "oblique",
                        tangent=[v/math.hypot(*u) for v in u]))
    matched = (len(walls)==len(out)==2 and out[0]["snapshot"]!=out[1]["snapshot"]
               and all(p["unique"] and p["interior"] for p in out)
               and out[0]["block"]==out[1]["block"]
               and sorted(out[0]["wall"]["v"])==sorted(out[1]["wall"]["v"]))
    return dict(projections=out,matched_pair=matched,
                exact_contact=matched and all(p["residual_mm"]<=EPS for p in out))


def _spec(row):
    keys = ("purpose","use","model","size","pipe","n","laying")
    if (all(row.get(k) for k in keys) and type(row["n"]) is int and row["n"]>0
            and not any(reservation(row[k])["observed"] for k in ("purpose","use"))):
        return {k:row[k] for k in keys}


def _interchange(paths,rows,segments):
    """Two independent runs. Either circuit assignment must have the same effect."""
    result = dict(paths=paths,assignments=[],circuit=None,quantity=None,if_separate=None,
                  physical_intervals_verified=None,service_ports=None,common_conduit=None)
    flat = [h for arm in paths for h in arm]
    if len(rows)!=2 or len(paths)!=2 or not all(paths) or len(set(flat))!=len(flat):
        return result
    seen, lengths = [], []
    try:
        for path in paths:
            length = D(0)
            for h in path:
                points = segments[h]
                for a,b in pairwise(points):
                    require(a!=b and a[2]==b[2]==0,"non-planar or empty interval")
                    _segment(_end(a)[:2],_end(b)[:2],seen)
                length += _path(dict(v=points),{})
            require(length>0,"empty leg")
            lengths.append(length)
    except (ValueError,KeyError):
        return result
    result["lengths_m"] = list(map(str,lengths))
    result["assignments"] = list(map(list,permutations(rows)))
    identical = [_spec(r) for r in rows.values()]
    if identical[0] and identical[0]==identical[1]:
        m = sum(lengths)
        result["if_separate"] = dict(spec=identical[0],pipe_m=str(m),wire_m=str(m*identical[0]["n"]))
    return result


def _walk(edges,h,i):
    """Starting at h[i], stop at first nontrivial node beyond h, preserving direction."""
    chain = []
    while h in edges and h not in chain:
        chain.append(h)
        stop = 1-i
        devices = edges[h]["devices"][stop]
        node = edges[h]["nodes"][stop]
        next_ends = [(k,j) for k,j in node if (k,j)!=(h,stop)]
        if devices or len(next_ends)!=1:
            reason = "branch" if len(next_ends)>1 else "device" if devices else "open"
            break
        h,i = next_ends[0]
    else:
        reason = "cycle" if h in edges else "boundary"
        devices = []
    return dict(chain=chain,devices=devices,stop=reason)


def _run(edges,seed):
    a,b = (_walk(edges,seed,i) for i in (0,1))
    return list(reversed(a["chain"]))+b["chain"][1:]


def _angle(u,v):
    return math.degrees(math.atan2(abs(cross(u,v)),dot(u,v)))


def _ends(w):
    v = w["v"]
    return [(v[0],v[1]),(v[-1],v[-2])]


def _geometry(gap,lines):
    a,b = (lines[h] for h in gap["parts"])
    _,i,j = min((math.dist(p,q),i,j) for i,(p,_) in enumerate(_ends(a))
                for j,(q,_) in enumerate(_ends(b)))
    (p,x),(q,y) = _ends(a)[i],_ends(b)[j]
    u,v,w = sub(p,x),sub(y,q),sub(q,p)
    bearings = [math.degrees(math.atan2(d[1],d[0])) for d in (u,v)]
    intersections = []
    for h in gap["crossers"]:
        t = float(Fraction(gap["station"][h]))
        pos = list(at(p,q,t))
        k, = [k for k,seg in enumerate(pairwise(lines[h]["v"])) if residual(pos,seg)[0]<=EPS]
        r,s = lines[h]["v"][k:k+2]
        angle = _angle(w,sub(s,r))
        intersections.append(dict(edge=h,segment=k,at_mm=pos,fraction=t,angle_deg=min(angle,180-angle),
                                  area=lines[h]["area"],connected=None))
    err = max(abs(cross(d,w))/math.hypot(*w) for d in (u,v))
    return (i,j),dict(endpoints_mm=[p,q],direction_deg=bearings,angle_deg=_angle(u,v),
                      lateral_mm=err,collinear=err<=EPS and min(dot(u,w),dot(v,w))>0,
                      intersections=intersections)


def _notes(cap):
    for h,obj in cap["raw"].items():
        if obj.get("60",["0"])!=["0"] or obj.get("67",["0"])!=["0"]:
            continue
        if h in cap.get("decoded",{}):
            _,text,pos,_ = cap["decoded"][h]
        elif first(obj,0) in ("TEXT","MTEXT") and "10" in obj and "20" in obj:
            text,pos = first(obj,1),point(obj)[:2]
        else:
            continue
        yield h,text,pos,first(obj,330)


def _covers(p,q,symbols,notes,owner):
    """Displayed symbol primitives; text anchors only, glyph extents remain unknown."""
    paths = []
    for items in symbols.values():
        for path,kind,data in items:
            if kind=="line":
                a,b = data
                hit = a[2]==b[2]==0 and line_cuts(p[:2],q[:2],a[:2],b[:2])
            elif kind=="bulge":
                hit = list(data[0].cuts(tuple(map(Fraction,p[:2])),tuple(map(Fraction,q[:2]))))
            else:
                # Bounding disc is conservative for partial arcs.
                hit = residual(data["wcs_center"],[p,q])[0] <= data["wcs_radius"]+EPS
            if hit:
                paths.append(path)
    text = [[h,label] for h,label,pos,k in notes if k==owner and residual(pos+[0],[p,q])[0]<=EPS]
    return dict(symbols=paths,text_anchors=text,full_text_extents=None,unparsed_proxy_coverage=None)


def _labels(trace,edges):
    candidates = defaultdict(set)
    for tip in trace["leaders"]:
        for ends in tip["landings"]:
            for h in ends:
                if h in edges:
                    for part in _run(edges,h):
                        candidates[part].update(tip["labels"])
    return candidates


def _compare(gap,lines,edges,labels,rows,cards,measured,cache,notes):
    ends,geo = _geometry(gap,lines)
    parts = gap["parts"]
    legs = []
    for h,i in zip(parts,ends):
        leg = _walk(edges,h,i)
        devs = [cards.get(k,{}).get("category") for k in leg["devices"]]
        arm = leg["chain"]
        leg.update(edge=h,end=i,labels=sorted(labels[h]),categories=devs,
                   measured=[k for k in arm if k in measured],
                   native_m=str(sum(_path(dict(v=lines[k]["v"]),{}) for k in arm)))
        legs.append(leg)
    claims = sorted(set.union(*(labels[h] for h in parts)))
    row = rows.get(claims[0],{}) if len(claims)==1 else {}
    stock = _spec(row)
    occlusion = _covers(*geo["endpoints_mm"],cache,notes,lines[parts[0]]["owner"])
    classes = ["A"]
    if occlusion["symbols"]:
        classes.append("D")
    if occlusion["text_anchors"]:
        classes.append("E")
    if len(claims)>1 or lines[parts[0]]["xd"]!=lines[parts[1]]["xd"]:
        classes.append("H")
    if any(leg["stop"] in ("branch","cycle","boundary") or len(leg["devices"])>1 for leg in legs):
        classes.append("I")
    status = "crossing_candidate" if len(classes)==1 and geo["collinear"] else "blocked"
    # The upstream reference may be only a survey seed. Never add it a second time.
    unlabelled = [leg for leg in legs if not leg["labels"] and not leg["measured"]]
    downstream = unlabelled[0] if len(unlabelled)==1 else None
    blank = D(gap["mm"])/1000
    drawn = D(downstream["native_m"]) if downstream else None
    scenarios = []
    if status=="crossing_candidate" and stock and drawn is not None:
        for name,m in (("drawn_only",drawn),("continuous_with_blank",drawn+blank),
                       ("blank_only",blank)):
            scenarios.append(dict(case=name,pipe_m=str(m),wire_m=str(m*stock["n"])))
    return dict(**gap,geometry=geo,legs=legs,status=status,classes=classes,occlusion=occlusion,
                drawn_m=str(drawn) if drawn is not None else None,blank_m=str(blank),
                row_candidates=claims,spec=stock,background={k:lines[k]["xd"] for k in parts},
                mutually_exclusive=scenarios,quantity=None,review=dict(
                    electrical=None,physical_conduit=None,each_core=None,blank_included=None,
                    installation=None,material_scope=None,branch_at_crossing=None))


def _mountings(view,scope,trace,lines,cards,index,levels,measured,vertical,hosts):
    sheet = scope["sheet"]
    title = index.get("sheets",{}).get(sheet,{}).get("attrs",{})
    rows = []
    edges = {e["h"]:e for e in trace["edges"]}
    for d in view["devices"]:
        h = d["h"]
        card = cards.get(h)
        if d["area"]!=scope["layout"] or not card or "local" not in d or h in hosts:
            continue
        local = d["local"]
        refs = _projections(local,levels.get("walls",[]))
        nearest = refs["projections"]
        transform = d["transform"]
        rot = transform["rotation"]
        axis = [math.cos(rot),math.sin(rot)]
        for p in nearest:
            p["parallel"] = abs(cross(axis,p["tangent"]))<=1e-12
            p["offset_mm"] = list(sub(local,p["projected_mm"]))
            p["area"] = area(p["projected_mm"],index["plans"]) if index.get("plans") else None
            if p["area"]!=scope["layout"]:
                refs.update(matched_pair=False,exact_contact=False)
        if not nearest:
            grade = "no_wall"
        elif any(not p["unique"] for p in nearest):
            grade = "competing_faces"
        elif any(not p["interior"] for p in nearest):
            grade = "corner_or_extension"
        elif any(p["area"]!=scope["layout"] for p in nearest):
            grade = "foreign_or_boundary"
        elif not refs["matched_pair"]:
            grade = "inconsistent_drawings"
        elif any(not p["parallel"] for p in nearest):
            grade = "symbol_orientation_review"
        elif refs["exact_contact"]:
            grade = "within_contact_precision"
        else:
            grade = "drawing_offset_candidate"
        ports = []
        by_end = defaultdict(list)
        for hit in view["hits"]:
            if hit["device"]==h:
                by_end[(hit["edge"],hit["end"])].append(hit)
        for (k,i),hits in sorted(by_end.items()):
            walk = _walk(edges,k,i)
            ports.append(dict(edge=k,end=i,area=lines[k]["area"],contacts=hits,**walk,
                              drawn_m=str(sum(_path(lines[z],view["scope"]) for z in walk["chain"]))
                              if walk["chain"] else None,measured=measured.get(k),
                              measured_vertical=(k,i) in vertical,actual_terminal=None))
        legend = index.get("legend",{}).get(card["model"])
        rise = None
        if legend and card["height"]==legend.get("height"):
            match = re.fullmatch(r"底边([0-9]+(?:\.[0-9]+)?)",card["height"] or "")
            if match and levels.get("level_source") and levels.get("floor")==scope["floor"]:
                rise = D(match[1])+D(levels["finish_m"])-D(levels["slab_m"])
        rooms = sorted((dict(r,distance_mm=math.dist(local,r["local"][:2]))
                        for r in index.get("rooms",{}).get(sheet,[]) if r["area"]==d["area"]),
                       key=lambda r:r["distance_mm"])
        rows.append(dict(sheet=sheet,device=h,location=card["id"],category=card["category"],
                         model=card["model"],legend=legend,ports=ports,local_mm=local,
                         native_mm=d["p"],transform=transform,unit=scope["unit"],scale=title.get("比例"),
                         projection_roundtrip_mm=math.dist(at_origin(local,scope["origin"]),d["p"][:2]),
                         coordinate_ulp_mm=max(math.ulp(z) for z in d["p"]),
                         drawing_resolution_mm=None,registration_error_mm=None,
                         actual_width_mm=None,actual_side=None,installed_height_m=None,
                         room_labels=rooms[:2],room=None,grade=grade,**refs,
                         if_floor_per_end_m=str(rise) if rise is not None else None,
                         if_distinct_unmeasured_ends_m=str(rise*sum(not p["measured_vertical"] for p in ports))
                         if rise is not None and ports and all(p["area"]==scope["layout"] for p in ports)
                         and any(not p["measured_vertical"] for p in ports) else None,
                         physical_vertical=None,wire_bundles=None,quantity=None))
    for rec in rows:
        rec["peer_residuals_mm"] = {p["device"]:p["projections"][0]["residual_mm"] for p in rows
                                    if p!=rec and p["matched_pair"] and p["model"]==rec["model"]}
    return rows


def at_origin(p,origin):
    return [x+y for x,y in zip(p,origin,strict=True)]


def _adjacent(rows,search):
    """Same-wall drawing alternatives only. Neither side nor physical pitch follows from XY."""
    for a,b in combinations(rows,2):
        distance = math.dist(a["local_mm"],b["local_mm"])
        if not search or distance>search or not a["matched_pair"] or not b["matched_pair"]:
            continue
        if [p["path"] for p in a["projections"]]!=[p["path"] for p in b["projections"]]:
            continue
        if a["transform"]["rotation"]!=b["transform"]["rotation"]:
            continue
        ports = a["ports"]+b["ports"]
        blockers = []
        if any(h in p["devices"] for h,z in [(a["device"],b),(b["device"],a)] for p in z["ports"]):
            blockers.append("drawn_connection")
        if a["ports"] and b["ports"]:
            blockers.append("check_independent_feeds")
        if any(p["area"]!=a["projections"][0]["area"] for p in ports):
            blockers.append("foreign_port")
        if len({p["measured"] for p in ports if p["measured"]})>1:
            blockers.append("different_circuits")
        delta = None
        if a["if_floor_per_end_m"] and b["if_floor_per_end_m"]:
            delta = str(abs(D(a["if_floor_per_end_m"])-D(b["if_floor_per_end_m"])))
        yield dict(devices=[a["device"],b["device"]],drawing_spacing_mm=distance,blockers=blockers,
                   if_height_change_m=delta,measured_spacing_mm=None,side=None,feed=None,
                   wall_connection_m=None,quantity=None)


def _junctions(lines,edges):
    """Differentiate drawn X, end-on-line, multiway nodes and overlapping limits."""
    for h,k in combinations(lines,2):
        if h not in edges and k not in edges:
            continue
        for a,b in pairwise(lines[h]["v"]):
            for c,d in pairwise(lines[k]["v"]):
                if any(p[2] for p in (a,b,c,d)) or a==b or c==d:
                    continue
                ts = line_cuts(*(p[:2] for p in (a,b,c,d)))
                if not ts:
                    continue
                pos = list(at(a,b,ts[0]))
                end = [any(math.dist(pos,p)<=EPS for p,_ in _ends(lines[x])) for x in (h,k)]
                if all(end) and len(ts)==1:
                    continue
                cls = "I" if len(ts)>1 else "C" if any(end) else "B"
                yield dict(parts=[h,k],at_mm=pos,classification=cls,connection=None)
    seen = set()
    for e in edges.values():
        for n in e["nodes"]:
            key = tuple(sorted(map(tuple,n)))
            if len(n)>2 and key not in seen:
                seen.add(key)
                yield dict(ends=n,classification="C",connection=None)


def _dual(tip,edges,lines,labels,rows):
    paths = []
    for group in tip["landings"]:
        if len(group)!=1 or group[0] not in edges:
            continue
        run = _run(edges,group[0])
        if all(labels[k]==set(tip["labels"]) and all(len(node)<=2 for node in edges[k]["nodes"])
               and all(len(devices)<=1 for devices in edges[k]["devices"]) for k in run):
            paths.append(run)
    selected = {code:rows[code] for code in tip["labels"] if code in rows}
    coords = {h:w["v"] for h,w in lines.items() if not w.get("bulge")}
    return _interchange(paths,selected,coords)


def _validate(info,config,components,cap):
    r = info["request"]
    scope,q = r["scope"],r["schedule"]
    inv = q["inventory"]
    pin = key_of(r)
    require(type(r["version"]) is int and r["version"]==1 and scope["unit"]=="mm"
            and scope["space"]=="ModelSpace" and r["survey"]["site"]==key_of(scope)
            and scope["dwelling"]==inv["dwelling"] and inv["layout"]==scope["layout"]
            and key_of(inv)==q["inventory_pin"]==key_of(cap["inventory"])
            and key_of(q["rows"])==r["survey"]["diagram"]==key_of(cap["rows"])
            and scope["sheet"]==cap["power"],"unbound continuity survey")
    selection = ("project","building","revision","floor","dwelling","layout","snapshot","dxf")
    require(all(config.get(k,scope[k])==scope[k] for k in selection)
            and config["quantity"].get("floor",scope["floor"])==scope["floor"]
            and config["quantity"].get("decision")==r["decision"],"foreign configuration")
    if "index" in cap:
        require(all(cap["index"][k]==scope[k] for k in ("project","snapshot","dxf","dwelling")),
                "unbound source index")
    if components is not None:
        require(components["review"]==pin and components["scope"]==scope,
                "foreign component review")
    return r,scope,q,pin


def analyze(info,config,components,cap):
    """New, non-additive engineering comparisons, never a billing input."""
    with localcontext(Context(prec=220)):
        r,scope,q,pin = _validate(info,config,components,cap)
        rows = {row["label"]:row for row in q["rows"]}
        partial = components["partial"] if components else {}
        measured = {k:code for code,part in partial.items() for k in part["edges"]}
        vertical = {(e["edge"],e["end"]) for part in partial.values()
                    for e in part["events"] if e["kind"]=="vertical"}
        hosts = {f["arm"]["socket"] for f in r["feeds"] if f["arm"]}
        notes = list(_notes(cap))
        gaps,shared,open_ends,junctions,questions = [],[],[],[],[]
        patterns = {}
        mounts = []
        for v in q["inventory"]["views"]:
            s = v["scope"]
            sheet = s["sheet"]
            if sheet not in info.get("unit_sheets",[scope["sheet"]]):
                continue
            require(r["survey"]["views"][sheet]==key_of(v)
                    and all(s[k]==scope[k] for k in ("snapshot","project","building","floor",
                                                     "revision","unit","parent","space","dxf")),
                    "foreign branch view")
            trace = _trace(index_view(v,key_of(v)),scope["layout"],cap["raw"],cap["decoded"])
            require(key_of(trace)==key_of(info["traces"][sheet]),"changed branch trace")
            edges = {e["h"]:e for e in trace["edges"]}
            lines = {w["h"]:w for w in v["wires"]}
            labels = _labels(trace,edges)
            cards = {}
            if sheet==scope["sheet"]:
                cards = {k:b[0] for k,b in _bindings(q,dict(v,scope=scope)).items()}
                mounts = _mountings(v,scope,trace,lines,cards,cap.get("index",{}),
                                    config["quantity"],measured,vertical,hosts)
            for tip in trace["leaders"]:
                if tip.get("composite"):
                    common = _dual(tip,edges,lines,labels,rows)
                    shared.append(dict(sheet=sheet,leader=tip,**common))
            observations = [_compare(g,lines,edges,labels,rows,cards,measured,
                                     cap.get("_symbols",{}).get(sheet,{}),notes) for g in trace["gaps"]]
            patterns[sheet] = sorted(float(g["mm"]) for g in observations)
            uses = Counter((leg["edge"],leg["end"]) for g in observations for leg in g["legs"])
            for g in observations:
                if any(uses[leg["edge"],leg["end"]]>1 for leg in g["legs"]):
                    g["classes"].append("I")
                    g.update(status="ambiguous",mutually_exclusive=[])
                gaps.append(g)
                questions.append(dict(code="/".join(g["row_candidates"]) or "留白",object=" / ".join(g["parts"]),
                                      issue="是否无接点跨越 "+"/".join(g["crossers"])+"？另核导管、各芯及补长依据",
                                      effect="图示留白 %.6f m，比较情景互斥"%float(g["blank_m"])))
            junctions.extend(dict(sheet=sheet,**j) for j in _junctions(lines,edges))
            for h,e in edges.items():
                for i,node in enumerate(e["nodes"]):
                    if (h,i) not in uses and len(node)==1 and not e["devices"][i]:
                        open_ends.append(dict(sheet=sheet,edge=h,end=i,at_mm=lines[h]["v"][-i],
                                              alternatives=["F","G"],termination=None))
        return dict(version=1,scope=scope,binding=pin,gaps=gaps,widths_mm=patterns,
                    installations=mounts,adjacent=list(_adjacent(mounts,config.get("neighbour_search_mm"))),
                    junctions=junctions,open_ends=open_ends,shared_specs=shared,
                    reserved=[dict(row=k,source=row["h"],use=row["use"],installed=None,quantity=None)
                              for k,row in rows.items() if reservation(row["use"])["status"]=="positive"],
                    questions=questions,total=None,aggregatable=False)
