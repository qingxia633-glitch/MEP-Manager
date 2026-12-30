"""Device position edits over a replayed, isolated household. See DEVICE-MOVE.md."""
from decimal import Decimal as D, localcontext
from itertools import pairwise
from math import dist
import re

from cad_capture import wire_area
from editor_levels import deferred, projected_equipment, terminal_witness
import editor_topology as topo
from review_routes import distance, fmt, overlapping, text
from socket_budget import require, key_of


def _point(p):
    return (type(p) is list and len(p)==2 and
            all(type(v) in (int,float) and abs(v)<1e8 for v in p))


def _walls(v, point):
    for i,(layer,path) in enumerate(zip(v.get('layers',[]),v.get('strokes',[]))):
        if layer not in ('A-WALL','建筑参照/A-WALL') or v['pens'][i].get('off'):
            continue
        for a,b in pairwise(path):
            if dist(a,b)>0 and abs(dist(a,point)+dist(point,b)-dist(a,b))<=1e-7:
                yield [a,b]


def _keys(d,sheet):
    return {k for s,k in [(d['sheet'],d['id']),*d['aliases']] if s==sheet}


def _anchor(h,d,sheet=None):
    s=h['scope']
    sheet=sheet or s['sheet']
    if sheet!=s['sheet']:
        require(not _keys(d,s['sheet']) and len(d['aliases'])==1 and d['aliases'][0][0]==sheet,
                '请按唯一的已登记平面定位，不能跨图调整')
    anchors=[(k,p) for name,k,p in [[d['sheet'],d['id'],d.get('point')],*d.get('projections',[])]
             if p is not None and name==sheet]
    require(d['area']==s['layout'] and len(anchors)==1 and anchors[0][0] in _keys(d,sheet)
            and _point(anchors[0][1]),'缺少本户唯一平面设备位置，请核查投影及归属')
    return anchors[0][1]


def _linked(h,keys,sheet=None):
    for r in h['routes']:
        if r['sheet']==(sheet or h['scope']['sheet']):
            for seg in r['segments']:
                for end,contacts in enumerate(seg['contacts']):
                    if keys.intersection(contacts):
                        yield r,seg,end


def _path(seg,end,origin,target,method,via):
    # Regenerate from both original anchors. No drift when repeatedly moving
    # either end. Preserve each native contact's offset from its insertion.
    raw=seg.get('original_local_mm',seg['local'])
    offsets=dict(seg.get('endpoint_edits',{}))
    if origin==target:
        require(method=='keep','回到原位请用恢复原图位置，不能同时指定新路径或折点')
        offsets.pop(str(end),None)
    else:
        point=[float(D(str(x))+D(str(t))-D(str(o))) for x,o,t in zip(raw[-end],origin,target)]
        offsets[str(end)]=dict(point=point,method=method,via=via)
    pts=list(raw)
    for k,item in offsets.items():
        pts[-int(k)]=item['point']
    require(pts[0]!=pts[-1],'端点重合，不能将线路压缩为零或形成回环')
    for k,item in sorted(offsets.items()):
        if k=='1':pts.reverse()
        a,b=pts[:2]
        mode=item['method']
        if mode in ('orthogonal','orthogonal_y'):
            turn=[a[0],b[1]] if mode=='orthogonal' else [b[0],a[1]]
            if turn not in (a,b):pts.insert(1,turn)
        if mode=='manual':
            pts[1:1]=item['via']
        if mode=='slide':
            require(len(raw)>=3 and len(offsets)==1,'移动相邻段需要独立的原有折点')
            start,corner=(raw[0],raw[1]) if k=='0' else (raw[-1],raw[-2])
            require(start[0]==corner[0] or start[1]==corner[1],'仅支持平移原有正交相邻段')
            pts[1]=[a[0],b[1]] if start[0]==corner[0] else [b[0],a[1]]
        if k=='1':pts.reverse()
    if not offsets:
        seg['local']=seg.pop('original_local_mm',raw)
        seg['m']=seg.pop('original_m',seg['m'])
        seg.pop('endpoint_edits',None)
        seg.pop('moved',None)
    else:
        with localcontext() as ctx:
            ctx.prec=240
            length=fmt(sum(distance(p,q) for p,q in pairwise(pts)))
        seg.setdefault('original_m',seg['m'])
        seg.update(original_local_mm=raw,local=pts,m=length,moved=True,endpoint_edits=offsets)


def _replace(h,r,lengths,a):
    from manual_quantity import refresh
    groups=topo.take(h,r)
    seen=set()
    for event,rows in groups:
        edge=event['edge']
        if edge in lengths and event['kind']=='horizontal':
            old,new=lengths[edge]
            require(edge not in seen and rows and all(
                m['edge']==edge and m['sheet']==r['sheet'] and m['kind']=='水平'
                and m['circuit']==r['circuit'] and abs(D(m['m'])-D(old))<D('1e-10')
                for m in rows),'共管、局部或重复计量需先逐段核实')
            seen.add(edge)
            topo.revise(h,a,event,rows,m=new)
        else:
            require(edge not in lengths or event.get('station_m') is None,'先核对定位升降及里程')
            h['events'].append(event)
            h['materials'].extend(rows)
    r.update(m=fmt(sum(D(s['m']) for s in r['segments']+r['gaps'])),remark='移动设备 · '+a['reason'])
    refresh(h,r)


def _reroute(h,v,d,a,original,target,keys,links):
    from power_network import _port
    lookup,_=projected_equipment(h)
    power=v['sheet']==h['scope']['sheet']
    if not power:
        lookup={k:d for k in keys if [t for t in h['equipment'] if k in _keys(t,v['sheet'])]==[d]}
        require(not any(row['sheet']==v['sheet'] for row in h['materials']),'非动力图位置仅供几何核对')
    require(not any((e['kind']=='link' and (e['device'] in keys or keys.intersection(e['edge'].split(' / '))))
                    or e.get('wall_peer') in keys or e.get('wall_peer') and e['device'] in keys
                    for e in h['events']),'存在独立短接，须先核对短接路径。可选只移设备')
    changed={}
    occupied=set()
    for r,seg,end in links:
        require(not deferred(r) and not r['missing'] and (
                r['state']!='人工排除' or a['mode']=='restore' and
                not any(m['route']==r['id'] for m in h['materials']))
                and not any(r.get(k) for k in ('links','members','parent_route','junctions')),
                '有暂缓、漏收、排除或复杂接续，请先核实或选择只移设备')
        contacts=seg['contacts'][end]
        require(len(contacts)==1 and lookup.get(contacts[0]) is d and seg['id'] not in occupied,
                '端口或共用设备归属不唯一，请先核对')
        if not r.get('drawn'):
            lines=[l for l in v['lines'] if l['id']==seg['id']]
            require(len(lines)==1,'缺少原图线路')
            line=lines[0]
            topo.check_native(line,v)
            require(not any(overlapping(p,q,other['local']) for p,q in pairwise(line['local'])
                            for other in v['lines'] if other['id']!=line['id']),
                    '原图存在共线重合，需先核实共管或仅移动设备')
            require(line['usable'] and not line['curved'] and not line.get('bulge') and
                    line['area']==h['scope']['layout'] and line['edge']==seg['edge'] and
                    line['local']==seg.get('original_local_mm',seg['local']) and
                    line['contacts']==seg['contacts'] and
                    (_port(dict(enumerate(v['lines'])),contacts[0],line['edge'],end) if 'contact_evidence' in line else
                     power and terminal_witness(h,seg,end,contacts[0]) or
                     not power and not any(l.get('owner') or 'contact_evidence' in l for l in v['lines'])),
                    '缺少本户直线及唯一端口见证，请核对或只移设备')
        occupied.add(seg['id'])
        old=seg['m']
        origin=seg.get('original_local_mm',seg['local'])[-end] if r.get('drawn') else original
        _path(seg,end,origin,target,a['path'],a.get('via'))
        changed.setdefault(r['id'],{})[seg['edge']]=(old,seg['m'])
    paths=[l['local'] for l in v['lines'] if l['id'] not in occupied]
    for r in h['routes']:
        if r['sheet']!=v['sheet']:continue
        for s in r['segments']:
            if s['id'] not in occupied and (r.get('drawn') or s.get('moved')):
                paths.append(s['local'])
        for g in r['gaps']:
            sides=[[s['local'][0],s['local'][-1]] for s in r['segments'] if s['edge'] in (g['a'],g['b'])]
            paths.append(min(([p,q] for p in sides[0] for q in sides[1]),key=lambda p:dist(*p)))
    for _,seg,_ in links:
        require(wire_area(seg['local'],h['drawing']['plans'])==h['scope']['layout'],'预算线越户或触及户界')
        for p,q in pairwise(seg['local']):
            require(dist(p,q)>topo.EPS and not any(overlapping(p,q,z) for z in paths),
                    '重合、折返或点距过小，请改选其他路径')
            paths.append([p,q])
    for r in h['routes']:
        if r['id'] in changed:
            _replace(h,r,changed[r['id']],a)


def apply(h,a):
    """Called only while rebuilding a fresh home. Failed replay is discarded."""
    s=h['scope']
    views=[v for v in h['drawing']['views'] if v.get('kind')=='平面' and v['sheet']==a.get('sheet')]
    require(len(views)==1 and (not h['mirror'] or views[0].get('mirror')),'缺少唯一的本户平面')
    v=views[0]
    power=v['sheet']==s['sheet']
    mirror=v['mirror']['offset'] if h['mirror'] else None
    registration=[v.get('frame'),v.get('origin'),v.get('scale'),mirror]
    required={'op','id','home','sheet','registration','mode','path','start','target','reason','confirmed'}
    require(required<=set(a)<=required|{'levels_confirmed','new_id','category','side','room','rotation','via'}
            and a['op']=='device_move' and a['confirmed'] is True
            and a['home']==h['uid'] and s['unit']=='mm' and h['drawing']['snapshot']==s['snapshot']
            and h['drawing']['dxf']==s['dxf'] and v.get('frame') and (not power or v['frame']==s['frame'])
            and a['registration']==registration and _point(v['origin'])
            and type(v['scale']) in (int,float) and 0<v['scale']<1e8
            and type(a['registration'][2]) in (int,float) and _point(a['registration'][1])
            and (not h['mirror'] or _point([mirror,a['registration'][3]]))
            and (not power or 'origin' not in s or s['origin']==v['origin'])
            and all(v[k]==s[k] for k in ('project','floor','building','snapshot') if k in s and k in v)
            and (not h.get('line_scope') or h['line_scope']==h['drawing']['plans'].get(s['layout'])),
            '请确认本户原图、毫米配准及变更，底图更新后请重新定位')
    text(a['reason'])
    mode=a['mode']
    method=a['path']
    via=a.get('via')
    require(mode in ('move','restore','new','copy','exclude','include')
            and (method in ('keep','wall','orthogonal','orthogonal_y','slide','manual','only')
                 if mode in ('move','restore') else method=='only')
            and ('new_id' in a)==(mode=='copy') and (('via' not in a) if method!='manual' else
                type(via) is list and 1<=len(via)<=32 and all(map(_point,via))),
            '请核对设备操作及路径选择')
    uid=a['id']
    prior=h.get('device_edits',{})
    devices={d['uid']:d for d in h['equipment']}
    require(type(uid) is str and len(devices)==len(h['equipment']),'设备身份冲突')
    d=devices.get(uid)
    old=prior.get(uid,{})
    start,target=a['start'],a['target']
    if mode=='new':
        require(power and start is None and 'category' in a,'请在动力图指定新增设备类别')
        original=None
    else:
        require(d or old.get('added'),'本户设备身份不符')
        require(not old or old['sheet']==v['sheet'],'不能将预算位置转移至其他图纸')
        original=_anchor(h,d,v['sheet']) if d else None
        require(_point(start) and start==old.get('to_local_mm',original),'请重新选择当前预算位置')
    if mode in ('new','copy'):
        uid=a.get('new_id',uid)
        require(type(uid) is str and re.fullmatch('[a-f0-9]{32}',uid) and uid not in prior and uid not in devices,
                '新增设备编号已使用')
        original=None
    require(_point(target) and wire_area([start or target,target],h['drawing']['plans'])==s['layout'],
            '请将设备放在当前住户内，不能跨界或落在户界上')
    if mode=='restore':
        require(original and target==original and method=='keep','恢复必须回到已核原图点')
    require(not old.get('excluded') or mode=='include','设备已排除，请先恢复计件状态再调整位置')
    if mode in ('exclude','include'):
        require(target==start and (mode=='include')==bool(old.get('excluded')),'请核对当前预算排除状态')
    category=text(a.get('category',old.get('category') or (d or {}).get('category') or '设备'))
    side=a.get('side',old.get('side') if start==target else None)
    room=a.get('room',old.get('room') if start==target else None)
    rotation=a.get('rotation',old.get('rotation'))
    require(side in (None,'原侧','另一侧','左侧','右侧') and (room is None or text(room))
            and (rotation is None or type(rotation) in (int,float) and -360<=rotation<=360),
            '请核对安装侧、房间及旋转角度')
    walls=list(_walls(v,target))
    if method=='wall':
        require(any(w in walls for w in _walls(v,start)),'未找到同一墙面直段，请选其他路径')
    keys=_keys(d,v['sheet']) if d and original else set()
    links=list(_linked(h,keys,v['sheet']))
    prior_anchor=old.get('linked_local_mm',original) if original else None
    require(method!='manual' or (original and prior_anchor!=target and len(links)==1),
            '人工折点须移动一个已有单线设备，不能忽略折点')
    if original and (method!='only' or prior_anchor==target):
        rule=h.get('mount_rules',{}).get(uid,{})
        active=any(e['kind']=='vertical' and e['device'] in keys for e in h['events'])
        scoped=rule.get('level_sources') or 'top_m' in rule or 'side' in rule
        # A position-only change is not a new approved floor or wall reference.
        area_changed=(old.get('pending') or room and room!=(old.get('room') or d.get('room'))
                      or side and side!='原侧' and side!=old.get('side'))
        if scoped and prior_anchor!=target or (active or scoped) and area_changed:
            require(a.get('levels_confirmed') is True,
                    '移动涉及安装侧或局部标高，请核对新位置适用同一依据，或选择只移设备待核')
    if original and method!='only' and prior_anchor!=target:
        _reroute(h,v,d,a,original,target,keys,links)
        prior_anchor=target
    elif original and old and prior_anchor==target:
        require(method in ('only','keep',old.get('linked_method')),'原位调整不会更改线路，请先移动设备')
        method=old.get('linked_method',old['method'])
    pending=bool(keys and prior_anchor!=target)
    excluded=mode=='exclude' or (mode not in ('include','new','copy') and old.get('excluded',False))
    status=('预算排除 · 原审核及线路保留' if excluded else '人工新增 · 待核未计件' if not original else
            '线路待核 · 原量保留' if pending else '未关联线路 · 待核' if not links else
            '预算位置及线路已同步' if power else '平面几何联动 · 不计量')
    x,y=v['origin']
    record=dict(uid=uid,sheet=v['sheet'],home=h['uid'],category=category,original_local_mm=original,
                to_local_mm=target,linked_local_mm=prior_anchor,registration=registration,
                view_mm=[x+(mirror-target[0] if h['mirror'] else target[0]),y+target[1],None],
                wall=walls[0] if len(walls)==1 else None,room=room,side=side,rotation=rotation,
                pending=pending,status=status,added=not original,excluded=excluded,reason=a['reason'],
                linked_method=old.get('linked_method',old.get('method','only')) if pending else method,
                method=method,source_uid=a['id'] if mode=='copy' else old.get('source_uid'),
                physical_axis=None,installation=None,physical_port=None)
    h.setdefault('device_edits',{})[uid]=record


def guard(h,a):
    if not h.get('device_edits'):return
    ids={a.get('id'),*a.get('ids',[])}
    for r in h['routes']:
        if r['id'] not in ids:continue
        if any(s.get('moved') for s in r['segments']):
            require(a['op'] not in ('restore_line','reshape','split','merge'),
                    '请先将关联设备恢复原位，再调整拓扑或整条恢复')
        if a['op'] in ('note','remove_quantity'):continue
        for d in h['equipment']:
            edit=h['device_edits'].get(d['uid'])
            if edit and (edit['pending'] or edit['excluded']) and r['sheet']==edit['sheet']:
                require(not _keys(d,r['sheet']).intersection(
                    k for seg in r['segments'] for c in seg['contacts'] for k in c),
                    '关联设备已排除或接线待核，请先恢复或同步位置')


def source_line(h,r,seg,sources,changes):
    line=sources.get((r['sheet'],seg['edge']))
    require(changes and h.get('device_edits') and line and line['id']==seg['id']
            and line['local']==seg['original_local_mm'] and line['contacts']==seg['contacts']
            and D(str(line['length']))==D(seg['original_m']),'设备移位与源图线不符')
    return line


def move_sheet(book,homes,title):
    from review_delivery import _sheet, _row
    if not any(h.get('device_edits') for h in homes):return
    ws=_sheet(book,'设备位置调整',title,'户内毫米。预算清单与原审核件数分列，施工位置、实物管轴及接口均待核。',
              '住户 设备类别 原X 原Y 预算X 预算Y 旋转角 安装侧 房间 路径 状态 设备ID 理由',
              {'状态':36,'设备ID':44,'理由':36})
    names=dict(keep='保持折点',wall='沿墙',orthogonal='正交',orthogonal_y='反向正交',
               slide='平移相邻段',manual='人工折点',only='仅位置或清单')
    for h in homes:
        for m in h.get('device_edits',{}).values():
            _row(ws,[h['instance'],m['category'],*(m['original_local_mm'] or [None,None]),*m['to_local_mm'],
                     m['rotation'],m['side'],m['room'],names[m['method']],m['status'],m['uid'],m['reason']])
