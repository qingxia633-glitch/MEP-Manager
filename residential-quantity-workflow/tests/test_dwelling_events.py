"""Independent event and publication checks using the synthetic component contract."""
import unittest
from copy import deepcopy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_power_components import socket, run, example, key_of, wall
from dwelling_events import room_proof, accept, ledger, recover, extra_event, pair_allowed, proposal


class HomeEvents(unittest.TestCase):
    def setUp(self):
        self.a = socket()
        self.r = run(self.a)
        self.line = next(iter(self.r["partial"].values()))
        self.pin = {"project":"p","request":key_of(self.a)}
        self.verdict = dict(binding=self.pin, reviewer="second-person", purpose="isolated-only",
                            checks=["scope","sources","services","gaps","rules","intervals"], items=[])

    def test_public_materials(self):
        x = ledger(self.a,self.r,[])
        self.assertEqual(len(x["materials"]),23)
        self.assertEqual(x["totals"],{"RPE25":"5.0","BV 4mm²":"16.8"})
        self.assertIsNone(x["formal"])
        self.assertIsNone(x["total"])
        self.assertFalse(x["aggregatable"])

    def test_only_drawing(self):
        a=example()
        x=ledger(a,run(a),[])
        self.assertEqual(x["totals"],{"RPE25":"1","BV 4mm²":"3"})
        self.assertTrue(all(r["kind"]=="水平" for r in x["materials"]))

    def test_replay(self):
        x=ledger(self.a,self.r,[])
        self.assertEqual(recover(self.a,self.r,[],x),x)

    def test_change_vertex(self):
        x=ledger(self.a,self.r,[])
        x["space"][0]["native"][0][0]+=1
        with self.assertRaises(ValueError):
            recover(self.a,self.r,[],x)

    def test_duplicate_event(self):
        self.line["events"].append(deepcopy(self.line["events"][0]))
        with self.assertRaises(ValueError):
            ledger(self.a,self.r,[])

    def test_omit_core(self):
        del self.line["events"][0]["wire_m"]["PE"]
        with self.assertRaises(ValueError):
            ledger(self.a,self.r,[])

    def test_reserve_not_geometry(self):
        x=ledger(self.a,self.r,[])
        self.assertEqual(len([e for e in x["space"] if e["kind"]=="allowance"
                              and e["design"] is None and e["physical"] is None]),3)

    def test_other_floor(self):
        self.a["scope"]["floor"]="8"
        with self.assertRaises(ValueError):
            ledger(self.a,self.r,[])

    def test_review(self):
        self.assertEqual(accept(self.verdict,self.pin,[]),[])

    def test_review_wrong_dwelling(self):
        with self.assertRaises(ValueError):
            accept(self.verdict,dict(self.pin,project="q"),[])

    def test_missing_independence(self):
        for k,v in [("checks",[]),("reviewer",""),("purpose","approved"),("items",["foreign"])]:
            with self.subTest(k=k),self.assertRaises(ValueError):
                accept(dict(self.verdict,**{k:v}),self.pin,[])

    def test_double_confirmation(self):
        q=dict(device="A1")
        with self.assertRaises(ValueError):
            accept(dict(self.verdict,items=[key_of(q)]*2),self.pin,[q])

    def test_valid_wall(self):
        p=wall()
        e=extra_event(p)
        self.assertEqual(e["pipe_m"],"0.1")
        self.assertEqual(e["wire_m"],dict(L="0.1",N="0.1",PE="0.1"))

    def test_wall_replacement_not_add(self):
        p=wall()
        p["existing"]=dict(members=["C","D"],source="1"*64,id="4"*64,path_m="0.100")
        with self.assertRaises(ValueError):
            extra_event(p)

    def test_room_label_is_local_evidence(self):
        data=[dict(value="客厅",area="test",local=[1,1,0],path=["F","A"])]
        self.assertEqual(room_proof(data,"test",[1,2],200),data[0])
        self.assertIsNone(room_proof(data,"adjacent",[1,2],200))
        self.assertIsNone(room_proof(data,"test",[501,2],200))
        self.assertIsNone(room_proof(data+data,"test",[1,2],200))

    def test_adjacent_cases(self):
        base=dict(stock=["BV","4","3","RPE25"], purpose="普通插座+弱电箱电源",
                  sides=["west","west"], rooms=["客厅","客厅"], ports=[{"x","y"}, set()],
                  boxes=["a","b"], conflicts=[], measured={"x"}, layout="demo", target="demo")
        self.assertTrue(pair_allowed(**base))
        for k,v in (("stock",["BV","6","3","RPE25"]),("purpose","其他"),
                    ("sides",["east","west"]),("rooms",["书房","客厅"]),
                    ("ports",[{"x"},{"z"}]),("boxes",["a","a"]),
                    ("conflicts",["operational"]),("measured",set()),("target","other")):
            with self.subTest(k=k):
                self.assertFalse(pair_allowed(**dict(base,**{k:v})))

    def test_invented_pair_is_not_a_reviewed_offer(self):
        item=wall()
        g=item["group"]
        g["members"][0]["h"]="B"
        g["members"][1]["h"]="FF"
        g["arrivals"]=["10"]
        item["circuit"]=key_of(self.line["row"])
        with self.assertRaises(ValueError):
            ledger(self.a,self.r,[dict(type="pair",basis=item)])
