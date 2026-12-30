"""Synthetic measurements, public editor and export boundaries."""
import unittest
from copy import deepcopy
from decimal import Decimal as D
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

import test_editor_v13 as fixture
from review_routes import make
from review_delivery import export, BOOK, MAP
from trial_app import review_step


class Motion(unittest.TestCase):
    def setUp(self):
        t = self.t = fixture.Editor()
        t.setUp()
        self.terminal = t.endpoint()
        self.device = t.rep['equipment'][0]
        self.device['projections'] = [['S1', 'U1', [1200, 100]]]
        self.view = t.f.drawing['views'][0]
        self.view.update(strokes=[[[100, 100], [2000, 100]], [[1500, 100], [1500, 2000]]],
                         layers=['建筑参照/A-WALL', 'A-WALL'], pens=[{}, {}])
        self.before = t.build()
        self.uid = self.before['equipment'][0]['uid']
        self.move = dict(op='device_move', id=self.uid, home=self.before['uid'], sheet='S1',
                         registration=['f', [10, 10], 1, None], mode='move', path='keep',
                         start=[1200, 100], target=[1500, 100], reason='合成移位', confirmed=True)

    def test_wall_vertical_restore_and_projection(self):
        drawing = deepcopy(self.t.f.drawing)
        a = dict(self.move, path='wall')
        h = self.t.build(self.terminal, a)
        self.assertEqual(D(h['totals']['SC20']), D('1.7'))
        self.assertEqual(h['equipment'], self.before['equipment'])
        self.assertEqual(drawing, self.t.f.drawing)
        self.assertEqual(h['routes'][0]['segments'][0]['contacts'], [[], ['U1']])
        record = self.t.f.readback(h)
        device = record['model']['device_edits'][self.uid]
        self.assertEqual(device['view_mm'], [1510, 110, None])
        self.assertEqual(device['original_local_mm'], [1200, 100])
        self.assertIsNone(device['physical_axis'])
        vertical, = [p for p in record['model']['budget_paths'] if p['kind']=='竖向']
        self.assertEqual(vertical['xyz_mm'], [[1500,100,8900],[1500,100,9300]])
        back = dict(a, mode='restore', path='keep', start=a['target'], target=a['start'])
        restored = self.t.build(self.terminal, a, back)
        self.assertEqual(D(restored['totals']['SC20']), D('1.4'))
        self.assertEqual(restored['routes'][0]['segments'], self.before['routes'][0]['segments'])

    def test_fifty_distinct_offsets_and_material_multiplicities(self):
        # Five real Pythagorean triples, five scale factors, two path choices.
        for x,y,z in [(3,4,5),(5,12,13),(8,15,17),(7,24,25),(20,21,29)]:
            for scale in [17,31,52,67,85]:
                for path, length in [('keep',z), ('orthogonal',x+y)]:
                    target=[200+x*scale, 100+y*scale]
                    with self.subTest(path=path, target=target):
                        a=dict(self.move, target=target, path=path)
                        h=self.t.build(dict(self.t.ch,horizontal_only=True),a)
                        self.assertEqual(D(h['totals']['SC25']), D(2*length*scale)/1000)
                        self.assertEqual(D(h['totals']['BV 4mm²']), D(3*length*scale)/1000)

    def test_drawing_scale_is_not_a_unit_factor(self):
        self.view['scale']=100
        h=self.t.build(dict(self.move,registration=['f',[10,10],100,None]))
        self.assertEqual(D(h['totals']['SC20']), D('1.3'))
        with self.assertRaises(ValueError):
            self.t.build(self.move)

    def test_same_wall_switch_room_and_side(self):
        self.device['category']='普通开关'
        h=self.t.build(dict(self.move,target=[900,100],path='wall',room='卧室',side='另一侧',rotation=90))
        self.assertEqual(D(h['totals']['SC20']), D('.7'))
        d=h['device_edits'][self.uid]
        self.assertEqual((d['side'],d['rotation'],d['room']),('另一侧',90,'卧室'))
        self.assertEqual(d['category'],'普通开关')
        self.assertEqual(h['equipment'][0]['room'],'客厅')

    def test_adjacent_wall_and_pending(self):
        h=self.t.build(dict(self.move,target=[1500,900],path='orthogonal'))
        self.assertEqual(D(h['totals']['SC20']),D('2.1'))
        self.assertIsNotNone(h['device_edits'][self.uid]['wall'])
        a=dict(self.move,path='only')
        pending=self.t.build(a)
        self.assertEqual(pending['materials'],self.before['materials'])
        self.assertTrue(pending['device_edits'][self.uid]['pending'])
        later=dict(self.move,start=a['target'])
        self.assertEqual(D(self.t.build(a,later)['totals']['SC20']),D('1.3'))

    def test_conflicts_and_scope(self):
        for change in [dict(confirmed=1),dict(id='xxx'),dict(home='foreign'),dict(sheet='S2'),
                       dict(target=[-300,100]),dict(target=[0,100]),dict(target=[200,100]),
                       dict(target=[True,100]),dict(target=[float('inf'),0]),dict(start=[1200,101]),
                       dict(target=[1500,150],path='wall'),dict(path='other'),dict(approved=True),
                       dict(registration=['f',[100,0],1,None])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.t.build(dict(self.move,**change))
        self.view['origin']=[20,10]
        with self.assertRaises(ValueError):
            self.t.build(self.move)
        self.view['origin']=[10,10]
        self.device['projections'].append(['S1','U2',[1200,100]])
        with self.assertRaises(ValueError):
            self.t.build(self.move)

    def test_deferred_overlap_and_guard(self):
        r=self.before['routes'][0]
        note=dict(op='note',id=r['id'],name=r['name'],status='暂缓',reason='同段')
        with self.assertRaises(ValueError):
            self.t.build(note,self.move)
        with self.assertRaises(ValueError):
            self.t.build(self.move,dict(op='restore_line',id=r['id'],reason='绕回原位'))
        self.view['lines'][1].update(local=[[1300,100],[2300,100]],native=[[1300,100,0],[2300,100,0]])
        with self.assertRaises(ValueError):
            self.t.build(self.move)

    def test_existing_overlap_requires_position_only(self):
        self.view['lines'][1].update(local=[[800,100],[1800,100]],native=[[800,100,0],[1800,100,0]])
        with self.assertRaises(ValueError):
            self.t.build(dict(self.move,target=[1500,450]))
        self.assertEqual(self.t.build(dict(self.move,path='only'))['totals'],self.before['totals'])

    def test_two_then_three_contacts(self):
        peer=self.view['lines'][1]
        peer.update(local=[[1200,100],[2200,100]],native=[[1200,100,0],[2200,100,0]],contacts=[['U1'],[]])
        self.t.rep['lines'].append(deepcopy(peer))
        amount=dict(self.t.ch,id=self.t.f.missing)
        h=self.t.build(amount,self.move)
        self.assertEqual(D(h['totals']['SC25']),D('1.4'))
        self.assertEqual(D(h['totals']['SC20']),D('1.3'))
        branch=dict(peer,edge='E3',id='line3',group='g3',branch='g3',
                    local=[[1200,100],[1200,500]],native=[[1200,100,0],[1200,500,0]],length=.4)
        self.view['lines'].append(branch)
        self.t.rep['lines'].append(deepcopy(branch))
        third=self.t.build()['routes'][2]
        h=self.t.build(amount,dict(amount,id=third['id']),self.move)
        self.assertEqual(D(h['totals']['SC25']),D('2.4'))
        self.assertEqual(D(h['totals']['BV 4mm²']),D('4.9'))

    def test_mirror_undo_redo_and_reassign(self):
        self.view['mirror']=dict(offset=9000)
        def build(*actions):
            return make(self.t.rep,self.t.f.drawing,True,None,list(actions))
        before=build()
        a=dict(self.move,id=before['equipment'][0]['uid'],home=before['uid'],registration=['f',[10,10],1,9000])
        with self.assertRaises(ValueError):
            build(self.move)
        h=build(a)
        self.assertEqual(h['device_edits'][a['id']]['view_mm'],[7510,110,None])
        stack=[dict(actions=[a],future=[])]
        _,actions,future=review_step(stack,dict(op='undo'),None,True)
        self.assertEqual(build(*actions)['totals'],before['totals'])
        stack.append(dict(actions=actions,future=future))
        _,actions,_=review_step(stack,dict(op='redo'),None,True)
        self.assertEqual(build(*actions),h)
        self.t.rep['circuits'].append(dict(panel='P1',code='D',method='FC'))
        changed=self.t.build(self.move,dict(op='circuit',id=self.t.f.native,code='D',reason='用户归属',confirmed=True))
        self.assertEqual({m['circuit'] for m in changed['materials']},{'D'})
        self.assertEqual(D(changed['totals']['SC20']),D('1.3'))

    def test_switch_on_registered_lighting_plan(self):
        light=deepcopy(self.view)
        light.update(sheet='L1',frame='L',origin=[20,20])
        light['lines']=light['lines'][:1]
        light['lines'][0].update(id='ls1',sheet='L1',edge='LE1',contacts=[[],['K1']])
        self.view['lines'][0]['contacts']=[[],[]]
        self.t.f.drawing['views'].append(light)
        self.device.update(category='多联开关',aliases=[['L1','K1']],projections=[['L1','K1',[1200,100]]])
        a=dict(self.move,sheet='L1',registration=['L',[20,20],1,None])
        h=self.t.build(a)
        self.assertEqual(h['totals'],self.before['totals'])
        self.assertEqual(D(h['routes'][-1]['m']),D('1.3'))
        self.assertEqual(self.t.f.readback(h)['model']['device_edits'][self.uid]['view_mm'],[1520,120,None])
        self.device['projections'].append(['S1','U1',[1200,100]])
        self.device['aliases'].append(['S1','U1'])
        with self.assertRaises(ValueError):
            self.t.build(a)

    def test_new_snapped_leg_after_move_follows_next_offset_only(self):
        # First move the existing end +300. A later attached manual leg starts there.
        hand=dict(self.t.draw,points=[[1500,100],[1500,1100]],snap_ends=[dict(uid=self.uid),None],steps=[])
        second=dict(self.move,start=[1500,100],target=[1500,400])
        h=self.t.build(self.move,hand,second)
        self.assertEqual(D(h['routes'][-1]['m']),D('.7'))
        self.assertEqual(h['routes'][-1]['segments'][0]['local'][0],[1500,400])

    def test_height_after_move(self):
        op=dict(op='mount_rule',id=self.uid,mode='single',height='0.6',point='底边',datum='完成面',
                confirmed=True,reason='修改高度')
        h=self.t.build(self.terminal,self.move,op)
        self.assertEqual(D(h['totals']['SC20']),D('2'))
        record=self.t.f.readback(h)
        v,=[p for p in record['model']['budget_paths'] if p['kind']=='竖向']
        self.assertEqual(v['xyz_mm'],[[1500,100,8900],[1500,100,9600]])

    def test_excel_offline_and_replay(self):
        from openpyxl import load_workbook
        h=self.t.build(self.move)
        with TemporaryDirectory() as tmp:
            export(Path(tmp),[h])
            b=load_workbook(BytesIO((Path(tmp)/BOOK).read_bytes()))
            self.assertIn('设备位置调整',b.sheetnames)
            self.assertIn(1500,list(b['设备位置调整'].values)[-1])
            self.assertIn('device_edits',(Path(tmp)/MAP).read_text(encoding='utf8'))
        for case in ['device','path','history']:
            bad=deepcopy(h)
            if case=='device':
                bad['device_edits'][self.uid]['to_local_mm'][0]+=1
            elif case=='history':
                bad['adjustments']=[]
            else:
                bad['routes'][0]['segments'][0]['local'][1][1]+=1
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.t.f.readback(bad)

    def test_copy_new_exclude(self):
        copy=dict(self.move,mode='copy',new_id='b'*32,path='only')
        new=dict(copy,id='a'*32,mode='new',category='厨房插座',target=[700,300],start=None)
        new.pop('new_id')
        h=self.t.build(copy,new,dict(self.move,mode='exclude',path='only',target=self.move['start']))
        self.assertEqual(len(h['device_edits']),3)
        self.assertTrue(h['device_edits'][self.uid]['excluded'])
        self.assertEqual(h['equipment'],self.before['equipment'])
        self.assertEqual(h['materials'],self.before['materials'])
