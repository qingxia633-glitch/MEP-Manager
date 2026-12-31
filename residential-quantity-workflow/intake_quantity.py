"""Source-only circuit budget scenarios. See QUANTITY-V15.md."""
from collections import defaultdict
from decimal import Decimal as D, localcontext
import json
import os
import secrets
import threading
import time

from delivery_integrity import publish
from dwelling_input import load
from socket_budget import require, key_of


def _labels():
    from circuit_takeoff import DECISIONS
    return dict(DECISIONS)


def _read(root,selection,instance):
    from circuit_takeoff import investigate
    return investigate(root,selection,instance)


def _choice(values,options):
    require(type(values) is list and all(type(x) is str and x in options for x in values)
            and len(values)==len(set(values)), '核对范围已变化或重复，请重新选择')
    return set(values)


def _money(rows):
    return {k:format(m,'f') for k,m in rows.items()}


def validate_report(data,spec,instance):
    proof=data['proof']
    sources=list(proof['sources'].values())
    require(data['version']=='residential-circuit/1' and proof['instance']==instance==data['group']['id']
            and proof['selection']==spec['selection'] and len(sources)==len(spec['sources'])
            and {item['file']:item['sha256'] for item in sources}==spec['sources'],
            '请重新核对户位、图纸和调查版本')
    invalid=set()
    for e in data['events']:
        if e['kind']=='allowance':
            k=e['edge']
            port=proof['power'].get(k,{})
            i=port.get('direction')
            pts=port.get('contacts',[])
            if not (type(i) is int and i in (0,1) and len(pts)==2 and i==e['end']
                    and list(pts[i])==[e['device']] and e['device'] not in pts[1-i]):
                invalid.add(k)
    return invalid


def invalid_ports(events,proof):
    lines={e['edge']:e for e in events if e['kind']=='horizontal'}
    missing=set()
    for e in events:
        if e['kind']!='vertical':
            continue
        edge,i=e['edge'],e['end']
        contacts=proof['power'].get(edge,{}).get('contacts',[])
        try:
            with localcontext() as ctx:
                ctx.prec=500
                valid=(type(i) is int and i in (0,1) and len(contacts)==2
                       and list(contacts[i])==[e['device']] and edge in lines
                       and all(lines[edge].get(k)==e.get(k) for k in ('sheet','panel','circuit','wire','pipe'))
                       and set(e['requires'])>=set(lines[edge]['requires'])|{'bottom'}
                       and abs(D(e['from_m'])-D(e['to_m']))==D(e['m']))
        except (ArithmeticError,KeyError,TypeError,ValueError):
            valid=False
        if not valid:
            missing.add(e['id'])
    return missing


def summarize(events, decisions, hold, drop, invalid=(), ports=(), *, outside=()):
    """Reduce freshly derived events. No external result or amount is accepted by dispatch."""
    from circuit_patterns import laying_pair
    identifiers={e['id'] for e in events}
    require(len(identifiers)==len(events),'重复事件')
    paused,excluded=_choice(hold,identifiers),_choice(drop,identifiers)
    require(not paused & excluded,'不能同时暂缓和排除')
    selected=set(decisions)
    seen=set()
    reserves=defaultdict(list)
    for e in events:
        kind,edge,core=e['kind'],e['edge'],e['core']
        mandatory={'scope','schedule'}
        mandatory.update(dict(vertical=['bottom'],allowance=['allowance'],gap=['crossing']).get(kind,[]))
        if kind=='vertical' and 'laying' in e:
            side=laying_pair(e['laying'])
            require(side,'端部敷设方式未核')
            if side=='CC/WC':
                mandatory.add('ceiling')
        if 'laundry' in e['requires']:
            mandatory.add('crossing')
        require(type(e['requires']) is list and mandatory<=set(e['requires'])
                and len(e['requires'])==len(set(e['requires'])) and e['evidence'] and edge and e['circuit'] and e['wire']
                and kind in ('horizontal','gap','allowance','vertical'),'缺少依据或未知分量')
        amount=D(e['m'])
        require(amount.is_finite() and amount>0 and
                all(D(x)==amount for x in e['wire_m'].values()),'分量与芯长不一致')
        if kind=='allowance':
            require(core in ('L','N','PE') and set(e['wire_m'])=={core} and e['pipe_m'] is None
                    and e['device'],'箱端预留不计管，逐芯核对')
            reserves[e['circuit'],e['device']].append(e)
            key=(kind,e['device'],e['circuit'],core)
        else:
            require(not core and e['pipe'] and e['pipe_m'] is not None and D(e['pipe_m'])==amount
                    and set(e['wire_m'])=={'L','N','PE'},'请核对本支管及三芯规格')
            key=(kind,tuple(sorted(edge.split('/'))))
            if kind=='vertical':
                require(e['device'] and type(e['end']) is int and e['end'] in (0,1),'未核端部')
                key+=(e['end'],)
        require(key not in seen,'实体路径或端部重复')
        seen.add(key)
    unavailable={e['edge'] for e in events if e['kind']=='horizontal' and e['id'] in paused|excluded}
    incomplete={e['id'] for e in events if e['kind']!='horizontal'
                and unavailable.intersection(e['edge'].split('/'))}
    incomplete.update(ports)
    links={e['edge']:e for e in events if e['kind']=='horizontal'}
    for e in events:
        if e['kind'] in ('gap','vertical'):
            parents=e['edge'].split('/')
            if (len(set(parents))!=len(parents) or len(parents)!=(2 if e['kind']=='gap' else 1)
                    or any(p not in links or any(links[p].get(k)!=e.get(k)
                           for k in ('sheet','panel','circuit','pipe','wire','laying'))
                           or not set(links[p]['requires'])<=set(e['requires']) for p in parents)):
                incomplete.add(e['id'])
    # The crossing is a prerequisite for the washer branch, never the reverse.
    branches=defaultdict(list)
    for e in events:
        if 'crossing' in e['requires']:
            branches[e.get('sheet'),e.get('panel'),e['circuit']].append(e)
    for group in branches.values():
        tail={e['id'] for e in group if 'laundry' in e['requires']}
        main={e['id'] for e in group}-tail
        if sum(e['kind']=='gap' for e in group)!=1 or main & (paused|excluded|incomplete):
            incomplete.update(main|tail)
        if tail & (paused|excluded|incomplete):
            incomplete.update(tail)
    for group in reserves.values():
        feed=links.get(group[0]['edge'])
        if (not feed or feed['edge'] in invalid or not set(feed['requires'])<=set(group[0]['requires']) or any(
                e.get(k)!=feed.get(k) for e in group for k in ('circuit','panel','sheet','wire'))):
            incomplete.update(e['id'] for e in group)
        if (len(group)!=3 or any(type(e['end']) is not int or e['end'] not in (0,1) for e in group)
                or len({(e['edge'],e['end'],e['wire'],D(e['m']),tuple(sorted(e['requires'])))
                                  for e in group})!=1 or any(e['id'] in paused|excluded for e in group)):
            incomplete.update(e['id'] for e in group)
    counts,offer=defaultdict(D),defaultdict(D)
    rows=[]
    with localcontext() as ctx:
        ctx.prec=500
        for e in events:
            k=e['id']
            state=('excluded' if k in excluded else 'held' if k in paused else 'incomplete' if k in incomplete
                   else 'confirmed' if k not in outside and selected.issuperset(e['requires']) else 'suggested')
            rows.append(dict(e,status=state))
            if state not in ('confirmed','suggested'):
                continue
            target=counts if state=='confirmed' else offer
            if e['pipe_m'] is not None:
                target[e['pipe']]+=D(e['pipe_m'])
            target[e['wire']]+=sum(map(D,e['wire_m'].values()))
        totals={k:counts.get(k,D(0))+offer.get(k,D(0)) for k in sorted(set(counts)|set(offer))}
    return dict(events=rows,counted=_money(counts),suggested=_money(offer),potential=_money(totals),
                mode='C' if paused or excluded or len(selected)>5 or selected-{'scope','schedule','bottom','arms','allowance'}
                else 'B' if selected else 'A',formal_quantity=None,purchase_quantity=None,
                actual_panel_allowance=None,complete=None)


def _digest(data):
    return key_of(json.loads(json.dumps(data,ensure_ascii=False,default=str,allow_nan=False)))


def _observation_key(root,spec,kind):
    """Version, current file hashes + file identity. Decisions are always replayed separately."""
    actors=[os.environ.get(k) for k in ('CAD4_FROZEN','CAD4_ACTOR','CAD4_MODE')]
    files=[]
    for name in sorted(spec['sources']):
        st=(root/'inputs'/name).stat()
        files.append([name,st.st_ino,st.st_mtime_ns,st.st_size])
    return _digest(['native-survey/1.6A.1',str(root.resolve()),spec,kind,_labels(),actors,files])


def _observe(cache,key,spec,scan):
    """Retain immutable observations only, never user decisions or billable amounts."""
    from circuit_takeoff import _meters, _reserve, CORES
    from copy import deepcopy
    # Only a native, supported DXF scan can be remeasured from primitive observations.
    if not any(name.lower().endswith('.dxf') for name in spec['sources']):
        return deepcopy(scan())
    with localcontext() as ctx:
        ctx.prec=220
        frozen=cache.get(key)
        cold=frozen is None
        if cold:
            data=scan()
            raw=deepcopy(data)
            for report in raw[0]:
                for e in report['events']:
                    for field in ('m','wire_m','pipe_m','status'):
                        e.pop(field,None)
                laundry=report['proof'].get('laundry')
                if laundry:
                    laundry['parts']=[part[:2] for part in laundry['parts']]
            frozen=json.dumps(raw,ensure_ascii=False,allow_nan=False,default=str).encode('utf8')
        rows=json.loads(frozen)
        for report in rows[0]:
            proof=report['proof']
            if proof.get('laundry'):
                for part in proof['laundry']['parts']:
                    part.append(str(_meters(proof['power'][part[0]])))
            for e in report['events']:
                core=e['core']
                if e['kind']=='allowance':
                    row,=[r for r in proof['rows'] if (r['panel'],r['label'])==(e['panel'],e['circuit'])]
                    amount=_reserve(row,proof['profile'])[core]
                elif e['kind']=='vertical':
                    amount=abs(D(e['from_m'])-D(e['to_m']))
                else:
                    amount=_meters(proof['power'][e['edge']])
                m=str(amount)
                e.update(m=m,pipe_m=None if core else m,
                         wire_m=dict.fromkeys([core] if core else CORES,m),status='suggested')
        if cold:
            require(_digest(rows)==_digest(data),'原始观测重算不一致，请重新调查')
            cache.clear()
            cache[key]=frozen
        return rows


def _history(store,pin,initial=None,*,inherited=None):
    actions=[]
    witnessed=False
    cursor=0
    last=None
    for i,path in enumerate(sorted(store.iterdir()) if store.exists() else []):
        require(path.name==f'{i:06}.json' and path.is_file() and path.resolve()==path
                and path.stat().st_nlink==1,'请核对审核历史文件')
        record=load(path)
        digest=record.pop('digest')
        require(record['origin']==pin and record['prior']==last and _digest(record)==digest,
                '图版、证据、户位或审核历史已变动，请保留旧项目并重新调查')
        expected={'op','prior','origin','choice','at'}
        if i==0 and initial is not None:
            expected.add('initial')
            require(record['initial']==initial,'初始审核记录已变化')
        require(set(record)==expected,'审核记录含未知字段或缺少来源')
        op=record['op']
        if op=='save':
            state=record['choice']
            if initial is not None:
                previous=actions[cursor-1] if cursor else initial
                names=state.get('choices')
                reviewer=state.get('reviewer')
                require(set(state)=={'choices','reviewer'} and type(reviewer) is str
                        and 0<len(reviewer.strip())<=80 and type(names) is dict and
                        names.keys()==initial['choices'].keys(),'整层核对记录或核对人无效')
                for instance,choice in names.items():
                    if choice!=previous['choices'][instance]:
                        require(choice['reviewer']==reviewer and type(choice['rules']) is list,
                                '审核人或逐项范围无效')
                        _identity({k:v for k,v in choice.items() if k!='sections'},_labels())
            else:
                _identity(state,_labels())
                if state==inherited:
                    witnessed=True
            actions=actions[:cursor]+[record['choice']]
            cursor+=1
        else:
            require(op in ('undo','redo'),'无法重放此操作')
            cursor+=1 if op=='redo' else -1
            require(0<=cursor<=len(actions),'核对历史次序不完整')
            require(record['choice']==(actions[cursor-1] if cursor else (_empty() if initial is None else initial)),
                    '撤销或恢复与原记录不一致')
        last=digest
    require(inherited is None or witnessed,'初始审核选择缺少逐户记录')
    return actions,cursor,last,(i+1 if last else 0)


def _save(folder,idx,row):
    folder.mkdir(parents=True,exist_ok=True)
    with (folder/f'{idx:06}.json').open('x',encoding='utf8') as f:
        json.dump(dict(row,digest=_digest(row)),f,ensure_ascii=False,allow_nan=False)


def _identity(options,labels):
    require(type(options) is dict and set(options)==set(_empty()),'核对记录字段有误')
    _choice(options['decisions'],labels)
    require(type(options['reviewer']) is str and 0<len(options['reviewer'].strip())<=80,'请填写本次核对人')
    return options


def _empty():
    return dict(decisions=[],hold=[],drop=[],icons=[],reviewer='',rules=None,edits=[])


def figures(data,choice):
    rows={}
    for item in data['group']['devices']:
        ref=item['native_reference']
        k=key_of([item['source'],item['sheet'],ref])
        labels=[x['text'] for x in item['legend_candidates']]
        require(ref and k not in rows and labels and all(labels),'定位图示身份重复或图例缺失')
        rows[k]=dict(id=k,sheet=item['sheet'],native=ref,category=item['category'],model=item['model'],
                     legends=labels,amount=None,accessory=None,installation=None)
    active=_choice(choice['icons'],rows)
    require(not active or 'scope' in choice['decisions'],'请先核对户位、楼层及图纸范围')
    for key in active:
        rows[key]['amount']=1
    return list(rows.values())


def _totals(data,choice):
    from intake_workspace import prepare, paths
    events,desk,outside=prepare(data,choice)
    result=summarize(events,choice['decisions'],choice['hold'],choice['drop'],data['invalid'],data['ports'],
                     outside=outside)
    desk['budget_paths']=paths(result['events'],data['proof'])
    result['workbench']=desk
    # Always compare against unedited CAD and zero decisions, even after review.
    result['automatic_events']=summarize(data['events'],[],[],[],data['invalid'],data['ports'])['events']
    result['scenario_only']=bool(choice['edits'])
    drawing=result
    if choice['edits']:
        drawing=summarize(data['events'],choice['decisions'],choice['hold'],choice['drop'],
                          data['invalid'],data['ports'],outside=outside)
    result['drawing_counted']=drawing['counted']
    result['figures']=figures(data,choice)
    result['units']=len(choice['icons'])
    if choice['icons'] or choice['edits'] or outside:
        result['mode']='C'
    return result


def _scope(root,proof,instance):
    page=proof.get('sheets',{}).get('动力',{})
    fields={k:page.get(k) for k in ('revision','sheet')}
    return dict(proof['selection'],**fields,project=root.name,project_number=page.get('project_number'),
                dxf=page.get('sha256'),dwelling=instance)


_lock=threading.Lock()
_cache={}


def dispatch(root,spec,d,progress,cancel):
    """Only a preview may reuse a same-process observation keyed by every source digest."""
    from trial_app import inputs, changes
    require(not spec['ready'],'新项目试算不能修改原审核账')
    if d['action'].startswith('estimate_floor_'):
        from intake_floor import dispatch as floor
        return floor(root,spec,d,progress,cancel)
    instance=d['instance']
    require(type(instance) is str and instance.strip(),'请先选图中住户')
    op=d['action'].removeprefix('estimate_')
    require(op in ('open','save','undo','redo','preview','export'),'不支持的操作')
    allowed={'action','instance','key','token','task','version'}
    if op in ('save','preview'):
        allowed.update(_empty())
    if op=='save':
        allowed.add('confirmation')
    require(set(d)<=allowed,'本入口只接受本次选择和预算修改，不能传入工程量或历史账')
    bucket=root/'分量审核'/key_of(instance)
    require(bucket.resolve()==bucket.absolute(),'项目位置不正确')
    labels=_labels()
    def stable():
        require(not cancel.is_set(),'已取消')
        require(load(root/'project-card.json')==spec and inputs(root/'inputs')==spec['sources'],'原件已变动，请重新调查')
    progress('正在核对本户图框、线路、箱端与楼层证据')
    stable()
    cache_key=_observation_key(root,spec,instance)
    def scan():
        observed=_read(root/'inputs',spec['selection'],instance)
        stable()
        return [observed],[],[]
    cache=_cache if op in ('preview','undo','redo','open') else {}
    if op=='open':
        _cache.clear()
    data=_observe(cache,cache_key,spec,scan)[0][0]
    data=dict(data,invalid=validate_report(data,spec,instance),ports=invalid_ports(data['events'],data['proof']))
    pin=_digest(['intake-workspace/1.5.1',root.name,spec,instance,labels,data['proof'],data['events'],data.get('group')])
    data['basis']=pin
    empty=_empty()
    with _lock:
        actions,cursor,last,n=_history(bucket,pin)
        token=key_of([pin,last])
        require(op=='open' or d.get('token')==token,'本户依据或决定已更新，请重新打开')
        current=_identity(actions[cursor-1],labels) if cursor else empty
        old=_totals(data,current)
        if op in ('preview','save'):
            choice=_identity({k:d.get(k,empty[k]) for k in empty},labels)
        elif op in ('undo','redo'):
            cursor+=1 if op=='redo' else -1
            require(0<=cursor<=len(actions),'没有可撤销或可恢复的核对记录')
            choice=_identity(actions[cursor-1],labels) if cursor else empty
        else:
            choice=current
        result=old if choice==current else _totals(data,choice)
        confirmation=_digest([token,choice,result])
        if op in ('save','undo','redo'):
            if op=='save':
                require(confirmation==d.get('confirmation'),'请先重新预览本次材料变化')
                actions=actions[:cursor]+[choice]
                cursor+=1
            stable()
            record=dict(op=op,prior=last,origin=pin,choice=choice,at=time.time())
            _save(bucket,n,record)
            token=key_of([pin,_digest(record)])
        result.update(version='intake-quantity/1.5',instance=instance,selection=spec['selection'],scope=_scope(root,data['proof'],instance),
                      revisions=actions,cursor=cursor,project=root.name,delta=changes(result['counted'],old['counted']),
                      sources=spec['sources'],basis=pin,labels=labels,choice=choice,previous_choice=current,previous=old['counted'],previous_units=old['units'],
                      group=data['group'],proof=data['proof'],issues=data['issues'],timings=data.get('timings'),
                      token=token,confirmation=confirmation,undo=cursor>0,redo=cursor<len(actions))
        if op=='export':
            parent=root/'导出'
            require(parent.resolve()==parent.absolute(),'导出位置无效')
            dest=parent/secrets.token_hex(8)
            with publish(dest) as stage:
                _export(stage,result)
                stable()
                require(_history(bucket,pin)[2]==last,'导出期间记录已变化，请重试')
            result['path']=str(dest)
        return result


def _export(stage,result):
    import html
    from intake_workspace import offline
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter
    wb=Workbook()
    ws=wb.active
    ws.title='分量核对'
    headers=['回路','原线','设备','分量','状态','材料','芯','数量','单位','事件','计量依据']
    ws.append(headers)
    confirmed='修改演练' if result['scenario_only'] else '隔离条件'
    rows=[]
    for e in result['events']:
        state=dict(confirmed=confirmed,held='暂缓',excluded='排除',incomplete='关联待核',
                   suggested='建议未计')[e['status']]
        kind=dict(horizontal='实画',gap='交叉留白',vertical='竖向',allowance='预算预留')[e['kind']]
        for core,value in [('管',e['pipe_m']),*e['wire_m'].items()]:
            if value is None:
                continue
            row=[e['circuit'],e['edge'],e['device'] or '',kind,state,
                 e['pipe'] if core=='管' else e['wire'],core,float(value),'管米' if core=='管' else '单线米',
                 e['id'],str(e['evidence'])]
            rows.append(row)
            ws.append(row)
            for c in ws[ws.max_row]:
                if c.column==8:
                    c.number_format='0.000000'
                else:
                    c.data_type='s'
    ws.freeze_panes='C2'
    ws.auto_filter.ref=ws.dimensions
    for i,w in enumerate([12,24,14,15,16,18,10,18,12,38,58],1):
        ws.column_dimensions[get_column_letter(i)].width=w
    total=wb.create_sheet(confirmed+'汇总')
    total.append(['材料','程序复算','明细公式核对'])
    for i,(s,m) in enumerate(result['counted'].items(),2):
        total.append([s,float(m),f'=SUMIFS(分量核对!H:H,分量核对!E:E,"{confirmed}",分量核对!F:F,A{i})'])
        total.cell(i,1).data_type='s'
    sheet=wb.create_sheet('图示核对')
    sheet.append(['图纸','定位件','类别','代号','图例候选（附件及安装待核）','本次选取图示件'])
    for x in result['figures']:
        sheet.append([x['sheet'],'/'.join(x['native']),x['category'],x['model'],' / '.join(x['legends']),x['amount']])
        for cell in sheet[sheet.max_row][:5]:
            cell.data_type='s'
    sheet.freeze_panes='C2'
    sheet.column_dimensions['E'].width=70
    desk=result['workbench']
    audit=wb.create_sheet('预算修改及路径')
    def text_row(values):
        audit.append([str(v) if v is not None else '' for v in values])
        for cell in audit[audit.max_row]:
            cell.data_type='s'
    text_row(['新项目独立试算，勿与其他调查或原审核账相加',result['project'],result['instance'],result['basis']])
    text_row(['当前核对人',result['choice']['reviewer'],'保存位置',result['cursor']])
    text_row(['编号','事件','回路','图幅','原线','CAD XY 毫米','预算 XY 毫米','起标高 m','止标高 m','长度 m（原精度）','修改依据'])
    reasons={x['id']:x['reason'] for x in result['choice']['edits']}
    for i,p in enumerate(desk['budget_paths'],1):
        text_row([i,p['event'],p['circuit'],p['sheet'],p['edge'],p['raw_mm'],p['budget_mm'],
                  p['from_m'],p['to_m'],p['m'],' / '.join(reasons[k] for k in p['edits'])])
    text_row(['审核范围','依据','户箱','回路','设备','状态'])
    for a in desk['rules']:
        text_row([a['level'],result['labels'][a['name']],a.get('panel'),a.get('circuit'),
                  a.get('device'),'已选' if a['selected'] else '待核'])
    if result['scenario_only']:
        text_row(['修改演练不计入原图，未核户界、设备接触及碰撞。原图条件量单独对照'])
        for spec,m in result['drawing_counted'].items():
            text_row([spec,m])
    for issue in result['issues']:
        text_row(['另须核对',issue])
    audit.freeze_panes='C4'
    for i,w in enumerate([14,62,14,20,18,60,60,15,15,38,38],1):
        audit.column_dimensions[get_column_letter(i)].width=w
    wb.save(stage/'支路分量核对.xlsx')
    (stage/'本户试算与空间依据.json').write_text(json.dumps(result,ensure_ascii=False,default=str,indent=1),'utf8')
    anchors={p['event']:i for i,p in enumerate(desk['budget_paths'],1)}
    def line(row):
        anchor=f' id="e{anchors.pop(row[9])}"' if len(row)>9 and row[9] in anchors else ''
        return '<tr'+anchor+'>'+''.join('<td>'+html.escape(str(x))+'</td>' for x in row)+'</tr>'
    page=('<meta charset=utf-8><title>支路试算</title><style>tr:target{background:#ffebba}table{border-collapse:collapse}td{border:1px solid #ccc;padding:6px;white-space:nowrap}</style>'
          '<h1>支路独立试算</h1>勿与其他调查或已审账相加。'+html.escape(str(result['selection']))+
          '<p>'+confirmed+'　'+html.escape(str(result['counted']))+'</p>'+
          ('<p>修改演练未核户界及碰撞，原图条件量单列　'+html.escape(str(result['drawing_counted']))+'</p>' if result['scenario_only'] else '')+
          offline(desk)+''.join('<p>'+html.escape(str(v))+'</p>' for v in result['issues'])+
          '<details><summary>本批预算修改及理由</summary><pre>'+html.escape(json.dumps(result['choice']['edits'],ensure_ascii=False,indent=2))+
          '</pre></details><table>')
    (stage/'支路核对.html').write_text(page+line(headers)+''.join(map(line,rows))+
        '</table><h2>图示件 · 仅本次勾选，勿与设备调查叠加</h2><table>'+
        ''.join(line([i['sheet'],i['native'][-1],i['category'],' / '.join(i['legends']),i['amount'] or '待核'])
                for i in result['figures'])+'</table>','utf8')
