import sys,unittest
from pathlib import Path
from decimal import Decimal as D
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import test_review_routes as fixtures


class Manual(unittest.TestCase):
    def setUp(self):
        f=self.f=fixtures.IndependentHorizontal()
        f.setUp()
        f.drawing['plans']={'X':[[-500,-500],[3500,-500],[3500,3500],[-500,3500]]}
        f.drawing['views'][0].update(kind='平面',origin=[25,30])
        self.draw=dict(op='manual',id='a'*32,reason='墙内接入核定',code='Q',points=[[500,500],[1500,500],[1500,2500]],
                       sheet='S',pipe='PC20',pipes=2,wire='BV 2.5mm²',cores=3,method='WC',name='补画到门口',
                       confirmed=True,rise='0.4',steps=['-0.05','0.05'],allowance='0.2')
    def see(self,*a):
        return self.f.run_view(list(a))
    def test_draw(self):
        h=self.see(self.draw)
        self.assertEqual({k:D(v)for k,v in h['totals'].items()},{'PC20':D('7'),'BV 2.5mm²':D('11.1')})
        self.assertFalse(any(x['unit']=='管米'for x in h['materials']if x['kind']=='预留'))
    def test_duplicate(self):
        with self.assertRaises(ValueError):self.see(self.draw,dict(self.draw,id='b'*32))
    def test_undo(self):
        self.assertEqual(self.see(self.draw,dict(op='restore_line',id=self.draw['id'],reason='恢复'))['materials'],[])
    def test_limits(self):
        for k,v in [('confirmed',False),('pipes',True),('cores',0),('code','OTHER'),('pipe','NULL20'),
                    ('points',[[10,10],[5000,10]]),('points',[[0,0],[500,0]]),('rise','NaN'),('sheet','s'),('method','')]:
            with self.subTest(k=k),self.assertRaises(ValueError):self.see(dict(self.draw,**{k:v}))
    def test_replace(self):
        d=dict(self.draw,id=self.f.act['id'],pipe='SC20',pipes=1,cores=4,rise='0',steps=[],allowance='0',edge='x')
        del d['points']
        h=self.see(self.f.act,d)
        self.assertEqual({k:D(v)for k,v in h['totals'].items()},{'PC20':1,'SC20':1,'BV 2.5mm²':7})
    def test_explicit_exclude(self):
        h=self.see(self.f.act,dict(op='remove_quantity',id=self.f.act['id'],reason='现场取消'))
        self.assertEqual(h['materials'],[])

    def test_unpriced_draft(self):
        a=dict(op='draft',reason='等型号',points=[[500,500],[700,650]],sheet='S',id='b'*32)
        h=self.see(a)
        self.assertNotIn('m',h['simulation'][0])
        self.assertEqual(h['materials'],[])
        with self.assertRaises(ValueError):self.see(dict(a,m='10'))
        with self.assertRaises(ValueError):self.see(dict(a,points=[[500,500],[5000,500]]))
        self.assertFalse(self.see(a,dict(op='delete',id=a['id'],reason='取消'))['simulation'])

    def test_single_segment_extras(self):
        h=self.see(self.draw)
        a=dict(self.draw,edge=h['routes'][-1]['edges'][0])
        del a['points']
        with self.assertRaises(ValueError):self.see(self.draw,a)

    def test_exclude_restores_no_base(self):
        d=self.draw
        h=self.see(d,dict(op='remove_quantity',id=d['id'],reason='取消'))
        self.assertFalse(h['materials'])
        self.assertFalse(h['totals'])

    def test_edit_log_replay(self):
        import manual_quantity
        h=self.see(self.draw)
        h['materials'][0]['spec']='PVC20'
        with self.assertRaises(ValueError):manual_quantity.recheck(h)

    def test_manual_not_granting_pipe_axis(self):
        from manual_quantity import spatial
        h=self.see(self.draw)
        paths=list(spatial(h))
        self.assertEqual(len(paths),2)
        self.assertEqual(paths[1]['world_mm'][-1],[1525,2530,None])
        self.assertIsNone(paths[0]['port'])
