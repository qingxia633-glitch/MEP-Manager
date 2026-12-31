"""Local single-user residential workbench. See TRIAL.md."""
import tempfile
import csv
from decimal import Decimal,localcontext
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import webbrowser

from dwelling_input import digest_file,load
from delivery_integrity import reviewed_package,publish
from socket_budget import require,key_of

HERE=Path(__file__).resolve().parent
BUNDLE=HERE.parent
DATA=BUNDLE/'工作资料'
RUNS=BUNDLE/'我的项目'
NODE=Path(sys.executable).resolve().parent.parent/'node'
EXCEL=NODE/'bin/node.exe'
PAGE=HERE/'trial.html'
TOKEN=secrets.token_urlsafe(32)


def filename(name):
    require(isinstance(name,str) and re.fullmatch(r'[^\\/:*?"<>|\x00-\x1f]{1,155}\.(dxf|dwg|json)',name,re.I)
            and not name.startswith('.') and not re.fullmatch(
                r'CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]',
                name.split('.',1)[0].rstrip(' '),re.I),'请选择合法 Windows 文件名的同层图纸或采集文件，不能使用系统保留名称')
    return name


def inputs(folder):
    require(folder.is_dir() and not folder.is_symlink() and not folder.is_junction(),'资料目录不正确')
    rows={}
    files=sorted(folder.iterdir())
    for f in files:
        require(f.is_file() and not f.is_symlink() and f.stat().st_nlink==1,'资料必须为独立文件')
        filename(f.name)
    if len(files)>1 and sum(f.stat().st_size for f in files)>8*1024**2:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=3) as pool:
            rows=dict(zip((f.name for f in files),pool.map(digest_file,files)))
    else:
        rows={f.name:digest_file(f) for f in files}
    require(rows and len({n.casefold()for n in rows})==len(rows),'资料为空或有重名')
    return rows


def subset(allowed,omit):
    require(type(omit)is list and all(type(n)is int for n in omit)
            and len(set(omit))==len(omit) and set(omit)<=set(allowed),'该设备不在独立审核范围')
    return [n for n in allowed if n not in omit]


def changes(now,old):
    with localcontext() as ctx:
        ctx.prec=400
        return {k:str(Decimal(now.get(k,0))-Decimal(old.get(k,0))) for k in sorted(now.keys()|old.keys())}


def write(p,obj):
    with p.open('x',encoding='utf8') as f:
        json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False)


def folder(root,key):
    require(isinstance(key,str) and re.fullmatch('[a-f0-9]{16}',key),'请先选择项目')
    p=root/key
    require(not p.is_symlink() and not p.is_junction() and p.resolve().parent==root.resolve(),'目录不符合要求')
    return p


def checked(root):
    spec=load(root/'project-card.json')
    require(spec['version']==1,'旧项目格式不兼容，请新建并导入原图')
    require(inputs(root/'inputs')==spec['sources'],'来源已变，请重新导入并核查')
    if spec['ready']:
        require(inputs(root/'evidence')==spec['evidence'],'审核资料已变化，不能沿用旧凭证')
    return spec


def history(root):
    versions=root/'history'
    if not versions.exists():return []
    require(not versions.is_symlink() and not versions.is_junction(),'项目记录不可读取')
    records={}
    for p in versions.iterdir():
        if not re.fullmatch('[0-9a-f]{16}',p.name):continue
        index=folder(versions,p.name)/'index.json'
        require(index.is_file(),'版本记录缺失，请先核对项目历史')
        records[p.name]=dict(load(index),id=p.name)
    if not records or all('survey' in v for v in records.values()):
        return sorted(records.values(),key=lambda x:x['time'],reverse=True)
    # A clock change must never silently restore earlier selections.
    require(all('previous' in v and 'survey' not in v for v in records.values()),'历史版本类型不符')
    tips=records.keys()-{v['previous'] for v in records.values()}
    require(len(tips)==1,'无法唯一确定最近版本，请核对历史')
    latest=tips.pop()
    chain=[]
    while latest is not None:
        require(latest in records,'历史记录缺失或重复')
        chain.append(records.pop(latest))
        latest=chain[-1]['previous']
    require(not records,'历史版本不连续')
    return chain


def selections(root,d):
    versions=history(root)
    latest=versions[0]['id'] if versions else None
    require('latest' in d and latest==d['latest'],'已有更新，请返回项目页核对最新版本')
    mode=d.get('mode')
    require('omit' not in d and mode in ('continue','toggle','baseline'),'请选择重算方式')
    choices=list(restored(root,latest)[1]['omit']) if latest else []
    if mode=='baseline':
        require(latest and d.get('confirm') is True,'恢复原审核基线需要明确确认')
        return []
    if mode=='toggle':
        n,defer=d.get('device'),d.get('defer')
        require(latest and type(n) is int and type(defer) is bool and (n in choices)!=defer,
                '暂缓状态与最新版本不符，请重开项目')
        if defer:choices.append(n)
        else:choices.remove(n)
    return choices


def view(book):
    report=load(book/'report.json')
    sp=load(book/'space.json')
    index=load(book/'source_index.json')
    scope=report['scope']
    points={}
    lines=[]
    for v in sp['views']:
        for dev in v['devices']:
            if dev.get('local'):
                key=v['sheet'],dev['id']
                require(key not in points,'图内设备定位重复，请核对原始实例')
                points[key]=dev['local'][:2]
        for p in v['paths']:
            if p['area']==scope['layout'] and p.get('local'):
                lines.append({k:p.get(k) for k in ('sheet','edge','local','layer','bulge')}|{'sheet':v['sheet']})
    require(len({(l['sheet'],l['edge']) for l in lines})==len(lines),'图内线路定位重复')
    for n,r in enumerate(report['equipment'],1):
        r.update(no=n,point=points.get((r['sheet'],r['id'])))
        r['projections']=[[sheet,h,points.get((sheet,h))] for sheet,h in r['aliases']]
        legend=index['legend'].get(r['model'],{})
        r['mount']=[x[1] for x in legend.get('installation',[]) if len(x)>=2]
    report['line_scope']=index['plans'][scope['layout']]
    from review_routes import associate
    associate(lines,sp['events'],report['materials'])
    report['events']=sp['events']
    report['lines']=lines
    report['rooms']=[x for x in index['rooms'].get(scope['sheet'],[])if x.get('area')==scope['layout']]
    report['issues']=load(book/'复核清单.json')
    report['levels']={k:v for k,v in load(book/'levels.json').items()if k.endswith('_m')}
    return report


def export(root,version,out):
    require(root.parent==DATA and folder(DATA,root.name)==root,'导出须选择已核项目及计算版本')
    book,index,_=restored(root,version)
    receipt=index['receipt']
    reviewed_package(book,receipt)
    with publish(out)as dest:
        for k in ('核图包.zip','核图计算书.html','审核问题图册.html','设备计件清册.csv','材料明细.csv','人工对量模板.xlsx','强电计算书.xlsx','回路矩阵.csv'):
            shutil.copyfile(book/k,dest/k)
            require(digest_file(dest/k)==digest_file(book/k),'导出未完成')
        with (dest/'材料汇总.csv').open('x',newline='',encoding='utf-8-sig')as f:
            writer=csv.writer(f)
            writer.writerow(['材料规格','单位','隔离条件量（原精度）'])
            b=load(book/'report.json')
            for k,v in b['totals'].items():
                units={r['unit']for r in b['materials']if r['spec']==k}
                require(len(units)==1 and str(k)[:1].isalnum(),'请复核材料单位')
                writer.writerow([k,units.pop(),str(Decimal(v))])
        write(dest/'回执.json',dict(receipt=receipt,formal=None,source_replay_required=True))
        reviewed_package(book,receipt)


def command(root,spec,omit,stage):
    evidence=root/'evidence'
    sel=spec['selection']
    p=evidence/'pieces.json'
    review=load(p)
    chosen=subset(review['choices'],omit)
    cmd=[sys.executable,'-B','-X','utf8',str(HERE/'dwelling_pipeline.py'),'--inputs',str(root/'inputs'),
         '--config',str(evidence/'project.json'),'--review',str(evidence/'review.json'),
         '--node',str(EXCEL),'--packages',str(NODE),'--mode','full','--scenario','trial']
    for k in ['building','revision','layout','dwelling','project','floor']:
        cmd.append('--'+k+'='+sel[k])
    if 'decision.json'in spec['evidence']:
        cmd+=['--continuations',str(evidence/'decision.json'),'--decision-sha256',spec['evidence']['decision.json']]
    if omit:
        # Restrict an existing signed selection; never create a new choice.
        require(len(review['items'])==len(review['choices']),'原审核不完整')
        review['items']=[v for n,v in zip(review['choices'],review['items']) if n in chosen]
        review['choices']=chosen
        p=stage/'subset.json'
        write(p,review)
    if chosen:cmd+=['--pieces',str(p),'--piece-sha256',digest_file(p)]
    return cmd


def calculate(root,spec,omit,progress,cancel):
    require(spec['ready'] and EXCEL.is_file() and (NODE/'node_modules/@oai/artifact-tool/package.json').is_file(),
            '缺少已审输入或本机 Excel 运行组件，未生成结果')
    old=history(root)
    trial=folder(root/'history',secrets.token_hex(8))
    with publish(trial)as stage:
        cmd=command(root,spec,omit,stage)
        book=stage/'book'
        progress('读取原图 · 重建申请 · 校核材料和空间')
        with (stage/'run.log').open('xb') as log:
            with subprocess.Popen(cmd+['--output',str(book)],stdout=subprocess.PIPE,stderr=log,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as child:
                while True:
                    try:
                        raw=child.communicate(timeout=.3)[0]
                        break
                    except subprocess.TimeoutExpired:
                        if cancel.is_set():
                            child.terminate()
                            child.wait()
                            raise ValueError('已取消，上一版保留')
                        if any(stage.glob('.building-*/delivery/report.json')):
                            progress('生成 Excel、材料清单和核图包')
                require(child.returncode==0,'原始证据、审核绑定或导出未通过，请核实资料和依赖')
        progress('核对交付回执与原始输入')
        receipt=json.loads(raw)['receipt']
        reviewed_package(book,receipt)
        require(checked(root)==spec and not cancel.is_set(),'已取消或资料发生变化')
        report=view(book)
        require(all(r['extra']!=1 for r in report['equipment'] if r['no']in omit),'设备撤销失败')
        assert_scope(report,spec['selection'])
        rec=dict(receipt=receipt,omit=omit,totals=report['totals'],time=time.time(),
                 counted=sum(r['conditional']or 0 for r in report['equipment']),inputs=key_of(spec),
                 previous=old[0]['id']if old else None)
        require(not cancel.is_set() and old==history(root),'已取消或版本发生变化，未保存新结果')
        write(stage/'index.json',rec)
    VERIFIED.add((str(trial),key_of(rec)))
    result=dict(id=trial.name)
    previous=old[0]['omit'] if old else []
    if set(omit)!=set(previous):
        result['_count16']=dict(scope=spec['selection'],choice=dict(omit=omit),before=previous,
                                 source=dict(key=root.name,version=trial.name,evidence=spec['evidence']),
                                 delta=dict(件=rec['counted']-old[0]['counted'] if old else None))
    return result


VERIFIED=set()
SEED={}



def assert_scope(report,selection):
    require(all(report['scope'].get(k)==v for k,v in selection.items()),'历史成果与住户范围不一致')


def read_survey(run,spec):
    require((run/'index.json').is_file(),'缺少调查索引')
    record=load(run/'index.json')
    result=load(run/'survey.json')
    require(record['inputs']==key_of(spec) and record['survey']==key_of(result),'调查记录已变化')
    return result


def restored(root,version):
    spec=checked(root)
    run=folder(root/'history',version)
    record=load(run/'index.json')
    require(key_of(spec)==record['inputs'],'项目来源已变化，请重新调查')
    book=run/'book'
    require(book.resolve()==book.absolute(),'成果目录不正确')
    reviewed_package(book,record['receipt'])
    report=load(book/'report.json')
    assert_scope(report,spec['selection'])
    require(load(book/'isolated-review.json')==load(root/'evidence/review.json')
            and record['totals']==report['totals']
            and type(record['counted'])is int
            and record['counted']==sum(r['conditional'] or 0 for r in report['equipment']),'重开版本的审核与实际计量记录不符')
    key=str(run),key_of(record)
    from trial_seed import matches
    if key not in VERIFIED and not matches(SEED,root.name,spec,record):
        with tempfile.TemporaryDirectory()as tmp:
            cmd=command(root,spec,record['omit'],Path(tmp))
            check=subprocess.run(cmd+['--verify',str(book),'--receipt',record['receipt']],
                                 capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            require(not check.returncode and json.loads(check.stdout)['verified'] and checked(root)==spec,
                    '从原始资料重放失败，旧版本未通过核验，请重新计算')
        VERIFIED.add(key)
    return book,record,spec


DRAWINGS = {}


def safe_child(p):
    require(not p.is_symlink() and not p.is_junction() and p.resolve()==p.absolute(),'目录已重定向，请核对原始位置')
    return p


def get_drawing(root,spec,book,progress):
    from review_cad import scan
    idx = load(book/'source_index.json')
    sc = load(book/'space.json')['scope']
    require(sc['dwelling']==idx['dwelling'],'住户范围不符')
    pin = key_of([spec['sources'],{k:v for k,v in sc.items() if k not in ('layout','panel','panel_ref','dwelling')},
                  {k:v for k,v in idx.items() if k not in ('panel_link','scope','dwelling')}])
    if pin not in DRAWINGS:
        progress('展开图块、图框、设备和原始区间')
        drawing = (SEED['drawing'] if SEED and pin == SEED['pin'] else scan(root/'inputs',book))
        require(checked(root)==spec,'原始资料已变')
        DRAWINGS[pin] = drawing
    drawing = DRAWINGS[pin]
    return drawing


def prepare(keys,progress,cancel):
    # Independent read-only source verification overlaps the CAD scan. No user changes.
    from concurrent.futures import ThreadPoolExecutor
    require(type(keys) is list and 0<len(keys)<=4 and len(set(keys))==len(keys),'请选择有效楼层项目')
    jobs=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for k in keys:
            root=folder(DATA,k)
            versions=history(root)
            if not versions:
                continue
            v=versions[0]['id']
            jobs.append(pool.submit(restored,root,v))
            if not DRAWINGS and len(jobs)==1:
                book=folder(root/'history',v)/'book'
                reviewed_package(book,versions[0]['receipt'])
                jobs.append(pool.submit(get_drawing,root,checked(root),book,progress))
        for f in jobs:
            f.result()
            require(not cancel.is_set(),'核对已停止，保留原版')
    return {}


def unfold161(actions):
    return [child for a in actions for child in (a['items'] if a['op']=='group161' else [a])]


def selection161(home, ids):
    require(type(ids) is list and ids and all(isinstance(i,str) for i in ids)
            and len(ids)==len(set(ids)) and set(ids)<={r['id'] for r in home['routes']},
            '所选线路已变化、重复或不属于本户')
    return [m for m in home['materials'] if m['route'] in ids]


def export161(stage,home,ids,digits,circuit=None):
    from openpyxl import Workbook
    from decimal import Decimal,Context
    ctx=Context(prec=600)
    from collections import defaultdict
    rows=selection161(home,ids)
    if circuit is not None:
        require(isinstance(circuit,str) and circuit and set(ids)=={r['id'] for r in home['routes']
                if r['circuit']==circuit} and all(row['circuit']==circuit for row in rows),
                '所选线路不能代表该回路，请核对完整范围')
    book=Workbook()
    sheet=book.active
    sheet.title='所选线路'
    sheet.append(['仅所选整线 · 条件分量',home['instance'],home['revision_id']])
    sheet.append(['稳定编号','回路','范围','图号','图元','事项','规格','数量','单位','事件','原始精度','工程','楼栋','楼层','户型','芯 / 管'])
    fmt='0'+('.'+'0'*digits if digits else '')
    totals=defaultdict(Decimal)
    for route in home['routes']:
        if route['id'] not in ids:
            continue
        rr=[m for m in rows if m['route']==route['id']]
        if not rr:
            sheet.append([route['id'],route.get('circuit'),'无计量事件',route['sheet']])
        for m in rr:
            amount=Decimal(m['m'])
            k=m['spec'],m['unit']
            totals[k]=ctx.add(totals[k],amount)
            sheet.append([route['id'],m['circuit'],route['name'],m['sheet'],m['edge'],m['kind'],
                          m['spec'],float(amount),m['unit'],m['event'],str(amount),*[home['scope'][k] for k in ('project','building','floor','layout')],m.get('core') or m.get('pipe_index')])
            sheet.cell(sheet.max_row,8).number_format=fmt
    if circuit is not None:
        for m in home['materials']:
            if m['route'] or m['circuit']!=circuit:
                continue
            k=m['spec'],m['unit']
            totals[k]=ctx.add(totals[k],Decimal(m['m']))
            sheet.append(['独立事件',circuit,'单独计入',m['sheet'],m['edge'],m['kind'],m['spec'],
                          float(m['m']),m['unit'],m['event'],str(m['m']),*[home['scope'][k]
                          for k in ('project','building','floor','layout')],m.get('core') or m.get('pipe_index')])
            sheet.cell(sheet.max_row,8).number_format=fmt
    sheet.freeze_panes='B3'
    summary=book.create_sheet('选线汇总')
    summary.append(['规格','单位','数量','原始精度'])
    for (spec,unit),amount in sorted(totals.items()):
        summary.append([spec,unit,float(amount),str(amount)])
        summary.cell(summary.max_row,3).number_format=fmt
    for ws in book:
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width=24
            for cell in col:
                if isinstance(cell.value,str):
                    cell.data_type='s'
    book.save(stage/'所选线路.xlsx')


PRACTICE161={}


def review_step(records,edit,decision,mirror):
    actions=list(records[-1]['actions']) if records else []
    future=list(records[-1]['future']) if records else []
    if edit['op']=='jump':
        target=edit['target']
        require(type(target)is int and 0<=target<=len(records),'指定版本不存在')
        actions=list(records[target-1]['actions']) if target else []
        future=[]
    elif edit['op']=='undo':
        require(actions,'没有可撤销的操作')
        future.append(actions.pop())
    elif edit['op']=='redo':
        require(future,'没有可恢复的操作')
        actions.append(future.pop())
    else:
        if edit['op']=='apply':
            require(decision and not mirror,'无本户补充裁定')
            edit=dict(edit,digest=key_of(decision))
        if edit['op']=='group161':
            items=edit.get('items')
            require(type(items) is list and 0<len(items)<=500 and all(
                type(i) is dict and i.get('op') in ('note','circuit','remove_quantity')
                and i['op']==items[0]['op'] and isinstance(i.get('id'),str) for i in items)
                and len({i['id'] for i in items})==len(items),'请只选本户同类线路，不重复、不嵌套')
        actions.append(edit)
        future=[]
    return edit,actions,future


def review_preview(h,updated,count):
    return dict(before=h['totals'],after=updated['totals'],delta=changes(updated['totals'],h['totals']),
                simulation=updated['simulation'],previous=h['simulation'],count=count)


# Process-local proof of a checked history prefix. Quantities are always rebuilt.
# Export and workspace open force full independent replay, including older versions.
REPLAYED=set()
PREVIEW_INPUTS={}


def is_retry(d,active,version):
    # Only acknowledge the very last committed transition in this verified household.
    return (d['action']=='apply_change' and active.get('version')==version and
            d.get('proof')==active.get('preview') and
            active.get('operation')==key_of([d['revision'],d['proof'],d['edit']]))


def verify_migration(base,stage,progress,cancel):
    """Replay backup data in staging. No program, approval or cache is imported."""
    for project in (stage/'工作资料').iterdir():
        root=folder(stage/'工作资料',project.name)
        spec=checked(root)
        require(spec==checked(folder(base/'工作资料',project.name)),'已审底图版本不同，保留旧版只读核查')
        for v in history(root):
            restored(root,v['id'])
        for mirror in (False,True):
            log=root/('镜像记录' if mirror else '核量记录')
            require(not log.exists() or history(root),'旧版无对应计算历史')
            if history(root):
                try:
                    review_home(dict(action='workspace',key=root.name,mirror=mirror),
                                progress,cancel,data_root=stage/'工作资料')
                except (ValueError,KeyError,TypeError,IndexError) as exc:
                    raise ValueError(f"{spec['name']} {'镜像' if mirror else '原户'} 历史未通过复算：{exc}。"
                                     "未迁入，原件保留。请在原版查版本，另取修改前的备份。") from exc


def review_home(d,progress,cancel,opened=None,data_root=None):
    from review_routes import make as rebuild
    def make(report,drawing,mirror,decision,actions):
        return rebuild(report,drawing,mirror,decision,unfold161(actions))
    root = folder(data_root or DATA,d['key'])
    mirror = d['mirror']
    require(type(mirror)is bool,'请指定原户或镜像')
    progress('核对最近版本与独立原图底账')
    if not history(root) and d['action']=='workspace':
        calculate(root,checked(root),[],progress,cancel)
    versions = {r['id']:i for i,r in enumerate(history(root))}
    version = next(iter(versions))
    if opened is None:
        book,rec,spec=restored(root,version)
        key=(book,key_of(rec),key_of(spec))
        if d['action']=='preview_change' and key in PREVIEW_INPUTS:
            report,drawing=PREVIEW_INPUTS[key]
        else:
            report=view(book)
            drawing=get_drawing(root,spec,book,progress)
    else:
        book,rec,spec,report,drawing=opened
        require(book.parent.name==version,'项目已有新版，请重新打开')
    require(spec['ready'] is True,'仅已审核项目可进入')
    if len(PREVIEW_INPUTS)>8:PREVIEW_INPUTS.clear()
    PREVIEW_INPUTS[book,key_of(rec),key_of(spec)]=report,drawing
    decision = None
    if 'extension.json' in spec['evidence']:
        decision = load(root/'evidence/extension.json')
        require(decision['scope']==key_of(report['scope']) and decision['source']==spec['sources']['E.dxf'],
                '补充依据与住户或原图不一致')
    rev = safe_child(root/('镜像记录' if mirror else '核量记录'))
    records = []
    prior_version = None
    fast = d['action'] in ('preview_change','apply_change')
    pin = key_of([str(rev),spec,version,rec,decision])
    previous_checked=False
    if rev.exists():
        for i,p in enumerate(sorted(rev.glob('[0-9]*'))):
            require(p.name==f'{i+1:08d}','核量历史缺号')
            raw = load(safe_child(p)/'change.json')
            digest = raw.pop('digest')
            require(raw['scope']==key_of(spec) and raw['mirror'] is mirror and
                    raw['parent']==(records[-1]['digest'] if records else None) and key_of(raw)==digest,
                    '手工调整链断裂，未覆盖数据。请恢复核量记录副本')
            # Rebuild the transition from the previous record, not this record's saved stacks.
            v=raw['version']
            require(v in versions and (prior_version is None or versions[v]<=versions[prior_version]),
                    '核量历史引用了未知或倒退的计算版本')
            edit,actions,future=review_step(records,raw['edit'],decision,mirror)
            require(key_of([edit,actions,future])==key_of([raw['edit'],raw['actions'],raw['future']]),
                    '手工调整与撤销、重做记录不一致')
            if fast and v==version and (pin,digest) in REPLAYED:
                records.append(dict(raw,digest=digest))
                prior_version=v
                previous_checked=True
                continue
            if prior_version!=v or previous_checked:
                previous_checked=False
                if v==version:
                    old_report,old_rec=report,rec
                else:
                    old_book,old_rec,_=restored(root,v)
                    old_report=view(old_book)
                h=make(old_report,drawing,mirror,decision,records[-1]['actions'] if records else [])
            try:
                updated=make(old_report,drawing,mirror,decision,actions)
            except ValueError as exc:
                raise ValueError(f'历史第 {i+1} 步待复核，原始值保留，未发布新量。{exc}。请在原版核对原记录。') from exc
            preview=review_preview(h,updated,old_rec['counted'])
            previous_token=key_of([mirror,key_of(spec),v,raw['parent']])
            # V1.1 stored the preview digest but no separate delta.
            require(raw['preview']==key_of([previous_token,actions,future,preview])
                    and ('delta' not in raw or raw['delta']==preview['delta']),
                    '历史待复核：核量历史与计算版本、预览或材料差量不一致，原值保留。请在原版核对设备例外与端部改高')
            records.append(dict(raw,digest=digest))
            h,prior_version=updated,v
            if v==version:
                REPLAYED.add((pin,digest))
    active = records[-1] if records else dict(actions=[],future=[],digest=None)
    token = key_of([mirror,key_of(spec),version,active['digest']])
    if prior_version!=version or previous_checked:
        h = make(report,drawing,mirror,decision,active['actions'])
    retry=is_retry(d,active,version)
    if d['action']!='workspace' and not retry:
        require(d['revision']==token,'已有新版，请重新打开后核对')
    if d['action'] in ('preview_change','apply_change') and not retry:
        edit,actions,future = review_step(records,d['edit'],decision,mirror)
        if edit['op']=='device_move':
            from manual_quantity import _next_move
            updated = _next_move(h, edit)
        else:
            updated = make(report,drawing,mirror,decision,actions)
        preview = review_preview(h,updated,rec['counted'])
        proof = key_of([token,actions,future,preview])
        if d['action']=='preview_change':
            return dict(preview,proof=proof)
        require(d['proof']==proof,'请先预览本次调整')
        entry = dict(actions=actions,future=future,parent=active['digest'],scope=key_of(spec),mirror=mirror,
                     version=version,time=time.time(),preview=proof,edit=edit,delta=preview['delta'],
                     operation=key_of([token,proof,d['edit']]))
        active = dict(entry,digest=key_of(entry))
        with publish(rev/f'{len(records)+1:08d}') as stage:
            write(stage/'change.json',active)
            require(not cancel.is_set() and checked(root)==spec and history(root)[0]['id']==version,
                    '已取消或来源更新，上一版保留')
        records.append(active)
        updated['prior16']=dict(totals=h['totals'],previous=records[-2]['edit'] if len(records)>1 else None,
            affected=[x for x in h['equipment'] if x['uid'] in [edit.get('id'),*edit.get('ids',[])]],
            route=next((x for x in h['routes'] if x['id']==edit.get('id')),None))
        h = updated
        token = key_of([mirror,key_of(spec),version,active['digest']])
    from manual_quantity import describe
    from power_network import network
    from editor_levels import mount_sheet
    h['guidance']=describe(h)
    h['mount_sheet']=mount_sheet(h)
    h['power']=network(h)
    h['acknowledged']=bool(retry)
    if d['action']=='apply_change' and any(a['op']=='group161' for a in active['actions']):
        h['_actions16']=active['actions']
    h.update(key=root.name,version=version,revision_id=token,count=rec['counted'],
             canRedo=bool(active['future']),log=[dict(time=r['time'],edit=r['edit'],delta=r.get('delta',{})) for r in records])
    return h


def desk(d,progress,cancel):
    if d['action']=='rescan':
        require(1<=len(d['homes'])<=4,'请选择实际核查住户')
        from review_cad import audit
        records=[]
        for ref in d['homes']:
            h=review_home(dict(ref,action='rescan'),progress,cancel)
            v=next(v for v in h['drawing']['views'] if v['sheet']==ref['sheet'])
            routes=[r for r in h['routes'] if r['sheet']==v['sheet'] and not r.get('drawn')]
            expected={l['id'] for l in v['lines'] if l['branch_area']==h['scope']['layout']}
            mapped=[l['id'] for r in routes for l in r['segments']]
            visible=ref['visible']
            require(set(mapped)==expected and set(visible)<=expected,'底账与住户绑定有冲突，请重开')
            differences=audit(v,[l['id'] for l in v['lines'] if l['id'] not in expected]+visible)
            records.append(dict(uid=h['uid'],missed=differences,source=len(expected),
                                initial=[r['id'] for r in routes if r['missing']]))
        return dict(records=records)
    if d['action'] in ('workspace','preview_change','apply_change'):
        h = review_home(d,progress,cancel)
        if 'drawing' in h and d.get('known')==h['drawing']['dxf']:
            del h['drawing']
        return h
    parent = safe_child(BUNDLE/'核量导出')
    if d['action']=='locate_export':
        p = folder(parent,d['destination'])
        require((p/'版本.json').is_file(),'交付不存在')
        os.startfile(p)
        return {}
    require(1<=len(d['homes'])<=4,'请选择导出住户')
    homes = [review_home(dict(i,action='review_export'),progress,cancel) for i in d['homes']]
    require(len({h['uid'] for h in homes})==len(homes),'不能重复导出同户')
    target = folder(parent,secrets.token_hex(8))
    with publish(target) as stage:
        progress('生成分级计算书和离线核图包')
        try:
            from review_delivery import export as reviewed_export
            digits=d.get('decimals',6)
            require(type(digits) is int and 0<=digits<=9,'请核对导出小数位')
            if 'lines161' in d:
                require(len(homes)==1,'选线导出请限定一户')
                export161(stage,homes[0],d['lines161'],digits,d.get('circuit161'))
                write(stage/'选线.json',dict(ids=d['lines161'],circuit=d.get('circuit161')))
            else:
                reviewed_export(stage,homes,decimals=digits)
            if d.get('named161'):
                h=homes[0]
                s=h['scope']
                picked=[r for r in h['routes'] if r['id'] in d.get('lines161',[])]
                codes={r['circuit'] for r in picked}
                label='_'.join(map(str,[s['project'],s['building'],str(s['floor'])+'层',
                   h['instance'] if len(homes)==1 else '原户合表',
                   next(iter(codes)) if len(codes)==1 else '选线' if picked else '全部回路']))
                prefix='核量_'+re.sub(r'[^\w.-]','_',label)[:70]+'_'+key_of(d['homes'])[:8]+'_'
                for file in stage.glob('*.xlsx'):
                    file.rename(stage/(prefix+file.name))
        except ImportError as e:
            raise ValueError('缺少 Excel 依赖，请核对随附环境') from e
        progress('重新核对本次导出的原件和保存版本')
        for i in d['homes']:
            review_home(dict(i,action='review_export'),lambda _:None,cancel)
        write(stage/'版本.json',dict(homes=d['homes'],formal=None,decimals=d.get('decimals',6)))
        require(not cancel.is_set(),'导出已取消')
    return dict(destination=target.name,path=str(target))


def inspect_card(root,ready):
    try:
        s = checked(root)
        require(s['version']==1 and s['ready'] is ready,'版本或项目类型不匹配')
        require(s['name'] and isinstance(s['selection'],dict),'缺少项目名称或范围')
        h = history(root)
        return dict(key=root.name,name=s['name'],selection=s['selection'],ready=ready,
                    time=h[0]['time']if h else (root/'project-card.json').stat().st_mtime,versions=len(h))
    except Exception as exc:
        cause = ('记录不是有效 JSON' if isinstance(exc,json.JSONDecodeError) else
                 '项目字段缺失或旧版格式' if isinstance(exc,(KeyError,TypeError)) else message(exc))
        # Show only independently readable receipts as recovery hints, never
        # treat them as a valid chain after a broken project card or history.
        readable=[]
        versions=root/'history'
        if ready and versions.is_dir() and not versions.is_symlink() and not versions.is_junction():
            try:available=list(versions.iterdir())
            except OSError:available=[]
            for p in available:
                if not re.fullmatch('[a-f0-9]{16}',p.name): continue
                try:
                    index=load(safe_child(p)/'index.json')
                    reviewed_package(safe_child(p/'book'),index['receipt'])
                    readable.append((float(index['time']),p.name))
                except Exception:
                    continue
        if readable:
            cause+='。最近可读计算包 '+max(readable)[1]+'，未重放，请从备份恢复'
        return dict(key=root.name,name='需修复 · '+root.name[:6],selection={},ready=False,
                    versions=0,time=0,problem=cause,source=ready)


def recover(d):
    base = DATA if d.get('source') else RUNS
    root = folder(base,d['key'])
    if d['action']=='show_root':
        os.startfile(root)
        return {}
    # Only a new local copy of the selected files. Never repair in place.
    card = load(root/'project-card.json')
    ver = card.get('version')
    if d['action']=='inspect_copy':
        return dict(name=card.get('name'),version=ver,inputs=sorted(card.get('sources',{})),
                    note='恢复为新调查副本。既有审核、材料与个人记录留在原项目，不转移。')
    require(d.get('confirm') is True and ver==1,'原版本不兼容，请新建并重新选择图纸')
    src = folder(RUNS,d['draft'])/'inputs' if d.get('draft') else root/'inputs'
    require(inputs(src)==card['sources'],'所选资料与历史版本不同，请另建项目')
    new = folder(RUNS,secrets.token_hex(8))
    with publish(new) as stage:
        shutil.copytree(src,stage/'inputs')
        write(stage/'project-card.json',dict(name=str(card['name'])+' · 调查副本',version=1,ready=False,
              sources=card['sources'],selection={k:card['selection'][k] for k in ('building','floor','layout')}))
        checked(stage)
    return dict(key=new.name)


def catalog():
    rows=[]
    for base in (DATA,RUNS):
        if not base.is_dir():continue
        for p in base.iterdir():
            if not re.fullmatch('[0-9a-f]{16}',p.name):continue
            if p.is_symlink() or p.is_junction(): continue
            if base==RUNS and not (p/'project-card.json').exists() and (p/'draft.json').is_file():continue
            rows.append(inspect_card(p,base==DATA))
    return sorted(rows,key=lambda r:-r['time'])


def create(d):
    name=d['name'].strip()
    selection={k:d[k].strip() for k in ['building','layout','floor']}
    require(name and all(selection.values()),'请填写名称、楼栋、楼层与户型')
    root=folder(RUNS,secrets.token_hex(8))
    (root/'inputs').mkdir(parents=True)
    write(root/'draft.json',dict(name=name,selection=selection,ready=False,version=1))
    return dict(key=root.name)


def project(d):
    base=DATA if folder(DATA,d['key']).is_dir()else RUNS
    root=folder(base,d['key'])
    if not (root/'project-card.json').exists():
        require(base==RUNS and d['action']=='save','请先完成导入')
        data=load(root/'draft.json')
        for name in ('building','floor','layout'):
            if name in d:
                require(isinstance(d[name],str) and d[name].strip(),'请核对图纸范围')
                data['selection'][name]=d[name].strip()
        write(root/'project-card.json',dict(data,sources=inputs(root/'inputs')))
    s=checked(root)
    require(s['ready']==(base==DATA),'项目类型不正确')
    return root,s


def dispatch(d,progress,cancel):
    action=d['action']
    if os.getenv('CAD4_FROZEN'):
        require(action not in ('practice','restore_backup','migrate_v13','copy_project','backup','convert_copy'),
                '独立演练不导入其他工作区或历史决定')
    if action=='freeze16':
        out=Path(os.environ.get('CAD4_GUIDE',''))
        require(out.is_absolute() and (out/'冻结清单.json').is_file(),'请从桌面独立入口打开冻结说明')
        os.startfile(out)
        return {}
    if action=='reconcile16':
        from reconcile16 import dispatch as compare
        return compare(d)
    if action=='experience16':
        from learning16 import handle
        return handle(BUNDLE,d)
    if action=='similar16':
        from learning16 import candidates
        h=review_home(dict(d,action='review_export'),progress,cancel)
        return candidates(h,d['uid'],BUNDLE)
    result=_dispatch(d,progress,cancel)
    if action in ('run','apply_change') or action.startswith('estimate_'):
        try:
            from learning16 import capture
            capture(BUNDLE,d,result)
        except Exception as exc:
            print('经验更新单独失败',type(exc).__name__)
            if isinstance(result,dict):
                result['learning16']='本次经验未写入，请检查个人库。项目版本仍已保存'
        if isinstance(result,dict):
            result.pop('_actions16',None)
            result.pop('prior16',None)
            result.pop('_count16',None)
    return result


def _dispatch(d,progress,cancel):
    action=d['action']
    if action in ('backup_list','backup','practice','restore_backup','migrate_v13'):
        from trial_backup import dispatch as manage
        result=manage(BUNDLE,d,progress,cancel)
        if action=='practice':
            result['ticket']=secrets.token_hex(16)
            PRACTICE161[result['ticket']]=Path(result['path'])
        return result
    if action=='open_practice':
        root=PRACTICE161.get(d.get('ticket'))
        require(root and not os.getenv('CAD4_FROZEN'),'请重新创建练习或从本机目录进入')
        from trial_backup import _snapshot, PROGRAM
        require(_snapshot(root,PROGRAM,cancel)==_snapshot(BUNDLE,PROGRAM,cancel),'练习程序已变，请重新创建')
        os.startfile(root if d.get('directory') else root/'启动算量.cmd')
        return {}
    if action=='building_preview':
        from building_preview import preview
        require(type(d['homes']) is list and 1<=len(d['homes'])<=4,'请选择本层原户')
        members=[review_home(dict(ref,action='review_export'),progress,cancel) for ref in d['homes']]
        return preview(members,d.get('copies'),d.get('links'))
    if action=='open_floor':
        keys=d['keys']
        require(type(keys) is list and 0<len(keys)<=4 and len(set(keys))==len(keys),'请选择有效楼层项目')
        homes=[]
        image=None
        for key in keys:
            # Immutable validated inputs can be shared by two views during this request only.
            root=folder(DATA,key)
            current=history(root)
            if not current:
                calculate(root,checked(root),[],progress,cancel)
                current=history(root)
            book,record,spec=restored(root,current[0]['id'])
            opened=book,record,spec,view(book),get_drawing(root,spec,book,progress)
            for mirror in (False,True):
                h=review_home(dict(action='workspace',key=key,mirror=mirror),progress,cancel,opened)
                drawing=h.pop('drawing')
                if image is not None:
                    require(image is drawing,'图版或范围不一致，请分开核量')
                image=drawing
                homes.append(h)
                require(not cancel.is_set(),'已取消打开')
        # The browser can retain the fully immutable, seed-pinned drawing only.
        tag=SEED['pin'] if image is SEED.get('drawing') and image else None
        return dict(homes=homes,drawing=None if tag and d.get('retain')==tag else image,graphic=tag)
    if action=='prepare':return prepare(d['keys'],progress,cancel)
    if action=='list':
        return dict(rows=catalog(),excel=excel_ready(),path=str(BUNDLE),seed=bool(SEED),version='1.6A.1')
    if action=='create':return create(d)
    if action in ('workspace','preview_change','apply_change','review_export','locate_export','rescan'):
        return desk(d,progress,cancel)
    if action in ('show_root','inspect_copy','copy_project'):
        return recover(d)
    if action=='convert_copy':
        from trial_convert import convert
        return convert(folder(RUNS,d['key']),d['file'],d['sha256'],d['consent'],progress,cancel)
    if action=='detect':
        from wizard_intake import detect
        draft=folder(RUNS,d['key'])
        require((draft/'draft.json').is_file() and not (draft/'project-card.json').exists(),'请先新建调查副本')
        from evidence_knowledge import entry_status
        from init_project import _inputs
        return dict(detect(draft/'inputs'),entry_status=entry_status(*_inputs(draft/'inputs')))
    if action=='trace_circuit':
        from circuit_graph import analyze
        member=review_home(dict(d,action='review_export'),progress,cancel)
        return analyze(member)
    root,s=project(d)
    if action.startswith('estimate_'):
        from intake_quantity import dispatch as estimate
        return estimate(root,s,d,progress,cancel)
    if action in ('open','save'):
        linked=[]
        if not s['ready']:
            for row in catalog():
                if row['ready'] and all(row['selection'].get(k)==v for k,v in s['selection'].items()):
                    ref=checked(folder(DATA,row['key']))
                    if ref['sources']==s['sources']:linked.append(row)
        return dict(s,versions=[dict(id=v['id'],time=v['time'],deferred=len(v.get('omit',[])))for v in history(root)],path=str(root),files=sorted(s['sources']),linked=linked)
    if action=='folder':
        os.startfile(root)
        return {}
    if not s['ready']:
        from wizard_intake import dispatch as intake
        return intake(root,s,d,progress,cancel)
    if action=='run':
        progress('核对最近一次设备选择')
        return calculate(root,s,selections(root,d),progress,cancel)
    progress('核对所选版本与本地回执')
    book,index,_=restored(root,d['version'])
    if action=='result':
        r=view(book)
        prev=next((x for x in history(root)if x['id']==index['previous']),None)
        if prev:
            old=load(restored(root,prev['id'])[0]/'report.json')
            r['delta']=changes(r['totals'],old['totals'])
            r['diff']=index['counted']-sum(x['conditional'] or 0 for x in old['equipment'])
        return dict(report=r,index=index,allowed=load(root/'evidence/pieces.json')['choices'])
    if action=='export':
        parent=root/'导出'
        require(not parent.is_symlink() and not parent.is_junction(),'导出目录不可用')
        dest=folder(parent,secrets.token_hex(8))
        export(root,d['version'],dest)
        return dict(path=str(dest),destination=dest.name)
    if action=='open_export':
        parent=root/'导出'
        require(parent.is_dir() and not parent.is_symlink() and not parent.is_junction(),'导出目录不可用')
        dest=folder(parent,d['destination'])
        proof=dest/'回执.json'
        require(proof.is_file() and load(proof).get('receipt')==index.get('receipt')
                and index.get('receipt'),'导出与该版本不符，请重新导出')
        os.startfile(dest)
        return {}
    if action=='power':
        from power_extension import study
        return study(book,root/'inputs',project=root/'evidence/project.json',receipt=index['receipt'])

    from semantic_candidates import summarize_from_trial
    from semantic_knowledge import Knowledge
    db=Knowledge(root/'经验.sqlite')
    rows=summarize_from_trial(book)
    if action=='confirm':
        wanted=d['selected']
        require(wanted and all(type(i)is int and 0<=i<len(rows) for i in wanted),'请勾选原文')
        db.confirm([rows[i] for i in wanted],d['content'],d['reviewer'])
    elif action=='revoke':db.revoke(d['id'],d['reviewer'])
    else:require(action=='notes','操作不支持')
    from evidence_knowledge import explain_rows
    return dict(rows=rows,hints=[db.suggest(x)for x in rows],history=db.history(),knowledge=explain_rows(rows))


def upload(key,name,stream,size):
    root=folder(RUNS,key)
    require(not (root/'project-card.json').exists() and (root/'draft.json').is_file(),'请新建版本再导入')
    target=root/'inputs'/filename(name)
    require(0<size<=512*1024**2 and target.parent.resolve()==target.parent,'文件为空、无效或超过 512 MB')
    require(not any(p.name.casefold()==name.casefold() for p in target.parent.iterdir()),
            '文件同名，请新建项目后重试')
    with target.open('xb') as f:
        try:
            while size:
                block=stream.read(min(size,1024*1024))
                require(block,'传输中断，请重新导入')
                f.write(block)
                size-=len(block)
            f.flush()
        except Exception:
            f.close()
            target.unlink()
            raise
    return {}


def excel_ready():
    return EXCEL.is_file() and (NODE/'node_modules/@oai/artifact-tool/package.json').is_file()


def message(e):
    if isinstance(e,json.JSONDecodeError):return '项目记录格式损坏。原目录保留，可从备份恢复至新副本'
    if isinstance(e,PermissionError):return '当前用户读写受限，或文件正在使用。请关闭占用文件，或在个人目录另建副本'
    if isinstance(e,FileNotFoundError):return '资料或交付文件缺失，请核对项目目录及历史版本'
    if isinstance(e,FileExistsError):return '文件同名，请新建项目后重试'
    if isinstance(e,ValueError) and re.search('[一-龥]',str(e)):return str(e)[:300]
    return '未能完成。请检查资料、版本、剩余磁盘空间及依赖。未授予新数量。'


def prefs161(data=None):
    path=BUNDLE/'核图偏好.json'
    if data is None:
        if not path.exists() or path.is_symlink() or path.stat().st_size>60000:
            return {}
        try:
            value=load(path)
            return value if isinstance(value,dict) else {}
        except (OSError,ValueError):
            return {}
    require(type(data) is dict and len(json.dumps(data).encode())<=60000,'核图偏好过大')
    for k,value in data.items():
        if k in ('pro','welcome','quick'):
            valid=type(value) is bool
        elif k in ('height','digits'):
            valid=type(value) in (int,float) and (0<value<=5000 if k=='height' else value in (2,3,4,5,6))
        elif k=='last':
            valid=isinstance(value,str) and len(value)<=128
        else:
            valid=(bool(re.fullmatch(r'[0-9a-f.]{20,256}',k)) and type(value) is list and len(value)==3
                   and isinstance(value[2],str) and all(type(p) is list and len(p)==2 and
                   all(type(v) in (float,int) and abs(v)<1e12 for v in p) for p in value[:2]))
        require(valid,'视图偏好格式错误')
    tmp=BUNDLE/('视图-'+secrets.token_hex(10)+'.tmp')
    write(tmp,data)
    tmp.replace(path)
    return {}


def page_bytes():
    doc=PAGE.read_bytes()
    entry=os.getenv('CAD4_PAGE','')
    if os.getenv('CAD4_FROZEN'):
        label='已知图演练 · '+os.environ['CAD4_FROZEN']+' · '+os.environ.get('CAD4_ACTOR','')
        import html
        doc=doc.replace('本机运行　·　隔离试算'.encode(),html.escape(label).encode())
    doc=doc.replace(b'/*LANDING*/null',json.dumps(entry if entry in ('library','books','blind') else '').encode())
    for key,file in [('INTAKE','intake.html'),('REVIEW','review.js'),('BENCH','workbench.js'),('STUDIO','studio.js'),('NIGHT','night.js'),('MOVING','moving141.js'),('VERTICAL','vertical141.js'),('CSS14','night.css'),('TRACE15','trace15.js'),('TOOLS161','tools161.js'),('INTAKE15','intake15.js'),('LEARN','experience16.js'),('BOOK','reconcile16.js')]:
        doc=doc.replace(('<!--'+key+'-->').encode(),(HERE/file).read_bytes())
    return doc


class Window(BaseHTTPRequestHandler):
    def log_message(self,*args):pass

    def send(self,value,html=False):
        start=time.perf_counter()
        data=value if html else json.dumps(value,ensure_ascii=False,allow_nan=False,default=str,separators=(',',':')).encode()
        compressed = len(data)>100000 and 'gzip' in self.headers.get('Accept-Encoding','')
        if compressed:
            import gzip
            data=gzip.compress(data,compresslevel=1)
        self.send_response(200)
        if compressed:self.send_header('Content-Encoding','gzip')
        self.send_header('Server-Timing','encode;dur=%.3f'%((time.perf_counter()-start)*1000))
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Type',('text/html' if html else 'application/json')+'; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path=='/' and self.headers.get('Host')==self.server.host:self.send(page_bytes(),True)
        else:self.send_error(404)

    def do_POST(self):
        s=self.server
        if (self.path!='/api' or self.headers.get('Host')!=s.host or self.headers.get('Origin')!='http://'+s.host
                or self.headers.get('X-Session')!=TOKEN):return self.send_error(403)
        try:
            with s.lock:result=self.process(s)
        except Exception as e:
            print('操作未完成',type(e).__name__,str(e)[:160])
            result=dict(error=message(e))
        self.send(result)

    def process(self,s):
        length=int(self.headers['Content-Length'])
        if 'X-Name'in self.headers:
            from urllib.parse import unquote
            return upload(self.headers['X-Key'],unquote(self.headers['X-Name']),self.rfile,length)
        external=self.headers.get('X-Book16')=='1'
        require(0<length<=(24*1024*1024 if external else 65536),'请求格式不支持')
        d=json.loads(self.rfile.read(length))
        require(not external or d['action']=='reconcile16','请求类型有误')
        if d['action']=='preferences161':
            return prefs161(d.get('view'))
        if d['action'] in ('status','cancel'):
            require(d.get('task')==s.task,'操作已切换，请重新打开项目核对结果')
        if d['action']=='status':return s.state
        if d['action']=='cancel':
            s.cancel.set()
            return {}
        require('busy' not in s.state,'后台仍在核算，请稍候')
        if d['action']=='exit':
            threading.Thread(target=s.shutdown).start()
            return {}
        s.task=d.get('task')
        s.cancel.clear()
        def progress(label):
            s.state=dict(busy=label)
        def work():
            start=time.perf_counter()
            try:s.state=dict(done=dispatch(d,progress,s.cancel),server_ms=(time.perf_counter()-start)*1000)
            except Exception as e:
                print(type(e).__name__,str(e)[:180])
                s.state=dict(error=message(e))
        progress('校验项目与源文件')
        threading.Thread(target=work).start()
        return s.state


def main():
    import intake_index
    intake_index.parallel=True
    global SEED
    from trial_seed import read as read_seed
    if len(sys.argv)==2:
        SEED=read_seed(BUNDLE,sys.argv[1])
    if not excel_ready() or not PAGE.is_file():
        sys.exit('缺少本机 Excel 或页面组件，请检查交付目录')
    # One writer per personal workspace. Kernel lock releases even after abnormal exit.
    if os.name=='nt':
        import msvcrt
        lock=safe_child(BUNDLE/'会话锁').open('a+b')
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            print('该项目已在运行。请返回原来的浏览器标签或启动窗口，同一份工作不能重复打开。',flush=True)
            if os.getenv('CAD4_AUTOTEST')!='1':
                import ctypes
                ctypes.windll.user32.MessageBoxW(None,'请返回原浏览器标签。已关闭标签时，可从原启动窗口复制本机地址。','项目已打开',64)
            return
    with ThreadingHTTPServer(('127.0.0.1',0),Window)as server:
        server.host='127.0.0.1:'+str(server.server_port)
        server.state={}
        server.task=None
        server.cancel=threading.Event()
        server.lock=threading.Lock()
        url='http://'+server.host+'/#'+TOKEN
        print('住宅强电 · 仅本机访问，保持本窗口开启。若浏览器未自动打开，请复制以下地址。')
        print(url,flush=True)
        if os.getenv('CAD4_AUTOTEST')!='1':webbrowser.open(url)
        server.serve_forever()


if __name__=='__main__':main()
