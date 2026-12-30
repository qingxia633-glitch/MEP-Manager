"""Plan-only diagnostics, never edges. Units and evidence in CIRCUIT-GRAPH.md."""
from collections import defaultdict
from itertools import combinations, pairwise
from math import dist

from editor_topology import EPS
from review_cad import _cross, _delta, _distance


def _intersection(a, b, c, d):
    """Return a local witness, including both bounds of a positive overlap."""
    length, other = dist(a,b), dist(c,d)
    if min(length,other) <= EPS:
        return
    u,v = _delta(a,b),_delta(c,d)
    w = _delta(a,c)
    den = _cross(u,v)
    if abs(den) <= EPS*min(length,other):
        if abs(_cross(u,w)) > EPS*length:
            return
        axis = int(abs(u[1]) > abs(u[0]))
        start,stop = sorted((p[axis]-a[axis])/u[axis] for p in (c,d))
        lo,hi = max(0,start),min(1,stop)
        if (lo-hi)*length > EPS:
            return
        p,q = [[x+t*y for x,y in zip(a,u)] for t in (lo,hi)]
        if dist(p,q)<=EPS:
            return '端点相接',p,None
        full = abs(start)*length<=EPS and abs(stop-1)*length<=EPS
        return ('完全重叠' if full else '部分重叠'),p,q
    t,s = _cross(w,v)/den, _cross(w,u)/den
    if min(t,1-t)*length < -EPS or min(s,1-s)*other < -EPS:
        return
    n = int(min(t,1-t)*length<=EPS)+int(min(s,1-s)*other<=EPS)
    return ('十字交叉','T形接触','端点相接')[n], [x+t*y for x,y in zip(a,u)], None


def inspect_plan(v, layout, mapping, measured, relate, issue):
    """Compare the acquired drawing inventory to the budget, including unlisted lines."""
    sheet = v['sheet']
    lines, spans = {}, []
    for line in v['lines']:
        edge, path = line['edge'],line['local']
        ids = sorted(mapping.get((sheet,edge),()))
        area = line.get('branch_area') or line.get('area')
        if area!=layout:
            if ids or line.get('area')==layout:
                issue('跨户边界','同一线路的图示范围与所选住户不一致','在整层图复核户界和接入位置',
                      ids,sheet=sheet,point=path[0],source=edge)
            continue
        lines[edge] = line
        if not ids:
            issue('未识别线路','原图线路没有对应核量区间','核对图层、户界和用途，再决定补线或排除',
                  [],sheet=sheet,point=path[0],source=edge)
        if not line.get('usable') or line.get('curved'):
            issue('图形需复核','图线存在曲线、闭合或采集限制','在原图核对完整弧段、图层和边界',
                  ids,sheet=sheet,point=path[0],source=edge)
            continue
        spans.extend((edge,i,a,b,ids) for i,(a,b) in enumerate(pairwise(path)))
    for g in v['gaps']:
        a,b = g['edges']
        if a not in lines or b not in lines:
            continue
        ids = sorted(set(mapping[sheet,a]) | set(mapping[sheet,b]))
        p = lines[a]['local'][-g['ends'][0]] if g.get('ends') else None
        kind = '交叉留白' if g.get('cross') else '共线断口'
        confirmed = g['status']=='confirmed' and len(ids)==1
        relate(kind,ids,sheet,p,'图示已联选' if confirmed else '候选',edges=[a,b],
               cross=g.get('cross'),length_m=str(g['length']))
        if not confirmed or (sheet,frozenset((a,b))) not in measured:
            issue(kind,'图上两端分离，尚未核实计量','核对避让或断开，横穿线路单独处理',
                  ids,sheet=sheet,point=p,source=[a,b])
    for (edge,i,a,b,ids),(other,j,c,d,peers) in combinations(spans,2):
        if (max(min(a[0],b[0]),min(c[0],d[0])) > min(max(a[0],b[0]),max(c[0],d[0]))+EPS or
            max(min(a[1],b[1]),min(c[1],d[1])) > min(max(a[1],b[1]),max(c[1],d[1]))+EPS):
            continue
        hit = _intersection(a,b,c,d)
        if not hit:
            continue
        kind,p,q = hit
        if edge==other and j==i+1 and not q:
            continue
        both = sorted(set(ids+peers))
        relate(kind,both,sheet,p,'图形',edges=[edge,other],parts=[i,j],stop=q)
        if q:
            issue('共管冲突','图线重叠，尚无共管或独管结论','核实重叠区间的管数和各回路芯数',
                  both,sheet=sheet,point=p,source=[edge,other])
        elif kind=='T形接触' and len(both)>1:
            issue('分支待核','端点落在另一图线中间','在原图复核是否分线，未自动接通',
                  both,sheet=sheet,point=p,source=[edge,other])
    for d in v.get('devices',[]):
        if d.get('area')!=layout:
            continue
        p = d['local'][:2]
        for edge,i,a,b,ids in spans:
            if min(dist(p,a),dist(p,b))>EPS and _distance(p,a,b)<=EPS:
                relate('穿越设备',ids,sheet,p,'图形',symbol=d['id'],edges=[edge])
                issue('穿越设备','线路经过设备插入点，未见该处端点','核对是否引出分支或仅为穿越',
                      ids,sheet=sheet,point=p,source=[d['id'],edge])
