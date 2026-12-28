"""One audited location per device, not one piece per projection.
Require unique own-dwelling symbol, supporting plan and matching legend for new diagram counts.
Unknowns stay null. Reconcile recovery coordinates and every material event before publishing.
"""
from collections import Counter, defaultdict
from decimal import Decimal,localcontext
from html import escape
from math import dist
from socket_budget import require,key_of


def family(text):
    for word,name in (("弱电箱内","箱内电源"),("床头","床头柜插座"),("厨房","厨房插座"),
                      ("空调","空调插座"),("防溅","防水插座"),("防水插座","防水插座"),
                      ("防水","防水灯"),("普通灯","普通灯"),("普通五孔","普通五孔"),
                      ("双控","双控开关"),("双联","多联开关"),("多联","多联开关"),
                      ("单联","单联开关"),("配电箱","配电箱"),("等电位","等电位箱"),
                      ("接线盒","接线盒"),("暗盒","暗盒候选"),("底盒","底盒候选")):
        if word in text:
            return name
    return text


def equipment(report,info,index,alias_mm):
    scope=report["scope"]
    inv=info["request"]["schedule"]["inventory"]
    own=scope["layout"]
    symbols={(v["scope"]["sheet"],d["h"]):d for v in inv["views"] for d in v["devices"]}
    cards={c["id"]:c for c in inv["cards"]}
    aliases=Counter((a["view"],a["h"]) for c in inv["cards"] for a in c["aliases"])
    positions=Counter(tuple(d["local"]) for (view,_),d in symbols.items()
                      if view==inv["location"] and d.get("local"))
    require(len(cards)==len(inv["cards"]) and len(cards)==len(report["devices"]),"missing locations")
    out=[]
    for row in report["devices"]:
        c=cards[row["id"]]
        main=symbols[inv["location"],c["id"]]
        refs=[(a["view"],a["h"]) for a in c["aliases"]]
        label=family(row["category"])
        legend=index["legend"].get(c["model"]) or {}
        title=legend.get("label")
        text=title[1] if title else ""
        basis={"厨房插座":"厨房五孔","床头柜插座":"床头柜","防水灯":"防水",
               "普通灯":"吸顶灯","等电位箱":"等电位","接线盒":"接线盒"}
        same=bool(main.get("local")) and positions[tuple(main["local"])]==1
        projected=bool(refs) and all(v!=inv["location"] and aliases[v,h]==1 and
                 symbols[v,h]["area"]==own and dist(symbols[v,h]["local"],main["local"])<=alias_mm
                 and all(symbols[v,h]["transform"][key]==main["transform"][key]
                         for key in ("base","rotation","normal","scale"))
                 and symbols[v,h]["definition"]==main["definition"]
                 and symbols[v,h]["tag"]==main["tag"] for v,h in refs)
        title_role="照明" if label in ("普通灯","防水灯","等电位箱") else "动力"
        layer="照明" if label in ("普通灯","防水灯") else "动力" if label=="接线盒" else "插座"
        sheets=index["sheets"]
        discipline=(main["layer"].endswith("-"+layer)
            and all(symbols[v,h]["layer"].endswith("-"+layer)
                    and title_role in sheets[v]["attrs"]["图名"] for v,h in refs)
            and all(sheets[v]["attrs"].get("专业")=="电气" and
                    sheets[v]["attrs"]["版本"]==scope["revision"] for v in [inv["location"],*(v for v,h in refs)]))
        qualified=(discipline and report["state"]=="隔离条件分量" and c["legend"] and same and projected
                   and len({v for v,h in refs})==len(refs) and label in basis and basis[label] in text
                   and c["system"] in (None,"power","强电") and main["area"]==own
                   and "冲突" not in row["category"] and not c["contract"])
        pieces=row["quantity"]
        out.append(dict(id=c["id"],sheet=inv["location"],source=c["native"],model=c["model"],
            category=label,raw=row["category"],area=main["area"],symbols=1+sum(aliases[k]==1 for k in set(refs)),shared_refs=sum(aliases[k]>1 for k in set(refs)),
            aliases=refs,legend=text,legend_id=legend.get("symbol"),reference=main["p"],room=c["room"],
            diagram=1 if same and projected and main["area"]==own else None,
            conditional=pieces,extra=None,reviewable=bool(qualified and pieces is None),
            panel=None,box=None,junction=None,installed=None,excluded=None,pending=None if pieces else 1,
            decision="原独立审核" if row["quantity"] else "图例与唯一定位候选，需另审" if qualified
                     else "核对用途、重名、相邻面板及配套关系"))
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
