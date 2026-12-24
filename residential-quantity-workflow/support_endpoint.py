"""Reviewed design equivalence at a single switch-side bearing face, never a construction approval."""
from decimal import Decimal as D
import re

from budget import load_evidence
from dwelling_inventory import require
from interval_geometry import cross, dot, edges, line_cuts, locate, sub, xy
from route_intervals import authority_bytes, key_of
from slab_sources import decode, load
from slab_transition import levels


def field(records, handle, code, kind="TEXT"):
    record = records[handle]
    def one(group):
        value, = (v for k,v in record["fields"] if k == group)
        return value
    require(record["t"] == kind and one(5) == handle, "foreign structural observation")
    return one(code)


def covers(title, floor):
    # Only simple positive storey numbers or closed ranges on beam plans.
    numbers = "零一二三四五六七八九"
    def number(s):
        if re.fullmatch("[1-9][0-9]*", s):
            return int(s)
        if re.fullmatch("[二三四五六七八九]?十[一二三四五六七八九]?", s):
            tens, ones = s.split("十")
            return (numbers.index(tens) if tens else 1)*10 + (numbers.index(ones) if ones else 0)
        return numbers.find(s) if len(s) == 1 else -1
    match = re.fullmatch(r"([^~～层]+)(?:[~～]([^~～层]+))?层梁平法施工图", title)
    if not match:
        return False
    first, last = match.groups()
    return 0 < number(first) <= int(floor) <= number(last or first)


def frame_row(rows, frame, outer, insert, vertices):
    """Reviewed vertical stack of drawings, one like-named plan per sheet row."""
    x,y = frame["p"]
    inserts = [r for r in rows if r["t"] == "INSERT" and r["block"] == "*MODEL_SPACE"]
    frames = [r for r in inserts if r["layer"] == frame["layer"]]
    # Do not skip a nearer sheet on account of export noise in its X value.
    ys = sorted(r["p"][1] for r in frames)
    require(all(abs(D(str(r["p"][0]))-D(str(x))) <= D("1e-9") for r in frames)
            and all(b-a > 1e-9 for a,b in zip(ys,ys[1:])), "ambiguous beam sheet stack")
    bottom = max((v for v in ys if v < y), default=None)
    require(bottom is not None and [r for r in inserts if r["name"] == outer["name"]
            and bottom < r["p"][1] < y] == [outer]
            and all(bottom < outer["p"][1]+insert["p"][1]+v < y
                    and outer["p"][0]+insert["p"][0]+u < x for u,v in vertices),
            "beam instance outside the reviewed sheet row")
    return bottom


def unique_sources(rows, used):
    """Only declarations in this DWG, independent of the two other charts."""
    keys = {r["h"].upper().lstrip("0") for r in used}
    require("" not in keys and len(keys) == len(used)
            and sum(r["h"].upper().lstrip("0") in keys for r in rows) == len(keys),
            "ambiguous beam source identity")


def beam_level(rows, frame, bottom, beam, datum, review):
    """Reviewed storey numbering by structural floor surface, not by dwelling ceiling."""
    scope = datum["structure_scope"]
    level = scope["slab_level"]
    require(covers(beam["title"], level), "beam title excludes target structural level")
    dwelling, low, high = datum["floor_evidence"]["structural_table_cells"]
    name = dwelling["owner_definition"]
    right, upper = frame["p"]

    def unique(items, reason):
        found = list(items)
        require(len(found) == 1, reason)
        return found[0]

    table = unique((r for r in rows if r["t"] == "INSERT" and r["block"] == "*MODEL_SPACE"
                    and r["name"] == name and bottom < r["p"][1] < upper), "missing or ambiguous beam chart")
    cells = [r for r in rows if r["block"] == name and r["t"] in ("TEXT","MTEXT")]

    def named(value):
        return unique((r for r in cells if r["value"] == value), "missing or ambiguous beam chart text")

    def mirror(source):
        # The reviewed charts share definition coordinates, not database handles.
        item = unique((r for r in cells if all(abs(D(str(a))-D(str(b))) <= D("1e-9")
                       for a,b in zip(r["p"],source["xy_in_owner"],strict=True))), "wrong chart position")
        require(item["value"] == source["raw"] and source["owner_definition"] == name,
                "beam chart differs from structural plan")
        return item

    floor, lower, surface = map(mirror, (dwelling,low,high))
    target = named(level)
    # The primary chart uses staggered storey and surface columns. The upper
    # boundary of the dwelling must be the lower boundary of the target row.
    heads = [named(s) for s in ("主楼层号","标高（m）","结构板面","层高（m）")]
    start, middle, slab, stop = (r["p"][0] for r in heads)
    y0, y1 = lower["p"][1], surface["p"][1]

    def column(a,b):
        return sorted((r for r in cells if a <= r["p"][0] < b and r["p"][1] >= y0),
                      key=lambda r:r["p"][1])
    levels = column(start,middle)
    heights = column(middle,stop)
    require(start < middle <= slab < stop and len(heights) >= 3 and heights[:2] == [lower,surface]
            and levels[:2] == [floor,target] and floor["value"] == scope["floor"]
            and y0 < floor["p"][1] < y1 < target["p"][1] < heights[2]["p"][1]
            and (len(levels) == 2 or levels[2]["p"][1] > heights[2]["p"][1])
            and all(re.fullmatch(r"-?[0-9]+(?:[.][0-9]+)?", r["value"]) for r in heights[:3])
            and (len(heights) == 3 or heights[3]["p"][1] > heights[2]["p"][1])
            and D(low["raw"]) < D(high["raw"]) < D(heights[2]["value"]),
            "ambiguous structural floor boundary")
    zero = named(datum["floor_table"]["text"])
    used = [*heads,zero,floor,target,*heights[:3]]
    # Matching expected text does not rule out another value at the same
    # source position, or a conflicting unit or zero elsewhere on this chart.
    require([r for r in cells if "绝对标高" in r["value"]] == [zero]
            and [r for r in cells if r["value"].strip().startswith("层高")] == [heads[3]]
            and [r for r in cells if r["value"].strip().startswith("标高")] == [heads[1]]
            and all(sum(other["p"] == r["p"] for other in cells) == 1 for r in used),
            "conflicting beam chart entries")
    x,y = table["p"]
    unique_sources(rows, [table,*used])
    require(frame["h"] == beam["frame"] and frame["owner"] and table["owner"] == frame["owner"]
            and floor["owner"] and floor["owner"] != frame["owner"]
            and all(r["t"] == "TEXT" and r["owner"] == floor["owner"]
                    and bottom < y+r["p"][1] < upper and x+r["p"][0] < right for r in used)
            and all(r["on"] is True and r["plot"] is True and r["hidden"] is False for r in [table,*used]),
            "wrong beam chart instance or cells")
    require(review == dict(convention="structural_floor_surface", slab_level=level,
                           drawing=beam["drawing"], title=beam["title"], frame=frame["h"], path=beam["path"],
                           table=table["h"], storey=target["h"], surface=surface["h"]),
            "unconfirmed beam storey convention")


def section_position(plan, h, label, vertices):
    require(all(abs(D(str(v))-D(field(plan,h,k))) <= D("1e-9")
                for k,v in zip((10,20),label["p"],strict=True)), "different section label position")
    a,b,_,d = map(xy,vertices)
    u,v = sub(b,a),sub(d,a)
    w = sub(xy(label["p"]),a)
    # Supported notation: section text adjacent to this span, not a leader or schedule.
    width,depth = map(int,re.split("[x×]",label["value"]))
    distance = cross(u,v)**2/dot(u,u)
    require(0 < dot(w,u) < dot(u,u) and cross(u,w)**2 <= depth**2*dot(u,u)
            and abs((D(distance.numerator)/distance.denominator).sqrt()-width) < D("0.001"),
            "section label not local to the bearing or inconsistent width")


def check_annotations(rows, outer, insert, label, vertices):
    """Reject additional local drawing notes even when the review claims no offset."""
    depth = int(re.split("[x×]",label["value"])[1])
    dx,dy = insert["p"]
    x,y = outer["p"]
    shifts = {insert["name"]:(0,0), outer["name"]:(dx,dy), "*MODEL_SPACE":(x+dx,y+dy)}
    xs,ys = zip(*vertices)
    for r in rows:
        if (r["block"] not in shifts or r["t"] not in ("TEXT","MTEXT") or r is label
                or r.get("hidden") or r.get("on") is False or r.get("plot") is False):
            continue
        a,b = shifts[r["block"]]
        u,v = r["p"]
        require(not (min(xs)-depth <= u-a <= max(xs)+depth and min(ys)-depth <= v-b <= max(ys)+depth),
                "additional local bearing annotation requires review")


def corroborate(base, proof, atlas, raw, datum, zone, link):
    scope = datum["structure_scope"]
    plan, pc = raw["plan"], raw["pc"]
    main = scope["structure"]
    frame = raw["frames"][main["drawing_id"]]
    note = proof["note"]
    require(raw["scope"] == atlas["scope"] == scope and atlas["unit"] == "mm"
            and main["snapshot"] == atlas["structure"]["sha256"] == frame["snapshot"]
            and main["revision"] == frame["revision"] == scope["revision"]
            and re.fullmatch(r"(?:\d+[.、])?图中未注明结构板面标高及梁顶标高为Hs，Hs见标高表。",
                             field(plan, note, 1)), "unbound common slab and beam top")
    # A second table corroborates the same pair of storeys; the primary table,
    # levels and absolute zeroes were independently checked by verify_floor.
    ref = proof["secondary"]
    second = raw["frames"][ref["drawing"]]
    require(ref["extract"] in raw["source_files"], "unbound second table")
    data = load(base, ref["extract"])
    sheet, = (s for s in data["frames"] if s["handle"] == second["handle"])
    attrs = sheet["attrs"]
    level, low, high = ref["cells"]
    pair = [field(pc, h, 1) for h in (low, high)]
    require(set(ref) == {"extract","drawing","cells"} and field(pc,level,1) == scope["floor"]
            and second["date"] == attrs["日期"] == frame["date"]
            and second["snapshot"] == data["origin"]["sha256"] == data["dwg_after"]
            and second["snapshot"] != main["snapshot"] and attrs["图号"] == ref["drawing"]
            and attrs["子项名称"] == scope["building"] and attrs["版本"] == second["revision"] == frame["revision"]
            and field(pc, low, 330) == field(pc, high, 330) == field(pc, level, 330)
            and D(field(pc, low, 20)) < D(field(pc, level, 20)) < D(field(pc, high, 20))
            and pair == raw["top"] == [x["raw"] for x in datum["floor_evidence"]["structural_table_cells"][1:]],
            "unreconciled second level table")
    load_evidence(base, data["origin"], binary=True)
    beam = proof["beam"]
    drawing = load(base, beam["extract"])
    load_evidence(base, beam["dwg"], binary=True)
    require(set(beam) == {"extract","dwg","frame","path","drawing","title","faces","size"}
            and drawing["sha256"] == beam["dwg"]["sha256"] and
            drawing["sha256"] not in (main["snapshot"],second["snapshot"]), "wrong beam source")
    claimed = []
    def entity(h, kind):
        r, = (r for r in drawing["rows"] if r["h"] == h)
        claimed.append(r)
        require(r["t"] == kind and r["on"] and r["plot"] and not r["hidden"], "invalid beam member")
        return r
    def tag(name):
        attr, = (r for r in drawing["rows"] if r["t"] == "ATTRIB"
                 and r["tag"] == name and r["owner"].upper().lstrip("0") == beam["frame"].upper().lstrip("0"))
        claimed.append(attr)
        require(attr["block"] == "*MODEL_SPACE" and attr["owner"] == beam["frame"], "foreign beam frame attribute")
        return attr["value"]
    frame_insert = entity(beam["frame"], "INSERT")
    outer, insert = [entity(h, "INSERT") for h in beam["path"]]
    require(frame_insert["block"] == outer["block"] == "*MODEL_SPACE"
            and outer["owner"] == frame_insert["owner"]
            and all(r["owner"] == frame_insert["owner"] and r["on"] and r["plot"] and not r["hidden"]
                    for r in drawing["rows"] if r["t"] == "INSERT" and r["block"] == "*MODEL_SPACE"
                    and r["layer"] == frame_insert["layer"])
            and insert["block"] == outer["name"]
            and insert["name"] == field(plan, main["parent_path"][-1], 2, "INSERT")
            and insert["p"] == atlas["origin_mm"]
            and tag("图号") == beam["drawing"] and tag("子项名称") == scope["building"]
            and tag("版本") == scope["revision"] and tag("图名") == beam["title"]
            and tag("工程编号") == attrs["工程编号"] and tag("日期") == frame["date"], "wrong beam instance or frame")
    band, = (z for z in atlas["zones"] if z["id"] == proof["band"])
    require(band["kind"] == "downstand" and len(band["vertices"]) == 4, "not an ordinary downstand")
    label = entity(beam["size"], "TEXT")
    require(len(beam["faces"]) == len(proof["faces"]) == 2
            and label["block"] == insert["name"] and label["value"] == field(plan, proof["size"], 1)
            and re.fullmatch(r"[1-9]\d*[x×][1-9]\d*", label["value"]), "different beam section")
    bottom = frame_row(drawing["rows"], frame_insert, outer, insert, band["vertices"])
    beam_level(drawing["rows"], frame_insert, bottom, beam, datum, link)
    section_position(plan, proof["size"], label, band["vertices"])
    check_annotations(drawing["rows"], outer, insert, label, band["vertices"])
    for i, (h,k) in enumerate(zip(proof["faces"], beam["faces"], strict=True)):
        line = entity(k, "LINE")
        a,b = (band["vertices"][j] for j in ((0,1),(3,2))[i])
        require(line["owner"] == label["owner"] and line["block"] == insert["name"]
                and ((line["s"] == a and line["e"] == b) or
                     # Independent DXF decimal export vs binary capture, never a geometry tolerance.
                     ("wall" in proof and all(abs(D(str(x))-D(str(y))) <= D("1e-12")
                                              for x,y in zip(line["s"]+line["e"],a+b,strict=True))))
                and field(plan,h,330,"LINE") == field(plan,proof["size"],330)
                and all(abs(D(str(v))-D(field(plan,h,code,"LINE"))) <= D("1e-9")
                        for code,v in zip((10,20,11,21),a+b,strict=True)), "different finite bearing faces")
    unique_sources(drawing["rows"], claimed)
    zones = {z["id"]:z for z in atlas["zones"]}
    top, issue = levels(zones, scope["datum"])[0][zone]
    require(not issue and top == D(pair[-1])*1000 and len(set(proof["faces"])) == 2
            and len(proof["faces"]) == len(set(beam["faces"])) == 2, "unproven ordinary top")
    return top


def continuous_area(polygons, zone, band):
    """Both long faces and the whole intervening strip must lie inside the common top."""
    strip = list(map(xy,polygons[band]["vertices"]))
    require(polygons[zone]["kind"] == "slab" and polygons[band]["kind"] == "downstand"
            and len(strip) == 4, "unknown bearing")
    for name, poly in polygons.items():
        if name == band:
            continue
        region = list(map(xy,poly["vertices"]))
        require(all(locate(p,region) == ("inside" if name == zone else "outside") for p in strip)
                and not any(line_cuts(a,b,c,d) for a,b in edges(strip) for c,d in edges(region))
                and all(locate(p,strip) == "outside" for p in region),
                "incomplete slab coverage or local elevation exception")
    return strip


def crossing(path, end, band, zone, top, strip):
    require(set(path["issues"])-{"laying_unconfirmed","ledger_incomplete"} == {"support_endpoint"}
            and not path["events"] and path["cumulative_mm"] is None and end in ("start","end"),
            "additional support, elevation or vertical uncertainty")
    reverse = end == "end"
    inside, outside = reversed(path["sections"]) if reverse else path["sections"]
    near, far = ("right","left") if reverse else ("left","right")
    opposite = "start" if reverse else "end"
    (mark, face), = inside[far]
    require(mark == band and face in (0,2) and not inside[near] and not outside[far]
            and inside[far] == outside[near] and inside[opposite] == outside[end]
            and inside["support"] == [band] and not outside["support"]
            and locate(xy(inside[end][:2]),strip) == "inside"
            and locate(xy(outside[opposite][:2]),strip) == "outside"
            and all(not r["issues"] and r["segment"] == 0 and r["slabs"] == [zone]
                    and D(r["length_mm"]) > 0 and D(r["top_mm"]) == top for r in (inside,outside)),
            "not one interior switch terminal and one observed face")
    return face, inside[opposite]


def verify(base, pin, control, slab, changed, datum, offset):
    require(set(pin) == {"path","sha256"}, "invalid terminal source pin")
    proof = load(base, pin)
    origin = (base / pin["path"]).parent
    source = control["sources"]["slab"]
    catalog = load(base, source)
    parent = (base / source["path"]).parent
    atlas = load(parent, catalog["atlas"])
    raw = load((parent / catalog["atlas"]["path"]).parent, atlas["extraction"])
    identity = control["identity"]
    zone, band = proof["zone"], proof["band"]
    require(set(proof) == {"binding","band","zone","faces","size","note","beam","secondary","review"}
            and proof["binding"] == {k:identity[k] for k in ("route","switch","end","scope","reference","native")}
            and source["sha256"] == slab["sources"]["catalog_sha256"]
            and catalog["atlas"]["sha256"] == slab["sources"]["atlas"]
            and atlas["extraction"]["sha256"] == slab["sources"]["extraction"]
            and proof["review"] == dict(both_faces="same_ordinary_slab", beam="common_top_no_offset",
                                        exceptions=[], path="partition_only", side=control["side"],
                                        end=identity["end"], zone=zone, band=band),
            "unbound, exceptional or incomplete support review")
    key = key_of([slab["sources"]["manifest"],slab["scope"]])
    baseline = decode(authority_bytes(base / ("bearing-" + key + ".json")))
    link = baseline.pop("level_link", None)
    require(baseline == dict(atlas=slab["sources"]["atlas"], extraction=slab["sources"]["extraction"],
                             beam=proof["beam"]["extract"]["sha256"], drawing=proof["beam"]["dwg"]["sha256"]),
            "different independently reviewed structural corpus")
    top = corroborate(origin, proof, atlas, raw, datum, zone, link)
    require(top + offset == D(control["top_mm"]), "different terminal datum")
    strip = continuous_area(slab["polygons"], zone, band)
    a,p = crossing(slab,identity["end"],band,zone,top,strip)
    b,q = crossing(changed,identity["end"],band,zone,top,strip)
    require(a == b, "different terminal bearing face")
    # All possible partitions of this very segment telescope to the same H.
    # Constant top preserves the drop and introduces no step at any partition.
    return dict(evidence=pin, support=band, face=proof["faces"][a//2], zone=zone,
                structural_top_mm=str(top), native_crossing=p, selected_crossing=q,
                design="constant_top_partition", construction=None)
