"""Finite native LINE witnesses; exact decimal arithmetic for translation-only INSERTs."""
from collections import Counter
from decimal import Decimal
import re

from native_frame import check, content_hash, decimal_point, geometry
from registration import cross, hull, intersect_convex

D = Decimal


def dec(p):
    return tuple(D(str(x)) for x in p)


def strings(p):
    return [str(x) for x in p]


def read_lines(members, chain, offsets, bases):
    translated = all(t['rotation']==0 and t['scale']==[1,1,1] for t in chain)
    shifts = [(decimal_point(p),decimal_point(b)) for p,b in zip(offsets,bases)]
    result = {}
    for h, record in members.items():
        record = record.split('Entity_END')[0]
        if geometry._field(record,'DXF_Type') != 'LINE':
            continue
        check(geometry._field(record,'DXF:0')=='LINE' and geometry._field(record,'DXF:5')==h,
              'line_identity_mismatch')
        raw = []
        for code in ('10','11'):
            values = re.findall(r'^DXF:'+code+r'=([^\r\n]+)\r?$',record,re.M)
            check(len(values)==1,'missing_or_ambiguous_line_endpoint')
            raw.append(values[0])
        points = tuple(map(decimal_point,raw))
        if translated:
            world = [tuple(x+sum(p[i]-b[i] for p,b in shifts) for i,x in enumerate(pt)) for pt in points]
        else:
            world = [dec(geometry._transform(list(map(float,pt)),chain)) for pt in points]
        result[h] = dict(raw=raw,local=points,wcs=world,
                         precision='native_decimal' if translated else 'native_local_and_binary_WCS')
    return result


def vector(a,b):
    return tuple(y-x for x,y in zip(a,b))


def intersection(first, second):
    """One finite intersection; reject an extension, collinearity and parallelism."""
    a,b = first
    c,d = second
    u,v = vector(a,b),vector(c,d)
    den = u[0]*v[1]-u[1]*v[0]
    check(den != 0, 'parallel_or_coincident_axes')
    w = vector(a,c)
    t = (w[0]*v[1]-w[1]*v[0])/den
    s = (w[0]*u[1]-w[1]*u[0])/den
    check(0<=t<=1 and 0<=s<=1,'outside_finite_axes')
    return tuple(x+t*y for x,y in zip(a,u)), (t,s)


def witness(frame, handle):
    line = frame.lines[handle]
    points = line['wcs']
    check(points[0][2]==points[1][2] and points[0][:2]!=points[1][:2], 'nonplanar_or_zero_axis')
    identity = dict(frame=frame.identity,handle=handle,entity_type='LINE')
    return dict(identity=identity,raw_local_endpoints=line['raw'],wcs_endpoints=list(map(strings,points)),
                direction=strings(vector(*points)),precision=line['precision'],
                axis_name=None,axis_name_status='unresolved',geometry_source=frame.provenance['instance_chain'][-1])


def line_pairs(frames, selections):
    groups = {}; rows = []; audit = []
    used = [set(),set()]
    counts = [Counter(tuple(sorted(p[:2] for p in l['local'])) for l in f.lines.values()) for f in frames]
    for group in ('controls','checks'):
        choices = selections[group]
        check(isinstance(choices,list) and (len(choices)==2 if group=='controls' else len(choices)>=2),
              'invalid_axis_group_size')
        for pair in sorted(choices,key=lambda item:item['source']):
            check(set(pair)=={'source','target'}, 'whole_native_lines_required')
            evidence = {}
            for i, side in enumerate(('source','target')):
                h = pair[side]
                check(h not in used[i], 'underlying_axis_reused')
                used[i].add(h)
                line = frames[i].lines[h]
                check(counts[i][tuple(sorted(p[:2] for p in line['local']))]==1, 'duplicate_axis_geometry')
                evidence[side] = witness(frames[i],h)
            s,t = pair['source'],pair['target']
            check(frames[0].lines[s]['local']==frames[1].lines[t]['local'], 'ordered_axis_signature_mismatch')
            groups[s] = (group,t)
            audit.append(dict(group=group,**evidence))
            for j in (0,1):
                rows.append(dict(group=group,**{side:dict(handle=pair[side], endpoint=j,
                    xy=list(map(float,ev['wcs_endpoints'][j][:2]))) for side,ev in evidence.items()}))
    labels = selections.get('source_label_refs',{})
    check(set(labels)<=used[0], 'foreign_axis_label_subject')
    names = {}
    for record in audit:
        w = record['source']
        refs = labels.get(w['identity']['handle'],[])
        check(isinstance(refs,list) and len(refs)==len(set(refs)), 'invalid_axis_text_refs')
        if refs:
            raw = {h:frames[0].axis_texts[h] for h in sorted(refs)}
            check(all(isinstance(v,str) and v.strip() for v in raw.values()), 'missing_axis_text')
            w['axis_name_source'] = dict(reviewed_candidate_texts=raw,parent_path=frames[0].identity['instance_path'])
            values = set(raw.values())
            w['axis_name_status'] = 'candidate' if len(values)==1 else 'ambiguous'
            if len(values)==1:
                w['axis_name'] = next(iter(values))
                names.setdefault(w['axis_name'],[]).append(w)
    for same_name in names.values():
        if len(same_name)>1:
            for w in same_name:
                w['axis_name_status'] = 'ambiguous'
    cell = selections['cell']
    check(isinstance(cell,list) and len(cell)==len(set(cell))==4, 'four_distinct_boundary_lines_required')
    controls = {k for k,v in groups.items() if v[0]=='controls'}
    deps = list(zip(cell,cell[1:]+cell[:1]))
    check(any(set(d)==controls for d in deps), 'adjacent_fit_axes_required')
    check(all(h in groups for h in cell), 'unchecked_cell_boundary')
    polygons, corners = [], []
    for i,frame in enumerate(frames):
        polygon, vertices = [], []
        for d in deps:
            hs = sorted(d if i==0 else [groups[h][1] for h in d])
            identities = [dict(frame_id=content_hash(frame.identity),handle=h,entity_type='LINE') for h in hs]
            segments = [[p[:2] for p in frame.lines[h]['wcs']] for h in hs]
            z = {p[2] for h in hs for p in frame.lines[h]['wcs']}
            check(len(z)==1, 'different_axis_elevations')
            point, params = intersection(*segments)
            polygon.append(point)
            vertices.append(dict(id=content_hash(['finite_axis_intersection',identities]),
                kind='derived_finite_intersection',parents=identities,parent_wcs=[[strings(p) for p in seg] for seg in segments],
                calculation='a+t*(b-a) = c+s*(d-c)',parameters=strings(params),wcs_xy=strings(point),
                unit=frame.identity['unit'],precision=[frame.lines[h]['precision'] for h in hs],
                fit_axis_count=len(set(d)&controls)))
        turns = [cross(polygon[k-2],polygon[k-1],polygon[k]) for k in range(4)]
        check(all(v>0 for v in turns) or all(v<0 for v in turns), 'invalid_or_folded_axis_cell')
        polygons.append(hull(polygon))
        corners.append(vertices)
    return rows, audit, polygons, corners


def transform(matrix,point):
    return tuple(sum(k*v for k,v in zip(row,(*point,D(1)))) for row in matrix[:2])


def axis_domain(forward, audit, polygons, box, tolerance):
    matrix=[list(dec(row)) for row in forward]
    # Preserve the centered fit: recompute its translation from the controls
    # at native precision. No holdout can influence the transform.
    anchors = [(dec(p[:2]),dec(q[:2])) for row in audit if row['group']=='controls'
               for p,q in zip(row['source']['wcs_endpoints'],row['target']['wcs_endpoints'])]
    for i in (0,1):
        matrix[i][2] = sum(q[i]-sum(matrix[i][j]*p[j] for j in (0,1))
                           for p,q in anchors)/len(anchors)
    residuals = {}
    for row in audit:
        errors=[]
        for s,t in zip(row['source']['wcs_endpoints'],row['target']['wcs_endpoints']):
            pred=transform(matrix,dec(s[:2]))
            errors.append(sum((x-y)**2 for x,y in zip(pred,dec(t[:2]))).sqrt())
        src_direction = vector(*(dec(p[:2]) for p in row['source']['wcs_endpoints']))
        dst_direction = vector(*(dec(p[:2]) for p in row['target']['wcs_endpoints']))
        projected_direction = [sum(matrix[i][j]*src_direction[j] for j in (0,1)) for i in (0,1)]
        check(sum(a*b for a,b in zip(projected_direction,dst_direction))>0,'axis_direction_mismatch')
        largest=max(errors)
        check(largest<=D(str(tolerance)), 'native_axis_residual_exceeded:'+row['group'])
        row['endpoint_residuals']=strings(errors)
        residuals[row['group']]=max(residuals.get(row['group'],D(0)),largest)
    (a,mb,x),(b,aa,y)=matrix[:2]
    n=a*aa-b*mb
    check(n>0,'nonpositive_axis_transform')
    inv=[[aa/n,-mb/n,(mb*y-aa*x)/n],[-b/n,a/n,(b*x-a*y)/n],[0,0,1]]
    l,bottom,r,t=dec(box)
    bounded=intersect_convex([(l,bottom),(r,bottom),(r,t),(l,t)],polygons[0])
    both=hull(intersect_convex(bounded,[transform(inv,p) for p in polygons[1]]))
    return matrix,inv,both,residuals


def interval(points, polygon):
    a,b=points[0],points[-1]
    lo,hi=D(0),D(1)
    for p,q in zip(polygon,polygon[1:]+polygon[:1]):
        x,y=cross(p,q,a),cross(p,q,b)
        if max(x,y)<0:
            return None
        if x<0:
            lo=max(lo,x/(x-y))
        if y<0:
            hi=min(hi,x/(x-y))
    return [lo,hi] if lo<=hi else None
