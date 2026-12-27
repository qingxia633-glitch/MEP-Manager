"""Issued views and independent quantities are not proof of electrical service."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dwelling_book import index_view, socket_trial, partition, key_of


def case():
    q=dict(frame="A",space="ModelSpace",snapshot="1"*64,sheet="power",project="Demo",building="B",floor="4",
           unit="mm",layout="west",panel="DB",panel_ref="B",revision="R",parent=[])
    items=[dict(h=h,kind=k,p=[i*1000,0,0],definition="F",attributes=[],area="west")
           for i,(h,k) in enumerate([("B","panel"),("C","socket"),("D","socket")])]
    wires=[dict(h="10",v=[[0,0,0],[1000,0,0]],area="west",layer="w",xd={}),
           dict(h="11",v=[[2000,0,0],[1000,0,0]],area="west",layer="w",xd={})]
    hits=[dict(edge=h,end=e,device=d,path=[d,"F","EE"],at=wires[int(h)-10]["v"][e],error=0)
          for h,e,d in [("10",0,"B"),("10",1,"C"),("11",1,"C"),("11",0,"D")]]
    row=dict(h="A0",label="X",panel="DB",use="socket",n=3,model="M",size="4",
             layout="west",source="3"*64)
    return dict(scope=q,devices=items,wires=wires,hits=hits,
                arrows=[dict(h="A1",label="X",tip=[800,0,0])],rows=[row])


class Plane(unittest.TestCase):
    def setUp(self):
        self.q=case()

    def trial(self,*x):
        return socket_trial(self.q,key_of(self.q),x or ("10","11"))

    def fail(self,*x):
        with self.assertRaises(ValueError):
            self.trial(*x)

    def test_local(self):
        r=self.trial()
        self.assertEqual(r["projected_m"],"2")
        self.assertEqual(r["wire_scenario_m"],"6")
        self.assertIsNone(r["budget"])
        self.assertIsNone(r["connection"])

    def test_pin(self):
        pin=key_of(self.q)
        self.q["hits"].pop()
        with self.assertRaises(ValueError):
            index_view(self.q,pin)

    def test_reverse(self):
        for w in self.q["wires"]:
            w["v"].reverse()
        for h in self.q["hits"]:
            h["end"]=1-h["end"]
        self.assertEqual(self.trial()["wire_scenario_m"],"6")

    def test_missing_end(self):
        self.q["hits"].pop()
        self.fail()

    def test_missing_arrow(self):
        self.q["arrows"]=[]
        self.fail()

    def test_tip_beyond(self):
        self.q["arrows"][0]["tip"]=[-1,0,0]
        self.fail()

    def test_multi_hit(self):
        self.q["hits"].append(dict(self.q["hits"][0],device="D",path=["D","F","E"]))
        self.fail()

    def test_duplicate_id(self):
        self.q["devices"].append(dict(self.q["devices"][0],h="00b"))
        self.fail()

    def test_competing_row(self):
        self.q["rows"].append(dict(self.q["rows"][0],h="A2"))
        self.fail()

    def test_crossing(self):
        self.q["wires"][1]["area"]="boundary"
        self.fail()

    def test_another_plan(self):
        self.q["rows"][0]["layout"]="other"
        self.fail()

    def test_reference(self):
        self.q["hits"][0]["path"][1]="FF"
        self.fail()

    def test_no_panel(self):
        self.q["scope"]["panel_ref"]="C"
        self.fail()

    def test_missing_qty(self):
        self.q["rows"][0]["n"]=None
        self.fail()

    def test_repeated(self):
        self.fail("10","11","11")

    def test_unsupported(self):
        self.q["wires"][1]["bulge"]=[0.3]
        self.fail()

    def test_disconnected(self):
        self.q["devices"].append(dict(self.q["devices"][1],h="E"))
        self.q["hits"][2].update(device="E",path=["E","F","EE"])
        self.fail()

    def test_finite(self):
        self.q["wires"][0]["v"][0][0]="NaN"
        self.fail()

    def test_competing_label(self):
        self.q["arrows"].append(dict(self.q["arrows"][0],h="A3",label="Y",tip=[1520,0,0]))
        self.fail()

    def test_wires_only_node(self):
        self.q["hits"]=[v for v in self.q["hits"] if v["device"]!="C"]
        self.assertEqual(self.trial()["projected_m"],"2")

    def test_tee(self):
        self.q["hits"]=[v for v in self.q["hits"] if v["device"]!="C"]
        self.q["wires"].append(dict(self.q["wires"][0],h="12",v=[[1000,0,0],[1000,500,0]]))
        self.fail()



    def test_ordered_chain(self):
        for value in ("10",{"10":0},{"10"}):
            with self.assertRaises(ValueError):
                socket_trial(self.q,key_of(self.q),value)

    def test_unresolved_curved_competitor(self):
        self.q["wires"].append(dict(self.q["wires"][0],h="12",v=[[800,0,0],[800,500,0]],bulge=[0.3]))
        self.fail()

    def test_symbol_owner(self):
        for other in ("EE","EF"):
            q=self.q
            q["devices"][1]["definition"]=other
            for hit in q["hits"]:
                if hit["device"]=="C":
                    hit["path"]=["C",other,"EE" if other=="EF" else "EF"]
            self.fail()

    def test_nested_shared(self):
        for hit in self.q["hits"]:
            hit["path"]=[hit["device"],"F","AA","AB","EE"]
        self.assertEqual(self.trial()["projected_m"],"2")

    def test_wrong_space(self):
        self.q["scope"].pop("space")
        self.fail()
        for space in ("PaperSpace",None,""):
            self.q["scope"]["space"]=space
            self.fail()

    def test_source_station(self):
        self.q["hits"][0]["at"]=[-10,0,0]
        self.fail()

    def test_no_cross_drawing(self):
        self.q["rows"][0]["panel"]="F"
        self.fail()

class Book(unittest.TestCase):
    def setUp(self):
        self.r=dict(stage="research",scenario="B",item="wire",model="X",size="4",unit="single_m",
                    layout="L",floor="3",room=None,circuit="C",panel="A",use="socket",
                    event="E",amount="0.987654321012345678909876543210123456789",source="1"*64)
        self.rows=[self.r,dict(self.r,event="F",amount="1")]

    def totals(self):
        return partition(self.rows,key_of(self.rows))

    def test_full(self):
        t=self.totals()
        self.rows.reverse()
        self.assertEqual(t,self.totals())
        self.assertEqual(list(t["stock"].values()),["1"+self.r["amount"][1:]])

    def test_scenarios(self):
        self.rows[1].update(stage="approved")
        self.assertEqual(len(self.totals()["stock"]),2)

    def test_debit(self):
        self.rows.append(dict(self.r,room="other"))
        with self.assertRaises(ValueError):
            self.totals()

    def test_units(self):
        self.r.update(unit="pipe_m")
        with self.assertRaises(ValueError):
            self.totals()

    def test_null(self):
        self.r.update(amount=None,stage="missing")
        self.assertEqual(self.totals()["open"],1)

    def test_invalid(self):
        self.r.update(amount="NaN")
        with self.assertRaises(ValueError):
            self.totals()

    def test_circuit_aggregation(self):
        self.rows[1]["circuit"]="other"
        t=self.totals()
        self.assertEqual(len(t["service"]),2)
        self.assertEqual(len(t["panel_use"]),1)
