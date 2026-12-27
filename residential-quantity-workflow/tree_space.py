"""Design record with immutable observation coordinates and no installed axis."""
from copy import deepcopy
from fractions import Fraction
from decimal import Decimal as D, localcontext, Context
from socket_budget import fields, key_of, require, digest
from socket_tree import query
from socket_events import number
from tree_projection import study


def _station(xy,at):
    p=Fraction(at)
    legs=[]
    for a,b in zip(xy,xy[1:]):
        v=[D(y)-D(x) for x,y in zip(a,b)]
        legs.append((a,v,sum(x*x for x in v).sqrt()))
    remain=sum(l[2] for l in legs)*p.numerator/p.denominator
    for a,v,length in legs:
        if remain<=length:
            return [str(D(x)+d*remain/length) for x,d in zip(a,v)]
        remain-=length
    raise ValueError("transition outside design path")


def _vertical(result,links):
    points={r["edge"]:r["xy"] for r in links}
    ordered={r["edge"]:r for r in result["sections"]}
    vertical=[]
    for evt in result["events"]:
        k,h,ref=evt["kind"],evt["edge"],evt["ref"]
        if k in ("down","up"):
            d=result["source"]["plan"]["devices"][ref]
            low=number(d["slab_m"])
            high=number(d["finish_m"])+number(d["height_m"])
            start,end=(high,low) if k=="down" else (low,high)
            xy=points[h][0 if k=="down" else -1]
        elif k=="level":
            intervals=ordered[h]["profile"]
            prev,z=next((a,b) for a,b in zip(intervals,intervals[1:]) if b["at"]==ref)
            start,end=number(prev["top_m"]),number(z["top_m"])
            xy=_station(points[h],ref)
        else:
            # A wall spacing receipt does not fix a physical turn coordinate.
            continue
        require(abs(end-start)==D(evt["m"]),"inconsistent vertical")
        vertical.append(dict(edge=h,kind=k,ref=ref,xy=xy,from_m=str(start),to_m=str(end)))
    return vertical


def store(envelope,pin,*,project_pitch_mm="100"):
    fields(envelope,"kind request transform source unit")
    require(key_of(envelope)==pin and digest(envelope["source"]) and envelope["unit"] in ("mm","m")
            and envelope["kind"] in ("tree","study"),"unsupported spatial receipt")
    data=deepcopy(envelope)
    q=data["request"]
    measure=data["kind"]=="tree"
    with localcontext(Context(prec=220)):
        require(type(data["transform"]) is list and len(data["transform"])==6
                and all(type(c) in (float,int) and D(str(c)).is_finite() for c in data["transform"]),
                "missing rigid frame")
        a,b,c,d,tx,ty=map(lambda x:D(str(x)),data["transform"])
        require(a*a+b*b==c*c+d*d==1 and a*c+b*d==0,"nonrigid coordinates")
        scale=D(1 if data["unit"]=="mm" else "0.001")
        result=query(q,key_of(q),project_pitch_mm=project_pitch_mm) if measure else study(q,key_of(q))
        sections=result["sections"] if measure else result["edges"].values()
        links=[]
        for item in sections:
            vertices=item["native"]["v"]
            xy=[]
            for p in vertices[::-1 if item.get("reverse") else 1]:
                x,y=map(lambda v:D(str(v)),p[:2])
                xy.append([str((a*x+b*y+tx)*scale),str((c*x+d*y+ty)*scale)])
            length=sum(((D(x)-D(u))**2+(D(y)-D(v))**2).sqrt()
                       for (x,y),(u,v) in zip(xy,xy[1:]))
            require(abs(length/scale/1000-D(item["horizontal_m"]))<D("1e-150"),"distorted path")
            profile=item.get("profile")
            links.append(dict(edge=item["edge"],native_mm=vertices,xy=xy,
                              interval=["0","1"],top_m=profile,installed=None,
                              stock=item.get("stock"),design_z=None if not profile else
                              [[r["at"],r["top_m"]] for r in profile]))
        return dict(envelope=data,source=pin,result=result,links=links,installed=None,formal=None,
                    vertical=_vertical(result,links) if measure else None)


def recover(envelope,pin,saved,*,project_pitch_mm="100"):
    actual=store(envelope,pin,project_pitch_mm=project_pitch_mm)
    require(key_of(actual)==key_of(saved),"record replay mismatch")
    return actual
