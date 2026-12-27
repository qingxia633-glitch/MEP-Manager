"""One pinned household. Separate native paths, panel text and location candidates."""
from decimal import Context, Decimal as D, localcontext
from itertools import pairwise
import re

from branch_trace import CONTACT, _join, _contact, decode, touch
from interval_geometry import Segment, segments, decimal, dot, sub
from contacts import CONTACT_EPSILON, residual
from dwelling_book import _local_xy, _context
from equipment_schedule import inventory
from socket_budget import digest, fields, handle, key_of, require, text


def _row_cells(raw, rows):
    # One column of circuit numbers. The entire text band must be local to
    # that row. Only unrotated left-aligned text and unit insertions here.
    def single(obj,k):
        val,=obj[k]
        x=D(val)
        require(x.is_finite(),"invalid diagram coordinate")
        return x

    def position(path):
        obj=raw[path[-1]]
        require(not {"50","51","72","73","210","220","230"}.intersection(obj),
                "unsupported text alignment")
        x,y=single(obj,"10"),single(obj,"20")
        if len(path)>1:
            ref=raw[path[0]]
            require(not {"41","42","43","50","210","220","230"}.intersection(ref),
                    "unsupported table transform")
            x,y=x+single(ref,"10"),y+single(ref,"20")
        return x,y

    column=None
    levels=[]
    for row in rows:
        cell=raw[row["h"]]
        width=single(cell,"40")
        x,y=position([row["h"]])
        if column is None:
            column=x
        require(width>0 and abs(x-column)<width/2 and
                all(abs(y-z)>width+w for z,w in levels),"competing table row")
        levels.append((y,width))
        for name,path in row["traces"].items():
            u,v=position(path)
            require(abs(v-y)<width/2 and
                    (u<x if name in (row["breaker"],"L.N.PE") else
                     u==x if name==row["label"] else u>x),"misaligned schedule evidence")


def _system(raw, rows, layout, owner):
    require(type(rows) is list and rows, "missing panel rows")
    occupied, refs, labels = set(), set(), {}
    first = rows[0]

    def entity(h, kind, parent):
        require(handle(h) == h and h in raw, "unbound native cell")
        r = raw[h]
        require(r["0"] == [kind] and r["5"] == [h] and r["330"] == [parent]
                and r.get("60", ["0"]) == ["0"], "foreign or hidden entity")
        refs.add(h)
        return r

    def cell(path, value):
        require(type(path) is list and len(path) in (1,3) and len(set(path)) == len(path)
                and tuple(path) not in occupied and text(value), "ambiguous system reference")
        occupied.add(tuple(path))
        parent = owner
        if len(path) == 3:
            ins, parent, _ = path
            ref = entity(ins,"INSERT",owner)
            definition = raw[parent]
            require(handle(parent) == parent and definition["0"] == ["BLOCK_RECORD"]
                    and definition["5"] == [parent] and definition["2"] == ref["2"]
                    and ins in definition["331"], "foreign table instance")
            refs.add(parent)
        require(entity(path[-1],"TEXT",parent)["1"] == [value], "inconsistent system text")

    entity(first["frame"],"INSERT",owner)
    cell([first["panel_h"]], first["panel"])
    for r in rows:
        fields(r, "label h layout panel frame sheet breaker use purpose traces source panel_h n model size pipe laying")
        label = r["label"]
        require(all(first[k] == r[k] for k in ("panel","panel_h","frame","sheet"))
                and text(r["sheet"]) and r["layout"] == layout and digest(r["source"])
                and re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]*", label) and label not in labels
                and r["use"] in {r["purpose"],"socket"} and r["traces"].get(label) == [r["h"]],
                "foreign or repeated panel row")
        base = {label, r["purpose"], r["breaker"], "L.N.PE"}
        require(len(base) == 4 and base <= r["traces"].keys(), "missing system cells")
        specs = set(r["traces"]) - base
        if specs:
            require(type(r["n"]) is int and r["n"] > 0 and text(r["model"]) and text(r["pipe"])
                    and re.fullmatch(r"[1-9][0-9]*(?:\.[0-9]+)?",r["size"])
                    and r["laying"] in ("FC/WC","CC/WC"), "missing row expression")
            wire = f'{r["model"]}-{r["n"]}x{r["size"]}-{r["pipe"]}-WC'
            method = r["laying"].split("/")[0]
            require(specs == {wire,method} or (len(specs) == 1 and
                    next(iter(specs)).split() == [wire,method]), "unreviewed material expression")
        else:
            require(all(r[k] is None for k in ("model","n","size","laying","pipe")),
                    "invented system specification")
        for name, path in r["traces"].items():
            cell(path, name)
        labels[label] = r
    _row_cells(raw,rows)
    return labels, refs


def _bindings(views, raw, owner, inv, panel):
    # This adapter covers direct ModelSpace observations from one DXF only.
    occupied = {owner}
    leaders = {}
    for v in views:
        s = v["scope"]
        require(s.get("panel") in (None,panel) and s.get("dwelling",inv["dwelling"])==inv["dwelling"],
                "other dwelling or panel")
        if s.get("panel_ref") is not None:
            require(any(d["h"]==s["panel_ref"] and d["kind"]=="panel" and d["area"]==inv["layout"]
                        for d in v["devices"]), "foreign panel reference")
        for obj in v["arrows"]+v["hits"]:
            _context(obj,dict(s,dwelling=inv["dwelling"]),owner if "owner" in obj else None,D(0))
        bounds = s.get("boundary")
        if bounds is not None:
            require(len(bounds)==4 and all(len(p)==3 for p in bounds), "invalid view extent")
            xs,ys = ({p[i] for p in bounds} for i in (0,1))
            require(len(xs)==len(ys)==2 and len({tuple(p[:2]) for p in bounds})==4,
                    "not a rectangular observation window")
        for item in [dict(h=s["frame"]), *v["devices"], *v["wires"],
                     *(a for d in v["devices"] for a in d["attributes"])]:
            h = item["h"]
            require(handle(h)==h and h not in occupied and not item.get("legend_sample")
                    and not item.get("hidden"), "repeated identity or hidden sample")
            occupied.add(h)
        for d in v["devices"]:
            if "origin" in s or "local" in d:
                _local_xy(s["origin"],d["p"],d["local"])
        if bounds is not None:
            points = [d["p"] for d in v["devices"]] + [p for w in v["wires"] for p in w["v"]]
            require(all(min(xs)<=p[0]<=max(xs) and min(ys)<=p[1]<=max(ys) for p in points),
                    "wrong frame")
        for arrow in v["arrows"]:
            h = arrow["h"]
            require(h not in leaders,"replayed annotation")
            leaders[h] = s["sheet"]
    definitions = {d["definition"] for v in views for d in v["devices"]}
    members = {h for v in views for hit in v["hits"] for h in hit["path"][1:]}
    require((definitions | members).isdisjoint(occupied | raw.keys() | leaders.keys())
            and not occupied.intersection(raw) and not occupied.intersection(leaders)
            and all(raw[h]["0"]==["ACAD_PROXY_ENTITY"] for h in raw.keys() & leaders.keys()),
            "conflicting identity")
    return leaders


def _original(e, r):
    w = e["native"]
    require(r["0"]==["LWPOLYLINE"] and r["5"]==[w["h"]] and r["330"]==[w["owner"]]
            and r["8"]==[w["layer"]] and r["90"]==[str(len(w["v"]))]
            and r["70"]==["0"] and r.get("60",["0"])==["0"]
            and not {"210","220","230"}.intersection(r)
            and all(D(z)==0 for k in ("38","42") for z in r.get(k,[]))
            and all(r.get(k,[])==w["xd"].get(k,[]) for k in ("1000","1001"))
            and all(float(x)==p[0] and float(y)==p[1]
                    for p,x,y in zip(w["v"],r["10"],r["20"],strict=True)),
            "native geometry or attributes changed")


def _path(w, s):
    v = w["v"]
    require(not any(w.get(k) for k in ("hidden","closed","bulge","bulges"))
            and all(p[2] == 0 for p in v), "only visible, flat, open linear segments")
    if "origin" in s or "local" in w:
        require(len(v) == len(w["local"]), "incomplete projection")
        for p, xy in zip(v, w["local"]):
            _local_xy(s["origin"], p, xy)
    return sum(sum((D(str(x))-D(str(y)))**2 for x,y in zip(a,b)).sqrt()
               for a,b in pairwise(v))/1000


def _observe(pool, book, labels, raw, used, owner, layout):
    fields(pool,"sheet source layout labels edges arrows")
    v = book["observation"]
    s = v["scope"]
    names, leaders, group = pool["labels"],pool["arrows"],pool["edges"]
    require(pool["layout"] == layout and s["dxf"] == pool["source"] and digest(s["dxf"])
            and all(type(x) is list for x in (names,leaders,group)) and group and names
            and len(set(names)) == len(names) and all(text(n) for n in names)
            and len(group) == len(set(group)) and len(leaders) <= 1, "invalid search pool")
    edges = {e["h"]: e for e in v["wires"]}
    require(set(group) <= edges.keys(), "wrong plan")
    hits, decoded, issues = [], None, {"service_unproven"}
    if leaders:
        h, = leaders
        decoded = decode(raw[h])
        tips = decoded["tips"]
        require(h not in used and h == handle(h) == decoded["h"] and decoded["owner"] == owner
                and decoded["text"].split("/") == names and len(tips) == len(names)
                and set(names) <= labels.keys(), "foreign, split or reused leader")
        used.add(h)
        native = [x for x in v["arrows"] if x["h"] == h]
        if len(names) == 1:
            require(len(native) == 1 and native[0]["tip"] == tips[0]+[0]
                    and native[0]["label"] == names[0], "different single-tip source")
        else:
            require(not native, "multi-tip source split")
        require(all(w["owner"]==owner for w in edges.values()), "foreign model space")
        for p in tips:
            hits.append(sorted(e for e,w in edges.items() if any(
                residual(p+[0], ab)[0] <= CONTACT_EPSILON for ab in pairwise(w["v"]))))
        if (any(len(a)!=1 or a[0] not in group for a in hits)
                or len({e for a in hits for e in a})!=len(names)
                or any(set(book["labels"][e])-set(leaders) for e in group)):
            issues.add("no_unique_landing")
    else:
        require(len(names) == 1 and not set(names).intersection(labels), "detached circuit")
        issues.add("no_direct_label")
    if len(names) > 1:
        issues.add("competing_labels")
    devices = {d["h"]:d for d in v["devices"]}
    parts = []
    for h in sorted(group):
        w = edges[h]
        contacts = book["contacts"][h]
        neighbors = [next(node for node in book["nodes"] if [h,i] in node) for i in (0,1)]
        ends = [[devices[d] for d in sorted(c)] for c in contacts]
        if w["area"]!=layout or any(d["area"]!=layout for end in ends for d in end):
            issues.add("outside_or_boundary")
        if any(len(c)!=1 for c in contacts):
            issues.add("endpoint_review")
        parts.append(dict(h=h, sheet=s["sheet"], native=w, native_m=str(_path(w,s)),
                          devices=ends, paths=contacts, nodes=neighbors, drawing=key_of(v),
                          direct=any(h in x for x in hits), service=None,
                          conduit_m=None, wire_m=None, drop_m=None, reserve_m=None))
    status = next((k for k in ("competing_labels","no_direct_label","no_unique_landing",
                               "outside_or_boundary") if k in issues), "tip_candidate")
    return dict(sheet=s["sheet"], labels=names, leader=decoded, landings=hits, status=status,
                holds=sorted(issues), edges=sorted(group), native_m=str(sum(D(x["native_m"]) for x in parts)),
                service=None, budget=None), parts


def _voids(pairs, pools, views):
    by_sheet, events = {}, []
    for pair in pairs:
        require(type(pair) is list and len(set(pair)) == len(pair) == 2, "invalid pair")
        pool, = [p for p in pools if set(pair) <= set(p["edges"])]
        by_sheet.setdefault(pool["sheet"], []).append(pair)
    for sheet, cut in sorted(by_sheet.items()):
        v = views[sheet]["observation"]
        geom = {w["h"]:segments(dict(w,t="LWPOLYLINE",n=[0,0,1],bulges=[0]*len(w["v"])))
                for w in v["wires"]}
        seen = []
        for pair in sorted(sorted(x) for x in cut):
            # Only the two external ends compete. Internal bends remain crossing obstacles.
            paths = [geom[h] for h in pair]
            options = [[(g[0].a,g[0]),(g[-1].b,g[-1])] for g in paths]
            choices = sorted(((dot(sub(a,b),sub(a,b)),a,b,x,y)
                              for a,x in options[0] for b,y in options[1]),key=lambda c:c[0])
            d,a,b,x,y = choices[0]
            require(d < choices[1][0], "equidistant gap")
            legs = dict(geom)
            legs.update({pair[0]:[x], pair[1]:[y]})
            p,q,_,crossings = _join(legs,pair,CONTACT)
            span = Segment(p,q,0)
            require((p,q) == (a,b) and all(_contact(span,e)[0] is None
                    for g,leg in zip(paths,[x,y]) for e in g if e is not leg)
                    and not any(touch(z,t) for z in (p,q) for t in seen), "ambiguous or reused cut")
            seen.extend([p,q])
            events.append(dict(id=key_of([v["scope"],pair,list(map(str,p+q))]),parts=pair,
                               crossers=sorted(crossings),station=crossings,mm=str(decimal(d).sqrt()),
                               sheet=sheet,recovery_m=None))
    return events


def _chains(pool, book, gaps):
    """Only coincident endpoints or measured cuts. Never cross a device by assumption."""
    group = set(pool["edges"])
    links = {h:{h} for h in group}
    for node in book["nodes"]:
        members = {h for h,i in node}
        for h in members & group:
            links[h].update(members & group)
    for event in gaps:
        a,b = event["parts"]
        if a in group:
            links[a].add(b)
            links[b].add(a)
    while group:
        todo, seen = [min(group)], set()
        while todo:
            h = todo.pop()
            if h not in seen:
                seen.add(h)
                todo.extend(links[h])
        group -= seen
        events = [x for x in gaps if x["parts"][0] in seen]
        yield dict(parts=sorted(seen), devices=sorted({d for h in seen for end in book["contacts"][h]
                                                       for d in end}),
                   cuts=[x["id"] for x in events], cut_mm=str(sum(D(x["mm"]) for x in events)),
                   continuity=None)


def _records(q, cards, rows, pools):
    inv = q["inventory"]
    scope = inv["views"][0]["scope"]
    base = dict(project=scope["project"],building=scope["building"],floor=scope["floor"],
                layout=inv["layout"], dwelling=inv["dwelling"], room=None, device=None,
                circuit=None, confirmed=None, measurable=None, conditional=None, formal=None)
    for h, item in cards.items():
        c = item["evidence"]
        device = dict(base, sheet=inv["location"],device=h,room=c["room"],source=c["native"],
                      circuit=c["circuit"],category=c["category"],material="device",spec=c["model"],
                      status="candidate",graphic=1)
        if item["area"] == "boundary":
            device.update(status="boundary",dwelling=None)
        yield device
        if c["part"]:
            yield dict(device,material="accessory",spec=c["part"],graphic=None)
    for label,row in rows.items():
        context = dict(base, circuit=label, sheet=row["sheet"], source=key_of(row),
                       status="system_observation",category=row["purpose"],graphic=None)
        if row["n"] is None:
            yield dict(context,material="unresolved",spec=None)
        else:
            yield dict(context,material="pipe",spec=row["pipe"])
            yield dict(context,material="wire",spec=f'{row["model"]}-{row["n"]}x{row["size"]}')
    for p in pools:
        yield dict(base, dwelling=None if "outside_or_boundary" in p["holds"] else inv["dwelling"],
                   sheet=p["sheet"],source=key_of(p), status=p["status"], graphic=len(p["edges"]),
                   material="path",spec=None,category="/".join(p["labels"]),circuit=None)


def _panel_view(request, inv, reviewed_panel):
    # A joint sheet has no single panel. Rebuild the previously pinned
    # per-home projection, including the complete ordered system schedule.
    rows=request["rows"]
    panel=rows[0]["panel"]
    if "placement" not in request:
        matches=[v for v in inv["views"] if v["scope"].get("panel")==panel
                 and v["scope"].get("panel_ref") and v["scope"]["layout"]==inv["layout"]]
        require(len(matches)==1 and reviewed_panel is None and
                all(v["scope"]["layout"]!="joint" for v in inv["views"]), "missing independent panel reference")
        return
    ref=request["placement"]
    fields(ref,"sheet panel_ref view")
    require(digest(reviewed_panel) and reviewed_panel==ref["view"],"missing independent panel review")
    v,=[v for v in inv["views"] if v["scope"]["sheet"]==ref["sheet"]]
    s=v["scope"]
    require(s["panel"] is s["panel_ref"] is None and s["layout"]=="joint",
            "conflicting source placement")
    scope=dict(s,panel=panel,panel_ref=ref["panel_ref"],layout=inv["layout"],dwelling=inv["dwelling"])
    require(key_of(dict(v,scope=scope,rows=rows))==ref["view"]
            and any(d["kind"]=="panel" and d["area"]==inv["layout"] and d["h"]==ref["panel_ref"]
                    for d in v["devices"]),"different panel projection")


def query(request, pin, *, reviewed_panel=None, **filters):
    """Read a closed observation bundle. No inference of electrical connectivity."""
    try:
        fields(request, "inventory inventory_pin rows pools raw pairs geometry"+
               (" placement" if "placement" in request else ""))
        require(key_of(request) == pin and type(request["raw"]) is dict
                and type(request["pools"]) is list and type(request["pairs"]) is list,
                "unbound power schedule")
        inv = request["inventory"]
        layout = inv["layout"]
        report = inventory(inv, request["inventory_pin"])
        books = {b["observation"]["scope"]["sheet"]:b for b in report["views"]}
        raw = request["raw"]
        owner, = {o["owner"] for v in inv["views"] for o in v["devices"]+v["wires"]}
        database, = {(v["scope"]["snapshot"],v["scope"]["dxf"]) for v in inv["views"]}
        require(handle(owner) == owner and digest(database[1]) and all(not v["scope"]["parent"]
                and not v["rows"] for v in inv["views"]), "different model spaces")
        _panel_view(request,inv,reviewed_panel)
        leaders = _bindings(inv["views"], raw, owner, inv, request["rows"][0]["panel"])
        rows, used = _system(raw,request["rows"],layout,owner)
        pools, seen, parts = [], set(), []
        with localcontext(Context(prec=220)):
            for p in request["pools"]:
                view = books[p["sheet"]]
                require(all(leaders.get(h,p["sheet"])==p["sheet"] for h in p["arrows"]),
                        "foreign leader")
                for w in view["observation"]["wires"]:
                    _path(w,view["observation"]["scope"])
                pool, group = _observe(p,view,rows,raw,used,owner,layout)
                require(seen.isdisjoint(pool["edges"]), "reused native edge")
                seen.update(pool["edges"])
                pools.append(pool)
                parts.extend(group)
            gaps = _voids(request["pairs"],pools,books)
            for pool in pools:
                pool["chains"] = list(_chains(pool,books[pool["sheet"]],gaps))
        require(used == raw.keys() and seen == request["geometry"].keys(), "unaccounted source")
        for part in parts:
            _original(part,request["geometry"][part["h"]])
        records = list(_records(request,report["cards"],rows,pools))
        require(set(filters) <= records[0].keys(), "unknown dimension")
        return dict(pin=pin, devices=report["cards"],inside=report["inside"],boundary=report["boundary"],
                    competing_aliases=report["competing_aliases"], rows=rows, edges=parts, pools=pools,
                    gaps=gaps, records=[x for x in records if all(x[k]==v for k,v in filters.items())],
                    total=None, formal=None, procurement=None, actual_panel_allowance=None,
                    formal_coverage=None)
    except (KeyError, IndexError, TypeError, ArithmeticError, AttributeError) as exc:
        raise ValueError("incomplete power schedule evidence") from exc
