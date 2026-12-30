"""Synthetic unit, ledger, competing evidence and direct-entry checks."""
from decimal import Decimal as D
import unittest
from tempfile import TemporaryDirectory

import circuit_takeoff as c


def wire(x, y):
    return dict(world=[[float(x),float(y),0],[0.,0.,0.]], raw_mm=[[x,y],['0','0']])


def row():
    return dict(panel='AL5', label='S3', pipe='PC20', model='BV', size='2.5',
                laying='FC/WC', n=3, traces={'L.N.PE':['F']}, source='source')


class CircuitTakeoff(unittest.TestCase):
    def test_no_answers_or_old_contract_as_evidence(self):
        with TemporaryDirectory() as folder:
            for keys in (['schedule','schedule'], [''], ['Q13'], ['eligible'], 'scope',
                         {'status':'confirmed'}, [None], [False], ['scope', []]):
                with self.subTest(keys=keys), self.assertRaises(ValueError):
                    c.investigate(folder,{},'A',decisions=keys)

    def test_native_measure(self):
        for x,y,expected in [('3000','-4000','5'), ('0.1201','0','0.0001201'),('0','-10','0.01')]:
            v=wire(x,y)
            self.assertEqual(c._meters(v),D(expected))
            self.assertEqual(c._meters(dict(v,raw_mm=v['raw_mm'][::-1],world=v['world'][::-1])),D(expected))

    def test_invalid_measure(self):
        for v in (wire('0','0'),wire('NaN','1'),dict(wire('1000','0'),raw_mm=[['1','0'],['0','0']])):
            with self.subTest(v=v),self.assertRaises(ValueError):
                c._meters(v)

    def test_crossing_not_connected(self):
        a=dict(world=[[0,0,0],[10,0,0]])
        b=dict(world=[[5,-1,0],[5,1,0]])
        self.assertFalse(c._interference(a,b))
        self.assertFalse(c._interference(a,dict(world=[[10,0,0],[11,0,0]])))
        for p,q in (([8,0,0],[9,0,0]),([10,0,0],[0,0,0]),([5,0,0],[5,3,0])):
            self.assertTrue(c._interference(a,dict(world=[p,q])))

    def test_reversal_and_open(self):
        paths={'west':dict(world=[[0,0,0],[1,0,0]]),'east':dict(world=[[1,1,0],[1,0,0]])}
        self.assertEqual(c._walk(paths,{},'west',0),[('west',0),('east',1)])
        self.assertEqual(c._walk(paths,{('west',1):{'box':[]}},'west',0),[('west',0)])
        paths['fork']=dict(world=[[1,0,0],[2,0,0]])
        with self.assertRaises(ValueError):
            c._walk(paths,{},'west',0)

    def test_levels_and_direction(self):
        level=dict(slab_m='-1.45',finish_m='-1.39')
        self.assertEqual(c._vertical(level,'0.65',True), (D('-1.45'),D('-0.74')))
        self.assertEqual(c._vertical(level,'0.65',False), (D('-0.74'),D('-1.45')))
        for lev,h in [(level,None),(level,'-1'),(dict(level,finish_m='-1.6'),'0.25')]:
            with self.assertRaises(ValueError):
                c._vertical(lev,h,True)

    def test_reserve_core_group(self):
        for w,h,expected in [('213','520','0.733'),('580','720','1.3')]:
            self.assertEqual(c._reserve(row(),dict(width_mm=w,height_mm=h)),
                             {k:D(expected) for k in ('L','N','PE')})
        for damaged in (dict(n=4),dict(traces={'L.N':['F']}),dict(size=None),dict(model='')):
            with self.assertRaises(ValueError):
                c._reserve(dict(row(),**damaged),dict(width_mm='220',height_mm='400'))

    def test_decision_isolated(self):
        events=[dict(requires=['scope','schedule']),dict(requires=['scope','schedule','allowance'])]
        for keys,want in (([],['suggested','suggested']),(['scope','schedule'],['confirmed','suggested']),
                          (['scope','schedule','allowance'],['confirmed','confirmed'])):
            self.assertEqual([v['status'] for v in c._classify(events,keys)],want)
        self.assertTrue(all('status' not in v for v in events))

    def test_lamp_accessory_is_not_a_second_lamp(self):
        a=dict(text='防水防尘灯（密闭型IP54）',ratings=[dict(text='16W（LED）')],
               mounting_cells=[dict(text='吸顶安装')],exceptions=[])
        b=dict(a,ratings=[dict(text='16W（LED） 自带蓄电池供电时间大于20min')])
        self.assertEqual(c._common_kind([a,b]),'灯具')
        for bad in (dict(b,exceptions=['取消']),dict(b,ratings=[dict(text='25W（LED）')]),
                    dict(b,text='壁灯'),dict(b,mounting_cells=[dict(text='壁装')])):
            self.assertIsNone(c._common_kind([a,bad]))

    def test_socket_competing_rating(self):
        row=dict(text='厨房五孔暗装插座',exceptions=[],mounting_cells=[dict(text='底边距地1.2m安装')],
                 ratings=[dict(text='250V 10A'),dict(text='250V 10A 配防溅面板')])
        self.assertEqual(c._common_kind([row]),'插座')
        row['ratings'][1]['text']='250V 16A 配防溅面板'
        self.assertIsNone(c._common_kind([row]))

    def test_crossing_requires_distinct_crosser(self):
        def seg(a,b):
            return dict(world=[[x,y,0] for x,y in (a,b)],sheet='E1',layer='power')
        paths={'A':seg((0,0),(20,0)), 'B':seg((30,0),(70,0)), 'C':seg((25,-10),(25,10))}
        hits={(k,i):{} for k in paths for i in (0,1)}
        self.assertEqual(c._gap(paths,'A',1,hits)[2]['crossers'],['C'])
        for v in (seg((25,-10),(25,0)),seg((25,1),(25,11))):
            with self.assertRaises(ValueError):
                c._gap(dict(paths,C=v),'A',1,hits)
