"""Breaker-centred residential review. See POWER-NETWORK.md.

A drawing component is a search index. Only a confirmed action can add a
conditional quantity. Never turn a projected twin into a short connection.
"""
from collections import defaultdict, deque
from copy import deepcopy
from decimal import Decimal as D, localcontext
from itertools import pairwise
from math import dist
import re

import editor_topology as topo
from editor_levels import admitted, projected_equipment as _equipment, check_ends
from review_routes import fmt, identity, overlapping, sum_by_spec
from socket_budget import key_of, require

VERSION = 'breaker-review-v1'
FIELDS = ('uid','panel','code','purpose','sheet','breaker','wire','method','pipe')


def _distance(point, path):
    best = float('inf')
    for (x,y),(u,v) in pairwise(path):
        dx,dy = u-x,v-y
        if not (dx or dy):
            continue
        t = ((point[0]-x)*dx+(point[1]-y)*dy)/(dx*dx+dy*dy)
        if 0 <= t <= 1:
            best = min(best,dist(point,[x+t*dx,y+t*dy]))
    return best


def _leaders(view, codes):
    """Exact source path + interior tip incidence. No ordering of composite labels."""
    texts = defaultdict(set)
    for line,path in zip(view.get('texts',()),view.get('text_paths',())):
        if path:
            texts[tuple(path)].add(line[2])
    for ref in view.get('references',()):
        if ref.get('kind') != '引线':
            continue
        labels = texts.get(tuple(ref['path']), set())
        if len(labels)!=1:
            continue
        raw = next(iter(labels))
        parts = raw.split('/')
        if not (codes.intersection(parts) or re.fullmatch(r'[A-Za-z]+\d+',raw)):
            continue
        for tip in ref['local'][1:]:
            hits = [(l,_distance(tip,l['local'])) for l in view['lines'] if l['usable'] and not l['curved']]
            exact = [l for l,m in hits if m<=topo.EPS]
            for l,m in hits:
                if m<=topo.EPS or (not exact and m<=1):  # 1 mm is only a display hint
                    yield l['edge'],dict(path=ref['path'],tip=tip,codes=parts,error_mm=m,
                        exact=len(parts)==1 and len(exact)==1 and len(ref['local'])==2)


def _source(h):
    s = h['scope']
    require(h['revision']=='residential-delivery-v2' and h['state']=='隔离条件分量'
            and h['formal'] is None and h['aggregatable'] is False and s['unit']=='mm'
            and type(h['mirror']) is bool and h['uid']==identity(s,h['mirror'])
            and all(h['drawing'][k]==s[k] and s[k] for k in ('snapshot','dxf')),
            '户号、图版或毫米单位不符')
    views = {v['sheet']:v for v in h['drawing']['views']}
    require(len(views)==len(h['drawing']['views']) and s['sheet'] in views,
            '动力平面缺失或重复')
    view = views[s['sheet']]
    require(view['kind']=='平面' and all(view.get(k)==s[k] and s[k] for k in
            ('snapshot','dxf','frame','project','building','floor')), '图幅身份不一致')
    circuits = {c['code']:c for c in h['circuits']}
    require(len(circuits)==len(h['circuits']) and all(
        code and c['panel']==s['panel'] and c['uid']==identity(h['uid'],s['panel_ref'],code)
        for code,c in circuits.items()),'箱号或空开不唯一')
    return views,circuits


def _stock(c):
    match = re.fullmatch(r'BV 3×([1-9]\d*(?:\.\d+)?)',c.get('wire') or '')
    if (match and re.fullmatch(r'(PC|SC|JDG|KBG|RPE|PVC)[1-9]\d{1,2}',c.get('pipe') or '')
            and c.get('method') in ('FC','FC/WC','CC','CC/WC')
            and c.get('purpose') in ('普通插座','普通插座+弱电箱电源','厨房插座')
            and c.get('sheet') and c.get('breaker')):
        return dict(code=c['code'],pipe=c['pipe'],wire='BV '+match[1]+'mm²',pipes=1,cores=3,method=c['method'])


def _matching_use(d,purpose):
    if purpose=='厨房插座':
        return bool(d.get('legend_id') and (d.get('category')=='厨房插座' or
                    d.get('raw') in ('油烟机三孔插座','冰箱三孔插座')))
    return admitted(d) and d.get('category') in ('普通五孔','床头柜插座')


def _contacts(r):
    return list(dict.fromkeys(k for s in r['segments'] for side in s['contacts'] for k in side))


def _eligible(r,view,lines,layout):
    from editor_levels import deferred
    if (any(r.get(k) for k in ('parent_route','drawn','members','links','missing','offer'))
            or r['state']=='人工排除' or deferred(r)
            or set(r.get('tags',[]))-{'暂缓','重新打开'} or len(_contacts(r))!=2):
        return False
    try:
        ends = topo.terminals(r)
        if not all(len(s['contacts'][i])==1 for s,i in ends):
            return False
        if sum(len(side) for s in r['segments'] for side in s['contacts'])!=2:
            return False
        for s in r['segments']:
            line = lines[s['edge']]
            topo.check_native(line,view)
            if (not line['usable'] or line['curved'] or line.get('bulge') or line.get('parent')!=[]
                    or line.get('sheet')!=view['sheet'] or line['area']!=layout or line['branch_area']!=layout
                    or line['id']!=s['id'] or line['local']!=s['local'] or line['contacts']!=s['contacts']
                    or D(s['m'])!=D(str(line['length'])) or D(s['m'])<=0):
                return False
            for i,side in enumerate(s['contacts']):
                if side and not _paths(line,i,side[0]):
                    return False
            if any(overlapping(a,b,t['local']) for a,b in pairwise(s['local'])
                   for t in view['lines'] if t is not line):
                return False
        for g in r['gaps']:
            topo.check_gap(view,g)
            if not any(rec['status']=='confirmed' and rec['cross']==g['cross']
                       and set(rec['edges'])=={g['a'],g['b']} for rec in view['gaps']):
                return False
        return D(r['m'])==sum(D(a['m']) for a in r['segments']+r['gaps'])
    except (ValueError,KeyError):
        return False


def _paths(line,i,device):
    evidence=line.get('contact_evidence')
    if type(evidence) is not list:return set()
    result=set()
    for item in evidence:
        if type(item) is not dict:return set()
        end,key,path,error=(item.get(k) for k in ('end','device','path','error'))
        if not (type(end) is int and end in (0,1) and key in line['contacts'][end]
                and type(path) is list and len(path)>=2 and path[0]==key
                and all(type(k) is str and k and k==k.strip() for k in path)
                and type(error) in (int,float) and 0<=error<=topo.EPS):
            return set()
        if (end,key)==(i,device):result.add(tuple(path))
    return result


def _port(lines,device,edge,i):
    seen = set()
    selected = None
    for l in lines.values():
        for j,side in enumerate(l['contacts']):
            if device in side:
                paths = _paths(l,j,device)
                if side!=[device] or len(paths)!=1 or seen.intersection(paths):
                    return None
                seen.update(paths)
                if (l['edge'],j)==(edge,i):
                    selected = next(iter(paths))
    return list(selected) if selected and len(seen)<=2 else None


def _component(graph,starts):
    queue = deque((s,0) for s in starts)
    steps = {}
    while queue:
        r,n = queue.popleft()
        if r not in steps:
            steps[r]=n
            queue.extend((k,n+1) for k in graph[r] if k not in steps)
    return steps


def _markers(views,codes,routes):
    tips = defaultdict(list)
    for sheet,view in views.items():
        if view.get('kind')=='平面':
            for edge,t in _leaders(view,codes):
                tips[sheet,edge].append(t)
    return {rid:[x for s in r['segments'] for x in tips[r['sheet'],s.get('source_edge',s['edge'])]]
            for rid,r in routes.items()}


def _directions(order,routes,root):
    """Only a rooted tree yields a direction to ask about. Never promote a cycle."""
    if not root or len(root)!=1:
        return {}
    located = {}
    answer = {}
    for rid in sorted(order,key=order.get):
        devices = _contacts(routes[rid])
        known = [k for k in devices if k in located]
        if rid in root:
            if len(devices)!=2:
                return {}
            start = root[rid]
        elif len(known)==1 and len(devices)==2:
            start = known[0]
        else:
            return {}
        for k in devices:
            located[k] = rid
            answer[rid,k] = '出' if start==k else '进'
    return answer

def _pin(h,view):
    # Historical replay re-applies presentation changes and fixed grants before edits.
    # Bind CAD, schedule, and device evidence, not labels or unrelated material additions.
    evidence = [{k:v for k,v in d.items() if k not in ('name','original','note','trial_height','budget_placement')}
                for d in h['equipment']]
    return identity(VERSION,h['uid'],view.get('references'),view.get('text_paths'),
                    view.get('texts'),view['lines'],view['gaps'],h['circuits'],evidence)


def _basis(item):
    return {k:v for k,v in item.items() if k!='name'}


def _make_choice(pin,kind,stock,items,reason):
    ids = list(dict.fromkeys(x['id'] for x in items))
    total = sum(D(x['m']) for x in items)
    delta = {stock['pipe']:fmt(total),stock['wire']:fmt(3*total)}
    receipt = identity(pin,kind,stock,[_basis(v) for v in items])
    edit = dict(op='power_group',id=ids[0],ids=ids,code=stock['code'],reason=reason,
                version=VERSION,proof=receipt,confirmed=False)
    if any(x.get('graphic_review') for x in items):
        edit['graphic_review']=False
    return dict(id=ids[0],ids=ids,code=stock['code'],reason=reason,edit=edit,kind=kind,
                delta=delta,items=items,stock=stock)


def _choices(pin,stock,horizontal,vertical):
    desc = f"{stock['code']} · {stock['pipe']} 独管，{stock['wire']} 三芯，{stock['method']}"
    for items,single,group in [(horizontal,'单条水平','分组水平'),(vertical,'设备端','分组端高')]:
        if not items:
            continue
        for chunk in ([[*items]] if len(items)>1 else [])+[[v] for v in items]:
            if items is horizontal:
                note = '确认各段属本回路、无共管共段，含标明的避让各一次，只增水平'
                if any(v['graphic_review'] for v in chunk):
                    note += '。多处接触、箱内分支或共用轮廓须另核供电连续，不推定物理端口'
                if any(v['kitchen'] for v in chunk):
                    note += '。须核实冰箱或烟机用途及独立出墙，不增图示件'
                if any(v['paired'] for v in chunk):
                    note += '。双盒须另核同一空开，不计盒间短接'
            else:
                note = '确认普通楼板逐端独立上下引，盒内分线，不与其他端或短接共用'
            yield _make_choice(pin,group if len(chunk)>1 else single,stock,chunk,desc+'。'+note)


def _stock_rows(rows,stock):
    return (len(rows)==4 and len({m['event'] for m in rows})==1 and
            all(m['circuit']==stock['code'] and m['spec']==stock['pipe' if m['unit']=='管米' else 'wire']
                and m['unit'] in ('管米','单线米') for m in rows) and
            len({m['core'] for m in rows if m['unit']=='单线米'})==3 and sum(m['unit']=='管米' for m in rows)==1)


def _endpoint(h,r,lines,devices,stock,amounts,events,device,direction,links):
    d = devices.get(device)
    levels = h['levels']
    if (not d or not admitted(d) or d['category'] not in ('普通五孔','床头柜插座')
            or d.get('trial_height') is not None or not direction or len(d.get('mount',()))!=1
            or not all(levels.get(k) for k in ('finish_m','slab_m'))):
        return
    from editor_levels import installation, deferred
    mount=installation(h,d)
    if (deferred(r) or not mount.get('height_m') or mount.get('point')!='底边' or mount.get('datum')!='完成面'
            or d.get('uid') in h.get('mount_rules',{}) or d.get('uid') in h.get('device_edits',{})):
        return
    from installation_height import elevation
    target,reason=elevation(h,mount)
    if reason:return
    finish,slab = levels['finish_m'],levels['slab_m']
    height = mount['height_m']
    if target!=D(finish)+D(height):return
    metres = target-D(slab)
    if D(finish)<D(slab) or metres<=0:
        return
    for s in r['segments']:
        edge = s['edge']
        for i,side in enumerate(s['contacts']):
            if side!=[device]:
                continue
            path = _port(lines,device,edge,i)
            rows = [m for m in amounts if m['edge']==edge and m['kind']=='水平']
            if not path or not _stock_rows(rows,stock):
                return
            source = events[rows[0]['event']]
            method = (source.get('basis') or {}).get('edit',{}).get('method',r['method'])
            if (method!=stock['method'] or method not in ('FC','FC/WC') or
                    source['kind']!='horizontal' or source['edge']!=edge):
                return
            for e in events.values():
                if e['device']!=device or e['kind']!='vertical':
                    continue
                design=e['design']
                if (e['circuit']!=stock['code'] or e['edge']==edge or
                        max(D(design['start_m']),D(design['stop_m']))!=D(finish)+D(height) or
                        min(D(design['start_m']),D(design['stop_m']))!=D(slab) or
                        (e.get('terminal_binding') and not e.get('power_port')) or
                        (D(design['start_m'])<D(design['stop_m']))==(direction=='进')):
                    return
            if device in links and (direction!='出' or not any(
                    e['device']==device and e['kind']=='vertical' and not e.get('manual')
                    for e in events.values())):
                return
            return dict(id=r['id'],edge=edge,device=device,name=d['name'],end=i,contact=path,
                        number=r['number'],direction=direction,legend_id=d['legend_id'],source=source['id'],
                        finish_m=finish,slab_m=slab,height_m=height,m=fmt(metres))


def _report(h):
    views,circuits = _source(h)
    s = h['scope']
    sheet,panel = s['sheet'],s['panel_ref']
    view = views[sheet]
    lines = {l['edge']:l for l in view['lines']}
    routes = {r['id']:r for r in h['routes']}
    require(len(routes)==len(h['routes']) and len(lines)==len(view['lines']),'图线身份重复')
    devices,pairs = _equipment(h)
    pin = _pin(h,view)
    tips = _markers(views,set(circuits),routes)
    by_route,by_code = defaultdict(list),defaultdict(list)
    for m in h['materials']:
        by_route[m['route']].append(m)
        by_code[m['circuit']].append(m)
    events = {e['id']:e for e in h['events']}
    links = {d for e in events.values() if e['kind']=='link' for d in e['edge'].split(' / ')}
    grouped = {k:dict({f:c.get(f) for f in FIELDS},routes=[],devices=[],issues=[],
                      totals=sum_by_spec(by_code[k]),complete=False) for k,c in circuits.items()}
    panels={(sheet,panel)}
    for d in h['equipment']:
        if d.get('category')=='配电箱':
            panels.update((a,b) for a,b in d['aliases'])
            panels.add((d['sheet'],d['id']))
    graph,at = defaultdict(set),defaultdict(set)
    for rid,r in routes.items():
        if r['state']!='人工排除':
            for k in _contacts(r):
                if (r['sheet'],k) not in panels:
                    at[r['sheet'],k].add(rid)
        for link in r.get('links',[]):
            graph[rid].add(link['target'])
    # A contact can identify the symbol without identifying independent ports.
    # Bad witness: break automatic propagation. Multiple valid faces: ask explicitly.
    unproved=set()
    ambiguous=set()
    for (plane,k),ids in at.items():
        if plane!=sheet:
            continue
        for rid in ids:
            for seg in routes[rid]['segments']:
                edge=seg.get('source_edge',seg['edge'])
                line=lines.get(edge,{})
                for i,side in enumerate(seg['contacts']):
                    if k not in side:
                        continue
                    if side!=[k] or not _paths(line,i,k):
                        unproved.add(rid)
                    elif not _port(lines,k,edge,i):
                        ambiguous.add(rid)
    for rs in at.values():
        for rid in rs:
            graph[rid].update(rs-{rid})
    # Context-only link across a projected pair. Keep it out of directions, gap and quantity.
    context = defaultdict(set)
    for k,other in pairs.items():
        for rid in at[sheet,k]:
            context[rid].update(at[sheet,other])
    labels = {k:{code for tip in tips[k] for code in tip['codes']} |
              {c for c in (r.get('circuit'),r.get('proposed')) if c} for k,r in routes.items()}
    seen = set()
    suggestions = []
    assigned = set()
    for start in routes:
        if start in seen:
            continue
        comp = _component(graph,[start])
        seen.update(comp)
        direct = set().union(*(labels[k] for k in comp))
        via = {q for k in comp for q in context[k] if q not in comp}
        nearby = _component(graph,via)
        labels_all = direct | set().union(*(labels[k] for k in nearby))
        possible = sorted(labels_all & circuits.keys())
        if not possible:
            continue
        # Avoid assigning every light or wet-area control to a shared device in another view.
        for code in possible:
            target = grouped[code]
            stock = _stock(circuits[code])
            seeds = {k for k in comp if any(t['exact'] and t['codes']==[code] for t in tips[k])}
            remote = {k for k in nearby if any(t['exact'] and t['codes']==[code] for t in tips[k])}
            # Discovery keeps competing routes visible. A conditional offer also
            # needs a continuous trace through purpose-compatible symbols.
            path_graph=defaultdict(set)
            panel_branch=set()
            for (plane,device),touching in at.items():
                d=devices.get(device,{})
                if plane!=sheet or not touching or not d or d.get('excluded'):
                    continue
                supply=(d.get('category')=='箱内电源' and d.get('raw')=='弱电箱内五孔电源'
                        and d.get('legend_id') and '普通插座' in circuits[code]['purpose'])
                if not (supply or _matching_use(d,circuits[code]['purpose'])):
                    continue
                if supply:
                    panel_branch.update(touching)
                for a in touching:
                    path_graph[a].update(touching-{a})
            reached=_component(path_graph,seeds|remote)
            second={k for k in comp if context[k].intersection(reached)}
            reached.update(_component(path_graph,second))
            roots = {k:panel for k in seeds if routes[k]['sheet']==sheet and panel in _contacts(routes[k])}
            order = _component(graph,sorted(roots or seeds or {start}))
            direction = _directions(order,routes,roots)
            chain_ids=set(comp)|set(nearby)
            competition = len(labels_all)!=1 or len(roots)>1 or bool(chain_ids & unproved)
            faces=bool(chain_ids & (ambiguous|panel_branch))
            if chain_ids & unproved:
                target['issues'].append('原图设备接触依据不完整，不沿此处推定下游')
            if faces:
                target['issues'].append('图符有多个接触或共用轮廓。水平段须另核同路，不能以轮廓替代独立端口')
            if competition:
                target['issues'].append('多路标注或不同回路竞争，需逐支路核实')
            if not seeds and remote:
                target['issues'].append('相邻双盒后的实画段需单独确认回路，不推定短接')
            horizontal,vertical = [],[]
            for rid in sorted(order,key=lambda k:(order[k],routes[k]['number'])):
                r = routes[rid]
                if r['circuit'] and r['circuit']!=code:
                    continue
                if r['sheet']!=sheet and not labels[rid] and not any(tips[q] for q in comp):
                    continue
                assigned.add(rid)
                ends = _contacts(r)
                relation = '已归属' if r['circuit']==code else '竞争' if competition else '建议核对'
                role = ('箱端' if rid in roots else '待核' if not direction else '末端' if
                        any(direction.get((rid,k))=='进' and len(at[sheet,k])==1 for k in ends) else '分支')
                reason = ('本户已有回路归属' if r['circuit'] else '同源引线落段' if rid in seeds else
                          '引线偏离或多尖，需核对' if tips[rid] else '图符接触可追至本路，分线待确认'
                          if seeds else '相邻双盒后续，需核同一空开' if remote else '已有归属旁的图示支路')
                valid = (not h['mirror'] and stock and r['sheet']==sheet and not competition and
                         rid in reached and (seeds or remote) and _eligible(r,view,lines,s['layout']))
                if r['sheet']==sheet and any(k!=panel and (k not in devices or re.search('天然气|燃气|壁挂炉|预留|弱电|消防',
                       (devices[k].get('model') or '')+(devices[k].get('category') or ''))) for k in ends):
                    valid = False
                    reason += '。专业界面或设备身份待核，不自动补量'
                if valid and any(not _matching_use(devices.get(k,{}),circuits[code]['purpose'])
                                 for k in ends if k!=panel):
                    valid = False
                    reason += '。插座类别与空开用途未唯一匹配'
                if competition:
                    reason += '。存在竞争，禁止直接套用'
                summary = dict(id=rid,number=r['number'],name=r['name'],state=r['state'],relation=relation,
                    reason=reason,role=role,contacts=ends,totals=sum_by_spec(by_route[rid]),edges=r['edges'],
                    sheet=r['sheet'],leaders=tips[rid],depth=order[rid] if direction else None)
                target['routes'].append(summary)
                # A partially observed box end on an already covered feed may still
                # lead to one explicit device; only offer the adjacent actual run.
                first_downstream = (len(seeds)==1 and not roots and any(routes[j]['circuit']==code and
                        by_route[j] and rid in graph[j] for j in seeds))
                if valid and not by_route[rid] and (direction or not seeds and remote or first_downstream):
                    horizontal.append(dict(id=rid,number=r['number'],edges=r['edges'],m=r['m'],
                        graphic_review=faces,paired=bool(not seeds or any(k in pairs for k in ends)),kitchen=circuits[code]['purpose']=='厨房插座',
                        gaps=r['gaps'],name=' ↔ '.join((devices.get(k,{}).get('raw') or devices.get(k,{}).get('name',s['panel'])) for k in ends)))
                for k in ends:
                    if r['sheet']!=sheet or k not in devices:
                        continue
                    d = devices[k]
                    rec = next((v for v in target['devices'] if v['uid']==d['uid']),None)
                    if not rec:
                        rec = dict(uid=d['uid'],name=d['name'],device=k,ports=[],mount=d.get('mount'))
                        target['devices'].append(rec)
                    port = dict(route=rid,direction=direction.get((rid,k)) if not competition else None,
                                measured=[m['event'] for m in by_route[rid] if m['device']==k and
                                          m['kind']=='竖向' and m['unit']=='管米'])
                    rec['ports'].append(port)
                    if (valid and direction and r['circuit']==code and not port['measured']
                            and (k not in pairs or k in links) and not any(
                            m['kind']=='高差' or m['kind']=='竖向' and not m['device']
                            for j in at[sheet,k] for m in by_route[j])):
                        item = _endpoint(h,r,lines,devices,stock,by_route[rid],events,k,port['direction'],links)
                        if item:
                            vertical.append(item)
            if stock:
                suggestions.extend(_choices(pin,stock,horizontal,vertical))
    for c in grouped.values():
        if not c['routes']:
            c['issues'].append('仅有系统行，未取得平面出线')
        if any(r['relation']!='已归属' for r in c['routes']):
            c['issues'].append('仍有待核支路，未并入合计')
        if any(r['state'] not in ('已计水平','人工计入') for r in c['routes']):
            c['issues'].append('有未计区间或端部')
        c['coverage'] = _coverage(c,routes,by_code[c['code']],events,pairs,s)
        c['issues'].append('已覆盖图示分量，须复核整路范围与供电' if c['coverage']['diagram_complete']
                           else '完整供电、逐端、分线和预留范围待核')
        c['issues'] = list(dict.fromkeys(c['issues']))
    return dict(version=VERSION,circuits=list(grouped.values()),unresolved=sorted(routes.keys()-assigned),
                suggestions=suggestions,formal=None)


def _coverage(c,routes,rows,events,pairs,scope):
    """Describe only this rooted diagram; never certify omitted branches or installations."""
    stock = _stock(c)
    groups = defaultdict(list)
    for m in rows:
        groups[m['route'],m['kind'],m['edge'],m['device']].append(m)
    count = dict(segments=0,covered=0,ports=0,measured=0,gaps=0,restored=0,links=0,
                 allowances=0,diagram_complete=False)
    ok = bool(stock and stock['method'].startswith('FC') and not c['issues'] and
              sum(x['role']=='箱端' for x in c['routes'])==1)
    waiting = set()
    for ref in c['routes']:
        r = routes[ref['id']]
        ok &= r['sheet']==scope['sheet'] and ref['depth'] is not None and ref['relation']=='已归属'
        ok &= not any(r.get(k) for k in ('members','parent_route','drawn','links','missing'))
        for edge in r['edges']:
            count['segments'] += 1
            items = groups[r['id'],'水平',edge,None]
            if {m['unit'] for m in items}=={'单线米','管米'}:
                count['covered'] += 1
            ok &= bool(stock and _stock_rows(items,stock) and r['method']==stock['method'])
        for gap in r['gaps']:
            count['gaps'] += 1
            restored = [m for m in rows if m['route']==r['id'] and events[m['event']]['kind']=='gap'
                        and set(events[m['event']]['basis']['observed']['parts'])=={gap['a'],gap['b']}]
            if stock and _stock_rows(restored,stock):
                count['restored'] += 1
        ok &= len(ref['contacts'])==2
        for k in ref['contacts']:
            count['ports'] += 1
            if k in pairs:
                waiting.add(frozenset((k,pairs[k])))
            matched=[m for m in rows if m['route']==r['id'] and m['kind']=='竖向' and m['device']==k]
            if stock and _stock_rows(matched,stock) and events[matched[0]['event']]['kind']=='vertical':
                count['measured'] += 1
    for k,items in groups.items():
        if k[1]=='短接' and stock and _stock_rows(items,stock):
            count['links'] += 1
            waiting.discard(frozenset(k[2].split(' / ')))
    cores = [m for m in rows if m['kind']=='预留']
    count['allowances']=len(cores)
    count['diagram_complete']=bool(ok and not waiting and count['segments']==count['covered'] and
        count['ports']==count['measured'] and count['gaps']==count['restored'] and
        len(cores)==3 and {m['core'] for m in cores}=={'L','N','PE'} and all(
        m['device']==scope['panel_ref'] and m['spec']==stock['wire'] for m in cores))
    return count


def network(h):
    try:
        with localcontext() as ctx:
            ctx.prec=500
            return _report(h)
    except (ValueError,KeyError,TypeError,ArithmeticError,IndexError,AttributeError):
        return dict(version=VERSION,circuits=[],unresolved=[],suggestions=[],formal=None,
                    reason='当前版本缺少可核实的住户、平面或空开资料')

def _add_end(h,a,stock,item):
    route = next(r for r in h['routes'] if r['id']==item['id'])
    edge,device = item['edge'],item['device']
    eid = identity(h['uid'],a,item)
    parts = [dict(m,event=eid,m=item['m'],kind='竖向',device=device,manual=True,
                  rule='人工核实独立'+item['direction']+'端 · '+a['reason']) for m in h['materials']
             if m['route']==route['id'] and m['event']==item['source']]
    require(_stock_rows(parts,stock),'端部管线材料已变')
    start = D(item['slab_m'])
    stop = D(item['finish_m'])+D(item['height_m'])
    if item['direction']=='出':
        start,stop = stop,start
    design = dict(kind='竖向',edge=edge,end=item['end'],m=item['m'],start_m=fmt(start),stop_m=fmt(stop),
                  signed_m=fmt(stop-start),finish_m=item['finish_m'])
    binding = [stock[k] for k in ('code','pipe','pipes','wire','cores','method')]
    h['events'].append(dict(id=eid,manual=True,kind='vertical',edge=edge,circuit=stock['code'],device=device,
        native=None,design=design,scope=key_of(h['scope']),terminal_binding=binding,
        physical=None,outer_diameter=None,port=None,pipe_identity=None,
        power_port=dict(path=item['contact'],direction=item['direction'],edge=edge,end=item['end']),
        material=key_of([{k:v for k,v in m.items() if k!='route'} for m in parts]),decision=key_of(a),
        basis=dict(edit=a,source=h['scope']['dxf'],route=route['id'],height=item)))
    h['materials'].extend(parts)
    route['remark']=a['reason']


def check_port(h,e):
    """A split changes interval IDs, but cannot release an original device port."""
    port = e['power_port']
    binding = e.get('terminal_binding')
    device = e['device']
    design = e['design']
    line_map = {line['edge']:line for line in topo.view_of(h)['lines']}
    found,pairs = _equipment(h)
    segs = [s for r in h['routes'] if r['sheet']==h['scope']['sheet'] for s in r['segments'] if s['edge']==e['edge']]
    require(binding and e.get('manual') is True and device in found and admitted(found[device]) and
            e['circuit']==binding[0] and len(segs)==1 and
            segs[0].get('source_edge',e['edge'])==port['edge'] and
            design['end']==port['end'] and port['path'] and
            _port(line_map,device,port['edge'],port['end'])==port['path'] and
            port['direction']==('进' if D(design['stop_m'])>D(design['start_m']) else '出'),
            '设备端原生路径、分段或方向发生变化')
    if device in pairs:
        require(port['direction']=='出' and any(other['kind']=='link' and
                set(other['edge'].split(' / '))=={device,pairs[device]} and other['circuit']==e['circuit']
                for other in h['events']), '双盒短接依据不足')
    for other in h['events']:
        if other is e or other['kind']!='vertical' or other['device']!=device:
            continue
        alt=other['design']
        require(D(alt['stop_m'])==D(design['start_m']) and
                D(alt['start_m'])==D(design['stop_m']) and
                D(alt.get('finish_m',h['levels']['finish_m']))==D(design['finish_m']),
                '同一设备进出端高度或局部标高不一致，请按设备一起改高')
        require(other['circuit']==e['circuit'] and other['edge']!=e['edge'] and
                (other.get('power_port') or not other.get('terminal_binding')) and
                (D(alt['stop_m'])>D(alt['start_m']))!=(port['direction']=='进'),
                '相同设备方向、端口或跨回路占用')


def _validate_rows(h):
    scope = key_of(h['scope'])
    events = {e['id']:e for e in h['events']}
    rows = defaultdict(list)
    for m in h['materials']:
        require(m['event'] in events and m['sheet']==h['scope']['sheet'] and D(m['m'])>0 and
                all(m[k]==events[m['event']][k] for k in ('edge','device','circuit')),
                '材料明细与事件不一致')
        rows[m['event']].append({k:v for k,v in m.items() if k!='route'})
    require(len(events)==len(h['events'])==len(rows) and all(e['scope']==scope and
            key_of(rows[k])==e['material'] for k,e in events.items()),'已有材料来源不完整')
    check_ends(h)


def confirm(h,base,a):
    """Accept an exact current selection. Stage and validate every row before replacing the ledger."""
    from manual_quantity import update
    require(a.get('confirmed') is True and a.get('version')==VERSION and h.get('mirror') is False,
            '请明确确认当前本户独立端或独立支路')
    with localcontext() as ctx:
        ctx.prec=500
        options = []
        for q in network(h)['suggestions']:
            expected=dict(q['edit'],confirmed=True)
            if 'graphic_review' in expected:
                expected['graphic_review']=True
                if a.get('graphic_review') is not True:
                    continue
            if expected==a:
                options.append(q)
        require(len(options)==1 and h.get('editing_sources')==topo.source_stamp(h),
                '回路、材料、当前占用或原图已变化，请重新核实')
        require(type(base) is dict and base.get('routes') and base==h.get('prior'),
                '请从有效的原始材料账重放')
        _validate_rows(h)
        option=options[0]
        stock=option['stock']
        staged={**h,**deepcopy({k:h[k] for k in ('routes','materials','events')})}
        before=sum_by_spec(h['materials'])
        for item in option['items']:
            if 'direction' in item:
                _add_end(staged,a,stock,_basis(item))
            else:
                update(staged,base,dict(stock,op='manual',id=item['id'],sheet=h['scope']['sheet'],
                     confirmed=True,rise=None,steps=[],allowance='0',reason=a['reason'],group_proof=a['proof']))
        topo.connected_codes(staged)
        _validate_rows(staged)
        after=sum_by_spec(staged['materials'])
        delta={k:D(after.get(k,0))-D(before.get(k,0)) for k in after.keys()|before.keys()}
        require({k:v for k,v in delta.items() if v}=={k:D(v) for k,v in option['delta'].items()},
                '逐项复算和预览差量不符')
        for k in ('routes','materials','events'):
            h[k]=staged[k]
