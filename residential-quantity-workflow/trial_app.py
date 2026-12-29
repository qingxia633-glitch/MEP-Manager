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
    for f in sorted(folder.iterdir()):
        require(f.is_file() and not f.is_symlink() and f.stat().st_nlink==1,'资料必须为独立文件')
        rows[filename(f.name)]=digest_file(f)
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
    require(spec['version']==1 and inputs(root/'inputs')==spec['sources'],'来源已变，请重新导入并核查')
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
    return dict(id=trial.name)


VERIFIED=set()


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
    if key not in VERIFIED:
        with tempfile.TemporaryDirectory()as tmp:
            cmd=command(root,spec,record['omit'],Path(tmp))
            check=subprocess.run(cmd+['--verify',str(book),'--receipt',record['receipt']],
                                 capture_output=True,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            require(not check.returncode and json.loads(check.stdout)['verified'] and checked(root)==spec,
                    '从原始资料重放失败，旧版本未通过核验，请重新计算')
        VERIFIED.add(key)
    return book,record,spec

def catalog():
    rows=[]
    for base in (DATA,RUNS):
        if not base.is_dir():continue
        for p in base.iterdir():
            if not re.fullmatch('[0-9a-f]{16}',p.name):continue
            root=folder(base,p.name)
            if not (root/'project-card.json').is_file():continue
            try:
                s=load(root/'project-card.json')
                h=history(root)
                rows.append(dict(key=p.name,name=s['name'],selection=s['selection'],ready=base==DATA,
                                 time=h[0]['time']if h else (root/'project-card.json').stat().st_mtime,versions=len(h)))
            except (OSError,ValueError,KeyError,TypeError):
                rows.append(dict(key=p.name,name='项目记录损坏',time=0,selection={},ready=False,versions=0))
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
        write(root/'project-card.json',dict(data,sources=inputs(root/'inputs')))
    s=checked(root)
    require(s['ready']==(base==DATA),'项目类型不正确')
    return root,s


def dispatch(d,progress,cancel):
    action=d['action']
    if action=='list':return dict(rows=catalog(),excel=excel_ready(),path=str(BUNDLE))
    if action=='create':return create(d)
    root,s=project(d)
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
        from wizard import preview,survey
        source=root/'inputs'
        progress('识别图纸 · 查找图框和项目依据')
        if action=='preview':return preview(source,s['selection'])
        if action=='read':
            result=read_survey(folder(root/'history',d['version']),s)
            review=result['review']
            fresh=survey(source,s['selection'],review['token'],review['answers'],review['reviewer'] or '')
            require(fresh['status']=='surveyed' and key_of(fresh)==key_of(result),'调查重放不一致')
            return fresh
        require(action=='survey','新资料先完成图纸调查，不沿用其他住户的审核')
        result=survey(source,s['selection'],d['token'],d['answers'],d['reviewer'])
        if result.get('status')=='surveyed':
            run=folder(root/'history',secrets.token_hex(8))
            with publish(run)as stage:
                require(checked(root)==s and not cancel.is_set(),'已取消或来源已变化')
                write(stage/'survey.json',result)
                write(stage/'index.json',dict(time=time.time(),inputs=key_of(s),survey=key_of(result)))
        return result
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
    return dict(rows=rows,hints=[db.suggest(x)for x in rows],history=db.history())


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
    if isinstance(e,PermissionError):return '无法读写目录，请检查文件是否正在使用及保存位置'
    if isinstance(e,FileNotFoundError):return '资料或交付文件缺失，请核对项目目录及历史版本'
    if isinstance(e,FileExistsError):return '文件同名，请新建项目后重试'
    if isinstance(e,ValueError) and re.search('[一-龥]',str(e)):return str(e)[:300]
    return '未能完成。请检查资料、版本、剩余磁盘空间及依赖。未授予新数量。'


class Window(BaseHTTPRequestHandler):
    def log_message(self,*args):pass

    def send(self,value,html=False):
        data=value if html else json.dumps(value,ensure_ascii=False,allow_nan=False,default=str).encode()
        self.send_response(200)
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Type',('text/html' if html else 'application/json')+'; charset=utf-8')
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path=='/' and self.headers.get('Host')==self.server.host:self.send(PAGE.read_bytes(),True)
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
        require(0<length<=65536,'请求格式不支持')
        d=json.loads(self.rfile.read(length))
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
            try:s.state=dict(done=dispatch(d,progress,s.cancel))
            except Exception as e:
                print(type(e).__name__,str(e)[:180])
                s.state=dict(error=message(e))
        progress('校验项目与源文件')
        threading.Thread(target=work).start()
        return s.state


def main():
    if not excel_ready() or not PAGE.is_file():
        sys.exit('缺少本机 Excel 或页面组件，请检查交付目录')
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
