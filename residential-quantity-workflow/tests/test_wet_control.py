import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wet_control as wet


def trace(*offsets, band=False):
    zones = {}
    seq = []
    sections = []
    for index, off in enumerate(offsets):
        name = str(off)
        seq.append(name)
        top = dict(zone=name, kind="structural_top", datum="D", value="7", unit="m", locator="table")
        if off:
            top["offset"] = dict(value=str(off), unit="mm", locator=name)
        zones[name] = dict(id=name, locator="edge"+name, kind="slab", tops=[top])
        sections.append(dict(top_mm=str(7000+off), support=[], left=[], right=[], slabs=[name], issues=[]))
    events = [dict(before=a, after=b, event_id=str(i), absolute_mm=str(abs(int(a)-int(b))))
              for i, (a,b) in enumerate(zip(seq,seq[1:]))]
    if band:
        sections[-1]["support"] = ["S"]
    return dict(scope={"datum":"D"}, polygons=zones, sections=sections,
                sequence=seq, events=events, issues=["ledger_incomplete","laying_unconfirmed"],
                horizontal_mm="42", components=[])


class WetReview(unittest.TestCase):
    def test_lower_only(self):
        self.assertEqual(wet.profile(trace(-250),0)["zones"], ["lower"])

    def test_reference_only(self):
        self.assertEqual(wet.profile(trace(0),1)["zones"], ["reference"])

    def test_lower_to_normal(self):
        self.assertEqual(wet.profile(trace(-250,0),0)["switch_top_mm"],"6750")

    def test_normal_to_lower(self):
        self.assertEqual(wet.profile(trace(0,-250),1)["switch_top_mm"],"6750")

    def test_order_and_reversal(self):
        for d in (1,50,250,350):
            for path in [(0,-d,0),(-d,0,-d),(0,d,0)]:
                r = wet.profile(trace(*path),1)
                self.assertEqual(r["projected_change_mm"],str(2*d))
                self.assertIsNone(r["additional_mm"])
                self.assertIsNone(r["drop_mm"])

    def test_walk_back(self):
        a = wet.profile(trace(0,-250,0,-50),1)
        b = wet.profile(trace(-50,0,-250,0),0)
        self.assertEqual(a["zones"],list(reversed(b["zones"])))
        self.assertEqual(a["projected_change_mm"],b["projected_change_mm"])
        self.assertEqual(a["switch_top_mm"],b["switch_top_mm"])

    def test_band_ends(self):
        for index in (0,1):
            r = trace(0,-250,band=True)
            r["sections"][index]["support"] = ["S"]
            a = wet.profile(r,index)
            self.assertEqual(a["state"],"support_endpoint")
            self.assertIsNone(a["projected_change_mm"])
            self.assertIsNone(a["switch_top_mm"])

    def test_ambiguous(self):
        for issue in ("outside_window","multiple_slabs","support_unproven","missing_top","conflicting_top"):
            t = trace(0,-250)
            t["issues"].append(issue)
            self.assertIsNone(wet.profile(t,1)["projected_change_mm"])

    def test_unbound_floor(self):
        t = trace(0,-50)
        t["polygons"]["0"]["tops"][0]["datum"]="foreign"
        with self.assertRaises(ValueError):
            wet.profile(t,1)

    def test_different_base(self):
        t = trace(0,-50)
        t["polygons"]["0"]["tops"][0].update(value="6",locator="different table")
        self.assertIsNone(wet.profile(t,1)["projected_change_mm"])

    def test_no_levels(self):
        t = trace(0)
        t["polygons"]["0"]["tops"]=[]
        self.assertIsNone(wet.profile(t,0)["projected_change_mm"])

    def test_duplicate_event(self):
        t = trace(0,-50,0)
        t["events"][1]["event_id"]="0"
        self.assertIsNone(wet.profile(t,0)["projected_change_mm"])

    def test_missing_change(self):
        t = trace(0,-50)
        t["events"]=[]
        self.assertIsNone(wet.profile(t,0)["projected_change_mm"])

    def test_included(self):
        for k in ("device_drop","other","slab_step"):
            t = trace(0,-250)
            t["components"]=[dict(kind=k)]
            r = wet.profile(t,1)
            self.assertIn("existing_vertical",r["holds"])
            self.assertIsNone(r["additional_mm"])
            self.assertIsNone(r["drop_mm"])

    def pair(self):
        return dict(kind="lamp_switch",purpose=dict(status="SUPPORTED_CANDIDATE", alternatives=["lighting_control"]),
                    ends=[dict(kind=k,role_candidates=[k],handle=h) for k,h in
                          zip(("wet_lamp","light_switch"),("D","E"))])

    def test_switch_direction(self):
        r = self.pair()
        self.assertEqual(wet.switch_index(r),1)
        r["ends"].reverse()
        self.assertEqual(wet.switch_index(r),0)

    def test_no_power_or_ambiguous_lamp(self):
        for k in ("power","fire","lamp","socket"):
            r = self.pair()
            r["ends"][0]["role_candidates"].append(k)
            with self.assertRaises(ValueError):
                wet.switch_index(r)

    def test_no_competing_purpose(self):
        r = self.pair()
        r["purpose"]["alternatives"].append("power")
        with self.assertRaises(ValueError):
            wet.switch_index(r)

    def test_wrong_devices(self):
        r = self.pair()
        r["ends"][1]["handle"]="D"
        with self.assertRaises(ValueError):
            wet.switch_index(r)

    def test_alias_source(self):
        t = trace(0,-50)
        t["polygons"]["0"]["tops"][0]["value"]="6"
        with self.assertRaisesRegex(ValueError, "conflicting source"):
            wet.profile(t,1)

    def test_exact_switch_contact_both_directions(self):
        for i,key in [(0,"left"),(-1,"right")]:
            for marks in [[["0",0],["-50",1]], [["band",2]]]:
                t = trace(0,-50)
                t["sections"][i][key] = marks
                a = wet.profile(t,abs(i))
                self.assertEqual(a["state"],"boundary_endpoint")
                self.assertIsNone(a["switch_top_mm"])
                self.assertIsNone(a["projected_change_mm"])

    def test_only_internal_boundary(self):
        t = trace(0,-50)
        t["sections"][0]["right"] = t["sections"][1]["left"] = [["-50",2]]
        self.assertEqual(wet.profile(t,1)["projected_change_mm"],"50")
