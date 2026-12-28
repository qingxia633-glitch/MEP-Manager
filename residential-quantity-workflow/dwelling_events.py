"""Projection of one freshly replayed dwelling. Never aggregate trial runs."""
from collections import defaultdict
from decimal import Decimal as D, localcontext
from itertools import permutations
from math import dist
import re

from power_components import replay, wall_adjustment, _bindings, _admit
from socket_budget import key_of, require, fields, digest
from residential_identity import description


def accept(review, binding, offers):
    fields(review, "binding reviewer purpose checks items")
    require(review["binding"] == binding and description(review["reviewer"])
            and review["purpose"] == "isolated-only"
            and review["checks"] == ["scope","sources","services","gaps","rules","intervals"],
            "independent trial review required")
    options = {key_of(x):x for x in offers}
    keys = review["items"]
    require(type(keys) is list and len(keys) == len(set(keys)) and set(keys) <= options.keys()
            and len(options) == len(offers), "unreviewed or repeated exception")
    return [options[k] for k in sorted(keys)]


def pair_allowed(*, stock, purpose, sides, rooms, ports, boxes, conflicts, measured, layout, target):
    return (layout == target and stock == ["BV","4","3","RPE25"]
            and purpose == "普通插座+弱电箱电源" and len(set(sides)) == 1 and all(sides)
            and rooms == ["客厅","客厅"] and len(set(boxes)) == 2 and not conflicts
            and len(ports[0]) in (1,2) and not ports[1] and len(ports[0] & measured) == 1)


def room_proof(records,layout,position,reach):
    """Suggest a room to the independent reviewer, never approve it by distance."""
    nearest = [x for x in records if x["area"] == layout and x["value"] == "客厅"
               and dist(x["local"][:2],position[:2]) <= reach]
    return nearest[0] if len(nearest)==1 else None


def proposal(request, config, rooms=(), *, index=None):
    """Offer only evidenced point counts and conditional short links. Never infer switchboards."""
    from auto_requests import wall_hits
    q = request["schedule"]
    s = request["scope"]
    inv = q["inventory"]
    if s["sheet"] == inv["location"] or not request["feeds"]:
        return []
    v, = [dict(x,scope=s) for x in inv["views"] if x["scope"]["sheet"] == s["sheet"]]
    bound = _bindings(q,v)
    devices = {d["h"]:d for d in v["devices"]}
    data = config["quantity"]
    ports = defaultdict(set)
    for hit in v["hits"]:
        ports[hit["device"]].add(hit["edge"])
    offers = []
    for f in request["feeds"]:
        arm = f["arm"]
        if not arm:
            continue
        row = arm["study"]["panel"]["row"]
        stock = [row["model"],row["size"],str(row["n"]),row["pipe"]]
        if stock != ["BV","4","3","RPE25"] or row["purpose"] != "普通插座+弱电箱电源":
            continue
        valid = {}
        for h,(card,loc) in bound.items():
            d = devices[h]
            if (card["model"] != "X1" or card["category"] != "普通五孔插座"
                    or card["part"] != "插座盒候选" or h == arm["socket"]
                    or d["area"] != s["layout"] or sum(c["id"]==card["id"] for c,_ in bound.values()) != 1):
                continue
            try:
                _admit(d,(card,loc),row,row["purpose"],diagram_only=True)
            except ValueError:
                continue
            if any(dist(d["local"],other["local"]) < 1e-6 for other in devices.values()
                   if d is not other and other["kind"] == "socket"):
                continue
            offers.append(dict(type="outlet",id=card["id"],device=h,source=card["native"],
                               rule="attachment2/QD.011",legend=card["legend"]))
            # A repeated mounting note does not qualify the point as a link endpoint.
            if any(a["k"]=="REMARK" and a["v"] for item in (d,loc) for a in item["attributes"]):
                continue
            from installation_evidence import check_endpoint, projections
            if not check_endpoint(index, s["floor"], list(projections(inv,card)), card, row["label"],
                                  basis=arm["study"]["five"]):
                continue
            walls = wall_hits(d,s,data["walls"])
            if len(walls) == 2 and len({x["snapshot"] for x in walls}) == 2:
                valid[h] = (card, key_of(walls))
        for h,k in permutations(sorted(valid),2):
            a,b = devices[h],devices[k]
            pair = [h,k]
            room = room_proof(rooms,s["layout"],a["local"],config.get("room_search_mm",0))
            if not room or room != room_proof(rooms,s["layout"],b["local"],config["room_search_mm"]):
                continue
            if h not in arm["arrivals"] or not pair_allowed(
                    stock=stock, purpose=row["purpose"], sides=[valid[e][1] for e in pair],
                    rooms=[valid[e][0]["room"] or room["value"] for e in pair],
                    ports=[ports[e] for e in pair],boxes=[valid[e][0]["id"] for e in pair],
                    conflicts=f["conflicts"], measured={arm["arrivals"][h]["edge"]},
                    layout=s["layout"],target=config.get("living_layout")):
                continue
            reach = dist(a["local"],b["local"])
            if not (0 < reach <= config["neighbour_search_mm"] and a["tag"] == b["tag"]
                    and all(a["transform"][x] == b["transform"][x] for x in
                            ("definition","rotation","normal","scale"))
                    and not any(max(dist(c["local"],d["local"]) for d in (a,b)) <= reach
                                for c in devices.values() if c["h"] not in pair and c["kind"]=="socket")):
                continue
            edges = {w["h"]:w for w in v["wires"]}
            if any(edges[t]["xd"] != f["background"] or edges[t]["area"] != s["layout"]
                   for t in ports[h]):
                continue
            if any(pool["arrows"] and set(ports[h]) & set(pool["edges"]) and pool["labels"] != [row["label"]]
                   for pool in q["pools"]):
                continue
            first = arm["arrivals"][h]["edge"]
            match = re.fullmatch(r"底边距地(\d+(?:\.\d+)?)m安装",arm["study"]["five"][-1])
            if not match or not all(valid[e][0]["height"] in (match[0],"底边"+match[1],match[1])
                                    for e in pair):
                continue
            height = [match[1]]*2
            ref = key_of([s,pair,room,valid[h][1],data["decision"]])
            props = dict(scope=s["dwelling"],power="220V",stock=stock,wall=valid[h][1],
                         room="客厅",floor=s["floor"],side="in")
            members = [dict(props,h=e,kind="socket",service=row["label"],box=valid[e][0]["id"],
                            direction=key_of(a["transform"]["rotation"]),station_mm=format(x,".12f"),
                            bottom_m=z,source=valid[e][0]["native"])
                       for e,x,z in zip(pair,[0,reach],height)]
            g = dict(props,row=row["label"],members=members,source=ref,reason="reviewed_symbols",
                     openings=[],arrivals=[first],departures=sorted(ports[h]-{first}),special=[],
                     occupied=[],connection="wall",spacing=ref,form="separate",inventory=q["inventory_pin"])
            item = dict(version=1,group=g,circuit=key_of(row),decision=data["decision"],rule="2A",
                        dimension_mm=None,project_mm=config["pitch_mm"],existing=None,replaces=[],conflicts=[])
            try:
                extra_event(item)
            except ValueError:
                continue
            offers.append(dict(type="pair",basis=item,room=room,requires="separate boxes, no dimension or other supply"))
    return offers


def extra_event(item):
    x = wall_adjustment(item,key_of(item))
    require(not x["study_only"] and x["kind"] == "add", "not a new reviewed jumper")
    pair = [d["h"] for d in item["group"]["members"]]
    return dict(kind="link",identity=key_of(item),edge=" / ".join(pair),device=pair[0],end=None,
                from_m=None,to_m=None,pipe_m=x["delta_pipe_m"],
                wire_m=dict.fromkeys(("L","N","PE"),x["delta_pipe_m"]))


def ledger(request, result, accepted, *, config=None, rooms=(), review=None, binding=None, index=None):
    """Rebuild exceptional items even when a caller bypasses the projection in the CLI."""
    replay(request,result["review"],result)
    if accepted or review is not None:
        require(review and config and binding and binding["request"]==key_of(request),
                "missing reviewed offer context")
        require(accepted==accept(review,binding,proposal(request,config,rooms,index=index)), "changed offer")
    return _project_ledger(request,result,accepted)


def _project_ledger(request,result,accepted):
    """One projection for the quantity engine and the archive consistency check."""
    s = request["scope"]
    seen, joined, materials, space = set(),set(),[],[]
    totals = defaultdict(D)
    linked = set()
    parts = result["partial"]
    notes = {"horizontal":("水平","图示原生路径"),"vertical":("竖向","沿地至设备底边，逐端核验"),
             "allowance":("预留","附件2 QD.007，箱体半周长按芯一次"),
             "link":("短接","相邻独立五孔，同回路无实画短接，项目间距")}
    with localcontext() as ctx:
        ctx.prec = 240
        for code, part in parts.items():
            row = part["row"]
            events = part["events"].copy()
            for x in accepted:
                if x["type"] != "pair" or x["basis"]["group"]["row"] != code:
                    continue
                item = x["basis"]
                group = item["group"]
                ids = {d["h"] for d in group["members"]}
                require(not ids & joined and item["decision"] == request["decision"]
                        and item["circuit"] == key_of(row) and group["arrivals"][0] in part["edges"]
                        and not set(group["departures"]) & set(part["edges"])
                        and any(e["kind"]=="vertical" and e["device"]==group["members"][0]["h"]
                                and e["edge"]==group["arrivals"][0] for e in events),
                        "unbound or repeated jumper")
                linked.add(key_of(item))
                joined.update(ids)
                events.append(extra_event(item))
            for e in events:
                ident = e["identity"]
                require(ident not in seen, "duplicate material event")
                seen.add(ident)
                m = e["pipe_m"]
                kind, rule = notes[e["kind"]]
                common = dict(event=ident,circuit=code,edge=e["edge"],device=e["device"],
                              room="客厅" if kind=="短接" else None,kind=kind,sheet=s["sheet"],rule=rule)
                rows = []
                if m is not None:
                    rows.append(dict(common,spec=row["pipe"],core=None,unit="管米",m=m))
                for core, wire in e["wire_m"].items():
                    rows.append(dict(common,spec=row["model"]+" "+row["size"]+"mm²",core=core,
                                     unit="单线米",m=wire))
                for line in rows:
                    totals[line["spec"]] += D(line["m"])
                materials.extend(rows)
                source = result["locations"].get(ident)
                native = source["vertices_mm"] if source else None
                design = None if m is None else dict(m=m,kind=kind,end=e["end"],
                             start_m=e["from_m"],stop_m=e["to_m"],edge=e["edge"])
                space.append(dict(id=ident,kind=e["kind"],edge=e["edge"],circuit=code,device=e["device"],
                                  native=native,design=design,physical=None,outer_diameter=None,port=None,
                                  pipe_identity=None,material=key_of(rows),scope=key_of(s)))
    require(len(linked)==sum(x["type"]=="pair" for x in accepted), "unbound jumper")
    return dict(review=result["review"],materials=materials,totals={k:format(v,"f") for k,v in totals.items()},space=space,
                total=None,formal=None,actual_panel_allowance=None,formal_coverage=None,
                installed=None,procurement=None,aggregatable=False)


def recover(request,result,accepted,record,**context):
    expected = ledger(request,result,accepted,**context)
    require(key_of(expected) == key_of(record), "changed spatial or material projection")
    return expected
