"""Conditional wire attribution on a strictly contained native run. No pipe or short-run award."""
from decimal import Decimal as D
from fractions import Fraction as F
from math import isfinite
from pathlib import Path

from dwelling_inventory import require, wire_fields
from interval_geometry import cross, dot, edges, line_cuts, locate, ring, sub, xy
from route_intervals import key_of
from slab_sources import handle, handles, load


# These are counterfactual allocations, not assertions that an extra bundle exists.
CASES = {
    "duplicate": ("same", "same"),
    "symbol_link": ("none", "none"),
    "shared_pipe": ("shared", "distinct"),
    "independent": ("distinct", "distinct"),
    "unassigned": ("unknown", "unknown"),
}


def allocations(basis, claims):
    """A change to even one full-run hypothesis leaves the combination unpublished."""
    require(set(claims) == set(CASES), "incomplete material alternatives")
    audit = {}
    for name, (pipe, wire) in CASES.items():
        claim = claims[name]
        require(key_of(claim) == key_of(dict(retained=basis, changes=[], short_pipe=pipe,
                                             short_wire=wire)), "competing allocation")
        audit[name] = claim
    return dict(scenarios=audit, long_wire="conditional_only", short_wire_m=None,
                long_conduit_m=None, short_conduit_m=None, actual_purpose=None)


def interval(long, short):
    (a, b), (p, q) = long, short
    require(len({z[2] for z in (a,b,p,q)}) == 1, "different elevation")
    u = sub(xy(b[:2]), xy(a[:2]))
    uu = dot(u,u)
    require(uu > 0, "empty segment")
    params = []
    for point in (p,q):
        w = sub(xy(point[:2]),xy(a[:2]))
        require(cross(u,w)**2 <= uu * F("1e-6")**2, "not the observed overlap")
        params.append(dot(u,w)/uu)
    lo, hi = sorted(params)
    require(0 < lo < hi < 1, "not strictly contained")
    return dict(long=[str(lo),str(hi)], short=["0","1"], same_direction=params[0] == lo)


def attribute(rows, row, survey, spec, decision):
    other = decision["short"]
    long = row["identity"]
    short, = (r for r in rows if r["identity"] == other)
    require(other != long and other == dict(long, handle=other["handle"])
            and short["category"] == "overlap_review" and short["count"] is None
            and short["count_basis"] is None and short["path_m"] is short["wire_m"] is None
            and row["category"] == "switch_drop" and row["count_basis"] == "conditional"
            and row["switch_count"]["record"]["interval"] == [0,1]
            and not any(r["count_evidence"]["alternative"] is not None or r["visible_marks"] or r["count_evidence"]["marks"]
                        or r["classification"] != "competing" or not r["full_body"]
                        or r["layer"] != "lighting" for r in (row,short)), "unresolved branch or count")
    obs, = row["geometry_competition"]["overlaps"]
    require({obs["a"],obs["b"]} == {long["handle"],other["handle"]}
            and obs["covered"] == other["handle"] and D(obs["length_m"]) == D(short["horizontal_m"])
            and all(r["geometry_competition"] == dict(overlaps=[obs],crossings=[],gaps=[])
                    for r in (row,short)), "other geometry conflict")
    paths = []
    require(row["switch_count"]["record"]["route"] == long
            and row["switch_count"]["record"]["run"] == "together_without_branch_or_extra_conductor"
            and row["count_evidence"]["basis"] == "conditional_switch_control_expression"
            and row["switch_count"]["record"]["unmarked_count"] == row["count"]
            and row["count_evidence"]["raw"] == row["count"]
            and short["count_evidence"]["basis"] == "unresolved"
            and short["contract"]["pipe_basis_m"] is None
            and not any(t["path_m"] is not None for t in short["conduits"]),
            "different full-run or prior allocation")
    for r in (row,short):
        ident = r["identity"]
        edge, = (e for e in survey["all_wire_edges"] if e["h"] == ident["handle"])
        require(edge["t"] == "LWPOLYLINE" and edge["closed"] is edge["hidden"] is False
                and edge["owner"] == ident["owner"] and edge["bulges"] == [0,0]
                and edge["v"] == [r["endpoints"][k]["wcs"] for k in ("start","end")]
                and wire_fields(edge) == r["native_material"] == row["native_material"]
                and all(len(edge["xd"].get(k,[])) == 1 for k in ("ltype","lnoar","linenum","linst")),
                "unbound or competing native material")
        paths.append(edge["v"])
    ends = [short["endpoints"][k]["devices"] for k in ("start","end")]
    require(sorted(map(len,ends)) == [0,1] and (ends[0]+ends[1])[0]["identity"] == spec["lamp"],
            "short line has an independent destination or a different contact")
    overlap = interval(*paths)
    same = overlap["same_direction"]
    lamp_at_start = row["vertical_sources"]["end"] == "end"
    require(bool(ends[0]) == (same == lamp_at_start)
            and sorted(e["status"] for e in short["endpoints"].values()) == ["not_observed","observed"],
            "different end of the short run")
    basis = dict(identity=long, count=row["switch_count"]["sha256"], interval=[0,1],
                 scope="independent_entire_run", material=[row["model"],row["section_mm2"],row["count"]])
    require(set(decision) == {"short","interval","cases"} and decision["interval"] == overlap
            and row["model"] == row["native_material"]["wire_type"]
            and type(row["count"]) is int and row["count"] > 0
            and row["native_material"]["wire_size"] == f"{row['count']}x{row['section_mm2']}"
            and row["model"] and D(row["section_mm2"]) > 0, "unproven wire or interval")
    return dict(short=other, native=obs, interval=overlap, **allocations(basis,decision["cases"]))


def ordinary(row, spec, side):
    """Use the common nominal surface, not any particular thickness or conduit axis."""
    source = row["vertical_sources"]
    facts = source["facts"]
    record = row["switch_count"]["record"]
    chosen = []
    for r in row["vertical_alternatives"]:
        names = r["inputs"]
        if not all(facts[names[k]].get("value") == "0" for k in ("top_offset","finish_offset")):
            continue
        require(facts[names["side"]]["value"] == side, "competing ordinary installation sides")
        chosen.append(r)
    require(chosen, "missing common surface")
    first = chosen[0]["inputs"]
    require(all(all(r["inputs"][k] == first[k] for k in ("mount","side","finish"))
                and facts[r["inputs"]["top"]]["evidence"][0] == facts[first["top"]]["evidence"][0]
                for r in chosen), "different floor citations")
    m = first["mount"]
    refs = facts[m]["evidence"]
    text, handle = spec["mount"]
    require(record["switch"] == spec["switch"] and record["lamp"] == spec["lamp"]
            and text in refs and handle in refs and text["path"][1:3] == ["legend",int(record["legend_row"])-1]
            and all(ref["expected"] == text["expected"] for ref in refs if ref["path"][-1] == "text"),
            "unbound or conflicting legend rows")
    filtered = {**facts, m:dict(facts[m], evidence=spec["mount"])}
    from branch_components import levels
    result = levels(dict(row,vertical_alternatives=chosen),dict(source,facts=filtered),spec["mount"])
    require(result[3] == D(record["mount"]["bottom_m"])*1000, "different approved switch height")
    require(result[1] == D(facts[first["top"]]["evidence"][0]["expected"])*1000
            and result[2] == D(facts[first["finish"]]["evidence"][0]["expected"])*1000,
            "different nominal surface")
    return first, result


def _wet_index(records, *, citations=False):
    """Index one architecture snapshot at a time. Reused definitions have distinct INSERT paths."""
    require(isinstance(records, list) and records, "empty wet observations")
    result, occupied = {}, set()
    for item in records:
        hatch, boundary = (tuple(handles(item[k])) for k in (
            ("hatch", "boundary") if citations else ("hatch_path", "boundary_path")))
        require(hatch and boundary and hatch[:-1] == boundary[:-1] and hatch != boundary
                and len(set(hatch)) == len(hatch) and len(set(boundary)) == len(boundary)
                and hatch not in occupied and boundary not in occupied, "ambiguous wet identity")
        occupied.update((hatch, boundary))
        if not citations:
            require(handle(item["hatch"]) == hatch[-1]
                    and handles(item["boundary_handles"]) == [boundary[-1]], "wrong wet entity")
        result[hatch, boundary] = item
    return result


def wet_subject(base, project, spatial, row, facts):
    """A genuine polygon citation for a different switch is still the wrong observation."""
    from local_vertical import sourced
    refs = facts["evidence"]
    require(len(refs) == 2, "missing or ambiguous wet source")
    wet, = (r for r in refs if r["path"][-1] == "architectural_wet_polygons")
    side, = (r for r in refs if r is not wet)
    require(len(wet["path"]) == len(side["path"]) == 3 and wet["path"][0] == "routes"
            and side["path"][1] == "values", "wrong wet source fields")
    parameters = load(base, project["sources"]["parameters"])
    docs = {}
    for ref in refs:
        pin, = (p for p in parameters["evidence_files"] if p["sha256"] == ref["sha256"])
        docs[pin["sha256"]] = load(base, pin)
        require(key_of(sourced(ref, docs)) == key_of(ref["expected"]), "different wet citation")
    survey = docs[wet["sha256"]]
    route = survey["routes"][wet["path"][1]]
    device = docs[side["sha256"]][side["path"][0]]
    vertical = row["vertical_sources"]
    require(survey["coordinate_unit"] == "mm" and survey["snapshots"] == spatial["source_dwg_hashes"]
            and key_of(survey["transforms"]) == key_of(spatial["bound_transforms"])
            and route["route"] == row["identity"]["handle"]
            and route["electrical_WCS"] == [row["endpoints"][k]["wcs"][:2] for k in ("start","end")]
            and device["identity"] == row["identity"]
            and device["switch"] == side["expected"]["scope"] == vertical["device"]["handle"]
            and device["segment_end"] == vertical["end"], "foreign wet route or switch")
    nested, = (x for x in side["expected"]["source"] if isinstance(x, list))
    def observations(items):
        return {k: key_of({n:v for n,v in item.items() if n not in ("hatch", "boundary")})
                for k,item in _wet_index(items, citations=True).items()}
    require(observations(nested) == observations(wet["expected"]), "conflicting switch observations")


def exclude_wet(spatial, ends, facts, *, base=Path(), scope=None, subject=None):
    if subject is not None:
        wet_subject(*subject[:2], spatial, subject[2], facts)
    arch = spatial["bound_transforms"]["architecture"]
    matrix = arch["matrix"]
    require([r[:2] for r in matrix[:2]] == [[1,0],[0,1]], "unsupported wet map")
    a,b = [tuple(F(p[i])+F(matrix[i][2]) for i in range(2)) for p in ends]
    require(spatial.get("source_spatial") and spatial.get("wet_regions", []) == [],
            "missing observations or competing wet survey")
    native = load(base, spatial["source_spatial"])
    registration = native["registration_tests"]["architecture"]
    require(native["source_dwg_hashes"] == spatial["source_dwg_hashes"]
            and native["source_dwg_hashes"]["architectural-standard-plan"]["observed_sha256"]
            and all(handles(arch[k+"_path"]) == handles(registration[k+"_instance_path"])
                    for k in ("source", "target")), "foreign wet registration")
    if scope is not None:
        require(native["project"] == scope["drawing"]["project_id"]
                and str(native["floor"]) == scope["floor"], "foreign wet survey")
    evidence, = (e["expected"] for e in facts["evidence"] if e["path"][-1] == "architectural_wet_polygons")
    regions = _wet_index(spatial["observed_wet_regions_pending_full_survey"])
    originals = _wet_index(native["observed_wet_regions"])
    proofs = _wet_index(evidence, citations=True)
    require(regions.keys() == originals.keys() == proofs.keys(), "incomplete wet correspondence")
    for key, original in originals.items():
        item, proof = regions[key], proofs[key]
        require(key[0][:1] == tuple(handles(arch["target_path"])[:1])
                and key_of(item["polygon_wcs"]) == key_of(original["polygon_wcs"])
                and original["contains_texts"] and original["contains_texts"] == item["contains_texts"]
                == proof["room_text"], "different wet geometry or room")
        poly = ring(original["polygon_wcs"])
        distance, overlap = proof["switch_insert_distance_mm"], proof["line_intersection_mm"]
        require(type(distance) in (int,float) and isfinite(distance) and distance > 0
                and type(overlap) in (int,float) and overlap == 0 and locate(a,poly) == "outside"
                and not any(line_cuts(a,b,p,q) for p,q in edges(poly)), "wet or uncertain switch side")
