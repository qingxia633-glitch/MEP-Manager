"""Compare bathroom control and future fit-out separately, never install a registration."""
from copy import deepcopy
from pathlib import Path
from decimal import Context, Decimal as D, localcontext

from conduit_sections import _station
from delivery_ledger import digest, token
from dwelling_inventory import require
from project_rules import resolve, _target
from route_intervals import key_of
from slab_sources import handle, load
import wet_delivery


def control_length(row, target):
    """The legacy entry independently resolved the orientation and support windows."""
    with localcontext(Context(prec=160)):
        return _length(row,target)


def _length(row,target):
    _target(target)
    z, m, g = row["vertical"], row["mount"], row["legend"]
    ids = [row["identity"]["handle"],m["device"],m["lamp"]]
    require(target["component"]=="control" and target["interval"]==["0","1"]
            and ids[0]==target["line"] and len(set(map(handle,ids)))==3
            and all(row["scope"][k]==v for k,v in target["scope"].items())
            and target["revision"]==row["scope"]["revision"]
            and all(row["identity"][k]==v for k,v in row["scope"]["identity"].items())
            and m["side"]=="inside" and g["kind"]=="ordinary_single" and row["conflicts"]==[]
            and z["events"]==[] and D(z["change_m"])==D(z["new_change_m"])==0
            and D(z["height_m"])==D(g["height_m"])>0
            and D(z["top_m"])-D(z["finish_m"])-D(z["height_m"])==D(z["drop_m"])>0
            and D(row["horizontal_m"])>0 and D(row["geometry_m"]).is_finite()
            and D(row["horizontal_m"])+D(z["drop_m"])==D(row["geometry_m"]),
            "unknown or already counted bathroom route")
    return D(row["geometry_m"])


def _portion(record, full):
    require(type(record) is dict and set(record)=={"physical","material","evidence","interval"}
            and token(record["physical"]) and digest(record["evidence"])
            and type(record["interval"]) is list and len(record["interval"])==2
            and record["material"] in (["PC","20"],["PC","25"],["RPE","20"],["RPE","25"]),
            "unknown installation")
    a,b=map(_station,record["interval"])
    require(0<=a<b<=1 and (not full or b-a==1), "partial control or invalid interval")
    return b-a


def compare(base, target, relation, pin):
    """Pure scenario arithmetic on reviewed path observations, not a material release."""
    require(relation["relation"]=="unknown" or (set(base)==set("identity scope mount geometry_m horizontal_m legend conflicts limits vertical".split())
            and all(i["type"]=="pending" for i in base["limits"])),
            "a historical survey cannot establish a new pipe or service")
    with localcontext(Context(prec=160)):
        b,t,r=deepcopy((base,target,relation))
        length=control_length(b,t)
        m=b["mount"]
        require(key_of(r)==pin and set(r)==set("target source lamp switch wall relation basis "
                "other_bundles contrary normal reserve wire".split())
                and r["source"]==key_of(b) and r["target"]==t and digest(r["basis"])
                and (r["lamp"],r["switch"],r["wall"])==(m["lamp"],m["device"],m["wall"])
                and r["other_bundles"]==r["contrary"]==[], "wrong role, unresolved sharing or conflict")
        mode = r["relation"]
        normal, reserve = r["normal"],r["reserve"]
        kinds={"empty_only":(False,True),"normal_only":(True,False),
               "separate":(True,True),"dual_purpose":(True,True),
               "other_contract":(False,False),"unknown":(False,False)}
        require((normal is not None,reserve is not None)==kinds.get(mode), "unproven extra pipe")
        study = mode not in ("empty_only","other_contract")
        amounts={}
        normal_m=reserve_m=None
        if normal is not None:
            _portion(normal,True)
            normal_m=str(length)
            amounts["".join(normal["material"])]=length
        if reserve is not None:
            fraction=_portion(reserve,mode!="separate")
            if mode=="dual_purpose":
                require(normal==reserve, "ambiguous dual-use pipe")
            else:
                require(normal is None or normal["physical"]!=reserve["physical"],
                        "second charge on one pipe")
                extra=length*D(fraction.numerator)/fraction.denominator
                reserve_m=str(extra)
                spec="".join(reserve["material"])
                amounts[spec]=amounts.get(spec,D(0))+extra
        wire=r["wire"]
        if wire is not None:
            require(study and mode!="unknown" and set(wire)=={"service","material","evidence","cores","physical"}
                    and wire["physical"]==normal["physical"] and wire["service"]=="ordinary_lighting"
                    and digest(wire["evidence"]) and wire["material"] in (["BV","2.5"],["BV","4"])
                    and type(wire["cores"]) is int and wire["cores"]==2, "unproven wire")
        return dict(mode=mode,path_m=str(length),two_core_study_m=str(length*2) if study else None,
                    wire_m="0" if mode=="empty_only" else None,
                    normal_m=normal_m,reserve_m=reserve_m,
                    pipe_study={s:str(v) for s,v in amounts.items()} or None,
                    bundle_study=wire,conditional_material=None,formal=None,procurement=None)


def query(request, sha256, evidence, target, relation, relation_pin, decisions, reviewed, context=None, context_pin=None):
    """Re-run the interior path before adding the 1A study. Historical empty pipe is separate."""
    old = wet_delivery.query(request,sha256,evidence)
    record = resolve(decisions,reviewed,target)
    require(record and record["option"]=="1A" and record["record"]["basis"]==relation_pin,
            "missing or withdrawn lighting decision")
    require(type(context) is dict and key_of(context)==context_pin
            and set(context)==set("view manifest room delivery user".split()),"independent dwelling context")
    here=Path(request).resolve().parent
    req=load(here,dict(path=Path(request).name,sha256=sha256))
    native=load(here,req["facts"])["study"]["identity"]
    require(native["frame"]==target["frame"]
            and all(native[k]==v for k,v in target["scope"]["identity"].items())
            and native["frames"][native["drawing_id"]]["h"]==target["frame"]
            and target["frame"] not in (old["mount"]["device"],old["mount"]["lamp"]),
            "different electrical frame")
    housing,room=context["view"],context["room"]
    require(digest(context["manifest"]) and key_of(housing)==context["manifest"]
            and set(housing)=={"scope","frame","type_id","revision","line","ends"}
            and all(housing[k]==target[k] for k in ("scope","frame","type_id","revision","line"))
            and housing["ends"]==sorted([old["mount"]["device"],old["mount"]["lamp"]])
            and room==old["mount"] and context["user"]==record["record"]["user"]
            and relation["relation"]=="unknown" and len(decisions)==1
            and digest(context["delivery"]) and relation["basis"]==key_of([context["delivery"],old]),
            "foreign or unsupported delivery interpretation")
    scenario = compare(old,target,relation,relation_pin)
    return dict(identity=old["identity"],history=old,study=scenario,decision=record["source"],
                review=relation_pin,additional_pipe_m=None,additional_wire_m=None,formal=None)
