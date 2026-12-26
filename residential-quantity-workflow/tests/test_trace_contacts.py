"""Interval competition, no electrical or quantity grant."""
import sys
from pathlib import Path
import math
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import branch_trace as bt
import test_branch_trace as prior


class PathContact(unittest.TestCase):
    def setUp(self):
        t = prior.Chain()
        t.setUp()
        self.db, self.rows, self.proof = t.db, t.legs, t.links

    def study(self, *other, step=1, **kw):
        return bt.trace(self.db, self.rows[::step], [*self.rows, *other][::step], self.proof, **kw)

    def test_interior_tee(self):
        for step in (1,-1):
            self.assertIsNone(self.study(prior.edge("F",(150,0),(150,200)),step=step)["material"])

    def test_interior_overlaps(self):
        for a,b in (((100,0),(200,0)), ((300,100),(300,200)), ((320,0),(-10,0))):
            for u,v in ((a,b),(b,a)):
                for step in (1,-1):
                    with self.subTest(a=u,step=step):
                        self.assertIsNone(self.study(prior.edge("F",u,v),step=step)["material"])

    def test_proper_cross(self):
        r = self.study(prior.edge("F",(150,-1),(150,1)))
        self.assertEqual(r["material"],["BV","4"])
        self.assertIsNone(r["budget_m"])
        self.assertEqual(r["observations"][0]["kind"],"cross")

    def test_shadow_branch(self):
        self.assertIsNone(self.study(dict(prior.edge("F",(150,0),(150,1)),hidden=True))["material"])

    def test_height(self):
        e = prior.edge("F",(150,0),(250,0))
        for p in e["v"]:
            p[2] = 50
        self.assertEqual(self.study(e)["material"],["BV","4"])
        e["v"][1][2] = -50
        self.assertIsNone(self.study(e)["material"])

    def test_vertex(self):
        e = dict(h="F",owner="D",v=[[50,10,0],[90,0,0],[70,10,0]],n=[0,0,1],t="LWPOLYLINE",bulges=[0,0])
        self.assertIsNone(self.study(e)["material"])

    def test_arc(self):
        arc = dict(h="F",owner="D",p=[150,30,0],n=[0,0,1],t="ARC",radius=30,start=math.pi,end=math.tau)
        self.assertIsNone(self.study(arc)["material"])
        self.assertEqual(self.study(dict(arc,start=0,end=math.pi))["material"],["BV","4"])
        self.assertIsNone(self.study(dict(arc,start=1.5*math.pi))["material"])

    def test_instances(self):
        e = prior.edge("F",(150,0),(150,1))
        self.assertEqual(self.study(dict(e,owner="E"))["material"],["BV","4"])
        with self.assertRaises(ValueError):
            self.study(dict(e,snapshot="f"*64))
        with self.assertRaises(ValueError):
            self.study(e,dict(e,h="00f"))

    def test_external_disposition(self):
        c = prior.edge("C",(150,0),(200,0))
        r = self.study(c)
        self.assertEqual(r["observations"][0]["interval"],["1/2","2/3"])
        review = dict(contacts=r["fingerprint"],decision="separate_material",source="b"*64)
        opts = dict(disposition=review,reviewed=[bt.key_of(review)])
        self.assertIsNone(self.study(c,disposition=review)["material"])
        self.assertEqual(self.study(c,**opts)["material"],["BV","4"])
        self.assertIsNone(self.study(c,prior.edge("F",(10,0),(10,1)),**opts)["material"])
        self.assertIsNone(self.study(dict(c,v=[[151,0,0],[200,0,0]]),**opts)["material"])
        self.assertIsNone(self.study(**opts)["material"])

    def test_other_chain_leg(self):
        self.rows.append(prior.edge("A",(300,400),(120,0)))
        self.proof["parts"].append("A")
        self.assertIsNone(self.study()["material"])

    def test_no_contact(self):
        self.assertEqual(self.study(prior.edge("9",(150,.000002),(200,.000002)))["material"],["BV","4"])
        self.assertIsNone(self.study(prior.edge("9",(150,.0000009),(200,.0000009)))["material"])

    def test_interior_cut_contact(self):
        for a,b in (([12,0,-1],[12,0,1]),([11.1,1e-7,0],[12.9,1e-7,0])):
            g = prior.Gap()
            g.setUp()
            g.edges.append(dict(t="LINE",v=[a,b],owner="D",h="F"))
            with self.assertRaises(ValueError):
                g.study()

    def test_invalid_visibility(self):
        with self.assertRaises(ValueError):
            self.study(dict(prior.edge("9",(150,0),(200,0)),hidden="false"))

    def test_review_type(self):
        c = prior.edge("C",(150,0),(200,0))
        r = self.study(c)
        review = dict(contacts=r["fingerprint"],decision="separate_material",source="b"*64)
        k = bt.key_of(review)
        for bad in ("junk"+k,{k:False},[k,k]):
            with self.subTest(bad=bad):
                self.assertIsNone(self.study(c,disposition=review,reviewed=bad)["material"])

    def test_withdrawn(self):
        c = prior.edge("C",(150,0),(200,0))
        r = self.study(c)
        for flag in [dict(status="withdrawn"),dict(approved=False)]:
            origin = dict(contacts=r["fingerprint"],decision="separate_material",source="b"*64,**flag)
            with self.subTest(flag=flag):
                self.assertIsNone(self.study(c,disposition=origin,reviewed=[bt.key_of(origin)])["material"])
            self.proof.update(flag)
            self.assertIsNone(self.study()["material"])

    def test_context(self):
        self.db.update(unit="mm",floor=2,revision="B",frame="A1")
        for k,v in dict(unit="m",floor=3,revision="C",frame="C1").items():
            with self.subTest(k=k),self.assertRaises(ValueError):
                self.study(dict(prior.edge("9",(150,0),(200,0)),**{k:v}))

    def test_adjacent(self):
        for path in ([[300,0,0],[270,0,0],[270,30,0]],[[300,0,0],[200,20,0],[120,0,0],[160,-20,0]]):
            self.rows[1].update(t="LWPOLYLINE",v=path,n=[0,0,1],bulges=[0]*len(path))
            self.assertTrue(self.study()["observations"])

    def test_arc_z(self):
        arc = dict(h="F",owner="D",p=[150,30,1e-7],n=[0,0,1],t="ARC",radius=30,start=math.pi,end=math.tau)
        self.assertIsNone(self.study(arc)["material"])

    def test_two_hits(self):
        arc = dict(h="F",owner="D",p=[150,0,0],n=[0,0,1],t="ARC",radius=30,start=0,end=math.pi*1.5)
        self.assertEqual(self.study(arc)["observations"][0]["interval"],["2/5","3/5"])
