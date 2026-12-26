"""Optional comparison only, downstream of the original route and combination gates."""
from decimal import Decimal, ROUND_HALF_UP, localcontext
import hashlib
import json
from pathlib import Path
import re

from budget import LAMP_KINDS, load_evidence
from contacts import CONTACT_EPSILON, symbol_geometry
from design_budget import key, total
from dwelling_inventory import coordinate, index, require
from interval_geometry import classify, dot, partition, segments, sub, xy
from route_intervals import authority_bytes, field, key_of

REVIEWS = Path(__file__).resolve().with_name("reviewed-measurements")


def review(view, manifest):
    pin = view["measurement_policy"]
    require(isinstance(pin, str) and re.fullmatch("[0-9a-f]{64}", pin), "invalid measurement review")
    raw = authority_bytes(REVIEWS / (pin + ".json"))
    require(hashlib.sha256(raw).hexdigest() == pin, "changed measurement review")
    from slab_sources import decode
    record = decode(raw)
    original = {k:v for k,v in view.items() if k != "measurement_policy"}
    require(set(record) == {"version","kind","manifest_sha256","view_sha256","groups"}
            and isinstance(record["groups"], list) and type(record["version"]) is int and record["version"] == 1 and
            record["kind"] == "budget_measurement" and record["manifest_sha256"] == manifest
            and record["view_sha256"] == key_of(original) and record["groups"], "foreign measurement review")
    return record["groups"]


def adjusted(line, points, domain):
    """Rebind only straight end segments. Preserve every intermediate vertex and bulge."""
    original = segments(line)
    if line["t"] == "ARC":
        require(points == [None, None], "cannot move arc endpoint")
        path = line
    else:
        v = list(line["v"])
        for index, p in zip((0,-1), points):
            if p is not None:
                require(not original[index].sweep and coordinate(p)[2] == coordinate(v[index])[2],
                        "cannot convert arc or change elevation")
                v[index] = p
        path = dict(line, v=v)
        for a,b in zip(original, segments(path), strict=True):
            require(a.sweep or dot(sub(a.b,a.a),sub(b.b,b.a)) > 0, "reversed end segment")
        for p in v:
            require(classify(xy(coordinate(p)[:2]), *domain)[1] == "inside", "outside budget point")
    length, pieces = partition(path, *domain)
    require(pieces and all(i["spatial_class"] == "inside" for i in pieces), "outside budget path")
    return Decimal(length), pieces


def wall_field(proof, path):
    require(isinstance(path, list) and all(isinstance(i, str) or
            (type(i) is int and i >= 0) for i in path), "invalid wall selector")
    try:
        return field(proof, path)
    except (IndexError, KeyError, TypeError) as exc:
        raise ValueError("unresolved wall selector") from exc


def reference(spec, row, devices, survey, line):
    end = spec["end"]
    require(end in ("start","end"), "invalid reference end")
    ep = row["endpoints"][end]
    require(ep["status"] == "observed" and len(ep["devices"]) == 1, "ambiguous reference")
    d, = ep["devices"]
    ident = d["identity"]
    device = devices[ident["handle"]]
    method = spec["method"]
    require(ident == spec["device"] and device["owner"] == ident["owner"]
            and device.get("parent_path", []) == ident["parent_path"]
            and device["btr"] == d["device_evidence"]["definition"]
            and any(d["witnesses"].get(k) for k in ("circle_members","arc_members","line_members")),
            "unbound device or missing outline")
    required = {"device", "end", "method"}
    if method == "wall_insert":
        required.update(("source", "point_path", "vertices_path", "origin_mm"))
    elif method != "native":
        required.add("member_path")
    require(set(spec) == required, "unexpected anchor data")
    result = dict(device=ident, end=end, method=method, contact=ep["wcs"], insert=device["p"])
    if method == "native":
        return dict(result, reference=ep["wcs"]), None
    require(line["t"] != "ARC" and line["v"][0 if end == "start" else -1] == ep["wcs"],
            "unbound route endpoint")
    issues = []
    geometry = symbol_geometry(device, survey["geometry_definitions"], issues)
    require(not issues and not device.get("parent_path"), "incomplete device geometry")
    if method == "wall_insert":
        require(d["kind"] == "light_switch" and row["category"] == "switch_drop", "not wall switch")
        proof = load_evidence(REVIEWS, spec["source"])
        point = wall_field(proof, spec["point_path"])
        origin = spec["origin_mm"]
        require(all(isinstance(pair, list) and len(pair) == 2 and
                    all(type(v) in (int, float) for v in pair) for pair in (point, origin)),
                "invalid wall coordinate")
        require(origin == survey["root_insert"]["p"][:2]
                and key_of(wall_field(proof, spec["vertices_path"])) == key_of(line["v"])
                and all(abs(a+b-c) <= Decimal(str(CONTACT_EPSILON)) for a,b,c in zip(
                    coordinate([*point,0])[:2], coordinate([*origin,0])[:2], coordinate(device["p"])[:2])),
                "wrong wall registration")
        p = device["p"]
        result.update(source=spec["source"], local_xy_mm=point, origin_mm=origin)
    else:
        require((method in ("lamp_center","box_point") and d["kind"] in LAMP_KINDS)
                or (method == "mount_point" and d["kind"] == "light_switch"), "wrong anchor role")
        kind = "CIRCLE" if method == "lamp_center" else "POINT"
        hits = [g for t,g in geometry if t == kind and g["member_path"] == spec["member_path"]
                and g["visibility"] == "reported"]
        require(len(hits) == 1, "missing or ambiguous member")
        hit, = hits
        p = hit["wcs_center"] if kind == "CIRCLE" else hit["wcs"][0]
        result.update(member_path=hit["member_path"], transforms=hit["transforms"])
    return dict(result, reference=p), p


def vertical(spec, row):
    mode = spec["vertical"]
    require(mode in ("design","slab_top") and spec["scenario"] == row["vertical_choice"],
            "wrong measurement scenario")
    if row["category"] != "switch_drop":
        require(mode == "design" and spec["scenario"] is None and row["path_m"] == row["horizontal_m"],
                "unexpected drop")
        return Decimal(0), {}
    choices = [s for s in row["vertical_alternatives"] if s["id"] == spec["scenario"]]
    require(len(choices) == 1, "missing or ambiguous drop")
    s, = choices
    source = row["vertical_sources"]
    side = source["end"]
    require(s["status"] == "conditional" and not s["unresolved"]
            and s["conditional_path_m"] == row["path_m"]
            and any(a["end"] == side and a["device"] == source["device"] for a in spec["anchors"]),
            "unresolved or foreign drop")
    if mode == "design":
        return Decimal(s["distance_m"]), dict(axis_basis=s["axis_basis"])
    mount = source["facts"][s["inputs"]["mount"]]
    require(s["entry_basis"] == "bottom_proxy" and mount["role"] == "mount_height"
            and mount["reference"] == "panel_bottom" and s["datum"], "unsupported mount reference")
    top, finish, bottom = (Decimal(s[k]) for k in ("slab_top_m","local_finish_m","entry_m"))
    # The verified absolute bottom already includes the local finish and its offset.
    require(top > bottom > finish, "invalid slab-top height")
    return top-bottom, dict(datum=s["datum"], slab_top_m=str(top), finish_m=str(finish),
                            installation_height_m=str(bottom-finish), bottom_m=str(bottom),
                            source_inputs=s["inputs"])


def group_result(spec, rows, lines, devices, survey, domain, pair):
    r = rows[0]
    require(len(spec["anchors"]) == 2 and all(x["classification"] == "complete" and x["full_body"]
            and x["wire_m"] is not None and all(x[k] == r[k] for k in
            ("model","section_mm2","count","count_basis","category")) for x in rows),
            "ineligible measurement members")
    raw = sum(Decimal(x["horizontal_m"]) for x in rows)
    original = sum(Decimal(x["wire_m"]) for x in rows)
    ends = ["start","end"]
    recovery = None
    if len(rows) == 2:
        require(pair and spec["recovery_id"] == pair["id"] and r["category"] == "paired_horizontal"
                and {key(x["identity"]) for x in rows} == {key(e["route"]) for e in pair["ends"]},
                "wrong gap group")
        cuts = [x for row in rows for x in pair["ends"] if x["route"] == row["identity"]]
        require(len(cuts) == 2 and all(c["wcs"] == row["endpoints"][c["end"]]["wcs"]
                for row, c in zip(rows, cuts)), "wrong gap ends")
        ends = ["start" if x["end"] == "end" else "end" for x in cuts]
        # Only the existing validated straight avoidance pair may collapse its two artificial cuts.
        require(all(len(parts := segments(line)) == 1 and not parts[0].sweep for line in lines),
                "not a straight gap")
        outer = [row["endpoints"][end]["wcs"] for row,end in zip(rows,ends)]
        path = dict(t="LINE",v=outer)
        raw += Decimal(pair["length_m"])
        original += Decimal(pair["wire_m"])
        recovery = dict(id=pair["id"], length_m=pair["length_m"], included_once=True)
    else:
        require(r["category"] in ("lamp_pair","switch_drop") and "recovery_id" not in spec,
                "missing pair member")
        path = lines[0]
    require(ends == [a["end"] for a in spec["anchors"]], "wrong end order")
    refs, points = zip(*(reference(a,x,devices,survey,line)
                         for a,x,line in zip(spec["anchors"],[rows[0],rows[-1]],[lines[0],lines[-1]])))
    if all(p is None for p in points):
        # Use the existing spatial proofs and exact ledger, including any sub-tolerance cuts.
        length, pieces = raw * 1000, None
    else:
        if recovery:
            left, right = (xy(a["reference"][:2]) for a in refs)
            u, v = (xy(c["wcs"][:2]) for c in cuts)
            # The two cuts must remain strictly between the references on both axes.
            for axis in (sub(v,u), sub(right,left)):
                require(all(dot(sub(b,a),axis) > 0 for a,b in ((left,u),(u,v),(v,right))),
                        "lost gap after reference change")
        length, pieces = adjusted(path, list(points), domain)
    drop, facts = vertical(spec, r)
    mm = length.to_integral_value(rounding=ROUND_HALF_UP)
    return dict(routes=spec["routes"], native_lengths_m=[x["horizontal_m"] for x in rows],
                references=list(refs), recovery=recovery, budget_intervals=pieces,
                original_horizontal_m=str(raw), original_wire_m=str(original),
                horizontal_m=str(length/1000), recorded_horizontal_mm=str(mm), vertical_m=str(drop), vertical=spec["vertical"],
                scenario=spec["scenario"], **facts, model=r["model"], section_mm2=r["section_mm2"],
                count=r["count"], count_basis=r["count_basis"], wire_m=str((length/1000+drop)*r["count"]),
                millimetre_wire_m=str((mm/1000+drop)*r["count"]), actual_path_m=None)


def measure(view, manifest, survey, rows, summary, native, domain):
    specs = review(view, manifest)
    devices = index(survey["device_instances"])
    lines = index(native)
    pool = {key(r["identity"]):r for r in rows}
    pair = summary.get("paired_gap")
    seen, groups = set(), []
    with localcontext() as ctx:
        ctx.prec = 115
        for spec in specs:
            ids = spec["routes"]
            fields = {"routes", "anchors", "vertical", "scenario"}
            if len(ids) == 2:
                fields.add("recovery_id")
            require(set(spec) == fields, "unexpected measurement group fields")
            require(isinstance(ids, list) and 1 <= len(ids) <= 2, "unsupported measurement group")
            members = []
            for ident in ids:
                k = key(ident)
                require(k not in seen and k in pool and pool[k]["identity"] == ident, "duplicate or foreign route")
                seen.add(k)
                line = lines[ident["handle"]]
                require(line["owner"] == ident["owner"] and
                        line.get("parent_path", []) == ident["parent_path"], "foreign native geometry")
                members.append(pool[k])
            groups.append(group_result(spec, members, [lines[i["handle"]] for i in ids],
                                       devices, survey, domain, pair))
    materials = []
    for item in summary["wire_materials"]:
        matches = [g for g in groups if (g["model"],g["section_mm2"]) == (item["model"],item["section_mm2"])]
        if not matches:
            continue
        require(all(i in item["routes"] for g in matches for i in g["routes"]), "foreign material")
        eligible = item["combined_m"] is not None and all(not g["recovery"] or
                   pair["combination"] == "conditional_wire_only" for g in matches)
        materials.append(dict(model=item["model"], section_mm2=item["section_mm2"],
            **{k:total(g[k] for g in matches) if eligible else None
               for k in ("original_wire_m","wire_m","millimetre_wire_m")}))
    return dict(review_sha256=view["measurement_policy"], route_count=len(seen), groups=groups,
                materials=materials, contract_quantity=None, contract_precision=None, formal_wire=None,
                formal_conduit=None, procurement=None, electrical_connection=None)
