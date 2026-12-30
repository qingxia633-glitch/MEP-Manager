"""Source only budget workbench. See INTAKE-WORKSPACE.md."""
from collections import defaultdict
from decimal import Decimal as D, localcontext
from math import dist, hypot
import re

from socket_budget import require, key_of
from circuit_patterns import laying_pair


def _rules(data, choice):
    """One rule per explicit scope. Every id also covers the complete source report."""
    rules = {}
    for event in data['events']:
        for name in event['requires']:
            level = {'scope':'本户项目','schedule':'系统行','bottom':'楼层及回路',
                     'ceiling':'楼层及回路','allowance':'箱端','arrival':'设备端'}.get(name,'局部支路')
            scope = {} if name=='scope' else dict(sheet=event.get('sheet'), panel=event.get('panel'),
                                                   circuit=event['circuit'])
            if name in ('allowance','arrival'):
                scope.update(device=event['device'],edge=event['edge'],end=event['end'])
            k = key_of([data['basis'],name,scope])
            rule = rules.setdefault(k,dict(id=k,name=name,level=level,events=[],**scope))
            rule['events'].append(event['id'])
    if not rules and data['group']['devices']:
        k = key_of([data['basis'],'scope',{}])
        rules[k] = dict(id=k,name='scope',level='本户项目',events=[])
    active = choice['rules']
    if active is not None:
        require(type(active) is list and all(type(k) is str and k in rules for k in active)
                and len(active)==len(set(active)) and {rules[k]['name'] for k in active}==set(choice['decisions']),
                '审核对象或系统行已变动，请重新选择')
    outside = set()
    for rule in rules.values():
        selected = rule['name'] in choice['decisions']
        rule['selected'] = selected and (active is None or rule['id'] in active)
        if selected and not rule['selected']:
            outside.update(rule['events'])
    return list(rules.values()),outside


def _controls(data):
    proof = data['proof']
    levels = proof.get('levels') or {}
    power = proof.get('power',{})
    sockets = defaultdict(list)
    for item in data['group']['devices']:
        alias = item.get('aliases',{}).get('动力',{})
        ref = alias.get('native_reference')
        if ref and item['category']=='插座':
            sockets[ref[-1]].append((alias,item['source']))
    circuits = defaultdict(list)
    for e in data['events']:
        circuits[e.get('sheet'), e.get('panel'), e['circuit']].append(e)
    for (sheet,panel,code),group in circuits.items():
        rows = proof.get('rows',[])
        line = [r for r in rows if r['panel']==panel and r['label']==code]
        if not line and 'rows' not in proof:
            continue
        require(len(line)==1 and all(r['h'] and r['sheet'] for r in line),'系统行不唯一或来源不完整')
        row, = line
        scope = dict(circuit=code,sheet=sheet,panel=panel,system=row['sheet'],row=row['h'])
        ids = [e['id'] for e in group]
        # Offer only material pairs actually present on another three-core row.
        pairs = {}
        for r in rows:
            if (r.get('panel')==panel and r.get('sheet')==row['sheet'] and r.get('n')==3 and
                    r.get('laying')==row['laying'] and r.get('model')==row['model'] and
                    r.get('pipe') and r.get('size') and r.get('traces',{}).get('L.N.PE') and
                    re.fullmatch(r'[1-9]\d*(?:\.\d+)?',r['size'])):
                wire = r['model']+r['size']
                if (r['pipe'],wire)!=(row['pipe'],row['model']+row['size']):
                    key = r['pipe']+' / '+wire
                    pairs.setdefault(key,dict(pipe=r['pipe'],wire=wire,rows=[]))['rows'].append(r['h'])
        if pairs:
            yield dict(id=key_of([data['basis'],'material',scope]),kind='material',events=ids,
                       options=pairs,**scope)
        if not all(levels.get(k) is not None for k in ('finish_m','slab_m','upper_m')):
            continue
        for device,refs in sockets.items():
            legs = [e for e in group if e['kind']=='vertical' and e['device']==device]
            side = laying_pair(row['laying'])
            if (not legs or len(refs)!=1 or not side or
                    any(laying_pair(e['laying'])!=side or e['id'] in data['ports'] for e in legs)):
                continue
            ports = {(h,i) for h,p in power.items() for i,v in enumerate(p.get('contacts',[])) if device in v}
            if ports!={(e['edge'],e['end']) for e in legs}:
                continue
            alias,source = refs[0]
            ref = alias['native_reference']
            if alias.get('sheet',sheet)!=sheet or alias.get('source',source)!=source:
                continue
            # Native geometry witnesses start at the INSERT. Its owner comes
            # from the source line on the same model-space sheet.
            def matches(h,i):
                line = power[h]
                contacts = line['contacts'][i][device]
                owner = line.get('native_reference',[])[:-1]
                return contacts and all(path[:len(ref)]==ref or
                                        owner and owner+[path[0]]==ref for path in contacts if path) and all(contacts)
            if not all(matches(h,i) for h,i in ports):
                continue
            spans = [e for e in group if e['kind']=='horizontal' and any(e['edge']==v['edge'] for v in legs)]
            if any('crossing' in e['requires'] or not power[e['edge']].get('raw_mm') for e in spans):
                continue
            datum = 'upper_m' if side=='CC/WC' else 'slab_m'
            slab,finish = D(levels[datum]),D(levels['finish_m'])
            z = [[D(e['from_m']),D(e['to_m'])] for e in legs]
            bottoms = {p for pair in z for p in pair if p!=slab}
            if any(slab not in pair for pair in z) or len(bottoms)!=1:
                continue
            bottom, = bottoms
            if not finish<bottom<D(levels['upper_m']):
                continue
            yield dict(id=key_of([data['basis'],'device',scope,ref]),kind='device',device=device,
                       native=ref,datum=datum,height_m=str(bottom-finish),
                       events=[e['id'] for e in spans+legs],**scope)


def _number(v):
    require(type(v) is str and re.fullmatch(r'-?\d{1,6}(?:\.\d{1,6})?',v),'请填写完整十进制数')
    return D(v)


def _amount(event,m):
    require(m.is_finite() and m>0,'调整后长度无效')
    value = format(m.normalize(),'f')
    event.update(m=value,pipe_m=value,wire_m=dict.fromkeys(event['wire_m'],value))


def _local_move(data,leg,point,dx,dy):
    """Reject a changed closest endpoint. This does not establish a dwelling boundary."""
    power = data['proof']['power']
    distance = hypot(float(dx),float(dy))
    target = list(map(float,point))
    source = power[leg['edge']]['world']
    i = leg['end']
    require(distance<dist(source[-i],source[-2 if i else 1]),'位移超出相邻线段，请重新核对户界和接点')
    for h,line in power.items():
        for j,p in enumerate(line.get('world',[])):
            if h==leg['edge'] and j==(len(source)-1 if i else 0):
                continue
            require(dist(target,p[:2])>distance,'预算位移可能改变端部归属')
    for item in data['group']['devices']:
        alias = item.get('aliases',{}).get('动力',{})
        if alias.get('location') and alias['native_reference'][-1]!=leg['device']:
            require(dist(target,alias['location'][:2])>distance,'预算位移可能与其他设备冲突')


def _adjust(data,controls,choice):
    edits = choice['edits']
    require(type(edits) is list,'修改记录格式错误')
    events = {e['id']:dict(e) for e in data['events']}
    seen = set()
    moved = {}
    power = data['proof'].get('power',{})
    for edit in edits:
        require(type(edit) is dict and type(edit.get('id')) is str and edit['id'] in controls and
                edit['id'] not in seen and type(edit.get('reason')) is str and
                0<len(edit['reason'].strip())<=160,'修改对象失效、重复或缺少依据')
        ctrl = controls[edit['id']]
        seen.add(ctrl['id'])
        members = [events[k] for k in ctrl['events']]
        for event in members:
            event.setdefault('adjustments',[]).append(ctrl['id'])
        if ctrl['kind']=='material':
            require(set(edit)=={'id','reason','material'} and type(edit['material']) is str
                    and edit['material'] in ctrl['options'],'请核对预算替代规格')
            material = ctrl['options'][edit['material']]
            for event in members:
                if event['pipe_m'] is not None:
                    event['pipe'] = material['pipe']
                event['wire'] = material['wire']
            continue
        require(set(edit)=={'id','reason','height_m','dx_mm','dy_mm'},'请核对安装高度和位移')
        height,dx,dy = (_number(edit[k]) for k in ('height_m','dx_mm','dy_mm'))
        levels = data['proof']['levels']
        bottom = D(levels['finish_m'])+height
        slab = D(levels[ctrl['datum']])
        require(height>0 and D(levels['slab_m'])<bottom<D(levels['upper_m']),'安装高度超出本层预算范围')
        for leg in members:
            if leg['kind']!='vertical':
                continue
            field = 'to_m' if D(leg['from_m'])==slab else 'from_m'
            leg[field] = str(bottom)
            _amount(leg,abs(bottom-slab))
            if dx or dy:
                h = leg['edge']
                pts = moved.setdefault(h,[list(p) for p in power[h]['raw_mm']])
                p = pts[-leg['end']]
                pts[-leg['end']] = [format(D(p[0])+dx,'f'),format(D(p[1])+dy,'f')]
                _local_move(data,leg,pts[-leg['end']],dx,dy)
    if moved:
        from circuit_takeoff import _interference, _meters
        lines = {h:dict(world=v['world']) for h,v in power.items() if 'world' in v}
        for h,pts in moved.items():
            lines[h] = dict(world=[list(map(float,p))+[0] for p in pts],raw_mm=pts)
        for e in events.values():
            h = e['edge']
            if h not in moved or e['kind']!='horizontal':
                continue
            line = lines[h]
            require(len(set(map(tuple,moved[h])))==len(moved[h]) and
                    not any(_interference(line,v) for k,v in lines.items() if k!=h),
                    '预算移位造成重叠或接触冲突')
            _amount(e,_meters(line))
            e['budget_mm'] = moved[h]
    return list(events.values())


def prepare(data,choice):
    with localcontext() as ctx:
        ctx.prec=220
        for e in data['events']:
            if e['kind'] in ('horizontal','gap') and e.get('world'):
                from circuit_takeoff import _meters
                line = data['proof']['power'].get(e['edge'],{})
                require(line.get('factor')=='0.001' and line.get('raw_mm') and line.get('world')==e['world']
                        and _meters(line)==D(e['m']),'原图路径、单位或长度不符')
        rules,outside = _rules(data,choice)
        controls = {c['id']:c for c in _controls(data)}
        events = _adjust(data,controls,choice)
    return events,dict(version='intake-workspace/1.5.1',rules=rules,controls=list(controls.values()),
                       aggregate=False,physical_port=None,physical_axis=None,outer_diameter=None,
                       installed=None,units=dict(xy='mm',z='m',length='m')),outside


def paths(events,proof):
    lines = {e['edge']:e for e in events if e['kind']=='horizontal'}
    result = []
    for e in events:
        edge,kind = e['edge'],e['kind']
        line = proof.get('power',{}).get(edge,{})
        raw = line.get('raw_mm')
        budget = lines.get(edge,e).get('budget_mm',raw)
        if kind=='allowance':
            raw=budget=None
        elif kind=='vertical' and raw:
            raw,budget=[raw[-e['end']]],[budget[-e['end']]]
        result.append(dict(event=e['id'],kind=kind,edge=edge,sheet=e.get('sheet'),circuit=e['circuit'],
                           device=e['device'],end=e['end'],core=e['core'],raw_mm=raw,budget_mm=budget,
                           from_m=e.get('from_m'),to_m=e.get('to_m'),status=e['status'],
                           pipe=e['pipe'],wire=e['wire'],m=e['m'],edits=e.get('adjustments',[])))
    return result


def offline(workbench):
    """Use the same adjusted points as the live view, never bridge a gap."""
    import html
    strokes = []
    points = []
    for i,path in enumerate(workbench['budget_paths'],1):
        if not path['budget_mm'] or path['kind']=='gap':
            continue
        xy = [(float(x),-float(y)) for x,y in path['budget_mm']]
        points.extend(xy)
        x,y=xy[0]
        color = {'confirmed':'#5ee7bd','suggested':'#ffbd61'}.get(path['status'],'#8393a2')
        name = html.escape(path['circuit']+' · '+path['edge'])
        if len(xy)>1:
            pairs = ' '.join(f'{a},{b}' for a,b in xy)
            shape = f'<polyline points="{pairs}" fill="none" stroke="{color}" stroke-width="30"/>'
        else:
            shape = f'<circle cx="{x}" cy="{y}" r="56" fill="{color}"/>'
        strokes.append(f'<a href="#e{i}"><title>{name}</title>{shape}'
                       f'<text x="{x}" y="{y-80}" font-size="136" fill="white">{i}</text></a>')
    if not points:
        return '<p>无已定位预算路径</p>'
    xs,ys = zip(*points)
    box = f'{min(xs)-300} {min(ys)-300} {max(xs)-min(xs)+600} {max(ys)-min(ys)+600}'
    return ('<p>点击编号查看材料。青色为条件量，琥珀色为建议，灰色为暂缓、排除或待核。留白及预留不画线。</p>'
            f'<svg style="width:100%;height:56vh;background:#101d30" viewBox="{box}">'+''.join(strokes)+'</svg>')
