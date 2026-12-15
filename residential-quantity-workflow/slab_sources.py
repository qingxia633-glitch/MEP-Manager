"""Verify the independently pinned, read-only inputs to the slab component query."""
import hashlib
import json
import math
from fractions import Fraction
from pathlib import Path

from branch_purpose import _handle, _primary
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


def registration(base, manifest, scope, atlas, registry):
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
    electrical = manifest["drawing"]
    structural = dict(electrical, drawing_id=scope["structure"]["drawing_id"],
                      revision=scope["structure"]["revision"], snapshot=scope["structure"]["snapshot"])
    target = registry if electrical["snapshot"] == structural["snapshot"] else ({},{},None,{})
    controls = {"source":manifest, "target":dict(drawing=structural, sources={"dwg":atlas["structure"]})}
    for side in ("source", "target"):
        path = handles(atlas[side+"_path"])
        require(path and path == handles(witness[side+"_instance_path"]) == handles(transform[side+"_path"]),
                "foreign frame")
    require(handles(atlas["target_path"])[:-1] == handles(scope["structure"]["parent_path"])[:-1],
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
                path = handles(atlas[side+"_path"])
                native_context(p, controls[side], path)
                h = control_handle(p, path, registry if side == "source" else target)
                require(text(p["native_handle"]) and text(w["signature"]), "incomplete controls")
                row[side] = dict(handle=h, signature=w["signature"], xy=vector(p["xy"], 2))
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
    # PR #50 also accepts symbolic evidence IDs. Here only native DWG handles apply.
    require(text(value) and all(c in "0123456789abcdefABCDEF" for c in value)
            and 0 < len(value.lstrip("0")) <= 16, "invalid native handle")
    return _handle(value)


def handles(path):
    require(isinstance(path, list), "invalid native instance path")
    return [handle(h) for h in path]


def native_context(item, project, path):
    drawing = project["drawing"]
    require(isinstance(item, dict) and _primary(item, project)
            and all(item.get(key, drawing[field]) == drawing[field] for key, field in (
                ("unit","unit"), ("project","project_id"), ("sheet","drawing_id"),
                ("dwg_sha256","snapshot")))
            and handles(item.get("parent_path", path)) == path, "foreign native context")


def placement(path, registry, owner=None):
    """All observations under one INSERT must agree on the owning block record."""
    roles, objects, model, blocks = registry
    require(len(path) == len(set(path)), "repeated native placement")
    parent = model
    for i, h in enumerate(path):
        require(roles.setdefault(h, "insert") == "insert", "conflicting native path")
        record = objects.get(h, {})
        if record and (parent is not None or i):
            require(record["owner"] != model if i else record["owner"] == model,
                    "wrong native placement space")
            if parent is not None:
                require(record["owner"] == parent, "wrong native placement owner")
        parent = record.get("btr", blocks.get(h))
    if owner is not None:
        require(owner not in path and roles.setdefault(owner, "definition") == "definition"
                and (parent is None or parent == owner), "invalid native placement owner")
        blocks[path[-1]] = owner


def control_handle(point, path, registry):
    roles, objects, model, _ = registry
    h = handle(point["native_handle"])
    require(h not in path and all(handle(point.get(k, h)) == h for k in ("h","handle")),
            "conflicting native control handle")
    # References alone do not declare entities. Check known roles and instance membership.
    record = objects.get(h, {})
    role = roles.setdefault(h, "control")
    require(role in ("control","space","member","insert","unsupported")
            and (not record or record.get("owner") != model), "incompatible native control role")
    owner = record.get("owner")
    if role == "space":
        # Older controls give only a handle and coordinates, without an entity declaration.
        require(not {"owner","t","type"}.intersection(point), "native space is not a control entity")
    if "owner" in point:
        explicit = handle(point["owner"])
        require(h != explicit and (owner is None or owner == explicit), "invalid native control owner")
        owner = explicit
    placement(path, registry, owner)
    return h


def native_objects(survey, project, identity):
    """One pinned electrical database. Reserve roles for references, declare objects once."""
    definitions = survey.get("geometry_definitions", {})
    model = handle(identity["owner"])
    roles, objects = {model:"space"}, {}

    def reference(value, role):
        h = handle(value)
        require(roles.setdefault(h, role) == role, "conflicting native reference")
        return h

    def normalized(item, path):
        native_context(item, project, path)
        result = dict(item)
        for field in ("h", "owner", "btr"):
            if field in item:
                result[field] = handle(item[field])
        for alias in ("handle", "native_handle"):
            if alias in item:
                require(handle(item[alias]) == result.get("h"), "conflicting native handle")
                result[alias] = result["h"]
        for key in ("at", "att"):
            if key in item:
                require(isinstance(item[key], list) and all(isinstance(a, dict) and
                        not {"at","att","btr"}.intersection(a) for a in item[key]),
                        "invalid native attributes")
                result[key] = [normalized(a, path) for a in item[key]]
        return result

    def declare(item, role, owner, path, projection=False):
        item = normalized(item, path)
        h = reference(item.get("h"), role)
        if role == "insert":
            require(item.get("t", "INSERT") == "INSERT", "invalid native instance")
            if item.get("name") in definitions:
                require(item.get("btr") == handle(definitions[item["name"]]["h"]),
                        "conflicting native block definition")
        if owner is not None:
            require(handle(item.get("owner")) == owner and h != owner, "wrong native owner")
        elif "owner" in item:
            require(handle(item["owner"]) != h, "self-owned native object")
        if "btr" in item:
            require(role in ("insert", "frame") and reference(item["btr"], "definition") != owner,
                    "invalid native block reference")
        if h in objects:
            # Capture may repeat an INSERT along the control path without its XDATA.
            actual = objects[h]
            require(projection and (item == actual or item == {k:v for k,v in actual.items() if k != "xd"}),
                    "duplicate or divergent native object")
            return h
        objects[h] = item
        for key in ("at", "att"):
            for attr in item.get(key, []):
                if role == "frame" and key == "att" and "h" not in attr:
                    # Tag-only frame bindings have no independent handle to reserve.
                    require(handle(attr.get("owner")) == h, "wrong native frame attribute owner")
                else:
                    declare(attr, "attribute", h, path)
        return h

    native_context(survey, project, [])
    frame = survey["frame"]
    frame_id = declare(frame, "frame", model if "owner" in frame else None, [])
    for edge in survey["all_wire_edges"]:
        declare(edge, "edge", model, [])
    for device in survey.get("device_instances", []):
        declare(device, "insert", model, [])
    for name, definition in definitions.items():
        require(definition.get("name", name) == name, "wrong native definition name")
        btr = declare(definition, "definition", None, [])
        if "owner" in definition:
            reference(definition["owner"], "block_table")
        for item in definition["members"]:
            declare(item, "insert" if item["t"] == "INSERT" else "member", btr, [])

    path, owner = [], model
    chain = ([survey["root_insert"]] if "root_insert" in survey else []) + survey.get("control_transforms", [])
    for item in chain:
        require(owner is not None, "invalid native control chain")
        h = declare(item, "insert", owner, path, projection=True)
        path.append(h)
        owner = handle(item["btr"]) if "btr" in item else None
    labels = handles(survey.get("label_path", path))
    require(not chain or labels == path, "wrong native label path")
    registry = roles, objects, model, {}
    placement(labels, registry)
    for label in survey.get("label_instances", []):
        parent = handle(label.get("owner"))
        if labels:
            placement(labels, registry, parent)
        elif parent != model:
            reference(parent, "definition")
        declare(label, "insert", parent, labels)
    for item in survey.get("limitations", []):
        if any(k in item for k in ("h","handle","native_handle")):
            declare(item, "unsupported", None, [])
            if "owner" in item and handle(item["owner"]) != model:
                reference(item["owner"], "definition")
    return objects[frame_id], registry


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
            and handles(sid["parent_path"])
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
    window = project["dwellings"][scope["dwelling"]]["locator"]["window"]
    x,y,u,v = vector(window,4)
    require(x < u and y < v, "invalid dwelling window")
    if "window" in native:
        a,b,c,d = vector(native["window"],4)
        require(a <= x < u <= c and b <= y < v <= d, "dwelling beyond survey scope")
    frame, registry = native_objects(native, project, identity)
    frame_binding(dict(native, frame=frame), context, drawing)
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
    domain, transform = registration(base, project, scope, atlas, registry)
    zones, polygons = footprints(atlas, transform["inverse"])
    sources = dict(catalog_sha256=digest, manifest=req["manifest"]["sha256"],
                   atlas=req["atlas"]["sha256"], case=req["case"]["sha256"], native=key_of(line),
                   survey=src["survey"]["sha256"], registration=src["spatial"]["sha256"],
                   frame=atlas["frame_locator"], window=window, extraction=atlas.get("extraction",{}).get("sha256"), source_path=atlas["source_path"],
                   target_path=atlas["target_path"], max_residual_mm=transform["holdout_max_mm"])
    return scope, line, case, zones, polygons, domain, sources
