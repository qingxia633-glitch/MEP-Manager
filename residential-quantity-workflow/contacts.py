"""Finite 3D contact with native symbol LINEs, POINTs, CIRCLEs and finite polyline arcs.

The caller binds the survey to its drawing/snapshot and scopes the resulting
observations. Geometry is expressed in the source drawing units. A positive
observation proves no terminal assignment, electrical continuity or quantity.
"""
import importlib.util
import math
from collections import Counter
from fractions import Fraction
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


def circle_geometry(member, transforms):
    """Map a verified XY circle to WCS only when the chain preserves its shape."""
    normal = vector(member.get("n"))
    if normal != [0, 0, 1]:
        raise ValueError("unsupported_circle_plane")
    center = vector(member.get("p"))
    radius = member.get("radius")
    if isinstance(radius, bool) or not isinstance(radius, (int, float)) or not math.isfinite(radius) or radius <= 0:
        raise ValueError("invalid_circle_radius")
    scales = [t["scale"] for t in transforms]
    if any(abs(sx) != abs(sy) for sx, sy, sz in scales):
        raise ValueError("nonuniform_circle_scale")
    wcs_radius = radius * math.prod(abs(sx) for sx, sy, sz in scales)
    if not math.isfinite(wcs_radius) or wcs_radius <= 0:
        raise ValueError("invalid_wcs_circle_radius")
    return dict(local_center=center, local_radius=radius, normal=normal,
                wcs_center=vector(_geometry._transform(center, transforms)), wcs_radius=wcs_radius)


def circle_distance(endpoint, circle):
    center = circle["wcs_center"]
    radial_gap = math.dist(endpoint[:2], center[:2]) - circle["wcs_radius"]
    return math.hypot(radial_gap, endpoint[2] - center[2])


POLYLINE_MODE_FIELDS = ("flags", "smooth_surface_type", "vertex_flags")


def check_polyline_mode(member):
    """Only simple planar vertex chains have independently usable bulges (DXF 70/75)."""
    legacy = member["t"] == "POLYLINE"
    if legacy and member.get("type") != "Polyline2D":
        raise ValueError("unsupported_polyline_type")
    if not legacy and member.get("type", "LwPolyline") != "LwPolyline":
        raise ValueError("inconsistent_lightweight_polyline_type")
    if legacy or "flags" in member:
        flags = member.get("flags")
        if (type(flags) is not int or flags & ~129 or bool(flags & 1) != member.get("closed")):
            raise ValueError("unsupported_or_missing_polyline_flags")
    if legacy:
        smooth = member.get("smooth_surface_type")
        vertices = member.get("vertex_flags")
        if (type(smooth) is not int or smooth != 0 or not isinstance(vertices, list)
                or len(vertices) != len(member["v"]) or any(type(v) is not int or v != 0 for v in vertices)):
            raise ValueError("unverified_simple_polyline_vertices")


def arc_wcs_point(point, steps):
    # Carry loss of coordinate resolution through the chain, including large
    # intermediate translations that a later INSERT might cancel.
    uncertainty = 0.
    for step in reversed(steps):
        span = sum(abs((x-b)*k) for x,b,k in zip(point, step["base"], step["scale"]))
        magnitude = span + max(map(abs, step["insertion"]))
        point = vector(_geometry._transform(point, [step]))
        uncertainty = uncertainty * max(map(abs, step["scale"])) + 8 * math.ulp(magnitude)
    if uncertainty > CONTACT_EPSILON:
        raise ValueError("insufficient_polyline_transform_precision")
    return point, uncertainty


def polyline_arcs(member, steps):
    """Read the two native 2D vertex encodings; the starting vertex owns the bulge."""
    kind = member["t"]
    legacy = kind == "POLYLINE"
    check_polyline_mode(member)
    if vector(member["n"]) != [0, 0, 1] or type(member.get("closed")) is not bool:
        raise ValueError("unverified_polyline_plane_or_closure")
    vertices = member["v"]
    if not isinstance(vertices, list) or len(vertices) < 2:
        raise ValueError("incomplete_polyline_vertices")
    elevation = member["z"]
    if type(elevation) not in (int, float) or not math.isfinite(elevation):
        raise ValueError("invalid_polyline_elevation")
    points, bulges = [], []
    for vertex in vertices:
        if (not isinstance(vertex, (list, tuple)) or len(vertex) != (4 if legacy else 3)
                or not all(type(x) in (int, float) and math.isfinite(x) for x in vertex)
                or legacy and vertex[2] != elevation):
            raise ValueError("invalid_polyline_vertex")
        points.append([vertex[0], vertex[1], elevation])
        bulges.append(vertex[-1])
    # Every XY transform must preserve circular arcs. Carry handedness through every insert.
    reflected = sum((s["scale"][0] < 0) != (s["scale"][1] < 0) for s in steps) % 2
    for i in range(len(points) if member["closed"] else len(points)-1):
        if not bulges[i]:
            continue
        j = (i+1) % len(points)
        if any(abs(s["scale"][0]) != abs(s["scale"][1]) for s in steps):
            raise ValueError("nonuniform_polyline_arc_scale")
        transformed = [arc_wcs_point(points[k], steps) for k in (i, j)]
        wcs = [p for p, _ in transformed]
        # For fixed bulge and parameter, a point on the arc is a complex
        # linear combination of the two endpoints. Each coefficient's modulus
        # is the corresponding partial chord divided by the full chord.
        # This is at most 1 on a minor arc, and at most 2R/chord on a major arc.
        b = abs(bulges[i])
        amplification = 1 if b <= 1 else (b + 1/b)/2
        error_bound = sum(error for _,error in transformed) * amplification
        yield dict(native_type=kind, native_mode={k: member[k] for k in POLYLINE_MODE_FIELDS if k in member},
                   vertex_indices=[i, j], closed=member["closed"],
                   local=[points[i], points[j]], bulge=bulges[i], wcs=wcs,
                   transform_error_bound=error_bound,
                   wcs_bulge=-bulges[i] if reflected else bulges[i])


def arc_contact(point, segment):
    """Nearest point on the finite WCS arc, including both end caps and Z."""
    from interval_geometry import cross, decimal, dot, sub

    p = tuple(map(Fraction, point))
    radial = sub(p[:2], segment.center)
    r2 = dot(radial, radial)
    start, end = (sub(v[:2], segment.center) for v in (segment.a, segment.b))
    sign = 1 if segment.sweep > 0 else -1
    left = sign * cross(start, radial) >= 0
    right = sign * cross(radial, end) >= 0
    # The half-plane predicates are exact. atan2 only annotates the parameter.
    minor = sign * cross(start, end) >= 0
    inside = (left and right) if minor else (left or right)
    if r2 and inside:
        u = max(0, min(1, segment.arc_parameter(p[:2])))
        radius = decimal(segment.radius2).sqrt()
        norm = decimal(r2).sqrt()
        # Rationalize the radial gap before rounding, including very shallow arcs.
        gap = decimal(r2 - segment.radius2) / (norm + radius)
        nearest = [float(decimal(x) - gap * decimal(d)/norm) for x, d in zip(p, radial)]
        nearest.append(float(segment.a[2]))
        return math.hypot(float(gap), float(p[2]-segment.a[2])), float(u), nearest
    ends = [(math.dist(point, end), t, list(map(float, end)))
            for t, end in ((0, segment.a), (1, segment.b))]
    return min(ends, key=lambda item: item[0])


def symbol_geometry(device, definitions, limitations, *, discover_arcs=True):
    primitives = []
    root_path = [device["h"]]

    def issue(path, reason):
        limitations.append({"path": path, "reason": reason})

    def visit(instance, path, chain, ancestors, visibility_known):
        if instance.get("hidden"):
            issue(path, "hidden_instance")
            return
        visibility_known = visibility_known and instance.get("hidden") is False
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
                visit(member, member_path, steps, ancestors | {definition["h"]}, visibility_known)
                continue
            if kind in ("POLYLINE", "LWPOLYLINE") and discover_arcs:
                try:
                    if not visibility_known or member.get("hidden") is not False:
                        raise ValueError("polyline_visibility_unverified")
                    arcs = list(polyline_arcs(member, steps))
                    for arc in arcs:
                        primitives.append(("POLYLINE_ARC", dict(arc, member_path=member_path,
                            definition=definition["h"], transforms=steps, visibility="reported")))
                except (KeyError, ValueError, TypeError, OverflowError) as exc:
                    issue(member_path, str(exc))
                continue
            if kind not in ("LINE", "POINT", "CIRCLE"):
                continue
            try:
                if kind == "CIRCLE":
                    if not visibility_known or member.get("hidden") is not False:
                        raise ValueError("circle_visibility_unverified")
                    circle = circle_geometry(member, steps)
                    primitives.append((kind, dict(circle, member_path=member_path, definition=definition["h"],
                                                  transforms=steps, visibility="reported")))
                    continue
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
        visit(device, root_path, [], set(), True)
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


def endpoint_contacts(routes, devices, definitions, *, discover_arcs=True):
    """Return all observable finite native contacts, grouped by edge end and device."""
    result = {}
    limitations = []
    by_device = {}
    for device in sorted(devices, key=lambda item: item["h"]):
        h = device["h"]
        if h in by_device:
            raise ValueError("duplicate_device_identity")
        prepared = []
        for kind, witness in symbol_geometry(device, definitions, limitations, discover_arcs=discover_arcs):
            segment = None
            if kind == "POLYLINE_ARC":
                from interval_geometry import Segment
                try:
                    a, b = [tuple(map(Fraction, p)) for p in witness["wcs"]]
                    segment = Segment(a, b, Fraction(witness["wcs_bulge"]))
                except (ValueError, ArithmeticError) as exc:
                    limitations.append({"path": witness["member_path"], "vertices": witness["vertex_indices"],
                                        "reason": str(exc)})
                    continue
            prepared.append((kind, witness, segment))
        by_device[h] = prepared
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
                for kind, witness, segment in members:
                    if kind == "CIRCLE":
                        distance, parameter = circle_distance(endpoint, witness), None
                    elif segment is not None:
                        try:
                            distance, parameter, nearest = arc_contact(endpoint, segment)
                        except (ValueError, ArithmeticError) as exc:
                            limitations.append(dict(path=witness["member_path"], vertices=witness["vertex_indices"],
                                                    edge=handle, reason=str(exc)))
                            continue
                        error = witness["transform_error_bound"] + math.ulp(distance)
                        if distance - error <= CONTACT_EPSILON < distance + error:
                            limitations.append(dict(path=witness["member_path"], vertices=witness["vertex_indices"],
                                                    edge=handle, endpoint=endpoint, residual=distance,
                                                    error_bound=error, reason="polyline_contact_threshold_unresolved"))
                            continue
                    else:
                        distance, parameter = residual(endpoint, witness["wcs"])
                    if distance <= CONTACT_EPSILON:
                        hits = row["devices"].setdefault(device_handle, {"line_members": [], "point_members": []})
                        key = {"LINE": "line_members", "POINT": "point_members", "CIRCLE": "circle_members",
                               "POLYLINE_ARC": "arc_members"}[kind]
                        evidence = dict(witness, endpoint=endpoint, residual=distance, parameter=parameter)
                        if segment is not None:
                            evidence.update(wcs_contact=nearest, signed_sweep=segment.sweep,
                                            verification="native_finite_arc_3d_distance")
                        hits.setdefault(key, []).append(evidence)
            if row["devices"]:
                row["status"] = "observed" if len(row["devices"]) == 1 else "competing"
    return {"edges": result, "limitations": limitations, "tolerance_drawing_units": CONTACT_EPSILON,
            "scope": "observed_native_symbol_geometry", "physical_ports": None}
