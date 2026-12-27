"""Audited quantities of a single radial FC run. No implied device wiring."""
from collections.abc import Iterator
from copy import deepcopy
from decimal import Decimal as D, localcontext, Context
from fractions import Fraction
import re

from residential_identity import floor_id, private_name
from socket_budget import digest, feed, fields, handle, key_of, require, text


def number(x):
    require(text(x) and re.fullmatch(r"-?[0-9]{1,10}(?:\.[0-9]{1,12})?",x), "unknown unit value")
    return D(x)


def _verify(q,pin,keys):
    fields(q,keys)
    require(key_of(q)==pin and digest(q["source"]), "missing reviewed evidence")


def _box_key(label):
    # Possible aliases must not prove disjoint occupancy. Do not merge or rewrite the labels.
    require(private_name(label) and not any(c.isspace() or c.isdecimal() and not c.isascii() for c in label), "unknown enclosure")
    return re.sub(r"(?<![0-9])0+(?=[0-9])", "", label.casefold())


def group(request,pin):
    """Investigate a single wall group on independently reviewed assembly evidence."""
    g = deepcopy(request)
    _verify(g,pin,"scope row power stock wall side floor room source reason members openings arrivals "
                  "departures special occupied connection spacing form inventory")
    items = g["members"]
    require(g["connection"]=="wall" and type(items) is list and len(items)>=2
            and floor_id(g["floor"]) and private_name(g["scope"]) and private_name(g["room"]) and g["side"] in ("in","out")
            and g["row"]=="WL2" and g["power"] in ("220V","230V") and g["stock"]==["BV","4","3","RPE25"]
            and g["form"]=="separate" and g["reason"] in ("assembly","dimension","reviewed_symbols")
            and digest(g["inventory"]) and g["openings"]==g["special"]==g["occupied"]==[]
            and type(g["arrivals"]) is list and len(g["arrivals"])==1
            and type(g["departures"]) is list and len(g["departures"])<=1,
            "not a reviewed one-feed group")
    links = g["arrivals"]+g["departures"]
    require(all(map(text,links)) and len(links)==len(set(links)), "duplicate group port")
    require(g["spacing"] is None or digest(g["spacing"]), "missing spacing evidence")
    boxes,devices,xy,z = set(),set(),[],[]
    for d in items:
        fields(d,"h kind service power scope room floor wall side box stock direction station_mm bottom_m source")
        h = handle(d["h"])
        require(d["kind"]=="socket" and h==d["h"] and h not in devices and text(d["box"])
                and _box_key(d["box"]) not in boxes and digest(d["source"]) and d["service"]==g["row"]
                and d["stock"]==g["stock"] and text(d["direction"])
                and d["direction"]==items[0]["direction"]
                and all(text(g[k]) and d[k]==g[k] for k in ("power","scope","room","floor","wall","side")),
                "competing location or identity")
        boxes.add(_box_key(d["box"]))
        devices.add(h)
        if g["spacing"] is not None:
            xy.append(number(d["station_mm"]))
            z.append(number(d["bottom_m"]))
    segments = []
    with localcontext(Context(prec=220)):
        if xy:
            require(all(h>=0 for h in z) and len(set(xy))==len(xy)
                    and xy in (sorted(xy),sorted(xy,reverse=True)), "ambiguous wall path")
            for i in range(1,len(xy)):
                segments.append(dict(start=items[i-1]["h"],end=items[i]["h"],
                    along_m=str(abs(xy[i]-xy[i-1])/1000),change_m=str(z[i]-z[i-1])))
        length = sum(D(x["along_m"])+abs(D(x["change_m"])) for x in segments)
        return dict(group=pin,ports=links,segments=segments,device_candidates=len(devices),
                    box_candidates=len(boxes),wall_m=str(length) if segments else None,
                    wire_m=str(length*3) if segments else None,actual_spacing=None,formal=None)


def _placement(p,pin):
    fields(p,"device floor local wall room entry_mm side datum reference floor_row finish_m slab_m height_m type port method "
             "sources prior conflicts")
    require(type(p["entry_mm"]) is list and len(p["entry_mm"])==3
            and all(type(v) in (float,int) and D(str(v)).is_finite() for v in p["entry_mm"])
            and private_name(p["room"]) and private_name(p["local"]) and private_name(p["wall"]), "unlocated opening")
    fields(p["sources"],"finish slab installation wall port datum")
    require(key_of(p)==pin and all(map(digest,p["sources"].values()))
            and floor_id(p["floor"]) and p["side"] in ("in","out")
            and p["floor"]==p["floor_row"] and p["method"]=="FC" and p["prior"]==p["conflicts"]==[]
            and handle(p["device"])==p["device"] and p["type"] in ("panel","socket")
            and p["port"] in ("bottom","top","side","center") and p["reference"]==p["port"]
            and all(text(p[k]) for k in ("floor","local","side","datum")), "unknown effective opening")


def vertical(p,pin):
    _placement(p,pin)
    with localcontext(Context(prec=220)):
        height = number(p["height_m"])
        rise = number(p["finish_m"])+height-number(p["slab_m"])
        require(height>=0 and rise>=0, "wrong vertical direction")
        return str(rise)


def allowance(a,pin):
    _verify(a,pin,"panel route circuit endpoint size model contract cores source width_m height_m prior exceptions")
    require(a["contract"]=="attachment2/QD.007" and a["circuit"]=="WL2" and a["model"]=="BV"
            and a["size"]=="4" and a["endpoint"] in ("bottom","side","top")
            and type(a["cores"]) is list and sorted(a["cores"])==["L","N","PE"]
            and a["exceptions"]==a["prior"]==[] and handle(a["panel"])!=handle(a["route"])
            and all(handle(a[k])==a[k] for k in ("panel","route")), "unreviewed reserve")
    with localcontext(Context(prec=220)):
        w,h = number(a["width_m"]),number(a["height_m"])
        require(min(w,h)>0,"missing enclosure")
        return [dict(core=k,m=str(w+h),proof=pin,geometry=None) for k in sorted(a["cores"])]


def _steps(section,profile,start,end):
    require(type(profile) is list and profile, "missing floor intervals")
    changes = []
    for i,p in enumerate(profile):
        fields(p,"zone at top_m source")
        x = Fraction(p["at"])
        require(str(x)==p["at"] and text(p["zone"]) and digest(p["source"])
                and (0<x<1 and x>previous if i else x==0), "invalid transition")
        next_top = number(p["top_m"])
        if i:
            changes.append(dict(h=section["h"],at=p["at"],change_m=str(next_top-top),source=p["source"]))
        previous,top = x,next_top
    for d,v in ((start,profile[0]),(end,profile[-1])):
        if d:
            require(d["local"]==v["zone"] and number(d["slab_m"])==number(v["top_m"]),
                    "different terminal slab")
    return changes


def _exclusive(q,chain,devices):
    from dwelling_book import _segment, _station, index_view
    book = index_view(q,key_of(q))
    symbols = {d["h"]:d for d in q["devices"]}
    legs = []
    for w in q["wires"]:
        if w["h"] not in chain:
            continue
        plane = D(str(w["v"][0][2]))
        pts = [_station(v,plane) for v in w["v"]]
        legs.extend(zip(pts,pts[1:]))
        for i,contacts in enumerate(book["contacts"][w["h"]]):
            for d in contacts:
                # Full mode requires the reviewed opening and the native end
                # to coincide. Symbol contacts alone only support feed().
                require(symbols[d]["p"]==w["v"][-i] and devices[d]["entry_mm"]==w["v"][-i],
                        "unreviewed port projection")
    for w in q["wires"]:
        if w["h"] in chain:
            continue
        pts = [tuple(Fraction(str(v)) for v in p[:2]) for p in w["v"]]
        for a,b in zip(pts,pts[1:]):
            _segment(a,b,legs.copy())
            for u,v in legs:
                for p,x,y in ((a,u,v),(b,u,v),(u,a,b),(v,a,b)):
                    if (p[0]-x[0])*(y[1]-x[1])==(p[1]-x[1])*(y[0]-x[0]):
                        require(not min(x,y)<=p<=max(x,y),"branch or touching unallocated line")
    return book


def _measures(obj,name,expected):
    """Compare only like references. Unit-bearing suffixes are authoritative."""
    for unit,factor in (("_m",1),("_mm",1000)):
        if name+unit in obj:
            require(number(obj[name+unit])==expected*factor,"contradictory "+name)


def _location(obj,scope,d,member=None,*,partial=False):
    # A view supplies insertions, not as-built elevations or socket pitches.
    # The additional wall boxes use the same local floor, not the feed port's height.
    extra = member is not None and obj["h"]!=d["device"]
    keys = set("h kind definition owner area p attributes transform tag layer xd nested z "
               "installation_z project_id drawing_id dwg_sha256 parent_path".split()) | scope.keys()
    expected = dict(device=obj["h"],type=obj["kind"],scope=scope["dwelling"],port=d["port"],
        reference=d["reference"],room=d["room"],wall=d["wall"],side=d["side"],
        floor_row=d["floor_row"],datum=d["datum"],method=d["method"],local=d["local"],
        prior=[],conflicts=[],openings=[],occupied=[],installation_z=None)
    if not extra:
        expected.update(entry_mm=d["entry_mm"],sources=d["sources"])
    if member:
        expected.update({k:member[k] for k in ("box","direction","source")})
    elif "box" in obj:
        require(text(obj["box"]),"ambiguous box")
    if type(obj.get("local")) is list:
        from dwelling_book import _local_xy
        _local_xy(scope.get("origin"),obj["p"],obj["local"])
        del expected["local"]
        keys.add("local")
    require(all(key_of(obj[k])==key_of(expected[k]) for k in expected.keys() & obj.keys()),
            "different terminal observation")
    if partial and not member and d["height_m"] is None:
        require(not {"height_m","height_mm","bottom_m","bottom_mm"} & obj.keys(),"unbound height")
        height = None
    else:
        height = number(member["bottom_m"] if member else d["height_m"])
    for k,value in (("height",height),("finish",number(d["finish_m"])),("slab",number(d["slab_m"]))):
        _measures(obj,k,value)
        keys.update((k+"_mm",k+"_m"))
    if d["reference"]=="bottom":
        _measures(obj,"bottom",height)
        keys.update(("bottom_mm","bottom_m"))
    if extra and ("height_m" in obj or "height_mm" in obj):
        require(obj.get("reference")=="bottom","unreferenced group height")
    if obj["kind"]=="panel":
        # Dimensions of the enclosure belong only to the per-core allowance.
        keys.update(("width_m","width_mm","box_height_m","box_height_mm"))
    if member:
        _measures(obj,"station",number(member["station_mm"])/1000)
        keys.update("station_mm station_m station_origin station_direction spacing_source".split())
    require(obj.keys()<=keys|expected.keys()|{"service","circuit","stock","power","box"},
            "unsupported installation evidence")


def _station_frame(g,symbols):
    # With no separate positions the reviewed assembly is the sole station frame.
    coords = [symbols[d["h"]] for d in g["members"]]
    measured = ["station_mm" in o or "station_m" in o for o in coords]
    require(all(measured) or not any(measured),"incomplete station chain")
    if any("station_origin" in o or "station_direction" in o for o in coords):
        for k in ("station_origin","station_direction"):
            require(all(measured) and text(coords[0].get(k))
                    and all(o.get(k)==coords[0][k] for o in coords),"mixed station frames")
    require(all(o.get("spacing_source",g["spacing"])==g["spacing"] for o in coords),
            "different spacing receipt")


def _competing_claim(record, boxes, devices):
    # Raw handles and enclosure keys belong to one pinned observation partition.
    # An area, floor label or dwelling string cannot prove a second installation.
    if "device" in record:
        require(handle(record["device"]) not in devices, "other object claims a served device")
    if "box" in record:
        require(_box_key(record["box"]) not in boxes, "other object claims this box")


def _outside(record, boxes, devices):
    _competing_claim(record,boxes,devices)
    require(not record.keys() & {"pipe_id","bundle","route","cores","reserve","allowance","events","vertical","material"}
            and record.get("openings",[])==[], "unresolved outside debit")
    for key in ("prior","conflicts","occupied"):
        claims=record.get(key,[])
        require(type(claims) is list,"unknown competing allocation")
        for claim in claims:
            require(type(claim) is dict and claim and claim.keys()<={"box","device"},
                    "unscoped competing allocation")
            _competing_claim(claim,boxes,devices)


def _ordinary_nested(obj,insert,attrs):
    if attrs:
        require(obj["kind"]=="socket" and obj.get("tag")=="X1" and len(attrs)==1
                and attrs[0].get("flags")=="9" and attrs[0].get("k")=="A"
                and attrs[0].get("owner",insert)==insert
                and attrs[0].get("v")=="带保护接点暗装插座","competing nested service")


def _nested(q,involved,occupied):
    # Definitions and their members may be seen from multiple insertions.
    definitions={obj["definition"] for obj in q["devices"]}
    roles={}
    for hit in q["hits"]:
        path=hit["path"]
        definitions.update(path[1::2])
        for i in range(2,len(path),2):
            roles[path[i]]=(path[i-1],path[i+1] if i+1<len(path) else None)
    seen={}
    for obj in q["devices"]:
        nested=obj.get("nested",[])
        require(type(nested) is list,"unreviewed nested use")
        children=set()
        for child in nested:
            require(type(child) is list and len(child)==3 and type(child[2]) is list,
                    "unknown nested attributes")
            insert,definition,attrs=child
            role=obj["definition"],definition
            require(handle(insert)==insert and handle(definition)==definition
                    and definition!=obj["definition"] and insert not in children
                    and roles.setdefault(insert,role)==role and seen.setdefault(insert,attrs)==attrs,
                    "unbound nested instance")
            children.add(insert)
            definitions.add(definition)
            ids=set()
            for attr in attrs:
                require(type(attr) is dict and attr.keys()<={"h","k","v","flags","owner"}
                        and attr.get("owner",insert)==insert and handle(attr.get("h"))==attr["h"]
                        and attr["h"] not in ids and roles.setdefault(attr["h"],(insert,None))==(insert,None),
                        "competing nested attribute")
                ids.add(attr["h"])
            if obj["h"] in involved:
                _ordinary_nested(obj,insert,attrs)
    require(definitions.isdisjoint(roles) and occupied.isdisjoint(definitions|roles.keys()),
            "nested identity collision")
    occupied.update(definitions|roles.keys())


def _inventory(q,ds,groups,f,book):
    chain={s["h"] for s in f["sections"]}
    # Do not let view-level contrary claims disappear inside a fresh source hash.
    scope=q["scope"]
    flags={"prior","occupied","conflicts","openings"}
    require(q.keys()<=set("scope devices wires hits arrows rows other".split())|flags
            and scope.keys()<=set("frame space snapshot sheet project building floor unit layout panel "
                                  "panel_ref revision parent dwelling residence underlay origin inner boundary dxf".split())|flags
            and all(o.get(k,[])==[] for o in (q,scope) for k in flags) and q.get("other",[])==[],
            "unresolved view evidence")
    members={d["h"]:d for g in groups for d in g["members"]}
    involved=set(ds)|set(members)
    boxes={}
    occupied={scope["frame"],*scope["parent"]}
    occupied.update(x["h"] for table in ("devices","arrows","wires","rows") for x in q[table])
    _nested(q,involved,occupied)
    from dwelling_book import _context
    for obj in q["devices"]:
        h=obj["h"]
        require(type(obj.get("attributes",[])) is list,"missing attributes")
        for attr in obj.get("attributes",[]):
            require(type(attr) is dict and attr.keys()<={"h","k","v","flags","owner"} and attr.get("owner",h)==h
                    and handle(attr.get("h"))==attr["h"] and attr["h"] not in occupied,
                    "competing attribute identity")
            occupied.add(attr["h"])
        if "transform" in obj:
            frame={k:v for k,v in scope.items() if k not in ("dwelling","layout","panel","panel_ref","floor")}
            _context(obj,frame,obj.get("owner"),D(str(obj["p"][2])))
        if h not in involved:
            continue
        box=members[h]["box"] if h in members else obj.get("box")
        if box is not None:
            require(_box_key(box) not in boxes,"reused enclosure")
            boxes[_box_key(box)]=h
        if "tag" in obj:
            require(obj["tag"]==("照明配电箱" if obj["kind"]=="panel" else "X1"),
                    "device label outside reviewed ordinary service")
        tags=set()
        for attr in obj.get("attributes",[]):
            require(set(attr)<=set("h k v flags owner".split())
                    and attr.get("k") in ("A","REMARK") and attr["k"] not in tags
                    and (obj.get("tag")==attr.get("v") and text(attr.get("v"))
                         if attr["k"]=="A" else attr.get("v")==""),
                    "unbound or competing attribute")
            tags.add(attr["k"])
    from dwelling_book import _end
    positions={_end(d["p"]) for d in q["devices"] if d["h"] in involved}
    positions.update(_end(p) for w in q["wires"] if w["h"] in chain for p in (w["v"][0],w["v"][-1]))
    for obj in q["devices"]:
        if obj["h"] not in involved:
            for g in groups:
                if obj.get("spacing_source")==g["spacing"] and g["spacing"] is not None:
                    require(obj.get("wall")==g["wall"] and obj.get("side")==g["side"],
                            "unbound station on the same receipt")
                    require("station_mm" in obj or "station_m" in obj,"missing outside station")
                    for key,scale in (("station_mm",1),("station_m",1000)):
                        if key in obj:
                            require(all(number(obj[key])*scale!=number(d["station_mm"]) for d in g["members"]),
                                    "competing wall station")
            require(_end(obj["p"]) not in positions,"competing insertion at served device")
            if obj.get("entry_mm") is not None:
                entry=obj["entry_mm"]
                require(type(entry) is list and len(entry)==3
                        and all(type(v) in (float,int) and D(str(v)).is_finite() for v in entry)
                        and _end(entry) not in positions,"competing opening at served device")
            _outside(obj,boxes,involved)
    extras={_end(x["p"]) for x in q["devices"] if x["h"] in members and x["h"] not in ds}
    for w in q["wires"]:
        if w["h"] in chain:
            continue
        require(not any(_end(pt) in extras for pt in (w["v"][0],w["v"][-1])),
                "unallocated line at adjacent socket")
        hits=[x for x in q["hits"] if x["edge"]==w["h"]]
        terminals={hit["device"] for hit in hits}
        linked=[w,*hits,*(d for d in q["devices"] if d["h"] in terminals and d["h"]!=scope["panel_ref"]),
                *(a for a in q["arrows"] if w["h"] in book["targets"][a["h"]])]
        if (scope["panel_ref"] in terminals
                or any("panel_ref" in obj and handle(obj["panel_ref"])==scope["panel_ref"] for obj in linked)):
            labels=[x[k] for x in linked for k in ("service","circuit","label") if k in x]
            require(all(type(v) is str and re.fullmatch("WL[1-9][0-9]*",v)
                        and v!="WL2" and v==labels[0] for v in labels),
                    "competing outlet on the same panel")
        _outside(w,boxes,involved)
    for hit in q["hits"]:
        if hit["edge"] not in chain:
            # A panel may legitimately feed another circuit. Explicit occupancy
            # claims on that contact still have to be disjoint.
            _outside({k:v for k,v in hit.items() if k!="device"},boxes,involved)
    for a in q["arrows"]:
        if a["h"]!=f["subject"]["arrow"]:
            _outside(a,boxes,involved)
    for row in q["rows"]:
        if row["h"]!=f["subject"]["row"]["h"]:
            _outside(row,boxes,involved)


def _route_claims(q,chain,f,ds,groups):
    # Explicit scoped claims must agree even if the submitted pins were regenerated.
    # Preserve opaque CAD metadata separately. It cannot attest an installation.
    shared = set(q["scope"]) | set("owner z parent_path project_id drawing_id dwg_sha256".split())
    paths = [(w,"h v area layer xd local bulge bulges") for w in q["wires"] if w["h"] in chain]
    paths += [(e,"edge end device path at error") for e in q["hits"] if e["edge"] in chain]
    paths += [(a,"h label tip") for a in q["arrows"] if a["h"]==f["subject"]["arrow"]]
    facts = dict(service="WL2",circuit="WL2",method="FC",interval=["0","1"],
                 stock=["BV","4","3","RPE25"],prior=[],conflicts=[],occupied=[])
    for obj,keys in paths:
        require(obj.keys()<=shared|set(keys.split())|facts.keys()|{"power","installation_z"}
                and obj.get("installation_z") is None
                and all(obj[k]==facts[k] for k in facts.keys() & obj.keys()),"unsupported route claim")
    powers = [g["power"] for g in groups]
    powered = [o for o,_ in paths]+[o for o in q["devices"] if o["h"] in ds]
    powers += [x["power"] for x in powered if "power" in x]
    require(all(x in ("220V","230V") and x==powers[0] for x in powers),"competing voltage")


def _groups(q,book,f,ds,groups,*,partial=False):
    symbols = {d["h"]:d for d in q["devices"]}
    scope = q["scope"]
    claimed = set()
    runs = []
    from dwelling_book import _context, _station
    walls = set()
    require(type(groups) is list, "unordered extensions")
    for g in groups:
        run = group(g,key_of(g))
        first = g["members"][0]
        h = first["h"]
        require(h in ds and h!=scope["panel_ref"] and run["wall_m"] is not None
                and g["scope"]==scope["dwelling"] and g["floor"]==scope["floor"]
                and g["wall"]==ds[h]["wall"] and g["side"]==ds[h]["side"]
                and ds[h]["port"]=="bottom" and number(first["bottom_m"])==number(ds[h]["height_m"])
                and g["room"]==ds[h]["room"]
                and g["arrivals"]==[e for e,k in f["ports"][h] if k=="in"]
                and g["departures"]==[e for e,k in f["ports"][h] if k=="out"],
                "foreign group or port")
        face = g["wall"],g["side"]
        require(face not in walls,"independent wall extents required")
        walls.add(face)
        plane = D(str(symbols[h]["p"][2]))
        for d in g["members"]:
            k = d["h"]
            require(k not in claimed and k in symbols and symbols[k]["area"]==scope["layout"]
                    and symbols[k]["kind"]=="socket" and (k==h or not book["by_device"][k]),
                    "already occupied wall device")
            obj = symbols[k]
            _context(obj,scope,symbols[h]["owner"],plane)
            _station(obj["p"],plane)
            require(sum(d0["p"]==obj["p"] for d0 in symbols.values())==1, "coincident insertions")
            _location(obj,scope,ds[h],d)
            require(obj.get("power",g["power"])==g["power"]
                    and obj.get("stock",g["stock"])==g["stock"],"different wall service")
            require(all(obj.get(n,"WL2")=="WL2" for n in ("circuit","service")),
                    "reused box or foreign circuit")
            claimed.add(k)
        _station_frame(g,symbols)
        runs.append(run)
    for k,d in ds.items():
        if k not in claimed:
            obj = symbols[k]
            _location(obj,scope,d,partial=partial)
    _inventory(q,ds,groups,f,book)
    return runs


def settle(observation,pin,chain,review,seal,placement,placement_pin):
    """Closed chain only. Side branches remain visible through feed()."""
    require(type(chain) in (list,tuple) or isinstance(chain,Iterator),"ordered components required")
    chain=tuple(chain)
    observation=deepcopy(observation)
    a = deepcopy(placement)
    fields(a,"feed devices allowance prior gaps groups sources levels")
    f = feed(observation,pin,chain,review,seal)
    s = f["subject"]["scope"]
    ds = a["devices"]
    require(key_of(a)==placement_pin and a["feed"]==key_of(f) and digest(a["sources"])
            and a["gaps"]==a["prior"]==[] and set(ds)==set(f["ports"])
            and not any(v for k,v in f["other_ends"].items() if k!=s["panel_ref"])
            and all(t["method"]=="FC" and t["pipe"]=="RPE25" for t in f["sections"])
            and set(a["levels"])==set(chain), "incomplete or branched run")
    book = _exclusive(observation,chain,ds)
    panel = ds[s["panel_ref"]]
    entry = a["allowance"]
    require(entry["panel"]==panel["device"] and entry["route"]==chain[0]
            and entry["endpoint"]==panel["port"],"foreign allowance")
    reserve = allowance(entry,key_of(entry))
    ports,changes,wall = [],[],[]
    with localcontext(Context(prec=220)):
        panel_obj = next(x for x in observation["devices"] if x["h"]==s["panel_ref"])
        _measures(panel_obj,"width",number(entry["width_m"]))
        _measures(panel_obj,"box_height",number(entry["height_m"]))
        levels = {}
        for h,d in ds.items():
            elevations = (number(d["finish_m"]),number(d["slab_m"]))
            require(levels.setdefault(d["local"],elevations)==elevations and text(d["wall"])
                    and text(d["room"]), "different elevations for same zone")
            require(d["floor"]==s["floor"] and d["device"]==h and d["datum"]==panel["datum"]
                    and d["type"]==("panel" if d is panel else "socket"), "foreign terminal")
            m = vertical(d,key_of(d))
            for edge,direction in f["ports"][h]:
                ports.append(dict(device=h,edge=edge,direction=direction,m=m,proof=key_of(d)))
        tops = {k:v[1] for k,v in levels.items()}
        last = None
        for t in f["sections"]:
            start,end = [ds.get(h) for h in t["ends"]]
            profile = a["levels"][t["h"]]
            changes.extend(_steps(t,profile,start,end))
            for z in profile:
                require(tops.setdefault(z["zone"],number(z["top_m"]))==number(z["top_m"]),
                        "contradictory slab table")
            if start is None:
                require(profile[0]["zone"]==last["zone"] and
                        number(profile[0]["top_m"])==number(last["top_m"]), "broken interval")
            last = profile[-1]
        _route_claims(observation,chain,f,ds,a["groups"])
        wall = _groups(observation,book,f,ds,a["groups"])
        length = D(f["projection"]["projected_m"])+sum(D(e["m"]) for e in ports)
        length += sum(abs(D(e["change_m"])) for e in changes)+sum(D(g["wall_m"]) for g in wall)
        return dict(feed=f,ports=ports,changes=changes,wall=wall,reserve=reserve,
                    proof=placement_pin,pipe_m=str(length),
                    wire_m=str(3*length+sum(D(e["m"]) for e in reserve)),
                    actual_box=None,actual_axis=None,procurement=None,formal=None)


def screen(q,pin,stations,seal):
    """Index touching projected symbol envelopes. Not proof of actual placement."""
    from dwelling_book import index_view, _context
    book = index_view(q,pin)
    require(type(stations) is list and key_of([pin,stations])==seal,"unbound wall observations")
    symbols = {d["h"]:d for d in q["devices"]}
    faces, seen, suggestions = {}, set(), []
    for item in stations:
        fields(item,"h wall face direction station_mm extent_mm source")
        h = item["h"]
        require(h in symbols and h not in seen and digest(item["source"])
                and symbols[h]["kind"]=="socket" and symbols[h]["area"]==q["scope"]["layout"]
                and all(text(item[k]) for k in ("wall","face","direction")), "ambiguous symbol")
        _context(symbols[h],q["scope"],symbols[q["scope"]["panel_ref"]].get("owner"),D(str(symbols[h]["p"][2])))
        seen.add(h)
        z = Fraction(number(item["station_mm"]))
        r = Fraction(number(item["extent_mm"]))/2
        require(r>0,"empty projected width")
        face = (item["wall"],item["face"],item["direction"])
        faces.setdefault(face,[]).append((z-r,z+r,h))
    for face,items in sorted(faces.items()):
        groups = []
        for a,b,h in sorted(items):
            if not groups or a>limit:
                groups.append([])
                limit=b
            limit=max(limit,b)
            groups[-1].append(h)
        for ids in groups:
            if len(ids)>1:
                suggestions.append(dict(members=ids,wall=list(face),source=seal,
                    contacts={h:book["by_device"][h] for h in ids},length_m=None,approval=None))
    return suggestions
