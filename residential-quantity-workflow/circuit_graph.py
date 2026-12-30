"""Household diagram navigator. No authority to change material or supply. See CIRCUIT-GRAPH.md."""
from collections import defaultdict, deque
from decimal import localcontext

from circuit_geometry import inspect_plan
from editor_levels import installation, projected_equipment
from editor_topology import check_native, terminals
from power_network import _source, _paths, _stock, network
from review_routes import identity, sum_by_spec
from socket_budget import require

VERSION = 'circuit-review-v1.5'


class _Conflict(ValueError):
    """Source rejection with a specific, user-facing correction."""


def _check_source(h):
    if h.get('mirror') is True and h.get('aggregatable') is True:
        raise _Conflict('镜像重复累计','镜像不能进入原户汇总')
    if h['scope']['unit']!='mm' or any(v.get('unit','mm')!='mm' for v in h['drawing']['views']):
        raise _Conflict('图纸单位冲突','请检查图纸单位，工作台坐标须为毫米')
    views,circuits = _source(h)
    for v in views.values():
        require(all(v.get(f)==h['scope'][f] for f in ('project','building','floor','snapshot','dxf'))
                and v.get('revision',h['scope']['revision'])==h['scope']['revision'],
                '存在其他项目、楼层或图版')
        for l in v['lines']:
            require(l['sheet']==v['sheet'],'原图图幅冲突')
            check_native(l,v)
    from manual_quantity import journal
    from review_delivery import _validate_materials, _validate_prior, _segment_source, _metres
    changes=list(journal(h.get('adjustments',[])))
    if changes or any(r.get('links') or r.get('drawn') or r.get('members') or r.get('parent_route') or
           any(seg.get('interval_id') or seg.get('moved') for seg in r['segments']) for r in h['routes']):
        require(changes and h.get('prior') and h['adjustments'],'缺少接续或编辑历史')
        _validate_prior(h, changes)
    else:
        from editor_topology import check_event_native
        require(not any(e.get('manual') for e in h['events']), '人工事件缺少修改依据')
        check_event_native(h)
        lines = {(v['sheet'],line['edge']):line for v in views.values() for line in v['lines']}
        from editor_topology import check_gap
        for route in h['routes']:
            for seg in route['segments']:
                _segment_source(lines.get((route['sheet'], seg['edge'])), seg)
            for gap in route['gaps']:
                check_gap(views[route['sheet']],gap)
            if route['m'] is not None:
                total = sum(_metres(v['m']) for v in route['segments']+route['gaps'])
                require(total == _metres(route['m']), '连续水平长度与原图不一致')
    seen = set()
    for m in h['materials']:
        key = m['event'],m['core'],m.get('pipe_index') if changes and m.get('manual') else None
        if key in seen:
            raise _Conflict('重复计量','同一事件重复收录了管段或导线芯，请核对明细')
        seen.add(key)
    require(changes or not any(m.get('manual') for m in h['materials']),'缺少人工复核')
    _validate_materials(h,{r['id']:r for r in h['routes']},changes,set(),{},{})
    require(all(h.get(k) is None for k in ('installed','procurement','actual_panel_allowance','formal_coverage','total')),
            '只支持未签发的核量视图')
    return views,circuits


def _walk(start, adjacency):
    """Breadth first, with distances. A symbol is a node even with many branches."""
    depths = {start:0}
    queue = deque([start])
    while queue:
        point = queue.popleft()
        for peer in sorted(adjacency[point]):
            if peer not in depths:
                depths[peer] = depths[point]+1
                queue.append(peer)
    return depths


def _direct(rows, roots, joints, issue):
    graph = defaultdict(set)
    for joint, routes in joints.items():
        for rid in routes:
            graph['j'+joint].add('r'+rid)
            graph['r'+rid].add('j'+joint)
    seen = set()
    for rid in rows:
        if rid in seen or rows[rid]['excluded']:
            continue
        component = _walk('r'+rid,graph)
        ids = sorted(x[1:] for x in component if x.startswith('r'))
        seen.update(ids)
        sources = roots.intersection(ids)
        codes = {k for i in ids for k in rows[i]['labels'] if k}
        problems = []
        if len(sources)>1:
            problems.append(('多电源竞争','同一图示分量有多个箱端','核实空开出线和分界'))
        if len(codes)>1:
            problems.append(('回路竞争','同一图示分量有多个回路标注','对照系统图与平面引线，分开核对'))
        # A simple adjacency set collapses a route returning to the same symbol.
        # Keep both terminal observations when deciding whether the component is a tree.
        returns = any(len({p['symbol'] for p in rows[i]['ports']})<len(rows[i]['ports']) for i in ids)
        if returns or sum(len(graph[k]) for k in component)>=2*len(component):
            problems.append(('异常闭环','沿图示路径可以返回原处','核实是否误接或重复引线'))
        if not sources:
            problems.append(('缺失上游','未追溯至本户配电箱','核对电源位置和中间断点'))
        for kind,why,action in problems:
            issue(kind,why,action,ids)
        if problems:
            continue
        root, = sources
        depths = _walk('r'+root, graph)
        for joint in (k for k in depths if k.startswith('j')):
            parent, = [k[1:] for k in graph[joint] if depths[k]<depths[joint]]
            for child in sorted(graph[joint]):
                if depths[child]>depths[joint]:
                    rows[child[1:]]['parents'].append(parent)
                    rows[parent]['children'].append(child[1:])
        for i in ids:
            rows[i]['root'] = root
            for key,link in [('upstream','parents'),('downstream','children')]:
                pending = deque(rows[i][link])
                while pending:
                    peer = pending.popleft()
                    rows[i][key].append(peer)
                    pending.extend(rows[peer][link])


def _inventory(h, views):
    s = h['scope']
    devices, projected = {},defaultdict(list)
    for d in h['equipment']:
        if d['area']!=s['layout']:
            continue
        uid = d['uid']
        require(uid==identity(h['uid'],d['source'],d['sheet'],d['id']) and uid not in devices,
                '设备实例来源不一致')
        devices[uid] = dict(id=d['id'],category=d.get('category'),name=d.get('name'),sheet=d['sheet'],
            point=d.get('point'),aliases=d.get('aliases',[]),routes=[],ports=[],room=d.get('room'),
            installation=installation(h,d),excluded=bool(d.get('excluded')),electrical=None)
        for sheet,k in [(d['sheet'],d['id']),*d.get('aliases',[])]:
            if sheet in views:
                projected[sheet,k].append(uid)
    resolved,pairs = projected_equipment(h)
    for k,d in resolved.items():
        projected[s['sheet'],k] = [d['uid']]
    return devices, projected, pairs


def _issue(hid, kind, why, action, ids, sheet, point, source, code, device, delta):
    return dict(id=identity(hid,kind,sorted(ids),sheet,source,code,device,point),
                kind=kind, reason=why, action=action, route=ids[0] if ids else None,
                routes=ids, device=device, sheet=sheet, point=point, source=source, circuit=code,
                delta=delta)


def _review(h,views,circuits,power):
    s,home = h['scope'],h['uid']
    main = s['sheet']
    rows, summaries, relations, issues = {}, [], [], {}
    routes = {r['id']:r for r in h['routes']}
    require(len(routes)==len(h['routes']),'核量线路身份重复')
    devices,projected,pairs = _inventory(h,views)
    native = {(v['sheet'],l['edge']):l for v in views.values() for l in v['lines']}
    require(len(native)==sum(len(v['lines']) for v in views.values()),'原图实体身份重复')
    events = {e['id']:e for e in h['events']}
    amounts,by_code = defaultdict(list),defaultdict(list)
    measured = set()
    for m in h['materials']:
        amounts[m['route']].append(m)
        by_code[m['circuit']].append(m)
        e = events[m['event']]
        if e['kind']=='gap':
            measured.add((m['sheet'],frozenset(e['basis']['observed']['parts'])))
    hints = defaultdict(list)
    for c in power['circuits']:
        for item in c['routes']:
            hints[item['id']].append((c['code'],item))
    offers = defaultdict(list)
    for offer in power['suggestions']:
        if offer['kind'] in ('单条水平','设备端'):
            offers[offer['id'],offer['kind']].append(offer)
    mapping,joints,ports = defaultdict(set),defaultdict(set),defaultdict(set)
    roots,active = set(),set()
    panel = (main,s['panel_ref'])
    multiple_panels = len(projected[panel])>1

    def issue(kind,why,action,ids,*,sheet=None,point=None,source=None,code=None,device=None,delta=None):
        if ids:
            r = routes[ids[0]]
            sheet = sheet or r['sheet']
            code = code or r['circuit'] or None
            point = point or r['segments'][0]['local'][0]
        obj = _issue(home,kind,why,action,ids,sheet or main,point,source,code,device,delta)
        issues[obj['id']] = obj

    def relate(kind,ids,sheet,point,state,**extra):
        relations.append(dict(kind=kind,routes=ids,sheet=sheet,point=point,state=state,
                              electrical=None,shared_pipe=None,**extra))

    if multiple_panels:
        issue('配电箱竞争','同一箱端对应多个设备投影','复核配电箱与本户系统图的对应关系',[])
    for rid,r in routes.items():
        sheet,code = r['sheet'],r['circuit']
        view = views[sheet]
        labels = {code,r.get('proposed')} - {None,''}
        candidates = {k for k,_ in hints[rid]}-{code}
        tips = [tip for _,hint in hints[rid] for tip in hint['leaders']]
        labels.update(k for tip in tips for k in tip['codes'])
        excluded = r['state']=='人工排除'
        c = circuits.get(code,{})
        system = views.get(c.get('sheet'),{})
        stock = _stock(c) if system.get('kind')=='系统' and not multiple_panels else None
        rows[rid] = row = dict(id=rid,sheet=sheet,home=home,circuit=code,labels=sorted(labels),
            candidates=sorted(candidates),parents=[],children=[],upstream=[],downstream=[],root=None,
            state='已排除' if excluded else '已归属' if code else '候选' if candidates else '待核',
            excluded=excluded,devices=[],ports=[],segments=[],leaders=tips,method=r.get('method'),
            evidence=[m['event'] for m in amounts[rid] if m['unit']=='管米'],
            totals=sum_by_spec(amounts[rid]),covered=0,stock=None,system_source=None,electrical=None,shared_pipe=None,
            adjustments=[i for i,a in enumerate(h.get('adjustments',[]))
                         if rid in [a.get('id'),a.get('target'),*a.get('ids',[])]])
        if not excluded:
            active.add(rid)
        blocked = False
        for seg in r['segments']:
            edge = seg['edge']
            original = seg.get('source_edge',edge)
            l = native.get((sheet,original)) if not r.get('drawn') else None
            if l and l['id']==seg.get('id'):
                mapping[sheet,original].add(rid)
            if not r.get('drawn') and (not l or l['id']!=seg.get('id') or
                    (l.get('branch_area') or l.get('area'))!=s['layout'] or
                    not l.get('usable') or l.get('curved') or
                    not (seg.get('moved') or seg.get('interval_id') or
                         (l['local']==seg['local'] and l['contacts']==seg['contacts']))):
                blocked=True
                issue('图线来源冲突','区间与原图身份、范围或位置不一致','重新调查并复核该段',[rid],source=original)
            horizontal=[m for m in amounts[rid] if m['edge']==edge and m['kind']=='水平']
            row['covered'] += int({m['unit'] for m in horizontal}=={'管米','单线米'})
            row['segments'].append(dict(edge=edge,id=seg.get('interval_id') or seg.get('id'),
                source=original if l else None,native=l and l['id'],parent=l and l.get('parent'),
                start=seg['local'][0],end=seg['local'][-1],m=seg['m'],
                events=sorted({m['event'] for m in horizontal}),specs=sorted({m['spec'] for m in horizontal})))
        if excluded or blocked:
            active.discard(rid)
            continue
        if r.get('missing'):
            issue('遗漏支路','原图图线尚未进入原材料范围','先复核用途及回路，再单独确认',[rid])
        if not code:
            options = offers[rid,'单条水平']
            issue('未归属回路','尚未确认所属空开','按引线与用途核对回路，预览材料差额',[rid],
                  delta=options[0]['delta'] if len(options)==1 else None)
        if len(labels)>1 or len(candidates)>1 or any(not t['exact'] for t in tips):
            issue('系统图平面冲突','引线或所属回路不唯一','对照系统图，逐条确认出线',[rid])
        elif stock:
            if r.get('method')!=stock['method'] or any(
                    m['spec']!=stock['pipe' if m['unit']=='管米' else 'wire'] for m in amounts[rid]):
                issue('规格冲突','局部敷设或材料与系统行不同','保留局部明细，核对例外依据',[rid])
            else:
                row['stock']=stock
                row['system_source']=dict(sheet=c['sheet'],frame=system['frame'],breaker=c['breaker'],
                                          panel=c['panel'],row=c['uid'],snapshot=system['snapshot'])
        try:
            ends = terminals(r)
        except ValueError:
            issue('线路不连续','无法唯一确定起点和终点','核对闭环、分支、留白或断口',[rid])
            active.discard(rid)
            continue
        for seg,i in ends:
            point = seg['local'][-i]
            side = seg['contacts'][i]
            if len(side)!=1:
                if side:
                    issue('端口竞争','同一端有多个图符','核对设备和接线方向',[rid],point=point)
                continue
            k, = side
            line = native.get((sheet,seg.get('source_edge',seg['edge'])))
            paths = sorted(_paths(line,i,k)) if line else []
            ids = projected[sheet,k]
            uid = ids[0] if len(ids)==1 else None
            port = dict(edge=seg['edge'],end=i,point=point,symbol=k,devices=ids,paths=paths,
                        measured=sorted({m['event'] for m in amounts[rid] if m['device']==k
                        and m['kind']=='竖向' and m['edge']==seg['edge']}))
            row['ports'].append(port)
            if uid:
                d = devices[uid]
                if uid not in row['devices']:
                    row['devices'].append(uid)
                    d['routes'].append(rid)
                d['ports'].append(dict(port,route=rid,sheet=sheet))
            if len(ids)>1 or not paths:
                issue('端口竞争','图符接触路径不完整或对应多台设备','复核原图接触边和设备位置',
                      [rid],point=point,source=k,device=uid)
                continue
            if (sheet,k)==panel:
                roots.add(rid)
            elif uid and not devices[uid]['excluded']:
                joints[identity(sheet,k)].add(rid)
                for path in paths:
                    ports[sheet,path].add(rid)
            if sheet==main and not port['measured'] and (uid or (sheet,k)==panel):
                options = offers[rid,'设备端']
                issue('未计竖向','该接触端未找到独立竖向事件','核对进出方向、安装高度及当地完成面',
                      [rid],device=uid,point=point,source=k,
                      delta=options[0]['delta'] if len(options)==1 and
                      options[0]['items'][0].get('device')==k else None)
    for (sheet,path),ids in ports.items():
        if len(ids)>1:
            issue('重复端口','多条线路使用同一轮廓，不能证明端口独立','分开核对各端的用途和方向',
                  sorted(ids),sheet=sheet,source=path)
    for rid in sorted(active):
        for link in routes[rid].get('links',[]):
            target = link['target']
            if (target not in active or routes[target]['sheet']!=routes[rid]['sheet'] or
                not any(l['target']==rid and l['ends']==link['ends'][::-1] for l in routes[target].get('links',[]))):
                issue('接续失效','两端的接续记录不一致','重新核对本户线路',[rid])
                continue
            if rid<target:
                ids = [rid,target]
                if not any(set(ids)<=v for v in joints.values()):
                    joints[identity(ids)].update(ids)
                relate(link['relation'],ids,rows[rid]['sheet'],None,'用户确认',ends=link['ends'])
    for joint,ids in joints.items():
        if len(ids)>1:
            relate('分支' if len(ids)>2 else '设备接触',sorted(ids),rows[min(ids)]['sheet'],None,
                   '图示候选',node=joint)
    _direct(rows, roots, joints, issue)
    for rid in sorted(active):
        row = rows[rid]
        if not row['ports'] and not routes[rid].get('links'):
            issue('孤立线路','两个端点都未接入设备','核对设备图符和端点位置',[rid])
        if row['root'] and not row['children'] and len(row['ports'])<2:
            issue('缺失末端','支路末端没有确定的设备接点','核实预留或断口',[rid])
    for uid,d in devices.items():
        ids = d['routes']
        rule = d['installation']
        missing = [p for p in d['ports'] if p['sheet']==main and not p['measured']]
        if missing and not d['excluded'] and (rule.get('reason') or rule.get('height_m') is None):
            issue('缺失安装高度',rule.get('reason') or '未取得适用的安装高度',
                  '对照图例，核实设备基点、安装高度及局部完成面',
                  sorted({p['route'] for p in missing}),sheet=main,point=missing[0]['point'],device=uid)
        if len({rows[i]['sheet'] for i in ids})>1:
            relate('跨图投影',ids,d['sheet'],d['point'],'候选',device=uid)
        if not ids and not d['excluded']:
            issue('未接入设备','未找到与此设备关联的图示线路','核实设备投影和供电用途',[],
                  sheet=d['sheet'],point=d['point'],device=uid)
    for a,b in sorted(pairs.items()):
        if a<b:
            ids = sorted({i for k in (a,b) for uid in projected[main,k] for i in devices[uid]['routes']
                          if rows[i]['sheet']==main})
            linked = any(e['kind']=='link' and set(e['edge'].split(' / '))=={a,b} for e in events.values())
            relate('相邻短接',ids,main,None,'预算路径' if linked else '候选',symbols=[a,b])
            if not linked:
                issue('相邻短接','相邻双盒未见短接事件','核实两盒是否串接或独立接入',ids,source=[a,b])
    for v in views.values():
        if v.get('kind')=='平面':
            inspect_plan(v,s['layout'],mapping,measured,relate,issue)
    for code,c in circuits.items():
        ids = [i for i in rows if rows[i]['circuit']==code and i in active]
        maybe = [i for i in rows if code in rows[i]['candidates'] and i in active]
        if not c.get('breaker') or views.get(c.get('sheet'),{}).get('kind')!='系统':
            issue('系统图待核','缺少空开或对应系统图幅','请核对图纸版本和系统行',ids,code=code)
        if ids and _stock(c) and {m['core'] for m in by_code[code] if m['kind']=='预留'
                               and m['device']==s['panel_ref']}!={'L','N','PE'}:
            issue('箱端预留','没有找到完整的三芯箱端预留','逐芯核对适用规则，避免重复计量',ids,code=code)
        summaries.append(dict(code=code,purpose=c.get('purpose'),breaker=c.get('breaker'),panel=c['panel'],
            routes=ids,candidates=maybe,covered=sum(rows[i]['covered'] for i in ids),
            segments=sum(len(rows[i]['segments']) for i in ids+maybe),totals=sum_by_spec(by_code[code]),
            issues=sum(x['circuit']==code or bool(set(x['routes']).intersection(ids+maybe)) for x in issues.values()),
            complete=False))
    return dict(version=VERSION,uid=home,status='partial',reason='图示追踪仅供核量，实际供电待核',
                routes=rows,devices=devices,relations=relations,issues=list(issues.values()),
                circuits=summaries,formal=None)


def analyze(h):
    """Read only fresh source records. Do not trust cached power, graph or completion flags."""
    try:
        with localcontext() as ctx:
            ctx.prec=500
            views,circuits = _check_source(h)
            return _review(h,views,circuits,network(h))
    except (KeyError,ValueError,TypeError,ArithmeticError,AttributeError,IndexError) as exc:
        kind,reason = exc.args if isinstance(exc,_Conflict) else ('来源待核','请核对住户、图纸版本和线路来源')
        uid = h.get('uid') if isinstance(h,dict) and type(h.get('uid')) is str else None
        problem = _issue(uid,kind,reason,'重新调查原始资料',[],
                         None,None,None,None,None,None)
        return dict(version=VERSION,uid=uid,status='blocked',reason=reason,routes={},circuits=[],
                    devices={},issues=[problem],relations=[],formal=None)
