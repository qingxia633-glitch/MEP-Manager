"""Defensive locator cross-checks. No inferred legal boundary or transfer of decisions."""
from math import cos, sin, dist, isfinite
from dwelling_inventory import require, attributes, index, build_inventory
from route_intervals import key_of


def origin(point, chain):
    x,y = point[:2]
    for ins in reversed(chain):
        require(ins["n"]==[0,0,1] and all(ins["s"][:2]) and not ins.get("hidden"),
                "unsupported label transform")
        a = (x-ins["base"][0])*ins["s"][0]
        b = (y-ins["base"][1])*ins["s"][1]
        c,s = cos(ins["r"]),sin(ins["r"])
        x,y = ins["p"][0]+a*c-b*s,ins["p"][1]+a*s+b*c
    require(isfinite(x) and isfinite(y),"non-finite locator")
    return x,y


def competing(survey, panels, selected, chain, label, vocabulary):
    """Negative consistency filter for a multi-label survey, not a selection algorithm."""
    tag = vocabulary.get("label_tag","DPT.TYP.")
    visible = [r for r in survey["label_instances"] if not r.get("hidden")]
    if len(visible)==1 and "p" not in label and "p" not in chain[0] and "frame" not in survey:
        # Legacy graph observation without source placements, not an identified transfer.
        return
    require(len(visible)>=len(panels), "missing panel labels")
    positions = {}
    for row in visible:
        require(len(row.get("p",[]))==3 and abs(row["p"][2])<=1e-6,"missing plan point")
        attr, = attributes(row,tag)
        require(row["owner"]==chain[-1]["btr"] and not attr.get("hidden"), "invalid label group")
        positions[row["h"]] = origin(row["p"],chain)
    p = panels[selected][:2]
    q = positions[label["h"]]
    if "frame" in survey:
        from dwelling_inventory import relation, rectangle
        require(chain[0].get("owner") and all(x.get("owner")==chain[0]["owner"]
                for x in survey["device_instances"]), "foreign plan root")
        require(relation(q,rectangle(survey["window"]))=="inside","label outside capture")
    if "frame" in survey and len(visible)>1:
        acquired = [r["p"] for r in survey["device_instances"] if not r.get("hidden")]
        require(len(acquired)>0 and all(min(x[k] for x in acquired)<=q[k]<=max(x[k] for x in acquired)
                                     for k in range(2)), "label beyond measured device extent")
    bound = dist(p,q)+1e-6
    require(all(dist(p,v)>bound for k,v in positions.items() if k!=label["h"])
            and all(dist(q,v[:2])>bound for k,v in panels.items() if k!=selected),
            "competing panel or label; independent spatial adjudication required")


def inspect(survey, drawing, locator, vocabulary, evidence, review, *, discover_arcs=True):
    """Pinned L-divider study: transverse panels on opposite faces, translated details only."""
    require(key_of([survey,drawing,vocabulary,evidence])==review and type(discover_arcs) is bool,
            "changed survey or architectural cross-reference")
    pairs = evidence["panel_pairs"]
    require(len(pairs)==2 and locator==pairs[locator["panel"]]["locator"] and
            set(locator)=={"label_path","panel","apartment","partition_axis"}
            and locator["partition_axis"]=="x", "unpaired locator")
    frame = survey["frame"]
    require(not frame.get("hidden") and all(not a.get("hidden") for a in frame["att"]),
            "unreported frame attributes")
    for field,tag in drawing["frame_tags"].items():
        require([r["v"] for r in frame["att"] if r["k"]==tag and r["owner"]==frame["h"]]==[drawing[field]],
                "different sheet")
    chain = [survey["root_insert"],*survey["control_transforms"]]
    require(all(x["s"]==[1,1,1] and x["r"]==0 for x in chain),"unmapped divider")
    shift = origin([0,0],chain)
    entries = evidence["labels"]
    labels = index(survey["label_instances"])
    require(index([item["raw"] for item in entries])==labels, "unacquired labels")
    mirror = evidence["mirror"]
    m,n = mirror["v"]
    require(mirror["visible"] and m[0]==n[0] and m[1]!=n[1],"unknown reflection axis")
    for item in entries:
        symbol = item["raw"]
        attr, = attributes(symbol,vocabulary.get("label_tag","DPT.TYP."))
        record = item["architectural"]
        require(record["visible"] and record["p"]==symbol["p"][:2] and len(record["at"])==1 and
                record["at"][0].split("|")[1:]==[attr["k"],attr["v"]], "inconsistent plan")
    walls = evidence["walls"]
    from dwelling_inventory import validated_anchor,relation,rectangle
    require(index(list(walls.values()))==walls, "different wall identities")
    panels = index(survey["device_instances"])
    for ref in pairs.values():
        validated_anchor(survey,ref["locator"],{k:panels[k]["p"] for k in pairs},vocabulary)
    require({p["side"] for p in pairs.values()}=={"north","south"} and len(walls)==4,
            "missing opposite face")
    corners = []
    for h,ref in pairs.items():
        device = panels[h]
        lab = labels[ref["locator"]["label_path"][-1]]
        require(device["owner"]==chain[0]["owner"] and relation(device["p"],rectangle(survey["window"]))=="inside"
                and device==ref["panel"] and not device["hidden"] and device["s"][0]>0 and
                h==ref["locator"]["panel"] and not lab["hidden"],"panel mismatch")
        face = walls[ref["wall"]]
        start,end = face["v"]
        x,y = (u-v for u,v in zip(device["p"][:2],shift))
        north = ref["side"]=="north"
        require(face["visible"] and abs(start[1]-end[1])<1e-6 and end[0]<x<start[0] and
                abs(y-end[1])<3 and y!=end[1] and (y>end[1])==north and
                abs(sin(device["r"]))<1e-9 and (cos(device["r"])>0)==north,
                "wrong mounting face")
        leg, = [w for w in walls.values() if w["visible"] and dist(w["v"][1],end)<1e-6
                and w["v"][0][0]==end[0] and w["v"][0][1]<end[1]]
        lx,ly = lab["p"][:2]
        require(leg["v"][0][1]<ly<end[1] and lx!=end[0] and (lx<end[0])==north and
                max(lx,x)<m[0], "other side of divider")
        corners.append((north,end))
    (_,a),(_,b) = sorted(corners)
    require(a[1]<b[1] and a[0]>b[0], "invalid wall pair")
    return build_inventory(survey,drawing,locator,vocabulary,discover_arcs=discover_arcs)
