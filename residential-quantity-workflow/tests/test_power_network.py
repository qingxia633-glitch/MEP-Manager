"""Synthetic contact paths and independent hand quantities. No installed data."""
from copy import deepcopy
from decimal import Decimal as D
import unittest
import test_manual_audit as fixture
from socket_budget import key_of
from power_network import network, confirm


class CircuitAudit(unittest.TestCase):
    def setUp(self):
        f = self.f = fixture.ManualAudit()
        f.setUp()
        rep = f.report
        rep['levels'] = dict(finish_m='9',slab_m='8.9')
        rep['circuits'][0].update(purpose='普通插座',breaker='C20',sheet='图甲',
            wire='BV 3×4',pipe='SC20',targets='E1')
        row = rep['materials'][0]
        rep['materials'].extend(dict(row,unit='单线米',core=c,spec='BV 4mm²') for c in ('L','N','PE'))
        rep['events'][0]['material'] = key_of([{k:v for k,v in m.items() if k!='members'} for m in rep['materials']])
        rep['totals']['BV 4mm²']='3'
        v=self.v=f.drawing['views'][0]
        v.update(snapshot='s1',dxf='synthetic.dxf',project='合成',building='A',floor='1',
                 origin=[0,0],texts=[[700,300,'C',100,0]],text_paths=[['T']],
                 references=[dict(handle='T',path=['T'],kind='引线',local=[[700,300],[700,100]])])
        l1,l2=v['lines']
        v['lines'].append(dict(l2,id='line3',branch='g3',group='g3',edge='E3'))
        for i,(line,a,b) in enumerate(zip(v['lines'],('P1','U','V'),('U','V','W'))):
            x=i*1200
            local=[[200+x,100],[1200+x,100]]
            line.update(contacts=[[a],[b]],local=local,native=[p+[0] for p in local],
                        layer='电',parent=[],owner='2',contact_evidence=[
                            dict(device=k,end=j,error=0,path=[k,'port'+str(j)]) for j,k in enumerate((a,b))])
            rep['equipment'].append(dict(id=b,source='图例'+b,sheet='S1',category='普通五孔',model='插座',extra=None,pending=None,no=i+1,room=None,box=None,junction=None,panel=None,
                area='A',aliases=[],legend_id='L',conditional=1,mount=['底边距地0.3m安装'],decision='原独立审核'))
        rep['lines']=deepcopy(v['lines'])

    def choice(self,kind,*edits):
        return next(x for x in network(self.f.build(*edits))['suggestions'] if x['kind']==kind)

    def test_uncertain_contact_breaks_suggestion_chain(self):
        self.v['lines'][1]['contact_evidence'][0]['error']=.5
        self.f.report['lines']=deepcopy(self.v['lines'])
        self.assertFalse(network(self.f.build())['suggestions'])

    def test_graphic_shared_or_many_faces_requires_distinct_review(self):
        original=deepcopy(self.v['lines'])
        for mode in ('same','many'):
            self.v['lines']=deepcopy(original)
            contact=self.v['lines'][1]['contact_evidence']
            if mode=='same':
                contact[0]['path']=['U','port1']
            else:
                contact.append(dict(device='U',end=0,error=0,path=['U','another']))
            self.f.report['lines']=deepcopy(self.v['lines'])
            q=self.choice('分组水平')
            action=dict(q['edit'],confirmed=True)
            with self.assertRaises(ValueError):
                self.f.build(action)
            accepted=self.f.build(dict(action,graphic_review=True))
            self.assertEqual(D(accepted['totals']['SC20']),3)
            self.assertFalse(any(i.get('device')=='U' for s in network(accepted)['suggestions'] for i in s['items']))

    def test_ambiguous_rise_across_contact_both_orders(self):
        a=dict(self.choice('分组水平')['edit'],confirmed=True)
        q=next(x for x in network(self.f.build(a))['suggestions'] if x['kind']=='设备端'
               and x['items'][0]['device']=='U' and x['items'][0]['edge']=='E2')
        b=dict(q['edit'],confirmed=True)
        for rise,steps in [('0.4',[]),('0',['-0.4'])]:
            change=dict(self.f.change,pipe='SC20',pipes=1,steps=steps,rise=rise,allowance='0')
            with self.assertRaises(ValueError):
                self.f.build(a,b,change)
            self.assertFalse(any(x['kind']=='设备端' and x['items'][0]['device']=='U'
                                 for x in network(self.f.build(a,change))['suggestions']))

    def test_modified_height_does_not_offer_original_height(self):
        a=dict(self.choice('分组水平')['edit'],confirmed=True)
        b=dict(next(x for x in network(self.f.build(a))['suggestions'] if x['kind']=='设备端'
                    and x['items'][0]['device']=='U')['edit'],confirmed=True)
        e=next(e for e in self.f.build(a,b)['events'] if e.get('power_port'))
        change=dict(op='height',id=b['id'],event=e['id'],reason='调整',confirmed=True,finish='9',height='1.2')
        after=network(self.f.build(a,b,change))
        self.assertFalse(any(i.get('device')=='U' for x in after['suggestions'] for i in x['items']))
        self.assertTrue(any(i.get('device')=='V' for x in after['suggestions'] for i in x['items']))

    def test_single_terminal_obeys_witness_scope(self):
        from manual_quantity import describe
        entry=dict(op='terminal',id=self.f.native,edge='E1',end=1,device='U',direction='进',
                   confirmed=True,reason='逐端核验',normal_floor=True)
        lines=deepcopy(self.v['lines'])
        for change in ['ok','missing','offset','shared']:
            self.v['lines']=deepcopy(lines)
            e=self.v['lines'][0]['contact_evidence']
            if change=='missing':
                e.pop()
            if change=='offset':
                e[1]['error']=.5
            if change=='shared':
                e[1]['path']=['U','port0']
            self.f.report['lines']=deepcopy(self.v['lines'])
            p=describe(self.f.build())[self.f.native]['proposals']
            self.assertEqual(next(x['allowed'] for x in p if x['device']=='U'),change=='ok')
            if change=='ok':
                self.assertEqual(D(self.f.build(entry)['totals']['SC20']),D('1.4'))
            else:
                with self.assertRaises(ValueError):
                    self.f.build(entry)

    def test_unproved_intermediate_use_cannot_propagate(self):
        self.f.report['equipment'][0].update(pending='用途待核',conditional=0)
        self.assertFalse(network(self.f.build())['suggestions'])

    def test_review_first(self):
        q=self.choice('分组水平')
        self.assertFalse(q['edit']['confirmed'])
        self.assertEqual(D(q['delta']['SC20']),2)
        self.assertEqual(D(q['delta']['BV 4mm²']),6)
        with self.assertRaises(ValueError):
            self.f.build(q['edit'])
        a=dict(q['edit'],confirmed=True)
        h=self.f.build(a)
        self.assertEqual(D(h['totals']['SC20']),3)
        self.assertEqual(D(h['totals']['BV 4mm²']),9)
        self.assertEqual(network(h)['circuits'][0]['totals'],h['totals'])
        with self.assertRaises(ValueError):
            self.f.build(a,a)
        self.assertEqual(self.f.readback(h)['materials'],h['materials'])

    def test_direct_rejection_is_atomic(self):
        q=self.choice('分组水平')
        a=dict(q['edit'],confirmed=True)
        for item in (dict(a,ids=a['ids'][::-1]),dict(a,code='C2'),dict(a,confirmed=1),
                     dict(a,wire='BV 10mm²'),dict(a,id='other')):
            h=self.f.build()
            before=deepcopy(h)
            with self.assertRaises(ValueError):
                confirm(h,{},item)
            self.assertEqual(before,h)
        for field,value in [('unit','m'),('floor','9'),('panel','X'),('snapshot','other')]:
            h=self.f.build()
            h['scope'][field]=value
            with self.assertRaises(ValueError):
                confirm(h,{},a)

    def test_contact_competition(self):
        self.v['lines'][1]['contacts'][0].append('other')
        self.assertFalse(any(q['kind']=='分组水平' for q in network(self.f.build())['suggestions']))

    def test_changed_drawing(self):
        q=self.choice('分组水平')
        self.v['lines'][2]['native'][0][0]+=1
        with self.assertRaises(ValueError):
            self.f.build(dict(q['edit'],confirmed=True))

    def test_unknown_and_legacy(self):
        self.assertFalse(network({})['suggestions'])
        h=self.f.build()
        h['mirror']=True
        self.assertFalse(network(h)['suggestions'])
        self.f.report['equipment'][0]['mount']=[]
        self.assertFalse(any(q['kind']=='设备端' for q in network(self.f.build())['suggestions']))

    def test_reserved_and_specialty(self):
        self.f.report['equipment'][1]['model']='天然气插座'
        self.assertFalse(any('水平' in q['kind'] for q in network(self.f.build())['suggestions']))

    def test_two_ports(self):
        a=dict(self.choice('分组水平')['edit'],confirmed=True)
        b=dict(self.choice('分组端高',a)['edit'],confirmed=True)
        h=self.f.build(a,b)
        # P1 is outside the device schedule. U in/out, V in/out, W in alone.
        self.assertEqual(D(h['totals']['SC20']),D('5.0'))
        self.assertEqual(D(h['totals']['BV 4mm²']),D('15'))
        self.assertEqual(self.f.readback(h)['materials'],h['materials'])
        with self.assertRaises(ValueError):
            self.f.build(a,b,b)
        self.assertFalse(network(h)['circuits'][0]['complete'])

    def test_same_nested_contact_is_not_two_ports(self):
        a=dict(self.choice('分组水平')['edit'],confirmed=True)
        self.v['lines'][1]['contact_evidence'][0]['path']=['U','port1']
        with self.assertRaises(ValueError):
            self.f.build(a)
        self.assertFalse(any(q['kind']=='设备端' for q in network(self.f.build())['suggestions']))

    def test_unlocated_blocks(self):
        a=dict(self.f.change,method='FC',pipe='SC20',pipes=1,rise='0.4',steps=[],allowance='0')
        h=self.f.build(a)
        self.assertFalse(any(q['kind']=='设备端' for q in network(h)['suggestions']))
    def test_unprojected_port_or_tip_aborts_group(self):
        a=dict(self.choice('分组水平')['edit'],confirmed=True)
        self.v['references'][0]['local'][1][1]+=0.5
        with self.assertRaises(ValueError):
            self.f.build(a)
        self.assertFalse(network(self.f.build())['suggestions'])

    def test_competing_anchors(self):
        self.v['texts'].append([3020,300,'X1',100,0])
        self.v['text_paths'].append(['foreign'])
        self.v['references'].append(dict(handle='foreign',path=['foreign'],kind='引线',local=[[3020,300],[3020,100]]))
        self.assertFalse(network(self.f.build())['suggestions'])

    def test_historical_binding_change(self):
        q=self.choice('分组水平')
        h=self.f.build()
        h['materials'][0]['m']='3'
        with self.assertRaises(ValueError):
            confirm(h,{},dict(q['edit'],confirmed=True))

    def test_edited_or_extra_approval_token(self):
        q=self.choice('分组水平')
        h=self.f.build()
        h['drawing']['views'][0]['references'][0]['local'][1]=[750,100]
        with self.assertRaises(ValueError):
            confirm(h,{},dict(q['edit'],confirmed=True))

    def test_cut_preserves_port_and_stock(self):
        a=dict(self.choice('分组水平')['edit'],confirmed=True)
        b=dict(self.choice('分组端高',a)['edit'],confirmed=True)
        result=self.f.build(a,b)
        split=dict(op='split',id=result['routes'][1]['id'],edge='E2',at=.5,reason='对照分段')
        h=self.f.build(a,b,split)
        self.assertEqual(D(h['totals']['SC20']),5)
        self.assertEqual(self.f.readback(h)['materials'],h['materials'])

    def test_alias_ambiguity_is_held(self):
        rep=self.f.report
        rep['equipment'].append(dict(rep['equipment'][0],id='dup',aliases=[['S1','U']]))
        self.assertFalse(any(q['kind']=='分组水平' for q in network(self.f.build())['suggestions']))

    def test_rename_after_group_preserves_quantities(self):
        action=dict(self.choice('分组水平')['edit'],confirmed=True)
        h=self.f.build(action)
        rename=dict(op='device',id=h['equipment'][0]['uid'],name='核对名称',reason='只改名称')
        renamed=self.f.build(action,rename)
        self.assertEqual(renamed['materials'],h['materials'])
        self.assertEqual(renamed['equipment'][0]['name'],'核对名称')

    def test_budget_position_after_ports_keeps_original_geometry(self):
        self.f.report['equipment'][0]['point']=[1300,100]
        horizon=dict(self.choice('分组水平')['edit'],confirmed=True)
        height=dict(self.choice('分组端高',horizon)['edit'],confirmed=True)
        h=self.f.build(horizon,height)
        device=h['equipment'][0]
        move=dict(op='device',id=device['uid'],name=device['name'],reason='试摆',
                  placement=dict(sheet='S1',from_local_mm=[1300,100],to_local_mm=[1300,300]))
        changed=self.f.build(horizon,height,move)
        self.assertEqual(changed['events'],h['events'])
        self.assertEqual(changed['materials'],h['materials'])
        self.assertEqual(changed['equipment'][0]['point'],[1300,100])
        self.assertEqual(changed['equipment'][0]['budget_placement']['to_local_mm'],[1300,300])
