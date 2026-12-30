"""Replay confirmed, household-scoped conditional changes. No physical/production grant."""
from copy import deepcopy
from decimal import Decimal as D
from collections import defaultdict
from itertools import pairwise
import re

from socket_budget import require, key_of
from review_routes import distance, overlapping, text, fmt, sum_by_spec, identity

OPS={'manual','restore_line','remove_quantity','batch_material'}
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
    return [('竖向',metres(a['rise'])),*[('高差',abs(metres(v,True))) for v in a['steps']],
            ('预留',metres(a['allowance']))]


def add_path(h,a):
    from cad_capture import wire_area
    k=a['id']
    require(re.fullmatch('[a-f0-9]{32}',k) and not any(r['id']==k for r in h['routes']),'补画编号重复')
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
        if r.get('drawn'):occupied.extend(s['local'] for s in r['segments'])
        for g in r['gaps']:
            left,right=[[s['local'][i] for i in [0,-1]] for s in r['segments']if s['edge'] in (g['a'],g['b'])]
            occupied.append(min(([x,y] for x in left for y in right),key=lambda p:distance(*p)))
    segs=[]
    for j,(p,q)in enumerate(pairwise(path)):
        require(distance(p,q)>0 and not any(overlapping(p,q,z)for z in occupied),'重合已画区间或恢复留白，不能重复计量')
        occupied.append([p,q])
        segs.append(dict(id=identity(h['uid'],k,j),edge='手绘-'+k+'-'+str(j+1),local=[p,q],
                         m=fmt(distance(p,q)),group=k,contacts=[[],[]]))
    name=text(a['name'])
    r=dict(id=k,number=k[:6].upper(),name=name,original=name,start='人工起点',end='人工终点',
           sheet=a['sheet'],drawn=True,segments=segs,edges=[s['edge']for s in segs],
           m=fmt(sum(D(s['m'])for s in segs)),gaps=[],contacts=[],missing=False,offer=None,remark='',tags=[],circuit='')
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
        basis.update(restore=True,cross_connect=False,observed=dict(sheet=r['sheet'],parts=[gap['a'],gap['b']],
                     crossers=[gap['cross']] if gap.get('cross') else []))
    h['events'].append(dict(id=event,manual=True,kind='gap' if gap else 'horizontal' if kind=='水平' else 'manual',
        edge=edge,circuit=a['code'],device=None,native=None,design=dict(kind=kind,edge=edge,m=fmt(m),
        start_m=None,stop_m=None,end=None),scope=key_of(h['scope']),physical=None,outer_diameter=None,
        port=None,pipe_identity=None,material=key_of(batch),decision=key_of(a),basis=basis))
    h['materials'].extend(dict(m,route=r['id'])for m in batch)


def journal(actions):
    changed=set()
    for a in actions:
        if a['op'] in OPS:
            changed.update(a['ids'] if a['op']=='batch_material' else [a['id']])
            yield a
        elif a['op']=='note' and a['id'] in changed:
            yield a


def update(h,base,a):
    op=a['op']
    text(a['reason'])
    if op=='note':
        r=next((r for r in h['routes'] if r['id']==a['id']),None)
        require(r and a['status'] in ('备注','暂缓','拆分核对','确认避让','改接待核')
                and (not a.get('code') or a['code'] in {c['code'] for c in h['circuits']}),'请通过不计工程量或恢复原值处理')
        r.update(name=text(a['name']),remark=a['status']+' · '+a['reason'],proposed=a.get('code'))
        r['tags'].append(a['status'])
        return
    if op=='batch_material':
        ids=a['ids']
        require(type(ids)is list and len(ids)==len(set(ids))>0 and
                set(ids)=={r['id']for r in h['routes'] if r['circuit']==a['code'] and
                    any(m['route']==r['id'] and m['kind']=='水平' for m in h['materials'])},'整路修改成员有变，请重新预览')
        require(not any(v in a for v in ('points','edge')) and not any(m for _,m in qualify(a,h)),'整路仅允许调整水平材料')
        for k in ids:
            update(h,base,dict(a,op='manual',id=k,horizontal_only=True))
        return
    k=a['id']
    r=next((r for r in h['routes']if r['id']==k),None)
    if 'points'in a:
        require(op=='manual' and not r,'不能以补画替换原始位置')
        r=add_path(h,a)
    require(r and op in OPS,'找不到本户线路')
    edge=a.get('edge')
    require(edge is None or (edge in r['edges'] and op=='manual'),'请核对修改区间')
    require(op=='manual' or 'horizontal_only' not in a,'排除与恢复必须覆盖整条线路')
    partial=edge is not None or a.get('horizontal_only') is True
    def affected(x):
        return x['route']==k and (not partial or x['kind']=='水平' and (not edge or x['edge']==edge))
    old=[x for x in h['materials']if affected(x)]
    drop={x['event'] for x in old}
    existing=[e for e in h['events'] if e['id'] in drop]
    h['materials']=[x for x in h['materials']if not affected(x)]
    h['events']=[e for e in h['events']if e['id'] not in drop]
    if op=='restore_line':
        h['routes'].remove(r)
        h['routes'].extend(deepcopy(v)for v in base['routes']if v['id']==k)
        orig=[v for v in base['materials']if v['route']==k]
        h['materials'].extend(deepcopy(orig))
        h['events'].extend(deepcopy(v)for v in base['events']if v['id'] in {m['event'] for m in orig})
        return
    if op=='remove_quantity':
        r.update(state='人工排除',remark=a['reason'],missing=False)
        return
    parts=qualify(a,h)
    require(r['sheet']==h['scope']['sheet'] and r['sheet']==a['sheet'] and not any(v['missing'] for v in base['routes'] if v['id']==k),
            '仅支持本户动力平面，请先处理漏收')
    if partial:
        require(r['circuit']==a['code'] and any(x['kind']=='水平'for x in old)
                and not any(m for _,m in parts),'局部只替换已计水平段的规格，不能改接或增加端部')
    if not r.get('drawn'):
        byid={l['id']:l for v in h['drawing']['views']if v['sheet']==r['sheet'] for l in v['lines']}
        for s in r['segments']:
            line=byid[s['id']]
            require(line['usable'] and not line['curved'] and not line.get('bulge')
                    and (line['area']==h['scope']['layout'] or bool(r['offer'] and old)),
                    '原始区间为曲线、跨界或未确定')
            require(not any(overlapping(p,q,v['local'])for p,q in pairwise(s['local'])
                        for v in byid.values() if v['id']!=s['id']),'存在重合区间，请核实管线占用')
    if partial:
        # A material edit may change multiplicity, never the admitted length or the
        # set of occupied intervals. In particular don't expand a partial branch.
        for i,event in enumerate(existing):
            items=[x for x in old if x['event']==event['id']]
            require(event['kind'] in ('gap','horizontal') and
                    {x['unit'] for x in items}=={'管米','单线米'} and
                    len({(x['edge'],D(x['m'])) for x in items})==1,'请逐笔核实独立线束或管段')
            part=items[0]
            gap=None
            if event['kind']=='gap':
                pair=event['basis']['observed']['parts']
                gap=next((g for g in r['gaps'] if {g['a'],g['b']}==set(pair)),None)
                require(gap is not None,'恢复区间无原始依据')
            write_part(h,a,r,part['edge'],'水平',D(part['m']),i,gap)
        r.update(remark=a['reason'],method='分段见明细' if edge else a['method'])
        return
    r.update(circuit=a['code'],remark=a['reason'],state='人工计入',method=a['method']if not edge else '分段见明细')
    for s in r['segments']:
        if not edge or edge==s['edge']:write_part(h,a,r,s['edge'],'水平',D(s['m']),0)
    if not edge:
        for g in r['gaps']:write_part(h,a,r,g['a']+' / '+g['b'],'水平',D(g['m']),0,g)
    if not partial:
        for i,(kind,m)in enumerate(parts):write_part(h,a,r,r['edges'][0],kind,m,i)


def replay(h,edits):
    if not edits:return
    base=deepcopy({k:h[k]for k in FIELDS})
    h['prior']=base
    for a in edits:update(h,base,a)
    h['totals']=sum_by_spec(h['materials'])
    h['event_instances']={e['id']:identity(h['uid'],e['id']) for e in h['events']}
    require(len(h['event_instances'])==len(h['events']),'重复事件')
    require(len({(r['sheet'],r['name'])for r in h['routes']})==len(h['routes']),'线路重名，请改名')
    h['difference']={s:fmt(D(h['totals'].get(s,0))-D(base['totals'].get(s,0)))
                     for s in sorted(h['totals'].keys()|base['totals'].keys())}


def recheck(h):
    """Caller first validates the original snapshot with the legacy ledger contract."""
    original=h['prior']
    require(set(original)==set(FIELDS) and not any(r.get('manual')for r in original['materials'])
            and not any(r.get('drawn')for r in original['routes']),'原始核量快照无效')
    check={**h,**deepcopy(original)}
    edits=list(journal(h['adjustments']))
    require(edits,'缺少必要修改说明')
    replay(check,edits)
    require(all(h[k]==check[k]for k in (*FIELDS,'difference')),'手工修改和实际计量不符，请重新计算')


def spatial(h):
    plans={v['sheet']:v for v in h['drawing']['views']}
    for r in h['routes']:
        if not r.get('drawn'):continue
        view=plans[r['sheet']]
        x,y=view['origin']
        for seg in r['segments']:
            coords=[[view['mirror']['offset']-a if h['mirror'] else a,b]for a,b in seg['local']]
            yield dict(id=seg['id'],sheet=r['sheet'],route=r['id'],frame=view.get('frame'),local=seg['local'],
                       world_mm=[[x+a,y+b,None]for a,b in coords],native=None,physical_axis=None,
                       installation=None,port=None,outer_diameter=None,mirror=h['mirror'],source='人工补画')
