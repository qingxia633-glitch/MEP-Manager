"""Wet control structural comparisons. No quantity or installation authorization."""
import argparse
from decimal import Context, Decimal as D, localcontext
from pathlib import Path

import branch_segment_laying as segment
import slab_sources
import slab_transition as slab
from contacts import symbol_geometry
from dwelling_inventory import require
from interval_geometry import dot, sub
from slab_sources import decode, load
from workflow_io import write_new


def switch_index(row):
    purpose = row["purpose"] or {}
    ends = row["ends"]
    require(row["kind"] == "lamp_switch" and purpose.get("status") == "SUPPORTED_CANDIDATE"
            and purpose.get("alternatives") == ["lighting_control"] and len(ends) == 2
            and all(e and e["role_candidates"] == [e["kind"]] for e in ends)
            and {e["kind"] for e in ends} == {"wet_lamp", "light_switch"}
            and ends[0]["handle"] != ends[1]["handle"], "ambiguous wet control pair")
    return int(ends[1]["kind"] == "light_switch")


def profile(trace, switch):
    """Summarize a fresh internal partition, not caller-supplied quantities."""
    zones = trace["polygons"]
    tops, _ = slab.levels(zones, trace["scope"]["datum"])
    rows, events = trace["sections"], trace["events"]
    holds = set(trace["issues"])
    if trace["components"]:
        holds.add("existing_vertical")
    result = dict(state="unresolved", zones=[], switch_top_mm=None, projected_change_mm=None,
                  additional_mm=None, drop_mm=None, holds=sorted(holds))
    if not rows:
        return result
    if rows[0]["support"] or rows[-1]["support"]:
        return dict(result, state="support_endpoint")
    # split() emits endpoint cuts even when no positive interval lies on the far side.
    if any(k not in (None, "@window") for k,_ in rows[0]["left"] + rows[-1]["right"]):
        return dict(result, state="boundary_endpoint", holds=sorted(holds | {"endpoint_contact"}))
    if holds - {"laying_unconfirmed", "ledger_incomplete", "existing_vertical"}:
        return result
    seq = trace["sequence"]
    if (not seq or any(r["issues"] or len(r["slabs"]) != 1 for r in rows)
            or any(tops[k][1] for k in seq)
            or len({e["event_id"] for e in events}) != len(events)
            or len(events) != len(seq)-1):
        return result
    bases = {slab.mm(r) for k in seq for r in zones[k]["tops"]}
    if len(bases) != 1:
        return result
    ref, = bases
    levels = [tops[k][0] for k in seq]
    modes = ["lower" if z < ref else "raised" if z > ref else "reference" for z in levels]
    change = D(0)
    for i, event in enumerate(events):
        step = abs(levels[i+1] - levels[i])
        if ([event["before"], event["after"]] != seq[i:i+2] or event["absolute_mm"] is None
                or D(event["absolute_mm"]) != step):
            return result
        change += step
    return dict(result, state="projected", zones=modes, switch_top_mm=str(levels[-switch]),
                projected_change_mm=str(change))


def comparison(row, here, cat, identity):
    i = switch_index(row)
    _, survey, line, *_ = segment.laying.sources(here, cat, identity)
    spec = cat["slab"]
    inputs = slab_sources.read_inputs(here/spec["path"], spec["sha256"], identity)
    scope, original, case, *atlas = inputs
    trace = slab._evaluate(*inputs, identity)
    require(trace == row["slab"] and original == line and scope["floor"] == row["scope"]["floor"]
            and scope["dwelling"] == row["scope"]["dwelling"] and
            line["t"] in ("LINE", "LWPOLYLINE") and len(line["v"]) == 2
            and not any(line.get("bulges", [])), "incompatible projection context")
    issues = []
    devices = {d["h"]: d for d in survey["device_instances"]}
    switch, lamp = [devices[row["ends"][j]["handle"]] for j in (i,1-i)]
    circles = [g for kind,g in symbol_geometry(lamp, survey["geometry_definitions"], issues)
               if kind == "CIRCLE" and g["visibility"] == "reported"]
    require(not issues and not lamp.get("parent_path") and not switch.get("parent_path")
            and len({tuple(g["wcs_center"]) for g in circles}) == 1,
            "no unique reported lamp center")
    points = [switch["p"], circles[0]["wcs_center"]]
    if i:
        points.reverse()
    path = dict(line, v=points)
    a, = slab.geometry(line)
    b, = slab.geometry(path)
    require(a.a[2] == a.b[2] == b.a[2] == b.b[2] and dot(sub(a.b,a.a),sub(b.b,b.a)) > 0,
            "invalid horizontal comparison")
    trial = dict(case, scenario="wet_symbol_comparison", mode="projection", ledger_complete=False,
                 components=[])
    moved = slab._evaluate(scope, path, trial, *atlas, identity)
    return dict(version=1, status="partial", segment=row, switch_index=i,
                circles=[g["member_path"] for g in circles],
                native=profile(trace,i), symbol=profile(moved,i), symbol_trace=moved,
                existing_components=trace["components"], installation_side=None,
                body_recheck=None, laying=None, count=None, material=None, budget=None,
                additional_mm=None, drop_mm=None, grants=row["grants"])


def query(path, pin, identity):
    path = Path(path).resolve()
    req = load(path.parent, dict(path=path.name, sha256=pin))
    row = segment.query(path, pin, identity)
    try:
        with localcontext(Context(prec=80)):
            cat = load(path.parent, req["catalog"])
            return comparison(row, (path.parent/req["catalog"]["path"]).parent, cat, identity)
    except (KeyError, TypeError, ArithmeticError, AttributeError, IndexError) as exc:
        raise ValueError("incomplete wet projection") from exc


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("catalog", "identity", "output"):
        parser.add_argument("--"+option, type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        write_new(args.output, query(args.catalog, args.sha256, decode(args.identity.read_bytes())))
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.error(str(exc))
