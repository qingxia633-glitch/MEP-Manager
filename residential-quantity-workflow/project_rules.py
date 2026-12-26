"""Scoped, retractable design decisions. No executable expressions or authority store."""
from copy import deepcopy
from fractions import Fraction
import re

from delivery_ledger import digest
from dwelling_inventory import require
from route_intervals import key_of
from slab_sources import handle


def _fields(row, names):
    require(type(row) is dict and set(row) == set(names.split()), "unknown record shape")


def _text(value):
    return type(value) is str and value.strip() == value and bool(value)


def _target(t):
    _fields(t, "scope type_id revision frame discipline system circuit panel row line component interval")
    s = t["scope"]
    _fields(s, "identity building floor dwelling")
    d = s["identity"]
    _fields(d, "project_id drawing_id snapshot space parent_path")
    wet = t["component"] == "control"
    require(not wet or all(t[k] is None for k in ("panel","row","circuit")),
            "unresolved control does not establish a circuit")
    require(all(_text(value) for value in (
        t["type_id"], t["revision"], ("pending" if wet else t["circuit"]), s["floor"], s["building"], s["dwelling"],
        d["project_id"], d["drawing_id"], d["space"])) and digest(d["snapshot"])
        and t["discipline"] == "electrical" and t["system"] == "ordinary_lighting"
        and t["component"] in ("horizontal", "drop", "box", "control"), "unscoped decision")
    require(type(d["parent_path"]) is list, "bad parent path")
    ids = d["parent_path"] + [t["frame"],t["line"]] + ([] if wet else [t["panel"]])
    require(len(set(ids)) == len(ids) and all(handle(h) == h for h in ids + ([] if wet else [t["row"]])),
            "conflicting or noncanonical identity")
    ab = t["interval"]
    require(type(ab) is list and len(ab)==2 and all(
        type(a) is str and re.fullmatch(r"[0-9]+(?:/[1-9][0-9]*)?", a) and
        str(Fraction(a)) == a for a in ab) and 0 <= Fraction(ab[0]) < Fraction(ab[1]) <= 1,
        "invalid scope limits")


def fingerprint(records):
    """Canonical digest for comparison with the caller's independent manifest."""
    require(type(records) is list, "expected rules")
    return key_of(sorted(map(key_of, records)))


def index(records, approved):
    """Single revision per key. History lives in separate snapshots, never last-write-wins."""
    data = deepcopy(records)
    require(digest(approved) and fingerprint(data) == approved, "rule manifest changed")
    ids, seen, result, texts = set(), set(), {}, {}
    for row in data:
        _fields(row, "target id version user status basis material exceptions")
        target = row["target"]
        _target(target)
        subject = key_of(target)
        text = row["user"]
        _fields(text, "document option text")
        require(_text(row["id"]) and type(row["version"]) is int and row["version"] > 0
                and digest(row["basis"]) and digest(text["document"]) and _text(text["text"])
                and text["document"] != row["basis"]
                and row["status"] in ("reviewed","research","withdrawn"), "invalid decision")
        require(subject not in seen and row["id"] not in ids, "competing rule or version")
        require(texts.setdefault(text["document"],text["text"])==text["text"], "inconsistent decision quote")
        seen.add(subject)
        ids.add(row["id"])
        option = text["option"]
        if option == "5A":
            require(target["component"] == "horizontal" and target["circuit"] == "WL1"
                    and row["exceptions"] == ["special","shared","prior"]
                    and row["material"] == ["PC","25"], "wrong four-core target")
        elif target["component"] == "control":
            require(option=="1A" and row["material"] is None and row["exceptions"]==["special","reserve"],
                    "wrong delivery decision")
        else:
            require(option in ("2A","3D") and target["circuit"]=="WL1"
                    and row["exceptions"]==["special","four_cores"]
                    and row["material"]==(["RPE","20"] if option=="2A" else None),
                    "unknown material policy")
        if row["status"]=="reviewed":
            result[subject] = dict(option=option, source=key_of(row), record=row)
    return result


def resolve(records, approved, target):
    _target(target)
    return index(records, approved).get(key_of(target))



def trace(edges, panel):
    """Return paths in the component of a single panel feed, never through an open cut."""
    graph = {}
    for ident, (a,b) in edges.items():
        if not a or not b or a==b:
            continue
        graph.setdefault(a, []).append((ident,b))
        graph.setdefault(b, []).append((ident,a))
    if len(graph.get(panel, ())) != 1:
        return {}
    pending, seen, paths = [(panel,[])], {panel}, {}
    while pending:
        source, prefix = pending.pop()
        for ident, other in graph[source]:
            if prefix and ident == prefix[-1]:
                continue
            if other in seen:
                return {}
            seen.add(other)
            paths[ident] = prefix+[ident]
            pending.append((other, paths[ident]))
    return paths


def section(event, sources, row_text):
    """Select a whole physical component. Never extrapolate a partial exception."""
    method = {"horizontal":"CC", "box":"WC", "drop":"WC"}.get(event["kind"])
    if not method or type(event['n']) is not int or event['n'] not in (2,3):
        return None, "unresolved_interval_or_count"
    local, system = set(), []
    for c in sources:
        if (c["status"] in ("conflict","excluded") or c["system"]!="ordinary"
                or c["interval"]!=["0","1"]):
            return None, "conflict_or_partial"
        if c["mode"]=="local":
            if (c["status"]!="applies" or c["method"]!=method
                    or not re.fullmatch("(RPE|PC|SC|JDG)(15|16|20|25|32|40|50|63)", c["text"])):
                return None, "local_not_decided"
            local.add(c["text"])
        elif c["mode"]=="system":
            system.append(c)
        elif c["mode"] not in ("native","branch","table","alternative") or c["status"]!="pending":
            return None, "additional_instruction"
    if (len(system)!=1 or system[0]["method"]!="CC/WC" or system[0]["text"]!=row_text
            or not re.fullmatch(r"BV-3[xX×]2\.5-RPE20-(WC\s+CC|CC\s+WC)",row_text)):
        return None, "outgoing_mismatch"
    if local:
        return (next(iter(local)), "local") if len(local)==1 else (None,"local_conflict")
    return "RPE20", "system"



def device_roles(device):
    primary=handle(device["identity"]["handle"])
    result={primary}
    x=device.get("device_evidence",{})
    if x:
        result.add(handle(x["definition"]))
        for item in x["instance_attributes"]:
            require(handle(item["owner"])==primary,"attribute belongs to another instance")
            result.add(handle(item["h"]))
        for item in x.get("inherited",[]):
            result.update([handle(item["owner"]),handle(item["h"])])
    for group in device.get("witnesses",{}).values():
        for witness in group:
            result.update(map(handle,witness["member_path"]))
            result.add(handle(witness["definition"]))
            for step in witness["transforms"]:
                result.update([handle(step["handle"]),handle(step["definition"])])
    return result


def schedule_roles(schedule, occupied=()):
    fields, leaves, parents = set(),set(),set()
    for label,path,role,_ in schedule.values():
        require(len(set(path))==len(path), "cyclic instance path")
        parents.update(path)
        for h in (label,role):
            identity = tuple(path), h
            require(identity not in fields,"conflicting circuit cells")
            fields.add(identity)
            leaves.add(h)
    require(not (parents|leaves).intersection(occupied),"schedule source already occupied")
    require(not parents & leaves,"instance used as a field")


def dispositions(items):
    require(type(items) is dict,"expected keyed dispositions")
    return items.copy()


def unregistered(binding):
    # v1 supports an independent budget hypothesis only in the absence of a
    # route registration. New electrical registrations need separate reconciliation.
    return (type(binding) is dict and binding.get("status")=="unresolved"
            and binding.get("value") is None and binding.get("alternatives")==[])


def local_source(c, t, occupied):
    d=t["scope"]["identity"]
    require(c["path"]==d["parent_path"] and c["frame"]==t["frame"]
            and c["sheet"]==d["drawing_id"] and c["handles"]
            and all(handle(h)==h and h not in occupied for h in c["handles"]),
            "foreign instruction or conflicting source role")


def circuit(view, history, survey, *, reviewed_book=None):
    """Design-only reachability. A graphic hit or XData label by itself is not a feed."""
    rows = {r["identity"]["handle"]:r for r in view["rows"]}
    p = view["panel_outgoing"]
    u, mark = p["subject"], p["leader"]
    root, box = u["route"]["handle"], u["panel"]["handle"]
    fields = rows[root]["system_fields"]
    d = view["scope"]["identity"]
    row = u["system"]
    require(p["status"]=="complete" and p["missing"]==[] and key_of(u["scope"])==key_of(view["scope"])
            and rows[root]["identity"]==u["route"] and u["circuit"]==p["design_circuit"]=="WL1"
            and p["decision"]["subject"]==u and p["decision"]["role"]=="ordinary_lighting"
            and p["decision"]["service"]=="WL1" and mark["visible"] is True and mark["text"]=="WL1"
            and mark["snapshot"]==d["snapshot"] and mark["drawing"]==d["drawing_id"]
            and digest(mark["source"]) and row["building"]==u["scope"]["building"]
            and row["project_id"]==d["project_id"] and row["revision"]==mark["version"]
            and p["decision"]["frame"]==mark["frame"], "unbound outgoing row")
    system, = [x for x in p["pipe_alternatives"] if x["scheme"]=="system"]
    require(system["evidence"]==fields and [system["code"],system["size"]]==["RPE","20"]
            and [fields[k]["value"] for k in ("configuration","circuit","purpose","model",
                "section_mm2","conductor_count","conduit_code","conduit_size")]==
            [u["configuration"],"WL1","照明","BV","2.5",3,"RPE","20"]
            and fields["circuit"]["source"]==row and fields["configuration"]["source"]["handle"]==row["configuration"]
            and sorted(v["value"] for v in fields["methods"])==["CC","WC"], "system specification")
    cell = fields["conduit_code"]
    for x in [a for k,a in fields.items() if k!="methods"] + fields["methods"]:
        require(x["row"]==row and x["scope"]=="system_row_design"
                and x["source"]==dict(row,handle=x["source"]["handle"])
                and x["capture_sha256"]==cell["capture_sha256"],"mixed system sources")
    inventory = survey["schedule"]
    require(type(inventory) is dict and inventory and key_of(inventory)==survey["panel_inventory"]
            and all(re.fullmatch("WL[1-9][0-9]*",code) and type(detail) is list
                    and len(detail)==4 and type(detail[1]) is list and _text(detail[3])
                    and all(handle(k)==k for k in [detail[0],*detail[1],detail[2]])
                    for code,detail in inventory.items())
            and len({handle(x[0]) for x in inventory.values()})==len(inventory)
            and [k for k,v in inventory.items() if "照明" in v[3]]==["WL1"]
            and inventory["WL1"]==[row["handle"],[],fields["purpose"]["source"]["handle"],"照明"],
            "ambiguous panel service")
    require(survey["subject"]==u and survey["anchor"]==mark and survey["ordinary_rows"]==[row]
            and survey["other_feeds"]==[] and survey["boundaries"]==[]
            and all(digest(survey[k]) for k in ("panel_inventory","topology","notes","occupation"))
            and set(survey["members"])==set(history["members"]), "incomplete circuit survey")
    joins = {}
    if any(e["kind"]=="gap" for e in history["events"]):
        gap = view["summary"]["paired_gap"]
        ends = gap["ends"]
        require(len(ends)==2 and len({e["route"]["handle"] for e in ends})==2, "ambiguous wire joint")
        for e in ends:
            h, side = e["route"]["handle"], e["end"]
            require(e["route"]==rows[h]["identity"] and rows[h]["category"]=="paired_horizontal"
                    and e["wcs"]==rows[h]["endpoints"][side]["wcs"], "foreign wire joint")
            joins[h,side] = "wire:"+gap["id"]
    edges, devices = {}, {}
    for h in sorted(history["members"]):
        r, proof = rows[h], survey["members"][h]
        require(handle(h)==h and proof["line"]==r["identity"]
                and proof["endpoints"]==key_of(r["endpoints"])
                and proof["xdata"]==r["native_material"], "different route identity")
        a = proof["xdata"]
        if (not unregistered(r["circuit"]) or r["full_body"] is not True or proof["exceptions"]!=[] or
                a["circuit"].upper()!="WL1" or a["wire_type"]!=r["model"] or
                not re.fullmatch(r"[1-9][0-9]*[xX×]2\.5",a["wire_size"])
                or [r["model"],r["section_mm2"]]!=["BV","2.5"]):
            continue
        pair, types = [], []
        for side in ("start","end"):
            end = r["endpoints"][side]
            if (h,side) in joins:
                require(end["devices"]==[] and end["status"]=="not_observed", "occupied gap")
                pair.append(joins[h,side])
                types.append("cut")
                continue
            require(end["status"]=="observed" and len(end["devices"])==1,"non-unique endpoint")
            dev, = end["devices"]
            native = dev["identity"]
            k = dev["kind"]
            value = native["handle"]
            require(value not in rows and handle(value)==value and
                    all(native[f]==d[f] for f in d) and any(dev["witnesses"].values())
                    and devices.setdefault(value,(native,k))==(native,k), "foreign endpoint")
            if value==box:
                require(h==root and native==u["panel"] and side==u["end"], "alternative feed")
            if h==root and value!=box:
                require(native==u["lamp"],"different outgoing lamp")
            types.append("lamp" if k in ("ordinary_lamp","wet_lamp") else k)
            pair.append(value)
        require(sorted(types)=={"panel_endpoint":["lamp","panel"],"lamp_pair":["lamp","lamp"],
                "switch_drop":["lamp","light_switch"],"paired_horizontal":["cut","lamp"]}.get(r["category"])
                and pair[0]!=pair[1], "wrong use or ambiguous device")
        edges[h]=pair
    for v,(_,role) in devices.items():
        require(role!="light_switch" or sum(v in e for e in edges.values())==1, "switch junction")
    require(all(k not in devices for k in (mark["h"],mark["frame"])) and
            all(k not in rows for k in (mark["h"],mark["frame"])), "conflicting leader")
    routes = trace(edges,box)
    require(routes.get(root)==[root], "no unique rooted conductor tree")
    occupied = set(rows)|set(devices)|{mark["h"],mark["frame"]}|set(d["parent_path"])
    for line in rows.values():
        occupied.add(line["identity"]["owner"])
        for ep in line["endpoints"].values():
            for dev in ep["devices"]:
                occupied.update(device_roles(dev))
    reserved={row["frame"],row["configuration"],cell["source"]["handle"],row["owner"]}
    same_db=row["snapshot"]==d["snapshot"]
    references = set()
    if reviewed_book is not None:
        if same_db:
            references.update(map(handle,reserved))
        for review in reviewed_book["reviews"].values():
            for clause in review["clauses"]:
                if not same_db and clause["sheet"]==row["drawing_id"]:
                    continue
                references.update(map(handle,[clause["frame"],*clause["path"],*clause["handles"]]))
    for line in rows.values():
        for tagged in line.get("visible_marks",[]):
            if type(tagged) is dict:
                pair = [handle(tagged[k]) for k in ("handle","h","marker","attrib") if k in tagged]
                if reviewed_book is not None:
                    require(len(pair)==len(set(pair)) and references.isdisjoint(pair) and occupied.isdisjoint(pair), "reused count label")
                occupied.update(pair)
    schedule_roles(inventory,reserved|occupied if same_db else reserved)
    if same_db:
        occupied.update([row["frame"],row["configuration"],cell["source"]["handle"]])
        for label,path,role,_ in inventory.values():
            occupied.update([label,*path,role])
    return routes, cell, occupied


def subject(panel, line, kind):
    u = panel["subject"]
    return dict(scope={k:u["scope"][k] for k in ("identity","building","floor","dwelling")},
                type_id=u["apartment"],revision=u["system"]["revision"],frame=panel["leader"]["frame"],
                discipline="electrical",system="ordinary_lighting",circuit=u["circuit"],
                panel=u["panel"]["handle"],row=u["system"]["handle"],line=line,
                component=kind,interval=["0","1"])
