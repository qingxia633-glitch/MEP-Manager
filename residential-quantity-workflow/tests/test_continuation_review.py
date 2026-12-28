"""Synthetic evidence, no project handles or expected project totals."""
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from continuation_review import anchor, authorize, extend, crossing, bedside
from review_equipment import select, apply
from socket_budget import key_of


class Addition(unittest.TestCase):
    def setUp(self):
        row=dict(label="C",n=3,model="BVR",size="6",pipe="PC32")
        scope=dict(floor="9",layout="L",sheet="P1")
        self.anchor=dict(id="start",kind="horizontal",edge="a",circuit="C",scope=key_of(scope))
        self.base=dict(space=[self.anchor],materials=[],totals={"PC32":"1","BVR 6mm²":"3"})
        common=dict(scope=scope,circuit="C",row=row,first="a",anchor="start",conduit=True,all_cores=True)
        self.graph=dict(edges=[dict(h="b",native_m="2",native=dict(v=[[1050,0,0],[3050,0,0]]))])
        self.gap=dict(common,kind="gap",chain=["b"],proof=dict(restore=True,cross_connect=False,
            observed=dict(parts=["a","b"],mm="50"),points=[[1000,0,0],[1050,0,0]]))
        self.ports=dict(common,kind="ports",chain=["b"],proof=dict(inlet=["a",0],outlet=["b",1],
            device="D",from_m="4",to_m="5.25",distinct_runs=True))
        self.menu=dict(binding="v",options=[self.gap,self.ports])

    def measure(self,*choices):
        return extend(self.base,self.menu,authorize(self.menu,list(choices),"team","reviewed"),self.graph)

    def test_crossing_keeps_primary_once(self):
        result,d=self.measure(1)
        self.assertEqual(D(result["totals"]["PC32"]),D("3.05"))
        self.assertEqual(D(d["added"]["BVR 6mm²"]),D("6.15"))
        self.assertIsNone(d["formal"])
        self.assertEqual(len(d["events"]),2)
        self.assertEqual(self.base["space"],[self.anchor])

    def test_retained_incoming_outgoing(self):
        r,d=self.measure(2)
        self.assertEqual(D(d["added"]["PC32"]),D("4.50"))
        self.assertEqual([(e["design"]["start_m"],e["design"]["stop_m"]) for e in r["space"][1:3]],
                         [("4","5.25"),("5.25","4")])
        self.assertTrue(all(x["port"] is None and x["physical"] is None for x in r["space"][1:]))

    def test_stale_scope_and_changed_evidence(self):
        choice=authorize(self.menu,[1],"team","reviewed")
        for key,val in [("binding","v2"),("options",[self.ports])]:
            with self.assertRaises(ValueError):
                extend(self.base,dict(self.menu,**{key:val}),choice,self.graph)
        self.gap["row"]["pipe"]="RPE40"
        with self.assertRaises(ValueError):
            extend(self.base,self.menu,choice,self.graph)

    def test_duplicate_or_withdrawn(self):
        for picks in ([],[1,1],[True],[0],[1,2]):
            with self.assertRaises(ValueError):
                self.measure(*picks)

    def test_already_measured(self):
        for case,k,v in [(1,"horizontal","b"),(2,"vertical","a"),(1,"gap","a / b")]:
            self.base["space"]=[self.anchor,dict(id="old",kind=k,edge=v,device="D")]
            with self.subTest(kind=k), self.assertRaises(ValueError):
                self.measure(case)

    def test_same_material_event_other_identity(self):
        self.base["space"].append(dict(self.anchor,id="other",edge="z",native=[[1020,0,0],[1030,0,0]]))
        with self.assertRaises(ValueError):
            self.measure(1)

    def test_shared_physical_rise_not_two(self):
        self.ports["proof"]["distinct_runs"]=False
        with self.assertRaises(ValueError):
            self.measure(2)

    def test_conduit_only_cannot_add_wires(self):
        self.gap["all_cores"]=False
        with self.assertRaises(ValueError):
            self.measure(1)
        part=dict(row=self.gap["row"],events=[dict(self.anchor,pipe_m="1",wire_m={"L":"1","N":"1"})])
        with self.assertRaises(ValueError):
            anchor(part,"C","a")

    def test_other_circuit(self):
        self.anchor["circuit"]="Z"
        with self.assertRaises(ValueError):
            self.measure(1)

    def test_branch_or_crossed_connection(self):
        gap=dict(crossers=["z"],parts=["a","b"],mm="50")
        obs=dict(gap,status="crossing_candidate",geometry=dict(collinear=True,
                 endpoints_mm=self.gap["proof"]["points"]))
        def leg(p,q,i):
            devices=[[{"h":"d"}],[]]
            return dict(native=dict(v=[p,q]),nodes=[["a"],["b"]],devices=devices[::i])
        edges={"a":leg([0,0,0],[1000,0,0],1),"b":leg([1050,0,0],[1100,0,0],-1)}
        def run():
            return crossing(gap,obs,{"first":"a"},edges,dict(gaps=[gap]))
        self.assertEqual(run()[1],["b"])
        edges["b"]["nodes"][1].append("z")
        with self.assertRaises(ValueError):
            run()

    def test_one_device_two_ends_only(self):
        d=dict(h="D",p=[],local=[],transform={})
        walls=[dict(path=[k],snapshot=k,residual_mm=.004,parallel=True,unique=True,
                    interior=True,projected_mm=[1,3]) for k in ("W","Z")]
        edges={k:dict(nodes=[[k],[k]],devices=[[d],[]]) for k in ("a","b")}
        study=dict(device="D",arrival=("a",0),contacts=[["a",0],["b",0]],nearest=walls,
                   reason=[],legend=dict(labels=["底边距地0.6m"]))
        level=dict(slab_m="5",finish_m="5.2")
        end=dict(level,device="D",role="CT",height_m="0.6")
        def run():
            return bedside(study,dict(device="D",matched_pair=True,projections=walls),
                  dict(arm=dict(study=dict(group=dict(ends={"a":[end]})))),edges,dict(quantity=level))
        self.assertEqual(run()[-2:],("5.8","5"))
        walls[1]["unique"]=False
        with self.assertRaises(ValueError):
            run()
        walls[1]["unique"]=True
        study["contacts"].pop()
        with self.assertRaises(ValueError):
            run()


class SymbolReview(unittest.TestCase):
    def test_symbol_only(self):
        rows=[dict(id="X",diagram=1,reviewable=True,conditional=None,installed=None,box=None)]
        decision=select(rows,"A",[1],"team","reference")
        apply(rows,"A",decision)
        self.assertEqual(rows[0]["conditional"],1)
        self.assertIsNone(rows[0]["installed"])
        self.assertIsNone(rows[0]["box"])
        with self.assertRaises(ValueError):
            apply(rows,"A",decision)

    def test_cannot_select_uncertain_symbol_even_in_fresh_review(self):
        row=dict(diagram=1,reviewable=False,conditional=None)
        with self.assertRaises(ValueError):
            select([row],"A",[1],"team","reference")

    def test_alias_foreign_and_repeat(self):
        row=dict(diagram=1,reviewable=True,conditional=None)
        proof=select([row],"A",[1],"team","reference")
        for flags,key in [({},"B"),({"reviewable":False},"A"),({"diagram":None},"A"),({"id":"other"},"A")]:
            with self.assertRaises(ValueError):
                apply([dict(row,**flags)],key,proof)
        with self.assertRaises(ValueError):
            select([row],"A",[1,1],"team","reference")
