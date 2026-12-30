"""Derived review geometry, never an installation model. See REVIEW-MODEL-V14.md."""
from collections import defaultdict
from decimal import Decimal as D
from itertools import pairwise
from math import dist, isfinite

from socket_budget import key_of, require
from editor_levels import vertical_part, installation


def method_summary(values):
    values=set(values)
    return next(iter(values)) if len(values)==1 else '分段敷设，查看明细' if values else '待核'


def path_method(event,sheet,legs,original):
    edit=(event.get('basis') or {}).get('edit') or {}
    binding=event.get('terminal_binding')
    return (edit.get('method') or (binding[-1] if binding else None) or
            method_summary(original.get((sheet,s.get('source_edge',s['edge']))) or '待核' for s in legs))


def _station(seg, value):
    """Locate a signed rise by distance along the current (possibly cut) polyline."""
    require(D(0)<D(value)<=D(seg['m']),'独立高差超出区间')
    remaining=float(value)*1000
    for a,b in pairwise(seg['local']):
        length=dist(a,b)
        if remaining<=length+1e-7 and length:
            t=min(remaining/length,1)
            return [x+(y-x)*t for x,y in zip(a,b)]
        remaining-=length
    raise ValueError('高差位置与本段坐标不一致')


def _coords(xy,z=None):
    require(len(xy)==2 and all(type(x) in (int,float) and isfinite(x) for x in xy),'位置不是有效毫米坐标')
    if z is None:
        return [*xy,None]
    require(type(z) is str and D(z).is_finite(),'标高资料不完整')
    return [*xy,float(D(z)*1000)]


def _view_points(points, view, mirror):
    if points is None or not view or not view.get('origin'):
        return None
    if mirror and not view.get('mirror'):
        return None
    x,y=view['origin']
    return [[x+(view['mirror']['offset']-u if mirror else u),y+v,z] for u,v,z in points]


def _points(h,e,row,seg,parts):
    if e['kind']=='horizontal':
        return [_coords(pt) for pt in seg['local']]
    if e['kind']=='gap':
        # The export gate has already checked continuity, source identity and crossing.
        a,b=parts
        pairs=[(x,y) for x in (a['local'][0],a['local'][-1]) for y in (b['local'][0],b['local'][-1])]
        d=min(dist(*p) for p in pairs)
        matches=[p for p in pairs if abs(dist(*p)-d)<1e-7]
        if len(matches)==1 and abs(d-1000*float(row['m']))<1e-5:
            return [_coords(pt) for pt in matches[0]]
    if row['kind'] in ('竖向','高差'):
        p=vertical_part(h,e,row)
        if e['kind']=='vertical' and seg and p['end'] in (0,1):
            point=seg['local'][-p['end']]
        elif seg and e.get('station_m') is not None:
            point=_station(seg,e['station_m'])
        else:
            return None
        return [_coords(point,p[k]) for k in ('start_m','stop_m')]


def model(h):
    """Project a validated home into one read-only, event-addressable snapshot."""
    views={v['sheet']:v for v in h['drawing']['views']}
    devices=[]
    for d in h['equipment']:
        point=d.get('point')
        xyz=_coords(point) if point is not None else None
        world=_view_points([xyz] if xyz else None,views.get(d['sheet']),h['mirror'])
        placement=d.get('budget_placement')
        if placement:
            from_xy,to_xy=(_coords(placement[k]) for k in ('from_local_mm','to_local_mm'))
            points=_view_points([from_xy,to_xy],views.get(placement['sheet']),h['mirror'])
            require(points and (placement.get('reason') or placement.get('basis')),'设备试摆缺少定位变换或原因')
            placement=dict(placement,from_view_mm=points[0],view_mm=points[1],measured=False)
        devices.append(dict(id=d['id'],sheet=d['sheet'],uid=d.get('uid'),room=d.get('room'),
                            native=d.get('reference'),xyz_mm=xyz,view_mm=world[0] if world else None,
                            mount=d.get('mount'),budget_placement=placement,installation=installation(h,d),
                            mount_rule=h.get('mount_rules',{}).get(d.get('uid')),
                            physical_port=None,wall_direction=None))
    original=h.get('prior',h)
    methods={(r['sheet'],edge):r.get('method') for r in original['routes'] for edge in r['edges']}
    segments=[]
    lookup={}
    for r in h['routes']:
        for seg in r['segments']:
            points=[_coords(p) for p in seg['local']]
            world=_view_points(points,views.get(r['sheet']),h['mirror'])
            sid=seg.get('interval_id') or seg.get('id') or key_of([h['uid'],r['id'],seg['edge']])
            lookup[r['id'],seg['edge']]=seg,sid
            segments.append(dict(id=sid,route=r['id'],sheet=r['sheet'],edge=seg['edge'],
                source=None if r.get('drawn') else seg.get('id'),parent=r.get('parent_route'),
                origin=seg.get('split_origin') or seg.get('group'),xyz_mm=points,view_mm=world,
                m=seg['m'],drawn=bool(r.get('drawn'))))
    grouped=defaultdict(list)
    for m in h['materials']:
        grouped[m['event']].append(m)
    paths=[]
    for e in h['events']:
        rows=grouped[e['id']]
        m=rows[0]
        rid=m['route']
        require(all(x['route']==rid and x['kind']==m['kind'] for x in rows),'同一事件的分项或线路不一致')
        design=e.get('design') or {}
        basis=e.get('basis') or {}
        parts=basis['observed']['parts'] if e['kind']=='gap' else [e['edge']]
        pair=[lookup[rid,k] for k in parts] if rid else []
        legs=[v for v,k in pair]
        seg=legs[0] if legs else None
        points=_points(h,e,m,seg,legs)
        method=path_method(e,m['sheet'],legs,methods)
        signed=design.get('signed_m')
        vertical=vertical_part(h,e,m) if m['kind'] in ('竖向','高差') else None
        if vertical:
            signed=vertical['signed_m']
        paths.append(dict(id=h['event_instances'][e['id']],event=e['id'],route=rid,edge=e['edge'],
            sheet=m['sheet'],segments=[k for v,k in pair],device=e['device'],end=design.get('end'),
            port=e.get('power_port'),circuit=e['circuit'],kind=m['kind'],station_m=e.get('station_m'),
            installation=e.get('installation'),vertical_basis=vertical,m=design.get('m'),signed_m=signed,method=method,xyz_mm=points,
            view_mm=_view_points(points,views.get(m['sheet']),h['mirror']),
            source='人工调整' if e.get('manual') else '原核量依据',parent=basis.get('prior_event'),
            physical_axis=None,physical_port=None,outer_diameter=None))
    return dict(version='budget-space-v1.4',uid=h['uid'],revision=h.get('revision_id'),mirror=h['mirror'],
        levels=h.get('levels'),scope=h['scope'],coordinates='xyz_mm 为图幅局部 XY 与已知预算标高，view_mm 为图幅回投含镜像。未知值为空。',
        device_edits=h.get('device_edits',{}),floor_to_building=None,segments=segments,budget_paths=paths,devices=devices)
