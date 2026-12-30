"""Independent source and knowledge contract, no model calls or project files."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from semantic_candidates import parse
from semantic_knowledge import Knowledge
from test_semantic_candidates import src,sample
from test_installation_evidence import select_row,socket
from wizard_intake import detect


class TextSemantics(unittest.TestCase):
    def test_hidden_and_visible_mounting(self):
        for hidden,visible,expected in [('明暗：暗（壁装）','暗装',1),('明暗：明（壁装）','暗装',None),
                                           ('安装面：地面（明装）','吸顶安装',None),
                                           ('安装面：顶板（明装）','吸顶安装',1)]:
            with self.subTest(hidden=hidden):
                test=socket if '壁' in hidden else select_row
                self.assertEqual(test(attribute=('A',hidden),note=visible),expected)

    def test_axes_and_conflicts(self):
        for note,surface,finish in [('明暗：明（壁装）','墙面','明装'),('明暗：暗（壁装）','墙面','暗装'),
                                    ('安装面：顶板（明装）','顶面','明装'),('安装面：地面（明装）','地面','明装')]:
            record=parse(src('插座，'+note))
            self.assertEqual(record['installation']['surface'],[surface])
            self.assertEqual(record['installation']['finish'],[finish])
            self.assertFalse(record['eligible'])
        for note in ('明暗：明（壁装）\n暗装','安装面：顶板（明装），落地安装','强电插座（消防专业）'):
            r=parse(src('插座，'+note))
            self.assertTrue(r['conflicts'])
            self.assertEqual(r['state'],'待核')

    def test_negation_scope_and_exception(self):
        for text in ('除厨房外','其余同','均按说明','另有注明除外','不做','不设','不预留','仅预留','预留不穿线',
                     '二至四层（3层除外）','弱电设备','同上','卧室与客厅共用'):
            with self.subTest(text=text):
                r=parse(src('插座 '+text))
                self.assertEqual(r['state'],'待核')
                self.assertIsNone(r['applicability'])
        r=parse(src('二至四层厨房插座；安装面：顶板（明装）'))
        self.assertEqual(r['observed_scope']['ranges'],[[2,4]])
        self.assertIn('厨房',r['observed_scope']['rooms'])
        self.assertIsNone(r['applicability'])

    def test_scope_levels(self):
        with TemporaryDirectory() as folder:
            lib=Knowledge(Path(folder)/'notes.sqlite')
            for key in ('项目计量规则','设计说明','图例及符号','用户确认经验'):
                rid=lib.record([sample()],'参考','测试',level=key,conditions='同一原件',exceptions='单独说明除外')
                self.assertIn('跨项目',lib.suggest(sample(project='Other'))[0]['reason'])
                lib.revoke(rid,'测试')
                self.assertFalse(lib.suggest(sample()))

    def test_dwg_stays_an_inventory(self):
        with TemporaryDirectory() as folder:
            raw=Path(folder)/'图.dwg'
            raw.write_bytes(b'AC1032sample')
            info=detect(raw.parent)
            self.assertFalse(info['drawing_files'][0]['converted'])
            self.assertEqual(info['drawing_files'][0]['header'],'AC1032')
            self.assertTrue(info['issues'])
            self.assertEqual(list(raw.parent.iterdir()),[raw])
