"""Unissued slab-top transition audit for one pinned native route."""
import argparse
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
from itertools import pairwise
from pathlib import Path
import math
import re

from dwelling_inventory import require
from interval_geometry import at, cross, decimal, dot, edges, line_cuts, locate, ring, segments, sub
from route_intervals import key_of
from slab_sources import decode, read_inputs, text, vector
from workflow_io import write_new


def mm(record):
    raw, unit = record["value"], record["unit"]
    require(unit in ("mm","m") and text(raw) and re.fullmatch(r"[+-]?[0-9]{1,20}(?:\.[0-9]{1,30})?",raw),
            "invalid level value or unit")
    return D(raw)*(1000 if unit == "m" else 1)


def levels(zones, datum):
    result = {}
    used = {z["locator"]: ("geometry", z["id"]) for z in zones.values()}

    def register(row, role):
        locator = row["locator"]
        signature = role, row["unit"], mm(row)
        require(text(locator) and used.setdefault(locator,signature) == signature,
                "conflicting source location")
        return mm(row)

    for name, z in zones.items():
        if z["kind"] != "slab":
            continue
        tops = set()
        for row in z["tops"]:
            require(row["kind"] == "structural_top" and row["datum"] == datum and
                    row["zone"] == name and text(row["locator"]), "wrong structural top")
            require(set(row)-{"offset"} == {"kind","datum","zone","value","unit","locator"}, "foreign top fields")
            value = register(row, "structural_top")
            if "offset" in row:
                require(set(row["offset"]) == {"unit","value","locator"}, "unbound local level")
                value += register(row["offset"], "structural_offset")
            tops.add(value)
        issue = None if len(tops) == 1 else "conflicting_top" if tops else "missing_top"
        result[name] = (None if issue else next(iter(tops)), issue)
    return result, set(used)


def classify(point, zones, polygons, domain):
    """No priority between overlapping slabs. Only explicit inset references cut holes."""
    hits = {k:locate(point, polygon) for k,polygon in polygons.items()}
    inside = {k for k,v in hits.items() if v == "inside"}
    slabs = sorted(k for k in inside if zones[k]["kind"] == "slab"
                   and inside.isdisjoint(zones[k].get("exclude", [])))
    bands = sorted(k for k in inside if zones[k]["kind"] not in ("slab","void"))
    issues = []
    if locate(point, domain) == "outside":
        issues.append("outside_registration")
    if "boundary" in hits.values():
        issues.append("boundary_run")
    if not slabs or any(zones[k]["kind"] == "void" for k in inside):
        issues.append("uncovered")
    if len(slabs) > 1 or len(bands) > 1:
        issues.append("overlap")
    return slabs, bands, issues


def coordinates(p):
    return [str(decimal(x)) for x in p]


def arc_contact(part, old, edge):
    """A rounded angle is not evidence that two distinct intersections coincide."""
    a,b = old
    c,d = edge
    common = line_cuts(a,b,c,d)
    if len(common) == 1:
        point = at(a,b,common[0])
        v = sub(point,part.center)
        return dot(v,v) == part.radius2
    return len(common) == 2


def split(parts, zones, polygons, domain, window):
    """Keep all rational cuts. Do not snap short visits to nearby vertices."""
    sections, contacts = [], []
    for i, part in enumerate(parts):
        cuts = {F(0):[], F(1):[]}
        crossings = {}
        for name,poly in [(None,domain), ("@window",window), *sorted(polygons.items())]:
            for edge,(a,b) in enumerate(edges(poly)):
                hits = part.cuts(a,b)
                if part.sweep and len(hits) != len(set(hits)):
                    v = sub(b,a)
                    require(cross(v,sub(part.center,a))**2 == part.radius2*dot(v,v),
                            "indistinguishable roots on finite arc")
                for u in hits:
                    if part.sweep:
                        if u in (0,1):
                            p = part.point(u)[:2]
                            require(cross(sub(p,a),sub(b,a)) == 0 and dot(sub(p,a),sub(p,b)) <= 0,
                                    "arc cut collapsed into endpoint")
                        previous = crossings.setdefault(u,[])
                        for old in previous:
                            require(arc_contact(part,old,(a,b)), "collapsed arc crossings")
                        previous.append((a,b))
                    cuts.setdefault(u,[]).append([name,edge])
        for u,marks in sorted(cuts.items()):
            if marks:
                contacts.append(dict(at=[i,str(u)], wcs=coordinates(part.point(u)), edges=marks))
        for a,b in pairwise(sorted(cuts)):
            mid = (a+b)/2
            require(decimal(a) < decimal(mid) < decimal(b), "unresolved interval precision")
            if part.sweep:
                # Inverse angle and trigonometric evaluation both use binary64.
                # A span too close to their resolution cannot establish membership.
                require(float(b-a)*abs(part.sweep) > 16*math.ulp(math.tau),
                        "unresolved arc precision")
            point = part.point(mid)[:2]
            slabs,bands,issues = classify(point,zones,polygons,domain)
            if locate(point,window) == "outside":
                issues.append("outside_window")
            sections.append(dict(segment=i, u=[str(a),str(b)], start=coordinates(part.point(a)),
                                 end=coordinates(part.point(b)), left=cuts[a], right=cuts[b],
                                 length_mm=str(decimal(F(part.length)*(b-a))),
                                 slabs=slabs, support=bands, issues=issues))
    return sections, contacts


def side(row, index):
    return [row["segment"],row["u"][index]]


def bridge(rows, start, end, zones):
    """Only a complete traversal, through both observed faces, can bridge a bearing."""
    a,b = rows[start], rows[end]
    keys = {k for r in rows[start+1:end] for k in r["support"]}
    if len(keys) != 1:
        return None
    band, = keys
    faces = [{i for k,i in marks if k == band} for marks in (a["right"],b["left"])]
    if faces not in ([{0},{2}],[{2},{0}]) or zones[band]["kind"] == "unknown":
        return None
    seen = []
    for r in rows[start:end+1]:
        if not seen or r["slabs"][0] != seen[-1]:
            seen.append(r["slabs"][0])
    if len(seen) > 2:
        return None
    return band


def transitions(rows, zones, tops, binding):
    order, events, issues = [], [], set()
    last = None
    for i,row in enumerate(rows):
        issues.update(row["issues"])
        if row["issues"]:
            last = None
            continue
        name, = row["slabs"]
        top, issue = tops[name]
        row["top_mm"] = str(top) if top is not None else None
        if issue:
            issues.add(issue)
        if row["support"]:
            if i == 0 or i == len(rows)-1:
                issues.add("support_endpoint")
            continue
        prior = last
        last = i
        if prior is None:
            order.append(name)
            continue
        prev = rows[prior]
        before, = prev["slabs"]
        through = i > prior+1
        if name == before and not through:
            continue
        order.append(name)
        band = bridge(rows, prior, i, zones) if through else None
        old = tops[before][0]
        delta = top-old if old is not None and top is not None else None
        if through and (not band or (delta and zones[band]["kind"] != "interface")):
            issues.add("support_unproven")
            continue
        interval = [side(prev,-1),side(row,0)]
        key = dict(before=before,after=name,interval=interval,support=band)
        refs = [zones[k]["locator"] for k in (before,band,name) if k is not None]
        events.append(dict(key, event_id=key_of([binding,key]), sources=refs,
                           from_mm=prev["top_mm"], to_mm=row["top_mm"],
                           delta_mm=None if delta is None else str(delta),
                           absolute_mm=None if delta is None else str(abs(delta)),
                           accounting="pending"))
    return order, events, issues


def vertical(parts, case, events, issues, reserved):
    """Identify existing amounts by route occurrence, reference, direction and role."""
    included = D(0)
    slopes = {i:decimal(p.b[2]-p.a[2]) for i,p in enumerate(parts) if p.a[2] != p.b[2]}
    if not case["ledger_complete"]:
        issues.add("ledger_incomplete")
    refs = set()
    for c in case["components"]:
        kind, ref, amount = c["kind"], c["source"], mm(c)
        require(text(ref) and ref not in reserved and amount, "invalid vertical source")
        fields = {"at"} if kind in ("device_drop","other") else {"interval","before","after"}
        require(set(c) == {"kind","source","value","unit"} | fields, "foreign vertical context")
        if ref in refs:
            issues.add("duplicate_vertical")
        refs.add(ref)
        if kind in ("device_drop","other"):
            at = c["at"]
            require(isinstance(at,list) and len(at)==2 and type(at[0]) is int and
                    0 <= at[0] < len(parts) and text(at[1]) and 0 <= F(at[1]) <= 1,
                    "invalid vertical location")
            if kind == "device_drop" and at in ([0,"0"],[len(parts)-1,"1"]):
                continue
            if kind == "other" and not any(
                    F(a[0])+F(a[1]) <= F(at[0])+F(at[1]) <= F(b[0])+F(b[1])
                    for a,b in (e["interval"] for e in events)):
                continue
            issues.add("unmatched_vertical")
            continue
        require(kind in ("native_slope","included"), "unknown accounting class")
        matched = [e for e in events if e["before"] == c["before"] and e["after"] == c["after"]
                   and key_of(c["interval"]) == key_of(e["interval"]) and e["delta_mm"] is not None
                   and D(e["delta_mm"]) == amount]
        if len(matched) != 1:
            issues.add("unmatched_vertical")
            continue
        event, = matched
        if event["accounting"] != "pending":
            issues.add("duplicate_vertical")
            continue
        if kind == "native_slope":
            i = event["interval"][0][0]
            if (slopes.get(i) != amount or event["interval"][1][0] != i or
                    sum(any(p[0] == i for p in e["interval"]) for e in events) != 1):
                issues.add("unresolved_3d")
                continue
            del slopes[i]
        else:
            included += abs(amount)
        event.update(accounting=kind, source=ref)
    if slopes:
        issues.add("unresolved_3d")
    for e in events:
        if e["accounting"] == "pending" and not issues:
            e["accounting"] = "additional" if D(e["delta_mm"]) else "continuous"
    return included


def geometry(line):
    if line["t"] == "ARC":
        vector(line["p"], 3)
        vector([line[k] for k in ("radius","start","end")], 3)
    elif line["t"] in ("LINE","LWPOLYLINE"):
        for v in line["v"]:
            vector(v, 3)
        if line["t"] == "LWPOLYLINE":
            vector(line["bulges"], len(line["bulges"]))
            if "z" in line:
                require(vector([line["z"]],1)[0] == line["v"][0][2], "contradictory elevation")
        else:
            require(not any(line.get("bulges",[])), "contradictory LINE geometry")
    if "n" in line:
        vector(line["n"], 3)
    parts = segments(line)
    require(all(p.a[:2] != p.b[:2] for p in parts), "vertical only")
    return parts


def query(catalog, sha256, identity):
    scope,line,case,zones,polygons,domain,sources = read_inputs(catalog,sha256,identity)
    with localcontext() as ctx:
        ctx.prec = 80
        return _evaluate(scope,line,case,zones,polygons,domain,sources,identity)


def _evaluate(scope,line,case,zones,polygons,domain,sources,identity):
    result = dict(version=1, status="unresolved", identity=identity, scope=scope, sources=sources,
                  scenario=case["scenario"], basis=case["basis"], mode=case["mode"],
                  risks=case["risks"], components=case["components"], ledger_complete=case["ledger_complete"],
                  path={k:line[k] for k in ("t","v","n","bulges","p","radius","start","end") if k in line},
                  polygons={k:dict(zones[k],vertices=[coordinates(p) for p in v]) for k,v in polygons.items()},
                  coverage=[coordinates(p) for p in domain], sections=[], contacts=[], sequence=[], events=[],
                  horizontal_mm=None, native_mm=None, cumulative_mm=None, included_mm=None,
                  additional_mm=None, trial_mm=None, allowed=["slab_component_review"],
                  grants=dict(construction=None, connection=None, material=None, budget=None, execution=None,
                              formal_wire=None, formal_conduit=None, procurement=None, real_box_reserve=None,
                              whole_dwelling_coverage=None))
    tops,reserved = levels(zones,scope["datum"])
    x,y,u,v = sources["window"]
    window = ring([[x,y],[u,y],[u,v],[x,v]])
    try:
        parts = geometry(line)
        sections,contacts = split(parts,zones,polygons,domain,window)
    except (ArithmeticError,ValueError,KeyError,TypeError) as exc:
        return dict(result,issues=["unsupported_geometry"],reason=str(exc))
    native = sum(p.length for p in parts)
    horizontal = D(0)
    for p in parts:
        v = sub(p.b[:2],p.a[:2])
        horizontal += p.length if p.sweep else decimal(dot(v,v)).sqrt()
    order,events,issues = transitions(sections,zones,tops,[identity,case["scenario"],scope,sources["native"]])
    result.update(native_mm=str(native), horizontal_mm=str(horizontal), sections=sections,
                  contacts=contacts, sequence=order, events=events)
    if not issues:
        cumulative = sum((D(e["absolute_mm"]) for e in events), D(0))
        result.update(cumulative_mm=str(cumulative), status="candidate")
    issues.update(case["holds"])
    if case["mode"] != "along_slab" or line.get("xd",{}).get("linst") != [{"v":"CC","code":1000}]:
        issues.add("laying_unconfirmed")
    explicit = vertical(parts,case,events,issues,reserved)
    if not issues:
        included = sum((D(e["absolute_mm"]) for e in events
                        if e["accounting"] in ("native_slope","included")), D(0))
        extra = cumulative-included
        result.update(status="verified", included_mm=str(included), additional_mm=str(extra),
                      trial_mm=str(native+explicit+extra))
    return dict(result,issues=sorted(issues))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("catalog","identity","output"):
        parser.add_argument("--"+option, type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        write_new(args.output, query(args.catalog,args.sha256,decode(args.identity.read_bytes())))
    except (OSError,ValueError,KeyError,IndexError,AttributeError,TypeError,ArithmeticError) as error:
        parser.error(str(error))
