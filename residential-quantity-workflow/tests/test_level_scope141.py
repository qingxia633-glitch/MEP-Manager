"""V1.4.1 · independent metre truth and replay at the public review boundary."""
from decimal import Decimal as D
from unittest import TestCase

from copy import deepcopy
import test_vertical_v141 as base
import test_device_move as motion
from socket_budget import key_of
import manual_quantity as mq
from editor_levels import describe
from review_model import model


class LocalEvidence(TestCase):
    def setUp(self):
        v=self.v=base.Vertical141()
        v.setUp()
        self.end=dict(v.end,reference_confirmed=True)
        self.rule=dict(v.rule,height='0.300')
        self.build=v.build

    def edit(self,h,**kwargs):
        a=dict(op='height',id=self.end['id'],event=h['events'][-1]['id'],height='0.500',
               finish='9',confirmed=True,reason='独立预算端口',independent_height=True)
        return dict(a,**kwargs)

    def test_unpaired_local(self):
        for zone in ('卫生间','阳台','厨房','卧室'):
            self.v.dev['room']=zone
            for drop in ('0.25','0','-0.05'):
                self.v.t.rep['levels']['drop_m']=drop
                for method in ('FC','CC','FC/WC','CC、WC'):
                    self.v.t.rep['circuits'][0]['method']=method
                    for x in [dict(slab='8.65'),dict(slab='8.95'),dict(finish='8.95')]:
                        with self.subTest(zone=zone,drop=drop,method=method,x=x),self.assertRaises(ValueError):
                            self.build(dict(self.rule,top='11.8',**x),self.end)

    def test_scoped_pair(self):
        self.v.t.rep['levels']['drop_m']='0.250'
        for patch,mm in [(dict(slab='8.65',finish='8.95'),600),
                         (dict(slab='8.65',reuse='finish'),650),
                         (dict(finish='8.95',reuse='slab'),350),
                         (dict(slab='8.95',finish='9'),350),
                         (dict(slab='8.65',finish='8.95',height='0'),300)]:
            with self.subTest(patch=patch):
                h=self.build(dict(self.rule,**patch),self.end)
                mq.recheck(h)
                p=model(h)['budget_paths'][-1]
                self.assertEqual(D(p['m'])*1000,mm)
                self.assertEqual(abs(p['xyz_mm'][0][2]-p['xyz_mm'][1][2]),mm)
                self.assertIsNone(p['physical_axis'])
                self.assertIn('level_sources',p['installation'])

    def test_reuse_must_be_specific(self):
        for args in [dict(slab='8.65',reuse='slab'),dict(reuse='finish'),
                     dict(slab='8.65',reuse=True),dict(slab='8.65',finish='9',reuse='finish')]:
            with self.subTest(args=args),self.assertRaises(ValueError):
                self.build(dict(self.rule,**args),self.end)
        self.v.t.rep['levels'].pop('finish_m')
        with self.assertRaises(ValueError):
            self.build(dict(self.rule,slab='8.65',reuse='finish'),self.end)

    def test_reject_silent_finish_override(self):
        a=self.edit(self.build(self.end),finish='8.95')
        with self.assertRaises(ValueError):
            self.build(self.end,a)

    def test_hold_override_on_device_change(self):
        a=self.edit(self.build(self.end))
        h=self.build(self.end,a,self.rule)
        p=describe(h)[self.end['id']]['vertical']['parts'][0]
        self.assertEqual((D(p['m']),D(p['device_height_m']),D(p['height_m'])),(D('.6'),D('.3'),D('.5')))
        self.assertTrue(p['override'])
        mq.recheck(h)
        restore=self.edit(h,op='end_restore')
        self.assertEqual(D(self.build(self.end,a,self.rule,restore)['totals']['SC20']),D('1.4'))
        h['events'][-1]['height_override']=None
        with self.assertRaises(ValueError):mq.recheck(h)

    def test_adjust_local_baseline_keep_end(self):
        a=self.edit(self.build(self.end))
        rule=dict(self.rule,slab='8.65',finish='8.95')
        h=self.build(self.end,a,rule)
        self.assertEqual(D(h['events'][-1]['design']['m']),D('.8'))
        self.assertEqual(D(self.build(self.end,a,rule,dict(rule,mode='restore_all'))['totals']['SC20']),D('1.4'))

    def test_independent_three_ends(self):
        a=dict(self.v.draw(1),snap_ends=[dict(uid=self.v.uid,direction='进'),None])
        b=dict(a,id='2'*32,name='乙',points=[[200,500],[200,1500]],
               snap_ends=[dict(uid=self.v.uid,direction='出',independent=True),None])
        c=dict(b,id='3'*32,name='丙',points=[[200,500],[1200,1500]])
        h=self.build(a,b,c)
        v=next(e for e in h['events'] if e.get('budget_direction')=='进')
        edit=self.edit(h,id=a['id'],event=v['id'])
        x=self.build(a,b,c,edit,dict(self.rule,height='0.6'))
        mq.recheck(x)
        self.assertEqual([D(e['design']['m']) for e in x['events'] if e['kind']=='vertical'],[D('.6'),D('.7'),D('.7')])

    def test_location_change(self):
        t=motion.Motion()
        t.setUp()
        rule=dict(self.rule,id=t.uid,slab='8.65',finish='8.95')
        seq=[rule,dict(t.terminal,reference_confirmed=True)]
        with self.assertRaises(ValueError):t.t.build(*seq,dict(t.move,room='另一房间'))
        h=t.t.build(*seq,dict(t.move,levels_confirmed=True))
        mq.recheck(h)
        self.assertEqual(D(h['events'][-1]['design']['m']),D('.600'))

    def test_relink_pending_move(self):
        t=motion.Motion()
        t.setUp()
        pending=dict(t.move,path='only',room='阳台')
        sync=dict(t.move,start=pending['target'],room='阳台')
        with self.assertRaisesRegex(ValueError,'标高'):t.t.build(t.terminal,pending,sync)
        with self.assertRaisesRegex(ValueError,'标高'):
            t.t.build(t.terminal,dict(t.move,target=t.move['start'],room='卫生间'))
        mq.recheck(t.t.build(t.terminal,pending,dict(sync,levels_confirmed=True)))

    def test_gap_vertex_and_endpoint(self):
        t,add,gap,move=prepare('draw')
        for points in [[[1220,20],[1220,100],[1220,300]],[[1220,20],[1220,100]],
                       [[1220,100],[1280,100]]]:
            with self.subTest(points=points),self.assertRaises(ValueError):
                t.build(add,gap,dict(move,points=points))

    def test_no_unlocated_replacement(self):
        rise=dict(op='independent_rise',id=self.end['id'],edge='E1',signed='-0.25',station='0.4',
                  confirmed=True,reason='单独升降')
        with self.assertRaises(ValueError):
            self.build(rise,self.v.t.ch)

    def test_native_restoration_cannot_cancel_device_change(self):
        t=self.v.t
        rows=[dict(m,event='v',kind='竖向',device='U1',m='0.40') for m in t.rep['materials']]
        design=dict(kind='竖向',edge='E1',m='0.40',start_m='8.90',stop_m='9.30',end=1)
        t.rep['events'].append(dict(t.rep['events'][0],id='v',kind='vertical',device='U1',
                          design=design,material=key_of([{k:v for k,v in m.items() if k!='members'} for m in rows])))
        t.rep['materials'].extend(rows)
        t.rep['totals']={'SC20':'1.4','BV 4mm²':'1.4'}
        restore=dict(op='restore_line',id=self.end['id'],reason='恢复线')
        with self.assertRaises(ValueError):self.build(self.v.rule,restore)
        rule=dict(self.rule,slab='8.65',finish='8.95')
        h=self.build(rule)
        self.assertEqual(D(h['events'][-1]['design']['m']),D('.60'))
        self.assertEqual(D(self.build(rule,dict(self.rule,mode='reset'))['totals']['SC20']),D('1.4'))

    def test_other_sheet_source_ids(self):
        alias=deepcopy(self.v.t.f.drawing['views'][0])
        alias.update(sheet='设备定位',frame='f2')
        for line in alias['lines']:line.update(sheet=alias['sheet'],branch_area=None,area=None)
        self.v.t.f.drawing['views'].append(alias)
        h=self.build(self.end)
        info=self.v.t.f.readback(h)
        self.assertEqual({(v['sheet'],v['id']) for v in info['source_paths']},
                         {(r['sheet'],s['id']) for r in h['routes'] for s in r['segments']})

    def test_box_offset_is_applied_once(self):
        self.v.dev['category']='配电箱'
        for point,offset,mm in [('底边','0.12',420),('中心','-0.12',180)]:
            h=self.build(dict(self.rule,point=point,box_height='0.50',offset=offset),self.end)
            p=self.v.t.f.readback(h)['model']['budget_paths'][-1]['vertical_basis']
            self.assertEqual(D(p['measured_height_m'])*1000,mm)
            self.assertEqual(D(p['height_m']),D('.3'))
            self.assertEqual(D(p['m'])*1000,mm+100)

    def test_override_export(self):
        h=self.build(self.end,self.edit(self.build(self.end)))
        record=self.v.t.f.readback(h)
        p=record['model']['budget_paths'][-1]['vertical_basis']
        self.assertEqual(p['height_source'],'独立端部')
        self.assertEqual(D(p['device_height_m']),D('.3'))
        self.assertEqual(D(p['height_m']),D('.5'))
        self.assertEqual(record['vertical_by_route'][self.end['id']]['parts'][0],p)

    def test_height_not_millimetres(self):
        with self.assertRaises(ValueError):self.build(self.end,self.edit(self.build(self.end),height='300'))

    def test_gap_dependencies(self):
        for kind in ['cross_off','side_off','draw','cross_ok','side_ok','only']:
            t,add,gap,move=prepare(kind)
            for seq in ([add,gap,move],[move,add,gap],[add,move,gap]):
                with self.subTest(kind=kind):
                    if kind in ('cross_ok','side_ok','only'):
                        h=t.build(*seq)
                        mq.recheck(h)
                        self.assertEqual(len([e for e in h['events'] if e['kind']=='gap']),1)
                    else:
                        with self.assertRaisesRegex(ValueError,'留白'):
                            t.build(*seq)


def prepare(which):
    x=motion.Motion()
    x.setUp()
    t=x.t
    v=x.view
    a,b=v['lines']
    on_side=which.startswith('side')
    start=[200,100] if on_side else [1250,200]
    a['contacts']=[['U1'],[]] if on_side else [[],[]]
    x.device['projections']=[['S1','U1',start]]
    b.update(group=a['group'],branch=a['branch'],local=[[1300,100],[2300,100]],native=[[1300,100,0],[2300,100,0]])
    v.update(gaps=[dict(edges=['E1','E2'],status='confirmed',cross='X',length=0.1)])
    v['lines'].append(dict(b,edge='X',id='cross',branch_area='A',area='A',group='gx',branch='gx',
        contacts=[[],[]] if on_side else [[],['U1']],length=.18,
        local=[[1250,20],[1250,200]],native=[[1250,20,0],[1250,200,0]]))
    t.rep['lines']=deepcopy(v['lines'])
    r=next(y for y in t.build()['routes'] if 'E1' in y['edges'])
    add=dict(t.ch,id=r['id'],edge='E2',add_edge=True)
    gap=dict(t.ch,id=r['id'],gap=['E1','E2'])
    targets={'cross_off':[1550,200],'cross_ok':[1250,500],'side_off':[200,400],'side_ok':[500,100],'only':[1550,200]}
    if which=='draw':
        move=dict(t.draw,points=[[1220,20],[1220,300]],steps=[],rise='0')
    else:
        move=dict(x.move,start=start,target=targets[which],path='only' if which=='only' else 'keep')
    return t,add,gap,move
