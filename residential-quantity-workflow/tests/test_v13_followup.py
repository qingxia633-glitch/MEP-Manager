"""Independent regression for split occupancy, mixed methods and circuit cycles."""
from decimal import Decimal
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from openpyxl import load_workbook
import test_editor_v13 as fixture
import manual_quantity as mq
from review_delivery import export

class FollowUp(unittest.TestCase):
    def setUp(self):
        self.t = fixture.Editor()
        self.t.setUp()

    def test_unlocated_ancillary_survives_two_cuts(self):
        t = self.t
        a = t.endpoint()
        for rise,steps in [('0.4',[]),('0',['-0.4'])]:
            item = dict(t.ch,pipe='SC20',pipes=1,cores=1,method='FC/WC',rise=rise,steps=steps)
            actions = [item]
            r = t.build(item)['routes'][0]
            for i in range(2):
                actions.append(dict(op='split',id=r['id'],edge=r['edges'][0],at=.5,reason='拆分'))
                h = t.build(*actions)
                r = next(v for v in h['routes'] if 'U1' in v['contacts'])
                self.assertEqual(Decimal(h['totals']['SC20']),Decimal('1.4'))
                self.assertFalse(mq.describe(h)[r['id']]['proposals'][0]['allowed'])
                with self.assertRaises(ValueError):
                    t.build(*actions,dict(a,id=r['id'],edge=r['edges'][0]))

    def test_cut_alone_does_not_block_a_valid_end(self):
        t = self.t
        a = t.endpoint()
        cut = dict(op='split',id=t.f.native,edge='E1',at=.5,reason='拆分')
        r = next(v for v in t.build(cut)['routes'] if 'U1' in v['contacts'])
        h = t.build(cut,dict(a,id=r['id'],edge=r['edges'][0]))
        self.assertAlmostEqual(float(h['totals']['SC20']),1.4)

    def test_unmerge_and_excel(self):
        t = self.t
        u = dict(t.ch,id='a'*32,name='甲',points=[[200,500],[1200,500],[2200,500]])
        v = dict(t.ch,id='b'*32,name='乙',points=[[2200,500],[3200,500]])
        x,y = t.build(u,v)['routes'][-2]['edges']
        act = dict(t.ch,id=u['id'],edge=y,method='CC')
        mg = dict(op='merge',id=u['id'],ids=[u['id'],v['id']],reason='合并',name='甲乙')
        un = dict(op='unmerge',id=u['id'],reason='还原')
        for ops in [(mg,un),()]:
            h = t.build(u,v,act,*ops)
            self.assertEqual(h['routes'][-2]['method'],'分段见明细')
            with TemporaryDirectory() as tmp:
                export(Path(tmp),[h])
                rows = {}
                for path in Path(tmp).glob('*.xlsx'):
                    book = load_workbook(path,read_only=True)
                    if '逐线路计算书' in book.sheetnames:
                        for row in book['逐线路计算书'].values:
                            if row[3]=='甲' and row[4]=='水平':
                                rows[row[22]]=row[18]
                    book.close()
                self.assertEqual(rows,{x:'FC',y:'CC'})

    def test_cycle_requires_review(self):
        t = self.t
        pts = [[300,500],[1300,500],[1300,1500],[300,1500],[300,500]]
        draws = [dict(t.ch,points=[u,v],name='路径'+str(i),id=str(i+1)*32)
                 for i,(u,v) in enumerate(zip(pts,pts[1:]))]
        links = [dict(op='connect',id=d['id'],target=draws[(i+1)%4]['id'],
                      relation='接续',reason='测试环形') for i,d in enumerate(draws)]
        open_path = t.build(*draws,*links[:-1])
        self.assertEqual(open_path['totals'],t.build(*draws)['totals'])
        with self.assertRaisesRegex(ValueError,'闭环'):
            t.build(*draws,*links)

    def test_unlocated_rise_after_confirmed_end(self):
        t = self.t
        a = t.endpoint()
        cut = dict(op='split',id=t.f.native,edge='E1',at=.5,reason='拆分')
        first,second = t.build(cut)['routes'][:2]
        end = dict(a,id=second['id'],edge=second['edges'][0])
        extra = dict(t.ch,id=first['id'],rise='0.4',method='FC/WC')
        with self.assertRaisesRegex(ValueError,'竖向'):
            t.build(cut,end,extra)
