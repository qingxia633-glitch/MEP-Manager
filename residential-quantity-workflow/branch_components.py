"""Optional switch comparison. Re-run a registered view, never ingest a claimed total."""
from decimal import Context, Decimal as D, localcontext
from fractions import Fraction as F
import re

import route_intervals
import slab_transition
from contacts import symbol_geometry
from dwelling_inventory import coordinate, require, wire_fields
from interval_geometry import cross, decimal, dot, sub
from laying_applicability import fields
from measurement import adjusted
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from slab_sources import load, vector


def levels(row, source, locator):
    """Many axis alternatives may share ONE set of local reference facts."""
    records = row["vertical_alternatives"]
    require(records and locator and all(r["entry_basis"]=="bottom_proxy" for r in records),
            "missing bottom or height reference")
    groups = set()
    for r in records:
        facts = {k:source["facts"][v] for k,v in r["inputs"].items()}
        mount = facts["mount"]
        require(mount["role"]=="mount_height" and mount["reference"]=="panel_bottom"
                and mount["scope"]==facts["side"]["value"]==facts["finish"]["scope"]
                and facts["turn"]["value"]["count"]==1 and
                facts["turn"]["value"]["direction"]=="ceiling_to_switch"
                and facts["turn"]["scope"]==source["device"]["handle"]
                and facts["top"]["datum"]==facts["finish"]["datum"]==r["datum"],
                "incompatible installation scenario")
        refs = mount["evidence"]
        require(refs[:2]==locator and locator[0]["path"][-1]=="text" and
                locator[1]["path"]==locator[0]["path"][:-1]+["h"] and
                locator[0]["sha256"]==locator[1]["sha256"],"wrong installation source")
        text = re.fullmatch(r"底边距地([0-9]+(?:\.[0-9]+)?)(mm|m)安装",locator[0]["expected"])
        top,finish,entry = (D(r[k])*1000 for k in ("slab_top_m","local_finish_m","entry_m"))
        require(text and text[2]==mount["unit"] and top>entry>finish and
                entry-finish==D(text[1])*(1000 if text[2]=="m" else 1),"height mismatch")
        groups.add((r["datum"],top,finish,entry-finish,mount["scope"]))
    require(len(groups)==1,"competing vertical references")
    return groups.pop()


def wall_point(device, survey, overlay, wall, spatial):
    transform = spatial["bound_transforms"]["architecture"]
    require(overlay["registration"]["architecture"] ==
            {k:transform[k] for k in ("matrix","source_path","target_path","holdout_max_mm")}
            and spatial["electric_snapshot"]==survey["snapshot"] and
            survey["root_insert"]["h"]==transform["source_path"][0],"foreign wall transform")
    layer,edge = overlay["architecture"][wall]
    require(layer.split("$0$")[-1]=="A-Wall","unsupported wall evidence")
    a,b = (tuple(map(F,vector(p,2))) for p in edge)
    point = sub(tuple(map(F,coordinate(device["p"])[:2])),
                tuple(map(F,coordinate(survey["root_insert"]["p"])[:2])))
    u,v = sub(b,a), sub(point,a)
    require(0 < dot(u,v) < dot(u,u),"outside wall")
    distance = abs(decimal(cross(u,v)))/decimal(dot(u,u)).sqrt()
    # Local overlay is serialized on a sub-millimetre grid. Do not move the
    # insert or use this comparison to establish an electrical contact.
    require(distance < D("0.00001"),"different wall reference")
    return dict(wall=wall,layer=layer,position=device["p"],residual_mm=str(distance))


def center(lamp, survey, path):
    issues = []
    geometry = symbol_geometry(lamp,survey["geometry_definitions"],issues)
    circles = [g for t,g in geometry if t=="CIRCLE" and g["visibility"]=="reported"]
    require(not issues and not lamp.get("parent_path") and
            len({tuple(c["wcs_center"]) for c in circles})==1 and
            sum(c["member_path"]==path for c in circles)==1,"unbound lamp center")
    return circles[0]["wcs_center"]


def replay(base, spec, result, cat, here):
    path = base/spec["view"]["path"]
    view = load(base,spec["view"])
    scope = result["scope"]
    manifest = cat["manifest"]
    # Multiple sibling workflows export an unrelated top-level module called run.
    entry = spec_from_file_location("residential_replay", Path(__file__).with_name("run.py"))
    module = module_from_spec(entry)
    entry.loader.exec_module(module)
    # Preserve the published entry point’s decimal context for byte comparison.
    with localcontext(Context(prec=28)):
        output = module.run(here/manifest["path"],scope["dwelling"],scope["floor"],design_budget=path)
    require(output["inputs"]["manifest"]==manifest["sha256"] and
            route_intervals.key_of(output)==route_intervals.key_of(load(here,cat["history"])),"different design replay")
    row, = (r for r in output["rows"] if r["identity"]==result["identity"])
    domains = {}
    route_intervals.run(*(path.parent/view[k]["path"] for k in ("spatial_project","regions")),
                        domains=domains)
    return row,domains[tuple(view["body"])],output["rows"]


def subtotal_holds(case):
    return sorted(set(case["holds"]) | ({"existing_vertical"} if case["components"] else set()))


def projected_top(section, offset_mm):
    require(section.get("top_mm") is not None, "unknown switch top")
    return D(section["top_mm"]) + offset_mm


def study(base, spec, result, cat, here, line, survey, inputs, *, offset_mm=0, exit_case=None):
    fields(spec,"view overlay wall lamp_path mount switch lamp binding","invalid comparison")
    require(result["kind"]=="lamp_switch" and inputs and "retraced_path" not in result["holds"] and
            all(v[2]==line["v"][0][2] for v in line["v"]), "unsupported switch path")
    row,domain,rows = replay(base,spec,result,cat,here)
    source = row["vertical_sources"]
    require(row["category"]=="switch_drop" and row["full_body"] is True and
            row["native_material"]==wire_fields(line) and
            (exit_case is not None or not any(row["geometry_competition"][k] for k in ("overlaps","gaps"))),
            "unqualified reference scenario")
    ends = result["ends"]
    i = next(i for i,d in enumerate(ends) if d["kind"]=="light_switch")
    require(source["end"]==("start","end")[i] and
            source["device"]==spec["switch"]==ends[i]["identity"] and
            spec["lamp"]==ends[1-i]["identity"],"wrong comparison endpoints")
    devices = {d["h"]:d for d in survey["device_instances"]}
    switch,lamp = (devices[spec[k]["handle"]] for k in ("switch","lamp"))
    project = load(here,cat["manifest"])
    spatial = load((here/cat["manifest"]["path"]).parent,project["sources"]["spatial"])
    overlay = load(base,spec["overlay"])
    wall = wall_point(switch,survey,overlay,spec["wall"],spatial)
    require(load(base,spec["binding"]) == dict(
        identity=result["identity"], switch=source["device"], floor=result["scope"]["floor"],
        slab_scope=inputs[0], wall=spec["wall"], geometry=overlay["architecture"][spec["wall"]],
        origin_mm=survey["root_insert"]["p"][:2], manifest_sha256=cat["manifest"]["sha256"],
        design_datum=row["vertical_alternatives"][0]["datum"]), "wrong wall or reference context")
    c = center(lamp,survey,spec["lamp_path"])
    points = [switch["p"],c] if i==0 else [c,switch["p"]]
    horizontal,pieces = adjusted(line,points,domain)
    path = dict(line,v=[points[0],*line["v"][1:-1],points[1]])
    scope,_,case,*atlas = inputs
    # Repartition the altered geometry. Its contacts and events cannot inherit
    # native ledger entries or produce additional/trial length.
    trial = dict(case,mode="projection",ledger_complete=False,components=[])
    projection = slab_transition._evaluate(scope,path,trial,*atlas,result["identity"])
    require(projection["sections"] and D(projection["horizontal_mm"])==horizontal,
            "inconsistent projected reference")
    section = projection["sections"][0 if i==0 else -1]
    if exit_case is None:
        datum,top,finish,height,side = levels(row,source,spec["mount"])
    else:
        from control_overlap import attribute, ordinary, exclude_wet
        result["allocation"] = attribute(rows,row,survey,spec,exit_case["materials"])
        other = result["allocation"]["short"]
        peer, = (r for r in rows if r["identity"] == other)
        result["native_rows"] = [route_intervals.key_of(r) for r in (row,peer)]
        names, values = ordinary(row,spec,exit_case["side"])
        require(any(p["sha256"] == spatial["source_spatial"]["sha256"]
                    for p in project["registration_sources"]), "unregistered wet source")
        root = (here / cat["manifest"]["path"]).parent
        registered = root / project["sources"]["spatial"]["path"]
        exclude_wet(spatial, points, source["facts"][names["side"]],
                    base=registered.parent, scope=result["scope"], subject=(root, project, row))
        result["selected_inputs"] = names
        result["transforms"] = spatial["bound_transforms"]
        datum,top,finish,height,side = values
    require(top == projected_top(section, offset_mm),
            "unknown or contradictory switch top")
    drop = top-finish-height
    count = row["count"]
    if (type(count) is int and count>0 and row["count_basis"] in ("direct","conditional")
            and (row["count_basis"]=="direct" or row.get("switch_count"))):
        result["count"] = dict(value=count,basis=row["count_basis"],evidence=row["count_evidence"],
                               switch_basis=row.get("switch_count"))
        result["component_state"]["count"] = row["count_basis"]
    else:
        count = None
    blocks = subtotal_holds(case)
    # Use only levels within the design datum for the drop. The projection
    # is a numerical cross-check, never proof of a datum transformation.
    result["drop_mm"] = None if blocks else str(drop)
    result["study"] = dict(
        basis="research_only",references=spec,wall=wall,lamp_center=c,spatial=pieces,
        horizontal_mm=str(horizontal),datum=datum,side=side,top_mm=str(top),
        finish_mm=str(finish),height_mm=str(height),switch_support=section["support"],
        projection={k:projection[k] for k in ("sections","issues","events","cumulative_mm")},
        projection_datum=scope["datum"], datum_equivalence=None,subtotal_holds=blocks,
        vertical_sources=source,risks=case["risks"],holds=case["holds"],
        native_horizontal_wire_m=str(D(result["horizontal_mm"])*count/1000) if count else None,
        included_wire_m=dict(wall_to_center=str(horizontal*count/1000),
                             one_switch_drop=str(drop*count/1000)) if count and not blocks else None,
        excluded=["native_alternative","slab_events","detours","additional_vertical","reserves"],
        assumptions=["wall_insert_proxy","one_ceiling_drop","continuous_conductors",
                     "local_top_projection_only","support_and_route_not_approved"],
        subtotal_wire_m=str((horizontal+drop)*count/1000) if count and not blocks else None,additional_mm=None,complete_wire_m=None)
