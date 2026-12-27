import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from downstream_study import port_review


class EndpointStudy(unittest.TestCase):
    def setUp(self):
        self.args = dict(grade=dict(finish_m="4.02",slab_m="3.92"), height="0.68",
                         service="bed",anchor=("A",1),ports=[("A",1),("B",0)],
                         walls=["wall-a","wall-b"],conflicts=[],seen=[])

    def test_recomputed_one(self):
        p=port_review(**dict(self.args,ports=[("A",1)]))
        self.assertEqual([x["m"] for x in p["components"]],["0.78"])
        self.assertIsNone(p["total"])

    def test_distinct_in_out(self):
        p=port_review(**self.args)
        self.assertEqual([x["direction"] for x in p["components"]],["in","out"])
        self.assertEqual([x["m"] for x in p["components"]],["0.78","0.78"])

    def test_incomplete(self):
        for key,value in (("height",None),("service","power"),("ports",[]),("ports",[("A",1),("A",1)]),
                          ("ports",[("A",1),("A",0)]),("anchor",("C",0)),("walls",["wall-a"]),
                          ("walls",["wall-a"]*2),("conflicts",["break"]),("seen",[("A",1)])):
            with self.subTest(key=key):
                r=port_review(**dict(self.args,**{key:value}))
                self.assertEqual([],r["components"])
                self.assertIsNone(r["total"])
                self.assertFalse(r["aggregatable"])

    def test_changed_finish(self):
        self.args["grade"]["finish_m"]="4.12"
        self.assertEqual(port_review(**self.args)["components"][0]["m"],"0.88")

    def test_bad_port_and_missing_wall_identity(self):
        for over in (dict(ports=[("A",True)]),dict(walls=["wall-a",None]),dict(walls=["","wall-a"])):
            with self.subTest(change=over):
                self.assertFalse(port_review(**dict(self.args,**over))["components"])

    def test_height_is_not_fixed(self):
        self.args.update(height="1.25")
        self.assertEqual(port_review(**self.args)["components"][0]["m"],"1.35")
