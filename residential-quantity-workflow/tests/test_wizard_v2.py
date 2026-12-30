"""V1.2 public API. Keep the V1.1 direct-graphics contract unchanged."""
import unittest
import json
from decimal import Decimal
import test_wizard_intake as old
import wizard_intake as wi
from unittest.mock import patch


class Diagram(unittest.TestCase):
    setUp=old.NewProject.setUp
    prepare=old.NewProject.prepare
    review=old.NewProject.review
    check=old.NewProject.check
    revise=old.NewProject.revise

    def call(self,action,**data):
        if action in ('preview','survey'):
            data.setdefault('policy','diagram-v2')
        return old.NewProject.call(self,action,**data)

    def test_automatic(self):
        self.prepare(5)
        first=self.review(auto=True)
        self.check(first,4,'11.9','35.7')
        self.assertIsNone(first['review']['reviewer'])
        self.assertEqual(first['review']['answers'],{})
        self.assertEqual(self.call('read',version=first['id']),first)
        self.assertTrue(self.call('intake_export',version=first['id']))
        self.assertLessEqual(len(self.preview['questions']),3)
        self.check(self.review(),4,'11.9','35.7')
        with self.assertRaises(ValueError):
            self.review(auto=True,policy='legacy')
        with self.assertRaises(ValueError):
            self.review(auto=True,policy='false')

    def test_three_files(self):
        self.prepare(1)
        for name in ('结构层表','独立复核层表','建筑剖面图'):
            (self.source/(name+'.dxf')).unlink()
            self.spec['sources']=old.app.inputs(self.source)
            (self.root/'project-card.json').write_text(json.dumps(self.spec),encoding='utf8')
            self.preview=self.call('preview')
            if name!='建筑剖面图':
                self.check(self.review(auto=True),0)
        result=self.review(auto=True)
        self.check(result,2,'2.2','6.6')
        self.assertIsNone(result['space']['levels'])

    def test_untrusted_classification(self):
        # Simulate a stale single class arriving together with two ordinary candidates.
        self.prepare(1,'legend')
        self.revise(lambda s:s.replace('备用插座','普通五孔插座'))
        original=wi.wizard.observe
        def mixed(*args,**kwargs):
            obs=original(*args,**kwargs)
            obs['devices'][1]['category']='插座'
            return obs
        with patch.object(wi.wizard,'observe',mixed):
            self.preview=self.call('preview')
            self.check(self.review(),1)

    def test_untrusted_exemption(self):
        # An upstream note exemption must not authorize a downstream material override.
        self.prepare(1)
        def insert(data):
            p=data.index('0\nENDSEC',data.index('ENTITIES'))
            return data[:p]+('0\nTEXT\n5\nF77\n330\n1001\n8\n注释\n1\nX2 改用四线\n'
                             '10\n41000\n20\n14000\n40\n160\n')+data[p:]
        self.revise(insert)
        with patch.object(wi,'_restrictions',return_value=[]):
            self.check(self.review(),2)

    def test_foreign_table(self):
        self.prepare(1)
        p=self.source/'结构层表.dxf'
        p.write_bytes(p.read_bytes().replace(b'AN1',b'XX1'))
        self.spec['sources']=old.app.inputs(self.source)
        (self.root/'project-card.json').write_text(json.dumps(self.spec),encoding='utf8')
        self.preview=self.call('preview')
        self.check(self.review(),0)
    def test_unfamiliar_layer(self):
        self.prepare(1)
        self.revise(lambda s:s.replace('DEVICE-机电','点-新').replace('POWER-支路','分支-新').replace('控箱','端部A'))
        self.check(self.review(auto=True),2,'2.2','6.6')

    def test_overlaid_foreign_layer(self):
        self.prepare(1)
        def overlay(data):
            i=data.index('0\nENDSEC',data.index('ENTITIES'))
            return data[:i]+('0\nLINE\n5\nF77\n330\n1001\n8\n异层\n10\n40913\n20\n4707\n11\n43113\n21\n4707\n')+data[i:]
        self.revise(overlay)
        self.check(self.review(auto=True),2)
        self.check(self.review(),2)

    def test_outside_power_frame(self):
        self.prepare(1)
        def foreign(data):
            i=data.index('0\nENDSEC',data.index('ENTITIES'))
            return data[:i]+('0\nLINE\n5\nF77\n330\n1001\n8\n异层\n10\n150000\n20\n4900\n11\n160000\n21\n4900\n')+data[i:]
        self.revise(foreign)
        self.check(self.review(auto=True),2,'2.2','6.6')

    def test_independent_system_rows(self):
        self.prepare(2)
        self.revise(lambda s:s.replace('RCB-16','MCB-16'))
        self.check(self.review(auto=True),3,'8.8','26.4')
        self.revise(lambda s:s.replace('BV-3x2.5-PC20-FC','BV-4x2.5-PC20-FC',1))
        r=self.review(auto=True)
        self.check(r,3,'6.4','19.2')
        self.assertTrue(r['pending'])

    def test_independent_legend(self):
        self.prepare(1,'legend')
        self.check(self.review(auto=True),1)

    def prepare_centimetre(self):
        from unittest.mock import patch
        import intake_fixture as f
        import re
        old_label=f.Document.label
        def scale(doc,text,point,tip=None):
            old_label(doc,text,[v/10 for v in point],[v/10 for v in tip] if tip else None)
        with patch.object(f.Document,'label',scale):
            self.prepare(2)
        def to_cm(text):
            def change(m):
                return m[1]+'\n'+format(Decimal(m[2])/10,'f')
            text=re.sub(r'^(10|20|40)\n(-?\d+)(?=\n)',change,text,flags=re.M)
            return text.replace('INSUNITS\n70\n4','INSUNITS\n70\n5').replace('1\nmm\n','1\ncm\n')
        self.revise(to_cm)

    def test_centimetre(self):
        self.prepare_centimetre()
        r=self.review(auto=True)
        self.check(r,3,'8.8','26.4')
        e=next(v['evidence'] for v in r['request']['components'] if v['kind']=='pipe')
        self.assertEqual(e['conversion']['source_unit'],'cm')
        self.assertEqual(e['conversion']['to_mm'],'10')
        self.assertEqual(Decimal(e['conversion']['native'][0][0]),Decimal('4102.6'))
        self.assertEqual(Decimal(e['raw_mm'][0][0]),41026)
        self.assertEqual(self.call('read',version=r['id']),r)
        self.revise(lambda s:s.replace('1\ncm\n','1\nmm\n',1))
        self.check(self.review(),0)
        self.revise(lambda s:s.replace('INSUNITS\n70\n5','INSUNITS\n70\n0'))
        self.check(self.review(auto=True),0)

    def test_each_sheet_unit_note(self):
        self.prepare_centimetre()
        # Fixture 2 has three drawings in the lower row and two in the upper row.
        data=(self.source/'电气.dxf').read_bytes().decode('gb18030')
        def annotate(sheets,unit):
            p=data.index('0\nENDSEC',data.index('ENTITIES'))
            notes=''.join(f'0\nTEXT\n5\nF7{i}\n330\n2001\n8\n注释\n1\n'
                          f'图纸单位 {unit} 标高单位 m 合成测绘2 24栋 D2\n'
                          f'10\n{250+i%3*3700}\n20\n{800+i//3*2500}\n40\n16\n'
                          for i in sheets)
            return data[:p]+notes+data[p:]
        for i in range(5):
            with self.subTest(sheet=i):
                self.revise(lambda _:annotate([i],'mm'))
                for auto in (True,False):
                    result=self.review(auto=auto)
                    self.check(result,0)
                    self.assertIsNone(result['request'])
                    self.assertTrue(result['pending'])
        self.revise(lambda _:annotate(range(5),'cm'))
        self.check(self.review(auto=True),3,'8.8','26.4')
        self.check(self.review(),3,'8.8','26.4')
