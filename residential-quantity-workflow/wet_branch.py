"""Conditional wet-room measurements, separate from the approved ledger."""
from decimal import Decimal as D, localcontext
from math import dist
import re

from dwelling_inventory import require
from interval_geometry import dot, sub, cross, xy, ring, locate, decimal, at
from route_intervals import key_of


def line(e):
    a,b = e["v"]
    require(e["visible"] is True and a != b, "unreported line")
    return xy(a[:2]),xy(b[:2])


def project(p,a,b):
    v = sub(b,a)
    t = dot(sub(p,a),v)/dot(v,v)
    return t, at(a,b,t)


def face(base, center, room, vertices):
    """Correlation of drawing symbols, never an electrical-contact tolerance."""
    wall,opening,leaf,arc = (room[k] for k in ("wall","opening","leaf","arc"))
    backs = room["opposite"]
    entities = [wall,opening,leaf,arc,*backs,*room["jamb"],*room["tee"]]
    require(all(e["visible"] is True for e in entities)
            and len({e["h"] for e in entities}) == len(entities), "ambiguous architecture")
    a,b = line(wall)
    p,q = xy(base),xy(center)
    t, foot = project(p,a,b)
    require(0 < t < 1 and dist(foot,p) < .001 and dist(p,q)>0, "jamb, opening or other wall")
    direction = sub(q,p)
    require(abs(dot(direction,sub(b,a))) < .001*dist(a,b), "wrong symbol orientation")
    opposite = [line(e) for e in backs]
    depths, offsets = [], []
    for c,d in opposite:
        require(abs(cross(sub(d,c),sub(b,a))) < .001*dist(a,b), "different wall pair")
        u, other = project(foot,c,d)
        require(dot(direction,sub(other,foot)) < 0, "symbol faces into wall")
        depths.append(dist(other,foot))
        offsets.append(u)
    require(depths and max(depths)-min(depths)<.001 and min(depths)>0, "missing opposite evidence")
    if not any(0 <= u <= 1 for u in offsets):
        require(len(room["tee"]) >= 2 and min(offsets)<0 and max(offsets)>1
                and all(any(dist(x,y)<.001 for e in room["tee"] for x in line(e) for y in pair)
                        for pair in opposite), "unproven wall junction")
    u,v = line(opening)
    require(min(dist(x,y) for x in (u,v) for y in (a,b)) < .001 and len(room["jamb"]) == 2
            and all(any(dist(x,y)<.001 for e in room["jamb"] for y in line(e)) for x in (u,v))
            and abs(cross(sub(v,u),sub(b,a))) < .001*dist(a,b)
            and not 0 <= project(foot,u,v)[0] <= 1, "door does not delimit wall")
    hinge = xy(arc["center"])
    width = dist(u,v)
    require(min(dist(x,hinge) for x in (u,v)) < max(depths)
            and 0 < width-max(depths) <= arc["radius"] <= width+max(depths)
            and min(dist(x[:2],hinge) for x in leaf["v"]) < max(depths)
            and min(abs(dist(x[:2],hinge)-arc["radius"]) for x in leaf["v"]) < max(depths),
            "different leaf or swing")
    polygon = ring(vertices)
    other = project(foot,*opposite[0])[1]
    far = sub(other,direction)
    near_side, far_side = locate(q,polygon), locate(far,polygon)
    require({near_side,far_side} == {"inside","outside"}, "ambiguous room boundary")
    return dict(side=near_side, wall=wall["h"], opposite=[e["h"] for e in backs], door=opening["h"],
                jamb_distance_mm=min(dist(x,foot) for x in (u,v)), station=str(t),
                mounting_error_mm=dist(p,foot),base_mm=[str(decimal(x)) for x in p])


def installation(data, target, observation):
    from contacts import symbol_geometry
    import wet_control
    profile = data["rooms"][target]
    s = data["identity"]
    r = observation["segment"]
    i = wet_control.switch_index(r)
    require(r["identity"]["handle"] == target and all(r["identity"][k] == s[k] for k in
            ("project_id","drawing_id","snapshot","space","parent_path","owner"))
            and r["ends"][i]["handle"] == profile["switch"]
            and r["ends"][1-i]["handle"] == profile["lamp"], "foreign device pair")
    symbol = data["devices"][profile["switch"]]
    room_text, = profile["label"]["contains_texts"]
    require(room_text["raw"]=="卫生间" and room_text["path"][-1]==room_text["handle"]
            and locate(xy(room_text["wcs"]),ring(profile["label"]["polygon_wcs"]))=="inside",
            "unconfirmed room")
    lamp_device = data["devices"][profile["lamp"]]
    require(lamp_device["h"]==profile["lamp"] and lamp_device["owner"]==s["owner"]
            and not lamp_device["hidden"] and not symbol["hidden"], "unconfirmed luminaire")
    require(symbol["h"] == profile["switch"] and symbol["owner"] == s["owner"]
            and symbol["p"] == observation["symbol_trace"]["path"]["v"][i], "foreign switch")
    definitions = data["symbols"]["definitions"]
    issues = []
    seen = [g for k,g in symbol_geometry(symbol,{m["name"]:m for m in definitions.values()},issues)
            if k=="CIRCLE" and g["visibility"]=="reported"]
    require(not issues and len(seen)==1, "missing or competing symbol face")
    origin = xy(s["offset"][:2])
    p = sub(xy(symbol["p"][:2]),origin)
    q = sub(xy(seen[0]["wcs_center"][:2]),origin)
    hatch, boundary, label = profile["hatch"],profile["outline"],profile["label"]
    vertices = [v[:2] for v in boundary["v"]]
    require(hatch["visible"] and boundary["visible"] and label["boundary_handles"]==[boundary["h"]]
            and label["hatch"] == hatch["h"] and label["hatch_path"][:-1] == label["boundary_path"][:-1]
            and label["hatch_path"][-1] == hatch["h"] and label["boundary_path"][-1]==boundary["h"]
            and len(hatch["paths"])==1 and hatch["paths"][0]["entities"]==[boundary["h"]]
            and [e["v"] for e in hatch["paths"][0]["edges"]] ==
                [[a,b] for a,b in zip(vertices,vertices[1:]+vertices[:1])], "wrong room evidence")
    lamp = sub(xy(observation["symbol_trace"]["path"]["v"][1-i][:2]),origin)
    hits = [h for h,e in data["rooms"].items()
            if locate(lamp,ring([v[:2] for v in e["outline"]["v"]])) != "outside"]
    require(hits==[target], "ambiguous wet room")
    return dict(face(p,q,profile,vertices),room=label["boundary_path"],device=symbol["h"],
                lamp=profile["lamp"],symbol=seen[0]["member_path"],input=key_of(profile))


def components(route, tops, switch_first, finish, height, existing=()):
    tops, existing = list(tops), list(existing)
    require(tops and all(isinstance(x,D) and x.is_finite() for x in [*tops,finish,height])
            and type(switch_first) is bool and height>0, "unknown level or device")
    sequence = list(reversed(tops)) if switch_first else list(tops)
    events = []
    for a,b in zip(sequence,sequence[1:]):
        if a != b:
            events.append(dict(id=key_of([route,"step",len(events),str(a),str(b)]),
                               from_m=str(a),to_m=str(b),step_m=str(b-a)))
    require(len(set(map(key_of,existing)))==len(existing) and all(x in events for x in existing),
            "unknown, repeated or different vertical")
    change = sum((abs(D(e["step_m"])) for e in events),D(0))
    past = sum((abs(D(e["step_m"])) for e in existing),D(0))
    drop = sequence[-1]-finish-height
    require(drop>0, "nonpositive drop")
    return dict(events=events,change_m=str(change),new_change_m=str(change-past),drop_m=str(drop),
                top_m=str(sequence[-1]),finish_m=str(finish),height_m=str(height))


def equivalent(options):
    return options[0] if options and all(v==options[0] for v in options) else None


def room_finish(room, mirror, floor, side):
    require(side in ("inside","outside"), "uncertain room")
    if side=="outside":
        return floor
    axis, *notes = mirror
    (x,_),(x2,_) = line(axis)
    require(x==x2 and any(note["visible"] and "水平镜像" in note["v"] for note in notes), "unconfirmed level registration")
    arrow, fl, structure = room["level"]
    require(all(e["visible"] is True for e in room["level"]) and structure["v"].endswith("(结)")
            and re.fullmatch(r"FL[+-][0-9]+[.][0-9]+",fl["v"]), "conflicting finish")
    a = arrow["v"]
    require(len(a)==4 and fl["l"]==structure["l"]==arrow["l"]
            and abs(fl["p"][1]-structure["p"][1])<.001
            and max(v[1] for v in a)<fl["p"][1]<2*max(v[1] for v in a)-min(v[1] for v in a)
            and abs(fl["p"][0]-a[1][0])<dist(a[1],a[2]), "uncertain leader")
    tip, = [p for p in a if sum(q[1]==p[1] for q in a)==1]
    require(locate(xy([2*x-tip[0],tip[1]]),ring([v[:2] for v in room["outline"]["v"]]))=="inside",
            "foreign elevation pointer")
    return floor+D(fl["v"][2:])


def vertical_options(trace, switch_first, finish, height, included):
    from slab_transition import levels
    require(not included and not trace["components"], "unreconciled vertical")
    tops,_ = levels(trace["polygons"],trace["scope"]["datum"])
    rows = trace["sections"][::-1] if switch_first else trace["sections"]
    require(rows and not rows[0]["support"] and
            all(not x["issues"] and len(x["slabs"])==1 for x in rows), "unresolved source")
    seq = []
    for row in rows:
        level, issue = tops[row["slabs"][0]]
        require(not issue and level is not None and D(row["top_mm"])==level, "different slab")
        if not seq or seq[-1] != level/1000:
            seq.append(level/1000)
    choices = [seq]
    if rows[-1]["support"]:
        require(len(seq)==2 and all(x["support"]==rows[-1]["support"] for x in rows if x["support"]),
                "no independent support alternatives")
        choices.insert(0,seq[:1])
    else:
        require(not any(x["support"] for x in rows), "unreviewed transition")
    return [components(trace["identity"],v,False,finish,height) for v in choices]


def signature(entity, owner):
    require(entity["330"] == [owner] and entity.get("60",["0"]) == ["0"] and
            entity["0"] in (["SOLID"],["LINE"],["CIRCLE"]), "unreported graphic member")
    return entity["0"][0],tuple(sorted((k,tuple(map(D,v))) for k,v in entity.items() if 10<=int(k)<=75))


def ordinary_legend(data, electrical, device):
    native = electrical["native_codes"]
    symbol = data["devices"][device]
    defs = data["symbols"]["definitions"]
    child, = [s for s in defs[symbol["btr"]]["members"] if s["t"]=="INSERT" and not s["hidden"]]
    owner = child["btr"]
    proof = electrical["symbols"]["identical_geometry"][owner]
    pairs = proof["originals"]
    items = [e["h"] for e in defs[owner]["members"] if e["t"] in ("SOLID","LINE","CIRCLE")]
    require(sorted(items)==sorted(pairs) and len(set(pairs.values()))==len(items)>0,
            "incomplete symbol comparison")
    legend = proof["legend_owner"]
    visible = {h for h,e in native.items() if e.get("330")==[legend] and
               e["0"][0] in ("LINE","SOLID","CIRCLE") and e.get("60",["0"])==["0"]}
    require(visible == set(pairs.values()) and all(native[a]["5"]==[a] and native[b]["5"]==[b] and
            signature(native[a],owner)==signature(native[b],legend) for a,b in pairs.items()),
            "different equipment symbols")
    row, = [v for v in data["symbols"]["legend"].values() if any(
        i["definition_name"]==native[legend]["2"][0] for i in v["symbol_inserts"])]
    symbol_ref, = row["symbol_inserts"]
    require(native[symbol_ref["h"]].get("60",["0"])==["0"] and
            native[symbol_ref["h"]]["2"]==native[legend]["2"] and
            row["lower"]["y"] < symbol_ref["p"][1] < row["upper"]["y"], "wrong legend instance")
    cell, = row["cells"][2]
    mounting, = row["cells"][-1]
    height = re.fullmatch(r"底边距地([0-9]+[.][0-9]+)m安装",mounting["text"])
    require(height and cell["text"] in ("暗装单极开关","暗装单极开关(电井内开关带有光显示)")
            and all(row["lower"]["y"] < m["y"] < row["upper"]["y"] for m in (cell,mounting)),
            "unresolved legend type or mounting")
    return dict(kind="ordinary_single",height_m=height[1],symbol=symbol_ref["h"],legend=cell["h"],
                mount=mounting["h"],members=pairs)


def single(kind, control, marks, contrary, accompanying, approved):
    holds = []
    if kind!="ordinary_single" or control is not True:
        holds.append("not_ordinary_control")
    if approved is not True or contrary != []:
        holds.append("unresolved_instructions")
    if marks != []:
        holds.append("check_visible_interval")
    if accompanying != []:
        holds.append("possible_other_use")
    return dict(count=None if holds else 2,holds=holds,wire=None,pipe=None,construction=None)


def rule_ids(notes):
    return sorted(k for k,v in notes.items() if
                  re.fullmatch(r"(?:所有插座均选用安全型。平面图中未标注的插座线路均为三根导线，)?"
                               r"至单极照明开关线路如无标注按2根线考虑。",v)
                  or re.fullmatch(r"[^一-龥]*除灯具到单联单控开关（接线盒内无N、PE线）代表2根外，均代表3根线。",v))


def wire_review(binding, rule, approval):
    """Internal comparison for independently reviewed interval evidence, never infer a wire from count."""
    if not rule or key_of(rule)!=approval:
        return None
    if (set(rule)==set("case interval role choice native_disposition contrary split other source".split())
            and key_of(rule["case"])==key_of(binding)
            and key_of(rule["interval"])==key_of([0,1])
            and rule["role"]=="ordinary_lighting_control" and rule["choice"] in (["BV","4"],["BV","2.5"])
            and rule["native_disposition"]=="separate_reference"
            and rule["contrary"]==rule["split"]==rule["other"]==[]
            and isinstance(rule["source"],str) and re.fullmatch("[0-9a-f]{64}",rule["source"])
            and int(rule["source"],16)):
        return rule["choice"]
    return None


def evaluate(path, pin, identity, data, electrical, floor, decision, *, review,
             wire_rule=None, wire_approval=None):
    """Caller supplies an independent comparison pin. No authorization endpoint."""
    try:
        require(review == key_of([pin,identity,decision]) and
                re.fullmatch("[0-9a-f]{64}",decision["source"]) and int(decision["source"],16),
                "unreviewed observation")
        result = _trial(path,pin,identity,data,electrical,floor,decision)
        target = identity["handle"]
        room = data["rooms"][target]
        binding = dict(route=identity,scope=decision["scope"],evidence=review,
                       endpoints=[room["lamp"],room["switch"]],native=data["routes"][target]["xd"])
        wire = wire_review(binding,wire_rule,wire_approval)
        result["condition"]["wire"] = wire
        result["wire_observation"] = binding
        result["wire_review"] = wire_approval if wire else None
        return result
    except (KeyError,IndexError,TypeError,ArithmeticError) as exc:
        raise ValueError("incomplete wet-room study") from exc


def _trial(path, pin, identity, data, electrical, floor, decision):
    """Read-only comparison, not a verified circuit or a grant of material."""
    import wet_control
    with localcontext() as ctx:
        ctx.prec = 90
        r = wet_control.query(path,pin,identity)
        target = identity["handle"]
        require(decision["subject"] == identity and decision["scope"]==r["symbol_trace"]["scope"]
                and decision["rule"]=="ordinary_unmarked_single" and decision["basis"]==
                key_of([data,electrical,floor]), "foreign study")
        panel = data["rooms"][target]
        side = installation(data,target,r)
        legend = ordinary_legend(data,electrical,panel["switch"])
        from slab_sources import handle
        marks = [i for i in electrical["raw_markers"] if handle(i["target"])==handle(target)]
        rules = rule_ids(data["notes"])
        condition = single(legend["kind"],r["segment"]["count"] is None,marks,
                           decision["contrary"],decision["accompanying"],bool(rules))
        require(str(floor["floor"])==decision["scope"]["floor"] and
                floor["architectural_level_label"]["raw"]==decision["scope"]["floor"]+"F", "foreign floor")
        normal = D(floor["architectural_reference"]["raw"])
        finish = room_finish(panel,data["sources"]["mirror"],normal,side["side"])
        trace = r["symbol_trace"]
        variants = vertical_options(trace,r["switch_index"]==0,finish,D(legend["height_m"]),r["existing_components"])
        height = equivalent(variants)
        horizontal = D(trace["horizontal_mm"])/1000
        options = []
        for v in variants:
            path_m = horizontal+D(v["drop_m"])+D(v["change_m"])
            options.append(dict(v,path_m=str(path_m),wire_if_count_m=str(path_m*condition["count"])
                                if condition["count"] else None))
        return dict(identity=identity,scope=decision["scope"],source=key_of(decision),mount=side,
                    legend=legend,condition=condition,notes=rules,native_m=str(D(r["segment"]["horizontal_mm"])/1000),
                    native_sections=r["segment"]["slab"]["sections"],symbol_m=str(horizontal),
                    mounting_reference_m=str(horizontal),sections=trace["sections"],scenarios=options,
                    unique_profile=height,wire_m=None,pipe_m=None,formal=None)


def consistent(row, level):
    """Check the full path and all alternative end levels before grouping."""
    one = equivalent(row.get("scenarios",[]))
    if not one or {k:v for k,v in one.items() if k not in ("path_m","wire_if_count_m")}!=level:
        return False
    with localcontext() as ctx:
        ctx.prec = 90
        from delivery_ledger import digest
        if not digest(row["source"]) or D(row["mounting_reference_m"])<=0:
            return False
        previous = None
        for event in level["events"]:
            a,b = D(event["from_m"]),D(event["to_m"])
            if a==b or b-a!=D(event["step_m"]) or previous not in (None,a):
                return False
            previous=b
        if previous not in (None,D(level["top_m"])) or D(level["change_m"])!=sum(
                abs(D(e["step_m"])) for e in level["events"]):
            return False
        path = D(row["mounting_reference_m"])+D(level["drop_m"])+D(level["change_m"])
        return (D(level["drop_m"])==D(level["top_m"])-D(level["finish_m"])-D(level["height_m"])>0
                and D(one.get("path_m",path))==path and
                (one.get("wire_if_count_m") is None or D(one["wire_if_count_m"])==path*2))


def combine(rows, prior_devices=(), *, reviewed=()):
    """Internal research roll-up of fresh results. Never reads an application or posts a debit."""
    from slab_sources import handle
    from design_budget import total, exact
    from collections.abc import Iterator
    require(type(reviewed) in (list, tuple, set, frozenset) or isinstance(reviewed, Iterator),
            "missing review collection")
    rows, prior_devices, reviewed = list(rows), list(prior_devices), list(reviewed)
    require(all(type(x) is str for x in reviewed) and len(set(reviewed))==len(reviewed),
            "duplicate review")
    devices = {(v["snapshot"],handle(v["handle"])) for v in prior_devices}
    require(rows and len(devices)==len(prior_devices), "empty or duplicate ledger")
    event_ids = set()
    seen, members, pending, groups = set(), [], [], {}
    for row in sorted(rows,key=lambda item:key_of(item["identity"])):
        route = row["identity"]
        scope = row["scope"]
        ref = route["snapshot"],handle(route["handle"])
        require(scope == rows[0]["scope"] and ref not in seen, "different scope or duplicate route")
        require(all(route.get(k)==rows[0]["identity"].get(k) for k in
                    ("project_id","drawing_id","snapshot","space","parent_path","owner"))
                and {k:route[k] for k in scope.get("identity",{})}==scope.get("identity",{}),
                "unrelated database")
        seen.add(ref)
        side, count, level = row.get("mount"), row.get("condition"), row.get("unique_profile")
        if side:
            device = route["snapshot"],handle(side["device"])
            require(device not in devices, "repeated drop")
            devices.add(device)
        if not (key_of(row) in reviewed and side and side["side"] in ("inside","outside") and count and level and row["source"]
                and consistent(row,level) and count["holds"] == [] and type(count["count"]) is int and count["count"]==2
                and count["wire"] in (["BV","2.5"],["BV","4"]) and level["change_m"]==level["new_change_m"]):
            pending.append(route)
            continue
        for event in level["events"]:
            require(event["id"] not in event_ids,"duplicate slab change")
            event_ids.add(event["id"])
        value = exact(total([row["mounting_reference_m"],level["drop_m"],level["new_change_m"]]),count["count"])
        groups.setdefault(tuple(count["wire"]),[]).append(value)
        members.append(dict(identity=route,wire_m=value,wire=count["wire"]))
    totals = [dict(material=k,wire_m=total(v)) for k,v in sorted(groups.items())]
    return dict(independent=members,pending=pending,groups=None if pending else totals,formal=None)
