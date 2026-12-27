"""Derived, non-additive observations downstream of an isolated feed.

Contract: bind each CT end separately; never traverse a break or sign a circuit.
A landing common to two rows is not evidence of two material contributions.
"""
from decimal import Decimal as D
from collections import defaultdict

from auto_requests import wall_hits, _local_lines
from contacts import residual
from power_components import _bindings, _admit
from socket_budget import key_of
from socket_events import number


def port_review(*,grade,height,service,anchor,ports,walls,conflicts,seen):
    result = dict(components=[],total=None,aggregatable=False,installed=None)
    if (not height or service!="bed" or conflicts or len(walls)!=2 or len(set(walls))!=2
            or any(not isinstance(w,str) or not w.strip() for w in walls)
            or type(anchor[1]) is not int or anchor not in ports or len(ports) not in (1,2) or set(ports).intersection(seen)
            or len({h for h,i in ports}) != len(ports) or any(type(i) is not int or i not in (0,1) for h,i in ports)):
        return result
    finish,slab = number(grade["finish_m"]),number(grade["slab_m"])
    high = number(height)
    if finish >= slab and high > 0:
        for port in sorted(ports,key=lambda x:x!=anchor):
            result["components"].append(dict(edge=port[0],end=port[1],m=str(finish+high-slab),
                                             direction="in" if port==anchor else "out"))
    return result


def _distance(device,wall):
    candidates = [(residual(device["local"]+[0],w["v"])[0],p,w["h"])
                  for _,p,w in _local_lines(wall)]
    if not candidates:
        return None
    delta,path,h = min(candidates)
    return dict(snapshot=wall["sha"],path=path+[h],residual_mm=delta)


def inspect(info,config,components):
    """Run only on a revalidated fresh request. Evidence gaps never fill a ledger."""
    r = info["request"]
    s, q = r["scope"], r["schedule"]
    graph = info["graph"]
    v, = [dict(x,scope=s) for x in q["inventory"]["views"] if x["scope"]["sheet"]==s["sheet"]]
    bound = _bindings(q,v)
    devices = {x["h"]:x for x in v["devices"]}
    edges = {x["h"]:x for x in graph["edges"]}
    levels = config["quantity"]
    ports = defaultdict(set)
    for x in v["hits"]:
        ports[x["device"]].add((x["edge"],x["end"]))
    partial = components["partial"] if components else {}
    observed = []
    for feed in r["feeds"]:
        arm,code = feed["arm"],feed["code"]
        if not arm or not arm["study"]["ct"]:
            continue
        row = graph["rows"][code]
        heights = arm["study"]["group"]["ends"]
        for edge,ends in heights.items():
            for index,end in enumerate(ends):
                if not end or end["role"]!="CT":
                    continue
                h = end["device"]
                device = devices[h]
                reasons = []
                hits = wall_hits(device,s,levels["walls"])
                if not hits:
                    reasons.append("两份墙图未各自唯一命中同一安装面")
                measured = partial.get(code,{})
                if edge not in measured.get("edges",[]):
                    reasons.append("进线未获独立复核")
                touches = sorted(ports[h])
                if (edge,index) not in touches or len(touches)>2:
                    reasons.append("进出不唯一")
                for k,i in touches:
                    leg = edges.get(k)
                    if (not leg or leg["native"]["xd"] != feed["background"]
                            or len(leg["devices"][i])!=1 or len(leg["devices"][1-i])!=1
                            or any(len(node)!=1 for node in leg["nodes"])
                            or any(k in group["edges"] and group["leader"] and group["labels"]!=[code]
                                   for group in graph["pools"])):
                        reasons.append("边界、分支、缺口或其他回路待核")
                        continue
                    for obj in (device,leg["devices"][1-i][0]):
                        try:
                            role = "supply" if obj["h"]==arm["socket"] else row["purpose"]
                            _admit(obj,bound[obj["h"]],row,role)
                        except (ValueError,KeyError):
                            reasons.append("相邻端口用途或定位待核")
                    if k!=edge and leg["devices"][1-i][0]["h"]==arm["socket"]:
                        reasons.append("可能回送")
                    if k!=edge and any(k in other["edges"] for other in partial.values()):
                        reasons.append("下游重复")
                seen = [(x["edge"],x["end"]) for p in partial.values()
                        for x in p["events"] if x["kind"]=="vertical"]
                if set(seen).intersection(touches):
                    reasons.append("端部已有竖向量")
                out = port_review(grade=levels,height=end["height_m"],service="bed",anchor=(edge,index),
                                  ports=touches,walls=[w["snapshot"] for w in hits],conflicts=reasons,seen=seen)
                observed.append(dict(device=h,circuit=code,arrival=[edge,index],contacts=touches,
                                    walls=hits,nearest=[_distance(device,doc) for doc in levels["walls"]],
                                    reason=sorted(set(reasons)),legend=arm["study"]["ct"],study=out))
    common = []
    for sheet in info["unit_sheets"]:
        for a in info["traces"].get(sheet,{}).get("leaders",[]):
            if not a.get("composite"):
                continue
            rows = [graph["rows"].get(label,{}) for label in a["labels"]]
            specs = {tuple(row.get(k) for k in ("pipe","model","size","n","laying")) for row in rows}
            shared = next(iter(specs)) if len(specs)==1 and None not in next(iter(specs)) else None
            common.append(dict(sheet=sheet,leader=a,common=shared,circuit=None,quantity=None))
    return dict(binding=key_of(r),bedside=observed,shared_specs=common,aggregatable=False,total=None)
