"""Read-only dwelling studies. See POWER-EXTENSION.md for boundary and acceptance."""
from collections import Counter
from decimal import Decimal as D, localcontext, Context
from itertools import pairwise
from pathlib import Path
import re
from zipfile import BadZipFile

from auto_requests import discover, wall_hits
from cad_capture import capture
from delivery_integrity import reviewed_package
from dwelling_input import catalog, load, pin, prepare
from dwelling_pipeline import spatial
from installation_evidence import check_endpoint, matches, projections
from review_equipment import candidates
from socket_budget import key_of, require


def _metres(w, unit):
    require(unit == "mm", "missing mm reference")
    if w.get("bulge") or any(len(p) != 3 or p[2] != 0 for p in w["v"]):
        return None
    return sum(sum((D(str(i))-D(str(j)))**2 for i,j in zip(a,b)).sqrt()
               for a,b in pairwise(w["v"])) / 1000


def _trace(wires, edges, first, tip, panel, area):
    """Trace a singly labelled run from a panel to the first symbol only."""
    if first not in edges or edges[first]["devices"].count([panel]) != 1:
        return None
    i = edges[first]["devices"].index([panel])
    h, chain = first, []
    while h not in chain and h in edges:
        w, e = wires[h], edges[h]
        if (w["area"] != area or _metres(w,"mm") is None
                or any(w[k] != wires[first][k] for k in ("layer","xd"))
                or e["labels"] != ([tip] if not chain else [])
                or (chain and e["devices"][i])):
            return None
        chain.append(h)
        terminal = e["devices"][1-i]
        if terminal:
            return (chain, terminal[0]) if len(terminal)==1 and panel not in terminal else None
        node = e["nodes"][1-i]
        if len(node)!=2 or [h,1-i] not in node:
            return None
        next_h, j = node[1-node.index([h,1-i])]
        if next_h not in wires or wires[next_h]["v"][-j] != w["v"][-(1-i)]:
            return None
        h, i = next_h, j
    return None


def _signature(attrs, code):
    return Counter((a["k"],a["v"],a["flags"]) for a in attrs) == Counter([
        ("A","空调插座","1"), ("$TEXT$",code,"0")])


# Displayed legend label, visible code, supporting plan and required annotation.
_SYMBOLS = {
    "冰箱三孔插座": ("冰箱三孔暗装插座","B","动力",[]),
    "油烟机三孔插座": ("抽油烟机三孔暗装插座","Y","动力",[]),
    "防溅五孔插座": ("单相五孔暗装插座","W","照明",["250V 10A 配防溅面板"]),
}


def _pieces(inv, idx, equipment, scope):
    cards = {c["id"]: c for c in inv["cards"]}
    for row in equipment:
        card = cards[row["id"]]
        if (card["category"] not in _SYMBOLS or row["raw"] != card["category"]
                or row["diagram"] != 1 or row["conditional"] is not None
                or row["shared_refs"] or len(row["aliases"]) != 1 or card["contract"]
                or card["system"] not in (None,"强电","power") or card["circuit"]):
            continue
        name, code, role, rating = _SYMBOLS[card["category"]]
        observed = list(projections(inv,card))
        sample = idx["legend"].get(card["model"])
        if (not sample or name != sample["label"][1] or sample["notes"]
                or [x[1].strip() for x in sample["rating"]] != rating
                or not sample["height"] or card["height"] != sample["height"]
                or not _signature(sample["attrs"],code)
                or not matches(card,row,sample,observed,idx["pointers"],scope["floor"])):
            continue
        (loc,a),(sheet,b) = observed
        tags = idx["sheets"]
        if (tags[sheet]["category"] != role or tags[loc]["category"] != "定位"
                or tags[sample["sheet"]]["category"] != "图例"
                or any(tags[s]["attrs"]["专业"] != "电气" for s in (loc,sheet,sample["sheet"]))
                or any(d["area"] != scope["layout"] or d["tag"] != card["model"]
                       or len(d["nested"])!=1 or not d["layer"].endswith("-插座")
                       or not _signature(d["nested"][0][2],code)
                       or d.get("installation_z") is not None for _,d in observed)):
            continue
        yield dict(object=a["h"],sheet=loc,reference=b["h"],plan=sheet,label=card["category"],
                   legend=sample,definition=a["definition"],native_mm=a["p"],local_mm=a["local"],
                   transforms=[d["transform"] for _,d in observed],nested=a["nested"],
                   discrepancy_mm=[x-y for x,y in zip(a["local"],b["local"])],
                   diagram_observation=1,conditional=None,installed=None,panel=None,box=None)


def _rise(levels, height):
    if height and re.fullmatch(r"底边[0-9]+(?:\.[0-9]+)?",height):
        delta = D(levels["finish_m"])-D(levels["slab_m"])
        if delta >= 0 and D(height[2:]) > 0:
            return delta + D(height[2:])
    return None


def _arrived(rows, sheet, circuit, edge, device):
    here = [r for r in rows if r["sheet"]==sheet and r["edge"]==edge]
    present = Counter((r["spec"],r["core"]) for r in here if r["kind"]=="水平")
    return (present == Counter([("RPE25",None), *[("BV 4mm²",k) for k in ("L","N","PE")]])
            and all(r["circuit"]==circuit and r["device"]!=device for r in here))


def _ends(req, cap, config, equipment, materials, trace):
    scope = req["scope"]
    sheet = scope["sheet"]
    inv = cap["inventory"]
    cards = {c["id"]: c for c in inv["cards"]}
    for row in equipment:
        if (row["category"] != "普通五孔" or row["conditional"] != 1
                or row["diagram"] != 1 or len(row["aliases"]) != 1 or row["shared_refs"]
                or row["aliases"][0][0] != sheet):
            continue
        c = cards[row["id"]]
        sources = list(projections(inv,c))
        d = sources[1][1]
        q = config["quantity"]
        rise = _rise(q,c["height"])
        if rise is None:
            continue
        for service in cap["rows"]:
            label = service["label"]
            if (service["purpose"] != "普通插座+弱电箱电源" or service["laying"] != "FC/WC"
                    or not check_endpoint(cap["index"],scope["floor"],sources,c,label,system=service["sheet"])):
                continue
            for e in trace["edges"]:
                if e["devices"].count([d["h"]])!=1 or not _arrived(materials,sheet,label,e["h"],d["h"]):
                    continue
                walls = wall_hits(d,scope,q["walls"])
                if len(walls) != 2:
                    continue
                end = e["devices"].index([d["h"]])
                yield dict(kind="rise",object=d["h"],edge=e["h"],end=end,locator=row["id"],
                           sheet=sheet,circuit=label,walls=walls,levels=q["cells"],height=c["height"],
                           evidence=[h for h in cap["views"][sheet]["hits"] if h["edge"]==e["h"]
                                     and h["end"]==end],pipe_if_m=str(rise),wire_if_m=str(rise*3),
                           title=label+" 普通五孔进端待核",
                           detail=f"若从结构面上引至底边且三芯同行，影响 RPE25 {rise:.3f} 管米、BV4 {rise*3:.3f} 单线米。仅此端，未计。")


def _bath(cap, traces, scope):
    for sheet,view in cap["views"].items():
        title = cap["sheets"][sheet]
        if title["category"] != "照明" or not title["attrs"]["图名"].startswith("户内"):
            continue
        trace = traces[sheet]
        devices = {d["h"]:d for d in view["devices"] if d["area"]==scope["layout"]}
        panels = [h for h,d in devices.items() if d["kind"]=="panel"]
        linked = [a["h"] for c in cap["inventory"]["cards"] for a in c["aliases"]
                  if a["view"]==sheet and any(link["view"]==scope["sheet"]
                  and link["h"]==scope["panel_ref"] for link in c["aliases"])]
        if len(panels)!=1 or linked != panels:
            continue
        wires = {w["h"]:w for w in view["wires"]}
        edges = {e["h"]:e for e in trace["edges"]}
        for row in cap["rows"]:
            if (row["purpose"]!="卫生间电源" or row["panel"] != scope["panel"]
                    or (row.get("n"),row.get("pipe"),row.get("model"),row.get("size"),row.get("laying"))
                    != (3,"RPE25","BV","4","CC/WC")):
                continue
            code = row["label"]
            leaders = [p for p in trace["leaders"] if code in p["labels"]]
            if len(leaders)!=1:
                continue
            p = leaders[0]
            if p["labels"]!=[code] or len(p["landings"])!=1 or len(p["landings"][0])!=1:
                continue
            first = p["landings"][0][0]
            route = _trace(wires,edges,first,p["h"],panels[0],scope["layout"])
            if not route or route[1] not in devices or not wires[first]["layer"].endswith("-动力"):
                continue
            chain,target = route
            if any(other is not p and set(chain).intersection(landing)
                   for other in trace["leaders"] for landing in other["landings"]):
                continue
            length = sum(_metres(wires[h],view["scope"]["unit"]) for h in chain)
            yield dict(kind="wet",object=first,sheet=sheet,edges=chain,circuit=code,
                       panel=panels[0],target=target,leader=p,system=row,background=wires[first]["xd"],
                       drawn_m=str(length),pipe_if_m=str(length),wire_if_m=str(length*3),
                       title=code+" 卫生间电源实画段",
                       detail=f"只追至首个图符，实画 {length:.6f} m。若独立配管且三芯同行，对应 {length*3:.6f} 单线米。后台属性、分支及端口待核，未计。")

def _build(info, cap, config, equipment, materials):
    req = info["request"]
    scope = req["scope"]
    sheet = scope["sheet"]
    trace = info["traces"][sheet]
    pieces = list(_pieces(cap["inventory"],cap["index"],equipment,scope))
    questions = list(_ends(req,cap,config,equipment,materials,trace))
    questions.extend(_bath(cap,info["traces"],scope))
    display = [dict(object=p["object"],title=p["label"]+" · 图示候选",
                    detail=f'{p["sheet"]} 与 {p["plan"]} 对应一处，{p["legend"]["installation"][0][1]}。未增计设备、面板或暗盒。')
               for p in pieces]
    display.extend({k:x[k] for k in ("object","title","detail")} for x in questions)
    lines = []
    for page,v in cap["views"].items():
        if not cap["sheets"][page]["attrs"]["图名"].startswith("户内"):
            continue
        if cap["sheets"][page]["category"] not in ("照明","动力"):
            continue
        by_id = {e["h"]:e for e in info["traces"][page]["edges"]}
        for w in v["wires"]:
            if w["area"] != scope["layout"]:
                continue
            length = _metres(w,v["scope"]["unit"])
            events = sorted({r["event"] for r in materials if r["sheet"]==page
                             and r["edge"]==w["h"] and r["kind"]=="水平"})
            lines.append(dict(sheet=page,object=w["h"],trace=by_id.get(w["h"]),
                              drawn_m=None if length is None else str(length),
                              geometry=w,events=events,physical_axis=None,physical_port=None,
                              outside_diameter=None,physical_pipe=None))
    power = [e for e in lines if e["sheet"]==sheet]
    progress = dict(observed=len(power),with_horizontal=sum(bool(e["events"]) for e in power),
                    complete=None,conditional_symbols=sum(x["conditional"]==1 for x in equipment),
                    diagrams=len(equipment),additional_candidates=len(pieces))
    return dict(scope=scope,display=display,pieces=pieces,questions=questions,progress=progress,lines=lines)


def study(source, inputs, *, project=None, receipt=None):
    """Recompute one current trial against its caller-supplied project and external receipt."""
    result = dict(version=1,status="unavailable",display=[],formal=None,procurement=None,
                  actual_panel_allowance=None,formal_coverage=None,increment=None,aggregatable=False)
    try:
        source, inputs = Path(source), Path(inputs)
        reviewed_package(source,receipt)
        config_file = project if isinstance(project,dict) else load(project)
        binding = load(source/"proposal.json")["binding"]
        selection = binding["selection"]
        require(key_of(config_file)==binding["project"],"different configuration")
        path,config = prepare(inputs,config_file,selection)
        cap = capture(path,config)
        info = discover(cap,config)
        require(pin(selection,config_file,info["request"])==binding
                and key_of(cap["index"])==key_of(load(source/"source_index.json"))
                and key_of({k:v for k,v in config["quantity"].items() if k!="walls"})
                    ==key_of(load(source/"levels.json")), "stale application")
        equipment = candidates(source,binding)
        ledger = load(source/"ledger.json")
        view = load(source/"space.json")
        rebuilt = spatial(info,ledger,config)
        require(key_of(rebuilt)==key_of({k:view[k] for k in rebuilt}), "changed spatial evidence")
        rows = ledger["materials"]
        with localcontext(Context(prec=260)):
            values = _build(info,cap,config,equipment,rows)
        reviewed_package(source,receipt)
        catalog(inputs,config_file["sources"])
        require(key_of(config_file if isinstance(project,dict) else load(project))==binding["project"],
                "changed configuration")
        return dict(result,**values,binding=binding,receipt=receipt,status="study_only")
    except (OSError, ValueError, TypeError, IndexError, KeyError, AttributeError, ArithmeticError, BadZipFile):
        return result
