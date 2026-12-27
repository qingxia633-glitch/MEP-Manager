"""Optional building sidecar. Reconcile separate pinned requests; no solid geometry."""
from copy import deepcopy
from decimal import Context, Decimal as D, localcontext
from fractions import Fraction
from time import perf_counter

from delivery_ledger import digest
from dwelling_inventory import require
from quantity_review import examine
from residential_identity import floor_id, private_name, text
from route_intervals import key_of
from slab_sources import handle
from spatial_record import recover


def _text(s):
    return type(s) is str and bool(s) and s.strip()==s


def _join(path, x):
    plan=path["design"]
    require(plan is not None,"no located design path")
    base=plan["basis"]
    if x["stock"] in ("wire","cable") and x["kind"]!="reserve":
        require(base["wire_count"]==x["n"],"different bundle")
    if x["kind"]!="horizontal":
        require(sorted(map(Fraction,x["interval"]))==[0,1],"partial interval on whole event")
    if x["kind"]=="reserve":
        items=[i for i in base["extras"] if "reserve:"+i["id"]==x["axis"]]
        require(len(items)==1 and D(items[0]["m"])==D(x["m"]),"unknown nonphysical reserve")
        return None
    if x["kind"]=="horizontal":
        a,b=map(Fraction,x["interval"])
        ratio=abs(b-a)
        expect=D(plan["horizontal_m"])*ratio.numerator/ratio.denominator
    elif x["kind"]=="step":
        events=[s for s in base["steps"] if "step:"+s["source"]==x["axis"]]
        require(len(events)==1, "unidentified level change")
        expect=abs(D(events[0]["to_m"])-D(events[0]["from_m"]))
    else:
        v=base["vertical"]
        require(x["kind"] in ("drop","box") and v and x["axis"]==x["kind"]+":"+v["device"],
                "different elevation terminal")
        expect=D(plan["endpoint_m"])
    delta=expect-D(x["m"])
    # The legacy arithmetic streams use 80+ significant figures. Preserve both;
    # never adjust a location or an event to erase that representation residual.
    require(abs(delta)<D("1e-78") if x["kind"]=="horizontal" else delta==0,"different geometry")
    return str(delta)


def _gap(source, records, row, scope, rows):
    require(all(source.get(k) is None for k in ("procurement","electrical_connection",
                "contract_quantity","formal","actual_box"))
            and ("wire_m" not in source or D(source["wire_m"])==D(row["m"])*row["n"]),
            "conflicting gap quantity or authority")
    if "observation" in source or "crossed" in source:
        obs=source.get("observation")
        crossed=source.get("crossed")
        ends=source["ends"]
        lineage=dict(scenario=source.get("scenario"),crossed=crossed,
                     endpoints=[dict(route=e["route"],end=e["end"]) for e in ends])
        require(type(obs) is dict and obs.get("unique") is True and obs.get("engineering_approval") is None
                and type(crossed) is dict and obs.get("crossed")==[crossed.get("handle")]
                and key_of(lineage)==source["id"] and source.get("combination")=="conditional_wire_only"
                and obs.get("length_m")==source["length_m"]
                and all(obs.get(k)==e["route"]["handle"] and obs.get(k+"_side")==e["end"]
                        for k,e in zip(("a","b"),ends)), "conflicting recovery witness")
    points=[]
    references=set()
    for end in source["ends"]:
        target=end["route"]
        record=records[target["handle"]]["path"]
        raw=record["native"]
        require(end.get("end") in ("start","end") and target["owner"]==raw["owner"]
                and record["design"] and record["design"]["basis"]["wire_count"]==row["n"],
                "wrong gap role or conductors")
        i=0 if end["end"]=="start" else -1
        for x in rows:
            if (x["owner"]==target["handle"] and x["kind"]=="horizontal"
                    and x["stock"] in ("wire","cable") and abs(i) in map(Fraction,x["interval"])):
                require(all(x[k]==row[k] for k in ("stock","model","size","n")),
                        "different conductors at cut")
        xyz=raw["v"][i]
        require(len(xyz)==3 and key_of(end.get("wcs"))==key_of(xyz) and all(type(x) in (int,float,str) for x in xyz),
                "wrong cut point")
        point=[D(n) for n in xyz]
        scale=1000 if scope["unit"]=="m" else 1
        leg=record["design"]["segments"][i]
        require(leg["kind"]=="plan","vertical or ambiguous cut")
        z=leg["a" if i==0 else "b"][2]
        references.add((key_of(record["registration"]),D(z) if z is not None else None))
        design=record["design"]["basis"]["xy_mm"][i]
        require([D(n) for n in design]==[n*scale for n in point[:2]],"replacement moved the cut")
        points.append(point)
    length=sum((b-a)**2 for a,b in zip(*points)).sqrt()*scale/1000
    require(len(references)==1 and points[0][2]==points[1][2] and abs(length-D(row["m"]))<D("1e-78")
            and sorted(map(Fraction,row["interval"]))==[0,1]
            and ("length_mm" not in source or D(source["length_mm"])==D(row["m"])*1000),
            "invalid derived distance")


def _axis(path, interval):
    plan=path["design"]
    require(plan and plan["located"] and not plan["basis"]["steps"],
            "shared pipe needs common located interval")
    a,b=[tuple(map(Fraction,x)) for x in plan["basis"]["xy_mm"]]
    points=sorted(tuple(x+t*(y-x) for x,y in zip(a,b)) for t in map(Fraction,interval))
    return key_of(path["registration"]),points,D(plan["basis"]["top_m"])


def _expect(line, record):
    plan=record["path"]["design"]
    if plan:
        basis=plan["basis"]
        vert=basis["vertical"]
        require(line["vertical"]==(vert["device"] if vert else None)
                and set(line["reserves"] or [])=={x["id"] for x in basis["extras"]}
                and set(line["steps"] or [])=={x["source"] for x in basis["steps"]},
                "different geometry obligations")


def _unit(q, clock):
    require(set(q)==set("unit layout placement scope finish_m reference routes review gaps connections".split())
            and all(_text(q[k]) for k in ("unit","layout")) and digest(q["reference"])
            and q["placement"] in ("normal","mirrored","unknown")
            and all(type(q[k]) is list for k in ("routes","connections","gaps")) and q["routes"]
            and (q["finish_m"] is None or _text(q["finish_m"]) and D(q["finish_m"]).is_finite()),
            "invalid dwelling record")
    scope=q["scope"]
    require(floor_id(scope["floor"]) and private_name(scope["dwelling"]) and private_name(q["layout"])
            and private_name(q["unit"])
            and all(text(scope[k]) for k in ("project_id","building","datum")),
            "ambiguous location key")
    native={k:scope[k] for k in ("project_id","drawing_id","snapshot","space","parent_path")}
    group={k:scope[k] for k in ("building","floor","dwelling")}
    start=perf_counter()
    records={}
    occupied={handle(k) for k in [scope["frame"],*scope["parent_path"]]}
    for link in q["routes"]:
        req=link["request"]
        ends=link["devices"]
        require(set(link)=={"request","room","devices"} and req["scope"]==scope
                and (link["room"] is None or _text(link["room"]))
                and type(ends) is list and len(ends)==2,"unbound placement")
        h=handle(req["native"]["h"])
        occupied.add(handle(req["native"]["owner"]))
        require(h not in records and all(d is None or handle(d)==d and d!=h for d in ends),
                "duplicate path or wrong endpoint")
        record=recover(req,key_of(req))
        if req["design"] and req["design"]["vertical"]:
            v=req["design"]["vertical"]
            require(ends[v["end"]]==v["device"],"wrong vertical end")
        records[h]=dict(path=record,room=link["room"],devices=ends,material=[],
                        actual_interface=None,actual_pipe=None)
    require(not any(d in records or d in occupied for r in records.values() for d in r["devices"]),"device as route")
    clock["recovery"]+=perf_counter()-start
    start=perf_counter()
    review=q["review"]
    report=None
    if review is not None:
        require(review["scope"]==dict(group,identity=native) and review["layout"]==q["layout"],
                "foreign dwelling inventory")
        report=examine(review,key_of(review))
        require({p["owner"] for p in review["lines"]}==set(records)
                and all(records[p["owner"]]["devices"]==p["ends"] for p in review["lines"]),
                "partial or different inventory")
        for line in review["lines"]:
            _expect(line, records[line["owner"]])
    clock["audit"]+=perf_counter()-start
    start=perf_counter()
    gaps={g["id"]:g for g in q["gaps"]}
    require(len(gaps)==len(q["gaps"]), "repeated derived link")
    if report:
        charged={}
        for row in report["rows"]:
            if row["kind"]=="gap":
                source=gaps.pop(row["axis"].removeprefix("gap:"),None)
                require(source and row["axis"]=="gap:"+source["id"] and row["stock"]=="wire" and digest(source["review_sha256"])
                        and D(source["length_m"])==D(row["m"]) and row["n"]==source["material"]["count"]
                        and row["model"]==source["material"]["model"] and row["size"]==source["material"]["section_mm2"]
                        and len(source["ends"])==2 and sorted(row["owner"].split("+"))==
                        sorted(e["route"]["handle"] for e in source["ends"]) and all(
                            all(e["route"][k]==v for k,v in native.items()) for e in source["ends"]),
                        "unrelated derived link")
                _gap(source,records,row,scope,report["rows"])
                continue
            shared=None
            for part in [row,*row.get("shared",[])]:
                field=records[part["owner"]]
                residual=_join(field["path"],part)
                if part["stock"] in ("wire","cable"):
                    a,b=sorted(map(Fraction,part["interval"]))
                    debit=part["owner"] if part["kind"]=="horizontal" else (part["owner"],part["axis"])
                    if part["kind"] in ("drop","box"):
                        debit=("vertical",part["axis"].split(":",1)[1])
                    intervals=charged.setdefault(debit,[])
                    require(all(a>=v or b<=u for u,v in intervals),"multiple bundles on one design count")
                    intervals.append((a,b))
                if "shared" in row:
                    axis=_axis(field["path"],part["interval"])
                    require(shared is None or axis==shared,"different shared intervals")
                    shared=axis
                field["material"].append(dict(owner=part["owner"],entry=key_of(row),stock=part["stock"],
                    model=part["model"],size=part["size"],kind=part["kind"],interval=part["interval"],
                    count=part["n"],design_id=part["physical"],axis=part["axis"],source=part["source"],
                    geometry_delta_m=residual,shared="shared" in row,outside_diameter=None))
    require(not gaps,"orphan derived link")
    used=set()
    for candidate in q["connections"]:
        k=candidate["route"],candidate["end"],candidate["floor"]
        require(set(candidate)=={"route","end","floor","source"} and digest(candidate["source"])
                and k[0] in records and type(k[1]) is int and k[1] in (0,1)
                and floor_id(k[2]) and k[2]!=scope["floor"] and k not in used,"invalid cross-floor candidate")
        used.add(k)
    clock["link"]+=perf_counter()-start
    return dict(records=records,ledger=report,**{k:v for k,v in q.items() if k not in ("routes","review")})


def _level(unit, reg, plan, schedule):
    if schedule is None:
        return None
    s = unit["scope"]
    row = schedule["rows"].get(s["floor"])
    require(type(row) is dict, "missing physical level row")
    target = reg["target"]
    require(set(row)==set("scope floor storey registration position design source resolution finish top".split())
            and type(row["storey"]) is str and row["storey"].startswith("L") and floor_id(row["storey"][1:])
            and all(schedule[k] == target[k] for k in ("building", "project_id", "datum"))
            and schedule["unit"] in ("m", "mm") and digest(schedule["source"])
            and row["position"] == unit["reference"] and row["registration"] == reg["proof"]
            and row["design"] == plan["basis"]["source"] and row["floor"] == s["floor"]
            and row["scope"] == key_of(s) and digest(row["source"]),
            "unbound level schedule")
    scale = 1000 if schedule["unit"] == "mm" else 1
    values = [row[k] for k in ("finish", "top", "resolution")]
    require(all(_text(v) and D(v).is_finite() for v in values), "invalid level precision")
    finish, top, step = [Fraction(v)/scale for v in values]
    delta = Fraction(reg["datum_delta_m"])
    from contacts import CONTACT_EPSILON
    require(step*1000 >= Fraction(str(CONTACT_EPSILON)) and all((v/step).denominator == 1 for v in (finish,top))
            and finish == Fraction(unit["finish_m"]) + delta
            and top == Fraction(plan["basis"]["top_m"]) + delta and top > finish,
            "unconfirmed schedule elevations")
    return row["storey"][1:], row["source"], step


def _placement(unit, path, schedule):
    s=unit["scope"]
    reg,plan=path["registration"],path["design"]
    frame=axis=proof=None
    delta=D(0)
    if reg:
        target=reg["target"]
        frame=tuple(target[k] for k in ("project_id","building","drawing_id","snapshot","revision",
                                         "space","unit","datum"))+(handle(target["frame"]),)
        proof=reg["proof"]
        delta=D(reg["datum_delta_m"])
        require(s["datum"] != target["datum"] or delta == 0,
                "offset within one datum")
        if plan:
            parts=plan["segments"]
            axis=[tuple(map(D,p[:2])) for p in (parts[0]["a"],parts[-1]["b"])]
    original = None
    rigid = False
    if axis:
        original = [tuple(map(D,path["original_segments"][0][key][:2])) for key in ("a","b")]
        (u,v),(w,t) = [tuple(Fraction(str(n)) for n in row) for row in reg["axes"]]
        rigid = (u*u+v*v == w*w+t*t == 1 and u*w+v*t == 0
                 and unit["placement"] == ("normal" if u*t>v*w else "mirrored"))
    tops = [D(v)+delta for v in [plan["basis"]["top_m"],*(s["to_m"] for s in plan["basis"]["steps"])]] if plan and plan["located"] else []
    return dict(tops=tops,original=original,rigid=rigid,level=_level(unit, reg, plan, schedule) if reg and plan and plan["located"] else None,
                unit=s["unit"],delta=delta,snapshot=s["snapshot"],drawing=s["drawing_id"],reference=unit["reference"],
                project=s["project_id"],building=s["building"],floor=s["floor"],datum=s["datum"],
                owner=handle(path["native"]["owner"]),parents=tuple(map(handle,s["parent_path"])),
                finish=D(unit["finish_m"])+delta if unit["finish_m"] is not None else None,
                top=D(plan["basis"]["top_m"])+delta if plan and plan["located"] else None,
                plan=plan["basis"]["source"] if plan else None,axis=axis,frame=frame,
                proof=proof,source=path["source"])


def _apart(left, right):
    a,b = sorted(left)
    c,d = sorted(right)
    from contacts import CONTACT_EPSILON
    eps = D(str(CONTACT_EPSILON))
    dx,dy = b[0]-a[0],b[1]-a[1]
    norm = dx*dx+dy*dy
    if all((dx*(p[1]-a[1])-dy*(p[0]-a[0]))**2 <= eps*eps*norm for p in (c,d)):
        lo,hi = sorted(dx*(p[0]-a[0])+dy*(p[1]-a[1]) for p in (c,d))
        if max(0,lo)<min(norm,hi):
            return False
    return all(any(abs(x-y)>D("0.000001") for p,q in zip(left,order)
                   for x,y in zip(p,q)) for order in (right,reversed(right)))


def _distinct_rows(a, b):
    if not a["level"] or not b["level"]:
        return False
    (x, u, p), (y, v, q) = a["level"], b["level"]
    low,high = sorted((a,b),key=lambda r:r["top"])
    return (x != y and u != v and a["proof"] != b["proof"] and a["plan"] != b["plan"]
            and a["reference"] != b["reference"]
            and 2*(Fraction(min(high["tops"]))-Fraction(max(low["tops"]))) > p+q
            and 2*(Fraction(high["finish"])-Fraction(low["finish"])) > p+q)


def _separate(a,b):
    require(all(a[k]==b[k] for k in ("snapshot","owner","project","building","datum","frame","unit","delta")),
            "alternative revision or inconsistent origin")
    distinct=(a["reference"]!=b["reference"] and a["proof"]!=b["proof"]
              and a["rigid"] and b["rigid"])
    if a["floor"]==b["floor"]:
        # Station equality is direction independent. Numeric drift is not a second position.
        require(a["parents"] and b["parents"] and a["parents"]!=b["parents"] and distinct and
                _apart(a["original"],b["original"]) and _apart(a["axis"],b["axis"])
                and _apart(b["original"],a["original"]) and _apart(b["axis"],a["axis"]),
                "no independent insertion and location")
        return True
    require(all(x["top"] is not None and x["finish"] is not None and x["top"]>x["finish"]
                for x in (a,b)) and (a["top"]-b["top"])*(a["finish"]-b["finish"])>0,
            "missing independent level positions")
    if not distinct or a["plan"] == b["plan"]:
        return False
    low,high=sorted((a,b),key=lambda p:p["top"])
    if a["level"] or b["level"]:
        return _distinct_rows(a,b)
    # Legacy reviewed plan + registration. Require separate vertical bands,
    # not a nominal storey height threshold or a nonzero numeric displacement.
    # Finer-than-mm levels require an explicit schedule and source precision.
    return (all((Fraction(z)*1000).denominator == 1 for x in (a,b) for z in (*x["tops"],x["finish"]))
            and max(low["tops"])<=high["finish"]<min(high["tops"]))


def batch(requests, pins, *, metrics=None, schedule=None, schedule_pin=None):
    """One external content pin per unit. Timing is returned outside the sealed record."""
    times=dict(verify=0.,recovery=0.,audit=0.,link=0.)
    require(type(requests) is list and requests and type(pins) is list and len(requests)==len(pins),
            "incomplete batch")
    if schedule is not None:
        schedule = deepcopy(schedule)
        require(key_of(schedule) == schedule_pin and type(schedule) is dict
                and set(schedule)==set("source building project_id datum unit rows".split())
                and type(schedule["rows"]) is dict and all(floor_id(k) for k in schedule["rows"]), "unreviewed level table")
    else:
        require(schedule_pin is None, "missing level table")
    levels=[]
    editions,charges={},{}
    units,amounts,seen,can_sum={},{},{},True
    with localcontext(Context(prec=220)):
        for raw,pin in zip(requests,pins):
            start=perf_counter()
            q=deepcopy(raw)
            require(key_of(q)==pin,"unreviewed residence")
            s=q["scope"]
            k=key_of([s["project_id"],s["building"],q["unit"],s["floor"],s["dwelling"]])
            require(k not in units,"duplicate dwelling or alternative")
            times["verify"]+=perf_counter()-start
            units[k]=unit=_unit(q,times)
            version=s["snapshot"],s["revision"]
            require(editions.setdefault((s["project_id"],s["drawing_id"]),version)==version,
                    "alternative drawing versions")
            places={}
            for h,record in unit["records"].items():
                places[h]=place=_placement(unit,record["path"],schedule)
                # A displayed storey may duplicate another row. Keep details, not a second debit.
                if schedule is not None and unit["ledger"]:
                    if not place["level"] or place["level"][0]!=s["floor"] or any(
                            not _distinct_rows(prev,place) for prev in levels if prev["floor"]!=s["floor"]):
                        can_sum=False
                    levels.append(place)
                keys=(("database",place["snapshot"],h),("drawing",place["project"],place["drawing"],h),
                      ("source",place["source"],h))
                others={k:v for key in keys for k,v in seen.get(key,{}).items()}
                for prior in others.values():
                    if not _separate(prior,place):
                        can_sum=False
                for key in keys:
                    seen.setdefault(key,{})[pin]=place
            unit["manifest"]=pin
            if unit["ledger"]:
                for row in unit["ledger"]["rows"]:
                    seat=places[row["owner"].split("+")[0]]
                    ids=[(label,row[label]) for label in ("physical","axis")]
                    if row["device"]:
                        ids.append(("vertical",handle(row["device"])))
                    for role,event in ids:
                        # A single terminal cannot belong to two simultaneous units,
                        # even when they submit different material accounts.
                        material=None if role=="vertical" else row["stock"]
                        bucket=charges.setdefault((s["snapshot"],material,role,event),{})
                        for other,prior in bucket.items():
                            if other!=k and not _separate(prior,seat):
                                can_sum=False
                        bucket[k]=seat
                for stock,value in unit["ledger"]["amounts"].items():
                    amounts[stock]=str(D(amounts.get(stock,"0"))+D(value))
    if metrics is not None:
        metrics.update(times)
    result=dict(units=units,amounts=amounts or None,whole_building=None,actual_connection=None,
                formal=None,procurement=None)
    if schedule is not None:
        result.update(schedule=schedule,schedule_pin=schedule_pin)
    if not can_sum:
        result.update(amounts=None, conflict="unproven simultaneous levels")
    return result
