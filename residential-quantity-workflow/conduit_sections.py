"""Independent isolation study of conduit basis, not a conversion from wire quantities."""
from decimal import Context, Decimal as D, localcontext
from fractions import Fraction
import re
from copy import deepcopy

from delivery_ledger import digest, audit, movement, _validate
from dwelling_inventory import require
from material_audit import rebuild
from reserved_conduit import parse
from route_intervals import key_of
from service_ranges import branch_options
from slab_sources import handle


def _models(c, row):
    text = c["text"]
    mode = c["mode"]
    if mode=="branch":
        return branch_options(text,row["n"],c["system"])
    if mode=="system":
        m=re.fullmatch(r"([A-Z]+)-([1-9]\d*)[xX×](\d+(?:\.\d+)?)-([A-Z]+\d+)-(?:WC\s+CC|CC\s+WC)",text)
        return [m[4]] if m else []
    if mode=="alternative" and re.fullmatch(r"(?:SC|JDG|PC|RPE|TC)[1-9][0-9]{1,2}(?:/(?:SC|JDG|PC|RPE|TC)[1-9][0-9]{1,2})+",text):
        return text.split("/")
    if mode=="table" and re.fullmatch(r"TC[1-9][0-9]{1,2}",text):
        return [text]
    if mode in ("local","table","native"):
        return [text] if re.fullmatch(r"(?:SC|JDG|RPE|PC)[1-9][0-9]{1,2}",text) else []
    return []


def _station(value):
    require(type(value) is str and re.fullmatch("[0-9]+(?:/[1-9][0-9]*)?",value),"invalid station")
    return Fraction(value)


def partition(scope, row, evidence, approval):
    """One independent pipe axis proposal per debit. No physical aggregation here."""
    scope,row,evidence=deepcopy((scope,row,evidence))
    db=scope.get("identity",{})
    require(digest(db.get("snapshot")) and scope.get("unit","mm")=="mm"
            and all(type(obj.get(k)) is str and obj[k].strip() for obj,fields in
                    ((scope,("building","floor","dwelling")),(db,("drawing_id","space","project_id")))
                    for k in fields) and type(db.get("parent_path")) is list
            and len(set(map(handle,db["parent_path"])))==len(db["parent_path"]), "unknown conduit origin")
    require(digest(approval) and key_of(evidence)==approval and
            set(evidence)=={"basis","clauses","holds","history","clearance"}
            and evidence["basis"]==key_of([scope,row]) and digest(evidence["clearance"])
            and all(type(evidence[k]) is list for k in ("clauses","holds","history"))
            and row["kind"] in ("horizontal","gap","step","drop","box")
            and row["stock"]=="wire" and row["use"]=="lighting"
            and type(row["n"]) is int and row["n"]>0 and type(row["m"]) is str
            and D(row["m"]).is_finite() and D(row["m"])>0, "foreign, zero or non-path claim")
    _validate(scope,movement(scope,row["owner"],"wire",row["model"],row["size"],
                             row["kind"],row["id"],row["m"],row["n"],approval))
    lines=set(map(handle,row["owner"].split("+")))
    cuts={Fraction(0),Fraction(1)}
    applications=[]
    seen=set()
    for c in evidence["clauses"]:
        require(set(c)==set("scope mode sheet frame path handles text method status system interval exclude evidence".split())
                and key_of(c["scope"])==key_of(scope) and digest(c["evidence"])
                and type(c["path"]) is list and type(c["handles"]) is list and c["handles"]
                and all(type(c[k]) is str and c[k].strip() for k in ("sheet","text","system"))
                and c["method"] in ("CC","WC","FC","CC/WC","unresolved")
                and type(c["interval"]) is list and len(c["interval"])==2
                and c["status"] in ("applies","pending","excluded","conflict")
                and (digest(c["exclude"]) if c["status"]=="excluded" else c["exclude"] is None),
                "missing source or scope disposition")
        a,b=map(_station,c["interval"])
        require(0<=a<b<=1,"invalid finite interval")
        cuts.update((a,b))
        frame=handle(c["frame"])
        path=tuple(map(handle,c["path"]))
        require(len(set(path))==len(path) and frame not in path,"ambiguous statement path")
        require(not lines.intersection((frame,*path)),"line as statement container")
        for h in c["handles"]:
            origin=path,handle(h)
            require(origin not in seen and origin[1] not in path+(frame,), "duplicate native statement")
            require((origin[1] in lines)==(c["mode"]=="native"),"statement/line conflict")
            seen.add(origin)
        options=_models(c,row)
        # System text, a dimension cell or an XData observation alone is not a segment rule.
        decisive=(c["mode"] in ("branch","local") and c["status"]=="applies"
                  and c["system"]=="ordinary" and c["method"]=={
                      "horizontal":"CC","gap":"CC","drop":"WC","box":"WC"}.get(row["kind"])
                  and len(options)==1 and parse("预留"+options[0])["pipe"] is not None)
        applications.append((a,b,c,options,decisive))
    cuts=sorted(cuts)
    parts=[]
    with localcontext(Context(prec=160)):
        for a,b in zip(cuts,cuts[1:]):
            active=[v for v in applications if v[0]<=a<b<=v[1] and v[2]["status"]!="excluded"]
            candidates=sorted({spec for _,_,_,options,_ in active for spec in options})
            spec=None
            if (len(candidates)==1 and all(v[4] for v in active)
                    and len({v[2]["method"] for v in active})==1
                    and not evidence["holds"] and not evidence["history"]):
                spec=candidates[0]
            fraction=Fraction(row["m"])*(b-a)
            length=format(D(fraction.numerator)/fraction.denominator,"f")
            parts.append(dict(interval=[str(a),str(b)],fraction_m=str(fraction),axis_m=length,
                              spec=spec,candidates=candidates,eligible_m=length if spec else None,
                              sources=sorted(key_of(v[2]) for v in active)))
    return dict(event=row,parts=parts,design_m=row["m"] if all(x["spec"] for x in parts) else None,
                review=approval,formal=None,procurement=None)


def query(view, approved, evidence, pin):
    """Review every recovered physical component. Uncovered members stay pending."""
    data,book=deepcopy(view),deepcopy(evidence)
    history=rebuild(data,approved)
    scope={k:data["scope"][k] for k in ("identity","building","floor","dwelling")}
    require(key_of(book)==pin and set(book)=={"history","reviews","allocations","proofs"}
            and book["history"]==approved and type(book["reviews"]) is dict
            and type(book["allocations"]) is dict and type(book["proofs"]) is list,"unreviewed book")
    events={key_of([scope,e]):e for e in history["events"] if e["kind"]!="reserve"}
    require(book["reviews"].keys()<=events.keys(),"extraneous review")
    allocations=dict(book["allocations"])
    paths,items=[],[]
    origins={}
    roles={}
    def declare(h,role):
        require(roles.setdefault(h,role)==role,"contradictory native role")
    for r in data["rows"]:
        ident=r["identity"]
        declare(handle(ident["handle"]),"line")
        declare(handle(ident["owner"]),"owner")
        for parent in ident["parent_path"]:
            declare(handle(parent),"insert")
    for row in events.values():
        if row["kind"] in ("drop","box"):
            declare(handle(row["id"]),"device")
    for key,row in sorted(events.items()):
        entry=book["reviews"].get(key)
        if entry is None:
            paths.append(dict(event=row,parts=[],design_m=None,review=None))
            continue
        v=partition(scope,row,entry,key_of(entry))
        for c in entry["clauses"]:
            path=tuple(map(handle,c["path"]))
            frame=handle(c["frame"])
            declare(frame,("frame",c["sheet"]))
            for parent in path:
                declare(parent,"insert")
            for native in c["handles"]:
                h=handle(native)
                declare(h,"statement" if c["mode"]!="native" else "line")
                raw=(frame,c["sheet"],c["text"],c["evidence"],c["mode"])
                require(origins.setdefault((path,h),raw)==raw,"inconsistent original statement")
        paths.append(v)
        for part in v["parts"]:
            if part["spec"] is None:
                continue
            ident=key_of([key,part])
            allocation=allocations.pop(ident,None)
            require(allocation and set(allocation)=={"axis","physical","source"}
                    and digest(allocation["source"]), "missing physical assignment")
            model,size=parse("预留"+part["spec"])["pipe"]
            item=movement(scope,row["owner"],"pipe",model,size,row["kind"],allocation["physical"],
                          part["axis_m"],1,allocation["source"])
            item.update(axis=allocation["axis"],interval=part["interval"])
            items.append(item)
    proofs=book["proofs"]
    require(not allocations and (items or not proofs),"unused allocation")
    result=audit(scope,items,pins=list(map(key_of,items+proofs)),groups=proofs) if items else None
    return dict(paths=paths,history=approved,basis=pin,conditional_pipes=result,formal=None,
                procurement=None,actual_box=None,coverage=None)
