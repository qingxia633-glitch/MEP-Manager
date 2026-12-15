"""Verify the independently pinned, read-only inputs to the slab component query."""
import hashlib
import json
import math
from fractions import Fraction
from pathlib import Path

from budget import load_evidence
from dwelling_inventory import require
from interval_geometry import ring, xy
from route_intervals import key_of, verified_hull
from workflow_io import frame_binding


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "duplicate key in observation")
    return obj


def decode(data):
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique,
                      parse_constant=raise_invalid)


def raise_invalid(value):
    raise ValueError("invalid JSON number " + value)


def load(base, ref):
    data = (base / ref["path"]).read_bytes()
    require(hashlib.sha256(data).hexdigest() == ref["sha256"], "changed evidence")
    return decode(data)


def text(value):
    return isinstance(value, str) and bool(value) and value.strip() == value


def vector(values, n):
    require(isinstance(values, list) and len(values) == n and
            all(type(x) in (int, float) and math.isfinite(x) for x in values), "invalid coordinates")
    return values


def registration(base, manifest, scope, atlas):
    """Replay fit and holdout controls. Never extrapolate beyond their common hull."""
    pin = manifest["sources"]["spatial"]
    spatial = load(base, pin)
    evidence = load((base / pin["path"]).parent, spatial["source_spatial"])
    selectors = manifest["registration_selectors"]
    name = selectors["structure"]
    require(name != selectors.get("architecture"), "shared registration roles")
    required = {v["observed_sha256"] for v in spatial["source_dwg_hashes"].values()}
    loaded = set()
    for src in manifest["registration_sources"]:
        load_evidence(base, src, binary=True)
        loaded.add(src["sha256"])
    require(required | {spatial["source_spatial"]["sha256"]} <= loaded and
            evidence["source_dwg_hashes"] == spatial["source_dwg_hashes"], "unbound spatial sources")
    transform = spatial["bound_transforms"][name]
    witness = evidence["registration_tests"][name]
    snapshots = evidence["source_dwg_hashes"]
    require(evidence["project"] == scope["identity"]["project_id"] and
            type(evidence["floor"]) in (int,str) and str(evidence["floor"]) == scope["floor"] and
            spatial["electric_snapshot"] == scope["identity"]["snapshot"] ==
            snapshots["electrical-architectural-underlay"]["observed_sha256"] and
            snapshots["structural-standard-plan"]["observed_sha256"] == scope["structure"]["snapshot"],
            "foreign registration")
    for side in ("source", "target"):
        path = atlas[side+"_path"]
        require(isinstance(path, list) and path and all(map(text, path)) and
                path == witness[side+"_instance_path"] == transform[side+"_path"], "foreign frame")
    require(atlas["target_path"][:-1] == scope["structure"]["parent_path"][:-1],
            "different structural placement")
    require(type(transform["scale"]) in (float, int) and transform["scale"] == 1, "native mm only")
    for matrix in (transform["matrix"], transform["inverse"]):
        require(len(matrix) == 3 and all(vector(r, 3) for r in matrix), "invalid registration matrix")
    rows = []
    for group in ("fit", "holdout"):
        for w in witness[group]:
            vector([w["residual_target_mm"],w["reverse_error_mm"]],2)
            row = dict(group=group, forward_mm=w["residual_target_mm"], reverse_mm=w["reverse_error_mm"])
            for side in ("source", "target"):
                p = w[side]
                require(text(p["native_handle"]) and text(w["signature"]), "incomplete controls")
                row[side] = dict(handle=handle(p["native_handle"]), signature=w["signature"], xy=vector(p["xy"], 2))
            rows.append(row)
    require(len({r["source"]["signature"] for r in rows}) == len(rows), "reused control signature")
    limit = transform["holdout_max_mm"]
    vector([limit], 1)
    domain = verified_hull(dict(transform, rows=rows, common_projected_hull=transform["holdout_hull"]), limit)
    return domain, transform


def footprints(atlas, inverse):
    """Target frame observations are translation-only local mm rings, mapped into survey WCS."""
    require(atlas["unit"] == "mm" and text(atlas["frame_locator"]), "unknown structural frame or unit")
    origin = xy(vector(atlas["origin_mm"], 2))

    def project(point):
        x, y = (a+b for a, b in zip(origin, xy(vector(point, 2))))
        return tuple(u*x + v*y + t for u, v, t in (map(Fraction, r) for r in inverse[:2]))

    result, seen = {}, set()
    for cell in atlas["zones"]:
        name, kind = cell["id"], cell["kind"]
        fields = {"id","kind","locator","vertices"}
        if kind == "slab":
            fields.update(("tops","exclude","thickness_mm"))
        require(set(cell) <= fields, "conflicting region context")
        require(text(name) and name != "@window" and name not in result and text(cell["locator"]) and
                cell["locator"] not in seen, "duplicate or unbound observation")
        seen.add(cell["locator"])
        require(kind in ("slab", "downstand", "interface", "unknown", "void"), "unknown area type")
        vertices = ring([project(p) for p in cell["vertices"]])
        require(kind in ("slab", "void") or len(vertices) == 4, "need two finite bearing faces")
        result[name] = vertices
    zones = {z["id"]:z for z in atlas["zones"]}
    for name, z in zones.items():
        cutouts = z.get("exclude", [])
        require(isinstance(cutouts, list) and len(set(cutouts)) == len(cutouts) and all(
            z["kind"] == "slab" and other != name and zones[other]["kind"] == "slab"
            and not zones[other].get("exclude") for other in cutouts), "unbound inset")
    return zones, result


def handle(value):
    require(text(value), "invalid native handle")
    value = value.upper()
    return (value.lstrip("0") or "0") if all(c in "0123456789ABCDEF" for c in value) else value


def read_inputs(catalog, digest, identity):
    path = Path(catalog).resolve()
    req = load(path.parent, dict(path=path.name, sha256=digest))
    project, atlas, case = (load(path.parent, req[k]) for k in ("manifest", "atlas", "case"))
    scope = req["scope"]
    require(all(type(d["version"]) is int and d["version"] == 1 for d in (req,project,atlas,case))
            and scope == case["scope"] == atlas["scope"] and identity == case["identity"]
            and req["manifest"]["sha256"] == atlas["manifest_sha256"]
            and req["atlas"]["sha256"] == case["atlas_sha256"], "unbound request")
    require(all(text(scope[k]) for k in ("building","revision","floor","dwelling","datum","slab_level"))
            and scope["floor"] in project["dwellings"][scope["dwelling"]]["floors"], "unknown dwelling")
    require(set(case) == {"version","scope","identity","scenario","basis","mode","risks","holds",
                          "native_sha256","atlas_sha256","ledger_complete","components"},
            "conflicting path context")
    require(set(atlas) <= {"version","scope","unit","structure","origin_mm","frame_locator",
                           "source_path","target_path","zones","manifest_sha256","extraction"},
            "conflicting atlas context")
    drawing = project["drawing"]
    sid = scope["structure"]
    require(sid["space"] == "ModelSpace" and text(sid["revision"]) and text(sid["drawing_id"])
            and isinstance(sid["parent_path"],list) and sid["parent_path"] and all(map(text,sid["parent_path"]))
            and sid["snapshot"] == atlas["structure"]["sha256"], "invalid structural identity")
    load_evidence((path.parent / req["atlas"]["path"]).parent, atlas["structure"], binary=True)
    base = (path.parent / req["manifest"]["path"]).parent
    src = project["sources"]
    native = load(base, src["survey"])
    context = {k:drawing[k] for k in ("project_id","drawing_id","snapshot","space","parent_path")}
    require(drawing["building"] == scope["building"] and drawing["revision"] == scope["revision"]
            and context == scope["identity"] and context["space"] == "ModelSpace"
            and context["parent_path"] == [] and text(context["project_id"]) and text(context["drawing_id"])
            and context["snapshot"] == src["dwg"]["sha256"], "invalid electrical identity")
    for k in ("unit","building","revision"):
        require(native.get(k,drawing[k]) == drawing[k], "survey drawing mismatch")
    load_evidence(base, src["dwg"], binary=True)
    for ref in project.get("survey_sources", []):
        load_evidence(base, ref, binary=True)
    frame_binding(native, context, drawing)
    window = project["dwellings"][scope["dwelling"]]["locator"]["window"]
    x,y,u,v = vector(window,4)
    require(x < u and y < v, "invalid dwelling window")
    if "window" in native:
        a,b,c,d = vector(native["window"],4)
        require(a <= x < u <= c and b <= y < v <= d, "dwelling beyond survey scope")
    records = native["all_wire_edges"] + native.get("device_instances",[])
    require({r["owner"] for r in records} == {identity["owner"]} and
            len({handle(r["h"]) for r in records}) == len(records), "duplicate entity or owner conflict")
    for parent in [native["frame"], *native.get("device_instances",[])]:
        require(all(handle(r["h"]) != handle(identity["handle"]) for r in
                    [parent, *parent.get("at",[]), *parent.get("att",[])] if "h" in r),
                "route occupied by frame, symbol or attribute")
    matches = [r for r in native["all_wire_edges"] if handle(r["h"]) == handle(identity["handle"])]
    require(len(matches) == 1, "missing or duplicate native observation")
    line = matches[0]
    require(all(line.get(k,drawing[k]) == drawing[k] for k in ("unit","building","revision")),
            "inconsistent native frame")
    require(identity == dict(context, handle=line["h"], owner=line["owner"]) and text(line["owner"])
            and all(line.get(k,v) == v for k,v in context.items()) and
            key_of(line) == case["native_sha256"], "wrong route or instance")
    require(case["mode"] in ("along_slab","projection") and text(case["scenario"]) and text(case["basis"])
            and all(isinstance(case[k],list) and all(map(text,case[k])) for k in ("risks","holds"))
            and type(case["ledger_complete"]) is bool and isinstance(case["components"],list),
            "missing applicability or vertical inventory")
    if "extraction" in atlas:
        extraction = load((path.parent / req["atlas"]["path"]).parent, atlas["extraction"])
        require(extraction["scope"] == scope, "foreign extraction")
        for ref in extraction["source_files"]:
            load_evidence(base, ref, binary=True)
    domain, transform = registration(base, project, scope, atlas)
    zones, polygons = footprints(atlas, transform["inverse"])
    sources = dict(catalog_sha256=digest, manifest=req["manifest"]["sha256"],
                   atlas=req["atlas"]["sha256"], case=req["case"]["sha256"], native=key_of(line),
                   survey=src["survey"]["sha256"], registration=src["spatial"]["sha256"],
                   frame=atlas["frame_locator"], window=window, extraction=atlas.get("extraction",{}).get("sha256"), source_path=atlas["source_path"],
                   target_path=atlas["target_path"], max_residual_mm=transform["holdout_max_mm"])
    return scope, line, case, zones, polygons, domain, sources
