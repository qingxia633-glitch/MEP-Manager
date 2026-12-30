"""Read-only route guidance and per-event budget elevation changes. See EDITOR-V13.md."""
from collections import defaultdict
from installation_height import installation, observed, anchors, unique_anchor, changed, local_levels, elevation, setting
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
    if event.get('installation'):
        height=event['installation'].get('height_m')
        slab=event['path_m']
    device=equipment(h).get(row.get('device'),[])
    device_rule=installation(h,device[0]) if len(device)==1 else {}
    override=event.get('height_override')
    device_height=device_rule.get('height_m') if not device_rule.get('reason') else None
    origin='独立端部' if override else (event.get('installation') or {}).get('source','原审核端')
    offset=(event.get('installation') or {}).get('offset_m')
    measured=fmt(D(height)+D(offset or '0')) if height is not None else None
    return dict(device_height_m=device_height,override=override,height_source=origin,
                measured_height_m=measured,offset_m=offset,
                event=event['id'],edge=row['edge'],device=row['device'],kind=row['kind'],
                m=row['m'],signed_m=signed,start_m=start,stop_m=stop,end=design.get('end'),
                height_m=height,finish_m=finish,slab_m=slab,reference_slab_m=(event.get('installation') or {}).get('slab_m',levels.get('slab_m')),
                editable=height is not None and not event.get('wall_peer'),
                installation=event.get('installation'),direction=event.get('budget_direction'),
                cancel=bool(event.get('budget_direction')),wall_peer=event.get('wall_peer'),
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


def change_height(h,r,a,info=None):
    from manual_quantity import metres
    event=next((e for e in h['events'] if e['id']==a['event']),None)
    rows=[m for m in h['materials'] if m['event']==a['event']]
    require(a.get('confirmed') is True and event and rows and event['scope']==key_of(h['scope'])
            and all(m['route']==r['id'] and m['device']==event['device'] and m['kind']=='竖向'
                    and m['sheet']==r['sheet'] and m['edge']==event['edge'] for m in rows),
            '请核对本户线路与已有设备端')
    part=vertical_part(h,event,rows[0])
    require(part['editable'] and not deferred(r),'该端缺少可复核的安装标高、已暂缓或属于同墙接续')
    finish=metres(a['finish'],True)
    height=metres(a['height'])
    old_path=D(part['slab_m'])
    direction=event.get('budget_direction')
    if info:
        if not info.get('keep_override'):
            event.pop('height_override',None)
        path,top=D(info['path_m']),D(info['target_m'])
        rule=info['installation']
        require(direction or (info['method'] in ('FC','FC/WC','FC、WC') and
                              (path==old_path or rule.get('level_sources') or
                               (event.get('installation') or {}).get('level_sources')) and
                              rule['datum']=='完成面' and top==finish+height),
                '原审核端仅能按明确板顶与完成面改高')
        event.update(installation=rule,path_m=fmt(path),target_m=fmt(top))
    else:
        require(finish==D(part['finish_m']),'标高待复核：修改本端高度不能改变完成面，请先核实设备的成对标高')
        require(height<100,'请核对本端高度')
        event['height_override']=dict(height_m=fmt(height),reason=a['reason'],
                                      independent=a.get('independent_height') is True)
        path=old_path
        rule=event.get('installation')
        if rule:
            rule=dict(rule,height_m=fmt(height),source='端部改高')
            top,reason=elevation(h,rule)
            require(not reason,reason or '请确认安装高度')
            event['installation']=rule
        else:top=finish+height
    if direction:
        is_top=event['terminal_binding'][-1].split('/')[0].split('、')[0] in ('CC','CE')
        require(top<path if is_top else path<=finish and top>path,'标高关系不符')
        event.update(path_m=fmt(path),target_m=fmt(top))
        start,stop=(path,top) if direction=='进' else (top,path)
    else:
        require(path<=finish and top>path,'完成面、路径与设备高程关系不符')
        if event.get('installation'):event.update(path_m=fmt(path),target_m=fmt(top))
        start,stop=(path,top) if D(part['signed_m'])>0 else (top,path)
    length=fmt(abs(top-path))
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
    return (next((t for t in reversed(r.get('tags',[])) if t in ('暂缓','重新打开')),None)=='暂缓'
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
            if (deferred(r) or (p['manual'] and not unchanged) or d.get('trial_height') is not None
                    or d.get('uid') in h.get('mount_rules',{}) or changed(h,d)):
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


def manual_witness(h,s,end,device):
    uid=s.get('snap',{}).get(str(end))
    edit=h.get('device_edits',{}).get(uid,{})
    if edit.get('pending') or edit.get('excluded'):
        return s['local'][-end]==edit.get('linked_local_mm') and any(
            d['uid']==uid for d in equipment(h).get(device,[]))
    d,key=unique_anchor(h,s['local'][-end])
    return bool(d and key==device and uid==d['uid'])


def references(h,d,method,seg,end,devices):
    rule=installation(h,d)
    lev=local_levels(h,rule)
    target,reason=elevation(h,rule)
    item=dict(installation=rule,height_m=rule.get('height_m'),finish_m=lev['finish_m'],
              slab_m=lev['slab_m'],method=method,path_m=None,target_m=None)
    if reason:return item,reason
    item['target_m']=fmt(target)
    if method in ('FC','FC/WC','FC、WC'):
        path=D(lev['slab_m'])
        if path>=target:return item,'沿地路径须低于接线点'
    elif method in ('CC','CC/WC','CC、WC','CE','CE/WC','CE、WC'):
        if lev['top_m'] is None:return item,'缺少已核顶部敷设标高，不能用吊顶或上层板顶代替'
        path=D(lev['top_m'])
        if path<=target:return item,'沿顶路径须高于接线点'
    elif method=='WC':
        opposite=seg['contacts'][1-end]
        peer=devices.get(opposite[0],[]) if len(opposite)==1 else []
        if (len(peer)!=1 or not admitted(peer[0]) or peer[0] is d or changed(h,peer[0])
                or peer[0].get('trial_height') is not None):
            return item,'同墙短接须明确另一端设备及其安装依据'
        witness=manual_witness if seg.get('snap') else terminal_witness
        if not witness(h,seg,1-end,opposite[0]) or occupied_device(
                opposite[0],peer[0],h['scope']['sheet'],h['events']):
            return item,'同墙另一端已占用或缺少端口依据'
        other=installation(h,peer[0])
        path,error=elevation(h,other)
        if error:return item,'另一端'+error
        if path==target:return item,'同高同墙短接只核水平，不另增上下引'
        if path>target:return item,'同墙高度差仅在高端确认一次'
        item.update(wall_peer=opposite[0],peer_installation=other)
    else:
        return item,'请先核对沿地、沿顶或同墙敷设方式'
    item['path_m']=fmt(path)
    return item,None


def competing(h,device,d,edge,circuit,own=None):
    """Disjoint edges on a single alias can be reviewed as independent ports."""
    if not occupied_device(device,d,h['scope']['sheet'],h['events'],own):
        return None
    ids=[k for s,k in [(d['sheet'],d['id']),*d.get('aliases',[])] if s==h['scope']['sheet']]
    if ids!=[device]:return '已有端部，设备别名不能作为独立端口'
    others=[]
    for e in h['events']:
        if e['id']==own:continue
        if e['kind']=='link' and (e['device']==device or device in e['edge'].split(' / ')):
            return '设备已有短接，不能重复增加上下引'
        if e['kind']=='vertical' and e['device']==device:
            if (not e.get('budget_direction') or e.get('power_port') or e['edge']==edge
                    or e['circuit']!=circuit or e.get('wall_peer')):
                return '已有独立端部或同墙短接，防止重复升降'
            others.append(e)
    return others or '已有未核对的端部'


def stock_of(rows):
    pipes=[m['spec'] for m in rows if m['unit']=='管米']
    wires=[m['spec'] for m in rows if m['unit']=='单线米']
    cores={m['core'] for m in rows if m['unit']=='单线米'}
    if (len(set(pipes))==len(set(wires))==1 and len(cores)==len(wires) and None not in cores
            and len(rows)==len(pipes)+len(wires)):
        return [pipes[0],len(pipes),wires[0],len(wires)]


def proposals(h,r,devices,rows,events):
    if r['sheet']!=h['scope']['sheet'] or r['state']=='人工排除':return
    blocked=unlocated_origins(h)
    uncertain=pending_contacts(h)
    for s in r['segments']:
        edge=s['edge']
        amounts=[m for m in rows if m['kind']=='水平' and m['edge']==edge]
        source={m['event'] for m in amounts}
        event=events[next(iter(source))] if len(source)==1 else {}
        method=end_method(h,r,dict(event=event['id'],edge=edge),events) if event else r.get('method')
        for end,contacts in enumerate(s['contacts']):
            for device in contacts:
                current=devices.get(device,[])
                d=current[0] if len(current)==1 else {}
                if any(e['device']==device and e['edge']==edge and e['kind']=='vertical'
                       and (e.get('design') or {}).get('end')==end for e in events.values()):
                    continue
                info,reason=references(h,d,method,s,end,devices)
                others=competing(h,device,d,edge,r['circuit']) if d else None
                manual=bool(s.get('snap'))
                aliases=[k for sheet,k in [(d.get('sheet'),d.get('id')),*d.get('aliases',[])] if sheet==r['sheet']]
                if deferred(r):reason='已暂缓，请先重新打开'
                elif r['missing']:reason='尚未取得原图范围'
                elif len(contacts)!=1 or not d:reason='设备别名或端点存在竞争'
                elif changed(h,d):reason='预算位置或类别变更，请重新确认归属'
                elif not (manual_witness(h,s,end,device) if manual else terminal_witness(h,s,end,device)):
                    reason='图符接触缺失或多个端共用轮廓，须另核端口'
                elif isinstance(others,str):reason=others
                elif not admitted(d):reason='设备安装说明有冲突或未核实适用性'
                elif d.get('trial_height') is not None:reason='设备有试摆对照高度，请先清除对照'
                elif s.get('split_origin') in blocked:
                    reason='拆分前已有未定位竖向或升降，请先核对原线，避免重复计量'
                elif any((r['sheet'],k) in uncertain for k in aliases) or any(m['event'] in pending_rises(h) for m in rows):
                    reason='已有升降或独立竖向，需排除同一位置'
                elif info.get('wall_peer') and (others or any(e['kind']=='vertical' and
                        (e['edge']==edge or e.get('wall_peer') in (device,info['wall_peer'])) for e in events.values())):
                    reason='同墙端已有竖向，请核对短接'
                elif any(e.get('wall_peer') in aliases for e in events.values()):
                    reason='同墙接续已计，禁止重复上下引'
                elif not event or not stock_of(amounts):reason='请先核定本段水平导管及导线'
                estimate=fmt(abs(D(info['target_m'])-D(info['path_m']))) if (
                    info['path_m'] is not None and reason in (None,'请先核定本段水平导管及导线')) else None
                m=estimate if not reason else None
                rule=info['installation']
                extra=bool(h['mirror'] or manual or others or method not in ('FC','FC/WC')
                           or rule.get('point')!='底边' or rule.get('datum')!='完成面'
                           or d.get('uid') in h.get('mount_rules',{}))
                yield dict(edge=edge,end=end,device=device,uid=d.get('uid'),name=d.get('name') or '待核设备',
                           **info,m=m,estimate_m=estimate,status='建议计入' if not reason else '需要确认',
                           independent=bool(isinstance(others,list)),reference_required=extra,
                           allowed=not reason,source_event=event.get('id'),legend_id=d.get('legend_id'),
                           reason=reason or '请确认本端独立、路径适用且无重复')


def terminal(h,r,a):
    from editor_topology import check_native,view_of
    events={e['id']:e for e in h['events']}
    rows=[m for m in h['materials'] if m['route']==r['id']]
    choices=[p for p in proposals(h,r,equipment(h),rows,events)
             if all(p[k]==a.get(k) for k in ('edge','end','device'))]
    require(a.get('confirmed') is True and a.get('normal_floor') is True and type(a['end']) is int
            and a['direction'] in ('进','出') and len(choices)==1 and choices[0]['allowed']
            and (not h['mirror'] or (a.get('mirror_confirmed') is True and view_of(h).get('mirror'))),
            '请确认本户独立有效端、楼板及安装依据，不能重复计量')
    part=choices[0]
    require(not part['reference_required'] or a.get('reference_confirmed') is True,'请明确确认路径和安装接线基点')
    if part['independent']:
        require(a.get('independent') is True and part['method']!='WC','须单独核对多端分线及独立进出位置')
        for other in events.values():
            if other['device']==part['device'] and other['kind']=='vertical':
                require(not (other['budget_direction']==a['direction']=='进') and
                        (D(other['target_m'])==D(part['target_m']) or
                         (other.get('height_override') or {}).get('independent')),'已有进端或同一设备接线高度不同')
    source=events[part['source_event']]
    stock=[m for m in rows if m['event']==source['id']]
    require(source['kind']=='horizontal' and source['scope']==key_of(h['scope'])
            and source['edge']==a['edge'] and source['circuit']==r['circuit'] and stock_of(stock)
            and source['material']==key_of([{k:v for k,v in m.items() if k!='route'} for m in stock])
            and all(m['kind']=='水平' and m['sheet']==r['sheet'] and m['edge']==a['edge']
                    and m['circuit']==r['circuit'] for m in stock),'请核对本段材料依据')
    ident=identity(h['uid'],'terminal',a)
    batch=[dict(m,event=ident,m=part['m'],kind='竖向',device=part['device'],manual=True,
                rule='人工确认独立'+a['direction']+'端 · '+a['reason']) for m in stock]
    start,stop=D(part['path_m']),D(part['target_m'])
    if a['direction']=='出':start,stop=stop,start
    design=dict(kind='竖向',edge=part['edge'],end=part['end'],m=part['m'],start_m=fmt(start),
                stop_m=fmt(stop),signed_m=fmt(stop-start),finish_m=part['finish_m'])
    view=view_of(h)
    seg=next(v for v in r['segments'] if v['edge']==part['edge'])
    if not seg.get('snap'):
        line=next(v for v in view['lines'] if v['id']==seg['id'])
        check_native(line,view)
        require(line['usable'] and line['contacts'][part['end']]==[part['device']],'原始设备端点不符')
    binding=[r['circuit'],*stock_of(batch),part['method']]
    basis=dict(edit=a,source=h['scope']['dxf'],route=r['id'],height=part)
    h['events'].append(dict(id=ident,manual=True,kind='vertical',edge=part['edge'],circuit=r['circuit'],
                            device=part['device'],native=None,design=design,scope=key_of(h['scope']),terminal_binding=binding,
                            installation=part['installation'],path_m=part['path_m'],target_m=part['target_m'],
                            budget_direction=a['direction'],independent=part['independent'],wall_peer=part.get('wall_peer'),
                            physical=None,outer_diameter=None,port=None,pipe_identity=None,
                            material=key_of([{k:v for k,v in m.items() if k!='route'} for m in batch]),
                            decision=key_of(a),basis=basis))
    h['materials'].extend(batch)
    r['remark']=a['reason']



def snap_ends(h,r,a):
    """Only explicit exact device anchors on a newly drawn path can create contacts."""
    ends=a['snap_ends']
    require(r.get('drawn') and a.get('points') and type(ends) is list and len(ends)==2,
            '请重新核对补画线路起终两端')
    devices=equipment(h)
    for i,item in enumerate(ends):
        if item is None:continue
        s=r['segments'][-i]
        d,k=unique_anchor(h,s['local'][-i])
        require(type(item) is dict and d and d['uid']==item.get('uid') and devices.get(k)==[d]
                and not changed(h,d) and k not in r['contacts'],'未捕捉唯一同图设备，不能绑定端点')
        flags=('normal_floor','reference_confirmed','confirmed')
        require(set(item)<={'uid','direction','independent','mirror_confirmed',*flags} and
                all(item.get(f,True) is True for f in flags),'端点安装确认不完整')
        s['contacts'][i]=[k]
        s.setdefault('snap',{})[str(i)]=d['uid']
        r['contacts'].append(k)
        r['end' if i else 'start']=d['name']
    for i,item in enumerate(ends):
        if not item or not item.get('direction'):continue
        s=r['segments'][-i]
        terminal(h,r,dict(op='terminal',id=r['id'],edge=s['edge'],end=i,device=s['contacts'][i][0],
                          direction=item['direction'],normal_floor=True,reference_confirmed=True,
                          mirror_confirmed=item.get('mirror_confirmed'),independent=item.get('independent'),
                          confirmed=True,reason=a['reason']))


def default_ids(h,d):
    devs=equipment(h)
    keys=('category','model','legend_id')
    if not all(d.get(k) for k in keys):return []
    result=[]
    for t in h['equipment']:
        if not all(t.get(k)==d[k] for k in keys):continue
        if (not admitted(t) or changed(h,t) or t.get('mount') or t.get('installation_attributes')
                or t.get('trial_height') is not None or t['uid'] in h.get('mount_rules',{})):continue
        ids=[k for k,items in devs.items() if t in items]
        if (len(ids)==1 and len(devs[ids[0]])==1
                and not occupied_device(ids[0],t,h['scope']['sheet'],h['events'])
                and not any(deferred(r) and ids[0] in r['contacts'] for r in h['routes'])):
            result.append(t['uid'])
    return result


def mount_sheet(h):
    result={}
    for d in h['equipment']:
        rule=installation(h,d)
        result[d['uid']]=dict(rule=rule,observed=observed(d),group=default_ids(h,d),
                               levels=local_levels(h,rule),changed=bool(changed(h,d)))
    for d,k,xy,unique in anchors(h):
        if unique and unique_anchor(h,xy)[0] is d:
            result[d['uid']].update(device=k,xy=xy)
    return result


def set_rule(h,a):
    devices=equipment(h)
    matches=[d for d in h['equipment'] if d.get('uid')==a['id']]
    require(len(matches)==1 and admitted(matches[0]) and not changed(h,matches[0])
            and matches[0].get('trial_height') is None,'请选择本户已核定的设备，清除试摆对照')
    d=matches[0]
    ids=[k for k,items in devices.items() if d in items]
    require(len(ids)==1 and len(devices[ids[0]])==1,'请核实设备在本图的唯一位置')
    key=ids[0]
    rules=h.setdefault('mount_rules',{})
    if a['mode']=='default':
        valid=default_ids(h,d)
        require(a.get('ids')==valid and valid and d['uid'] in valid,'同类缺省范围已变化，不能覆盖设备例外')
        rule=setting(a,h)
        for uid in valid:rules[uid]=dict(rule)
        return
    require(a['mode'] in ('single','reset','restore_all'),'请指定安装设置范围')
    require(not any(deferred(r) and key in r['contacts'] for r in h['routes']),'关联线路已暂缓，请先重新打开')
    if a['mode']=='restore_all':
        rules.pop(d['uid'],None)
    elif a['mode']=='reset':
        require(d['uid'] in rules,'设备未指定例外')
        del rules[d['uid']]
    else:
        rules[d['uid']]=setting(a,h)
    rule=installation(h,d)
    for e in h['events']:
        if e['kind']!='vertical':continue
        require(e.get('wall_peer')!=key,'已计同墙高差，请先取消高端后再复算')
        if e['device']!=key:continue
        row=next(m for m in h['materials'] if m['event']==e['id'])
        r=next(t for t in h['routes'] if t['id']==row['route'])
        seg=next(s for s in r['segments'] if s['edge']==e['edge'])
        method=end_method(h,r,dict(event=e['id'],edge=e['edge']), {v['id']:v for v in h['events']})
        info,reason=references(h,d,method,seg,e['design']['end'],devices)
        require(not reason and not e.get('wall_peer'),reason or '请先核实同墙高差')
        override=e.get('height_override')
        if override and a['mode']!='restore_all':
            previous=e.get('installation') or dict(point='底边',datum='完成面')
            require(all(rule.get(k)==previous.get(k) for k in ('datum','point')),
                    '安装基点改变，须先恢复独立端高度')
            item=dict(rule,height_m=override['height_m'],source='端部改高')
            target,issue=elevation(h,item)
            require(not issue,issue or '请复核独立端标高')
            info.update(installation=item,target_m=fmt(target),keep_override=True)
        change_height(h,r,dict(a,id=r['id'],event=e['id'],height=info['installation']['height_m'],finish=info['finish_m']),info)


def adjust_vertical(h,a):
    from manual_quantity import refresh,metres,write_part
    require(a.get('confirmed') is True,'请确认竖向调整')
    if a['op']=='mount_rule':return set_rule(h,a)
    r=next((r for r in h['routes'] if r['id']==a['id']),None)
    require(r and not deferred(r) and not r['missing'] and not r.get('members')
            and r['state']!='人工排除' and r['sheet']==h['scope']['sheet'],'请先核实线路状态')
    if a['op']=='independent_rise':
        edge=a['edge']
        station=metres(a['station'])
        delta=metres(a['signed'],True)
        seg=next((s for s in r['segments'] if s['edge']==edge),None)
        items=[m for m in h['materials'] if m['route']==r['id'] and m['kind']=='水平' and m['edge']==edge]
        require(seg and 0<station<D(seg['m']) and delta and len({m['event'] for m in items})==1
                and stock_of(items) and not rise_choices(h,r)
                and not any(e['edge']==edge and e.get('station_m') is not None and D(e['station_m'])==station
                            for e in h['events']),'请核对本段材料和实际升降位置，排除重复升降')
        pipe,pipes,wire,cores=stock_of(items)
        edit=dict(a,code=r['circuit'],pipe=pipe,pipes=pipes,wire=wire,cores=cores,steps=[fmt(delta)])
        write_part(h,edit,r,edge,'高差',abs(delta),1)
        h['events'][-1]['station_m']=fmt(station)
    else:
        e=next((v for v in h['events'] if v['id']==a['event'] and v['kind']=='vertical'),None)
        require(e and any(m['event']==e['id'] and m['route']==r['id'] for m in h['materials']),
                '请核对原设备端')
        if a['op']=='end_cancel':
            require(e.get('budget_direction') and not e.get('power_port'),'原审核端或分组端请按原范围复核')
            h['events'].remove(e)
            h['materials']=[m for m in h['materials'] if m['event']!=e['id']]
        else:
            require(a['op']=='end_restore' and not e.get('wall_peer'),'此端不能独立恢复')
            devices=equipment(h)
            matches=devices.get(e['device'],[])
            require(len(matches)==1 and admitted(matches[0]) and not changed(h,matches[0]),'安装依据有冲突')
            s=next(s for s in r['segments'] if s['edge']==e['edge'])
            method=end_method(h,r,dict(event=e['id'],edge=e['edge']),{v['id']:v for v in h['events']})
            info,reason=references(h,matches[0],method,s,e['design']['end'],devices)
            require(not reason,reason or '请核对安装设置')
            change_height(h,r,dict(a,height=info['height_m'],finish=info['finish_m']),info)
    r['remark']=a['reason']
    refresh(h,r)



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
            seg=segments[0]
            witness=(manual_witness(h,seg,side,e['device']) if seg.get('snap')
                     else terminal_witness(h,seg,side,e['device']))
            require(witness and len(matches)==1 and admitted(matches[0]),'端口见证或设备身份与原图不符')
            other=competing(h,e['device'],matches[0],e['edge'],e['circuit'],e['id'])
            require(not isinstance(other,str),'恢复后同一设备已有竖向或短接，请先撤销重复确认的设备端')
            for previous in other or ():
                require(D(e['target_m'])==D(previous['target_m']) or
                        any((x.get('height_override') or {}).get('independent') for x in (e,previous)),
                        '同一设备两端高度不一致，须明确确认独立端高度')
                require((e.get('independent') or previous.get('independent')) and not e.get('wall_peer')
                        and not (e.get('budget_direction')==previous['budget_direction']=='进'),
                        '设备端占用或进出方向冲突')
        occupied.add(key)
