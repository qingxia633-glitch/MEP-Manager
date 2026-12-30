"""Read-only route guidance and per-event budget elevation changes. See EDITOR-V13.md."""
from collections import defaultdict
from decimal import Decimal as D

from review_routes import fmt, identity
from socket_budget import key_of, require


def bundles(rows,events):
    groups=defaultdict(list)
    for row in rows:
        if row['kind']=='水平':
            groups[row['event']].append((row['unit'],row['spec']))
    return {(tuple(sorted(v)),(events[e].get('basis') or {}).get('edit',{}).get('method'))
            for e,v in groups.items()}


def vertical_part(h,event,row):
    design=event.get('design') or {}
    start,stop=design.get('start_m'),design.get('stop_m')
    signed=design.get('signed_m')
    levels=h.get('levels',{})
    finish=design.get('finish_m',levels.get('finish_m'))
    slab=levels.get('slab_m')
    height=None
    if start is not None and stop is not None:
        a,b=D(start),D(stop)
        signed=fmt(b-a)
        if (event['kind']=='vertical' and row['device'] and finish is not None and slab is not None
                and min(a,b)==D(slab) and max(a,b)>=D(finish)>=D(slab) and design.get('end') in (0,1)):
            height=fmt(max(a,b)-D(finish))
    if signed is not None:
        require(abs(D(signed))==D(row['m']),'竖向变化与原始高差不一致')
    return dict(event=event['id'],edge=row['edge'],device=row['device'],kind=row['kind'],
                m=row['m'],signed_m=signed,start_m=start,stop_m=stop,end=design.get('end'),
                height_m=height,finish_m=finish,slab_m=slab,editable=height is not None,
                manual=bool(row.get('manual')),source=row['rule'])


def vertical(h,rows,events):
    seen=set()
    parts=[]
    for m in rows:
        if m['kind'] in ('竖向','高差') and m['event'] not in seen:
            parts.append(vertical_part(h,events[m['event']],m))
            seen.add(m['event'])
    if not parts:
        return dict(status='待确认',m=None,parts=[])
    status='已人工确认' if any(x['manual'] for x in parts) else '已自动计算'
    return dict(status=status,m=fmt(sum(D(x['m']) for x in parts)),parts=parts)


def reserve(rows):
    by_core=defaultdict(D)
    for m in rows:
        if m['kind']=='预留':
            by_core[m['core']]+=D(m['m'])
    values=set(by_core.values())
    return fmt(values.pop()) if len(values)==1 else None


def describe(h):
    """Recompute display projections without granting eligibility or changing the home."""
    events={e['id']:e for e in h['events']}
    amounts=defaultdict(list)
    for row in h['materials']:
        amounts[row['route']].append(row)
    result={}
    devices=equipment(h)
    for r in h['routes']:
        rows=amounts[r['id']]
        result[r['id']]=dict(unlocated=rise_choices(h,r),vertical=vertical(h,rows,events),reserve_m=reserve(rows),
                            mixed=len(bundles(rows,events))>1,next=[],
                            proposals=list(proposals(h,r,devices,rows,events)))
    batch_choices(h,result,devices)
    from editor_topology import recommend
    recommend(h,result)
    return result


def change_height(h,r,a):
    from manual_quantity import metres
    event=next((e for e in h['events'] if e['id']==a['event']),None)
    rows=[m for m in h['materials'] if m['event']==a['event']]
    require(a.get('confirmed') is True and event and rows and event['scope']==key_of(h['scope'])
            and all(m['route']==r['id'] and m['device']==event['device'] and m['kind']=='竖向'
                    and m['sheet']==r['sheet'] and m['edge']==event['edge'] for m in rows),
            '请核对本户线路与已有设备端')
    part=vertical_part(h,event,rows[0])
    require(part['editable'],'该端缺少可复核的安装标高，不能直接改高')
    finish=metres(a['finish'],True)
    path=D(part['slab_m'])
    top=finish+metres(a['height'])
    require(path<=finish and top>path,'完成面、路径与设备高程关系不符')
    start,stop=(path,top) if D(part['signed_m'])>0 else (top,path)
    length=fmt(top-path)
    eid=identity(h['uid'],a)
    for m in rows:
        m.update(event=eid,manual=True,m=length,rule='人工改高 · '+a['reason'])
    event.update(id=eid,manual=True,material=key_of([{k:v for k,v in m.items() if k!='route'} for m in rows]),
                 basis=dict(edit=a,prior_event=a['event'],source=h['scope']['dxf'],route=r['id']),
                 decision=key_of(a))
    event['design'].update(m=length,start_m=fmt(start),stop_m=fmt(stop),
                           signed_m=fmt(stop-start),finish_m=fmt(finish))
    r['remark']=a['reason']



def equipment(h):
    """No first-match binding for a coincident alias or neighbouring symbol."""
    devices=defaultdict(list)
    s=h['scope']
    for d in h['equipment']:
        for sheet,k in [(d['sheet'],d['id']),*d.get('aliases',[])]:
            if sheet==s['sheet'] and d.get('area')==s['layout']:
                devices[k].append(d)
    return devices


def projected_equipment(h):

    """Resolve a projected pair only by reciprocal insertion evidence."""
    from math import dist
    all_devices = equipment(h)
    found = {k:vs[0] for k,vs in all_devices.items() if len(vs)==1}
    pairs = {}
    for k,vs in all_devices.items():
        if len(vs)!=2 or not all(admitted(d) and d['category']=='普通五孔' for d in vs):
            continue
        unique = {}
        for d in vs:
            positions=[(a,p) for s,a,p in d.get('projections',[]) if s==h['scope']['sheet'] and p]
            if len(positions)!=2 or not d.get('uid'):
                break
            refs=dict(positions)
            if len(refs)!=2 or k not in refs or not d.get('point') or any(all_devices[a]!=vs for a in refs):
                break
            for a,p in refs.items():
                if dist(d['point'][:2],p[:2])<=.001 and all_devices[a]==vs:
                    unique[a] = d
        if len(unique)==2 and k in unique and len({d['uid'] for d in unique.values()})==2:
            found[k] = unique[k]
            pairs[k] = next(a for a in unique if a!=k)
    return found,pairs


def deferred(r):
    return (next((t for t in reversed(r['tags']) if t in ('暂缓','重新打开')),None)=='暂缓'
            or any(deferred(member) for member in r.get('original_members',[])))


def end_method(h,r,p,by_id):
    binding=by_id[p['event']].get('terminal_binding')
    if binding:
        return binding[-1]
    source=next((s.get('source_edge',p['edge']) for s in r['segments'] if s['edge']==p['edge']),p['edge'])
    original={t['method'] for t in (h.get('prior') or {}).get('routes',[])
              if t['sheet']==r['sheet'] and source in t['edges']}
    fallback=next(iter(original)) if len(original)==1 else r['method']
    methods={(by_id[m['event']].get('basis') or {}).get('edit',{}).get('method') or fallback
             for m in h['materials'] if m['route']==r['id'] and m['kind']=='水平' and m['edge']==p['edge']}
    return next(iter(methods)) if len(methods)==1 else None


def batch_choices(h,result,devices):
    scope_fields=['设备','线路','回路','房间','住户']
    entries=[]
    resolved,_=projected_equipment(h)
    by_id={e['id']:e for e in h['events']}
    for r in h['routes']:
        for p in result[r['id']]['vertical']['parts']:
            if not p['editable']:continue
            candidates=devices.get(p['device'],[])
            d=resolved.get(p['device'],{})
            p['name']=d.get('name')
            p['room']=d.get('room')
            p['batch']={scope:[p['event']] for scope in scope_fields}
            # An approved port or a split is not a local height override.
            basis=by_id[p['event']].get('basis') or {}
            edit=(basis.get('edit') or {}).get('op')
            unchanged=edit in ('terminal','power_group') or (
                not edit and (basis.get('operation') or {}).get('op') in ('split','circuit'))
            if deferred(r) or (p['manual'] and not unchanged) or d.get('trial_height') is not None:
                continue
            if d and (not d.get('legend_id') or not d.get('model') or '不一致' in d.get('decision','')):
                continue
            method=end_method(h,r,p,by_id)
            if not method or method=='分段见明细' or (len(candidates)>1 and not d):
                continue
            signature=key_of([d.get('category'),d.get('model'),d.get('legend_id'),d.get('mount'),
                              method,*[fmt(D(p[k]).normalize()) for k in ('height_m','slab_m','finish_m')]])
            entries.append((p,r,signature if len(candidates)==1 else None))
    for p,r,sig in entries:
        for v,t,other in entries:
            if p is v or sig!=other or D(p['height_m'])!=D(v['height_m']):continue
            same=p['device']==v['device']
            if not same and not sig:continue
            tests=(same,r is t,r['circuit'] and r['circuit']==t['circuit'],p['room'] and p['room']==v['room'],True)
            for scope,ok in zip(scope_fields,tests):
                if ok:p['batch'][scope].append(v['event'])


def batch_height(h,r,a):
    guide=describe(h)
    index={v['event']:(k,v) for k,row in guide.items() for v in row['vertical']['parts']}
    current=index.get(a['event'])
    ids=a['ids']
    require(current and current[0]==r['id'] and type(ids) is list and len(set(ids))==len(ids)>0
            and set(ids)==set(current[1].get('batch',{}).get(a['scope'],[])),
            '批量范围或个别裁定已变，请复核设备及例外清单')
    routes={t['id']:t for t in h['routes']}
    for event in sorted(ids):
        route=routes[index[event][0]]
        change_height(h,route,dict(a,id=route['id'],event=event))


def admitted(d):
    decision=d.get('decision')
    return (type(d.get('conditional')) is int and d['conditional']==1 and not d.get('pending')
            and not d.get('excluded') and d.get('legend_id') and
            ((decision=='原独立审核' and d.get('extra') is None)
             or (decision=='独立核验的图示单件，不推配件' and d.get('extra')==1
                 and d.get('diagram')==1 and d.get('reviewable') is True)))


def occupied_device(device,d,sheet,events,own_event=None):
    # One user-confirmed terminal cannot reuse any alias of another vertical or jumper.
    # The reviewed original inlet and outlets remain distinct approved events.
    aliases={device}
    if d:
        aliases.update(k for view,k in [(d['sheet'],d['id']),*d['aliases']] if view==sheet)
    for e in events:
        if e['id']==own_event:continue
        if e['device'] in aliases and e['kind']=='vertical':return True
        if e['kind']=='link' and (e['device'] in aliases or aliases.intersection(e['edge'].split(' / '))):
            return True
    return False


def pending_rises(h):
    events={e['id'] for e in h['events'] if e['kind']=='manual' and e.get('station_m') is None}
    return {m['event']:m for m in h['materials']
            if m['event'] in events and m['kind'] in ('竖向','高差') and not m['device']}


def origin(r,edge):
    return next(s.get('split_origin',r['id']) for s in r['segments'] if s['edge']==edge)


def rise_choices(h,r):
    if r.get('members'):
        return []
    routes={v['id']:v for v in h['routes']}
    origins={origin(r,s['edge']) for s in r['segments']}
    result=[]
    for eid,m in pending_rises(h).items():
        src=routes[m['route']]
        if (not src.get('members') and src['sheet']==r['sheet'] and m['circuit']==r['circuit']
                and origin(src,m['edge']) in origins):
            result.append(dict(event=eid,kind=m['kind'],m=m['m'],edge=m['edge'],source=src['number'],
                               local=src is r))
    return result


def resolve_rise(h,r,a):
    """One journal transition. Validation failures discard the entire rebuilt candidate."""
    from manual_quantity import metres
    from editor_topology import revise
    old=next((v for v in rise_choices(h,r) if v['event']==a['event']),None)
    require(a.get('confirmed') is True and old and a['edge'] in r['edges'],'请重新选择本线的原始附加量')
    event=next(e for e in h['events'] if e['id']==a['event'])
    rows=[m for m in h['materials'] if m['event']==a['event']]
    h['materials']=[m for m in h['materials'] if m['event']!=a['event']]
    h['events'].remove(event)
    if a['mode']=='replace':
        require(old['kind']=='竖向','板间升降不能替换为设备端')
        terminal(h,r,a)
        h['events'][-1]['basis']['prior_event']=event['id']
    else:
        station=metres(a['station'])
        length=D(next(s['m'] for s in r['segments'] if s['edge']==a['edge']))
        require(a['mode']=='independent' and old['kind']=='高差' and old['local']
                and a['edge']==old['edge'] and 0<station<length,
                '独立升降须指定本段内部的实际位置，不能代替设备端')
        require(not any(e['edge']==a['edge'] and e.get('station_m') is not None
                        and D(e['station_m'])==station for e in h['events']),'此处已有独立升降')
        revise(h,a,event,rows)
        h['events'][-1]['station_m']=fmt(station)


def unlocated_origins(h):
    # An unlocated rise is booked once, but its position on the parent is unknown.
    uncertain={(m['route'],m['edge']) for m in pending_rises(h).values()}
    return {seg['split_origin'] for route in h['routes'] for seg in route['segments']
             if seg.get('split_origin') and (route['id'],seg['edge']) in uncertain}


def pending_contacts(h):
    """Occupancy follows the original interval even after a split or a visual merge."""
    pending=pending_rises(h)
    if not pending:
        return set()
    by_route={r['id']:r for r in h['routes']}
    booking={}
    ends=set()
    for row in pending.values():
        r=by_route[row['route']]
        s=next(s for s in r['segments'] if s['edge']==row['edge'])
        # An unresolved auxiliary entry cannot simultaneously live on two descendants.
        key=(r['sheet'],s.get('split_origin',r['id']))
        require(booking.setdefault(key,r['id'])==r['id'],
                '同一原线的其他拆分段已有未定位竖向或升降，请先分配原量')
    for r in by_route.values():
        for s in r['segments']:
            if (r['sheet'],s.get('split_origin',r['id'])) in booking:
                ends.update((r['sheet'],d) for side in s['contacts'] for d in side)
    return ends


def terminal_witness(h,seg,end,device):
    from editor_topology import view_of
    from power_network import _port
    lines=view_of(h)['lines']
    # Legacy contacts-only representations have no member collection. A native
    # capture with member evidence must provide a unique witness on this end.
    if not any('contact_evidence' in l for l in lines):
        return not any(l.get('owner') for l in lines)
    lookup={l['edge']:l for l in lines}
    edge=seg.get('source_edge',seg['edge'])
    return len(lookup)==len(lines) and bool(_port(lookup,device,edge,end))


def proposals(h,r,devices,rows,events):
    import re
    if r['sheet']!=h['scope']['sheet'] or r.get('drawn') or r['state']=='人工排除':
        return
    levels=h.get('levels',{})
    finish=levels.get('finish_m')
    slab=levels.get('slab_m')
    path_valid=finish is not None and slab is not None and D(finish)>=D(slab)
    blocked=unlocated_origins(h)
    uncertain=pending_contacts(h)
    for s in r['segments']:
        edge=s['edge']
        amounts=[m for m in rows if m['kind']=='水平' and m['edge']==edge]
        source={m['event'] for m in amounts}
        event=events[next(iter(source))] if len(source)==1 else {}
        method=(event.get('basis') or {}).get('edit',{}).get('method',r.get('method'))
        for end,contacts in enumerate(s['contacts']):
            for device in contacts:
                current=devices.get(device,[])
                d=current[0] if len(current)==1 else {}
                mount=d.get('mount') or []
                matched=(re.fullmatch(r'底边距地(\d{1,2}(?:\.\d{1,6})?)(?:m|米)安装',mount[0])
                         if len(mount)==1 else None)
                height=matched[1] if matched else None
                if any(e['device']==device and e['edge']==edge and e['kind']=='vertical'
                       and (e.get('design') or {}).get('end')==end for e in events.values()):
                    continue
                reason=None
                if h['mirror']:reason='镜像户须单独核定适用性'
                elif r['missing']:reason='尚未取得原图范围'
                elif len(contacts)!=1 or not d:reason='设备别名或端点存在竞争'
                elif not terminal_witness(h,s,end,device):reason='图符接触缺失或多个端共用轮廓，须另核端口'
                elif occupied_device(device,d,r['sheet'],events.values()):reason='已有独立端部或同墙短接，防止重复升降'
                elif not admitted(d):
                    reason='设备安装说明有冲突或未核实适用性'
                elif not height or d.get('trial_height') is not None:reason='高度依据不唯一或已另作裁定'
                elif not path_valid or method not in ('FC','FC/WC'):reason='未核定沿地路径或普通楼板基准'
                elif not event or {m['unit'] for m in amounts}!={'管米','单线米'}:
                    reason='请先核定本段水平导管及导线'
                elif s.get('split_origin') in blocked:
                    reason='拆分前已有未定位竖向或升降，请先核对原线，避免重复计量'
                elif (r['sheet'],device) in uncertain or any(m['event'] in pending_rises(h) for m in rows):
                    reason='已有升降或独立竖向，需排除同一位置'
                elif D(finish)+D(height)<=D(slab):reason='设备端与路径的高程关系待核'
                yield dict(edge=edge,end=end,device=device,name=d.get('name') or '待核设备',
                           height_m=height,finish_m=finish,slab_m=slab,
                           m=fmt(D(finish)+D(height)-D(slab)) if reason is None else None,
                           status='待确认' if reason is None else '仍缺依据',
                           allowed=reason is None,source_event=event.get('id'),legend_id=d.get('legend_id'),
                           reason=reason or '请确认独立有效端及普通板范围，按设备底边至结构板顶试算')


def terminal(h,r,a):
    events={e['id']:e for e in h['events']}
    rows=[m for m in h['materials'] if m['route']==r['id']]
    choices=[p for p in proposals(h,r,equipment(h),rows,events)
             if all(p[k]==a[k] for k in ('edge','end','device'))]
    require(a.get('confirmed') is True and a.get('normal_floor') is True and type(a['end']) is int
            and a['direction'] in ('进','出') and len(choices)==1 and choices[0]['allowed'],
            '请确认本户独立有效端、普通楼板和既有安装依据，不能重复计量')
    part=choices[0]
    source=events[part['source_event']]
    require(source['kind']=='horizontal' and source['scope']==key_of(h['scope'])
            and source['edge']==a['edge'] and source['circuit']==r['circuit'],'请核对本段材料依据')
    ident=identity(h['uid'],'terminal',a)
    batch=[dict(m,event=ident,m=part['m'],kind='竖向',device=part['device'],manual=True,
                rule='人工确认独立'+a['direction']+'端 · '+a['reason']) for m in rows
           if m['event']==source['id']]
    start=D(part['slab_m'])
    stop=D(part['finish_m'])+D(part['height_m'])
    if a['direction']=='出':
        start,stop=stop,start
    design=dict(kind='竖向',edge=part['edge'],end=part['end'],m=part['m'],start_m=fmt(start),
                stop_m=fmt(stop),signed_m=fmt(stop-start),finish_m=part['finish_m'])
    from editor_topology import check_native,view_of
    view=view_of(h)
    seg=next(v for v in r['segments'] if v['edge']==part['edge'])
    line=next(v for v in view['lines'] if v['id']==seg['id'])
    check_native(line,view)
    require(line['usable'] and line['contacts'][part['end']]==[part['device']],'原始设备端点不符')
    pipes=[m['spec'] for m in batch if m['unit']=='管米']
    wires=[m['spec'] for m in batch if m['unit']=='单线米']
    require(len(set(pipes))==len(set(wires))==1,'混合端部材料请单独核实')
    method=(source.get('basis') or {}).get('edit',{}).get('method',r['method'])
    binding=[r['circuit'],pipes[0],len(pipes),wires[0],len(wires),method]
    basis=dict(edit=a,source=h['scope']['dxf'],route=r['id'],height=part)
    h['events'].append(dict(id=ident,manual=True,kind='vertical',edge=part['edge'],circuit=r['circuit'],
                            device=part['device'],native=None,design=design,scope=key_of(h['scope']),terminal_binding=binding,
                            physical=None,outer_diameter=None,port=None,pipe_identity=None,
                            material=key_of([{k:v for k,v in m.items() if k!='route'} for m in batch]),
                            decision=key_of(a),basis=basis))
    h['materials'].extend(batch)
    r['remark']=a['reason']



def check_ends(h):
    """Recheck current occupancy after restore, reassignment, cut and rejoin as one ledger."""
    reserves={}
    cores=set()
    routes={r['id']:r for r in h['routes']}
    by_event={}
    for m in h['materials']:
        by_event[m['event']]=m
        if m['kind']!='预留':continue
        source=(m['sheet'],m['edge'],m['route'],m['device'])
        key=m['circuit'],m['core']
        require(m['unit']=='单线米' and m['core'] and key not in cores
                and reserves.setdefault(m['circuit'],source)==source,'本回路已有预留，请核对同一箱端与各芯占用')
        cores.add(key)
    occupied=set()
    blocked=unlocated_origins(h)
    devices=equipment(h)
    pending=pending_contacts(h)
    for e in h['events']:
        if e['kind']!='vertical':continue
        row=by_event.get(e['id'])
        design=e.get('design') or {}
        side=design.get('end')
        require(row and row['route'] in routes and row['device']==e['device'] and e['device']
                and type(side) is int and side in (0,1),'缺少已计竖向对应的设备和端点')
        segments=[seg for seg in routes[row['route']]['segments'] if seg['edge']==e['edge']]
        key=row['sheet'],e['edge'],side
        require(len(segments)==1 and segments[0]['contacts'][side]==[e['device']] and key not in occupied,
                '设备端与原图接触不符或已有重复升降')
        require(segments[0].get('split_origin') not in blocked,
                '同一原线已有设备竖向和未定位升降，请先核实位置，避免拆分后重复计量')
        if e.get('terminal_binding'):
            require((row['sheet'],e['device']) not in pending,'该设备相邻线路尚有未定位升降，请先分配原量')
        if e.get('power_port'):
            from power_network import check_port
            check_port(h,e)
        elif e.get('terminal_binding'):
            matches=devices.get(e['device'],[])
            require(terminal_witness(h,segments[0],side,e['device']),'端口见证与原图不符')
            require(len(matches)==1 and admitted(matches[0]) and not occupied_device(
                    e['device'],matches[0],row['sheet'],h['events'],e['id']),
                    '恢复后同一设备已有竖向或短接，请先撤销重复确认的设备端')
        occupied.add(key)
