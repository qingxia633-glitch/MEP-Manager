"""Non-billable native branch index. See INTAKE-FLOOR.md."""
from collections import defaultdict, deque
from math import dist

from wizard_native import EPS


def trace(paths, panel, owner, codes):
    """Resolve individual contacts before exploring paths. Never cross a gap or a panel."""
    members=defaultdict(list)
    loose=[]
    ports={}
    shared=[]
    excluded={}
    for h,line in paths.items():
        if 'gap' in line:
            continue
        owners=set(line.get('owners',[]))
        if owner not in owners:
            continue
        if owners!={owner}:
            shared.append(h)
            continue
        contacts=line.get('contacts',[])
        if len(contacts)!=2 or any(len(hit)>1 for hit in contacts):
            excluded[h]='多端竞争或端部缺失'
            continue
        for i,hit in enumerate(contacts):
            if hit:
                ports[h,i]=('device',next(iter(hit)))
            else:
                loose.append((h,i,line['world'][-i]))
    for h,i,p in loose:
        adjacent=[(k,j) for k,j,q in loose if dist(p,q)<=EPS]
        if len(adjacent)>2:
            excluded[h]='无设备的分支点'
        ports[h,i]=('tip',min(adjacent))
    for (h,i),node in ports.items():
        if h not in excluded:
            members[node].append((h,i))

    branches={}
    for head,end in members['device',panel]:
        if head in branches:
            continue
        stack=deque([(head,end)])
        visited={}
        references=[]
        flags=set()
        while stack:
            h,i=stack.popleft()
            if h in visited:
                flags.add('闭合或重复')
                continue
            visited[h]=i
            line=paths[h]
            references.extend(line.get('leaders',[]))
            tail=ports[h,1-i]
            if tail==('device',panel):
                flags.add('重复接箱')
                continue
            other=[item for item in members[tail] if item!=(h,1-i)]
            if not other and tail[0]=='tip':
                flags.add('断口')
            stack.extend(other)
        if len(references)!=1 or references[0]['text'] not in codes:
            flags.add('引线缺失或竞争')
        for h,i in visited.items():
            start,stop=ports[h,i],ports[h,1-i]
            branches[h]=dict(head=head,upstream=start[1] if start[0]=='device' else None,
                              downstream=stop[1] if stop[0]=='device' else None,end=i,
                              candidate=None if flags else references[0]['text'],issues=sorted(flags),
                              references=references,physical=None)
    return dict(branches=branches,shared=shared,excluded=excluded,
                unassigned=sorted({h for h,i in ports}-set(branches)-set(excluded)),
                terminals=[dict(device=dev,ports=links) for (kind,dev),links in members.items()
                           if kind=='device'],shared_conduit=None)


def inspect(db,obs,report):
    """Evidence for a floor replay only. No propagation from appliances or nearby labels."""
    from circuit_takeoff import _gap,_id,_arrows,_on
    from wizard_feed import _paths
    proof=report['proof']
    if 'marker_index' not in proof:
        return {}
    power={h:v for h,v in proof['power'].items() if 'contacts' in v}
    panel=_id(proof['feed']['panel']['symbol'])
    codes=[r['label'] for r in proof['rows']]
    i=proof['marker_index']
    graph=trace(power,panel,i,codes)
    graph['gaps']=[]
    paths={h:dict(v,sheet=proof['sheets']['动力']['sheet']) for h,v in power.items()}
    hits={(h,j):v['contacts'][j] for h,v in paths.items() for j in (0,1)}
    for (h,j),items in hits.items():
        if items or set(paths[h]['owners'])!={i}:
            continue
        try:
            other,end,gap=_gap(paths,h,j,hits)
            if h<other and set(paths[other]['owners'])=={i} and _gap(paths,other,end,hits)[:2]==(h,j):
                graph['gaps'].append(dict(gap,ends=[j,end],approved=None))
        except (ArithmeticError,ValueError):
            continue
    graph['arrows']={}
    for name in ('动力','照明','楼层'):
        sheet=obs['sheets'][name]
        lines=list(_paths(db,sheet,obs['views'][name]))
        graph['arrows'][name]=[dict(arrow=a,sheet=sheet['sheet'],targets=[p['native_reference'] for p in lines
                               if any(_on(t,p) for t in a['tips'])],assignment=None)
                               for a in _arrows(db,sheet)]
    return graph
