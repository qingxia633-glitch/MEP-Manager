import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_project_atlas import row, title, rect, source, scan
from project_legend import legend_rows
from project_registration import register


class Scope(unittest.TestCase):
    def atlas(self, name,level):
        with TemporaryDirectory() as t:
            records=title(name=name)+rect()+row("ATTRIB","FE","10",(2,"楼层"),(1,level))
            records+=row("TEXT","CF","A",(10,10),(20,50),(1,"L.03    住宅照明平面图    标准层 5F-10F"))
            return scan([source(Path(t)/"a.dxf",records)],"B","7","K")

    def test_explicit_floor_with_reference(self):
        f=self.atlas("住宅照明平面图","7F")["fields"]["floor"]
        self.assertEqual(f["native_reference"][-1],"FE")
        self.assertEqual(f["value"],"7")
        self.assertEqual(self.atlas("住宅照明平面图","17F")["fields"]["floor"]["status"],"missing")

    def test_disagreeing_title(self):
        self.assertEqual(self.atlas("七层平面图","6F")["fields"]["floor"]["status"],"conflict")

    def test_directory_text_requires_directory(self):
        self.assertFalse(self.atlas("照明","7F")["directory"])
        d,=self.atlas("图纸目录","7F")["directory"]
        self.assertEqual((d["sheet"],d["status"]),("L.03","missing"))
        self.assertIsNone(d["revision"])

    def test_material_row_in_catalogue(self):
        raw=title(name="线型表及选用图集目录")+rect()+row("TEXT","CE","A",(10,2),(20,10),
                                                            (1,"AB-WR-2x2.5    JDG20 CE WS"))
        with TemporaryDirectory() as t:
            self.assertFalse(scan([source(Path(t)/"b.dxf",raw)],"B","7","K")["directory"])

    def test_foreign_number(self):
        from test_project_atlas import RegistrationTests
        ref=RegistrationTests()
        ref.setUp()
        self.assertIsNone(register(dict(ref.s,discipline="电气"),[dict(ref.t,discipline="结构")],
                                   ref.anchors)["forward"])
        self.assertIsNone(register(dict(ref.s,project_number="R"),[dict(ref.t,project_number="S")],
                                   ref.anchors)["forward"])

    def test_height_and_method_different_dimensions(self):
        class DB:
            raw={"A":{"10":["40"],"20":["0"]}}
            def tags(self,h): return {"A":"S"}
            def attributes(self,h):return []
        sheet=dict(source="a",sheet="b")
        def read(note):
            cells=[dict(text="插座",location=[300,0]),dict(text=note,location=[12000,0]),
                   dict(text="暗装",location=[15000,0])]
            result,=legend_rows(DB(),sheet,cells,["A"])
            return result
        data=read("距完成面 1350 mm（下缘）")
        self.assertEqual(data["parsed"]["installation_height"],["1350 MM"])
        self.assertIn("下缘",data["parsed"]["reference"])
        self.assertEqual(data["status"],"candidate")
        self.assertEqual(read("距地1.20m")["status"],"candidate")
        self.assertEqual(read("明装")["status"],"conflict")
