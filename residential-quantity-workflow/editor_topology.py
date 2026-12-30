"""Reversible business topology over immutable drawing segments. See EDITOR-V13.md."""
from collections import defaultdict
from copy import deepcopy
from decimal import Decimal as D
from itertools import combinations, pairwise
from math import dist

from editor_levels import bundles, equipment, admitted
from review_routes import distance, fmt, identity, overlapping, text
from socket_budget import key_of, require

OPS={'merge','unmerge','connect','disconnect','circuit','split','reshape'}
EPS=1e-6  # Same millimetre contact tolerance as the drawing review.


def view_of(h):
    views=[v for v in h['drawing']['views'] if v['sheet']==h['scope']['sheet'] and v.get('kind')=='平面']
    require(len(views)==1 and (not h['mirror'] or views[0].get('mirror')),'请核对动力平面和住户位置')
    return views[0]


def chain(r):
    """Return a single ordered open chain of (segment, traversal start index)."""
    legs={s['edge']:s for s in r['segments']}
    points={(e,i):s['local'][-i] for e,s in legs.items() for i in (0,1)}
    joints={}
    def join(p,q):
        require(p not in joints and q not in joints,'有分支或重合，不能作为一条连续线路')
        joints[p],joints[q]=q,p
    for p,q in combinations(points,2):
        if p[0]!=q[0] and dist(points[p],points[q])<=EPS:
            join(p,q)
    for g in r['gaps']:
        pairs=[(dist(points[g['a'],i],points[g['b'],j]),i,j) for i in (0,1) for j in (0,1)]
        length,i,j=min(pairs)
        require(abs(length/1000-float(g['m']))<1e-9,'留白与原图位置不符')
        join((g['a'],i),(g['b'],j))
    for junction in r.get('junctions',[]):
        p,q=map(tuple,junction['ends'])
        require(all(legs[e]['contacts'][side]==[junction['device']] for e,side in (p,q)),
                '经设备接续身份不符')
        join(p,q)
    ends=sorted(points.keys()-joints.keys())
    require(len(ends)==2,'存在闭环、断开或多条线路，不能直接合并')
    cur=ends[0]
    walk=[]
    while cur:
        e,i=cur
        walk.append((legs[e],i))
        cur=joints.get((e,1-i))
    require(len(walk)==len(legs),'线路中存在独立区间')
    return walk


def terminals(r):
    walk=chain(r)
    a,i=walk[0]
    b,j=walk[-1]
    return [(a,i),(b,1-j)]


def candidates(h,view):
    routes=[r for r in h['routes'] if r['sheet']==view['sheet'] and r['state']!='人工排除']
    sources={v['id']:v for v in view['lines']}
    devices=equipment(h)
    assigned=connected_codes(h)
    ends={}
    for r in routes:
        try:
            ends[r['id']]=terminals(r)
        except ValueError:
            continue
    options={}
    for a,b in combinations(sorted(ends),2):
        pairs=[]
        for s,i in ends[a]:
            for t,j in ends[b]:
                p,q=s['local'][-i],t['local'][-j]
                pairs.append((dist(p,q),s,i,t,j))
        pairs.sort(key=lambda x:x[0])
        mm,s,i,t,j=pairs[0]
        left,right=sources.get(s['id']),sources.get(t['id'])
        ha,hb=s['contacts'][i],t['contacts'][j]
        shared=len(ha)==len(hb)==1 and ha==hb
        if mm>4*view['scale'] and not shared:
            continue
        x,y=(next(r for r in routes if r['id']==k) for k in [a,b])
        conflict=None
        relation='接续'
        p=s['local'][-i]
        competing=any(dist(v['local'][-side],p)<=EPS for k in ends if k not in (a,b)
                      for v,side in ends[k])
        if assigned[a] and assigned[b] and assigned[a]!=assigned[b]:
            conflict='所属回路不同'
        elif any(z and (not z['usable'] or z['curved']) for z in (left,right)):
            conflict='曲线、闭合或未取得可用端点'
        elif left and right and (left['native'][-i][2]!=right['native'][-j][2] or
                                left.get('parent')!=right.get('parent')):
            conflict='不同标高或不同图块实例'
        elif shared and mm>EPS and (len(devices.get(ha[0],[]))!=1 or not admitted(devices[ha[0]][0])):
            conflict='跨设备接续缺少本户唯一已核设备'
        elif pairs[1][0]-mm<=EPS:
            conflict='两端距离相同，接点不唯一'
        elif any(overlapping(p,q,t['local']) for p,q in pairwise(s['local'])):
            conflict='存在重复路径'
        elif ha and hb and not shared or max(len(ha),len(hb))>1:
            conflict='设备接触存在竞争'
        elif mm>EPS and not shared:
            conflict='端点未相接，需核实留白或补画'
        elif competing or shared and any(ha[0] in v['contacts'][side] for k in ends if k not in (a,b)
                                         for v,side in ends[k]):
            relation='分支'
        options[a,b]=dict(distance_m=fmt(D(str(mm))/1000),relation=relation,conflict=conflict,
                          device=ha[0] if shared else None,ends=[[s['edge'],i],[t['edge'],j]],
                          gap=mm>EPS,physical=None)
    return options


def recommend(h,result):
    try:
        view=view_of(h)
    except ValueError:
        return
    for (a,b),item in candidates(h,view).items():
        if not item['conflict'] and closes_loop(h,a,b) and not any(
                l['target']==b for r in h['routes'] if r['id']==a for l in r.get('links',[])):
            item['conflict']='已有相通路径，继续连接会形成闭环'
        result[a]['next'].append(dict(item,id=b))
        result[b]['next'].append(dict(item,id=a,ends=list(reversed(item['ends']))))
    for row in result.values():
        row['next'].sort(key=lambda x:(bool(x['conflict']),D(x['distance_m']),x['id']))


def closes_loop(h, start, target):
    graph = {v['id']:v.get('links',[]) for v in h['routes']}
    seen = set()
    names = {v['id']:v['number'] for v in h['routes']}
    pending = [(start, [names[start]])]
    while pending:
        node,path = pending.pop()
        if node == target:
            return ' → '.join(path+[names[start]])
        if node not in seen:
            seen.add(node)
            pending.extend((link['target'],path+[names[link['target']]]) for link in graph[node])
    return False


def connect(h,r,a):
    target=next((v for v in h['routes'] if v['id']==a['target']),None)
    require(target and r!=target and r['sheet']==target['sheet'],'请选择另一条本户线路')
    linked=any(v['target']==target['id'] for v in r.get('links',[]))
    if a['op']=='disconnect':
        require(linked,'两线尚未接续')
        for u,v in ((r,target),(target,r)):
            u['links']=[link for link in u['links'] if link['target']!=v['id']]
        return
    require(not linked and a['relation'] in ('接续','分支'),'连接重复或未明确接续方式')
    cycle=closes_loop(h,r['id'],target['id'])
    require(not cycle,f'接续会形成闭环 {cycle}，请先解除错误接续。特殊环路须另审。')
    options=candidates(h,view_of(h))
    ids=tuple(sorted((r['id'],target['id'])))
    item=options.get(ids)
    require(item,'未找到可核实的端点，请选择相接区间或补画')
    require(not item['conflict'],item['conflict'])
    require(item['relation']!='分支' or a['relation']=='分支','同一点有多条线路，请明确分支')
    for u,v in ((r,target),(target,r)):
        ends=item['ends'] if u['id']==ids[0] else list(reversed(item['ends']))
        require(a['relation']=='分支' or not any(l['ends'][0]==ends[0] for l in u.get('links',[])),
                '此端已有接续，请核实分支')
        u.setdefault('links',[]).append(dict(item,relation=a['relation'],reason=a['reason'],
                                               target=v['id'],ends=ends,origin=r['id']))


def merge(h,r,a):
    from manual_quantity import refresh
    ids=a['ids']
    require(type(ids) is list and r['id'] in ids and len(ids)==len(set(ids))>=2,'请选择至少两条不同线路')
    selected=[v for v in h['routes'] if v['id'] in ids]
    require(len(selected)==len(ids) and all(v['sheet']==r['sheet'] and v['state']!='人工排除'
            and not v.get('members') and not v['missing'] for v in selected),'请核实本户范围、原合并或未收图线')
    require(len({bool(v.get('drawn')) for v in selected})==1,'原图与补画请用接续，保留各自来源')
    codes={v['circuit'] for v in selected if v['circuit']}
    require(len(codes)<=1,'线路属于不同回路')
    require(all(l['target'] in ids for v in selected for l in v.get('links',[])),'请先解除外部接续')
    members=deepcopy(selected)
    legs=[s for v in selected for s in v['segments']]
    gaps=[g for v in selected for g in v['gaps']]
    owner={e:v['id'] for v in selected for e in v['edges']}
    options=candidates(h,view_of(h))
    devices=equipment(h)
    junctions=[]
    for (first,second),item in options.items():
        if first not in ids or second not in ids or not item['gap'] or not item['device']:
            continue
        candidates_here=devices.get(item['device'],[])
        require(not item['conflict'] and item['relation']=='接续' and len(candidates_here)==1
                and admitted(candidates_here[0]),'设备身份、分支或端点待核，不能直接合并')
        junctions.append(dict(item,restored=False,quantity=None))
    walk=chain(dict(segments=legs,gaps=gaps,junctions=junctions))
    for (s,i),(t,j) in pairwise(walk):
        x,y=owner[s['edge']],owner[t['edge']]
        if x==y:continue
        item=options.get(tuple(sorted((x,y))))
        require(item and not item['conflict'] and (not item['gap'] or item['device']) and item['relation']=='接续',
                '接点有竞争、断开或标高不符，请核实分支')
    methods={v['method'] for v in selected if v.get('method') and v['method']!='待核'}
    contacts=list(dict.fromkeys(k for s,i in walk for side in s['contacts'] for k in side))
    r.update(name=text(a['name']),segments=[s for s,i in walk],edges=[s['edge'] for s,i in walk],
             m=fmt(sum(D(x['m']) for x in legs+gaps)),gaps=gaps,contacts=contacts,offer=None,
             circuit=next(iter(codes),''),method=next(iter(methods)) if len(methods)==1 else '分段见明细',
             remark=a['reason'],junctions=junctions,members=[v['id'] for v in members],original_members=members,links=[])
    endpoints=[(walk[0][0],walk[0][1]),(walk[-1][0],1-walk[-1][1])]
    names={(sheet,k):d['name'] for d in h['equipment'] for sheet,k in [(d['sheet'],d['id']),*d['aliases']]}
    r['start'],r['end']=[names.get((r['sheet'],s['contacts'][i][0]),'待核端')
                          if len(s['contacts'][i])==1 else '待核端' for s,i in endpoints]
    for m in h['materials']:
        if m['route'] in ids:m['route']=r['id']
    h['routes']=[v for v in h['routes'] if v['id'] not in ids or v is r]
    refresh(h,r)


def unmerge(h,r):
    from manual_quantity import refresh
    require(r.get('original_members') and not r.get('links'),'请先选择已合并且无外部接续的线路')
    original=deepcopy(r['original_members'])
    methods=defaultdict(set)
    for m in h['materials']:
        if m['route']!=r['id']:continue
        e=next(e for e in h['events'] if e['id']==m['event'])
        edges=e['basis']['observed']['parts'] if e['kind']=='gap' else [m['edge']]
        targets=[v for v in original if set(edges)<=set(v['edges'])]
        require(len(targets)==1,'无法确定材料原所属线路')
        target=targets[0]
        m['route']=target['id']
        target['circuit']=m['circuit']
        if m['kind']=='水平':
            method=(e.get('basis') or {}).get('edit',{}).get('method') or target['method']
            methods[target['id']].add(method)
    i=h['routes'].index(r)
    h['routes'][i:i+1]=original
    for v in original:
        values=methods[v['id']]
        if values:
            v['method']=next(iter(values)) if len(values)==1 else '分段见明细'
        if r['state']=='人工排除':v['state']='人工排除'
        refresh(h,v)



def revise(h,a,event,rows,*,edge=None,route=None,m=None,code=None,gap=None):
    """Replace exactly one quantity group. Bind original event even under circuit changes."""
    edge=edge or event['edge']
    code=code or event['circuit']
    eid=identity(h['uid'],a,event['id'],edge,route)
    batch=[]
    for old in rows:
        item=dict(old,edge=edge,event=eid,circuit=code,manual=True,route=route or old['route'],
                  m=m if m is not None else old['m'],rule='人工调整 · '+a['reason'])
        batch.append(item)
    design=event.get('design')
    if design:
        design=dict(design,edge=edge,m=m if m is not None else design['m'])
    basis=dict(event.get('basis') or {},prior_event=event['id'],operation=a)
    if gap:
        basis['observed']=dict(basis['observed'],parts=[gap['a'],gap['b']])
    revised=dict(event,id=eid,edge=edge,circuit=code,manual=True,design=design,
                 scope=key_of(h['scope']),basis=basis,decision=key_of(a),
                 material=key_of([{k:v for k,v in item.items() if k!='route'} for item in batch]))
    h['events'].append(revised)
    h['materials'].extend(batch)


def take(h,r):
    batch=defaultdict(list)
    for row in h['materials']:
        if row['route']==r['id']:
            batch[row['event']].append(row)
    events=[e for e in h['events'] if e['id'] in batch]
    require(len(events)==len(batch),'缺少原始事件')
    h['events']=[e for e in h['events'] if e['id'] not in batch]
    h['materials']=[m for m in h['materials'] if m['route']!=r['id']]
    return [(e,batch[e['id']]) for e in events]


def circuit(h,r,a):
    code=a['code']
    require(code=='' or any(c['panel']==h['scope']['panel'] and c['code']==code for c in h['circuits']),
            '请选择本户空开')
    require(code!=r['circuit'] and not r.get('members'),'请核实当前回路或先取消合并')
    require(not any(t['circuit'] and code and code!=t['circuit'] for l in r.get('links',[])
                    for t in h['routes'] if l['target']==t['id']),'已有接续线路属于其他回路')
    for e,rows in take(h,r):
        require(not e.get('terminal_binding'),'此段已确认沿地有效端，请先撤销该端再改回路')
        require(code and a.get('confirmed') is True,'请先确认已有计量变更，移出回路前请先不计工程量')
        revise(h,a,e,rows,code=code)
    r.update(circuit=code,remark=a['reason'])


def reshape(h,r,a):
    from manual_quantity import add_path, write_part, refresh
    require(r.get('drawn') and not r.get('contacts') and not r.get('parent_route') and not r.get('members') and not r.get('links'),
            '仅可改动未拆并且无接续的人工补画')
    groups=take(h,r)
    require(not any(e.get('station_m') is not None for e,_ in groups),'有定位升降，请先撤销定位再移动折点')
    events={e['id']:e for e,rows in groups}
    require(len(bundles([v for e,rows in groups for v in rows],events))==1,'分段材料不一致，请先核实各段')
    spec=next(e['basis']['edit'] for e,rows in groups if e['kind']=='horizontal')
    edit=dict(spec,id=r['id'],code=r['circuit'],sheet=r['sheet'],name=r['name'],
              points=a['points'],reason=a['reason'],op='reshape')
    h['routes'].remove(r)
    new=add_path(h,edit)
    new.update(original=r['original'],circuit=r['circuit'],method=spec['method'],
               previous_geometry=r['segments'],remark=a['reason'],tags=r['tags'])
    for s in new['segments']:
        write_part(h,edit,new,s['edge'],'水平',D(s['m']),0)
    for e,rows in groups:
        if e['kind']!='horizontal':
            require(e['edge'] in new['edges'],'端部所属区间已变化，请先核对')
            h['events'].append(e)
            h['materials'].extend(rows)
    refresh(h,new)


def cut_path(points,ratio):
    sizes=[distance(p,q) for p,q in pairwise(points)]
    require(sizes and min(sizes)>0,'折点重复')
    rest=sum(sizes)*ratio
    for i,length in enumerate(sizes):
        if rest<=length:
            if rest==length:
                return points[:i+2],points[i+1:]
            p,q=points[i:i+2]
            cut=[float(D(str(x))+(D(str(y))-D(str(x)))*rest/length) for x,y in zip(p,q)]
            require(min(dist(cut,p),dist(cut,q))>EPS,'拆分点过于接近端点，请选择已有折点')
            return points[:i+1]+[cut],[cut]+points[i+1:]
        rest-=length
    raise ValueError('拆分位置无效')


def split(h,r,a):
    from manual_quantity import refresh
    require(not r.get('members') and not r.get('links') and not r['missing'] and r['state']!='人工排除',
            '请先取消合并、接续或核对未收区间')
    edge=a['edge']
    require(edge in r['edges'] and type(a['at']) in (int,float) and 0<=a['at']<=1,
            '请选择本线拆分点')
    ratio=D(str(a['at']))
    walk=chain(r)
    ix=next(j for j,(s,i) in enumerate(walk) if s['edge']==edge)
    seg,reverse=walk[ix]
    if not r.get('drawn'):
        line=next((v for v in view_of(h)['lines'] if v['id']==seg['id']),None)
        require(line and line['usable'] and not line['curved'] and not line.get('bulge'),
                '仅支持已核实的直线与直段折线')
    left=[s for s,i in walk[:ix]]
    right=[s for s,i in walk[ix+1:]]
    if reverse:
        left,right=right[::-1],left[::-1]
    if ratio in (0,1):
        if ratio:left.append(seg)
        else:right.insert(0,seg)
        require(left and right,'请在内部拆分，不能直接取线路端点')
    else:
        paths=cut_path(seg['local'],ratio)
        children=[]
        for i,path in enumerate(paths):
            ident=identity(h['uid'],r['id'],edge,fmt(ratio),i)
            child=dict(seg,interval_id=ident,source_edge=seg.get('source_edge',edge),
                       local=path,edge=edge+'·'+str(i+1),m=fmt(D(seg['m'])*(ratio if i==0 else 1-ratio)),
                       contacts=[seg['contacts'][0],[]] if i==0 else [[],seg['contacts'][1]])
            children.append(child)
        left.append(children[0])
        right.insert(0,children[1])
    # Keep the original occupancy scope across repeated splits and regrouping.
    for leg in left+right:
        leg.setdefault('split_origin',r['id'])
    routes=[]
    sides={s['edge']:i for i,legs in enumerate([left,right]) for s in legs}
    gaps={}
    for original in r['gaps']:
        g=deepcopy(original)
        if ratio not in (0,1) and edge in (g['a'],g['b']):
            role='a' if g['a']==edge else 'b'
            side=sides[g['b' if role=='a' else 'a']]
            g[role]=children[side]['edge']
            g['source_parts']=[original['a'],original['b']]
        require(sides[g['a']]==sides[g['b']],'留白不能离开任一侧原段，请选实画内部拆分')
        gaps[frozenset((original['a'],original['b']))]=g
    for i,legs in enumerate([left,right]):
        rid=identity(h['uid'],r['id'],'split',edge,fmt(ratio),i)
        voids=[g for g in gaps.values() if sides[g['a']]==i]
        contacts=list(dict.fromkeys(k for s in legs for side in s['contacts'] for k in side))
        route=dict(r,id=rid,parent_route=r['id'],number=rid[:6].upper(),name=r['name']+' · '+str(i+1),
                   segments=legs,edges=[s['edge'] for s in legs],gaps=voids,contacts=contacts,
                   start='拆分点' if i else '原外端',end='原外端' if i else '拆分点',
                   m=fmt(sum(D(s['m']) for s in legs+voids)),offer=None,
                   tags=list(r['tags']),remark=' ｜ '.join(filter(None,(r['remark'],a['reason']))))
        routes.append(route)
    for e,rows in take(h,r):
        if e['kind']=='gap':
            g=gaps[frozenset(e['basis']['observed']['parts'])]
            dest=routes[sides[g['a']]]['id']
            if edge in (g.get('source_parts') or ()):
                revise(h,a,e,rows,edge=g['a']+' / '+g['b'],route=dest,gap=g)
                continue
        elif e['edge'] in sides:
            dest=routes[sides[e['edge']]]['id']
        elif e['kind']=='horizontal':
            require(e['edge']==edge and all(D(m['m'])==D(rows[0]['m']) for m in rows),'水平材料绑定异常')
            total=D(rows[0]['m'])
            first=total*ratio
            for j,m in enumerate((first,total-first)):
                revise(h,a,e,rows,edge=children[j]['edge'],route=routes[j]['id'],m=fmt(m))
            continue
        else:
            require(e['edge']==edge,'设备端无对应边')
            end=(e.get('design') or {}).get('end')
            # An unlocated total remains attached once for accounting only. Never invent a port.
            side=1 if end==1 else 0
            if e.get('station_m') is not None:
                station=D(e['station_m'])
                cut=D(children[0]['m'])
                side=int(station>cut)
                e=dict(e,station_m=fmt(station-cut if side else station))
            revise(h,a,e,rows,edge=children[side]['edge'],route=routes[side]['id'])
            continue
        h['events'].append(e)
        h['materials'].extend(dict(m,route=dest) for m in rows)
    i=h['routes'].index(r)
    h['routes'][i:i+1]=routes
    for route in routes:
        refresh(h,route)


def apply(h,r,a):
    require(r['sheet']==h['scope']['sheet'],'仅可编辑本户动力平面')
    view=view_of(h)
    op=a['op']
    if op in ('merge','connect','split'):
        chosen=set(a['ids']) if op=='merge' else {r['id'],a.get('target')}
        lines={l['id']:l for l in view['lines']}
        for v in h['routes']:
            if v['id'] in chosen and not v.get('drawn'):
                for seg in v['segments']:
                    check_native(lines[seg['id']],view)
    if op in ('connect','disconnect'):connect(h,r,a)
    elif op=='merge':merge(h,r,a)
    elif op=='unmerge':unmerge(h,r)
    elif op=='split':split(h,r,a)
    elif op=='circuit':circuit(h,r,a)
    elif op=='reshape':reshape(h,r,a)
    else:raise ValueError('未知的线路调整')



def connected_codes(h):
    """Each undirected link component may span at most one assigned breaker."""
    routes={r['id']:r for r in h['routes']}
    require(len(routes)==len(h['routes']),'线路编号重用')
    result={}
    for rid in routes:
        if rid in result:continue
        pending=[rid]
        seen=set()
        codes=set()
        while pending:
            key=pending.pop()
            if key in seen:continue
            seen.add(key)
            r=routes[key]
            if r['circuit']:codes.add(r['circuit'])
            for link in r.get('links',[]):
                target=routes.get(link['target'])
                require(target and target['sheet']==r['sheet'] and target is not r and
                        any(l['target']==key for l in target.get('links',[])),'接续目标失效或缺少反向关系')
                pending.append(target['id'])
        require(len(codes)<=1,'接续线路中已有不同回路，请先解除冲突接续')
        result.update(dict.fromkeys(seen,next(iter(codes),'')))
    return result


def source_stamp(h):
    """Retain the observation separately, even where route points share source lists."""
    views=[]
    for v in h['drawing']['views']:
        views.append({k:v.get(k) for k in ('sheet','frame','origin','scale','project','building',
                      'floor','snapshot','dxf','mirror','kind','lines','gaps')})
    original=h.get('prior',h)
    return key_of([h['scope'],h['mirror'],h.get('levels'),h['equipment'],h['circuits'],views,
                   original['events'],original['materials']])


def check_event_native(h):
    # Validate original recorded native points against the drawing independently of
    # snapshot integrity. Edited intervals are checked by replay from this base.
    lines={(v['sheet'],s['edge']):s for v in h['drawing']['views'] for s in v['lines']}
    for e in h['events']:
        native=e.get('native')
        if native is None or e['kind'] not in ('horizontal','vertical'):continue
        line=lines.get((h['scope']['sheet'],e['edge']))
        require(line and line.get('native'),'计量事件缺少原始图元')
        expected=line['native']
        if e['kind']=='vertical':
            side=e['design']['end']
            require(type(side) is int and side in (0,1),'计量事件端点不明')
            expected=[expected[-side]]
        require(len(native)==len(expected) and all(len(p)==len(q)==3 and
                all(type(x) in (float,int) for x in p) and dist(p,q)<=EPS
                for p,q in zip(native,expected)),'计量事件与原始图元坐标不符')


def check_native(line,view):
    from math import isfinite
    native=line.get('native')
    require(native and len(native)>=2 and all(len(p)>=3 and all(type(x) in (int,float) and isfinite(x)
            for x in p[:3]) for p in native),'缺少可核实的原始端点或标高')
    if not line.get('usable'):return
    require(len({p[2] for p in native})==1,'图元不在同一标高')
    if line['curved'] or line.get('bulge'):return
    path=line['local']
    origin=view['origin'] if view.get('snapshot') else [x-y for x,y in zip(native[0],path[0])]
    require(len(path)==len(native) and all(dist([p[0]-origin[0],p[1]-origin[1]],q)<=EPS
            for p,q in zip(native,path)) and abs(sum(dist(p[:2],q[:2]) for p,q in pairwise(native))
            -1000*float(line['length']))<1e-5,'原图几何、局部坐标或图示长度不一致')


def check_gap(view,gap):
    lines={v['edge']:v for v in view['lines']}
    a,b,c=[lines.get(gap[k]) for k in ('a','b','cross')]
    require(a and b and c and len({a['id'],b['id'],c['id']})==3 and all(v['usable'] and
            not v['curved'] for v in (a,b,c)),'留白或横穿对象缺失')
    for line in a,b,c:check_native(line,view)
    _gap_geometry(view,gap,a,b,c)


def check_budget_gaps(h):
    """Native crossings stay immutable. Recheck the current drawing at every paid gap."""
    paid={frozenset(e['basis']['observed']['parts']) for e in h['events'] if e['kind']=='gap'}
    if not paid:return
    for view in h['drawing']['views']:
        routes=[r for r in h['routes'] if r['sheet']==view['sheet']]
        moved={s['id']:s['local'] for r in routes for s in r['segments'] if s.get('moved')}
        drawn=[s for r in routes if r.get('drawn') for s in r['segments']]
        if not (moved or drawn):continue
        lines={x['edge']:dict(x,local=moved.get(x['id'],x['local']),budget_overlay=x['id'] in moved) for x in view['lines']}
        current=dict(lines=[*lines.values(),*(dict(s,budget_overlay=True) for s in drawn)])
        for route in routes:
            src={s['edge']:s.get('source_edge',s['edge']) for s in route['segments']}
            for gap in route['gaps']:
                if frozenset([gap['a'],gap['b']]) not in paid:continue
                a,b,c=lines.get(src[gap['a']]),lines.get(src[gap['b']]),lines.get(gap['cross'])
                require(a and b and c,'留白来源缺失，请核对两侧和横穿线')
                _gap_geometry(current,gap,a,b,c)


def _gap_geometry(view,gap,a,b,c):
    xy=lambda v,i:v['local'][-i]
    length,i,j=min((dist(xy(a,i),xy(b,j)),i,j) for i in (0,1) for j in (0,1))
    require(length>EPS and abs(length-1000*float(gap['m']))<=EPS and
            a['native'][-i][2]==b['native'][-j][2] and not a['contacts'][i] and not b['contacts'][j],
            '留白距离、端口或标高不一致')
    p,q=xy(a,i),xy(b,j)
    delta=lambda x,y:(y[0]-x[0],y[1]-x[1])
    cross=lambda x,y:x[0]*y[1]-x[1]*y[0]
    u=delta(p,q)
    for line,side,sign in ((a,i,1),(b,j,-1)):
        direction=delta(line['local'][1 if side==0 else -2],xy(line,side))
        require(abs(cross(u,direction))<=1e-5*length*dist(direction,(0,0))
                and sign*sum(x*y for x,y in zip(u,direction))>0,'留白两端不共线')
    hits=[]
    for line in view['lines']:
        if line is a or line is b:continue
        if line.get('budget_overlay'):
            for point in line['local']:
                w=delta(p,point)
                require(abs(cross(u,w))>EPS*length or not 0<sum(x*y for x,y in zip(u,w))<length*length,
                        '新增折点或端部接触留白，须重新核查接续')
        for x,y in pairwise(line['local']):
            v=delta(x,y)
            d=cross(u,v)
            if not d:
                if line.get('budget_overlay') and not cross(delta(p,x),u):
                    project=lambda pt:sum(m*n for m,n in zip(delta(p,pt),u))
                    lo,hi=sorted((project(x),project(y)))
                    require(hi<=0 or lo>=sum(i*i for i in u),'留白处已存在共线区间')
                continue
            t=cross(delta(p,x),v)/d
            if 0<t<1 and 0<cross(delta(p,x),u)/d<1:
                hits.append((line['id'],t))
    require(len(hits)==1 and hits[0][0]==c['id'] and abs(hits[0][1]-.5)<.02,
            '留白无唯一居中横穿对象')
