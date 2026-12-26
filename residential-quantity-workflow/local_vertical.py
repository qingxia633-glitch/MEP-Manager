"""Scoped engineering observations for unissued switch-drop geometry."""
import hashlib
import json
import re
from decimal import Decimal, localcontext
from pathlib import Path

from budget import IN_SCOPE, decimal_strings, indexed, load_evidence, number


SLOTS = {
    "span": {"span"}, "thickness": {"total_thickness"},
    "top": {"top_base", "top_local"}, "top_offset": {"top_offset"},
    "assembly": {"monolithic", "composite"}, "precast": {"precast_thickness"},
    "embedment": {"embedded_detail"}, "axis": {"axis_z", "midplane", "budget_axis"},
    "side": {"installation_side"}, "finish": {"finish_base", "finish_local"},
    "finish_offset": {"finish_offset"}, "mount": {"mount_height"},
    "port": {"bottom_proxy", "port_offset", "port_z"}, "turn": {"turn"},
}
ALL_ROLES = frozenset().union(*SLOTS.values())
NUMERIC = {"total_thickness", "precast_thickness", "top_base", "top_local",
           "top_offset", "finish_base", "finish_local", "finish_offset", "axis_z",
           "mount_height", "port_offset", "port_z"}
LEVELS = {"top_base", "top_local", "finish_base", "finish_local", "axis_z", "port_z"}
BASES = {"design", "observation", "derived", "assumption", "unresolved"}
HEIGHT_REFS = {"panel_bottom", "box_bottom", "box_center", "panel_center"}
SUBJECT_FIELDS = {"project_id", "drawing_id", "snapshot", "space", "parent_path", "owner", "handle"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sourced(ref, documents):
    """Resolve a field against a separately hash-checked project evidence file."""
    key = ref["sha256"]
    require(key in documents and isinstance(ref["path"], list) and ref["path"], "unknown source reference")
    obj = documents[key]
    for token in ref["path"]:
        if isinstance(obj, list):
            require(type(token) is int and 0 <= token < len(obj), "invalid source index")
        else:
            require(isinstance(obj, dict) and isinstance(token, str) and token in obj, "invalid source field")
        obj = obj[token]
    require(obj is not None and type(obj) is type(ref["expected"]) and obj == ref["expected"],
            "source field differs from reviewed evidence")
    return obj


def read_fact(fact, documents, datum, subject, *, reviewed=False):
    role = fact["role"]
    require(role in ALL_ROLES and role != "budget_axis" and fact["basis"] in BASES and
            fact["approval"] == "research_only" and isinstance(fact["scope"], str) and fact["scope"],
            "invalid vertical observation")
    citations = fact["evidence"]
    require(isinstance(citations, list) and citations, "missing vertical source")
    observed = [sourced(c, documents) for c in citations]
    if fact["basis"] == "unresolved":
        return None
    if role in LEVELS:
        require(fact.get("datum") == datum, "incompatible vertical datum")
    if role == "span":
        require(fact.get("applicability") in {"local_candidate", "sensitivity_only"}
                or (reviewed and fact.get("applicability") == "length_only"), "missing span applicability")
    if role in {"midplane","bottom_proxy"}:
        require(fact["basis"] == "assumption", "proxy must remain a conditional assumption")
    physical = role in {"port_z", "axis_z", "embedded_detail"} or (
        role == "port_offset" and fact["basis"] != "assumption")
    if physical:
        # A bare height or Boolean has no engineering meaning without its observation type.
        observation = observed[0]
        require(isinstance(observation, dict) and observation.get("kind") == role and
                observation.get("subject") == subject and observation.get("scope") == fact["scope"] and
                fact["basis"] in {"observation", "design"}, "unbound physical observation")
        require("value" not in fact and "prefix" not in fact and "suffix" not in fact,
                "physical observation cannot be overridden")
        if role == "embedded_detail":
            require(observation.get("embedded") is True, "missing affirmative precast embedment")
            return True
        require(observation.get("datum") == datum and observation.get("unit") == fact.get("unit"),
                "physical observation unit or datum mismatch")
        if role == "port_offset":
            require(observation.get("reference") == fact.get("reference") in HEIGHT_REFS,
                    "physical entry offset reference mismatch")
        observed[0] = observation["value"]
    if role not in NUMERIC:
        val = fact["value"]
        require(val is not None and val != "", "empty vertical fact")
        if reviewed and role == "bottom_proxy":
            require(val in ("panel_bottom", "not_physical_port")
                    and fact.get("reference", "panel_bottom") == "panel_bottom",
                    "incompatible bottom proxy")
        if role == "turn":
            require(isinstance(val, dict), "invalid wall transition")
        if role == "turn" and val.get("position") == "located":
            require(fact["basis"] in {"design", "observation"} and isinstance(observed[0],dict)
                    and observed[0].get("kind") == "turn" and observed[0].get("subject") == subject
                    and observed[0].get("value") == val, "unbound located wall transition")
        elif fact["basis"] in {"design","observation"}:
            require(type(observed[0]) is type(val) and observed[0] == val, "source observation mismatch")
        return val
    if "value" in fact:
        require(fact["basis"] == "assumption", "numeric design value must come from its source")
        value = fact["value"]
    else:
        value = observed[0]
        prefix, suffix = fact.get("prefix", ""), fact.get("suffix", "")
        if prefix or suffix:
            if reviewed:
                # Parse first. A registered affix cannot remove a digit, sign or unit.
                match = re.fullmatch(
                    r"(h=|底边距地)?([+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+))"
                    r"(\s*(mm|m|毫米|米|㎜)(安装)?)?", value) if isinstance(value, str) else None
                require(match and (match[1] or "") == prefix and (match[3] or "") == suffix
                        and (prefix != "h=" or role in {"total_thickness", "precast_thickness"})
                        and (not (prefix == "底边距地" or match[5]) or role == "mount_height"),
                        "invalid vertical source annotation")
                unit = {"毫米": "mm", "米": "m", "㎜": "mm"}.get(match[4], match[4])
                require(not unit or unit == fact.get("unit"), "conflicting vertical source unit")
                value = match[2]
            else:
                require(isinstance(value,str) and value.startswith(prefix) and value.endswith(suffix),
                        "source annotation does not match its recorded format")
                value = value[len(prefix):len(value)-len(suffix)]
    require(fact.get("unit") in {"mm","m"} and type(value) in (int,str), "invalid vertical unit or value")
    meters = number(value) * (Decimal("0.001") if fact["unit"] == "mm" else 1)
    if role in {"total_thickness","precast_thickness"}:
        require(meters > 0, "invalid slab thickness")
    if role == "mount_height":
        require(meters >= 0 and fact.get("reference") in HEIGHT_REFS, "invalid installation reference")
    return meters


def local_level(base, offset, facts, values):
    if base not in values:
        return None
    if facts[base]["role"].endswith("_local"):
        require(offset not in facts, "offset supplied for an already local elevation")
        return values[base]
    return values[base] + values[offset] if offset in values else None


AXIS_REVIEWS = Path(__file__).resolve().with_name("reviewed-budget-axes")


def reviewed_axes(view, result):
    """Resolve the installed budget-only supplement without changing the manifest."""
    from route_intervals import authority_bytes

    digest = view["budget_axes"]
    require(isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest), "invalid axis review digest")
    try:
        raw = authority_bytes(AXIS_REVIEWS / (digest + ".json"))
    except FileNotFoundError as exc:
        raise ValueError("missing axis review") from exc
    require(hashlib.sha256(raw).hexdigest() == digest, "changed axis review")
    from slab_sources import decode
    review = decode(raw)
    manifest = result["inputs"]["manifest"]
    require(type(review["version"]) is int and review["version"] == 1
            and review["kind"] == "design_budget_axes" and review["manifest_sha256"] == manifest
            and all(review[k] == view[k] for k in ("scope", "body", "window"))
            and all(review[k+"_sha256"] == view[k]["sha256"] for k in ("spatial_project", "regions")),
            "foreign axis review scope")
    instance = {k: view["scope"][k] for k in ("building", "floor", "dwelling", "locator")}
    registration = {"sha256": result["inputs"]["sources"]["spatial"]}
    rows = analyze(AXIS_REVIEWS, [review["sheet"]], review["sources"], instance, registration,
                   result["inventory"], result["spatial"], result["budget"],
                   axis_review=(digest, manifest))["routes"]
    require(rows, "empty axis review")
    pins = {pin["sha256"]:pin["path"] for pin in review["sources"]}
    for row in rows:
        for case in row["scenarios"]:
            fact = row["facts"][case["inputs"]["axis"]]
            case["axis_review"]["sources"] = [
                dict(file=pins[r["sha256"]], sha256=r["sha256"], field=r["path"]) for r in fact["evidence"]]
    return rows


def axis_reading(review, case, record, subject, documents, registration_sha256):
    """Only a reviewed external field can supply an absolute design height."""
    digest, manifest = review
    inputs = case["inputs"]
    facts = record["facts"]
    fact = facts[inputs["axis"]]
    span = facts[inputs["span"]]
    side = facts[inputs["side"]]
    purpose = case["purpose"]
    require(fact["role"] == "budget_axis" and fact["basis"] == "assumption"
            and fact["approval"] == "research_only" and fact["datum"] == subject["datum"]
            and set(fact) == {"role", "scope", "basis", "approval", "datum", "unit", "evidence"}
            and fact["scope"] == span["scope"]
            and purpose in {"candidate", "proxy", "sensitivity"}, "invalid budget axis binding")
    refs = fact["evidence"]
    require(isinstance(refs, list) and refs, "missing budget axis source")
    axis = sourced(refs[0], documents)
    require(isinstance(axis, dict) and axis["kind"] == "budget_axis"
            and axis["subject"] == subject and axis["manifest_sha256"] == manifest
            and axis["registration_sha256"] == registration_sha256
            and axis["scenario"] == case and axis["span"] == span["scope"] and axis["side"] == side["scope"]
            and axis["span"].strip() and axis["side"].strip(),
            "foreign budget axis binding")
    require(axis["unit"] == fact["unit"] in {"m", "mm"} and type(axis["value"]) in (int, str),
            "invalid budget axis unit or value")
    value = number(axis["value"])
    require(value is not None, "missing budget axis value")
    meters = value if axis["unit"] == "m" else value * Decimal("0.001")
    risks, pending = axis["limitations"], axis["open_items"]
    require(all(isinstance(items, list) and all(isinstance(s, str) and s.strip() for s in items)
                for items in (risks, pending)), "invalid budget axis limitations")
    if purpose == "candidate":
        require(not (risks or pending) and len(refs) == 2 and refs[1]["sha256"] != refs[0]["sha256"],
                "missing independent clearance or open design issue")
        detail = sourced(refs[1], documents)
        envelope, support = detail["clearance"], detail["transition"]
        require(detail["kind"] == "compatible_design_route" and detail["axis"] == axis
                and detail["interval"] == [0, 1] and all(type(t) is int for t in detail["interval"])
                and detail["turn"] == facts[inputs["turn"]]["value"]
                and isinstance(envelope, dict) and envelope["status"] == "clear"
                and isinstance(support, dict) and support["path"] == "one_drop_no_detour"
                and all(isinstance(k, str) and k.strip() for k in (envelope["section"], support["node"]))
                and all(type(envelope[k]) in (int, str) for k in ("min_axis_m", "max_axis_m"))
                and number(envelope["min_axis_m"]) <= meters <= number(envelope["max_axis_m"]),
                "foreign or insufficient design clearance")
    else:
        require(len(refs) == 1 and (purpose != "proxy" or (risks and pending)),
                "missing budget proxy limitations")
    return meters, dict(sha256=digest, manifest_sha256=manifest, span=axis["span"], side=axis["side"],
                        fact_register=record["fact_register"], limitations=risks, open_items=pending)


def classify(case, record, readings, line, area, budget, *, reviewed=None):
    inputs = case["inputs"]
    purposes = {"candidate","sensitivity","proxy"} if reviewed else {"candidate","sensitivity"}
    require(case["purpose"] in purposes and set(inputs) <= SLOTS.keys(),
            "invalid scenario input")
    facts, values = {}, {}
    for slot, key in inputs.items():
        fact = record["facts"][key]
        require(fact["role"] in SLOTS[slot], "incompatible evidence role: " + slot)
        facts[slot] = fact
        if readings[key] is not None:
            values[slot] = readings[key]
    if "span" in values and facts["span"]["applicability"] == "sensitivity_only":
        require(case["purpose"] == "sensitivity", "comparison slab has no local applicability")
    if "span" in facts and facts["span"]["applicability"] == "length_only":
        require(reviewed and case["purpose"] == "proxy", "length-only span cannot support a full path")
    issues = []
    for anchor, group in (("span", ("thickness","top","top_offset","axis","assembly","precast","embedment")),
                          ("side", ("finish","finish_offset","mount","port"))):
        if anchor not in values:
            issues.append("missing_" + anchor)
        else:
            require(values[anchor] == facts[anchor]["scope"] and
                    all(facts[s]["scope"] == values[anchor] for s in group if s in facts),
                    "incompatible " + anchor + " scope")
    top = local_level("top","top_offset",facts,values) if "span" in values else None
    finish = local_level("finish","finish_offset",facts,values) if "side" in values else None
    total = values.get("thickness") if "span" in values else None
    bottom = top - total if top is not None and total is not None else None
    axis = port = None
    if "axis" in values and bottom is not None:
        axis = top-total/2 if facts["axis"]["role"] == "midplane" else values["axis"]
        require(bottom <= axis <= top, "axis outside selected slab")
    if "port" in values and "side" in values:
        kind = facts["port"]["role"]
        if kind == "port_z":
            port = values["port"]
        elif "mount" in values and finish is not None:
            required = "panel_bottom" if kind == "bottom_proxy" else facts["port"]["reference"]
            require(facts["mount"]["reference"] == required, "incompatible mounting reference")
            port = finish + values["mount"] + (0 if kind == "bottom_proxy" else values["port"])
    if axis is None:
        issues.append("unresolved_pipe_axis")
    if port is None:
        issues.append("unresolved_entry")
    interface = topping = None
    if "assembly" not in values:
        issues.append("unknown_slab_construction")
    elif facts["assembly"]["role"] == "composite":
        if "precast" in values and "thickness" in values:
            layer_source = facts["precast"]["evidence"][0]
            total_source = facts["thickness"]["evidence"][0]
            require((layer_source["sha256"],layer_source["path"]) != (total_source["sha256"],total_source["path"]),
                    "precast and total thickness require distinct evidence fields")
        pre = values.get("precast")
        if pre is None:
            issues.append("unknown_precast_thickness")
        elif bottom is not None:
            require(pre < total, "precast thickness must be less than composite total")
            interface = bottom + pre
            topping = total - pre
            if axis is not None and axis <= interface and "embedment" not in values:
                issues.append("axis_in_precast_without_embedment")
    else:
        require("precast" not in facts and "embedment" not in facts, "incompatible construction fields")
    turn = values.get("turn")
    eligible_turn = False
    if turn is not None:
        require(isinstance(turn,dict) and facts["turn"]["scope"] == record["device"]["handle"],
                "foreign switch turn")
        require(all(turn.get(k) == values[k] for k in ("side","span") if k in values),
                "turn differs from selected span or installation side")
        segment, t = turn["segment"], number(turn["t"])
        last = len(line["vertices"])-2
        require(type(segment) is int and 0 <= segment <= last and t is not None and 0 <= t <= 1,
                "turn outside native route")
        is_start = record["end"] == "start"
        spans = area.get("per_segment_grid_t") or []
        interval = spans[segment] if segment < len(spans) else None
        if not interval or not number(interval[0]) <= t <= number(interval[1]):
            issues.append("turn_outside_registration")
        eligible_turn = (turn["direction"] == "ceiling_to_switch" and type(turn["count"]) is int and
                         turn["count"] == 1 and turn["position"] in {"located","endpoint_proxy"} and
                         (segment,t) == ((0,0) if is_start else (last,1)))
    if not eligible_turn:
        issues.append("single_endpoint_drop_not_supported")
    horizontal = number(line.get("length_m"))
    if horizontal is None or budget["scope_status"] not in IN_SCOPE:
        issues.append("native_length_or_scope_unresolved")
    distance = abs(axis-port) if axis is not None and port is not None else None
    if distance is not None and axis < port:
        issues.append("elevations_do_not_support_descent")
    # An intersection with a precast layer warrants a diagnostic distance only.
    assembly_issues = {"axis_in_precast_without_embedment", "unknown_slab_construction", "unknown_precast_thickness"}
    trial = horizontal + distance if not (set(issues) - assembly_issues) else None
    path = trial if not issues else None
    axis_basis = facts["axis"]["role"] if axis is not None else None
    entry_basis = facts["port"]["role"] if port is not None else None
    result = {"id":case["id"], "purpose":case["purpose"], "inputs":inputs,
            "datum":record["datum"], "slab_top_m":top, "slab_bottom_m":bottom,
            "total_slab_m":total, "precast_m":values.get("precast"), "precast_top_m":interface,
            "topping_m":topping, "local_finish_m":finish,
            "turn_xy_wcs_mm":line["vertices"][0 if record["end"]=="start" else -1][:2] if eligible_turn else None,
            "axis_basis":axis_basis, "entry_basis":entry_basis, "axis_m":axis, "entry_m":port, "distance_m":distance, "horizontal_m":horizontal,
            "geometric_trial_path_m":trial, "conditional_path_m":path, "unresolved":issues, "status":"conditional" if path is not None else "unresolved",
            "actual_path_m":None, "formal_path_m":None, "material_quantity":None, "procurement_quantity":None}


    if reviewed:
        require(eligible_turn and entry_basis == "bottom_proxy" and axis_basis == "budget_axis"
                and axis is not None and port is not None and axis > port and trial is not None,
                "incomplete budget axis or turn evidence")
        result["axis_review"] = reviewed
        if case["purpose"] == "candidate":
            require(not issues, "unresolved design construction")
        else:
            if reviewed["limitations"] or reviewed["open_items"]:
                issues.append("budget_construction_pending")
            result.update(conditional_path_m=None, status=case["purpose"])
    return result


def analyze(base, sheets, source_pins, instance, registration_pin, inventory, spatial, budget,
            *, axis_review=None):
    """Interpret scoped, externally prepared research observations after native discovery."""
    pins = {p["sha256"]:p for p in source_pins}
    lines = indexed(inventory["routes"])
    devices = indexed(inventory["devices"])
    budgets = indexed(budget["routes"])
    answer, seen, docs = [], set(), {}
    for pin in sheets:
        sheet = load_evidence(base,pin)
        require(sheet["version"] == 1 and sheet["instance"] == instance, "foreign vertical instance")
        require(registration_pin and sheet["registration_sha256"] == registration_pin["sha256"],
                "foreign registration evidence")
        for record in sheet["records"]:
            ri, di = record["route"], record["device"]
            require(set(ri)==SUBJECT_FIELDS and set(di)==SUBJECT_FIELDS, "incomplete native identity")
            line, device = lines[ri["handle"]], devices[di["handle"]]
            require(ri == dict(line["identity"],owner=line["owner"]) and
                    di == dict(device["identity"],owner=device["evidence"]["owner"]),
                    "foreign native identity")
            end = record["end"]
            require(end in {"start","end"} and line[end+"_devices"] == [di["handle"]] and
                    device["kind"]=="light_switch" and budgets[ri["handle"]]["category"]=="switch_drop",
                    "not a unique switch-drop endpoint")
            require(ri["handle"] not in seen, "duplicate native route in vertical sheets")
            seen.add(ri["handle"])
            require(isinstance(record["datum"],str) and record["datum"].strip(), "missing vertical datum")
            subject = {"instance":instance, "route":ri, "device":di, "end":end, "datum":record["datum"]}
            # Choices and reviewed fact definitions are separate pinned inputs.
            binding = record["fact_register"]
            key = binding["sha256"]
            require(key in pins and key != pin["sha256"] and "facts" not in record,
                    "missing independent vertical fact register")
            if key not in docs:
                docs[key] = load_evidence(base,pins[key])
            source_row = docs[key]["records"][binding["key"]]
            require(source_row["subject"] == subject and
                    source_row["registration_sha256"] == sheet["registration_sha256"],
                    "foreign fact register subject or registration")
            record = dict(record, facts=source_row["facts"])
            refs = [record["route_source"],record["device_source"]]
            refs.extend(record.get("measurement_references", []))
            for fact in record["facts"].values():
                refs.extend(fact["evidence"])
            for ref in refs:
                key = ref["sha256"]
                require(key in pins and key not in {pin["sha256"],binding["sha256"]}, "unregistered vertical source")
                if key not in docs:
                    docs[key] = load_evidence(base,pins[key])
            require(sourced(refs[0],docs)==ri and sourced(refs[1],docs)==di,"foreign source subject")
            for reference in record.get("measurement_references", []):
                sourced(reference,docs)
            with localcontext() as ctx:
                ctx.prec=80
                readings = {k:read_fact(f, docs, record["datum"], subject, reviewed=bool(axis_review)) for k,f in record["facts"].items()
                            if not axis_review or f["role"] != "budget_axis"}
                cases = record["scenarios"]
                names = [c["id"] for c in cases]
                require(names and all(isinstance(n,str) and n for n in names) and len(names)==len(set(names)),
                        "empty or duplicate scenario")
                if axis_review:
                    purposes = {c["purpose"] for c in cases}
                    require(not {"candidate", "proxy"} <= purposes, "pending design proxy on this route")
                results = []
                area = spatial.get("routes", {}).get(ri["handle"], {})
                for case in cases:
                    reviewed = None
                    if axis_review:
                        value, reviewed = axis_reading(axis_review, case, record, subject, docs,
                                                       registration_pin["sha256"])
                        readings[case["inputs"]["axis"]] = value
                    results.append(classify(case, record, readings, line, area, budgets[ri["handle"]],
                                            reviewed=reviewed))
            answer.append(dict(record,scenarios=decimal_strings(results),sheet=pin,
                               registration=registration_pin,exclusive=True))
    return {"version":1,"kind":"unissued_local_vertical_geometry","routes":answer,
            "contract_measurement":"not_evaluated","formal_quantity":None,"procurement_quantity":None}
