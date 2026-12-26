
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from material_audit import group, rebuild


class Ledger(unittest.TestCase):
    def setUp(self):
        self.leg = dict(owner="A",kind="horizontal",id="A",use="lighting",stock="wire",
                        model="BV",size="2.5",m="1.25",n=3)
        self.extra = dict(self.leg,kind="reserve",id="B:N",n=1,m="0.5")

    def test_recognized(self):
        items = [self.leg,self.extra]
        out = group(items)
        self.assertEqual(out,group(items[::-1]))
        self.assertEqual(Decimal(out[0]["amount"]),Decimal("4.25"))

    def test_different_items(self):
        rows = [self.leg,dict(self.leg,id="B",owner="B",size="4"),
                dict(self.leg,id="C",owner="C",use="bond"),
                dict(self.leg,stock="pipe",n=1,size="15",model="SC")]
        self.assertEqual(len(group(rows)),4)

    def test_changed_label(self):
        with self.assertRaises(ValueError):
            group([self.extra,dict(self.extra,owner="B",size="4")])

    def test_two_options(self):
        with self.assertRaises(ValueError):
            group([self.leg,dict(self.leg,id="A:reference")])

    def test_pipe_count(self):
        with self.assertRaises(ValueError):
            group([dict(self.leg,stock="pipe")])

    def test_units(self):
        for invalid in (dict(n=True),dict(n=0),dict(m="NaN"),dict(m=None),dict(m="-1"),dict(unit="cm")):
            with self.assertRaises(ValueError):
                group([dict(self.leg,**invalid)])

    def test_foreign_ledger(self):
        with self.assertRaises(ValueError):
            rebuild({},"0"*64)
