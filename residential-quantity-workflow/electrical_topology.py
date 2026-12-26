"""Read-only electrical relations for one complete residential route."""
import hashlib
import math
import re
import sys
from decimal import Decimal, localcontext
from pathlib import Path

from budget import load_evidence
from contacts import symbol_geometry
# Reuse the installation-owned evidence reader and canonical digest.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "quantity-eligibility"))
from multi_source import authority_bytes, digest as key_of


def reviewed_records(scope):
    """The installed registry pins complete, independently reviewed object schedules."""
    directory = Path(__file__).resolve().with_name("reviewed-electrical-records")
    try:
        raw = authority_bytes(directory / (key_of(scope) + ".json"))
    except FileNotFoundError:
        return {}
    from slab_sources import decode
    registry = decode(raw)
    if registry["version"] != 1 or registry["scope"] != scope:
        raise ValueError("electrical register scope mismatch")
    kinds = {"terminal_schedule", "termination", "continuity_record", "control_record",
             "panel_index", "circuit_register", "material_schedule"}
    records = {}
    seen = set()
    for pin in registry["documents"]:
        path = directory / pin["path"]
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != pin["sha256"]:
            raise ValueError(f"changed source: {path.name}")
        doc = decode(data)
        kind, name = doc["type"], doc["document_id"]
        if (doc["scope"] != scope or kind not in kinds or not isinstance(name, str)
                or not name.strip() or name in seen or not isinstance(doc["rows"], list)):
            raise ValueError("invalid or ambiguous reviewed electrical document")
        seen.add(name)
        for i, row in enumerate(doc["rows"]):
            ref = dict(document=name, type=kind, sha256=pin["sha256"], path=pin["path"],
                       pointer=f"/rows/{i}")
            records.setdefault(kind, []).append((row, ref))
    return records


def label(value):
    return isinstance(value,str) and bool(value.strip())


def resolve(observations, missing):
    alternatives = {}
    for value, ref in observations:
        option = alternatives.setdefault(key_of(value), {"value":value, "sources":[]})
        option["sources"].append(ref)
    if len(alternatives) == 1:
        return dict(status="verified", **next(iter(alternatives.values())))
    return dict(status="conflict" if alternatives else "unresolved", value=None,
                reason="competing object records" if alternatives else missing,
                alternatives=list(alternatives.values()))


def electrical_relations(route, ends, panel, system_row, fields, comparison, records, panel_conflict=False):
    """Each relation consumes its own object records. No transitive graph closure."""
    devices = [device for end in ends for device in end]
    schedules = records.get("terminal_schedule", [])

    def terminal(device, name):
        entries = [(r["function"],ref) for r,ref in schedules if r["device"]==device and r["terminal"]==name]
        if entries and (not label(name) or any(not label(role) for role,_ in entries)):
            raise ValueError("incomplete reviewed terminal schedule")
        return resolve(entries,"no terminal schedule for this instance")

    ports = {}
    for side, candidates in zip(("start","end"), ends):
        installed = resolve([(dict(device=r["device"],terminal=r["terminal"]),ref)
                             for r,ref in records.get("termination",[]) if r["route"]==route and r["end"]==side],
                            "no termination record for the route endpoint")
        ports[side] = installed
        if installed["status"] != "verified":
            continue
        target = installed["value"]
        definition = terminal(target["device"],target["terminal"])
        if target["device"] in candidates and definition["status"] == "verified":
            ports[side] = dict(status="verified", value=dict(target,function=definition["value"]),
                               sources=installed["sources"]+definition["sources"])
        else:
            ports[side] = dict(status="conflict" if definition["status"]=="conflict" else "unresolved",
                               value=None, reason="termination requires this device and a unique terminal entry",
                               termination=installed, definition=definition)

    contacts = {}
    for row, ref in records.get("continuity_record", []):
        device, pair, position = row["device"], row["terminals"], row["position"]
        if device not in devices:
            continue
        if (not isinstance(pair, list) or len(pair) != 2 or not all(map(label,pair))
                or pair[0] == pair[1] or not label(position)
                or row["result"] not in {"conducting","isolated"}):
            raise ValueError("invalid terminal pair, position or continuity reading")
        definitions = [terminal(device, t) for t in pair]
        if all(t["status"] == "verified" for t in definitions):
            value = dict(device=device, terminals=sorted(pair), position=position)
            refs = [ref] + [src for t in definitions for src in t["sources"]]
            contacts.setdefault(key_of(value), []).append((dict(value,result=row["result"]),refs))

    controls = []
    trials = {}
    for row, ref in records.get("control_record", []):
        if row["route"] != route:
            continue
        a, b = row["controller"], row["load"]
        if (a == b or not label(row["operation"])
                or {row.get("before"),row["response"]} != {"energized","deenergized"}):
            raise ValueError("control record lacks a switching operation and load response")
        trial = dict(controller=a, load=b, operation=row["operation"])
        reading = dict(trial,before=row["before"],after=row["response"])
        trials.setdefault(key_of(trial), []).append((reading,ref))
        controls.append((dict(controller=a,load=b),dict(source=ref,reading=reading)))

    control = resolve(controls,"no object-specific switching record")
    if control["status"]=="verified":
        a, b = control["value"]["controller"], control["value"]["load"]
        if not ((a in ends[0] and b in ends[1]) or (b in ends[0] and a in ends[1])):
            control = dict(status="unresolved",value=None,evidence=control,
                           reason="recorded pair does not match the two surveyed endpoints")
    contradictions = [out for group in trials.values() if (out := resolve(group,""))["status"]=="conflict"]
    if contradictions:
        control = dict(status="conflict", value=None, reason="inconsistent switching observations",
                       alternatives=contradictions)

    indices = []
    for row, ref in records.get("panel_index",[]):
        if panel is not None and row["panel"] == panel:
            if not label(row["index"]):
                raise ValueError("incomplete reviewed panel index")
            indices.append((row["configuration"],dict(source=ref,index=row["index"])))
    index = resolve(indices, "no unique cross-sheet index of this panel instance")
    members = []
    for row,ref in records.get("circuit_register",[]):
        if row["route"] == route:
            if not label(row["outgoing_terminal"]):
                raise ValueError("incomplete reviewed outgoing circuit register")
            members.append((dict(panel=row["panel"],system_row=row["system_row"],
                                 outgoing_terminal=row["outgoing_terminal"]),ref))
    entry = resolve(members, "no outgoing-circuit register for this native route")
    configuration = {k:v for k,v in system_row.items() if k != "handle"}
    bound = (not panel_conflict and panel is not None and index["status"] == "verified" and index["value"] == configuration)
    if entry["status"] == "verified" and not (bound and entry["value"]["panel"] == panel
                                                and entry["value"]["system_row"] == system_row):
        entry = dict(status="unresolved", value=None, evidence=entry,
                     reason="register and unique panel index do not resolve to the selected source row")

    applicable = {}
    if entry["status"] == "verified":
        applicable = material_findings(route,panel,system_row,fields,comparison,records.get("material_schedule",[]))
    return dict(physical_terminals=ports, internal_contacts=[resolve(rows,"") for rows in contacts.values()],
                internal_status="see_state_specific_pairs" if contacts else "unresolved_no_scoped_terminal_pair",
                control=control,
                configuration_index=index, selected_configuration_verified=bound,
                membership=entry, applicable_fields=applicable,
                material_records=[dict(record=r,source=ref) for r,ref in records.get("material_schedule",[])
                                  if r["route"] == route])


def material_findings(route, panel, system_row, fields, comparison, schedule):
    claims = {}
    whole = set()
    for row,source in schedule:
        if row["route"] != route or row["panel"] != panel or row["system_row"] != system_row:
            continue
        interval = row["interval"]
        if (not isinstance(interval,list) or len(interval)!=2 or
                not all(type(t) in (int,float) for t in interval) or not 0 <= interval[0] < interval[1] <= 1):
            raise ValueError("invalid material interval on this route")
        name = row["field"]
        claims.setdefault(name,[]).append((row["value"],dict(source=source, interval=interval)))
        if interval == [0,1]:
            whole.add(name)

    results = {}
    for name, evidence in claims.items():
        if name not in comparison or name not in fields or comparison[name]=="competing":
            continue
        design = fields[name]
        expected = [x["value"] for x in design] if isinstance(design,list) else design["value"]
        finding = resolve(evidence,"missing material schedule entry")
        if (expected is None or finding["status"] != "verified"
                or key_of(finding["value"]) != key_of(expected)):
            results[name] = dict(status="conflict", value=None, evidence=finding, system_field=design)
        elif name not in whole:
            results[name] = dict(status="unresolved", value=None, reason="only local intervals documented",
                                 evidence=finding, system_field=design)
        else:
            results[name] = dict(finding,system_field=design)

    for name,parent in (("conductor_count","model"),("section_mm2","model"),("conduit_size","conduit_code")):
        if name not in results or results[name]["status"] != "verified":
            continue
        parent_result = results.get(parent)
        if (comparison.get(parent) == "competing" or
                (parent_result and parent_result["status"] != "verified") or
                (not parent_result and comparison.get(parent) != "consistent")):
            results[name] = dict(status="unresolved",value=None,reason="unresolved or competing product",
                                 prerequisite=parent, evidence=results[name])
    return results


def conditional_wire(vertical_routes, identity, material):
    count = material.get("preferred_count") if material.get("count_status") == "direct" else None
    trials = []
    for vertical in vertical_routes:
        if vertical["route"] != identity:
            continue
        for scenario in vertical["scenarios"]:
            length = scenario["conditional_path_m"]
            wire = None
            if length is not None and type(count) is int and count > 0:
                with localcontext() as ctx:
                    ctx.prec = max(ctx.prec, len(length) + len(str(count)) + 1)
                    wire = format(Decimal(length) * count, "f")
            trials.append(dict(scenario=scenario["id"], purpose=scenario["purpose"],
                               horizontal_m=scenario.get("horizontal_m"), drop_m=scenario.get("distance_m"),
                               conditional_path_m=length, direct_count=count, conditional_wire_m=wire,
                               assumption="all locally marked conductors follow this same conditional path",
                               unresolved=scenario.get("unresolved", [])))
    return trials


def symbol_members(definition):
    """Compare visible local geometry, retaining source order and block base."""
    return [(m["h"], {k:v for k,v in m.items() if k not in {"h","owner","type"}})
            for m in definition["members"] if m["t"] != "ATTDEF" and not m.get("hidden")]


def conduit_clauses(notes, local_count):
    # Only self-contained clauses with an explicit branch scope and count range.
    pattern = re.compile(r"(?P<scope>[\u4e00-\u9fff]+分支回路)\s*(?P<lo>\d+)[～~–-](?P<hi>\d+)"
                         r"根(?:线)?穿(?P<code>[A-Za-z]+)(?P<size>[0-9]+)管")
    rows = []
    for note in notes:
        for hit in pattern.finditer(note["raw"]):
            low, high = int(hit["lo"]), int(hit["hi"])
            rows.append(dict(source_handle=note["handle"], span=list(hit.span()), raw=hit[0],
                             branch_scope=hit["scope"], count_range=[low,high], conduit_code=hit["code"],
                             conduit_size=hit["size"], count_in_range=(
                                 low <= local_count <= high if type(local_count) is int else None),
                             status="project_clause_candidate", unresolved="branch scope and route exceptions"))
    return rows


def design_context(base, spec, identity, definitions, observed, local_count):
    if not spec:
        return {"symbol_matches":[], "project_notes":[], "conduit_clauses":[], "configuration_rows":{}}
    sheet = load_evidence(base, spec["sheet"])
    legend = load_evidence(base, spec["symbols"])
    if (sheet["project"] != identity["project_id"] or
            any(v != identity["snapshot"] for v in
                (sheet["source_before"],sheet["source_after"],sheet["drawing_source"]["sha256"],legend["sha"]))):
        raise ValueError("foreign electrical legend or notes snapshot")
    placements = {r["h"]:r for r in legend["placements"]}
    symbols = []
    for number,row in sheet["legend_rows"].items():
        for ref in row.get("symbol_inserts",[]):
            insert = placements.get(ref["h"])
            if not insert or insert["name"] != ref["definition_name"] or insert.get("hidden") is not False:
                continue
            definition = legend["defs"].get(insert["name"])
            if not definition or definition["h"] != insert["btr"]:
                continue
            target = symbol_members(definition)
            for native in definitions.values():
                if native["h"] not in observed or native["base"] != definition["base"]:
                    continue
                members = symbol_members(native)
                if members and [v for _,v in members] == [v for _,v in target]:
                    symbols.append(dict(definition=native["h"], legend_definition=definition["h"],
                                        row=number, insert=ref["h"], cells=row["cells"],
                                        members=[[a[0],b[0]] for a,b in zip(members,target)]))
    notes = [dict(handle=h, **sheet["eligibility_and_design_notes"][h]) for h in spec.get("note_handles",[])]
    return dict(symbol_matches=symbols, project_notes=notes, configuration_rows=sheet["system_rows"],
                conduit_clauses=conduit_clauses(notes,local_count),
                source=spec["sheet"], symbol_source=spec["symbols"], status="design_context_only")


def query(manifest_base, manifest, scope, survey, inventory, budget, handle):
    routes = [r for r in inventory["routes"] if r["handle"] == handle]
    if len(routes) != 1:
        raise ValueError("route outside the selected inventory or ambiguous")
    route = routes[0]
    ident = dict(route["identity"], owner=route["owner"])
    devices = {d["handle"]:d for d in inventory["devices"]}
    raw_devices = {d["h"]:d for d in survey["device_instances"]}
    definitions = survey["geometry_definitions"]
    ends, identities = {}, []
    observed = set()
    for i,side in enumerate(("start","end")):
        point = route["vertices"][0 if i == 0 else -1]
        observations = route["contact_evidence"][i]
        hits = []
        for h,witnesses in observations["devices"].items():
            device = devices[h]
            native = dict(device["identity"],owner=device["evidence"]["owner"])
            limitations = []
            primitives = symbol_geometry(raw_devices[h],definitions,limitations)
            distances = [dict(member=p["member_path"], distance_mm=math.dist(point,p["wcs"][0]))
                         for kind,p in primitives if kind == "POINT"]
            for group in witnesses.values():
                for item in group:
                    if isinstance(item,dict) and "definition" in item:
                        observed.add(item["definition"])
            hits.append(dict(identity=native, kind=device["kind"], device_evidence=device["evidence"],
                             witnesses=witnesses, nearest_native_point=min(distances,
                                 key=lambda d:d["distance_mm"],default=None), limitations=limitations))
        ends[side] = dict(wcs=point, devices=hits, status=observations["status"])
        identities.append([hit["identity"] for hit in hits])

    panel_view = budget.get("panel_system_row",{})
    panel = panel_view.get("panel",{}).get("identity")
    row = panel_view.get("row",{})
    material = next((r for r in panel_view.get("routes",[]) if r["identity"] == ident),{})
    comparison = dict(material.get("field_comparison",{}))
    if material.get("count_status") in {"direct","native_only","conflicting","invalid_binding"}:
        comparison.pop("conductor_count",None)
    relations = electrical_relations(ident,identities,panel,row.get("identity",{}),row.get("fields",{}),
                                     comparison,reviewed_records(scope),
                                     panel_conflict=panel_view.get("configuration_status") == "conflicting")
    context = design_context(manifest_base,manifest.get("electrical_design_context"),ident,definitions,observed,
                             material.get("preferred_count") if material.get("count_status")=="direct" else None)
    pairs = []
    for a in ends["start"]["devices"]:
        for b in ends["end"]["devices"]:
            if {a["kind"],b["kind"]} == {"ordinary_lamp","light_switch"}:
                switch, lamp = (a,b) if a["kind"] == "light_switch" else (b,a)
                pairs.append(dict(status="candidate", controller=switch["identity"], load=lamp["identity"],
                                  basis="paired graphic observations and native device types"))
    targets = {d["handle"] for group in identities for d in group}
    if panel:
        targets.add(panel["handle"])
    related = []
    for line in inventory["routes"]:
        if line["handle"] == handle:
            continue
        for i,side in enumerate(("start","end")):
            for h in sorted(targets.intersection(line["contact_evidence"][i]["devices"])):
                related.append(dict(route=dict(line["identity"],owner=line["owner"]), end=side,
                                    device=dict(devices[h]["identity"],owner=devices[h]["evidence"]["owner"]),
                                    wcs=line["vertices"][0 if i == 0 else -1],
                                    open_ends=[v for v in inventory["open_ends"] if v["handle"]==line["handle"]],
                                    witnesses=line["contact_evidence"][i]["devices"][h]))
    originals = survey["all_wire_edges"]
    original = [r for r in originals if r["h"] == handle and r["owner"] == ident["owner"]]
    if len(original) != 1:
        raise ValueError("complete native route identity mismatch")
    return dict(version=1, kind="unissued_route_electrical_relations", scope=scope, route=ident,
                native_geometry=original[0], horizontal_m=route["length_m"], endpoints=ends,
                survey_routes=[dict(inventory["identity"],owner=r["owner"],handle=r["h"]) for r in originals],
                same_device_observations=related, peer_endpoints=route["same_endpoint_neighbors"],
                boundary_of_trace="graphic observations only; no inferred continuation across symbols or gaps",
                design_control_candidates=pairs, relations=relations, design_context=context,
                panel=panel_view.get("panel"), configuration_candidate=panel_view.get("selection_evidence",[]),
                system_row=row, local_material=material, native_fields=route["raw_attributes"],
                bound_marks=route["marks"], endpoints_without_contact=[
                    item for item in inventory["open_ends"] if item["handle"] == handle],
                geometric_intersections={
                    kind:[item for item in inventory[kind] if handle in (item.get("a"),item.get("b"))]
                    for kind in ("overlaps","crossings","gaps")},
                system_field_status={name:relations["applicable_fields"].get(name, {
                    "status":"unresolved", "design_comparison":status,
                    "reason":"local or system scope differs, or no matching object material schedule"})
                    for name,status in material.get("field_comparison",{}).items()},
                conditional_trials=conditional_wire(
                    budget.get("local_vertical",{}).get("routes",[]),ident,material),
                contract_context=panel_view.get("contract_context",[]), actual_path=None, box_allowance=None,
                formal_wire=None, formal_conduit=None, procurement=None, whole_dwelling_budget_coverage=None)
