"""Replay confirmed, household-scoped conditional changes. No physical/production grant."""
from copy import deepcopy
from decimal import Decimal as D, localcontext
from collections import defaultdict
from editor_levels import deferred, bundles, change_height, describe, batch_height, terminal, check_ends
from itertools import pairwise
import re
import editor_topology

from socket_budget import require, key_of
from review_routes import distance, overlapping, text, fmt, sum_by_spec, identity

OPS={'batch_mount','device_move','mount_rule','end_cancel','end_restore','independent_rise','power_group','resolve_rise','manual','restore_line','remove_quantity','batch_material','selected_material','height','terminal','batch_height'} | editor_topology.OPS
FIELDS=('routes','events','materials','totals','event_instances')


def metres(x,signed=False):
    require(isinstance(x,str) and re.fullmatch(r'[+-]?\d{1,4}(?:\.\d{1,12})?',x)
            and (signed or D(x)>=0),'附加长度请填写非负米数，升降用正负号')
    return D(x)


def qualify(a,h):
    require(a.get('confirmed') is True and any(c['code']==a['code'] and c['panel']==h['scope']['panel']
            for c in h['circuits']),'请明确确认本户空开和人工计量依据')
    require(re.fullmatch(r'(PC|SC|JDG|KBG|RPE|PVC)[1-9][0-9]{1,2}',a['pipe']) and
            re.fullmatch(r'(BV|BVR|BYJ|WDZ-BYJ|WDZN-BYJ) [1-9][0-9]{0,2}(?:\.[0-9]{1,3})?mm²',a['wire'])
            and all(type(a[k]) is int and 1<=a[k]<=50 for k in ['pipes','cores']),'请核对材料、管数和根数')
    require(re.fullmatch(r'(FC|CC|WC|SC|CE|CT|BC)([/、](FC|CC|WC|SC|CE|CT|BC))*',a['method']),
            '请明确敷设方式，如 FC/WC')
    require(type(a['steps']) is list and len(a['steps'])<=64,'请逐次填写板顶高差')
    return [('竖向',metres(a['rise']) if a['rise'] is not None else None),*[('高差',abs(metres(v,True))) for v in a['steps']],
            ('预留',metres(a['allowance']))]


def add_path(h,a):
    from cad_capture import wire_area
    k=a['id']
    require(re.fullmatch('[a-f0-9]{32}',k) and not any(
            r['id']==k or k in r.get('members',[]) or r.get('drawn') and
            any(s['group']==k for s in r['segments']) for r in h['routes']),'补画编号已在原线、合并或拆分区间中使用')
    d=h['drawing']
    view=[v for v in d['views'] if v['sheet']==a['sheet'] and v['kind']=='平面']
    require(len(view)==1 and a['sheet']==h['scope']['sheet'] and (not h['mirror'] or view[0].get('mirror')),
            '补画计入限本户已核动力平面')
    path=a['points']
    require(type(path)is list and 2<=len(path)<=128 and all(type(p)is list and len(p)==2 and
            all(type(c)in(int,float)and abs(c)<1e8 for c in p)for p in path),'补画折点无效')
    require(wire_area(path,d['plans'])==h['scope']['layout'],'补画越户或在户界上，请核对住户')
    occupied=[l['local'] for l in view[0]['lines']]
    for r in h['routes']:
        if r['sheet']!=a['sheet']: continue
        occupied.extend(s['local'] for s in r['segments'] if r.get('drawn') or s.get('moved'))
        for g in r['gaps']:
            left,right=[[s['local'][i] for i in [0,-1]] for s in r['segments']if s['edge'] in (g['a'],g['b'])]
            occupied.append(min(([x,y] for x in left for y in right),key=lambda p:distance(*p)))
    segs=[]
    for j,(p,q)in enumerate(pairwise(path)):
        require(distance(p,q)>0 and not any(overlapping(p,q,z)for z in occupied),'重合已画区间或恢复留白，不能重复计量')
        occupied.append([p,q])
        # Match native supplemental geometry precision, leaving headroom for subsequent
        # interval products and independent per-core sums under the 500-digit ledger.
        with localcontext() as geometry:
            geometry.prec=240
            length=fmt(distance(p,q))
        segs.append(dict(id=identity(h['uid'],k,j),edge='手绘-'+k+'-'+str(j+1),local=[p,q],
                         m=length,group=k,contacts=[[],[]]))
    name=text(a['name'])
    r=dict(id=k,number=k[:6].upper(),name=name,original=name,start='人工起点',end='人工终点',
           sheet=a['sheet'],drawn=True,segments=segs,edges=[s['edge']for s in segs],
           m=fmt(sum(D(s['m'])for s in segs)),gaps=[],contacts=[],state='待核',missing=False,offer=None,remark='',tags=[],circuit='')
    h['routes'].append(r)
    return r


def write_part(h,a,r,edge,kind,m,i,gap=None):
    if not m:return
    reason=('人工补画' if r.get('drawn') else '人工修改')+' · '+text(a['reason'])
    event=identity(h['uid'],r['id'],edge,kind,i,a)
    # Pipe count is independent of total core count. No pipe for wire allowance.
    batch=[]
    for spec,unit,count in [(a['pipe'],'管米',0 if kind=='预留' else a['pipes']),(a['wire'],'单线米',a['cores'])]:
        for index in range(count):
            batch.append(dict(event=event,circuit=a['code'],edge=edge,device=None,room=None,kind=kind,
                         sheet=r['sheet'],rule=reason,spec=spec,core=('芯'+str(index+1)) if unit=='单线米' else None,
                         unit=unit,m=fmt(m),manual=True,pipe_index=index+1 if unit=='管米' else None))
    basis=dict(edit=a,source=h['scope']['dxf'],route=r['id'])
    if gap:
        view=editor_topology.view_of(h)
        sources={s['edge']:s.get('source_edge',s['edge']) for s in r['segments']}
        editor_topology.check_gap(view,dict(gap,a=sources[gap['a']],b=sources[gap['b']]))
        basis.update(restore=True,cross_connect=False,observed=dict(sheet=r['sheet'],parts=[gap['a'],gap['b']],
                     crossers=[gap['cross']] if gap.get('cross') else []))
    h['events'].append(dict(id=event,manual=True,kind='gap' if gap else 'horizontal' if kind=='水平' else 'manual',
        edge=edge,circuit=a['code'],device=None,native=None,design=dict(kind=kind,edge=edge,m=fmt(m),
        start_m=None,stop_m=None,end=None),scope=key_of(h['scope']),physical=None,outer_diameter=None,
        port=None,pipe_identity=None,material=key_of(batch),decision=key_of(a),basis=basis))
    if kind=='高差':
        h['events'][-1]['design']['signed_m']=a['steps'][i-1]
    h['materials'].extend(dict(m,route=r['id'])for m in batch)


def journal(actions):
    changed=set()
    for a in actions:
        if a['op'] in OPS:
            changed.update(a['ids'] if a['op'] in ('batch_material','selected_material') else [a['id']])
            yield a
        elif a['op']=='note' and changed:
            yield a


def _note(r,a):
    # Distribute review decisions, not a merged name or membership.
    item=a['status']+' · '+a['reason']
    r['remark']=' ｜ '.join(filter(None,(r.get('remark'),item)))
    r['tags'].append(a['status'])
    for child in r.get('original_members',[]):
        _note(child,a)


def update(h,base,a):
    op=a['op']
    text(a['reason'])
    if op=='device_move':
        from device_move import apply
        return apply(h,a)
    if h.get('device_edits'):
        from device_move import guard
        guard(h,a)
    if op=='batch_mount':
        from editor_levels import adjust_vertical, admitted
        from learning16 import candidates, permits_mount
        items={x['uid']:x for x in h['equipment']}
        ids=a['ids']
        require(len(items)==len(h['equipment']) and type(ids)is list and ids and len(ids)==len(set(ids))
                and not h['mirror'] and a.get('confirmed') is True and a['id'] in items
                and admitted(items[a['id']]),'请逐项确认同户设备')
        valid={row['item']['uid'] for row in candidates(h,a['id'])['rows'] if row['eligible']}
        require(set(ids)<=(valid|{a['id']}) and all(permits_mount(h,items[i],a) for i in ids),
                '图层、设备或安装依据不符，明示高度与局部例外须用单台设置')
        trial=deepcopy(h,{id(h['drawing']):h['drawing']})
        for uid in ids:
            adjust_vertical(trial,dict(op='mount_rule',id=uid,mode='single',confirmed=True,reason=a['reason'],
                                      height=a['height'],point=a['point'],datum=a['datum']))
        h.update(trial)
        return
    if op in ('mount_rule','end_cancel','end_restore','independent_rise'):
        from editor_levels import adjust_vertical
        return adjust_vertical(h,a)
    if op=='power_group':
        from power_network import confirm
        return confirm(h,base,a)
    if op=='note':
        r=next((r for r in h['routes'] if r['id']==a['id']),None)
        require(r and a['status'] in ('备注','暂缓','拆分核对','确认避让','改接待核','确认排除','重新打开')
                and (not a.get('code') or a['code'] in {c['code'] for c in h['circuits']}),'请通过不计工程量或恢复原值处理')
        if a['status']=='确认排除':
            require(not any(m['route']==r['id'] for m in h['materials']) and not r.get('offer'),
                    '请先核对已计分量或批准依据')
            r['state']='人工排除'
        if a['status']=='重新打开' and r['state']=='人工排除':
            require('确认排除' in r['tags'],'请使用恢复原值或撤销本次排除')
            r['state']='漏收' if r['missing'] else '待核'
        r.update(name=text(a['name']),proposed=a.get('code'))
        _note(r,a)
        return
    if op in ('batch_material','selected_material'):
        ids=a['ids']
        scope={r['id'] for r in h['routes'] if r['circuit']==a['code'] and
               any(m['route']==r['id'] and m['kind']=='水平' for m in h['materials'])}
        require(type(ids)is list and len(ids)==len(set(ids))>0 and set(ids)<=scope,'请核对已计水平量及所属回路')
        require(not any(deferred(t) for t in h['routes'] if t['id'] in ids),
                '包含已暂缓的线路，请重新打开该线路或缩小选择范围')
        if op=='batch_material':
            require(set(ids)==scope,'整路修改成员有变，请重新预览')
        else:
            require(all(t['sheet']==a.get('sheet') and not t['missing'] and
                        t['state']!='人工排除'
                        for t in h['routes'] if t['id'] in ids),'请分图核量并移除暂缓、排除及缺失线路')
        require(not any(v in a for v in ('points','edge','add_edge','gap','horizontal_only')) and not any(m for _,m in qualify(a,h)),'整路仅允许调整水平材料')
        items=[m for m in h['materials'] if m['route'] in ids]
        require(len(bundles(items,{e['id']:e for e in h['events']}))<=1 or a.get('replace_specs') is True,
                '回路内有多种规格或配法，请明确统一调整')
        for k in sorted(ids):
            update(h,base,dict(a,op='manual',id=k,horizontal_only=True))
        return
    k=a['id']
    r=next((r for r in h['routes']if r['id']==k),None)
    if 'points'in a and op!='reshape':
        require(op=='manual' and not r,'不能以补画替换原始位置')
        r=add_path(h,a)
    require(r and op in OPS,'找不到本户线路')
    require(op in ('merge','unmerge','split','disconnect','connect') or not deferred(r),
            '线路已暂缓，保留原量。请先重新打开再修改')
    if op in editor_topology.OPS:
        return editor_topology.apply(h,r,a)
    if op=='batch_height':
        return batch_height(h,r,a)
    if op=='resolve_rise':
        from editor_levels import resolve_rise
        return resolve_rise(h,r,a)
    if op=='terminal':
        return terminal(h,r,a)
    if op=='height':
        return change_height(h,r,a)
    edge=a.get('edge')
    require(edge is None or (edge in r['edges'] and op=='manual'),'请核对修改区间')
    require(op=='manual' or 'horizontal_only' not in a,'排除与恢复必须覆盖整条线路')
    require(type(a.get('horizontal_only',False)) is bool and type(a.get('add_edge',False)) is bool,
            '请明确是否仅改水平或补计单段')
    addition=a.get('add_edge') is True
    pair=a.get('gap')
    require(not addition or edge and not a.get('horizontal_only'),'请选择未计量区间')
    require(pair is None or op=='manual' and edge is None and type(pair) is list and len(pair)==2,
            '恢复留白请指定两侧原图线')
    partial=edge is not None or a.get('horizontal_only') is True or pair is not None
    rows=[x for x in h['materials'] if x['route']==k]
    horizontals=[x for x in rows if x['kind']=='水平']
    events={e['id']:e for e in h['events']}
    if op=='manual':
        require(not r['missing'] and r['state']!='人工排除','请先核对漏收或恢复排除项')
        require(not r['circuit'] or r['circuit']==a['code'],'请单独确认回路归属调整')
        require(edge or pair is not None or len(bundles(rows,events))<=1 or a.get('replace_specs') is True,
                '含多种材料、根数或敷设方式，请按段核对或明确统一修改')
        require(not addition or not any(x['edge']==edge for x in rows),'本段已有材料，请选择修改')
        require(not r.get('members') or horizontals or addition or pair is not None,
                '合并线路不能整条补计，请只选未计段')
    preserve=op=='manual' and a.get('rise') is None
    if preserve and any(x['kind']!='水平' for x in rows):
        require(not a['steps'] and not metres(a['allowance']),'保留端部时请勿重复指定附加量')
        partial=True
    if op=='manual' and not partial:
        require(not any(events[x['event']].get('station_m') is not None for x in rows),
                '已有定位升降，请仅改水平或先撤销原高差')
        require(not any(x['kind']=='竖向' and (x.get('device') or events[x['event']].get('device'))
                        for x in rows),'不能以合计长度替换设备端，请仅改水平，或在竖向明细中单独核对、取消该端')
    def affected(x):
        return pair is None and x['route']==k and (not partial or x['kind']=='水平' and (not edge or x['edge']==edge))
    old=[x for x in h['materials']if affected(x)]
    if partial and not addition and pair is None:
        selected={x['edge'] for x in old}
        for x in rows:
            if x['edge'] not in selected or x['kind']!='竖向':continue
            event=events[x['event']]
            if event.get('terminal_binding'):
                require(event['terminal_binding']==[a[k] for k in ('code','pipe','pipes','wire','cores','method')],
                        '此段已确认沿地有效端，请先撤销该端再改回路、敷设和配法')
            elif event['kind']=='vertical' and event.get('device'):
                require(a['method'] in ('FC','FC/WC'),'此段已有沿地有效端，改变敷设前请重新核对竖向')
    drop={x['event'] for x in old}
    existing=[e for e in h['events'] if e['id'] in drop]
    h['materials']=[x for x in h['materials']if not affected(x)]
    h['events']=[e for e in h['events']if e['id'] not in drop]
    if op=='restore_line':
        require(not r.get('members') and not r.get('parent_route') and not r.get('links'),
                '请先取消合并、接续或撤销拆分')
        h['routes'].remove(r)
        h['routes'].extend(deepcopy(v)for v in base['routes']if v['id']==k)
        orig=[v for v in base['materials']if v['route']==k]
        h['materials'].extend(deepcopy(orig))
        from editor_levels import equipment
        devices=equipment(h)
        require(not any(d.get('uid') in h.get('mount_rules',{}) for m in orig if m['kind']=='竖向'
                        for d in devices.get(m['device'],[])),'恢复原线前请先恢复对应设备安装高度')
        h['events'].extend(deepcopy(v)for v in base['events']if v['id'] in {m['event'] for m in orig})
        return
    if op=='remove_quantity':
        r.update(state='人工排除',remark=a['reason'])
        return
    parts=qualify(a,h)
    require(not parts[-1][1] or not any(m['kind']=='预留' and m['circuit']==a['code']
            for m in h['materials']),'本回路已有预留，不能重复计入，请核实原预留')
    require(not r.get('members') or not any(m for _,m in parts),'请在原分段确认独立端部与升降')
    require(r['sheet']==h['scope']['sheet'] and r['sheet']==a['sheet'] and not any(v['missing'] for v in base['routes'] if v['id']==k),
            '仅支持本户动力平面，请先处理漏收')
    if partial:
        require((addition or pair is not None or any(x['kind']=='水平'for x in old))
                and not any(m for _,m in parts),'局部只替换已计水平段的规格，不能改接或增加端部')
    if not r.get('drawn'):
        byid={l['id']:l for v in h['drawing']['views']if v['sheet']==r['sheet'] for l in v['lines']}
        for s in r['segments']:
            if edge and edge!=s['edge']:continue
            line=byid[s['id']]
            editor_topology.check_native(line,editor_topology.view_of(h))
            require(line['edge']==s.get('source_edge',s['edge']) and
                    (s.get('interval_id') or s.get('moved') and s['original_local_mm']==line['local'] or line['local']==s['local'] and D(s['m'])==D(str(line['length']))),
                    '核量段与图元范围不符')
            require(line['usable'] and not line['curved'] and not line.get('bulge')
                    and (line['area']==h['scope']['layout'] or bool(r['offer'] and old)),
                    '原始区间为曲线、跨界或未确定')
            require(abs(sum(distance(p,q) for p,q in pairwise(s['local']))-D(s['m']))<D('1e-8'),
                    '图元几何与毫米换算结果不符')
            require(not any(overlapping(p,q,v['local'])for p,q in pairwise(s['local'])
                        for v in byid.values() if v['id']!=s['id']),'存在重合区间，请核实管线占用')
    if addition:
        segment=next(s for s in r['segments'] if s['edge']==edge)
        write_part(h,a,r,edge,'水平',D(segment['m']),0)
    elif pair is not None:
        gap=next((g for g in r['gaps'] if set(pair)=={g['a'],g['b']}),None)
        require(gap and gap['status']=='confirmed' and all({x['unit'] for x in horizontals
                if x['edge']==side}=={'管米','单线米'} for side in pair),
                '缺少本户可恢复留白，或两侧尚未计量')
        require(not any(events[m['event']]['kind']=='gap' and
                set(events[m['event']]['basis']['observed']['parts'])==set(pair) for m in horizontals),
                '留白已计入，不能再次补长')
        write_part(h,a,r,gap['a']+' / '+gap['b'],'水平',D(gap['m']),0,gap)
    elif horizontals:
        # Replace only admitted intervals, including the original precision of a restored gap.
        for i,event in enumerate(existing):
            if event['kind'] not in ('gap','horizontal'):
                continue
            items=[x for x in old if x['event']==event['id']]
            require((not partial or {x['unit'] for x in items}=={'管米','单线米'}) and
                    len({(x['edge'],D(x['m'])) for x in items})==1,'请逐笔核实独立线束或管段')
            part=items[0]
            gap=None
            if event['kind']=='gap':
                sides=event['basis']['observed']['parts']
                gap=next((g for g in r['gaps'] if {g['a'],g['b']}==set(sides)),None)
                require(gap is not None,'恢复区间无原始依据')
            write_part(h,a,r,part['edge'],'水平',D(part['m']),i,gap)
    else:
        require(not rows,'本线仅有端部，请逐段补计水平')
        for s in r['segments']:
            write_part(h,a,r,s['edge'],'水平',D(s['m']),0)
        for g in r['gaps']:
            write_part(h,a,r,g['a']+' / '+g['b'],'水平',D(g['m']),0,g)
    if not partial:
        require(not r.get('members') or not any(x['kind']!='水平' for x in rows),
                '合并线路应按原区间核实端部，请仅修改水平')
        for i,(kind,m) in enumerate(parts):
            write_part(h,a,r,r['edges'][0],kind,m,i)
    r.update(circuit=a['code'],remark=a['reason'],method='分段见明细' if edge or pair else a['method'])
    refresh(h,r)
    if 'snap_ends' in a:
        from editor_levels import snap_ends
        require('points' in a,'仅补画可以指定捕捉端')
        snap_ends(h,r,a)


def refresh(h,r):
    rows=[m for m in h['materials'] if m['route']==r['id']]
    if r['missing'] or r['state']=='人工排除':
        return
    covered={edge for edge in r['edges'] if {m['unit'] for m in rows
             if m['edge']==edge and m['kind']=='水平'}=={'管米','单线米'}}
    events={m['event'] for m in rows}
    from review_model import path_method
    original={(t['sheet'],edge):t['method'] for t in h.get('prior',h)['routes'] for edge in t['edges']}
    methods=set()
    for event in h['events']:
        if event['id'] not in events or event['kind'] not in ('horizontal','gap'):
            continue
        parts=event['basis']['observed']['parts'] if event['kind']=='gap' else [event['edge']]
        methods.add(path_method(event,r['sheet'],[s for s in r['segments'] if s['edge'] in parts],original))
    if methods:
        r['method']=next(iter(methods)) if len(methods)==1 else '分段见明细'
    restored=sum(e['kind']=='gap' and e['id'] in events for e in h['events'])
    full=set(r['edges'])<=covered and restored==len(r['gaps'])
    r['state']=('人工计入' if any(m.get('manual') for m in rows) else '已计水平') if full else (
        '部分计量' if rows else '待核')


def _held(h):
    ids={r['id'] for r in h['routes'] if deferred(r)}
    return {k:key_of([m for m in h['materials'] if m['route']==k]) for k in ids}


def replay(h,edits):
    h.pop('device_edits',None)
    h.pop('mount_rules',None)
    if h.get('revision')=='residential-delivery-v2':
        editor_topology.check_event_native(h)
        h['editing_sources']=editor_topology.source_stamp(h)
        check_ends(h)
    if not edits:return
    scope=h['scope']
    require(scope['unit']=='mm' and h['uid']==identity(scope,h['mirror'])
            and (('snapshot' not in scope and 'revision' not in h and 'snapshot' not in h['drawing'])
                 or scope.get('snapshot') and h['drawing'].get('snapshot')==scope['snapshot']
                 and h['drawing'].get('dxf')==scope['dxf'])
            and all(e['scope']==key_of(scope) for e in h['events']),'工程图版、原始来源、事件或毫米单位不符')
    rows=defaultdict(list)
    for m in h['materials']:
        rows[m['event']].append({k:v for k,v in m.items() if k!='route'})
    require(len(rows)==len(h['events']) and all(e['id'] in rows and e['material']==key_of(rows[e['id']])
            for e in h['events']),'原始材料明细与核量事件不符')
    base=deepcopy({k:h[k]for k in FIELDS})
    h['prior']=base
    _finish(h,base,edits)


def _next_move(current, edit):
    """Internal only. Input rebuilt by review_home during this same request."""
    from decimal import localcontext
    require(edit['op']=='device_move','单步更新仅支持移位')
    with localcontext() as ctx:
        ctx.prec = 500
        # Static source drawing remains read-only as in make(). Isolate mutable state.
        h = deepcopy(current, {id(current['drawing']): current['drawing']})
        h['adjustments'].append(edit)
        if 'prior' not in h:
            replay(h,[edit])
        else:
            _finish(h,h['prior'],[edit])
        return h


def _finish(h,base,edits):
    for a in edits:
        # Nested or group actions can affect a route other than the clicked one.
        frozen=None if a['op'] in ('note','merge','unmerge','split') else _held(h)
        update(h,base,a)
        if frozen is not None:
            require(_held(h)==frozen,'操作涉及已暂缓的线路，请先重新打开')
        editor_topology.connected_codes(h)
        editor_topology.check_budget_gaps(h)
        check_ends(h)
    h['totals']=sum_by_spec(h['materials'])
    h['event_instances']={e['id']:identity(h['uid'],e['id']) for e in h['events']}
    require(len(h['event_instances'])==len(h['events']),'重复事件')
    require(len({(r['sheet'],r['name'])for r in h['routes']})==len(h['routes']),'线路重名，请改名')
    h['difference']={s:fmt(D(h['totals'].get(s,0))-D(base['totals'].get(s,0)))
                     for s in sorted(h['totals'].keys()|base['totals'].keys())}


def recheck(h):
    with localcontext() as ctx:
        ctx.prec=500
        _recheck(h)


def _recheck(h):
    """Caller first validates the original snapshot with the legacy ledger contract."""
    original=h['prior']
    require(set(original)==set(FIELDS) and not any(r.get('manual')for r in original['materials'])
            and not any(r.get('drawn')for r in original['routes']),'原始核量快照无效')
    check={**h,**deepcopy(original)}
    edits=list(journal(h['adjustments']))
    require(edits,'缺少必要修改说明')
    replay(check,edits)
    require(all(h.get(k)==check.get(k) for k in ("device_edits","mount_rules")),"设备位置或安装设置与重放不符")
    require(all(h[k]==check[k]for k in (*FIELDS,'difference')),'手工修改和实际计量不符，请重新计算')


def spatial(h):
    plans={v['sheet']:v for v in h['drawing']['views']}
    for r in h['routes']:
        if not r.get('drawn'):continue
        view=plans[r['sheet']]
        x,y=view['origin']
        for seg in r['segments']:
            coords=[[view['mirror']['offset']-a if h['mirror'] else a,b]for a,b in seg['local']]
            yield dict(id=seg.get('interval_id',seg['id']),parent_id=seg['id'],sheet=r['sheet'],route=r['id'],frame=view.get('frame'),local=seg['local'],
                       world_mm=[[x+a,y+b,None]for a,b in coords],native=None,physical_axis=None,
                       installation=None,port=None,outer_diameter=None,mirror=h['mirror'],source='人工补画')
