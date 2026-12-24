"""Read-only device branch evidence. No outgoing, budget or installation grant."""
import argparse
from decimal import Context, localcontext
from fractions import Fraction
from itertools import combinations, pairwise
from pathlib import Path
import re
import unicodedata

import laying_applicability as laying
import slab_sources
import slab_transition
from budget import LAMP_KINDS
from dwelling_inventory import device_record, require
from interval_geometry import cross, decimal, dot, sub
from laying_applicability import fields, verify_scope
from route_intervals import key_of
from slab_sources import decode, handle, load
from workflow_io import write_new


# Positive grammar is intentionally narrow. Unparsed observations still go
# through the original negative/exception screen over the whole capture.
LOCAL = re.compile(
    r"(照明|设备)支路 ([0-9A-Fa-f]+) ([0-9A-Fa-f]+)→([0-9A-Fa-f]+) "
    r"(?:平面\[([0-9]+(?:/[1-9][0-9]*)?),([0-9]+(?:/[1-9][0-9]*)?)\]|引下@([0-9A-Fa-f]+)) "
    r"(?:限([A-Z]+)([1-9][0-9]*)管)?(本段采用|本段不得采用|未注明时采用)(CC|FC|WC)敷设[。]?"
)


def supported_role(device, definitions, row):
    members = [m for m in definitions[device["name"]]["members"] if m.get("t")=="INSERT"]
    attrs = [a for d in [device,*members] for field in ("at","att") for a in d.get(field,[])]
    if any(str(a.get("k","")).strip()=="箱号" for a in attrs):
        return "panel"
    if (any(d.get("att") or d.get("invisible",False) is not False for d in [device,*members])
            or any(a.get("hidden",False) is not False or a.get("invisible",False) is not False
                   or type(a.get("flags",0)) is not int or a.get("flags",0) not in range(0,16,2)
                   for a in attrs)):
        return "unresolved"
    if len(row["role_candidates"])==1 and row["kind"] in (
            *LAMP_KINDS,"panel","light_switch","socket","wall_lamp","fan_controller","equipotential"):
        return row["kind"]
    return "unresolved"


def retraced(parts):
    # Exact planar overlap. Curves without independent coverage are already held.
    for p,q in combinations(parts,2):
        a,b,c,d = (v[:2] for v in (p.a,p.b,q.a,q.b))
        u = sub(b,a)
        if not cross(u,sub(c,a)) and not cross(u,sub(d,a)):
            lo,hi = sorted(dot(u,sub(x,a)) for x in (c,d))
            if max(0,lo) < min(dot(u,u),hi):
                return True
    return False


def endpoints(project, survey, observed, expected):
    devices = {d["h"]: d for d in survey["device_instances"]}
    ends = []
    for side in observed["endpoint_witnesses"]:
        row = None
        if len(side) == 1:
            h, = side
            d = devices[h]
            if (any(group for k,group in side[h].items() if k != "point_members")
                    and d.get("hidden",False) is False and d.get("invisible",False) is False):
                row = device_record(d, survey["geometry_definitions"], project["vocabulary"],
                                    dict(observed["identity"], owner=d["owner"]))
                if row:
                    row["digest"] = key_of(d)
                    row["kind"] = supported_role(d,survey["geometry_definitions"],row)
        ends.append(row)
    require(expected == [r and r["digest"] for r in ends], "wrong endpoint binding")
    if not all(ends) or ends[0]["handle"] == ends[1]["handle"]:
        return ends, "unresolved"
    roles = {r["kind"] for r in ends}
    if "panel" in roles:
        return ends, "panel_endpoint"
    if "unresolved" in roles:
        return ends, "unresolved"
    if roles <= LAMP_KINDS:
        return ends, "lamp_pair"
    if "light_switch" in roles and roles & LAMP_KINDS:
        return ends, "lamp_switch"
    return ends, "other_pair"


def instructions(base, req, texts, observed, ends, kind, limit):
    rows, used = [], set()
    for item in req["notes"]:
        fields(item,"source quote","invalid local note","mapping")
        source = texts.get(item["source"])
        require(item["quote"] == source["value"], "wrong source quote")
        address = source["snapshot"], handle(source["h"])
        require(address not in used, "duplicate instruction")
        used.add(address)
        # A located design statement need not spell CAD handles. The separate
        # mapping must bind the literal statement and its explicit applicability.
        expression = source["value"]
        if "mapping" in item:
            mapping = load(base,item["mapping"])
            fields(mapping,"scope identity native_sha256 ends source_sha256 part system manifest_sha256",
                   "invalid mapping")
            verify_scope(mapping,{k:req[k] for k in ("scope","identity","native_sha256","ends")},"mapping")
            require(mapping["manifest_sha256"]==observed["sources"]["manifest"]["sha256"]
                    and mapping["source_sha256"]==key_of(source) and all(ends),
                    "unbound mapping")
            require(re.fullmatch(r"平面\[[0-9/]+,[0-9/]+\]|引下@[0-9A-Fa-f]+",mapping["part"])
                    and mapping["system"] in ("照明","设备"),"invalid part")
            expression = (f'{mapping["system"]}支路 {observed["identity"]["handle"]} '
                          f'{ends[0]["handle"]}→{ends[1]["handle"]} {mapping["part"]} {expression}')
        else:
            require(source["snapshot"]==observed["identity"]["snapshot"],
                    "foreign instruction needs explicit mapping")
        m = LOCAL.fullmatch(expression)
        require(m and all(ends) and handle(m[2]) == handle(observed["identity"]["handle"])
                and [handle(m[i]) for i in (3,4)] == [handle(d["handle"]) for d in ends],
                "unbound instruction")
        if kind in ("lamp_pair","lamp_switch","other_pair"):
            require(m[1] == ("设备" if kind=="other_pair" else "照明"), "wrong branch scope")
        if m[7]:
            require(kind == "lamp_switch" and m[11]=="WC" and
                    any(d["kind"]=="light_switch" and handle(d["handle"])==handle(m[7])
                        for d in ends), "foreign switch drop")
            span = None
        else:
            span = Fraction(m[5]), Fraction(m[6])
            require(0 <= span[0] < span[1] <= limit, "wrong interval")
        rows.append(dict(source=item["source"], span=span, method=m[11], verb=m[10],
                         pipe=(m[8],m[9]) if m[8] else None))
    return rows


def screen(req, texts, book, observed, rules, kind, here):
    if "purpose" in observed["sources"]:
        pin = observed["sources"]["purpose"]
        obs = load((here/pin["path"]).parent,load(here,pin)["observations"])
        # The direct check reconciled shared declarations. Its book does not
        # necessarily contain every purpose note or legend label.
        shared = {(s["snapshot"],handle(s["h"])) for s in texts.values.values()}
        for ref in obs["texts"]+[r["label"] for r in obs["legend"]]:
            address = laying.branch_purpose._db(ref,obs),laying.branch_purpose._handle(ref["h"])
            if address not in shared and laying.possible_instruction(ref["text"],"",""):
                return True
    accounted = list(rules)
    for item in req["exclusions"]:
        fields(item,"source heading","invalid exclusion")
        a,b = (texts.get(item[k]) for k in ("source","heading"))
        # No free-form exception: both the heading and the complete negative
        # sentence must independently restrict scope. Never exempt a mixed note.
        require(kind in ("lamp_switch","lamp_pair") and a["drawing_id"]==b["drawing_id"]
                and b["value"]=="火灾报警系统专用说明"
                and re.fullmatch("仅适用于火灾报警系统：本段禁止(?:CC|WC|FC)[。]?",a["value"]),
                "unproven exclusion")
        accounted.append(item)
    return laying.unmapped_instruction(texts,book,observed["system_rows"],accounted)


# Exact conduit designations in the project's branch notes and schedules.
# Recognition is lexical only. Never infer a route's material from a schedule.
PIPE_SIZES = {"PC": ("20","25"), "SC": ("15","20","25"),
              "JDG": ("20","25"), "RPE": ("20","25","32")}


def pipe_state(pair):
    kind, diameter = pair
    if not (isinstance(kind,str) and isinstance(diameter,str)
            and re.fullmatch("[A-Z]+",kind) and re.fullmatch("[1-9][0-9]*",diameter)):
        return "invalid_format"
    return "recognized" if diameter in PIPE_SIZES.get(kind,()) else "unrecognized"


def check_pipe_history(base, cat, identity, wire):
    # The direct query already bound one exact row. Alternate spellings or
    # conflicting owners cannot create a second native object in that DWG.
    view = load(base,cat["history"])
    same = []
    for row in view["rows"]:
        ref = row["identity"]
        require(re.fullmatch("[0-9A-Fa-f]{64}",ref["snapshot"]), "invalid history snapshot")
        if (ref["snapshot"].lower() == identity["snapshot"].lower() and
                handle(ref["handle"]) == handle(identity["handle"])):
            same.append(row)
    require(len(same)==1, "duplicate native history")
    row = same[0]
    if "conduits" not in row:
        return
    options = row["conduits"]
    require(isinstance(options,list) and all(o["scheme"] in ("native","system","ordinary_clause")
            for o in options), "invalid native conduit history")
    # Only design_budget.conduit_options' native projection repeats XDATA.
    native = [o for o in options if o["scheme"]=="native"]
    methods = [wire["laying"]] if wire["laying"] else []
    expected = bool(wire["conduit"] and wire["diameter"])
    require(len(native)==int(expected) and all(o["code"]==wire["conduit"] and
            o["size"]==wire["diameter"] and o["methods"]==methods and o["evidence"]==wire
            for o in native), "contradictory native conduit history")


def pipe_group(key):
    normalized = unicodedata.normalize("NFKC",key).casefold()
    return "".join(c for c in normalized if unicodedata.category(c) not in ("Cf","Cc")).strip()


def pipe_evidence(line, wire, missing, conflicts):
    observed = [wire["conduit"], wire["diameter"]]
    keys = {laying.XDATA_FIELDS[k] for k in ("conduit","diameter")}
    # Aliases can signal competing evidence. Never correct a raw value by folding.
    alias = any(k not in keys and pipe_group(k) in keys
                for k in line.get("xd",{}))
    if alias or "material_competition" in conflicts or missing & {"unreliable_conduit","unreliable_diameter"}:
        return observed, "unreliable"
    return observed, pipe_state(observed)


def intervals(limit, rules, drop, native, legends, evidence, holds):
    observed, state_of_pipe = evidence
    cuts = sorted({0,limit} | {v for r in rules if r["span"] for v in r["span"]})
    ranges = list(pairwise(cuts)) + ([None] if drop else [])
    result = []
    for part in ranges:
        applicable = [r for r in rules if (part is None and not r["span"]) or
                      (part and r["span"] and r["span"][0] <= part[0] < r["span"][1])]
        yes, no, reasons = set(), set(), set(holds)
        conditions = []
        for rule in applicable:
            if rule["pipe"]:
                required = list(rule["pipe"])
                required_state = pipe_state(required)
                if state_of_pipe != "recognized" or required_state != "recognized":
                    decision = "unresolved"
                    reasons.add("pipe_condition_unverified")
                else:
                    decision = "matched" if observed == required else "mismatched"
                conditions.append(dict(source=rule["source"], observed=observed, observed_state=state_of_pipe,
                                       required=required, required_state=required_state, decision=decision))
                if decision != "matched":
                    continue
            if rule["method"] not in legends:
                reasons.add("unknown_method_legend")
            if rule["verb"] == "未注明时采用" and native:
                continue
            (no if rule["verb"] == "本段不得采用" else yes).add(rule["method"])
        # Plan XDATA has no demonstrated reach into a separate vertical.
        if len(yes)>1 or yes & no or (part and yes and native and yes-set(native)):
            state = "conflict"
        elif reasons:
            state = "held"
        elif yes:
            state = "supported"
        elif no and ((set(native) or set(laying.LEGEND)) if part else {"WC"}) <= no:
            state = "excluded"
        else:
            state = "missing"
        result.append(dict(part="plan" if part else "switch_drop",span=list(map(str,part)) if part else None,
                           status=state,methods=sorted(yes),prohibited=sorted(no),holds=sorted(reasons),
                           sources=[r["source"] for r in applicable]))
        if conditions:
            result[-1]["pipe_conditions"] = conditions
    return result


def status_of(parts, native, conflicts):
    states = {p["status"] for p in parts}
    if conflicts or "conflict" in states:
        return "AMBIGUOUS"
    if states == {"excluded"}:
        return "NOT_APPLICABLE"
    if states == {"supported"} and set(native) <= {p["methods"][0] for p in parts}:
        return "SUPPORTED_CANDIDATE"
    if "supported" in states:
        return "PARTIAL_CANDIDATE"
    return "INSUFFICIENT_EVIDENCE"


def evaluate(base, req, identity, *, offset_mm=0, _exit_case=None):
    fields(req,"version scope identity native_sha256 catalog ends notes exclusions","invalid request","study")
    require(type(req["version"]) is int and req["version"]==1 and
            all(isinstance(req[k],list) for k in ("notes","exclusions")), "invalid request version")
    pin = req["catalog"]
    path = base / pin["path"]
    cat = load(base,pin)
    project,survey,line,registry,target,book,_ = laying.sources(path.parent,cat,identity)
    verify_scope(req,target,"segment")
    old = laying.evaluate(path.parent,cat,identity)
    if "history" in cat:
        check_pipe_history(path.parent,cat,identity,old["wire_fields"])
    ends,kind = endpoints(project,survey,old,req["ends"])
    wire = old["wire_fields"]
    missing = set(old["missing"])
    holds = missing & {"outside_window","outside_body","curved_path_unverified",
                       "independent_geometry_hold","missing_legend","native_empty",
                       "native_malformed","native_duplicate","native_unsupported"}
    conflicts = set(old["conflicts"])
    if any(item is not None and "panel" in item["role_candidates"] for item in ends):
        holds.add("panel_role")
    geometry = slab_transition.geometry(line)
    if retraced(geometry):
        holds.add("retraced_path")
    if book["rules"] and not old["member"]:
        holds.add("unresolved_outgoing_rules")
    if old["member"] or kind in ("panel_endpoint","unresolved"):
        holds.add("outgoing_only" if old["member"] or kind=="panel_endpoint" else "unresolved_ends")
    if conflicts:
        holds.update(conflicts)
    evidence = pipe_evidence(line,wire,missing,conflicts)
    conduit = evidence[0] if evidence[1]=="recognized" else None
    conductor = None if missing & {"unreliable_wire_type","unreliable_wire_size"} else [
        wire["wire_type"],wire["wire_size"]]
    texts = laying.Texts((path.parent/cat["evidence"]["path"]).parent,book["sheets"],
                         project["drawing"],survey,registry)
    limit = len(line["v"])-1
    rules = instructions(base,req,texts,old,ends,kind,limit)
    if screen(req,texts,book,old,rules,kind,path.parent):
        holds.add("unmapped_laying_text")
    codes = old["native"]["methods"]
    parts = intervals(limit,rules,kind=="lamp_switch",codes,old["legend"],evidence,holds)
    status = status_of(parts,codes,conflicts)
    if old["member"] or kind=="panel_endpoint":
        # Direct panel results remain in the original output. Never use device rules as a fallback.
        status = "INSUFFICIENT_EVIDENCE"
    distance = sum(p.length if p.sweep else decimal(dot(v,v)).sqrt()
                   for p in geometry for v in [sub(p.b[:2],p.a[:2])])
    slab = inputs = rise = None
    if "slab" in cat:
        ref = cat["slab"]
        inputs = slab_sources.read_inputs(path.parent/ref["path"],ref["sha256"],identity)
        slab = slab_transition._evaluate(*inputs,identity)
        if status=="SUPPORTED_CANDIDATE" and codes==["CC"] and slab["status"]=="verified":
            rise = slab["additional_mm"]
    result = dict(version=1,**target,kind=kind,ends=ends,endpoint_witnesses=old["endpoint_witnesses"],
                  purpose=old.get("purpose"),circuit=None,conduit=list(conduit) if conduit else None,conductor=conductor,count=None,
                  native=old["native"],native_path=old["native_path"],system_comparison=old["comparison"],sources=old["sources"],
                  status=status,intervals=parts,holds=sorted(holds),notes=req["notes"],
                  exclusions=req["exclusions"],direct_check=dict(status=old["status"],missing=old["missing"],
                  conflicts=old["conflicts"],member=old["member"]),horizontal_mm=str(distance),
                  slab=slab,reviewable_rise_mm=rise,drop_mm=None,study=None,
                  complete_budget=None,construction=None,grants=old["grants"])
    result["component_state"] = dict(
        identity="bound", endpoints="resolved" if kind!="unresolved" else "unresolved",
        local=any(i["status"]=="supported" for i in parts), whole=status,
        horizontal="projected", conduit="observation_only" if conduit else "unknown",
        wire="observation_only" if conductor else "unknown", count=None,
        additional_path=None, budget=None, construction=None)
    if "study" in req:
        from branch_components import study
        study(base,req["study"],result,cat,path.parent,line,survey,inputs,offset_mm=offset_mm,exit_case=_exit_case)
    return result


def query(path, pin, identity):
    path = Path(path).resolve()
    req = load(path.parent,dict(path=path.name,sha256=pin))
    try:
        with localcontext(Context(prec=80)):
            return dict(evaluate(path.parent,req,identity),request_sha256=pin)
    except (KeyError,TypeError,ArithmeticError,AttributeError,IndexError,OverflowError) as exc:
        raise ValueError("invalid segment evidence") from exc


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("catalog","identity","output"):
        parser.add_argument("--"+option,type=Path,required=True)
    parser.add_argument("--sha256",required=True)
    args=parser.parse_args()
    try:
        write_new(args.output,query(args.catalog,args.sha256,decode(args.identity.read_bytes())))
    except (ValueError,TypeError,KeyError,OSError) as exc:
        parser.error(str(exc))
