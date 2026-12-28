"""Reassemble candidate electrical requests from the current capture, never an earlier bill.

Only the independently pinned request can be replayed through power_components.
A projection, unknown splice, device contact or unreviewed request grants no service.
"""
from collections import Counter, defaultdict
from decimal import Context, localcontext
from itertools import combinations, pairwise
from math import dist
import re
from time import perf_counter

from branch_trace import decode
from contacts import CONTACT_EPSILON as EPS, residual
from dwelling_book import index_view
from power_components import query, _admit, _bindings, _feed, _geometry, _ports
from power_schedule import query as schedule, _voids
from socket_budget import key_of, digest, require, ordinary_service


def _one(items, why):
    found = list(items)
    require(len(found) == 1, why)
    return found[0]


def _local_lines(doc):
    """Already registered building exports. No mirror or alternate elevation as a substitute."""
    def walk(obj, trail):
        if (obj["visible"] is not True or obj["s"] != [1,1] or obj["r"] != 0
                or obj["base"] != [0,0] or trail and obj["p"] != [0,0]):
            return
        require(obj["h"] not in trail and len(trail)<32, "cyclic wall source")
        chain = trail+[obj["h"]]
        for member in doc["blocks"][obj["name"]]["items"]:
            if member["t"]=="INSERT" and member["name"] in doc["blocks"]:
                yield from walk(member,chain)
            elif (member["t"]=="LWPOLYLINE" and member["l"].endswith("$A-Wall")
                  and member["visible"] is True and member["closed"] is False
                  and len(member["v"])==2 and member["v"][0]!=member["v"][1]
                  and all(len(p)==3 and p[2]==0 for p in member["v"])):
                yield obj["name"], chain, member
    if not doc["errs"] and digest(doc["sha"]):
        yield from walk(doc["root"],[])


def wall_hits(device,scope,walls):
    """Independent wall witnesses in the common local frame. Empty on competing sides."""
    if len(walls)!=2 or walls[0]["sha"]==walls[1]["sha"]:
        return []
    matches = []
    for doc in walls:
        hits = defaultdict(list)
        for name, chain, line in _local_lines(doc):
            vertices = line["v"]
            if residual(device["local"]+[0],vertices)[0]<=EPS:
                key = name, tuple(sorted(map(tuple,vertices)))
                hits[key].append(dict(snapshot=doc["sha"],scope=key_of(scope),
                                      path=chain,raw=line))
        if len(hits) != 1:
            return []  # A shared projection cannot erase a competing wall on either plan.
        matches.append(hits)
    common = matches[0].keys() & matches[1].keys()
    if len(common)!=1:
        return []
    key, = common
    if any(len(hits[key])!=1 for hits in matches):
        return []
    return [hits[key][0] for hits in matches]


def _inside(point,boundary):
    return bool(boundary) and all(min(p[i] for p in boundary)<=point[i]<=max(p[i] for p in boundary)
                                  for i in (0,1))


def _gaps(book,owned):
    """Filter for open, outward-facing endpoints. Reuse the full drawing crossing check."""
    view = book["observation"]
    sheet = view["scope"]["sheet"]
    wires = {w["h"]:w for w in view["wires"]}
    tips = []
    for node in book["nodes"]:
        if len(node)!=1:
            continue
        (h,i), = node
        if h not in owned or book["contacts"][h][i]:
            continue
        v = wires[h]["v"]
        tips.append((h,v[-i],v[-2 if i else 1]))
    result = []
    for (a,p,b),(c,q,d) in combinations(tips,2):
        if a==c or wires[a]["layer"]!=wires[c]["layer"] or dist(p,q)<=EPS:
            continue
        if residual(p,[b,q])[0]>EPS or residual(q,[p,d])[0]>EPS:
            continue
        pair = sorted((a,c))
        try:
            gap, = _voids([pair],[dict(edges=pair,sheet=sheet)],{sheet:book})
        except ValueError:
            continue
        result.append(gap)
    return sorted(result,key=lambda g:g["parts"])


def _trace(book,layout,raw,decoded):
    v = book["observation"]
    wires = {w["h"]:w for w in v["wires"]}
    own = {h for h,w in wires.items() if w["area"]==layout}
    nodes = {tuple(point):group for group in book["nodes"] for point in group}
    devices = book["contacts"]
    all_edges = {h:dict(h=h,area=wires[h]["area"],nodes=[nodes[h,i] for i in (0,1)],
                  devices=[sorted(end) for end in devices[h]],labels=book["labels"][h])
             for h in sorted(wires)}
    edges = [all_edges[h] for h in sorted(own)]
    leaders, outside = [], set()
    for arrow in v["arrows"]:
        h = arrow["h"]
        landings = sorted(book["targets"][h])
        outside.update(set(landings)-own)
        if own.intersection(landings) or not landings:
            leaders.append(dict(h=h,labels=[arrow["label"]],landings=[landings]))
    # Other circuit carriers may not be reduced to an ordered array of single tips.
    singles = {a["h"] for a in v["arrows"]}
    owners = {w["owner"] for w in wires.values()}
    if v["scope"].get("boundary"):
        # Raw capture and derived tip records must agree for in-frame circuit carriers.
        for h, obj in raw.items():
            if (obj.get("91")!=["525"] or obj.get("60",["0"])!=["0"]
                    or obj.get("330",[""])[-1] not in owners):
                continue
            try:
                tip = decode(obj)
            except ValueError:
                continue  # Unsupported layouts remain in the capture diagnostics.
            if (_inside(tip["base"],v["scope"]["boundary"])
                    and re.fullmatch(r"[A-Z]{1,3}[1-9]\d*(?:/[A-Z]{1,3}[1-9]\d*)*",tip["text"])):
                if h in singles:
                    require(any(a["h"]==h and tip["tips"]==[a["tip"][:2]] and tip["text"]==a["label"]
                                for a in v["arrows"]), "changed arrow")
                else:
                    require(decoded.get(h)==[h,tip["text"],tip["base"],tip["tips"]],
                            "missing raw pointer")
    for h,(_,label,p,points) in decoded.items():
        if (not points or h in singles or not _inside(p,v["scope"].get("boundary"))
                or not re.fullmatch(r"[A-Z]{1,3}[1-9]\d*(?:/[A-Z]{1,3}[1-9]\d*)*",label)):
            continue
        record = decode(raw[h])
        require(record["h"]==h and record["text"]==label and record["tips"]==points
                and record["base"]==p and record["owner"] in owners, "contradictory leader")
        hits = [sorted(k for k,w in wires.items() if any(
                residual(t+[0],seg)[0]<=EPS for seg in pairwise(w["v"]))) for t in points]
        outside.update({k for group in hits for k in group}-own)
        if any(own.intersection(group) for group in hits):
            leaders.append(dict(h=h,labels=label.split("/"),landings=hits,composite=True))
    boundary = sorted(h for h,w in wires.items() if w["area"]=="boundary")
    # Keep competing services even if the other landing is outside the measured household.
    foreign_ports = {d for k in _spread(all_edges,outside) for end in devices[k] for d in end}
    return dict(edges=edges,gaps=_gaps(book,own),leaders=leaders,boundary=boundary,
                foreign_ports=sorted(foreign_ports))


def _spread(edges,seeds,dd=None):
    """Only uninterrupted exact endpoint joins. DD expands its complete port inventory."""
    stack, seen = list(seeds), set()
    while stack:
        h = stack.pop()
        if h not in edges or h in seen:
            continue
        seen.add(h)
        for endpoint,node in zip(edges[h]["devices"],edges[h]["nodes"]):
            if not endpoint and len(node)==2 and all(
                    k in edges and not edges[k]["devices"][i] for k,i in node):
                stack.extend(k for k,_ in node)
            elif dd is not None and endpoint==[dd]:
                stack.extend(k for k,e in edges.items() if [dd] in e["devices"])
    return seen


def _pools(trace,scope,rows,holds):
    available = {r["label"]:r for r in rows}
    edges = {e["h"]:e for e in trace["edges"]}
    options = []
    counts = Counter(n for a in trace["leaders"] for n in a["labels"])
    for a in trace["leaders"]:
        names = a["labels"]
        land = [h for group in a["landings"] for h in group]
        owned = set(land) & edges.keys()
        if not owned:
            continue
        why = None
        if (a.get("composite") or len(names)!=1 or len(land)!=1
                or counts[names[0]]!=1 or names[0] not in available):
            why = "ambiguous or unsupported pointer"
        dd = None
        if not why and available[names[0]]["purpose"]=="普通插座+弱电箱电源":
            ends = edges[land[0]]["devices"]
            if [scope["panel_ref"]] in ends and all(len(d)==1 for d in ends):
                dd = ends[1-ends.index([scope["panel_ref"]])][0]
            else:
                why = "unresolved panel to supply outlet"
        group = _spread(edges,owned,dd)
        devices = {d for h in group for ds in edges[h]["devices"] for d in ds} - {scope["panel_ref"]}
        options.append((a,group,devices,why))
    usage = Counter(h for _,group,_,_ in options for h in group)
    terminals = Counter(d for _,_,devices,_ in options for d in devices)
    remaining = set(edges)
    def pool(group,labels,arrows):
        return dict(sheet=scope["sheet"], layout=scope["layout"],source=scope["dxf"],
                    edges=sorted(group),labels=labels,arrows=arrows)
    pools = []
    for a,group,devices,why in options:
        if (any(usage[h]>1 for h in group) or any(terminals[d]>1 for d in devices)
                or devices.intersection(trace["foreign_ports"])):
            why = "competing outgoing claim"
        if why:
            holds.append(dict(code="/".join(a["labels"]),reason=why,leader=a["h"],edges=sorted(group)))
        else:
            pools.append(pool(group,a["labels"],[a["h"]]))
            remaining -= group
    if remaining:
        pools.append(pool(remaining,["OBSERVATION"],[]))
    return pools


def _shown(row,owner):
    return (row.get("330")==[owner] and row.get("60",["0"])==["0"]
            and row.get("67",["0"])==["0"] and row.get("410",["Model"])==["Model"])


def _cells(capture,sheet,owner):
    from cad_dxf import point,proxy
    boundary = capture["sheets"][sheet]["boundary"]
    raw = capture["raw"]
    for h,row in raw.items():
        if not _shown(row,owner):
            continue
        if h in capture["decoded"]:
            record = capture["decoded"][h]
            _,text,p,_ = record
            if _inside(p,boundary):
                require(proxy(row)==record, "foreign decoded note")
                yield h,text.strip(),p
        elif row["0"] in (["TEXT"],["MTEXT"],["INSERT"]):
            p = point(row)
            if _inside(p,boundary):
                yield h,("".join(row.get("3",[]))+row.get("1",[""])[0]).strip(),p


def _height_witness(cells, unit="m", *, floor=None, subject=None):
    """Keep a unique native metre witness. Check other height references as well."""
    from installation_evidence import consistent, matches
    heights = [(k,t) for k,t in cells if re.fullmatch(r"底边距地[0-9]+(?:\.[0-9]+)?"+unit+"安装",t)]
    if subject is not None:
        row = {"notes": cells}
        if not matches({"category": subject}, {}, row, [], {}, floor):
            return None
    if len(heights)==1 and consistent([v for _,v in cells], floor):
        return heights[0]


def _details(capture,scope,row,owner):
    """Only the native wall-panel profile and aligned legend cells in the same issue."""
    raw = capture["raw"]
    sheets = capture["sheets"]
    def eligible(sheet):
        attrs = sheets[sheet]["attrs"]
        return (attrs["子项名称"]==scope["building"] and attrs["版本"]==scope["revision"]
                and attrs["图号"]==sheet and attrs["单位"]==scope["unit"])
    sheet = row["sheet"]
    require(eligible(sheet) and sheets[sheet]["frame"]==row["frame"], "foreign system frame")
    system = list(_cells(capture,sheet,owner))
    panel_x = float(raw[row["panel_h"]]["10"][0])
    profile, note, point = _one((z for z in system if z[1].startswith("嵌墙暗装，底边距地")),
                                "ambiguous panel profile")
    scale = float(raw[row["h"]]["40"][0])
    height = re.fullmatch(r"嵌墙暗装，底边距地([0-9.]+)m\s+参考尺寸（宽x高x厚）:[1-9]\d*x[1-9]\d*x[1-9]\d*（mm）",note)
    require(height and abs(point[0]-panel_x)<=scale and point[1]<float(raw[row["h"]]["20"][0]),
            "profile outside panel")
    legend = _one((k for k,v in sheets.items() if "图例" in v["attrs"].get("图名","")
                   and "材料表" in v["attrs"]["图名"] and eligible(k)),"unbound electrical legend")
    cells = list(_cells(capture,legend,owner))
    attrs = defaultdict(list)
    for k,r in raw.items():
        if r["0"]==["ATTRIB"] and r.get("60",["0"])==["0"]:
            parent = r["330"][-1]
            attrs[parent].append(dict(h=k,owner=parent,k=r["2"][0],v=r["1"][0],flags=r["70"][0]))

    def symbol(title,signature):
        rows = []
        for h,t,p in cells:
            if t!=title:
                continue
            for j,_,q in cells:
                if (raw[j]["0"]!=["INSERT"] or sorted((a["k"],a["v"],a["flags"]) for a in attrs[j])!=signature
                        or p[0]<=q[0] or abs(p[1]-q[1])>=0.3*(p[0]-q[0])):
                    continue
                # Row pitch and column direction belong to the supported table dialect.
                width = p[0]-q[0]
                right = [(a,b) for a,b,z in cells if p[0]<z[0]<p[0]+18*width and abs(z[1]-p[1])<0.25*width]
                ratings = [(a,b) for a,b in right if b.startswith("250V")]
                level = _height_witness(right, floor=scope["floor"], subject=title)
                if len(ratings)==1 and ratings[0][1]=="250V 10A" and level:
                    rows.append(([t,ratings[0][1],level[1]],level[1][4:-3],j,[h,j,ratings[0][0],level[0]]))
        return _one(rows,"unresolved outlet legend "+title)
    ordinary = symbol("单相五孔暗装插座",[("A","带保护接点暗装插座","9")])
    bedside = symbol("单相二、三极床头柜插座",[("$TEXT$","CT","0"),("A","空调插座","1")])
    dd,_,p = _one((c for c in cells if c[1]=="DD" and any(
        t=="多媒体箱" and v[0]>c[2][0] and abs(v[1]-c[2][1])<0.3*(v[0]-c[2][0]) for _,t,v in cells)),
        "ambiguous multimedia box row")
    names = [(i,q) for i,t,q in cells if t=="多媒体箱" and q[0]>p[0] and abs(q[1]-p[1])<0.3*(q[0]-p[0])]
    xy = _one({tuple(q[:2]) for _,q in names},"competing box rows")
    width = xy[0]-p[0]
    notes = [(i,t) for i,t,q in cells if xy[0]<q[0]<xy[0]+15*width and abs(q[1]-xy[1])<0.25*width]
    bottom = _height_witness(notes, unit="米", floor=scope["floor"])
    require(bottom, "missing or conflicting box bottom")
    box,statement = bottom
    pos = re.fullmatch(r"底边距地([0-9.]+)米安装",statement)
    require(pos, "invalid box legend")
    from installation_evidence import consistent
    cards = capture["inventory"]["cards"]
    reference = dict(view=scope["sheet"], h=scope["panel_ref"])
    model = _one((c["model"] for c in cards if reference in c["aliases"]), "unbound panel projection")
    sample = capture["index"]["legend"].get(model, {})
    require(consistent(["嵌墙暗装，底边距地"+height[1]+"m",
                        *(cell[1] for k in ("installation","notes") for cell in sample.get(k, [])),
                        *(t for h,t,z in system if h!=profile and abs(z[0]-point[0])<=scale
                          and abs(z[1]-point[1])<=scale)],scope["floor"]), "conflicting panel profile")
    witness = dict(legend=legend,profile=profile,ordinary=ordinary[3],bedside=bedside[3],
                   box=[dd,*(i for i,q in names),box])
    ct = dict(sheet=legend,instance=bedside[2],attrs=attrs[bedside[2]],labels=bedside[0],
              source=key_of([scope["dxf"],witness]),scope=scope["snapshot"])
    return witness,note,statement,ordinary[0],ct,dict(
        panel=height[1],five=ordinary[1],CT=bedside[1],DD=None,box=pos[1])


def _inside_outlet(capture,scope,dd,owner):
    from cad_capture import symbol_hits
    from cad_dxf import proxy
    loc = capture["location"]
    locator = capture["views"][loc]
    devices = {d["h"]:d for d in locator["devices"]}
    cards = capture["inventory"]["cards"]
    supply = _one((c for c in cards if dict(view=scope["sheet"],h=dd) in c["aliases"]),
                  "unbound outlet projection")
    box = _one((c for c in cards if c["model"]=="DD" and devices[c["id"]]["area"]==scope["layout"]),
               "ambiguous weak enclosure")
    h = supply["id"]
    require(supply["model"]=="X1" and devices[h]["area"]==scope["layout"], "foreign DD outlet")
    from installation_evidence import box_supply
    tips = []
    for k,record in capture["decoded"].items():
        _,text,p,arrows = record
        if (not box_supply(text)
                or not _inside(p,locator["scope"]["boundary"])):
            continue
        raw = capture["raw"][k]
        require(_shown(raw,owner) and proxy(raw)==record and arrows, "invalid power note")
        seen = []
        for tip in arrows:
            hits = symbol_hits(capture,loc,tip+[0])
            target = _one({a["device"] for a in hits},"ambiguous supply arrow")
            require(devices[target].get("tag")=="X1" and target not in seen,"unresolved DD reference")
            seen.append(target)
            if target==h:
                tips.append((k,text.splitlines(),hits))
    leader, words, hits = _one(tips,"missing explicit box supply")
    return box["id"],h,leader,words,hits


def _arm(capture,scope,q,feed,row,pool,trace,basis,witness):
    require(basis.get("dd_rule")=="1A" and basis.get("contract")=="attachment2/QD.007"
            and digest(basis.get("level_source")),"missing DD, level or contract evidence")
    view = capture["views"][scope["sheet"]]
    edges = {e["h"]:e for e in trace["edges"]}
    devices = {d["h"]:d for d in view["devices"]}
    first = feed["first"]
    root = scope["panel_ref"]
    owner = devices[root]["owner"]
    dd = _one((h for end in edges[first]["devices"] for h in end if h!=root),
              "ambiguous first socket")
    box,loc,note,words,hits = _inside_outlet(capture,scope,dd,owner)
    proof,profile,statement,five,ct,heights = _details(capture,scope,row,owner)
    proof.update(box_mark=note,target=hits)
    witness[feed["code"]] = proof
    source = key_of([basis["decision"],scope,proof,basis["level_source"],q["inventory_pin"]])
    floor = dict(slab_m=basis["slab_m"],finish_m=basis["finish_m"],floor=scope["floor"],source=source)
    panel = dict(profile=proof["profile"],note=profile,source=source,row=row)
    ports, ends, arrivals = [],{},{}
    for edge in sorted(pool["edges"]):
        ends[edge]=[]
        for contacts in edges[edge]["devices"]:
            if not contacts:
                ends[edge].append(None)
                continue
            h = _one(contacts,"competing outlet")
            role = "panel" if h==root else "DD" if h==dd else (
                "five" if devices[h]["kind"]=="socket" else "CT")
            ends[edge].append(dict(device=h,role=role,height_m=heights[role],
                source=source,slab_m=floor["slab_m"],finish_m=floor["finish_m"]))
            if role=="DD":
                ports.append(edge)
            elif role=="five":
                walls = wall_hits(devices[h],scope,basis.get("walls",[]))
                if walls:
                    arrivals[h] = dict(device=h,edge=edge,floor=scope["floor"],walls=walls)
    group = dict(name=row["label"],layout=scope["layout"],edges=sorted(pool["edges"]),
                 ends=ends,source=key_of([view,proof]))
    weak = {dd:dict(leader=note,installation=words,source=source)}
    study = dict(group=group,floor=floor,panel=panel,source=source,five=five,ct=ct,weak=weak)
    datum = dict(floor=floor["floor"],finish_m=floor["finish_m"],slab_m=floor["slab_m"],
                 evidence=basis["level_source"],placement=key_of(scope))
    cards = {c["id"]:c for c in q["inventory"]["cards"]}
    authority = dict(source=source,target=[root,capture["location"],box,loc,dd,note,panel["profile"]],
                     height_m=heights["box"],panel_note=panel["note"],location_card=key_of(cards[loc]),
                     box_card=key_of(cards[box]),walls=key_of(arrivals))
    return dict(study=study,box=box,location=loc,socket=dd,legend=statement,
                rule=basis["dd_rule"],contract=basis["contract"],ports=ports,floor=scope["floor"],
                note=note,basis=key_of([scope,study]),source=source,exceptions=[],arrivals=arrivals,
                datum=datum,reference=authority)


def _preflight(q,graph,placed,feed,bound,capture):
    """Separate unallocatable circuits before review. No quantity or service is issued."""
    row,pool = _feed(feed,graph,placed)
    arm = feed["arm"]
    scope = placed["scope"]
    panel = scope["panel_ref"]
    devices = {d["h"]:d for d in placed["devices"]}
    if arm is not None:
        _ports(arm,q,placed,graph,index=capture.get("index"))
        ordinary_service(placed,key_of(placed),row)
    require(pool["status"]=="tip_candidate", "unresolved interval or household")
    _geometry(placed,pool["edges"])
    touched = {x["device"] for x in placed["hits"] if x["edge"] in pool["edges"]}
    # Plate-mounted DD follows its explicit feed; kitchen/HVAC can be isolated local spans.
    require(not arm or panel in touched,"panel not reached by drawn path")
    for h in sorted(touched | {panel}):
        require(h in bound, "no independent locator projection: "+h)
        role = "panel" if h==panel else "supply" if arm and arm["socket"]==h else row["purpose"]
        _admit(devices[h],bound[h],row,role)
        if "index" in capture or q["inventory"]["location"] != scope["sheet"]:
            from installation_evidence import check_endpoint, projections
            card, loc = bound[h]
            ends = [(q["inventory"]["location"],loc),(scope["sheet"],devices[h])]
            if card.get("aliases"):
                ends = list(projections(q["inventory"], card))
            require(check_endpoint(capture["index"],scope["floor"],ends,card,row["label"],system=row["sheet"]),
                    "conflicting installation evidence: "+h)


def _discover(capture,config,review):
    start = perf_counter()
    inv = capture["inventory"]
    layout = inv["layout"]
    power = capture["power"]
    rows = capture["rows"]
    raw = capture["raw"]
    basis = config.get("quantity",{})
    decision = basis.get("decision")
    require(capture["location"]==inv["location"] and rows and
            {v["scope"]["sheet"]:v for v in inv["views"]}==capture["views"],
            "inconsistent household survey")
    view = capture["views"][power]
    s = view["scope"]
    require(basis.get("floor",s["floor"])==s["floor"] and
            config.get("layout",layout)==layout and config.get("dwelling",inv["dwelling"])==inv["dwelling"]
            and all(config.get(k,s[k])==s[k] for k in ("project","building","revision","floor","snapshot","dxf")),
            "wrong household or level")
    panel = _one((d["h"] for d in view["devices"] if d["kind"]=="panel" and d["area"]==layout),
                 "ambiguous panel")
    scope = dict(s,layout=layout,dwelling=inv["dwelling"],panel=rows[0]["panel"],panel_ref=panel)
    traces = {k:_trace(index_view(v,key_of(v)),layout,raw,capture["decoded"])
              for k,v in capture["views"].items()}
    trace = traces[power]
    holds = []
    pools = _pools(trace,scope,rows,holds)
    traced = perf_counter()
    refs = {h for p in pools for h in p["arrows"]}
    for r in rows:
        refs.update([r["frame"],r["panel_h"]])
        for path in r["traces"].values():
            refs.update(path)
    q = dict(inventory=inv,inventory_pin=key_of(inv),rows=rows,pools=pools,
             raw={k:raw[k] for k in sorted(refs)},pairs=[],
             geometry={e["h"]:raw[e["h"]] for e in trace["edges"]})
    pin = None
    if s["layout"]=="joint":
        pin = key_of(dict(view,scope=scope,rows=rows))
        q["placement"] = dict(sheet=power,panel_ref=panel,view=pin)
    graph = schedule(q,key_of(q),reviewed_panel=pin)
    placed = dict(view,scope=scope,rows=rows)
    bound = _bindings(q,placed)
    feeds,witness = [],{}
    edges = {x["h"]:x["native"] for x in graph["edges"]}
    # Pinned sole-view observations have their own source field in the existing contract.
    source = key_of(q) if pin else q["inventory_pin"]
    for code,row in graph["rows"].items():
        try:
            pool = _one((p for p in graph["pools"] if p["labels"]==[code]),
                        "no unique pointer in selected plan")
            require("no_unique_landing" not in pool["holds"] and len(pool["landings"])==1,
                    "ambiguous leader")
            first = _one(pool["landings"][0],"unresolved landing")
            require(row["purpose"] in ("普通插座+弱电箱电源","厨房插座","空调室外机"),
                    "not a component service")
            feed = dict(row=key_of(row),code=code,leader=pool["leader"]["h"],first=first,source=source,
                        conflicts=[],prior=[],background=edges[first]["xd"],arm=None)
            if row["purpose"]=="普通插座+弱电箱电源":
                feed["arm"]=_arm(capture,scope,q,feed,row,pool,trace,basis,witness)
                feed["source"]=basis["level_source"]
            _preflight(q,graph,placed,feed,bound,capture)
            feeds.append(feed)
        except (ValueError,KeyError) as problem:
            holds.append(dict(code=code,reason=str(problem)))
    survey = dict(site=key_of(scope),source=source,
                  frames={v["scope"]["sheet"]:v["scope"]["frame"] for v in inv["views"]},
                  views={v["scope"]["sheet"]:key_of(v) for v in inv["views"]},
                  diagram=key_of(rows),outlets=key_of([pools,inv["cards"],decision]))
    if not digest(decision):
        holds.append(dict(code=None,reason="project decision required"))
    request = dict(version=1,scope=scope,schedule=q,feeds=feeds,decision=decision,survey=survey)
    built = perf_counter()
    result = None if review is None else query(request,review)
    timings = dict(trace_s=traced-start,request_s=built-traced,
                   quantity_s=perf_counter()-built if review is not None else None)
    return dict(request=request,graph=graph,holds=holds,witnesses=witness,
                result=result,traces=traces,timings=timings)


def discover(capture,config,review=None):
    """Build a candidate from a fresh, in-process capture. No implicit review or signing."""
    try:
        with localcontext(Context(prec=220)):
            return _discover(capture,config,review)
    except (IndexError,KeyError,TypeError,ArithmeticError,AttributeError) as exc:
        raise ValueError("incomplete capture or project evidence") from exc
