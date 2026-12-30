"""Synthetic diagrams. Coordinates and incidence supply independent expectations."""
from copy import deepcopy
from pathlib import Path
from math import dist
from itertools import pairwise
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_power_network as sample
from circuit_graph import analyze


def base():
    t = sample.CircuitAudit()
    t.setUp()
    return t.f.build()


def kinds(report):
    return {item['kind'] for item in report['issues']}


def shape(h, i, path):
    line = h['drawing']['views'][0]['lines'][i]
    m = str(sum(dist(a, b) for a, b in pairwise(path))/1000)
    line.update(local=path, native=[p+[0] for p in path], length=float(m))
    r = h['routes'][i]
    r['segments'][0].update(local=path, m=m)
    r['m'] = m


def touch(h, i, end, symbol):
    l = h['drawing']['views'][0]['lines'][i]
    contact = [symbol] if symbol else []
    l['contacts'][end] = h['routes'][i]['segments'][0]['contacts'][end] = contact
    l['contact_evidence'] = [x for x in l['contact_evidence'] if x['end'] != end]
    if symbol:
        l['contact_evidence'].append(dict(end=end, device=symbol, error=0, path=[symbol, l['id']]))


class CircuitGraph(unittest.TestCase):
    def setUp(self):
        self.h = base()
        self.a, self.b, self.c = [r['id'] for r in self.h['routes']]

    def test_supply_in_both_directions(self):
        original = deepcopy(self.h)
        g = analyze(self.h)
        self.assertEqual(original, self.h)
        self.assertEqual(set(g['routes'][self.a]['downstream']), {self.b, self.c})
        self.assertEqual(g['routes'][self.c]['upstream'], [self.b, self.a])
        self.assertEqual(g['routes'][self.b]['parents'], [self.a])
        self.assertEqual(g['circuits'][0]['totals'], {'SC20':'1','BV 4mm²':'3'})
        self.assertFalse(g['circuits'][0]['complete'])
        self.assertIsNone(g['formal'])
        self.assertEqual(g['routes'][self.b]['candidates'], ['C'])
        self.assertEqual(g['routes'][self.b]['circuit'], '')
        self.assertTrue(any(i['delta']=={'SC20':'1','BV 4mm²':'3'} for i in g['issues'] if i['route']==self.b))

    def test_branch_is_not_three_pairwise_links(self):
        touch(self.h, 2, 0, 'U')
        g = analyze(self.h)
        self.assertNotIn('异常闭环', kinds(g))
        self.assertEqual(set(g['routes'][self.a]['children']), {self.b, self.c})
        self.assertEqual(g['routes'][self.c]['upstream'], [self.a])
        self.assertIn('分支', {r['kind'] for r in g['relations']})

    def test_loop(self):
        touch(self.h, 2, 1, 'U')
        g = analyze(self.h)
        self.assertIn('异常闭环', kinds(g))
        self.assertFalse(g['routes'][self.a]['downstream'])

    def test_two_roots(self):
        touch(self.h, 2, 1, 'P1')
        g = analyze(self.h)
        self.assertIn('多电源竞争', kinds(g))
        self.assertFalse(g['routes'][self.c]['upstream'])

    def test_competing_codes(self):
        self.h['routes'][1]['proposed'] = '另一回路'
        g = analyze(self.h)
        self.assertIn('回路竞争', kinds(g))
        self.assertFalse(g['routes'][self.a]['downstream'])

    def test_missed_raw_and_orphan(self):
        self.h['routes'].pop()
        g = analyze(self.h)
        issue, = [x for x in g['issues'] if x['kind']=='未识别线路']
        self.assertEqual(issue['point'], [2600, 100])
        self.assertIn('未接入设备', kinds(g))

    def test_multiple_planes_do_not_establish_an_edge(self):
        v = deepcopy(self.h['drawing']['views'][0])
        v.update(sheet='另一图', frame='另一框', lines=[v['lines'][2]])
        v['lines'][0].update(id='new',sheet='另一图')
        r = self.h['routes'][2]
        r.update(sheet='另一图')
        r['segments'][0]['id']='new'
        self.h['equipment'][1]['aliases'].append(['另一图','V'])
        self.h['drawing']['views'].append(v)
        g = analyze(self.h)
        self.assertFalse(g['routes'][self.c]['upstream'])
        self.assertIn('跨图投影', {r['kind'] for r in g['relations']})

    def test_reused_path(self):
        line = self.h['drawing']['views'][0]['lines'][1]
        line['contact_evidence'][0]['path'] = ['U','port1']
        self.assertIn('重复端口', kinds(analyze(self.h)))

    def test_boundary(self):
        self.h['drawing']['views'][0]['lines'][1]['branch_area']='B'
        g = analyze(self.h)
        self.assertIn('跨户边界', kinds(g))
        self.assertFalse(g['routes'][self.c]['upstream'])

    def test_inputs_fail_closed(self):
        for field, value in [('revision','old'),('uid','foreign'),('formal','1'),('mirror',True)]:
            with self.subTest(field=field):
                g=analyze(dict(self.h, **{field:value}))
                self.assertEqual(g['status'],'blocked')
                self.assertFalse(g['routes'])
        self.h['scope']['unit']='m'
        self.assertIn('图纸单位冲突', kinds(analyze(self.h)))

    def test_remapped_geometry(self):
        for fx, fy, scale in [(1,1,1),(-1,1,100),(1,-1,25),(-1,-1,50)]:
            h = deepcopy(self.h)
            v = h['drawing']['views'][0]
            v['scale'] = scale
            v.update(references=[],text_paths=[],texts=[])
            for i,l in enumerate(v['lines']):
                l.update(layer='重命名',handle=str(i+10))
                shape(h,i,[[fx*y+30,fy*x-80] for x,y in l['local']])
            g=analyze(h)
            self.assertEqual(g['routes'][self.c]['upstream'],[self.b,self.a])
            self.assertEqual(g['circuits'][0]['totals'],{'SC20':'1','BV 4mm²':'3'})

    def test_planar_relations_are_not_electrical(self):
        shapes = [
            ('十字交叉',[[550,-50],[550,250]]),
            ('T形接触',[[600,100],[600,200]]),
            ('部分重叠',[[1800,100],[900,100]]),
            ('完全重叠',[[1200,100],[200,100]]),
            ('端点相接',[[1200,100],[1200,500]]),
            ('十字交叉',[[2200,450],[600,450],[600,10]])]
        for kind,points in shapes:
            with self.subTest(shape=kind):
                h=deepcopy(self.h)
                touch(h,2,0,None)
                shape(h,2,points)
                g=analyze(h)
                self.assertIn(kind, {r['kind'] for r in g['relations']})
                self.assertFalse(g['routes'][self.c]['upstream'])
                self.assertTrue(all(r['electrical'] is None and r['shared_pipe'] is None for r in g['relations']))

    def test_pending_gap(self):
        self.h['drawing']['views'][0]['gaps']=[dict(edges=['E1','E2'],ends=[1,0],length=0.2,status='pending',cross=None)]
        g=analyze(self.h)
        self.assertIn('共线断口',kinds(g))
        self.assertEqual(g['circuits'][0]['totals']['SC20'],'1')

    def test_pierced_device(self):
        self.h['drawing']['views'][0]['devices']=[dict(id='X',local=[500,100],area='A')]
        g=analyze(self.h)
        self.assertIn('穿越设备',kinds(g))
        self.assertNotIn('X',g['routes'][self.a]['devices'])

    def test_cache_is_not_source(self):
        self.h['power']={'circuits':[{'code':'foreign'}]}
        self.h['graph']={'routes':{}}
        self.assertEqual([r['code'] for r in analyze(self.h)['circuits']],['C'])

    def test_no_stock_inheritance_without_system_sheet(self):
        r = analyze(self.h)['routes'][self.a]
        self.assertIsNone(r['stock'])
        self.assertIn('系统图待核',kinds(analyze(self.h)))

    def with_system(self):
        v = deepcopy(self.h['drawing']['views'][0])
        v.update(sheet='图甲',frame='图框乙',kind='系统',lines=[],references=[])
        self.h['drawing']['views'].append(v)

    def test_matching_stock_has_system_source(self):
        self.with_system()
        r = analyze(self.h)['routes'][self.a]
        self.assertEqual(r['stock']['pipe'],'SC20')
        self.assertEqual(r['system_source']['frame'],'图框乙')
        self.assertIsNone(analyze(self.h)['routes'][self.b]['stock'])

    def test_local_material_conflict(self):
        self.with_system()
        self.h['circuits'][0]['pipe']='PC25'
        g=analyze(self.h)
        self.assertIn('规格冲突',kinds(g))
        self.assertIsNone(g['routes'][self.a]['stock'])

    def test_cross_floor_and_revision(self):
        self.with_system()
        for field,value in [('floor','2'),('snapshot','older'),('dxf','other')]:
            h=deepcopy(self.h)
            h['drawing']['views'][1][field]=value
            self.assertEqual(analyze(h)['status'],'blocked')

    def test_missing_installation_height(self):
        self.h['equipment'][0]['mount']=[]
        g=analyze(self.h)
        self.assertIn('缺失安装高度',kinds(g))

    def test_multiple_panel_projections(self):
        self.with_system()
        for d in self.h['equipment'][:2]:
            d['aliases'].append(['S1','P1'])
        g=analyze(self.h)
        self.assertIn('配电箱竞争',kinds(g))
        self.assertIsNone(g['routes'][self.a]['stock'])

    def test_duplicate_quantity_and_mirror_refuse(self):
        self.h['materials'].append(dict(self.h['materials'][0]))
        self.assertIn('重复计量',kinds(analyze(self.h)))
        self.assertFalse(analyze(self.h)['circuits'])
        self.assertIn('镜像重复累计',kinds(analyze(dict(self.h,mirror=True,aggregatable=True))))

    def test_missing_witness_stops_downstream(self):
        self.h['drawing']['views'][0]['lines'][1]['contact_evidence']=[]
        self.assertFalse(analyze(self.h)['routes'][self.a]['downstream'])

    def test_pseudo_confirmation(self):
        for p,q in [(0,2),(2,0)]:
            self.h['routes'][p]['links']=[dict(target=self.h['routes'][q]['id'],relation='接续',
                                                ends=[])]
        self.assertEqual(analyze(self.h)['status'],'blocked')

    def test_aliased_native_length(self):
        self.h['drawing']['views'][0]['lines'][0]['length']=1000
        self.assertEqual(analyze(self.h)['status'],'blocked')

    def test_collinear_break_length_preserved(self):
        self.h['drawing']['views'][0]['gaps']=[dict(edges=['E1','E2'],ends=[1,0],
            length=0.2,status='pending',cross='X')]
        g=analyze(self.h)
        gap,=[r for r in g['relations'] if r['kind']=='交叉留白']
        self.assertEqual(gap['length_m'],'0.2')
        self.assertEqual(gap['cross'],'X')
        self.assertEqual(gap['state'],'候选')

    def test_unsupported_drawn_units(self):
        self.h['drawing']['views'][0]['unit']='cm'
        self.assertEqual(analyze(self.h)['status'],'blocked')

    def test_original_material_is_not_a_second_pipe(self):
        self.h['materials'].append(dict(self.h['materials'][0],pipe_index=9))
        self.assertEqual(analyze(self.h)['status'],'blocked')

    def test_stale_amount(self):
        self.h['materials'][0]['m']='899'
        self.assertFalse(analyze(self.h)['circuits'])

    def test_same_panel_at_both_ends(self):
        touch(self.h,0,1,'P1')
        g=analyze(self.h)
        self.assertIsNone(g['routes'][self.a]['root'])
        self.assertIn('异常闭环',kinds(g))

    def test_same_device_at_both_ends_blocks_entire_component(self):
        touch(self.h,1,1,'U')
        g=analyze(self.h)
        self.assertIn('异常闭环',kinds(g))
        self.assertIsNone(g['routes'][self.b]['root'])
        self.assertFalse(g['routes'][self.a]['downstream'])
        self.assertIsNone(g['routes'][self.a]['root'])

    def test_changed_frame(self):
        from tempfile import TemporaryDirectory
        from review_delivery import export
        for field,value in [('revision','Z'),('unit','m'),('floor','2')]:
            h=deepcopy(self.h)
            h['drawing']['views'][0][field]=value
            with TemporaryDirectory() as folder, self.subTest(field=field):
                with self.assertRaises(ValueError):
                    export(Path(folder),[h])
                self.assertFalse(list(Path(folder).iterdir()))
                self.assertEqual(analyze(h)['status'],'blocked')



class UniqueRecovery(unittest.TestCase):
    def test_reverse_reissue(self):
        self.reissue(1)

    def test_duplicate_with_device_alias(self):
        self.reissue(0)

    def reissue(self,index):
        import tempfile
        from decimal import Decimal
        from review_delivery import export
        from test_review_delivery import fixture
        from copy import deepcopy
        from socket_budget import key_of
        from pathlib import Path
        h=fixture()
        with tempfile.TemporaryDirectory() as tmp:
            ok=Path(tmp)/'original'
            ok.mkdir()
            e=h['events'][index]
            if index:
                e['basis']['observed']['parts'].reverse()
            export(ok,[h])
            second=deepcopy(e)
            eid=key_of(['second',e['id']])
            name=' / '.join(second['basis']['observed']['parts']) if index else e['edge']
            if not index:
                second['device']='U'
            entries=[dict(m,event=eid,edge=name,device=second["device"]) for m in h['materials'] if m['event']==e['id']]
            second.update(id=eid,edge=name,material=key_of([{k:v for k,v in m.items() if k!='route'} for m in entries]))
            second['design']['edge']=name
            h['events'].append(second)
            h['materials'].extend(entries)
            h['event_instances'][eid]=key_of([h['uid'],eid])
            for m in entries:
                k=m['spec']
                h['totals'][k]=str(Decimal(h['totals'][k])+Decimal(m['m']))
            h['base']=h['totals'].copy()
            bad=Path(tmp)/'repeat'
            bad.mkdir()
            with self.assertRaisesRegex(ValueError,'重复恢复' if index else '重复实画'):
                export(bad,[h])
