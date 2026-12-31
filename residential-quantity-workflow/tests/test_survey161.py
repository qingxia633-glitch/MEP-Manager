"""Synthetic floor replay, cross-home identity and survey acquisition."""
import json
import unittest
from unittest.mock import patch

import cad_dxf
import project_atlas
import intake_floor as floor
import intake_quantity as q
import test_intake_floor16 as sample


class Acquisition(unittest.TestCase):
    def test_pair_boundaries_control_groups_and_encoding(self):
        raw=b'  0\r\nTEXT\n  5\n7\n330\nA\n102\n{X\n330\nB\n102\n}\n1\n0\n3\n\xff\n1\n\n000\nEOF\n'
        full,=cad_dxf._records(raw)
        partial,=project_atlas._records(raw,'gb18030')
        self.assertEqual(full['330'],['A','B'])
        self.assertEqual(partial['330'],['A'])
        for cells in full,partial:
            self.assertEqual(cells['1'],['0',''])
            self.assertEqual(cells['3'],['\ufffd'])
        for bad in (raw[:-5],raw.replace(b'102\n}',b'100\n}')):
            with self.assertRaises(ValueError):
                list(project_atlas._records(bad,'gb18030'))


class Replay(unittest.TestCase):
    setUp=sample.Floor.setUp
    call=sample.Floor.call
    choice=sample.Floor.choice
    batch=sample.Floor.batch

    def change(self,edge,x,sheet='S'):
        self.data[1]=sample.report(self.spec,edge,'b',x,sheet)
        floor._cache.clear()
        self.view=self.call('open')

    def test_touching_tip_blocks_merge(self):
        self.change('B',1000)
        with self.assertRaises(ValueError):
            self.call('preview',**self.batch())
        self.assertFalse((self.root/'整层审核').exists())

    def test_identical_native_segment_relabelled_as_another_sheet(self):
        self.change('A',0,'S2')
        with self.assertRaises(ValueError):
            self.call('preview',**self.batch())

    def test_anonymous_history_cannot_confirm_with_rehashed_record(self):
        b=self.batch()
        p=self.call('preview',**b)
        self.call('save',confirmation=p['confirmation'],**b)
        path=self.root/'整层审核'/'000000.json'
        row=json.loads(path.read_bytes())
        row.pop('digest')
        row['choice']['reviewer']=''
        path.write_text(json.dumps(dict(row,digest=q._digest(row))),'utf8')
        with self.assertRaises(ValueError):
            self.call('open')

    def test_incremental_replay_of_only_changed_home(self):
        b=self.batch()
        b['choices'].pop(self.view['homes'][1]['instance'])
        with patch.object(q,'_totals',wraps=q._totals) as calc:
            p=self.call('preview',**b)
        self.assertEqual(p['counted'],{'PC20':'1','BV4':'3'})
        self.assertEqual(calc.call_count,3)

    def test_crossing_interior_creates_no_connection(self):
        r=self.data[1]
        line=r['proof']['power']['B']
        line.update(raw_mm=[['500','-500'],['500','500']],world=[[500,-500,0],[500,500,0]])
        r['events'][0]['world']=line['world']
        floor._cache.clear()
        self.view=self.call('open')
        p=self.call('preview',**self.batch())
        self.assertEqual(p['counted'],{'PC20':'2','BV4':'6'})
        for h in p['homes']:
            path=h['workbench']['budget_paths'][0]
            self.assertIsNone(path['connection'])
            self.assertIsNone(path['physical_axis'])

class Projection(unittest.TestCase):
    def test_device_displacement_between_rotated_views(self):
        from intake_space import enrich
        from math import pi
        origin=dict(scale=[1,1,1],rotation=0,insertion=[0,0,0],base=[0,0,0])
        power=dict(origin,rotation=pi/2)
        device=dict(native_reference=['M','P'],location=[20,40,0],
                    aliases={'动力':dict(native_reference=['M','D'])})
        desk=dict(rules=[],controls=[dict(id='move',kind='device',device='D',height_m='0.3')],budget_paths=[])
        choice=dict(edits=[dict(id='move',dx_mm='10',dy_mm='0',height_m='0.5')])
        h=dict(proof=dict(views={'定位':dict(frame=origin),'动力':dict(frame=power)}),mirror=False,
               events=[],workbench=desk,choice=choice,instance='h',source_instance='h',selection={},
               group=dict(devices=[device]),project='synthetic')
        enrich(h)
        d=desk['space']['devices'][0]
        self.assertEqual(d['source_mm'],[20,40,0])
        self.assertAlmostEqual(d['adjusted_mm'][0],20)
        self.assertAlmostEqual(d['adjusted_mm'][1],30)
        self.assertEqual(d['budget_height_m'],'0.5')
        self.assertIsNone(d['physical_port'])

    def test_two_rooms_share_one_crossing_event(self):
        from intake_space import sections
        from copy import deepcopy
        desk=dict(space={},budget_paths=[dict(kind='horizontal',status='confirmed',event='E',edge='A',
                  view_mm=[[0,0],[2000,0]],raw_mm=[['0','0'],['2000','0']],m='2')])
        h=dict(workbench=desk,proof={},events=[dict(id='E',m='2',wire_m={'L':'2'})])
        original=deepcopy(h)
        sections(h,[dict(event='E',cut='0.8',join='',reason='两房间分界示例')])
        p=desk['budget_paths'][0]
        self.assertEqual(p['intervals'],[['0','0.8'],['0.8','2']])
        self.assertEqual(p['cut_mm'],[800,0])
        self.assertEqual(h['events'],original['events'])
        self.assertEqual(p['raw_mm'],original['workbench']['budget_paths'][0]['raw_mm'])

class NativeIndex(unittest.TestCase):
    def test_immutable_input_only_rebuilt_not_charged(self):
        spec=dict(sources={'a.dxf':'hash','one.json':'hash'},selection=dict(building='B',floor='4',layout='a'))
        report=sample.report(spec)
        e=report['events'][0]
        e.update(m='1.000',wire_m=dict.fromkeys(e['wire_m'],'1.000'),pipe_m='1.000',status='suggested')
        cache={}
        def read():
            return [report],[],[]
        def no_read():
            raise AssertionError('cache missed')
        items=q._observe(cache,'k',spec,read)
        self.assertIsInstance(cache['k'],bytes)
        saved=json.loads(cache['k'])[0][0]['events'][0]
        self.assertFalse({'m','pipe_m','wire_m','status'} & set(saved))
        items[0][0]['events'][0]['m']='900'
        self.assertEqual(q._observe(cache,'k',spec,no_read)[0][0]['events'][0]['m'],'1.000')

class ReplayOrigin(unittest.TestCase):
    setUp=sample.Floor.setUp
    call=sample.Floor.call
    choice=sample.Floor.choice
    batch=sample.Floor.batch

    def mutate(self,change):
        b=self.batch()
        p=self.call('preview',**b)
        self.call('save',confirmation=p['confirmation'],**b)
        path=self.root/'整层审核'/'000000.json'
        row=json.loads(path.read_bytes())
        row.pop('digest')
        change(row)
        path.write_text(json.dumps(dict(row,digest=q._digest(row))),'utf8')
        with self.assertRaises(ValueError):
            self.call('open')

    def test_injected_initial_must_be_bound_to_prior_home_history(self):
        def change(row):
            row['initial']['choices']=row['choice']['choices']
        self.mutate(change)

    def test_hidden_replay_amount(self):
        self.mutate(lambda row:row.update(counted={'PC20':'123'}))

    def test_cache_isolation_and_cancellation(self):
        import os
        import threading
        key=q._observation_key(self.root,self.spec,floor.VERSION)
        for name in ('CAD4_FROZEN','CAD4_ACTOR'):
            with patch.dict(os.environ,{name:'synthetic-other'}):
                self.assertNotEqual(key,q._observation_key(self.root,self.spec,floor.VERSION))
        with patch.object(q,'_labels',return_value={'scope':'other'}):
            self.assertNotEqual(key,q._observation_key(self.root,self.spec,floor.VERSION))
        self.assertNotEqual(key,q._observation_key(self.root,self.spec,'next-version'))
        cancel=threading.Event()
        cancel.set()
        with self.assertRaises(ValueError):
            q.dispatch(self.root,self.spec,dict(action='estimate_floor_open'),lambda _:None,cancel)
        self.assertFalse((self.root/'整层审核').exists())
