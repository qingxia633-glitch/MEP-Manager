"""Finite service alternatives, not a panel traversal or an electrical grant."""
from decimal import Context, Decimal as D, localcontext
import re
import unicodedata

from branch_trace import breaks, catalog, exchanges, interior
from delivery_ledger import digest
from slab_sources import handle
from route_intervals import key_of


def branch_options(text, n, role):
    """Recognize complete grouped ordinary/emergency branch clauses, never isolated keywords."""
    raw=unicodedata.normalize("NFKC",text).strip().removesuffix("。")
    raw=re.sub(r"^[0-9]+(?:[.][0-9]+)+\s+","",raw)
    match=re.fullmatch("普通照明分支回路([^;]+);应急照明分支回路([^;]+)",raw)
    if not match or role not in ("ordinary","emergency") or type(n) is not int:
        return []
    result=[]
    for i,section in enumerate(match.groups()):
        for clause in section.split(","):
            r=re.fullmatch(r"([1-9][0-9]*)~([1-9][0-9]*)根(?:线)?穿?((?:PC|SC|RPE)[1-9][0-9]+)管?"
                           r"(?:\(JDG\s*([1-9][0-9]+)\)管)?",clause)
            if not r or int(r[1])>int(r[2]):
                return []
            if i==(role=="emergency") and int(r[1])<=n<=int(r[2]):
                result.append(r[3])
                if r[4]:
                    result.append("JDG"+r[4])
    return result


def _scope(scope, parts):
    try:
        return (digest(scope["snapshot"]) and handle(scope["owner"]) not in set(map(handle,parts))
                and scope.get("unit","mm")=="mm" and type(scope["parent_path"]) is list
                and all(handle(h) for h in scope["parent_path"])
                and all(type(scope[k]) is str and scope[k].strip()
                        for k in ("project_id","space","building","floor","frame","drawing_id","dwelling")))
    except (ValueError,TypeError,KeyError):
        return False


def _applies(basis,rule,pin,fields):
    return (type(rule) is dict and set(rule)==set(("basis source full other "+fields).split())
            and digest(pin) and pin==key_of(rule) and rule["basis"]==basis and rule["other"]==[]
            and rule["full"] is True and digest(rule["source"]))


def fragment(scope, fragment, parent, rule=None, pin=None):
    with localcontext(Context(prec=110)):
        g=interior(scope,fragment,parent)
    basis=key_of([scope,fragment,parent,g])
    row=dict(basis=basis,geometry=g,pipe=None,wire=None,pipe_m=None,wire_m=None,budget_m=None)
    if _scope(scope,g["parts"]) and _applies(basis,rule,pin,"pipe wire"):
        row["pipe"]={None:None,"common":"NO_EXTRA_PIPE","duplicate":"NO_EXTRA_PIPE",
                     "separate":"SEPARATE_PIPE"}.get(rule["pipe"])
        row["wire"]={None:None,"duplicate":"NO_EXTRA_WIRE",
                     "separate":"SEPARATE_BUNDLE"}.get(rule["wire"])
    return row


def gap(scope, edges, pair, rule=None, pin=None):
    """A recovery claim concerns just this void and exactly one material family."""
    with localcontext(Context(prec=110)):
        edges=tuple(edges)
        event,=breaks(scope,edges,[pair])["events"]
        basis=key_of([scope,catalog(scope,edges),event])
        row=dict(basis=basis,geometry=event,circuit=None,model=None,quantity=None,pipe_m=None,
                 wire_m=None,installed=None)
        if (not _scope(scope,event["parts"]) or
                not _applies(basis,rule,pin,"stock model cores existing") or rule["existing"]!=[]):
            return row
        material=rule["model"]
        wires=rule["cores"]
        length=D(event["mm"])/1000
        if (rule["stock"]=="wire" and material in (["BV","2.5"],["BV","4"])
                and type(wires) is list and wires and len(set(wires))==len(wires)
                and set(wires)<={"L","N","PE"}):
            amount=str(length*len(wires))
            row.update(quantity=amount,wire_m=amount,model=material)
        if (rule["stock"]=="pipe" and wires==[] and type(material) is list and len(material)==2
                and material[0] in ("SC","PC","RPE","JDG") and material[1] in ("16","20","25","32")):
            row.update(quantity=str(length),pipe_m=str(length),model=material)
        return row


def invariant(scope, paths, systems, cases, pin):
    """Only for independently scoped, bijective assignments and identical complete material roles."""
    result=exchanges(sorted(systems),paths,systems,
                     dict(scope=scope,bindings=paths,full=True,shared=[],other=[]))
    possible=result["possibilities"]
    out=dict(possible=possible,conditional=None,assignment=None,budget_m=None)
    if (not result["invariant"] or not _scope(scope,paths)
            or type(result["invariant"]["use"]) is not str or not result["invariant"]["use"].strip()
            or not 1<=result["invariant"]["count"]<=3
            or pin!=key_of([scope,paths,systems,cases]) or
            sorted(key_of(v["assignment"]) for v in cases)!=sorted(map(key_of,possible))):
        return out
    if set(result["invariant"])!=set("wire count pipe path use".split()):
        return out
    for case in cases:
        spans=case["spans"]
        if (set(case)!={"assignment","source","spans"} or set(spans)!=set(paths)
                or not digest(case["source"]) or key_of(spans)!=key_of(cases[0]["spans"])):
            return out
        for h,r in spans.items():
            if (set(r)!=set("trace allowance steps shared split ends owner full".split()) or
                    not digest(r["trace"]) or r["allowance"]!="excluded" or r["full"] is not True
                    or r["shared"]!=[] or r["split"]!=[] or r["owner"]!=h or r["ends"]!=["box","load"]
                    or type(r["steps"]) is not list or not all(digest(d) for d in r["steps"])
                    or len(r["steps"])!=len(set(r["steps"]))):
                return out
        ids=[d for r in spans.values() for d in [r["trace"],*r["steps"]]]
        if len(ids)!=len(set(ids)):
            return out
    return dict(out,conditional=result["invariant"])
