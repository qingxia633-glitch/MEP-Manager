"""Reconcile pinned, disjoint design events. No authority to create or repair amounts."""
from copy import deepcopy
from collections.abc import Iterator
from decimal import Decimal as D, Context, localcontext
from fractions import Fraction

from delivery_ledger import audit, digest, token, validated_scope, _validate
from dwelling_inventory import require
from residential_identity import description, event_ref, private_name, text
from route_intervals import key_of
from slab_sources import handle


def rollup(rows, dimensions):
    """Partition one examined ledger. Material and unit are always part of the key."""
    allowed=set("project building floor dwelling layout plan system circuit use device ends owner "
                "stock model size kind axis physical interval unit source".split())
    require(all(type(arg) in (list,tuple) or isinstance(arg,Iterator) for arg in (rows,dimensions))
            and rows is not dimensions,"expected independent sequences or streams")
    fields=tuple(dimensions)
    require(fields and all(type(x) is str and x in allowed for x in fields)
            and len(set(fields))==len(fields),"invalid grouping dimensions")
    fields=tuple(dict.fromkeys(("stock","unit","model","size",*fields)))
    totals,used={},set()
    scene=None
    pipe_intervals={}
    terminals=set()
    with localcontext(Context(prec=220)):
        for value in rows:
            row=deepcopy(value)
            required=allowed|{"m","n","scope","amount","review"}
            require(type(row) is dict and required<=row.keys()
                    and not row.keys()-required-{"shared"},"not an examined row")
            event={k:row[k] for k in "scope owner axis physical kind stock model size interval m n source".split()}
            s=event["scope"]
            validated_scope(s)
            lo,hi=_validate(s,event)
            require(token(row["plan"]) and text(row["plan"]) and private_name(row["layout"]) and private_name(s["dwelling"]) and text(s["floor"])
                    and all(row[k] is None or description(row[k]) for k in ("system","circuit","use")),
                    "unresolved placement or service")
            if row["kind"] in ("drop","box"):
                point=("bundle" if row["stock"] in ("wire","cable") else row["stock"],handle(row["device"]))
                require(row["axis"]==row["kind"]+":"+point[1] and point not in terminals,
                        "duplicate or unbound vertical")
                terminals.add(point)
            if row["stock"]=="pipe" and row["kind"]=="horizontal":
                for part in [row,*row.get("shared",[])]:
                    a,b=(lo,hi) if part is row else _validate(s,part)
                    prior=pipe_intervals.setdefault(handle(part["owner"]),[])
                    require(all(a>=end or b<=start for start,end in prior),"repeated pipe interval")
                    prior.append((a,b))
            stock=row["stock"]
            unit={"wire":"single_m","pipe":"pipe_m","cable":"cable_m"}.get(stock,"count")
            require(row["unit"]==unit and type(row["amount"]) is str
                    and row["amount"]==str(D(row["m"])*row["n"]),"invalid amount or unit")
            require(all(s[k]==row[k] for k in ("building","floor","dwelling"))
                    and row["project"]==s["identity"]["project_id"],"foreign ledger")
            require(digest(row["review"]),"missing review identity")
            marker=key_of([s,row["review"],row["plan"],row["layout"]])
            if scene is None:
                scene=marker
            debit=stock,row["physical"]
            require(scene==marker and debit not in used,"mixed scopes or duplicate charge")
            if "shared" in row:
                require(not set(fields).intersection({"owner","system","circuit","use","ends","device","source","interval"}),
                        "shared stock has no single owner allocation")
            used.add(debit)
            group={d:row[d] for d in fields}
            k=key_of(group)
            if k not in totals:
                totals[k]=dict(fields=group,amount="0")
            totals[k]["amount"]=str(D(totals[k]["amount"])+D(row["amount"]))
    return [totals[k] for k in sorted(totals)]


def _index(lines):
    indexed = {}
    for line in lines:
        h=line["owner"]
        require(set(line)==set("owner use circuit system ends policy vertical steps reserves overlaps reason".split())
                and all(line[k] is None or description(line[k]) for k in ("use","system","circuit"))
                and handle(h) not in indexed and type(line["ends"]) is list and len(line["ends"])==2
                and line["policy"] in ("paired","empty","review","control")
                and type(line["overlaps"]) is list, "invalid source or duplicate line")
        for name in ("steps","reserves"):
            items=line[name]
            require(items is None or type(items) is list and all(token(i) and event_ref(i) for i in items)
                    and len(set(items))==len(items),"duplicate expected event")
        if line["vertical"]:
            require(line["vertical"] in line["ends"],"unrelated vertical")
        indexed[handle(h)]=line
    require(indexed,"no inventory")
    return indexed


def examine(request, pin):
    q=deepcopy(request)
    require(set(q)==set("scope plan layout lines events proofs".split()) and key_of(q)==pin
            and private_name(q["layout"]) and token(q["plan"]) and text(q["plan"]) and all(type(q[n]) is list for n in ("events","proofs","lines")),
            "foreign material inventory")
    s=q["scope"]
    validated_scope(s)
    ledger_id=key_of(dict(q,**{k:sorted(q[k],key=key_of) for k in ("lines","events","proofs")}))
    index=_index(q["lines"])
    ev=q["events"]
    if not ev:
        require(not q["proofs"],"orphan group")
        ledger={"amounts":{},"events":[]}
    else:
        ledger=audit(s,ev,pins=list(map(key_of,ev+q["proofs"])),groups=q["proofs"])
    seen,rows,issues=set(),[],set()
    held={k:[] for k in index}
    amounts={}
    for x in ledger["events"]:
        stock,kind=x["stock"],x["kind"]
        owners=x["owner"].split("+")
        require(all(handle(h) in index and index[handle(h)]["owner"]==h for h in owners),
                "foreign owner")
        ref=index[handle(owners[0])]
        if kind=="gap":
            require(ref["circuit"] and ref["system"] and all(
                all(index[handle(h)][k]==ref[k] for k in ("circuit","system","policy"))
                for h in owners), "different gap services")
            for h in owners:
                held[handle(h)].append(x)
        if "shared" in x:
            require(all(handle(p["owner"]) in index and
                    (index[handle(p["owner"])]["policy"]=="empty")== (ref["policy"]=="empty")
                    for p in x["shared"]), "incompatible empty pipe")
        for part in [x,*x.get("shared",[])]:
            if kind!="gap":
                who=handle(part["owner"])
                require(who in index and part["owner"]==index[who]["owner"], "unbound sharing")
                held[who].append(part)
        device=None
        if kind in ("step","reserve","drop","box"):
            prefix,sep,identity=x["axis"].partition(":")
            require(prefix==kind and sep and identity, "missing semantic identity")
            if kind in ("step","reserve"):
                require(identity in (ref["steps" if kind=="step" else "reserves"] or []),
                        "unreviewed event")
            else:
                require(identity==ref["vertical"] and handle(identity)!=handle(owners[0]),
                        "unrelated device")
                identity=handle(identity)
                device=ref["vertical"]
            marker=(stock, "vertical" if device else kind, identity)
            require(marker not in seen,"duplicate debit")
            seen.add(marker)
        unit={"wire":"single_m","pipe":"pipe_m","cable":"cable_m"}.get(stock,"count")
        with localcontext(Context(prec=220)):
            key="/".join([stock,x["model"],x["size"]])
            amounts[key]=str(D(amounts.get(key,"0"))+D(x["m"])*x["n"])
            rows.append(dict(review=ledger_id,project=s["identity"]["project_id"],building=s["building"],floor=s["floor"],
                             dwelling=s["dwelling"],layout=q["layout"],plan=q["plan"],
                             system=ref["system"],circuit=ref["circuit"],use=ref["use"],device=device,
                             ends=ref["ends"] if kind!="gap" else None,unit=unit,
                             amount=str(D(x["m"])*x["n"]),**x))
    for who,line in index.items():
        h=line["owner"]
        items=held[who]
        def flag(test,why):
            if test:
                issues.add((h,why))
        wires=[x for x in items if x["stock"] in ("wire","cable") and x["kind"]!="reserve"]
        pipes=[x for x in items if x["stock"]=="pipe"]
        empty=line["policy"]=="empty"
        require(not empty or all(x["stock"] not in ("wire","cable") for x in items),"occupied empty pipe")
        def interval(x):
            return x["axis"],tuple(sorted(map(Fraction,x["interval"])))
        def missing(group,other):
            return {interval(x) for x in group}-{interval(x) for x in other}
        for group in (wires,pipes):
            if group:
                spans=sorted(set(interval(x)[1] for x in group if x["kind"]=="horizontal"))
                flag(not spans or spans[0][0]!=0 or spans[-1][1]!=1
                     or any(a[1]!=b[0] for a,b in zip(spans,spans[1:])),"incomplete_horizontal")
                flag(any(interval(x)[1]!=(0,1) for x in group
                         if x["kind"] in ("drop","box","step","gap")),"incomplete_vertical_or_gap")
        flag(missing(wires,pipes),"wire_without_pipe")
        flag(not empty and missing(pipes,wires),"pipe_without_disposition")
        flag(line["overlaps"],"geometric_overlap")
        flag(None in line["ends"],"open_end")
        flag(not items and not line["reason"],"no_disposition")
        flag(not wires and not empty,"unknown_count")
        flag(not line["circuit"] or not line["system"] or not items,"check_circuit_material")
        flag(line["policy"]=="control" and not wires,"missing_control")
        flag(line["vertical"] and not any(x["kind"] in ("drop","box") for x in items),
             "missing_vertical")
        for name,kind in (("steps","step"),("reserves","reserve")):
            wanted=line[name]
            actual={x["axis"].split(":",1)[1] for x in items if x["kind"]==kind}
            flag(wanted is None or actual!=set(wanted),"unknown_steps" if kind=="step" else "unknown_reserve")
    return dict(review=pin,amounts=amounts,rows=rows,
                issues=[list(i) for i in sorted(issues)],complete_total=None,formal=None,procurement=None)
