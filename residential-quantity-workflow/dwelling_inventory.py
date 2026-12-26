"""Extract a dwelling review inventory from a hash-bound, native ModelSpace survey.

Contract: use a verified rectangular window or an independently paired native
label and panel. No previous assignments, route selections or budgets are read.
Invariant: retain every competing endpoint and unassigned component. Partition
and contact evidence never certify a legal boundary, circuit or physical port.
Failure: invalid source/locator stops the run. Incomplete individual geometry,
annotation conflicts and unsupported contacts remain visible.
Acceptance: markers bind through their INSERT's actual ATTRIB and owner XDATA;
all source vertices are retained, including short and overlapping geometry.
"""
import json
import math
import re
import sys
from collections import defaultdict
from decimal import Decimal as D, localcontext
from itertools import combinations, product
from pathlib import Path

from contacts import CONTACT_EPSILON, circle_distance, circle_geometry, endpoint_contacts, insert_transform, residual

ROOT = Path(__file__).resolve().parents[1]
for folder in ("model-core", "regional-device-inventory"):
    sys.path.insert(0, str(ROOT / folder))
from route_path_gap import aligned, cross, dot, norm, vector, verify_pair
from inventory import relation
from survey import segment_hits

CONTACT_TOL = D(".001")  # route endpoint and finite visual-continuity drawing units (mm)
XDATA_FIELDS = dict(circuit="linenum", wire_type="ltype", wire_size="lnoar",
                    conduit="lmeth", diameter="ldm", laying="linst")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def index(records):
    from branch_purpose import _handle
    identities = set()
    result = {}
    for row in records:
        h = row.get("h")
        key = _handle(h)
        require(key not in identities, "missing_or_duplicate_native_handle")
        identities.add(key)
        result[h] = row
    return dict(sorted(result.items()))


def coordinate(p):
    require(isinstance(p, (list, tuple)) and len(p) == 3, "missing_xyz")
    out = []
    for v in p:
        require(not isinstance(v, bool), "invalid_coordinate")
        n = D.from_float(v) if isinstance(v, float) else D(str(v))
        require(n.is_finite(), "invalid_coordinate")
        out.append(n)
    return tuple(out)


def rectangle(raw):
    require(isinstance(raw, (list, tuple)) and len(raw)==4 and all(math.isfinite(v) for v in raw)
            and raw[0]<raw[2] and raw[1]<raw[3], "invalid_rectangular_window")
    return raw


def attributes(record, tag):
    return [a for a in record.get("at", []) if a.get("k")==tag and a.get("h")
            and a.get("owner")==record["h"] and a.get("v") not in (None,"")]


def device_record(d, definitions, vocabulary, identity):
    tag = vocabulary.get("name_tag", "A")
    direct = attributes(d,tag)
    inherited = []
    definition = definitions.get(d.get("name"))
    if definition and definition["h"]==d.get("btr"):
        for m in definition["members"]:
            if m.get("t")=="INSERT" and m.get("owner")==definition["h"] and not m.get("hidden"):
                inherited.extend(dict(a, parent_path=[d["h"],m["h"]]) for a in attributes(m,tag))
    lookup = vocabulary["device_names"]
    roles = {lookup[a["v"]] for a in direct+inherited if a["v"] in lookup}
    layer = d["l"].split("$0$")[-1]
    if layer not in vocabulary.get("device_layers",[]) and not roles:
        return None
    coordinate(d["p"])
    return dict(handle=d["h"],kind=next(iter(roles)) if len(roles)==1 else "other",
                block=d["name"],layer=d["l"],point=d["p"],texts=[a["v"] for a in direct+inherited],
                identity=dict(identity,handle=d["h"]),role_candidates=sorted(roles),
                evidence=dict(instance_attributes=direct,inherited=inherited,definition=d.get("btr"),
                              parent_path=[], owner=d["owner"]))


def arc_distance(point,center,radius,start,sweep):
    shift=math.atan2(point[1]-center[1],point[0]-center[0])-start
    if (shift*math.copysign(1,sweep))%math.tau<=abs(sweep):
        return abs(math.dist(point,center)-radius)
    return min(math.dist(point,(center[0]+radius*math.cos(t),center[1]+radius*math.sin(t)))
               for t in (start,start+sweep))


def curve_distance(point,a,b,bulge):
    if a==b:
        return math.dist(point,a)
    if not bulge:
        return residual(point,[a,b])[0]
    f=(1-bulge*bulge)/(4*bulge)
    c=((a[0]+b[0])/2-f*(b[1]-a[1]),(a[1]+b[1])/2+f*(b[0]-a[0]))
    return arc_distance(point,c,math.dist(a,c),math.atan2(a[1]-c[1],a[0]-c[0]),4*math.atan(bulge))


def outline_distance(endpoint, member, transforms, *, straight_polyline_only=False):
    # Recheck a recorded perimeter witness. Its scope is a planar, uniformly
    # scaled XY section. This also handles reflections in either local axis.
    if member["t"] == "CIRCLE":
        try:
            return circle_distance(endpoint, circle_geometry(member, transforms))
        except (KeyError, TypeError, ValueError, OverflowError):
            return math.inf
    p=endpoint
    scale=1.
    for tr in transforms:
        sx,sy,sz=tr["scale"]
        if abs(sx)!=abs(sy):
            return math.inf
        x,y,z=(a-b for a,b in zip(p,tr["insertion"]))
        c,s=math.cos(tr["rotation"]),math.sin(tr["rotation"])
        bx,by,bz=tr["base"]
        p=[(x*c+y*s)/sx+bx,(-x*s+y*c)/sy+by,z/sz+bz]
        scale*=abs(sx)
    kind=member["t"]
    axis=member.get("n")
    if axis!=[0,0,1]:
        return math.inf
    if kind=="ARC":
        center=member["p"]
        radius=member["radius"]
        if radius<=0:
            return math.inf
        distance=arc_distance(
            p[:2],center[:2],radius,member["start"],(member["end"]-member["start"])%math.tau)
        z=center[2]
    else:
        points=member["v"]
        if kind=="SOLID":
            if len(points)!=4 or len({v[2] for v in points})!=1:
                return math.inf
            vs=[points[i] for i in (0,1,3,2,0)]
            z=vs[0][2]
        else:
            # Capture stores (x,y,bulge) or (x,y,z,bulge), not WCS xyz.
            vs=points+(points[:1] if member["closed"] else [])
            z=member["z"]
            if kind=="POLYLINE" and any(v[2]!=z for v in vs):
                return math.inf
        distances=[curve_distance(p[:2],a[:2],b[:2],0 if kind=="SOLID" else a[-1])
                   for a,b in zip(vs,vs[1:]) if kind=="SOLID" or not straight_polyline_only or not a[-1]]
        distance=min(distances,default=math.inf)
    z_scale=math.prod(abs(t["scale"][2]) for t in transforms)
    return math.hypot(distance*scale,(p[2]-z)*z_scale)


def outline_member(witness, raw, definitions, endpoint, *, straight_polyline_only=False):
    path = witness.get("member_path",[])
    if len(path)<2 or path[0]!=raw["h"] or witness.get("type") not in {
            "LWPOLYLINE","POLYLINE","ARC","SOLID"}:
        return False
    layer = raw
    transforms=[]
    for pos, handle in enumerate(path[1:],start=1):
        definition = definitions.get(layer.get("name"),{})
        if not definition or definition.get("h")!=layer.get("btr"):
            return False
        try:
            transforms.append(insert_transform(layer,definition))
        except (KeyError,TypeError,ValueError,OverflowError):
            return False
        hits = [m for m in definition["members"] if m.get("h")==handle
                and m.get("owner")==definition["h"] and not m.get("hidden")]
        if len(hits)!=1:
            return False
        layer = hits[0]
        if pos<len(path)-1 and layer["t"]!="INSERT":
            return False
    reported = witness.get("gap")
    if (layer["t"]!=witness["type"] or not isinstance(reported,(float,int))
            or isinstance(reported,bool) or not 0<=reported<=CONTACT_EPSILON):
        return False
    try:
        return outline_distance(endpoint,layer,transforms,straight_polyline_only=straight_polyline_only)<=CONTACT_EPSILON
    except (IndexError,KeyError,ValueError,TypeError,OverflowError):
        return False


def observations(survey, raw_edges, raw_devices, *, discover_arcs=True):
    definitions = survey["geometry_definitions"]
    from contact_reuse import lookup
    result = lookup(endpoint_contacts, survey, raw_edges, raw_devices, discover_arcs)
    # The native tree walk records invalid branches, including ambiguous member
    # handles. A member-level report cannot reinstate their straight portions.
    invalid_paths = {tuple(x["path"]) for x in result["limitations"]
                     if x["reason"] != "partial_definition" and "edge" not in x}
    for h, sides in survey.get("endpoints",{}).items():
        require(h in raw_edges and len(sides)==2, "contact_source_identity_mismatch")
        for side,(row,witnesses) in enumerate(zip(result["edges"][h],sides)):
            # The survey is bound to one drawing, snapshot and native owner.
            # Keep the identity map local to this edge end, including for coincident ends.
            by_member = defaultdict(dict)
            for w in witnesses:
                dh = w["instance"]
                if dh not in raw_devices:
                    continue
                for witness in w.get("exact_outline_members",[]):
                    path = witness.get("member_path")
                    if not (isinstance(path,list) and len(path)>=2 and path[0]==dh
                            and all(isinstance(part,str) and part for part in path)):
                        result["limitations"].append(dict(path=path,device=dh,
                            edge=h, side=side, reason="reported_outline_witness_not_reproduced"))
                        continue
                    content = json.dumps(witness, sort_keys=True, ensure_ascii=False)
                    by_member[dh,tuple(path)][content] = witness
            for (dh,path), variants in by_member.items():
                hit = row["devices"].get(dh, {})
                # Legacy reports identify a whole member, not its vertex pair. Attach
                # each report once and preserve every independently observed finite segment.
                matches = [(group, item) for group in ("circle_members", "arc_members")
                           for item in hit.get(group, []) if tuple(item["member_path"]) == path]
                witness = next(iter(variants.values()))
                gap = witness.get("gap")
                agrees = (isinstance(gap, (int, float)) and not isinstance(gap, bool)
                          and 0 <= gap <= CONTACT_EPSILON and all(
                              witness.get("type") == item.get("native_type", "CIRCLE") for _, item in matches))
                if len(variants)>1 or (matches and not agrees):
                    conflict = dict(device=dh, member_path=list(path),
                                    observations=[variants[key] for key in sorted(variants)])
                    for group, item in matches:
                        hit[group].remove(item)
                    if len(matches) == 1:
                        conflict["native_observation"] = matches[0][1]
                    elif matches:
                        conflict["native_observations"] = [item for _, item in matches]
                    if matches and not any(hit.values()):
                        del row["devices"][dh]
                    row.setdefault("outline_conflicts",[]).append(conflict)
                    continue
                if matches:
                    matches[0][1]["reported_observation"] = witness
                    continue
                if witness.get("type") in ("LINE","POINT"):
                    continue  # These contacts use independently transformed native geometry.
                blocked_polyline = (discover_arcs and witness.get("type") in ("POLYLINE","LWPOLYLINE")
                                    and any(path[:i] in invalid_paths for i in range(1,len(path)+1)))
                if not blocked_polyline and outline_member(witness, raw_devices[dh], definitions,
                        raw_edges[h]["v"][-side], straight_polyline_only=discover_arcs):
                    hit = row["devices"].setdefault(dh,dict(point_members=[],line_members=[]))
                    hit.setdefault("reported_outline_members",[]).append(witness)
                else:
                    result["limitations"].append(dict(path=list(path),device=dh,
                        edge=h, side=side, reason="reported_outline_witness_not_reproduced"))
    for ends in result["edges"].values():
        for row in ends:
            hits = row["devices"]
            row["device_count"] = len(hits)
            row["witness_count"] = sum(len(members) for hit in hits.values() for members in hit.values())
            if hits:
                row["status"] = "competing" if len(hits)>1 else "observed"
            elif row.get("outline_conflicts"):
                row["status"] = "conflicting"
    return result


def marker_bindings(instances, edges):
    bound, invalid, issues = defaultdict(list), set(), []
    for marker in instances.values():
        raw = marker.get("xd",{}).get("KeyOwnWireId")
        if raw is None and not any(a.get("k")=="N" for a in marker.get("at",[])):
            continue
        values = [a["v"] for a in raw or [] if a.get("code")==1005]
        targets = {format(int(v),"X") for v in values if re.fullmatch(r"[0-9]+",str(v))}
        attrs = [a for a in marker.get("at",[]) if a.get("k")=="N"]
        consistent = (len(values)==len(targets)==1 and len(attrs)==1 and attrs==attributes(marker,"N")
                      and re.fullmatch(r"[1-9]\d*",str(attrs[0]["v"])) and not marker.get("hidden")
                      and [a.get("v") for a in raw if a.get("code")==1000]==["KeyOwnWireId"])
        if consistent:
            h = next(iter(targets))
            if h in edges and marker.get("owner")==edges[h]["owner"]:
                a = attrs[0]
                bound[h].append(dict(marker=marker["h"],attrib=a["h"],value=int(a["v"]),
                                     target=h,owner=a["owner"],raw_binding=raw))
                continue
        invalid.update(targets & edges.keys())
        issues.append(dict(marker=marker["h"],targets=sorted(targets),reason="invalid_or_outside_marker_binding"))
        # A visible mark without a resolvable target makes the unmarked default unsafe.
        if not targets:
            invalid.update(edges.keys())
    return bound,invalid,issues


def edge_geometry(row):
    pts = [coordinate(p) for p in row.get("v",[])]
    require(len(pts)>=2,"missing_native_vertices")
    if (row.get("hidden") or row.get("closed") or row["t"] not in ("LINE","LWPOLYLINE")
            or any(p[2]!=pts[0][2] for p in pts)
            or row.get("n",[0,0,1]) != [0,0,1]):
        return pts,None
    bulges = [0] if row["t"]=="LINE" else row.get("bulges")
    if not isinstance(bulges,list) or len(bulges) not in (len(pts)-1,len(pts)) or any(D(str(b))!=0 for b in bulges):
        return pts,None
    length = sum(norm(vector(a,b)) for a,b in zip(pts,pts[1:]))
    return pts, (length if length>0 else None)


def wire_fields(row):
    def read(key):
        vals=[x["v"] for x in row.get("xd",{}).get(key,[]) if x.get("code")==1000]
        return vals[0] if len(vals)==1 else None
    return {name:read(key) for name,key in XDATA_FIELDS.items()}


def validated_anchor(survey, locator, panels, vocabulary):
    selected = locator["panel"]
    require(selected in panels,"missing_or_ambiguous_panel_role")
    chain=[survey["root_insert"],*survey["control_transforms"]]
    path=locator["label_path"]
    require(isinstance(path,list) and len(path)==len(chain)+1 and
            path[:-1]==survey["label_path"]==[item["h"] for item in chain],"wrong_label_instance_path")
    label=index(survey["label_instances"]).get(path[-1])
    require(label and not label.get("hidden") and all(not x.get("hidden") for x in chain),"missing_label")
    for parent,child in zip(chain,chain[1:]+[label]):
        require(parent.get("btr") and parent["btr"]==child.get("owner"),"wrong_label_owner_chain")
    attrs=attributes(label,vocabulary.get("label_tag","DPT.TYP."))
    require(len(attrs)==1 and attrs[0]["v"]==str(locator["apartment"]),"wrong_label_value")
    from unit_scope import competing
    competing(survey,panels,selected,chain,label,vocabulary)
    return selected


def memberships(survey, locator, devices, edges, graph, vocabulary):
    scope = {"window":survey["window"], "legal_boundary_status":"unresolved", "locator":locator}
    positions = {h:[row["point"]] for h,row in devices.items()}
    positions.update({h:r["v"] for h,r in edges.items()})
    if "window" in locator:
        require(not set(locator).intersection(("panel","label_path","apartment","partition_axis")),
                "mixed window and apartment locator")
        box=rectangle(locator["window"])
        outer=rectangle(survey["window"])
        require(all(relation(p,outer)!="outside" for p in (box[:2],box[2:])),"locator_outside_survey")
        states={}
        for h,pts in positions.items():
            rels=[relation(p,box) for p in pts]
            if all(r=="inside" for r in rels):
                states[h]="inside_research_window"
            elif any(r!="outside" for r in rels) or any(segment_hits(a,b,box) for a,b in zip(pts,pts[1:])):
                states[h]="boundary_review"
            else:
                states[h]="outside_window"
        return scope,states
    panels={h:r["point"] for h,r in devices.items() if r["kind"]=="panel"}
    selected=validated_anchor(survey,locator,panels,vocabulary)
    axis=locator.get("partition_axis")
    require(axis in (None,"x","y"),"unsupported_partition_axis")
    cut=None
    if axis and len(panels)==2:
        k=("x","y").index(axis)
        vals=[p[k] for p in panels.values()]
        if vals[0]!=vals[1]:
            cut=sum(vals)/2
    todo=set(positions)
    states={}
    while todo:
        first=min(todo)
        component={first}
        walk=[first]
        while walk:
            neighbors=graph[walk.pop()]-component
            component.update(neighbors)
            walk.extend(neighbors)
        todo-=component
        anchors=component & panels.keys()
        if len(anchors)==1:
            state="anchored_candidate" if selected in anchors else "other_anchor"
        elif not anchors and cut is not None:
            side=1 if panels[selected][k]>cut else -1
            signed=[(p[k]-cut)*side for h in component for p in positions[h]]
            state="partition_candidate" if min(signed)>0 else ("other_partition" if max(signed)<0 else "ambiguous_scope")
        else:
            state="ambiguous_scope"
        states.update(dict.fromkeys(component,state))
    scope["panel"]=selected
    scope["label"]=locator["label_path"][-1]
    return scope, states


def segment_relation(a,b,c,d):
    v,w=vector(a,b),vector(c,d)
    offset=vector(a,c)
    length=norm(v)
    if not length or not norm(w) or abs(a[2]-c[2])>CONTACT_TOL:
        return None,D(0)
    if max(abs(cross(v,offset)),abs(cross(v,vector(a,d))))<=CONTACT_TOL*length:
        left,right=sorted((dot(v,offset)/length,dot(v,vector(a,d))/length))
        return None,max(D(0),min(length,right)-max(D(0),left))
    determinant=cross(v,w)
    if determinant:
        t,u=cross(offset,w)/determinant,cross(offset,v)/determinant
        if 0<t<1 and 0<u<1:
            return "interior",D(0)
    return None,D(0)


def path_relationships(selected, native, geometry, ends, joined):
    overlaps,crossings,gaps=[],[],[]
    edges={h:dict(vertices=pts,bulges=[D(0)]*(len(pts)-1),closed=False,layer=native[h]["l"],
                  linetype=native[h].get("linetype")) for h,(pts,length) in geometry.items() if length is not None}
    segments={h:list(zip(e["vertices"],e["vertices"][1:])) for h,e in edges.items()}
    for h,k in combinations(sorted(selected & edges.keys()),2):
        a,b=edges[h]["vertices"],edges[k]["vertices"]
        relations=[segment_relation(x,y,u,v) for x,y in segments[h] for u,v in segments[k]]
        if any(rel=="interior" for rel,_ in relations):
            crossings.append(dict(a=h,b=k,observed="finite_interior_crossing",engineering_relation=None))
        overlap=sum(n for _,n in relations)
        if overlap>CONTACT_TOL:
            shorter,longer=sorted((h,k), key=lambda s:geometry[s][1])
            # Only a single finite containing segment proves ownership of the entire short path.
            covered=None
            if len(segments[shorter])==1 and geometry[longer][1]>geometry[shorter][1] and any(
                    segment_relation(*segments[shorter][0],u,v)[1]>=geometry[shorter][1]-CONTACT_TOL
                    for u,v in segments[longer]):
                covered=shorter
            overlaps.append(dict(a=h,b=k,length_m=str(overlap/1000),covered=covered,
                                 classification="collinear_native_geometry; separate purposes unresolved"))
        if edges[h]["layer"]!=edges[k]["layer"]:
            continue
        for i,j in product((0,1),repeat=2):
            if ends[h][i]["devices"] or ends[k][j]["devices"] or joined[(h,i)] or joined[(k,j)]:
                continue
            p,inner=(a[0],a[1]) if i==0 else (a[-1],a[-2])
            q,next_pt=(b[0],b[1]) if j==0 else (b[-1],b[-2])
            delta=vector(p,q)
            gap=norm(delta)
            if gap<=CONTACT_TOL or not aligned(vector(inner,p),delta,vector(q,next_pt),CONTACT_TOL,.01):
                continue
            across=sorted(s for s,parts in segments.items() if s not in (h,k) and
                          any(segment_relation(p,q,u,v)[0]=="interior" for u,v in parts))
            if not across:
                continue
            sides=["start","end"]
            reason="multiple_crossings_or_incomplete_window_geometry"
            unique=False
            if len(across)==1 and len(edges)==len(native):
                try:
                    verify_pair(edges,[],[(h,[],sides[i]),(k,[],sides[j])],across[0],gap+CONTACT_TOL)
                    unique=True
                    reason="single_finite_crossing_in_native_wire_window"
                except ValueError as exc:
                    reason=str(exc)
            gaps.append(dict(a=h,b=k,a_side=sides[i],b_side=sides[j],crossed=across,
                             length_m=str(gap/1000),classification=reason,unique=unique,
                             engineering_approval=None))
    return overlaps,crossings,gaps


def overlap_support(overlaps, geometry):
    """A finite collinear overlap can support an endpoint without proving a branch."""
    support=defaultdict(set)
    for pair in overlaps:
        for parent, other in ((pair["a"],pair["b"]),(pair["b"],pair["a"])):
            p=geometry[parent][0]
            q=geometry[other][0]
            for side,(end,inner) in enumerate(((p[0],p[1]),(p[-1],p[-2]))):
                for a,b in zip(q,q[1:]):
                    if segment_relation(end,inner,a,b)[1] <= CONTACT_TOL:
                        continue
                    axis=vector(a,b)
                    offset=dot(vector(a,end),axis)
                    if 0 <= offset <= dot(axis,axis):
                        support[parent,side].add(other)
    return support


def build_inventory(survey, identity, locator, vocabulary, *, discover_arcs=True):
    """Use the bound survey's millimetre/WCS contract. This entry supports top-level wires."""
    require(all(identity.get(k) for k in ("project_id","drawing_id","snapshot"))
            and survey.get("snapshot")==identity["snapshot"] and identity.get("space")=="ModelSpace"
            and identity.get("parent_path")==[],"source_or_space_identity_mismatch")
    for key in ("project_id","drawing_id","space","parent_path"):
        require(key not in survey or survey[key]==identity[key],"native_source_identity_mismatch")
    rectangle(survey["window"])
    raw_edges=index(survey["all_wire_edges"])
    instances=index(survey["device_instances"])
    require(not(raw_edges.keys() & instances.keys()),"duplicate_native_object_identity")
    owners={d.get("owner") for d in [*raw_edges.values(),*instances.values()]}
    require(len(owners)<=1 and (not owners or None not in owners) and
            not any(d.get("parent_path") for d in [*raw_edges.values(),*instances.values()]),
            "unsupported_mixed_owner_or_nested_scope")
    definitions=survey["geometry_definitions"]
    devices={}
    for h,d in instances.items():
        if d.get("hidden"):
            continue
        row=device_record(d,definitions,vocabulary,identity)
        if row:
            devices[h]=row
    markers,invalid,marker_issues=marker_bindings(instances,raw_edges)
    contacts=observations(survey,raw_edges,{h:instances[h] for h in devices}, discover_arcs=discover_arcs)
    ends=contacts["edges"]
    with localcontext() as ctx:
        ctx.prec=80
        geometry={h:edge_geometry(r) for h,r in raw_edges.items()}
        graph=defaultdict(set)
        joined=defaultdict(set)
        def link(a,b):
            graph[a].add(b)
            graph[b].add(a)
        for h,sides in ends.items():
            for row in sides:
                for d in row["devices"]:
                    link(h,d)
        for h,k in combinations(raw_edges,2):
            a,b=geometry[h][0],geometry[k][0]
            for i,j in product((0,1),repeat=2):
                if norm(vector(a[-i],b[-j]))<=CONTACT_TOL:
                    link(h,k)
                    joined[(h,i)].add(k)
                    joined[(k,j)].add(h)
        scope,status=memberships(survey,locator,devices,raw_edges,graph,vocabulary)
        # A graph connection to the target panel never qualifies unsurveyed geometry.
        for h,r in raw_edges.items():
            if status[h] in {"anchored_candidate","partition_candidate"} and any(
                    relation(v,survey["window"])!="inside" for v in r["v"]):
                status[h]="boundary_review"
        excluded={"other_anchor","other_partition","outside_window"}
        selected={h for h in raw_edges if status[h] not in excluded}
        overlaps,crossings,gaps=path_relationships(selected,raw_edges,geometry,ends,joined)
        supported_by_overlap=overlap_support(overlaps,geometry)
        route_rows=[]
        included_devices={d for d in devices if status[d] not in excluded}
        open_ends=[]
        for h in sorted(selected):
            r=raw_edges[h]
            mates=[sorted(side["devices"]) for side in ends[h]]
            for i,ds in enumerate(mates):
                included_devices.update(ds)
                if not ds and not joined[h,i] and not supported_by_overlap[h,i]:
                    reason = "conflicting_outline_evidence" if ends[h][i].get("outline_conflicts") else "no_observed_contact"
                    open_ends.append(dict(handle=h,endpoint=("start","end")[i],reason=reason))
            marks=markers[h]
            if h in invalid:
                count_status="invalid_binding"
            elif len({m["value"] for m in marks})>1:
                count_status="conflicting"
            else:
                count_status="bound" if marks else "unmarked"
            length=geometry[h][1]
            route_rows.append(dict(handle=h,identity=dict(identity,handle=h),owner=r["owner"],layer=r["l"],
                layer_kind=vocabulary["layers"].get(r["l"].split("$0$")[-1],"other"),vertices=r["v"],
                geometry_status="straight_planar" if length is not None else "unsupported_or_incomplete",
                length_m=None if length is None else str(length/1000),start_devices=mates[0],end_devices=mates[1],
                normalized=wire_fields(r),raw_attributes=r.get("xd",{}),marks=marks,count_status=count_status,
                contact_evidence=ends[h],overlap_endpoint_support=[sorted(supported_by_overlap[h,i]) for i in range(2)],
                same_endpoint_neighbors=[sorted(joined[h,i]) for i in range(2)],
                scope_status=status[h]))
    outline_scope = "native_circles_and_finite_polyline_arcs" if discover_arcs else "native_circles"
    if survey.get("endpoints"):
        outline_scope += "_and_rechecked_reported_perimeters"
    return dict(identity=identity,scope=scope,
                devices=[dict(devices[h],scope_status=status[h]) for h in sorted(included_devices)],
                routes=route_rows,overlaps=overlaps,crossings=crossings,gaps=gaps,open_ends=open_ends,
                marker_issues=marker_issues,contact_limitations=contacts["limitations"],
                outline_scope=outline_scope,
                scope_dispositions=dict(sorted(status.items())),
                scope_boundary_qualification="research_only",physical_ports=None,circuit_approval=None)
