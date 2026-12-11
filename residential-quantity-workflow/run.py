"""Run an unissued residential budget from pinned project evidence and a dwelling locator."""
import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path
from time import perf_counter

from budget import calculate_budget, load_evidence
from dwelling_inventory import build_inventory
from spatial import evaluate
from local_vertical import analyze as analyze_local_vertical
from panel_system_row import analyze as analyze_panel_row


def digest(data):
    return hashlib.sha256(data).hexdigest()


def frame_binding(survey, identity, drawing):
    frame = survey["frame"]
    for field, tag in drawing["frame_tags"].items():
        observed = [a["v"] for a in frame["att"] if a["owner"] == frame["h"] and a["k"] == tag]
        if observed != [drawing[field]]:
            raise ValueError(f"unbound drawing frame field: {field}")
    if set(drawing["frame_tags"]) != {"drawing_id","building","revision","unit"} or drawing["unit"]!="mm":
        raise ValueError("millimetre frame, drawing, building and revision are required")
    for field in ("project_id","drawing_id","snapshot","parent_path","space"):
        if survey.get(field) != identity[field]:
            raise ValueError(f"native survey identity mismatch: {field}")



def field_at(document, tokens):
    if not isinstance(tokens,list) or not tokens or not all(isinstance(k,str) for k in tokens):
        raise ValueError("missing locator evidence path")
    for key in tokens:
        document=document[key]
    return document


def verify_anchor(base, source, fields, locator, snapshot):
    anchor=load_evidence(base,source)
    if field_at(anchor,fields["snapshot"])!=snapshot:
        raise ValueError("foreign dwelling anchor evidence")
    match=field_at(anchor,fields["pairs"]).get(locator["panel"],{})
    if match.get("path")!=locator["label_path"] or match.get("value")!=locator["apartment"]:
        raise ValueError("dwelling label and panel differ from verified locator evidence")


def reviewed_gap_trials(base, refs, identity):
    """Read scoped conditional trial pairs, independently of the discovered inventory."""
    result=[]
    for ref in refs:
        report=load_evidence(base,ref["source"])
        if any(ref.get(k)!=v for k,v in identity.items()):
            raise ValueError("foreign conditional gap profile")
        observation=field_at(report,ref["observation_field"])
        ends=[item.rsplit(":",1) for item in observation["endpoints"]]
        if len(ends)!=2 or len({h for h,_ in ends})!=2 or any(s not in {"start","end"} for _,s in ends):
            raise ValueError("invalid native pair in trial record")
        hits=observation["finite_crossings"]
        if len(hits)!=1:
            raise ValueError("trial record lacks unique crossed edge")
        result.append(dict(identity,parents=[h for h,_ in ends],endpoints=ends,crossed=hits[0]["handle"],
                           evidence_ref=ref["source"],status="conditional_pair_review_only"))
    return result


def run(manifest_path, dwelling, floor, route=None):
    start = perf_counter()
    base = manifest_path.resolve().parent
    raw = manifest_path.read_bytes()
    manifest = json.loads(raw.decode("utf-8-sig"))
    if manifest["version"] != 1:
        raise ValueError("unsupported workflow manifest")
    drawing = manifest["drawing"]
    identity = {k:drawing[k] for k in ("project_id","drawing_id","snapshot","space","parent_path")}
    if not all(identity[k] for k in ("project_id","drawing_id","snapshot","space")):
        raise ValueError("incomplete drawing identity")
    pins = manifest["sources"]
    if pins["dwg"]["sha256"] != identity["snapshot"]:
        raise ValueError("snapshot does not identify the drawing bytes")
    load_evidence(base,pins["dwg"],binary=True)
    for ref in manifest.get("survey_sources", []):
        load_evidence(base,ref,binary=True)
    survey = load_evidence(base,pins["survey"])
    frame_binding(survey,identity,drawing)
    library = load_evidence(base,pins["rules"])
    if manifest["rule_version"] != library["version"]:
        raise ValueError("selected rule version differs from verified source")
    profile = load_evidence(base,pins["parameters"])
    if any(profile.get(k)!=identity[k] for k in ("project_id","drawing_id","snapshot")):
        raise ValueError("foreign project parameter evidence")
    if not profile.get("evidence_files"):
        raise ValueError("missing project parameter sources")
    for ref in profile["evidence_files"]:
        load_evidence(base,ref,binary=True)
    target = manifest["dwellings"][dwelling]
    locator = target["locator"]
    if set(target)!={"locator","system","floors"} or str(floor) not in target["floors"]:
        raise ValueError("floor or dwelling source selection not in profile")
    allowed = {"panel","label_path","apartment","partition_axis"} if "panel" in locator else {"window"}
    if set(locator)!=allowed:
        raise ValueError("a dwelling locator may not supply inventory answers")
    if "panel" in locator:
        verify_anchor(base,pins["anchors"],manifest["anchor_fields"],locator,identity["snapshot"])
        if locator["partition_axis"] is not None:
            partition=load_evidence(base,pins["partition"])
            if (partition["snapshot"]!=identity["snapshot"] or partition["axis"]!=locator["partition_axis"]
                    or partition["window"]!=survey["window"] or locator["panel"] not in partition["panels"]):
                raise ValueError("unverified partition axis or scope")
            record=load_evidence(base,partition["source"])
            if field_at(record,partition["source_field"])!=partition["observed_text"]:
                raise ValueError("changed partition evidence")
    params = dict(profile["floors"][str(floor)])
    panel_profiles = params.pop("panel_row_sources", {})
    if not isinstance(panel_profiles, dict):
        raise ValueError("panel sources must be keyed by dwelling")
    vertical_by_dwelling = params.pop("local_vertical_sources", {})
    if not isinstance(vertical_by_dwelling, dict):
        raise ValueError("vertical sources must be keyed by dwelling")
    vertical_sources = vertical_by_dwelling.get(dwelling, [])
    if not isinstance(vertical_sources, list):
        raise ValueError("vertical sources must be a list of pinned sheets")
    params["system"] = profile["systems"][target["system"]]
    params["gap_trials"]=reviewed_gap_trials(base,manifest.get("conditional_gap_sources",[]),identity)
    params["confirmed_planar"] = profile.get("confirmed_planar",[])
    witness = load_evidence(base,pins["spatial"]) if "spatial" in pins else None
    if witness is not None:
        if witness["electric_snapshot"] != identity["snapshot"]:
            raise ValueError("foreign registration snapshot")
        for ref in manifest["registration_sources"]:
            load_evidence(base,ref,binary=True)
        index={ref["sha256"] for ref in manifest["registration_sources"]}
        required={v["observed_sha256"] for v in witness["source_dwg_hashes"].values()}
        required.add(witness["source_spatial"]["sha256"])
        if not required.issubset(index):
            raise ValueError("unverified registration source")
    loaded=perf_counter()
    inventory=build_inventory(survey,identity,locator,manifest["vocabulary"])
    extracted=perf_counter()
    spatial=evaluate(inventory,witness,manifest.get("registration_selectors"))
    projected=perf_counter()
    instance_scope = {"building":drawing["building"], "floor":str(floor),
                      "dwelling":dwelling, "locator":locator}
    budget=calculate_budget(inventory,params,spatial,library,confirmation_base=base,
                            confirmation_pins=profile["evidence_files"] + profile.get("confirmation_sources", []),
                            instance_scope=instance_scope)
    if vertical_sources:
        budget["local_vertical"] = analyze_local_vertical(
            base, vertical_sources, profile["evidence_files"], instance_scope, pins.get("spatial"),
            inventory, spatial, budget)
    if dwelling in panel_profiles:
        budget["panel_system_row"] = analyze_panel_row(
            base, panel_profiles[dwelling], profile["evidence_files"], drawing, instance_scope,
            inventory, params["system"], library)
    usage={rule["id"]:{"source_status":rule.get("证据状态"),"confirmation":rule.get("用户确认状态"),
                       "routes":[]} for rule in library["rules"]}
    for row in budget["routes"]:
        for rule_id in row["rules"]:
            usage[rule_id]["routes"].append(row["handle"])
    extra = {}
    if route is not None:
        from electrical_topology import query
        scope = dict(instance_scope, drawing=identity, revision=drawing["revision"], manifest=digest(raw))
        extra["route_topology"] = query(base, manifest, scope, survey, inventory, budget, route)
    finished=perf_counter()
    return {**extra,"version":1,"kind":"unissued_residential_budget","identity":identity,
            "building":drawing["building"],"floor":floor,"dwelling":dwelling,"locator":locator,
            "inputs":{"manifest":digest(raw),"sources":{k:v["sha256"] for k,v in pins.items()},
                      "rule_version":library["version"]},"inventory":inventory,"spatial":spatial,
            "budget":budget,"rule_applications":usage,"formal_quantity":None,"procurement_quantity":None,
            "seconds":{"cad_host_acquisition":None,"source_load_and_verification":loaded-start,
                       "recognition":extracted-loaded,"spatial_query":projected-extracted,
                       "internal_budget":finished-projected,"total":finished-start}}


def write_new(path, data):
    payload = json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False).encode("utf-8")+b"\n"
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as stream:
        temp=Path(stream.name)
        try:
            stream.write(payload)
            stream.flush()
        except BaseException:
            stream.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        os.link(temp,path)
    finally:
        temp.unlink()


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",type=Path,required=True)
    parser.add_argument("--dwelling",required=True)
    parser.add_argument("--floor",required=True)
    parser.add_argument("--route", help="query one native route in the selected drawing instance")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    try:
        write_new(args.output,run(args.manifest,args.dwelling,args.floor,args.route))
    except (KeyError,ValueError,TypeError,OSError) as exc:
        parser.exit(2,f"workflow rejected: {exc}\n")
    print(args.output)
