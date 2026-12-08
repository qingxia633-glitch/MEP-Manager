"""Scoped engineering observations for unissued switch-drop geometry."""
from decimal import Decimal, localcontext

from budget import IN_SCOPE, decimal_strings, indexed, load_evidence, number


SLOTS = {
    "span": {"span"}, "thickness": {"total_thickness"},
    "top": {"top_base", "top_local"}, "top_offset": {"top_offset"},
    "assembly": {"monolithic", "composite"}, "precast": {"precast_thickness"},
    "embedment": {"embedded_detail"}, "axis": {"axis_z", "midplane"},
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


def read_fact(fact, documents, datum, subject):
    role = fact["role"]
    require(role in ALL_ROLES and fact["basis"] in BASES and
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
        require(fact.get("applicability") in {"local_candidate","sensitivity_only"}, "missing span applicability")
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


def classify(case, record, readings, line, area, budget):
    inputs = case["inputs"]
    require(case["purpose"] in {"candidate","sensitivity"} and set(inputs) <= SLOTS.keys(),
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
    return {"id":case["id"], "purpose":case["purpose"], "inputs":inputs,
            "datum":record["datum"], "slab_top_m":top, "slab_bottom_m":bottom,
            "total_slab_m":total, "precast_m":values.get("precast"), "precast_top_m":interface,
            "topping_m":topping, "local_finish_m":finish,
            "turn_xy_wcs_mm":line["vertices"][0 if record["end"]=="start" else -1][:2] if eligible_turn else None,
            "axis_basis":axis_basis, "entry_basis":entry_basis, "axis_m":axis, "entry_m":port, "distance_m":distance, "horizontal_m":horizontal,
            "geometric_trial_path_m":trial, "conditional_path_m":path, "unresolved":issues, "status":"conditional" if path is not None else "unresolved",
            "actual_path_m":None, "formal_path_m":None, "material_quantity":None, "procurement_quantity":None}


def analyze(base, sheets, source_pins, instance, registration_pin, inventory, spatial, budget):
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
                readings = {k:read_fact(f,docs,record["datum"],subject) for k,f in record["facts"].items()}
                cases = record["scenarios"]
                names = [c["id"] for c in cases]
                require(names and all(isinstance(n,str) and n for n in names) and len(names)==len(set(names)),
                        "empty or duplicate scenario")
                results = [classify(c,record,readings,line,spatial.get("routes",{}).get(ri["handle"],{}),
                                    budgets[ri["handle"]]) for c in cases]
            answer.append(dict(record,scenarios=decimal_strings(results),sheet=pin,
                               registration=registration_pin,exclusive=True))
    return {"version":1,"kind":"unissued_local_vertical_geometry","routes":answer,
            "contract_measurement":"not_evaluated","formal_quantity":None,"procurement_quantity":None}
