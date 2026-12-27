"""Isolated, non-additive design components. The external review is not a quantity grant."""
from copy import deepcopy
from decimal import Context, Decimal as D, localcontext
from itertools import pairwise, combinations
import argparse
import json
from pathlib import Path
import re
from math import dist

from contacts import CONTACT_EPSILON, residual
from dwelling_book import _end, _segment
from power_schedule import query as schedule
from residential_identity import residence, text
from socket_budget import fields, require, digest, key_of, handle
from socket_events import number, group
from tree_projection import study


def _read(data, review, names):
    fields(data, "version decision "+names)
    require(type(data["version"]) is int and data["version"] == 1 and digest(data["decision"])
            and digest(review) and review == key_of(data), "missing independent review binding")
    return deepcopy(data)


def _home(data):
    request, s = data["schedule"], data["scope"]
    inv = request["inventory"]
    ref = request.get("placement")
    report = schedule(request, key_of(request), reviewed_panel=ref["view"] if ref else None)
    v, = [v for v in inv["views"] if v["scope"]["sheet"] == s["sheet"]]
    actual = dict(v["scope"], dwelling=inv["dwelling"])
    if ref:
        require(ref["sheet"] == s["sheet"], "wrong placed view")
        actual.update(layout=inv["layout"], panel=request["rows"][0]["panel"],
                      panel_ref=ref["panel_ref"])
    panels = [d["h"] for d in v["devices"]
              if d["kind"]=="panel" and d["area"]==s["layout"]]
    require(panels == [s["panel_ref"]] and key_of(s) == key_of(actual) and residence(s, inv["layout"], inv["dwelling"])
            and s["parent"] == [] and s["unit"] == "mm", "wrong residential placement")
    view = dict(v, scope=s, rows=request["rows"])
    if ref:
        require(key_of(view) == ref["view"], "unreviewed panel placement")
    return report, view


def _mapped(data, report, view):
    s = view["scope"]
    q = data["schedule"]
    views = q["inventory"]["views"]
    sheets = {v["scope"]["sheet"] for v in views}
    frames = {v["scope"]["frame"] for v in views}
    require(all(r["sheet"] not in sheets and r["frame"] not in frames for r in q["rows"]),
            "plan and diagram collision")
    require(len(frames) == len(views) and len({w["h"] for w in view["wires"]})==len(view["wires"]),
            "duplicate drawing placement")
    for entity in [*q["geometry"].values(),*q["raw"].values()]:
        require(all(k.isascii() and k.isdigit() for k in entity)
                and entity.get("67",["0"]) == ["0"] and entity.get("410",["Model"]) == ["Model"],
                "foreign native layout")
    survey = data["survey"]
    fields(survey, "site source frames views diagram outlets")
    require(key_of(s) == survey["site"] and digest(survey["source"])
            and survey["frames"] == {v["scope"]["sheet"]:v["scope"]["frame"] for v in views}
            and survey["diagram"] == key_of(q["rows"])
            and survey["outlets"] == key_of([q["pools"],q["inventory"]["cards"],data["decision"]])
            and survey["views"] == {v["scope"]["sheet"]:key_of(v) for v in views},
            "changed observation register")
    for v in views:
        names = "project building floor revision sheet frame unit snapshot space underlay origin inner boundary parent layout panel panel_ref dxf"
        require(set(v) <= set("scope wires devices hits arrows rows other".split())
                and set(v["scope"]) <= set(names.split())
                and v.get("other",[]) == v.get("rows",[]) == [], "unmapped competing records")
        for objects, allowed in (
            (v["wires"], "h owner layer xd area v local bulge"),
            (v["devices"], "h owner area p kind layer xd attributes tag definition transform nested local installation_z"),
            (v["hits"], "edge end device path at error"),
            (v["arrows"], "h tip label")):
            for obj in objects:
                require(set(obj) <= set(allowed.split()), "unsupported raw record extension")
        for d in v["devices"]:
            _attributes(d["h"],d["attributes"])
            for child, _, attrs in d.get("nested",[]):
                _attributes(child,attrs)


def _attributes(owner, attrs):
    for a in attrs:
        require(set(a) <= {"h","k","v","flags","owner"} and a.get("owner",owner)==owner,
                "conflicting attribute owner")
    return [a["h"] for a in attrs]


def _projection(view, locs, cards, dd, loc, arrivals):
    """Confirm cross-view socket identity against independent paired insertions."""
    s = view["scope"]
    sockets = {d["h"]:d for d in view["devices"]
               if d["area"] == s["layout"] and d["kind"] == "socket"}
    def delta(left,right):
        a,b = locs[left],sockets[right]
        if a["kind"] != "socket" or a["area"] != s["layout"] or a["tag"] != b["tag"]:
            return None
        if any(a["transform"][k]!=b["transform"][k] for k in
               ("definition","rotation","base","normal","scale")):
            return None
        return tuple(x-y for x,y in zip(a["local"],b["local"]))

    ref = delta(loc,dd)
    require(ref is not None,"different socket orientation")
    match = {}
    for card in cards:
        for alias in card["aliases"]:
            h = alias["h"]
            if alias["view"] != s["sheet"] or h not in sockets:
                continue
            shift = delta(card["id"],h)
            if shift is not None and dist(shift,ref) <= CONTACT_EPSILON:
                match.setdefault(h,[]).append(card["id"])
    def separate(a,b):
        return all(dist(a[k],b[k]) > CONTACT_EPSILON for k in ("p","local"))

    peers = [(locs[v[0]],sockets[h]) for h,v in match.items()
             if len(v)==1 and separate(locs[v[0]],locs[loc]) and separate(sockets[h],sockets[dd])]
    independent = any(separate(l,r) and separate(p,q) for (l,p),(r,q) in combinations(peers,2))
    require(independent and match.get(dd) == [loc]
            and all(len(match.get(h,[])) == 1 for h in arrivals),
            "inconsistent cross-view socket placement")


def _ports(arm, q, view, report):
    inv = q["inventory"]
    views = inv["views"]
    dd,loc,box = arm["socket"],arm["location"],arm["box"]
    s = view["scope"]
    locator, = [v for v in views if v["scope"]["sheet"] == inv["location"]]
    locs = {d["h"]:d for d in locator["devices"]}
    if inv["location"] != s["sheet"]:
        _projection(view,locs,inv["cards"],dd,loc,arm["arrivals"])
    card = report["devices"][box]["evidence"]
    aliases = [c["id"] for c in inv["cards"] if c["id"] == dd or
               {"view":s["sheet"],"h":dd} in c["aliases"]]
    ct = arm["study"]["ct"]
    if ct is not None:
        require(ct["sheet"] not in {v["scope"]["sheet"] for v in views} |
                {r["sheet"] for r in q["rows"]}, "legend as service plan")
    require(locs[box]["kind"] == "other" and locs[loc]["kind"] == "socket"
            and aliases == [loc] and locs[loc].get("tag") == "X1"
            and (locs[box].get("tag") == "DD" or
                 [a["v"] for a in locs[box]["attributes"] if a["k"]=="$TEXT$"
                  and a["flags"]=="0"] == ["DD"]), "ambiguous DD identification")
    ns = set(q["raw"]) | {r[k] for r in q["rows"] for k in ("frame","panel_h")}
    for entity in q["raw"].values():
        ns.update(entity.get("330",[]))
    for v in views:
        ns.update((v["scope"]["frame"],v["scope"].get("underlay")))
        for o in v["devices"]+v["wires"]+v["arrows"]:
            ns.update((o["h"],o.get("owner"),o.get("definition")))
            for child, definition, attrs in o.get("nested",[]):
                ns.update([child,definition,*_attributes(child,attrs)])
            ns.update(a["h"] for a in o.get("attributes",[]))
        ns.update(h for hit in v["hits"] for h in hit["path"])
    profile = arm["study"]["panel"]["profile"]
    refs = [arm["note"],profile]
    if ct is not None:
        require(ct["scope"] == s["snapshot"], "foreign legend")
        refs.extend([ct["instance"],*_attributes(ct["instance"],ct["attrs"])])
    require(all(handle(h)==h for h in refs) and len(refs)==len(set(refs))
            and set(refs).isdisjoint(ns), "legend, profile or note reuses occupied handle")
    for d in (locs[box],locs[loc]):
        require(d.get("installation_z") is None and not
                {"reference","port","height_m","height_mm","bottom_m","bottom_mm"}.intersection(d),
                "explicit box connection needs review")
    authority = arm["reference"]
    fields(authority,"target source height_m panel_note location_card box_card walls")
    require(digest(authority["source"]) and authority["target"] ==
            [s["panel_ref"],inv["location"],box,loc,dd,arm["note"],profile]
            and authority["panel_note"]==arm["study"]["panel"]["note"]
            and authority["location_card"]==key_of(report["devices"][loc]["evidence"])
            and authority["box_card"]==key_of(card)
            and authority["walls"]==key_of(arm["arrivals"])
            and arm["legend"] == "底边距地"+authority["height_m"]+"米安装",
            "missing linked annotation")
    panel, = [c for c in inv["cards"] if c["id"] == s["panel_ref"] or
              {"view":s["sheet"],"h":s["panel_ref"]} in c["aliases"]]
    require(panel["installation"] is None and panel["height"] in (None,"见箱体原始资料，不能跨户照搬")
            and card["installation"] is None, "explicit panel or DD interface")
    power = report["devices"][loc]["evidence"]
    require(all(c["system"] in (None,"power") for c in (power,card,panel))
            and power["installation"] in (None,arm["note"]+"双尖端，箱内设置"),
            "different electrical system or socket position")
    if power["height"] is not None:
        require(power["category"] == "普通五孔插座" and power["installation"] is None
                and power["height"].startswith("底边") and
                arm["study"]["five"][2] == "底边距地"+power["height"][2:]+"m安装",
                "unresolved specific height for DD socket")
    if card["height"] is not None:
        require(re.fullmatch(r"[0-9A-F]+图例底边"+re.escape(authority["height_m"])+"，非接口",card["height"]),
                "different DD height")
    require(all(report["devices"][h]["evidence"]["circuit"] in (None,"WL2")
                for h in (loc,box)), "conflicting DD circuit")


def _geometry(view, route):
    # Test the selected intervals against the entire observed plan, even outside pools.
    lines = {w["h"]:w["v"] for w in view["wires"]}
    contacts = {(x["edge"],x["end"],x["device"]) for x in view["hits"]}
    for h in route:
        v = lines[h]
        for device in view["devices"]:
            point = device["p"]
            if any(residual(point,pair)[0] <= CONTACT_EPSILON for pair in pairwise(v)):
                require(any(dist(point,v[-i]) <= CONTACT_EPSILON and
                            (h,i,device["h"]) in contacts for i in (0,1)),
                        "unresolved interior device or missing insertion contact")
        for n,(a,b) in enumerate(pairwise(v)):
            require(all(residual(p,[a,b])[0] > CONTACT_EPSILON for j,p in enumerate(v)
                        if j not in (n,n+1)), "self contact on native path")
            seg = _end(a)[:2],_end(b)[:2]
            for k,points in lines.items():
                if k == h:
                    continue
                for c,d in pairwise(points):
                    _segment(_end(c)[:2],_end(d)[:2],[seg])
                for p in (points[0],points[-1]):
                    if p != v[0] and p != v[-1]:
                        require(residual(p,[a,b])[0] > CONTACT_EPSILON, "unresolved T contact")
                for p in (v[0],v[-1]):
                    if p != points[0] and p != points[-1]:
                        require(all(residual(p,pair)[0]>CONTACT_EPSILON for pair in pairwise(points)),
                                "unresolved end contact")


def _feed(feed, report, view):
    fields(feed, "row code leader first source conflicts prior background arm")
    label, first, s = feed["code"], feed["first"], view["scope"]
    row = report["rows"][label]
    pool, = [p for p in report["pools"] if p["labels"] == [label] and p["sheet"] == s["sheet"]]
    require(pool["landings"] == [[first]] and pool["leader"]["h"] == feed["leader"]
            and "no_unique_landing" not in pool["holds"] and key_of(row) == feed["row"]
            and digest(feed["source"]) and feed["prior"] == feed["conflicts"] == [],
            "unresolved feed or repeated claim")
    service = row["purpose"]
    allowed = {"普通插座+弱电箱电源": {("4","RPE25","FC/WC")},
               "厨房插座": {("4","RPE25","CC/WC")},
               "空调室外机": {("6","RPE32","FC/WC"),("10","RPE32","FC/WC")}}
    require(row["model"] == "BV" and row["n"] == 3 and
            (row["size"],row["pipe"],row["laying"]) in allowed.get(service, ())
            and (service == "普通插座+弱电箱电源") == (feed["arm"] is not None),
            "unsupported system application")
    bg = feed["background"]
    if bg != {}:
        require(bg == {"1001":["linenum","ltype","ldm","lmeth","linst","lnoar","lnorm","weakwirenum"],
                       "1000":["WP1","YJV","25","SC","CC","4x16","1",""]},
                "unreviewed background material")
    return row, pool


def _continuous(edges, first, side):
    """Walk away from one endpoint. Never step through a device or invent a gap."""
    h = first
    route = []
    while True:
        require(h not in route, "loop")
        route.append(h)
        e = edges[h]
        require(len(e["devices"][side]) <= 1, "competing device")
        joint = e["nodes"][side]
        if e["devices"][side] or len(joint) != 2:
            return route
        (k,i), = [x for x in joint if x != [h,side]]
        if k not in edges or edges[k]["devices"][i]:
            return route
        require(edges[k]["native"]["v"][-i] == e["native"]["v"][-side], "open joint")
        h,side = k,1-i


def _arrival(basis, terminal, view, trial, level, finish):
    fields(basis, "device edge floor walls")
    h,d = terminal["edge"],terminal["device"]
    dev, = [o for o in view["devices"] if o["h"] == d]
    s = view["scope"]
    i = terminal["index"]
    require(basis["floor"] == s["floor"] and basis["edge"] == h and basis["device"] == d
            and terminal["role"] == "five" and len(trial["edges"][h]["witnesses"][i]) == 1
            and len(basis["walls"]) == 2, "wrong outlet reference")
    point = dev["local"]+[0]
    sources, spans = set(),set()
    for wall in basis["walls"]:
        fields(wall,"snapshot path raw scope")
        line = wall["raw"]
        fields(line,"h t l visible v closed")
        a,b = line["v"]
        require(wall["scope"] == key_of(s) and type(wall["path"]) is list and wall["path"]
                and len(set([*wall["path"],line["h"]]))==len(wall["path"])+1
                and all(handle(k)==k for k in [*wall["path"],line["h"]])
                and digest(wall["snapshot"]) and wall["snapshot"] not in (s["snapshot"],s["dxf"])
                and line["visible"] is True and line["closed"] is False
                and line["t"] == "LWPOLYLINE" and line["l"].endswith("$A-Wall")
                and a != b and a[2] == b[2] == 0 and len(a)==len(b)==3
                and residual(point,[a,b])[0] <= CONTACT_EPSILON,"unverified outlet wall")
        sources.add(wall["snapshot"])
        spans.add(tuple(sorted((_end(a),_end(b)))))
    require(len(sources)==2 and len(spans)==1,"duplicate architectural reference")
    return h,i,d,level,finish+number(terminal["height_m"])


def _outlet(terminal, cards, sheet):
    h = terminal["device"]
    possible = [v["evidence"] for k,v in cards.items()
                if k == h or {"view":sheet,"h":h} in v["evidence"]["aliases"]]
    require(possible, "unmapped terminal")
    for card in possible:
        kind = "CT" if terminal["role"]=="CT" else "X1"
        require(card["model"] == kind and card["installation"] is None
                and card["system"] in (None,"power"), "different outlet type")
        if card["height"] is not None:
            m = re.fullmatch(r"底边([0-9.]+)",card["height"])
            require(m and number(m[1]) == number(terminal["height_m"]), "different outlet height")


def _dd(arm, report, view, edges, first):
    fields(arm, "study box location socket legend rule contract ports floor note basis source exceptions arrivals datum reference")
    x, s, dd = arm["study"],view["scope"],arm["socket"]
    fields(x,"group floor panel source five ct weak")
    require(arm["rule"] == "1A" and arm["contract"] == "attachment2/QD.007"
            and arm["exceptions"] == [] and digest(arm["source"])
            and arm["basis"] == key_of([s,x]) and arm["floor"] == s["floor"]
            and x["weak"].keys() == {dd} and x["weak"][dd]["leader"] == arm["note"]
            and all(o["source"] == x["source"] for o in (x["weak"][dd],x["floor"],x["panel"])),
            "unbound box policy")
    datum = arm["datum"]
    fields(datum,"floor finish_m slab_m evidence placement")
    require(digest(datum["evidence"]) and datum["placement"] == key_of(s)
            and all(datum[k] == x["floor"][k] for k in ("floor","finish_m","slab_m")),
            "different slab or datum")
    plan = dict(x, view=view, pin=key_of(view))
    trial = study(plan,key_of(plan))
    root = s["panel_ref"]
    location, box = arm["location"],arm["box"]
    cards = report["devices"]
    ref = cards[location]["evidence"]
    require(cards[location]["area"] == cards[box]["area"] == s["layout"]
            and cards[box]["evidence"]["model"] == "DD" and ref["model"] == "X1"
            and (location == dd or dict(view=s["sheet"],h=dd) in ref["aliases"])
            and box not in (location,dd,root) and trial["first"]["first"] == first
            and trial["open_heights"] == [dd] and set(trial["edges"]) <= edges.keys(),
            "different DD, location or panel")
    ports = arm["ports"]
    actual = [(hit["edge"], hit["end"]) for hit in view["hits"] if hit["device"] == dd]
    require(type(ports) is list and len(ports) in (2,3) and len(set(ports)) == len(ports)
            and sorted(set(actual)) == sorted((e["edge"],e["index"]) for e in trial["end_scenarios"]
                                              if e["device"] == dd)
            and sorted(ports) == sorted(trial["incident"][dd]) and first in ports
            and set(trial["edges"][first]["ends"]) == {root,dd}, "incomplete DD port inventory")
    height = re.fullmatch(r"底边距地([0-9.]+)米安装",arm["legend"])
    require(height and number(height[1]) > 0, "missing box-bottom legend")
    floor = x["floor"]
    level = number(floor["slab_m"])
    finish = number(floor["finish_m"])
    require(finish >= level, "wrong floor reference")
    vertical, route, terminals = [],[first],set()
    arrivals = arm["arrivals"]
    require(type(arrivals) is dict,"invalid wall inventory")
    for h in sorted(ports):
        e = edges[h]
        i, = [j for j,p in enumerate(e["paths"]) if dd in p]
        require(len(e["nodes"][i]) == 1 and set(e["paths"][i]) == {dd}, "shared corner")
        bottom = finish+number(height[1])
        vertical.append((h,i,dd,level,bottom) if h==first else (h,i,dd,bottom,level))
        if h != first:
            run = _continuous(edges,h,1-i)
            terminal, = [a for a in trial["end_scenarios"] if a["edge"] == run[-1]
                         and a["device"] != dd]
            require(terminal["area"] == s["layout"] and terminal["role"] in ("CT","five")
                    and terminal["device"] not in terminals, "ambiguous arm")
            _outlet(terminal,cards,s["sheet"])
            terminals.add(terminal["device"])
            if terminal["device"] in arrivals:
                vertical.append(_arrival(arrivals[terminal["device"]],terminal,view,trial,level,finish))
            route.extend(run)
    require(arrivals.keys() <= terminals,"foreign arrival")
    panel, = [e for e in trial["end_scenarios"] if e["device"] == root]
    require(panel["edge"] == first and set(route) <= trial["edges"].keys(), "other feed")
    vertical.append((first,panel["index"],root,finish+number(panel["height_m"]),level))
    trial["dd_basis"] = dict(socket=dd,location=location,box=box,legend=arm["legend"],
                             note=arm["note"],retained_locator=ref,
                             method="DD bottom by specific leader, no extra socket or box")
    return route, vertical, D(trial["if_one_reserve_m"]), trial


def _measure(feed, report, view, intervals, used):
    row,pool = _feed(feed,report,view)
    s, first = view["scope"],feed["first"]
    edges = {e["h"]:e for e in report["edges"] if e["h"] in pool["edges"]}
    if feed["arm"] is not None:
        route,vertical,reserve,trial = _dd(feed["arm"],report,view,edges,first)
    else:
        route = list(reversed(_continuous(edges,first,0)))+_continuous(edges,first,1)[1:]
        vertical,reserve,trial = [],None,None
    _geometry(view,route)
    events = []
    cores = ("L","N","PE")

    def record(h,kind,i,device,meters,start=None,end=None,core=None):
        ident = key_of([s["snapshot"],s["parent"],edges[h]["native"]["owner"],h,kind,i,core])
        require(ident not in used and meters > 0, "zero or duplicated material interval")
        used.add(ident)
        events.append(dict(identity=ident,edge=h,kind=kind,end=i,device=device,
                           from_m=start,to_m=end,pipe_m=None if core else str(meters),
                           wire_m={c:str(meters) for c in ([core] if core else cores)},
                           actual_axis=None,outer_diameter=None,port=None))

    for h in route:
        e = edges[h]
        w = e["native"]
        require(w["area"] == s["layout"] and (h == first or not e["direct"])
                and w["xd"] == feed["background"] and
                all(len(end)<=1 and all(d["area"] == s["layout"] for d in end)
                    for end in e["devices"]), "unreviewed span")
        for end in e["devices"]:
            for device in end:
                require(text(device["kind"]) and device["kind"] in {"panel","socket","other"}
                        and ((device["kind"]=="panel") == (device["h"]==s["panel_ref"])),
                        "unknown or competing device")
                for name, card in report["devices"].items():
                    claim = card["evidence"]
                    if name == device["h"] or {"view":s["sheet"],"h":device["h"]} in claim["aliases"]:
                        require(claim["circuit"] in (None,row["label"]), "conflicting device assignment")
        for obj in [w,*(o for end in e["devices"] for o in end)]:
            require(all(obj.get(k,row["label"]) == row["label"] for k in ("service","circuit"))
                    and obj.get("installation_z") is None
                    and all(obj.get(k,"bottom")=="bottom" for k in ("port","reference")) and
                    obj.get("stock",[row["model"],row["size"],"3",row["pipe"]])
                    == [row["model"],row["size"],"3",row["pipe"]], "opposing local instruction")
        for a,b in pairwise(w["v"]):
            require(a != b, "zero leg")
            _segment(_end(a)[:2],_end(b)[:2],intervals)
        record(h,"horizontal",None,None,D(e["native_m"]))
    for h,i,d,a,b in vertical:
        record(h,"vertical",i,d,abs(a-b),str(a),str(b))
    if reserve is not None:
        for c in cores:
            record(first,"allowance",None,s["panel_ref"],reserve,core=c)
    pipe = sum(D(e["pipe_m"]) for e in events if e["pipe_m"] is not None)
    wire = sum(D(x) for e in events for x in e["wire_m"].values())
    return dict(row=row,leader=pool["leader"],edges=route,events=events,pipe_m=str(pipe),
                wire_m=str(wire),complete=None,study=trial)


def _ledger(partial, view):
    """Index the selected disjoint intervals only. One native edge may have many events."""
    wires = {w["h"]:w for w in view["wires"]}
    locations, materials = {}, {}
    for code, part in partial.items():
        row = part["row"]
        for e in part["events"]:
            ident, h = e["identity"], e["edge"]
            locations[ident] = None
            entries = [("wire:"+row["model"]+":"+row["size"],c,m) for c,m in e["wire_m"].items()]
            if e["pipe_m"] is not None:
                entries.append(("pipe:"+row["pipe"],None,e["pipe_m"]))
                points = wires[h]["v"]
                if e["end"] is not None:
                    points = [points[-e["end"]]]
                locations[ident] = dict(edge=h, vertices_mm=deepcopy(points), end=e["end"],
                                        from_m=e["from_m"], to_m=e["to_m"],
                                        construction_axis=None, real_interface=None)
            for spec, core, m in entries:
                entries_by_spec = materials.setdefault(spec,dict(entries=[]))["entries"]
                entries_by_spec.append(dict(event=ident,circuit=code,core=core,m=m))
    for item in materials.values():
        item["m"] = str(sum(D(v["m"]) for v in item["entries"]))
    return materials, locations


def query(data, review):
    try:
        with localcontext(Context(prec=220)):
            data = _read(data,review,"scope schedule feeds survey")
            report, view = _home(data)
            _mapped(data,report,view)
            partial, intervals, used = {}, [], set()
            require(type(data["feeds"]) is list, "feed list required")
            for feed in sorted(data["feeds"],key=lambda f:f["code"]):
                code = feed["code"]
                require(code not in partial, "repeated outgoing")
                if feed["arm"] is not None:
                    _ports(feed["arm"], data["schedule"],view,report)
                partial[code] = _measure(feed,report,view,intervals,used)
            covered = {h for p in partial.values() for h in p["edges"]}
            materials, locations = _ledger(partial,view)
            return dict(review=review,scope=data["scope"],partial=partial,observation=report,
                        materials=materials,locations=locations,
                        unmeasured=sorted(({e["h"] for e in report["edges"]} |
                                           {w["h"] for w in view["wires"]})-covered),
                        total=None,formal=None,procurement=None,actual_panel_allowance=None,
                        formal_coverage=None,installed=None,aggregatable=False)
    except (TypeError,KeyError,IndexError,AttributeError,ArithmeticError) as error:
        raise ValueError("invalid component evidence") from error


def replay(data, review, result):
    actual = query(data,review)
    require(key_of(actual) == key_of(result), "changed component record")
    return actual

def _wall(a, review):
    a = _read(a,review,"group circuit rule dimension_mm project_mm existing replaces conflicts")
    g = a["group"]
    require(a["rule"] == "2A" and not a["conflicts"] and a["conflicts"] == []
            and (a["circuit"] is None or digest(a["circuit"])), "unresolved adjacency")
    require(type(a["replaces"]) is list and (a["existing"] is None or type(a["existing"]) is dict),
            "invalid connection history")
    require(len(g["members"]) == 2 and g["spacing"] is not None, "one pair required")
    measured = group(g,key_of(g))
    left,right = g["members"]
    require(number(left["bottom_m"]) == number(right["bottom_m"]), "different wall heights")
    refs = [left["h"],right["h"]]
    links = g["arrivals"]+g["departures"]
    x, old = a["existing"],a["replaces"]
    require(type(old) is list and (not old or x is None), "competing histories")
    if x is not None:
        fields(x,"members source id path_m")
        require(x["members"] in (refs,refs[::-1]) and digest(x["source"])
                and digest(x["id"]) and x["id"] not in links and number(x["path_m"])>0,
                "unverified existing connection")
        kind, change = "retained",D(0)
    else:
        pitch = a["dimension_mm"] if a["dimension_mm"] is not None else a["project_mm"]
        require(number(pitch)>0 and (a["dimension_mm"] is not None or number(pitch)==D("100")),
                "unresolved spacing")
        if g["reason"]=="dimension":
            require(a["dimension_mm"] is not None and number(pitch)==D(measured["wall_m"])*1000,
                    "different measured spacing")
        kind, change = "add",number(pitch)/1000
        if old:
            kind = "replace"
            require(len(old)==2 and {v["device"] for v in old}==set(refs)
                    and {v["direction"] for v in old}=={"down","up"}
                    and len({v["id"] for v in old})==2 and len({v["span"] for v in old})==1
                    and len({(v["finish_m"],v["slab_m"]) for v in old})==1,"incomplete replacement")
            for v in old:
                fields(v,"id device direction finish_m slab_m span source floor group")
                require(v["floor"]==g["floor"] and v["group"]==key_of(g)
                        and all(digest(v[k]) and v[k] not in links for k in ("span","id","source"))
                        and number(v["finish_m"])>=number(v["slab_m"]), "foreign wall event")
                change -= number(v["finish_m"])+number(left["bottom_m"])-number(v["slab_m"])
    return dict(kind=kind,review=review,delta_pipe_m=str(change),delta_wire_m=str(change*3),
                study_only=a["circuit"] is None,actual_spacing=None,formal=None,total=None,
                aggregatable=False)


def wall_adjustment(data, review):
    try:
        with localcontext(Context(prec=220)):
            return _wall(data,review)
    except (TypeError,KeyError,IndexError,AttributeError,ArithmeticError) as error:
        raise ValueError("invalid wall evidence") from error


def _json(path):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "duplicate JSON key")
        return result
    return json.loads(Path(path).read_bytes(),object_pairs_hook=unique)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=["query","wall","replay"])
    parser.add_argument("input")
    parser.add_argument("review")
    parser.add_argument("record",nargs="?")
    args = parser.parse_args()
    try:
        require((args.record is not None) == (args.action == "replay"), "record required only for replay")
        inp = _json(args.input)
        result = (replay(inp,args.review,_json(args.record)) if args.record else
                  (wall_adjustment if args.action == "wall" else query)(inp,args.review))
        print(json.dumps(result,allow_nan=False))
    except (ValueError,OSError) as error:
        parser.error(str(error))
