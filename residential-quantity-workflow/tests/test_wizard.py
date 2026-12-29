"""Public wizard boundaries. No project-specific inputs."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wizard


class WizardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dwg = self.root / "输入.dwg"
        self.dwg.write_bytes(b"AC1032sample")
        self.selection = dict(building="3栋", floor="11", layout="X")
        self.preview = wizard.preview(self.root, self.selection)

    def survey(self, answers, **changes):
        return wizard.survey(self.root, dict(self.selection, **changes),
                             self.preview["token"], answers, "测试")

    def test_incomplete(self):
        result = self.survey({})
        self.assertEqual(result["status"], "pending")
        self.assertGreaterEqual(len(result["issues"]), 6)
        self.assertIn("DWG", "".join(result["issues"]))
        self.assertFalse(result["quantity_allowed"])
        self.assertIsNone(result["project"])
        self.assertFalse(result["devices"] or result["lines"] or result["rows"])
        self.assertEqual(list(self.root.iterdir()), [self.dwg])
        json.dumps([result, self.preview], allow_nan=False)

    def test_other_household(self):
        with self.assertRaises(ValueError):
            self.survey({}, layout="Y")

    def test_stale(self):
        self.dwg.write_bytes(b"AC1032revision")
        with self.assertRaises(ValueError):
            self.survey({})

    def test_foreign_answers(self):
        for answers in ([], {"project": {}}, {"quantity_allowed": True}, {"sources": "ok"}):
            with self.subTest(answers=answers), self.assertRaises(ValueError):
                self.survey(answers)

    def test_malformed_scope(self):
        with self.assertRaises(ValueError):
            wizard.preview(self.root, dict(self.selection, floor=11))

    def test_scope_and_type_preflight(self):
        issues = wizard.preflight(dict(sources={}, settings={"layers":{}, "building": 3}, refs={}))
        self.assertGreater(len(issues), 10)
        self.assertIn("楼栋", " ".join(issues))

    def test_multilingual_titles(self):
        from project_atlas import classify
        self.assertEqual(wizard.role(classify("配电箱回路系统图")), "系统")
        self.assertEqual(wizard.role(classify("住宅电气定位图")), "定位")
        self.assertEqual(wizard.role(classify("标准楼层动力图")), "楼层")
        self.assertEqual(wizard.role(classify("非标准层动力平面图")), "楼层")
        self.assertEqual(wizard.role(classify("住户插座及动力布置图")), "动力")
        self.assertIsNone(wizard.role(classify("户内动力及设备定位图")))

    def test_floor_scope(self):
        for label in ["标准层 6F-10F", "地下二层", "设备层", "屋面", "非标准层 2F"]:
            self.assertFalse(wizard.accepts_floor(label, "3"))
        self.assertTrue(wizard.accepts_floor("非标准层 2F", "2"))
        self.assertTrue(wizard.accepts_floor("标准层 6F-10F", "9"))

    def test_boundary(self):
        rectangle = [[0,0],[100,0],[100,70],[0,70]]
        self.assertEqual(wizard.position([99.99,35], rectangle), "inside")
        self.assertEqual(wizard.position([100+1e-8,35], rectangle), "boundary")
        self.assertEqual(wizard.position([101,35], rectangle), "outside")

    def test_row_link_rejects_competition(self):
        lines = [{"world":[[0,0],[30,0]]}, {"world":[[15,0],[50,0]]}]
        self.assertIsNone(wizard.hit([20,0], lines))
        self.assertEqual(wizard.hit([10,0], lines), 0)
        self.assertIsNone(wizard.hit([30,20], lines))


class BorderlessTests(unittest.TestCase):
    """An explicit, one-row document is not automatically a drawing sheet."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.src = Path(tmp.name) / "楼层原表.dxf"
        self.settings = dict(building="7栋", project_number="Z-91", revision="D", floor="5")
        self.headers = ["工程编号：Z-91", "楼栋：7栋", "版次：D", "图名：建筑剖面图", "单位：mm"]

    def bind(self, headers, extra=(), owner="A"):
        from project_fields import level_rows
        from dwelling_input import digest_file
        cells = [(h,v,x,y,"A") for h,v,x,y in [("31","5F",0,0),("32","13.000",900,0),
                 ("33","3200",2100,0)]]
        cells.extend((format(70+j,"X"),text,0,3000+j*300,owner) for j,text in enumerate(headers))
        cells.extend(extra)
        body="".join(f"0\nTEXT\n5\n{h}\n330\n{o}\n8\nT\n1\n{text}\n10\n{x}\n20\n{y}\n"
                     for h,text,x,y,o in cells)
        self.src.write_bytes(("0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1018\n9\n$DWGCODEPAGE\n3\nANSI_936\n"
            "9\n$INSUNITS\n70\n4\n0\nENDSEC\n0\nSECTION\n2\nTABLES\n0\nBLOCK_RECORD\n5\nA\n330\n1\n"
            "2\n*Model_Space\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n"+body+
            "0\nENDSEC\n0\nEOF\n").encode("gb18030"))
        rows = level_rows(self.src,"5")["section"]
        return wizard.bind_table(self.src,digest_file(self.src),"section",rows,self.settings)

    def test_single_table_not_sheet(self):
        proof=self.bind(self.headers)
        self.assertEqual(proof["cells"],["31","32","33"])
        self.assertEqual(proof["identity"]["revision"]["native_reference"],["A","48"])
        self.assertIsNone(proof["frame"])

    def test_no_unbound_table(self):
        for variant in (self.headers[:i]+self.headers[i+1:] for i in range(5)):
            with self.subTest(variant=variant),self.assertRaises(ValueError):
                self.bind(variant)

    def test_conflicting_identity(self):
        for title in ("工程编号：Z-92","栋号：8栋","版本：E","图名：结构层表","单位：m"):
            with self.subTest(title=title),self.assertRaises(ValueError):
                self.bind(self.headers+[title])

    def test_foreign_source(self):
        with self.assertRaises(ValueError):
            self.bind(self.headers,owner="B")
        with self.assertRaises(ValueError):
            self.bind(self.headers,extra=[("99","6F",0,900,"A")])

    def test_other_table_role(self):
        with self.assertRaises(ValueError):
            self.bind([x.replace("建筑剖面图","结构标高表") for x in self.headers])


if __name__ == "__main__":
    unittest.main()
