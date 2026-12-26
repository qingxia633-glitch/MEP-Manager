"""Reviewed unmarked switch interpretations for the design view only."""
from decimal import localcontext
import hashlib
import json
from pathlib import Path
import re

from budget import count_evidence, load_evidence, number
from local_vertical import require

REVIEWS = Path(__file__).resolve().with_name("reviewed-switch-counts")
EXPRESSION = "conditional_switch_control_expression"


def reviewed_switches(view, result, params):
    """Only installed reviews may interpret symbol combinations and rule exceptions."""
    from route_intervals import authority_bytes

    digest = view["switch_counts"]
    require(isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest), "invalid switch count review")
    raw = authority_bytes(REVIEWS / (digest + ".json"))
    require(hashlib.sha256(raw).hexdigest() == digest, "changed switch count review")
    from slab_sources import decode
    review = decode(raw)
    inputs = result["inputs"]
    require(type(review["version"]) is int and review["version"] == 1
            and review["kind"] == "unmarked_switch_counts" and review["manifest_sha256"] == inputs["manifest"]
            and all(review[k] == view[k] for k in ("scope", "body", "window"))
            and all(review[k+"_sha256"] == view[k]["sha256"] for k in ("regions", "spatial_project"))
            and review["budget_axes"] == view.get("budget_axes"), "foreign switch count review")
    doc = load_evidence(REVIEWS, review["source"])
    identity = view["scope"]["identity"]
    require(doc["scope"]["DWG"] == identity["snapshot"]
            and all(doc["scope"]["identity"][k] == v for k,v in identity.items())
            and any(p["sha256"] == inputs["sources"]["survey"] for p in doc["sources"]),
            "foreign electrical evidence")
    clauses = review["clauses"]
    require(isinstance(clauses, dict) and clauses and all(
        isinstance(text, str) and text.strip() and text == doc["notes"].get(k)
        for k,text in clauses.items()), "missing or changed switch rule")
    require(review["application"] == "unmarked_lighting_switch" and review["count_clause"] in clauses,
            "wrong count clause scope")
    rows = {}
    for item in review["records"]:
        handle = item["route"]["handle"]
        require(handle not in rows, "competing switch count interpretations")
        rows[handle] = (digest, review, doc, item, params)
    require(rows, "empty switch count review")
    return rows


def outline(graph, end, identity, kinds):
    ep = graph["endpoints"][end]
    require(ep["status"] == "observed" and len(ep["devices"]) == 1, "ambiguous switch branch endpoint")
    device, = ep["devices"]
    require(device["identity"] == identity and device["kind"] in kinds and any(
        device["witnesses"].get(k) for k in ("line_members","circle_members","arc_members",
                                             "reported_outline_members")), "foreign or missing branch outline")
    return device


def verify_symbol(doc, record, device):
    switch = record["switch"]["handle"]
    evidence = device["device_evidence"]
    require(evidence == record["device_evidence"] and evidence["definition"]
            and evidence["owner"] == record["switch"]["owner"]
            and evidence["parent_path"] == record["switch"]["parent_path"], "foreign switch instance")
    symbol = doc["switch_shape_witnesses"][switch]
    attrs = [a for a in evidence["instance_attributes"] if a["k"] == "A"]
    require(len(attrs) == 1 and attrs[0]["owner"] == switch and symbol["symbol"] == switch
            and [[a[0],a[2]] for a in symbol["instance_attributes"] if a[1] == "A"]
            == [[attrs[0]["h"],attrs[0]["v"]]], "missing switch tag")
    tag = attrs[0]["v"]
    names = [a["v"] for a in evidence.get("inherited", []) if a["k"] == "A"]
    legend = doc["legend_rows"][record["legend_row"]]["glyphs"]
    distance, peer = doc["closest_same_block_center_mm_and_handle"][switch]
    require((names or [tag]) == [record["switch_type"]] and record["switch_type"].strip()
            and len(legend) == 1 and [a["value"] for a in legend[0]["attrs"]
                if a["key"] == "A" and a["owner"] == legend[0]["h"]] == [record["switch_type"]]
            and peer and peer != switch and number(distance) > 2 * number(symbol["radius"]) > 0,
            "opposed, ambiguous or different switch symbol")
    members = {w["member_path"][-1] for k in ("line_members","circle_members","arc_members")
               for w in device["witnesses"].get(k, [])}
    require(any(w["segment"] == record["route"]["handle"] and type(w["end"]) is int
                and w["end"] == ("start","end").index(record["end"]) and w["member"] in members
                for w in symbol["witnesses"]), "foreign switch contact")
    return tag


def resolve(case, native, budget, graph, vertical):
    digest, review, doc, r, params = case
    ident = graph["route"]
    end = r["end"]
    handle = ident["handle"]
    heading = review["heading"]
    notes = graph["design_context"]["project_notes"]
    # The visible-mark priority rule is distinct from the pipe and laying rules on this same row.
    require(review["rule"] == "RES-E-008" and heading != review["count_clause"]
            and heading in review["clauses"] and [note["raw"] for note in notes if note["handle"] == heading]
            == [review["clauses"][heading]] and r["route"] == ident and end in {"start","end"} and r["switch"] != r["lamp"]
            and r["interval"] == [0,1] and all(type(t) is int for t in r["interval"])
            and review["rule"] in budget["rules"] and budget["category"] == "switch_drop"
            and native["layer_kind"] == "lighting" and budget["handle"] == native["handle"] == handle,
            "foreign unmarked switch scope")
    opposite = "end" if end == "start" else "start"
    switch = outline(graph, end, r["switch"], {"light_switch"})
    outline(graph, opposite, r["lamp"], {"ordinary_lamp","wet_lamp"})
    require(native[end+"_devices"] == [r["switch"]["handle"]]
            and native[opposite+"_devices"] == [r["lamp"]["handle"]]
            and doc["incidence_by_existing_witnesses"][handle]
            == native["start_devices"] + native["end_devices"], "foreign branch endpoints")
    if vertical:
        require(vertical["route"] == ident and vertical["device"] == r["switch"] and vertical["end"] == end
                and vertical["sheet"]["sha256"] == r["sheet_sha256"], "foreign switch drop")
    else:
        require(r["sheet_sha256"] is None, "missing switch drop")
    tag = verify_symbol(doc, r, switch)
    mount = params["switch_mounts"][tag]
    if vertical:
        require(mount["datum"] == "architectural_finished_floor" and mount["point"] == "bottom_edge"
                and number(mount["bottom_m"]) > 0, "unsupported installation reference")
        for scenario in vertical["scenarios"]:
            if scenario["entry_basis"] == "bottom_proxy":
                with localcontext() as ctx:
                    ctx.prec = 80
                    require(number(scenario["entry_m"]) - number(scenario["local_finish_m"]) == number(mount["bottom_m"]),
                            "different installation height")
    n = r["unmarked_count"]
    require(mount == r["mount"] and budget["mount_sources"] == [mount] and mount["source"].strip()
            and type(n) is int and type(r["returns"]) is int and n == r["returns"] + 1 and n > 1
            and r["interpretation"] == "single_symbol_shared_phase"
            and r["run"] == "together_without_branch_or_extra_conductor"
            and isinstance(r["limitations"], list) and r["limitations"]
            and all(isinstance(s, str) and s.strip() for s in r["limitations"]), "inapplicable switch expression")
    clause = review["clauses"][review["count_clause"]]
    require(re.search(rf"(?<![\d.+-]){n}\s*根", clause), "missing reviewed count in source")
    material = graph["local_material"]
    wire = doc["wires"][handle]
    own = native["normalized"]
    require(native["count_status"] == "unmarked" and native["marks"] == wire["direct"] == []
            and material["count_status"] == "native_only" and material["visible_marks"] == []
            and wire["owner"] == ident["owner"] == doc["scope"]["identity"]["owner"]
            and material["capture_sha256"] == r["capture_sha256"]
            and material["native_fields"] == budget["normalized"] == own
            and r["native"] == dict(wire_type=wire["xd"]["ltype"], wire_size=wire["xd"]["lnoar"])
            and all(own[k] == v for k,v in r["native"].items()) and own["wire_type"].strip()
            and type(material["self_count"]) is int and material["self_count"] == n,
            "marked, conflicting or foreign switch material")
    # Replay the original configuration first. Only fill an absent count on a local copy.
    original = count_evidence(native, params, None, n, mount, "switch_drop")
    require(original == budget["count"] and original["basis"] == EXPRESSION
            and ("unmarked_count" not in mount or original["preferred"] == n),
            "inactive or competing switch rule")
    expression = count_evidence(native, params, None, n, dict(mount, unmarked_count=n), "switch_drop")
    require(expression["basis"] == EXPRESSION and expression["preferred"] == n
            and expression["alternative"] is None, "unresolved switch expression")
    return dict(sha256=digest, source=review["source"], manifest_sha256=review["manifest_sha256"],
                rule=review["rule"], count_clause=review["count_clause"], clauses=review["clauses"], record=r, expression=expression,
                control_pairing=None, circuit_membership=None)
