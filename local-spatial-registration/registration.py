"""Bounded XY registration of two reviewed, snapshot-qualified native frames."""
from collections import Counter
from copy import deepcopy
from decimal import localcontext
import math
import json

from native_frame import relation, checked_bytes, content_hash


def require(condition, message):
    if not condition:
        raise ValueError(message)


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def hull(points):
    ordered = sorted(set(map(tuple, points)))
    def chain(seq):
        result = []
        for p in seq:
            while len(result) >= 2 and cross(result[-2], result[-1], p) <= 0:
                result.pop()
            result.append(p)
        return result
    outline = chain(ordered)[:-1] + chain(reversed(ordered))[:-1]
    require(len(outline) >= 3, 'noncollinear_points_required')
    return outline


def encloses(poly, p):
    return all(cross(a, b, p) >= 0 for a, b in zip(poly, poly[1:]+poly[:1]))


def intersect_convex(subject, boundary):
    """Clip an ordered convex polygon against oriented half planes."""
    for a, b in zip(boundary, boundary[1:] + boundary[:1]):
        if not subject:
            break
        output = []
        for p, q in zip(subject, subject[1:] + subject[:1]):
            left, right = cross(a,b,p), cross(a,b,q)
            if (left < 0 < right) or (right < 0 < left):
                t = left / (left - right)
                output.append([p[i] + t*(q[i]-p[i]) for i in (0,1)])
            if right >= 0:
                output.append(q)
        subject = output
    return subject


def apply(matrix, p):
    return [math.fsum((row[0]*p[0], row[1]*p[1], row[2])) for row in matrix[:2]]


def measured_pairs(frames, selections):
    """Select each feature once; a second vertex on a training feature is not a holdout."""
    rows = []
    seen = [set(), set()]
    counts = [Counter(f['signature'] for f in frame.features.values()) for frame in frames]
    for group in ('controls', 'checks'):
        start = len(rows)
        ordered = sorted(selections[group], key=lambda item: (item['source'],item['target'],item['vertex_index']))
        for choice in ordered:
            idx = choice['vertex_index']
            require(type(idx) is int and idx >= 0, 'invalid_vertex')
            pair = {}
            for i, side in enumerate(('source', 'target')):
                h = choice[side]
                feat = frames[i].features[h]
                sig = feat['signature']
                require(counts[i][sig] == 1, 'ambiguous_feature_signature')
                require(h not in seen[i], 'feature_reused')
                seen[i].add(h)
                require(idx < len(feat['wcs']), 'missing_native_vertex')
                xy = feat['wcs'][idx][:2]
                require(len(xy) == 2 and all(map(finite, xy)), 'invalid_coordinate')
                pair[side] = dict(handle=h, vertex_index=idx, xy=xy,
                                  raw_dxf10=feat['raw_vertices'][idx],
                                  local=feat['local'][idx], signature=sig)
            require(pair['source']['signature'] == pair['target']['signature'], 'feature_mismatch')
            rows.append(dict(group=group, **pair))
        group_rows = rows[start:]
        require(len(group_rows) >= 3, 'three_distinct_features_per_group_required')
        x = [r['source']['xy'] for r in group_rows]
        y = [r['target']['xy'] for r in group_rows]
        for pts in (x, y):
            require(len(set(map(tuple, pts))) == len(pts), 'repeated_coordinate')
            hull(pts)
        # Test handedness on a well-spread labelled triangle in each group.
        j = max(range(1,len(x)), key=lambda k: math.dist(x[0], x[k]))
        k = max(range(len(x)), key=lambda k: abs(cross(x[0], x[j], x[k])))
        require(cross(x[0], x[j], x[k])*cross(y[0], y[j], y[k]) > 0, 'reflected_or_degenerate')
    for side in ('source','target'):
        require(len({tuple(r[side]['xy']) for r in rows}) == len(rows), 'holdout_coordinate_reused')
    return rows


def fit(rows, scale):
    # Centre offsets about the first native vertex before summing large WCS values.
    x = [r['source']['xy'] for r in rows]
    y = [r['target']['xy'] for r in rows]
    def centered(points):
        offsets = [[v-p for v,p in zip(pt,points[0])] for pt in points]
        avg = [math.fsum(c)/len(points) for c in zip(*offsets)]
        return [[v-a for v,a in zip(pt,avg)] for pt in offsets], avg
    u, mx = centered(x)
    v, my = centered(y)
    dot = math.fsum(p[0]*q[0]+p[1]*q[1] for p,q in zip(u,v))
    wedge = math.fsum(p[0]*q[1]-p[1]*q[0] for p,q in zip(u,v))
    magnitude = math.hypot(dot, wedge)
    require(math.isfinite(magnitude) and magnitude > 0, 'undetermined_rotation')
    a, b = scale*(dot/magnitude), scale*(wedge/magnitude)
    tx = math.fsum([y[0][0], -a*x[0][0], b*x[0][1], my[0], -a*mx[0], b*mx[1]])
    ty = math.fsum([y[0][1], -b*x[0][0], -a*x[0][1], my[1], -b*mx[0], -a*mx[1]])
    n = a*a+b*b
    require(finite(n) and n > 0, 'singular_scale')
    inv = [[a/n,b/n,(-a*tx-b*ty)/n],[-b/n,a/n,(b*tx-a*ty)/n],[0,0,1]]
    return [[a,-b,tx],[b,a,ty],[0,0,1]], inv, math.atan2(b,a)


class Registration:
    def __init__(self, source, target, selections, policy, *, axis_lines=False):
        self.frames = (source, target)
        require(source.identity['project_id'] == target.identity['project_id'], 'different_project')
        location = ('drawing_instance_id','instance_path','space')
        require(any(source.identity[k]!=target.identity[k] for k in location), 'same_frame')
        scale, tol = policy['scale'], policy['max_residual_target_units']
        require(finite(scale) and scale > 0 and finite(tol) and tol >= 0, 'invalid_scale_or_tolerance')
        require(isinstance(policy['basis'],str) and policy['basis'].strip(), 'scale_or_precision_basis_missing')
        if policy['unit_relation'] == 'same_native_units':
            require(scale == 1, 'rigid_requires_unit_scale')
        else:
            require(policy['unit_relation'] == 'approved_scale' and
                    all(f.identity['unit_status']=='approved' for f in self.frames) and
                    isinstance(policy.get('scale_approval'),dict),
                    'unresolved_scale_or_units')
            record = json.loads(checked_bytes(policy['scale_approval']))
            require(record['status']=='approved_for_xy' and finite(record['target_units_per_source_unit'])
                    and record['target_units_per_source_unit']==scale
                    and record['project_id']==source.identity['project_id']
                    and record['reviewed_frame_ids']==[content_hash(f.identity) for f in self.frames],
                    'scale_record_scope_mismatch')
        box = policy['source_window']
        require(all(f.identity['unit_status'] in ('native_only','approved') for f in self.frames),
                'unresolved_units')
        if scale == 1 and all(f.identity['unit_status']=='approved' for f in self.frames):
            require(source.identity['unit']==target.identity['unit'], 'different_approved_units')
        require(len(box)==4 and all(map(finite,box)) and box[0]<box[2] and box[1]<box[3], 'invalid_local_window')
        self.window = tuple(box)
        self.axis_lines = axis_lines
        if axis_lines:
            from axis_lines import line_pairs, axis_domain, strings, transform, dec, D
            with localcontext() as ctx:
                ctx.prec = 60
                rows, lines, polygons, corners = line_pairs(self.frames, selections)
        else:
            rows = measured_pairs(self.frames, selections)
        self.forward, self.inverse, angle = fit([r for r in rows if r['group']=='controls'], scale)
        for r in rows:
            p, q = r['source']['xy'], r['target']['xy']
            r['projected_target_xy'] = apply(self.forward,p)
            r['residual_target_units'] = math.dist(r['projected_target_xy'],q)
            require(r['residual_target_units'] <= tol, 'residual_exceeded:'+r['group'])
        if axis_lines:
            with localcontext() as ctx:
                ctx.prec = 60
                fw,bw,domain,residuals = axis_domain(self.forward, lines, polygons, box, tol)
                for source_corner,target_corner in zip(*corners):
                    projected = transform(fw,dec(source_corner['wcs_xy']))
                    residual = sum((x-y)**2 for x,y in zip(projected,dec(target_corner['wcs_xy']))).sqrt()
                    require(residual<=D(str(tol)), 'finite_corner_residual_exceeded')
                    source_corner['target_corner_id'] = target_corner['id']
                    source_corner['residual_target_units'] = str(residual)
                self.axis_matrices = (fw,bw)
                self.forward, self.inverse = ([list(map(float,row)) for row in matrix] for matrix in (fw,bw))
                self.axis_domains = (domain,[transform(fw,p) for p in domain])
            self.hulls = [[list(map(float,p)) for p in pg] for pg in polygons]
            effective = [list(map(float,p)) for p in domain]
        else:
            self.hulls = [hull([r[k]['xy'] for r in rows]) for k in ('source','target')]
            left,bottom,right,top = box
            effective = intersect_convex([[left,bottom],[right,bottom],[right,top],[left,top]],self.hulls[0])
            effective = intersect_convex(effective,[apply(self.inverse,p) for p in self.hulls[1]])
            require(len(set(map(tuple,effective)))>=3, 'empty_verified_window')
            effective = hull(effective)
        self._report = dict(LocalCrossDisciplineRegistrationVersion=1, direction='source_WCS_XY_to_target_WCS_XY',
                            source=source.identity, target=target.identity, policy=deepcopy(policy),
                            source_provenance=source.provenance,target_provenance=target.provenance,
                            forward=self.forward, inverse=self.inverse, rotation_radians=angle, scale=scale,
                            translation=[row[2] for row in self.forward[:2]], witnesses=rows,
                            model='rigid_xy' if scale==1 else 'fixed_scale_similarity_xy',
                            max_holdout_residual=max(r['residual_target_units'] for r in rows if r['group']=='checks'),
                            max_residual_target_units=max(r['residual_target_units'] for r in rows),
                            coverage=dict(source_window=box, source_hull=self.hulls[0],target_hull=self.hulls[1],
                                          effective_source_polygon=effective,
                                          effective_target_polygon=[apply(self.forward,p) for p in effective],
                                          operation='intersection_in_corresponding_frames'),
                            geometric_correspondence='supported', local_registration='supported_within_coverage',
                            floor_identity='unresolved',sheet_identity='unresolved',drawing_release_applicability='unknown',
                            engineering_applicability='unresolved',quantity_eligibility='blocked')

        if axis_lines:
            self._report.update(NativeAxisLineRegistrationVersion=1,witness_kind='native_axis_lines',
                witnesses=lines,control_line_count=len(selections['controls']),holdout_line_count=len(selections['checks']),
                corners=dict(source=corners[0],target=corners[1]),forward_decimal=list(map(strings,fw)),
                inverse_decimal=list(map(strings,bw)),native_max_residuals={k:str(v) for k,v in residuals.items()})
            self._report['coverage'].update(operation='intersection_of_finite_cells_and_reviewed_window',
                source_decimal=list(map(strings,self.axis_domains[0])),target_decimal=list(map(strings,self.axis_domains[1])))

    def report(self):
        return deepcopy(self._report)

    def project(self, side, frame_identity, endpoints):
        """Project verified native endpoint refs; no caller-supplied coordinate or matrix."""
        require(side in ('source','target'), 'invalid_direction')
        i = int(side=='target')
        frame = self.frames[i]
        require(frame_identity == frame.identity, 'frame_identity_mismatch')
        require(isinstance(endpoints,list) and len(endpoints) in (1,2), 'one_or_two_native_endpoints_required')
        fw,bw = (self.inverse,self.forward) if i else (self.forward,self.inverse)
        ends = []
        for ref in endpoints:
            xy = frame.endpoint(ref)
            projected = apply(fw,xy)
            require(all(map(finite, projected)), 'invalid_projection')
            src,dst = (projected,xy) if i else (xy,projected)
            inside = (relation(src,self.window) in ('inside','on_boundary') and
                      encloses(self.hulls[0],src) and encloses(self.hulls[1],dst))
            back = apply(bw,projected)
            ends.append(dict(identity=deepcopy(ref), original_wcs_xy=xy, projected_xy=projected,
                             roundtrip_xy=back, closure_error=math.dist(xy,back),
                             coverage='inside' if inside else 'outside'))
        result = dict(input_frame=deepcopy(frame_identity), output_frame=deepcopy(self.frames[1-i].identity),
                    endpoints=ends, status='spatial_query_candidate' if all(e['coverage']=='inside' for e in ends)
                    else 'diagnostic_only_outside_coverage',quantity_eligibility='blocked')
        if self.axis_lines:
            from axis_lines import interval, dec, strings, transform
            with localcontext() as ctx:
                ctx.prec = 60
                pts = [frame.axis_query_xy(ref) for ref in endpoints]
                bounds = interval(pts,self.axis_domains[i])
                for pt,entry in zip(pts,ends):
                    entry['coverage'] = 'inside' if interval([pt],self.axis_domains[i]) is not None else 'outside'
                    entry['original_decimal_xy'] = strings(pt)
                    entry['projected_decimal_xy'] = strings(transform(self.axis_matrices[i],pt))
                state = ('outside' if bounds is None else 'full' if bounds==[0,1] else
                         'boundary_touch' if bounds[0]==bounds[1] else 'partial')
                result.update(coverage_status=state, qualified_parameter_interval=strings(bounds) if bounds else None,
                              status='spatial_query_candidate' if state=='full' else
                              'bounded_interval_only' if state=='partial' else 'diagnostic_only')
        return result
