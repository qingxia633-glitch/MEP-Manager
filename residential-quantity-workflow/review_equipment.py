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
    approved=[]
    for i in sorted(choices):
        row=rows[i-1]
        require(row["reviewable"] and row["conditional"] is None and row["diagram"]==1,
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
    prior=source/"图示件审核.json"
    if prior.is_file():
        # Reconstruct pre-review device counts, then replay any extra pieces.
        extra={r["id"] for r in report["equipment"] if r["extra"]}
        for device in report["devices"]:
            if device["id"] in extra:
                require(device["quantity"]==1,"changed previous piece")
                device["quantity"]=None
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
        review=select(candidates(args.source,binding),binding,
                      args.select,args.reviewer,args.basis)
        with args.output.open("x",encoding="utf8") as f:
            json.dump(review,f,ensure_ascii=False,indent=2)
        print(digest_file(args.output))
    except (ValueError,KeyError,OSError,TypeError,IndexError,AttributeError) as exc:
        parser.error(str(exc))
