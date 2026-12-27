"""Atomic interval debits for isolated designs. No procurement or site authority."""
import argparse
from copy import deepcopy
from collections.abc import Iterator
from decimal import Context, Decimal as D, localcontext
from fractions import Fraction
from pathlib import Path
import re

from dwelling_inventory import require
from material_audit import rebuild
from residential_identity import event_ref, private_name, text
from route_intervals import key_of
from slab_sources import handle, load
from workflow_io import write_new
import wet_delivery


def state(label):
    require(label in ("EXCLUDED_BY_SCOPE","UNKNOWN","NOT_APPLICABLE","WITHDRAWN",
                      "PARTIAL","CONFLICT"),"not an unresolved or excluded item")
    return "0" if label=="EXCLUDED_BY_SCOPE" else None


def digest(x):
    return type(x) is str and re.fullmatch("[a-f0-9]{64}",x) and int(x,16)>0


def token(x):
    return type(x) is str and re.fullmatch("[A-Za-z0-9_:.+-]+",x)


def validated_scope(scope):
    native=scope["identity"]
    require(scope.get("unit","mm")=="mm" and digest(native["snapshot"])
            and private_name(scope.get("dwelling")) and all(text(obj.get(k)) for obj,fields in
                    ((scope,("building","floor","dwelling")),(native,("drawing_id","space","project_id")))
                    for k in fields) and type(native.get("parent_path")) is list
            and len(set(map(handle,native["parent_path"])))==len(native["parent_path"]), "unresolved material location")


def _validate(s,x):
    require(set(x)==set("scope owner axis physical kind stock model size interval m n source".split())
            and key_of(x["scope"])==key_of(s) and digest(x["source"])
            and all(token(x[k]) and event_ref(x[k]) for k in ("owner","axis","physical","model","size"))
            and type(x["n"]) is int and 0<x["n"]<=999 and type(x["m"]) is str
            and re.fullmatch(r"[0-9]{1,12}(?:[.][0-9]{1,180})?" if x["stock"]=="pipe"
                             else r"[0-9]{1,12}(?:[.][0-9]{1,125})?",x["m"]) and D(x["m"])>0,
            "invalid or foreign material event")
    owners = tuple(map(handle, x["owner"].split("+")))
    require(len(owners)==len(set(owners))==(2 if x["kind"]=="gap" else 1)
            and not set(owners).intersection(map(handle,s["identity"]["parent_path"])),
            "invalid origin or instance")
    stock,kind,model,size = (x[k] for k in ("stock","kind","model","size"))
    specs = {"pipe":("RPE","SC","PC","JDG"),"wire":("BV","BVR","WDZ-BYJ","BYJ"),
             "cable":("YJV","WDZ-YJY"),"box":("junction","terminal"),
             "device":("socket","switch","lamp","panel")}
    require(model in specs.get(stock,()) and (stock=="wire" or x["n"]==1)
            and kind in ("horizontal","drop","step","gap","box","reserve","item")
            and (kind!="reserve" or stock=="wire" and x["n"]==1)
            and (kind=="item")== (stock in ("box","device"))
            and (kind!="item" or D(x["m"])==1 and x["interval"]==["0","1"]),"invalid model or unit")
    if stock=="pipe":
        require(size in "15 16 20 25 32 40 50 63 65 75 80 90 100 110 125 150".split(),"unknown pipe")
    if stock=="wire":
        require(size in "1 1.5 2.5 4 6 10 16 25 35 50 70 95 120 150 185 240".split(),"unknown wire")
    if stock=="cable":
        require(re.fullmatch(r"[1-9][0-9]?x[1-9][0-9]{0,2}(?:[.]5)?",size),"unknown cable")
    require(type(x["interval"]) is list and len(x["interval"])==2 and all(
        type(a) is str and re.fullmatch(r"[0-9]+(?:/[1-9][0-9]*)?",a) for a in x["interval"]),
        "non-rational interval")
    a,b=sorted(map(Fraction,x["interval"]))
    require(0<=a<b<=1,"invalid interval")
    return a,b


def audit(scope, movements, *, pins, groups=(), prior=(), prior_pin=None):
    """Pinned atomic events only. An axis is an independently identified finite subpath.
    A physical ID names a single debit on that subpath, not the parent's whole run.
    """
    batches = (movements, groups, prior, pins)
    require(all(isinstance(v, Iterator) or type(v) in (list, tuple) for v in batches),
            "expected sequence or stream")
    streams = [id(v) for v in batches if isinstance(v, Iterator)]
    require(len(set(streams)) == len(streams), "reused stream")
    # Detach each event before requesting the next one (including iterator side effects).
    scope = deepcopy(scope)
    rows, groups, prior, pins = ([deepcopy(x) for x in batch] for batch in batches)
    manifest = [key_of(v) for v in [*rows,*groups]]
    validated_scope(scope)
    require(((prior_pin is None and not prior) or prior_pin==key_of(prior))
            and rows and type(pins) in (list,tuple) and all(digest(d) for d in pins)
            and sorted(manifest)==sorted(pins) and len(set(pins))==len(pins),"missing independent pin")
    axes,intervals,lengths,booked,occupied={},{},{},set(),set()
    terminals=set()
    for past,batch in ((True,prior),(False,rows)):
        for x in batch:
            if past and "shared" in x:
                # Recover all covered owner intervals, although physical pipe was billed once.
                refs=x["shared"]
                main={k:v for k,v in x.items() if k!="shared"}
                require(main["stock"]=="pipe" and type(refs) is list and refs
                        and main["kind"]=="horizontal","unsupported shared debit")
                for other in refs:
                    a,b=_validate(scope,other)
                    require(all(main[k]==other[k] for k in ("axis","kind","physical","stock","m","model","size")),
                            "different shared debit")
                    used=intervals.setdefault(((handle(other["owner"]),),"pipe","horizontal"),[])
                    require(all(a>=q or b<=p for p,q,_,_ in used),"shared reservation already used")
                    used.append((a,b,other["axis"],other["owner"]))
                x=main
            a,b=_validate(scope,x)
            axis=x["axis"]
            stock=x["stock"]
            if x["kind"] in ("drop","box"):
                prefix,sep,device=axis.partition(":")
                require(prefix==x["kind"] and sep and handle(device)==device, "unknown terminal debit")
                terminal=("bundle" if stock in ("wire","cable") else stock,device)
                require(terminal not in terminals,"repeated vertical terminal")
                terminals.add(terminal)
            k=stock,axis
            require(lengths.setdefault(axis,(x["kind"],D(x["m"])))==(x["kind"],D(x["m"])),
                    "different geometry for one axis")
            if x["kind"] in ("horizontal","drop","box","gap","item"):
                owner=x["owner"]
                owners=tuple(sorted(map(handle,owner.split("+"))))
                require(len(owners)==len(set(owners)) and len(owners)==(2 if x["kind"]=="gap" else 1),
                        "non-unique source")
                used=intervals.setdefault((owners,stock,x["kind"]),[])
                require(all(a>=q or b<=p or (a,b,axis,owner)==(p,q,ax,h)
                            and stock=="wire" and x["kind"]=="horizontal" for p,q,ax,h in used),
                        "same owner interval billed twice")
                used.append((a,b,axis,owner))
            if past:
                event=stock,x["physical"]
                require(event not in occupied,"duplicate prior")
                occupied.add(event)
                booked.add(k)
            else:
                require(k not in booked,"occupied prior axis")
                axes.setdefault(k,[]).append(x)
    evidence = {}
    for g in groups:
        require(set(g)=={"mode","parts","source"} and digest(g["source"])
                and type(g["parts"]) is list and len(g["parts"])>1
                and all(digest(k) for k in g["parts"])
                and g["mode"] in ("shared_pipe","parallel"),"bad sharing proof")
        k=tuple(sorted(g["parts"]))
        require(k not in evidence,"competing groups")
        evidence[k]=g["mode"]
    result,amounts=[],{}
    with localcontext(Context(prec=220)):
        for (stock,axis),lots in sorted(axes.items()):
            lots.sort(key=key_of)
            if len(lots)>1:
                ids=tuple(sorted(map(key_of,lots)))
                require(ids in evidence and len({(x["kind"],D(x["m"])) for x in lots})==1,
                        "unconfirmed geometry or allocation")
                mode=evidence.pop(ids)
                if mode=="shared_pipe":
                    require(stock=="pipe" and lots[0]["kind"]=="horizontal" and len({(x["physical"],x["model"],x["size"],x["m"])
                            for x in lots})==1,"not the same pipe")
                    lots=[dict(lots[0],shared=lots[1:])]
            for x in lots:
                event=stock,x["physical"]
                require(event not in occupied,"already charged")
                occupied.add(event)
                result.append(x)
                group="/".join((stock,x["model"],x["size"]))
                amounts[group]=amounts.get(group,D(0))+D(x["m"])*x["n"]
        require(not evidence,"foreign allocation")
        return dict(events=result,amounts={k:str(v) for k,v in amounts.items()},formal=None)


def movement(scope,h,stock,model,size,kind,physical,metres,n,source):
    return dict(scope=scope,owner=h,stock=stock,model=model,size=size,kind=kind,
                axis=kind+":"+physical,physical=kind+":"+physical,interval=["0","1"],
                m=metres,n=n,source=source)


def combine(view, approved, cases):
    """Rebuild the pinned history. Each added case is replayed; no supplied result accepted."""
    view = deepcopy(view)
    require(digest(approved) and key_of(view)==approved,"unreviewed history")
    panel=view.get("panel_outgoing")
    if panel and panel.get("status")=="complete":
        require(digest(panel.get("review")) and panel["decision"]["subject"]==panel["subject"],
                "missing panel review")
    with localcontext(Context(prec=220)):
        history=rebuild(view,approved)
    s={k:view["scope"][k] for k in ("identity","building","floor","dwelling")}
    records={handle(r["identity"]["handle"]):r["identity"] for r in view["rows"]}
    old=history["events"]
    items=[movement(s,e["owner"],e["stock"],e["model"],e["size"],e["kind"],e["id"],
                    e["m"],e["n"],approved) for e in old]
    devices={handle(e["id"]) for e in old if e["kind"]=="drop"}
    seen=set(history["members"])
    extra={}
    for case,pin,origin in cases:
        r=wet_delivery.query(case,pin,origin)
        h=handle(r["identity"]["handle"])
        switch=handle(r["mount"]["device"])
        require(h not in seen and h in records and r["identity"]==records[h]
                and all(key_of(r["scope"][k])==key_of(v) for k,v in s.items())
                and switch not in devices and not r["vertical"]["events"],"foreign line or reused drop")
        devices.add(switch)
        seen.add(h)
        extra[h]=r
        for stock in ("pipe","wire"):
            if r[stock+"_state"]=="CONDITIONAL":
                model,size=r[stock]
                for kind,anchor,m in (("horizontal",h,r["horizontal_m"]),
                                      ("drop",switch,r["vertical"]["drop_m"])):
                    items.append(movement(s,h,stock,model,size,kind,anchor,m,
                                          1 if stock=="pipe" else r["count"],pin))
    # Inputs were verified before deriving debits. Include the historical rounding residual once.
    ledger=audit(s,items,pins=[key_of(x) for x in items])
    material,=history["material"]
    k="/".join(("wire",material["model"],material["size"]))
    with localcontext(Context(prec=220)):
        ledger["amounts"][k]=str(D(ledger["amounts"][k])+D(history["component_precision_delta"]))
    return dict(ledger,history=history,scope=s,new=dict(sorted(extra.items())),
                unresolved=sorted(set(records)-seen | {h for h,r in extra.items() if not r["complete"]}),
                complete_scope=None,procurement=None,actual_box=None,whole_coverage=None)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for arg in ("view","sha256","archive","seal","entry","output"):
        parser.add_argument("--"+arg,required=True)
    parser.add_argument("--case",action="append",nargs=3,default=[])
    args=parser.parse_args()
    try:
        archive=load(Path.cwd(),dict(path=args.archive,sha256=args.seal))
        approved=archive["files"][args.entry]
        require(digest(approved) and approved==args.sha256,"view differs from independent archive")
        view=load(Path.cwd(),dict(path=args.view,sha256=approved))
        write_new(Path(args.output),combine(view,key_of(view),args.case))
    except (ValueError,OSError,KeyError,IndexError,TypeError,ArithmeticError) as exc:
        parser.error(str(exc))
