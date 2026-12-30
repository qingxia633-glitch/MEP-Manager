"""Isolated conditional editing, fresh household per case. Imported fixture, no inherited test IDs."""
from copy import deepcopy
from decimal import Decimal as D
import json
import unittest

import test_manual_audit as fixture
from socket_budget import key_of
import manual_quantity as mq


class Editor(unittest.TestCase):
    def setUp(self):
        self.f = fixture.ManualAudit()
        self.f.setUp()
        self.build = self.f.build
        self.draw = dict(self.f.draw, steps=['-0.250', '+0.250'], rise=None, allowance='0')
        self.ch = dict(self.f.change, steps=[], rise='0', allowance='0')
        self.rep = self.f.report

    def complete(self):
        row = self.rep['materials'][0]
        self.rep['materials'].append(dict(row, unit='单线米', core='芯1', spec='BV 4mm²'))
        self.rep['events'][0]['material'] = key_of([{k:v for k,v in x.items() if k!='members'}
                                                   for x in self.rep['materials']])
        self.rep['totals']['BV 4mm²']='1'

    def pair(self, group):
        a,b=self.f.drawing['views'][0]['lines']
        b.update(local=[[1200,100],[2200,100]],native=[[1200,100,0],[2200,100,0]])
        if group:
            b.update(group=a['group'],branch=a['branch'])
        self.rep['lines'].append(deepcopy(b))
        self.complete()
        return self.build()['routes']

    def test_partial_stays_partial(self):
        r,=self.pair(True)
        h=self.build(dict(self.ch, id=r['id']))
        self.assertEqual({m['edge'] for m in h['materials']},{'E1'})
        self.assertEqual(h['routes'][0]['state'],'部分计量')
        self.assertEqual(D(h['totals']['SC25']),2)

    def test_mixed_requires_explicit_decision(self):
        x=dict(self.draw,points=[[300,300],[300,800],[2800,800]],rise='0')
        r=self.build(x)['routes'][-1]
        local=dict(self.ch,id=x['id'],edge=r['edges'][0],pipe='PC20')
        with self.assertRaises(ValueError):
            self.build(x,local,dict(self.ch,id=x['id']))

    def test_sign_roundtrip(self):
        h=self.build(dict(self.draw,rise='0'))
        self.assertEqual([e['design'].get('signed_m') for e in h['events']
                          if e['design']['kind']=='高差'], self.draw['steps'])
        self.assertEqual(D(h['totals']['SC25']),11)
        self.assertEqual(D(h['totals']['BV 4mm²']),D('16.5'))
        self.assertEqual(self.f.readback(h)['events'], h['events'])

    def test_unresolved_height(self):
        h=self.build(dict(self.draw,steps=[]))
        self.assertIsNone(mq.describe(h)[self.draw['id']]['vertical']['m'])
        self.assertEqual(D(h['totals']['SC25']),10)

    def test_confirmed_vertical(self):
        self.complete()
        rows=[dict(m,event='v',kind='竖向',device='D1',m='0.85') for m in self.rep['materials']]
        design=dict(kind='竖向',edge='E1',m='0.85',start_m='9.75',stop_m='8.90',end=0)
        self.rep['events'].append(dict(self.rep['events'][0],id='v',kind='vertical',device='D1',
                                 design=design,material=key_of([{k:v for k,v in x.items() if k!='members'} for x in rows])))
        self.rep['materials'].extend(rows)
        self.rep.update(levels=dict(slab_m='8.90',finish_m='9.00'),totals={'SC20':'1.85','BV 4mm²':'1.85'})
        with self.assertRaises(ValueError):
            self.build()
        self.f.drawing['views'][0]['lines'][0]['contacts']=[['D1'],[]]
        v=mq.describe(self.build())[self.f.native]['vertical']
        self.assertEqual(v['status'],'已自动计算')
        self.assertEqual(D(v['parts'][0]['signed_m']),D('-0.85'))
        self.assertEqual(D(v['parts'][0]['height_m']),D('0.75'))
        x=dict(op='height',id=self.f.native,event='v',height='1.25',finish='9.00',reason='合成端',confirmed=True)
        h=self.build(x)
        self.assertEqual(D(h['totals']['SC20']),D('2.35'))
        self.assertEqual(D(mq.describe(h)[self.f.native]['vertical']['parts'][0]['signed_m']),D('-1.35'))
        self.assertEqual(self.f.readback(h)['materials'],h['materials'])
        with self.assertRaises(ValueError):
            self.build(dict(x,id=self.f.missing))

    def test_wrong_scope_unit(self):
        self.rep['scope']['unit']='m'
        self.rep['events'][0]['scope']=key_of(self.rep['scope'])
        with self.assertRaises(ValueError):
            self.build(dict(self.draw,rise='0'))


    def test_add_missing_edge_once(self):
        r,=self.pair(True)
        x=dict(self.ch,id=r['id'],edge='E2',add_edge=True)
        h=self.build(x)
        self.assertEqual({m['edge'] for m in h['materials']},{'E1','E2'})
        self.assertEqual(D(h['totals']['SC20']),1)
        self.assertEqual(D(h['totals']['SC25']),2)
        with self.assertRaises(ValueError):
            self.build(x,x)

    def test_add_gap_once(self):
        self.pair(True)
        view=self.f.drawing['views'][0]
        b=view['lines'][1]
        b.update(local=[[1300,100],[2300,100]],native=[[1300,100,0],[2300,100,0]])
        view.update(gaps=[dict(edges=['E1','E2'],status='confirmed',cross='X',length=0.1)])
        # Keep the original missing-crosser case as a rejection, then supply its crossing line.
        pending,=self.build()['routes']
        with self.assertRaises(ValueError):
            self.build(dict(self.ch,id=pending['id'],edge='E2',add_edge=True),
                       dict(self.ch,id=pending['id'],gap=['E1','E2']))
        view['lines'].append(dict(b,edge='X',id='cross',branch_area='B',area='B',length=.2,
                                  local=[[1250,0],[1250,200]],native=[[1250,0,0],[1250,200,0]]))
        r,=self.build()['routes']
        x=dict(self.ch,id=r['id'],edge='E2',add_edge=True)
        g=dict(self.ch,id=r['id'],gap=['E1','E2'])
        with self.assertRaises(ValueError):
            self.build(g)
        h=self.build(x,g)
        self.assertEqual(D(h['totals']['SC25']),D('2.2'))
        self.assertEqual(len([e for e in h['events'] if e['kind']=='gap']),1)
        self.assertEqual(self.f.readback(h)['totals'],h['totals'])
        with self.assertRaises(ValueError):
            self.build(x,g,g)
        with self.assertRaises(ValueError):
            self.build(x,g,dict(g,reason='重提不同说明'))

    def test_different_mirror(self):
        x=dict(self.ch,id=self.f.native)
        with self.assertRaises(ValueError):
            fixture.make(self.rep,self.f.drawing,True,None,[x])

    def test_material_change_protects_missing(self):
        r,=self.pair(True)
        x=dict(self.ch,id=r['id'],edge='E2')
        with self.assertRaises(ValueError):
            self.build(x)
        h=self.build(dict(x,edge='E1'))
        self.assertEqual({m['edge'] for m in h['materials']},{'E1'})


    def relation(self,op='merge'):
        a,b=self.pair(False)
        if op=='merge':
            return dict(op=op,id=a['id'],ids=[b['id'],a['id']],name='通路',reason='合成直线')
        return dict(op=op,id=a['id'],target=b['id'],relation='接续',reason='合成接续')

    def test_merge_unmerge(self):
        act=self.relation()
        before=self.build()
        h=self.build(act)
        r,=h['routes']
        self.assertEqual(r['state'],'部分计量')
        self.assertEqual(set(r['members']),set(act['ids']))
        self.assertEqual(self.f.readback(h)['totals'],before['totals'])
        self.assertEqual(h['events'],before['events'])
        rev=self.build(dict(act,ids=list(reversed(act['ids']))))
        self.assertEqual(rev['routes'],h['routes'])
        un=dict(op='unmerge',id=r['id'],reason='核查')
        back=self.build(act,un)
        self.assertEqual(back['materials'],before['materials'])
        self.assertEqual(back['events'],before['events'])
        with self.assertRaises(ValueError):
            self.build(act,act)
        with self.assertRaises(ValueError):
            self.build(dict(act,ids=act['ids']*2))
        with self.assertRaises(ValueError):
            self.build(dict(act,ids=[act['id'],'跨户']))

    def test_merge_preserves_edit_and_original_limit(self):
        act=self.relation()
        change=dict(self.ch,id=act['id'])
        h=self.build(act,change)
        self.assertEqual({m['edge'] for m in h['materials']},{'E1'})
        self.assertEqual(h['routes'][0]['state'],'部分计量')
        add=dict(change,edge='E2',add_edge=True,pipe='PC25')
        un=dict(op='unmerge',id=act['id'],reason='各自核对')
        out=self.build(act,change,add,un)
        self.assertEqual(D(out['totals']['SC25']),2)
        self.assertEqual(D(out['totals']['PC25']),2)
        self.assertEqual(self.f.readback(out)['totals'],out['totals'])

    def test_connect_idempotent_bound(self):
        act=self.relation('connect')
        a,b=self.build()['routes']
        suggestion=mq.describe(self.build())[a['id']]['next'][0]
        self.assertEqual(suggestion['id'],b['id'])
        self.assertEqual(D(suggestion['distance_m']),0)
        h=self.build(act)
        self.assertEqual(h['routes'][0]['links'][0]['target'],b['id'])
        self.assertEqual(h['events'],self.build()['events'])
        self.assertEqual(self.f.readback(h)['totals'],self.build()['totals'])
        with self.assertRaises(ValueError):
            self.build(act,act)
        with self.assertRaises(ValueError):
            self.build(act,dict(act,relation='分支'))
        with self.assertRaises(ValueError):
            self.build(act,dict(act,id=act['target'],target=act['id']))
        with self.assertRaises(ValueError):
            self.build(dict(act,target=act['id']))

    def test_unequal_elevation_and_crossing(self):
        act=self.relation()
        b=self.f.drawing['views'][0]['lines'][1]
        b['native'][0][2]=b['native'][1][2]=100
        with self.assertRaises(ValueError):
            self.build(act)
        b.update(local=[[700,-400],[700,600]],native=[[700,-400,0],[700,600,0]])
        with self.assertRaises(ValueError):
            self.build(act)

    def test_circuit_conflict(self):
        act=self.relation()
        self.rep['circuits'].append(dict(panel='P1',code='B',method='CC'))
        x=dict(op='circuit',id=act['ids'][0],code='B',reason='独立支路')
        h=self.build(x)
        self.assertEqual(h['routes'][1]['circuit'],'B')
        self.assertEqual(h['totals'],self.build()['totals'])
        with self.assertRaises(ValueError):
            self.build(x,act)
        with self.assertRaises(ValueError):
            self.build(dict(x,id=act['id']))
        h=self.build(dict(x,id=act['id'],confirmed=True))
        self.assertTrue(all(m['circuit']=='B' for m in h['materials']))
        self.assertEqual(self.f.readback(h)['totals'],h['totals'])

    def test_split_conserves_native(self):
        self.complete()
        x=dict(op='split',id=self.f.native,edge='E1',at=0.25,reason='材料变化')
        h=self.build(x)
        children=[r for r in h['routes'] if r.get('parent_route')==self.f.native]
        self.assertEqual(sorted(D(r['m']) for r in children),[D('0.25'),D('0.75')])
        self.assertEqual({m['spec']:D(m['m']) for m in self.rep['materials']},
                         {k:D(v) for k,v in self.f.readback(h)['totals'].items()})
        little=min(children,key=lambda r:D(r['m']))
        edit=dict(self.ch,id=little['id'])
        h=self.build(x,edit)
        self.assertEqual(D(h['totals']['SC20']),D('0.75'))
        self.assertEqual(D(h['totals']['SC25']),D('0.50'))
        self.assertEqual(self.f.readback(h)['totals'],h['totals'])
        for bad in (-1,0,1,True,1.5):
            with self.assertRaises(ValueError):
                self.build(dict(x,at=bad))
        corrupt=deepcopy(h)
        next(r for r in corrupt['routes'] if r['id']==little['id'])['segments'][0]['local'][0][0]+=1
        with self.assertRaises(ValueError):
            self.f.readback(corrupt)

    def test_split_drawn_retains_extras_once(self):
        before=self.build(self.f.draw)
        r=before['routes'][-1]
        x=dict(op='split',id=r['id'],edge=r['edges'][0],at=0.35,reason='中点')
        h=self.build(self.f.draw,x)
        self.assertEqual({k:D(v) for k,v in h['totals'].items()},{k:D(v) for k,v in before['totals'].items()})
        self.assertEqual(len([m for m in h['materials'] if m['kind']=='预留']),3)
        self.assertEqual(len(self.f.readback(h)['manual_paths']),2)

    def test_reshape_retains_nonhorizontal(self):
        d=self.f.draw
        x=dict(op='reshape',id=d['id'],points=[[200,300],[3200,300],[3200,4300]],reason='改正交')
        h=self.build(d,x)
        self.assertEqual(D(h['totals']['SC25']),D('17.5'))
        self.assertEqual(D(h['totals']['BV 4mm²']),D('28.05'))
        self.assertEqual(self.f.readback(h)['totals'],h['totals'])
        with self.assertRaises(ValueError):
            self.build(d,dict(x,id=self.f.native))
        with self.assertRaises(ValueError):
            self.build(d,dict(x,points=[[200,100],[1200,100]]))


    def endpoint(self):
        self.complete()
        self.rep['levels']=dict(finish_m='9.00',slab_m='8.90')
        self.rep['circuits'][0]['method']='FC/WC'
        self.f.drawing['views'][0]['lines'][0]['contacts']=[[],['U1']]
        self.rep['equipment']=[dict(id='D1',sheet='设备定位',aliases=[['S1','U1']],conditional=1,area='A',
                name='端',category='普通五孔',mount=['底边距地0.3m安装'],legend_id='L1',source='同图',
                model='X1',room='客厅',decision='原独立审核',pending=None,extra=None,no=1,box=None,junction=None,panel=None)]
        return dict(op='terminal',id=self.f.native,edge='E1',end=1,device='U1',direction='进',
                    confirmed=True,reason='确认为独立端',normal_floor=True)

    def test_terminal_from_authorized_mount(self):
        a=self.endpoint()
        before=self.build()
        p,=mq.describe(before)[a['id']]['proposals']
        self.assertTrue(p['allowed'])
        self.assertEqual(D(p['m']),D('.4'))
        self.assertEqual(len(before['events']),1)
        for direction,expected in (('进','.4'),('出','-.4')):
            x=dict(a,direction=direction)
            h=self.build(x)
            self.assertEqual(D(h['totals']['SC20']),D('1.4'))
            self.assertEqual(D(h['totals']['BV 4mm²']),D('1.4'))
            self.assertEqual(D(mq.describe(h)[a['id']]['vertical']['parts'][0]['signed_m']),D(expected))
            self.assertEqual(self.f.readback(h)['totals'],h['totals'])
            with self.assertRaises(ValueError):
                self.build(x,a)

    def test_terminal_rejects_incomplete_or_ambiguous(self):
        a=self.endpoint()
        for field,value in (('edge','E2'),('device','U2'),('end',0),('end',True),('direction','猜测'),
                            ('confirmed',1),('normal_floor',False)):
            with self.subTest(key=field),self.assertRaises(ValueError):
                self.build(dict(a,**{field:value}))
        dev=self.rep['equipment'][0]
        for mutate in (dict(decision='安装证据不一致或待核'),dict(conditional=None),dict(mount=[]),
                       dict(mount=['底边距地0.3m安装','底边距地0.75m安装']),dict(area='boundary')):
            self.rep['equipment']=[dict(dev,**mutate)]
            with self.subTest(mutate=mutate),self.assertRaises(ValueError):
                self.build(a)
        self.rep['equipment']=[dev,dict(dev,id='D2')]
        with self.assertRaises(ValueError):
            self.build(a)
        self.rep['equipment']=[dev]
        self.rep['circuits'][0]['method']='CC/WC'
        with self.assertRaises(ValueError):
            self.build(a)

    def test_batch_height_preserves_individual(self):
        self.complete()
        self.rep['levels']=dict(finish_m='9.00',slab_m='8.90')
        for i in (0,1):
            e='v'+str(i)
            row=[dict(m,event=e,kind='竖向',device='U'+str(i),m='0.4') for m in self.rep['materials'][:2]]
            design=dict(kind='竖向',edge='E1',m='0.4',start_m='9.3',stop_m='8.9',end=i)
            self.rep['events'].append(dict(self.rep['events'][0],id=e,kind='vertical',device='U'+str(i),
               design=design,material=key_of([{k:v for k,v in x.items() if k!='members'} for x in row])))
            self.rep['materials'].extend(row)
            self.rep['equipment'].append(dict(id='D'+str(i),sheet='设备',aliases=[['S1','U'+str(i)]],
                  area='A',category='普通五孔',source='同图',room='客厅',model='X1',legend_id='L1'))
        self.rep['totals']={'SC20':'1.8','BV 4mm²':'1.8'}
        with self.assertRaises(ValueError):
            self.build()
        self.f.drawing['views'][0]['lines'][0]['contacts']=[['U0'],['U1']]
        g=mq.describe(self.build())[self.f.native]
        self.assertEqual(set(g['vertical']['parts'][0]['batch']['房间']),{'v0','v1'})
        x=dict(op='batch_height',id=self.f.native,event='v0',ids=['v1','v0'],scope='房间',
                height='0.75',finish='9',reason='两端同步',confirmed=True)
        h=self.build(x)
        self.assertEqual(D(h['totals']['SC20']),D('2.7'))
        with self.assertRaises(ValueError):
            self.build(dict(x,ids=['v0']))
        with self.assertRaises(ValueError):
            self.build(dict(op='height',id=self.f.native,event='v1',height='0.5',finish='9',
                            reason='局部例外',confirmed=True),x)
        explicit=self.build(dict(op='height',id=self.f.native,event='v1',height='0.3',finish='9',
                                 reason='同高但单独裁定',confirmed=True))
        self.assertEqual(mq.describe(explicit)[self.f.native]['vertical']['parts'][0]['batch']['房间'],['v0'])
        self.rep['equipment'][1]['legend_id']='L2'
        with self.assertRaises(ValueError):
            self.build(x)

    def test_split_then_merge_preserves_origin_and_cuts(self):
        self.complete()
        x=dict(op='split',id=self.f.native,edge='E1',at=0.25,reason='拆开')
        h=self.build(x)
        ids=[r['id'] for r in h['routes'] if r.get('parent_route')]
        j=dict(op='merge',id=ids[0],ids=ids,reason='复原',name='业务复合')
        h=self.build(x,j)
        self.assertEqual(D(self.f.readback(h)['totals']['SC20']),1)
        self.assertEqual(len([r for r in h['routes'] if r.get('members')]),1)


    def test_vertical_and_admitted_horizontal_spreadsheet(self):
        from openpyxl import load_workbook
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from review_delivery import BOOK,INDEX,export
        r,=self.pair(True)
        h=self.build(dict(self.draw,rise='0'))
        with TemporaryDirectory() as out:
            p=Path(out)
            export(p,[h])
            record=json.loads((p/INDEX).read_bytes())['homes'][0]
            self.assertEqual(record['baseline_events'],h['prior']['events'])
            steps=record['vertical_by_route'][self.draw['id']]['parts']
            self.assertEqual([x['signed_m'] for x in steps],self.draw['steps'])
            wb=load_workbook(p/BOOK,read_only=True,data_only=True)
            try:
                def records(name):
                    rows=wb[name].iter_rows(min_row=6,values_only=True)
                    labels=next(rows)
                    return [dict(zip(labels,row)) for row in rows]
                line,=[v for v in records('线路索引') if v['稳定线路ID']==r['id']]
                self.assertEqual(line['已计水平(m)'],1)
                self.assertEqual(line['连续水平长度(m)'],2)
                self.assertEqual([v['带向高差(m)'] for v in records('竖向与升降') if v['分项']=='高差'],
                                 [-.25,.25])
            finally:wb.close()


    def test_merge_across_symbol_keeps_gap_unbilled(self):
        act=self.relation()
        a,b=self.f.drawing['views'][0]['lines']
        b.update(local=[[1300,100],[2300,100]],native=[[1300,100,0],[2300,100,0]])
        a.update(contacts=[[],['U1']])
        b.update(contacts=[['U1'],[]])
        self.rep['equipment']=[dict(id='D1',sheet='设备定位',aliases=[['S1','U1']],conditional=1,area='A',
                name='端',category='普通五孔',mount=['底边距地0.3m安装'],legend_id='L1',source='同图',
                model='X1',room='客厅',decision='原独立审核',pending=None,extra=None,no=1,box=None,junction=None,panel=None)]
        result=self.build(act)
        joined,=result['routes']
        self.assertEqual(D(joined['m']),2)
        self.assertEqual(joined['junctions'][0]['device'],'U1')
        self.assertEqual(D(self.f.readback(result)['totals']['SC20']),1)
        self.rep['equipment'][0]['conditional']=None
        with self.assertRaises(ValueError):
            self.build(act)


    def test_irrational_lengths_do_not_drift(self):
        for i in range(5):
            d=dict(self.draw,points=[[3000,3000],[3101+i,3257]])
            h=self.build(d)
            r=h['routes'][-1]
            x=dict(op='split',id=r['id'],edge=r['edges'][0],at=.163789,reason='斜线')
            t=self.build(d,x)
            self.assertEqual({k:D(v) for k,v in t['totals'].items()},{k:D(v) for k,v in h['totals'].items()})

    def test_untrusted_material_source(self):
        self.rep['materials'][0]['m']='100'
        self.rep['totals']={'SC20':'100'}
        with self.assertRaises(ValueError):
            self.build(self.ch)

    def test_reject_unapproved_terminal(self):
        a=self.endpoint()
        self.rep['equipment'][0]['decision']='待核'
        self.assertFalse(mq.describe(self.build())[a['id']]['proposals'][0]['allowed'])
        with self.assertRaises(ValueError):
            self.build(a)

    def test_wrong_si_conversion(self):
        b=self.f.drawing['views'][0]['lines'][1]
        b['length']=1000
        self.rep['lines'].append(deepcopy(b))
        with self.assertRaises(ValueError):
            self.build(dict(self.ch,id=self.f.missing))


    def test_separated_conflicting_circuits(self):
        self.pair(False)
        self.rep['circuits'].append(dict(panel='P1',code='B',method='CC'))
        lines=self.f.drawing['views'][0]['lines']
        third=dict(lines[1],id='s3',group='g3',branch='g3',edge='E3',local=[[2200,100],[3200,100]],
                   native=[[2200,100,0],[3200,100,0]])
        lines.append(third)
        self.rep['lines'].append(deepcopy(third))
        ids=[v['id'] for v in self.build()['routes']]
        assign=dict(op='circuit',id=ids[-1],code='B',reason='末段')
        merge=dict(op='merge',id=ids[0],ids=ids,name='三段',reason='首尾归属冲突')
        with self.assertRaises(ValueError):
            self.build(assign,merge)

    def test_connected_port_has_one_successor(self):
        act=self.relation('connect')
        a,b=self.f.drawing['views'][0]['lines']
        b.update(local=[[1300,100],[2300,100]],native=[[1300,100,0],[2300,100,0]])
        a.update(contacts=[[],['U1']])
        b.update(contacts=[['U1'],[]])
        with self.assertRaises(ValueError):
            self.build(act)
        self.rep['equipment']=[dict(id='D1',sheet='设备',aliases=[['S1','U1']],area='A',category='普通五孔',
                     source='同图',model='X1',legend_id='L1',conditional=1,decision='原独立审核')]
        line=dict(self.draw,points=[[1200,100],[1200,1500]])
        with self.assertRaises(ValueError):
            self.build(act,line,dict(act,target=line['id']))
        h=self.build(act,line,dict(act,target=line['id'],relation='分支'))
        self.assertEqual(len(h['routes'][0]['links']),2)


    def test_panel_allowance_only_once(self):
        h=self.build(self.f.draw)
        self.assertEqual(mq.describe(h)[self.f.draw['id']]['reserve_m'],'0.6')
        with self.assertRaises(ValueError):
            self.build(self.f.draw,dict(self.ch,allowance='0.6'))

    def test_no_unlocated_endpoint_on_merged_group(self):
        act=self.relation()
        with self.assertRaises(ValueError):
            self.build(act,dict(self.ch,id=act['id'],rise='0.5'))

    def test_no_forged_connections_on_export(self):
        h=self.build()
        h['routes'][0]['links']=[dict(target=self.f.missing,relation='分支',origin=self.f.native,
                                     ends=[['E1',0],['E2',1]],reason='伪造')]
        with self.assertRaises(ValueError):
            self.f.readback(h)

    def test_reopen_notes_after_independent_edit(self):
        note=dict(op='note',id=self.f.missing,name='单独核对',reason='识别存疑',status='确认排除')
        h=self.build(self.draw,note,dict(note,status='重新打开'))
        self.assertTrue(h['routes'][1]['missing'])
        self.assertEqual(h['routes'][1]['state'],'漏收')


    def test_rc13_components_not_pairs(self):
        self.pair(False)
        self.rep['circuits'].append(dict(panel='P1',code='Z',method='CC'))
        lines=self.f.drawing['views'][0]['lines']
        third=dict(lines[1],id='s3',group='g3',branch='g3',edge='E3',local=[[2200,100],[3200,100]],
                   native=[[2200,100,0],[3200,100,0]])
        lines.append(third)
        self.rep['lines'].append(deepcopy(third))
        x,y,z=[v['id'] for v in self.build()['routes']]
        connect=dict(op='connect',id=x,target=y,reason='首段',relation='接续')
        branch=dict(connect,id=z,target=y,relation='分支')
        assign=dict(op='circuit',id=z,code='Z',reason='末段')
        measure=dict(self.ch,id=z,code='Z')
        for actions in ((assign,connect,branch),(branch,connect,assign),(branch,measure,connect),
                        (connect,branch,measure)):
            with self.subTest(ops=[s['op'] for s in actions]),self.assertRaises(ValueError):
                self.build(*actions)
        h=self.build(connect,branch,dict(assign,code='C'))
        self.assertEqual(self.f.readback(h)['totals'],self.build()['totals'])

    def test_rc13_source_required(self):
        a=self.endpoint()
        for action in ([],[a]):
            for key in ('native','contacts','views','origin','snapshot','missing','duplicate'):
                with self.subTest(key=key,terminal=bool(action)):
                    h=deepcopy(self.build(*action))
                    v=h['drawing']['views'][0]
                    x=v['lines'][0]
                    if key=='native':x['native'][1][0]=10200
                    if key=='contacts':x['contacts']=[[],[]]
                    if key=='views':h['drawing']['views']=[]
                    if key=='origin':v['origin'][0]+=1
                    if key=='snapshot':v['snapshot']='other'
                    if key=='missing':x.pop('native')
                    if key=='duplicate':v['lines'].append(deepcopy(x))
                    with self.assertRaises(ValueError):
                        self.f.readback(h)

    def test_rc13_device_alias(self):
        a=self.endpoint()
        self.rep['equipment'][0]['aliases'].append(['S1','U2'])
        b=self.f.drawing['views'][0]['lines'][1]
        b['contacts']=[[],['U2']]
        self.rep['lines'].append(deepcopy(b))
        x=dict(self.ch,id=self.f.missing)
        t=dict(a,id=self.f.missing,edge='E2',device='U2')
        for first,second in ((a,t),(t,a)):
            h=self.build(x,first)
            g=mq.describe(h)[second['id']]
            self.assertFalse(any(p['allowed'] for p in g['proposals']))
            with self.assertRaises(ValueError):
                self.build(x,first,second)

    def test_rc13_short_link_alias(self):
        a=self.endpoint()
        self.rep['equipment'][0]['aliases'].append(['S1','U2'])
        row=dict(self.rep['materials'][0],event='link',device='U3',edge='U3 / U2',kind='短接',m='0.1',members=['U3 / U2'])
        self.rep['materials'].append(row)
        self.rep['events'].append(dict(self.rep['events'][0],id='link',kind='link',edge=row['edge'],
             device='U3',material=key_of([{k:v for k,v in row.items() if k!='members'}]),design=None))
        self.rep['totals']['SC20']='1.1'
        with self.assertRaises(ValueError):
            self.build(a)

    def test_rc13_terminal_relevant_changes(self):
        a=self.endpoint()
        h=self.build(a)
        high=next(e['id'] for e in h['events'] if e['kind']=='vertical')
        change=dict(op='height',id=self.f.native,event=high,height='0.5',finish='9',confirmed=True,reason='局部改高')
        same=dict(self.ch,pipe='SC20',pipes=1,cores=1,method='FC/WC',horizontal_only=True)
        good=self.build(a,same)
        self.assertEqual(good['totals'],h['totals'])
        for patch in (dict(method='CC'),dict(pipe='SC25'),dict(wire='BV 6mm²'),dict(cores=2),dict(pipes=2)):
            for previous in ([a],[a,change]):
                with self.subTest(patch=patch,steps=len(previous)),self.assertRaises(ValueError):
                    self.build(*previous,dict(same,**patch))
        with self.assertRaises(ValueError):
            self.build(a,dict(same,op='batch_material',ids=[self.f.native],cores=2))
        with self.assertRaises(ValueError):
            self.build(a,dict(self.ch,edge='E1'))
        with self.assertRaises(ValueError):
            self.build(a,dict(self.ch,rise=None,method='CC'))


    def test_rc13_unknown_elevation(self):
        x=self.relation()
        for line in self.f.drawing['views'][0]['lines']:
            for p in line['native']:p[2]=None
        with self.assertRaises(ValueError):
            self.build(x)

    def test_rc13_gap_geometry_must_match(self):
        self.pair(True)
        view=self.f.drawing['views'][0]
        b=view['lines'][1]
        b.update(local=[[1300,100],[2300,100]],native=[[1300,100,0],[2300,100,0]])
        gap=dict(edges=['E1','E2'],status='confirmed',cross='X',length=99)
        view['gaps']=[gap]
        x=dict(self.ch,id=self.build()['routes'][0]['id'],edge='E2',add_edge=True)
        g=dict(self.ch,id=x['id'],gap=['E1','E2'])
        with self.assertRaises(ValueError):
            self.build(x,g)
        gap['length']=0.1
        with self.assertRaises(ValueError):
            self.build(x,g)
        view['lines'].append(dict(b,edge='X',id='cross',branch_area='B',area='B',length=.2,
                                  local=[[2700,0],[2700,200]],native=[[2700,0,0],[2700,200,0]]))
        with self.assertRaises(ValueError):
            self.build(x,g)

    def test_rc13_unbound_symbol_cannot_connect(self):
        x=self.relation('connect')
        a,b=self.f.drawing['views'][0]['lines']
        b.update(local=[[1300,100],[2300,100]],native=[[1300,100,0],[2300,100,0]])
        a.update(contacts=[[],['U1']])
        b.update(contacts=[['U1'],[]])
        with self.assertRaises(ValueError):
            self.build(x)
        self.rep['equipment']=[dict(id=k,sheet='S0',aliases=[['S1','U1']],area='A',
                                    source='图例',category='五孔') for k in ['D1','D2']]
        with self.assertRaises(ValueError):
            self.build(x)


    def test_rc13_allowance_after_reassign_and_restore(self):
        self.pair(False)
        self.rep['circuits'].append(dict(panel='P1',code='Z',method='CC'))
        a=dict(self.ch,allowance='0.64')
        b=dict(a,id=self.f.missing,code='Z')
        change=dict(op='circuit',id=self.f.missing,code='C',confirmed=True,reason='归属调整')
        self.assertEqual(sum(m['kind']=='预留' for m in self.build(a,b)['materials']),6)
        with self.assertRaises(ValueError):
            self.build(a,b,change)
        reserve=dict(self.rep['materials'][1],event='A',kind='预留',m='0.64')
        self.rep['events'].append(dict(self.rep['events'][0],kind='allowance',id='A',design=None,
            material=key_of([{k:v for k,v in reserve.items() if k!='members'}])))
        self.rep['materials'].append(reserve)
        self.rep['totals']['BV 4mm²']='1.64'
        remove=dict(op='remove_quantity',id=self.f.native,reason='撤回')
        with self.assertRaises(ValueError):
            self.build(remove,dict(b,code='C'),dict(remove,op='restore_line'))

    def test_rc13_device_source_after_edit(self):
        a=self.endpoint()
        h=self.build(a)
        h['equipment'][0].update(id='D9',model='改型')
        with self.assertRaises(ValueError):
            self.f.readback(h)

    def test_rc13_unbound_original_vertical(self):
        self.endpoint()
        extra=dict(self.rep['materials'][1],event='A',kind='竖向',device='NO',m='0.64')
        self.rep['events'].append(dict(self.rep['events'][0],kind='vertical',id='A',device='NO',
               design=dict(kind='竖向',edge='E1',m='0.64',start_m='8.9',stop_m='9.54',end=0),
               material=key_of([{k:v for k,v in extra.items() if k!='members'}])))
        self.rep['materials'].append(extra)
        self.rep['totals']['BV 4mm²']='1.64'
        with self.assertRaises(ValueError):
            self.build(dict(op='height',id=self.f.native,event='A',finish='9',height='2',confirmed=True,reason='改高'))

    def test_rc1_order_alias_restoration(self):
        a=self.endpoint()
        self.rep['equipment'][0]['aliases'].append(['S1','U2'])
        b=self.f.drawing['views'][0]['lines'][1]
        b['contacts']=[[],['U2']]
        self.rep['lines'].append(deepcopy(b))
        rows=[dict(m,event='origin',kind='竖向',device='U1',m='0.40') for m in self.rep['materials']]
        design=dict(kind='竖向',edge='E1',m='0.40',start_m='8.9',stop_m='9.30',end=1)
        self.rep['events'].append(dict(self.rep['events'][0],kind='vertical',id='origin',device='U1',
               design=design,material=key_of([{k:v for k,v in x.items() if k!='members'} for x in rows])))
        self.rep['materials'].extend(rows)
        self.rep['totals']={k:'1.40' for k in self.rep['totals']}
        change=dict(self.ch,id=self.f.missing,method='FC/WC')
        t=dict(a,id=self.f.missing,edge='E2',device='U2')
        rm=dict(op='remove_quantity',id=self.f.native,reason='移除')
        restore=dict(rm,op='restore_line')
        with self.assertRaises(ValueError):
            self.build(change,t)
        interim=self.build(change,rm,t)
        self.assertEqual(self.f.readback(interim)['totals'],interim['totals'])
        for ops in ([change,rm,t,restore],[rm,change,t,restore]):
            with self.subTest(ops=ops),self.assertRaises(ValueError):
                self.build(*ops)
        cleared=self.build(change,rm,t,dict(rm,id=self.f.missing),restore)
        self.assertEqual(cleared['totals'],self.rep['totals'])

    def test_rc1_order_member_reuse(self):
        a=dict(self.draw,steps=[],points=[[100,1000],[1100,1000]])
        b=dict(a,id='2'*32,name='另一条',points=[[1100,1000],[2100,1000]])
        merge=dict(op='merge',id=a['id'],ids=[b['id'],a['id']],reason='合并',name='合并段')
        new=dict(b,name='重新使用',points=[[3000,3000],[4000,3000]])
        h=self.build(a,b,merge)
        self.assertEqual(self.f.readback(h)['totals'],h['totals'])
        with self.assertRaises(ValueError):
            self.build(a,b,merge,new)
        split=dict(op='split',id=b['id'],edge=self.build(b)['routes'][-1]['edges'][0],at=.5,reason='切分')
        with self.assertRaises(ValueError):
            self.build(b,split,new)

    def test_rc1_order_rehashed_uid(self):
        for steps in ([],[self.draw]):
            h=self.build(*steps)
            h['uid']='mirror'
            h['event_instances']={e['id']:key_of([h['uid'],e['id']]) for e in h['events']}
            with self.subTest(changed=bool(steps)),self.assertRaises(ValueError):
                self.f.readback(h)

    def test_rc1_order_event_native_tampering(self):
        a=self.endpoint()
        self.rep['events'][0]['native']=[[200,100,0],[1200,100,0]]
        h=self.build(a)
        self.assertEqual(self.f.readback(h)['totals'],h['totals'])
        for points in (None,[[100,100,0],[200,100,0]],[[200,100,1],[1200,100,1]]):
            bad=deepcopy(h)
            bad['prior']['events'][0]['native']=points
            bad['events'][0]['native']=points
            with self.subTest(points=points),self.assertRaises(ValueError):
                self.f.readback(bad)
        self.rep['events'][0]['native']=[[200,200,0],[1200,200,0]]
        with self.assertRaises(ValueError):
            self.f.readback(self.build(a))
