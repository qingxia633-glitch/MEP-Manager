"""Isolated interior wet controls. Independent review pins, never execution grants."""
import argparse
import delivery_origin
import hashlib
from decimal import Context, Decimal as D, localcontext
from pathlib import Path

from branch_trace import decode as leader
from dwelling_inventory import require
from reserved_conduit import intervals, observe
from route_intervals import key_of
from slab_sources import decode, load, handle
from slab_transition import levels, mm
from wet_branch import components, evaluate
from wet_control import segment
from workflow_io import write_new


def profile(rows, side, slab, z, normal, reverse, finish, height, already, contrary):
    """Lamp first. The normal elevation may project onto the terminal support only."""
    rows = list(rows)
    require(type(reverse) is bool and side=="inside" and z<normal and rows
            and already==contrary==[], "interior low reference not established")
    band, exited = [], False
    for i,r in enumerate(rows[::-1] if reverse else rows):
        require(not r["issues"] and len(r["slabs"])==1 and len(r["support"])<=1
                and (i or not r["support"]), "unresolved station")
        if r["support"] and not band:
            band = r["support"]
        require(r["support"]==band, "nonterminal support")
        if r["slabs"]==[slab]:
            require(not exited and D(r["top_mm"])==z,"re-entry or inconsistent low top")
        else:
            require(band and D(r["top_mm"])==normal,"real transition before terminal support")
            exited = True
    return components(slab,[z/1000],False,finish,height)


def admit(parts, length, wire, count):
    """Material scope only. Unknown and excluded remain distinct."""
    r = dict(pipe=None,pipe_m=None,wire=None,wire_m=None,count=None,wire_state="UNRESOLVED",
             pipe_state="UNRESOLVED",actual_wire=None,complete=False,wire_allowance_m=None)
    if len(parts)!=1 or parts[0]["start"]!="0" or parts[0]["end"]!="1":
        return r
    b = parts[0]
    if type(length) is not str or not D(length).is_finite() or D(length)<=0:
        return r
    if b["pipe"]:
        from reserved_conduit import parse
        if (type(b["pipe"]) is not list or len(b["pipe"])!=2
                or parse("预留"+"".join(b["pipe"]))["pipe"]!=b["pipe"]):
            return r
    if b["type"] not in ("reserve","wired") or not b["sources"]:
        return r
    if (type(b["methods"]) is not list or type(b["sources"]) is not list
            or not all(type(s) is str and s.strip() for s in b["sources"])
            or len(set(b["sources"]))!=len(b["sources"])):
        return r
    if b["type"]=="reserve":
        r.update(wire_state="EXCLUDED_BY_SCOPE",wire_m="0")
    else:
        r.update(count=count)
        if wire in (["BV","2.5"],["BV","4"]) and type(count) is int and count==2:
            r.update(wire=wire,wire_state="CONDITIONAL",wire_m=str(D(length)*count))
    if b["pipe"] and sorted(b["methods"])==["CC","WC"]:
        r.update(pipe=b["pipe"],pipe_m=length,pipe_state="CONDITIONAL")
    r["complete"] = r["pipe_m"] is not None and r["wire_m"] is not None
    return r


def observations(data, survey, scope):
    s = data["identity"]
    raw = survey["all_wire_edges"]
    routes = data["routes"]
    frame = s["frames"][s["drawing_id"]]
    require(s["frame"]==survey["frame"]["h"]==frame["h"] and frame["单位"]=="mm" and
            frame["图号"]==s["drawing_id"] and frame["版本"]==scope["revision"]
            and all(s[k]==v for k,v in scope["identity"].items())
            and len(raw)==len(routes)==len({e["h"] for e in raw}) and
            all(key_of({k:routes[e["h"]][k] for k in e})==key_of(e) for e in raw),
            "unbound or incomplete observation")
    items = []
    for h,record in data["leaders"].items():
        r = record["raw_codes"]
        require(set(r["330"])=={record["owner"]} and r["5"]==[h],"foreign leader")
        if handle(record["owner"])==handle(s["owner"]):
            a = leader(r)
            require(all(a[k]==record[k] for k in ("base","text","tips")), "different native annotation")
            items.append(dict(raw=r))
    return observe(s,raw,items)


def route(path, pin, x, electrical, floor, rule):
    req = load(path.parent,dict(path=path.name,sha256=pin))
    i,ref = req["identity"],req["catalog"]
    cat = load(path.parent,ref)
    root = (path.parent/ref["path"]).parent
    _,sv,line,*_ = segment.laying.sources(root,cat,i)
    h = i["handle"]
    rule_pin = key_of([pin,i,rule])
    row = evaluate(path,pin,i,x,electrical,floor,rule,review=rule_pin)
    scope = row["scope"]
    marks = observations(x,sv,scope)
    ends = x["routes"][h]["ends"]
    mount = row["mount"]
    devices = {v["h"]:v for v in sv["device_instances"]}
    require(len(devices)==len(sv["device_instances"]) and
            all(key_of(devices[k])==key_of(x["devices"][k]) for k in ends)
            and not {handle(a) for mark in marks for a in mark["objects"]}.intersection(
                {handle(v) for v in [*devices,x["identity"]["frame"]]}),"unbound device or marker")
    require(sorted(ends)==sorted([mount["device"],mount["lamp"]]) and
            row["condition"]["holds"]==[] and line["h"]==h,"not an ordinary unmarked control")
    from slab_sources import read_inputs
    ref = cat["slab"]
    ctx,original,case,zones,*_ = read_inputs(root/ref["path"],ref["sha256"],i)
    require(original==line and key_of(scope)==key_of(ctx) and not case["components"],
            "unbound projection")
    reverse = ends[0]==mount["device"]
    sections = row["sections"]
    slab, = sections[-1 if reverse else 0]["slabs"]
    z,issue = levels(zones,scope["datum"])[0][slab]
    normal, = {mm(r) for r in zones[slab]["tops"]}
    fl,base,upper = [r["raw"] for r in floor["structural_table_cells"]]
    require(not issue and str(fl)==scope["floor"] and D(upper)*1000==normal
            and D(upper)-D(base)==D(floor["structural_height_m"])
            and D(floor["architectural_reference"]["raw"])-D(base)==D(floor["nominal_difference_m"]),
            "different storey reference")
    option = row["scenarios"][0]
    vertical = profile(sections,mount["side"],slab,z,normal,reverse,D(option["finish_m"]),
                       D(row["legend"]["height_m"]),case["components"],rule["contrary"])
    require(all(option[k]==v for k,v in vertical.items()),"independent profile mismatch")
    return row,marks,vertical


def _read(here, ref):
    require(set(ref)=={"path","sha256"},"unsupported reference")
    return load(here,ref)


def query(request, sha256, evidence):
    """Replay one reviewed research request. Never use an untrusted, self-supplied pin."""
    try:
        with localcontext(Context(prec=120)):
            here = Path(request).resolve().parent
            data = load(here,dict(path=Path(request).name,sha256=sha256))
            require(set(data)==set("version segment facts details floor review origin".split())
                    and data["version"]=="wet_delivery.v1","unsupported request")
            review = data["review"]
            require(set(review)==set("subject scope inputs limits conflicts conflicts_checked method "
                                     "delivery source reference already wire".split())
                    and review["method"]=="interior_low_to_wall"
                    and review["delivery"]=="local_reserve_only_or_explicit_pull"
                    and review["conflicts_checked"] is True and review["already"]==[],
                    "missing scope or accounting")
            for ref in (review["source"],review["reference"]):
                require(set(ref)=={"path","sha256"} and
                        hashlib.sha256((here/ref["path"]).read_bytes()).hexdigest()==ref["sha256"]
                        and (here/ref["path"]).stat().st_size, "unbound scope document")
            require(review["source"]["sha256"]!=review["reference"]["sha256"] and
                    review["inputs"]==key_of({k:data[k] for k in ("segment","facts","details","floor")}),
                    "different reviewed corpus")
            facts = _read(here,data["facts"])
            x = facts["study"]
            e = _read(here,data["details"])["study"]["electrical"]
            panel = _read(here,data["floor"])
            floor = panel["floor"]
            delivery_origin.check(here,data,evidence,x,e,panel,facts["inputs"])
            h = review["subject"]["handle"]
            rule = dict(subject=review["subject"],scope=review["scope"],rule="ordinary_unmarked_single",
                        contrary=[],accompanying=[],basis=key_of([x,e,floor]),source=review["source"]["sha256"])
            ref = data["segment"]
            row,marks,vertical = route(here/ref["path"],ref["sha256"],x,e,floor,rule)
            parts = intervals(h,marks,review["limits"],review["conflicts"])
            total = str(D(row["symbol_m"])+D(vertical["drop_m"]))
            from wet_branch import wire_review
            rule = review["wire"]
            wire = wire_review(row["wire_observation"],rule,key_of(rule))
            out = admit(parts,total,wire,row["condition"]["count"])
            return dict(out,origin=evidence,identity=row["identity"],scope=row["scope"],request=sha256,
                        mount=row["mount"],legend=row["legend"],native=x["routes"][h]["xd"],
                        horizontal_m=row["symbol_m"],vertical=vertical,geometry_m=total,
                        profile=row["sections"],alternatives=row["scenarios"],limits=parts,
                        sources=marks,conflicts=review["conflicts"],evidence=key_of(review),
                        formal=None,procurement=None,actual_box=None,whole_coverage=None)
    except (KeyError,IndexError,TypeError,AttributeError,ArithmeticError) as exc:
        raise ValueError("incomplete delivery evidence") from exc


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("request","sha256","evidence","output"):
        parser.add_argument("--"+arg,required=True)
    args = parser.parse_args()
    try:
        write_new(Path(args.output),query(args.request,args.sha256,args.evidence))
    except (ValueError,OSError) as exc:
        parser.error(str(exc))
