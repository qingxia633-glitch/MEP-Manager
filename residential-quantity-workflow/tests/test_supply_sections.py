"""Independent study of finite connections and once-only projections."""
from decimal import Decimal as D
from pathlib import Path
from fractions import Fraction
from decimal import localcontext
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_branch_trace as sample
from supply_sections import study, key_of


def run(d):
    return study(d,key_of(d))


def band():
    return dict(sequence=["low","high"],issues=["ledger_incomplete"],sections=[
        dict(segment=0,u=[a,b],support=labels,issues=[],slabs=[z],top_mm=t)
        for a,b,z,labels,t in [("0","1/3","low",[],"750"),("1/3","2/3","low",["span"],"750"),
                               ("2/3","1","high",[],"1000")]],
        events=[dict(event_id="a"*64,before="low",after="high",interval=[[0,"1/3"],[0,"2/3"]],
                     from_mm="750",to_mm="1000",support="span",accounting="pending",
                     delta_mm="250",absolute_mm="250",sources=["source"])])


class Supply(unittest.TestCase):
    def setUp(self):
        x=sample.Gap()
        x.setUp()
        x.edges[0].update(projection=band())
        for k in (1,2,3):
            x.edges[k].update(projection=dict(sequence=["high"],events=[],issues=[],
                sections=[dict(segment=0,u=["0","1"],support=[],issues=[],slabs=["high"],top_mm="1000")]))
        # Independent stationing on the horizontal synthetic service axes.
        with localcontext() as context:
            context.prec=110
            for line in x.edges[:2]:
                a,b=line["v"]
                for part in line["projection"]["sections"]:
                    u,v=map(Fraction,part["u"])
                    span=b[0]-a[0]
                    def pos(t):
                        return [str(a[0]+D(t.numerator)*span/t.denominator),"0","0"]
                    part.update(start=pos(u),end=pos(v),length_mm=str(D((v-u).numerator)*span/(v-u).denominator))
        self.row=x.edges[0]
        self.path=dict(lines=x.pair,open=True,history=[],gaps=[x.pair])
        self.data=dict(scope=dict(x.db,unit="mm"),survey=x.edges,paths=[self.path])

    def test_once(self):
        r=run(self.data)
        self.assertEqual(D(r["gap_m"]),D("0.004"))
        self.assertEqual(D(r["if_follow_m"]),D("0.270"))
        self.assertIsNone(r["pipe_m"])
        self.assertIsNone(r["wire_m"])

    def test_joint(self):
        from copy import deepcopy
        p=deepcopy(self.data["survey"][1]["projection"])
        p["sections"][0].update(start=["0","20","0"],end=["5","20","0"],length_mm="5")
        self.data["survey"].append(dict(sample.edge("C",(0,20),(5,20)),projection=p))
        self.data["paths"].append(dict(lines=["C"],open=True,history=[],gaps=[]))
        a=run(self.data)
        self.data["paths"].reverse()
        self.assertEqual(a,run(self.data))
        self.assertEqual(D(a["if_follow_m"]),D("0.275"))

    def test_repeat(self):
        self.data["paths"].append(self.path)
        with self.assertRaises(ValueError):
            run(self.data)

    def test_repeated_gap(self):
        self.path["gaps"].append(self.path["lines"][::-1])
        with self.assertRaises(ValueError):
            run(self.data)

    def test_drop_withdrawn(self):
        del self.row["projection"]
        r=run(self.data)
        self.assertIsNone(r["if_follow_m"])
        self.assertIsNone(r["rows"][0]["rise_m"])

    def test_void_withdrawn(self):
        self.path["gaps"]=[]
        self.assertIsNone(run(self.data)["if_follow_m"])

    def test_vertical_covered(self):
        self.path["history"]=["a"*64]
        self.assertIsNone(run(self.data)["if_follow_m"])

    def test_event_reuse(self):
        self.row["projection"]["events"]*=2
        with self.assertRaises(ValueError):
            run(self.data)

    def test_existing_z(self):
        self.row["v"][0][2]=250
        self.assertIsNone(run(self.data)["if_follow_m"])

    def test_no_support(self):
        self.row["projection"]["sections"][1]["support"]=[]
        with self.assertRaises(ValueError):
            run(self.data)

    def test_zero_is_not_unknown(self):
        self.row["projection"]["sections"][2]["top_mm"]="750"
        with self.assertRaises(ValueError):
            run(self.data)

    def test_aliased_path(self):
        self.data["paths"].append(dict(self.path,lines=["0010"],gaps=[]))
        with self.assertRaises(ValueError):
            run(self.data)
