"""Exercise the public replay path with independent hand-computed quantities."""
from decimal import Decimal as D
import unittest

import test_editor_v13 as fixture
import manual_quantity as mq


class TrialDevice(unittest.TestCase):
    def test_projection_only(self):
        t=fixture.Editor()
        t.setUp()
        t.endpoint()
        t.rep['equipment'][0]['projections']=[['S1','U1',[1200,100]]]
        before=t.build()
        d=before['equipment'][0]
        p=dict(sheet='S1',from_local_mm=[1200,100],to_local_mm=[1300,200])
        op=dict(op='device',id=d['uid'],name=d['name'],reason='试摆',placement=p)
        after=t.build(op)
        self.assertEqual(after['equipment'][0]['budget_placement']['to_local_mm'],[1300,200])
        for k in ('events','totals','materials'):
            self.assertEqual(after[k],before[k])
        for wrong in (dict(sheet='S2'), dict(from_local_mm=[1500,20]),dict(to_local_mm=[-100,100]),
                      dict(to_local_mm=[True,11]),dict(to_local_mm=[200,200,200])):
            with self.assertRaises(ValueError):
                t.build(dict(op,placement={**p,**wrong}))


    def test_clear_requires_prior_value_and_never_edits_levels(self):
        t=fixture.Editor()
        t.setUp()
        t.endpoint()
        before=t.build()
        d=before['equipment'][0]
        edit=dict(op='device',id=d['uid'],name=d['name'],height='0.68',reason='只作参照')
        old=t.build(edit)
        self.assertEqual(old['equipment'][0]['trial_height'],'0.68')
        empty=dict(edit,height=None)
        self.assertEqual(t.build(edit,empty)['equipment'][0]['trial_height'],'0.68')
        clear=dict(empty,clear_height='0.68')
        h=t.build(edit,clear)
        self.assertNotIn('trial_height',h['equipment'][0])
        for key in ('events','totals','materials','levels'):
            self.assertEqual(h[key],before[key])
        for bad in (dict(clear,height='0.7'),dict(clear,clear_height='0.81'),dict(clear,clear_height=None)):
            with self.assertRaises(ValueError):
                t.build(edit,bad)


class PortLedger(unittest.TestCase):
    def setUp(self):
        self.t = fixture.Editor()
        self.t.setUp()
        self.a = self.t.endpoint()
        self.x = dict(self.t.ch,pipe='SC20',pipes=1,cores=1,method='FC/WC',rise='0.6')
        self.cut = dict(op='split',id=self.t.f.native,edge='E1',at=.5,reason='拆分')

    def test_sister_manual_rise_needs_location(self):
        h=self.t.build(self.x,self.cut)
        target=next(r for r in h['routes'] if 'U1'in r['contacts'])
        again=dict(self.x,id=target['id'])
        with self.assertRaises(ValueError):
            self.t.build(self.x,self.cut,again)
        self.assertEqual(D(self.t.build(self.x,self.cut,dict(again,rise='0'))['totals']['SC20']),D('1.6'))

    def test_merged_unlocated_adder_requires_unmerge(self):
        h=self.t.build(dict(self.x,rise='0'),self.cut)
        ids=[r['id'] for r in h['routes'] if r.get('parent_route')]
        join=dict(op='merge',id=ids[0],ids=ids,name='恢复',reason='复核')
        self.assertEqual(len(ids),2)
        self.t.build(dict(self.x,rise='0'),self.cut,join)
        with self.assertRaises(ValueError):
            self.t.build(dict(self.x,rise='0'),self.cut,join,dict(self.x,id=ids[0]))

    def choice(self,*steps):
        h=self.t.build(*steps)
        r=next(v for v in h['routes'] if 'U1' in v['contacts'])
        e=next(v for v in h['events'] if v['kind']=='manual')
        return dict(self.a,op='resolve_rise',id=r['id'],edge=r['edges'][-1],event=e['id'],mode='replace')

    def test_replace_after_cut(self):
        act=self.choice(self.x,self.cut)
        h=self.t.build(self.x,self.cut,act)
        self.assertEqual(D(h['totals']['SC20']),D('1.4'))
        self.assertEqual(self.t.f.readback(h)['totals'],h['totals'])
        with self.assertRaises(ValueError):
            self.t.build(self.x,self.cut,act,act)

    def test_replace_before_cut(self):
        act=self.choice(self.x)
        self.assertEqual(D(self.t.build(self.x,act,self.cut)['totals']['SC20']),D('1.4'))

    def test_stale_source_rejected(self):
        with self.assertRaises(ValueError):
            self.t.build(self.x,self.cut,self.choice(self.x))

    def test_wrong_end_rejected(self):
        with self.assertRaises(ValueError):
            self.t.build(self.x,dict(self.choice(self.x),end=0))

    def test_other_branch_rejected(self):
        b=dict(self.t.draw,points=[[300,300],[300,800]],rise='0.6',steps=[])
        act=dict(self.choice(b),id=self.a['id'],edge='E1')
        with self.assertRaises(ValueError):
            self.t.build(b,act)

    def test_independent_transition_and_inlet(self):
        x=dict(self.x,rise='0',steps=['-0.05'])
        act=dict(self.choice(x),mode='independent',station='0.75')
        h=self.t.build(x,act,self.a,self.cut)
        self.assertEqual(D(h['totals']['SC20']),D('1.45'))
        step,= [v for v in h['events'] if v.get('station_m')]
        self.assertEqual(D(step['station_m']),D('0.25'))
        self.assertEqual(step['edge'],'E1·2')
        self.assertEqual(step['design']['signed_m'],'-0.05')
        self.assertEqual(self.t.f.readback(h)['totals'],h['totals'])

    def test_independent_requires_real_interior(self):
        x=dict(self.x,rise='0',steps=['0.05'])
        for station in ('','0','-1','1','NaN','1.1'):
            with self.subTest(station=station), self.assertRaises(ValueError):
                self.t.build(x,dict(self.choice(x),mode='independent',station=station))

    def test_two_separate_terminals(self):
        d=self.t.rep['equipment'][0]
        self.t.rep['equipment'].append(dict(d,id='D2',no=2,aliases=[['S1','U2']]))
        self.t.f.drawing['views'][0]['lines'][0]['contacts'][0]=['U2']
        h=self.t.build(dict(self.x,rise='0'),self.a,dict(self.a,end=0,device='U2',direction='出'))
        self.assertEqual(D(h['totals']['SC20']),D('1.8'))
        self.assertEqual({D(e['design']['signed_m']) for e in h['events'] if e['kind']=='vertical'}, {D('.4'),D('-.4')})


class BatchScope(unittest.TestCase):
    def setUp(self):
        import test_power_network
        t=test_power_network.CircuitAudit()
        t.setUp()
        self.build=t.f.build
        self.horizon=dict(t.choice('分组水平')['edit'],confirmed=True)
        self.height=dict(t.choice('分组端高',self.horizon)['edit'],confirmed=True)

    def test_group_confirmation_is_not_a_device_height_exception(self):
        h=self.build(self.horizon,self.height)
        guide=mq.describe(h)
        pair=[(k,p) for k,v in guide.items() for p in v['vertical']['parts'] if p['device']=='U']
        self.assertEqual(len(pair),2)
        k,p=pair[0]
        self.assertEqual(set(p['batch']['设备']),{x['event'] for _,x in pair})
        x=dict(op='batch_height',scope='设备',ids=p['batch']['设备'],id=k,event=p['event'],
               height='0.5',finish=p['finish_m'],reason='同一设备两个独立端',confirmed=True)
        revised=self.build(self.horizon,self.height,x)
        for spec,delta in [('SC20','.4'),('BV 4mm²','1.2')]:
            self.assertEqual(D(revised['totals'][spec])-D(h['totals'][spec]),D(delta))
        with self.assertRaises(ValueError):
            self.build(self.horizon,self.height,dict(x,ids=[p['event']]))

    def test_selected_batch_exact_members(self):
        h=self.build(self.horizon)
        ids=[r['id'] for r in h['routes'] if r['circuit']=='C']
        self.assertEqual(len(ids),3)
        a=dict(op='selected_material',ids=ids[1:],code='C',sheet='S1',pipe='PC25',pipes=1,
               wire='BV 4mm²',cores=3,method='FC',confirmed=True,replace_specs=True,reason='仅框中两段',
               allowance='0',steps=[],rise=None)
        revised=self.build(self.horizon,a)
        self.assertEqual(D(revised['totals']['SC20']),1)
        self.assertEqual(D(revised['totals']['PC25']),2)
        self.assertEqual(D(revised['totals']['BV 4mm²']),9)
        mq.recheck(revised)
        for patch in (dict(ids=[]),dict(ids=ids+[ids[0]]),dict(sheet='S2'),dict(code='D'),
                      dict(ids=['other']),dict(op='batch_material')):
            with self.assertRaises(ValueError):
                self.build(self.horizon,dict(a,**patch))

    def test_group_update_cannot_extend_to_gap(self):
        t=fixture.Editor()
        t.setUp()
        t.pair(True)
        v=t.f.drawing['views'][0]
        b=v['lines'][1]
        b.update(local=[[1300,100],[2300,100]],native=[[1300,100,0],[2300,100,0]])
        v.update(gaps=[dict(edges=['E1','E2'],status='confirmed',cross='X',length=.1)])
        v['lines'].append(dict(b,edge='X',id='cross',branch_area='B',area='B',length=.2,
                               local=[[1250,0],[1250,200]],native=[[1250,0,0],[1250,200,0]]))
        r,=t.build()['routes']
        x=dict(t.ch,id=r['id'],edge='E2',add_edge=True,pipe='SC20',pipes=1,cores=1)
        for op in ('selected_material','batch_material'):
            change=dict(t.ch,op=op,ids=[r['id']],sheet='S1',replace_specs=True,pipe='SC20',pipes=1,cores=1)
            self.assertEqual(t.build(x,change)['totals'],t.build(x)['totals'])
            with self.subTest(kind=op),self.assertRaises(ValueError):
                t.build(x,dict(change,gap=['E1','E2']))

    def test_batch_deferral_survives_note(self):
        h=self.build(self.horizon)
        r=h['routes'][0]
        a=dict(op='note',name=r['name'],id=r['id'],status='暂缓',reason='材料未定')
        b=dict(a,status='备注',reason='待核')
        for op in ('selected_material','batch_material'):
            x=dict(op=op,ids=[t['id'] for t in h['routes']],code='C',sheet='S1',pipe='PC25',
                   pipes=1,wire='BV 4mm²',cores=3,method='FC',confirmed=True,replace_specs=True,
                   reason='整组试算',allowance='0',steps=[],rise=None)
            with self.subTest(kind=op),self.assertRaises(ValueError):
                self.build(self.horizon,a,b,x)
            reopened=self.build(self.horizon,a,b,dict(b,status='重新打开'),x)
            self.assertEqual(D(reopened['totals']['PC25']),3)

    def test_summary_label_cannot_split_identical_device_heights(self):
        h=self.build(self.horizon,self.height)
        k,p=next((k,p) for k,v in mq.describe(h).items() for p in v['vertical']['parts'] if p['device']=='U')
        change=dict(op='manual',id=k,edge=p['edge'],code='C',sheet='S1',pipe='SC20',pipes=1,
                    wire='BV 4mm²',cores=3,method='FC',confirmed=True,reason='原样保存本段',
                    steps=[],rise='0',allowance='0')
        h2=self.build(self.horizon,self.height,change)
        self.assertEqual(h2['totals'],h['totals'])
        part=next(v for v in mq.describe(h2)[k]['vertical']['parts'] if v['device']=='U')
        self.assertEqual(len(part['batch']['设备']),2)

    def test_pending_member_not_overwritten_from_merge(self):
        ids=['1'*32,'2'*32]
        change=dict(code='C',sheet='S1',pipe='SC20',pipes=2,wire='BV 4mm²',cores=3,
                    method='FC',confirmed=True,reason='框选试验',steps=[],rise=None,allowance='0')
        actions=[dict(change,op='manual',id=k,name='试线'+str(i),
                      points=[[400+500*i,800],[900+500*i,800]]) for i,k in enumerate(ids)]
        actions+=[dict(op='note',id=ids[1],name='试线1',status='暂缓',reason='待核'),
                  dict(op='merge',id=ids[0],ids=ids,name='分量核查',reason='核查')]
        self.build(*actions)
        with self.assertRaises(ValueError):
            self.build(*actions,dict(change,op='selected_material',ids=ids[:1],pipes=1))

    def test_native_part_uses_segment_not_mixed_route_summary(self):
        h=self.build(self.horizon,self.height)
        # Project the same two ends as original (no later confirmation) for the display guide.
        for e in h['events']:
            e.pop('terminal_binding',None)
        for m in h['materials']:
            if m['kind']=='竖向':
                m['manual']=False
        h['routes'][1]['method']='分段见明细'
        both=[p for v in mq.describe(h).values() for p in v['vertical']['parts'] if p['device']=='U']
        self.assertEqual([len(p['batch']['设备']) for p in both],[2,2])

    def test_paired_boxes_group_only_one_reciprocal_projection(self):
        h=self.build(self.horizon,self.height)
        boxes=[d for d in h['equipment'] if d['id'] in ('U','V')]
        self.assertEqual(len(boxes),2)
        for i,d in enumerate(boxes):
            d.update(id=str(i),sheet='设备表',point=[100+200*i,0],
                     aliases=[['S1','U'],['S1','V']],
                     projections=[['S1','U',[100,0]],['S1','V',[300,0]]])
        def counts():
            return [(len(p['batch']['设备']),len(p['batch']['住户'])) for v in mq.describe(h).values()
                    for p in v['vertical']['parts'] if p['device']=='U']
        self.assertEqual(counts(),[(2,2),(2,2)])
        boxes[0]['point']=[300,0]
        self.assertEqual(counts(),[(1,1),(1,1)])
