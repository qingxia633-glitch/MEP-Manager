"""Finite leader diagnostics. No implied interval, electrical contact or new tolerance."""
from decimal import Context, localcontext
from fractions import Fraction
import math
from copy import deepcopy

from branch_trace import CONTACT, catalog
from dwelling_inventory import require
from interval_geometry import cross, dot, decimal, segments, sub, xy
from reserved_conduit import observe
from route_intervals import key_of
from slab_sources import handle


def _measure(h, i, seg, tip, ray, scale):
    require(not seg.sweep, "curved target outside straight leader study")
    a, b = seg.a[:2], seg.b[:2]
    line = sub(b,a)
    q = sub(tip,a)
    length2 = dot(line,line)
    foot = dot(q,line)/length2
    nearest = min(1,max(0,foot))
    delta = [u-nearest*v for u,v in zip(q,line)]
    distance2 = dot(delta,delta)
    determinant = cross(ray,line)
    station = -cross(q,ray)/determinant if determinant else None
    along = -cross(q,line)/determinant if determinant else None
    direction = decimal(dot(ray,ray)).sqrt()
    distance = decimal(distance2).sqrt()
    result = dict(route=h,leg=i,foot=str(foot),distance_mm=str(distance),paper_mm=str(distance/scale),
                  angle_degrees=math.degrees(math.atan2(abs(determinant),abs(dot(ray,line)))),
                  intersection=None if station is None else str(station),
                  along_mm=None if along is None else str(decimal(along)*direction),
                  finite=station is not None and 0<station<1,
                  shaft_hit=station is not None and 0<=station<=1 and -1<=along<=0)
    return distance2, result


def query(request, pin):
    """Review a named hypothesis against the entire captured competitor set, including hidden lines."""
    request=deepcopy(request)
    require(key_of(request)==pin and set(request)=={"scope","context","annotation","edges"},
            "unbound leader study")
    s,c=request["scope"],request["context"]
    require(set(c)=={"scale","target","domain","scope","mirrored","clear","endpoint"}
            and key_of(c["scope"])==key_of(s) and s["space"]=="ModelSpace" and s["unit"]=="mm"
            and all(type(s[k]) is str and s[k].strip() for k in
                    ("project_id","drawing_id","revision","dwelling","frame","floor","building"))
            and type(s["parent_path"]) is list and all(handle(h) for h in s["parent_path"])
            and type(c["scale"]) is int and c["scale"]>0, "unknown sheet or coordinate frame")
    edges=request["edges"]
    require(type(edges) is list and type(c["domain"]) is list,"missing finite survey")
    rows=catalog(s,edges)
    target=handle(c["target"])
    domain=set(map(handle,c["domain"]))
    require(target in rows and domain<=rows.keys() and len(domain)==len(c["domain"]), "missing targets")
    note,=observe(s,edges,[request["annotation"]])
    occupied=[handle(k) for k in [*s["parent_path"],s["owner"],s["frame"],
              *rows,request["annotation"]["raw"]["5"][0],*request["annotation"]["raw"].get("340",[])]]
    require(len(set(occupied))==len(occupied),"conflicting frame, parent or primitive")
    require(len(note["tips"])==1,"compound arrow")
    tip=xy(note["tips"][0])
    ray=sub(tip,xy(note["base"]))
    require(dot(ray,ray)>0,"no leader direction")
    with localcontext(Context(prec=90)):
        scores=[_measure(h,i,part,tip,ray,c["scale"]) for h,row in rows.items()
                for i,part in enumerate(segments(dict(row,hidden=False)))]
        scores.sort(key=lambda entry:(entry[0],entry[1]["route"],entry[1]["leg"]))
        d,first=scores[0]
        other=scores[1][0] if len(scores)>1 else None
        valid=(note["type"]=="reserve" and target in domain and first["route"]==target
               and not rows[target].get("hidden") and c["clear"] is True and c["mirrored"] is False
               and c["endpoint"]=="unclassified" and first["finite"]
               and 0<Fraction(first["foot"])<1 and (other is None or decimal(other).sqrt()-decimal(d).sqrt()>decimal(CONTACT)))
        status="unresolved"
        if valid and note["hits"]==[target]:
            status="direct"
        elif valid and d>CONTACT**2 and not note["affected"]:
            # Descriptive ranking only. Retain the runner-up and all shaft crossings.
            if other is None or decimal(other).sqrt()>abs(decimal(Fraction(first["along_mm"]))):
                if first["shaft_hit"]:
                    status="overshoot"
                elif 0<decimal(Fraction(first["along_mm"]))<=decimal(dot(ray,ray)).sqrt():
                    status="short"
        return dict(source=pin,scope=s,note=note,nearest=first,ranking=[v for _,v in scores],
                    shaft_mm=str(decimal(dot(ray,ray)).sqrt()),status=status,
                    candidate=target if status!="unresolved" else None,interval=None,pipe_m=None,
                    wire_m=None,electrical_connection=None,formal=None)
