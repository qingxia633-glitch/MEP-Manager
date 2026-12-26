"""Reconcile a changed, finite bearing exit with a separately witnessed structural wall."""
from decimal import Decimal as D
from fractions import Fraction as F

from dwelling_inventory import require
from interval_geometry import xy, edges, locate, line_cuts, ring, sub, dot, cross
from route_intervals import authority_bytes, key_of
from slab_sources import decode, handle, load
from support_endpoint import field, continuous_area, corroborate

# Capture agreement only. Never a snapping rule for path/edge classification.
EPS = F("1e-6")


def plan_members(data, handles):
    """Read first entity handles only. SORTENTSTABLE group 5 references are not declarations."""
    wanted = {handle(h): h for h in handles}
    require(len(wanted) == len(handles), "duplicate structural reference")
    lines = data.decode("utf-8").splitlines()
    found, rec, first = {}, None, False
    for code, val in zip(lines[::2], lines[1::2], strict=True):
        group = int(code)
        if group == 0:
            rec = dict(t=val, fields=[])
            first = True
        elif rec is not None:
            if group == 5 and first:
                first = False
                name = wanted.get(val.upper().lstrip("0"))
                if name is not None:
                    require(name not in found, "duplicate structural entity")
                    found[name] = rec
            if group in (1,2,5,8,10,11,20,21,41,42,43,50,60,70,90,330):
                rec["fields"].append((group,val))
    require(set(found) == set(handles), "missing structural entities")
    return found


def near(a,b):
    return dot(sub(a,b),sub(a,b)) <= EPS**2


def wall_geometry(base, datum, raw, proof, wall, references):
    """Bind the wall to the original structural DXF, not just an editable overlay."""
    from lighting_control import checked
    table = datum["floor_table"]
    target = raw["transforms"]["structure"]
    plan = raw["plan"]
    outer, beam = raw["scope"]["structure"]["parent_path"]
    parent, instance = target["target_path"]
    h, owner, size = wall["entity"], wall["owner"], proof["size"]
    members = plan_members(checked(base, table["derived"]), [h,owner,instance,size])
    require(outer == parent and table["snapshot"] == raw["scope"]["structure"]["snapshot"]
            and field(members,owner,2,"BLOCK_RECORD") == field(members,instance,2,"INSERT")
            == field(plan,instance,2,"INSERT")
            and field(members,instance,330,"INSERT") == field(plan,beam,330,"INSERT")
            and all(field(members,instance,k,"INSERT") == field(plan,beam,k,"INSERT") for k in (10,20))
            and not any((k in (41,42,43) and D(v)!=1) or (k==50 and D(v)!=0)
                        for k,v in members[instance]["fields"])
            and field(members,h,330,"LWPOLYLINE") == owner
            and field(members,h,8,"LWPOLYLINE").split("$0$")[-1] == "S-WALL"
            and not any(k in (42,60) and D(v) for name in (h,size) for k,v in members[name]["fields"]),
            "foreign wall, layer or transform")
    fields = members[h]["fields"]
    pts = list(zip(*([F(v) for g,v in fields if g==k] for k in (10,20)),strict=True))
    require(len(pts) == int(field(members,h,90,"LWPOLYLINE")), "incomplete wall")
    overlay = load(base,references["overlay"])
    matrix = target["matrix"]
    require(overlay["registration"]["structure"] == {k:target[k] for k in
            ("matrix","target_path","source_path","holdout_max_mm")}
            and [r[:2] for r in matrix[:2]] == [[1,0],[0,1]]
            and overlay["support"][h][0] == field(members,h,8,"LWPOLYLINE")
            and all(near(a,xy(b)) for a,b in zip(pts,overlay["support"][h][1],strict=True)),
            "different structural wall source")
    start = wall["index"]
    require(type(start) is int and 0 < start < len(pts)-2, "not a witnessed wall head")
    a,b,c,d = pts[start-1:start+3]
    side = overlay["architecture"][references["wall"]][1]
    require(any(near(xy(side[0]),x) and near(xy(side[1]),y)
                for x,y in ((a,b),(b,a),(c,d),(d,c))), "different wall side")
    origin = tuple(F(field(plan,beam,k,"INSERT"))-F(matrix[i][2]) for i,k in enumerate((10,20)))
    vertices = ring([[x+origin[0],y+origin[1]] for x,y in (a,b,c,d)])
    # The fourth edge just clips the inspected wall patch.
    return dict(raw,plan={**plan,size:members[size]}), vertices


def cut(path, strip, band, zone, top, end, cap):
    """Normalize to lamp -> switch. The two paths have independent actual intersections."""
    rows = path["sections"]
    require(end in ("start","end") and len(rows) == 3 and all(
        r["segment"] == 0 and not r["issues"] and r["slabs"] == [zone] and D(r["top_mm"]) == top
        and r["support"] == ([band] if i == 1 else []) and D(r["length_mm"]) > 0
        for i,r in enumerate(rows)), "outside ordinary structural surface")
    a,b = xy(rows[0]["start"][:2]),xy(rows[-1]["end"][:2])
    if end == "start":
        a,b = b,a
    hits = sorted((u,i) for i,(p,q) in enumerate(edges(strip)) for u in line_cuts(a,b,p,q))
    require(len(hits)==2 and 0 < hits[0][0] < hits[1][0] < 1
            and hits[0][1] in (0,2) and (hits[1][1] == (hits[0][1]+2)%4 if not cap else hits[1][1] in (1,3))
            and locate(a,strip) == locate(b,strip) == "outside", "not a unique entry/exit")
    data = []
    for (u,i),k in zip(hits,(("left","right") if end=="end" else ("right","left")),strict=True):
        p = tuple(x+u*(y-x) for x,y in zip(a,b))
        require(rows[1][k] == [[band,i]] and not any(near(p,v) for v in strip),
                "corner or inconsistent edge")
        data.append(dict(edge=i, point_mm=list(map(str,p))))
    return data, b


def wall_tail(strip, cap, wall, switch, point):
    a,b,c,d = wall
    p,q = list(edges(strip))[cap]
    require((near(p,b) and near(q,c)) or (near(p,c) and near(q,b)), "model cap lacks wall witness")
    # The switch is on the architectural face. Its projection must belong to
    # one of the two finite structural sides, away from either corner.
    def on_side(a,b):
        v,w = sub(b,a),sub(switch,a)
        return 0 < dot(v,w) < dot(v,v) and cross(v,w)**2 <= EPS**2*dot(v,v)
    mid = tuple((x+y)/2 for x,y in zip(point,switch))
    turns = [cross(sub(y,x),sub(z,y)) for (x,y),(_,z) in zip(edges(wall),edges(wall[1:]+wall[:1]))]
    require((all(t>0 for t in turns) or all(t<0 for t in turns))
            and on_side(a,b) != on_side(c,d) and locate(mid,wall) == "inside"
            and not any(near(switch,v) for v in wall)
            and not any(line_cuts(point,switch,a,d)), "uncertain structural tail")


def verify(base, pin, control, slab, changed, datum, offset, transforms):
    proof = load(base,pin)
    origin = (base / pin["path"]).parent
    ref = control["sources"]["slab"]
    cat = load(base,ref)
    folder = (base / ref["path"]).parent
    atlas = load(folder,cat["atlas"])
    raw = load((folder / cat["atlas"]["path"]).parent,atlas["extraction"])
    band, zone = proof["band"],proof["zone"]
    ident = control["identity"]
    require(raw["transforms"] == transforms and set(proof)=={"binding","band","zone","faces","size","note","beam","secondary","wall","review"}
            and proof["binding"] == {k:ident[k] for k in ("route","switch","end","scope","reference","native")}
            and proof["review"] == dict(both_faces="same_ordinary_slab",beam="common_top_no_offset",
                                        path="continuous_to_wall",side=control["side"],exceptions=[])
            and ref["sha256"] == slab["sources"]["catalog_sha256"]
            and cat["atlas"]["sha256"] == slab["sources"]["atlas"]
            and atlas["extraction"]["sha256"] == slab["sources"]["extraction"],
            "different exit binding")
    key = key_of([slab["sources"]["manifest"],slab["scope"]])
    baseline = decode(authority_bytes(base / ("bearing-"+key+".json")))
    link = baseline.pop("level_link")
    require(baseline == dict(atlas=slab["sources"]["atlas"], extraction=slab["sources"]["extraction"],
                             beam=proof["beam"]["extract"]["sha256"], drawing=proof["beam"]["dwg"]["sha256"]),
            "different structural corpus")
    raw, wall = wall_geometry(base, datum, raw, proof, proof["wall"], control["references"])
    top = corroborate(origin,proof,atlas,raw,datum,zone,link)
    require(top + offset == D(control["top_mm"]) and control["issues"] == ["support_unproven"]
            and changed["issues"] and set(changed["issues"]) <=
            {"support_unproven","ledger_incomplete","laying_unconfirmed"}
            and "support_unproven" in changed["issues"]
            and not changed["events"] and changed["cumulative_mm"] is None
            and set(slab["issues"]) <= {"laying_unconfirmed","ledger_incomplete"},
            "unresolved surface or other transition")
    strip = continuous_area(slab["polygons"],zone,band)
    original,_ = cut(slab,strip,band,zone,top,ident["end"],False)
    actual,switch = cut(changed,strip,band,zone,top,ident["end"],True)
    event, = slab["events"]
    require(original[0]["edge"] == actual[0]["edge"] and event["support"] == band
            and event["before"] == event["after"] == zone and D(event["absolute_mm"]) == 0
            and near(switch,xy(control["switch"][:2])), "not the same entry and nominal surface")
    wall_tail(strip,actual[1]["edge"],wall,switch,xy(actual[1]["point_mm"]))
    audit = dict(evidence=pin, support=band, wall=proof["wall"], native=original, selected=actual,
                 native_event=event, tail_in_horizontal_mm=changed["sections"][0 if ident["end"]=="start" else -1]["length_mm"],
                 interpretation="finite_model_cap_at_wall", construction=None)
    selected = dict(before=zone,after=zone,support=band,event_id=key_of([ident,actual,proof["wall"]]),
                    edges=actual,from_mm=str(top),to_mm=str(top),absolute_mm="0")
    pair = dict(order=0,native=event,selected=selected,direction="0",owner="wall_to_center",included_mm="0")
    return audit,[pair]
