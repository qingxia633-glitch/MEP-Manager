"""Standalone, read-only budget-paths-v1.5 projection. See CIRCUIT-GRAPH.md."""
from collections import Counter,defaultdict
from math import dist

from circuit_graph import analyze
from review_routes import identity
from socket_budget import require


def _frame(v, mirror):
    matrix = None
    origin = v.get('origin')
    if origin and (not mirror or v.get('mirror')):
        x,y = origin
        if mirror:
            x += v['mirror']['offset']
        matrix = [[-1 if mirror else 1,0,x],[0,1,y],[0,0,1]]
    return dict(sheet=v['sheet'],frame=v['frame'],kind=v.get('kind'),title=v.get('title'),
                origin=origin,mirror=v.get('mirror'),scale=v.get('scale'),local_to_view_mm=matrix,
                snapshot=v.get('snapshot'),dxf=v.get('dxf'))


def _project(h,record):
    model = record['model']
    views = h['drawing']['views']
    frames = [_frame(v,h['mirror']) for v in views]
    transforms = {f['sheet']:f['local_to_view_mm'] for f in frames}
    for segment in model['segments']:
        matrix = transforms.get(segment['sheet'])
        if matrix:
            for p,q in zip(segment['xyz_mm'],segment['view_mm'],strict=True):
                target = [row[0]*p[0]+row[1]*p[1]+row[2] for row in matrix[:2]]
                require(dist(target,q[:2])<=1e-6,'预算路径与图幅坐标不一致')
    groups = defaultdict(list)
    for m in h['materials']:
        groups[m['event']].append(m)
    paths = []
    for p in model['budget_paths']:
        materials = groups.pop(p['event'])
        def counts(unit):
            return dict(Counter(m['spec'] for m in materials if m['unit']==unit))
        paths.append(dict(p,pipes=counts('管米'),wires=counts('单线米'),
                          cores=[m['core'] for m in materials if m['unit']=='单线米']))
    require(not groups,'三维预算路径缺少材料事件')
    scope = h['scope']
    levels = model.get('levels') or {}
    graph = analyze(h)
    rooms = [dict(room,sheet=v['sheet']) for v in views for room in v.get('rooms',[])
             if room.get('area')==scope['layout']]
    devices = {d['uid']:d for d in model['devices']}
    symbols = [dict(id=d['id'],uid=d.get('uid'),sheet=d['sheet'],name=d.get('name'),
                    category=d.get('category'),aliases=d.get('aliases'),projections=d.get('projections'),
                    model=devices.get(d.get('uid'))) for d in h['equipment']]
    return dict(model,version='budget-home-v1.5',instance=h['instance'],rooms=rooms,frames=frames,
        mirror_of=identity(scope,False) if h['mirror'] else None,aggregate=False,
        project=scope['project'],building=scope['building'],floor=scope['floor'],
        datum=dict(slab_top_m=levels.get('slab_m'),slab_bottom_m=levels.get('slab_bottom_m'),
                   finish_m=levels.get('finish_m'),local_regions=levels.get('regions')),
        network=graph,shared_candidates=[r for r in graph['relations'] if r['kind'] in ('完全重叠','部分重叠')],
        symbols=symbols,budget_paths=paths,source_paths=record['source_paths'],
        totals=h['totals'],materials=h['materials'],events=h['events'],edits=record['edits'],log=record['log'],
        circuits=h['circuits'],physical_axis=None,physical_port=None,bend_radius=None,outer_diameter=None,
        installed=None,formal=None,procurement=None,actual_panel_allowance=None,formal_coverage=None)


def snapshot(homes,info):
    """Called inside review_delivery.export, after ledger validation and the 2D rebuild."""
    return dict(version='budget-paths-v1.5',units=dict(xyz='mm',length='m',level='m'),
        reference='局部 XY 经齐次矩阵回投图幅，Z 仅采用已知预算标高。原图 Z、设备插入点不表示实际管轴或接口。',
        basis='仅核量。各户材料按事件分行，镜像单列。图示关系、共管候选及未定位区间不得补算。',
        homes=[_project(h,r) for h,r in zip(homes,info['homes'],strict=True)],
        formal=None,installed=None,procurement=None,actual_panel_allowance=None,formal_coverage=None)
