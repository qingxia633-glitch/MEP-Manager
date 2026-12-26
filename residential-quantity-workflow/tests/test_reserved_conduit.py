import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import reserved_conduit as rc


def fixture(text="预留1xRPE25 CC WC",x=25,y=0):
    scope = dict(snapshot="e"*64,owner="D",unit="mm",drawing_id="EW",space="ModelSpace")
    segment = dict(h="A",owner="D",t="LINE",v=[[0,0,0],[80,0,0]])
    tag = {"0":["TEXT"],"330":["D"],"5":["B"],"1":[text]}
    lead = {"0":["LEADER"],"330":["D"],"5":["C"],"340":["B"],"71":["1"],
            "10":[str(x),"90"],"20":[str(y),"200"],"30":["0","0"]}
    return scope,[segment],[dict(raw=lead,text=tag)]


class Reservation(unittest.TestCase):
    def test_original(self):
        row = rc.observe(*fixture())[0]
        self.assertEqual(row["type"],"reserve")
        self.assertEqual(row["pipe"],["RPE","25"])
        self.assertEqual(row["methods"],["CC","WC"])
        self.assertEqual(row["hits"],["A"])

    def test_related(self):
        for text in ("预留管","预留空管","只预埋不穿线","只预埋，不穿线","仅预留管","预留 １×ＲＰＥ２５ CC WC"):
            with self.subTest(text):
                self.assertEqual(rc.parse(text)["type"],"reserve")

    def test_pulling(self):
        for text in ("预留管穿线","本段穿线","预留管同时穿线"):
            self.assertEqual(rc.parse(text)["type"],"wired")

    def test_noise(self):
        for text in ("预留线","预留出线","预留接线盒","预留套管","预留孔洞","配电箱导线预留","WL2"):
            self.assertEqual(rc.parse(text)["type"],"unrelated")

    def test_uncertain(self):
        for text in ("非预留管","预留管，另见说明","预留管内不得不穿线","本段预留管，其余穿线",
                     "后期施工","其他专业施工","预留管，后期穿线","预留0xRPE20","预留2xPC20",
                     "预留管除外","预留UNKNOWN25","预留PC20.5","预留SC0","预留SC-20","预留管预留线"):
            self.assertEqual(rc.parse(text)["type"],"pending",text)

    def test_mtext(self):
        s,e,p = fixture("25 CC WC")
        p[0]["text"].update({"0":["MTEXT"],"3":[r"预留1xRPE\P"]})
        self.assertEqual(rc.observe(s,e,p)[0]["pipe"],["RPE","25"])

    def test_specs(self):
        for name in ("JDG","PC","SC","RPE"):
            self.assertEqual(rc.parse("预留1×"+name+"Φ20mm管")["pipe"],[name,"20"])

    def test_binding(self):
        for x,y in ((10,10),(0,0),(-1,0),(90,0),(10,.000002)):
            self.assertFalse(rc.observe(*fixture(x=x,y=y))[0]["hits"])

    def test_competing(self):
        s,e,p = fixture()
        e.append(dict(e[0],h="A1"))
        self.assertFalse(rc.observe(s,e,p)[0]["hits"])

    def test_wrong_leader(self):
        for key,value in [("340","DA"),("330","A"),("60","1"),("71","0"),("5","00A")]:
            s,e,p = fixture()
            p[0]["raw"][key]=[value]
            with self.assertRaises(ValueError):
                rc.observe(s,e,p)

    def test_wrong_text(self):
        for key,value in [("5",["C"]),("60",["1"]),("1",["预留管","穿线"]),("330",["B0"])]:
            s,e,p = fixture()
            p[0]["text"][key]=value
            with self.assertRaises(ValueError):
                rc.observe(s,e,p)

    def test_repeat(self):
        s,e,p = fixture()
        with self.assertRaises(ValueError):
            rc.observe(s,e,p*2)

    def test_interval(self):
        r = rc.observe(*fixture())
        evidence = [dict(source=r[0]["source"],route="A",interval=["0","1/2"])]
        z = rc.intervals("A",r,evidence,[])
        self.assertEqual([x["type"] for x in z],["reserve","pending"])
        self.assertEqual(z[1]["start"],"1/2")
        self.assertEqual(rc.intervals("A",r,evidence,["also_pull"])[0]["type"],"conflict")

    def test_exceptions(self):
        r = rc.observe(*fixture())
        s,e,p = fixture("预留管穿线")
        p[0]["raw"]["5"]=["E"]
        p[0]["text"]["5"]=p[0]["raw"]["340"]=["F"]
        r += rc.observe(s,e,p)
        claims = [dict(source=v["source"],route="A",interval=["0","1" if i==0 else "1/2"]) for i,v in enumerate(r)]
        for n in (1,-1):
            out=rc.intervals("A",r[::n],claims[::n],[])
            self.assertEqual([v["type"]for v in out],["conflict","reserve"])
        self.assertEqual(rc.intervals("A",r,claims[:1],[])[0]["type"],"pending")

    def test_no_assumed_coverage(self):
        r = rc.observe(*fixture())
        self.assertEqual(rc.intervals("A",r,[],[])[0]["type"],"pending")
        with self.assertRaises(ValueError):
            rc.intervals("B",r,[dict(route="B",source=r[0]["source"],interval=["0","1"])],[])

    def test_missed_scope(self):
        r = rc.observe(*fixture(y=10))
        with self.assertRaises(ValueError):
            rc.intervals("A",r,[dict(route="A",source=r[0]["source"],interval=["0","1"])],[])

    def test_invalid_diameter(self):
        for text in ("预留RPE2 5","预留RPE999","预留JDG1","预留PC²⁵","预留SC2\n5","预留1xPCφ00"):
            self.assertEqual(rc.parse(text)["type"],"pending",text)

    def test_foreign_annotation(self):
        for key in ("snapshot","unit","floor","drawing_id","parent_path"):
            s,e,p=fixture()
            p[0]["raw"][key]=["different"]
            with self.assertRaises(ValueError):
                rc.observe(s,e,p)

    def test_reference_owner(self):
        s,e,p=fixture()
        e.append(dict(e[0],h="B",owner="F"))
        with self.assertRaises(ValueError):
            rc.observe(s,e,p)

    def test_hidden_competitor(self):
        s,e,p=fixture()
        e.append(dict(e[0],h="F",hidden=True))
        self.assertFalse(rc.observe(s,e,p)[0]["hits"])

    def test_no_string_span(self):
        r=rc.observe(*fixture())
        for v in ("01",{"0":"","1":""},[0,1],["0","1_0/10"]):
            with self.assertRaises(ValueError):
                rc.intervals("A",r,[dict(source=r[0]["source"],route="A",interval=v)],[])

    def test_competitor_loses_unique_hit(self):
        for y,hidden in [(0,True),(0,False),(-10,False)]:
            s,e,p=fixture()
            e.append(dict(e[0],h="A1",hidden=hidden,v=[[50,y,0],[50,50,0]]))
            extra=fixture("预留管穿线",x=50)[2][0]
            extra["text"]["5"]=extra["raw"]["340"]=["E"]
            extra["raw"]["5"]=["F"]
            obs=rc.observe(s,e,p+[extra])
            src=next(a["source"] for a in obs if a["type"]=="reserve")
            self.assertEqual(rc.intervals("A",obs,[dict(route="A",source=src,
                             interval=["0","1"])],[])[0]["type"],"pending")

    def test_spaces(self):
        for k,v in [("67","1"),("410","Layout1")]:
            s,e,p=fixture()
            p[0]["raw"][k]=[v]
            with self.assertRaises(ValueError):
                rc.observe(s,e,p)

    def test_cross_level(self):
        s,e,p=fixture()
        e[0]["v"][1][-1]=5
        with self.assertRaises(ValueError):
            rc.observe(s,e,p)
