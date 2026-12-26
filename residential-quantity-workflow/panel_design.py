"""Object-bound design feeders. A design row never creates a physical port."""
from decimal import Decimal as D
from fractions import Fraction as F
import re

from dwelling_inventory import require
from interval_geometry import decimal, dot, segments, sub, xy
from route_intervals import key_of
from slab_sources import handle
import panel_outgoing as panel


def unique_landing(leader, edges):
    """Use the finite geometry of the full, independently captured plan."""
    p = xy(leader["xy"])
    tol = F(1, 10**6)
    occupied = {handle(leader["h"])}
    hits = []
    for edge in edges:
        if handle(edge["owner"]) != handle(leader["owner"]):
            continue
        h = handle(edge["h"])
        require(h not in occupied, "repeated plan identity")
        occupied.add(h)
        if edge.get("hidden"):
            continue
        for seg in segments(edge):
            if seg.sweep:
                r = sub(p, seg.center)
                if abs(decimal(dot(r, r)).sqrt()-decimal(seg.radius2).sqrt()) > decimal(tol):
                    continue
                u = seg.arc_parameter(p)
            else:
                v = sub(seg.b[:2], seg.a[:2])
                w = sub(p, seg.a[:2])
                require(dot(v, v) > 0, "vertical projection")
                u = dot(w, v)/dot(v, v)
                e = sub(w, [u*x for x in v])
                if dot(e, e) > tol**2:
                    continue
            if 0 <= u <= 1:
                require(0 < u < 1, "leader at a vertex")
                hits.append(h)
    require(len(hits) == 1, "no unique circuit leader")
    return hits[0]


def validate_service(sub, decision, lead, edges, model, section):
    panel.shape(decision, "subject household interval role conductors notes directive system material "
                          "demand_kw source frame version service")
    panel.shape(lead, "h owner text xy snapshot frame version drawing source visible")
    r = sub["route"]
    require(key_of(decision["subject"]) == key_of(sub) and decision["system"] == sub["system"]
            and decision["household"] == [sub["apartment"], sub["configuration"], decision["demand_kw"]]
            and panel.number(decision["demand_kw"]) > 0 and panel.digest(decision["source"])
            and decision["directive"] == "reviewed_dwelling_lighting_feeder"
            and decision["role"] == "ordinary_lighting" and decision["notes"] == []
            and decision["material"] == [model, section] and decision["conductors"] == ["L","N","PE"]
            and key_of(decision["interval"]) == key_of([0,1]), "foreign or unresolved service decision")
    require(lead["visible"] is True and panel.digest(lead["source"])
            and lead["snapshot"] == r["snapshot"] and lead["drawing"] == r["drawing_id"]
            and lead["owner"] == r["owner"] and lead["frame"] == decision["frame"]
            and lead["version"] == decision["version"]
            and lead["text"] == decision["service"] == sub["circuit"]
            and re.fullmatch("WL[1-9][0-9]*", lead["text"])
            and unique_landing(lead, edges) == handle(r["handle"]), "foreign or ambiguous feeder")


def binding(row, sub, facts, survey):
    proof = facts["design"]
    panel.shape(proof, "decision leader origin schedule")
    decision, lead = proof["decision"], proof["leader"]
    schedule = proof["schedule"]
    panel.shape(schedule, "designation system phase phase_handle demand_handle demand_kw")
    require(proof["origin"] == key_of([decision, lead, schedule])
            and schedule["system"] == sub["system"] and schedule["phase"] == "L.N.PE"
            and schedule["designation"] == decision["household"]
            and schedule["demand_kw"] == decision["demand_kw"]
            and sub["system"]["revision"] == decision["version"]
            and survey["frame"]["h"] == decision["frame"], "different plan or system row")
    role_ids = [schedule["phase_handle"], schedule["demand_handle"], sub["system"]["handle"],
                sub["system"]["configuration"], sub["system"]["frame"]]
    require(len(set(map(handle,role_ids))) == len(role_ids), "duplicate system source")
    require(handle(lead["h"]) not in {handle(sub[k]["handle"]) for k in ("panel","lamp")}
            and facts["service"]["outlet"] == sub["circuit"]
            and facts["service"]["conductors"] == decision["conductors"], "design outlet conflict")
    validate_service(sub,decision,lead,survey["all_wire_edges"],row["model"],row["section_mm2"])
    return dict(design_circuit=sub["circuit"], leader=lead, decision=decision, installed_terminal=None)


def reference_size(text):
    m = re.fullmatch(r"嵌墙暗装，底边距地([0-9]+(?:[.][0-9]+)?)m\r?\n"
                     r"参考尺寸（宽x高x厚）:([1-9][0-9]*)x([1-9][0-9]*)x([1-9][0-9]*)（mm）", text)
    require(m and panel.number(m[1]) > 0, "unknown dimensions or exception")
    return m.groups()


def outlet(start, end, base, wall, width_mm, opening=None):
    """Intersect a native approach with a finite, room-facing mounting segment."""
    from interval_geometry import at, cross
    a, b = map(xy, wall)
    start, end, base = map(xy, (start,end,base))
    v, w = sub(end,start), sub(b,a)
    den = cross(v,w)
    require(den and width_mm > 0, "invalid wall or approach")
    t = cross(sub(a,start),w)/den
    p = at(start,end,t) if opening is None else xy(opening)
    u = dot(sub(p,a),w)/dot(w,w)
    require(0 <= u <= 1 and t <= F(1,10**9) and cross(sub(p,a),w)**2 <= dot(w,w)*F(1,10**12)
            and 4*dot(sub(p,base),w)**2 <= F(width_mm)**2 * dot(w,w)
            and cross(sub(base,a),w)**2 <= dot(w,w)
            and dot(sub(end,p),v) > 0, "unlocated or out-of-face port")
    return p


def registered_wall(proof, survey):
    path, tr = proof["wall"], proof["architecture"]
    root = survey["root_insert"]
    require(len(path) >= 2 and tr["source_path"][0] == root["h"]
            and [p["h"] for p in path[:-2]] == tr["target_path"][:-1]
            and [p["h"] for p in path] == proof["wall_path"]
            and path[-1]["t"] in ("LINE","LWPOLYLINE") and len(path[-1]["v"]) == 2
            and all(p["visible"] is True for p in path), "different wall instance")
    for p in path[:-1]:
        require(p["t"] == "INSERT" and p["s"] == [1,1] and p["r"] == 0
                and p["base"] == [0,0], "unsupported wall transform")
    origin = xy(root["p"][:2])
    world = [sum(F(i["p"][k]) for i in path[:-1]) for k in (0,1)]
    require(tr["scale"] == 1 and tr["angle_rad"] == 0 and tr["holdout_max_mm"] <= 1
            and all(abs(x-y-row[2]) < 1e-6 for x,y,row in zip(world,origin,tr["matrix"])),
            "unregistered wall")
    return [tuple(x+y for x,y in zip(origin,xy(v[:2]))) for v in path[-1]["v"]]


def floor_check(base, proof):
    atlas, floor = proof["atlas"], proof["floor"]
    scope = atlas["scope"]
    label = str(floor["floor"])
    layer, low, high = floor["structural_table_cells"]
    require(all(scope[k] == base["scope"][k] for k in ("identity","dwelling","building","floor"))
            and atlas["manifest_sha256"] == base["inputs"]["manifest"]
            and atlas["structure"]["sha256"] == scope["structure"]["snapshot"]
            and label == scope["floor"] == layer["raw"] and proof["slab_level"] == scope["slab_level"]
            and floor["architectural_level_label"]["raw"] == label+"F"
            and len({i["handle"] for i in (layer,low,high)}) == 3
            and layer["owner_definition"] == low["owner_definition"] == high["owner_definition"]
            and low["xy_in_owner"][1] < layer["xy_in_owner"][1] < high["xy_in_owner"][1],
            "wrong floor or structural datum")
    lower, upper, finish = (panel.number(i["raw"]) for i in (low,high,floor["architectural_reference"]))
    require(upper-lower == panel.number(floor["structural_height_m"]) > 0
            and finish-lower == panel.number(floor["nominal_difference_m"])
            and proof["level_basis"] == [scope["datum"],proof["datum"],"same_zero"]
            and proof["finish_kind"] == "ordinary", "different floor reference")
    return upper, finish


def slab_profile(proof, points, scope):
    import slab_sources
    import slab_transition as slab
    from interval_geometry import ring, Segment
    atlas, tr = proof["atlas"], proof["structure"]
    require(all(tr[k] == atlas[k] for k in ("source_path","target_path"))
            and tr["scale"] == 1 and tr["angle_rad"] == 0 and tr["holdout_max_mm"] <= 1
            and all(abs(row[2]+inv[2]) < 1e-6 for row,inv in zip(tr["matrix"][:2],tr["inverse"])),
            "different slab instance")
    zones, polygons = slab_sources.footprints(atlas,tr["inverse"])
    x,y,u,v = scope["locator"]["window"]
    window = ring([[x,y],[u,y],[u,v],[x,v]])
    parts = [Segment((*p,0),(*q,0),0) for p,q in zip(points,points[1:])]
    sections, _ = slab.split(parts,zones,polygons,ring(tr["holdout_hull"]),window)
    tops, _ = slab.levels(zones,atlas["scope"]["datum"])
    order, events, issues = slab.transitions(sections,zones,tops,[scope,proof["wall_path"],str(points)])
    require(order and not issues and all(e["absolute_mm"] is not None for e in events),
            "unresolved structural elevation or transition")
    return sections, events, tops[order[-1]][0]/1000


def entry(base, row, sub, survey, domain, proof):
    from dwelling_inventory import index
    from measurement import reference, adjusted
    from contacts import symbol_geometry
    from interval_geometry import Segment
    require(proof["route"] == sub["route"] and proof["panel"] == sub["panel"]
            and proof["system"] == sub["system"] and proof["survey"] == base["inputs"]["sources"]["survey"]
            and proof["conflicts"] == proof["included"] == [] and proof["side"] == "top"
            and proof["opening"] == proof["known_opening"], "different or occupied entry")
    bottom, width, height, depth = reference_size(proof["note"])
    require([width,height,depth] == proof["face_mm"], "different panel face")
    devices = index(survey["device_instances"])
    line = index(survey["all_wire_edges"])[sub["route"]["handle"]]
    side = 0 if sub["end"] == "start" else 1
    require(len(segments(line)) == 1 and not segments(line)[0].sweep, "unsupported approach")
    insert = devices[sub["panel"]["handle"]]
    issues = []
    lines = {g["member_path"][-1]:g["wcs"] for t,g in symbol_geometry(insert,survey["geometry_definitions"],issues)
             if t == "LINE" and g["visibility"] == "reported" and len(g["member_path"]) == 2}
    require(not issues and insert["owner"] == sub["panel"]["owner"], "unsupported box geometry")
    start, end = [v[:2] for v in line["v"][::1 if not side else -1]]
    back = [p[:2] for p in lines[proof["back"]]]
    front = [p[:2] for p in lines[proof["front"]]]
    mid = tuple((a+b)/2 for a,b in zip(*map(xy,back)))
    require(all(abs(x-y) <= 1e-6 for x,y in zip(mid,insert["p"]))
            and proof["front"] != proof["back"], "different box symbol")
    native_end = outlet(start,end,start,front,D(width))
    require(all(abs(x-y) <= 1e-6 for x,y in zip(native_end,start)), "missing front contact")
    projected = outlet(start,end,mid,back,D(width))
    wall = registered_wall(proof,survey)
    port = outlet(start,end,mid,wall,D(width),proof["opening"])
    spec = dict(end="start" if side else "end",method="lamp_center",device=sub["lamp"],member_path=proof["circle"])
    _, center = reference(spec,row,devices,survey,line)
    lamp = xy(center[:2])
    points = [lamp,port]
    selection = [[*(decimal(q) for q in p), line["v"][0][2]] for p in points]
    adjusted(line,selection if side else selection[::-1],domain)
    horizontal = Segment(lamp,port,0).length/1000
    upper, finish = floor_check(base,proof)
    sections, events, top = slab_profile(proof,points,sub["scope"])
    require(top == upper and top == panel.number(proof["entry_top"]), "different box slab")
    rise = sum((D(e["absolute_mm"])/1000 for e in events),D(0))
    vertical = top-finish-D(bottom)-D(height)/1000
    require(vertical > 0, "inverted panel")
    return dict(reference_m=str(Segment(lamp,projected,0).length/1000), horizontal_design_m=str(horizontal),
                vertical_m=str(vertical), rise_m=str(rise), path_m=str(horizontal+rise+vertical),
                width_m=str(D(width)/1000),height_m=str(D(height)/1000), finish_m=str(finish), top_m=str(top),
                entry_mm=[str(decimal(v)) for v in port], lamp_mm=[str(decimal(v)) for v in lamp],
                wall_path=proof["wall_path"], events=events, sections=sections)


def per_wire(rows):
    """Validated schedules only. Keep past amounts separate from the new debit."""
    events, faces, ends, circuits, routes = [], {}, set(), set(), {}
    for row in rows:
        panel.shape(row, "panel route end circuit model section cores included width_m height_m prior source face")
        box, route = (panel.identity(row[k]) for k in ("panel","route"))
        require(box["snapshot"] == route["snapshot"] and box["handle"] != route["handle"]
                and box["project_id"] == route["project_id"] and box["drawing_id"] == route["drawing_id"]
                and box["owner"] == route["owner"] and row["end"] in ("start","end")
                and panel.digest(row["source"]) and int(row["source"],16) and row["face"] in ("reference","actual"),
                "unbound reserve end")
        b, r = [(i["snapshot"],i["handle"]) for i in (box,route)]
        require(b not in routes and r not in faces, "mixed panel and route identity")
        c = b, panel.terminal_key(row["circuit"])
        w,h = (panel.number(row[k]) for k in ("width_m","height_m"))
        face = key_of(box),row["face"],w,h
        end = r,row["end"]
        require(w > 0 and h > 0 and faces.setdefault(b,face) == face and end not in ends
                and (b,r) not in ends and c not in circuits, "duplicate or competing panel face")
        ends.update((end,(b,r)))
        circuits.add(c)
        inside = panel.conductors(row["included"])
        cores = panel.conductors(row["cores"])
        booked = row["prior"]
        unit, _ = panel.panel_wire_reserve(w,h,len(inside),allowed=True)
        signature = key_of(route),row["model"],row["section"],cores
        require(cores and inside <= cores and isinstance(booked,dict) and set(booked) <= inside
                and all(panel.number(v) == unit for v in booked.values())
                and panel.number(row["section"]) > 0 and row["model"]=="BV"
                and routes.setdefault(r,signature) == signature, "unreconciled conductor schedule")
        for wire in sorted(cores):
            value = unit if wire in inside else D(0)
            events.append(dict(id=key_of([box,route,row["end"],wire]),panel=box,route=route,end=row["end"],
                               model=row["model"],section=row["section"],circuit=row["circuit"],wire=wire,
                               counted_m=str(value),new_m=str(value if wire not in booked else D(0)),
                               prior_m=booked.get(wire),source=row["source"]))
    return events


ROLES = {"service","index","design","projection","policy","schedule","contract","combination"}


def covered(facts):
    require(set(facts) == ROLES, "incomplete panel design review")
    rule = facts["policy"]
    panel.shape(rule, "basis decision participation options mode entitlement")
    require(rule["mode"] == "reference_top_wall" and rule["decision"] == facts["design"]["decision"]["source"]
            and rule["basis"] == key_of({k:facts[k] for k in ROLES-{"policy"}})
            and rule["participation"] == facts["schedule"]["included"], "incomplete or stale decision")
    d = facts["design"]
    p = facts["projection"]
    require(rule["entitlement"] == key_of([d["decision"], p, d["leader"], facts["schedule"],facts["contract"]]),
            "unapproved scope, entry or wire allocation")
    return rule


def calculate(base, row, sub, facts, wires, observations, survey, domain, result):
    rule = covered(facts)
    independent_basis(sub,facts)
    result.update(binding(row, sub, facts, survey))
    p = facts["projection"]
    options = [dict(code=c["code"],size=c["size"],methods=c["methods"]) for c in row["conduits"]]
    require(options and rule["options"] == [dict(observation=c, wire_basis=rule["basis"]) for c in options]
            and all(i["value"] in ("WC","CC") for i in row["system_fields"]["methods"])
            and sorted(i["value"] for i in row["system_fields"]["methods"]) == ["CC","WC"],
            "different route or unresolved wire effect")
    result.update(entry(base,row,sub,survey,domain,p))
    result["path_wire_m"] = panel.exact(result["path_m"],row["count"])
    schedule = facts["schedule"]
    face = (D(result["width_m"]), D(result["height_m"]))
    amount = panel.allowance(base,sub,facts,wires,face,observations)
    debit = dict(panel=sub["panel"],route=sub["route"],end=sub["end"],circuit=sub["circuit"],
                 model=row["model"],section=row["section_mm2"],cores=sorted(wires),included=schedule["included"],
                 width_m=result["width_m"],height_m=result["height_m"],face="reference",prior={},source=rule["decision"])
    events = per_wire([debit])
    require(sum(D(i["new_m"]) for i in events) == D(amount), "different wire allowance")
    result.update(allowance_m=amount,allowance_events=events,
                  member_wire_m=panel.total([result["path_wire_m"],amount]),basis=rule["basis"],
                  horizontal_mode="replace_native", review_kind="panel_design_v2")
    panel.combine(base,row,sub,facts["combination"],result,p["datum"])


def translation(tr):
    a,b = tr["matrix"], tr["inverse"]
    for matrix in (a,b):
        require(isinstance(matrix,list) and len(matrix)==3
                and all(isinstance(v,list) and len(v)==3 and all(type(x) in (int,float) for x in v)
                        for v in matrix)
                and matrix[0][:2]==[1,0] and matrix[1][:2]==[0,1] and matrix[2]==[0,0,1],
                "unsupported transformation")
    require(all(abs(u[2]+v[2]) < 1e-6 for u,v in zip(a[:2],b[:2])), "inconsistent registration")


def raw_field(records, h, owner, kind):
    pairs = records[h]
    def values(code):
        return [v for k,v in pairs if k==code]
    require(values(0)==[kind] and values(5)==[h] and values(330)==[owner]
            and values(60) in ([],["0"]), "unlocated source role")
    if kind=="TEXT":
        value, = values(1)
        return value
    if kind=="ACAD_TABLE":
        return values(1)[0]


def independent_basis(sub, facts):
    """A route review may not redefine the decision or the captured plan."""
    from hashlib import sha256
    from slab_sources import decode
    root = panel.REVIEWS
    index = decode(panel.authority_bytes(root / ("basis-"+key_of(sub)+".json")))
    panel.shape(index,"subject decision evidence components participation method note")
    require(index["subject"] == sub and index["method"] == "design_wall_top"
            and index["participation"] == facts["schedule"]["included"]
            and index["components"] == key_of([facts["design"],facts["projection"],facts["service"],
                                              facts["contract"],facts["schedule"],facts["index"]]),
            "different independent design authority")
    for name in ("decision","evidence"):
        digest = index[name]
        require(panel.digest(digest), "invalid independent source")
        raw = panel.authority_bytes(root/(digest+".source"))
        require(sha256(raw).hexdigest() == digest, "changed source")
        if name=="evidence":
            cap = decode(raw)
    spec, p = facts["design"], facts["projection"]
    lead, schedule = spec["leader"], spec["schedule"]
    scope, system = sub["scope"], sub["system"]
    source = cap["scope"]
    require(index["decision"] == spec["decision"]["source"]
            and source["dwelling"] == scope["dwelling"] and str(source["floor"]) == scope["floor"]
            and source["drawing"]["building"] == scope["building"]
            and cap["sources"]["dwg"]["sha256"] == sub["route"]["snapshot"] == system["snapshot"]
            and cap["sources"]["survey"]["sha256"] == p["survey"]
            and cap["frames"][system["drawing_id"]]["title"] == system["frame"]
            and cap["frames"][sub["route"]["drawing_id"]]["title"] == lead["frame"],
            "foreign design capture")
    for k in ("structure","architecture"):
        translation(p[k])
        require(key_of(p[k]) == key_of(cap["registration"][k]), "registration mismatch")
    require(key_of([p["atlas"],p["floor"],p["wall"]]) ==
            key_of([cap["slab"]["atlas"],cap["floor"],cap["wall"]["architectural"]]),
            "different structural or wall source")
    records = cap["electrical"]
    for h in (lead["h"],index["note"]):
        raw_field(records,h,system["owner"],"ACAD_PROXY_ENTITY")
    proxy = cap["leaders"][lead["h"]]
    note = cap["leaders"][index["note"]]
    require(note["class"]=="TCH_MTEXT" and note["text"]==p["note"] and
            proxy["class"]=="TCH_MULTILEADER" and proxy["text"] == lead["text"] and
            proxy["source310_sha256"]==lead["source"] and key_of(proxy["xy"]) == key_of(lead["xy"])
            and raw_field(records,schedule["phase_handle"],system["owner"],"TEXT")==schedule["phase"]
            and raw_field(records,schedule["demand_handle"],system["owner"],"ACAD_TABLE")==schedule["demand_kw"],
            "different source cells")
