"""Plan annotations. A hit is not an interval, a contract or an installed wire."""
import re
import unicodedata
from fractions import Fraction
from dwelling_inventory import require
from branch_trace import catalog, decode, passes
from interval_geometry import xy, segments
from panel_design import unique_landing
from route_intervals import key_of
from slab_sources import handle


def parse(text):
    require(type(text) is str and text.strip(), "missing original annotation")
    # A finite vocabulary. No keyword extraction from compound or negated clauses.
    t = unicodedata.normalize("NFKC",text.replace(r"\P"," ")).upper().strip()
    s = re.sub(r"[ \r\n\t]+","",t).removesuffix("。")
    pipe, methods = None,[]
    spec = re.fullmatch(r"预留(?:1[X×*])?(RPE|PC|SC|JDG)[ΦØ]?([1-9][0-9]{0,2})(?:MM)?管?(CCWC|WCCC|CC|WC)?",s)
    if (spec and spec[2] in "15 16 20 25 32 40 50 63 65 75 80 90 100 110 125 150".split()
            and not re.search(r"[0-9]\s+[0-9]",t) and
            not any(c.isnumeric() and c not in "0123456789０１２３４５６７８９" and c.isdigit() for c in text)):
        pipe = [spec[1],spec[2]]
        methods = re.findall("CC|WC",spec[3] or "")
        kind = "reserve"
    elif re.fullmatch("仅?预留空?管|只预埋,?不穿线",s):
        kind = "reserve"
    elif re.fullmatch("(?:预留管(?:同时)?|本段)穿线",s):
        kind = "wired"
    elif s in {"预留线","预留出线","预留接线盒","预留套管","预留孔洞","配电箱导线预留"} or re.fullmatch(
            r"[A-Z]{1,3}[1-9]\d*(?:/[A-Z]{1,3}[1-9]\d*)*|详见SEB大样图",s):
        kind = "unrelated"
    else:
        kind = "pending"
    return dict(text=text,type=kind,pipe=pipe,methods=methods)


def _annotation(item):
    r = item["raw"]
    require(all(record.get("67",["0"])==["0"] and record.get("410",["Model"])==["Model"]
                and all(k.isdigit() and type(v) is list for k,v in record.items())
                for record in item.values()), "unbound annotation metadata")
    if set(item)=={"raw"}:
        a = decode(r)
        return a,[a["h"]]
    text = item["text"]
    require(set(item)=={"raw","text"} and r["0"]==["LEADER"] and r["71"]==["1"]
            and text["0"] in (["TEXT"],["MTEXT"]) and r["340"]==text["5"]
            and text["330"]==r["330"] and len(text["1"])==1
            and (not text.get("3") or text["0"]==["MTEXT"]),"unsupported text link")
    for e in (text,r):
        require(len(e["5"])==len(e["330"])==1 and e.get("60",["0"])==["0"],"ambiguous identity")
    x,y,z = (r[k] for k in ("10","20","30"))
    require(len(x)==len(y)==len(z)>=2 and all(Fraction(v)==0 for v in z)
            and xy([x[0],y[0]])!=xy([x[1],y[1]]),"leader direction")
    body = "".join(text.get("3",[]))+text["1"][0]
    return dict(h=r["5"][0],owner=r["330"][0],text=body,base=[x[1],y[1]],
                tips=[[x[0],y[0]]]),[r["5"][0],text["5"][0]]


def observe(scope, edges, items):
    require(scope["unit"]=="mm","unknown plan scale")
    routes = catalog(scope,edges)
    require(len(routes)==len(edges),"plan must have one native owner")
    paths = {h:segments(dict(e,hidden=False)) for h,e in routes.items()}
    require(all(s.a[2]==s.b[2]==0 for parts in paths.values() for s in parts),
            "non-planar survey")
    ids = set(routes)|{handle(scope["owner"])}
    out = []
    for item in items:
        a,objects = _annotation(item)
        for k in objects:
            require(handle(k) not in ids,"repeated plan identity")
            ids.add(handle(k))
        require(handle(a["owner"])==handle(scope["owner"]),"foreign annotation")
        hits,affected = [],set()
        for p in a["tips"]:
            touched = {k for k,path in paths.items() if any(passes((*xy(p),0),seg) for seg in path)}
            affected.update(touched)
            try:
                tip = dict(a,owner=scope["owner"],xy=p)
                plan = [dict(e,owner=scope["owner"]) for e in routes.values()]
                h = unique_landing(tip,plan)
                require(unique_landing(tip,[dict(e,hidden=False) for e in plan])==h,
                        "hidden competition")
            except ValueError:
                hits.append(None)
            else:
                hits.append(handle(h) if touched=={handle(h)} else None)
        unique = hits if None not in hits and len(set(hits))==len(hits) else []
        out.append(dict(**parse(a["text"]),source=key_of([scope,item]),objects=objects,
                        base=a["base"],tips=a["tips"],affected=sorted(affected),observed_hits=hits,hits=unique))
    return sorted(out,key=lambda v:v["source"])


def intervals(route, observations, bounds, conflicts):
    """Partition external reviewed limits. Missing dispositions never grant scope."""
    h = handle(route)
    index = {v["source"]:v for v in observations}
    require(len(index)==len(observations) and type(conflicts) is list, "duplicate source or missing check")
    parts = {}
    for c in bounds:
        src = c["source"]
        require(set(c)=={"source","route","interval"} and src in index and src not in parts
                and handle(c["route"])==h and h in index[src]["hits"],"wrong landing")
        require(type(c["interval"]) is list and len(c["interval"])==2 and
                all(type(t) is str and re.fullmatch("[0-9]+(?:/[1-9][0-9]*)?",t)
                    for t in c["interval"]),"invalid interval")
        a,b = c["interval"]
        require(type(a) is type(b) is str and 0<=Fraction(a)<Fraction(b)<=1,"invalid station")
        parts[src] = Fraction(a),Fraction(b)
    lost = any(h in v["affected"] and v["type"]!="unrelated" and k not in parts for k,v in index.items())
    cuts = sorted({Fraction(0),Fraction(1)} | {x for pair in parts.values() for x in pair})
    out = []
    for a,b in zip(cuts,cuts[1:]):
        sources = sorted(k for k,(u,v) in parts.items() if u<=a<b<=v)
        forms = {(index[k]["type"],tuple(index[k]["pipe"] or []),tuple(index[k]["methods"])) for k in sources}
        kind,pipe,methods = "pending",(),()
        if conflicts or len(forms)>1:
            kind = "conflict"
        elif forms and not lost:
            kind,pipe,methods = forms.pop()
        out.append(dict(start=str(a),end=str(b),type=kind,sources=sources,
                        pipe=list(pipe) or None,methods=list(methods)))
    return out
