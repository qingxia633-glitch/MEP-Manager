"""AC1018 input, projected geometry and schedule discovery controls."""
from pathlib import Path
import hashlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cad_dxf import Drawing, proxy
from cad_capture import area, schedule, category


def line(h, kind, owner, *groups):
    pairs = [(0, kind), (5, h), (330, owner), *groups]
    return "".join(f"{k}\n{v}\n" for k, v in pairs)


def fixture(entities, units=4):
    return ("0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1018\n9\n$DWGCODEPAGE\n3\nANSI_936\n"
            f"9\n$INSUNITS\n70\n{units}\n0\nENDSEC\n0\nSECTION\n2\nTABLES\n"
            + line("A", "BLOCK_RECORD", "1", (2, "*Model_Space"))
            + "0\nENDSEC\n0\nSECTION\n2\nENTITIES\n" + entities + "0\nENDSEC\n0\nEOF\n").encode("gb18030")


class Acquisition(unittest.TestCase):
    def load(self, data, pin=None):
        with tempfile.TemporaryDirectory() as root:
            src = Path(root)/"test.dxf"
            src.write_bytes(data)
            return Drawing(src, pin or hashlib.sha256(data).hexdigest())

    def test_model_and_original(self):
        db = self.load(fixture(line("11","LINE","A",(10,0),(20,0),(11,1),(21,2),(1000,"原始"))))
        self.assertEqual((db.model,db.raw["11"]["1000"]),("A",["原始"]))

    def test_changed_snapshot(self):
        with self.assertRaises(ValueError):
            self.load(fixture(""),"0"*64)

    def test_foreign_layout_model_owner(self):
        for mark in ((67,1),(410,"Layout1")):
            with self.subTest(mark=mark),self.assertRaises(ValueError):
                self.load(fixture(line("5","ACAD_PROXY_ENTITY","A",mark)))

    def test_units(self):
        with self.assertRaises(ValueError):
            self.load(fixture("",1))

    def test_duplicate_entity(self):
        with self.assertRaises(ValueError):
            self.load(fixture(line("3","LINE","A")+line("3","POINT","A")))

    def test_alias_or_zero(self):
        for name in ("03","0","a","-1"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.load(fixture(line(name,"POINT","A")))

    def test_truncated(self):
        with self.assertRaises(ValueError):
            self.load(fixture("")[:-7])

    def test_bad_proxy(self):
        for encoded in ("00", "ZZ", "080000000000000000"):
            self.assertIsNone(proxy({"5":["8"],"91":["525"],"310":[encoded],"93":["900"]}))

    def test_mirror_rotation_translation(self):
        model = (line("B","BLOCK_RECORD","1",(2,"name"))
                 +line("C","BLOCK","B",(2,"name"), (10,1),(20,2))
                 +line("D","LINE","B",(10,1),(20,2),(11,3),(21,2))
                 +line("E","INSERT","A",(2,"name"),(10,110),(20,-10),(50,90),(41,-3)))
        drawing = self.load(fixture(model))
        geo, = drawing.geometry("E")
        self.assertEqual(geo[0],["E","B","D"])
        self.assertLess(drawing.distance([110,-15,0],geo),1e-8)
        self.assertGreater(drawing.distance([110,-17,0],geo),.99)


class Discovery(unittest.TestCase):
    def test_polygons(self):
        plans = {"1":[[-1,-3],[2,-3],[2,3],[-1,3]], "2":[[2,-3],[6,-3],[6,3],[2,3]]}
        self.assertEqual(area([0,0],plans),"1")
        self.assertEqual(area([7,0],plans),"boundary")
        self.assertEqual(area([2,0],plans),"boundary")
        with self.assertRaises(ValueError):
            area([0,0],dict(plans,duplicate=plans["1"]))

    def test_sheet_title(self):
        self.assertEqual(category("建筑平面图"),"建筑")
        self.assertEqual(category("标准层梁平法施工图"),"梁")
        self.assertEqual(category("标准层结构板配筋图"),"板")
        self.assertEqual(category("户内动力平面图"),"动力")
        self.assertEqual(category("配电系统图（二）"),"配电系统")
        self.assertEqual(category("图例及主要设备材料表"),"图例")
        self.assertEqual(category("住宅"),"其他")

    def test_concave_crossing(self):
        from cad_capture import wire_area
        p = {"west":[[0,0],[10,0],[10,4],[4,4],[4,10],[0,10]]}
        for a,b,expected in [([1,8],[8,1],"boundary"),([1,7],[7,1],"boundary"),
                             ([1,8],[4,8],"boundary"),([1,8],[1,2],"west")]:
            self.assertEqual(wire_area([a,b],p),expected)
            self.assertEqual(wire_area([b,a],p),expected)
        self.assertEqual(wire_area([[1,8],[1,2],[8,2]],p),"west")
        self.assertEqual(wire_area([[1,8],[1,2]],p,True),"boundary")

    def test_layout_exclusion(self):
        d = Acquisition().load(fixture(line("12","TEXT","A",(67,1))+line("13","TEXT","A",(60,1))
                               +line("14","TEXT","A",(410,"Paper"))+line("15","TEXT","A")))
        self.assertEqual(d.entities,["15"])
        self.assertEqual(d.omitted,{"TEXT":3})


class Table(unittest.TestCase):
    def setUp(self):
        self.sheets = {"table":dict(category="配电系统",frame="B",boundary=[
            [0,0],[70,0],[70,60],[0,60]])}
        self.items = [("C","Ax9",1,50),("D","SP7",30,40),("E","L.N.PE",12,40),
                      ("F","RCB-16",20,40),("10","BV-4x6-RPE25-WC",37,40),
                      ("11","CC",43,40),("12","排风设备",49,40)]

    def rows(self,items=None,extra=""):
        data = line("B","INSERT","A",(2,"Title"))
        for h,name,x,y in (self.items if items is None else items):
            data += line(h,"TEXT","A",(1,name),(10,x),(20,y),(40,1))
        db = Acquisition().load(fixture(data+extra))
        return schedule(db,self.sheets,"sample","Ax9")

    def test_unrelated_project(self):
        row, = self.rows()
        self.assertEqual((row["label"],row["purpose"],row["model"],row["size"],
                          row["pipe"],row["n"],row["laying"]),
                         ("SP7","排风设备","BV","6","RPE25",4,"CC/WC"))
        self.assertEqual(self.rows(reversed(self.items)),[row])

    def test_no_specification(self):
        row, = self.rows(self.items[:4]+self.items[-1:])
        self.assertIsNone(row["model"])
        self.assertIsNone(row["n"])

    def test_no_header(self):
        with self.assertRaisesRegex(ValueError,"diagram"):
            self.rows(self.items[1:])

    def test_header_competition(self):
        with self.assertRaisesRegex(ValueError,"diagram"):
            self.rows(self.items+[("15","Ax9",2,19)])

    def test_reused_cell(self):
        with self.assertRaisesRegex(ValueError,"repeated row text"):
            self.rows(self.items+[("15","CC",43,40)])

    def test_wrong_source(self):
        with self.assertRaises(ValueError):
            self.rows(self.items[:-1],line("12","TEXT","B",(1,"排风设备"),(10,49),(20,40),(40,1)))

    def test_inconsistent_band(self):
        with self.assertRaises(ValueError):
            self.rows(self.items[:-1]+[("12","排风设备",49,42)])

    def test_no_partial_specification(self):
        with self.assertRaises(ValueError):
            self.rows(self.items[:5]+self.items[-1:])

    def test_missing_usage(self):
        with self.assertRaises(ValueError):
            self.rows(self.items[:-1])

    def test_reversed_order_of_columns(self):
        with self.assertRaisesRegex(ValueError,"misaligned"):
            self.rows(self.items[:-1]+[("12","排风设备",28,40)])

    def test_unsupported_method(self):
        with self.assertRaisesRegex(ValueError,"material"):
            self.rows(self.items[:5]+[("11","NONE",43,40)]+self.items[-1:])

    def test_hidden_method(self):
        with self.assertRaises(ValueError):
            self.rows(self.items[:5]+self.items[-1:],
                      line("11","TEXT","A",(1,"CC"),(10,43),(20,40),(40,1),(60,1)))

    def test_shifted_and_renumbered_diagram(self):
        changed=[(format(int(h,16)+100,"X"),label,x+1,y-10) for h,label,x,y in self.items]
        a,b=self.rows()[0],self.rows(changed)[0]
        for field in ("pipe","model","n","purpose","label"):
            self.assertEqual(a[field],b[field])
        self.assertNotEqual(a["traces"],b["traces"])

    def test_specification_comes_from_row(self):
        row,=self.rows(self.items[:4]+[("10","BV-3x4-RPE32-WC",37,40)]+self.items[5:])
        self.assertEqual((row["n"],row["size"],row["pipe"]),(3,"4","RPE32"))


class ChangeDrawing(unittest.TestCase):
    def translated(self,origin,layer,block,quantity):
        from cad_capture import _view
        data = (line("B","BLOCK_RECORD","1",(2,"base"))
              +line("C","BLOCK","B",(2,"base"),(10,0),(20,0))
              +line("D","INSERT","A",(2,"base"),(10,origin),(20,0))
              +line("E","BLOCK_RECORD","1",(2,block))
              +line("F","BLOCK","E",(2,block),(10,0),(20,0))
              +line("10","LINE","E",(10,0),(20,0),(11,0),(21,10))
              +line("11","LINE","A",(8,"Cable-a"),(10,origin+1),(20,1),(11,origin+6),(21,1)))
        for i in range(quantity):
            data+=line(format(i+32,"X"),"INSERT","A",(8,layer+"-lamp"),(2,block),(10,origin+1+i*5),(20,1))
        db=Acquisition().load(fixture(data))
        cfg=dict(project="P",floor="6",snapshot="a"*64,dxf="2"*64,layers=dict(device=layer,wire="Cable"),
                 legend={},plans={"new":[[0,0],[12,0],[12,12],[0,12]]})
        sh=dict(boundary=[[origin+x,y] for x,y in [(-1,-1),(20,-1),(20,30),(-1,30)]],
                frame="1A",inner=[],attrs={"子项名称":"楼","版本":"B","图号":"EF","单位":"mm"})
        return _view(db,sh,cfg,"D")[0]

    def test_plan_origin_layer_block_and_device_count(self):
        for origin,layer,block in ((0,"Symbol","Spot"),(-10000,"Appliance","嵌灯")):
            for count in range(3):
                with self.subTest(origin=origin,layer=layer,quantity=count):
                    view=self.translated(origin,layer,block,count)
                    self.assertEqual(len(view["hits"]),count)
                    self.assertEqual(len(view["devices"]),count)
                    self.assertEqual(view["wires"][0]["local"],[[1,1],[6,1]])
                    self.assertEqual(view["scope"]["origin"],[origin,0])
