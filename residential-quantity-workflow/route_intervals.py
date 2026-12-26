"""Read-only spatial interval observations of complete, source-bound residential routes."""
import argparse
import hashlib
import json
from pathlib import Path
from fractions import Fraction
from decimal import Context, localcontext
from itertools import pairwise
import math
import sys

from workflow_io import frame_binding, write_new
from budget import load_evidence
from dwelling_inventory import device_record, index, observations, rectangle, require
from interval_geometry import classify, cross, decimal, edges, partition, ring, ring_covered, segments, xy
from spatial import polygon as convex_polygon
from native_frame import geometry, vec
from registration import apply, fit, hull, intersect_convex

# Use the existing non-redirectable file reader, independent of quantity grants.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "quantity-eligibility"))
from multi_source import authority_bytes


def key_of(identity):
    data = json.dumps(identity, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def scope_key(identity, native):
    owner = native.get("owner")
    require(isinstance(owner, str) and owner and native.get("parent_path", identity["parent_path"])
            == identity["parent_path"], "missing owner or mismatched instance path")
    return key_of(dict(identity, owner=owner, handle=native["h"]))


def field(doc, path):
    require(isinstance(path, list) and path, "missing source selector")
    for step in path:
        doc = doc[step]
    return doc


def witness_selection(rows):
    return sorted((r["group"], r["source"]["handle"], r["source"]["vertex_index"],
                   r["target"]["handle"], r["target"]["vertex_index"]) for r in rows)


def reviewed_selection(identity, revision, spec, basis, reg):
    """Read only from the operator-managed directory beside the installed entry."""
    scope = dict(drawing=dict(identity, revision=revision),
                 region={k: spec[k] for k in ("id", "version", "kind")})
    directory = Path(__file__).resolve().with_name("reviewed-spatial-selections")
    try:
        raw = authority_bytes(directory / (key_of(scope) + ".json"))
    except FileNotFoundError as exc:
        raise ValueError("missing reviewed spatial selection") from exc
    from slab_sources import decode
    review = decode(raw)
    require(review["version"] == 1 and review["scope"] == scope, "reviewed selection scope mismatch")
    instances = [dict(file=c["file"], snapshot=c["sha256"], path=[step["h"] for step in c["chain"]])
                 for c in reg["chains"]]
    require(review["instances"] == instances and review["frames"] == basis["frames"],
            "reviewed selection instance mismatch")
    boundary = spec["boundary"]
    require(review["boundary"] == dict(sha256=boundary["source"]["sha256"],
            vertices_path=boundary["vertices_path"], registration_scope_path=boundary["registration_scope_path"],
            reviewed_registration_path=boundary["reviewed_registration_path"]), "reviewed selection boundary mismatch")
    require(review["native_sha256"] == basis["native"]["sha256"], "unreviewed spatial capture")
    # The archive hash commits to the two complete native frames, vertex indices
    # and fit/holdout assignment; verify_native_witnesses also checks the actual bytes.
    require(review["selection_sha256"] == basis["selection"]["sha256"], "unreviewed spatial witness selection")
    return hashlib.sha256(raw).hexdigest()


def _wall_features(rows, definition):
    # Registration captures also use symbolic block keys and zero-based
    # feature indices. Only that namespace admits a canonical zero label.
    import re
    require(type(rows) is list and type(definition) is str and definition and definition.strip()==definition,
            "missing wall definition")
    if re.fullmatch(r"[0-9A-Fa-f]+",definition) or not all(
            type(row.get("h")) is str and re.fullmatch(r"0|[1-9][0-9]*",row["h"])
            for row in rows):
        return index(rows)
    result={}
    for row in rows:
        require(row["h"] not in result,"duplicate local feature index")
        result[row["h"]]=row
    return result


def verify_native_witnesses(reg, basis, manifest_base):
    """Bind derived rows to the independently pinned selection and wall capture."""
    require(basis, "unbound native witness basis")
    archived = load_evidence(manifest_base, basis["selection"])
    require(archived["chains"] == reg["chains"] and archived["candidate"] == reg["candidate"]
            and witness_selection(archived["rows"]) == witness_selection(reg["rows"]),
            "reviewed witness selection mismatch")
    native = load_evidence(manifest_base, basis["native"])
    native_sha = basis["native"]["sha256"]
    require(native_sha in archived["inputs"].values() and native_sha in reg["inputs"].values(),
            "unbound native wall capture")
    names = basis["frames"]
    require(len(names) == len(set(names)) == 2, "two distinct native frames required")
    for side, name, chain in zip(("source", "target"), names, reg["chains"]):
        frame = native[name]
        require(all(frame[k] == chain[k] for k in ("file", "sha256", "chain")),
                "native registration frame mismatch")
        steps = frame["chain"]
        require(steps and all(s["visible"] is True and s["normal"] == [0,0,1]
                and all(vec(s[k]) for k in ("base", "scale", "insertion"))
                and 0 not in s["scale"] and math.isfinite(s["rotation"]) for s in steps)
                and all(child["owner"] == parent["definition"] for parent, child in pairwise(steps)),
                "unsupported native instance chain")
        features = _wall_features(frame["polys"],steps[-1]["definition"])
        signatures = {}
        for handle, poly in features.items():
            # Native wall evidence hashes this ordered tuple, including bulges.
            values = [poly[k] for k in ("v","layer","visible","closed","normal","elevation")]
            signatures[handle] = hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()
        require(len(set(signatures.values())) == len(signatures), "ambiguous native wall signature")
        for row in reg["rows"]:
            witness = row[side]
            h, i = witness["handle"], witness["vertex_index"]
            require(h in features and type(i) is int and 0 <= i < len(features[h]["v"]),
                    "invalid native witness vertex")
            poly = features[h]
            require(poly["visible"] is True and poly["normal"] == [0,0,1]
                    and poly["owner"] == steps[-1]["definition"]
                    and witness["signature"] == signatures[h], "native witness identity mismatch")
            vertex = poly["v"][i]
            require(vec(vertex) and vertex == witness["local_xy_and_bulge"]
                    and math.isfinite(poly["elevation"]), "native witness coordinate mismatch")
            wcs = geometry._transform([*vertex[:2], poly["elevation"]], steps)
            require(wcs[:2] == witness["xy"], "native witness WCS mismatch")


def verified_hull(reg, reviewed_max_mm):
    """Replay the reviewed rigid registration from its fit and disjoint check rows."""
    rows = reg["rows"]
    require(all(r["group"] in ("fit", "holdout") for r in rows), "unknown registration group")
    for side in ("source", "target"):
        require(len({r[side]["handle"] for r in rows}) == len(rows), "reused registration feature")
    require(all(r["source"]["signature"] == r["target"]["signature"] for r in rows),
            "registration feature signature mismatch")
    controls = [r for r in rows if r["group"] == "fit"]
    checks = [r for r in rows if r["group"] == "holdout"]
    hull([r["source"]["xy"] for r in controls])
    matrix, inverse, _ = fit(controls, 1)
    require(matrix == reg["matrix"] and inverse == reg["inverse"], "registration matrix mismatch")
    require(math.isfinite(reviewed_max_mm) and reviewed_max_mm >= 0, "missing reviewed residual bound")
    for row in rows:
        a, b = row["source"]["xy"], row["target"]["xy"]
        require(math.dist(apply(matrix, a), b) == row["forward_mm"] and
                math.dist(apply(inverse, b), a) == row["reverse_mm"] and
                max(row["forward_mm"], row["reverse_mm"]) <= reviewed_max_mm,
                "registration residual mismatch")
    source = hull([r["source"]["xy"] for r in checks])
    target = hull([apply(inverse, r["target"]["xy"]) for r in checks])
    projected = intersect_convex(source, target)
    observed = convex_polygon(reg["common_projected_hull"])
    require(set(map(tuple, observed)) == set(map(tuple, projected)), "registration domain mismatch")
    return ring(projected)


def joint_sections(route, key, regions):
    """A single source-oriented partition for joint inspection, without material allocation."""
    observations = [rg["routes"][key]["intervals"] for rg in regions]
    if not observations or not all(observations):
        return []
    result = []
    with localcontext() as ctx:
        ctx.prec = 80
        for i, segment in enumerate(segments(route["native"])):
            lookup = [[(Fraction(row["u"][0]), Fraction(row["u"][1]), j)
                       for j, row in enumerate(rows) if row["segment"] == i] for rows in observations]
            cuts = sorted({u for items in lookup for a, b, _ in items for u in (a, b)})
            for lo, hi in pairwise(cuts):
                # Each region supplies exactly one local observation covering this atomic interval.
                refs = []
                for rg, items in zip(regions, lookup):
                    match, = (j for a, b, j in items if a <= lo and hi <= b)
                    refs.append(dict(region=rg["id"], version=rg["version"], interval_index=match))
                result.append(dict(segment=i, u=[str(lo), str(hi)],
                                   length_mm=str(decimal(Fraction(segment.length)*(hi-lo))), observations=refs))
    return result


def load_region(base, spec, identity, survey_window, witness_bases=None, manifest_base=None, revision=None):
    """Load pinned rings in electric WCS. Architectural coverage has a separate source."""
    for k in ("id", "version", "kind", "basis"):
        require(isinstance(spec.get(k), str) and spec[k], "incomplete region reference")
    meta = {k: spec[k] for k in ("id", "version", "kind", "basis")}
    require(spec["kind"] in ("survey_window", "dwelling", "public", "platform"), "unknown region kind")
    meta["evidence_status"] = "spatial_candidate"
    meta["source"] = spec.get("boundary")
    meta["registration"] = spec.get("registration")
    points, covers = [], []
    if not spec.get("boundary"):
        meta["limitation"] = "missing boundary evidence"
        return meta, points, covers
    binding = spec["boundary"]
    record = load_evidence(base, binding["source"])
    require(field(record, binding["snapshot_path"]) == identity["snapshot"], "foreign boundary snapshot")
    if binding.get("context_paths"):
        meta["context"] = [field(record, path) for path in binding["context_paths"]]
    if not binding.get("vertices_path"):
        meta["limitation"] = "no closed regional outline in the reviewed evidence"
        return meta, [], []
    try:
        points = ring(field(record, binding["vertices_path"]))
    except (ValueError, KeyError, IndexError, TypeError, ArithmeticError) as exc:
        meta["limitation"] = "invalid boundary: " + str(exc)
        return meta, [], []
    # This display string participates in the historical review identity.
    with localcontext(Context(prec=28)):
        meta["area_m2"] = str(decimal(abs(sum(cross(a, b) for a, b in edges(points)))/2)/1000000)
    if spec["kind"] == "survey_window":
        require(len(points) == 4 and len({x for x, _ in points}) == 2
                and len({y for _, y in points}) == 2, "rectangular survey window expected")
        x, y, X, Y = rectangle(survey_window)
        covers = [ring([(x,y), (X,y), (X,Y), (x,Y)])]
        meta["registration_basis"] = "native electrical WCS survey extent"
    elif spec.get("registration"):
        # The registration artifact binds both drawing bytes, INSERT paths, source
        # evidence and its candidate domain. Its projected hull is in source WCS.
        reg = load_evidence(base, spec["registration"])
        source, target = reg["chains"]
        require(source["sha256"] == identity["snapshot"], "foreign registration snapshot")
        require(reg["inputs"] and binding["source"]["sha256"] in reg["inputs"].values(),
                "registration does not bind boundary evidence")
        for path, sha in reg["inputs"].items():
            load_evidence(base, dict(path=path, sha256=sha), binary=True)
        for chain in (source, target):
            load_evidence(base, dict(path=chain["file"], sha256=chain["sha256"]), binary=True)
        reviewed = field(record, binding["reviewed_registration_path"])
        require(reg["matrix"] == reviewed["matrix"] and reg["inverse"] == reviewed["inverse"],
                "different reviewed frame transform")
        for chain, selector in [(source, "source_path"), (target, "target_path")]:
            actual = [step["h"] for step in chain["chain"]]
            require(actual and actual == reviewed[selector], "wrong registration instance")
        require(target["sha256"] == field(record, binding["target_snapshot_path"]),
                "wrong architectural snapshot")
        scope = ring(reg["candidate"])
        reviewed_scope = ring(field(record, binding["registration_scope_path"]))
        require(set(edges(scope)) == set(edges(reviewed_scope)) or
                set(edges(scope)) == set(edges(list(reversed(reviewed_scope)))), "registration scope mismatch")
        basis = (witness_bases or {}).get(spec.get("witness_basis"))
        verify_native_witnesses(reg, basis, manifest_base)
        meta["reviewed_selection_record_sha256"] = reviewed_selection(identity, revision, spec, basis, reg)
        meta["native_witness_basis"] = basis
        hull = verified_hull(reg, reviewed["holdout_max_mm"])
        covers = [hull, scope]
        meta["source_instance_path"] = [step["h"] for step in source["chain"]]
        meta["target_instance_path"] = [step["h"] for step in target["chain"]]
        meta["registration_basis"] = "intersection of verified source-WCS hull and registered candidate"
        meta["complete_area_covered"] = all(ring_covered(points, cover) for cover in covers)
    else:
        meta["limitation"] = "missing architectural registration"
    return meta, points, covers


def run(manifest_path, regions_path, *, domains=None):
    from slab_sources import decode
    manifest = decode(manifest_path.read_bytes())
    base = manifest_path.resolve().parent
    drawing, pins = manifest["drawing"], manifest["sources"]
    ident = {k: drawing[k] for k in ("project_id", "drawing_id", "snapshot", "space", "parent_path")}
    require(manifest["version"] == 1 and ident["space"] == "ModelSpace" and ident["parent_path"] == []
            and all(ident[k] for k in ("drawing_id", "project_id", "snapshot")),
            "expected top-level WCS residential survey")
    require(pins["dwg"]["sha256"] == ident["snapshot"], "foreign DWG")
    load_evidence(base, pins["dwg"], binary=True)
    for ref in manifest.get("survey_sources", []):
        load_evidence(base, ref, binary=True)
    survey = load_evidence(base, pins["survey"])
    frame_binding(survey, ident, drawing)
    settings = decode(regions_path.read_bytes())
    require(settings["version"] == 1 and settings["identity"] == ident, "foreign region selection")
    raws, inserts = index(survey["all_wire_edges"]), index(survey["device_instances"])
    require(not (raws.keys() & inserts.keys()), "duplicate scoped entity")
    owners = {r["owner"] for r in [*raws.values(), *inserts.values()]}
    require(len(owners) <= 1, "mixed owner scope")
    if owners and "root_insert" in survey:
        require(owners == {survey["root_insert"]["owner"]}, "foreign native owner scope")
    devices, selected = {}, {}
    for h, d in inserts.items():
        key = scope_key(ident, d)
        if not d.get("hidden"):
            row = device_record(d, survey["geometry_definitions"], manifest["vocabulary"], ident)
            if row:
                selected[h] = d
                devices[key] = dict(identity=dict(ident, owner=d["owner"], handle=h), record=row,
                                    mounting_face_candidate=None, electrical_service=None)
    base2 = regions_path.resolve().parent
    contact = observations(survey, raws, selected)
    for binding in settings.get("mounting_faces", []):
        report = load_evidence(base2, binding["source"])
        evidence = field(report, binding["record_path"])
        native = evidence["native"]
        require(selected.get(native["h"]) == native, "wrong mounting-face instance")
        links = evidence["observed_endpoint_links"]
        require(links, "unbound mounting-face evidence")
        for h, side in links:
            require(type(side) is int and side in (0, 1) and
                    report[h]["identity"] == dict(ident, handle=h) and report[h]["full_native"] == raws[h]
                    and native["h"] in contact["edges"][h][side]["devices"],
                    "mounting-face source differs from scoped native contact")
        dev = devices[scope_key(ident, native)]
        require(dev["mounting_face_candidate"] is None, "competing mounting-face evidence")
        dev["mounting_face_candidate"] = dict(observation=evidence["wall_face"], evidence=binding)
    routes = {}
    for h, raw in raws.items():
        key = scope_key(ident, raw)
        routes[key] = dict(identity=dict(ident, owner=raw["owner"], handle=h),
                           native=raw, native_length_mm=None, endpoint_contacts=contact["edges"][h],
                           electrical_service=None, material_allocation=None)
    regions = []
    used = set()
    for spec in settings["regions"]:
        meta, boundary, coverage = load_region(base2, spec, ident, survey["window"],
                                              manifest.get("spatial_witness_bases"), base, drawing["revision"])
        ref = (meta["id"], meta["version"])
        require(ref not in used, "duplicate region version")
        used.add(ref)
        if domains is not None:
            domains[ref] = (boundary, coverage)
        meta["devices"], meta["routes"] = {}, {}
        for key, dev in devices.items():
            geom, state = classify(xy(dev["record"]["point"][:2]), boundary, coverage)
            meta["devices"][key] = dict(geometry=geom, spatial_class=state)
        for key, route in routes.items():
            try:
                length, rows = partition(route["native"], boundary, coverage)
            except (KeyError, ValueError, TypeError, ArithmeticError) as exc:
                meta["routes"][key] = dict(status="unresolved", reason=str(exc), intervals=[])
                continue
            route["native_length_mm"] = length
            meta["routes"][key] = dict(status="partitioned", intervals=rows,
                crosses_boundary={"inside", "outside"} <= {r["geometry"] for r in rows})
        regions.append(meta)
    for key, route in routes.items():
        route["joint_spatial_sections"] = joint_sections(route, key, regions)
    return dict(NativeRouteSpatialIntervalVersion=1, identity=ident, building=drawing["building"],
                drawing_revision=drawing["revision"], units=drawing["unit"], survey_window=survey["window"],
                survey_source=pins["survey"],
                drawing_source=pins["dwg"], routes=routes, devices=devices, regions=regions,
                contact_limitations=contact["limitations"], quantity_eligibility="unresolved",
                dwelling_budget_coverage=None, formal_wire=None, formal_conduit=None, procurement=None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("manifest", "regions", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    try:
        write_new(args.output, run(args.manifest, args.regions))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(2, f"spatial interval query rejected: {exc}\n")
