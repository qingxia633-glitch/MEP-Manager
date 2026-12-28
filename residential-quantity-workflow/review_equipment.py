"""Isolated symbol review. The independent reviewer selects listed, uniquely bound rows.
No inferred gang sizes, installed pieces, branch entitlement or allocation to hidden boxes.
"""
import argparse
from pathlib import Path
import json
from delivery_integrity import reviewed_package
from dwelling_input import digest_file, load
from socket_budget import require, key_of
from residential_identity import description


def select(rows,binding,choices,reviewer,basis):
    require(description(reviewer) and isinstance(basis,str) and basis.strip() and type(choices)is list
            and choices and all(type(i)is int and 1<=i<=len(rows) for i in choices) and
            len(set(choices))==len(choices),"unbound equipment review")
    identities = [(row.get("sheet"), row["id"]) for row in rows if "id" in row]
    require(len(identities)==len(set(identities)), "duplicate equipment record")
    approved=[]
    for i in sorted(choices):
        row=rows[i-1]
        require(row["reviewable"] is True and row["conditional"] is None
                and type(row["diagram"]) is int and row["diagram"]==1
                and (not ("sheet" in row or "id" in row) or bool(row.get("id"))),
                "not an independent candidate")
        if any(k in row for k in ("category","raw","legend")):
            from dwelling_register import compatible
            require(row.get("category")!="普通五孔" and
                    compatible(row.get("raw",""),row.get("legend",""),row.get("category")),
                    "inconsistent device and legend")
        approved.append(key_of(row))
    return dict(purpose="diagram-only",binding=binding,items=approved,reviewer=reviewer,
                basis=basis,choices=sorted(choices))


def apply(rows,binding,answer):
    proof=select(rows,binding,answer["choices"],answer["reviewer"],answer["basis"])
    require(key_of(proof)==key_of(answer),"changed inventory or review")
    for i in proof["choices"]:
        rows[i-1].update(conditional=1,extra=1,pending=None,decision="独立核验的图示单件，不推配件")


def _project_trial(source,binding,request,report,index):
    """Recheck linked trial artifacts. Original project input replay remains mandatory."""
    from delivery_ledger import digest
    from dwelling_events import accept, _project_ledger
    from dwelling_register import reconcile
    from power_components import replay
    scope=request["scope"]
    require(set(binding)=={"selection","request","project"} and digest(binding["project"])
            and set(binding["selection"])=={"project","building","revision","floor","layout","dwelling"}
            and all(index.get(k)==scope[k] for k in ("project","dwelling","dxf","snapshot")),
            "unbound project or installation scope")
    review=load(source/"isolated-review.json")
    proposal=load(source/"proposal.json")
    selected=accept(review,binding,proposal["offers"])
    menu=load(source/"接续建议.json")
    survey=load(source/"survey.json")
    require(proposal["binding"]==menu["binding"]==binding and menu["review"]==key_of(review)
            and key_of(menu)==key_of(survey["menu"]), "unrelated trial review")
    space=load(source/"space.json")
    ledger=load(source/"ledger.json")
    require(binding==review["binding"]==space["source_binding"]
            and space["request"]==ledger["review"]==binding["request"] and space["scope"]==scope
            and key_of(ledger["materials"])==key_of(report["materials"])
            and ledger["totals"]==report["totals"] and key_of(ledger["space"])==key_of(space["events"])
            and key_of(reconcile(report,space))==key_of(space["relationships"]),
            "different project, material or spatial evidence")
    components=replay(request,binding["request"],load(source/"components.json"))
    # Never trust a balanced archived ledger as an independent source of quantity.
    base=_project_ledger(request,components,selected)
    if (source/"接续裁定.json").is_file():
        from continuation_review import extend
        decision=load(source/"接续裁定.json")
        require(key_of(base)==key_of(load(source/"base-ledger.json")), "changed pre-continuation quantities")
        calc,delta=extend(base,menu,decision,survey["graph"])
        require(key_of(calc)==key_of(ledger) and key_of(delta)==key_of(load(source/"接续差异.json"))
                and survey["approved"]==decision["approved"], "changed continuation evidence")
    else:
        require(key_of(base)==key_of(ledger), "unbound trial quantities")
    return {entry["id"] for entry in selected if entry["type"]=="outlet"}


def candidates(source,binding):
    """Reconstruct the reviewable rows, even for a freshly repacked trial."""
    from dwelling_register import equipment
    report=load(source/"report.json")
    request=load(source/"request.json")
    index=load(source/"source_index.json")
    require("pointers" in index and "alias_mm" in index and key_of(request)==binding["request"]
            and request["scope"]==report["scope"]
            and all(report["scope"][k]==v for k,v in binding["selection"].items()),
            "stale or foreign equipment source")
    # Project trials are always complete applications. A reviewer cannot
    # downgrade a project to a stand-alone diagram by removing fields.
    outlets=None
    if ("project" in binding or "version" in request or "dxf" in report["scope"]
            or set(request["schedule"]) != {"inventory"}):
        outlets=_project_trial(source,binding,request,report,index)
    prior=source/"图示件审核.json"
    if prior.is_file():
        # Reconstruct pre-review device counts, then replay any extra pieces.
        extra={r["id"] for r in report["equipment"] if r["extra"]}
        for device in report["devices"]:
            if device["id"] in extra:
                require(type(device["quantity"]) is int and device["quantity"]==1,"changed previous piece")
                device["quantity"]=None
    if outlets is not None:
        require({d["id"] for d in report["devices"] if d["quantity"] is not None}==outlets,
                "changed initial piece selection")
    rows=equipment(report,dict(request=request),index,index["alias_mm"])
    if prior.is_file():
        apply(rows,binding,load(prior))
    require(key_of(rows)==key_of(report["equipment"])==key_of(load(source/"设备计件清册.json")),
            "changed device, projection or installation evidence")
    return rows


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for k in ("source","output"):
        parser.add_argument("--"+k,type=Path,required=True)
    for k in ("receipt","reviewer","basis"):
        parser.add_argument("--"+k,required=True)
    parser.add_argument("--select",type=int,action="append",required=True)
    args=parser.parse_args()
    try:
        reviewed_package(args.source,args.receipt)
        binding=load(args.source/"proposal.json")["binding"]
        require("project" in binding,"missing project binding")
        review=select(candidates(args.source,binding),binding,
                      args.select,args.reviewer,args.basis)
        with args.output.open("x",encoding="utf8") as f:
            json.dump(review,f,ensure_ascii=False,indent=2)
        print(digest_file(args.output))
    except (ValueError,KeyError,OSError,TypeError,IndexError,AttributeError) as exc:
        parser.error(str(exc))
