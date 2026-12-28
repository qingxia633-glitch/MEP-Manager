"""Rebuild one residence from the configured drawing set, with optional isolated replay."""
import argparse
import csv
import hashlib
import io
import json
import os
import subprocess
import sys
import time
import zipfile
import tempfile
from delivery_integrity import publish, items, seal, check, replay, workbook
import dwelling_register as registers
import continuation_review as additions
from collections import defaultdict
from copy import deepcopy
from html import escape
from pathlib import Path

from dwelling_input import load, digest_file, prepare, catalog, pin
from dwelling_events import proposal, accept, ledger
from socket_budget import require, key_of
from power_components import _bindings


def _write(path, data):
    raw=data.encode("utf8")
    with path.open("xb") as f:
        f.write(raw)
    return hashlib.sha256(raw).hexdigest()


def to_csv(path, rows, columns):
    def plain(x):
        if isinstance(x,str) and x.lstrip().startswith(("=","+","-","@")):
            return "'"+x
        return x
    out=io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(columns)
    writer.writerows([plain(r.get(c)) for c in columns] for r in rows)
    return _write(path,"\ufeff"+out.getvalue())


def spatial(info, result, config):
    data = info["request"]
    q = config["quantity"]
    views = []
    for v in data["schedule"]["inventory"]["views"]:
        s = v["scope"]
        paths = [dict(edge=w["h"],native=w["v"],local=w.get("local"),owner=w["owner"],
                      layer=w["layer"],area=w["area"],bulge=w.get("bulge"),background=w["xd"])
                 for w in v["wires"]]
        devices = [dict(id=d["h"],native=d["p"],local=d.get("local"),insert=d.get("transform"),
                        area=d["area"],port=None,center_z=None,physical_wall_side=None)
                   for d in v["devices"]]
        views.append(dict(sheet=s["sheet"],frame=s["frame"],registration=s,paths=paths,
                          devices=devices,contacts=v["hits"]))
    readiness = {"原生及局部坐标":"按视图保留，局部仅适用已配准底图",
                 "结构板顶及完成面":"层表适用普通区域，未覆盖局部降板",
                 "预算分量":"见材料事件，预留不生成坐标" if result else "待审核",
                 "设备与方向":"图块实例保留，接触候选不代表实际端口",
                 "设计拓扑":"见端点、引线、留白与分量，不自动闭合",
                 "材质与线束":"按事件追溯系统行，未知外径不换算",
                 "实体管轴":"缺证","实际接口":"缺证","板底及梁墙连接":"缺证",
                 "物理共管与跨层接口":"缺证","全楼统一坐标":"缺证"}
    return deepcopy(dict(scope=data["scope"],views=views,version=1,
                         readiness=readiness,physical_axis=None,actual_service_ports=None,
                         ordinary_floor={k:q[k] for k in ("slab_m","finish_m","upper_m","level_source")},
                         events=result["space"] if result else [],request=key_of(data),
                         evidence=info["witnesses"],topology=info["traces"],construction=None,
                         missing=["局部降板适用范围","板底与实际管轴","管外径","实体接口","梁及跨层连接",
                                  "全项目坐标配准","同管共用的实物身份","施工安装偏差"]))


def restore(info,result,config,stored,*,review=None,binding=None,rooms=(),index=None):
    """Consistency check for a display projection. Only CLI source replay verifies origin."""
    if result is not None:
        from power_components import query
        from dwelling_events import recover
        req=info["request"]
        accepted = accept(review,binding,proposal(req,config,rooms,index=index)) if review else []
        recover(req,query(req,result["review"]),accepted,result,
                config=config,rooms=rooms,review=review,binding=binding,index=index)
    levels=config["quantity"]
    if "cells" in levels:
        cells=levels["cells"]
        from decimal import Decimal
        require((Decimal(levels["upper_m"])-Decimal(levels["slab_m"]))*1000
                ==Decimal(cells["section"][2]["text"]), "changed height or upper level")
        require(levels["upper_m"]==cells["check"][2]["text"]
                and levels["finish_m"]==cells["section"][1]["text"]
                and levels["slab_m"]==cells["structure"][1]["text"]==cells["check"][1]["text"],
                "changed native level table")
    for feed in info["request"]["feeds"]:
        if feed["arm"]:
            datum=feed["arm"]["datum"]
            require(datum["floor"]==info["request"]["scope"]["floor"]
                    and levels.get("floor",datum["floor"])==datum["floor"]
                    and levels["level_source"]==datum["evidence"]
                    and all(datum[k]==levels[k] for k in ("slab_m","finish_m")),
                    "spatial grade contradicts reviewed feed")
    actual = spatial(info,result,config)
    require(key_of(actual)==key_of(stored), "inconsistent spatial record")
    return dict(actual, verification="display_only")


def tables(info,result,accepted):
    request = info["request"]
    s = request["scope"]
    inv = request["schedule"]["inventory"]
    graph = info["graph"]
    selected = {x["id"] for x in accepted if x["type"]=="outlet"}
    arms = [x["arm"] for x in request["feeds"] if x["arm"]]
    supplies = {a["location"] for a in arms}
    hosts = {a["box"]:a["legend"] for a in arms}
    devices = []
    for h, rec in sorted(graph["devices"].items()):
        c = rec["evidence"].copy()
        if h in supplies:
            require(h not in selected, "included accessory claimed as socket")
            c.update(category="弱电箱内五孔电源",height=None,part="随箱核查，不推暗盒")
        elif h in hosts:
            c.update(height=hosts[h]+"（预算箱底）")
        elif c["height"]:
            c.update(height="图例"+c["height"])
        count = 1 if result and h in selected else None
        devices.append(dict(id=h,category=c["category"],model=c["model"],room=c["room"],height=c["height"],
                            area=rec["area"],sheet=inv["location"],part=c["part"],box_quantity=None,
                            quantity=count,status="图示条件件，盒未计" if count else
                            ("临界待核" if rec["area"]=="boundary" else "图示候选")))
    materials = deepcopy(result["materials"]) if result else []
    questions = []
    def hold(code,obj,why,effect):
        questions.append(dict(code=code,object=obj,issue=why,effect=effect))
    for h in info["holds"]:
        if h["reason"]!="no unique pointer in selected plan":
            hold(h.get("code") or "待核", h.get("edge") or h.get("leader"),
                 "复核引线、图例与设备端口（"+str(h["reason"])+"）","缺证部分暂未计入")
    circuits = []
    for code,r in graph["rows"].items():
        measured = sorted({x["edge"] for x in materials if x["circuit"]==code})
        leaders = [p for p in graph["pools"] if code in p["labels"]]
        tips = sorted({h for p in leaders for tip in p["landings"] for h in tip})
        spec = [r.get(k) for k in ("model","n","size")]
        circuits.append(dict(panel=r["panel"],code=code,purpose=r["purpose"],breaker=r.get("breaker"),
                             pipe=r.get("pipe"),wire="%s %s×%s"%tuple(spec) if all(spec) else None,
                             method=r.get("laying"),sheet=r["sheet"],edges="、".join(measured),
                             targets="、".join(tips),status="已计独立分量" if measured else "未签量"))
        if not measured:
            hold(code, "、".join(tips) or r["panel"],r["purpose"]+"。请核对该行出线、实际供电范围及端部",
                 "未从系统图单独推算平面长度")
    applied=info.get("approved",[])
    for x in info.get("study",{}).get("bedside",[]):
        if any(y["kind"]=="ports" and y["proof"]["device"]==x["device"] for y in applied):
            continue
        hold(x["circuit"],x["device"],"床头插座。" + ("、".join(x["reason"]) or "按端核对下游用途和施工转供"),
             "按端核查，不跨留白续算，研究分量未入账")
    for x in info.get("study",{}).get("shared_specs",[]):
        a=x["leader"]
        hold("/".join(a["labels"]),a["h"],"多尖引线须分清服务对象及实际路径",
             "共用规格不能单独证明材料归属" if x["common"] else "规格或回路未唯一")
    seen = set()
    for g in graph["gaps"] + [g for name,t in info["traces"].items() if name in info.get("unit_sheets",[s["sheet"]]) for g in t["gaps"]]:
        pair = tuple(sorted(g["parts"]))
        if any(y["kind"]=="gap" and y["proof"]["observed"]["id"]==g["id"] for y in applied):
            continue
        if pair not in seen:
            hold("留白"," / ".join(pair),"图线留白处是否属于同一连续管路？横穿线不自动连接",
                 "图示间距 %.3f mm，未补长"%float(g["mm"]))
            seen.add(pair)
    for d in devices:
        if d["model"] in ("天然气插座","开11"):
            hold("用途",d["id"],d["category"]+"，图符与图例未唯一对应","核对实际用途和配套底盒，均未计件")
        if d["area"]=="boundary":
            hold("户界",d["id"],d["category"]+"是否服务本户？","设备和暗盒均未计件")
    for code,label in [("进线","户内进线的进箱位置及合同界面"),("保护","保护联结与普通配线分界"),
                       ("照明","照明引下、管段及独立断口审核"),("预留","卫生间供电与独立预留管")]:
        hold(code,s["panel"],label+"需独立依据","未带入历史数量")
    return dict(title=f'{s["project"]} · {s["building"]} · {s["dwelling"]} 强电分量',
                scope=s,state="隔离条件分量" if result else "候选待核",materials=materials,
                devices=devices,circuits=circuits,questions=questions,totals=result["totals"] if result else {},
                total=None,formal=None,installed=None,procurement=None,actual_panel_allowance=None,
                formal_coverage=None,aggregatable=False)


def render(body,info):
    def e(value):
        return escape(str(value)) if value is not None else "—"
    graph = info["graph"]
    paths = {r["h"]:r["native"]["v"] for r in graph["edges"]}
    cover = defaultdict(set)
    for line in body["materials"]:
        cover[line["edge"]].add(line["circuit"])
    inv = info["request"]["schedule"]["inventory"]
    s = body["scope"]
    view, = [v for v in inv["views"] if v["scope"]["sheet"]==s["sheet"]]
    symbols = {d["h"]:d for d in view["devices"] if d["area"]==s["layout"]}
    anchors = [pt for path in paths.values() for pt in path]+[d["p"] for d in symbols.values()]
    xs,ys = [p[0] for p in anchors] or [0],[-p[1] for p in anchors] or [0]
    bounds = f"{min(xs)-300} {min(ys)-300} {max(xs)-min(xs)+600} {max(ys)-min(ys)+600}"
    title = e(body["title"]) + " · " + e(s.get("floor")) + "层 · " + e(s.get("revision"))
    doc = ['''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
    <style>body{font:15px system-ui;margin:2% 4%;color:#16304a}small{color:#475d70}
    svg{width:100%;height:46vh;background:#f3f7fa;border-radius:10px}
    polyline{stroke:#9caebb;stroke-width:34;fill:none}polyline.active{stroke:#00776c}circle{fill:#4f5b8f}
    .chosen{stroke:#c04c14!important;stroke-width:54}text{font-size:125px;fill:#16304a;pointer-events:none}
    table{width:100%;border-collapse:collapse}td,th{padding:8px;border-bottom:1px solid #cad9df;text-align:left}
    th{background:#12425b;color:white}tr:hover{background:#edf8f7}button,input{padding:7px;margin:4px}
    [data-edge],button{cursor:pointer}section{overflow:auto}article{position:sticky;top:0;background:white}
    @media print{article{position:static}button,input{display:none}}</style>''',
    f"<title>{title}</title><h2>{title}</h2><strong>展示副本 · 单页未核验，请凭独立回执重放原图及审核依据</strong><p>{e(body['state'])} · 仅含独立分量，禁止跨版本相加。图示件不等于实际安装。<p>",
    "　".join(e(k)+"　"+format(float(v),".6f")+" m" for k,v in body["totals"].items()),
    '<article><button id="all">全户</button><input id="filter" placeholder="查回路、规格、设备或图元"><small id="link">点选动力线或材料行放大。绿线为有入账分量的图线，灰线待核。短接按首端定位。</small>',
    f'<svg viewBox="{bounds}">']
    for h,points in paths.items():
        seq = " ".join(str(float(x[0]))+","+str(-float(x[1])) for x in points)
        doc.append(f'<polyline points="{seq}" class="{"active" if h in cover else ""}" data-edge="{e(h)}">'
                   f'<title>{e(h)} {e(" ".join(sorted(cover[h])))}</title></polyline>')
    for h,d in symbols.items():
        x,y = d["p"][:2]
        doc.append(f'<circle cx="{x}" cy="{-y}" r="68" data-edge="{e(h)}"/><text x="{x+66}" y="{-y}">{e(h)}</text>')
    doc.append("</svg></article>")
    projection = _bindings(info["request"]["schedule"],dict(view,scope=s))
    targets = defaultdict(list)
    for h,(card,_) in projection.items():
        targets[card["id"]].append(h)
    aliases = {k:v[0] for k,v in targets.items() if len(v)==1}
    for name,rows,keys,head in [
            ("逐项材料",body["materials"],"circuit edge device room kind spec core unit m sheet rule event",
             "回路 线路 设备 房间 分项 规格 芯别 单位 米 图号 依据 事件"),
            ("系统行",body["circuits"],"panel code purpose breaker pipe wire method targets edges status",
             "箱号 回路 用途 保护 管材 导线 敷设 引线落点 计量图线 状态"),
            ("设备",body["devices"],"id category room height area part quantity status",
             "定位 设备 房间 高度 区域 配套 计件 状态"),
            ("待核",body["questions"],"code object issue effect","项目 对象 工程问题 影响")]:
        doc.append("<h3>"+name+"</h3><section><table><thead><tr>"+"".join("<th>"+x+"</th>" for x in head.split())+"</tr></thead><tbody>")
        for r in rows:
            h = r.get("edge") or aliases.get(r.get("id")) or r.get("object") or r.get("edges") or ""
            doc.append('<tr data-edge="'+e(h.split(" / ")[0].split("、")[0])+'">'+
                       "".join(('<td title="'+e(r[k])+'">'+format(float(r[k]),".6f")+"</td>" if k=="m"
                                else "<td>"+e(r.get(k))+"</td>") for k in keys.split())+"</tr>")
        doc.append("</tbody></table></section>")
    doc.append('''<script>
    const svg=document.querySelector('svg'), init=svg.getAttribute('viewBox'), input=document.querySelector('#filter');
    function show(v){for(const t of document.querySelectorAll('tbody tr'))t.hidden=!t.textContent.toLowerCase().includes(v.toLowerCase())&&t.dataset.edge!==v}
    input.oninput=()=>show(input.value);
    const link=document.querySelector('#link'), help=link.textContent;
    function resetView(){link.textContent=help;input.value='';show('');svg.setAttribute('viewBox',init);
      for(const t of svg.children)t.classList.remove('chosen')};
    document.querySelector('#all').onclick=resetView;
    document.onclick=ev=>{const row=ev.target.closest('[data-edge]');if(!row)return;
      const id=row.dataset.edge;let target;
      for(const t of svg.children){t.classList.toggle('chosen',t.dataset.edge===id);if(t.dataset.edge===id)target=t}
      if(!target){resetView();document.querySelector('#link').textContent='该记录无唯一动力图定位';return}
      const b=target.getBBox();svg.setAttribute('viewBox',[b.x-400,b.y-400,b.width+800,b.height+800].join(' '));
      document.querySelector('#link').textContent=id+' · '+(target.textContent||'设备');
      if(svg.contains(row)){input.value=id;show(id)}else{input.value="";show("")}
    };</script></html>''')
    return "".join(doc)


def bundle(out,body,info):
    hashes={"核图计算书.html":_write(out/"核图计算书.html",render(body,info))}
    for name,field,names in [
        ("材料明细","materials","event circuit edge device room kind spec core unit m sheet rule"),
        ("回路矩阵","circuits","panel code purpose breaker pipe wire method sheet edges targets status"),
        ("设备与暗盒","devices","id category model room height area sheet quantity part box_quantity status"),
        ("工程问题","questions","code object issue effect")]:
        hashes[name+".csv"]=to_csv(out/(name+".csv"),body[field],names.split())
    return hashes

def books(out,node,packages):
    """Run the shipped module from an independently installed Node dependency root."""
    script = Path(__file__).with_name("quantity_book.mjs")
    require(node.is_absolute() and packages.is_absolute() and
            (packages/"node_modules/@oai/artifact-tool/package.json").is_file(), "missing workbook runtime")
    env = {k:v for k,v in os.environ.items() if k.upper() not in ("NODE_OPTIONS","NODE_PATH")}
    subprocess.run([node,"--permission","--allow-addons","--allow-fs-read="+str(packages),
                    "--allow-fs-read="+str(out.resolve()),"--allow-fs-write="+str(out.resolve()),
                    "--input-type=module","-",out.resolve()/"report.json",out.resolve()],
                   cwd=packages,input=script.read_bytes(),env=env,check=True,stdout=sys.stderr)


def _generate(args,out,mode,generated):
    def save(path,obj):
        h=_write(path,json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=2))
        if path.parent==out:
            generated[path.name]=h
        else:
            require(h==generated[path.name],"workbook input mismatch")
    from branch_continuity import analyze
    from cad_capture import capture
    from auto_requests import discover
    from power_components import query
    t = time.monotonic()
    times = {}
    def mark(label):
        nonlocal t
        now = time.monotonic()
        times[label] = now-t
        t = now

    require(bool(args.continuations)==bool(args.decision_sha256) and
            (not args.continuations or args.review),"independent decision and digest required")
    require((args.scenario=="trial") == bool(args.review), "only trial accepts external review")
    project = load(args.config)
    selection = {k:getattr(args,k) for k in ("project","building","revision","floor","layout","dwelling")}
    path, config = prepare(args.inputs, project, selection)
    mark("catalog_levels")
    cap = capture(path,config)
    mark("capture")
    info = discover(cap,config)
    info["unit_sheets"] = [k for k,s in cap["sheets"].items() if s["attrs"]["图名"].startswith("户内")]
    req = info["request"]
    require(all(req["scope"][k]==v for k,v in selection.items()), "mismatched dwelling request")
    require(req["scope"]["snapshot"] == config["snapshot"] and req["scope"]["dxf"] == config["dxf"],
            "wrong source")
    index = cap["index"]
    rooms = index["rooms"].get(req["scope"]["sheet"],[])
    offers = proposal(req,config,rooms,index=index)
    binding = pin(selection,project,req)
    mark("application")
    steps = info.pop("timings",{})
    result = components = review = None
    accepted = []
    if args.review:
        review = load(args.review)
        accepted = accept(review,binding,offers)
        components = query(req,review["binding"]["request"])
        result = ledger(req,components,accepted,config=config,rooms=rooms,review=review,binding=binding,index=index)
    mark("query_and_replay")
    from downstream_study import inspect
    info["study"] = inspect(info,config,components)
    info["continuity"] = analyze(info,config,components,cap)
    data = spatial(info,result,config)
    restore(info,result,config,data,review=review,binding=binding,rooms=rooms,index=index)
    base = result
    if result:
        info["menu"]=additions.offers(info,config,components,binding,review,index=cap["index"])
        save(out/"接续建议.json",info["menu"])
    if args.continuations:
        decision=load(args.continuations)
        require(digest_file(args.continuations)==args.decision_sha256,"independent decision changed")
        result,delta=additions.extend(base,info["menu"],decision,info["graph"])
        save(out/"接续差异.json",delta)
        save(out/"接续裁定.json",decision)
        save(out/"base-ledger.json",base)
        info["approved"]=decision["approved"]
        data=spatial(info,result,config)
    body = tables(info,result,accepted)
    body["equipment"]=registers.equipment(body,info,cap["index"],config["alias_mm"])
    if args.pieces or args.piece_sha256:
        from review_equipment import apply
        require(result and args.pieces and digest_file(args.pieces)==args.piece_sha256,"piece review required")
        pieces=load(args.pieces)
        apply(body["equipment"],binding,pieces)
        save(out/"图示件审核.json",pieces)
        confirmed={r["id"] for r in body["equipment"] if r["extra"]}
        for d in body["devices"]:
            if d["id"] in confirmed:
                d.update(quantity=1,status="单独审核图示件，不推暗盒")
    body["revision"]="residential-delivery-v2"
    body["changes"]=delta if args.continuations else None
    data["relationships"]=registers.reconcile(body,data)
    data["verification"]="display_only"
    data["source_binding"]=binding
    issues=registers.questions(body,info)
    save(out/"设备计件清册.json",body["equipment"])
    save(out/"复核清单.json",issues)
    mark("spatial")
    catalog(args.inputs, project["sources"])
    require(project == load(args.config),"changed project")
    require(not args.review or load(args.review)==review,"changed independent review")
    for name,value in [("request",req),("proposal",dict(binding=binding,offers=offers)),
                       ("survey",{k:v for k,v in info.items() if k not in ("request","result")}),
                       ("source_index",cap.get("index",{})),("levels",{k:v for k,v in config["quantity"].items()
                            if k!="walls"}),("space",data),("report",body)]:
        save(out/(name+".json"),value)
    if result:
        save(out/"ledger.json",result)
        save(out/"components.json",components)
        save(out/"isolated-review.json",review)
    save(out/"空间准备度.json",data["readiness"])
    mark("json")
    if mode in ("full","web"):
        generated.update(bundle(out,body,info))
        generated["设备计件清册.csv"]=to_csv(out/"设备计件清册.csv",body["equipment"],
               "id sheet model category area symbols shared_refs reviewable diagram conditional extra panel box junction installed pending excluded legend decision".split())
        generated["审核问题图册.html"]=_write(out/"审核问题图册.html",registers.atlas(info,body,issues))
        mark("csv_html")
    if mode in ("full","excel"):
        with tempfile.TemporaryDirectory(dir=out.parent) as temp:
            cache=Path(temp)
            save(cache/"report.json",body)
            books(cache,args.node,args.packages)
            require(load(cache/"report.json")==load(out/"report.json"),"workbook input changed")
            for book in ("强电计算书.xlsx","人工对量模板.xlsx"):
                generated[book]=digest_file(cache/book)
                workbook(cache/book)
                (cache/book).rename(out/book)
        mark("excel")
    if args.pieces:
        require(digest_file(args.pieces)==args.piece_sha256 and pieces==load(args.pieces),"piece review changed")
    save(out/"runtime.json",dict(times=times,steps=steps,capture=cap.get("timings"),sources=project["sources"],
                                 scenario=args.scenario,binding=binding,mode=mode,version=2))
    for k,v in (("report",body),("space",data),("request",req),("ledger",result),("components",components)):
        if v is not None:
            require(key_of(load(out/(k+".json")))==key_of(v),"delivery readback failed: "+k)
    catalog(args.inputs,project["sources"])
    require(project==load(args.config) and (not review or load(args.review)==review)
            and (not args.continuations or (decision==load(args.continuations)
                and digest_file(args.continuations)==args.decision_sha256)),"late change to source")
    return dict(scenario=args.scenario,request=binding["request"],offers=len(offers),mode=mode,
                rows=len(body["materials"]),timings=times,options=len(info.get("menu",{}).get("options",[])))


def build(args):
    mode=args.mode or ("full" if args.node or args.packages else "web")
    if mode in ("full","excel"):
        require(args.node and args.packages and args.node.is_file()
                and (args.packages/"node_modules/@oai/artifact-tool/package.json").is_file(),
                "pass both Node and installed package directory")
    expected=items(args.scenario,mode,bool(args.continuations))
    if args.pieces:
        expected.add("图示件审核.json")
    generated={}
    if args.verify:
        check(args.verify,args.receipt,expected)
        with tempfile.TemporaryDirectory() as tmp:
            summary=_generate(args,Path(tmp),mode,generated)
            seal(Path(tmp),expected,generated)
            replay(args.verify,args.receipt,Path(tmp),expected)
            summary.update(verified=True,receipt=args.receipt)
    else:
        require(not args.receipt,"receipt is for independent replay only")
        with publish(args.output) as out:
            summary=_generate(args,out,mode,generated)
            summary.update(receipt=seal(out,expected,generated))
    print(json.dumps(summary,ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("project","building","revision","floor","layout","dwelling"):
        parser.add_argument("--"+k,required=True)
    parser.add_argument("--scenario",choices=["survey","trial"],required=True)
    parser.add_argument("--mode",choices=["web","data","full","excel"])
    parser.add_argument("--receipt")
    parser.add_argument("--pieces",type=Path)
    parser.add_argument("--piece-sha256")
    parser.add_argument("--decision-sha256")
    target=parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--output",type=Path)
    target.add_argument("--verify",type=Path)
    for k in ("inputs","config","review","node","packages","continuations"):
        parser.add_argument("--"+k,type=Path,required=k in ("inputs","config"))
    try:
        build(parser.parse_args())
    except (OSError, ValueError, ArithmeticError, KeyError, TypeError, IndexError,
            AttributeError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__=="__main__":
    main()
