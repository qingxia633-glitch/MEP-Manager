"""End-to-end synthetic ledgers. No drawings or previous deliverables required."""
from copy import deepcopy
from decimal import Decimal as D
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from openpyxl import load_workbook
import test_editor_v13 as editor
from test_review_delivery import fixture
from review_delivery import BOOK, INDEX, MAP, export


class ReviewModel(unittest.TestCase):
    def setUp(self):
        self.t = editor.Editor()
        self.t.setUp()
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name)

    def save(self,h):
        before = deepcopy(h)
        export(self.dest,[h])
        self.assertEqual(before,h)
        return json.loads((self.dest/INDEX).read_bytes())['homes'][0]

    def test_segment_native_and_edit(self):
        r, = self.t.pair(True)
        a = dict(self.t.ch,id=r['id'],edge='E2',add_edge=True,method='CC')
        h = self.t.build(a)
        saved = self.save(h)
        book = load_workbook(self.dest/BOOK)
        self.addCleanup(book.close)
        rows = list(book['逐线路计算书'].values)[6:]
        self.assertEqual({r[22]:r[18] for r in rows if r[4]=='水平'},{'E1':'FC','E2':'CC'})
        self.assertEqual(rows[0][18],'分段敷设，查看明细')
        self.assertEqual(rows[0][13],'分段见明细')
        self.assertEqual(rows[0][16],'分段见明细')
        self.assertEqual({p['edge']:p['method'] for p in saved['model']['budget_paths']},{'E1':'FC','E2':'CC'})
        self.assertIn('分段敷设，查看明细',(self.dest/MAP).read_text('utf8'))

    def test_counts_and_material_sort_order(self):
        h = fixture()
        h['materials'].reverse()
        from socket_budget import key_of
        for e in h['events']:
            e['material']=key_of([{k:v for k,v in m.items() if k!='route'}
                                   for m in h['materials'] if m['event']==e['id']])
        self.save(h)
        book=load_workbook(self.dest/BOOK)
        self.addCleanup(book.close)
        ws=book['逐线路计算书']
        self.assertEqual(ws['M7'].value,'管甲、管乙')
        self.assertEqual(ws['Q7'].value,'分段见明细')
        self.assertEqual(ws.page_setup.fitToWidth,3)
        self.assertIn('B',ws.print_title_cols)
        self.assertTrue(book['回路核查'].auto_filter.ref)
        self.assertEqual(book['分段材料']['K7'].value,'=I7*J7')
        self.assertEqual(book['分段材料']['D7'].hyperlink.target,MAP)
        self.assertEqual(book['回路核查']['B7'].value,'west')

    def test_edited_height_and_cut(self):
        a = self.t.endpoint()
        eid = self.t.build(a)['events'][-1]['id']
        height = dict(op='height',id=a['id'],event=eid,height='0.65',finish='9.0',
                      reason='调整安装高度',confirmed=True)
        cut = dict(op='split',id=a['id'],edge=a['edge'],at=.25,reason='分段')
        h = self.t.build(a,height,cut)
        h['power']={'circuits':[{'code':'外来','complete':True}]}
        saved = self.save(h)
        self.assertNotIn('外来',str(saved['power']))
        model=saved['model']
        p,=[v for v in model['budget_paths'] if v['kind']=='竖向']
        self.assertEqual(p['xyz_mm'],[[1200,100,8900],[1200,100,9650]])
        self.assertEqual(D(p['m']),D('.75'))
        self.assertIsNone(p['physical_axis'])
        self.assertIsNone(p['physical_port'])
        self.assertEqual(p['device'],'U1')
        self.assertEqual(len({s['id'] for s in model['segments']}),3)
        self.assertEqual(len(model['budget_paths']),len(h['events']))

    def test_step_station_and_unlocated(self):
        a=dict(self.t.draw,steps=['-0.2','0.25'],rise='0')
        event=next(e for e in self.t.build(a)['events'] if e['design']['kind']=='高差')
        locate=dict(op='resolve_rise',id=a['id'],edge=event['edge'],event=event['id'],
                    confirmed=True,mode='independent',station='3',reason='独立高差')
        cut=dict(op='split',id=a['id'],edge=event['edge'],at=.4,reason='切开')
        h=self.t.build(a,locate,cut)
        paths=self.save(h)['model']['budget_paths']
        placed, = [v for v in paths if v.get('station_m')]
        self.assertEqual(D(placed['station_m']),D('1'))
        self.assertEqual(D(placed['signed_m']),D('-.2'))
        self.assertEqual(placed['xyz_mm'],[[2000,2700,None],[2000,2700,None]])
        self.assertIsNone(next(v['xyz_mm'] for v in paths if v['kind']=='高差' and not v.get('station_m')))

    def test_floor_variants_links_and_replay(self):
        from building_preview import preview
        h,mirror=fixture(),fixture(True)
        clone=dict(source='3',floor='5',height_m='3.10',include=['west'])
        link=dict(a=['3','west','L-west'],b=['5','west','L-west'],source='合成跨层候选')
        data=preview([h,mirror],[clone],[link])
        self.assertEqual(data['totals'],h['totals'])
        self.assertEqual(data['reference']['管甲'],'2.70')
        self.assertEqual(len(data['floors'][1]['homes']),1)
        self.assertIsNone(data['formal'])
        self.assertIsNone(data['links'][0]['m'])
        self.assertNotEqual(data['floors'][0]['homes'][0]['uid'],data['floors'][1]['homes'][0]['uid'])
        self.assertNotEqual(data['floors'][0]['homes'][0]['events'][0]['id'],
                            data['floors'][1]['homes'][0]['events'][0]['id'])
        self.assertFalse(data['floors'][1]['totals'])
        for homes,copies,links in [
            ([h,h],[],[]),([h],[clone,clone],[]),([h],[dict(clone,height_m='NaN')],[]),
            ([h],[dict(clone,include=['west','west'])],[]),([h],[dict(clone,source='4')],[]),
            ([h],[clone],[dict(link,b=['5','west','L-east'])]),
            ([h],[clone],[link,dict(link,a=link['b'],b=link['a'])]),
            ([h],[dict(clone,totals={'管甲':'12'})],[]),
            ([dict(h,formal=1)],[],[]),([dict(h,revision='legacy')],[],[]),
            ([dict(h,totals={'管甲':'1'})],[],[])]:
            with self.assertRaises(ValueError):
                preview(homes,copies,links)

    def test_device_move_keeps_original_and_instance_projection(self):
        from review_model import model
        self.t.endpoint()
        self.t.f.drawing['views'][0]['mirror']=dict(offset=8000)
        h=self.t.build()
        h['equipment'][0].update(point=[200,300],reference=[210,310,0],
            budget_placement=dict(sheet='S1',from_local_mm=[200,300],to_local_mm=[900,1000],
                                  room='客厅',reason='试摆'))
        for mirror,x in [(False,910),(True,7110)]:
            d=model(dict(h,mirror=mirror))['devices'][0]
            self.assertEqual(d['native'],[210,310,0])
            self.assertEqual(d['budget_placement']['view_mm'],[x,1010,None])
            self.assertIsNone(d['physical_port'])

    def test_cross_scope_variants(self):
        from building_preview import preview
        from socket_budget import key_of
        a=fixture()
        b=fixture()
        b['scope']['floor']='6'
        for e in b['events']:
            e['scope']=key_of(b['scope'])
        with self.assertRaises(ValueError):
            preview([a,b])
        b['uid']='floor-six'
        b['event_instances']={e['id']:key_of([b['uid'],e['id']]) for e in b['events']}
        self.assertEqual(preview([a,b])['totals']['管甲'],'2.70')
        b['scope']['building']='乙'
        for e in b['events']:
            e['scope']=key_of(b['scope'])
        with self.assertRaises(ValueError):
            preview([a,b])

    def test_export_precision_and_move(self):
        self.t.endpoint()
        self.t.rep['equipment'][0]['projections']=[['S1','U1',[300,500]]]
        before=self.t.build()
        edit=dict(op='device',name='普通五孔',id=before['equipment'][0]['uid'],reason='演练试摆',
                  placement=dict(sheet='S1',from_local_mm=[300,500],to_local_mm=[900,900]))
        h=self.t.build(edit)
        self.assertEqual(before['materials'],h['materials'])
        for places in [True,2.5,-1,10]:
            with self.assertRaises(ValueError):
                export(self.dest,[h],decimals=places)
        self.assertFalse(list(self.dest.iterdir()))
        export(self.dest,[h],decimals=3)
        book=load_workbook(self.dest/BOOK)
        self.addCleanup(book.close)
        self.assertEqual(book['设备试摆']['I7'].value,910)
        self.assertEqual(book['设备试摆']['M7'].value,'试摆参考，未改量')
        self.assertEqual(book['材料事件']['G7'].number_format.split(';')[0],'#,##0.000')
        self.assertIn('SUMIF',book['整层算量汇总']['E7'].value)
        self.assertEqual(book['工程摘要']['B7'].value,'合成')
