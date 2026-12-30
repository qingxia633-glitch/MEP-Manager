"""Synthetic only. Independent dimensions are in integer millimetres."""
from decimal import Decimal as D
from itertools import product
import unittest

import test_editor_v13 as fixture
import editor_levels as levels
import manual_quantity as mq
from review_routes import make


class Vertical141(unittest.TestCase):
    def setUp(self):
        self.t=fixture.Editor()
        self.t.setUp()
        self.end=self.t.endpoint()
        self.dev=self.t.rep['equipment'][0]
        self.dev.update(projections=[['S1','U1',[200,500]]])
        self.build=self.t.build
        self.uid=self.build()['equipment'][0]['uid']
        self.rule=dict(op='mount_rule',id=self.uid,mode='single',reason='合成安装设置',confirmed=True,
                       height='0.6',point='底边',datum='完成面')

    def proposal(self,*actions):
        return levels.describe(self.build(*actions))[self.end['id']]['proposals'][0]

    def draw(self,n=2,method='FC',mm=3200):
        self.t.rep['equipment']=[self.dev,dict(self.dev,id='D2',aliases=[['S1','U2']],no=2,
            projections=[['S1','U2',[200+mm,500]]])]
        self.t.f.drawing['views'][0]['lines'][0]['contacts']=[[],[]]
        ends=[dict(uid=d['uid'],direction='出' if not i else '进') if i<n else None
              for i,d in enumerate(self.build()['equipment'])]
        return dict(self.t.draw,points=[[200,500],[200+mm,500]],pipes=1,steps=[],method=method,snap_ends=ends)

    def test_equivalent_spellings(self):
        for value in ['0.3m','0.3米','0.30m','300mm',' 0.3 m ','３００ＭＭ','0.3M','300毫米','30厘米','30cm']:
            with self.subTest(value=value):
                self.dev['mount']=['底边距地'+value+'安装']
                self.assertEqual(D(self.proposal()['m']),D('.4'))
                self.assertEqual(D(self.build(self.end)['totals']['SC20']),D('1.4'))

    def test_conflicts_and_uncertainty(self):
        for raw in ['底边距地0.3-0.5m','除底边距地0.3m','底边距地约300毫米','非底边距地0.3m安装',
                    '底边距地0.3m安装，卫生间除外','底边距地0 3m','底边距地1mm至300mm','底边距地300',
                    '底边距地30cm?','安装高度0.3m','距地0.3m','底边距地-1m','底边距地300mm或400mm']:
            self.dev['mount']=[raw]
            with self.subTest(raw=raw),self.assertRaises(ValueError):
                self.build(self.end)

    def test_point_and_datum(self):
        self.dev['mount']=['安装高度：中心距结构面，３００毫米。']
        p=self.proposal()
        self.assertEqual(p['installation']['point'],'中心')
        self.assertEqual(D(p['m']),D('.3'))
        with self.assertRaises(ValueError):
            self.build(self.end)
        h=self.build(dict(self.end,reference_confirmed=True))
        self.assertEqual(D(h['totals']['SC20']),D('1.3'))

    def test_calculations_and_replay(self):
        for count,pipe,wire in [(1,'3.6','10.8'),(2,'4','12')]:
            draw=self.draw(count)
            h=self.build(draw)
            self.assertEqual(D(h['totals']['SC25']),D(pipe))
            self.assertEqual(D(h['totals']['BV 4mm²']),D(wire)+1)
            mq.recheck(h)
            self.assertEqual(self.t.f.readback(h)['totals'],h['totals'])

    def test_combinations(self):
        for mm,pipes,cores,method in product([100,250,350,750,1200],[1,2],[2,3,5],['FC','CC/WC']):
            with self.subTest(mm=mm,pipes=pipes,cores=cores,method=method):
                self.dev['mount']=[f'底边距完成面{mm}毫米']
                draw=dict(self.draw(2,method),pipes=pipes,cores=cores)
                self.t.rep['levels']['top_m']='11.700'
                h=self.build(draw)
                expected=D(3200+2*(mm+100 if method=='FC' else 2700-mm))/1000
                self.assertEqual(D(h['totals']['SC25']),pipes*expected)
                self.assertEqual(D(h['totals']['BV 4mm²']),cores*expected+1)
                terminals=[D(e['design']['signed_m']) for e in h['events'] if e['kind']=='vertical']
                self.assertEqual(len(terminals),2)
                self.assertEqual(sum(terminals),0)
                mq.recheck(h)

    def test_wrong_snap(self):
        draw=self.draw()
        for args in [dict(points=[[201,500],[3400,500]]),dict(snap_ends=draw['snap_ends'][::-1]),
                     dict(sheet='S2'),dict(steps=['.4']),dict(rise='0.4')]:
            with self.subTest(args=args),self.assertRaises(ValueError):
                self.build(dict(draw,**args))
        self.t.rep['equipment'][1]['projections']=[['S1','U2',[200,500]]]
        with self.assertRaises(ValueError):
            self.build(draw)

    def test_wall_jump(self):
        x=self.draw(0,'WC',100)
        x['snap_ends']=[dict(uid=d['uid']) for d in self.build()['equipment']]
        h=self.build(x)
        self.assertEqual(D(h['totals']['SC25']),D('.1'))
        self.assertFalse(any(p['allowed'] for p in levels.describe(h)[x['id']]['proposals']))
        self.dev['mount']=['底边距地0.55米安装']
        h=self.build(x)
        p=next(p for p in levels.describe(h)[x['id']]['proposals'] if p['allowed'])
        self.assertEqual(D(p['m']),D('.25'))
        a=dict(self.end,edge=p['edge'],id=x['id'],end=p['end'],device=p['device'],reference_confirmed=True)
        self.assertEqual(D(self.build(x,a)['totals']['SC25']),D('.35'))

    def test_top_and_local(self):
        self.t.rep['circuits'][0]['method']='CC'
        self.assertIsNone(self.proposal()['m'])
        a=dict(self.rule,top='11.8')
        b=dict(self.end,reference_confirmed=True)
        h=self.build(a,b)
        self.assertEqual(D(h['totals']['SC20']),D('3.2'))
        e=h['events'][-1]
        self.assertEqual(D(e['design']['signed_m']),D('-2.2'))
        h=self.build(a,b,dict(op='height',event=e['id'],id=b['id'],height='1.1',finish='9',
                              reason='合成改高',confirmed=True))
        self.assertEqual(D(h['totals']['SC20']),D('2.7'))
        mq.recheck(h)
        self.t.rep['circuits'][0]['method']='FC'
        self.assertEqual(D(self.proposal(dict(self.rule,slab='8.65',reuse='finish'))['m']),D('.95'))

    def test_rule_and_restore(self):
        h=self.build(self.end,self.rule)
        self.assertEqual(D(h['totals']['SC20']),D('1.7'))
        mq.recheck(h)
        h=self.build(self.end,self.rule,dict(self.rule,mode='reset'))
        self.assertEqual(D(h['totals']['SC20']),D('1.4'))
        h['mount_rules']={self.uid:dict(self.rule)}
        with self.assertRaises(ValueError):
            mq.recheck(h)

    def test_deferred_and_foreign(self):
        a=dict(op='note',id=self.end['id'],status='暂缓',name='暂缓线路',reason='未核')
        for actions in [(a,self.end),(self.end,a,self.rule),(dict(self.rule,id='foreign'),)]:
            with self.assertRaises(ValueError):
                self.build(*actions)
        self.t.f.drawing['views'][0]['mirror']={'offset':10000}
        h=make(self.t.rep,self.t.f.drawing,True,None,[])
        b=dict(self.end,id=h['routes'][0]['id'])
        with self.assertRaises(ValueError):
            make(self.t.rep,self.t.f.drawing,True,None,[b])
        after=make(self.t.rep,self.t.f.drawing,True,None,[dict(b,mirror_confirmed=True,reference_confirmed=True)])
        self.assertEqual(D(after['totals']['SC20']),D('1.4'))

    def test_three_ports_and_occupancy(self):
        a=dict(self.draw(1),snap_ends=[dict(uid=self.uid,direction='进'),None])
        b=dict(a,id='2'*32,name='第二段',points=[[200,500],[200,1500]],
               snap_ends=[dict(uid=self.uid,direction='出',independent=True),None])
        c=dict(b,id='3'*32,name='第三段',points=[[200,500],[1200,1500]])
        for patch in [dict(direction='进',independent=True),dict(direction='出'),dict(direction='出',independent=1)]:
            with self.assertRaises(ValueError):
                self.build(a,dict(b,snap_ends=[dict(patch,uid=self.uid),None]))
        h=self.build(a,b,c)
        three=[e for e in h['events'] if e['kind']=='vertical']
        self.assertEqual(sorted(e['budget_direction'] for e in three),['出','出','进'])
        restored=self.build(a,b,c,self.rule)
        self.assertEqual([D(e['design']['m']) for e in restored['events'] if e['kind']=='vertical'],[D('.7')]*3)
        mq.recheck(restored)

    def test_default_missing_only(self):
        self.draw()
        self.dev['mount']=[]
        a=dict(self.rule,mode='default',ids=[self.uid])
        h=self.build(a)
        self.assertEqual(D(levels.installation(h,h['equipment'][0])['height_m']),D('.6'))
        self.assertEqual(D(levels.installation(h,h['equipment'][1])['height_m']),D('.3'))
        with self.assertRaises(ValueError):
            self.build(dict(a,ids=[d['uid'] for d in h['equipment']]))
        mq.recheck(h)

    def test_rise_cancel_restore(self):
        h=self.build(self.end)
        v=h['events'][-1]
        edit=dict(op='height',id=self.end['id'],event=v['id'],height='0.75',finish='9',
                  confirmed=True,reason='改高')
        raised=self.build(self.end,edit)
        reset=dict(edit,op='end_restore',event=raised['events'][-1]['id'])
        self.assertEqual(self.build(self.end,edit,reset)['totals'],h['totals'])
        cancel=dict(reset,op='end_cancel')
        self.assertEqual(self.build(self.end,edit,cancel)['totals'],self.build()['totals'])
        rise=dict(op='independent_rise',id=self.end['id'],edge='E1',signed='-0.25',station='0.4',
                  confirmed=True,reason='单独升降')
        y=self.build(self.end,rise)
        self.assertEqual(D(y['totals']['SC20']),D('1.65'))
        self.assertEqual(y['events'][-1]['design']['signed_m'],'-0.25')
        self.assertEqual(self.t.f.readback(y)['totals'],y['totals'])
        for z in [rise,dict(rise,station='1'),dict(rise,station='0'),dict(rise,confirmed=False)]:
            with self.assertRaises(ValueError):
                self.build(self.end,rise,z)

    def test_rule_box(self):
        self.dev['category']='配电箱'
        self.assertFalse(self.proposal()['allowed'])
        a=dict(self.rule,box_height='0.4',offset='0.2')
        self.assertEqual(D(self.proposal(a)['m']),D('.9'))
        with self.assertRaises(ValueError):
            self.build(dict(a,offset='-0.1'))

    def test_ambiguous_attribute(self):
        self.dev['installation_attributes']=['底边距地0.5m安装']
        self.assertFalse(self.proposal()['allowed'])
        self.dev['mount']=[]
        self.assertEqual(D(self.proposal()['m']),D('.6'))

    def test_nonnumeric_compatibility_characters(self):
        for raw in ['底边距地³00mm','底边距地⓪.3m','底边距地0.3m²']:
            self.dev['mount']=[raw]
            self.assertFalse(self.proposal()['allowed'])

    def test_unwired_estimate(self):
        self.t.rep['events']=[]
        self.t.rep['materials']=[]
        self.t.rep['totals']={}
        self.t.rep['circuits'][0]['method']='FC'
        p=self.proposal()
        self.assertFalse(p['allowed'])
        self.assertIsNone(p['m'])
        self.assertEqual(D(p['target_m'])-D(p['slab_m']),D('0.4'))
