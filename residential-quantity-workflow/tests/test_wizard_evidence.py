"""Independent legend, attribute and leader checks using fresh synthetic DXF."""
import re
import unittest
import test_wizard_v2 as v2


class BoundEvidence(unittest.TestCase):
    setUp=v2.Diagram.setUp
    prepare=v2.Diagram.prepare
    review=v2.Diagram.review
    call=v2.Diagram.call
    check=v2.Diagram.check
    revise=v2.Diagram.revise

    def fixture(self):
        self.prepare(1)
        return (self.source/'电气.dxf').read_bytes().decode('gb18030')

    def augment(self, data, value, only_power):
        # Duplicate the ownership and placement but create a separate hidden attribute.
        def append(m):
            if only_power and '\n10\n'+str(only_power)+'\n' not in m[0]:
                return m[0]
            return m[0]+m[0].replace('5\n','5\nB',1).replace('2\nA\n1\nT\n',
                    '60\n1\n2\n$TEXT$\n1\n'+value+'\n')
        return re.sub(r'0\nATTRIB\n5\n\w+\n330\n\w+\n8\n[^\n]+\n2\nA\n1\nT\n10\n[^\n]+\n20\n[^\n]+\n40\n140\n70\n1\n',append,data)

    def test_isolate_only_the_dependent_branch(self):
        s=self.fixture()
        for v in ('额定电压400V','额定电流20A','本次施工范围之外','不属于本工程','不纳入本期计量',
                  '回路:WL17','电源回路:X3','下缘距结构面300mm','下缘距板底300mm','250V'):
            with self.subTest(value=v):
                src=self.augment(s.replace('底边距地0.3m安装','距完成面 300 mm（下缘）'),v,False)
                self.assertIn('$TEXT$',src)
                self.revise(lambda _:src)
                for auto in (True,False):
                    self.check(self.review(auto=auto),1)

    def test_hidden_on_one_power_projection(self):
        s=self.fixture()
        self.revise(lambda _:self.augment(s,'回路:AL17',43113))
        self.check(self.review(auto=True),1)

    def test_compatible_properties_do_not_grant_extra_quantity(self):
        s=self.fixture()
        for v in ('额定电压220V','额定电流10安培','回路:X2','下缘距建筑完成面0.3米','220V 10A'):
            with self.subTest(value=v):
                self.revise(lambda _:self.augment(s,v,False))
                self.check(self.review(auto=True),2,'2.2','6.6')

    def test_coplanar_single_sample_and_text_required(self):
        s=self.fixture()
        for cell,field in [('底边距地0.3m安装','30\n3200'),('220V 10A','30\n3'),
                           ('普通五孔插座','210\n0\n220\n1\n230\n0'),
                           ('插座','70\n2\n44\n1200'),('插座','71\n2\n45\n500'),
                           ('插座','30\n1'),('插座','41\n0.5')]:
            with self.subTest(cell=cell,field=field):
                key=cell+'\n10\n'+('112913' if cell=='插座' else '')
                self.assertEqual(s.count(key),1)
                self.revise(lambda _:s.replace(key,cell+'\n'+field+key[len(cell):]))
                self.check(self.review(auto=True),1)

    def test_parallel_independent_branch_is_preserved(self):
        self.prepare(2)
        s=(self.source/'电气.dxf').read_bytes().decode('gb18030')
        for v in ('回路:X5','额定电流15A','不在本次施工范围内','本次施工范围之外',
                  '本设备不在本次施工范围内。','本设备不在本次施工范围内，另行施工'):
            with self.subTest(value=v):
                self.revise(lambda _:self.augment(s,v,43426))
                result=self.review(auto=True)
                self.check(result,2,'6.4','19.2')
                self.assertEqual({e['circuit'] for e in result['ledger'] if e['kind']!='device'},{'X5'})

    def test_scope_is_not_limited_to_attribute_owner(self):
        self.prepare(2)
        s=(self.source/'电气.dxf').read_bytes().decode('gb18030')
        for v in ('本户全部设备及支路均不纳入本次施工范围','本户全部设备及支路均不属于本次施工范围',
                  '本户所有设备及电气支路均由其他专业施工','全 层设备均另行施工','所有设备均取消',
                  '本设备不在本次施工范围内。其余支路均不计','整户插座均由甲方施工'):
            with self.subTest(value=v):
                self.revise(lambda _:self.augment(s,v,43426))
                for auto in (True,False):
                    self.assertFalse(self.review(auto=auto)['ledger'])
