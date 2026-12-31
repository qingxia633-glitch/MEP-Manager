"""Synthetic drawing and isolated rehearsal boundaries."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import blind_score16 as b


def sha(data):
    return hashlib.sha256(data).hexdigest()


def sample(kind='LWPOLYLINE',extra='42\n0.5\n',section='',tail=''):
    return ('0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n'+section+
            '0\nSECTION\n2\nENTITIES\n0\n'+kind+'\n5\nD\n330\n2\n8\nX\n90\n2\n'
            '10\n0\n20\n0\n10\n300\n20\n400\n'+extra+
            '0\nINSERT\n5\nE\n330\n2\n8\nY\n2\nX\n10\n100\n20\n200\n'+tail+
            '0\nENDSEC\n0\nEOF\n').encode('gb18030')


def inspect(data):
    return b.inspect(data,sha(data))


class Check(unittest.TestCase):
    def test_unresolved_survives_review(self):
        doc=inspect(sample())
        self.assertIn('D',doc['unresolved'])
        self.assertEqual(['D'],b.omissions(doc,['E']))
        self.assertEqual(['0','0'],doc['review_queue'][0]['xy'])

    def test_other_geometry(self):
        for kind,extra in [('ARC',''),('POLYLINE',''),('LWPOLYLINE','70\n1\n'),
                           ('LWPOLYLINE','30\n1\n'),('LWPOLYLINE','410\nLayout2\n'),
                           ('LWPOLYLINE','67\n1\n'),('ACAD_PROXY_ENTITY','')]:
            with self.subTest(kind=kind,extra=extra):
                inv=inspect(sample(kind,extra))
                self.assertIn('D',b.omissions(inv,['E']))
                self.assertFalse(inv['lines'])

    def test_hidden(self):
        for hidden in ('62\n-3\n','70\n1\n'):
            inv=inspect(sample(extra='',section='0\nSECTION\n2\nTABLES\n0\nLAYER\n2\nX\n'+hidden+'0\nENDSEC\n'))
            self.assertIn('D',inv['unresolved'])

    def test_definition_and_xref(self):
        data=sample(section='0\nSECTION\n2\nBLOCKS\n0\nBLOCK\n2\nX\n5\nA\n70\n4\n'
                    '0\nINSERT\n5\nB\n2\nINNER\n0\nENDBLK\n0\nENDSEC\n')
        inv=inspect(data)
        self.assertIn('E',inv['unresolved'])
        self.assertIn('B',inv['unresolved'])
        self.assertIn('外参',[r['category'] for r in inv['review_queue']])

    def test_units_title_and_labels(self):
        attr='0\nATTRIB\n5\n3\n330\nE\n2\n图号\n1\nT\n0\nATTRIB\n5\n4\n330\nE\n2\n单位\n1\nmm\n'
        data=sample(tail=attr+'0\nTEXT\n5\n6\n330\n2\n1\nX\n10\n5\n20\n7\n')
        doc=b.inspect(data,sha(data),'E','T')
        self.assertEqual('X',doc['labels']['6']['label'])
        self.assertRaises(ValueError,b.inspect,data,sha(data),'E','U')
        self.assertRaises(ValueError,inspect,data.replace(b'70\n4',b'70\n6'))
        self.assertIn('3',inspect(data.replace(b'330\nE',b'330\nF'))['unresolved'])

    def test_unknown_collision(self):
        self.assertRaises(ValueError,inspect,sample('ARC',tail='0\nARC\n5\nD\n'))

    def test_missing_input_and_conversion(self):
        data=sample()
        pin=sha(data)
        cfg={pin:dict(sheets=['T','U'],handles=['D','E','F'])}
        review=dict(source=pin,handle='E',state='排除',basis='图签',reviewer='核查')
        c=b.coverage(cfg,{pin:data},[review],{pin:['T']})
        self.assertEqual(c['unchecked_sheets'],[[pin,'U']])
        self.assertEqual(c['conversion_missing'],[[pin,'F']])
        self.assertEqual(c['excluded'],[review])
        self.assertEqual(c['unreviewed'],[])
        self.assertFalse(c['complete'])
        self.assertEqual(b.coverage(cfg,{},[],{})['file_coverage'],'0')
        for bad in (dict(review,basis=''),dict(review,source='other'),dict(review,state='计量')):
            self.assertRaises(ValueError,b.coverage,cfg,{pin:data},[bad],{})
        self.assertRaises(ValueError,b.coverage,cfg,{pin:data},[review,review],{})
        self.assertRaises(ValueError,b.coverage,cfg,{pin:data+b' '},[],{})

    def test_unbound_score(self):
        result=b.score([dict(id='a',category='照明',verified=False)],[])
        self.assertIsNone(result['coverage'])
        self.assertIn('未解析',result['warning'])

    def test_device_type_and_components(self):
        t=dict(id='a',category='照明',kind='设备',unit='台',spec='灯',core='套',panel='P',circuit='C',
               amount='1',state='应计',source='图1',formula='1',basis='依据')
        for kind in ('设备','预留','高差'):
            r=dict(t,kind=kind)
            ref=[dict(r,reviewer='R',verified=True)]
            s=b.score(ref,[dict(r,spec='错')])
            self.assertEqual(s['component_accuracy'][kind],'0')
            if kind=='设备':
                self.assertEqual(s['device_precision'],'0')
            self.assertEqual(b.score(ref,[r])['component_accuracy'][kind],'1')

    def test_wizard(self):
        import blind_wizard161 as w
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            pin='a'*64
            for actor in w.ACTORS:
                for mode in w.MODES:
                    self.assertEqual(w.prepare(root,actor,mode,pin),'首次')
                    self.assertEqual(w.prepare(root,actor,mode,pin),'继续')
                    self.assertRaises(ValueError,w.prepare,root,actor,mode,'b'*64)
            self.assertRaises(ValueError,w.prepare,root,'正式','K0',pin)
            (root/'其他'/'预算员'/'K0').mkdir(parents=True)
            (root/'其他'/'预算员'/'K0'/'缓存').touch()
            self.assertRaises(ValueError,w.prepare,root/'其他','预算员','K0',pin)


    def test_quit_discards_changes(self):
        import trial_convert as tc
        import threading
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            (path/'inputs').mkdir()
            (path/'draft.json').write_bytes(b'{}')
            source=path/'inputs/a.dwg'
            source.write_bytes(b'AC1032synthetic')
            def observe(cmd,**kwargs):
                self.assertNotIn(str(source),cmd)
                self.assertIn(b'_.QUIT\r\n_Y\r\n',Path(cmd[cmd.index('/s')+1]).read_bytes())
                raise RuntimeError('probe')
            with patch.object(tc,'core',return_value=Path('mock')),patch.object(tc.subprocess,'Popen',side_effect=observe):
                self.assertRaises(RuntimeError,tc.convert,path,'a.dwg',sha(source.read_bytes()),True,
                                  lambda _:None,threading.Event())

    def test_bound_coverage(self):
        data=sample()
        pin=sha(data)
        book=dict(version='independent/1.6A.1',source=pin,scope='户',rows=[
             dict(id='a',category='照明',verified=False)],manifest={pin:dict(sheets=['T'],handles=['D','E'])})
        raw=json.dumps(book).encode()
        sub=dict(meta=dict(actor='预算员',stage='A',source=pin,engine='v',scope='户',mode='K1',
                           manual_seconds=0,automatic_seconds=1,decisions=0),predicted=[],reviews=[],checked={})
        report=b.compare_locked(raw,sha(raw),sub,{pin:data})
        self.assertIsNone(report['score']['complete_circuits'])
        self.assertEqual(report['score']['coverage']['unresolved'][0]['handle'],'D')
        self.assertRaises(ValueError,b.compare_locked,raw,sha(raw),sub,{pin:data+b' '})

    def test_review_queue_offline(self):
        data=sample().replace(b'8\nX\n',b'8\n<script>\n')
        pin=sha(data)
        c=b.coverage({pin:dict(sheets=['S'],handles=['D','E'])},{pin:data},[],{})
        html=b.review_html(c)
        self.assertIn(pin,html)
        self.assertIn('未解析对象',html)
        self.assertNotIn('<script>',html)
        self.assertIn('&lt;script&gt;',html)
        self.assertEqual('已识别未复核',c['unreviewed'][0]['category'])

    def test_mismatched_member_blocks(self):
        data=sample(extra='')
        pin=sha(data)
        cfg={pin:dict(sheets=['S'],handles=['D','E'])}
        rows=[dict(source=pin,handle=k,state='核阅',basis='已看',reviewer='人') for k in 'DE']
        self.assertFalse(b.coverage(cfg,{pin:data},rows,{pin:['S']})['complete'])

    def test_hidden_duplicate_title(self):
        attr='0\nATTRIB\n5\n3\n330\nE\n2\n图号\n1\nT\n0\nATTRIB\n5\n4\n330\nE\n2\n单位\n1\nmm\n'
        data=sample(tail=attr+'0\nATTRIB\n5\n6\n330\nE\n2\n单位\n1\nm\n70\n1\n')
        self.assertRaises(ValueError,b.inspect,data,sha(data),'E','T')

    def test_frozen_metric_denominators(self):
        device=dict(id='a',category='照明',kind='设备',unit='台',spec='灯',core='套',panel='P',circuit='C',
               amount='1',state='应计',source='图1',formula='1',basis='图示')
        ref=[dict(device,reviewer='验算',verified=True)]
        outputs=[dict(device,spec='错'),dict(device,id='无真值')]
        metrics=b.score(ref,outputs)['frozen_metrics']
        self.assertEqual(metrics['05'],'0.5')
        self.assertEqual(metrics['06'],'1')
        self.assertEqual(metrics['07'],'0')
        self.assertEqual(metrics['31'],'0')
        self.assertEqual(metrics['unknown_outputs'],1)
        self.assertEqual(b.score(ref,[device,dict(device,id='无真值')])['frozen_metrics']['31'],'0.5')
        self.assertEqual(b.score(ref,[device])['materials'][0]['quantity_coverage'],'1')

    def test_excluded_output_cannot_close(self):
        data=sample(extra='')
        pin=sha(data)
        pred=dict(id='a',category='照明',kind='设备',unit='台',spec='灯',core='套',panel='P',circuit='C',
                  amount='1',state='应计',source=pin+'#E',formula='1',basis='依据')
        raw=json.dumps(dict(version='independent/1.6A.1',source=pin,scope='户',rows=[dict(pred,verified=True,reviewer='复核',expected_members=['a'])],manifest={pin:dict(sheets=['T'],handles=['D','E'])})).encode()
        sub=dict(meta=dict(actor='预算员',stage='C',source=pin,engine='v',scope='户',mode='K1',
                           manual_seconds=1,automatic_seconds=1,decisions=2),predicted=[pred],
                           reviews=[dict(source=pin,handle=k,state='排除',basis='非电气',reviewer='预算员') for k in 'DE'],checked={pin:['T']})
        s=b.compare_locked(raw,sha(raw),sub,{pin:data})['score']
        self.assertFalse(s['coverage']['complete'])
        self.assertIsNone(s['complete_circuits'])
        sub['reviews'][1].update(state='计量',ledger='a',basis='实核')
        s=b.compare_locked(raw,sha(raw),sub,{pin:data})['score']
        self.assertTrue(s['coverage']['complete'])
        self.assertEqual(s['complete_circuits'],'1')
