"""Isolated review export. See REVIEW-DELIVERY.md and REVIEW-MODEL-V14.md."""
from collections import defaultdict
from decimal import Decimal as D, localcontext
from io import BytesIO
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile
import json
import math
import re

from socket_budget import key_of, require
from review_model import model, method_summary

BOOK = "强电计算书.xlsx"
MANUAL = "人工对量模板.xlsx"
MAP = "离线核图.html"
INDEX = "线路空间索引.json"
SPACE = "三维预算路径.json"
ARCHIVE = "核图包.zip"
LIMITS = dict(total=None, formal=None, installed=None, procurement=None,
              actual_panel_allowance=None, formal_coverage=None)
RATE = '#,##0.000000;[Red](#,##0.000000);0.000000'


def _text(value):
    return isinstance(value, str) and bool(value.strip()) and value == value.strip()


def _metres(v):
    require(isinstance(v,str) and len(v) < 520 and re.fullmatch(r"\d+(\.\d+)?",v)
            and 0 < D(v) < D("1E+30"), "计量长度须为正十进制米数")
    return D(v)


def _validate_materials(h,routes,changes,occupied,units,owners):
    s=h["scope"]
    codes={c['code'] for c in h['circuits'] if c['panel']==s['panel']}
    require(len(codes)==len(h['circuits']) and all(not r['circuit'] or r['circuit'] in codes
            for r in routes.values()),'空开与线路不一致')
    events = {e["id"]:e for e in h["events"]}
    require((events or changes) and len(events)==len(h["events"]), "空间事件缺失或重复")
    require(h["event_instances"]=={eid:key_of([h["uid"],eid]) for eid in events},
            "材料实例与住户不一致")
    # A reversal or relabelling cannot create a second recovery. Cores and
    # parallel pipes belong to the same recovery event, not separate claims.
    recovered=set()
    intervals=set()
    for e in events.values():
        if e["kind"]=="horizontal":
            require(e["edge"] not in intervals, "同户重复实画区间")
            intervals.add(e["edge"])
        if e["kind"]=="gap":
            sides=e["basis"]["observed"]["parts"]
            require(len(sides)==2 and all(_text(side) for side in sides)
                    and sides[0]!=sides[1], "留白两侧身份不明确")
            pair=frozenset(sides)
            require(pair not in recovered, "同户同一留白不能重复恢复")
            recovered.add(pair)
    amounts, rows, seen = defaultdict(D), defaultdict(list), set()
    for m in h["materials"]:
        eid, spec, core, unit, rid = (m[k] for k in ("event","spec","core","unit","route"))
        require(m["circuit"] in codes and eid in events and _text(eid) and _text(spec) and _text(m["rule"])
                and _text(m["edge"]) and _text(m["circuit"]) and m["sheet"]==s["sheet"],
                "材料缺少事件、来源、回路或规格")
        require(((unit=="管米" and core is None) or (unit=="单线米" and _text(core)))
                and units.setdefault(spec, unit)==unit, "单位或芯号不一致")
        token = (eid.casefold(),(core or "").casefold(),m.get("pipe_index") if changes and m.get("manual") else None)
        require(token not in seen, "同一事件重复收录导管或导线芯")
        seen.add(token)
        e = events[eid]
        require(all(e[k]==m[k] for k in ("edge","device","circuit"))
                and m["kind"] in ("水平","竖向","高差","预留","短接"), "材料与空间事件不对应")
        require((m['kind']=='水平')==(e['kind'] in ('horizontal','gap')), '水平事件类别不符')
        if rid is not None:
            r = routes.get(rid)
            require(r and m["sheet"]==r["sheet"] and r["circuit"]==m["circuit"], "材料跨图、跨户或跨回路绑定")
            if e["kind"]=="gap":
                sides = e["basis"]["observed"]["parts"]
                require(len(sides)==2 and any(set(sides)=={g["a"],g["b"]} for g in r["gaps"]),
                        "留白材料不属于该线路")
                b=e["basis"]
                obs=b["observed"]
                g=next(g for g in r["gaps"] if set(sides)=={g["a"],g["b"]})
                require(b.get("restore",True) is True and b.get("cross_connect",False) is False
                        and obs.get("sheet",r["sheet"])==r["sheet"]
                        and not (set(obs.get("crossers",[])) & set(sides))
                        and (not g.get('cross') or obs.get('crossers')==[g['cross']])
                        and abs(_metres(m["m"])-_metres(g["m"])) < D("1e-10"),
                        "留白事件与原图范围或长度不符")
            else:
                require(e["edge"] in r["edges"], "材料未对应本线路实画段")
                if e['kind']=='horizontal':
                    seg=next(v for v in r['segments'] if v['edge']==e['edge'])
                    require(abs(_metres(m["m"])-_metres(seg["m"])) < D("1e-10"),
                            "水平事件与实画长度不符")
        else:
            require(e["kind"] not in ("horizontal","gap"), "水平材料缺少线路反查关系")
        if not h["mirror"]:
            # A change of terminal annotation does not create another horizontal interval.
            lateral = e["kind"] in ("horizontal","gap")
            edge = frozenset(e["basis"]["observed"]["parts"]) if e["kind"]=="gap" else m["edge"]
            # Editing may mint new event, pipe, core or split IDs. The same
            # original interval cannot supply two homes in a floor export.
            native = seg.get("source_edge", edge) if changes and e["kind"]=="horizontal" else edge
            claim = (s["frame"], tuple(s["parent"]), m["sheet"], native, m["kind"])
            require(owners.setdefault(claim, h["uid"]) == h["uid"], "跨户原线重复占用")
            location = (s["frame"], tuple(s["parent"]), m["sheet"], edge, m["kind"],
                        None if lateral else m["device"], core,
                        (eid,m.get("pipe_index")) if changes and m.get("manual") else None)
            require(location not in occupied, "原户材料存在重复占用，请先复核共管")
            occupied.add(location)
        rows[eid].append({k:v for k,v in m.items() if k!="route"})
        amounts[spec] += _metres(m["m"])
    require(set(rows)==set(events), "空间事件与材料数量不符")
    from power_network import _stock
    stocks = {c['code']:_stock(c) for c in h['circuits']}
    scope_key = key_of(s)
    for eid, e in events.items():
        stock = stocks.get(e['circuit'])
        if not changes and stock and e['kind'] in ('horizontal','gap'):
            # Retain local specifications. Circuit review handles competing
            # specs separately, but a missing or duplicated conductor loses quantity.
            require(len(rows[eid]) == stock['pipes'] + stock['cores']
                    and {m['core'] for m in rows[eid]} == {None,'L','N','PE'},
                    '图示插座段的导管或逐芯明细与系统行不符')
        require(e["scope"]==scope_key and e["material"]==key_of(rows[eid]),
                "材料账或空间来源改变，请重算")
        design = e["design"]
        if design:
            require(design["edge"]==e["edge"] and all(design["kind"]==m["kind"] and
                    _metres(design["m"])==D(m["m"]) for m in rows[eid]), "事件设计长度不符")
    require(amounts=={k:_metres(v) for k,v in h["totals"].items()}, "分户材料汇总与底账不符")


def _segment_source(line,seg):
    require(line is not None and line["local"]==seg["local"] and line["id"]==seg["id"]
        and line["contacts"]==seg["contacts"] and D(str(line["length"]))==D(seg["m"]),
            "原图与线路的来源、位置或长度不一致")


def _validate_prior(h, changes):
    from manual_quantity import recheck
    original={**h,**h["prior"],"adjustments":[a for a in h['adjustments'] if id(a) not in set(map(id,changes))]}
    original.pop('prior')
    original.pop('device_edits',None)
    original.pop('mount_rules',None)
    _validate([original])
    recheck(h)


def _validate(homes):
    require(type(homes) is list and homes, "请选择需要核对的住户")
    root = None
    instances, uids, ids, origins, occupied, equipment = set(),set(),set(),set(),set(),set()
    units, owners = {}, {}
    for h in homes:
        from manual_quantity import journal
        changes=list(journal(h.get('adjustments',[])))
        if changes:
            _validate_prior(h, changes)
        else:
            require('device_edits' not in h and 'mount_rules' not in h,'设备位置或安装设置缺少来源')
            require(not any(m.get('manual') for m in h['materials']) and not any(e.get('manual') for e in h['events'])
                    and not any(r.get(k) for r in h['routes'] for k in
                                ('drawn','links','members','parent_route','junctions','original_members')),
                    '人工数量或接续关系无来源')
        s = h["scope"]
        require(h["state"] == "隔离条件分量" and h["revision"] == "residential-delivery-v2"
                and h["aggregatable"] is False and all(h[k] is None for k in LIMITS),
                "仅可核对当前版隔离条件分量，禁止签量")
        require(type(h["mirror"]) is bool and _text(h["instance"]) and _text(h["uid"])
                and h["instance"] not in instances and h["uid"] not in uids, "住户身份重复或缺失")
        instances.add(h["instance"])
        uids.add(h["uid"])
        who = tuple(s[k] for k in ("project","building","floor","revision","snapshot"))
        require(all(map(_text,who)) and (root is None or root == who) and s["unit"] == "mm"
                and all(_text(s[k]) for k in ("frame","sheet","dwelling","panel","panel_ref")),
                "请核对同一工程、图版、楼层、单位和配电箱")
        root = who
        if not h["mirror"]:
            require(s["dwelling"] not in origins, "同一原户不得重复汇总")
            origins.add(s["dwelling"])
        from editor_topology import check_native,check_gap,source_stamp,connected_codes,check_event_native
        drawing = h["drawing"]
        bound=bool(s.get('dxf') or h.get('editing_sources') or changes or any(
                  seg.get('id') for r in h['routes'] for seg in r['segments']))
        views={v['sheet']:v for v in drawing['views']}
        for v in drawing['views']:
            require(all(v.get(k,s[k])==s[k] for k in (
                'project','building','floor','snapshot','revision','unit')) and
                (not s.get('dxf') or v.get('dxf',s['dxf'])==s['dxf']), '图幅版本或单位冲突')
        if bound:
            from review_routes import identity
            require(all(c.get('uid')==identity(h['uid'],s['panel_ref'],c['code'])
                        for c in h['circuits']), '回路身份与本户箱号不符')
            require(h['uid']==key_of([s,h['mirror']]),'住户编号与当前图版或镜像身份不一致')
            if not changes:
                check_event_native(h)
                notes=defaultdict(list)
                for a in h.get('adjustments',[]):
                    if a.get('op')=='note':notes[a['id']].append(a)
                for r in h['routes']:
                    edits=notes.pop(r['id'],[])
                    require(r.get('tags',[])==[a['status'] for a in edits] and
                            r.get('remark','')==' ｜ '.join(a['status']+' · '+a['reason'] for a in edits),
                            '线路备注或暂缓状态与原始操作不符')
                require(not notes,'存在无归属的线路备注')
            require(s['sheet'] in views and len(views)==len(drawing['views'])
                    and views[s['sheet']]['frame']==s['frame']
                    and h.get('editing_sources')==source_stamp(h),'原图视图、端点或来源版本已变化')
            connected_codes(h)
            from editor_levels import check_ends
            check_ends(h)
        require(not drawing["views"] or
                (drawing["snapshot"]==s["snapshot"] and drawing["dxf"]==s["dxf"]),
                "底图快照与当前图版不一致")
        sources = {(v["sheet"],l["edge"]):l for v in drawing["views"] for l in v["lines"]}
        require(len(sources)==sum(len(v['lines']) for v in views.values()),
                '重复的图线身份')
        routes, assigned = {}, set()
        for r in h["routes"]:
            rid = r["id"]
            require(_text(rid) and rid not in ids and _text(r["name"])
                    and _text(r["sheet"]), "线路编号重复或缺失")
            ids.add(rid)
            routes[rid] = r
            edges = [v["edge"] for v in r["segments"]]
            require(edges and sorted(edges)==sorted(r["edges"]) and len(set(edges))==len(edges),
                    "线路实画段重复或丢失")
            gaps = {frozenset([g["a"],g["b"]]) for g in r["gaps"]}
            require(len(gaps)==len(r["gaps"]) and all(len(p)==2 and p<=set(edges) for p in gaps),
                    "留白缺少两侧实画段或重复")
            if bound and not r.get('drawn'):
                original_edges={x['edge']:x.get('source_edge',x['edge']) for x in r['segments']}
                for gap in r['gaps']:
                    check_gap(views[r['sheet']],dict(gap,a=original_edges[gap['a']],b=original_edges[gap['b']]))
            for seg in r["segments"]:
                source = r["sheet"],seg["edge"]
                require(source not in assigned, "同一图线重复分配")
                assigned.add(source)
                if drawing["views"] and not r.get("drawn"):
                    if seg.get('moved'):
                        from device_move import source_line
                        line=source_line(h,r,seg,sources,changes)
                    elif 'interval_id' in seg:
                        # recheck() already replayed this exact cut against the uncut original
                        # and compared the complete working ledger, including both children.
                        line=sources.get((r["sheet"],seg["source_edge"]))
                        require(changes and line and line["id"]==seg["id"] and (r.get("parent_route") or r.get("members")),
                                "拆分区间与原图身份不符")
                    else:
                        line = sources.get(source)
                        _segment_source(line,seg)
                    check_native(line,views[r["sheet"]])
                require(len(seg["local"])>=2 and all(len(p)>=2 and all(math.isfinite(x) for x in p[:2])
                        for p in seg["local"]), "图线定位缺失")
            if r["m"] is not None:
                total = sum(_metres(v["m"]) for v in r["segments"]+r["gaps"])
                require(total == _metres(r["m"]), "连续水平长度与实画及留白不符")
        _validate_materials(h,routes,changes,occupied,units,owners)
        own = set()
        for d in h["equipment"]:
            key = d["sheet"], d["id"]
            boundary = d["area"]=="boundary"
            require(d['conditional'] is None or d['area']==s['layout'], '已计件设备不属于本户')
            require(not boundary or (d["conditional"] is None and d["pending"]==1),
                    "待核户界设备不得计件")
            require(key not in own and (h["mirror"] or boundary or key not in equipment), "设备图元重复计件")
            own.add(key)
            if not h["mirror"] and not boundary:
                equipment.add(key)
            approved = ((d["decision"]=="原独立审核" and d["extra"] is None) or
                        (d["extra"]==1 and d["diagram"]==1 and d["reviewable"] is True))
            require(d["conditional"] is None or (type(d["conditional"])==int and d["conditional"]==1
                    and approved and d["pending"] is None), "未审核设备计件")


def _json(obj):
    return json.dumps(obj,ensure_ascii=False,allow_nan=False,separators=(",",":"))


def _sheet(book, name, title, tip, headers, widths=None):
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    from openpyxl.utils import get_column_letter as letter
    ws = book.create_sheet(name)
    ws.sheet_view.showGridLines = False
    ws.freeze_panes = "D7"
    ws.column_dimensions["A"].width = 2
    ws["B2"], ws["B3"], ws["B5"] = title, name, tip
    for key in ("B2","B3","B5"):
        ws[key].data_type = "s"
        ws[key].font = Font(name="Microsoft YaHei",size=14 if key=="B2" else 10,
                            color="163B52" if key!="B5" else "795019", bold=key=="B2")
    ws.row_dimensions[2].height = 27
    ws.row_dimensions[5].height = 21
    ws.row_dimensions[6].height = 32
    for i in (1,3,4):
        ws.row_dimensions[i].height = 16 if i==3 else 6
    for i,label in enumerate(headers.split(),2):
        cell = ws.cell(6,i,label)
        cell.font = Font(name="Microsoft YaHei",size=10,bold=True,color="FFFFFF")
        cell.fill = PatternFill("solid",fgColor="185C69")
        cell.alignment = Alignment(horizontal="center",vertical="center",wrap_text=True)
        ws.cell(2,i).border = Border(bottom=Side(style="thin",color="A2CFCA"))
        ws.column_dimensions[letter(i)].width = (widths or {}).get(label,max(16,2*len(label)+5))
    ws.sheet_properties.outlinePr.summaryBelow = False
    return ws


class Formula(str):
    """Only renderer-owned expressions may be interpreted as Excel formulas."""


@lru_cache(maxsize=32)
def _style(child,editing,linked,numeric,odd):
    from openpyxl.styles import Font, Alignment, PatternFill
    font = Font(name="Microsoft YaHei",size=10,underline="single" if linked else None,
                color="0758BB" if linked or editing else "405B69" if child else "173242")
    fill = PatternFill("solid",fgColor="FFF0B8" if editing else "F2F5F7"
                       if child else "EAF6F4" if odd else "FFFFFF")
    return font,fill,Alignment(horizontal="right" if numeric else "left",vertical="center",wrap_text=True)


def _row(ws, values, *, child=False, edit=(), links=()):
    from openpyxl.worksheet.hyperlink import Hyperlink
    i = len(ws.row_dimensions)+1
    require(len(values)==len(ws.column_dimensions)-1,"计算书列数错误")
    height = 23
    for col, value in enumerate(values,2):
        if child and value is None:
            continue
        cell = ws.cell(i,col)
        if isinstance(value,(list,dict)):
            value = _json(value)
        if isinstance(value,str):
            require(len(value)<=32767,"文本过长，请缩短备注")
        cell.value = value
        if type(value) is str:
            cell.data_type = "s"
            width = ws.column_dimensions[cell.column_letter].width
            count = sum(2 if ord(c)>127 else 1 for c in value)
            height = max(height,min(110,16*math.ceil(count/(width-3))+4))
        numeric = isinstance(value,(D,Formula,float,int)) or (col==6 and col in edit)
        if isinstance(value,(D,Formula,float)) or (col==6 and col in edit):
            cell.number_format = RATE
        link = col in links and value
        if link:
            cell.hyperlink = Hyperlink(ref=cell.coordinate,target=MAP,location=quote(value,safe=""))
        cell.font,cell.fill,cell.alignment = _style(child,col in edit,bool(link),numeric,i%2)
    ws.row_dimensions[i].height = height
    if child:
        ws.row_dimensions[i].outlineLevel = 1
        ws.row_dimensions[i].hidden = True
    return i


def _save(book,decimals=6):
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter as letter
    for ws in book:
        if decimals!=6:
            suffix='.'+'0'*decimals if decimals else ''
            for row in ws.iter_rows(min_row=7):
                for cell in row:
                    if cell.number_format==RATE:
                        cell.number_format=RATE.replace('.000000',suffix)
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.orientation = "landscape"
        ws.page_setup.paperSize = ws.PAPERSIZE_A3 if ws.max_column>10 else ws.PAPERSIZE_A4
        # Preserve the household and route on each panel of the wide calculation book.
        ws.page_setup.fitToWidth = 3 if ws.max_column>29 else 2 if ws.max_column>17 else 1
        if ws.page_setup.fitToWidth>1:
            ws.print_title_cols = 'B:D' if ws.title=='逐线路计算书' else 'B:C'
        ws.page_setup.pageOrder = 'overThenDown'
        ws.oddFooter.center.text = "住宅强电核量   &A  ·  第 &P 页，共 &N 页"
        ws.oddFooter.right.text = "仅供预算核对"
        ws.page_setup.fitToHeight = 0
        ws.print_title_rows = "1:6"
        ws.print_area = f"B2:{letter(ws.max_column)}{ws.max_row}"
        if ws.title!="逐线路计算书" and ws.max_row>6:
            ws.auto_filter.ref = f"B6:{letter(ws.max_column)}{ws.max_row}"
    book.calculation.fullCalcOnLoad = True
    stream = BytesIO()
    book.save(stream)
    stream.seek(0)
    with ZipFile(stream) as z:
        require(z.testzip() is None,"计算书写入不完整")
    reopened = load_workbook(stream,read_only=True)
    try:
        require(book.sheetnames==reopened.sheetnames and all(ws.max_row==reopened[ws.title].max_row
                for ws in book), "计算书重新打开失败")
    finally:
        reopened.close()
    return stream.getvalue()


def _material_summary(book, homes, title):
    from openpyxl import Workbook
    from openpyxl.worksheet.datavalidation import DataValidation
    tip = "仅列原户已核条件分量。镜像单列于分户页。空白待核，不作正式工程量或采购量。"
    widths = {"材料规格":26,"原精度":46,"稳定线路ID":32,"事件ID":38,"依据":40}
    summary = _sheet(book,"整层算量汇总",title,tip,"材料规格 单位 范围 条件量 事件明细数 原精度",widths)
    by_home = _sheet(book,"分户对量",title,"镜像参考独立列示。设备件数请见设备计件页。",
                     "户号 材料规格 单位 条件量 口径 原精度",widths)
    panel = _sheet(book,"配电箱汇总",title,"每户对应本次核验的配电箱。未测回路与完整回路分开审核。",
                   "户号 配电箱 材料规格 单位 条件量 口径",widths)
    circuits = _sheet(book,"逐回路工程量",title,"同一回路按材料与单位分列。空白表示尚无对应数量。",
                      "户号 配电箱 空开回路 用途 材料规格 单位 条件量 系统图 计量状态 口径",widths|{"用途":30,"计量状态":24})
    pipe = _sheet(book,"导管材料汇总",title,tip,"材料规格 单位 条件量 事件明细数 原精度",widths)
    wire = _sheet(book,"导线材料汇总",title,tip,"材料规格 单位 条件量 事件明细数 原精度",widths)
    events = _sheet(book,"材料事件",title,"可按户号、规格或线路筛选。点击稳定线路ID核图。短接等未绑定事件以原始依据为准。",
                    "户号 配电箱 空开回路 材料规格 单位 数量 分项 芯号 稳定线路ID 来源编号 图号 设备 事件ID 依据 原精度 层组 户组 回路组 口径 来源事件ID",widths)
    pages = []
    standalone = Workbook()
    standalone.remove(standalone.active)
    for wb in (book,standalone):
        pages.append(_sheet(wb,"人工对量模板",title,"黄色栏填写人工实核数量及说明。差异按人工量减条件量计算。空白不作零。",
                            "户号 材料规格 单位 条件量 人工量 差异 差异说明 口径",widths|{"差异说明":36}))
    grouped = [defaultdict(list) for _ in range(3)]
    keys = [{},{},{}]
    for h in homes:
        name, box = h["instance"],h["scope"]["panel"]
        for m in h["materials"]:
            ids = []
            for j,key in enumerate([(h["mirror"],m["spec"],m["unit"]),
                                    (name,m["spec"],m["unit"]),
                                    (name,m["circuit"],m["spec"],m["unit"])]):
                grouped[j][key].append(D(m["m"]))
                ids.append(keys[j].setdefault(key,len(keys[j])+1))
            _row(events,[name,box,m["circuit"],m["spec"],m["unit"],D(m["m"]),m["kind"],m["core"],
                         m["route"],m["edge"],m["sheet"],m["device"],h["event_instances"][m["event"]],m["rule"],m["m"],
                         *ids,_label(h),m["event"]],links=(10,))
    last = events.max_row
    def amount(j,key):
        col = "QRS"[j]
        return Formula(f"=SUMIF('材料事件'!${col}$7:${col}${last},{keys[j][key]},'材料事件'!$G$7:$G${last})")
    for key, values in grouped[0].items():
        mirror, spec, unit = key
        if not mirror:
            tail = [amount(0,key),len(values),format(sum(values),"f")]
            _row(summary,[spec,unit,"原户条件量",*tail])
            _row(pipe if unit=="管米" else wire,[spec,unit,*tail])
    if not any(not h["mirror"] for h in homes):
        summary["B5"] = "本包仅含镜像参考，未汇入原户。查看分户对量及材料事件。"
    for h in homes:
        name, box = h["instance"],h["scope"]["panel"]
        for key, values in grouped[1].items():
            if key[0]!=name:
                continue
            _, spec, unit = key
            qty = amount(1,key)
            _row(by_home,[name,spec,unit,qty,_label(h),format(sum(values),"f")])
            _row(panel,[name,box,spec,unit,qty,_label(h)])
            for page in pages:
                i = page.max_row+1
                diff = Formula(f'=IF(F{i}="","",IF(COUNT(F{i})=1,F{i}-E{i},"请填数值"))')
                _row(page,[name,spec,unit,qty if page.parent is book else sum(values),None,diff,None,_label(h)],edit=(6,8))
        system = {c["code"]:c for c in h["circuits"]}
        codes = list(dict.fromkeys([*system,*(m["circuit"] for m in h["materials"])]))
        for code in codes:
            c = system.get(code,{})
            details = [[k[2],k[3],amount(2,k)] for k in grouped[2] if k[:2]==(name,code)]
            for line in details or [[None,None,None]]:
                _row(circuits,[name,box,code,c.get("purpose"),*line,c.get("sheet"),
                               "已计独立分量" if details else "未计量，待核",_label(h)])
    for page in pages:
        dv = DataValidation(type="decimal",operator="greaterThanOrEqual",formula1="0",
                            allow_blank=True,showErrorMessage=True,error="请输入非负数")
        page.add_data_validation(dv)
        if page.max_row>=7:dv.add(f"F7:F{page.max_row}")
    return standalone


def _label(home):
    return "镜像参考" if home["mirror"] else "原户条件量"


def multiplicity(rows):
    counts=defaultdict(int)
    for m in rows:
        if m['unit']=='管米':counts[m['event']]+=1
    return next(iter(counts.values())) if len(set(counts.values()))==1 else '分段见明细'


def _routes(book, homes, title, models):
    widths = {"户号":23,"线路名称":42,"稳定线路ID":34,"备注":32,"来源编号":28,"计量状态":24,
              "依据或算式":46,"原精度":40,"事件ID":34,"起点":26,"终点":26}
    ws = _sheet(book,"逐线路计算书",title,"左侧加号可展开。主行仅列已核材料，空白待核。按线路排序请用线路索引。点击稳定线路ID核图。",
        "户号 线路短号 线路名称 层级 空开回路 水平实画长度(m) 避让留白补长(m) 连续水平长度(m) 竖向长度(m) 高差(m) "
        "端部预留(单线米) 导管规格 导管倍数 导管数量(管米) 导线规格 根数 单线米 敷设方式 计量状态 稳定线路ID "
        "图号 来源编号 起点 终点 楼栋 楼层 配电箱 备注 依据或算式 明细值 单位 芯号 事件ID 原精度 设备 已计水平(m) 已计留白(m)",widths)
    flat = _sheet(book,"线路索引",title,"本页可独立排序。按稳定线路ID查找原始材料及离线图。每条线路仅占一行。",
        "户号 空开回路 线路短号 线路名称 稳定线路ID 图号 来源编号 连续水平长度(m) 导管数量(管米) 单线米 计量状态 备注 口径 已计水平(m) 已计留白(m)",widths)
    index = {}
    for h in homes:
        s = h["scope"]
        event_methods={p['event']:p['method'] for p in models[h['uid']]['budget_paths']}
        gap_events={e["id"] for e in h["events"] if e["kind"]=="gap"}
        maps = defaultdict(list)
        for m in h["materials"]:
            maps[m["route"]].append(m)
        for r in h["routes"]:
            rid = r["id"]
            legs, gaps = r["segments"], r["gaps"]
            order={edge:i for i,edge in enumerate(r['edges'])}
            rows = sorted(maps[rid],key=lambda m:(order.get(m['edge'],len(order)),m['event'],m['spec']))
            edge_methods=defaultdict(set)
            for m in rows:
                if m['kind']=='水平':
                    edge_methods[m['edge']].add(event_methods[m['event']])
            main_method=method_summary(v for values in edge_methods.values() for v in values) if edge_methods else r['method']
            def edge_method(edge):
                return method_summary(edge_methods[edge])
            horizontal_events={m['event']:D(m['m']) for m in rows if m['kind']=='水平'}
            admitted=sum(horizontal_events.values()) if horizontal_events else None
            restored=sum(v for k,v in horizontal_events.items() if k in gap_events) or None
            def subtotal(unit,kind=None):
                group = [m for m in rows if m["unit"]==unit and (not kind or m["kind"]==kind)]
                if kind in ("竖向","高差"):
                    group = list({m["event"]:m for m in group}.values())
                values = [D(m["m"]) for m in group]
                return sum(values) if values else None
            def specs(unit):
                return "、".join(dict.fromkeys(m["spec"] for m in rows if m["unit"]==unit)) or None
            pipe, wire = subtotal("管米"),subtotal("单线米")
            bundles = defaultdict(set)
            for m in rows:
                if m["unit"]=="单线米" and m["kind"]!="预留":
                    bundles[m["event"]].add(m["core"])
            count = sorted({len(v) for v in bundles.values()})
            cores = count[0] if len(count)==1 else "分段见明细" if count else None
            horizontal = D(r["m"]) if r["m"] is not None else None
            drawn = sum(D(v["m"]) for v in legs) if all(v["m"] is not None for v in legs) else None
            gap = sum((D(v["m"]) for v in gaps),D(0)) if horizontal is not None else None
            head = [h["instance"],r["number"],r["name"]]
            origin = "、".join(r["edges"])
            tail = [rid,r["sheet"],origin,r["start"],r["end"],s["building"],s["floor"],s["panel"] if r["circuit"] else None]
            from editor_levels import deferred
            status=r["state"]+(" · 暂缓核对，已有量保留" if deferred(r) else "")
            ix = _row(ws,[*head,"线路",r["circuit"],drawn,gap,horizontal,subtotal("管米","竖向"),
                      subtotal("管米","高差"),subtotal("单线米","预留"),specs("管米"),multiplicity(rows) if pipe else None,
                      pipe,specs("单线米"),cores,wire,main_method,status,*tail,r["remark"],
                      "实画 + 避让留白为图示范围。已计水平按独立事件去重，含已计留白。管米、单线米按材料事件合计。",None,None,None,None,r["m"],None,admitted,restored],links=(21,))
            ws.row_dimensions[ix].collapsed = True
            index[rid] = ix
            _row(flat,[h["instance"],r["circuit"],r["number"],r["name"],rid,r["sheet"],origin,
                       horizontal,pipe,wire,status,r["remark"],_label(h),admitted,restored],links=(6,))
            for v in legs+gaps:
                edge = v["edge"] if "edge" in v else f'{v["a"]} / {v["b"]}'
                name = "实画" if "edge" in v else "避让留白"
                _row(ws,[*head,name,r["circuit"],*([None]*12),edge_method(edge),r["state"],rid,r["sheet"],
                          edge,*tail[3:],None,"水平长度组成，不重复汇总",
                          D(v["m"]) if v["m"] is not None else None,"m",None,None,v["m"],None,None,None],
                          child=True,links=(21,))
                if "a" in v and horizontal is not None:
                    interval = sum(D(x["m"]) for x in legs if x["edge"] in (v["a"],v["b"])) + D(v["m"])
                    _row(ws,[*head,"区间小计",r["circuit"],*([None]*12),main_method,r["state"],rid,r["sheet"],
                             edge,*tail[3:],None,"两侧实画 + 此处留白，不重复汇总",
                             interval,"m",None,None,format(interval,"f"),None,None,None],child=True,links=(21,))
            for m in rows:
                tube = m["unit"]=="管米"
                _row(ws,[*head,m["kind"],m["circuit"],*([None]*6),m["spec"] if tube else None,
                         1 if tube else None,None,None if tube else m["spec"],None if tube else 1,None,
                         event_methods[m["event"]],_label(h),rid,m["sheet"],m["edge"],*tail[3:],None,
                         m["rule"]+"，按本事件逐管或逐芯计一次",D(m["m"]),m["unit"],m["core"],
                         h["event_instances"][m["event"]],m["m"],m["device"],None,None],child=True,links=(21,))
    return index


def _evidence(book,homes,title):
    from editor_levels import installation
    pieces = _sheet(book,"设备计件",title,"按当前版本独立核验的设备列件，未确认或暂缓项留空。跨图别名不另计。",
                    "户号 设备序号 设备名称 型号 房间 已计(件) 待核(件) 依据 图号 来源编号 口径 采用高度(m) 基点 基准 安装来源 原文",
                    {"设备名称":34,"依据":42})
    boxes = _sheet(book,"暗盒及其他材料",title,"独立复核配套关系，不按设备或交叉数量推定暗盒。空白待核。",
                   "户号 设备序号 设备名称 暗盒 接线盒 面板 图号 来源编号 依据 口径",{"设备名称":34,"依据":42})
    issues = _sheet(book,"待核工程问题",title,"采纳记录与待核问题按状态分列。问题说明不启动计量。",
                    "户号 回路或类别 对象 问题 状态 影响 图号 依据 其他方案",{"问题":52,"影响":44,"依据":40,"其他方案":36})
    operations = _sheet(book,"人工调整记录",title,"比较草稿不计量。已确认人工量进入材料事件，完整决定见保存版本。",
                        "户号 类型 顺序 操作 名称 原因 回路 导管规格 导线规格 根数 敷设方式 推演长度(m) 推演单线米 对象ID 口径",
                        {"操作":24,"名称":36,"原因":48,"对象ID":40})
    dup = _sheet(book,"排重记录",title,"以住户实例、来源、事件和芯号检查材料。设备按本户独立计件对象核对。",
                 "户号 计入原户汇总 空间事件数 材料明细数 设备记录数 跨图别名数 口径",{"户号":27})
    source = _sheet(book,"原始依据",title,"原图按版本、图框和来源定位。线路空间索引保留事件与原始路径。",
                    "户号 工程 楼栋 楼层 版本 配电箱 图号 图框 原始单位 实例ID 快照 资料摘要 口径",{"实例ID":40,"快照":44,"资料摘要":44})
    changes = _sheet(book,"版本差异",title,"接续前后对照取原报告。当前条件量含后续独立分量。无比较来源时留空。",
                     "户号 规格 单位 接续前 接续后 接续差额 当前条件量 后续差额 口径 本轮基线 本轮增量",{"规格":30})
    for h in homes:
        n, s = h["instance"], h["scope"]
        _row(source,[n,s["project"],s["building"],s["floor"],s["revision"],s["panel"],s["sheet"],
                     s["frame"],s["unit"],h["uid"],s["snapshot"],s.get("dxf"),_label(h)])
        _row(dup,[n,"否" if h["mirror"] else "是",len(h["events"]),len(h["materials"]),
                  len(h["equipment"]),sum(len(d["aliases"]) for d in h["equipment"]),_label(h)])
        for d in h["equipment"]:
            head = [n,d["no"],d.get("name") or d["category"]]
            mount=installation(h,d)
            _row(pieces,[*head,d["model"],d["room"],d["conditional"],d["pending"],
                         d["decision"],d["sheet"],d["id"],_label(h),mount.get("height_m"),mount.get("point"),
                         mount.get("datum"),mount.get("source"),d.get("mount")])
            _row(boxes,[*head,d["box"],d["junction"],d["panel"],d["sheet"],d["id"],d["decision"],_label(h)])
        for i in h["issues"]:
            _row(issues,[n,i["code"],i["object"],i["issue"],i["status"],i["effect"],
                         i.get("location"),i.get("reason"),i.get("alternatives")])
        for name, key in (("人工调整","adjustments"),("比较草稿","simulation")):
            for num, op in enumerate(h[key],1):
                label = {"device_move":"设备位置调整","mount_rule":"调整安装设置","end_cancel":"取消竖向端",
                         "end_restore":"恢复竖向端","independent_rise":"独立升降","selected_material":"框选改水平",
                         "power_group":"按回路确认计量","resolve_rise":"定位原有升降或改为设备端",
                         "merge":"合并线路","unmerge":"取消合并","connect":"接续或分支","disconnect":"解除接续",
                         "split":"拆分线路","circuit":"变更所属回路","reshape":"补画改线","terminal":"确认设备端",
                         "height":"仅调整本端高度","batch_height":"批量调整端部高度","device":"设备修改","note":"线路备注","apply":"应用支路","simulate":"局部试算",
                         "draft":"未定价草稿","sketch":"手绘草案","delete":"撤回草案","manual":"人工补画" if "points" in op else "人工修改","batch_material":"水平批改","remove_quantity":"不计工程量","restore_line":"恢复原值"}.get(op.get("op"),"待核")
                _row(operations,[n,name,num,op.get("status",label),op.get("name"),op.get("reason"),
                                 op.get("code"),op.get("pipe"),op.get("wire"),op.get("cores"),op.get("method"),
                                 D(op["m"]) if "m" in op else None,D(op["wire_m"]) if "wire_m" in op else None,
                                 op.get("id") or op.get("ids"),_label(h)])
        for spec in sorted(h['base'].keys()|h['totals'].keys()|h.get('difference',{}).keys()):
            value=h['totals'].get(spec,'0')
            prior = h.get("changes") or {}
            unit = next((m["unit"] for m in h["materials"]+h.get("prior",{}).get("materials",[]) if m["spec"]==spec),None)
            pre, post = (prior.get(k,{}).get(spec) for k in ("before","after"))
            base = h["base"].get(spec)
            i = changes.max_row+1
            _row(changes,[n,spec,unit,D(pre) if pre else None,D(post) if post else None,
                          Formula(f"=F{i}-E{i}") if pre and post else None,D(value),
                          Formula(f"=H{i}-F{i}") if post else None,_label(h),D(base) if base else None,
                          Formula(f"=H{i}-K{i}") if base else None])


def _paths(book,homes,title,models):
    from editor_levels import vertical
    widths={"稳定线路ID":36,"事件ID":36,"来源编号":32,"依据":44,"原精度":42}
    levels=_sheet(book,"竖向与升降",title,"每个已计几何事件一行。正负仅表示高程方向，长度取绝对值。空白为未取得。到口标高和实际管轴仍待核。",
        "户号 回路 稳定线路ID 来源编号 设备 端序 分项 起始标高(m) 终止标高(m) 带向高差(m) 竖向长度(m) 端部基点高度(m) 完成面(m) 结构板顶(m) 依据 事件ID 口径 沿段定位(m) 端口方向 预算路径参照(m) 设备安装高(m) 实际计量高度(m) 高度来源 人工调整状态 基点 参照面 板顶来源 完成面来源 独立依据 预算接线偏移(m)",widths)
    parts=_sheet(book,"分段材料",title,"按事件、规格及单位列示，几何长度乘以该规格管数或芯数。预留按芯单列。勿与汇总页重复相加。",
        "户号 回路 稳定线路ID 来源编号 分项 材料规格 单位 长度(m) 倍数 条件量 原精度 事件ID 依据 口径 敷设方式 图号 设备",widths)
    links=_sheet(book,"线路接续",title,"仅核量关系。设备内部间距不补长，原分段材料不合并计算。未取得物理接线及施工路径。",
        "户号 回路 稳定线路ID 操作 对应线路 位置 依据 口径",widths)
    info={}
    placements=None
    for h in homes:
        for d in models[h['uid']]['devices']:
            p=d['budget_placement']
            if not p:
                continue
            if placements is None:
                placements=_sheet(book,"设备试摆",title,
                    "图幅局部位置与含镜像回投分别列示。试摆不改原图、安装接口或已计数量。",
                    "户号 图号 设备来源 原X(mm) 原Y(mm) 试摆X(mm) 试摆Y(mm) 回投X(mm) 回投Y(mm) 房间 依据 口径",
                    {"户号":23,"依据":40})
            _row(placements,[h['instance'],p['sheet'],d['id'],*p['from_local_mm'],*p['to_local_mm'],
                             *p['view_mm'][:2],p.get('room'),p.get('reason') or p.get('basis'),'试摆参考，未改量'])
        events={e['id']:e for e in h['events']}
        paths={p['event']:p for p in models[h['uid']]['budget_paths']}
        groups=defaultdict(list)
        byroute=defaultdict(list)
        for m in h['materials']:
            groups[m['event'],m['spec'],m['unit'],m['m']].append(m)
            byroute[m['route']].append(m)
        for (eid,spec,unit,length),rows in groups.items():
            m=rows[0]
            value=D(length)*len(rows)
            i=parts.max_row+1
            _row(parts,[h['instance'],m['circuit'],m['route'],m['edge'],m['kind'],spec,unit,D(length),
                        len(rows),Formula(f'=I{i}*J{i}'),format(value,'f'),h['event_instances'][eid],
                        m['rule'],_label(h),paths[eid]['method'],m['sheet'],m['device']],links=(4,))
        info[h['uid']]={}
        for r in h['routes']:
            rid=r['id']
            start=[h['instance'],r['circuit'],rid]
            v=vertical(h,byroute[rid],events)
            info[h['uid']][rid]=v
            for p in v['parts']:
                inst=p.get('installation') or {}
                refs=inst.get('level_sources') or {}
                values=[D(p[k]) if p[k] is not None else None for k in
                        ('start_m','stop_m','signed_m','m','height_m','finish_m','reference_slab_m')]
                path=paths[p['event']]
                station=path['station_m']
                _row(levels,[*start,p['edge'],p['device'],p['end'],p['kind'],*values,p['source'],
                             h['event_instances'][p['event']],_label(h),D(station) if station else None,
                             p.get('direction') or (path['port'] or {}).get('direction'),
                             D(p['slab_m']) if p['height_m'] is not None else None,
                             D(p['device_height_m']) if p['device_height_m'] is not None else None,
                             D(p['measured_height_m']) if p['measured_height_m'] is not None else None,
                             p['height_source'] if p['device'] else None,
                             ('独立端覆盖' if p['override'] else '设备联动或原审核') if p['device'] else None,
                             inst.get('point'),inst.get('datum'),
                             refs.get('slab_m','本户') if p['device'] else None,
                             refs.get('finish_m','本户') if p['device'] else None,
                             (p['override'] or {}).get('reason'),D(p['offset_m']) if p['offset_m'] is not None else None],links=(4,))
            for l in r.get('links',[]):
                if l['origin']==rid:
                    _row(links,[*start,l['relation'],l['target'],l['ends'],l['reason'],_label(h)],links=(4,6))
            for j in r.get('junctions',[]):
                _row(links,[*start,'经设备核对',j['device'],j['ends'],'区间独立，设备内部不补长',_label(h)],links=(4,))
            if 'parent_route' in r:
                _row(links,[*start,'分自',r['parent_route'],r['edges'],r['remark'],_label(h)],links=(4,))
            for original in r.get('original_members',[]):
                _row(links,[*start,'合并自',original['id'],original['edges'],r['remark'],_label(h)],links=(4,))
    return info


def _circuit_review(book,homes,title,networks):
    widths={"稳定线路ID":40,"说明":48,"回路用途":25,"系统图空开":26,"住户":23,"设备":32,"出线依据":30}
    summary=_sheet(book,"回路核查",title,"已计实段与端部按图示范围核查。空白未取得，候选不汇总。工程量见逐回路工程量。",
        "住户 配电箱 回路 回路用途 系统图 系统图空开 已计实段 图示实段 已计端 图示端 已计留白 图示留白 图示覆盖 说明 口径",widths)
    lines=_sheet(book,"回路线路清册",title,"一行代表一种回路关系，竞争关系可重复出现。点击线路编号查看原图，候选不作工程量。",
        "住户 配电箱 回路 图号 线路短号 稳定线路ID 图示角色 回路关系 计量状态 来源编号 出线依据 说明 口径",widths)
    ports=_sheet(book,"设备端口",title,"按设备与线路查看图示关联。方向仅作核量提示，实际接口待核。已计竖向可在竖向与升降页反查。",
        "住户 配电箱 回路 设备 图号 来源编号 稳定线路ID 回路关系 图示方向 安装依据 已计竖向数 口径",widths)
    for h in homes:
        panel=h['scope']['panel']
        head=[h['instance'],panel]
        power=networks[h['uid']]
        checks={c['code']:c for c in power['circuits']}
        route_map={r['id']:r for r in h['routes']}
        listed=set()
        for c in h['circuits']:
            code=c['code']
            report=checks.get(code,{})
            counts=report.get('coverage',{})
            status='图示已覆盖' if counts.get('diagram_complete') else '仍待核'
            _row(summary,[*head,code,c.get('purpose'),c.get('sheet'),c.get('breaker'),
                 *(counts.get(k) for k in ('covered','segments','measured','ports','restored','gaps')),
                 status,'。'.join(report.get('issues',[])) or power.get('reason'),_label(h)])
            relation={}
            for item in report.get('routes',[]):
                rid=item['id']
                listed.add(rid)
                relation[rid]=item['relation']
                _row(lines,[*head,code,item['sheet'],item['number'],rid,item['role'],item['relation'],
                    item['state'],item['edges'],item['leaders'] or None,item['reason'],_label(h)],links=(7,))
            for d in report.get('devices',[]):
                for p in d['ports']:
                    rid=p['route']
                    _row(ports,[*head,code,d['name'],route_map[rid]['sheet'],d['device'],rid,relation[rid],
                         p.get('direction') or '待核',d.get('mount'),len(set(p['measured'])),_label(h)],links=(8,))
        for rid,r in route_map.items():
            if rid not in listed:
                _row(lines,[*head,r['circuit'],r['sheet'],r['number'],rid,None,'待核',r['state'],r['edges'],
                     None,r.get('remark') or '请核对原图和本户系统图',_label(h)],links=(7,))


def _build(homes,decimals):
    try:
        from openpyxl import Workbook
    except ImportError as exc:
        raise ValueError("缺少 Excel 导出组件 openpyxl，请恢复随程序提供的运行环境") from exc
    first = homes[0]["scope"]
    title = f'{first["project"]}  {first["building"]}  {first["floor"]}层  住宅强电条件分量 · {first["layout"] if len(homes)==1 else "原户合表"} · 选取 {len(homes)} 户，非全层签量'
    book = Workbook()
    book.remove(book.active)
    standalone = _material_summary(book,homes,title)
    overview=_sheet(book,'工程摘要',title,
        f'按当前版本重算，显示 {decimals} 位小数。稳定线路编号可粘贴至核图页。镜像不计入整层，空白待核。',
        '工程 楼栋 楼层 住户 配电箱 回路数 线路数 已计件数 材料明细数 图版 核量版本 口径',
        {'住户':24,'工程':26,'核量版本':36})
    for h in homes:
        s=h['scope']
        _row(overview,[s['project'],s['building'],s['floor'],h['instance'],s['panel'],
              len(h['circuits']),len(h['routes']),sum(d['conditional'] or 0 for d in h['equipment']),
              len(h['materials']),s['revision'],h.get('revision_id'),_label(h)])
    book.move_sheet(overview,offset=1-book.index(overview))
    from power_network import network
    networks={h['uid']:network(h) for h in homes}
    models={h['uid']:model(h) for h in homes}
    from device_move import move_sheet
    move_sheet(book,homes,title)
    _circuit_review(book,homes,title,networks)
    index = _routes(book,homes,title,models)
    _evidence(book,homes,title)
    verticals=_paths(book,homes,title,models)
    if any('prior' in h for h in homes):
        delta=_sheet(book,'人工修改差量',title,'同户人工修改相对已核底账的变化。洗衣机补入单看版本差异，镜像不计原户。','户号 规格 原条件米 修改后米 增减米 口径')
        for h in homes:
            for spec,diff in h.get('difference',{}).items():
                _row(delta,[h['instance'],spec,D(h['prior']['totals'].get(spec,0)),D(h['totals'].get(spec,0)),D(diff),_label(h)])
    info = dict(version="review-map-v1.4",**LIMITS,homes=[])
    from editor_levels import deferred
    graphics, backgrounds = [], {}
    for h in homes:
        record = {k:h[k] for k in ("uid","scope","instance","mirror","routes","materials","events","event_instances","totals")}
        if 'prior' in h:
            from manual_quantity import spatial
            record.update(manual_paths=list(spatial(h)),decisions=h['adjustments'],delta=h['difference'],
                          baseline=h['prior']['materials'],baseline_events=h['prior']['events'],basis_version=h.get('version'))
        record.update(levels=h.get("levels"),vertical_by_route=verticals[h["uid"]],
                      revision=h.get("revision_id"),basis_version=h.get("version"),
                      log=h.get("log",[]),edits=h.get("adjustments",[]),
                      fidelity="图示与条件路径 · 非实测管轴",simulation=h["simulation"],equipment=h["equipment"],circuits=h["circuits"],
                      frames=[],source_paths=[],physical_axis=None,physical_z=None,physical_port=None,
                      bend_radius=None,outer_diameter=None,cross_floor=None)
        record["excel_rows"] = {r["id"]:index[r["id"]] for r in h["routes"]}
        record.update(model=models[h['uid']],power=networks[h['uid']])
        info["homes"].append(record)
        sheets = {r["sheet"] for r in h["routes"]} | {d["sheet"] for d in h["equipment"]}
        sheets.update(d["budget_placement"]["sheet"] for d in h["equipment"] if d.get("budget_placement"))
        ids = {(r["sheet"],s.get("id")) for r in h["routes"] for s in r["segments"]}
        for v in h["drawing"]["views"]:
            if v["sheet"] in sheets:
                record["frames"].append({k:v.get(k) for k in ("sheet","frame","origin","scale","mirror")})
                record["source_paths"].extend(l for l in v["lines"] if (v["sheet"],l["id"]) in ids)
                content = {k:v.get(k) for k in ("strokes","texts","mirror")}
                require(backgrounds.setdefault(v["sheet"],content)==content, "同编号底图存在多个版本")
        graphics.append({k:record[k] for k in ("instance","routes","materials","mirror","excel_rows","vertical_by_route")})
        paths=record['model']['budget_paths']
        methods=defaultdict(set)
        for p in paths:
            if p['kind']=='水平':
                methods[p['route']].add(p['method'])
        graphics[-1].update(device_edits=h.get('device_edits',{}),held=[r['id'] for r in h['routes'] if deferred(r)],methods={p['event']:p['method'] for p in paths},
                            route_methods={k:method_summary(v) for k,v in methods.items()})
    page = HTML.replace("__DATA__",_json([graphics,backgrounds]).replace("<",r"\u003c"))
    from budget_space import snapshot
    return {BOOK:_save(book,decimals), MANUAL:_save(standalone,decimals), INDEX:_json(info).encode(),
            SPACE:_json(snapshot(homes,info)).encode(), MAP:page.encode()}


def export(dest:Path, homes:list[dict], *, decimals=6):
    """Only call inside the publisher's private staging transaction."""
    require(dest.is_dir() and not dest.is_symlink() and not any(dest.iterdir()), "导出目标必须为新建空目录")
    require(type(decimals) is int and 0<=decimals<=9,'显示精度须为 0 至 9 的整数')
    with localcontext() as ctx:
        ctx.prec = 500
        try:
            _validate(homes)
            files = _build(homes,decimals)
        except (KeyError,TypeError,IndexError,AttributeError,ArithmeticError) as exc:
            raise ValueError("核量视图不完整，请从当前资料重新计算") from exc
    bundle = BytesIO()
    with ZipFile(bundle,mode="w",compression=ZIP_DEFLATED) as z:
        for name,value in files.items():
            z.writestr(name,value)
    with ZipFile(bundle) as z:
        require(all(z.read(k)==v for k,v in files.items()),"核图包校验失败")
    files[ARCHIVE] = bundle.getvalue()
    for name,value in files.items():
        path = dest/name
        with path.open("xb") as f:
            f.write(value)
        require(path.read_bytes()==value,"写入不完整，请检查磁盘空间")


HTML = r"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>住宅强电离线核图</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#17394c;background:#f5f7f8;font:14px/1.55 "Microsoft YaHei",sans-serif}
header,.bar{display:flex;align-items:center;gap:12px;padding:12px 18px;flex-wrap:wrap}
header{background:#15374a;color:#fff}header strong{font-size:19px}header a{color:#adf1ed;margin-left:auto}
input,select,button{font:inherit;border:1px solid #bccfd6;padding:7px 10px;border-radius:5px;background:white;color:inherit;min-width:0}
button{cursor:pointer}button:hover,.on{background:#ddf3ed;color:#084c4b}input{flex:1;min-width:170px}
main{display:grid;grid-template-columns:minmax(185px,20vw) 1fr minmax(285px,29vw);height:calc(100vh - 136px);gap:8px;margin:0 10px}
aside,article,section{overflow:auto;background:white;border:1px solid #d2dfe3;border-radius:8px}
aside,article{padding:13px}aside button{display:block;width:100%;margin:5px 0;text-align:left;overflow-wrap:anywhere}
section{position:relative;overflow:hidden}svg{width:100%;height:100%;touch-action:none;user-select:none}
article{overflow-wrap:anywhere}h2{margin:2px 0 8px;font-size:18px}h3{margin:16px 0 4px;font-size:15px}
p{margin:7px 0}small{color:#58727d}code{display:block;padding:7px;background:#ecf5f4;user-select:all}
strong{font-variant-numeric:tabular-nums}#hint{position:absolute;bottom:10px;left:10px;background:#fffdf5db;padding:6px;pointer-events:none}
.entry{border-top:1px solid #d6e5e7;padding:7px 0}.entry b{color:#09665c}
article strong{display:block;font-size:17px;margin:8px 0;color:#005957}article button{margin:2px}
@media(max-width:880px){main{grid-template-columns:1fr;height:auto}aside{max-height:170px}section{height:56vh}}
</style>
<header><strong>住宅强电离线核图</strong>仅供条件分量复核<a href="强电计算书.xlsx">打开计算书</a></header>
<div class="bar"><select aria-label="住户" id="home"></select><input id="search" placeholder="粘贴稳定线路ID，或输入回路、图号、名称、来源编号">
<button id="find">定位</button><button id="fit">本图全览</button><button id="focusLine">放大所选</button>
<label><input type="checkbox" id="background" style="min-width:auto" checked>底图</label></div>
<main><aside id="list"></aside><section><svg id="map"></svg><div id="hint"></div></section><article id="details"></article></main>
<script type="application/json" id="source">__DATA__</script>
<script>
"use strict";
const $=id=>document.getElementById(id), [homes,backgrounds]=JSON.parse($("source").textContent), map=$("map");
let h=homes[0], chosen=null, view, box, drag=null;
const fmt=x=>x==null?"待核":Number(x).toFixed(6);
function add(parent,tag,value,cls=""){const e=document.createElement(tag);e.className=cls;e.textContent=value;parent.append(e);return e}
function svg(kind,attrs,text){const e=document.createElementNS("http://www.w3.org/2000/svg",kind);
for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);if(text!=null)e.textContent=text;map.append(e);return e}
const px=x=>h.mirror?(view?.mirror?.offset??0)-x:+x;
function paint(points,stroke,width,r){
const node=svg("polyline",{points:points.map(p=>px(p[0])+","+(-p[1])).join(" "),fill:"none",stroke,
"stroke-width":width,"vector-effect":"non-scaling-stroke","stroke-linecap":"butt","pointer-events":r?"stroke":"none"});
if(r){node.style.cursor="pointer";node.onclick=()=>choose(r);}}
function camera(){map.setAttribute("viewBox",box.join(" "))}
function fit(routes){
const points=routes.flatMap(r=>r.segments.flatMap(s=>s.local));
if(!points.length)return;
const xs=points.map(p=>px(p[0])),ys=points.map(p=>-p[1]), x=Math.min(...xs), y=Math.min(...ys);
const w=Math.max(...xs)-x,ht=Math.max(...ys)-y,m=Math.max(w,ht,100)*.17;
box=[x-m,y-m,w+2*m,ht+2*m];camera()}
function redraw(focus){
map.replaceChildren();
if(!chosen)return;
const routes=h.routes.filter(r=>r.sheet===chosen.sheet);
view=backgrounds[chosen.sheet];
if(view && $("background").checked){
for(const p of view.strokes||[])paint(p,"#c8d3d7",.8);
for(const [x,y,t,size,rotation] of view.texts||[])svg("text",{x:px(x),y:-y,fill:"#74858b","font-size":size||90,
transform:"rotate("+(h.mirror?rotation:-rotation)+" "+px(x)+" "+(-y)+")","pointer-events":"none"},t)}
for(const r of routes)for(const s of r.segments)paint(s.local,r===chosen?"#d14616":"#1c8281",r===chosen?4:2,r);
for(const r of routes)for(const s of r.segments)paint(s.local,"transparent",9,r);
for(const m of Object.values(h.device_edits||{}))if(m.sheet===chosen.sheet&&m.to_local_mm){
 const [x,y]=m.to_local_mm;svg('circle',{cx:px(x),cy:-y,r:60,fill:m.excluded?'#aaa':'#9f4bc8'});
 svg('text',{x:px(x)+75,y:-y,fill:'#612578','font-size':96},m.category+' · '+m.status)}
$("hint").textContent=chosen.sheet+"  "+(h.mirror?"镜像参考  ":"")+
(view?.strokes?.length?"采集图形":"局部线路示意")+"  滚轮缩放，拖动平移";
if(focus)fit([chosen])}
function choose(r){
chosen=r;redraw(true);const d=$("details");d.replaceChildren();if(!r)return;
for(const b of $("list").querySelectorAll("button")){b.classList.toggle("on",b.dataset.id===r.id);
if(b.dataset.id===r.id)b.scrollIntoView({block:"nearest"})}
d.scrollTop=0;
add(d,"h2",r.name);add(d,"p",h.instance+"  "+(r.circuit||"回路待核")+"  "+r.state);
add(d,"code",r.id);add(d,"small","逐线路计算书  原导出第 "+h.excel_rows[r.id]+" 行");
const back=add(d,"a","在计算书中核对第 "+h.excel_rows[r.id]+" 行");
back.href="强电计算书.xlsx#'逐线路计算书'!B"+h.excel_rows[r.id];
add(d,"p","敷设方式  "+(h.route_methods[r.id]||r.method||"待核"));
add(d,"p",(r.start||"待核")+" 至 "+(r.end||"待核"));
add(d,"strong","连续水平 "+fmt(r.m)+" m");if(h.held.includes(r.id))add(d,"p","暂缓核对 · 已计量保留");if(r.remark)add(d,"p",r.remark);
for(const s of r.segments){const b=add(d,"button","实画 "+s.edge+"  "+fmt(s.m)+" m");b.onclick=()=>fit([{segments:[s]}]);}
for(const g of r.gaps){
const legs=r.segments.filter(s=>s.edge===g.a||s.edge===g.b);
const m=r.m==null?null:legs.reduce((n,s)=>n+Number(s.m),Number(g.m));
add(d,"p","留白 "+g.a+" / "+g.b+"  "+fmt(g.m)+" m");
const b=add(d,"button","查看两侧实画含留白 "+fmt(m)+" m");b.onclick=()=>fit([{segments:legs}])}
for(const p of h.vertical_by_route[r.id].parts){
 add(d,"p",p.kind+" "+p.edge+" · "+(p.start_m??"?")+" → "+(p.stop_m??"?")+" m · "+p.m+" m");
 if(p.device)add(d,"p","设备安装高 "+(p.device_height_m??"待核")+" · 端部基点 "+(p.height_m??"待核")+" · 偏移 "+(p.offset_m??"未另加")+" · 计量高 "+(p.measured_height_m??"待核")+" m · "+p.height_source+" · "+(p.override?.reason||p.source)+" · 板顶 "+(p.reference_slab_m??"?")+" / 完成面 "+(p.finish_m??"?")+" m")}
const rows=h.materials.filter(m=>m.route===r.id);
add(d,"h3","材料明细（"+rows.length+"）");
if(!rows.length)add(d,"p","本线路尚无已核材料分量。");
for(const m of rows){const line=add(d,"div","","entry");add(line,"b",m.spec+" "+(m.core||"")+"  "+fmt(m.m)+" "+m.unit);
add(line,"div",m.kind+"  "+m.edge+"  "+(h.methods[m.event]||"待核")+"  "+m.rule);
const b=add(line,"button","定位本线路");b.onclick=()=>fit([r]);
const extra=add(line,"details","");add(extra,"summary","事件与原精度");add(extra,"small",m.event+"  /  "+m.m)}
history.replaceState(null,"","#"+encodeURIComponent(r.id))}
function list(){
const q=$("search").value.trim().toLowerCase(),l=$("list");l.replaceChildren();
const rows=h.routes.filter(r=>[r.id,r.name,r.number,r.sheet,r.circuit,...r.edges].join(" ").toLowerCase().includes(q));
add(l,"strong","线路  "+rows.length+" / "+h.routes.length);
for(const r of rows){const b=add(l,"button",r.name);b.dataset.id=r.id;b.onclick=()=>choose(r)}
if(!rows.length)add(l,"p","本户无匹配线路。可粘贴完整ID后点击定位。");return rows}
function locate(){
const q=$("search").value.trim();
for(const [i,home] of homes.entries()){const r=home.routes.find(r=>r.id===q);if(r){$("home").selectedIndex=i;h=home;list();choose(r);return}}
const rows=list();choose(rows[0]);if(!rows.length)$("details").textContent="未找到线路，请核对住户或编号。"}
for(const home of homes)add($("home"),"option",home.instance);
$("home").onchange=()=>{h=homes[$("home").selectedIndex];$("search").value="";locate()};
$("search").oninput=list;$("search").onkeydown=e=>{if(e.key==="Enter")locate()};$("find").onclick=locate;
$("background").onchange=()=>redraw(false);$("fit").onclick=()=>chosen&&fit(h.routes.filter(r=>r.sheet===chosen.sheet));
$("focusLine").onclick=()=>chosen&&fit([chosen]);
map.onwheel=e=>{e.preventDefault();if(!box)return;const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(map.getScreenCTM().inverse());
const k=e.deltaY>0?1.22:1/1.22;if(box[2]*k<1||box[2]*k>1e7)return;box=[p.x+(box[0]-p.x)*k,p.y+(box[1]-p.y)*k,box[2]*k,box[3]*k];camera()};
map.onpointerdown=e=>{if(box)drag=[e.clientX,e.clientY,...box]};
map.onpointermove=e=>{if(drag && e.buttons){const scale=map.getScreenCTM().a;box[0]=drag[2]+(drag[0]-e.clientX)/scale;box[1]=drag[3]+(drag[1]-e.clientY)/scale;camera()}};
map.onpointerup=()=>drag=null;
function fromHash(){const id=decodeURIComponent(location.hash.slice(1));$("search").value=id;locate();if(id && chosen){$("search").value="";list();choose(chosen)}}
window.onhashchange=fromHash;fromHash();
</script></html>"""
