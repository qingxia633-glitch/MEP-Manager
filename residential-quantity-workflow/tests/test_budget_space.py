"""Read back the independent spatial file produced through the public transaction."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import json
import sys
import unittest
from decimal import Decimal as D

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import test_review_delivery as legacy
import test_device_move as motion
import test_power_network as sample
import test_editor_v13 as editor
import review_delivery as rd
from review_routes import make


def saved(homes):
    with TemporaryDirectory() as d:
        dest=Path(d)
        rd.export(dest,homes)
        name='三维预算路径.json'
        payload=(dest/name).read_bytes()
        with ZipFile(dest/rd.ARCHIVE) as files:
            if files.read(name)!=payload:
                raise AssertionError('zip and standalone differ')
        doc=json.loads(payload)
        if doc['version']!='budget-paths-v1.5' or doc['formal'] is not None:
            raise AssertionError('incompatible version')
        return doc['homes']


class BudgetSpace(unittest.TestCase):
    def test_without_drawing(self):
        h=legacy.fixture()
        x,=saved([h])
        self.assertFalse(x['frames'])
        self.assertEqual(x['network']['status'],'blocked')
        self.assertEqual(len(x['budget_paths']),3)
        self.assertEqual(x['materials'],h['materials'])
        self.assertEqual(x['budget_paths'][1]['xyz_mm'],[[1250,0,None],[1350,0,None]])
        self.assertEqual(x['budget_paths'][0]['wires'],{'线甲':2})
        self.assertEqual(x['budget_paths'][2]['pipes'],{'管乙':1})
        self.assertIsNone(x['bend_radius'])

    def test_root_and_mirror(self):
        fx=sample.CircuitAudit()
        fx.setUp()
        fx.v.update(mirror=dict(offset=5000),scale=50)
        primary=fx.f.build()
        mirror=make(fx.f.report,fx.f.drawing,True,None,[])
        a,b=saved([primary,mirror])
        self.assertNotEqual(a['uid'],b['uid'])
        self.assertEqual(b['mirror_of'],a['uid'])
        self.assertEqual(a['segments'][0]['view_mm'][0],[200,100,None])
        self.assertEqual(b['frames'][0]['local_to_view_mm'],[[-1,0,5000],[0,1,0],[0,0,1]])
        self.assertEqual(b['segments'][0]['view_mm'][0],[4800,100,None])
        self.assertIsNone(b['physical_axis'])
        self.assertFalse(b['aggregate'])
        self.assertEqual(b['network']['uid'],b['uid'])

    def test_position_restored(self):
        t=motion.Motion()
        t.setUp()
        moved=t.t.build(t.terminal,t.move)
        restore=dict(t.move,mode='restore',start=t.move['target'],target=t.move['start'])
        restored=t.t.build(t.terminal,t.move,restore)
        a,=saved([moved])
        b,=saved([restored])
        self.assertEqual(a['device_edits'][t.uid]['original_local_mm'], [1200,100])
        for doc,x,m in [(a,1500,'1.7'),(b,1200,'1.4')]:
            self.assertEqual(D(doc['totals']['SC20']),D(m))
            path,=[p for p in doc['budget_paths'] if p['kind']=='竖向']
            self.assertEqual(path['xyz_mm'],[[x,100,8900],[x,100,9300]])
            self.assertEqual(path['view_mm'][0],[x+10,110,8900])
            self.assertEqual(D(path['vertical_basis']['measured_height_m']),D('.3'))

    def test_single_end_override_after_split(self):
        t=editor.Editor()
        t.setUp()
        terminal=t.endpoint()
        height=dict(op='height',id=terminal['id'],event=t.build(terminal)['events'][-1]['id'],
                    height='0.600',finish='9.0',reason='独立调整',confirmed=True,independent_height=True)
        cut=dict(op='split',id=terminal['id'],edge=terminal['edge'],at=.25,reason='拆段')
        h=t.build(terminal,height,cut)
        d,=saved([h])
        p,=[p for p in d['budget_paths'] if p['kind']=='竖向']
        self.assertTrue(p['vertical_basis']['override']['independent'])
        self.assertEqual(p['xyz_mm'][1],[1200,100,9600])
        self.assertEqual(D(d['totals']['SC20']),D('1.7'))
        self.assertEqual(len(d['segments']),3)
        self.assertEqual(len(d['events']),len(d['budget_paths']))

    def test_invalid_ledger_cannot_publish(self):
        h=legacy.fixture()
        h['materials'][0]['m']='500'
        with TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                rd.export(Path(d),[h])
            self.assertFalse(list(Path(d).iterdir()))

    def test_merged_then_undone(self):
        t=editor.Editor()
        t.setUp()
        merge=t.relation()
        before=t.build()
        merged,=saved([t.build(merge)])
        after,=saved([t.build(merge,dict(op='unmerge',id=merge['id'],reason='还原两条'))])
        self.assertEqual(merged['totals'],before['totals'])
        self.assertEqual(merged['totals'],after['totals'])
        self.assertEqual(len({s['route'] for s in merged['segments']}),1)
        self.assertEqual({s['route'] for s in after['segments']},set(merge['ids']))
        self.assertEqual([s['xyz_mm'] for s in after['segments']],
                         [[[200,100,None],[1200,100,None]],[[1200,100,None],[2200,100,None]]])

    def test_double_conduit_and_polyline(self):
        t=editor.Editor()
        t.setUp()
        change=dict(t.draw,points=[[200,300],[200,800],[2200,800]],steps=[],rise='0')
        d,=saved([t.build(change)])
        added=[p for p in d['budget_paths'] if p['route']==change['id']]
        self.assertEqual(len(added),2)
        self.assertEqual(sum(D(p['m'])*p['pipes']['SC25'] for p in added),5)
        self.assertEqual(sum(D(p['m'])*p['wires']['BV 4mm²'] for p in added),D('7.5'))
        self.assertEqual(added[0]['xyz_mm'][-1],added[1]['xyz_mm'][0])

    def test_unknown_vertical_is_not_zero(self):
        t=editor.Editor()
        t.setUp()
        d,=saved([t.build(dict(t.draw,rise='0'))])
        changes=[p for p in d['budget_paths'] if p['kind']=='高差']
        self.assertEqual(sum(D(p['signed_m']) for p in changes),0)
        self.assertEqual(sum(abs(D(p['signed_m'])) for p in changes),D('.5'))
        self.assertTrue(all(p['xyz_mm'] is None for p in changes))
