"""Personal hints; the workbench alone can validate and save material edits."""
from pathlib import Path
import gzip
import json
import os
import re
import math

from decimal import Decimal
from experience16 import caution,validate_case,Library,entry,stamp,need,canonical


def roots(bundle):
    # Practice and recovered copies do not inherit the live user's store.
    b=Path(bundle)
    if os.getenv('CAD4_AUTOTEST')=='1' and os.getenv('CAD4_TEST_HOME'):
        personal=Path(os.environ['CAD4_TEST_HOME'])/'工程经验-V1.6A.1'
    else:
        personal=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'MEP-Manager'/'工程经验-V1.6A.1'
    frozen=os.getenv('CAD4_FROZEN','')
    isolated=not (b/'发行版本.txt').is_file() or not b.name.startswith('我的核量台-')
    if frozen or isolated:
        need(frozen in ('','K0','K1'))
        return b/'独立经验'/(frozen or '练习')/stamp(os.getenv('CAD4_ACTOR',''))[:12],False
    return personal,True


def library(bundle):
    root,write=roots(bundle)
    pointer=root/'选择.json'
    active=root
    if write and pointer.is_file():
        for name in json.loads(pointer.read_bytes()):
            need(re.fullmatch('恢复-[a-f0-9]{12}',name))
            active=active/name
            need(active.resolve()==active.absolute() and (active/'工程经验.sqlite3').is_file())
    lib=Library(active)
    seed=Path(bundle)/'app/seed.gz'
    if seed.exists() and os.getenv('CAD4_FROZEN')!='K0':
        # No mutable session results are trusted as historical facts.
        with lib.open() as db:
            done=db.execute("SELECT value FROM meta WHERE k='seedfile'").fetchone()
        import hashlib
        pin=hashlib.sha256(seed.read_bytes()).hexdigest()
        if done!=(pin,):
            s=json.loads(gzip.decompress(seed.read_bytes()))
            need(stamp(s['rows'])==s['batch'])
            lib.migrate(s['rows'],s['batch'])
            with lib.open() as db:
                db.execute("INSERT OR REPLACE INTO meta VALUES('seedfile',?)",(pin,))
    if os.getenv('CAD4_FROZEN'):
        with lib.open() as db:
            data=[json.loads(s) for s, in db.execute('SELECT data FROM journal ORDER BY n')]
            for x in data:
                need(x.pop('version')==1,'冻结经验已有人工修改')
                x.pop('change')
                x.pop('when')
            if os.environ['CAD4_FROZEN']=='K0':
                need(not data,'空白环境已有经验，停止演练')
            else:
                need(seed.is_file() and stamp(data)==json.loads(gzip.decompress(seed.read_bytes()))['batch'],
                     '冻结经验与版本不符，停止演练')
    return lib,write


def scope_of(h):
    vals=h.get('scope') or h.get('selection') or {}
    return {**{k:vals.get(k) for k in ('project','building','floor','layout','revision','dxf','sheet','dwelling')},
            'instance':h.get('instance'),'sources':h.get('sources')}


def effect(a):
    return a.get('reason') or a.get('reviewer') or '个人操作，仅供核对'


def record(lib,space,scope,sequence,op,delta,source,last=None):
    ids=[]
    prefix=space
    for choice in sequence:
        item=['choice',prefix,choice]
        ids.append(item)
        prefix=stamp(item)
    added=[]
    if ids and op not in ('undo','redo','jump'):
        x=sequence[-1]
        rejected=x.get('status') in ('确认排除','暂缓') or op in ('remove_quantity','delete') or x.get('mode')=='exclude'
        if op=='group161':
            rejected=any(i['op']=='remove_quantity' or i.get('status') in ('确认排除','暂缓') for i in x['items'])
        title={'group161':'同批线路决定','circuit':'指定回路','note':'线路取舍与回路建议','mount_rule':'设备安装调整','device_move':'移动设备','apply':'采用接续建议',
               'height':'端部改高','split':'拆分','merge':'合并','save':'新调查确认',
               'batch_mount':'同类安装调整','run':'图示件取舍'}.get(op,op)
        row=entry(ids[-1],title,effect(x),source,scope,dict(before=last,after=x,delta=delta),
                  '错误案例' if rejected else '个人经验','E' if rejected else 'D',
                  workspace=space,assumption=True)
        added.append(row)
    return lib.events(space,{stamp(x)for x in ids},added)


def capture(bundle,d,h):
    op=d['action']
    if not isinstance(h,dict) or not roots(bundle)[1] or h.get('mirror') or h.get('acknowledged'):
        return
    if op=='apply_change':
        def saved(e):
            return e.get('op') not in ('sketch','simulate','draft','device','delete') and e.get('mode')!='trial'
        actions=[x for x in h.get('_actions16',h['adjustments']) if saved(x)]
        edit=h['log'][-1]
        target=edit['edit'].get('id')
        device=next((e for e in h['equipment'] if e.get('uid')==target),None)
        route=next((r for r in h['routes'] if r['id']==target),None)
        src=dict(key=h['key'],revision=h['revision_id'],target=target,
                 change=h.get('device_edits',{}).get(target),
                 device=device,route=route,version=h['version'])
        seen=record(library(bundle)[0],stamp(['desk',str(bundle),h['key'],h['uid']]),scope_of(h),
                    actions,edit['edit']['op'] if saved(edit['edit']) else 'jump',edit['delta'],src,h.get('prior16'))
    elif op in ('estimate_save','estimate_undo','estimate_redo','estimate_floor_save','estimate_floor_undo','estimate_floor_redo'):
        source=dict(key=d['key'],token=h['token'],basis=h.get('basis'),labels=h.get('labels'))
        seq=h['revisions'][:h['cursor']]
        homes=[scope_of(x) for x in h.get('homes',[]) if not x.get('mirror')]
        sc=scope_of(h)
        previous=h.get('previous_choice')
        if homes:
            sc.update(project=homes[0]['project'],homes=homes)
            def original(state):
                return {m['instance']:{k:v for k,v in state['choices'][m['instance']].items() if k!='reviewer'} for m in homes}
            baseline=original(h['initial_choice'])
            compact=[]
            for state in seq:
                clean=original(state)
                if clean!=(compact[-1] if compact else baseline):
                    compact.append(clean)
            previous=original(previous) if previous else baseline
            seq=compact
            if op.endswith('save') and previous==(seq[-1] if seq else baseline):
                return
        else:
            compact=[]
            for choice in seq:
                clean={k:v for k,v in choice.items() if k!='reviewer'}
                if not compact or clean!=compact[-1]:
                    compact.append(clean)
            seq=compact
            if op.endswith('save') and previous and seq and {k:v for k,v in previous.items() if k!='reviewer'}==seq[-1]:
                return
        seen=record(library(bundle)[0],stamp(['survey',str(bundle),d['key'],h.get('instance'),bool(homes)]),
                    sc,seq,op.split('_')[-1],h.get('delta'),source,previous)
    elif op=='run' and '_count16' in h:
        info=h.pop('_count16')
        seen=record(library(bundle)[0],stamp(['omit',str(bundle),d['key']]),info['scope'],
                    [info['choice']] if info['choice']['omit'] else [],op,info['delta'],info['source'],info['before'])
    else:
        return
    h['learning16']='已记录为个人候选' if seen else '已同步学习状态，未新增经验'


def contour(paths,origin,scale=1,angle=0,mirror=False):
    """Local strokes and radii in drawing units. An absent primitive stays absent."""
    need(math.isfinite(scale) and scale>0)
    c,s=math.cos(angle),math.sin(angle)
    def pt(p):
        x,y=(p[0]-origin[0])/scale,(p[1]-origin[1])/scale
        return [round((-1 if mirror else 1)*(x*c+y*s),4),round(-x*s+y*c,4)]
    return sorted([[q['kind'],[pt(v) for v in q['points']],round(q['radius']/scale,4) if q.get('radius') else None]
                   for q in paths],key=canonical)


def feature(h,d,views=()):
    sheet=d.get('sheet')
    ref=next((x for x in views if x['sheet']==sheet),{})
    hits=[x for x in ref.get('devices',[])if x['id']==d['id'] and str(x.get('area'))==str(h['scope']['layout'])]
    obj=hits[0] if len(hits)==1 else {}
    xy=obj.get('local')
    graphic=[]
    nearby=[]
    if xy:
        for pts in ref['strokes'][:ref.get('architecture_start')]:
            if pts and all(abs(q[0]-xy[0])<=250 and abs(q[1]-xy[1])<=250 for q in pts):
                graphic.append(dict(kind='segment' if len(pts)==2 else 'trace',points=pts))
        nearby=[q[2]for q in ref['texts']if math.dist(q[:2],xy)<=500][:12]
    ids={d['id'],*(q[1] for q in d.get('aliases',[]))}
    circuits=sorted({r['circuit']for r in h['routes']if r.get('circuit') and ids.intersection(r.get('contacts',[]))})
    label=' '.join(str(d.get(k) or '')for k in ('legend','model','category','raw'))
    attrs=re.findall(r'\d+(?:\.\d+)?\s*(?:A|V|P|极|孔)|防溅|安全型|带盖|明装|暗装|吸顶|壁装',label,re.I)
    rule=h.get('mount_sheet',{}).get(d['uid'],{})
    from installation_height import installation
    return dict(category=d.get('category'),model=d.get('model'),legend=d.get('legend'),layer=obj.get('layer'),
                attributes=sorted(set(attrs)),room=d.get('room'),circuits=circuits,wall=d.get('wall_direction'),
                installation=rule.get('rule') or installation(h,d),point=xy,nearby=nearby,contacts=sorted(ids),shape=contour(graphic,xy)if xy else [],
                source=scope_of(h),sheet=sheet,uid=d['uid'],handle=d['id'])


def relation(a,b):
    keys=('category','model','legend','layer','attributes','shape','wall','room','circuits','installation','nearby')
    same=[k for k in keys if a.get(k) and a[k]==b.get(k)]
    diff=[k for k in keys if a.get(k) and b.get(k) and a[k]!=b[k]]
    if set(diff)&{'category','model','legend','layer','attributes'}:
        state='存在冲突'
    elif not {'category','model','legend'}<=set(same):
        state='需要人工复核'
    elif 'shape' in same and 'layer' in same and not set(diff)&{'wall','room','circuits'}:
        state='高度一致'
    else:
        state='部分一致'
    return dict(state=state,same=same,different=diff)


def local_exception(h,uid):
    rule=h.get('mount_rules',{}).get(uid,{})
    return any(k not in ('height_m','reason_text','point','datum','source') for k in rule)


def permits_mount(h,d,a):
    """All selected objects including the seed are rechecked at execution."""
    from installation_height import observed, changed
    uid=d['uid']
    if changed(h,d) or local_exception(h,uid):
        return False
    rules=[]
    if d.get('mount') or d.get('installation_attributes'):
        rules.append(observed(d))
    if h.get('mount_rules',{}).get(uid):
        rules.append(h['mount_rules'][uid])
    from manual_quantity import metres
    height=metres(a['height'])
    return all(not r.get('reason') and r.get('height_m') is not None and
               (r.get('point'),r.get('datum'))==(a['point'],a['datum']) and
               Decimal(str(r['height_m']))==height for r in rules)


def references(lib,h,d):
    """Exact named symbol observations and scoped height hints, never approval."""
    from installation_height import changed
    from editor_levels import admitted
    hints=[]
    warnings=[]
    categories=set()
    heights=set()
    scope=scope_of(h)
    uid=d['uid']
    model,legend=d.get('model'),d.get('legend')
    result=dict(rows=hints,warnings=warnings,category=None,height=None,automatic=False)
    if not model or not legend or h.get('mirror') or changed(h,d):
        return result
    with lib.open() as db:
        rejected=set()
        for raw, in db.execute("SELECT data FROM latest WHERE json_extract(data,'$.approved')=0"):
            rec=json.loads(raw)
            if rec['active'] and rec['enabled'] and rec['scope'].get('target')==uid and all(
                    rec['scope'].get(k)==scope.get(k) for k in ('project','dxf','layout','sheet','instance')):
                rejected.add(rec['source']['rule'])
        for raw, in db.execute("""SELECT data FROM latest WHERE
                json_extract(data,'$.category') IN ('图形识别','错误案例','冲突失效')
                OR json_extract(data,'$.grade')='E' OR json_extract(data,'$.workspace') IS NOT NULL
                ORDER BY n DESC"""):
            row=json.loads(raw)
            validate_case(row)
            if (not row['active'] or not row['enabled'] or 'approved' in row or
                    '演练' in row['source'].get('origin','')):
                continue
            warning=caution(row)
            if not warning and (row['grade']!='D' or row['id'] in rejected):
                continue
            src=row['source']
            local='workspace' in row
            device=src.get('device') if local else row['facts'].get('device')
            if not isinstance(device,dict) or device.get('model')!=model or device.get('legend')!=legend:
                continue
            if local and not (scope['project'] and scope['dxf'] and scope==row['scope']):
                continue
            # Negative evidence never needs positive device admission to raise a warning.
            if warning:
                warnings.append('相同型号与图例存在错误、排除或冲突记录，暂停推荐。'+row['text'])
            elif not admitted(device) or not device.get('category'):
                continue
            elif local:
                edit=row['facts']['after']
                if edit.get('op') in ('mount_rule','batch_mount'):
                    if (edit.get('confirmed') is not True or edit.get('point')!='底边' or edit.get('datum')!='完成面'
                        or edit.get('mode')=='single' or any(edit.get(k) not in ('',None)
                        for k in ('side','top','finish','slab','offset','box_height','ceiling'))
                        or device.get('category')!=d.get('category') or d.get('room')!=device.get('room')
                        or not admitted(d) or edit.get('id')!=device.get('uid') or
                        (edit['op']=='batch_mount' and edit['id'] not in edit.get('ids',[]))):
                        continue
                    n=str(edit.get('height'))
                    if not re.fullmatch(r'[0-9]{1,2}(?:\.[0-9]{1,12})?',n):
                        continue
                    heights.add(Decimal(n))
                elif edit.get('op')=='device_move' and edit.get('category') and edit['category']!=device['category']:
                    warnings.append('同一图例曾由用户改为'+edit['category']+'，原图类别保留，需独立核对')
                else:
                    continue
            else:
                if not (src.get('sha256') and src.get('entity')==device.get('id') and row['scope'].get('project')):
                    continue
                categories.add(device['category'])
            hints.append(dict(id=row['id'],grade=row['grade'],warning=warning,version=row['version'],title=row['title'],text=row['text'],
                              scope=row['scope'],source=src,why='型号、图例文字相同，仅作复核线索'))
    if categories:
        if len(categories)>1 or d.get('category') and d['category'] not in categories:
            warnings.append('历史类别与现图或其他历史记录冲突，暂停推荐')
        else:
            result['category']=next(iter(categories))
    if len(heights)>1:
        warnings.append('历史安装高度不唯一，请核对原始记录')
    if heights and (d.get('mount') or d.get('installation_attributes') or h.get('mount_rules',{}).get(uid)):
        warnings.append('本图有安装说明或人工例外，停止沿用旧高度')
    if warnings:
        result['category']=None
    elif heights and not local_exception(h,uid):
        result['height']=format(next(iter(heights)),'f')
    return result


def candidates(h,uid,bundle=None):
    items=h['equipment']
    device,=[d for d in items if d['uid']==uid]
    views=h['drawing']['views']
    sample=feature(h,device,views)
    rows=[]
    from editor_levels import admitted
    from installation_height import changed
    for d in items:
        if d['uid']==uid or not (d.get('category') and d['category']==device.get('category')
                                  or d.get('legend') and d['legend']==device.get('legend')):
            continue
        f=feature(h,d,views)
        rel=relation(sample,f)
        eligible=(not local_exception(h,d['uid']) and not changed(h,d) and not changed(h,device)
                  and admitted(device) and admitted(d) and rel['state'] in ('高度一致','部分一致'))
        if eligible and (d.get('legend_id')!=device.get('legend_id') or d.get('sheet')!=device.get('sheet')):
            eligible=False
            rel['state']='图幅或图例编号不同，单独核对'
        if eligible and (d.get('mount') or d.get('installation_attributes') or h.get('mount_rules',{}).get(d['uid'])):
            if f['installation'].get('reason') or any(f['installation'].get(k)!=sample['installation'].get(k)
                    for k in ('height_m','point','datum')):
                eligible=False
                rel['state']='安装依据不同，单独核对'
        rows.append(dict(**rel,item=f,eligible=bool(eligible and not h.get('mirror'))))
    result=dict(sample=sample,rows=rows)
    if bundle is not None:
        result['references']=references(library(bundle)[0],h,device)
    return result


def advise(lib,scope,query):
    # Cross-project text discovery is not a transfer of approval.
    need(isinstance(query,str) and len(query.strip())>=2,'至少输入两个字的工程关键词')
    with lib.open() as db:
        rejected={json.loads(s)['source']['rule'] for s, in db.execute(
            "SELECT data FROM latest WHERE json_extract(data,'$.approved')=0") if json.loads(s)['scope']==scope and json.loads(s)['enabled'] and json.loads(s)['active']}
        rows=[]
        for s, in db.execute("SELECT data FROM latest WHERE instr(lower(data),lower(?))>0 ORDER BY json_extract(data,'$.grade')='E' DESC, json_extract(data,'$.workspace') IS NOT NULL DESC,n DESC",(query.strip(),)):
            row=json.loads(s)
            validate_case(row)
            if not row['enabled'] or not row['active'] or 'approved' in row or row['category'] in ('合同规则','冲突失效'):
                continue
            if row['id'] in rejected or '演练' in row['source'].get('origin',''):
                continue
            sc=row['scope']
            diff=[k for k in set(sc)|set(scope) if sc.get(k)!=scope.get(k)]
            rows.append(dict(item=row,why='检索词匹配 · '+query,unverified=sorted(diff),target=scope,
                             caution=caution(row),status='错误案例 · 请先排查，不能直接采纳' if caution(row) else
                             '范围不同，只查原始裁定' if diff and row['grade'] in ('B','C') else
                             '待核来源，不能直接采纳' if row['grade']=='F' else '仅提示，须核当前图与范围',automatic=False,delta=None))
            if len(rows)==20:break
        return rows


def handle(bundle,d):
    lib,write=library(bundle)
    mode=d['mode']
    if mode=='list':
        x=lib.listing(d.get('q',''),d.get('group',''),d.get('page',0),d.get('project',''))
        return dict(x,writable=write,learning=write and x['learning'],backups=lib.backups())
    if mode=='history':return dict(rows=lib.history(d['id']))
    if mode=='find':return dict(rows=advise(lib,d['scope'],d['q']))
    need(write,'练习与冻结环境禁止修改个人经验')
    if mode=='feedback':
        return lib.feedback(d['id'],d['v'],d['scope'],d['accept'],d['reason'])
    if mode=='toggle':
        lib.toggle(d['on'])
        return {}
    if mode=='backup':
        return lib.backup(d.get('incremental') is True)
    if mode=='restore':
        restored=lib.restore(d['name'])
        # Check seed compatibility before switching the active pointer.
        seed=Path(bundle)/'app/seed.gz'
        if seed.is_file():
            batch=json.loads(gzip.decompress(seed.read_bytes()))
            need(stamp(batch['rows'])==batch['batch'])
            target=Library(restored['root'])
            target.migrate(batch['rows'],batch['batch'])
            restored['total']=target.listing()['total']
        root=roots(bundle)[0]
        file=root/'选择.json'
        tmp=file.with_suffix('.'+os.urandom(8).hex()+'.tmp')
        tmp.write_text(canonical(list(Path(restored['root']).relative_to(root).parts)),encoding='utf8')
        tmp.replace(file)
        return restored
    return lib.change(d['id'],d['v'],mode,d.get('value'))
