"""Apply the residential v1 rule library to one identity-checked native inventory.

Contract: the public workflow resolves project parameters and their source references
before calling calculate_budget. Inventory rows come from discovery, never a budget
answer list. Each number is a component of a conditional, single-dwelling preview.
Invariant: unique native identities per scope, lengths in m, physical path counted
once per material item. No formal quantities or authorizations can be constructed.
Failure: unknown materials, contacts, counts, height assumptions, and coverage stay
visible. Null means unavailable. A proven zero is a separate numeric value.
Acceptance: the same functions handle different dwelling inventories, independent
design counts and native alternatives, wet rooms, overlaps and crossing pairs.
"""
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation, localcontext

D = Decimal
LAMP_KINDS = {"ordinary_lamp", "wet_lamp"}
IN_SCOPE = {"anchored_candidate", "partition_candidate", "inside_research_window"}
RULE_IDS = {f"RES-E-{i:03d}" for i in range(1, 32)}


def number(value):
    if value is None:
        return None
    try:
        value = D(str(value))
    except InvalidOperation as exc:
        raise ValueError("invalid engineering value") from exc
    if not value.is_finite():
        raise ValueError("non-finite engineering value")
    return value


def count(value):
    """CAD annotations must represent positive integers without coercive rounding."""
    text = str(value).strip()
    if re.fullmatch(r"[1-9]\d*", text):
        return int(text)
    return None


def indexed(rows):
    result = {}
    for row in rows:
        h = row["handle"]
        if not isinstance(h, str) or not h or h in result:
            raise ValueError("missing or duplicate native identity")
        result[h] = row
    return result


def enabled(params, key):
    return params.get("assumptions", {}).get(key) is True


def decimal_strings(value):
    if isinstance(value, D):
        return str(value)
    if isinstance(value, list):
        return [decimal_strings(x) for x in value]
    if isinstance(value, dict):
        return {k: decimal_strings(v) for k, v in value.items()}
    return value


def actual_mount(device, table):
    if not device:
        return {}
    attrs = device.get("evidence", {}).get("instance_attributes", [])
    tags = {a["v"] for a in attrs if a.get("k") == "A" and a.get("owner") == device["handle"]}
    if len(tags) == 1:
        return table.get(next(iter(tags)), {})
    return {}


def raw_material(native, system):
    match = re.fullmatch(r"\s*(\d+)\s*[xX×*]\s*(\d+(?:\.\d+)?)\s*",
                         str(native.get("wire_size", "")))
    native_n = count(match[1]) if match else None
    purpose = system.get("purpose")
    expected_section = number(system.get("cross_section_mm2"))
    matches = bool(native_n and expected_section and expected_section > 0
                   and D(match[2]) == expected_section
                   and system.get("circuit") and system.get("wire_type")
                   and str(native.get("circuit", "")).strip().casefold() == str(system["circuit"]).strip().casefold()
                   and str(native.get("wire_type", "")).strip().casefold() == str(system["wire_type"]).strip().casefold()
                   and purpose in {"lighting", "socket"}
                   and system.get("product_basis") == "individual_conductor")
    return native_n, matches


def classify(roles, qualified, purpose, competing):
    if not qualified:
        return "unclassified"
    if competing:
        return "contact_conflict"
    if "panel" in roles:
        return "panel_endpoint"
    if purpose == "socket" and roles == ["socket", "socket"]:
        return "socket_pair"
    if purpose == "lighting":
        if all(role in LAMP_KINDS for role in roles):
            return "lamp_pair"
        if "light_switch" in roles and any(role in LAMP_KINDS for role in roles):
            return "switch_drop"
    return "horizontal_only"


def count_evidence(route, params, default_n, raw_n, mount, category):
    observed = set()
    valid = route.get("count_status") not in {"invalid_binding", "conflicting"}
    for mark in route["marks"]:
        n = count(mark.get("value"))
        if (n is None or not mark.get("attrib") or not mark.get("marker")
                or mark["owner"] != mark["marker"] or mark.get("target") != route["handle"]):
            valid = False
        else:
            observed.add(n)
    preferred = None
    basis = "unresolved"
    if not valid or len(observed) > 1:
        basis = "invalid_or_competing_annotations"
    elif category != "unclassified" and len(observed) == 1:
        preferred = next(iter(observed))
        basis = "native_bound_annotation"
    elif not observed and enabled(params, "unmarked_lighting"):
        if category == "switch_drop" and mount:
            preferred = count(mount.get("unmarked_count"))
            basis = "conditional_switch_control_expression"
        elif category in {"lamp_pair", "panel_endpoint", "paired_horizontal"} and params["system"].get("purpose") == "lighting":
            preferred = default_n
            basis = "conditional_unmarked_lighting_expression"
    if valid and not observed and category == "socket_pair" and enabled(params, "unmarked_socket"):
        preferred = default_n
        basis = "conditional_unmarked_socket_expression"
    return {"preferred": preferred, "raw": raw_n, "observed": sorted(observed),
            "basis": basis, "marks": route["marks"],
            "alternative": raw_n if preferred and raw_n and preferred != raw_n else None}


def overlap_holds(pairs, native):
    """Keep the containing route. Equal, partial and disputed overlaps withhold both."""
    holds = set()
    for pair in pairs:
        a, b = pair["a"], pair["b"]
        if a not in native or b not in native or a == b:
            raise ValueError("overlap references a different scope or the same route")
        covered = pair.get("covered")
        if covered in (a, b):
            other = b if covered == a else a
            short, long = [number(native[h].get("length_m")) for h in (covered, other)]
            if short is not None and long is not None and short < long:
                holds.add(covered)
                continue
        holds.update((a, b))
    return holds


def side_name(side):
    if side in (0, "start"):
        return "start"
    if side in (-1, 1, "end"):
        return "end"
    raise ValueError("invalid native endpoint")


def gap_candidates(pairs, native, devices):
    components = {}
    for g in pairs:
        endpoints = tuple(sorted((h, side_name(s)) for h, s in
                                 [(g["a"], g["a_side"]), (g["b"], g["b_side"])]))
        if endpoints[0][0] == endpoints[1][0] or any(h not in native for h, _ in endpoints):
            raise ValueError("invalid gap parents")
        crossing = sorted(set(g["crossed"]))
        geometry = g.get("unique") is True and len(crossing) == 1 and crossing[0] not in {h for h,_ in endpoints}
        for h, side in endpoints:
            route = native[h]
            other = "end" if side == "start" else "start"
            ends = route[other+"_devices"]
            geometry = bool(geometry and not route[side+"_devices"] and len(ends)==1
                            and devices[ends[0]]["kind"] in LAMP_KINDS)
        length = number(g.get("length_m"))
        item = {"endpoints": [list(p) for p in endpoints], "parents": [p[0] for p in endpoints],
                "crossed": crossing, "length_m": length, "geometric_candidate": bool(geometry and length and length>0),
                "approval_status": "unapproved", "evidence": g.get("classification")}
        prior = components.get(endpoints)
        if prior:
            if (prior["length_m"],prior["crossed"],prior["geometric_candidate"]) != (length,crossing,item["geometric_candidate"]):
                prior["geometric_candidate"] = False
                prior["evidence"] = "conflicting observations for one endpoint pair"
        else:
            components[endpoints] = item
    occurrences = {}
    for endpoints, item in components.items():
        for endpoint in endpoints:
            occurrences.setdefault(endpoint, []).append(item)
    for items in occurrences.values():
        if len(items)>1:
            for item in items:
                item["geometric_candidate"] = False
                item["evidence"] = "competing continuation at this endpoint"
    return [components[k] for k in sorted(components)]


def load_evidence(base, pin, binary=False):
    path = base / pin["path"]
    if binary:
        with path.open("rb") as stream:
            signature = hashlib.file_digest(stream, "sha256").hexdigest()
        data = None
    else:
        data = path.read_bytes()
        signature = hashlib.sha256(data).hexdigest()
    if signature != pin["sha256"]:
        raise ValueError(f"changed source: {path.name}")
    from slab_sources import decode
    return None if binary else decode(data)


PLANAR_CONDITIONS = {"laying":"CC", "path_basis":"native_planar",
                     "same_ceiling_plane":True, "no_extra_rise_or_detour":True}


INSTANCE_FIELDS = ("building","floor","dwelling","locator")
NATIVE_FIELDS = ("project_id","drawing_id","snapshot","space","parent_path","handle")


def confirmation_from_source(claim, expected, document):
    ref = claim.get("evidence_ref")
    evidence = {"status":"unconfirmed"}
    def reject(reason):
        return dict(evidence,reason=reason)

    if (not isinstance(ref,dict) or ref.get("row_handle")!=expected["handle"]
            or not all(isinstance(ref.get(k),str) for k in ("path","sha256"))):
        return reject("missing_source_row_reference")
    evidence.update(source={"path":ref["path"], "sha256":ref["sha256"]},row_handle=ref["row_handle"])
    if not isinstance(document,dict) or not isinstance(document.get("rows"),list):
        return reject("missing_or_unverified_confirmation_source")
    rows = [(i,row) for i,row in enumerate(document["rows"])
            if isinstance(row,dict) and row.get("handle")==expected["handle"]]
    scoped = [(i,row) for i,row in rows if all(row.get(k)==v for k,v in expected.items())]
    if len(scoped)>1:
        return reject("competing_rows_in_instance_scope")
    selected = [(i,row) for i,row in rows if "record_id" not in ref or row.get("record_id")==ref["record_id"]]
    if not selected:
        return reject("missing_source_row")
    if not scoped or scoped[0] not in selected:
        if len(selected)==1:
            evidence["row_pointer"] = f"/rows/{selected[0][0]}"
        if any(row.get("floor") is None or row.get("dwelling") is None for _,row in selected):
            return reject("source_lacks_explicit_floor_or_dwelling")
        return reject("record_outside_native_or_instance_scope")
    index, record = scoped[0]
    evidence["row_pointer"] = f"/rows/{index}"
    if any(claim[k]!=record.get(k) for k in (*expected,"conditions","rule_id","decision") if k in claim):
        return reject("claim_disagrees_with_source")
    conditions = record.get("conditions")
    if (record.get("decision")!="internal_budget_confirmed" or record.get("rule_id")!="RES-E-003"
            or not isinstance(conditions,dict) or conditions!=PLANAR_CONDITIONS
            or any(type(conditions[k]) is not type(v) for k,v in PLANAR_CONDITIONS.items())):
        return reject("planar_rule_or_conditions_unconfirmed")
    return dict(evidence,status="instance_confirmed",rule_id=record["rule_id"],conditions=conditions,
                instance_scope={k:record[k] for k in INSTANCE_FIELDS})


def planar_confirmation(route, drawing, instance, claims, sources):
    """Compare source rows to the discovered route and the selected dwelling instance."""
    candidates = [c for c in claims if isinstance(c,dict) and c.get("handle")==route["handle"]]
    if not candidates:
        return {"status":"unconfirmed", "reason":"no_instance_record"}
    native = route.get("identity", {})
    if (not instance or not all(instance.get(k) for k in INSTANCE_FIELDS)
            or native.get("handle")!=route["handle"] or not isinstance(native.get("parent_path"),list)
            or native["parent_path"]!=drawing.get("parent_path")
            or any(not native.get(k) or native[k]!=drawing.get(k)
                   for k in ("project_id","drawing_id","snapshot","space"))):
        return {"status":"unconfirmed","reason":"incomplete_native_or_instance_identity"}
    expected = {k:native[k] for k in NATIVE_FIELDS}
    expected.update({k:instance[k] for k in INSTANCE_FIELDS})
    results = []
    for claim in candidates:
        key = confirmation_pin(claim)
        result = confirmation_from_source(claim,expected,sources.get(key))
        if result not in results:
            results.append(result)
    relevant = [r for r in results if r.get("reason")!="record_outside_native_or_instance_scope"]
    if len(relevant)>1:
        return {"status":"unconfirmed","reason":"competing_confirmation_references","observations":relevant}
    return (relevant or results)[0]


def confirmation_pin(claim):
    ref = claim.get("evidence_ref") if isinstance(claim,dict) else None
    if isinstance(ref,dict) and all(isinstance(ref.get(k),str) and ref[k] for k in ("path","sha256")):
        return ref["path"],ref["sha256"]
    return None


def read_planar_sources(base, pins, claims):
    """Only read pointed-to confirmation documents pinned in the reviewed project profile."""
    sources = {}
    if base is None:
        return sources
    for claim in claims:
        key = confirmation_pin(claim)
        if not key or key in sources or not any((p["path"],p["sha256"])==key for p in pins):
            continue
        try:
            sources[key] = load_evidence(base,claim["evidence_ref"])
        except (OSError,ValueError):
            sources[key] = None
    return sources


def bounded_dry_proxy(area):
    return (area.get("both_hulls") == "inside" and area.get("wet_switch_proven") is False
            and area.get("wet_switch_boundary") is False and area.get("wet_mount_or_boundary", False) is False)


def vertical_steps(category, slab, mounted, area, params):
    common = {"vertical_m": None, "pipe_elevation_m": None, "port_elevations_m": None}
    if category in {"lamp_pair", "paired_horizontal"} and enabled(params, "same_slab_cc"):
        return dict(common, vertical_m=D(0), basis="same ceiling without an additional rise; conditional")
    floor = params.get("floor") or {}
    finish = number(floor.get("finish_m"))
    if (slab is None or finish is None or not bounded_dry_proxy(area)
            or not enabled(params,"slab_center") or not enabled(params,"ordinary_finish_proxy")):
        return common
    if category == "switch_drop":
        top = number(floor.get("upper_m"))
        if top is None or not enabled(params,"switch_bottom_as_port"):
            return common
        pipe = top - slab/2000
        sign = 1
    elif category == "socket_pair":
        bottom = number(floor.get("lower_m"))
        if (bottom is None or not enabled(params,"socket_bottom_as_port")
                or not enabled(params,"socket_floor_concealed") or area.get("socket_room_finish_verified") is not True):
            return common
        pipe = bottom - slab/2000
        sign = -1
    else:
        return common
    heights = [number(m.get("bottom_m")) for m in mounted]
    if not heights or any(h is None or h < 0 for h in heights):
        return common
    ports = [finish + h for h in heights]
    offsets = [sign * (pipe-port) for port in ports]
    if min(offsets)<0:
        return common
    return {"vertical_m": sum(offsets), "pipe_elevation_m": pipe, "port_elevations_m": ports,
            "basis":"nominal ordinary finish; slab centre; device bottom proxy; single vertical per device"}


def panel_wire_reserve(width, height, count, allowed):
    """Exact unissued half-perimeter trial, in metres per wire and single-wire metres."""
    reserve = width + height if allowed and width is not None and height is not None else None
    return reserve, reserve * count if count and reserve is not None else None


def box_terms(objects, purpose, params, preferred_count):
    panel = next(obj for obj in objects if obj and obj["kind"] == "panel")
    mount = actual_mount(panel, params.get("panel_mounts", {}))
    width = number(mount.get("width_m"))
    height = number(mount.get("height_m"))
    bottom = number(mount.get("bottom_m"))
    if any(value is not None and value <= 0 for value in [width, height]):
        raise ValueError("invalid panel dimensions")
    allowed = params.get("contract", {}).get("panel_half_perimeter") is True
    reserve, wire_length = panel_wire_reserve(width, height, preferred_count, allowed)
    entry = "top" if purpose == "lighting" else "bottom"
    return {"entry_candidate": entry if enabled(params, "panel_"+entry+"_entry") else None,
            "wire_reserve_formula": "N*(width_m+height_m)" if allowed else None,
            "reserve_per_wire_m": reserve, "width_m": width, "height_m": height, "bottom_m": bottom,
            "wire_reserve_m": wire_length,
            "mount_evidence": mount, "actual_port": None}


def panel_vertical(box, roles, socket_mounts, slab, area, params):
    missing = {"vertical_m": None, "pipe_elevation_m": None, "port_elevations_m": None}
    floor = params.get("floor") or {}
    finish = number(floor.get("finish_m"))
    if (slab is None or finish is None or box["bottom_m"] is None or not bounded_dry_proxy(area)
            or area.get("panel_ordinary_finish_verified") is not True
            or not enabled(params, "slab_center") or not enabled(params, "ordinary_finish_proxy")):
        return missing
    box_bottom = finish + box["bottom_m"]
    if box["entry_candidate"] == "top" and any(role in LAMP_KINDS for role in roles):
        top = number(floor.get("upper_m"))
        if top is None or box["height_m"] is None or not enabled(params, "same_slab_cc"):
            return missing
        pipe = top - slab/2000
        ports = [box_bottom + box["height_m"]]
        offsets = [pipe - ports[0]]
    elif box["entry_candidate"] == "bottom" and "socket" in roles:
        bottom = number(floor.get("lower_m"))
        socket_height = number(socket_mounts[0].get("bottom_m")) if socket_mounts else None
        if (bottom is None or socket_height is None or not enabled(params, "socket_floor_concealed")
                or not enabled(params, "socket_bottom_as_port") or area.get("socket_room_finish_verified") is not True):
            return missing
        pipe = bottom - slab/2000
        ports = [box_bottom, finish + socket_height]
        offsets = [port-pipe for port in ports]
    else:
        return missing
    if min(offsets) < 0:
        return missing
    return {"vertical_m": sum(offsets), "pipe_elevation_m": pipe, "port_elevations_m": ports,
            "basis": "panel face as research entry proxy; cabinet reserve is a separate conductor component"}


def applied_rules(roles, category, marks, wet, has_gap):
    active={11}
    by_category={"lamp_pair":{3,9,23,24},"switch_drop":{1,2,4,9,23,24},
                 "socket_pair":{1,2,5,9,16},"panel_endpoint":{1,2,7,9,22},
                 "paired_horizontal":{9,25},"overlap_review":{26},"unclassified":{31},
                 "contact_conflict":{31}}
    active.update(by_category.get(category,set()))
    if marks or category not in {"unclassified","contact_conflict"}:
        active.add(8)
    if has_gap:
        active.add(25)
    for kind, rule in {"wet_lamp":13,"wall_lamp":12,"socket":16,"equipotential":30,"fan_controller":15}.items():
        if kind in roles:
            active.add(rule)
    if wet:
        active.add(1)
    return [f"RES-E-{i:03d}" for i in sorted(active)]


def calculate_budget(inventory, parameters, spatial, library, *, confirmation_base=None,
                     confirmation_pins=(), instance_scope=None):
    """Return JSON-safe auditable preview. Inputs are reviewed source data loaded by the CLI."""
    rules = {r["id"]:r for r in library["rules"]}
    if (library.get("version")!="1.0" or len(library["rules"])!=len(RULE_IDS) or set(rules)!=RULE_IDS
            or any(r.get("正式签发授权") is not False for r in rules.values())):
        raise ValueError("unexpected rule library contract")
    if not parameters.get("provenance"):
        raise ValueError("missing budget parameter sources")
    with localcontext() as ctx:
        ctx.prec=80
        sources = read_planar_sources(confirmation_base,confirmation_pins,parameters.get("confirmed_planar",[]))
        return decimal_strings(_calculate(inventory, parameters, spatial, rules, instance_scope, sources))


def _calculate(inv, params, spatial, library, instance_scope, confirmation_sources):
    identity = inv["identity"]
    routes, devices = indexed(inv["routes"]), indexed(inv["devices"])
    holds = overlap_holds(inv.get("overlaps",[]), routes)
    gaps = gap_candidates(inv.get("gaps",[]),routes,devices)
    for g in gaps:
        links=[t for t in params.get("gap_trials",[]) if t.get("evidence_ref")
               and all(t.get(k)==identity[k] for k in ("project_id","drawing_id","snapshot","parent_path"))
               and sorted(t["endpoints"])==sorted(g["endpoints"]) and [t["crossed"]]==g["crossed"]]
        g["budget_trial_source"]=links[0]["evidence_ref"] if len(links)==1 else None
    paired = {h for g in gaps if g["geometric_candidate"] and g["budget_trial_source"] for h in g["parents"]}
    any_gap = {h for g in gaps for h in g["parents"]}
    system=params.get("system") or {}
    default_n=count(system.get("default_count"))
    slabs=sorted({number(t) for t in params.get("slab_mm",[]) if t is not None})
    if any(t<=0 for t in slabs):
        raise ValueError("slab thickness must be positive")
    slabs=slabs or [None]
    results={}
    for h,r in sorted(routes.items()):
        ends=[r["start_devices"],r["end_devices"]]
        if any(d not in devices for end in ends for d in end):
            raise ValueError("unknown endpoint device")
        objects=[devices[end[0]] if len(end)==1 else None for end in ends]
        roles=[obj["kind"] if obj else None for obj in objects]
        raw_n, qualified=raw_material(r["normalized"],system)
        purpose=system.get("purpose")
        qualified=qualified and r["layer_kind"]=={"lighting":"lighting","socket":"power"}.get(purpose)
        category=classify(roles,qualified,purpose,any(len(end)>1 for end in ends))
        if h in paired and category=="horizontal_only":
            category="paired_horizontal"
        if h in holds:
            category="overlap_review"
        switch=next((obj for obj in objects if obj and obj["kind"]=="light_switch"),None)
        mount=actual_mount(switch,params.get("switch_mounts",{}))
        mount_rows=[mount] if switch else [actual_mount(obj,params.get("socket_mounts",{})) for obj in objects if obj and obj["kind"]=="socket"]
        counts=count_evidence(r,params,default_n,raw_n,mount,category)
        area=spatial.get("routes",{}).get(h) or {}
        length=number(r["length_m"])
        if length is not None and length<0:
            raise ValueError("negative native length")
        allowed=r.get("scope_status") in IN_SCOPE and length is not None
        confirmation=planar_confirmation(r,identity,instance_scope,params.get("confirmed_planar",[]),confirmation_sources)
        planar_conditions = category=="lamp_pair" and allowed and enabled(params,"same_slab_cc")
        if confirmation["status"]=="instance_confirmed" and not planar_conditions:
            confirmation=dict(confirmation,status="unconfirmed",reason="design_or_rule_conditions_unmet")
        path_confirmed=confirmation["status"]=="instance_confirmed"
        wire_confirmed=(path_confirmed and counts["basis"]=="native_bound_annotation"
                        and counts["alternative"] is None
                        and params.get("contract",{}).get("lamp_tail_included") is True)
        wet=bool(area.get("wet_switch_proven") or area.get("wet_switch_boundary"))
        row={"handle":h, "category":category, "roles":roles, "ends":ends, "scope_status":r.get("scope_status"),
             "status":"internal_confirmed" if wire_confirmed else "conditional", "horizontal_m":length,
             "planar_confirmation":confirmation,
             "normalized":r["normalized"],"material_candidate":system if qualified else None,"count":counts,
             "horizontal_wire_m":length*counts["preferred"] if allowed and counts["preferred"] else None,
             "spatial":area,"mount_sources":mount_rows,"scenarios":[],"box":None,
             "rules":applied_rules(roles,category,r["marks"],wet,h in any_gap),
             "formal_wire":None,"formal_conduit":None,"procurement":None}
        if category=="panel_endpoint":
            row["box"]=box_terms(objects,purpose,params,counts["preferred"])
        for slab in slabs:
            steps=vertical_steps(category,slab,mount_rows,area,params)
            reserve=D(0)
            if row["box"] is not None:
                steps=panel_vertical(row["box"],roles,mount_rows,slab,area,params)
                reserve=row["box"]["reserve_per_wire_m"]
            if path_confirmed:
                steps=dict(steps,vertical_m=D(0),basis="existing object-bound internal planar confirmation")
            vertical=steps["vertical_m"]
            path=length+vertical if allowed and vertical is not None else None
            priced_interface=not any(k in LAMP_KINDS for k in roles) or params.get("contract",{}).get("lamp_tail_included") is True
            wire=(path+reserve)*counts["preferred"] if path is not None and reserve is not None and counts["preferred"] and priced_interface else None
            row["scenarios"].append(dict(steps,slab_mm=slab,path_m=path,reserve_per_wire_m=reserve,wire_m=wire))
        if all(s["wire_m"] is None for s in row["scenarios"]):
            row["status"]="horizontal_component_only" if row["horizontal_wire_m"] is not None else "unresolved"
        results[h]=row
    scenarios=summarize(results,gaps,slabs,params)
    used=sorted({key for row in results.values() for key in row["rules"]})
    return {"rule_library_version":"1.0","rule_states":{k:library[k] for k in used},"parameters":params,
            "routes":list(results.values()),"gap_components":gaps,"scenarios":scenarios,
            "material_summary":[{"wire_candidate":system or None,"quantity_basis":"individual_conductor_m",
                                 "scenario_subtotals":[s["modeled_subtotal_m"] for s in scenarios],
                                 "conduit_specification_status":"separate_unresolved","procurement":None}],
            "exceptions":[{"handle":h,"category":r["category"],"count_status":r["count"]["basis"],"status":r["status"]} for h,r in results.items() if r["status"]!="internal_confirmed"],
            "complete_household_quantity":None,"formal_quantity":None,"procurement":None}


def summarize(rows,gaps,slabs,params):
    usable=[]
    for gap in gaps:
        parents=[rows[h] for h in gap["parents"]]
        same_n=len({r["count"]["preferred"] for r in parents})==1 and parents[0]["count"]["preferred"] is not None
        if gap["geometric_candidate"] and same_n and enabled(params,"gap_trial") and all(
                r["category"]=="paired_horizontal" and r["scenarios"][0]["wire_m"] is not None for r in parents):
            usable.append(gap)
    alt=any(r["count"]["alternative"] and any(s["wire_m"] is not None for s in r["scenarios"]) for r in rows.values())
    scenarios=[]
    for idx,t in enumerate(slabs):
        for policy in (["design","native_alternative"] if alt else ["design"]):
            sums={"complete":D(0),"parents":D(0),"physical":D(0)}
            confirmed_components=[]
            pieces=[]
            for h,row in rows.items():
                q=row["scenarios"][idx]
                if q["wire_m"] is None:
                    continue
                n=row["count"]["preferred"]
                if policy=="native_alternative" and row["count"]["alternative"]:
                    n=row["count"]["alternative"]
                wire=(q["path_m"]+q["reserve_per_wire_m"])*n
                is_pair=row["category"]=="paired_horizontal"
                sums["parents" if is_pair else "complete"]+=wire
                sums["physical"]+=q["path_m"]
                if row["status"]=="internal_confirmed" and n==row["count"]["preferred"]:
                    confirmed_components.append(wire)
                pieces.append({"handle":h,"path_m":q["path_m"],"count":n,"wire_m":wire,
                               "wire_only_reserve_m":q["reserve_per_wire_m"]*n,"paired":is_pair})
            for include in ([False,True] if usable else [False]):
                additions=[]
                if include:
                    for gap in usable:
                        counts={p["count"] for p in pieces if p["handle"] in gap["parents"]}
                        contributors={p["handle"] for p in pieces if p["handle"] in gap["parents"]}
                        if len(counts)==1 and contributors==set(gap["parents"]):
                            n=next(iter(counts))
                            additions.append({"endpoints":gap["endpoints"],"count":n,"length_m":gap["length_m"],
                                              "wire_m":n*gap["length_m"]})
                scenarios.append({"slab_mm":t,"count_policy":policy,"gap_included":bool(additions),
                                  "known_complete_wire_m":sums["complete"] if any(not p["paired"] for p in pieces) else None,
                                  "paired_native_wire_m":sums["parents"] if any(p["paired"] for p in pieces) else None,
                                  "confirmed_wire_m":sum(confirmed_components) if confirmed_components else None,
                                  "modeled_physical_path_m":sums["physical"]+sum(g["length_m"] for g in additions) if pieces else None,
                                  "modeled_subtotal_m":sums["complete"]+sums["parents"]+sum(g["wire_m"] for g in additions) if pieces else None,
                                  "wire_components":pieces,"gap_components":additions})
    return scenarios

