"""Source-bound floor scenarios. See INTAKE-FLOOR.md."""
from collections import defaultdict
from math import dist
from decimal import Decimal as D,localcontext
import secrets
from time import perf_counter,time

from delivery_integrity import publish
import intake_quantity as q
from intake_index import survey, stage, index
from intake_space import enrich, sections
from socket_budget import require,key_of


VERSION='survey-floor/1.6A'
_cache={}


def _scan(root,spec,progress,cancel):
    from circuit_takeoff import initialize,observe_instances,_investigate,_classify
    from circuit_topology import inspect
    from review_cad import _architecture,_mirror
    source=root/'inputs'
    reports=[]
    issues=[]
    mirrors=[]
    todo=[spec['selection']['layout']]
    markers=None
    for layout in todo:
        require(not cancel.is_set(),'已取消')
        progress('正在复核 '+layout+' 户型的户位、支路和跨图证据')
        selected=dict(spec['selection'],layout=layout)
        # Only the explicitly observed markers can extend this floor. The atlas,
        # files, walls and elevation tables are shared. observe_instances rebuilds
        # every frame, registration, candidate and feed for the requested marker.
        if markers is None:
            with stage('atlas'):
                base=initialize(source,selected)
                from circuit_takeoff import prefetch_levels
                prefetch_levels(source,base)
        draft=dict(base,selection=selected)
        db=[]
        with stage('devices','正在复核图符与户位 · '+layout):
            obs=observe_instances(source,draft,walk=True,_capture=db.append)
        observed=obs['views']['定位']['markers']
        if markers is None:
            markers=observed
            require(1<=len(markers)<=16,'户位范围不明')
            todo.extend(sorted({m['value'] for m in markers}-{layout}))
        require(markers==observed,'户型标记不一致')
        for g in obs['instance_choices']:
            with stage('circuit','正在核查系统行和端部 · '+layout):
                report=_investigate(source,draft,obs,db[0],g['id'])
            report['events']=_classify(report['events'],[])
            with stage('topology','正在核对支路拓扑 · '+layout):
                report['network']=inspect(db[0],obs,report)
            reports.append(report)
        if layout==todo[0]:
            reflection=None
            try:
                _,architecture=_architecture(source,draft['project']['sources'])
                views={name:_mirror(db[0],view['frame']['handle'],architecture)
                       for name,view in obs['views'].items()}
                if all(views.values()) and len({(v['offset'],v['name']) for v in views.values()})==1:
                    reflection=dict(views=views,offset=views['动力']['offset'])
            except (ValueError,KeyError,TypeError,ArithmeticError):
                issues.append('建筑投影或镜像变换尚未取得')
    known={r['group']['id'] for r in reports}
    for m in markers:
        if key_of(m) in known:
            continue
        # Marker text is not a registered point. A mirror is a separate hypothetical
        # view of one source, never an assignment to that marker or a new installation.
        options=[r['group']['id'] for r in reports if r['group']['marker']['value']==m['value']]
        if reflection and len(options)==1 and sum(x['value']==m['value'] for x in markers)==2:
            mirrors.append(dict(reflection,source_instance=options[0],candidate_marker=m))
        issues.append(m['value']+' · 标记 '+m['native_reference'][-1]+' 未取得独立图线，不计入原户分量')
    return reports,mirrors,issues


def _load(root,spec,progress,cancel):
    from trial_app import checked
    require(spec['ready'] is False and checked(root)==spec,'核对新项目身份或来源')
    key=q._observation_key(root,spec,VERSION)
    def scan():
        with localcontext() as ctx:
            ctx.prec=220
            reports,mirrors,issues=_scan(root,spec,progress,cancel)
        require(checked(root)==spec and not cancel.is_set(),'调查已取消或来源改变')
        return reports,mirrors,issues
    with stage('observations'):
        return q._observe(_cache,key,spec,scan)

def _homes(root,spec,reports,mirrors):
    homes={}
    labels=q._labels()
    for r in reports:
        proof=r['proof']
        selected=dict(spec,selection=dict(spec['selection'],layout=r['group']['marker']['value']))
        i=r['group']['id']
        require(i==key_of(r['group']['marker']) and i not in homes,'住户标记缺失或重复')
        invalid=q.validate_report(r,selected,i)
        pin=q._digest(['intake-workspace/1.5.1',root.name,selected,i,labels,proof,r['events'],r['group']])
        homes[i]=dict(r,project=root.name,basis=pin,ports=q.invalid_ports(r['events'],proof),invalid=invalid,
                      labels=labels,sources=spec['sources'],scope=q._scope(root,proof,i),instance=i,source_instance=i,mirror=False,selection=selected['selection'])
    for m in mirrors:
        src=homes[m['source_instance']]
        i=q._digest([src['basis'],m,'mirror'])
        require(i not in homes and not src['mirror'],'镜像归属重复')
        homes[i]=dict(src,instance=i,basis=i,mirror=True,reflection=m,scope=q._scope(root,src['proof'],i),
                      group=dict(src['group'],name=src['group']['name']+' · 镜像参考'))
    require(homes,'未取得可独立调查的住户')
    return homes


def _initial(root,homes):
    choices={}
    for i,h in homes.items():
        choices[i]=q._empty()
        if not h['mirror']:
            bucket=root/'分量审核'/key_of(i)
            require(bucket.absolute()==bucket.resolve(),'单户历史目录异常')
            actions,cursor,_,_=q._history(bucket,h['basis'])
            if cursor:
                choices[i]=actions[cursor-1]
    return dict(reviewer='',choices=choices)


def _claim(home,e):
    p=home['proof']
    page=p['sheets']['动力']
    selection=p['selection']
    electric=p['sources']['electric']
    require(page['sha256']==electric['sha256'] and page['source']==electric['file'] and
            page['sheet']==e['sheet'] and page['unit'] in ('mm','MM','毫米') and
            page['building']==selection['building'] and page['space'] and page['revision']
            and page['project_number'] and page['frame']['native_reference'],'跨图幅、图版或单位冲突')
    refs=[]
    for k in sorted(e['edge'].split('/')):
        line=p['power'][k]
        path=line.get('native_reference')
        require(path and len(path)>=2 and path[0]==page['space'] and path[-1]==k and all(path)
                and line.get('owners') and p['marker_index'] in line['owners'] and
                set(line['owners'])<={p['marker_index'],None},'缺少原线路径或跨户归属待核')
        supply=p.get('weak',{}).get('inside',{}).get('aliases',{}).get('动力',{}).get('native_reference')
        for pos,value in enumerate(line['owners']):
            if value is None:
                require(supply and pos in (0,len(line['owners'])-1)
                        and list(line['contacts'][int(pos!=0)])==[supply[-1]],'未核户界只允许唯一箱内电源端点')
        refs.append(path)
    kind=e['kind']
    identity=[page['sha256'],e['sheet'],kind,refs]
    if kind=='allowance':
        identity[-1]=[page['space'],e['device'],e['circuit'],e['core']]
    if kind=='vertical':
        identity.append(e['end'])
    return key_of(identity)


def _material(home,e,core,value,status,origin):
    is_pipe=core is None
    sel=home['selection']
    return dict(id=key_of([home['basis'],home['instance'],e['id'],core]),
                instance=home['instance'],layout=sel['layout'],floor=sel['floor'],building=sel['building'],
                sheet=e['sheet'],circuit=e['circuit'],panel=e['panel'],device=e['device'],edge=e['edge'],
                kind=e['kind'],core=core,spec=e['pipe'] if is_pipe else e['wire'],quantity=value,
                unit='管米' if is_pipe else '单线米',status=status,event=e['id'],source_event=origin,
                mirror=home['mirror'],scenario=home['scenario_only'],ledger='survey')


def reviewed_materials(homes):
    from review_delivery import _validate
    _validate(homes)
    rows=[]
    for h in homes:
        events={e['id']:e for e in h['events']}
        s=h['scope']
        for j,m in enumerate(h['materials']):
            e=events[m['event']]
            rows.append(dict(id=key_of([h['uid'],m['event'],j]),instance=h['instance'],layout=s['layout'],
                floor=s['floor'],building=s['building'],sheet=m['sheet'],circuit=e['circuit'],panel=s['panel'],
                device=e['device'],edge=m['edge'],kind=e['kind'],core=m.get('core'),spec=m['spec'],
                quantity=m['m'],unit=m['unit'],status='confirmed',event=e['id'],
                source_event=h['event_instances'][e['id']],mirror=h['mirror'],
                scenario=bool(h.get('adjustments')),ledger='review'))
    return rows


def _reduce(homes,state,issues,prior=None):
    from wizard_native import EPS
    from circuit_takeoff import _interference
    require(set(state)=={'choices','reviewer'} and state['choices'].keys()==homes.keys(),'住户记录已变化')
    members=[]
    materials=[]
    occupied=set()
    locations=set()
    paths=defaultdict(list)
    units={}
    totals=defaultdict(D)
    icons=0
    rules=0
    adjustments=0
    for i,h in homes.items():
        choice=state['choices'][i]
        approved=dict(choice)
        edits=approved.pop('sections',[])
        if approved!=q._empty():
            q._identity(approved,h['labels'])
        # Only reuse work done during this dispatch under the very same evidence.
        if prior and choice==prior[i]['choice']:
            member=prior[i]
        else:
            result=q._totals(h,approved)
            member={k:v for k,v in h.items() if k not in ('invalid','ports','events','version')}
            member.update(result,choice=choice)
            enrich(member)
            sections(member,edits)
        members.append(member)
        result=member
        rules+=sum(x['selected'] for x in result['workbench']['rules'])
        adjustments+=len(edits)+len(choice['edits'])+len(choice['hold'])+len(choice['drop'])+len(choice['icons'])
        if not member['mirror']:
            for figure in result['figures']:
                if figure['amount']:
                    require(figure['id'] not in locations,'定位件重复归户')
                    locations.add(figure['id'])
                    icons+=1
        for e,path in zip(result['events'],result['workbench']['budget_paths'],strict=True):
            active=not member['mirror'] and e['status']=='confirmed'
            origin=_claim(member,e) if active else None
            if active:
                require(origin not in occupied,'同一图幅原线、端部或箱端芯号重复归户')
                occupied.add(origin)
                if e['kind'] in ('horizontal','gap'):
                    if e['kind']=='horizontal':
                        line=h['proof']['power'][e['edge']]
                        raw=tuple(tuple(map(float,pt)) for pt in path['raw_mm'])
                        native=(h['scope']['dxf'],tuple(line['native_reference']),min(raw,raw[::-1]))
                        require(native not in occupied,'同一原生路径重复归入不同图幅')
                        occupied.add(native)
                    for tag in ('raw_mm','budget_mm'):
                        line=dict(world=[list(map(float,xy))+[0] for xy in path[tag]])
                        peers=paths[tag,e['sheet']]
                        require(all(who==i or (not _interference(line,other) and
                                    all(dist(a,b)>EPS for a in line['world'] for b in other['world']))
                                    for who,other in peers),
                                '跨户图线重叠或相接，需先核实共管')
                        peers.append((i,line))
            for core,m in [(None,e['pipe_m']),*e['wire_m'].items()]:
                if m is None:
                    continue
                row=_material(member,e,core,m,e['status'],origin)
                materials.append(row)
                if active:
                    require(units.setdefault(row['spec'],row['unit'])==row['unit'],'材料单位冲突')
                    totals[row['spec']]+=D(m)
    require(len({m['id'] for m in materials})==len(materials),'重复材料身份')
    return dict(homes=members,materials=materials,counted=q._money(totals),units=icons,
                issues=issues,decisions=rules+adjustments,rule_count=rules,adjustments=adjustments,
                formal_quantity=None,purchase_quantity=None,actual_panel_allowance=None,complete=None,
                coverage=None,whole_floor=None)


def _merge(state,d):
    reviewer=d.get('reviewer')
    values=d.get('choices')
    require(type(reviewer) is str and 0<len(reviewer.strip())<=80 and type(values) is dict and values
            and values.keys()<=state['choices'].keys(),'请填写核对人并检查户位')
    choices=dict(state['choices'])
    for i,choice in values.items():
        require(type(choice) is dict and set(choice)-{'sections'}==set(q._empty())-{'reviewer'} and
                type(choice['rules']) is list,'请逐项选择本次审核范围')
        choices[i]=dict(choice,reviewer=reviewer)
    return dict(choices=choices,reviewer=reviewer)


def dispatch(root,spec,d,progress,cancel):
    from trial_app import checked,changes
    op=d['action'].removeprefix('estimate_floor_')
    allowed={'action','key','version','token','task'}
    if op in ('preview','save'):
        allowed.update(('choices','reviewer'))
    if op=='save':
        allowed.add('confirmation')
    require(op in ('open','preview','save','undo','redo','export') and set(d)<=allowed
            and d.get('key',root.name)==root.name,'仅接受整层审核选择和预算修改')
    store=root/'整层审核'
    require(store.resolve()==store.absolute(),'整层历史路径无效')
    start=perf_counter()
    with q._lock,localcontext() as ctx,survey(progress,cancel) as stages:
        ctx.prec=500
        reports,mirrors,issues=_load(root,spec,progress,cancel)
        homes=_homes(root,spec,reports,mirrors)
        loaded=perf_counter()
        pin=q._digest([VERSION,spec,root.name,[h['basis'] for h in homes.values()],issues])
        def stable():
            require(not cancel.is_set() and checked(root)==spec,'调查已取消或原件已变化')
        first=store/'000000.json'
        if first.exists():
            require(first.resolve()==first.absolute() and first.stat().st_nlink==1,'初始记录异常')
            seed=q.load(first)['initial']
            require(set(seed)=={'choices','reviewer'} and seed['reviewer']=='' and
                    seed['choices'].keys()==homes.keys(),'初始户位记录不符')
            for i,choice in seed['choices'].items():
                if choice!=q._empty():
                    bucket=root/'分量审核'/key_of(i)
                    require(not homes[i]['mirror'] and bucket.resolve()==bucket.absolute(),'初始选择不可来自镜像或别名')
                    q._history(bucket,homes[i]['basis'],inherited=choice)
        else:
            seed=_initial(root,homes)
        with stage('history'):
            actions,cursor,last,n=q._history(store,pin,seed)
        token=q._digest([pin,seed,last])
        require(op=='open' or d.get('token')==token,'整层记录已变化，请重新打开')
        current=actions[cursor-1] if cursor else seed
        with stage('replay'):
            old=_reduce(homes,current,issues)
        state=current
        if op in ('preview','save'):
            state=_merge(current,d)
        if op in ('undo','redo'):
            cursor+=1 if op=='redo' else -1
            require(0<=cursor<=len(actions),'没有可撤销或恢复的版本')
            state=actions[cursor-1] if cursor else seed
        with stage('recalculate'):
            result=old if state==current else _reduce(homes,state,issues,{h['instance']:h for h in old['homes']})
        confirmation=q._digest([token,state,result['materials'],result['counted']])
        if op in ('save','undo','redo'):
            if op=='save':
                require(confirmation==d.get('confirmation'),'请先预览并复核整层材料变化')
                actions=actions[:cursor]+[state]
                cursor+=1
            stable()
            row=dict(op=op,prior=last,origin=pin,choice=state,at=time())
            if not n:
                row['initial']=seed
            with stage('save'):
                q._save(store,n,row)
            token=q._digest([pin,seed,q._digest(row)])
        result.update(version=VERSION,project=root.name,selection=spec['selection'],sources=spec['sources'],
                      scope=dict(result['homes'][0]['scope'],layout=None,dwelling=None),
                      token=token,basis=pin,choice=state,previous_choice=current,initial_choice=seed,revisions=actions,cursor=cursor,
                      delta=changes(result['counted'],old['counted']),undo=cursor>0,redo=cursor<len(actions),
                      confirmation=confirmation,preview=op=='preview')
        if op=='export':
            from intake_export16 import export
            dest=root/'导出'/secrets.token_hex(8)
            require(dest.resolve()==dest.absolute(),'导出位置无效')
            with publish(dest) as staging:
                with stage('export'):
                    export(staging,result)
                stable()
                require(q._history(store,pin,seed)[2]==last,'导出期间记录已变化')
            result['path']=str(dest)
        result['timings']=dict(stages=dict(stages),workers=index().get('workers',{}),load_s=loaded-start,total_s=perf_counter()-start)
        return result
