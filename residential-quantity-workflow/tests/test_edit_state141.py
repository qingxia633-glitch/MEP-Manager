"""V1.4.1 editing contracts, exercised through reconstruction and delivery."""
import unittest
import test_editor_v13 as fx
import manual_quantity as mq
from decimal import Decimal as D

common=dict(code='C',sheet='S1',pipe='SC25',pipes=2,wire='BV 4mm²',cores=3,method='FC',confirmed=True,reason='框选试验',steps=[],rise=None,allowance='0')
ids=['1'*32,'2'*32]
x,y=ids
p=dict(common,op='manual',id=x,name='甲',points=[[200,500],[1200,500],[2200,500]])
q=dict(p,id=y,name='乙',points=[[2200,500],[3200,500]])
merge=dict(op='merge',id=x,ids=ids,name='核查',reason='合并')
pause=dict(op='note',id=x,name='核查',reason='材料未定',status='暂缓')
un=dict(op='unmerge',id=x,reason='拆回')
batch=dict(common,op='selected_material',ids=ids,pipe='PC25',pipes=1)

seq=[p,q,merge,pause]
again=dict(pause,status='重新打开')
note=dict(pause,status='备注',reason='复核材料')


class State(unittest.TestCase):
    def setUp(self):
        self.t=fx.Editor()
        self.t.setUp()
        self.build=self.t.build
        self.edge=self.build(p)['routes'][-1]['edges']
        self.cut=dict(op='split',id=x,edge=self.edge[0],at=1,reason='分界')
        self.edit=dict(common,id=x,op='manual',edge=self.edge[1])

    def test_batch_after_unmerge(self):
        for op in ('selected_material','batch_material'):
            with self.subTest(op=op),self.assertRaisesRegex(ValueError,'暂缓'):
                self.build(*seq,un,dict(batch,op=op))

    def test_notes_persist(self):
        h=self.build(*seq,note,un)
        for r in h['routes'][-2:]:
            self.assertTrue(mq.deferred(r))
            self.assertIn('复核材料',r['remark'])
            self.assertIn('材料未定',r['remark'])
        self.assertEqual(D(self.t.f.readback(h)['totals']['SC25']),6)

    def test_explicit_open(self):
        h=self.build(*seq,note,again,un,batch)
        self.assertEqual(D(h['totals']['PC25']),3)
        self.assertNotIn('SC25',h['totals'])

    def test_member_boundaries(self):
        for group in ([x],[y],[x,y]):
            prefix=[p,q]+[dict(pause,id=k,name=k[:5]) for k in group]
            h=self.build(*prefix,merge,un,merge,un)
            self.assertEqual({r['id'] for r in h['routes'] if mq.deferred(r)},set(group))
            restored=self.build(*prefix,merge,again,un,batch)
            self.assertEqual(D(restored['totals']['PC25']),3)

    def test_repeated_round_trip(self):
        h=self.build(*seq,un,merge,again,pause,un,self.cut)
        self.assertEqual(sum(bool(mq.deferred(r)) for r in h['routes']),3)
        self.assertEqual(D(h['totals']['SC25']),6)

    def test_frozen_line(self):
        for a in (self.edit,dict(un,op='remove_quantity'),dict(un,op='restore_line'),
                  dict(un,op='reshape',points=[[200,500],[1300,500]])):
            with self.subTest(op=a['op']),self.assertRaisesRegex(ValueError,'暂缓'):
                self.build(*seq,un,a)

    def test_new_terminal_frozen(self):
        a=self.t.endpoint()
        with self.assertRaisesRegex(ValueError,'暂缓'):
            self.build(dict(pause,id=a['id']),a)

    def test_whole_does_not_erase(self):
        a=self.t.endpoint()
        for rise in ('0','0.4'):
            with self.subTest(rise=rise),self.assertRaisesRegex(ValueError,'设备端'):
                self.build(a,dict(self.t.ch,pipe='SC20',pipes=1,cores=1,method='FC/WC',rise=rise))

    def test_horizontal_retains(self):
        a=self.t.endpoint()
        for change in (dict(rise=None),dict(rise='0',horizontal_only=True)):
            h=self.build(a,dict(self.t.ch,pipe='SC20',pipes=1,cores=1,method='FC/WC',**change))
            self.assertEqual(D(h['totals']['SC20']),D('1.4'))
            self.assertEqual(mq.describe(h)[a['id']]['vertical']['parts'][0]['device'],'U1')

    def test_uniform(self):
        self.assertEqual(self.build(p,self.edit)['routes'][-1]['method'],'FC')

    def test_mixed_and_split(self):
        a=dict(self.edit,method='CC')
        self.assertEqual(self.build(p,a)['routes'][-1]['method'],'分段见明细')
        h=self.build(p,a,self.cut)
        self.assertEqual([r['method'] for r in h['routes'][-2:]],['FC','CC'])
        self.assertEqual(self.t.f.readback(h)['totals'],h['totals'])

    def test_explicit_duplicate_before_cycle(self):
        op=self.t.relation('connect')
        for repeated in (op,dict(op,relation='分支'),dict(op,id=op['target'],target=op['id'])):
            with self.subTest(edit=repeated),self.assertRaisesRegex(ValueError,'连接重复'):
                self.build(op,repeated)

    def test_reopen_power_eligibility(self):
        import test_power_network as fixture
        t=fixture.CircuitAudit()
        t.setUp()
        h=t.f.build()
        tag=dict(pause,id=h['routes'][1]['id'])
        ids=lambda h:{tuple(q['edit']['ids']) for q in fixture.network(h)['suggestions']}
        self.assertNotEqual(ids(h),ids(t.f.build(tag)))
        self.assertEqual(ids(h),ids(t.f.build(tag,dict(tag,status='重新打开'))))

    def test_deferred_before_side_effects(self):
        h=self.build(*seq,un)
        before=list(h['materials'])
        with self.assertRaisesRegex(ValueError,'暂缓'):
            mq.update(h,h['prior'],self.edit)
        self.assertEqual(before,h['materials'])

    def test_batch_refuses_before_recursion(self):
        with self.assertRaisesRegex(ValueError,'包含已暂缓'):
            self.build(*seq,un,batch)

    def test_real_device_projection_method(self):
        from test_editor_v14 import BatchScope
        k=BatchScope()
        k.setUp()
        h=k.build(k.horizon,k.height)
        for e in h['events']:
            e.pop('terminal_binding',None)
        for row in h['materials']:
            if row['kind']=='竖向':
                row['manual']=False
        h['routes'][1]['method']='分段见明细'
        import editor_levels
        g=editor_levels.describe(h)
        self.assertEqual([len(v['batch']['设备']) for r in g.values()
                          for v in r['vertical']['parts'] if v['device']=='U'],[2,2])

    def port_pair(self):
        end=self.t.endpoint()
        self.t.rep['equipment'][0]['projections']=[['S1','U1',[1200,100]]]
        h=self.build()
        uid=h['equipment'][0]['uid']
        move=dict(op='device_move',id=uid,home=h['uid'],sheet='S1',registration=['f',[10,10],1,None],
                  mode='move',path='keep',start=[1200,100],target=[1500,100],reason='移动',confirmed=True)
        arm=dict(self.t.draw,steps=[],rise=None,allowance='0',pipe='SC20',pipes=1,cores=1,method='FC/WC',
                 points=[[1200,100],[1200,1100]],snap_ends=[dict(uid=uid,direction='出',independent=True),None])
        return end,move,arm

    def test_moved_occupancy_in_both_orders(self):
        end,move,arm=self.port_pair()
        draw=dict(arm,points=[move['start'],move['target']],snap_ends=[None,None])
        self.assertEqual(D(self.build(move)['totals']['SC20']),D('1.3'))
        for pair in ((move,draw),(draw,move)):
            with self.assertRaisesRegex(ValueError,'重合|占用'):
                self.build(*pair)

    def test_shared_anchor_agreement(self):
        end,move,arm=self.port_pair()
        edit=dict(op='height',id=end['id'],event=self.build(end)['events'][-1]['id'],
                  height='1.3',finish='9',confirmed=True,reason='核对高度')
        self.assertEqual(D(self.build(end,arm)['totals']['SC20']),D('2.8'))
        for pair in ((edit,arm),(arm,edit)):
            with self.assertRaisesRegex(ValueError,'高度'):
                self.build(end,*pair)

    def test_port_reuse_across_segments(self):
        from copy import deepcopy
        _,move,arm=self.port_pair()
        one,two=self.t.f.drawing['views'][0]['lines']
        one['contact_evidence']=[dict(end=1,device='U1',error=0,path=['U1','A'])]
        two.update(local=[[1200,100],[1200,1100]],native=[[1200,100,0],[1200,1100,0]],contacts=[['U1'],[]],
                   contact_evidence=[dict(end=0,device='U1',error=0,path=['U1','A'])])
        self.t.rep['lines']=[deepcopy(one),deepcopy(two)]
        second={k:v for k,v in arm.items() if k not in ('points','name','snap_ends')}
        second.update(id=self.build()['routes'][1]['id'])
        with self.assertRaisesRegex(ValueError,'端口'):
            self.build(second,move)
        two['contact_evidence'][0]['path']=['U1','B']
        self.t.rep['lines'][1]=deepcopy(two)
        self.assertEqual(D(self.build(second,move)['totals']['SC20']).quantize(D('.001')),D('2.344'))

    def test_excluded_no_reroute(self):
        _,move,_=self.port_pair()
        ex=dict(move,mode='exclude',path='only',target=move['start'])
        with self.assertRaisesRegex(ValueError,'排除'):
            self.build(ex,move)
        self.assertEqual(D(self.build(ex,dict(ex,mode='include'),move)['totals']['SC20']),D('1.3'))

    def test_missing_after_exclusion(self):
        r=self.build()['routes'][1]
        self.assertTrue(r['missing'])
        drop=dict(op='remove_quantity',id=r['id'],reason='排除')
        mark=dict(op='note',id=r['id'],name='缺失',reason='复核',status='确认排除')
        reopen=dict(mark,status='重新打开')
        split=dict(op='split',id=r['id'],edge='E2',at=0.5,reason='切分')
        with self.assertRaisesRegex(ValueError,'未收|漏收'):
            self.build(drop,mark,reopen,split)
        self.assertTrue(self.build(drop,mark,reopen)['routes'][1]['missing'])

    def test_restore_position_of_excluded_line(self):
        end,move,_=self.port_pair()
        drop=dict(op='remove_quantity',id=end['id'],reason='不计')
        back=dict(move,mode='restore',start=move['target'],target=move['start'])
        h=self.build(move,drop,back)
        self.assertFalse(h['materials'])
        self.assertEqual(h['routes'][0]['state'],'人工排除')
        self.assertEqual(D(self.build(move,drop,back,dict(drop,op='restore_line'))['totals']['SC20']),1)

    def test_one_contact_end(self):
        self.t.endpoint()
        r=self.build()['routes'][0]
        name=self.build()['equipment'][0]['name']
        self.assertEqual(r['end'],name)
        self.assertNotEqual(r['start'],name)

    def test_vertical_sheet_references(self):
        from openpyxl import Workbook
        from review_delivery import model, _paths
        end=self.t.endpoint()
        uid=self.build()['equipment'][0]['uid']
        self.t.rep['circuits'][0]['method']='CC'
        rule=dict(op='mount_rule',id=uid,mode='single',reason='核实安装',confirmed=True,
                  height='0.6',point='底边',datum='完成面',top='11.8',slab='8.75',reuse='finish')
        h=self.build(rule,dict(end,reference_confirmed=True))
        b=Workbook()
        _paths(b,[h],'试算',{h['uid']:model(h)})
        row=list(b['竖向与升降'].values)[-1]
        self.assertEqual(D(str(row[14])),D('8.75'))
        self.assertEqual(row[19],'进')
        self.assertEqual(D(str(row[20])),D('11.8'))

    def test_prior_notes_replay(self):
        end=self.t.endpoint()
        for ops in [[],[end]]:
            h=self.build(dict(note,id=end['id']),*ops)
            self.t.f.readback(h)
            h['adjustments'][0]['status']='暂缓'
            with self.assertRaisesRegex(ValueError,'备注|暂缓'):
                self.t.f.readback(h)
        h=self.build(dict(pause,id=end['id']),dict(note,id=end['id']))
        h['routes'][0]['tags']=[]
        with self.assertRaisesRegex(ValueError,'备注|暂缓'):
            self.t.f.readback(h)

    def test_actual_method_after_rotation(self):
        _,move,_=self.port_pair()
        a=dict(move,path='orthogonal',target=[1800,900])
        b=dict(move,start=a['target'],target=a['target'],rotation=15)
        h=self.build(a,b)
        self.assertEqual(h['device_edits'][a['id']]['method'],'orthogonal')
        with self.assertRaisesRegex(ValueError,'折点'):
            self.build(a,dict(b,path='manual',via=[[350,800]]))

    def test_original_anchor_no_silent_manual_path_loss(self):
        _,move,_=self.port_pair()
        for path in ('manual','slide','orthogonal','orthogonal_y'):
            back=dict(move,start=move['target'],target=move['start'],path=path)
            if path=='manual':
                back['via']=[[350,800]]
            with self.subTest(path=path),self.assertRaisesRegex(ValueError,'原位'):
                self.build(move,back)

    def test_native_port_proof(self):
        end,move,_=self.port_pair()
        line=self.t.f.drawing['views'][0]['lines'][0]
        ok=dict(end=1,error=0.0,path=['U1','A'],device='U1')
        for action in (end,move):
            line['contact_evidence']=[ok,dict(ok)]
            self.build(action)
            for invalid in (dict(error=-100),dict(error=False),dict(path=['U1','']),
                            dict(path=['U1',None]),dict(path=['U1',' A']),dict(end=True),dict(end=1.0)):
                for values in ([dict(ok,**invalid)],[ok,dict(ok,**invalid)]):
                    line['contact_evidence']=values
                    with self.subTest(action=action['op'],proof=values),self.assertRaises(ValueError):
                        self.build(action)

    def test_group_drop_and_ends(self):
        from test_power_network import CircuitAudit
        from power_network import network
        t=CircuitAudit()
        t.setUp()
        def ports(*edits):
            return [q['edit'] for q in network(t.f.build(*edits))['suggestions']
                    if q['kind']=='设备端' and q['items'][0]['device']=='U']
        g=dict(t.choice('分组水平')['edit'],confirmed=True)
        a=dict(ports(g)[0],confirmed=True)
        b=dict(ports(g,a)[0],confirmed=True)
        h=t.f.build(g,a,b)
        event=next(e for e in h['events'] if e.get('power_port'))
        rid=next(m['route'] for m in h['materials'] if m['event']==event['id'])
        adjust=dict(op='height',id=rid,event=event['id'],reason='改进端',confirmed=True,finish='9',height='1.2')
        with self.subTest('端部一致'),self.assertRaisesRegex(ValueError,'高度'):
            t.f.build(g,a,b,adjust)
        self.assertFalse(ports(g,a,adjust))
        t.f.report['levels']['drop_m']='0.2'
        with self.subTest('局部标高缺失'):
            self.assertFalse(ports(g))

    def test_snap_not_confirmed(self):
        _,_,arm=self.port_pair()
        for k in ('confirmed','reference_confirmed','normal_floor'):
            with self.subTest(k=k), self.assertRaises(ValueError):
                self.build(dict(arm,snap_ends=[dict(arm['snap_ends'][0],**{k:False}),None]))
