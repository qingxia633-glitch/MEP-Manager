"""One operator-reviewed, same-ceiling design hypothesis. No connectivity writes."""
import hashlib
import json
import re
from decimal import Decimal, localcontext
from pathlib import Path

from budget import number
from contacts import CONTACT_EPSILON
from design_budget import exact, key, total
from dwelling_inventory import CONTACT_TOL, coordinate, cross, edge_geometry, norm, require, vector, verify_pair
from interval_geometry import classify, partition, xy
from route_intervals import authority_bytes, key_of

TOL = Decimal(str(CONTACT_EPSILON))  # mm, source positions and report agreement only
REVIEWS = Path(__file__).resolve().with_name("reviewed-gap-budgets")


def read_case(digest):
    require(isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest), "invalid review digest")
    try:
        data = authority_bytes(REVIEWS / (digest + ".json"))
    except FileNotFoundError as exc:
        raise ValueError("missing gap review") from exc
    require(hashlib.sha256(data).hexdigest() == digest, "changed gap review")
    from slab_sources import decode
    return decode(data)


def validate_scope(case, view, inputs):
    require(type(case["version"]) is int and case["version"] == 1 and case["kind"] == "paired_gap_design_wire"
            and case["scenario"] == "same_slab_cc"
            and all(case[k] == view[k] for k in ("scope", "body", "window"))
            and all(case[k+"_sha256"] == view[k]["sha256"] for k in ("regions", "spatial_project"))
            and case["manifest_sha256"] == inputs["manifest"]
            and case["survey_sha256"] == inputs["sources"]["survey"], "foreign gap review or scenario")


def witness(pair, identities, edges, contacts):
    ends = sorted(pair["ends"], key=lambda e: key(e["route"]))
    crossed = pair["crossed"]
    c = crossed["handle"]
    require(len(ends) == 2 and identities[c] == crossed, "wrong crossed route")
    sides = []
    for e in ends:
        h, side = e["route"]["handle"], e["end"]
        require(identities[h] == e["route"] and side in ("start", "end")
                and coordinate(e["wcs"]) == edges[h]["vertices"][0 if side == "start" else -1],
                "foreign native endpoint")
        state = contacts[h][0 if side == "start" else 1]
        require(state["status"] == "not_observed" and not state["devices"]
                and not state.get("outline_conflicts"), "target and control must be open")
        sides.append((h, [], side))
    p, q = [coordinate(e["wcs"]) for e in ends]
    delta = vector(p, q)
    _, _, length, _ = verify_pair(edges, [], sides, c, norm(delta) + CONTACT_TOL)
    x, y = edges[c]["vertices"]
    axis = vector(x, y)
    offsets = [cross(axis, vector(x, pt)) / norm(axis) for pt in (p, q)]
    require(x[2] == p[2] == q[2] and offsets[0]*offsets[1] < 0
            and abs(sum(offsets)) <= TOL, "asymmetric bypass offset")
    for h, _, _ in sides:
        require(all(abs(cross(delta, vector(p, pt))) <= length * TOL
                    for pt in edges[h]["vertices"]), "non-collinear bypass")
    det = cross(delta, axis)
    t = cross(vector(p, x), axis)/det
    return dict(ends=ends, crossed=crossed, length_mm=str(length), crossed_length_mm=str(norm(axis)),
                intersection_wcs=[str(a + t*b) for a, b in zip(p, delta)],
                offsets_mm=[str(abs(d)) for d in offsets],
                t=str(t), u=str(cross(vector(p, x), delta)/det))


def verify_geometry(case, spatial, domain):
    edges, identities, contacts = {}, {}, {}
    for item in spatial["routes"].values():
        raw = item["native"]
        h = raw["h"]
        pts, length = edge_geometry(raw)
        require(length is not None and h not in edges
                and item["identity"] == dict(case["scope"]["identity"], owner=raw["owner"], handle=h),
                "incomplete or ambiguous native inventory")
        identities[h] = item["identity"]
        contacts[h] = item["endpoint_contacts"]
        edges[h] = dict(vertices=pts, layer=raw["l"], closed=False, bulges=[Decimal(0)]*(len(pts)-1))
    a, b = [witness(case[k], identities, edges, contacts) for k in ("pair", "control")]

    def handles(w):
        return [e["route"]["handle"] for e in w["ends"]] + [w["crossed"]["handle"]]

    require(set(handles(a)).isdisjoint(handles(b))
            and [edges[h]["layer"] for h in handles(a)] == [edges[h]["layer"] for h in handles(b)]
            and abs(Decimal(a["offsets_mm"][0])-Decimal(b["offsets_mm"][0])) <= TOL,
            "missing independent same-drawing offset control")
    vertices = [e["wcs"] for e in a["ends"]]
    require(domain[0] and domain[1] and all(classify(xy(coordinate(v)[:2]), *domain)[1] == "inside"
                                             for v in vertices), "endpoints not registered inside")
    length, intervals = partition(dict(t="LINE", v=vertices), *domain)
    require(intervals and Decimal(length) == Decimal(a["length_mm"])
            and all(i["spatial_class"] == "inside" for i in intervals), "recovery not entirely inside")
    fields = ("t", "start", "end", "length_mm", "geometry", "spatial_class")
    return a, b, [{k: i[k] for k in fields} for i in intervals]


def check_reports(reports, target, control):
    """Reconcile source coordinates and finite fractions, including reverse observations."""
    require(reports, "missing original gap observations")
    sources = []
    for record in reports:
        for observed, w in ((record["geometry"]["native"], target),
                            (record["geometry"]["independent_pattern"], control)):
            handles = [e["route"]["handle"] for e in w["ends"]]
            order = observed["handles"][:2]
            require(sorted(order) == sorted(handles) and observed["handles"][2:] == [w["crossed"]["handle"]],
                    "unbound gap geometry report")
            points = {e["route"]["handle"]: coordinate(e["wcs"]) for e in w["ends"]}
            for h, side in zip(order, ("before", "after")):
                require(len(observed[side]) == 2 and all(abs(a - number(b)) <= TOL
                        for a, b in zip(points[h], observed[side])), "wrong reported gap coordinate")
            require(abs(number(observed["gap_m"]) * 1000 - Decimal(w["length_mm"])) <= TOL,
                    "wrong reported length")
            if "distances_mm" in observed:
                offsets = w["offsets_mm"] if order == handles else w["offsets_mm"][::-1]
                require(len(observed["distances_mm"]) == 2 and all(abs(abs(number(d)) - Decimal(v)) <= TOL
                        for d, v in zip(observed["distances_mm"], offsets)), "wrong reported offsets")
            if "crossing" in observed:
                require(len(observed["crossing"]) == 2 and all(abs(number(a) - Decimal(b)) <= TOL
                        for a, b in zip(observed["crossing"], w["intersection_wcs"])), "wrong reported crossing")
            check_fractions(w, order != handles, observed["along_gap"], observed["along_crossed"])
        hit = record["hit"]
        check_fractions(target, record["first"] != target["ends"][0]["route"]["handle"], hit["t"], hit["u"])
        sources.append(record["source"])
    return sources


def check_fractions(w, reverse, t, u):
    a, b = number(t), number(u)
    require(0 < a < 1 and 0 < b < 1
            and abs((1-a if reverse else a)-Decimal(w["t"])) * Decimal(w["length_mm"]) <= TOL
            and abs(b-Decimal(w["u"])) * Decimal(w["crossed_length_mm"]) <= TOL,
            "wrong finite intersection in review")


def prepare(case, inventory, trial, spatial, domain):
    """Check both the raw inventory and the existing gap trial before lifting a single hold."""
    with localcontext() as ctx:
        ctx.prec = 80
        w, control, intervals = verify_geometry(case, spatial, domain)
        length = Decimal(w["length_mm"]) / 1000
        sources = check_reports(trial["gap_reviews"], w, control)
    ends = [[e["route"]["handle"], e["end"]] for e in w["ends"]]
    parents = {h for h, _ in ends}
    crossed = [w["crossed"]["handle"]]
    opens = {(r["handle"], r["endpoint"]) for r in inventory["open_ends"]
             if r["reason"] == "no_observed_contact"}
    require(all(tuple(side) in opens for side in ends), "unverified open ends")
    gaps = [g for g in inventory["gaps"] if parents.intersection((g["a"], g["b"]))]
    require(len(gaps) == 1 and gaps[0]["unique"] is True and gaps[0]["crossed"] == crossed
            and sorted([[gaps[0][k], gaps[0][k+"_side"]] for k in ("a", "b")]) == ends
            and Decimal(gaps[0]["length_m"]) == length, "ambiguous gap observation")
    links = [g for g in trial["gap_components"] if g["budget_trial_source"]]
    require(len(links) == 1 and links[0]["geometric_candidate"] and links[0]["endpoints"] == ends
            and links[0]["crossed"] == crossed, "missing paired trial binding")
    material = case["material"]
    n = material["count"]
    require(type(n) is int and n > 0 and material["basis"] in ("direct", "conditional"), "invalid pair count")
    rows = [r for r in trial["routes"] if r["handle"] in parents]
    require(len(rows) == 2 and rows[0]["normalized"] == rows[1]["normalized"], "different native materials")
    for row in rows:
        require(row["category"] == "paired_horizontal" and row["material_candidate"]
                and row["count"]["preferred"] == row["count"]["raw"] == n
                and row["scenarios"] and all(s["path_m"] == row["horizontal_m"] and s["wire_m"] is not None
                    and Decimal(s["vertical_m"]) == Decimal(s["reserve_per_wire_m"]) == 0
                    for s in row["scenarios"]), "incompatible pair count or path")
    included = [s["gap_components"] for s in trial["scenarios"] if s["count_policy"] == "design" and s["gap_included"]]
    require(included and all(len(g) == 1 and g[0]["endpoints"] == ends and g[0]["count"] == n
                             and Decimal(g[0]["length_m"]) == length for g in included), "unverified recovery")
    identity = dict(scenario=case["scenario"], crossed=w["crossed"],
                    endpoints=[dict(route=e["route"], end=e["end"]) for e in w["ends"]])
    return dict(id=key_of(identity), scenario=case["scenario"], **w, control=control, intervals=intervals,
                observation=gaps[0], geometry_sources=sources, sources=case["observations"], material=material,
                length_m=str(length), wire_m=exact(length, n), electrical_connection=None,
                contract_quantity=None, procurement=None)


def finish(group, case, rows, summary, view):
    """Count one recovery outside the native population, only after the usual drop proof."""
    complete = {key(r["identity"]): r for r in rows if r["classification"] == "complete"}
    m = group["material"]
    lamps, quantities = [], []
    for e in group["ends"]:
        row = complete.pop(key(e["route"]), None)
        require(row and row["inputs_compatible"] and row["full_body"] and row["category"] == "paired_horizontal"
                and row["path_m"] == row["horizontal_m"] and row["count_basis"] == m["basis"]
                and all(row[k] == m[k] for k in ("count", "model", "section_mm2")), "unqualified pair member")
        opposite = "start" if e["end"] == "end" else "end"
        devices = row["endpoints"][opposite]["devices"]
        require(row["endpoints"][e["end"]]["status"] == "not_observed"
                and row["endpoints"][opposite]["status"] == "observed"
                and not row["endpoints"][e["end"]]["devices"] and len(devices) == 1
                and devices[0]["kind"] == "ordinary_lamp" and any(devices[0]["witnesses"].get(k) for k in
                    ("line_members", "circle_members", "arc_members", "reported_outline_members")),
                "missing lamp outline")
        lamps.append(devices[0]["identity"])
        quantities.append(row["wire_m"])
    require(lamps == case["lamps"] and lamps[0] != lamps[1], "wrong outer lamp instances")
    group.update(lamps=lamps, native_wire_m=total(quantities), group_wire_m=total(quantities + [group["wire_m"]]),
                 review_sha256=view["paired_gap"])
    require("paired_gap" not in summary or summary["paired_gap"]["id"] == group["id"],
            "competing recovery")
    summary["paired_gap"] = group
    proof = case.get("combine")
    if proof is not None:
        prior = proof["prior"]
        require(len(prior) == len(complete) and {key(i) for i in prior} == complete.keys(),
                "incompatible prior population")
        if any("control" in r for r in complete.values()):
            from lighting_control import selection
            require(proof.get("lighting_control") == selection(complete.values()),
                    "incompatible lighting control review")
        for row in complete.values():
            if "switch_count" in row:
                require(proof.get("switch_counts") == row["switch_count"]["sha256"],
                        "incompatible prior switch count evidence")
        if "wire_combination" in summary:
            require(proof["wire_combination_sha256"] == summary["wire_combination"]["source"]["sha256"],
                    "incompatible drop evidence")
        elif proof["wire_combination_sha256"] is not None:
            proof = None
    for item in summary["wire_materials"]:
        if (item["model"], item["section_mm2"]) != (m["model"], m["section_mm2"]):
            continue
        item.update(recovery_m=group["wire_m"], recovery_basis=m["basis"])
        if proof is None or item["combined_m"] is None:
            item.update(direct_m=None, assumed_m=None, combined_m=None)
            summary["compatible_combination"] = False
            group["combination"] = "unresolved"
        else:
            prior_values = [r["wire_m"] for r in complete.values()
                            if r["model"] == m["model"] and r["section_mm2"] == m["section_mm2"]]
            item["combined_m"] = total(prior_values + [group["group_wire_m"]])
            group["combination"] = "conditional_wire_only"
