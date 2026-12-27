"""Isolated radial design accounts. See SOCKET-TREE.md for the pin trust boundary."""
import argparse
from copy import deepcopy
from decimal import Decimal as D, Context, localcontext
import json
import sys

from socket_events import _placement, vertical, allowance, number, _steps, _measures, _box_key
from socket_budget import key_of, require, fields, event_ref, digest, handle
from dwelling_book import index_view
from tree_topology import topology


def _vertical(scope, plan, ports, root):
    values, zones = {}, {}
    devices=plan["devices"]
    for h in ports:
        d=devices[h]
        require(d["floor"]==scope["floor"] and d["device"]==h and d["datum"]==devices[root]["datum"]
                and d["type"]==("panel" if h==root else "socket") and d["port"]=="bottom",
                "wrong placement or mounting datum")
        slab=number(d["slab_m"])
        finish=number(d["finish_m"])
        require(finish>=slab,"invalid floor construction")
        if d["height_m"] is None:
            _placement(d,key_of(d))
        require(zones.setdefault(d["local"],(slab,finish))==(slab,finish),"inconsistent floor table")
        values[h]=None if d["height_m"] is None else vertical(d,key_of(d))
    return values,{k:v[0] for k,v in zones.items()}


def _reserve(view,plan,root,source):
    a=plan["allowance"]
    if a is None:
        return None
    require(a["panel"]==root and a["route"]==source and a["endpoint"]=="bottom",
            "reserve at wrong exit")
    reserve=allowance(a,key_of(a))
    panel=next(x for x in view["devices"] if x["h"]==root)
    _measures(panel,"width",number(a["width_m"]))
    _measures(panel,"box_height",number(a["height_m"]))
    return reserve


def _circuit(t,pin):
    raw,paths,ports,boxes,walls=topology(t)
    q,plan=t["view"],t["plan"]
    scope=q["scope"]
    root=scope["panel_ref"]
    source=raw["incident"][root][0]
    heights,tops=_vertical(scope,plan,ports,root)
    reserve=_reserve(q,plan,root,source)
    boundary,conduits,bundles={},{},{}
    events,sections,holds=[],[],[]
    missing=set()
    def hold(ref,*materials):
        holds.append(dict(reason=ref,materials=list(materials)))
        missing.update(materials)

    def record(h,kind,amount,ref):
        s=plan["stock"][h]
        m=D(amount)
        require(m.is_finite() and m>=0,"negative or nonfinite path")
        events.append(dict(edge=h,kind=kind,ref=ref,m=str(m),conduit=s["conduit"],
                           bundle=s["bundle"],pipe_m=str(m) if s["pipe"] else None,
                           wire_m=str(m*len(s["cores"])) if s["wire"] else None))

    if reserve is None:
        hold("missing allowance evidence","wire")
    for h,(a,b) in paths.items():
        s=plan["stock"][h]
        fields(s,"pipe conduit wire bundle cores method source")
        require(s["method"]=="FC" and digest(s["source"]) and type(s["cores"]) is list
                and sorted(s["cores"])==["L","N","PE"],"unknown method or core identity")
        for k,refs in [("conduit",conduits),("bundle",bundles)]:
            require(event_ref(s[k]) and refs.setdefault(_box_key(s[k]),h)==h,"reused physical interval")
        for k,expected in (("pipe","RPE25"),("wire",["BV","4",3])):
            if s[k] is None:
                hold("unresolved "+k+" on "+h,k)
            else:
                require(key_of(s[k])==key_of(expected),"different material or count")
        row=raw["edges"][h]
        rev=a!=row["ends"][0]
        profile=plan["levels"][h]
        parts=[]
        if profile is None:
            hold("missing slab intervals on "+h,"pipe","wire")
        else:
            parts=_steps({"h":h},profile,plan["devices"].get(a),plan["devices"].get(b))
            for z in profile:
                require(tops.setdefault(z["zone"],number(z["top_m"]))==number(z["top_m"]),
                        "conflicting slab profile")
            for node,z in ((a,profile[0]),(b,profile[-1])):
                require(boundary.setdefault(node,z["zone"])==z["zone"],"floor break without transition")
        sections.append(dict(row,reverse=rev,start=a,end=b,interval=["0","1"],stock=s,profile=profile,
                             changes=parts,design_xy=[p[:2] for p in row["native"]["v"][::-1 if rev else 1]],
                             installed_axis=None))
        record(h,"horizontal",row["horizontal_m"],h)
        for ch in parts:
            record(h,"level",abs(D(ch["change_m"])),ch["at"])
        for n,kind in ((a,"down"),(b,"up")):
            if n in heights:
                if heights[n] is None:
                    hold("missing height "+n,"pipe","wire")
                else:
                    record(h,kind,heights[n],n)
    for g,wall in zip(plan["groups"],walls,strict=True):
        incoming=g["arrivals"][0]
        for link in wall["segments"]:
            record(incoming,"wall",link["along_m"],[link["start"],link["end"]])
            if D(link["change_m"]):
                record(incoming,"wall_height",abs(D(link["change_m"])),[link["start"],link["end"]])
    for r in reserve or []:
        events.append(dict(edge=source,kind="reserve",ref=r["core"],m=None,pipe_m=None,
                           wire_m=r["m"] if plan["stock"][source]["wire"] else None,
                           conduit=None,bundle=plan["stock"][source]["bundle"]))
    ids=[key_of([h["edge"],h["kind"],h["ref"]]) for h in events]
    require(len(set(ids))==len(ids),"replayed event")
    totals={}
    for k in ("pipe","wire"):
        col=k+"_m"
        totals[col]=None if k in missing else str(sum(D(x[col]) for x in events if x[col] is not None))
    return dict(version=1,scope=scope,circuit="WL2",row=t["row"],paths=sorted(t["paths"]),
                sections=sections,ports=ports,junctions=plan["joints"],walls=walls,
                boxes=sorted(boxes),events=events,reserve=reserve,holds=holds,
                status="partial" if missing else "conditional",**totals,
                binding=pin,observation=t["view_pin"],source=t,actual_spacing=None,
                aggregatable=False,installation=None,
                formal=None,actual_connection=None,actual_box=None,actual_axis=None,
                procurement=None,coverage=None)


def query(request,pin,*,project_pitch_mm="100"):
    try:
        require(key_of(request)==pin,"unreviewed tree")
        pitch=request["plan"]["pitch"]
        if pitch is not None:
            require(number(pitch["mm"])==number(project_pitch_mm),"different project pitch")
        with localcontext(Context(prec=220)):
            return _circuit(deepcopy(request),pin)
    except (KeyError,IndexError,ArithmeticError,TypeError,AttributeError) as exc:
        raise ValueError("invalid tree evidence") from exc


def restore(request,pin,prior,*,project_pitch_mm="100"):
    current=query(request,pin,project_pitch_mm=project_pitch_mm)
    require(key_of(current)==key_of(prior),"inconsistent schedule replay")
    return current


def _reconcile(peers):
    """Check co-observed claims in one floor, database and insertion before filtering."""
    if len(peers)<2:
        return
    taken=set()
    native,contacts,labels,rows,panels={},{},{},{},{}
    books=[]
    for result,assets in peers:
        view=result["source"]["view"]
        book=index_view(view,result["observation"])
        books.append(book)
        for edge in result["source"]["plan"]["stock"]:
            contacts[edge]=set()
            labels[edge]=set(book["labels"][edge])
        for table in ("devices","wires"):
            for item in view[table]:
                if item["h"] in assets:
                    identity=(table,key_of(item))
                    require(native.setdefault(item["h"],identity)==identity,"contradictory peer entity")
        for item in view["arrows"]:
            h=item["h"]
            require(native.setdefault(h,("arrows",key_of(item)))==("arrows",key_of(item)),
                    "contradictory peer pointer")
        for hit in view["hits"]:
            if hit["edge"] in assets:
                contacts[hit["edge"]].add(key_of(hit))
        for row in view["rows"]:
            if row["h"]==result["row"]:
                panel=(row["source"],row["frame"],row["panel_h"])
                require(panel not in rows,"shared peer system outlet")
                rows[panel]=row
                panels[result["scope"]["panel_ref"]]=row
        keys={("box",box) for box in result["boxes"]}
        for section in result["sections"]:
            keys.update((k,_box_key(section["stock"][k])) for k in ("conduit","bundle"))
        require(taken.isdisjoint(keys),"shared physical claim across dwellings")
        taken.update(keys)
    for book in books:
        view=book["observation"]
        for edge in labels.keys() & book["labels"].keys():
            require(labels[edge].issuperset(book["labels"][edge]),"competing peer pointer")
        for table in ("devices","wires","arrows","rows","hits"):
            for item in view[table]:
                h=item.get("h")
                if table=="hits" and item["edge"] in contacts:
                    require(key_of(item) in contacts[item["edge"]],"contradictory peer contact")
                if table=="rows":
                    if item["label"]=="WL2" and "panel_ref" in item:
                        require(handle(item["panel_ref"]) not in panels,"peer outfeed claim")
                    if {"frame","panel_h"}<=item.keys():
                        panel=(item.get("source"),handle(item["frame"]),handle(item["panel_h"]))
                        row=rows.get(panel)
                        if row and (item["label"]=="WL2" or item["h"]==row["h"]):
                            require(key_of(item)==key_of(row),"contradictory peer system row")
                if table in ("devices","wires") and h in native:
                    require(native[h]==(table,key_of(item)),"contradictory peer observation")
                    continue
                if table!="hits" and "device" in item:
                    require(handle(item["device"]) not in native,"peer allocation")
                for k,role in (("box","box"),("conduit","conduit"),("pipe_id","conduit"),
                               ("bundle","bundle"),("bundle_id","bundle")):
                    if k in item:
                        require((role,_box_key(item[k])) not in taken,"peer occupancy")
                for name in ("prior","conflicts","occupied"):
                    for claim in item.get(name,[]):
                        require(("box" not in claim or ("box",_box_key(claim["box"])) not in taken)
                                and ("device" not in claim or handle(claim["device"]) not in native),
                                "peer allocation")


LENSES = "building floor dwelling circuit material spec device edge branch room scenario".split()


def batch(requests,pin,*,project_pitch_mm="100",**filters):
    """Compare scenarios. Neither a scope label nor a content pin attests a placement."""
    require(type(requests) is list and requests and key_of(requests)==pin,"different batch")
    require(filters.keys()<=set(LENSES),
            "unknown lens")
    circuits,selections=[],{}
    used,origins,modes,peers=set(),set(),{},{}
    for t in requests:
        y=query(t,key_of(t),project_pitch_mm=project_pitch_mm)
        s=y["scope"]
        home=tuple(s[k] for k in ("project","building","floor"))
        place=home+(s["residence"]["unit"] if "residence" in s else s["layout"],)
        mode="residence" in s
        require(modes.setdefault(home,mode)==mode,"incomparable dwelling identities")
        assets={*y["ports"],*(item["edge"] for item in y["sections"]),
                *(d["h"] for g in t["plan"]["groups"] for d in g["members"])}
        source=home+(s["snapshot"],tuple(s["parent"]))
        occupied={source+(h,) for h in assets}
        require(place not in used and origins.isdisjoint(occupied),"competing WL2 scenarios")
        used.add(place)
        origins.update(occupied)
        circuits.append(y)
        peers.setdefault(source,[]).append((y,assets))
    for group in peers.values():
        _reconcile(group)
    for y in circuits:
        s,t=y["scope"],y["source"]
        ds=t["plan"]["devices"]
        rooms={h:d["room"] for h,d in ds.items()}
        rooms.update({d["h"]:g["room"] for g in t["plan"]["groups"] for d in g["members"]})
        for e in y["events"]:
            h=e["edge"]
            devices=[v for v,pairs in y["ports"].items() if any(p[0]==h for p in pairs)]
            if e["kind"] in ("wall","wall_height"):
                devices=e["ref"]
            elif e["kind"]=="reserve":
                devices=[s["panel_ref"]]
            elif e["kind"] in ("up","down"):
                devices=[e["ref"]]
            keys=dict(scenario=[y["binding"]],building=[s["building"]],floor=[s["floor"]],dwelling=[s["dwelling"]],
                      circuit=["WL2"],edge=[h],device=devices,room=[rooms[d] for d in devices],
                      branch=[p[-1] for p in y["paths"] if h in p],
                      material=[k for k in ("pipe","wire") if e[k+"_m"] is not None])
            names={"pipe":"RPE25","wire":"BV-3x4"}
            keys["spec"]=[names[k] for k in keys["material"] if filters.get("material",k)==k]
            if ("room" in filters and "device" in filters and
                    rooms.get(filters["device"])!=filters["room"]):
                continue
            if all(v in keys[k] for k,v in filters.items()):
                # Stable across lenses and display names. This identifies a drawing
                # observation, not a debit, and must not coalesce template copies.
                event=key_of([s["snapshot"],s["parent"],e["edge"],e["kind"],e["ref"]])
                selections.setdefault(y["binding"],[]).append(
                    dict(e,scope=s,source=y["binding"],observation_event=event,aggregatable=False))
    # Only one matching scenario can ever supply a flat list. Do not also
    # publish a second copy of the selected rows in the comparison groups.
    single=selections.popitem()[1] if len(selections)==1 else []
    return dict(circuits=circuits,selected=single,selections=selections,pin=pin,
                aggregation="comparison_only",aggregatable=False,amounts=None,
                formal=None,procurement=None)


def _unique(pairs):
    out=dict(pairs)
    require(len(out)==len(pairs),"duplicate key")
    return out


if __name__=="__main__":
    parser=argparse.ArgumentParser(description="Read a pinned socket tree batch from stdin")
    parser.add_argument("pin")
    parser.add_argument("--project-pitch-mm",default="100")
    for k in LENSES:
        parser.add_argument("--"+k)
    args={k:v for k,v in vars(parser.parse_args()).items() if v is not None}
    try:
        data=json.loads(sys.stdin.buffer.read(),object_pairs_hook=_unique)
        print(json.dumps(batch(data,**args),allow_nan=False))
    except (ValueError,TypeError,AttributeError,KeyError) as exc:
        parser.error(str(exc))
