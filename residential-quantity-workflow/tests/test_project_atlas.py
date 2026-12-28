"""Independent fabricated DXF group pairs for discovery only."""
from pathlib import Path
import json
import math
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from project_atlas import classify, scan
from project_legend import device, material
from project_registration import register


def row(kind, h, owner, *pairs):
    return [(0,kind),(5,h),(330,owner),*pairs]


def source(p, records, version="AC1018", blocks=()):
    data = [(0,"SECTION"),(2,"HEADER"),(9,"$ACADVER"),(1,version),
            (9,"$DWGCODEPAGE"),(3,"ANSI_936"),(9,"$INSUNITS"),(70,4),(0,"ENDSEC"),
            (0,"SECTION"),(2,"TABLES"),*row("BLOCK_RECORD","A",1,(2,"*Model_Space")),
            *row("BLOCK_RECORD","B",1,(2,"*Paper_Space")),
            *row("BLOCK_RECORD","C",1,(2,"Border")),(0,"ENDSEC"),
            (0,"SECTION"),(2,"BLOCKS"),*blocks,(0,"ENDSEC"),
            (0,"SECTION"),(2,"ENTITIES"),*records,(0,"ENDSEC"),(0,"EOF")]
    p.write_bytes("".join(f"{k}\n{v}\n" for k,v in data).encode(
        "gb18030" if version=="AC1018" else "utf-8"))
    return p


def title(rev="D", name="防雷平面图"):
    return row("INSERT","10","A",(2,"title"),(8,"TK"),(10,100),(20,80)) + sum((
        row("ATTRIB",f"2{i}","10",(2,k),(1,v)) for i,(k,v) in enumerate(
            [("图纸编号","Ｅ－１.０２"),("图纸名称",name),("项目名称","合成"),("版次",rev)])),[])


def rect(w=100,h=80,owner="A"):
    return row("LWPOLYLINE","40",owner,(90,4),(70,1),(10,0),(20,0),
        (10,w),(20,0),(10,w),(20,h),(10,0),(20,h))


class AtlasTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def test_lightning_and_alias(self):
        for title in ("防雷平面图"," 屋 面 防 雷 接 地 平 面 圖 ","避雷布置图"):
            self.assertEqual(classify(title)["role"],"防雷")

    def test_unknown_and_combined(self):
        self.assertTrue(classify("图?")["reason"])
        self.assertEqual(classify("图?")["title"],"图?")
        self.assertIn("系统",classify("光伏说明及系统")["types"])
        self.assertIn("剖面",classify("1-1剖面图")["types"])
        self.assertEqual(classify("标准层(３～９层)照明平面图")["floors"]["ranges"],[[3,9]])
        self.assertEqual(classify("二层、四层平面图")["floors"]["levels"],[2,4])
        self.assertFalse(classify("非标准层")["floors"]["standard"])

    def test_version_competition(self):
        one=source(self.root/"a.dxf",title()+rect())
        two=source(self.root/"b.dxf",title("E"),"AC1021")
        data=scan([two,one],"B","1","K")
        self.assertEqual(data["fields"]["revision"]["status"],"conflict")
        self.assertIsNone(data["fields"]["revision"]["value"])
        self.assertEqual(data["fields"]["project"]["value"],"合成")
        self.assertEqual(len(data["sheets"]),2)
        self.assertTrue(data["conflicts"])
        self.assertEqual(data, json.loads(json.dumps(scan([one,two],"B","1","K"))))

    def test_nested_frame_and_xref(self):
        block=row("BLOCK","30","C",(2,"Border"),(10,0),(20,0))+rect(50,40,"C")
        block+=row("BLOCK","31","F",(2,"EXT"),(70,4),(1,"../never/read.dwg"))
        src=source(self.root/"draw.dxf",title()+row("INSERT","11","A",
            (2,"Border"),(8,"TK"),(10,0),(20,0),(41,2),(42,2)),blocks=block)
        d=scan([src],"B","1","L")
        self.assertEqual(d["sheets"][0]["frame"]["size"],[100.0,80.0])
        self.assertEqual(d["files"][0]["refs"][0]["status"],"unresolved")
        self.assertEqual(d["fields"]["project"]["native_reference"][-1],"22")
        self.assertTrue(d["fields"]["project"]["review_required"])

    def test_plain_text_and_foreign_layout(self):
        src=source(self.root/"draw.dxf",rect()+row("TEXT","51","A",
            (10,8),(20,12),(1,"图名：地下室结构平面图"))+row("TEXT","52","A",
            (10,9),(20,7),(1,"图号：结施-1"))+row("TEXT","53","B",
            (10,9),(20,7),(1,"图号：电施-2"),(67,1)))
        d=scan([src],"B","1","L")
        self.assertEqual(d["sheets"][0]["sheet"],"结施-1")
        self.assertEqual(d["sheets"][0]["role"],"结构")

    def test_ambiguous_attr(self):
        src=source(self.root/"a.dxf",title()+row("ATTRIB","44","10",(2,"图名"),(1,"照明平面图")))
        d=scan([src],"B","1","L")
        self.assertTrue(d["conflicts"])
        self.assertIsNone(d["sheets"][0]["title"])

    def test_no_dwg_claim_or_legacy_json(self):
        p=self.root/"test.dwg"
        p.write_bytes(b"AC1032")
        r=scan([p],"B","1","L")
        self.assertEqual(r["files"][0]["status"],"unsupported")
        self.assertEqual(r["sheets"],[])
        self.assertIsNone(r["fields"]["project"]["value"])
        q=self.root/"data.json"
        q.write_text('{"sources":{},"settings":{}}')
        self.assertEqual(scan([q],"B","1","L")["files"][0]["status"],"unsupported")

    def test_repeated_handles(self):
        p=source(self.root/"dup.dxf",title()+title())
        with self.assertRaises(ValueError):
            scan([p],"B","1","L")


class LegendTests(unittest.TestCase):
    def test_device(self):
        d=device("单相二、三极床头柜插座 ２５０Ｖ １０Ａ","底边距地0.7米暗装 防溅")
        self.assertEqual(d["poles"],["二","三"])
        self.assertEqual(d["purpose"],["床头"])
        self.assertEqual(d["voltage"],["250"])
        self.assertEqual(d["current"],["10"])
        self.assertEqual(d["installation_height"],["0.7米"])
        self.assertIn("防溅",d["protection"])
        self.assertIn("暗装",d["mounting"])
        self.assertIn("弱电箱电源",device("弱电箱内独立强电电源")["purpose"])
        self.assertFalse(device("弱电箱")["purpose"])

    def test_material(self):
        for name in ("BVR","BV","BYJ","WDZ-BYJ","WDZN-BYJ","RVV"):
            a=material("WL12 "+name+"-２×４-RPE25-FC WS")
            self.assertEqual(a["wires"],[dict(model=name,count=2,section="4")])
            self.assertEqual(a["conduits"],[dict(model="RPE",diameter="25")])
            self.assertEqual(a["laying"],["FC","WS"])
            self.assertEqual(a["circuits"],["WL12"])
            self.assertFalse(a["eligible"])
        self.assertEqual(material("AB-BV-3X4")["wires"],[])
        for conduit in ("PC","PVC","RPE","JDG","SC"):
            a=material("预留1x"+conduit+"20")
            self.assertTrue(a["reserved"])
            self.assertFalse(a["wires"])
        self.assertIsNone(material("BV")["wires"][0]["count"])


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.s=dict(source="e.dxf",sha256="a"*64,project="A",building="B",floor="4",
                    layout="Test",revision="A",definition="F",sheet="P1",instance="D",
                    insertion=[0,0,0],base=[0,0,0],scale=[1,1,1],rotation=0,unit="mm")
        self.t=dict(self.s,sheet="P2",instance="E",insertion=[10,8,0],
                    scale=[-2,2,1],rotation=math.pi/2)
        self.anchors=[dict(path=["F",h],local=p) for h,p in zip(
            ("1","2","3","4"),([0,0],[1,0],[0,1],[1,1]))]

    def test_rotation_scale_mirror_and_inverse(self):
        r=register(self.s,[self.t],self.anchors)
        self.assertTrue(r["mirror"])
        self.assertEqual(r["scale"],2)
        self.assertEqual(r["status"],"candidate")
        self.assertLess(r["fit_error"],1e-6)
        for matrix,p,want in [(r["forward"],(1,2),(6,6)),(r["inverse"],(6,6),(1,2))]:
            for (a,b,t),v in zip(matrix,want):
                self.assertAlmostEqual(a*p[0]+b*p[1]+t,v)

    def test_no_cross_scope_or_competing_choice(self):
        for k in ("source","sha256","project","building","floor","layout","revision","definition","unit"):
            self.assertIsNone(register(self.s,[dict(self.t,**{k:"other"})],self.anchors)["forward"])
        for targets in ([],[self.t,self.t],[dict(self.t,scale=[1,2,1])]):
            self.assertIsNone(register(self.s,targets,self.anchors)["forward"])
        self.assertIsNone(register(self.s,[self.t],self.anchors[:2])["forward"])

class TitleRange(unittest.TestCase):
    def test_negative_scope_and_variant(self):
        self.assertFalse(classify("非标准楼层动力图")["floors"]["standard"])
        self.assertTrue(classify("标准楼层动力图")["floors"]["standard"])
        self.assertIn("平面",classify("住宅电气定位图")["types"])
