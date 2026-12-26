"""Compare a research request against a separately pinned source inventory."""
import hashlib
from decimal import Decimal as D
from pathlib import Path

from dwelling_inventory import require
from route_intervals import key_of
from slab_sources import load


def _file(root, ref):
    require(set(ref)=={"path","sha256"},"invalid source reference")
    return load(root,ref)


def _members(doc,path):
    obj=doc["root"]
    require(obj["h"]==path[0] and not doc["errs"],"unavailable architecture")
    for h in path[1:]:
        require(obj["visible"] and obj["t"]=="INSERT","hidden instance")
        obj,=[s for s in doc["blocks"][obj["name"]]["items"] if s["h"]==h]
    require(obj["visible"] and obj["t"]=="INSERT","unobserved block")
    rows=doc["blocks"][obj["name"]]["items"]
    index={v["h"]:v for v in rows}
    require(len(index)==len(rows),"duplicate member")
    return index


def native_sources(root, source, x, room, floor, inputs):
    """Recheck the original cutout inventory, symbol table and both architectural instances."""
    idx=_file(root,source)
    s=x["identity"]
    require(idx["identity"]==s and idx["owner"]==s["owner"] and
            all(ref["sha256"] in inputs.values() for ref in
                [idx[k] for k in ("architecture","detail","legend","source")]), "unindexed source")
    with (root/idx["source"]["path"]).open("rb") as f:
        require(hashlib.file_digest(f,"sha256").hexdigest()==idx["source"]["sha256"],"changed DXF")
    rows={h:r["raw_codes"] for h,r in x["leaders"].items() if r["owner"]==s["owner"]}
    require(rows==idx["records"] and rows,"unreported or altered proxy")
    for h,r in rows.items():
        v=x["leaders"][h]
        require(r["8"]==[v["layer"]] and r.get("340",[])==v["references"] and
                hashlib.sha256(bytes.fromhex("".join(r["310"]))[8:]).hexdigest()==v["payload_sha256"],
                "changed proxy payload")
    drawing,=[d for d in _file(root,idx["legend"]).values()
              if d["sha_before"]==s["snapshot"]==d["sha_after"]]
    legend={r["index"]:r for r in drawing["legend"]}
    require(len(legend)==len(drawing["legend"]) and all(
        key_of(r)==key_of(legend[k]) for k,r in x["symbols"]["legend"].items()),"different design cell")
    models=_members(_file(root,idx["architecture"]),x["sources"]["aw0018"])
    for entity in [room[k] for k in ("wall","leaf","opening","outline","hatch","finish")]+[
            *room["jamb"],*room["opposite"],*room["tee"]]:
        require(key_of(models[entity["h"]])==key_of(entity),"unbound wall or room")
    arc=room["arc"]
    require(all(arc[k]==v for k,v in models[arc["h"]].items())
            and x["levels"]["architecture"][arc["h"]]==arc["raw_codes"]
            and list(map(float,[arc["raw_codes"][k][0] for k in ("10","20","40")]))
                ==[*arc["center"],arc["radius"]], "wrong door arc")
    details=_file(root,idx["detail"])
    heights=_members(details,x["sources"]["aw0024_level"])
    outline=_members(details,x["sources"]["aw0024_detail"])
    require(all(key_of(heights[v["h"]])==key_of(v) for v in room["level"])
            and outline[room["detail"]["h"]]==room["detail"]
            and room["outline"]["v"]==room["detail"]["v"],"foreign finish")


def check(root, req, evidence, x, electrical, panel, inputs):
    """Evidence pin is supplied by the independent reader, not embedded in the request."""
    link=req["origin"]
    proof=_file(root,dict(path=link,sha256=evidence))
    review=req["review"]
    require(set(proof)==set("version original native application".split())
            and proof["version"]=="wet_sources.v1" and proof["application"]==key_of(review),
            "independent material and scope review missing")
    original=_file(root,proof["original"])
    old=original["decision"]
    floor=panel["floor"]
    require(old["subject"]==review["subject"] and old["scope"]==review["scope"]
            and original["pin"]==req["segment"]["sha256"]
            and old["basis"]==key_of([x,electrical,floor]) and old["contrary"]==old["accompanying"]==[],
            "different native corpus")
    scope=review["scope"]
    require(all(panel["scope"][k]==scope[k] for k in ("floor","dwelling"))
            and all(panel["scope"]["drawing"][k]==v for k,v in scope["identity"].items()),
            "foreign building levels")
    levels=_file(root,panel["sources"]["levels"])
    table=levels["floors"][scope["floor"]]["floor"]
    a,b,c=floor["structural_table_cells"]
    require(levels["snapshot"]==scope["identity"]["snapshot"] and a["raw"]==scope["floor"]
            and [D(t["raw"]) for t in (b,c,floor["architectural_reference"])]==
            [D(table[k]) for k in ("lower_m","upper_m","finish_m")],"wrong reference elevation")
    room=x["rooms"][review["subject"]["handle"]]
    native_sources(root,proof["native"],x,room,floor,inputs)
