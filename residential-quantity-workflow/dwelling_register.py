"""One audited location per device, not one piece per projection.
Require unique own-dwelling symbol, supporting plan and matching legend for new diagram counts.
Unknowns stay null. Reconcile recovery coordinates and every material event before publishing.
"""
from collections import Counter, defaultdict
from decimal import Decimal,localcontext
from html import escape
from math import dist
import re
import installation_evidence as mounting
from project_legend import compact, restriction, semantics
from socket_budget import require,key_of


def family(text):
    item=semantics(text)
    noun=item["entity"]
    s=compact(text)
    if item["status"]=="compound":
        return "组合待核"
    if noun=="插座":
        if item["host"]:
            return "箱内电源"
        if "防水" in s or "防溅" in s:
            return "防水插座" if "防水" in s else "防溅插座"
        if "床头" in s:
            return "床头柜插座"
        if "厨房" in s:
            return "厨房插座"
        if "空调" in s:
            return "空调插座"
        if "普通五孔" in s:
            return "普通五孔"
    if noun=="灯具":
        if "防水" in s:
            return "防水灯"
        return "普通灯" if "普通灯" in s else "灯具"
    if noun=="开关":
        if "双控" in s:
            return "双控开关"
        if "双联" in s or "多联" in s:
            return "多联开关"
        if "单联" in s:
            return "单联开关"
    return noun or "未识别"


# Finite *approval* vocabulary. A broader observation never expands this list.
_CLASSES={
    "普通灯": ("照明","照明",r"普通灯(?:,吸顶候选)?",r"吸顶灯"),
    "防水灯": ("照明","照明",r"防水(?:防尘)?(?:吸顶)?灯具?",r"防水(?:防尘)?(?:吸顶)?灯具?(?:\(密闭型IP\d\d\))?"),
    "厨房插座": ("插座","动力",r"厨房(?:五孔)?插座",r"厨房五孔(?:暗装)?插座"),
    "床头柜插座": ("插座","动力",r"床头柜插座",r"(?:单相二、三极)?床头柜插座"),
    "接线盒": ("动力","动力",r"接线盒(?:,室外机候选)?",r"接线盒"),
    "等电位箱": ("插座","照明",r"等电位端子箱",r"(?:局部)?等电位(?:联结)?端子箱"),
    "普通五孔": ("插座","动力",r"普通五孔插座",r"(?:单相)?五孔(?:暗装)?插座"),
}


def compatible(raw,text,label):
    if label not in _CLASSES or label!=family(raw):
        return False
    _,_,name,legend=_CLASSES[label]
    a,b=semantics(raw),semantics(text)
    return (a["status"]==b["status"]=="single" and a["entity"]==b["entity"] and
            mounting.consistent((raw,text)) and
            bool(re.fullmatch(name,compact(raw)) and re.fullmatch(legend,compact(text))))


def _symbol(device,legend,noun):
    kind=device.get("kind")
    if restriction(device["layer"]) or restriction(device["tag"]) or mounting.foreign_system(device["layer"]):
        return False
    if kind not in (None,"other") and (kind!="socket" or noun!="插座"):
        return False
    # Hidden A may be a template name. Check the type and the complete displayed signature.
    if "attrs" not in legend:
        return "nested" not in device
    children=device.get("nested",[])
    if len(children)!=1:
        return False
    def signature(attrs):
        return sorted((t["k"],t["v"]) for t in attrs if t["k"] in ("A","$TEXT$"))
    child=signature(children[0][2])
    return (bool(child) and not any(restriction(v) for _,v in child) and child==signature(legend["attrs"]) and
            sum(k=="A" for k,v in child)==1 and sum(k=="$TEXT$" for k,v in child)<=1 and
            all(semantics(v)["entity"]==noun for k,v in child if k=="A"))


def _check_views(inv, scope):
    # A drawing handle denotes one native occurrence in this model space.
    # Labels below a block definition are not independent top-level instances.
    seen=set()
    references=set()
    def native(h):
        return (h.upper().lstrip("0") or "0") if re.fullmatch("[a-fA-F0-9]+",h) else h
    for v in inv["views"]:
        ctx=v["scope"]
        require(ctx.get("layout","joint") in ("joint",scope["layout"])
                and not ctx.get("parent") and ("dxf" not in scope or ctx.get("dxf")==scope["dxf"])
                and all(ctx.get(k,scope[k])==scope[k]
                    for k in ("unit","space") if k in scope),
                "foreign equipment view")
        db=ctx.get("snapshot"),ctx.get("dxf")
        declared=[ctx.get("frame"),ctx.get("underlay")]
        for kind in ("devices","wires","arrows","rows"):
            declared.extend(item["h"] for item in v.get(kind,[]))
        for device in v["devices"]:
            declared.extend(a["h"] for a in device.get("attributes",[]) if "h" in a)
            references.update((db,native(device[k])) for k in ("definition","owner") if device.get(k))
        for h in declared:
            if h is None:
                continue
            key=db,native(h)
            require(key not in seen, "repeated equipment source")
            seen.add(key)
    require(seen.isdisjoint(references), "owner or definition reused as equipment")


def equipment(report,info,index,alias_mm):
    scope=report["scope"]
    inv=info["request"]["schedule"]["inventory"]
    own=scope["layout"]
    _check_views(inv,scope)
    contexts={v["scope"]["sheet"]:v["scope"] for v in inv["views"]}
    symbols={(v["scope"]["sheet"],d["h"]):d for v in inv["views"] for d in v["devices"]}
    require(len(contexts)==len(inv["views"]) and
            len(symbols)==sum(len(v["devices"]) for v in inv["views"]), "duplicate equipment projection")
    cards={c["id"]:c for c in inv["cards"]}
    aliases=Counter((a["view"],a["h"]) for c in inv["cards"] for a in c["aliases"])
    positions=Counter(tuple(d["local"]) for (view,_),d in symbols.items()
                      if view==inv["location"] and d.get("local"))
    require(len(cards)==len(inv["cards"]) and len(cards)==len(report["devices"])
            and set(cards)=={r["id"] for r in report["devices"]}, "missing locations")
    charged={r["device"] for r in report.get("materials",[]) if r.get("device")}
    out=[]
    for row in report["devices"]:
        c=cards[row["id"]]
        main=symbols[inv["location"],c["id"]]
        refs=[(a["view"],a["h"]) for a in c["aliases"]]
        label=family(row["category"])
        legend=index["legend"].get(c["model"]) or {}
        title=legend.get("label")
        text=title[1] if title else ""
        noun=semantics(row["category"])["entity"]
        matched=(row["category"]==c.get("category") and compatible(row["category"],text,label)
                 and _symbol(main,legend,noun) and all(_symbol(symbols[k],legend,noun) for k in refs))
        same=bool(main.get("local")) and positions[tuple(main["local"])]==1
        projected=bool(refs) and all(v!=inv["location"] and aliases[v,h]==1 and
                 symbols[v,h]["area"]==own and dist(symbols[v,h]["local"],main["local"])<=alias_mm
                 and all(symbols[v,h]["transform"][key]==main["transform"][key]
                         for key in ("base","rotation","normal","scale"))
                 and symbols[v,h]["definition"]==main["definition"]
                 and symbols[v,h]["tag"]==main["tag"] for v,h in refs)
        layer,title_role=_CLASSES.get(label,("",""))[:2]
        sheets=index["sheets"]
        titles=[inv["location"],*(v for v,h in refs)]
        if legend.get("sheet"):
            titles.append(legend["sheet"])
        discipline=(all(mounting.plan_title(sheets[k]["attrs"]) for k in titles if k in contexts)
            and all(not restriction(sheets[k]["attrs"]["图名"]) and not mounting.foreign_system(sheets[k]["attrs"]["图名"]) for k in titles)
            and main["layer"].endswith("-"+layer)
            and all(symbols[v,h]["layer"].endswith("-"+layer)
                    and title_role in sheets[v]["attrs"]["图名"] for v,h in refs)
            and all(sheets[v]["attrs"].get("专业")=="电气" and
                    sheets[v]["attrs"]["版本"]==scope["revision"] for v in titles))
        sources=[(inv["location"],main)]+[(s,symbols[s,h]) for s,h in refs]
        bound=(row.get("area",main["area"])==main["area"]
               and row.get("model",c["model"])==c["model"] and row.get("sheet",inv["location"])==inv["location"]
               and all(obj.get(k,scope[k])==scope[k] for obj in [index,legend]+[contexts[s] for s,_ in sources]
                       for k in ("project","snapshot","dxf","building","revision","floor","dwelling") if k in scope)
               and all(sheets[s]["attrs"].get("图号",s)==s
                       and mounting.sheet_applies(sheets[s]["attrs"],scope.get("floor")) for s in titles))
        bound=(bound and len({sheets[k]["attrs"].get("工程编号") for k in titles})==1
               and all(sheets[k]["attrs"].get(field)==scope[name] for k in titles
                       for field,name in (("子项名称","building"),("单位","unit")) if name in scope))
        if any("frame" in contexts[k] for k,_ in sources):
            bound = bound and all(sheets[k]["attrs"].get("工程编号") for k in titles)
        if legend.get("sheet"):
            page=sheets[legend["sheet"]]
            bound=(bound and page.get("category","图例")=="图例" and "图例" in page["attrs"]["图名"]
                   and legend["sheet"] not in contexts)
        bound=bound and all("frame" not in contexts[k] or contexts[k]["frame"]==sheets[k].get("frame")
                            for k,_ in sources)
        consistent=mounting.matches(c,row,legend,sources,index.get("pointers",{}),scope.get("floor"))
        if any(device["h"] in charged for _,device in sources):
            require(bound and consistent,"conflicting installation on material event")
        # Legacy unscoped diagrams can lack a separate legend view. A project
        # placement must always identify it, including a repacked review.
        scoped=any(k in scope for k in ("snapshot","floor","project","dxf"))
        matched=matched and (not scoped or bool(legend.get("sheet"))) and bound and consistent
        qualified=(discipline and report["state"]=="隔离条件分量" and c["legend"] and same and projected
                   and len({v for v,h in refs})==len(refs) and matched and label!="普通五孔"
                   and c["system"] in (None,"power","强电") and main["area"]==own
                   and "冲突" not in row["category"] and not c["contract"])
        pieces=row["quantity"]
        if pieces is not None:
            # Independent pre-existing outlet review resolves nearby aliases separately.
            require(report["state"]=="隔离条件分量" and type(pieces) is int and pieces==1
                    and label=="普通五孔" and matched and discipline,"contradictory equipment evidence")
        out.append(dict(id=c["id"],sheet=inv["location"],source=c["native"],model=c["model"],
            category=label,raw=row["category"],area=main["area"],symbols=1+sum(aliases[k]==1 for k in set(refs)),shared_refs=sum(aliases[k]>1 for k in set(refs)),
            aliases=refs,legend=text,legend_id=legend.get("symbol"),reference=main["p"],room=c["room"],
            diagram=1 if same and projected and main["area"]==own else None,
            conditional=pieces,extra=None,reviewable=bool(qualified and pieces is None),
            panel=None,box=None,junction=None,installed=None,excluded=None,pending=None if pieces else 1,
            decision="原独立审核" if row["quantity"] else "图例与唯一定位候选，需另审" if qualified
                     else "安装证据不一致或待核" if not consistent else "核对用途、重名、相邻面板及配套关系"))
    return out


def reconcile(body,space):
    rows=defaultdict(list)
    keys=set()
    totals=defaultdict(Decimal)
    with localcontext() as ctx:
        ctx.prec=280
        for r in body["materials"]:
            k=(r["event"],r["core"])
            require(k not in keys and r["unit"]==("管米" if r["core"] is None else "单线米")
                    and Decimal(r["m"])>0,"ambiguous material item")
            keys.add(k)
            totals[r["spec"]]+=Decimal(r["m"])
            rows[r["event"]].append(r)
    require(totals=={k:Decimal(v) for k,v in body["totals"].items()},"material imbalance")
    require(len(space["events"])==len(rows) and {e["id"] for e in space["events"]}==set(rows),
            "missing or repeated spatial event")
    records=[]
    for e in space["events"]:
        materials=rows[e["id"]]
        require(e["scope"]==key_of(space["scope"]) and e["material"]==key_of(materials)
                and all(e[k]==r[k] for r in materials for k in ("device","edge","circuit")),
                "changed spatial identity")
        if e["kind"]=="allowance":
            require(e["native"] is None and e["design"] is None,"allowance has no physical path")
        records.append(dict(event=e["id"],system="强电",circuit=e["circuit"],edge=e["edge"],
            node=e["device"],room=materials[0]["room"],nonphysical=e["kind"]=="allowance",
            conduit=[r["spec"] for r in materials if r["core"] is None],
            cores=[(r["core"],r["spec"]) for r in materials if r["core"] is not None],
            shared_physical_route=None,branch_port=None,level_interface=None,physical_z=None))
    transforms=[]
    for view in space["views"]:
        origin=view["registration"].get("origin")
        if not origin:
            transforms.append(dict(sheet=view["sheet"],frame=view["frame"],origin=None,
                                   checked=0,local_to_native=None,project_transform=None))
            continue
        points=[(d["native"],d["local"]) for d in view["devices"] if d["local"]]
        for w in view["paths"]:
            if w["local"]:
                points.extend(zip(w["native"],w["local"],strict=True))
        errors=[dist(a[:2],[b[i]+origin[i] for i in range(2)]) for a,b in points]
        require(not errors or max(errors)<=1e-6,"local coordinate recovery")
        transforms.append(dict(sheet=view["sheet"],frame=view["frame"],origin=origin,
                          local_to_native="XY + origin (mm)",checked=len(points),
                          max_error_mm=max(errors,default=None),project_transform=None))
    return dict(events=records,transforms=transforms)


def questions(body,info):
    targets=[]
    for choice in info.get("menu",{}).get("options",[]):
        gap=choice["kind"]=="gap"
        p=choice["proof"]
        target=choice["first"] if gap else p["device"]
        targets.append(dict(code=choice["circuit"],object=target,
            issue="交叉留白前后是否同一路管、三芯连续且不接横穿线？" if gap else "床头柜插座是否贴此墙、进出两端各自引上？",
            text=" / ".join(choice["row"]["traces"]),location=choice["scope"]["sheet"],
            reason="横穿线与两端方向复核" if gap else "图例与两份墙图对应，实际端口仍待核",
            alternatives="实画段与留白分别保留" if gap else "末端、同管或不同墙面分别复核",
            effect="重算恢复区及后续实画段，不变更首段" if gap else "重算两端竖向及相邻实画段",
            routes=choice["chain"],status="已采纳" if choice in info.get("approved",[]) else "待审核"))
    return targets+[dict(q,status="待核") for q in body["questions"]]


def atlas(info,body,issues):
    """Native plan and detail views share coordinates; no invented symbols."""
    request=info["request"]
    scope=request["scope"]
    # Keep each detail on its own original sheet, including boundary devices.
    lookups={}
    for v in request["schedule"]["inventory"]["views"]:
        sheet=v["scope"]["sheet"]
        if sheet not in info["unit_sheets"]:
            continue
        lines={w["h"]:w["v"] for w in v["wires"] if w["area"]==scope["layout"]}
        dots={d["h"]:d["p"] for d in v["devices"] if d["area"] in (scope["layout"],"boundary")}
        for key in lines.keys()|dots.keys():
            lookups[key]=(sheet,lines,dots)
    leaders={x["leader"]["h"]:[g[0] for g in x["leader"]["landings"]]
             for x in info["continuity"]["shared_specs"]
             if x["leader"]["landings"] and all(len(g)==1 and g[0] in lookups
                  and lookups[g[0]][0]==x["sheet"] for g in x["leader"]["landings"])}
    def view(h,detail):
        focus=[p for key in highlights for p in paths.get(key,[pins[key]] if key in pins else [])]
        pts=focus if detail else points
        if not pts:
            return "无唯一图线定位"
        xs,ys=zip(*[(p[0],-p[1]) for p in pts])
        pad=360
        title=f"{min(xs)-pad} {min(ys)-pad} {max(xs)-min(xs)+2*pad} {max(ys)-min(ys)+2*pad}"
        rows=[f'<svg viewBox="{title}" role="img">']
        for k,line in paths.items():
            coords=" ".join(f"{float(x)},{-float(y)}" for x,y,*_ in line)
            rows.append(f'<polyline points="{coords}" stroke="{"#b53416" if k in highlights else "#9aabba"}"/>')
        for p in pins.values():
            rows.append(f'<circle cx="{p[0]}" cy="{-p[1]}" r="42" fill="#356283"/>')
        if focus:
            x,y=focus[0][:2]
            rows.append(f'<circle cx="{x}" cy="{-y}" r="86" fill="#b53416"/>')
        rows.append("</svg>")
        return "".join(rows)
    doc=['<!doctype html><meta charset="utf-8"><title>审核问题图册</title>',
         '<style>body{max-width:1060px;margin:auto;font:16px/1.65 system-ui;color:#123553}svg{width:45%;height:245px;background:#f0f5f8;margin:4px}polyline{fill:none;stroke-width:23}section{break-inside:avoid;border-top:1px solid #ced8e1}</style>',
         '<h1>'+escape(body["title"])+'</h1><p>展示副本，单页未核验。左为对应图纸本户范围，右为原位放大。先查可改变数量的在审接续。</p>']
    for q in issues:
        k=str(q["object"]).split(" / ")[0]
        if k==scope["panel"]:
            k=scope["panel_ref"]
        highlights=leaders.get(k,[k])
        sheet,paths,pins=lookups.get(highlights[0],("待定位",{},{}))
        points=[p for line in paths.values() for p in line]+list(pins.values())
        doc.extend(["<section><h2>",escape(str(q["code"])+" · "+sheet+" · "+k+" · "+q["status"]),"</h2>",
                    view(k,False),view(k,True)])
        if k in leaders:
            doc.append("<p>两处引线的落线候选 "+escape("、".join(highlights))+"。不据此分配回路。</p>")
        for field in ("text","issue","reason","alternatives","effect"):
            if q.get(field):
                doc.append("<p>"+escape(str(q[field]))+"</p>")
        doc.append("</section>")
    return "".join(doc)
