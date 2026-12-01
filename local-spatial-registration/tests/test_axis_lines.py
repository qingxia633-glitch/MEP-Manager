"""Independent native fixtures. No project coordinates, names, or prediction inputs."""
import math
import tempfile
import unittest
from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path

from test_registration import make_frame, pin, NativeFrame, content_hash, resolve
from axis_lines import intersection


LINES = {
    'W': ((0,-2),(0,12)), 'E': ((8,-2),(8,12)),
    'S': ((-2,0),(10,0)), 'N': ((-2,10),(10,10)),
    'extra': ((12,-2),(12,12)),
}


def point(p):
    return '('+' '.join(map(str,(*p,0)))+')'


def entities(lines):
    chunks = []
    for h,(a,b) in lines.items():
        chunks.append(f'EntityHandle="{h}"\nDXF_Type="LINE"\nDXF:0="LINE"\nDXF:5="{h}"\n'
                      f'DXF:10={point(a)}\nDXF:11={point(b)}\nEntity_END')
    for h in ('A','B'):
        chunks.append(f'EntityHandle="{h}"\nDXF_Type="TEXT"\nDXF:0="TEXT"\nDXF:5="{h}"\nDXF:1="same"\nEntity_END')
    return '\n'.join(chunks)


class AxisTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir=Path(temp.name)
        self.spec=[make_frame(self.dir,n,t) for n,t in [('a',(0,0)),('b',(70,-30))]]
        for i in (0,1):
            self.set_lines(i,LINES)
        self.select=dict(controls=[{'source':h,'target':h} for h in ('W','S')],
                         checks=[{'source':h,'target':h} for h in ('N','E','extra')],cell=['W','S','E','N'])
        self.policy=dict(scale=1,unit_relation='same_native_units',basis='fixture native unit',source_window=[-1,-1,9,11],
                         max_residual_target_units=1e-8)

    def set_lines(self,i,lines):
        spec=self.spec[i]
        p=Path(spec['probes'][0]['path'])
        p.write_text(f'DWG="{spec["dwg"]["path"]}"\nBlock_BEGIN="BASE"\nDefinitionIsDynamicBlock=:vlax-false\n'
                     'DefinitionPathStatus="definition_only"\nDefinitionDXF:10=(0 0 0)\n'+entities(lines)+
                     f'\nDirectEntityCount={len(lines)+2}\nReadErrorCount=0\nBlock_END\nEND_OF_REPORT\n',encoding='utf8')
        spec['probes']=[pin(p)]

    def request(self):
        ids=[content_hash(NativeFrame('fixture',s,axis_lines=True).identity) for s in self.spec]
        return dict(project_id='fixture',witness_kind='native_axis_lines',source=self.spec[0],target=self.spec[1],
                    selections=self.select,reviewed_frame_ids=ids,policy=self.policy)

    def run_reg(self):
        return resolve(self.request())

    def query(self,side,refs):
        req=self.request()
        req['queries']=[dict(reference='query',side=side,frame_id=req['reviewed_frame_ids'][int(side=='target')],endpoints=refs)]
        return resolve(req)['projections'][0]

    def test_native_and_derived_evidence(self):
        r=self.run_reg()
        w=r['witnesses'][0]['source']
        self.assertEqual(w['identity']['entity_type'],'LINE')
        self.assertEqual(w['identity']['frame']['instance_path'],['INST'])
        self.assertEqual(w['raw_local_endpoints'],['(-2 0 0)','(10 0 0)'])
        c=r['corners']['source'][0]
        self.assertEqual(c['kind'],'derived_finite_intersection')
        self.assertEqual(sorted(p['handle'] for p in c['parents']),['S','W'])
        self.assertEqual(list(map(D,c['wcs_xy'])),[0,0])
        self.assertEqual(len(set(c['id'] for c in r['corners']['source'])),4)
        self.assertEqual(sorted(c['fit_axis_count'] for c in r['corners']['source']),[0,1,1,2])
        self.select['cell'].reverse()
        self.assertEqual({c['id'] for c in self.run_reg()['corners']['source']},
                         {c['id'] for c in r['corners']['source']})

    def test_parallel_coincident_and_extension(self):
        for line in [((1,1),(2,1)),((1,0),(2,0)),((5,-1),(5,1))]:
            with self.subTest(line=line),self.assertRaises(ValueError):
                intersection(((0,0),(2,0)),line)

    def test_duplicates_include_reverse_encoding(self):
        for pair in [LINES['W'],LINES['W'][::-1]]:
            self.set_lines(0,dict(LINES,duplicate=pair))
            with self.assertRaisesRegex(ValueError,'duplicate_axis_geometry'): self.run_reg()

    def test_leaked_or_repeated_line(self):
        self.select['checks'].append(dict(source='W',target='W'))
        with self.assertRaisesRegex(ValueError,'reused'): self.run_reg()

    def test_endpoints_cannot_claim_separate_controls(self):
        self.select['controls'][0]['vertex_index']=1
        with self.assertRaisesRegex(ValueError,'whole_native_lines'): self.run_reg()

    def test_reversed_direction_rejected(self):
        self.set_lines(1,dict(LINES,E=LINES['E'][::-1]))
        with self.assertRaisesRegex(ValueError,'signature_mismatch'): self.run_reg()

    def test_shared_crossings_cannot_supply_missing_holdout(self):
        self.select['checks']=self.select['checks'][2:]
        with self.assertRaisesRegex(ValueError,'group_size'): self.run_reg()

    def test_holdout_cell_side_required(self):
        self.select['checks']=self.select['checks'][1:]
        with self.assertRaisesRegex(ValueError,'unchecked_cell'): self.run_reg()

    def test_native_precision_not_binary_signature(self):
        self.set_lines(1,dict(LINES,E=(('8.00000000000000000001',-2),(8,12))))
        with self.assertRaisesRegex(ValueError,'signature_mismatch'): self.run_reg()

    def test_names_are_observations_only(self):
        self.select['source_label_refs']={'W':['A'],'E':['B']}
        r=self.run_reg()
        named=[w['source'] for w in r['witnesses'] if w['source']['axis_name']]
        self.assertEqual(len(named),2)
        self.assertTrue(all(w['axis_name_status']=='ambiguous' for w in named))
        self.assertTrue(all(w['target']['axis_name_status']=='unresolved' for w in r['witnesses']))
        self.assertEqual((r['floor_identity'],r['engineering_applicability'],r['quantity_eligibility']),
                         ('unresolved','unresolved','blocked'))

    def test_wrong_instance_and_stale_snapshot(self):
        req=self.request()
        req['target']['instance_path']=['other']
        with self.assertRaises((KeyError,ValueError)): resolve(req)
        req['target']['instance_path']=['INST']
        req['target']['report']['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'digest'): resolve(req)

    def test_residual_gate(self):
        p=Path(self.spec[1]['report']['path'])
        p.write_text(p.read_text().replace('41 . 1)','41 . 1.01)'),encoding='utf8')
        self.spec[1]['report']=pin(p)
        with self.assertRaisesRegex(ValueError,'residual'): self.run_reg()

    def test_window_and_reverse_boundary_parameters(self):
        ref=[dict(parent_path=['INST'],handle='S',line_end=end) for end in ('start','end')]
        for side in ('source','target'):
            q=self.query(side,ref)
            self.assertEqual(q['coverage_status'],'partial')
            self.assertAlmostEqual(float(q['qualified_parameter_interval'][0]),1/6)
            self.assertAlmostEqual(float(q['qualified_parameter_interval'][1]),5/6)
            self.assertEqual(q['quantity_eligibility'],'blocked')
        ref[0]['parent_path']=[]
        with self.assertRaisesRegex(ValueError,'endpoint_ref'): self.query('target',ref)

    def test_interior_exterior_partial_and_touch(self):
        ref=[dict(parent_path=[],handle='SEG',side=s) for s in ('start','end')]
        for xmax,expected in [(8,'full'),(2,'outside'),(4,'partial'),(3,'boundary_touch')]:
            self.policy['source_window']=[0,0,xmax,10]
            self.assertEqual(self.query('source',ref)['coverage_status'],expected)

    def batch(self):
        t=self.spec[1];p=self.dir/'capture.txt';tr=self.dir/'trace.txt'
        dxf='\n'.join(f'InstanceDXF:{k}={v}' for k,v in {
            5:'"INST"',0:'"INSERT"',410:'"Model"',2:'"BASE"',10:'(70 -30 0)',210:'(0 0 1)',
            41:1,42:1,43:1,50:0,70:1,71:1}.items())
        p.write_text(f'DWG="{t["dwg"]["path"]}"\nInstanceHandle="INST"\nParentBlock="*Model_Space"\nOwnerBTR="OWN"\n'
                     +dxf+'\nBlock_BEGIN="BASE"\nFullInstancePath=("INST")\nBTRHandle="BTR"\nDefinitionDXF:2="BASE"\n'
                     +'DefinitionDXF:10=(0 0 0)\nIsDynamicBlock=:vlax-false\n'+entities(LINES)+
                     '\nDirectEntityCount=7\nBlock_END\nEND_OF_REPORT\n',encoding='utf8')
        marks=['before_idle','after_idle','after_reader_load','identity/INST','definition_header']
        for h in [*LINES,'A','B']: marks.extend(['before_entity/'+h,'after_entity/'+h])
        tr.write_text('\n'.join(s+'|0' for s in marks+['after_definitions','after_close']),encoding='utf8')
        t['probes']=[dict(pin(p),snapshot_sha256=t['report']['sha256'],dwg_sha256=t['dwg']['sha256'],
                          shadow=t['dwg']['path'],trace=pin(tr))]
        return p,tr

    def test_batch_source_and_clean_trace(self):
        self.batch()
        self.assertEqual(self.run_reg()['holdout_line_count'],3)

    def test_missing_native_owner_or_definition_identity(self):
        for field in ('OwnerBTR="OWN"', 'BTRHandle="BTR"'):
            with self.subTest(field=field):
                p, _ = self.batch()
                p.write_text(p.read_text().replace(field + '\n', ''), encoding='utf8')
                self.spec[1]['probes'][0].update(pin(p))
                with self.assertRaisesRegex(ValueError, 'missing_batch_'):
                    self.run_reg()

    def test_window_without_positive_area_is_rejected(self):
        for box in ([8, 0, 9, 10], [9, 0, 10, 10]):
            with self.subTest(box=box):
                self.policy['source_window'] = box
                with self.assertRaisesRegex(ValueError, 'noncollinear'):
                    self.run_reg()

    def test_batch_trace_and_foreign_snapshot(self):
        p,tr=self.batch()
        t=self.spec[1]['probes'][0]
        t['snapshot_sha256']='x'
        with self.assertRaisesRegex(ValueError,'foreign_axis_acquisition'):self.run_reg()
        t['snapshot_sha256']=self.spec[1]['report']['sha256']
        tr.write_text(tr.read_text().replace('after_close|0','after_close|1'),encoding='utf8')
        t['trace']=pin(tr)
        with self.assertRaisesRegex(ValueError,'trace'):self.run_reg()

    def test_relabelled_batch_path_and_incomplete_block(self):
        p,tr=self.batch()
        for a,b in [('("INST")','("other")'),('DirectEntityCount=7','DirectEntityCount=8')]:
            with self.subTest(a=a):
                p,tr=self.batch()
                p.write_text(p.read_text().replace(a,b),encoding='utf8')
                self.spec[1]['probes'][0].update(pin(p))
                with self.assertRaises(ValueError):self.run_reg()

    def test_rehashed_other_snapshot_requires_new_frame_review(self):
        req=self.request()
        snapshot=Path(req['source']['report']['path'])
        snapshot.write_text(snapshot.read_text().replace('SelectedEntityTotal','CaptureSequence=2\nSelectedEntityTotal'),encoding='utf8')
        req['source']['report']=pin(snapshot)
        with self.assertRaisesRegex(ValueError,'reviewed_frame'): resolve(req)

    def test_rotated_instance_uses_existing_transform(self):
        self.spec[1]=make_frame(self.dir,'rotated',(70,-30),math.pi/2)
        self.set_lines(1,LINES)
        reg=self.run_reg()
        self.assertAlmostEqual(reg['rotation_radians'],math.pi/2)
        self.assertLess(float(reg['native_max_residuals']['checks']),1e-8)
        q=self.query('target',[dict(parent_path=['INST'],handle='W',line_end='start')])
        self.assertAlmostEqual(q['endpoints'][0]['projected_xy'][1],-2)

    def test_ambiguous_raw_endpoint_fails_closed(self):
        p=Path(self.spec[0]['probes'][0]['path'])
        p.write_text(p.read_text().replace('DXF:11=','DXF:11=(100 40 0)\nDXF:11=',1),encoding='utf8')
        self.spec[0]['probes']=[pin(p)]
        with self.assertRaisesRegex(ValueError,'ambiguous_line_endpoint'):self.run_reg()

    def test_trace_truncation_and_native_transform_mismatch(self):
        p,tr=self.batch()
        p.write_text(p.read_text().replace('InstanceDXF:10=(70','InstanceDXF:10=(70.49'),encoding='utf8')
        self.spec[1]['probes'][0].update(pin(p))
        with self.assertRaisesRegex(ValueError,'position_mismatch'):self.run_reg()
        p,tr=self.batch()
        tr.write_text(tr.read_text().replace('after_entity/W|0','after_entity/E|0'),encoding='utf8')
        self.spec[1]['probes'][0]['trace']=pin(tr)
        with self.assertRaisesRegex(ValueError,'trace'):self.run_reg()
