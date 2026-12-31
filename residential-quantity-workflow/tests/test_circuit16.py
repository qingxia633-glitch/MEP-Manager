import unittest

import circuit_takeoff as take
import circuit_patterns as cp


class Expressions(unittest.TestCase):
    def test_return_fold_is_not_gap(self):
        def seg(a,b):
            return dict(world=[[a,0,0],[b,0,0]],sheet='S',layer='power')
        with self.assertRaises(ValueError):
            take._gap({'A':seg(0,10),'B':seg(0,-10)},'A',1,{('B',0):{},('B',1):{}})

    def test_attributes(self):
        for label,purpose in [('洗衣机专用单相三极插座','washer'),('阳台五孔安全型插座','balcony'),
                               ('卫生间防溅五孔插座','bathroom'),('空调专用三孔插座','aircon'),
                               ('电冰箱三孔插座','fridge'),('厨房用二三极组合插座','kitchen')]:
            for name in ['16A/250V','AC 220 V，16 A','２５０Ｖ／１６Ａ','16安 220伏']:
                with self.subTest(label=label, name=name):
                    v=cp.socket_role(dict(text=label,ratings=[dict(text=name)],exceptions=[]))
                    self.assertEqual((v['purpose'],v['current']),(purpose,'16'))
                    if '防溅' in label or '安全' in label:
                        self.assertTrue(v['accessory_review'])

    def test_conflict(self):
        for name in ['16A/250V取消','250V/16A 10A','AC380V 16A','250V','16A']:
            self.assertIsNone(cp.socket_role(dict(text='卫生间五孔插座',ratings=[dict(text=name)],exceptions=[])))

    def test_pair_and_exception(self):
        self.assertEqual(cp.laying_pair('WC＋FC'),'FC/WC')
        self.assertEqual(cp.laying_pair('CC、WC'),'CC/WC')
        self.assertIsNone(cp.laying_pair('WC/CC（局部FC）'))
        self.assertEqual(cp.system_role('洗衣机专用回路'),'washer')
        self.assertEqual(cp.system_role('电冰箱专用插座'),'fridge')
        self.assertIsNone(cp.system_role('洗衣机插座备用'))

    def test_multiple_supplies(self):
        from circuit_topology import trace
        def edge(left,right,tag=''):
            return dict(contacts=[{left:[['a']]},{right:[['b']]}],owners=[0,0],
                        leaders=[dict(text=tag)] if tag else [],world=[[0,0,0],[10,0,0]])
        paths={'A':edge('DB','K','X'),'B':edge('K','W'),'C':edge('K','Y'),'D':edge('DB','F','Z')}
        traced=trace(paths,'DB',0,['X','Z'])
        self.assertEqual(traced['branches']['B']['upstream'],'K')
        self.assertEqual(traced['branches']['D']['candidate'],'Z')
        self.assertEqual(traced['branches']['B']['candidate'],'X')
        self.assertIsNone(traced['branches']['C']['physical'])
        paths['B']['leaders']=[dict(text='Z')]
        self.assertIsNone(trace(paths,'DB',0,['X','Z'])['branches']['B']['candidate'])
        paths['B']['owners']=[0,1]
        self.assertIn('B',trace(paths,'DB',0,['X','Z'])['shared'])
