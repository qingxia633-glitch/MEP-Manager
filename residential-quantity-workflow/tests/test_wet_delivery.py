import sys
import unittest
from pathlib import Path
from decimal import Decimal as D
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import wet_delivery as wd


def low(dz="250",side="inside"):
    z = D("14850")-D(dz)
    rows = [dict(slabs=["S"],support=[],issues=[],top_mm=str(z)),
            dict(slabs=["T"],support=["J"],issues=[],top_mm="14850")]
    return dict(rows=rows,side=side,slab="S",z=z,normal=D("14850"),reverse=False,
                finish=D("11.935"),height=D("1.10"),already=[],contrary=[])


class Interior(unittest.TestCase):
    def test_drop_sizes(self):
        for step in ("50","250","350","1"):
            r = wd.profile(**low(step))
            self.assertEqual(D(r["drop_m"]),D("1.815")-D(step)/1000)
            self.assertEqual(r["events"],[])

    def test_forward_reverse(self):
        a = low()
        self.assertEqual(wd.profile(**a),wd.profile(**dict(a,rows=a["rows"][::-1],reverse=True)))

    def test_finish_15(self):
        a = low()
        b = dict(a,finish=a["finish"]+D(".015"))
        self.assertEqual(D(wd.profile(**a)["drop_m"])-D(wd.profile(**b)["drop_m"]),D(".015"))

    def test_inside_only(self):
        for side in ("outside",None,"near"):
            with self.assertRaises(ValueError):
                wd.profile(**low(side=side))

    def test_step_out_before_end(self):
        a = low()
        a["rows"].insert(1,dict(a["rows"][-1],support=[]))
        with self.assertRaises(ValueError):
            wd.profile(**a)

    def test_normal_lamp(self):
        for dz in ("0","-50"):
            with self.assertRaises(ValueError):
                wd.profile(**low(dz))

    def test_actual_drop(self):
        for opt in (dict(already=["drop"]),dict(already=["D3"]),dict(contrary=["改道"]),
                    dict(already=None),dict(height=D("0")),dict(slab="T"),dict(reverse=1)):
            with self.assertRaises(ValueError):
                wd.profile(**dict(low(),**opt))

    def test_unconfirmed_zone(self):
        for opt in (dict(support=["B","C"]),dict(issues=["missing"]),dict(slabs=["S","T"]),
                    dict(top_mm="14800")):
            a=low()
            a["rows"][-1].update(opt)
            with self.assertRaises(ValueError):
                wd.profile(**a)

    def test_inside_same_slab(self):
        a=low()
        a["rows"].pop()
        self.assertTrue(wd.profile(**a))

    def test_out_back(self):
        a=low()
        a["rows"].append(a["rows"][0])
        with self.assertRaises(ValueError):
            wd.profile(**a)


def form(kind,pipe=None):
    return dict(start="0",end="1",type=kind,pipe=pipe,methods=["CC","WC"],sources=["s"])


class Eligibility(unittest.TestCase):
    def issue(self,kind="reserve",pipe=("RPE","25"),wire=None,n=2,**kwargs):
        return wd.admit([form(kind,list(pipe) if pipe else None)],"2.145",wire,n,**kwargs)

    def test_reserve_no_wire(self):
        r=self.issue(wire=["BV","4"])
        self.assertEqual(r["wire_m"],"0")
        self.assertEqual(r["wire_state"],"EXCLUDED_BY_SCOPE")
        self.assertEqual(r["pipe_m"],"2.145")
        self.assertIsNone(r["actual_wire"])
        self.assertIsNone(r["count"])
        self.assertTrue(r["complete"])

    def test_empty_spec(self):
        r=self.issue(pipe=None)
        self.assertIsNone(r["pipe_m"])
        self.assertEqual(r["wire_m"],"0")
        self.assertFalse(r["complete"])

    def test_missing_scope(self):
        for k in ("pending","conflict","unrelated"):
            r=self.issue(k,wire=["BV","2.5"])
            self.assertIsNone(r["pipe_m"])
            self.assertIsNone(r["wire_m"])
            self.assertFalse(r["complete"])

    def test_both(self):
        r=self.issue("wired",wire=["BV","2.5"])
        self.assertTrue(r["complete"])
        self.assertEqual(D(r["wire_m"]),D("4.290"))
        self.assertEqual(D(r["pipe_m"]),D("2.145"))

    def test_missing_wire(self):
        r=self.issue("wired")
        self.assertIsNone(r["wire_m"])
        self.assertEqual(r["count"],2)
        self.assertIsNotNone(r["pipe_m"])

    def test_missing_pipe(self):
        r=self.issue("wired",None,["BV","2.5"])
        self.assertIsNone(r["pipe_m"])
        self.assertEqual(D(r["wire_m"]),D("4.290"))

    def test_unreviewed_count(self):
        self.assertIsNone(self.issue("wired",wire=["BV","4"],n=None)["wire_m"])

    def test_partial(self):
        scope=[dict(form("reserve"),end="1/2"),dict(form("pending"),start="1/2")]
        self.assertIsNone(wd.admit(scope,"2.145",None,None)["wire_m"])

    def test_not_override_method(self):
        r=wd.admit([dict(form("reserve",["SC","25"]),methods=["FC"])],"2.145",None,2)
        self.assertIsNone(r["pipe_m"])

    def test_untrusted_process_decimal(self):
        from decimal import ROUND_FLOOR, localcontext, Inexact
        from unittest.mock import patch
        class Stop(Exception):
            pass
        def sentinel(*args):
            from decimal import getcontext,ROUND_HALF_EVEN
            self.assertFalse(getcontext().traps[Inexact])
            self.assertEqual(getcontext().rounding,ROUND_HALF_EVEN)
            raise Stop()
        with patch.object(wd,"load",sentinel),localcontext() as ctx:
            ctx.rounding=ROUND_FLOOR
            ctx.traps[Inexact]=True
            with self.assertRaises(Stop):
                wd.query("synthetic","a"*64,"b"*64)
            self.assertEqual(ctx.rounding,ROUND_FLOOR)
