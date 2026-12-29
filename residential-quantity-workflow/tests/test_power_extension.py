import sys
from pathlib import Path
import unittest
from copy import deepcopy
from decimal import Decimal as D

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import power_extension as ex


def wire(a,b):
    return dict(area="west",layer="WIRE-动力",v=[[*a,0],[*b,0]],xd={})


class PowerStudyTests(unittest.TestCase):
    def setUp(self):
        self.wires={"a":wire((1000,0),(0,0)), "b":wire((1000,0),(1000,3000))}
        self.edges={
            "a":dict(nodes=[[["a",0],["b",0]],[["a",1]]],devices=[[],["P"]],labels=["tip"]),
            "b":dict(nodes=[[["a",0],["b",0]],[["b",1]]],devices=[[],["X"]],labels=[])}
        self.symbol=[dict(k="A",v="空调插座",flags="1"),dict(k="$TEXT$",v="B",flags="0")]

    def route(self):
        return ex._trace(self.wires,self.edges,"a","tip","P","west")

    def test_missing_proof(self):
        for receipt in (None,"f"*64):
            answer=ex.study(Path("missing"),Path("missing"),project={},receipt=receipt)
            self.assertEqual(answer["status"],"unavailable")
            self.assertEqual(answer["display"],[])
            self.assertIsNone(answer["formal"])

    def test_geometry_and_unit(self):
        self.assertEqual(self.route(),(["a","b"],"X"))
        for a,b in [((0,0),(300,400)),((1,1),(401,-299)),((700,1200),(400,1600))]:
            self.assertEqual(ex._metres(wire(a,b),"mm"),D("0.5"))
        for unit in ("m","",None):
            with self.assertRaises(ValueError):
                ex._metres(wire((0,0),(10,0)),unit)
        self.assertIsNone(ex._metres(dict(self.wires["a"],bulge=[1]),"mm"))

    def test_stale_or_foreign_continuation(self):
        for change in (dict(area="other"),dict(xd={"tag":"other"}),dict(layer="other"),
                       dict(v=[[1001,0,0],[1000,3000,0]]),dict(v=[[1000,0,0],[1000,3000,1]])):
            self.wires["b"]=dict(wire((1000,0),(1000,3000)),**change)
            self.assertIsNone(self.route())

    def test_competition(self):
        original=deepcopy(self.edges)
        for change in (dict(labels=["tip"]),dict(devices=[[],["Y","X"]]),dict(devices=[[],[]])):
            self.edges["b"]=dict(original["b"],**change)
            self.assertIsNone(self.route())
        self.edges=original
        self.edges["a"]["nodes"][0].append(["c",0])
        self.assertIsNone(self.route())

    def test_wet_leader_scope_and_crossing(self):
        view=dict(devices=[dict(h="P",area="west",kind="panel"),dict(h="X",area="west",kind="lamp")],
                  wires=[dict(w,h=h) for h,w in self.wires.items()],scope=dict(unit="mm"))
        card=dict(aliases=[dict(view="A",h="P"),dict(view="B",h="strong")])
        system=dict(label="W",purpose="卫生间电源",panel="L",n=3,pipe="RPE25",model="BV",size="4",laying="CC/WC")
        cap=dict(views={"A":view},sheets={"A":dict(category="照明",attrs={"图名":"户内照明平面图"})},
                 inventory=dict(cards=[card]),rows=[system])
        leader=dict(h="tip",labels=["W"],landings=[["a"]])
        edges=[dict(e,h=h) for h,e in self.edges.items()]
        traces={"A":dict(edges=edges,leaders=[leader])}
        scope=dict(layout="west",sheet="B",panel_ref="strong",panel="L")
        def run():
            return list(ex._bath(cap,traces,scope))
        self.assertEqual(D(run()[0]["wire_if_m"]),12)
        scope["panel_ref"]="unlinked"
        self.assertEqual(run(),[])
        scope["panel_ref"]="strong"
        traces["A"]["leaders"].append(dict(h="other",labels=["T","S"],landings=[["b"],[]]))
        self.assertEqual(run(),[])
        traces["A"]["leaders"].pop()
        leader["labels"].append("T")
        self.assertEqual(run(),[])

    def test_code_and_visibility(self):
        self.assertTrue(ex._signature(self.symbol,"B"))
        for code in ("Y","W",""):
            self.assertFalse(ex._signature(self.symbol,code))
        self.assertFalse(ex._signature(self.symbol*2,"B"))
        for change in (dict(flags="0"),dict(v="取消")):
            self.assertFalse(ex._signature([dict(self.symbol[0],**change),self.symbol[1]],"B"))

    def test_separate_endpoint(self):
        z=dict(finish_m="9.000",slab_m="8.900")
        self.assertEqual(ex._rise(z,"底边0.3"),D("0.400"))
        self.assertEqual(ex._rise(dict(z,slab_m="8.650"),"底边0.3"),D("0.650"))
        for h in (None,"中心0.3","底边不明","底边0.3~0.5"):
            self.assertIsNone(ex._rise(z,h))

    def test_withdrawal_and_double_count(self):
        q=dict(edge="a",device=None,kind="水平",sheet="S",circuit="C",spec="RPE25",core=None)
        copper=[dict(q,spec="BV 4mm²",core=k) for k in ["L","N","PE"]]
        rows=[q,*copper]
        before=deepcopy(rows)
        self.assertTrue(ex._arrived(rows,"S","C","a","X"))
        for edited in ([],rows[:-1],rows*2,rows+[dict(q,device="X",kind="竖向")]):
            self.assertFalse(ex._arrived(edited,"S","C","a","X"))
        self.assertEqual(rows,before)
