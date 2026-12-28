"""Explicit, revocable additions. Candidate geometry is rebuilt by dwelling_pipeline, never read as quantity input."""
import argparse
import json
from collections import defaultdict
from copy import deepcopy
from decimal import Decimal as D, localcontext
from math import dist
from itertools import pairwise
from dwelling_book import _segment, _end
from pathlib import Path

from delivery_integrity import reviewed_package
from dwelling_input import load, digest_file
from power_components import _bindings, _admit, _geometry
from socket_budget import require, key_of, fields


def anchor(part, code, edge):
    row=part["row"]
    require(row["label"]==code and row["n"]==3 and row["model"] and row["pipe"] and row["size"],
            "unsupported circuit composition")
    first,=[e for e in part["events"] if e["edge"]==edge and e["kind"]=="horizontal"]
    require(D(first["pipe_m"])>0 and first["wire_m"]==dict.fromkeys(("L","N","PE"),first["pipe_m"]),
            "separate conductor proof required")
    return first["identity"]


def path_check(info, feed, view, trace, edges, route, device, index):
    scope=info["request"]["scope"]
    row=info["graph"]["rows"][feed["code"]]
    require(not feed["conflicts"] and not feed["prior"] and row["source"] and row["panel"]==scope["panel"],
            "ambiguous feed")
    require(route and len(set(route))==len(route) and scope["unit"]=="mm","invalid route")
    for h in route:
        w=edges[h]["native"]
        require(w["area"]==scope["layout"] and w["xd"]==feed["background"]
                and w["layer"]==edges[feed["first"]]["native"]["layer"] and w["bulge"] is None
                and all(p[2]==0 for p in w["v"]) and D(edges[h]["native_m"])>0,
                "area, method or specification boundary")
        require(not any(e["labels"] for e in trace["edges"] if e["h"]==h)
                and not any(g["leader"] and h in g["edges"] for g in info["graph"]["pools"]),
                "independent leader")
    _geometry(view,route)
    bound=_bindings(info["request"]["schedule"],view)
    require(device["area"]==scope["layout"],"foreign endpoint")
    _admit(device,bound[device["h"]],row,row["purpose"])
    # Horizontal entries have no charged device ID. Verify the destination
    # before offering the continuation, including restrictions in other views.
    from installation_evidence import check_endpoint, projections
    card = bound[device["h"]][0]
    ends = list(projections(info["request"]["schedule"]["inventory"], card))
    require(check_endpoint(index,scope["floor"],ends,card,row["label"]),
            "conflicting continuation endpoint")


def crossing(gap, obs, feed, edges, trace):
    h=feed["first"]
    require(obs["status"]=="crossing_candidate" and obs["geometry"]["collinear"]
            and len(gap["crossers"])==1 and gap["parts"]==obs["parts"]
            and obs["crossers"]==gap["crossers"],"ambiguous crossover")
    require(not any(set(other["parts"]) & set(gap["parts"]) for other in trace["gaps"]
                    if other is not gap),"multiple possible gaps")
    nxt,=[k for k in gap["parts"] if k!=h]
    a=edges[h]
    i,=[i for i in (0,1) if len(a["nodes"][i])==1 and not a["devices"][i]]
    b=edges[nxt]
    j,=[j for j in (0,1) if len(b["nodes"][j])==1 and not b["devices"][j]]
    points=[a["native"]["v"][-i],b["native"]["v"][-j]]
    require(sorted(points)==sorted(obs["geometry"]["endpoints_mm"]) and
            abs(float(gap["mm"])-dist(*points))<1e-8 and D(gap["mm"])>0,"unbound crossing")
    chain=[]
    while True:
        require(nxt not in chain and nxt not in (h,*gap["crossers"]),"cycle or crossing connected")
        chain.append(nxt)
        e=edges[nxt]
        node=e["nodes"][1-j]
        if e["devices"][1-j]:
            last,=e["devices"][1-j]
            require(len(node)==1,"branch at terminal")
            return points,chain,last
        require(len(node)==2,"unresolved junction")
        (nxt,j),=[p for p in node if p[0]!=nxt]
        require(not edges[nxt]["devices"][j] and len(edges[nxt]["nodes"][j])==2,
                "occupied splice")


def bedside(study, mount, feed, edges, config):
    require(mount["device"]==study["device"] and mount["matched_pair"] and
            not set(study["reason"])-{"两份墙图未各自唯一命中同一安装面"},"unresolved bedside")
    a,b=mount["projections"]
    require(a["parallel"] and b["parallel"] and a["unique"] and b["unique"] and a["interior"] and b["interior"]
            and a["snapshot"]!=b["snapshot"] and a["projected_mm"]==b["projected_mm"]
            and all(any(r["snapshot"]==w["snapshot"] and r["path"]==w["path"] and
                        abs(r["residual_mm"]-w["residual_mm"])<1e-8 for r in study["nearest"])
                    for w in (a,b)), "wall evidence mismatch")
    incoming,i=study["arrival"]
    (outgoing,j),=[p for p in study["contacts"] if tuple(p)!=tuple(study["arrival"])]
    require(len(study["contacts"])==2 and incoming!=outgoing and
            all(len(node)==1 for h in [incoming,outgoing] for node in edges[h]["nodes"]),"branch or loop")
    d,=edges[incoming]["devices"][i]
    second,=edges[outgoing]["devices"][j]
    require(d==second and d["h"]==study["device"],"changed port")
    end=feed["arm"]["study"]["group"]["ends"][incoming][i]
    q=config["quantity"]
    require(end["role"]=="CT" and end["device"]==d["h"] and study["legend"] and
            any("底边距地"+end["height_m"]+"m" in t for t in study["legend"]["labels"])
            and all(end[k]==q[k] for k in ("slab_m","finish_m")) and D(end["height_m"])>0
            and D(q["finish_m"])>=D(q["slab_m"]),"unbound height")
    top=D(q["finish_m"])+D(end["height_m"])
    wall=dict(raw=d["p"],local=d["local"],orientation=d["transform"],projected=a["projected_mm"],
              proof=[a,b],height=end,legend=study["legend"],PE_terminal=None)
    return incoming,outgoing,j,wall,str(top),q["slab_m"]


def offers(info,config,components,binding,review,*,index=None):
    g=info["graph"]
    req=info["request"]
    s=req["scope"]
    audit=info["continuity"]
    trace=info["traces"][s["sheet"]]
    view,=[dict(v,scope=s) for v in req["schedule"]["inventory"]["views"] if v["scope"]["sheet"]==s["sheet"]]
    edges={e["h"]:e for e in g["edges"]}
    taken={h for p in components["partial"].values() for h in p["edges"]}
    result=dict(binding=binding,review=key_of(review),options=[],pending=[])
    for feed in req["feeds"]:
        code=feed["code"]
        part=components["partial"].get(code)
        if not part:
            continue
        row=part["row"]
        def add(kind,source,chain,terminal,proof):
            require(row==g["rows"][code] and not taken.intersection(chain),"already assigned")
            path_check(info,feed,view,trace,edges,chain,terminal,index)
            result["options"].append(dict(kind=kind,circuit=code,first=source,anchor=anchor(part,code,source),
                target=terminal["h"],chain=chain,proof=proof,row=row,feed=key_of(feed),
                scope=s,conduit=True,all_cores=True))
        for gap in trace["gaps"]:
            if feed["first"] not in gap["parts"]:
                continue
            try:
                obs,=[o for o in audit["gaps"] if o["sheet"]==s["sheet"] and o["parts"]==gap["parts"]]
                points,chain,last=crossing(gap,obs,feed,edges,trace)
                add("gap",feed["first"],chain,last,dict(observed=gap,points=points,cross_connect=False,
                    restore=True,order_z=None,analysis=key_of(obs)))
            except (KeyError,ValueError,TypeError,IndexError) as exc:
                result["pending"].append(dict(object=gap["parts"],reason=str(exc)))
        for study in info["study"]["bedside"]:
            if study["circuit"]!=code:
                continue
            try:
                m,=[m for m in audit["installations"] if m["device"]==study["device"] and m["sheet"]==s["sheet"]]
                h,out,j,wall,top,start=bedside(study,m,feed,edges,config)
                require(row["laying"]=="FC/WC","different vertical method")
                terminal,=edges[out]["devices"][1-j]
                add("ports",h,[out],terminal,dict(device=study["device"],inlet=study["arrival"],
                    outlet=[out,j],wall=wall,from_m=start,to_m=top,distinct_runs=True))
            except (KeyError,ValueError,TypeError,IndexError) as exc:
                result["pending"].append(dict(object=study["device"],reason=str(exc)))
    return result


def authorize(menu,choices,reviewer,basis):
    require(choices and len(set(choices))==len(choices) and all(type(n)is int and
            1<=n<=len(menu["options"]) for n in choices),"invalid or repeated option")
    require(all(isinstance(s,str) and s.strip() for s in (reviewer,basis)),"missing decision")
    return dict(version=1,reviewer=reviewer,basis=basis,menu=key_of(menu),choices=sorted(choices),
                approved=[menu["options"][n-1] for n in sorted(choices)])


def extend(base,menu,decision,graph):
    fields(decision,"version reviewer basis menu choices approved")
    expected=authorize(menu,decision["choices"],decision["reviewer"],decision["basis"])
    require(key_of(decision)==key_of(expected),"decision does not match fresh application")
    result=deepcopy(base)
    edges={e["h"]:e for e in graph["edges"]}
    occupied=set()
    devices=set()
    segments=[]
    def reserve(points):
        for a,b in pairwise(points):
            _segment(_end(a)[:2],_end(b)[:2],segments)
    for e in base["space"]:
        if e["kind"] in ("horizontal","gap"):
            reserve(e.get("native") or e.get("basis",{}).get("points",[]))
            occupied.add(e["edge"])
        if e["kind"]=="vertical":
            devices.add(e["device"])
    delta=defaultdict(D)
    def post(kind,h,length,device=None,port=None,start=None,stop=None,native=None):
        require(length>0,"empty component")
        is_rise=kind=="vertical"
        if not is_rise:
            require(h not in occupied,"already measured")
            occupied.add(h)
            reserve(native if native is not None else proof["points"])
        spec=row["model"]+" "+row["size"]+"mm²"
        label="竖向" if is_rise else "水平"
        eid=key_of([scope,code,kind,h,device,port])
        require(all(s["id"]!=eid for s in result["space"]),"duplicate event")
        group=[]
        for core in (None,"L","N","PE"):
            name=spec if core else row["pipe"]
            delta[name]+=length
            group.append(dict(event=eid,circuit=code,edge=h,device=device,room=None,kind=label,
                sheet=scope["sheet"],rule={"gap":"交叉留白恢复","horizontal":"已审实画接续",
                "vertical":"裁定进端引上" if start==proof.get("from_m") else "裁定出端引下"}[kind],spec=name,core=core,unit="单线米" if core else "管米",
                m=format(length,"f")))
        result["materials"].extend(group)
        result["space"].append(dict(id=eid,kind=kind,edge=h,circuit=code,device=device,native=native,
            design=dict(m=format(length,"f"),kind=label,end=port,start_m=start,stop_m=stop,edge=h),
            physical=None,outer_diameter=None,port=None,pipe_identity=None,material=key_of(group),
            scope=key_of(scope),basis=proof,decision=key_of(decision),anchor=item["anchor"]))
    with localcontext() as ctx:
        ctx.prec=260
        for item in expected["approved"]:
            scope,code,row,proof=item["scope"],item["circuit"],item["row"],item["proof"]
            require(item["conduit"] and item["all_cores"] and row["n"]==3 and
                    any(e["id"]==item["anchor"] and e["kind"]=="horizontal" and e["edge"]==item["first"]
                        and e["circuit"]==code and e["scope"]==key_of(scope) for e in base["space"]),
                    "missing primary event")
            if item["kind"]=="gap":
                g=proof["observed"]
                require(proof["restore"] and proof["cross_connect"] is False,"different crossing")
                p,q=proof["points"]
                gap_mm=sum((D(str(x))-D(str(y)))**2 for x,y in zip(p,q,strict=True)).sqrt()
                require(abs(gap_mm-D(g["mm"]))<D("0.000001"),"gap displacement")
                post("gap"," / ".join(sorted(g["parts"])),gap_mm/1000)
            else:
                d=proof["device"]
                require(d not in devices and proof["distinct_runs"] and proof["inlet"][0]!=proof["outlet"][0],
                        "shared or duplicate drop")
                devices.add(d)
                for h,i in (proof["inlet"],proof["outlet"]):
                    a,b=proof["from_m"],proof["to_m"]
                    start,stop=(a,b) if [h,i]==list(proof["inlet"]) else (b,a)
                    post("vertical",h,D(b)-D(a),d,i,start,stop)
            for h in item["chain"]:
                e=edges[h]
                post("horizontal",h,D(e["native_m"]),native=e["native"]["v"])
        result["totals"].update({k:format(D(base["totals"][k])+v,"f") for k,v in delta.items()})
    return result,dict(before=base["totals"],after=result["totals"],added={k:format(v,"f") for k,v in delta.items()},
                       events=[s["id"] for s in result["space"][len(base["space"]):]],formal=None)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("source","output"):
        parser.add_argument("--"+key,type=Path,required=True)
    for key in ("reviewer","basis","receipt"):
        parser.add_argument("--"+key,required=True)
    parser.add_argument("--select",required=True,type=int,action="append")
    args=parser.parse_args()
    try:
        reviewed_package(args.source,args.receipt)
        decision=authorize(load(args.source/"接续建议.json"),args.select,args.reviewer,args.basis)
        with args.output.open("x",encoding="utf8") as f:
            json.dump(decision,f,ensure_ascii=False,indent=2)
        print(digest_file(args.output))
    except (ValueError,OSError,KeyError) as exc:
        parser.error(str(exc))
