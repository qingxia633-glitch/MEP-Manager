"""Finite 3D contact with native symbol LINEs and POINTs in a verified survey.

The caller binds the survey to its drawing/snapshot and scopes the resulting
observations. Geometry is expressed in the source drawing units. A positive
observation proves no terminal assignment, electrical continuity or quantity.
"""
import importlib.util
import math
from collections import Counter
from pathlib import Path


# Same child-to-parent transform used by Geometry Connection and NativeFrame.
# Other modules in this repository are also named resolver.
_path = Path(__file__).resolve().parents[1] / "geometry-connection" / "resolver.py"
_spec = importlib.util.spec_from_file_location("residential_geometry_connection", _path)
_geometry = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_geometry)

CONTACT_EPSILON = 1e-6
MAX_DEPTH = 16


def vector(value):
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, (tuple, list)) or len(value) != 3:
        raise ValueError("missing_xyz")
    if any(isinstance(v, bool) for v in value):
        raise ValueError("invalid_xyz")
    result = [float(v) for v in value]
    if not all(math.isfinite(v) for v in result):
        raise ValueError("nonfinite_xyz")
    return result


def insert_transform(instance, definition):
    scale = vector(instance.get("s"))
    normal = vector(instance.get("n", instance.get("norm")))
    rotation = float(instance["r"])
    if normal != [0, 0, 1] or 0 in scale or not math.isfinite(rotation):
        raise ValueError("unsupported_insert_transform")
    if instance.get("array") or instance.get("dynamic") or definition.get("dynamic"):
        raise ValueError("unresolved_instance_state")
    if instance.get("base") is not None and vector(instance["base"]) != vector(definition.get("base")):
        raise ValueError("block_base_mismatch")
    return dict(handle=instance["h"], definition=definition["h"],
                insertion=vector(instance.get("p")), scale=scale, rotation=rotation,
                normal=normal, base=vector(definition.get("base")))


def symbol_geometry(device, definitions, limitations):
    primitives = []
    root_path = [device["h"]]

    def issue(path, reason):
        limitations.append({"path": path, "reason": reason})

    def visit(instance, path, chain, ancestors):
        if instance.get("hidden"):
            issue(path, "hidden_instance")
            return
        name = instance.get("name")
        definition = definitions.get(name)
        if not definition or not definition.get("h") or instance.get("btr") != definition["h"]:
            issue(path, "definition_missing_or_mismatched")
            return
        if definition.get("name", name) != name or definition.get("conflicting"):
            issue(path, "conflicting_definition")
            return
        if definition["h"] in ancestors or len(chain) >= MAX_DEPTH:
            issue(path, "cyclic_or_deep_block")
            return
        try:
            steps = chain + [insert_transform(instance, definition)]
        except (KeyError, ValueError, TypeError, OverflowError) as exc:
            issue(path, str(exc))
            return
        members = definition.get("members")
        if not isinstance(members, list):
            issue(path, "missing_members")
            return
        if definition.get("complete") is False:
            issue(path, "partial_definition")
        counts = Counter(m.get("h") for m in members)
        for member in members:
            handle = member.get("h")
            member_path = path + [handle]
            if not handle or counts[handle] != 1 or member.get("owner") != definition["h"]:
                issue(member_path, "ambiguous_member_identity")
                continue
            if member.get("hidden"):
                issue(member_path, "hidden_member")
                continue
            kind = member.get("t")
            if kind == "INSERT":
                visit(member, member_path, steps, ancestors | {definition["h"]})
                continue
            if kind not in ("LINE", "POINT"):
                continue
            try:
                if "n" in member and vector(member["n"]) != [0, 0, 1]:
                    raise ValueError("unsupported_member_normal")
                local = [vector(member["p"])] if kind == "POINT" else [vector(p) for p in member["v"]]
                if kind == "LINE" and (len(local) != 2 or local[0] == local[1]):
                    raise ValueError("degenerate_or_incomplete_line")
                wcs = [vector(_geometry._transform(p, steps)) for p in local]
                if kind == "LINE" and wcs[0] == wcs[1]:
                    raise ValueError("degenerate_wcs_line")
                primitives.append((kind, dict(member_path=member_path, definition=definition["h"],
                    local=local, wcs=wcs, transforms=steps,
                    visibility="top_flag_unreported" if "hidden" not in device else "reported")))
            except (KeyError, ValueError, TypeError, OverflowError) as exc:
                issue(member_path, str(exc))

    if device.get("parent_path"):
        issue(root_path, "missing_ancestor_transform")
    else:
        visit(device, root_path, [], set())
    return primitives


def residual(point, geometry):
    if len(geometry) == 1:
        return math.dist(point, geometry[0]), None
    start, end = geometry
    delta = [b - a for a, b in zip(start, end)]
    length = math.hypot(*delta)
    unit = [d / length for d in delta]
    along = max(0.0, min(length, math.fsum((p-a)*u for p, a, u in zip(point, start, unit))))
    nearest = [a + along*u for a, u in zip(start, unit)]
    return math.dist(point, nearest), along / length


def endpoint_contacts(routes, devices, definitions):
    """Return all observable finite native contacts, grouped by edge end and device."""
    result = {}
    limitations = []
    by_device = {}
    for device in sorted(devices, key=lambda item: item["h"]):
        h = device["h"]
        if h in by_device:
            raise ValueError("duplicate_device_identity")
        by_device[h] = symbol_geometry(device, definitions, limitations)
    for edge in routes:
        handle = edge["h"]
        if handle in result:
            raise ValueError("duplicate_edge_identity")
        ends = [{"status": "not_observed", "devices": {}} for _ in range(2)]
        result[handle] = ends
        if (edge.get("t") not in ("LINE", "LWPOLYLINE", "POLYLINE") or edge.get("closed")
                or edge.get("hidden") or edge.get("parent_path")):
            limitations.append({"path": [handle], "reason": "unavailable_native_edge_ends"})
            continue
        try:
            if "n" in edge and vector(edge["n"]) != [0, 0, 1]:
                raise ValueError("unsupported_source_normal")
            vertices = edge["v"]
            if len(vertices) < 2:
                raise ValueError("missing_native_line_endpoints")
            endpoints = [vector(vertices[0]), vector(vertices[-1])]
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            limitations.append({"path": [handle], "reason": str(exc)})
            continue
        for endpoint, row in zip(endpoints, ends):
            for device_handle, members in by_device.items():
                for kind, witness in members:
                    distance, parameter = residual(endpoint, witness["wcs"])
                    if distance <= CONTACT_EPSILON:
                        hits = row["devices"].setdefault(device_handle, {"line_members": [], "point_members": []})
                        key = "line_members" if kind == "LINE" else "point_members"
                        hits[key].append(dict(witness, endpoint=endpoint, residual=distance, parameter=parameter))
            if row["devices"]:
                row["status"] = "observed" if len(row["devices"]) == 1 else "competing"
    return {"edges": result, "limitations": limitations, "tolerance_drawing_units": CONTACT_EPSILON,
            "scope": "observed_native_LINE_or_POINT_geometry", "physical_ports": None}
