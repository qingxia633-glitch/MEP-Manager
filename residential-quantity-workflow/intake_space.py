"""One shape per source event. Preserve CAD and budget origins. See INTAKE-FLOOR.md."""
from decimal import Decimal as D
from math import dist

from project_registration import _matrix, _inverse, _apply, _compose
from socket_budget import require, key_of


def project(point,frame,offset):
    matrix=_matrix(frame)
    local=_apply(_inverse(matrix),list(map(float,point[:2])))
    if offset is not None:
        local[0]=float(offset)-local[0]
    return _apply(matrix,local)


def intervals(length,stations):
    points=['0',*stations,length]
    require(all(D(a).is_finite() and D(b).is_finite() and D(a)<D(b) for a,b in zip(points,points[1:])),
            '分段必须在原路径内部依次递增')
    return [[a,b] for a,b in zip(points,points[1:])]


def enrich(home):
    proof=home['proof']
    desk=home['workbench']
    offset=(home.get('reflection') or {}).get('offset')
    require(home['mirror']==(offset is not None),'镜像缺少独立底图依据')
    paths=desk['budget_paths']
    frame=proof['views']['动力']['frame']
    def transform(xy,view=frame):
        projected=project(xy,view,offset)
        require(dist(project(projected,view,offset),list(map(float,xy[:2])))<=1e-5,'回投坐标不一致')
        return projected
    controls={c['id']:c for c in desk['controls']}
    edits={controls[a['id']]['device']:a for a in home['choice']['edits'] if controls[a['id']]['kind']=='device'}
    heights={c['device']:c['height_m'] for c in controls.values() if c['kind']=='device'}
    originals={e['id']:e for e in home.get('automatic_events',[])}
    devices=[]
    for dev in home['group']['devices']:
        alias=dev.get('aliases',{}).get('动力')
        pos=dev['location']
        handle=alias['native_reference'][-1] if alias else None
        edit=edits.get(handle)
        origin=proof['views']['定位']['frame']
        point=pos[:2]
        if edit:
            # Translation is in power-plan WCS. Transform only the vector, not the INSERT base.
            matrix=_compose(_matrix(origin),_inverse(_matrix(frame)))
            dx,dy=float(edit['dx_mm']),float(edit['dy_mm'])
            point=[v+a*dx+b*dy for v,(a,b,_) in zip(point,matrix,strict=True)]
        devices.append(dict(native=dev['native_reference'],source_mm=pos,view_mm=transform(pos,origin),
                            power_reference=alias['native_reference'] if alias else None,
                            source_height_m=heights.get(handle),
                            budget_height_m=edit['height_m'] if edit else heights.get(handle),
                            budget_mm=point,adjusted_mm=transform(point,origin),budget_change=edit,physical_port=None))
    for p,e in zip(paths,home['events'],strict=True):
        require(p['event']==e['id'],'路径与事件不符')
        xy=p['budget_mm']
        p['view_mm']=[transform(pt) for pt in xy] if xy else None
        if xy and len(xy)>1:
            require(abs(sum(dist(a,b) for a,b in zip(p['view_mm'],p['view_mm'][1:]))-
                        float(p['m'])*1000)<1e-5,'空间路径与预算量不符')
        source=originals.get(e['id'],{})
        p.update(source_from_m=source.get('from_m'),source_to_m=source.get('to_m'),
                 wire_cores=list(e['wire_m']),panel=e['panel'],source_world_mm=e.get('world'),physical_axis=None,physical_port=None,outer_diameter=None,
                 id=key_of([home['instance'],e['id']]),intervals=intervals(p['m'],[]) if xy else [],
                 non_geometric=e['kind']=='allowance',laying=e['laying'],connection=None,
                 signed_m=str(D(e['to_m'])-D(e['from_m'])) if e['kind']=='vertical' else None)
    desk['space']=dict(version='survey-space/1.6A',instance=home['instance'],source=home['source_instance'],
        selection=home['selection'],mirror=home.get('reflection'),project=home['project'],space='ModelSpace',
        levels=proof.get('levels'),slab_soffit_m=None,stage_changes=None,local_finish_m=None,
        room_boundaries=None,physical_port_heights=None,network_reference=home['instance'] if home.get('network') else None,
        registration=proof.get('registration'),devices=devices,physical=None,
        policy='survey-floor/1.6A',rules=[r['id'] for r in desk['rules'] if r['selected']],
        selection_history=home['choice']['edits'],external_knowledge=None,shared_conduit=None)


def sections(home,changes):
    """Measured stations split metadata, not events. Join only at an unoccupied fold."""
    import re
    from wizard_native import EPS
    require(type(changes) is list,'拆分接续记录格式错误')
    paths={p['event']:p for p in home['workbench']['budget_paths'] if p['kind']=='horizontal'}
    power=home['proof'].get('power',{})
    touched=set()
    occupied=set()
    for change in changes:
        require(type(change) is dict and set(change)=={'event','cut','join','reason'}
                and all(type(v) is str for v in change.values()) and 0<len(change['reason'].strip())<=160
                and (change['cut'] or change['join']) and change['event'] in paths
                and change['event'] not in touched,'请核对拆分、接续和依据')
        touched.add(change['event'])
        p=paths[change['event']]
        require(p['status']=='confirmed','请先选择该实画段的审核条件')
        if change['cut']:
            station=change['cut']
            require(re.fullmatch(r'\d{1,6}(?:\.\d{1,6})?',station),'请输入拆分位置（米）')
            p['intervals']=intervals(p['m'],[station])
            remaining=float(station)*1000
            for a,b in zip(p['view_mm'],p['view_mm'][1:]):
                length=dist(a,b)
                if remaining<=length+EPS and length:
                    p['cut_mm']=[u+(v-u)*min(1,remaining/length) for u,v in zip(a,b)]
                    break
                remaining-=length
            require('cut_mm' in p,'拆分位置超出图面路径')
        if change['join']:
            other=next((v for v in paths.values() if v['edge']==change['join']),None)
            require(other and other is not p and other['status']=='confirmed' and
                    all(other[k]==p[k] for k in ('sheet','circuit','pipe','wire','laying')),
                    '接续仅限同一回路同规格的已选实画段')
            pairs=[(i,j) for i in (0,1) for j in (0,1) if all(
                dist(list(map(float,p[key][-i])),list(map(float,other[key][-j])))<=EPS
                for key in ('raw_mm','budget_mm'))]
            require(len(pairs)==1,'接续需要原图及预算路径唯一共点，不得跨留白')
            i,j=pairs[0]
            ends={(p['edge'],i),(other['edge'],j)}
            require(not occupied.intersection(ends) and not any(power[k]['contacts'][n] for k,n in ends),
                    '折点已占用或接有设备')
            point=list(map(float,p['raw_mm'][-i]))
            require(not any(dist(point,pt[:2])<=EPS for k,v in power.items()
                            if k not in (p['edge'],other['edge']) for pt in v.get('world',[])),
                    '多支路折点需要另核')
            p['connection']=dict(end=i,target=other['event'],target_end=j,physical=None)
            occupied.update(ends)
    home['workbench']['space']['section_edits']=changes
