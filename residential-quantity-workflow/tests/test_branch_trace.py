from pathlib import Path
import sys
import unittest
from decimal import Decimal as D
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import branch_trace as bt


def edge(h,a,b):
    return dict(t="LINE",h=h,v=[[*a,0],[*b,0]],owner="D")


class Chain(unittest.TestCase):
    def setUp(self):
        self.first = edge("10",(0,0),(300,0))
        self.end = edge("11",(300,400),(300,0))
        self.db = dict(snapshot="e"*64,owner="D")
        self.legs = [self.first,self.end]
        self.links = dict(scope=self.db,parts=["10","11"],circuit="L2",material=["BV","4"],
                          cores=["L","N","PE"],full=True,other_uses=[],equipment=[],source="a"*64)

    def test_only_geometry(self):
        self.assertEqual(bt.trace(self.db,self.legs,self.legs)["geometry_m"],"0.7")
        self.assertIsNone(bt.trace(self.db,self.legs,self.legs)["circuit"])

    def test_binding(self):
        for seq in (self.legs,self.legs[::-1]):
            r = bt.trace(self.db,seq,self.legs,self.links)
            self.assertEqual(r["material"],["BV","4"])
            self.assertEqual(r["circuit"],"L2")
            self.assertIsNone(r["budget_m"])

    def test_branch(self):
        r = bt.trace(self.db,self.legs,self.legs+[edge("C1",(300,0),(400,0))],self.links)
        self.assertIsNone(r["circuit"])

    def test_loop(self):
        with self.assertRaises(ValueError):
            bt.trace(self.db,self.legs,[*self.legs,self.end])

    def test_broken(self):
        with self.assertRaises(ValueError):
            bt.trace(self.db,[self.first,dict(self.end,owner="B")],self.legs)

    def test_wrong_material(self):
        for k,v in dict(cores=["L","L"],material=None,parts=["10"],scope={},other_uses=["PE"],
                        equipment=["X"],full=False).items():
            self.assertIsNone(bt.trace(self.db,self.legs,self.legs,dict(self.links,**{k:v}))["material"])

class Gap(unittest.TestCase):
    def setUp(self):
        self.db = dict(snapshot="e"*64,owner="D")
        self.edges = [edge("10",(0,0),(10,0)),edge("11",(14,0),(20,0)),
                      edge("20",(11,-5),(11,5)),edge("21",(13,-4),(13,2))]
        self.pair = ["10","11"]

    def study(self, pairs=None, **kw):
        return bt.breaks(self.db,self.edges,[self.pair] if pairs is None else pairs,**kw)

    def test_shared(self):
        r = self.study()
        self.assertEqual(r["events"][0]["crossers"],["20","21"])
        self.assertEqual(D(r["study_m"]),D(".004"))
        self.assertIsNone(r["recovery_m"])
        self.assertEqual(r,self.study([self.pair[::-1]]))

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            self.study([self.pair,self.pair[::-1]])

    def test_multiple(self):
        self.edges += [edge("12",(25,0),(30,0)),edge("22",(23,-6),(23,6))]
        self.assertEqual(D(self.study([self.pair,["11","12"]])["study_m"]),D(".009"))

    def test_partial(self):
        self.edges = self.edges[:2]
        with self.assertRaises(ValueError):
            self.study()

    def test_arc(self):
        self.edges[2].update(t="LWPOLYLINE",n=[0,0,1],bulges=[.05,0])
        self.assertEqual(len(self.study()["events"][0]["crossers"]),2)

    def test_t_junction(self):
        self.edges[-1]["v"][0][1] = 0
        with self.assertRaises(ValueError):
            self.study()

    def test_skew(self):
        self.edges[1]["v"][0][1] = .00001
        with self.assertRaises(ValueError):
            self.study()

    def test_residual(self):
        self.edges[1]["v"][0][1] = 1e-8
        self.study()
        for t in (bt.F(1,10**10),bt.F(1,100)):
            with self.assertRaises(ValueError):
                self.study(tol=t)

    def test_competing(self):
        self.edges.append(edge("32",(11,0),(26,0)))
        with self.assertRaises(ValueError):
            self.study()

class Leaders(unittest.TestCase):
    def setUp(self):
        self.ids = ["L1","L2"]
        self.map = {"A":"socket","B":"socket"}
        self.spec = dict(wire=["BV","4"],count=3,pipe="RPE25",path=["WC","CC"],use="socket")
        self.rows = {label:self.spec.copy() for label in self.ids}
        self.review = dict(full=True,other=[],shared=[],scope="single",bindings=self.map)
        self.run_pair = lambda: bt.exchanges(self.ids,self.map,self.rows,self.review)

    def test_invariant(self):
        r = self.run_pair()
        self.assertIsNone(r["assignment"])
        self.assertEqual(len(r["possibilities"]),2)
        self.assertEqual(r["invariant"],self.spec)

    def test_mismatch(self):
        for k,v in dict(path=["FC"],pipe="SC15",count=2,wire=["BV","2.5"],use="lamp").items():
            self.rows["L2"] = dict(self.spec,**{k:v})
            self.assertIsNone(self.run_pair()["invariant"])

    def test_extra(self):
        for key,v in dict(full=False,other=["riser"],shared=["A"],scope="",bindings={}).items():
            self.assertIsNone(bt.exchanges(self.ids,self.map,self.rows,dict(self.review,**{key:v}))["invariant"])

    def test_unknown(self):
        self.assertIsNone(bt.exchanges(self.ids,self.map,self.rows,None)["invariant"])

    def test_same_text(self):
        self.assertIsNone(bt.exchanges(["L1"],self.map,{"L1":self.spec},self.review)["invariant"])

    def test_third_landing(self):
        with self.assertRaises(ValueError):
            bt.exchanges(self.ids,dict(self.map,C="socket"),self.rows,self.review)

    def test_bad_carrier(self):
        with self.assertRaises(ValueError):
            bt.decode({"0":["LINE"]})

class Bond(unittest.TestCase):
    def test_terminal(self):
        self.assertEqual(bt.purpose(["outlet","bond_box"],"SEB",{"outlet":"11","lamp":"12"})["candidate"],"local_bond")
        self.assertIsNone(bt.purpose(["outlet","bond_box"],"SEB",{"outlet":"11","lamp":"011"})["candidate"])

    def test_contact(self):
        for roles in (["lamp","outlet"],["bond_box","outlet"]):
            self.assertIsNone(bt.purpose(roles,None,{})["candidate"])

    def test_exclusive(self):
        for kind in ("supply_pe","local_bond","independent_bond","control","power"):
            r = bt.purpose(["lamp","outlet"],None,{},[kind])
            self.assertEqual(r["candidate"],kind)
            self.assertIsNone(r["material"])

    def test_multiple(self):
        r = bt.purpose(["lamp","outlet"],None,{},["local_bond","power"])
        self.assertIsNone(r["candidate"])
        self.assertEqual(len(r["alternatives"]),2)

class Projection(unittest.TestCase):
    def setUp(self):
        self.scope = dict(snapshot="f"*64,owner="A0")
        self.left = dict(edge("31",(18,0),(21,0)),owner="A0")
        self.right = dict(edge("32",(0,0),(45,0)),owner="A0")

    def test_mirror(self):
        for a in (self.left,dict(self.left,v=self.left["v"][::-1])):
            for b in (self.right,dict(self.right,v=self.right["v"][::-1])):
                r = bt.interior(self.scope,a,b)
                self.assertIsNone(r["wire"])
                self.assertIsNone(r["pipe"])
                self.assertEqual(D(r["mm"]),3)

    def test_wrong_owner(self):
        with self.assertRaises(ValueError):
            bt.interior(self.scope,dict(self.left,owner="2"),self.right)

    def test_outside(self):
        for x in (-1,0,45,55):
            with self.assertRaises(ValueError):
                bt.interior(self.scope,dict(self.left,v=[[x,0,0],[10,0,0]]),self.right)

    def test_near_parallel(self):
        with self.assertRaises(ValueError):
            bt.interior(self.scope,dict(self.left,v=[[1,.001,0],[2,.001,0]]),self.right)

class Counter(unittest.TestCase):
    def test_forward(self):
        a = Chain()
        a.setUp()
        a.end["v"][1][0]+=9e-7
        c = edge("5",(300.0000012,0),(340,0))
        for pair in (a.legs,a.legs[::-1]):
            self.assertIsNone(bt.trace(a.db,pair,[*a.legs,c],a.links)["material"])

    def test_parent_alias(self):
        a = Chain()
        a.setUp()
        c = dict(edge("5",(300,0),(340,0)),owner="00d")
        self.assertIsNone(bt.trace(a.db,a.legs,[*a.legs,c],a.links)["material"])

    def test_retrace(self):
        a = Chain()
        a.setUp()
        a.end.update(t="LWPOLYLINE",v=[[300,0,0],[270,0,0],[270,30,0]],n=[0,0,1],bulges=[0,0,0])
        self.assertIsNone(bt.trace(a.db,a.legs,a.legs,a.links)["material"])

    def test_unbound(self):
        a = Chain()
        a.setUp()
        for v in (dict(source="0"*64),dict(cores="LN")):
            self.assertIsNone(bt.trace(a.db,a.legs,a.legs,dict(a.links,**v))["material"])

    def test_plane(self):
        g = Gap()
        g.setUp()
        for p in g.edges[2]["v"]:
            p[2]=900
        with self.assertRaises(ValueError):
            g.study()

    def test_near_vertex(self):
        g = Gap()
        g.setUp()
        g.edges[2]["v"][0][1] = -1e-9
        with self.assertRaises(ValueError):
            g.study()

    def test_bool(self):
        s = Leaders()
        s.setUp()
        s.rows["L1"]["count"]=1
        s.rows["L2"]["count"]=True
        self.assertIsNone(s.run_pair()["invariant"])

    def test_empty_and_alias(self):
        s = Leaders()
        s.setUp()
        for b in ("","l1"):
            with self.assertRaises(ValueError):
                bt.exchanges(["L1",b],s.map,{"L1":s.spec,b:s.spec},s.review)

    def test_close_reversal(self):
        a = Chain()
        a.setUp()
        a.end["v"] = [[299,1.1e-6,0],[300,9e-7,0]]
        for pair in (a.legs,a.legs[::-1]):
            with self.assertRaises(ValueError):
                bt.trace(a.db,pair,a.legs,a.links)

    def test_invisible(self):
        a = Chain()
        a.setUp()
        a.end["hidden"] = True
        with self.assertRaises(ValueError):
            bt.trace(a.db,a.legs,a.legs,a.links)
