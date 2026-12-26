"""Design-only quantities projected from the current residential evidence chain."""
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from itertools import combinations
from pathlib import Path
import re

from budget import load_evidence
from interval_geometry import segments


def key(identity):
    return (identity["project_id"], identity["drawing_id"], identity["snapshot"], identity["space"],
            tuple(identity["parent_path"]), identity["owner"], identity["handle"])


def exact(value, multiplier=1):
    if value is None or multiplier is None:
        return None
    number = Decimal(value)
    with localcontext() as ctx:
        ctx.prec = len(number.as_tuple().digits) + len(str(multiplier)) + 2
        return format(number * multiplier, "f")


def total(values):
    nums = [Decimal(v) for v in values]
    if not nums:
        return None
    with localcontext() as ctx:
        ctx.prec = max(1, max(n.adjusted() for n in nums) - min(n.as_tuple().exponent for n in nums)
                       + len(str(len(nums))) + 2)
        return format(sum(nums), "f")


def classify(layer, full_body, competing, wire, horizontal_wire):
    if layer != "lighting":
        return "use_unresolved"
    if competing:
        return "competing"
    if full_body and wire is not None:
        return "complete"
    return "partial" if horizontal_wire is not None else "missing"


def select_vertical(record):
    """Keep all alternatives. Choose a path only for a unique candidate in this load case."""
    if not record:
        return [], None
    alternatives = []
    primary = []
    for scenario in record["scenarios"]:
        inputs = scenario["inputs"]
        def fact(role):
            return record["facts"].get(inputs.get(role), {}).get("value")
        turn = fact("turn") or {}
        matches = (scenario["purpose"] == "candidate" and scenario["axis_basis"] == "midplane"
                   and scenario["entry_basis"] == "bottom_proxy" and turn.get("count") == 1
                   and turn.get("direction") == "ceiling_to_switch"
                   and all(str(fact(k)) not in ("None", "") and Decimal(str(fact(k))) == 0
                           for k in ("top_offset", "finish_offset")))
        item = dict(scenario, standard_case=matches)
        alternatives.append(item)
        if matches or (scenario.get("axis_review") and scenario["axis_basis"] == "budget_axis"
                       and scenario["purpose"] == "candidate" and scenario["status"] == "conditional"):
            primary.append(item)
    return alternatives, primary[0] if len(primary) == 1 else None


def branch_clauses(context, count):
    """A comma continuation belongs only to the same explicit ordinary-lighting clause."""
    result = []
    if count is None:
        return result
    for note in context.get("project_notes", []):
        pattern = r"普通照明分支回路([^；;。\n]+)"
        for clause in re.finditer(pattern, note["raw"]):
            for item in re.finditer(r"(\d+)\s*[～~–-]\s*(\d+)根(?:线)?(?:穿)?([A-Za-z]+)(\d+)管", clause[1]):
                if int(item[1]) <= count <= int(item[2]):
                    start = clause.start(1) + item.start()
                    result.append(dict(code=item[3], size=item[4], raw=clause[0], source=context["source"],
                                       handle=note["handle"], span=[start, start + len(item[0])]))
    return result


def conduit_options(native, fields, clauses, path, ordinary):
    options = []
    def add(kind, code, size, methods, compatible, evidence, reason):
        if code and size:
            options.append(dict(scheme=kind, code=code, size=size, methods=methods,
                                path_m=path if compatible else None, evidence=evidence, condition=reason))
    methods = [native.get("laying")] if native.get("laying") else []
    add("native", native.get("conduit"), native.get("diameter"), methods, "CC" in methods,
        native, "自身敷设字段须与全段路径相符；地坪路由须独立取标高和转折。")
    methods = [m["value"] for m in fields.get("methods", [])]
    add("system", fields.get("conduit_code", {}).get("value"), fields.get("conduit_size", {}).get("value"),
        methods, "CC" in methods and ordinary, fields,
        "须核实同一户箱、实际回路及本段字段适用性；开关引下另须有墙内敷设依据。")
    for clause in clauses:
        add("ordinary_clause", clause["code"], clause["size"], [], ordinary, clause,
            "普通照明分支且无局部替代说明时优先送审；不构成选材批准。")
    return options


def contract_items(records, horizontal, wire):
    rules = {}
    for record in records:
        cells = record["cells"]
        code = next((v for k, v in cells.items() if re.fullmatch(r"A\d+", k)), None)
        text = next((v for k, v in cells.items() if re.fullmatch(r"E\d+", k)), "")
        rules[code] = text
    pipe = rules.get("QD.004", "")
    wiring = rules.get("QD.007", "")
    lamp = rules.get("QD.008", "")
    return dict(pipe_basis_m=horizontal if "设计图示尺寸" in pipe and "不考虑结构板及墙体内的垂直深度" in pipe else None,
                wire_basis_m=wire if "单线长度" in wiring else None, panel_reserve_m=None,
                panel_reserve_condition="同箱盘面及实际进箱导线须另有依据",
                lamp_tail_included="接线盒至灯具的软管和配线含在综合单价中" in lamp)


def wire_totals(items, compatible):
    items = list(items)
    def subtotal(basis):
        part = [row["wire_m"] for row in items if row["count_basis"] == basis]
        return total(part) if len(part) == 1 or compatible else None
    return dict(direct_m=subtotal("direct"), assumed_m=subtotal("conditional"),
                combined_m=total(row["wire_m"] for row in items) if compatible else None)


def verify_drop_source(base, witness, member, chosen, instance, registration_sha256, fact_register):
    """Replay the reviewed scenario in its own sheet, including its owning endpoint."""
    ref = witness["selected_scenario"]
    sheet = load_evidence(base, ref)
    if sheet["instance"] != instance or sheet["registration_sha256"] != registration_sha256:
        raise ValueError("foreign reviewed floor or registration")
    path = ref["field_path"]
    if (not isinstance(path, list) or len(path) != 4 or path[::2] != ["records", "scenarios"]
            or any(type(index) is not int or index < 0 for index in path[1::2])):
        raise ValueError("invalid reviewed scenario selector")
    if path[1] >= len(sheet["records"]):
        raise ValueError("missing reviewed route record")
    record = sheet["records"][path[1]]
    if (any(record[k] != member[k] for k in ("route", "device", "end", "datum"))
            or path[3] >= len(record["scenarios"])):
        raise ValueError("foreign reviewed drop")
    if record["fact_register"] != fact_register:
        raise ValueError("different reviewed vertical fact register")
    source = record["scenarios"][path[3]]
    if source != ref["expected"] or source != {k: chosen[k] for k in ("id", "purpose", "inputs")}:
        raise ValueError("different reviewed scenario")


def apply_wire_combination(base, pin, scope, manifest_sha256, native, rows, summary, *, fact_registers):
    if any("control" in r or r.get("vertical_choice") == "lighting_control_A" for r in rows):
        raise ValueError("external control rows cannot enter the wire combination")
    _combine(base, pin, scope, manifest_sha256, native, rows, summary, fact_registers=fact_registers)


def _combine(base, pin, scope, manifest_sha256, native, rows, summary, *, fact_registers):
    """An opt-in design-wire case for independently located, straight switch routes."""
    case = load_evidence(base, pin)
    case_dir = (base / pin["path"]).parent
    proof = load_evidence(case_dir, case["evidence"])
    proof_dir = (case_dir / case["evidence"]["path"]).parent
    instance = {k: scope[k] for k in ("building", "floor", "dwelling", "locator")}
    if (case["kind"] != "conditional_wire_combination" or type(case["version"]) is not int or case["version"] != 1
            or case["scope"] != scope or proof["common_instance"] != instance
            or not case["manifest_sha256"] == proof["manifest_sha256"] == manifest_sha256):
        raise ValueError("foreign design wire combination")

    complete = {key(r["identity"]): r for r in rows if r["classification"] == "complete"}
    drops = {k: r for k, r in complete.items() if r["vertical_choice"] is not None}
    witnesses = {key(w["route"]): w for w in proof["members"]}
    members = {key(m["route"]): m for m in case["members"]}
    if (len(drops) < 2 or not members.keys() == witnesses.keys() == drops.keys()
            or len(drops) != len(case["members"]) or len(drops) != len(proof["members"])
            or not all(r["inputs_compatible"] for r in complete.values())):
        raise ValueError("incomplete or duplicate design wire combination")
    devices, datums, bounds = set(), set(), []
    if any("control" in r for r in drops.values()):
        from lighting_control import selection
        if case.get("lighting_control") != selection(drops.values()):
            raise ValueError("wire combination lacks the reviewed lighting control set")
    for identity, row in drops.items():
        member, witness = members[identity], witnesses[identity]
        selected = [s for s in row["vertical_alternatives"] if s["id"] == row["vertical_choice"]]
        control = row.get("control")
        if control:
            binding = control["identity"]
            if (selected or binding["route"] != row["identity"]
                    or binding["switch"] != row["vertical_sources"]["device"]
                    or witness.get("lighting_control") != binding["review"]
                    or witness["selected_scenario"] != binding["source"]):
                raise ValueError("wire combination lacks the reviewed lighting control")
            selected = [control["selection"]]
        if len(selected) != 1:
            raise ValueError("ambiguous selected vertical case")
        chosen = selected[0]
        src = row["vertical_sources"]
        actual = dict(route=row["identity"], device=src["device"], end=src["end"],
                      scenario=chosen["id"], datum=chosen["datum"])
        reviewed = dict(route=witness["route"], device=witness["local_switch"], end=witness["end"],
                        scenario=witness["mode"], datum=witness["datum"])
        if "switch_count" in row:
            audit = row["switch_count"]
            if (audit["manifest_sha256"] != manifest_sha256 or case.get("switch_counts") != audit["sha256"]
                    or witness.get("switch_counts") != audit["sha256"]
                    or (not control and witness["selected_scenario"]["sha256"] != src["sheet"]["sha256"])):
                raise ValueError("wire combination lacks the switch count binding")
        if chosen.get("axis_basis") == "budget_axis":
            audit = chosen["axis_review"]
            if (chosen["standard_case"] or audit["manifest_sha256"] != manifest_sha256
                    or case.get("budget_axes") != audit["sha256"]
                    or witness.get("budget_axes") != audit["sha256"]
                    or witness["selected_scenario"]["sha256"] != src["sheet"]["sha256"]):
                raise ValueError("wire combination lacks the reviewed axis binding")
        elif not control and not chosen["standard_case"]:
            raise ValueError("wire combination does not bind the selected drop")
        if (member != actual or reviewed != actual or chosen["purpose"] != "candidate"
                or chosen["status"] != "conditional"
                or chosen["conditional_path_m"] is None or chosen["conditional_path_m"] != row["path_m"]):
            raise ValueError("wire combination does not bind the selected drop")
        if not control:  # A was replayed against the pinned, unextended view before aggregation.
            verify_drop_source(proof_dir, witness, member, chosen, instance,
                               src["registration"]["sha256"], fact_registers[identity])
        devices.add(key(src["device"]))
        datums.add(chosen["datum"])
        parts = segments(native[identity])
        if len(parts) != 1 or parts[0].sweep or parts[0].a[2] != parts[0].b[2]:
            raise ValueError("wire combination needs a supported planar straight route")
        a, b = parts[0].a, parts[0].b
        points = [a, b]
        if control:
            from fractions import Fraction
            points.extend(tuple(map(Fraction, control[k])) for k in ("switch","center"))
        bounds.append([(min(p[i] for p in points), max(p[i] for p in points)) for i in (0, 1)])

    if len(devices) != len(drops) or len(datums) != 1:
        raise ValueError("shared switch or different vertical datum")
    for left, right in combinations(bounds, 2):
        if not any(lmax < rmin or rmax < lmin for (lmin, lmax), (rmin, rmax) in zip(left, right)):
            raise ValueError("independent wire routes not demonstrated")

    for material in summary["wire_materials"]:
        items = [complete[key(ident)] for ident in material["routes"]]
        material.update(wire_totals(items, True))
    summary["wire_combination"] = dict(scope="conditional_wire_only", source=pin,
                                       evidence=case["evidence"], members=case["members"])


def aggregate(rows):
    from branch_purpose import _handle
    unique = {}
    for row in rows:
        *source, path, owner, h = key(row["identity"])
        ident = (*source, tuple(map(_handle, path)), _handle(owner), _handle(h))
        if ident in unique and row != unique[ident]:
            raise ValueError("conflicting observations for one native route")
        unique[ident] = row
    rows = list(unique.values())
    complete = [r for r in rows if r["classification"] == "complete"]
    # One local drop may coexist with same-ceiling pairs. Independent local drops require
    # a separate simultaneous-scenario proof; V0.1 deliberately withholds that subtotal.
    compatible = (all(r["inputs_compatible"] for r in complete)
                  and sum(r["vertical_choice"] is not None for r in complete) <= 1)
    groups = defaultdict(list)
    for r in complete:
        groups[r["model"], r["section_mm2"]].append(r)
    materials = []
    for (model, section), items in groups.items():
        materials.append(dict(model=model, section_mm2=section, **wire_totals(items, compatible),
                              routes=[r["identity"] for r in items]))
    options = []
    for scheme in ("native", "system", "ordinary_clause"):
        sizes = defaultdict(list)
        missing = []
        for r in complete:
            choices = [o for o in r["conduits"] if o["scheme"] == scheme]
            if len(choices) != 1 or choices[0]["path_m"] is None:
                missing.append(r["identity"])
            else:
                opt = choices[0]
                sizes[opt["code"], opt["size"]].append(opt["path_m"])
        options.append(dict(scheme=scheme, unresolved_routes=missing,
                            known_components=[dict(code=k[0], size=k[1], path_m=total(v) if compatible else None)
                                              for k, v in sizes.items()],
                            complete_scheme=bool(complete) and not missing and compatible))
    def coverage(candidates):
        return dict(numerator=sum(r["classification"] == "complete" for r in candidates),
                    denominator=len(candidates))
    summary = dict(classes=dict(Counter(r["classification"] for r in rows)),
                   body=coverage([r for r in rows if r["in_body"]]),
                   window_lighting=coverage([r for r in rows if r["in_window"] and r["layer"] == "lighting"]),
                   wire_materials=materials, exclusive_conduit_schemes=options,
                   compatible_combination=compatible, whole_dwelling_coverage=None)
    proxies = [(key(r["identity"]), a["proxy_wire_m"]) for r in rows
               for a in r.get("vertical_alternatives", []) if "proxy_wire_m" in a]
    if proxies:
        summary["length_proxies"] = dict(routes=len({k for k, _ in proxies}), alternatives=len(proxies),
                                         calculated=sum(q is not None for _, q in proxies), combined_m=None)
    return summary


def pipe_component(handle, length, overlaps):
    for pair in overlaps:
        if pair.get("covered") in (None, handle) or pair.get("covered") not in (pair["a"], pair["b"]):
            return None
    return length


def interval_states(pieces, footprint_covered):
    classes = {s["spatial_class"] for s in pieces}
    if (footprint_covered and pieces and "unresolved" in classes
            and all(s["geometry"] == "outside" for s in pieces)):
        return {"exterior_unqualified"}
    return classes or {"unresolved"}


def route_row(native, budget, topo, vertical, regions, *, paired_gap=None, switch_case=None):
    ident = topo["route"]
    if ident != dict(native["identity"], owner=native["owner"]):
        raise ValueError("foreign budget route")
    material = topo["local_material"]
    count_info = budget["count"]
    evidence = material.get("visible_marks", [])
    count = count_info["preferred"]
    basis = None
    if (material.get("count_status") == "direct" and evidence and all(
            m["target"] == ident and m["interval"] == [0, 1] and m["value"] == count for m in evidence)):
        basis = "direct"
    elif (count_info["basis"] == "conditional_unmarked_lighting_expression" and not evidence
          and material.get("count_status") == "native_only" and material.get("self_count") == count):
        basis = "conditional"
    count = count if basis else None
    own = material.get("native_fields", {})
    match = re.fullmatch(r"\s*([1-9]\d*)\s*[xX×*]\s*(\d+(?:\.\d+)?)\s*", str(own.get("wire_size", "")))
    section = match[2] if match and Decimal(match[2]) > 0 else None
    model = own.get("wire_type")
    switch = None
    if switch_case is not None:
        from switch_count import resolve
        switch = resolve(switch_case, native, budget, topo, vertical)
        count = switch["expression"]["preferred"]
        if not section or count != int(match[1]):
            raise ValueError("different native switch size")
        basis = "conditional"
    alternatives, chosen = select_vertical(vertical)
    body, window = regions
    full_body = body == {"inside"}
    in_body = bool(body & {"inside", "boundary"})
    in_window = bool(window & {"inside", "boundary"})
    horizontal = native["length_m"]
    path = None
    hypothesis = None
    reason = []
    pairing = budget["category"]
    if pairing == "lamp_pair" and len(budget["roles"]) == 2 and set(budget["roles"]) <= {"ordinary_lamp", "wet_lamp"}:
        scenarios = budget["scenarios"]
        if (horizontal is not None and scenarios and all(
                s.get("path_m") == horizontal and s.get("vertical_m") == "0" for s in scenarios)):
            path = horizontal
            hypothesis = "同顶板 CC 灯盒间无高差、绕行及额外引下"
            if "wet_lamp" in budget["roles"]:
                hypothesis += "；防水防尘灯假定吸顶，单独引下或壁装时须重算"
    elif chosen and pairing == "switch_drop":
        path = chosen["conditional_path_m"]
        hypothesis = ("已核设计断面及支承过渡、显式设计轴位、底边代理、一次转墙"
                      if chosen["axis_basis"] == "budget_axis" else
                      "普通完成面、一般板顶、板中管轴、底边代理、一次转墙")
    gaps = topo["geometric_intersections"]["gaps"]
    if paired_gap is not None:
        if (pairing != "paired_horizontal" or vertical or gaps != [paired_gap["observation"]]
                or ident not in [e["route"] for e in paired_gap["ends"]]):
            raise ValueError("unresolved or competing pair path")
        path = horizontal
        hypothesis = "同顶板 CC 灯盒间全程同行，无额外引下。仅本对避让恢复一次，详见独立分量"
        gaps = []
    competing = bool(topo["geometric_intersections"]["overlaps"] or gaps
                     or count_info["alternative"] is not None or material.get("count_status") in
                     {"conflicting", "invalid_binding"} or sum(s["standard_case"] for s in alternatives) > 1)
    if any(a.get("axis_review") for a in alternatives):
        if pairing != "switch_drop" or any(a["horizontal_m"] != horizontal for a in alternatives):
            raise ValueError("foreign budget axis route or length")
        competing |= sum(a["purpose"] == "candidate" for a in alternatives) > 1
        if chosen and basis != "direct" and switch is None:
            raise ValueError("reviewed design axis requires a direct count")
    if competing:
        reason.append("根数、断口、重合用途或转墙侧证据存在竞争，见逐段来源")
    for s in alternatives:
        if s["standard_case"]:
            reason.extend(s["unresolved"])
    if path is None:
        reason.append("缺少唯一受支持的全段路径")
    if not count:
        reason.append("全段根数未决")
    if not full_body:
        reason.append("全段主体空间依据不足")
    lighting = native["layer_kind"] == "lighting"
    if not lighting:
        reason.append("旁系母线用途未证")
    wire = exact(path, count) if model and section and not competing and full_body and lighting else None
    horizontal_wire = exact(horizontal, count) if lighting and model and section and not competing else None
    category = classify(native["layer_kind"], full_body, competing, wire, horizontal_wire)
    for s in alternatives:
        if s["purpose"] == "proxy":
            s["proxy_wire_m"] = (exact(s["geometric_trial_path_m"], count)
                                 if lighting and full_body and not competing and (basis == "direct" or switch)
                                 and model and section else None)
        if switch and not competing and full_body and s["purpose"] == "sensitivity":
            s["switch_count_sensitivity_m"] = exact(s["geometric_trial_path_m"], count)
        s["native_count_sensitivity_m"] = (
            exact(s["geometric_trial_path_m"] if s.get("axis_review") and s["purpose"] == "sensitivity"
                  else s["conditional_path_m"], material["self_count"])
            if not evidence and match and material.get("self_count") == int(match[1]) else None)
    fields = topo["system_row"].get("fields", {})
    options = conduit_options(own, fields, branch_clauses(topo["design_context"], count),
                              path, lighting and pairing in {"lamp_pair", "switch_drop"})
    # A ceiling plus a wall drop needs both methods on a proposed source.
    if pairing == "switch_drop":
        for option in options:
            if option["scheme"] in {"native", "system"} and "WC" not in option["methods"]:
                option["path_m"] = None
    pipe = pipe_component(ident["handle"], horizontal, topo["geometric_intersections"]["overlaps"])
    if pipe is None and topo["geometric_intersections"]["overlaps"]:
        reason.append("重合短段或部分重合用途未决，配管清单候选留空，禁止重复列量")
    return dict(identity=ident, layer=native["layer_kind"], in_body=in_body, full_body=full_body,
                in_window=in_window, region_classes=dict(body=sorted(body), window=sorted(window)),
                category=pairing, classification=category, endpoints=topo["endpoints"],
                circuit=topo["relations"]["membership"], panel=topo["configuration_candidate"],
                horizontal_m=horizontal, horizontal_wire_m=horizontal_wire, path_m=path,
                vertical_choice=chosen["id"] if chosen else None, vertical_alternatives=alternatives,
                vertical_sources=({k:vertical[k] for k in ("facts","sheet","registration","device","end")}
                                  if vertical else None), wire_hypothesis=hypothesis,
                inputs_compatible=bool(hypothesis) and path is not None, model=model, section_mm2=section,
                count=count, count_basis=basis, count_evidence=count_info, visible_marks=evidence,
                system_fields=fields, system_applicability=topo["system_field_status"],
                native_material=own, capture_sha256=material.get("capture_sha256"),
                wire_m=wire, conduits=options, geometry_competition=topo["geometric_intersections"],
                formula="H=原生长度(mm)/1000；P=H+V；W=P×N（全程同行）",
                contract=contract_items(topo["contract_context"], pipe if full_body and lighting else None,
                                        None if paired_gap else wire),
                reasons=reason, rules=budget["rules"], formal_wire=None, formal_conduit=None, procurement=None,
                **({"switch_count": switch} if switch else {}))


def region_observations(spatial, selector, kind):
    found = [r for r in spatial["regions"] if [r["id"], r["version"]] == selector and r["kind"] == kind]
    if len(found) != 1:
        raise ValueError("missing or ambiguous budget region")
    region = found[0]
    if not region.get("area_m2") or kind == "dwelling" and not region.get("reviewed_selection_record_sha256"):
        raise ValueError("region lacks registered boundary evidence")
    return region


def frozen_components(cases, lighting):
    variants = set()
    for case in cases:
        if case["count_policy"] != "design" or case["gap_included"]:
            continue
        values = [(r["handle"], r["path_m"], r["count"], r["wire_m"]) for r in case["wire_components"]]
        handles = [v[0] for v in values]
        if len(set(handles)) != len(handles) or not set(handles) <= lighting:
            raise ValueError("invalid frozen component population")
        variants.add((tuple(sorted(values)), case["known_complete_wire_m"]))
    if len(variants) != 1:
        raise ValueError("ambiguous frozen scenario")
    return variants.pop()


def historical(base, pin, result, window_keys, *, replay_frozen=None):
    if not pin:
        return None
    old = load_evidence(base, pin)
    old_survey = old["inputs"]["sources"]["survey"]
    if (any(old[k] != result[k] for k in ("identity", "building", "floor", "dwelling", "locator"))
            or replay_frozen is None and old_survey != result["inputs"]["sources"]["survey"]):
        raise ValueError("foreign frozen window observation")
    old_ids = {key(dict(r["identity"], owner=r["owner"])) for r in old["inventory"]["routes"]}
    if old_ids != window_keys:
        raise ValueError("frozen and selected windows have different native populations")
    lighting = {r["handle"] for r in old["inventory"]["routes"] if r["layer_kind"] == "lighting"}
    current_lighting = {r["handle"] for r in result["inventory"]["routes"]
                        if key(dict(r["identity"],owner=r["owner"])) in window_keys and r["layer_kind"] == "lighting"}
    observed = frozen_components(old["budget"]["scenarios"], lighting)
    scenarios = replay_frozen(old_survey) if replay_frozen is not None else result["budget"]["scenarios"]
    if lighting != current_lighting or observed != frozen_components(scenarios, current_lighting):
        raise ValueError("frozen quantities or population differ from independent window replay")
    components, quantity = observed
    handles = [v[0] for v in components]
    return dict(source=pin, numerator=len(handles), denominator=len(lighting), wire_m=quantity,
                routes=list(handles), status="frozen_window_only")


def spatial_only(source, states):
    """Preserve native identity and geometry when the dwelling electrical lookup missed a route."""
    ident = source["identity"]
    length = source["native_length_mm"]
    with localcontext() as ctx:
        ctx.prec = len(str(length)) + 4
        horizontal = format(Decimal(length) / 1000, "f") if length is not None else None
    in_body, in_window = [bool(x & {"inside", "boundary"}) for x in states]
    return dict(identity=ident, layer="unknown", source_layer=source["native"].get("l"),
                in_body=in_body, full_body=False, in_window=in_window,
                region_classes=dict(body=sorted(states[0]),window=sorted(states[1])),
                endpoints={}, graphic_observations=source["endpoint_contacts"], category="unresolved",
                classification="missing", horizontal_m=horizontal, horizontal_wire_m=None, path_m=None,
                vertical_choice=None, vertical_alternatives=[], vertical_sources=None,
                wire_hypothesis=None, inputs_compatible=False, model=None, section_mm2=None,
                count=None, count_basis=None, visible_marks=[], wire_m=None, conduits=[],
                circuit=None, native_material=None, contract=contract_items([], None, None),
                reasons=["已读取空间母线；电气调查视图未覆盖此实例，保留待核"],
                formal_wire=None, formal_conduit=None, procurement=None)


def build_view(view_path, result, topology, *, replay_frozen=None, replay_gap=None, switch_params=None, survey=None, panel_domain=None):
    from route_intervals import run as spatial_query
    from json import loads
    raw_view = view_path.read_bytes()
    view = loads(raw_view)
    if view.get("version") != 1 or view["scope"] != {
            k:result[k] for k in ("identity","building","floor","dwelling","locator")}:
        raise ValueError("foreign design budget scope")
    base = view_path.resolve().parent
    paths = []
    for k in ("spatial_project", "regions"):
        load_evidence(base, view[k], binary=True)
        paths.append(base / view[k]["path"])
    domains = {}
    needs_domain = panel_domain is not None or "paired_gap" in view or "measurement_policy" in view
    spatial = spatial_query(*paths, domains=domains) if needs_domain else spatial_query(*paths)
    if (spatial["identity"] != result["identity"] or spatial["building"] != result["building"]
            or spatial["survey_source"]["sha256"] != result["inputs"]["sources"]["survey"]):
        raise ValueError("spatial survey differs from budget inventory")
    if panel_domain is not None:
        panel_domain.extend(domains[tuple(view["body"])])
    body = region_observations(spatial, view["body"], "dwelling")
    window = region_observations(spatial, view["window"], "survey_window")
    regions = [body, window]
    native = {key(dict(r["identity"], owner=r["owner"])):r for r in result["inventory"]["routes"]}
    budgets = {r["handle"]:r for r in result["budget"]["routes"]}
    group, parents = None, set()
    if "paired_gap" in view:
        from paired_gap import REVIEWS, read_case, validate_scope, prepare, finish
        case = read_case(view["paired_gap"])
        validate_scope(case, view, result["inputs"])
        trial = replay_gap(REVIEWS, case["observations"])
        group = prepare(case, result["inventory"], trial, spatial, domains[tuple(view["body"])])
        parents = {key(e["route"]) for e in group["ends"]}
        handles = {e["route"]["handle"] for e in group["ends"]}
        budgets.update({r["handle"]: r for r in trial["routes"] if r["handle"] in handles})
    verticals = {key(v["route"]):v for v in result["budget"].get("local_vertical", {}).get("routes", [])}
    added = set()
    if "budget_axes" in view:
        from local_vertical import reviewed_axes
        for record in reviewed_axes(view, result):
            identity = key(record["route"])
            if identity in verticals:
                raise ValueError("axis review cannot replace an existing vertical record")
            verticals[identity] = record
            added.add(identity)
    switches = {}
    if "switch_counts" in view:
        from switch_count import reviewed_switches
        switches = reviewed_switches(view, result, switch_params)
    rows, window_keys, outside_unqualified = [], set(), []
    for uid, source in spatial["routes"].items():
        ident = source["identity"]
        rk = key(ident)
        states = []
        for region in regions:
            observation = region["routes"][uid]
            pieces = observation["intervals"]
            classes = interval_states(pieces, region is body and region.get("complete_area_covered") is True)
            if "exterior_unqualified" in classes:
                outside_unqualified.append(dict(identity=ident, intervals=pieces))
            states.append(classes)
        if states[1] & {"inside","boundary"}:
            window_keys.add(rk)
        if not any(st & {"inside","boundary","unresolved"} for st in states):
            continue
        line = native.get(rk)
        if line is None:
            row = spatial_only(source, states)
        else:
            graph = topology(ident["handle"])
            if graph["native_geometry"] != source["native"]:
                raise ValueError("spatial and electrical native geometry differ")
            row = route_row(line, budgets[line["handle"]], graph, verticals.get(rk), states,
                            paired_gap=group if rk in parents else None,
                            switch_case=switches.pop(line["handle"], None))
        row["region_intervals"] = [region["routes"][uid] for region in regions]
        rows.append(row)
    if switches:
        raise ValueError("unobserved switch count route")
    if added - {key(r["identity"]) for r in rows if r["vertical_sources"]}:
        raise ValueError("unobserved budget axis route")
    frozen = historical(base, view.get("historical"), result, window_keys, replay_frozen=replay_frozen)
    pending = []
    if "lighting_control" in view:
        from lighting_control import apply
        from slab_sources import decode
        pending = apply(decode(raw_view), result["inputs"], rows)
    summary = aggregate(rows)
    if pending:
        summary.update(pending_controls=pending, compatible_combination=False)
        for item in summary["wire_materials"]:
            item.update(direct_m=None, assumed_m=None, combined_m=None)
    elif "wire_combination" in view:
        geometry = {key(r["identity"]): r["native"] for r in spatial["routes"].values()}
        _combine(base, view["wire_combination"], view["scope"],
                               result["inputs"]["manifest"], geometry, rows, summary,
                               fact_registers={k: v["fact_register"] for k, v in verticals.items()})
    if parents:
        finish(group, dict(case, combine=None) if pending else case, rows, summary, view)
    for metric, name in (("body","body"),("window_lighting","window")):
        uncertain = [r["identity"] for r in rows if "unresolved" in r["region_classes"][name]
                     and not (set(r["region_classes"][name]) & {"inside","boundary"})
                     and (name == "body" or r["layer"] in {"lighting","unknown"})]
        if name == "window":
            uncertain.extend(r["identity"] for r in rows if r["layer"] == "unknown" and r["in_window"])
        if uncertain:
            summary[metric].update(known_denominator=summary[metric]["denominator"], denominator=None,
                                   unresolved_population=uncertain)

    output = dict(version=1, kind="unissued_residential_design_budget", scope=view["scope"],
                inputs=result["inputs"], regional_sources={k:view[k] for k in ("spatial_project","regions")},
                regions=[{k:v for k,v in r.items() if k not in ("routes","devices")} for r in regions],
                rows=rows, exterior_unqualified=outside_unqualified, summary=summary, historical=frozen,
                contract_sources=result["budget"].get("panel_system_row",{}).get("contract_context", []),
                panel_condition=result["budget"].get("panel_system_row",{}).get("reserve"),
                formal_wire=None, formal_conduit=None, procurement=None, real_box_reserve=None,
                whole_dwelling_coverage=None)
    if "measurement_policy" in view:
        from measurement import measure
        output["measurement"] = measure(view, result["inputs"]["manifest"], survey, rows, summary,
                                        [x["native"] for x in spatial["routes"].values()],
                                        domains[tuple(view["body"])])
    return output
