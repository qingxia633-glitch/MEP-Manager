"""Finite directed service observations. No circuit, material or continuity grant."""
from decimal import Decimal as D, Context, localcontext
from fractions import Fraction as F
from itertools import pairwise
from copy import deepcopy
from branch_trace import breaks, catalog, touch
from delivery_ledger import digest
from dwelling_inventory import require
from interval_geometry import segments, dot, sub, decimal, at
from route_intervals import key_of
from slab_sources import handle


def projection(record,seg=None):
    """Reconcile support windows with the explicit signed projection, never infer a missing zero."""
    if not record or not record.get("sections"):
        return None
    if type(record.get("issues")) is not list or any(
            i not in ("laying_unconfirmed","ledger_incomplete") for i in record["issues"]):
        return None
    clean, bands = [], []
    station=F(0)
    active=None
    for part in record["sections"]:
        a,b=map(F,part["u"])
        require(part["segment"]==0 and station==a<b<=1, "incomplete station coverage")
        if seg and not {"start","end","length_mm"}.intersection(part):
            return None
        if seg:
            require({"start","end","length_mm"}<=part.keys() and
                    all(type(part[k]) is list and len(part[k])==3 and all(
                        abs(D(v)-decimal(t))<=D("1e-65") for v,t in zip(part[k],at(seg.a,seg.b,p)))
                        for k,p in [("start",a),("end",b)]) and
                    D(part["length_mm"])>0 and
                    abs(D(part["length_mm"])-seg.length*decimal(b-a))<=D("1e-65"),
                    "foreign section geometry")
        station=b
        if part["issues"] or part["top_mm"] is None or len(part["slabs"])!=1:
            return None
        require(type(part["slabs"]) is list and type(part["support"]) is list
                and all(type(x) is str and x and x.strip()==x for x in part["slabs"]+part["support"]),
                "missing slab or support identity")
        slab,=part["slabs"]
        top=D(part["top_mm"])
        require(top.is_finite(),"invalid top")
        if part["support"]:
            s,=part["support"]
            if not clean:
                return None
            if active is None:
                active=[s,a,b,[]]
            require(active[0]==s,"ambiguous transition")
            active[2]=b
            active[3].append((slab,top))
        elif active is not None:
            bands.append(active)
            clean.append((slab,top))
            active=None
        elif not clean:
            clean.append((slab,top))
        else:
            require((slab,top)==clean[-1],"unaccounted level change")
    if active is not None or station!=1:
        return None
    require(record["sequence"]==[v for v,_ in clean] and len(bands)==len(record["events"]),
            "incomplete support sequence")
    events=[]
    for i,(s,a,b,inside) in enumerate(bands):
        e=record["events"][i]
        left, right=clean[i:i+2]
        delta=right[1]-left[1]
        u,v=e["interval"]
        require(digest(e["event_id"]) and e["support"]==s and u[0]==v[0]==0 and (F(u[1]),F(v[1]))==(a,b)
                and (e["before"],D(e["from_mm"]))==left and (e["after"],D(e["to_mm"]))==right
                and all(p in (left,right) for p in inside)
                and (left==right or inside==sorted(inside,key=lambda p:p==right))
                and D(e["delta_mm"])==delta and D(e["absolute_mm"])==abs(delta)
                and type(e["sources"]) is list and e["sources"]
                and all(type(x) is str and x.strip() for x in e["sources"]),"unsupported step identity")
        events.append(e)
    return dict(events=events,initial=clean[0][0],final=clean[-1][0],
                initial_mm=str(clean[0][1]),final_mm=str(clean[-1][1]),
                sum_m=str(sum(abs(D(e["delta_mm"])) for e in events)/D(1000)))


def study(batch, pin):
    """Native start-to-end order. Caller supplies independently verified path and evidence digest."""
    batch=deepcopy(batch)
    require(key_of(batch)==pin and set(batch)=={"scope","survey","paths"}
            and type(batch["paths"]) is list and batch["paths"] and batch["scope"]["unit"]=="mm",
            "foreign service record")
    s,edges=batch["scope"],batch["survey"]
    items=catalog(s,edges)
    require(len(items)==len(edges),"mixed extraction")
    active,events=set(),set()
    rows,voids,holds=[],[],set()
    with localcontext(Context(prec=140)):
        for path in sorted(batch["paths"],key=key_of):
            require(set(path)=={"lines","open","history","gaps"} and path["open"] is True
                    and all(type(path[k]) is list for k in ("lines","history","gaps"))
                    and path["lines"], "only open hypotheses supported")
            order=list(map(handle,path["lines"]))
            spans={}
            if path["history"]:
                holds.add("prior_occupancy")
            previous=None
            for h in order:
                require(h not in active and h in items,"duplicate or missing span")
                active.add(h)
                edge=items[h]
                seg,=segments(edge)
                require(not seg.sweep,"straight service evidence only")
                spans[h]=seg
                step=projection(edge.get("projection"),seg) if seg.a[2]==seg.b[2] else None
                if step and previous and (step["initial"]!=previous["final"] or
                        D(step["initial_mm"])!=D(previous["final_mm"])):
                    holds.add("discontinuous_levels")
                previous=step
                if not step or seg.a[2]!=seg.b[2]:
                    holds.add("incomplete_or_3d")
                    step=None
                for e in step["events"] if step else ():
                    require(e["event_id"] not in events,"repeated step")
                    events.add(e["event_id"])
                    if e["accounting"]!="pending":
                        holds.add("prior_vertical")
                rows.append(dict(route=h,from_to=edge["v"],devices=edge.get("ends"),
                                 native_m=str(seg.length/1000),projection=step,
                                 rise_m=step["sum_m"] if step else None,pipe=None,bundle=None,
                                 circuit=None,box=None,actual=None))
            missing={(a,b) for a,b in pairwise(order) if not touch(spans[a].b,spans[b].a)}
            for ga,gb in path["gaps"]:
                pair=handle(ga),handle(gb)
                require(pair in missing,"duplicate or unrelated gap")
                missing.remove(pair)
                if any(spans[h].a[2]!=spans[h].b[2] for h in pair):
                    holds.add("3d_gap")
                    continue
                void,=breaks(s,edges,[pair])["events"]
                a,b=pair
                vector=sub(spans[a].b,spans[b].a)
                require(spans[a].b[2]==spans[b].a[2] and
                        D(void["mm"])==decimal(dot(vector,vector)).sqrt(), "wrong gap direction")
                voids.append(void)
            if missing:
                holds.add("open_jump")
        native=sum(D(x["native_m"]) for x in rows)
        gap=sum((D(v["mm"]) for v in voids),D(0))/1000
        trial=None if holds else str(native+gap+sum(D(x["rise_m"]) for x in rows))
    return dict(rows=rows,voids=voids,native_m=str(native),gap_m=str(gap),if_follow_m=trial,
                holds=sorted(holds),pipe_m=None,wire_m=None,assignment=None,formal=None)
