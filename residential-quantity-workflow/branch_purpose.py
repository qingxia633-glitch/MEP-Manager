"""Read-only, source-bound branch purpose candidates. No quantity or graph updates."""
import argparse
import json
import math
from pathlib import Path

from budget import load_evidence
from contacts import endpoint_contacts
from route_intervals import key_of
from workflow_io import frame_binding, write_new


def _identity(scope, item):
    return dict(scope, handle=item["h"], owner=item["owner"])


def _visible(attrs, owner):
    tags, handles, visible = set(), set(), []
    for a in attrs:
        if (not a["h"] or not a["k"] or a["owner"] != owner or a["h"] in handles
                or a["k"] in tags or type(a["flags"]) is not int or not 0 <= a["flags"] <= 15
                or not isinstance(a["v"], str)):
            return None
        tags.add(a["k"])
        handles.add(a["h"])
        if not a["flags"] & 1:
            visible.append([a["k"], a["v"]])
    return sorted(visible)


def _context(item, drawing):
    return all(item.get(k, drawing[k]) == drawing[k]
               for k in ("project_id", "snapshot", "building", "revision", "drawing_id", "space"))


def _legend_integrity(obs, native_handles):
    # Discarding just the duplicated records could turn a conflict into a unique match.
    handles = set(native_handles)
    handles.update(t["h"] for t in obs["texts"])
    for icon in obs["legend"]:
        if not _context(icon, obs["drawing"]) or not _located(icon["label"], obs):
            return False
        for h in (icon["insert"], icon["label"]["h"], *(a["h"] for a in icon["attrs"])):
            if not isinstance(h, str) or not h.strip() or h in handles:
                return False
            handles.add(h)
    return True


def _located(ref, obs):
    return (all(ref.get(k, obs["drawing"][k]) == obs["drawing"][k] for k in
                ("project_id", "snapshot", "building"))
            and ref["revision"] == obs["drawing"]["revision"] and ref["frame"]
            and ref["frame"] == obs["sheets"].get(ref["sheet"])
            and bool(ref["h"]) and bool(ref["text"].strip()))


def _cited(ref, obs, topic, use):
    # Resolve the complete quotation, never a keyword or a caller's match flag.
    entry = obs['topics'].get(key_of(ref))
    return (entry is not None and entry['topic'] == topic and isinstance(entry['uses'], list)
            and all(isinstance(u, str) and u.strip() for u in entry["uses"]) and use in entry['uses']
            and _located(ref, obs)
            and [t for t in obs["texts"] if t["h"] == ref["h"]] == [ref])


def _shape(block):
    """Local XY shape used only for legend screening. Preserve vertex order and bulges."""
    if block["base"] != [0, 0, 0]:
        return None
    shape = []
    for m in block["members"]:
        if m["t"] == "ATTDEF":
            continue
        if (m.get("hidden") is not False or m.get("n", [0,0,1]) != [0,0,1]
                or m.get("z", 0) != 0 or m["owner"] != block["h"]):
            return None
        kind = m["t"]
        values = []
        if kind in ("LINE", "SOLID", "POLYLINE", "LWPOLYLINE"):
            poly = kind in ("POLYLINE", "LWPOLYLINE")
            if poly:
                values.append(int(m["closed"]))
            for i, vertex in enumerate(m["v"]):
                if vertex[2] != 0:
                    return None
                values.extend(vertex[:2])
                if poly:
                    values.append(vertex[3] if kind == "POLYLINE" else m.get("bulges", [0]*len(m["v"]))[i])
        elif kind in ("CIRCLE", "ARC", "POINT"):
            if m["p"][2] != 0:
                return None
            values.extend(m["p"][:2])
            if kind != "POINT":
                values.append(m["radius"])
            if kind == "ARC":
                values.extend(math.degrees(m[k]) for k in ("start","end"))
        else:
            return None
        shape.append([kind, [round(v, 7) for v in values]])
    return sorted(shape)


def _block(instance, path, defs, obs):
    """Resolve only the actual chain hit by the native contour, not the first similar block."""
    attributes = []
    for depth, handle in enumerate(path):
        name = instance["name"]
        block = defs[name]
        if (instance["h"] != handle or instance["t"] != "INSERT" or instance.get("hidden") is not False
                or not instance["owner"] or instance.get("dynamic") or name.upper().startswith("*U") or instance.get("parent_path")
                or block["h"] != instance["btr"] or block.get("name", name) != name
                or block.get("complete") is False or block.get("dynamic") or block.get("conflicting")):
            return None
        extract = obs["symbols"].get(handle)
        if not extract or key_of(block) != extract["definition"]:
            return None
        attrs = extract["attrs"]
        visible = _visible(attrs, handle)
        if (visible is None or [{k:a[k] for k in ("h","owner","k","v")} for a in attrs] != instance["at"]):
            return None
        attributes.extend(attrs)
        if depth == len(path)-1:
            shape = extract["shape"]
            if not shape or _shape(block) != shape:
                return None
            return shape, attributes, visible
        if visible:
            return None  # unmodelled visible override on an enclosing insert
        matches = [m for m in block["members"] if m["h"] == path[depth+1] and m["owner"] == block["h"]]
        if len(matches) != 1:
            return None
        instance = matches[0]


def _observe(device, identity, hits, defs, obs, catalog, valid_legend):
    contour = [w for k, group in hits.items() if k != "point_members" for w in group]
    paths = {tuple(w["member_path"][:-1]) for w in contour}
    out = dict(identity=identity, witnesses=hits, role=None, matches=[], issues=[])
    if len(paths) != 1:
        out["issues"].append("no_unique_contour_definition")
        return out
    path, = paths
    out["path"] = list(path)
    resolved = _block(device, path, defs, obs)
    if not resolved:
        out["issues"].append("unresolved_instance_or_definition")
        return out
    shape, attrs, visible = resolved
    out.update(attributes=attrs, shape_sha256=key_of(shape), same_shape=[], visible=visible)
    if not valid_legend:
        out["issues"].append("invalid_legend_identity")
        return out
    zone = _zone(identity, device, obs, catalog)
    use = zone["use"] if zone else None
    outer = [[a["k"],a["v"]] for a in device["at"] if a["v"].strip()]
    for icon in obs["legend"]:
        label, insert = icon["label"], icon["insert"]
        same = icon["shape"] == shape
        if same:
            out["same_shape"].append(insert)
        glyph = _visible(icon["attrs"], insert)
        if not insert or glyph is None or not icon["shape"]:
            if same:
                out["issues"].append("invalid_legend_attributes")
            continue
        if glyph != visible:
            continue
        meanings = [m for m in catalog["meanings"] if m["label"] == label]
        if not same and not any("alias" in m for m in meanings):
            continue
        if len(meanings) != 1:
            out["issues"].append("legend_meaning_not_unique")
            continue
        meaning, = meanings
        if not same and (not visible or meaning.get("alias_shape") != key_of(shape)
                         or not _cited(meaning["alias"], obs, meaning["role"], use)):
            continue
        if (("spec" in meaning and not _cited(meaning["spec"], obs, "legend_spec", use))
                or not outer or meaning["instance"] not in outer or meaning["visible"] != visible
                or not meaning["role"].strip() or any(not v.strip() for _,v in visible)):
            out["issues"].append("instance_variant_conflict")
            continue
        out["matches"].append(dict(insert=insert, label=label, attributes=icon["attrs"],
                                   geometry_equal=same, interpretation=meaning))
    matches = out["matches"]
    if not matches:
        out["issues"].append("no_bound_legend")
    elif (len({m["insert"] for m in matches}) != len(matches)
          or len({m["label"]["h"] for m in matches}) != len(matches)
          or len({m["interpretation"]["role"] for m in matches}) != 1 or (visible and len(matches) > 1)):
        out["issues"].append("ambiguous_legend")
    if not out["issues"]:
        out["role"] = matches[0]["interpretation"]["role"]
    if len(matches) > 1:
        out["issues"].append("subtype_not_resolved")
    if any(not m["geometry_equal"] for m in matches):
        out["issues"].append("different_shape_detail_alias_only")
    return out


def _zone(identity, device, obs, catalog):
    hits = [(z, m) for z in catalog["zones"] for m in z["members"] if m["identity"] == identity]
    if len(hits) == 1:
        zone, member = hits[0]
        if (member["native"] == key_of(device) and _cited(zone["label"], obs, "area", zone["use"])
                and zone["label"]["text"] == zone["use"] and zone["name"].strip()):
            return {k:zone[k] for k in ("name","label","use")}


def _infer(ends, catalog, obs, missing):
    for side, group in ends.items():
        if len(group) != 1:
            missing.append(side + (":multiple_devices" if group else ":open"))
        for dev in group:
            if not dev["role"]:
                missing.append(side + ":unresolved_device")
            if not dev["zone"]:
                missing.append(side + ":unresolved_local_scope")
    if missing:
        return []
    left, right = [group[0] for group in ends.values()]
    if left["identity"] == right["identity"] or left["zone"] != right["zone"]:
        missing.append("no_distinct_pair_in_one_context")
        return []
    roles = sorted([left["role"], right["role"]])
    found = []
    for rule in catalog["rules"]:
        if rule["use"] != left["zone"]["use"] or sorted(rule["roles"]) != roles:
            continue
        purpose, basis = rule["purpose"], rule["basis"]
        if purpose == "lighting_control" and roles == ["lamp","switch"]:
            required = {"control"}
        elif purpose == "local_bonding" and roles in (["bond_box","socket"], ["lamp","socket"],
                                                      ["bond_box","lamp"]):
            required = {"detail","bond_box", *[r + "_pe" for r in roles if r != "bond_box"]}
        elif purpose == "supply":
            required = {"feed"}
        elif purpose == "other":
            required = {"specific"}
        else:
            missing.append("unsupported_role_rule")
            continue
        if (not required <= basis.keys() or len({q["h"] for q in basis.values()}) != len(basis)
                or not all(_cited(q, obs, k, rule["use"]) for k,q in basis.items())
                or (purpose == "local_bonding" and len({basis[k]["sheet"] for k in required}) != 1)):
            missing.append("inapplicable_or_missing_source:" + purpose)
            continue
        found.append(rule)
    # An explicit counter-indication can qualify a competing hypothesis only.
    if not found or all(rule.get("competition_only") for rule in found):
        missing.append("no_independent_pair_basis")
    return found


def query(path, pin, identity):
    """Only the route identity is a selection. All secondary evidence is independently pinned."""
    path = Path(path)
    catalog = load_evidence(path.parent, dict(path=path.name, sha256=pin))
    manifest = load_evidence(path.parent, catalog["manifest"])
    base = (path.parent / catalog["manifest"]["path"]).parent
    drawing, pins = manifest["drawing"], manifest["sources"]
    scope = {k:drawing[k] for k in ("project_id","drawing_id","snapshot","space","parent_path")}
    obs = load_evidence(path.parent, catalog["observations"])
    if (type(catalog["version"]) is not int or type(manifest["version"]) is not int
            or catalog["version"] != 1 or manifest["version"] != 1 or drawing != catalog["drawing"]
            or drawing != obs["drawing"] or not all(drawing[k] for k in ("project_id","drawing_id","revision"))
            or drawing["parent_path"] != [] or not drawing["space"]
            or pins["dwg"]["sha256"] != drawing["snapshot"]
            or obs["survey_sha256"] != pins["survey"]["sha256"] or not catalog["sources"]):
        raise ValueError("branch context mismatch")
    load_evidence(base, pins["dwg"], binary=True)
    for source in catalog["sources"].values():
        load_evidence(path.parent, source, binary=True)
    survey = load_evidence(base, pins["survey"])
    if type(survey.get("version")) is not int or survey["version"] != 1:
        raise ValueError("unsupported survey context")
    frame_binding(survey, scope, drawing)
    if obs["frame"] != survey["frame"]["h"]:
        raise ValueError("foreign frame context")
    edges = [e for e in survey["all_wire_edges"] if e["h"] == identity["handle"]]
    if (len(edges) != 1 or not edges[0]["owner"] or not edges[0]["h"] or edges[0].get("parent_path")
            or identity != _identity(scope, edges[0])):
        raise ValueError("route identity mismatch")
    edge, = edges
    devices, defs = survey["device_instances"], survey["geometry_definitions"]
    roots = survey["all_wire_edges"] + devices
    members = [m for definition in defs.values() for m in definition["members"]]
    handles = [v["h"] for v in roots + members + list(defs.values())]
    handles.extend(a["h"] for v in devices + members for a in v.get("at", []))
    if (any(not isinstance(h, str) or not h.strip() for h in handles)
            or len(set(handles)) != len(handles)
            or any(r["owner"] != edge["owner"] or not _context(r, drawing) for r in roots)
            or edge.get("hidden") is not False):
        raise ValueError("ambiguous native identity or visibility")
    valid_legend = _legend_integrity(obs, handles)
    by_id = {d["h"]:d for d in devices}
    geometry = endpoint_contacts(edges, devices, defs)
    ends = {}
    for side, row in zip(("start","end"), geometry["edges"][edge["h"]], strict=True):
        group = []
        for handle, hits in row["devices"].items():
            device = by_id[handle]
            ident = _identity(scope, device)
            item = _observe(device, ident, hits, defs, obs, catalog, valid_legend)
            item["zone"] = _zone(ident, device, obs, catalog)
            group.append(item)
        ends[side] = group
    missing = []
    candidates = _infer(ends, catalog, obs, missing)
    alternatives = sorted({c["purpose"] for c in candidates})
    status = ("INSUFFICIENT_EVIDENCE" if missing else
              "AMBIGUOUS" if len(alternatives) > 1 else "SUPPORTED_CANDIDATE")
    return dict(version=1, status=status, identity=identity, ends=ends, layer=edge.get("l"),
                native_fields=edge.get("xd"), limitations=geometry["limitations"],
                candidates=candidates, alternatives=alternatives, missing=missing,
                sources=dict(catalog_sha256=pin, manifest=catalog["manifest"], drawing=drawing,
                             survey=pins["survey"], observations=catalog["observations"], files=catalog["sources"]),
                allowed=["purpose_review"], grants=dict(connection=None, control=None, circuit=None,
                                                       material=None, budget=None, execution=None))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("catalog","identity","output"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        write_new(args.output, query(args.catalog, args.sha256, json.loads(args.identity.read_bytes())))
    except (OSError, KeyError, TypeError, ValueError, IndexError, AttributeError) as error:
        parser.error(str(error))
