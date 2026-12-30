"""Public new-project tests. Fixture geometry and amounts are independent of the implementation."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from decimal import Decimal
from zipfile import ZipFile
from xml.etree import ElementTree

sys.path.insert(0,str(Path(__file__).resolve().parent))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from intake_fixture import sample
import trial_app as app
import wizard


class NativeTables(unittest.TestCase):
    def test_model_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'六份原件'
            sel=sample(root,1)
            self.assertEqual(wizard.preview(root,sel)['issues'],[])
            p=root/'结构层表.dxf'
            data=p.read_bytes()
            for key,value in [(b'BLOCKS',b'ENTITIES'),(b'ENDBLK',b'TEXT'),(b'*Model_Space\n3',b'Other\n3'),
                              (b'ENDBLK\n5',b'ENDBLK\n330\nB\n5')]:
                with self.subTest(key=key):
                    self.assertIn(key,data)
                    p.write_bytes(data.replace(key,value))
                    self.assertTrue(wizard.preview(root,sel)['issues'])


class NewProject(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'项目'
        self.root.mkdir()
        self.cancel=threading.Event()

    def prepare(self,index,defect=''):
        import wizard_intake
        self.source=self.root/'inputs'
        self.sel=sample(self.source,index,defect)
        self.spec=dict(ready=False,version=1,name='测试',selection=self.sel,sources=app.inputs(self.source))
        app.write(self.root/'project-card.json',self.spec)
        if not defect:
            scope=wizard_intake.detect(self.source)
            self.assertEqual({k:scope[k] for k in self.sel},self.sel)
        self.preview=self.call('preview')

    def call(self,action,**kwargs):
        import wizard_intake
        return wizard_intake.dispatch(self.root,self.spec,dict(action=action,**kwargs),lambda _:None,self.cancel)

    def review(self,auto=False,**options):
        args=dict(token=self.preview['token'],answers={} if auto else
                  {q['id']:'confirm' for q in self.preview['questions']},reviewer='' if auto else '合成模拟')
        return self.call('survey',**(args|options))

    def check(self,r,pieces,pipe=None,wire=None):
        for k in ['formal_quantity','purchase_quantity','box_reserve','formal_coverage']:
            self.assertIsNone(r[k])
        totals={}
        for item in r['ledger']:
            k=item['kind']
            totals[k]=totals.get(k,0)+Decimal(item['quantity'])
        expected={}
        if pieces:
            expected['device']=pieces
        if pipe:
            expected.update(pipe=Decimal(pipe),wire=Decimal(wire))
        self.assertEqual(totals,expected,r['issues']+r['pending'])

    def test_exact(self):
        for n,v in enumerate([(2,'2.2','6.6'),(3,'8.8','26.4'),(3,'5.5','16.5'),(3,'9.2','27.6'),
                              (4,'11.9','35.7'),(3,'11.2','33.6')],1):
            with self.subTest(n=n):
                self.root=self.root.parent/str(n)
                self.root.mkdir()
                self.prepare(n)
                self.check(self.review(),*v)
                first=self.review(auto=True)
                self.check(first,v[0])
                self.assertFalse(first['review']['answers'])
                self.assertFalse(first['review']['reviewer'])

    def test_conflicts(self):
        for issue,count in dict(unit=0,xref=0,duplicate=0,legend=1,gap=2,shared=2).items():
            with self.subTest(issue=issue):
                self.root=self.root.parent/issue
                self.root.mkdir()
                self.prepare(1,issue)
                r=self.review()
                self.check(r,count)
                self.assertTrue(r['issues'] or r['pending'])
                if not count:
                    self.assertIsNone(r['request'])
                    target=self.call('intake_export',version=r['id'])
                    self.assertTrue((Path(target['path'])/'核图包.zip').is_file())

    def test_review(self):
        self.prepare(1)
        with self.assertRaises(ValueError):
            self.review(token='a'*64)
        with self.assertRaises(ValueError):
            self.review(reviewer='')
        with self.assertRaises(ValueError):
            self.review(answers={'eligible':True})
        with self.assertRaises(ValueError):
            self.review(omit=['foreign'])
        original=self.review()
        self.check(original,2,'2.2','6.6')
        self.assertEqual(self.review()['id'],original['id'])
        omit=[r['id'] for r in original['ledger'] if r['kind']=='wire']
        changed=self.review(omit=omit)
        self.assertEqual(
            sorted(r['kind'] for r in changed['ledger']),['device','device','pipe'])
        self.assertEqual(self.call('read',version=original['id']),original)
        self.check(self.review(),2,'2.2','6.6')
        self.cancel.set()
        with self.assertRaises(ValueError):
            self.review(auto=True)
        self.assertEqual(len(app.history(self.root)),3)

    def test_integrity(self):
        self.prepare(2)
        result=self.review()
        key=result['id']
        target=Path(self.call('intake_export',version=key)['path'])
        with ZipFile(target/'核图包.zip') as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(json.loads(z.read('ledger.json')),result['ledger'])
        with ZipFile(target/'强电计算书.xlsx') as z:
            for name in z.namelist():
                if name.endswith('.xml'):
                    ElementTree.fromstring(z.read(name))
        self.assertEqual(self.call('read',version=key),result)
        folder=self.root/'history'/key
        obj=app.load(folder/'survey.json')
        obj['request']['scope']['floor']='17'
        (folder/'survey.json').write_text(json.dumps(obj),encoding='utf8')
        index=app.load(folder/'index.json')
        index['survey']=app.key_of(obj)
        (folder/'index.json').write_text(json.dumps(index),encoding='utf8')
        for action in ('read','intake_export'):
            with self.assertRaises(ValueError):
                self.call(action,version=key)

    def test_source(self):
        self.prepare(1)
        p=self.source/'结构层表.dxf'
        p.write_bytes(p.read_bytes().replace(b'12.00',b'12.0'))
        with self.assertRaises(ValueError):
            self.review()
        self.assertFalse((self.root/'history').exists())

    def revise(self,change):
        p=self.source/'电气.dxf'
        data=p.read_bytes().decode('gb18030')
        text=change(data)
        self.assertNotEqual(text,data)
        p.write_bytes(text.encode('gb18030'))
        self.spec['sources']=app.inputs(self.source)
        (self.root/'project-card.json').write_text(json.dumps(self.spec),encoding='utf8')
        self.preview=self.call('preview')

    def test_unresolved_override(self):
        self.prepare(1)
        def note(data):
            p=data.index('0\nENDSEC',data.index('ENTITIES'))
            return data[:p]+('0\nTEXT\n5\nF77\n330\n1001\n8\n注释\n1\nX2 改为两管，不穿线\n'
                             '10\n41000\n20\n14000\n40\n160\n')+data[p:]
        self.revise(note)
        self.check(self.review(),2)

    def test_unclassified_new_count(self):
        self.prepare(1)
        def insert(data):
            p=data.index('0\nENDSEC',data.index('ENTITIES'))
            return data[:p]+('0\nTEXT\n5\nF97\n330\n1001\n8\n注释\n1\nX2 本段三管\n'
                             '10\n41000\n20\n14000\n40\n160\n')+data[p:]
        self.revise(insert)
        self.check(self.review(),2)

    def test_legend_wire_change(self):
        self.prepare(1)
        def insert(data):
            p=data.index('0\nENDSEC',data.index('ENTITIES'))
            return data[:p]+('0\nTEXT\n5\nF89\n330\n1001\n8\n注释\n1\nX2 改用四线\n'
                             '10\n112000\n20\n4000\n40\n160\n')+data[p:]
        self.revise(insert)
        self.check(self.review(),2)

    def test_two_ordinary_rows(self):
        self.prepare(1,'legend')
        self.revise(lambda data:data.replace('备用插座','普通五孔插座'))
        result=self.review()
        self.check(result,1)
        self.assertEqual(len(result['devices'][1]['legend_candidates']),2)
        self.assertEqual([item['kind'] for item in result['ledger']],['device'])
        self.assertIn('配电箱',result['ledger'][0]['spec'])

    def test_foreign_reactor(self):
        self.prepare(1)
        self.revise(lambda t:t.replace('330\n1001\n8\nP$POWER-支路','330\n1010\n330\n1001\n8\nP$POWER-支路'))
        self.check(self.review(),2)

    def test_no_reviewer_without_answers(self):
        self.prepare(1)
        with self.assertRaises(ValueError):
            self.review(answers={})

    def test_missing_term(self):
        self.prepare(1)
        self.revise(lambda text:text.replace('BV-3x2.5-PC20-FC','BV-4x2.5-PC20-FC'))
        self.check(self.review(),2)

    def test_wrong_identity(self):
        self.prepare(1)
        self.revise(lambda text:text.replace('户 回路表 对应 X1-2','户 回路表 对应 X1-3'))
        self.check(self.review(),0)

    def test_dimension_integrity(self):
        self.prepare(1)
        v=self.review()['id']
        folder=self.root/'history'/v
        obj=app.load(folder/'survey.json')
        for e in obj['request']['components']:
            if e['kind']=='pipe':
                e['evidence']['factor']='1'
        (folder/'survey.json').write_text(json.dumps(obj),encoding='utf8')
        index=app.load(folder/'index.json')
        index['survey']=app.key_of(obj)
        (folder/'index.json').write_text(json.dumps(index),encoding='utf8')
        with self.assertRaises(ValueError):
            self.call('intake_export',version=v)
        self.assertFalse((self.root/'导出').exists())

    def test_intake_notes(self):
        for name,kind,x,text,pieces in [
                ('legend','TEXT',112000,'X2 本段三管',2),
                ('units','TEXT',41000,'图纸单位为毫米，X2 本段三管',2),
                ('title','TEXT',112000,'图例及主要设备材料表 3F X2 本段三管',2),
                ('mtext','MTEXT',41000,'本户普通五孔插座全部取消',0),
                ('exclude','TEXT',41000,'普通五孔插座不在本次工程范围内',0)]:
            with self.subTest(name=name):
                self.root=self.root.parent/name
                self.root.mkdir()
                self.prepare(1)
                def insert(data):
                    p=data.index('0\nENDSEC',data.index('ENTITIES'))
                    extra=f'0\n{kind}\n5\nF77\n330\n1001\n8\n注释\n1\n{text}\n10\n{x}\n20\n14000\n40\n160\n'
                    return data[:p]+extra+data[p:]
                self.revise(insert)
                first=self.review(auto=True)
                self.check(first,pieces)
                result=self.review()
                self.check(result,pieces)
                self.assertTrue(result['pending'])
                target=Path(self.call('intake_export',version=result['id'])['path'])
                self.assertEqual(app.load(target/'ledger.json'),result['ledger'])
                self.assertEqual(self.call('read',version=result['id']),result)

    def test_other_instances(self):
        def overlay(data,x):
            i=data.index('0\nENDSEC',data.index('TABLES'))
            data=data[:i]+'0\nBLOCK_RECORD\n5\nB002\n330\n1\n2\n邻户\n'+data[i:]
            sub=data[data.index('0\nBLOCK\n5\n1087'):data.index('0\nBLOCK\n5\n1089')]
            for h in ('1002','1087','100D','100E','100F','1010','1011','1012','1013','1088'):
                sub=sub.replace('\n'+h+'\n','\nB'+h[1:]+'\n')
            sub=sub.replace('户底图','邻户').replace('\n72\n','\n73\n')
            j=data.index('0\nENDSEC',data.index('BLOCKS'))
            data=data[:j]+sub+data[j:]
            i=data.index('0\nENDSEC',data.index('ENTITIES'))
            return data[:i]+f'0\nINSERT\n5\nB04B\n330\n1001\n8\n宅\n2\n邻户\n10\n{x}\n20\n3107\n66\n0\n41\n1\n50\n0\n'+data[i:]
        def nested(data):
            i=data.index('0\nENDBLK\n5\n1088')
            return data[:i]+'0\nTEXT\n5\nF77\n330\n1002\n8\n注释\n1\n本户普通五孔插座全部取消\n10\n3400\n20\n1800\n40\n160\n'+data[i:]
        def hidden(data):
            return data.replace('100D\n330\n1002','100D\n60\n1\n330\n1002')

        for label,change,count in [('邻户',lambda data:overlay(data,49000),2),
                                   ('重叠',lambda data:overlay(data,39913),0),
                                   ('块内否定',nested,0),('隐藏户界',hidden,0)]:
            with self.subTest(label=label):
                self.root=self.root.parent/label
                self.root.mkdir()
                self.prepare(1)
                self.revise(change)
                self.check(self.review(auto=True),count)
                self.check(self.review(),count,*(['2.2','6.6'] if count else []))

    def test_unconsumed_attribute(self):
        self.prepare(1)
        def note(data):
            i=data.index('0\nSEQEND\n5\n1051')
            annotation=('0\nATTRIB\n5\nB077\n330\n104F\n8\nP$DEVICE-机电\n2\n备注\n1\n本户普通五孔插座全部取消\n'
                        '10\n43113\n20\n4707\n40\n140\n70\n0\n')
            return data[:i]+annotation+data[i:]
        self.revise(note)
        self.check(self.review(auto=True),0)
        checked=self.review()
        self.assertTrue(checked['pending'])
        self.check(checked,0)
