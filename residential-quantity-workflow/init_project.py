"""Read an explicit drawing set, build a draft, then review a pinned edition.

Contract, limits and acceptance are recorded in PROJECT-INIT.md.
"""
import argparse
from collections import Counter
from copy import deepcopy
import csv
import json
import math
import os
from pathlib import Path

from delivery_integrity import publish, inventory
from dwelling_input import load, digest_file, prepare
from project_fields import (SOURCES, RULES, TABLES, LABELS, evidence, suggest,
                            project, table_fields, wall_plans, pointer)
from residential_identity import description, floor_id, private_name
from socket_budget import digest, key_of, require, fields


VERSION = "residential-init/1"
STATES = dict(determined="自动确定", candidate="自动候选", confirmed="用户确认",
              conflict="存在冲突", missing="缺少依据", unsupported="不支持")
HEADER = ["审核批次","字段","核对项目","状态","当前值","出处","说明","处理","填写值"]
BOUNDARY = ["审核批次","户型","X轴","Y轴"]


def _regular(path):
    require(not path.is_symlink() and path.is_file() and path.stat().st_nlink==1,
            "expected independent regular file")


def _inputs(root):
    require(root.is_dir() and not root.is_symlink() and not os.path.isjunction(root),
            "specify one flat directory of approved captures")
    paths=sorted(root.iterdir(),key=lambda p:p.name)
    require(paths and len({p.name.casefold() for p in paths})==len(paths),"empty or aliased file set")
    for p in paths:
        require(p.suffix.lower() in (".dxf",".dwg",".json") and p.resolve().parent==root.resolve(),
                "input set must contain only flat CAD or wall captures")
        _regular(p)
    files=[dict(name=p.name,sha256=digest_file(p),bytes=p.stat().st_size,kind=p.suffix[1:].lower())
           for p in paths]
    return paths,files


def _finish(draft):
    items=draft["fields"]
    draft.update(project=project(items),
                 missing=sorted(k for k,v in items.items() if v["status"] in ("missing","unsupported")),
                 conflicts=sorted(k for k,v in items.items() if v["status"]=="conflict"),
                 status_counts=dict(Counter(f["status"] for f in items.values())))
    return draft


def initialize(root,selection,*,normalize_cm=None):
    from project_atlas import scan
    fields(selection,"building floor layout")
    require(all(isinstance(v,str) and v==v.strip() and v and v.isprintable()
                for v in selection.values()),"empty or invalid selection")
    paths,files=_inputs(root)
    atlas=scan(paths,**selection,normalize_cm=normalize_cm)
    require({f["name"]:f["sha256"] for f in atlas["files"]}==
            {f["name"]:f["sha256"] for f in files},"scan input mismatch")
    proposed=suggest(paths,files,atlas,selection)
    require(_inputs(root)[1]==files,"input changed during scan")
    return _finish(dict(version=VERSION,selection=selection,files=files,atlas=atlas,
                        quantity_allowed=False,**proposed))


def _display(value):
    if value is None:
        return ""
    if not isinstance(value,str):
        value=json.dumps(value,ensure_ascii=False,separators=(",",":"))
    return "'"+value if value.lstrip().startswith(("=","+","-","@")) else value


def _title(ptr):
    _,group,name,*parts=ptr.split("/")
    if group=="rules":
        return RULES[name]+"的来源摘要"
    if group=="sources":
        return SOURCES[name]+("文件" if parts[0]=="file" else "摘要")
    if group=="refs":
        return SOURCES[name]+("所在组" if parts[0]=="owner" else "单元 "+str(int(parts[1])+1))
    if name=="legend":
        return parts[0]+" "+LABELS[parts[1]]
    return LABELS[parts[0] if name=="layers" else name]


def review_rows(draft):
    binding=key_of(draft)
    yield HEADER
    for ptr,f in sorted(draft["fields"].items()):
        yield list(map(_display,[binding,ptr,_title(ptr),STATES[f["status"]],f["value"],
                                  f["source"],f["derivation"],"",""]))


def _csv(path,rows):
    with path.open("x",encoding="utf-8-sig",newline="") as f:
        csv.writer(f).writerows(rows)


def _read(path):
    _regular(path)
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.reader(f,strict=True))


def _save(path,obj):
    with path.open("x",encoding="utf8") as f:
        json.dump(obj,f,ensure_ascii=False,allow_nan=False,indent=2,sort_keys=True)
    require(key_of(load(path))==key_of(obj),"incomplete initialization record")


def _write_draft(out,d):
    _save(out/"draft.json",d)
    _save(out/"project-draft.json",d["project"])
    _csv(out/"review.csv",review_rows(d))
    axes=[["编号","方向","参照值","共同块","起点","终点","来源","原生路径"]]
    for key,axis in d["axes"].items():
        dim,block,a,b=axis["location"]
        axes.append(list(map(_display,[key,dim,axis["value"],block,a,b,axis["source"],axis["native_reference"]])))
    _csv(out/"墙边索引.csv",axes)
    _csv(out/"户界选轴.csv",[BOUNDARY,[key_of(d),"","",""]])
    rows=[["表名","选项","依据","原文","原始位置","所在组","原生参考"]]
    for role,candidates in d["tables"].items():
        for i,row in enumerate(candidates,1):
            rows.append(list(map(_display,[role,i,d["project"]["sources"][role]["file"],
                        row["texts"],row["location"],row["owner"],row["cells"]])))
    _csv(out/"标高选项.csv",rows)
    s=d["selection"]
    a=d["atlas"]
    summary=[f'# {s["building"]} · {s["floor"]} 层 · {s["layout"]} 户型',
             f'已登记 {len(d["files"])} 份资料。识别图幅候选 {len(a["sheets"])} 个。'
             '本次只准备配置，未建立正式住户或签发计量。',
             "、".join(f'{STATES[k]} {v}' for k,v in sorted(d["status_counts"].items()))+
             "。按本次配置记录计数，含选源后复算项，与历史逐值口径分列。",
             "先核对图册及工程编号，再看楼层、户界和图例。"
             "复制 review.csv，在末两列选择确认、填写或暂缓。"
             "标高按整行选择，墙边按户界顺序引用，保留原件。",
             "## 尚待处理"]
    if any(f["kind"]=="dwg" for f in d["files"]):
        summary.append("需要在授权 CAD 环境另行采集 DWG，核实代理对象、属性、原始单位与布局。")
    summary.extend("- "+str(v) for v in [*d["issues"],*a["missing"],*a["conflicts"]])
    summary.extend("- "+_title(p)+"　"+d["fields"][p]["derivation"]
                   for p in d["conflicts"]+d["missing"])
    (out/"SUMMARY.md").write_text("\n\n".join(summary)+"\n",encoding="utf8")
    return {"draft.json","project-draft.json","review.csv","墙边索引.csv",
            "户界选轴.csv","标高选项.csv","SUMMARY.md"}


def _checked_value(ptr,text):
    require(text and text.strip()==text and text.isprintable(),"missing answer")
    if ptr=="/settings/standard_floors":
        values=text.replace("，",",").split(",")
        require(all(floor_id(v) for v in values) and len(set(values))==len(values),
                "expected unique ordinary storeys")
        return values
    if ptr=="/settings/snapshot":
        require(digest(text),"expected independently verified original digest")
    if ptr.endswith("_mm"):
        value=float(text)
        require(math.isfinite(value) and value>0,"invalid distance")
        if ptr!="/settings/pitch_mm":
            return value
    return text


def _review(draft,args):
    d=deepcopy(draft)
    data=d["fields"]
    actions=[]
    reference=key_of(draft)
    if args.changes:
        rows=_read(args.changes)
        template=list(review_rows(draft))
        require(len(rows)==len(template) and rows[0]==HEADER,"incomplete review")
        for row,original in zip(rows[1:],template[1:],strict=True):
            require(len(row)==len(HEADER) and row[:-2]==original[:-2],"different field, scope or draft")
            ptr=row[1]
            action,text=row[-2:]
            f=data[ptr]
            if action in ("","暂缓"):
                require(not text,"unmarked answer")
                continue
            require(not ptr.startswith(("/refs/","/rules/")) and
                    not ptr.endswith(("/sha256","/dxf","/floor","/plans")),
                    "select table row, files, or wall axes instead")
            if action=="确认":
                require(not text and f["status"]=="candidate" and f["value"] is not None,
                        "no single candidate")
                value=f["value"]
            else:
                require(action=="填写" and ptr.startswith("/settings/") and
                        ptr!="/settings/building","invalid correction")
                value=_checked_value(ptr,text)
            data[ptr]=dict(f,value=value,status="confirmed",review_required=False)
            actions.append(dict(field=ptr,action=action,value=value))
    seen=set()
    for role,index in args.row or []:
        require(role in TABLES and role not in seen and index.isdecimal() and
                1<=int(index)<=len(draft["tables"][role]),"select one listed row per schedule")
        seen.add(role)
        row=draft["tables"][role][int(index)-1]
        for ptr,item in table_fields(role,draft["project"]["sources"][role]["file"],[row]).items():
            data[ptr]=dict(item,status="confirmed",review_required=False)
        actions.append(dict(table=role,row=index))
    if args.boundary:
        rows=_read(args.boundary)
        require(rows and rows[0]==BOUNDARY and len(rows)>1 and
                all(len(r)==4 and r[0]==reference for r in rows[1:]),"unbound polygon")
        plans=wall_plans([row[1:] for row in rows[1:]],draft["axes"])
        require(draft["selection"]["layout"] in plans,"selected layout absent")
        data["/settings/plans"]=evidence(plans,"按审核次序重用两图对应轴线",
            status="confirmed",source=reference,native_reference=rows[1:],review_required=False)
        actions.append(dict(boundary=rows[1:]))
    rules={}
    for role,name in args.rule or []:
        path=Path(name)
        _regular(path)
        require(role in RULES and role not in rules and path.stat().st_size,"missing or duplicate rule")
        pin=digest_file(path)
        require(pin not in rules.values() and pin not in {f["sha256"] for f in draft["files"]},
                "repeated rule or capture supplied as a rule")
        rules[role]=pin
        data["/rules/"+role]=evidence(pin,"所选文件的字节摘要，须另核工程适用范围",
                                     status="determined",source=path.name)
        actions.append(dict(rule=role,file=path.name,sha256=pin))
    return _finish(d),actions


def _leaves(obj,prefix=""):
    if isinstance(obj,(list,dict)):
        for k,v in enumerate(obj) if isinstance(obj,list) else obj.items():
            yield from _leaves(v,prefix+"/"+pointer(str(k)))
    else:
        yield prefix,obj


def _profile(args,draft,out):
    from cad_capture import capture
    _regular(args.profile)
    require(digest(args.profile_sha256) and digest_file(args.profile)==args.profile_sha256,
            "supply a separately reviewed profile and its independent SHA-256")
    cfg=load(args.profile)
    project_bytes=args.profile.read_bytes()
    settings=cfg["settings"]
    s=draft["selection"]
    require(floor_id(s["floor"]) and private_name(s["layout"]) and
            all(description(settings[k]) for k in ("building","project","project_number","revision"))
            and type(settings["standard_floors"]) is list and s["floor"] in settings["standard_floors"],
            "unsupported placement or missing registration")
    selection=dict(s,project=settings["project"],revision=settings["revision"],
                   dwelling=s["floor"]+"F-"+s["layout"])
    path,config=prepare(args.inputs,cfg,selection)
    require(config["snapshot"]!=config["dxf"],"DXF cannot stand in for DWG identity")
    # Re-read titles, actual marker paths, rules of the existing capture adapter and placement.
    observed=capture(path,config)
    require(observed["dwelling"]==selection["dwelling"],"profile placement mismatch")
    (out/"project.json").write_bytes(project_bytes)
    require(digest_file(out/"project.json")==args.profile_sha256==digest_file(args.profile)
            and key_of(load(out/"project.json"))==key_of(cfg),"changed approved profile")
    _save(out/"selection.json",selection)
    before=dict(_leaves(draft["project"]))
    comparisons=[]
    for k,value in _leaves(cfg):
        match="沿用候选" if key_of(before.get(k))==key_of(value) else (
            "独立提供" if before.get(k) is None else "人工版本不同")
        comparisons.append(dict(field=k,match=match,value=value,status="confirmed",
                                source=args.profile_sha256))
    return comparisons


def _confirm(args,out):
    path=args.draft/"draft.json"
    _regular(path)
    pin=digest_file(path)
    d=load(path)
    require(description(args.reviewer) and d["version"]==VERSION and
            d["quantity_allowed"] is False and d["files"]==_inputs(args.inputs)[1],
            "stale or unsupported review")
    if args.draft_sha256:
        require(digest(args.draft_sha256) and pin==args.draft_sha256,"wrong independent draft pin")
    else:
        require(key_of(initialize(args.inputs,d["selection"]))==key_of(d),"draft replay mismatch")
    decisions=dict(version=VERSION,draft=pin,selection=d["selection"],reviewer=args.reviewer,
                   profile=args.profile_sha256,quantity_allowed=False)
    if args.profile:
        require(not (args.changes or args.rule or args.boundary or args.row),
                "do not overwrite a separately approved profile with partial changes")
        decisions["comparison"]=_profile(args,d,out)
        names={"project.json","selection.json"}
    else:
        require(not args.profile_sha256 and (args.changes or args.rule or args.boundary or args.row),
                "select a reviewed profile or supply review decisions")
        reviewed,decisions["actions"]=_review(d,args)
        _save(out/"reviewed.json",reviewed)
        _save(out/"project-draft.json",reviewed["project"])
        names={"reviewed.json","project-draft.json"}
    _save(out/"decisions.json",decisions)
    require(pin==digest_file(path) and _inputs(args.inputs)[1]==d["files"],"review sources changed")
    return names|{"decisions.json"}


def main(argv=None):
    parser=argparse.ArgumentParser(description="住宅图册配置与独立复核",allow_abbrev=False)
    commands=parser.add_subparsers(dest="op",required=True)
    start=commands.add_parser("init-project",allow_abbrev=False)
    confirm=commands.add_parser("confirm",allow_abbrev=False)
    for p in (start,confirm):
        for name in ("inputs","output"):
            p.add_argument("--"+name,type=Path,required=True)
    for k in ("building","floor","layout"):
        start.add_argument("--"+k,required=True)
    confirm.add_argument("--draft",required=True,type=Path)
    confirm.add_argument("--draft-sha256")
    confirm.add_argument("--reviewer",required=True)
    confirm.add_argument("--profile",type=Path)
    confirm.add_argument("--profile-sha256")
    confirm.add_argument("--changes",type=Path)
    confirm.add_argument("--boundary",type=Path)
    confirm.add_argument("--row",action="append",nargs=2,metavar=("表名","选项"))
    confirm.add_argument("--rule",action="append",nargs=2,metavar=("规则","文件"))
    args=parser.parse_args(argv)
    require(not args.output.resolve().is_relative_to(args.inputs.resolve()) and
            (args.op=="init-project" or not args.output.resolve().is_relative_to(args.draft.resolve())),
            "place new output away from source or draft")
    with publish(args.output) as out:
        if args.op=="init-project":
            d=initialize(args.inputs,dict(building=args.building,floor=args.floor,layout=args.layout))
            expected=_write_draft(out,d)
        else:
            expected=_confirm(args,out)
        hashes=inventory(out,expected)
        _save(out/"manifest.json",hashes)
        require(inventory(out,expected|{"manifest.json"})==dict(hashes,**{"manifest.json":digest_file(out/"manifest.json")}),
                "partial publication")
    print(json.dumps(hashes,ensure_ascii=False))
    return hashes


if __name__=="__main__":
    main()
