"""Synthetic native reports; identities, transforms and expected coordinates are independent."""
import hashlib
import json
import math
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from native_frame import END, NativeFrame, content_hash
from registration import Registration, apply
from resolve import resolve


POINTS = [(0,0),(12,0),(0,10),(12,10),(1,1),(8,2),(2,8),(9,7)]


def pin(path):
    return dict(path=str(path),sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def make_frame(folder, name, at, angle=0, scale=1, points=POINTS):
    dwg=folder/(name+'.dwg')
    dwg.write_bytes(name.encode())
    header=f'DWG="{dwg}"\n'
    codes={41:scale,42:scale,43:1,50:angle,70:1,71:1}
    insert='\n'.join(f'BlockTransform_or_Array_DXF=({k} . {v})' for k,v in codes.items())
    top=folder/(name+'.txt')
    top.write_text(header+'AcquisitionMode="ModelSpaceTopLevelAllLayers"\nModelSpaceTopLevel="included"\n'
                   +'EntityHandle="INST"\nDXF_Type="INSERT"\nBlockName="BASE"\n'
                   +f'Insertion_WCS=({at[0]} {at[1]} 0)\nNormal_DXF210=(0 0 1)\n'
                   +'IsDynamicBlock=:vlax-false\nIsDynamicBlock_Status="read"\n'+insert
                   +'\nEntityHandle="SEG"\nDXF_Type="LINE"\nStart_WCS=(3 4 0)\nEnd_WCS=(6 5 0)\n'
                   +'SelectedEntityTotal=2\nReadErrorCount=0\n'+END,encoding='utf8')
    probe=folder/(name+'-probe.txt')
    entities=[]
    for i,(x,y) in enumerate(points):
        entities.append(f'EntityHandle="V{i}"\nDXF_Type="LWPOLYLINE"\nLayer="fixture"\n'
                        +f'DXF:70=0\nDXF:90=2\nDXF:10=({x} {y})\nDXF:10=({x+1} {y})\nEntity_END')
    probe.write_text(header+'Block_BEGIN="BASE"\nDefinitionIsDynamicBlock=:vlax-false\n'
                     +'DefinitionPathStatus="definition_only"\nDefinitionDXF:10=(0 0 0)\n'
                     +'\n'.join(entities)+f'\nBlock_END\nDirectEntityCount={len(points)}\nReadErrorCount=0\nEND_OF_REPORT',encoding='utf8')
    return dict(report=pin(top),probes=[pin(probe)],dwg=pin(dwg),instance_path=['INST'],
                unit=dict(name='drawing unit',status='native_only',source='reviewed fixture'))


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.spec=[make_frame(self.folder,'src',(0,0)), make_frame(self.folder,'dst',(90,-40))]
        picks=[dict(source=f'V{i}',target=f'V{i}',vertex_index=0) for i in range(len(POINTS))]
        self.sections=dict(controls=picks[:4],checks=picks[4:])
        self.policy=dict(scale=1,unit_relation='same_native_units',basis='fixture native units and precision',
                         source_window=[0,0,12,10],max_residual_target_units=1e-8)
        self.frames=self.read_frames()

    def read_frames(self):
        return [NativeFrame('synthetic',spec) for spec in self.spec]

    def build(self):
        return Registration(*self.frames,self.sections,self.policy)

    def request(self):
        return dict(project_id='synthetic',source=self.spec[0],target=self.spec[1],
                    selections=self.sections,policy=self.policy,reviewed_frame_ids=[content_hash(f.identity) for f in self.frames])

    def test_translation_and_status_levels(self):
        r=self.build().report()
        self.assertEqual(r['forward'],[[1,0,90],[0,1,-40],[0,0,1]])
        self.assertEqual(r['max_holdout_residual'],0)
        self.assertEqual([r[k] for k in ('local_registration','floor_identity','sheet_identity','drawing_release_applicability',
                                        'engineering_applicability','quantity_eligibility')],
                         ['supported_within_coverage','unresolved','unresolved','unknown','unresolved','blocked'])

    def test_rotation_and_inverse(self):
        self.spec[1]=make_frame(self.folder,'dst',(90,-40),math.pi/2)
        self.frames=self.read_frames()
        r=self.build().report()
        p=apply(r['forward'],[3,4])
        self.assertLess(math.dist(p,[86,-37]),1e-9)
        self.assertLess(math.dist(apply(r['inverse'],p),[3,4]),1e-9)

    def scale_record(self):
        self.spec[1]=make_frame(self.folder,'dst',(90,-40),math.pi/2,2)
        for s in self.spec:
            s['unit']['status']='approved'
        self.spec[1]['unit']['name']='half unit'
        for spec in self.spec:
            dwg=Path(spec['dwg']['path'])
            unit_record=dwg.with_suffix('.unit.json')
            unit_record.write_text(json.dumps(dict(status='approved',authorization_type='approved_assumption',
                cad_coordinate_unit=spec['unit']['name'],applicability=dict(project_id='synthetic',drawing=dwg.name,
                dwg_sha256=spec['dwg']['sha256'],report_sha256=spec['report']['sha256'],scope='current verified version ModelSpace'))))
            spec['unit']['record']=pin(unit_record)
        self.frames=self.read_frames()
        rec=dict(status='approved_for_xy',project_id='synthetic',target_units_per_source_unit=2,
                 reviewed_frame_ids=[content_hash(f.identity) for f in self.frames])
        p=self.folder/'approval.json'
        p.write_text(json.dumps(rec))
        self.policy.update(scale=2,unit_relation='approved_scale',scale_approval=pin(p))
        return rec,p

    def test_approved_scale(self):
        self.scale_record()
        self.assertLess(math.dist(apply(self.build().forward,[3,4]),[82,-34]),1e-8)

    def test_scale_other_direction_denied(self):
        rec,p=self.scale_record()
        rec['reviewed_frame_ids'].reverse()
        p.write_text(json.dumps(rec))
        self.policy['scale_approval']=pin(p)
        with self.assertRaisesRegex(ValueError,'scale_record_scope'): self.build()

    def test_other_snapshot_unit_approval_denied(self):
        self.scale_record()
        self.spec[1]['unit']['record']=self.spec[0]['unit']['record']
        with self.assertRaisesRegex(ValueError,'unit_approval_scope'): self.read_frames()

    def test_unit_and_scale_unresolved(self):
        self.policy['scale']=2
        with self.assertRaisesRegex(ValueError,'unit_scale'): self.build()
        self.policy.update(scale=1,unit_relation='unknown')
        with self.assertRaisesRegex(ValueError,'unresolved_scale'): self.build()
        self.policy['unit_relation']='same_native_units'
        self.frames[0].identity['unit_status']='unresolved'
        with self.assertRaisesRegex(ValueError,'unresolved_units'): self.build()

    def test_incompatible_approved_units(self):
        for f in self.frames: f.identity['unit_status']='approved'
        self.frames[1].identity['unit']='metre'
        with self.assertRaisesRegex(ValueError,'different_approved_units'): self.build()

    def test_insufficient_and_collinear_controls(self):
        controls=self.sections['controls']
        self.sections['controls']=controls[:2]
        with self.assertRaisesRegex(ValueError,'three_distinct'): self.build()
        self.sections['controls']=controls
        for i in range(4):
            self.frames[0].features[f'V{i}']['wcs']=[[i,0,0]]
        with self.assertRaisesRegex(ValueError,'noncollinear'): self.build()

    def test_checks_disjoint_features_and_coordinates(self):
        self.sections['checks'][0]=dict(self.sections['controls'][0],vertex_index=1)
        with self.assertRaisesRegex(ValueError,'feature_reused'): self.build()

    def test_holdout_coordinate_reused(self):
        for f in self.frames: f.features['V4']['wcs']=f.features['V0']['wcs']
        with self.assertRaisesRegex(ValueError,'holdout_coordinate_reused'): self.build()

    def test_wrong_native_pair(self):
        self.sections['controls'][1]['target']='V3'
        with self.assertRaisesRegex(ValueError,'feature_mismatch'): self.build()

    def test_binary_rounding_cannot_merge_native_signatures(self):
        spec=self.spec[1]
        probe=Path(spec['probes'][0]['path'])
        probe.write_text(probe.read_text().replace('DXF:10=(12 0)','DXF:10=(12.00000000000000001 0)'))
        spec['probes']=[pin(probe)]
        self.frames=self.read_frames()
        with self.assertRaisesRegex(ValueError,'feature_mismatch'): self.build()

    def test_holdout_error_independent_from_fit(self):
        self.frames[1].features['V5']['wcs'][0][0]+=0.01
        with self.assertRaisesRegex(ValueError,'residual_exceeded:checks'): self.build()

    def test_control_error_denied(self):
        self.frames[1].features['V1']['wcs'][0][0]+=0.01
        with self.assertRaisesRegex(ValueError,'residual_exceeded:controls'): self.build()

    def test_axis_names_cannot_select_a_duplicate_native_shape(self):
        f=self.frames[1]
        f.features['another']=deepcopy(f.features['V2'])
        self.sections['controls'][2]['axis_label']='repeated axis'
        with self.assertRaisesRegex(ValueError,'ambiguous_feature_signature'): self.build()

    def test_mirror_rejected(self):
        for f in self.frames[1].features.values():
            for p in f['wcs']: p[0]*=-1
        with self.assertRaisesRegex(ValueError,'reflected'): self.build()

    def test_restrict_coverage(self):
        self.policy['source_window']=[2,2,4,5]
        r=self.build()
        res=r.project('source',self.frames[0].identity,[dict(handle='SEG',side=k,parent_path=[]) for k in ('start','end')])
        self.assertEqual([p['coverage'] for p in res['endpoints']],['inside','outside'])
        self.assertEqual(res['status'],'diagnostic_only_outside_coverage')

    def test_disjoint_window(self):
        self.policy['source_window']=[30,30,31,32]
        with self.assertRaisesRegex(ValueError,'empty_verified_window'): self.build()

    def test_target_hull_limits_both_directions_and_includes_boundary(self):
        # Fit on interior points. The target's independently observed eastern
        # boundary is two target units west of the source's eastern boundary.
        self.sections['controls'], self.sections['checks'] = self.sections['checks'], self.sections['controls']
        self.policy['max_residual_target_units'] = 2
        for handle in ('V1','V3'):
            self.frames[1].features[handle]['wcs'][0][0] -= 2
        reg = self.build()
        coverage = reg.report()['coverage']
        self.assertEqual(set(map(tuple, coverage['effective_source_polygon'])), {(0,0),(10,0),(10,10),(0,10)})
        self.assertEqual(set(map(tuple, coverage['effective_target_polygon'])), {(90,-40),(100,-40),(100,-30),(90,-30)})
        ref = dict(handle='V1', vertex_index=0, parent_path=['INST'])
        for side, frame, expected in zip(('source','target'), self.frames, ('outside','inside')):
            result = reg.project(side, frame.identity, [ref])
            self.assertEqual(result['endpoints'][0]['coverage'], expected)

    def test_whole_chord_and_crossing_with_both_ends_outside(self):
        refs = [dict(handle='SEG', side=k, parent_path=[]) for k in ('start','end')]
        for window, expected in (([3,4,6,5], 'spatial_query_candidate'),
                                 ([4,3.5,5,5], 'diagnostic_only_outside_coverage'),
                                 ([7,6,8,8], 'diagnostic_only_outside_coverage')):
            with self.subTest(window=window):
                self.policy['source_window'] = window
                result = self.build().project('source',self.frames[0].identity,refs)
                self.assertEqual(result['status'], expected)

    def test_edge_only_window_overlap_has_no_verified_area(self):
        self.policy['source_window'] = [12,0,14,10]
        with self.assertRaisesRegex(ValueError,'empty_verified_window|noncollinear'):
            self.build()

    def test_hull_limits_even_in_large_window(self):
        self.policy['source_window']=[-200,-200,200,200]
        r=self.build()
        p=r.project('target',self.frames[1].identity,[dict(handle='SEG',side='start',parent_path=[])])
        self.assertEqual(p['endpoints'][0]['coverage'],'outside')

    def test_wrong_native_vertex_parent(self):
        with self.assertRaisesRegex(ValueError,'different_feature_instance'):
            self.build().project('target',self.frames[1].identity,[dict(handle='V4',vertex_index=0,parent_path=[])])

    def test_reverse_native_point(self):
        ref=dict(handle='V4',vertex_index=0,parent_path=['INST'])
        p=self.build().project('target',self.frames[1].identity,[ref])
        self.assertEqual(p['endpoints'][0]['projected_xy'],[1,1])
        self.assertEqual(p['endpoints'][0]['identity'],ref)
        self.assertEqual(p['status'],'spatial_query_candidate')

    def test_wrong_snapshot_for_projection(self):
        r=self.build()
        with self.assertRaisesRegex(ValueError,'frame_identity_mismatch'):
            r.project('source',dict(self.frames[0].identity,report_sha256='older'),[])

    def test_other_instance_same_definition_no_reuse(self):
        request=self.request()
        p=Path(self.spec[0]['report']['path'])
        p.write_text(p.read_text().replace('"INST"','"COPY"'))
        self.spec[0].update(report=pin(p),instance_path=['COPY'])
        with self.assertRaisesRegex(ValueError,'reviewed_frame'): resolve(request)

    def test_only_changing_unit_label_does_not_change_instance(self):
        self.frames[1].identity=dict(self.frames[0].identity,unit_source='other description')
        with self.assertRaisesRegex(ValueError,'same_frame'): self.build()

    def test_witness_order_does_not_change_solution(self):
        expected=self.build().report()
        for rows in self.sections.values(): rows.reverse()
        self.assertEqual(self.build().report(),expected)

    def test_report_tampering(self):
        request=self.request()
        Path(self.spec[1]['report']['path']).write_text('modified')
        with self.assertRaisesRegex(ValueError,'source_digest_mismatch'): resolve(request)

    def test_different_project(self):
        self.frames[1].identity['project_id']='another'
        with self.assertRaisesRegex(ValueError,'different_project'): self.build()

    def test_definition_only_probe_wrong_dwg(self):
        p=Path(self.spec[0]['probes'][0]['path'])
        p.write_text(p.read_text().replace('src.dwg','dst.dwg'))
        self.spec[0]['probes']=[pin(p)]
        with self.assertRaisesRegex(ValueError,'drawing_origin'): self.read_frames()

    def test_read_errors_in_probe_block(self):
        p=Path(self.spec[1]['probes'][0]['path'])
        p.write_text(p.read_text().replace('ReadErrorCount=0','ReadErrorCount=1'))
        self.spec[1]['probes']=[pin(p)]
        with self.assertRaisesRegex(ValueError,'unaccounted_probe_gap'): self.read_frames()

    def test_cli_contract_binds_query_to_frame(self):
        req=self.request()
        req['queries']=[dict(reference='segment',side='target',frame_id=req['reviewed_frame_ids'][0],endpoints=[])]
        with self.assertRaisesRegex(ValueError,'foreign_query_frame'): resolve(req)
