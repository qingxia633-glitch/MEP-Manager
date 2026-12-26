"""Audited quantities of a single radial FC run. No implied device wiring."""
from copy import deepcopy
from decimal import Decimal as D, localcontext, Context
from fractions import Fraction
import re

from socket_budget import digest, feed, fields, handle, key_of, require, text


def number(x):
    require(text(x) and re.fullmatch(r"-?[0-9]{1,10}(?:\.[0-9]{1,12})?",x), "unknown unit value")
    return D(x)


def _verify(q,pin,keys):
    fields(q,keys)
    require(key_of(q)==pin and digest(q["source"]), "missing reviewed evidence")


def group(request,pin):
    """Investigate a single wall group on independently reviewed assembly evidence."""
    g = deepcopy(request)
    _verify(g,pin,"scope row power stock wall side floor room source reason members openings arrivals "
                  "departures special occupied connection spacing form inventory")
    items = g["members"]
    require(g["connection"]=="wall" and type(items) is list and len(items)>=2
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
                and d["box"] not in boxes and digest(d["source"]) and d["service"]==g["row"]
                and d["stock"]==g["stock"] and text(d["direction"])
                and d["direction"]==items[0]["direction"]
                and all(text(g[k]) and d[k]==g[k] for k in ("power","scope","room","floor","wall","side")),
                "competing location or identity")
        boxes.add(d["box"])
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


def vertical(p,pin):
    fields(p,"device floor local wall room entry_mm side datum reference floor_row finish_m slab_m height_m type port method "
             "sources prior conflicts")
    require(type(p["entry_mm"]) is list and len(p["entry_mm"])==3
            and all(type(v) in (float,int) and D(str(v)).is_finite() for v in p["entry_mm"])
            and text(p["room"]) and text(p["wall"]), "unlocated opening")
    fields(p["sources"],"finish slab installation wall port datum")
    require(key_of(p)==pin and all(map(digest,p["sources"].values()))
            and p["floor"]==p["floor_row"] and p["method"]=="FC" and p["prior"]==p["conflicts"]==[]
            and handle(p["device"])==p["device"] and p["type"] in ("panel","socket")
            and p["port"] in ("bottom","top","side","center") and p["reference"]==p["port"]
            and all(text(p[k]) for k in ("floor","local","side","datum")), "unknown effective opening")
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
                require(symbols[d]["p"]==w["v"][-i] and key_of(devices[d]["entry_mm"])==key_of(w["v"][-i]),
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


def _groups(q,book,f,ds,groups):
    symbols = {d["h"]:d for d in q["devices"]}
    scope = q["scope"]
    claimed = set()
    runs = []
    from dwelling_book import _context, _station
    boxes = set()
    walls = set()
    require(type(groups) is list, "unordered extensions")
    for g in groups:
        run = group(g,key_of(g))
        first = g["members"][0]
        h = first["h"]
        require(h in ds and h!=scope["panel_ref"] and run["wall_m"] is not None
                and g["scope"]==scope["dwelling"] and g["floor"]==scope["floor"]
                and g["wall"]==ds[h]["wall"] and g["side"]==ds[h]["side"]
                and ds[h]["port"]=="bottom" and first["bottom_m"]==ds[h]["height_m"]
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
            require(obj.get("installation_z") is None and all(obj.get(n,d[n])==d[n] for n in
                    ("wall","room","side","stock","direction","power","box","bottom_m")),
                    "conflicting group observation")
            require(d["box"] not in boxes and all(obj.get(n,"WL2")=="WL2" for n in ("circuit","service")),
                    "reused box or foreign circuit")
            boxes.add(d["box"])
            claimed.add(k)
        runs.append(run)
    return runs


def settle(observation,pin,chain,review,seal,placement,placement_pin):
    """Closed chain only. Side branches remain visible through feed()."""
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
        levels = {}
        for h,d in ds.items():
            obj = next(x for x in observation["devices"] if x["h"]==h)
            common = obj.keys() & d.keys()
            if type(obj.get("local")) is list:
                # The locator's local XY and the schedule's zone have different domains.
                from contacts import CONTACT_EPSILON
                origin = s.get("origin")
                require(type(origin) is list and len(origin)==len(obj["local"])==2
                        and all(type(a) in (int,float) and type(b) in (int,float)
                                and abs(D(str(a))+D(str(b))-D(str(x)))<=D(str(CONTACT_EPSILON))
                                for a,b,x in zip(obj["local"],origin,obj["p"])), "wrong local coordinate")
                common.remove("local")
            require(all(key_of(obj[k])==key_of(d[k]) for k in common if k!="type"),
                    "different terminal observation")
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
