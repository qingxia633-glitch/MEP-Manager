"""Anonymous fixtures, independently calculated 3:4:5 distances and denominators."""
import hashlib
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import blind_score16 as b


def raw(n,kind='LINE',variant=''):
    p='10\n0\n20\n0\n11\n%d\n21\n%d'%(3*n,4*n)
    if kind=='LWPOLYLINE':
        p='90\n2\n70\n0\n10\n0\n20\n0\n10\n%d\n20\n%d'%(3*n,4*n)
    return ('0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n'
            '0\nSECTION\n2\nENTITIES\n0\n'+kind+'\n5\nD\n330\n2\n8\nX\n'+p+variant+
            '\n0\nINSERT\n5\nE\n330\n2\n8\nY\n2\nX\n10\n100\n20\n200\n0\nENDSEC\n0\nEOF\n').encode()


def observation(**changes):
    x=dict(id='WCS/2/A:0-1',category='照明',kind='水平',unit='管米',spec='PC20',core='管',
           panel='P1',circuit='WL1',amount='1',state='应计',source='平面 D',formula='1000/1000')
    return dict(x,**changes)


def answer(**changes):
    return dict(observation(),verified=True,reviewer='独立演练',basis='合成标注 01') | changes


def run(test):
    def generated(self):
        test(self)
    return generated


class Anonymous(unittest.TestCase):
    pass


def cases(n):
    q=n*200
    def ok(self):
        data=raw(q)
        result=b.inspect(data,hashlib.sha256(data).hexdigest())
        self.assertEqual(result['lines']['D']['m'],str(n))
        self.assertEqual(list(result['devices']),['E'])
        self.assertIn('D',b.omissions(result,['E']))
    def bad(self):
        reject=['\n42\n0.5','\n67\n1','\n210\n1','\n230\n-1','\n38\n100',
                '\n60\n1','\n70\n1','\n30\n20','\n10\n2','\n20\n7',
                '\n410\nLayout1','\n330\nA','\n39\n1','\n220\n1','\n90\n5',
                '\n67\n2','\n38\nNaN','\n42\n-1','\n10\n9\n20\n8','\n60\n-1',
                '\n230\n0','\n39\n-1','\n70\n128','\n67\n0\n67\n0','\n31\n2',
                '\n210\n0\n210\n0','\n20\nNaN','\n42\nInfinity','\n30\n0','\n330\n2']
        data=raw(q,'LWPOLYLINE',reject[n-1])
        result=b.inspect(data,hashlib.sha256(data).hexdigest())
        self.assertNotIn('D',result['lines'])
        self.assertIn('D',result['unresolved'])
        self.assertRaises(ValueError,b.inspect,data,'0'*64)
    def varied(self):
        data=raw(q,'LWPOLYLINE').replace(b'\n',b'\r\n').replace(b'10\r\n0\r\n',b' 10\r\n0.00\r\n')
        result=b.inspect(data,hashlib.sha256(data).hexdigest())
        self.assertEqual(result['lines']['D']['m'],str(n))
    for label,test in [('positive',ok),('negative',bad),('variant',varied)]:
        setattr(Anonymous,'test_%s_%02d'%(label,n),run(test))


for i in range(1,31):
    cases(i)


class Scoring(unittest.TestCase):
    def test_insert_scale_not_bulge(self):
        data=raw(200).replace(b'2\nX\n10\n100',b'2\nX\n42\n50.0\n10\n100')
        inventory=b.inspect(data,hashlib.sha256(data).hexdigest())
        self.assertEqual(inventory['devices']['E']['xy'],[['100','200']])

    def test_units(self):
        data=raw(200).replace(b'70\n4',b'70\n0')
        self.assertRaises(ValueError,b.inspect,data,hashlib.sha256(data).hexdigest())

    def test_heights(self):
        self.assertEqual(b.component('竖向','2.9','0.3',1,'剖面A'), '2.6')
        self.assertEqual(b.component('高差','-0.3','0',2,'剖面B'),'0.6')
        self.assertEqual(b.component('预留','0.5',None,3,'预算C'),'1.5')
        for v in (True,-1,0,'3'):
            self.assertRaises(ValueError,b.component,'预留','0.2',None,v,'依据')
        self.assertRaises(ValueError,b.component,'竖向','0.2','0',2,'')

    def test_independent(self):
        for k in ('basis','source','formula','reviewer','verified','id','panel','circuit'):
            a=answer()
            del a[k]
            with self.subTest(k=k),self.assertRaises(ValueError):
                b.score([a],[observation()])
        self.assertRaises(ValueError,b.score,[answer(),answer()],[])

    def test_duplicate_mismatch_and_unknown(self):
        s=b.score([answer(),answer(id='other',verified=False)],
                  [observation(),observation(),observation(id='other'),observation(id='extra')])
        self.assertEqual((s['correct'],s['duplicates'],s['unknown'],s['precision']), (1,1,2,'0.5'))
        self.assertEqual(s['materials'][0]['absolute'],'1')
        self.assertEqual(s['by_category']['照明']['eligible'],1)
        for k in ('panel','circuit','spec','core','unit','kind'):
            self.assertEqual(b.score([answer()],[observation(**{k:'错'})])['correct'],0)

    def test_pending(self):
        d=answer(state='待核',reason='缺证',amount=None)
        self.assertEqual(b.score([d],[observation()])['false_release'],1)
        self.assertEqual(b.score([d],[observation(state='待核',reason='缺证',amount=None)])['held'],1)
        self.assertIsNone(b.score([d],[])['precision'])

    def test_false_device(self):
        s=b.score([answer(kind='设备')],[observation()])
        self.assertEqual(s['device_recall'],'0')
        self.assertIsNone(s['device_precision'])

    def test_different_circuit_ledger(self):
        s=b.score([answer()],[observation(circuit='WL2')])
        self.assertEqual(s['materials'][0]['absolute'],'2')

    def test_counterbalance(self):
        a=[answer(),answer(id='WCS/B')]
        x=[observation(amount='2'),observation(id='WCS/B',amount='0')]
        s=b.score(a,x)
        self.assertEqual(s['materials'][0]['absolute'],'2')
        self.assertEqual(s['materials'][0]['relative'],'1')
        self.assertEqual(s['missing'],0)
        self.assertEqual(b.score(a,[])['missing'],2)

    def test_k_pair(self):
        meta=dict(actor='模拟',stage='A',source='input',engine='program',scope='楼层',manual_seconds=0,
                  automatic_seconds=1,decisions=0)
        a=b.grade([answer()],[],dict(meta,mode='K0'))
        c=b.grade([answer()],[observation()],dict(meta,mode='K1'))
        self.assertEqual(b.improvement(a,c)['correct'],1)
        for k in ('actor','engine','source','scope','stage'):
            d=dict(c,meta=dict(c['meta'],**{k:'B'}))
            self.assertRaises(ValueError,b.improvement,a,d)
        self.assertRaises(ValueError,b.grade,[answer()],[],dict(meta,mode='K1',decisions=1))

    def test_separate_reference(self):
        meta=dict(actor='预算员',stage='A',source='inputs',engine='program',scope='四层',
                  mode='K1',manual_seconds=0,automatic_seconds=1,decisions=0)
        truth=dict(version='independent/1.6A',source='inputs',scope='四层',rows=[answer()])
        raw=json.dumps(truth).encode()
        pin=hashlib.sha256(raw).hexdigest()
        pred=dict(meta=meta,predicted=[observation()])
        result=b.compare_locked(raw,pin,pred)
        self.assertEqual(result['score']['correct'],1)
        self.assertEqual(result['formal'],'NOT_RUN')
        self.assertRaises(ValueError,b.compare_locked,raw+b' ',pin,pred)
        self.assertRaises(ValueError,b.compare_locked,raw,pin,dict(pred,truth=truth['rows']))
        self.assertRaises(ValueError,b.compare_locked,raw,pin,dict(pred,predicted=truth['rows']))
        for k,v in [('actor','独立演练'),('scope','五层'),('source','other')]:
            self.assertRaises(ValueError,b.compare_locked,raw,pin,dict(pred,meta=meta|{k:v}))

    def test_no_program_self_reference(self):
        self.assertRaises(ValueError,b.score,[answer()],[answer()])
        self.assertRaises(ValueError,b.score,[answer(predicted=True)],[])

    def test_pending_connection(self):
        d=raw(200)
        inventory=b.inspect(d,hashlib.sha256(d).hexdigest())
        links=b.crosscheck(inventory,inventory,[dict(edge='D',row='missing',mark='missing')])
        self.assertEqual(links[0]['status'],'待核')

    def test_not_a_complete_circuit(self):
        self.assertIsNone(b.score([answer()],[observation()])['complete_circuits'])
        members=['WCS/2/A:0-1']
        self.assertEqual(b.score([answer(expected_members=members)],[observation()])['complete_circuits'],'1')

    def test_scoring_excludes_unverified(self):
        s=b.score([answer(verified=False)],[observation()])
        self.assertEqual(s['eligible'],0)
        self.assertIsNone(s['precision'])

    def test_duplicate_length_error(self):
        s=b.score([answer()],[observation(amount='0.6'),observation(amount='0.4')])
        self.assertNotEqual(s['materials'][0]['absolute'],'0')

    def test_partial_coverage_not_complete(self):
        s=b.score([answer(),answer(id='other',verified=False)],[observation()])
        self.assertIsNone(s['complete_circuits'])
