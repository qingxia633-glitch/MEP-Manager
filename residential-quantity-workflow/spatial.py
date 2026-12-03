"""Bounded planar queries against independently prepared registration and wet-room evidence."""
import math
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "local-spatial-registration"))
from axis_lines import interval
from registration import apply, encloses, hull


def polygon(points):
    if not isinstance(points, (list, tuple)) or len(points) < 3:
        raise ValueError("missing spatial witness vertices")
    pts = []
    for point in points:
        if (not isinstance(point, (list, tuple)) or len(point) not in (2, 3)
                or any(isinstance(v, bool) for v in point)):
            raise ValueError("invalid spatial witness vertex")
        try:
            coords = tuple(map(float, point))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("invalid spatial witness coordinate") from exc
        if not all(math.isfinite(v) for v in coords):
            raise ValueError("nonfinite spatial witness coordinate")
        pts.append(coords[:2])
    if len(set(pts)) != len(pts):
        raise ValueError("repeated spatial witness vertex")
    outline = hull(pts)
    if len(outline) != len(pts):
        raise ValueError("unsupported degenerate or concave witness polygon")
    # Strict convexity gives one boundary cycle up to starting point and winding.
    start = outline.index(pts[0])
    ccw = outline[start:] + outline[:start]
    if pts == ccw:
        return pts
    reversed_winding = pts[:1] + pts[:0:-1]
    if reversed_winding == ccw:
        return reversed_winding
    raise ValueError("self-intersecting or unordered native witness polygon")


def decimal_xy(point):
    return tuple(Decimal(str(v)) for v in point[:2])


def bounds_for(segment, covers):
    spans = [interval(list(map(decimal_xy, segment)), cover) for cover in covers]
    if any(s is None for s in spans):
        return None
    lo, hi = max(s[0] for s in spans), min(s[1] for s in spans)
    return [str(lo), str(hi)] if lo <= hi else None


def wet_relation(p, loop):
    for a,b in zip(loop,loop[1:]+loop[:1]):
        dx,dy=b[0]-a[0],b[1]-a[1]
        t=max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)))
        if math.dist(p[:2],(a[0]+t*dx,a[1]+t*dy)) <= 1e-6:
            return "boundary"
    return "inside" if encloses(loop,p) else "outside"


def evaluate(inventory, evidence, selectors):
    if not evidence or not selectors:
        return {"routes":{}, "status":"registration unavailable"}
    regs = [evidence["bound_transforms"][selectors[k]] for k in ("architecture","structure")]
    if any(not r["source_path"] or not r["target_path"] for r in regs):
        raise ValueError("missing registration instance identity")
    if selectors["architecture"]==selectors["structure"] or regs[0]["source_path"]!=regs[1]["source_path"]:
        raise ValueError("incompatible registration roles or electrical instances")
    for key in ("wet_room_hatch_path","room_label_path"):
        if key in evidence and evidence[key][:1]!=regs[0]["target_path"][:1]:
            raise ValueError("wet room and architecture transform refer to different instances")
    covers = []
    for reg in regs:
        try:
            covers.append(polygon(reg.get("holdout_hull")))
        except ValueError as exc:
            return {"routes":{}, "status":"invalid registration coverage", "reason":str(exc),
                    "source_path":reg["source_path"], "target_path":reg["target_path"]}
    dcovers = [list(map(decimal_xy,p)) for p in covers]
    regions = {}
    errors = []
    records = evidence.get("wet_regions")
    if isinstance(records, list):
        for index, record in enumerate(records):
            hatch = record.get("hatch") if isinstance(record, dict) else None
            try:
                if not isinstance(hatch, str) or not hatch or not record.get("boundary_handles") or not record.get("contains_texts"):
                    raise ValueError("missing room, boundary or label witness")
                if hatch in regions:
                    raise ValueError("duplicate wet-region identity")
                regions[hatch] = polygon(record.get("polygon_wcs"))
            except ValueError as exc:
                errors.append({"index":index, "hatch":hatch, "reason":str(exc)})
    elif records is not None:
        errors.append({"reason":"invalid wet-region collection"})
    survey_complete = bool(regions) and not errors
    devices={d["handle"]:d for d in inventory["devices"]}
    rows={}
    for route in inventory["routes"]:
        points=route["vertices"]
        spans=[bounds_for(s,dcovers) for s in zip(points,points[1:])]
        inside=bool(spans) and all(s and Decimal(s[0])==0 and Decimal(s[1])==1 for s in spans)
        observations=[]
        mount_handles=set()
        switch_handles=set()
        for end in (route["start_devices"],route["end_devices"]):
            for h in end:
                d=devices[h]
                if d["kind"] not in ("light_switch","socket","panel"):
                    continue
                if d["kind"]=="light_switch":
                    switch_handles.add(h)
                mount_handles.add(h)
                p=d["point"][:2]
                if not all(encloses(c,p) for c in covers):
                    continue
                q=apply(regs[0]["matrix"],p)
                observations.append({"handle":h,"unique_contact":len(end)==1,"architecture_xy":q,
                                     "rooms":{k:wet_relation(q,v) for k,v in regions.items()}})
        relations={v for obs in observations for v in obs["rooms"].values()}
        switch_relations={v for obs in observations if obs["handle"] in switch_handles for v in obs["rooms"].values()}
        switches_surveyed=survey_complete and switch_handles.issubset(obs["handle"] for obs in observations)
        surveyed = survey_complete and mount_handles == {obs["handle"] for obs in observations}
        rows[route["handle"]]={"both_hulls":"inside" if inside else "partial" if any(spans) else "outside",
                               "per_segment_grid_t":spans,"room_observations":observations,
                               "wet_switch_proven":True if "inside" in switch_relations else False if switches_surveyed else None,
                               "wet_mount_or_boundary":True if relations & {"inside","boundary"} else False if surveyed else None,
                               "wet_switch_boundary":True if "boundary" in switch_relations else False if switches_surveyed else None}
    result = {"registration_instances":[[r["source_path"],r["target_path"]] for r in regs],
              "status":"bounded research geometry" if regions else "wet-region evidence unavailable","routes":rows}
    if errors:
        result.update(status="invalid wet-region evidence", wet_region_errors=errors)
    return result
