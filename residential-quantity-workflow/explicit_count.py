"""Reviewed full-interval drawing counts on straight, same-top switch branches."""
from decimal import Decimal as D
from fractions import Fraction as F
import hashlib
import re

import slab_sources
import slab_transition
from branch_components import center, replay, wall_point
from control_overlap import exclude_wet
from design_budget import exact
from dwelling_inventory import require
from interval_geometry import xy, sub, dot, cross, ring, locate, edges, line_cuts, decimal
from measurement import adjusted
from route_intervals import authority_bytes, key_of
from slab_sources import load, decode
from support_endpoint import field, corroborate
from support_exit import plan_members


def drawing_count(row, line, survey, decision):
    route = row["identity"]
    mark, = row["visible_marks"]
    proof, material = row["count_evidence"], row["native_material"]
    n, raw = decision["count"], proof["raw"]
    require(type(n) is int and type(raw) is int and min(n, raw) > 0 and n != raw
            and decision["production"] is None and decision["identity"] == route
            and route["snapshot"] == survey["snapshot"] and route["handle"] == line["h"]
            and route["owner"] == line["owner"] and line["hidden"] is False
            and decision["scope"] == "full " + line["h"]
            and key_of([decision["mark"], decision["native"], decision["evidence"]])
            == key_of([[mark], line["xd"], proof]), "different drawing count decision")
    h, att = mark["marker"], mark["attrib"]
    marker, = (m for m in survey["device_instances"] if m["h"] == h)
    binding = [dict(code=1000, v="KeyOwnWireId"), dict(code=1005, v=str(int(line["h"],16)))]
    visible = dict(marker=h, attrib=att, value=n, raw=str(n), target=route, interval=[0,1],
                   backlink=[[1001,"KeyOwnWireId"],[1000,"KeyOwnWireId"],[1005,line["h"]]])
    source = dict(marker=h, attrib=att, value=n, target=line["h"], owner=h, raw_binding=binding)
    require(key_of(mark) == key_of(visible)
            and key_of(proof) == key_of(dict(preferred=n, raw=raw, alternative=raw, observed=[n],
                                              basis="native_bound_annotation", marks=[source]))
            and marker["t"] == "INSERT" and marker["hidden"] is False and marker["owner"] == line["owner"]
            and marker["at"] == [dict(owner=h,h=att,k="N",v=str(n))]
            and marker["xd"]["KeyOwnWireId"] == binding, "unbound count annotation")
    a,b = (xy(p[:2]) for p in line["v"])
    v,w = sub(b,a),sub(xy(marker["p"][:2]),a)
    require(marker["p"][2] == line["v"][0][2] and 0 < dot(v,w) < dot(v,v)
            and cross(v,w)**2 <= dot(v,v)*F("1e-6")**2, "annotation outside finite run")
    system = row["system_fields"]
    require(system["model"]["value"] == material["wire_type"] == row["model"]
            and system["section_mm2"]["value"] == row["section_mm2"]
            and material["wire_size"] == f"{raw}x{row['section_mm2']}"
            and all(line["xd"][k] == [dict(code=1000,v=material[name])]
                    for k,name in (("ltype","wire_type"),("lnoar","wire_size"))), "different conductor material")
    return n


def authority(base, review, digest):
    from lighting_control import checked
    scope, spec = review["branch"], review["explicit"]
    seal = key_of([review["manifest"],scope["route"]])
    signed = decode(authority_bytes(base / ("explicit-" + seal + ".json")))
    original = authority_bytes(base / (digest + ".json"))
    require(hashlib.sha256(original).hexdigest() == digest and key_of(decode(original)) == key_of(review)
            and set(spec) == {"references","wet","proof","decision","text","interval","contrary","parallel","splits"}
            and key_of(spec["interval"]) == key_of([0,1])
            and spec["contrary"] == spec["parallel"] == spec["splits"] == [], "unresolved count interval")
    decision = decode(checked(base, spec["decision"]))
    require(checked(base,spec["text"]).decode("utf-8-sig").strip()
            and spec["text"]["sha256"] == decision["text_sha256"]
            and key_of(signed) == key_of(dict(manifest=review["manifest"], branch=scope, review=digest,
                decision=spec["decision"]["sha256"], text=decision["text_sha256"],
                coverage="entire_same_body_ordinary_finish_single_run", exceptions=[])),
            "missing independent count and surface review")
    return decision


def installation(root, project, survey, switch, refs):
    from local_vertical import sourced
    text, handle = refs["mount"]
    spec = project["sources"]["parameters"]
    parameters = load(root,spec)
    pin, = {key_of(r):r for r in parameters["evidence_files"] if r["sha256"] == text["sha256"]}.values()
    source = load((root/spec["path"]).parent,pin)
    key, label, index, *tail = text["path"]
    require(source[key]["sha_before"] == source[key]["sha_after"] == survey["snapshot"]
            and label == "legend"
            and type(index) is int and index >= 0 and tail == ["cells",5,0,"text"]
            and handle["path"] == text["path"][:-1]+["h"] and handle["sha256"] == pin["sha256"],
            "wrong mount locator")
    for ref in refs["mount"]:
        sourced(ref,{pin["sha256"]:source})
    entry = source[key][label][index]
    symbol, = entry["symbol_inserts"]
    cell, = entry["cells"][5]
    member, = (m for m in survey["geometry_definitions"][switch["name"]]["members"] if m["t"]=="INSERT")
    name = member["name"].split("$0$",1)[-1]
    matches = [i for i,row in enumerate(source[key]["legend"])
               for s in row["symbol_inserts"] if s["definition_name"].endswith("$0$"+name)]
    require(matches == [index] and cell["h"] == handle["expected"] and entry["header"]["text"] == "安装方式及安装高度"
            and member["hidden"] is False
            and entry["lower"]["y"] < cell["y"] < entry["upper"]["y"]
            and entry["lower"]["y"] < symbol["p"][1] < entry["upper"]["y"], "unbound switch legend")
    match = re.fullmatch(r"底边距地([0-9]+(?:[.][0-9]+)?)m安装",cell["text"])
    require(match and D(match[1]) > 0, "unconfirmed bottom mounting height")
    return D(match[1])*1000


def near_face(vertices, original, selected, index):
    strip = ring(vertices)
    for pair in (original,selected):
        a,b = (xy(p[:2]) for p in pair)
        require(a != b and locate(a,strip) == "outside"
                and not any(line_cuts(a,b,c,d) for c,d in edges(strip)), "bearing contact or crossing")
    p,q = strip[:2]
    v = sub(q,p)
    w = sub(xy(selected[index][:2]),p)
    s = cross(v,w)
    # A proximity limit for this evidence mode only. Do not turn a gap into contact.
    require(0 < dot(v,w) < dot(v,v) and s*cross(v,sub(strip[3],p)) < 0
            and s*s < dot(v,v)*F("0.00001")**2, "not on the exterior of the reviewed finite face")
    return str(abs(decimal(s))/decimal(dot(v,v)).sqrt())


def section_coverage(strip, switch, coverage, zone):
    """Confirm a clear ordinary slab across both faces at the installation station."""
    a,b,c,d = strip
    v = sub(b,a)
    u = dot(sub(xy(switch[:2]),a),v)/dot(v,v)
    left,right = (tuple(i+(j-i)*u for i,j in zip(p,q)) for p,q in ((a,b),(d,c)))
    zones, polygons, domain = coverage
    require(left != right and all(slab_transition.classify(p,zones,polygons,domain) == ([zone],[],[])
                                  for p in (left,right))
            and not any(line_cuts(left,right,p,q) for poly in [domain,*polygons.values()]
                        for p,q in edges(poly)), "not one continuous slab at the wall")


def checked_clearance(vertices, precise, shift, original, selected, index, coverage, zone):
    # Both independent capture and decimal DXF must establish strict separation.
    for data in (vertices,precise):
        strip = [[F(p[i])+shift[i] for i in range(2)] for p in data]
        gap = near_face(strip,original,selected,index)
        section_coverage(strip,selected[index],coverage,zone)
    return gap


def support(base, ref, slab, datum, pin, transforms, overlay, original, selected, index, coverage):
    from lighting_control import checked
    proof = load(base,pin)
    cat = load(base,ref)
    folder = (base/ref["path"]).parent
    atlas = load(folder,cat["atlas"])
    raw = load((folder/cat["atlas"]["path"]).parent,atlas["extraction"])
    sources = slab["sources"]
    key = key_of([sources["manifest"],slab["scope"]])
    trust = decode(authority_bytes(base/("bearing-"+key+".json")))
    link = trust.pop("level_link")
    require(set(proof) == {"zone","band","faces","size","owner","note","beam","secondary"}
            and trust == dict(atlas=sources["atlas"], extraction=sources["extraction"],
                              beam=proof["beam"]["extract"]["sha256"], drawing=proof["beam"]["dwg"]["sha256"])
            and ref["sha256"] == sources["catalog_sha256"] and cat["atlas"]["sha256"] == sources["atlas"]
            and atlas["extraction"]["sha256"] == sources["extraction"] and raw["transforms"] == transforms,
            "different structural authority")
    # Supplement only the in-memory view from the independently pinned original DXF.
    target = transforms["structure"]
    table = datum["floor_table"]
    instance = raw["scope"]["structure"]["parent_path"][-1]
    size, owner = proof["size"], proof["owner"]
    first, second = proof["faces"]
    extra = plan_members(checked(base,table["derived"]),[first,second,size,owner])
    require(table["snapshot"] == raw["scope"]["structure"]["snapshot"]
            and not set(extra).intersection(raw["plan"])
            and field(extra,owner,2,"BLOCK_RECORD") == field(raw["plan"],instance,2,"INSERT")
            and field(extra,size,330) == owner
            and overlay["registration"]["structure"] == {k:target[k] for k in
                ("matrix","target_path","source_path","holdout_max_mm")}, "foreign beam owner or registration")
    faces, exact_faces = [], []
    for h in (first,second):
        coords = [[field(extra,h,k,"LINE") for k in pair] for pair in ((10,20),(11,21))]
        exact_faces.append([list(map(F,p)) for p in coords])
        points = [list(map(float,p)) for p in coords]
        layer, captured = overlay["support"][h]
        require(layer == field(extra,h,8,"LINE") and layer.endswith("$0$S-BEAM") and captured == points,
                "different bearing capture")
        faces.append(points)
    vertices = faces[0]+faces[1][::-1]
    band = dict(id=proof["band"],kind="downstand",vertices=vertices,locator=key_of([owner,first,second,size]))
    plan = {**raw["plan"],**extra}
    top = corroborate((base/pin["path"]).parent,proof,dict(atlas,zones=atlas["zones"]+[band]),
                      dict(raw,plan=plan),datum,proof["zone"],link)
    matrix = target["matrix"]
    require([r[:2] for r in matrix[:2]] == [[1,0],[0,1]], "non-translation registration")
    shift = tuple(F(field(plan,instance,k,"INSERT"))-F(matrix[i][2]) for i,k in enumerate((10,20)))
    gap = checked_clearance(vertices,exact_faces[0]+exact_faces[1][::-1],shift,
                            original,selected,index,coverage,proof["zone"])
    return proof["zone"], top, gap


def ordinary(paths, zone, top):
    for projection in paths:
        part, = projection["sections"]
        require(set(projection["issues"]) <= {"laying_unconfirmed","ledger_incomplete"}
                and not projection["events"] and not projection["contacts"]
                and not part["issues"] and not part["support"] and part["slabs"] == [zone]
                and part["u"] == ["0","1"] and D(part["top_mm"]) == top,
                "incomplete or changing structural coverage")


def touches(a,b,p,q):
    from contacts import CONTACT_EPSILON
    d = sub(b,a)
    return any(0 <= dot(d,w) <= dot(d,d) and cross(d,w)**2 <= F(str(CONTACT_EPSILON))**2*dot(d,d)
               for w in (sub(p,a),sub(q,a)))


def clear_paths(survey, line, selected):
    """An unselected peer can lie entirely outside the old locator window."""
    from dwelling_inventory import edge_geometry, segment_relation, coordinate, index, marker_bindings
    from slab_sources import handle
    edges_by_id = index(survey["all_wire_edges"])
    marks, invalid, _ = marker_bindings(index(survey["device_instances"]),edges_by_id)
    require(edges_by_id[line["h"]] == line and line["h"] not in invalid
            and len(marks[line["h"]]) == 1, "unresolved full survey marker")
    for h, peer in edges_by_id.items():
        if h == line["h"] or handle(peer["owner"]) != handle(line["owner"]):
            continue
        points, length = edge_geometry(peer)
        require(length is not None, "unsupported peer geometry")
        for pair in (line["v"],selected):
            a,b = map(coordinate,pair)
            for p,q in zip(points,points[1:]):
                kind, shared = segment_relation(a,b,p,q)
                u,v,x,y = (xy(t[:2]) for t in (a,b,p,q))
                require(not kind and not shared and (a[2] != p[2] or
                        not line_cuts(u,v,x,y) and not touches(u,v,x,y) and not touches(x,y,u,v)),
                        "unresolved full survey crossing, tap or overlap")


def prepare(base, path, req, row, result, review, digest, datum, offset):
    decision = authority(base,review,digest)
    spec = review["explicit"]
    refs = spec["references"]
    route = row["identity"]
    cat = load(path.parent,req["catalog"])
    here = (path.parent/req["catalog"]["path"]).parent
    prior, body, _ = replay(path.parent,refs,result,cat,here)
    require(key_of(row) == key_of(prior) and row["full_body"] and not any(row["geometry_competition"].values())
            and row["count"] is row["count_basis"] is row["vertical_sources"] is None
            and not row["vertical_alternatives"] and not row.get("switch_count")
            and "study" not in req and not result["study"], "not an isolated count conflict")
    project = load(here,cat["manifest"])
    root = (here/cat["manifest"]["path"]).parent
    src = project["sources"]
    survey, spatial = (load(root,src[k]) for k in ("survey","spatial"))
    slab_ref = cat["slab"]
    scope,line,case,zones,polys,domain,sources = slab_sources.read_inputs(
        here/slab_ref["path"],slab_ref["sha256"],route)
    require(sources["survey"] == src["survey"]["sha256"] and sources["native"] == result["native_sha256"]
            and sources["registration"] == src["spatial"]["sha256"]
            and sources["manifest"] == cat["manifest"]["sha256"]
            and result["slab"]["sources"] == sources
            and scope["identity"] == {k:route[k] for k in scope["identity"]}
            and case["mode"] == "projection" and not case["components"] and not case["ledger_complete"]
            and not case["holds"] and not line["closed"] and not any(line["bulges"])
            and any(p["sha256"] == spatial["source_spatial"]["sha256"] for p in project["registration_sources"]),
            "foreign or incomplete count projection")
    count = drawing_count(row,line,survey,decision)
    ends = result["ends"]
    index, = (i for i,e in enumerate(ends) if e["kind"]=="light_switch")
    require(ends[index]["identity"] == refs["switch"] and ends[1-index]["identity"] == refs["lamp"]
            and ends[1-index]["kind"] == "ordinary_lamp", "different drawing endpoints")
    def instance(k):
        device, = (d for d in survey["device_instances"] if d["h"] == refs[k]["handle"])
        return device
    switch,lamp = instance("switch"),instance("lamp")
    overlay = load(path.parent,refs["overlay"])
    wall = wall_point(switch,survey,overlay,refs["wall"],spatial)
    lamp_center = center(lamp,survey,refs["lamp_path"])
    points = [switch["p"],lamp_center] if index == 0 else [lamp_center,switch["p"]]
    require(all(p[2] == line["v"][0][2] for p in points), "unresolved 3D endpoint")
    clear_paths(survey,line,points)
    height = installation(root,project,survey,switch,refs)
    # The original locator is retained. Re-run containment and partitioning on
    # both full paths in the pinned acquisition window, without clipping.
    registered = root / src["spatial"]["path"]
    archive = dict(evidence=[dict(path=["architectural_wet_polygons"], expected=spec["wet"])])
    projections = []
    for pair in (line["v"],points):
        exclude_wet(spatial,pair,archive,base=registered.parent,scope=result["scope"])
        horizontal,_ = adjusted(line,pair,body)
        trace = slab_transition._evaluate(scope,dict(line,v=pair),case,zones,polys,domain,
                                          dict(sources,window=survey["window"]),route)
        require(D(trace["horizontal_mm"]) == horizontal,"different complete path")
        projections.append(trace)
    native, selected = projections
    zone, hs, gap = support(base,slab_ref,native,datum,spec["proof"],spatial["bound_transforms"],
                            overlay,line["v"],points,index,(zones,polys,domain))
    ordinary(projections,zone,hs)
    require(set(result["slab"]["issues"]) <= {"outside_window","laying_unconfirmed","ledger_incomplete"}
            and all(datum[k]["datum"] == datum["design"] and datum[k]["scope"] == datum["side"]
                    and datum[k]["basis"] == "design" for k in ("top_fact","finish_fact")),
            "unresolved surface evidence")
    top,finish = (D(datum[k]["evidence"][0]["expected"])*1000 for k in ("top_fact","finish_fact"))
    require(hs+offset == top, "different beam top")
    origin = dict(end=("start","end")[index],device=refs["switch"],sheet=review["datum"],
                  facts=dict(top=datum["top_fact"],finish=datum["finish_fact"]))
    audit = dict(decision=spec["decision"], text=spec["text"], interval=spec["interval"],
                 prior_status=row["classification"], prior_reasons=row["reasons"],
                 background=row["count_evidence"]["raw"], proof=spec["proof"], face_gap_mm=gap,
                 original_window=result["slab"]["sources"]["window"], complete_window=survey["window"],
                 original_issues=result["slab"]["issues"], original_holds=result["holds"])
    result.update(slab=native, holds=[h for h in result["holds"] if h!="outside_window"],
                  count=dict(value=count,basis="direct",evidence=row["count_evidence"],switch_basis=None),
                  study=dict(references=refs,side=datum["side"],vertical_sources=origin,projection=selected,
                             holds=case["holds"],subtotal_holds=[],risks=case["risks"],datum=datum["design"],
                             projection_datum=scope["datum"],horizontal_mm=str(horizontal),wall=wall,lamp_center=lamp_center))
    candidate = dict(row,vertical_sources=origin,count=count,count_basis="direct",explicit_count=audit,
                     horizontal_wire_m=exact(row["horizontal_m"],count))
    return candidate,(datum["design"],top,finish,height,datum["side"])
