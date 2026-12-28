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
        review=select(load(args.source/"设备计件清册.json"),load(args.source/"proposal.json")["binding"],
                      args.select,args.reviewer,args.basis)
        with args.output.open("x",encoding="utf8") as f:
            json.dump(review,f,ensure_ascii=False,indent=2)
        print(digest_file(args.output))
    except (ValueError,KeyError,OSError) as exc:
        parser.error(str(exc))
