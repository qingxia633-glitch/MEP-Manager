"""Read-only trace from verified spatial events, and isolated local revisions."""
from decimal import Decimal as D, localcontext
from collections import defaultdict
from copy import deepcopy
import re

from socket_budget import key_of, require


def associate(lines, events, rows):
    """One verified scope. Display labels are never parsed as identifiers."""
    peers = {(l['sheet'],l['edge']):{l['edge']} for l in lines}
    gaps = {}
    for e in events:
        if e['kind'] != 'gap':
            continue
        b = e['basis']
        obs = b['observed']
        sheet = obs['sheet']
        a,c = obs['parts']
        require(b['restore'] is True and b['cross_connect'] is False and a!=c
                and not set(obs['crossers']).intersection((a,c))
                and all((sheet,k) in peers for k in (a,c)) and e['id'] not in gaps,
                '避让两侧来源不完整')
        siblings = peers[sheet,a] | peers[sheet,c]
        for k in siblings:
            peers[sheet,k] = siblings
        gaps[e['id']] = sheet,a
    for l in lines:
        l['peers'] = sorted(peers[l['sheet'],l['edge']])
    for row in rows:
        s,a = gaps.get(row['event'],(row['sheet'],row['edge']))
        require(s==row['sheet'],'跨图留白不能共用')
        row['members'] = sorted(peers.get((s,a),{a}))


def identity(*parts):
    return key_of(list(parts))


def fmt(num):
    return format(num,'f')


def distance(a,b):
    return sum((D(str(x))-D(str(y)))**2 for x,y in zip(a[:2],b[:2])).sqrt()/1000


def sum_by_spec(rows):
    counts = defaultdict(D)
    for row in rows:
        counts[row['spec']] += D(row['m'])
    return {k:fmt(v) for k,v in counts.items()}

def principal(d):
    return {k:d[k] for k in ('id','sheet','edge','layer','native','contacts')}


def approve(scope, lines, circuits, decision, rows, events):
    """An optional signed-off horizontal addition, never inferred from geometry."""
    require(scope['unit']=='mm' and decision['scope']==key_of(scope)
            and decision['kind']=='same-unit-horizontal' and decision['authority'].strip()
            and decision['source']==scope['dxf'], '补充依据已失效')
    ids = decision['edges']
    require(len(set(ids))==len(ids)>0 and len(set(decision['ports']))==2, '支路重复或未明确两端')
    by = {l['edge']:l for l in lines if l['sheet']==scope['sheet']}
    require(set(ids)<=by.keys(),'原图换版或漏段')
    legs = [by[i] for i in ids]
    require(key_of(list(map(principal,legs)))==decision['geometry']
            and all(l['branch_area']==scope['layout'] for l in legs),'图元、户界或接入点不符')
    circuit = [c for c in circuits if c['code']==decision['circuit']]
    require(len(circuit)==1 and circuit[0]['panel']==scope['panel']
            and all(circuit[0][k]==decision[k] for k in ('pipe','wire','method','sheet','breaker'))
            and re.fullmatch(r'[A-Z]+\d+',decision['pipe']), '系统图材料或空开不符')
    match = re.fullmatch(r'BV 3×([1-9]\d*(?:\.\d+)?)',decision['wire'])
    require(match and decision['method'], '仅支持已核三芯 BV 支路')
    used = {m for row in rows if row['sheet']==scope['sheet'] for m in row['members']}
    require(not used.intersection(ids), '已有材料事件占用')
    cur = None
    seen = set()
    result = []
    for i,l in enumerate(legs):
        require(len(l['native'])==2 and l['usable'] and not l['curved'] and not l.get('bulge'), '只接受平面直段')
        (a,b),(u,v) = l['native'], l['contacts']
        if (u!=[decision['ports'][0]] if i==0 else a!=cur):
            a,b,u,v = b,a,v,u
        require((u==[decision['ports'][0]] if i==0 else (a==cur and not u))
                and (v==[decision['ports'][1]] if i==len(legs)-1 else not v)
                and tuple(b) not in seen and a[2:]==b[2:] and a!=b,
                '支路方向、端口或平面接续有争用')
        seen.add(tuple(a))
        cur = b
        if i:
            require(sum(a in t['native'] for t in by.values())==2,'中间存在竞争分支')
        for t in by.values():
            if t is not l:
                require(not overlapping(a,b,t['native']), '原图存在共享或重叠区间')
        with localcontext() as ctx:
            ctx.prec = 240
            m = fmt(distance(a,b))
        require(abs(D(m)-D(str(l['length'])))<D('1e-8'),'原图长度与直线不符')
        event = identity(scope,'supplement',l['id'])
        batch = [dict(event=event,circuit=circuit[0]['code'],edge=l['edge'],device=None,room=None,
                      kind='水平',sheet=scope['sheet'],rule=decision['authority'],spec=spec,
                      core=core,unit='单线米' if core else '管米',m=m)
                 for core,spec in [(None,decision['pipe'])]+[(c,'BV '+match[1]+'mm²') for c in ['L','N','PE']]]
        events.append(dict(id=event,kind='horizontal',edge=l['edge'],circuit=circuit[0]['code'],
                           device=None,native=l['native'],design=dict(kind='水平',m=m,edge=l['edge'],
                           start_m=None,stop_m=None,end=None),scope=key_of(scope),physical=None,
                           outer_diameter=None,port=None,pipe_identity=None,material=key_of(batch),
                           decision=key_of(decision),basis=decision))
        result.extend(dict(row,members=[l['edge']]) for row in batch)
    rows.extend(result)


def overlapping(a,b,points):
    axis = int(abs(a[0]-b[0])<abs(a[1]-b[1]))
    lo,hi = sorted((a[axis],b[axis]))
    def aligned(p):
        return abs((p[0]-a[0])*(b[1]-a[1])-(p[1]-a[1])*(b[0]-a[0])) <= 1e-6*max(1,hi-lo)
    for p,q in zip(points,points[1:]):
        if aligned(p) and aligned(q):
            c,d = sorted((p[axis],q[axis]))
            if min(hi,d)>max(lo,c):
                return True
    return False


def text(x):
    require(type(x) is str and 0<len(x.strip())<=180 and not re.search(r'[\x00-\x1f]',x)
            and x.strip()[0] not in '=+-@','请填写简短的有效中文说明，不能以公式符号开始')
    return x.strip()


def trial(what, route, others):
    """Never write a manual scenario into the measured ledger."""
    points = what.get('points')
    if points is not None:
        require(type(points) is list and 2<=len(points)<=128 and all(type(p) is list and len(p)==2
                and all(type(x) in (int,float) and abs(x)<1e8 for x in p) for p in points),'请指定有效转折点')
        path = [points[0]]
        for a,b in zip(points,points[1:]):
            require(a!=b and not any(overlapping(a,b,z) for z in others+[path]),'补线重复或与已有区间重叠')
            path.append(b)
        length = sum(distance(a,b) for a,b in zip(points,points[1:]))
    else:
        length = D(route['m'])
        if what.get('edge'):
            found = [s for s in route['segments'] if s['edge']==what['edge']]
            require(len(found)==1,'不属于本线路')
            length = D(found[0]['m'])
    n = what['cores']
    require(type(n)is int and 0<n<=100 and re.fullmatch(r'[A-Z]{1,8}[1-9][0-9]{0,2}',what['pipe'])
            and re.fullmatch(r'[A-Z-]{1,10} [1-9]\d{0,2}(\.\d+)?mm²',what['wire']), '核对推演材料规格及根数')
    start,end = [D(str(what.get(k,v))) for k,v in [('from',0),('to',1)]]
    extra = D(str(what.get('rise',0)))
    require(0<=start<end<=1 and 0<=extra<=100,'核对区间比例和附加长度')
    return dict(what,m=fmt(length*(end-start)+extra),wire_m=fmt((length*(end-start)+extra)*n),
                method=text(what['method']),status='手工推演，未计入条件量')


def make(report, drawing, mirror, decision, actions):
    with localcontext() as ctx:
        ctx.prec = 500
        from manual_quantity import journal,replay
        # Apply is materialised before manual edits. Check holds in actual user order.
        paused=set()
        for action in actions:
            if action['op']=='note':
                if action['status']=='暂缓':
                    paused.add(action['id'])
                elif action['status']=='重新打开':
                    paused.discard(action['id'])
            if action['op']=='apply':
                require(action['id'] not in paused,'请先重新打开暂缓线路再应用补量')
        entries=list(journal(actions))
        included=set(map(id,entries))
        reg=[a for a in actions if id(a) not in included]
        h=build(deepcopy(report),drawing,mirror,decision,reg)
        h['adjustments']=actions
        replay(h,entries)
        return h


def build(h, drawing, mirror, decision, actions):
    scope = h['scope']
    uid = identity(scope,mirror)
    layout = scope['layout']
    h.update(uid=uid,mirror=mirror,instance=layout+(' · 镜像·未计入整层' if mirror else ' · 原户'),
             routes=[],adjustments=actions,simulation=[],drawing=drawing,base=h['totals'])
    rows = h['materials']
    events = h['events']
    circuits = {c['code']:c for c in h['circuits']}
    require(len(circuits)==len(h['circuits']),'空开重名')
    for c in circuits.values():
        c['uid'] = identity(uid,scope['panel_ref'],c['code'])
    names = {}
    for d in h['equipment']:
        d['uid'] = identity(uid,d['source'],d['sheet'],d['id'])
        d['name'] = (d.get('room') or '')+(d.get('category') or '设备')+' '+d['uid'][:5].upper()
        for s,e in [[d['sheet'],d['id']],*d['aliases']]:
            names[s,e] = d
    all_lines = [l for v in drawing['views'] for l in v['lines']]
    accepted = [l for l in all_lines if l.get('branch_area')==layout or
                (not l.get('branch_area') and l['area']==layout)]
    mapped = {(l['sheet'],l['edge']) for l in h.get('lines',[])}
    groups = defaultdict(list)
    for l in accepted:
        groups[l['sheet'],l.get('branch') or l['group'] or l['id']].append(l)
    occupied = {}
    granted = None
    for (sheet,g),legs in groups.items():
        legs.sort(key=lambda l:l['id'])
        edges = [l['edge'] for l in legs]
        rid = identity(uid,sheet,[l['id'] for l in legs])
        grant = (not mirror and decision and sheet==scope['sheet'] and
                 set(edges)==set(decision['edges']))
        mismatch = [e for e in edges if (sheet,e) not in mapped]
        if grant:
            granted = rid
        for e in edges:
            require((sheet,e) not in occupied,'重复图元区间，等待分段核实')
            occupied[sheet,e] = rid
        segments = [dict(edge=l['edge'],local=l['local'],m=str(l['length']),id=l['id'],group=l['group'],
                         contacts=l['contacts']) for l in legs]
        gaps = [dict(a=p['edges'][0],b=p['edges'][1],m=str(p['length']),cross=p.get('cross'),status=p['status'])
                for v in drawing['views'] if v['sheet']==sheet for p in v['gaps']
                if len(p['edges'])==2 and set(p['edges'])<=set(edges) and p['status']=='confirmed']
        require(len({frozenset((x['a'],x['b'])) for x in gaps})==len(gaps),'重复留白')
        h['routes'].append(dict(id=rid,sheet=sheet,edges=edges,segments=segments,gaps=gaps,
             m=fmt(sum(D(x['m']) for x in segments+gaps)),offer=decision if grant else None,
             missing=bool(not mirror and sheet==scope['sheet'] and mismatch),unmapped=mismatch,remark='',tags=[],number=rid[:5].upper()))
    routes = {r['id']:r for r in h['routes']}
    for a in actions:
        if a['op']=='apply':
            require(granted and a['id']==granted and a['code']==decision['circuit']
                    and a['digest']==key_of(decision) and routes[granted]['missing'],'非本户已核范围或已计入')
            text(a['reason'])
            approve(scope,all_lines,h['circuits'],decision,rows,events)
            routes[granted]['missing'] = False
    require(len({e['id'] for e in events})==len(events),'重复材料事件')
    for row in rows:
        ids = {occupied.get((row['sheet'],x)) for x in row.pop('members')}
        row['route'] = ids.pop() if len(ids)==1 else None
        if row['kind']=='水平':
            require(row['route'], '已计水平区间未唯一关联原图')
    for r in routes.values():
        items = [x for x in rows if x['route']==r['id']]
        codes = {x['circuit'] for x in items}
        require(len(codes)<=1,'组合线路存在多个回路，请按支路核查')
        code = next(iter(codes),'')
        contacts = list(dict.fromkeys(k for seg in r['segments'] for side in seg['contacts'] for k in side))
        from editor_topology import terminals
        try:
            ends=[s['contacts'][j] for s,j in terminals(r)]
        except ValueError:
            ends=[[],[]]  # Disconnected or branched geometry has no unique end pair.
        def label(i):
            d = names.get((r['sheet'],ends[i][0])) if len(ends[i])==1 else None
            return d['name'] if d else '待核点'+r['number']+str(i+1)
        a,b = label(0),label(1)
        state = ('漏收' if r['missing'] else '已计水平' if items and
                 all(any(x['kind']=='水平' and x['edge']==edge and x['unit']==u for x in items)
                     for edge in r['edges'] for u in ('管米','单线米')) else '部分计量' if items else '待核')
        r.update(start=a,end=b,circuit=code,contacts=contacts,state=state,method=circuits.get(code,{}).get('method','待核'),
                 name=(code or '核')+'-'+r['number']+' '+a+' ↔ '+b)
        r['original'] = r['name']
    devices = {d['uid']:d for d in h['equipment']}
    for a in actions:
        op = a['op']
        if op=='apply':
            continue
        text(a['reason'])
        if op=='device':
            d = devices[a['id']]
            d['original'] = d.get('original',d['name'])
            d['name'] = text(a['name'])
            d['note'] = a['reason']
            if 'placement' in a:
                from cad_capture import wire_area
                move=a['placement']
                require(type(move)is dict and set(move)=={'sheet','from_local_mm','to_local_mm'}
                        and move['sheet']==scope['sheet'],'仅能在本户动力图上试摆')
                sources=[[d['sheet'],d['id'],d.get('point')],*d.get('projections',[])]
                anchors=[p for s,_,p in sources if s==scope['sheet'] and p]
                start,end=move['from_local_mm'],move['to_local_mm']
                require(anchors==[start] and all(type(p)is list and len(p)==2 and
                        all(type(x)in(int,float) and abs(x)<1e8 for x in p) for p in (start,end))
                        and wire_area([start,end],drawing['plans'])==layout,
                        '请从唯一的原设备位置选到本户内，跨界或来源不明不能试摆')
                d['budget_placement']=dict(move,basis=a['reason'],physical_interface=None)
            if 'clear_height' in a:
                require(a.get('height') is None and a['clear_height'] is not None and d.get('trial_height')==a['clear_height'],'请核对上次对照高度')
                del d['trial_height']
            elif a.get('height') is not None:
                require(0<=D(str(a['height']))<=100,'高度无效')
                d['trial_height'] = a['height']
            continue
        r = routes.get(a['id'])
        if op=='draft':
            from cad_capture import wire_area
            ps=a['points']
            require(set(a)=={'op','sheet','id','points','reason'} and a['sheet']==scope['sheet']
                    and re.fullmatch('[a-f0-9]{32}',a['id']) and type(ps)is list and 1<=len(ps)<=128
                    and all(type(p)is list and len(p)==2 and all(type(x)in(float,int)and abs(x)<1e8 for x in p)for p in ps)
                    and wire_area(ps if len(ps)>1 else ps+ps,drawing['plans'])==layout
                    and not any(p['id']==a['id']for p in h['simulation']),'草稿坐标或所属图纸有误')
            h['simulation'].append(a)
        elif op in ('sketch','simulate'):
            sheet = a['sheet']
            require((op=='sketch')==('points' in a) and a['code'] in circuits
                    and ((r and r['sheet']==sheet and op=='simulate') or
                         (op=='sketch' and a['id'] not in routes and
                          any(l['sheet']==sheet for l in accepted))), '请选择当前住户的有效平面和空开')
            h['simulation'] = [p for p in h['simulation'] if p['id']!=a['id']]
            paths = [l['local'] for l in all_lines if l['sheet']==sheet]+[
                p['points'] for p in h['simulation'] if 'points'in p and p['sheet']==sheet]
            h['simulation'].append(trial(a,r,paths))
        elif op=='delete':
            require(any(p['id']==a['id'] for p in h['simulation']),'补线已撤销')
            h['simulation'] = [p for p in h['simulation'] if p['id']!=a['id']]
        elif op=='note':
            require(r and a['status'] in ('备注','暂缓','拆分核对','确认避让','确认排除','重新打开','改接待核'),'不支持的操作')
            if a['status']=='确认排除':
                require(not any(x['route']==r['id'] for x in rows) and not r['offer'],'请先核对已计分量或批准依据')
                r['state']='人工排除'
            if a['status']=='重新打开' and r['state']=='人工排除':
                r['state']='待核'
            if a.get('code'):
                require(a['code'] in circuits,'空开不在本户')
                r['proposed']=a['code']
            r.update(name=text(a['name']),remark=' ｜ '.join(filter(None,(r['remark'],a['status']+' · '+a['reason']))))
            r['tags'].append(a['status'])
        else:
            raise ValueError('无法重放该调整')
    require(len({(r['sheet'],r['name']) for r in routes.values()})==len(routes),'线路名称重复')
    if granted and not routes[granted]['missing']:
        h['totals'] = sum_by_spec(rows)
    h['event_instances'] = {e['id']:identity(uid,e['id']) for e in events}
    return h
