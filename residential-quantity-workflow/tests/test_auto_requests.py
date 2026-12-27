"""Independent synthetic probes of automatic survey-to-request discovery."""
from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).parent))
import test_power_schedule as schedule
from auto_requests import discover, wall_hits
from power_components import key_of, replay


def plan():
    s = schedule.Schedule()
    s.setUp()
    s.inv["dwelling"] = "west-unit"
    source = dict(inventory=s.inv, views={"power":s.v}, power="power", location="power",
                  rows=s.q["rows"], raw={**s.q["raw"], **s.q["geometry"]}, decoded={}, sheets={})
    return source, dict(quantity=dict(decision="7"*64, floor="4"))


def acquire(c, cfg):
    first = discover(c, cfg)
    return discover(c, cfg, review=key_of(first["request"]))


def walls():
    def drawing(h):
        side = dict(h="21", t="LWPOLYLINE", visible=True, closed=False, l="B$A-Wall",
                    v=[[0,0,0],[200,0,0]])
        root = dict(h="23", name="House", t="INSERT", p=[0,0], base=[0,0],
                    visible=True, r=0, s=[1,1])
        child = dict(root, h="24", name="Flat-COMP-QT")
        return dict(sha=h*64, root=root, errs=[],
                    blocks={"House":dict(items=[child]),child["name"]:dict(items=[side])})
    return [drawing("a"),drawing("b")]


class AutomaticRequests(unittest.TestCase):
    def test_an_unreviewed_request_is_not_a_result(self):
        c, cfg = plan()
        r = discover(c,cfg)
        self.assertIsNone(r["result"])
        self.assertEqual([f["code"] for f in r["request"]["feeds"]],["WL8"])

    def test_actual_leader_controls_interval(self):
        c, cfg = plan()
        r = acquire(c,cfg)
        m = r["result"]
        self.assertEqual(m["partial"]["WL8"]["edges"],["10"])
        self.assertEqual(D(m["partial"]["WL8"]["wire_m"]),D(3))
        self.assertIsNone(m["formal"])
        self.assertIsNone(m["total"])
        self.assertEqual(replay(r["request"],key_of(r["request"]),m),m)

    def test_inventory_reordering(self):
        c, cfg = plan()
        c["views"]["power"]["wires"].reverse()
        c["inventory"]["cards"].reverse()
        m = acquire(c,cfg)["result"]
        self.assertEqual(m["partial"]["WL8"]["edges"],["10"])

    def test_changed_label_order_does_not_define_the_feed(self):
        c, cfg = plan()
        r=c["rows"][0]
        r["label"]="WL12"
        path=r["traces"].pop("WL8")
        r["traces"]["WL12"]=path
        c["raw"][path[0]]["1"]=["WL12"]
        c["views"]["power"]["arrows"][0]["label"]="WL12"
        c["raw"]["A1"]=schedule.proxy(["WL12"],[800])
        self.assertEqual(acquire(c,cfg)["result"]["partial"]["WL12"]["edges"],["10"])

    def test_foreign_floor(self):
        c,cfg=plan()
        cfg["quantity"]["floor"]="5"
        with self.assertRaises(ValueError):
            discover(c,cfg)

    def test_different_review(self):
        c,cfg=plan()
        pin=key_of(discover(c,cfg)["request"])
        cfg["quantity"]["decision"]="b"*64
        with self.assertRaises(ValueError):
            discover(c,cfg,review=pin)

    def test_no_pointer_no_quantity(self):
        c,cfg=plan()
        c["views"]["power"]["arrows"][0]["tip"]=[5000,0,0]
        c["raw"]["A1"]=schedule.proxy(["WL8"],[5000])
        r=acquire(c,cfg)
        self.assertEqual(r["result"]["partial"],{})
        self.assertTrue(r["holds"])

    def test_two_pointers_one_device(self):
        c,cfg=plan()
        c["views"]["power"]["arrows"].append(dict(h="A2",label="WL8",tip=[1100,0,0]))
        c["raw"]["A2"]={**schedule.proxy(["WL8"],[1100]),"5":["A2"]}
        r=acquire(c,cfg)
        self.assertEqual(r["result"]["partial"],{})
        self.assertTrue(r["holds"])

    def test_foreign_service_rejected(self):
        c,cfg=plan()
        c["inventory"]["cards"][1]["system"]="fire"
        r=acquire(c,cfg)
        self.assertFalse(r["result"]["partial"])
        self.assertIn("conflicting service",r["holds"][0]["reason"])

    def test_changed_native(self):
        c,cfg=plan()
        c["raw"]["10"]["10"][0]="23"
        with self.assertRaises(ValueError):
            acquire(c,cfg)

    def test_shifted_frame_body(self):
        c,cfg=plan()
        c["views"]["power"]=deepcopy(c["views"]["power"])
        c["views"]["power"]["scope"]["frame"]="AB"
        with self.assertRaises(ValueError):
            discover(c,cfg)

    def test_wall_two_drawings(self):
        found=wall_hits(dict(local=[80,0]),{},walls())
        self.assertEqual([w["path"]for w in found],[["23","24"]]*2)

    def test_same_wall_document(self):
        a,b=walls()
        self.assertFalse(wall_hits(dict(local=[80,0]),{},[a,a]))

    def test_wrong_wall_crossing(self):
        a,b=walls()
        b["blocks"]["Flat-COMP-QT"]["items"][0]["v"]=[[80,-10,0],[80,45,0]]
        self.assertFalse(wall_hits(dict(local=[80,0]),{},[a,b]))

    def test_wrong_wall_instance(self):
        a,b=walls()
        b["blocks"]["House"]["items"][0]["s"]=[-1,1]
        self.assertFalse(wall_hits(dict(local=[80,0]),{},[a,b]))

    def test_wall_near_miss(self):
        self.assertFalse(wall_hits(dict(local=[80,0.00001]),{},walls()))

    def test_gap_observation_is_not_an_electrical_join(self):
        c,cfg=plan()
        v=c["views"]["power"]
        v["hits"] = [x for x in v["hits"] if x["device"]!="C"]
        v["devices"][1]["p"]=[1000,100,0]
        c["inventory"]["cards"][1]["native"]=key_of(v["devices"][1])
        a,d = v["wires"]
        a["v"][1]=[950,0,0]
        d["v"][1]=[1050,0,0]
        c["raw"]["10"]["10"][1]="950"
        c["raw"]["11"]["10"][1]="1050"
        v["wires"].append(dict(a,h="12",v=[[1000,-400,0],[1000,400,0]]))
        c["raw"]["12"]={**c["raw"]["10"],"5":["12"],"10":["1000","1000"],"20":["-400","400"]}
        r=acquire(c,cfg)
        gap,=r["traces"]["power"]["gaps"]
        self.assertEqual((gap["parts"],gap["crossers"],D(gap["mm"])),(["10","11"],["12"],D(100)))
        self.assertIsNone(gap["recovery_m"])
        self.assertEqual(r["result"]["partial"]["WL8"]["edges"],["10"])
        self.assertEqual(D(r["result"]["partial"]["WL8"]["pipe_m"]),D("0.95"))

    def test_held_line_preserves_independent_interval(self):
        c,cfg=plan()
        v=c["views"]["power"]
        v["arrows"].append(dict(h="A2",label="WL3",tip=[3000,0,0]))
        c["raw"]["A2"]={**schedule.proxy(["WL3"],[3000]),"5":["A2"]}
        r=acquire(c,cfg)
        self.assertEqual(r["result"]["partial"]["WL8"]["edges"],["10"])
        self.assertFalse(r["result"]["aggregatable"])

    def test_other_project_selection(self):
        c,cfg=plan()
        cfg["building"]="C"
        with self.assertRaises(ValueError):
            discover(c,cfg)

    def test_bad_spec_after_rebinding(self):
        c,cfg=plan()
        row=c["rows"][0]
        row["pipe"]="RPE32"
        x=row["traces"]
        x["BV-3x4-RPE32-WC"]=path=x.pop("BV-3x4-RPE25-WC")
        c["raw"][path[0]]["1"]=["BV-3x4-RPE32-WC"]
        r=acquire(c,cfg)
        self.assertFalse(r["result"]["partial"])
        self.assertEqual(r["holds"][0]["reason"],"unsupported system application")

    def test_dual_pointer_competes_with_single(self):
        c,cfg=plan()
        v=c["views"]["power"]
        v["scope"]["boundary"]=[[x,y,0] for x in (0,3000) for y in (-500,500)]
        c["raw"]["A2"]={**schedule.proxy(["WL8","WL9"],[800,1200]),"5":["A2"]}
        c["decoded"]["A2"]=["A2","WL8/WL9",[800,300],[[800,0],[1200,0]]]
        r=acquire(c,cfg)
        self.assertFalse(r["result"]["partial"])
        self.assertEqual(r["traces"]["power"]["leaders"][1]["landings"],[["10"],["11"]])

    def test_multi_tip_same_label_no_implicit_split(self):
        c,cfg=plan()
        v=c["views"]["power"]
        v["arrows"].clear()
        v["scope"]["boundary"]=[[x,y,0] for x in (0,3000) for y in (-500,500)]
        c["raw"]["A1"]=schedule.proxy(["WL8"],[800,1200])
        c["decoded"]["A1"]=["A1","WL8",[800,300],[[800,0],[1200,0]]]
        r=acquire(c,cfg)
        self.assertFalse(r["result"]["partial"])
        self.assertTrue(r["traces"]["power"]["leaders"][0]["composite"])

    def test_unresolved_raw_material_withholds_service(self):
        c,cfg=plan()
        c["views"]["power"]["wires"][0]["xd"]={"1001":["ltype"],"1000":["unknown"]}
        c["raw"]["10"].update(c["views"]["power"]["wires"][0]["xd"])
        r=acquire(c,cfg)
        self.assertFalse(r["result"]["partial"])
        self.assertEqual(r["holds"][0]["reason"],"unreviewed background material")

    def test_additional_side_on_one_plan(self):
        for i in (0,1):
            docs=walls()
            lines=docs[i]["blocks"]["Flat-COMP-QT"]["items"]
            lines.append(dict(lines[0],h="22",v=[[100,-10,0],[100,10,0]]))
            self.assertEqual(wall_hits({"local":[100,0]}, {}, docs),[])

    def test_foreign_leader_sharing_non_panel_terminal(self):
        for area in ("west","boundary","other"):
            c,cfg=plan()
            v=c["views"]["power"]
            v["wires"][1]["area"]=area
            v["arrows"].append(dict(h="A2",label="WL9",tip=[1200,0,0]))
            c["raw"]["A2"]={**schedule.proxy(["WL9"],[1200]),"5":["A2"]}
            with self.subTest(area=area):
                r=acquire(c,cfg)
                self.assertFalse(r["result"]["partial"])
                self.assertTrue(any(x["reason"]=="competing outgoing claim" for x in r["holds"]))

    def test_unmarked_boundary_alone_not_a_competing_pointer(self):
        c,cfg=plan()
        c["views"]["power"]["wires"][1]["area"]="boundary"
        self.assertEqual(acquire(c,cfg)["result"]["partial"]["WL8"]["edges"],["10"])

    def test_reindexed_capture_cannot_drop_matching_native_tip(self):
        c,cfg=plan()
        c["views"]["power"]["scope"]["boundary"]=[[x,y,0] for x in (0,3000) for y in (-500,500)]
        c["raw"]["A2"]={**schedule.proxy(["WL9"],[1200]),"5":["A2"]}
        with self.assertRaises(ValueError):
            discover(c,cfg)

    def test_repinned_inventory_unpooled_pointer_is_not_invisible(self):
        from power_components import query
        for area in ("west","boundary"):
            c,cfg=plan()
            c["views"]["power"]["wires"][1]["area"]=area
            r=discover(c,cfg)["request"]
            q=r["schedule"]
            v=q["inventory"]["views"][0]
            v["arrows"].append(dict(h="A2",label="WL9",tip=[1200,0,0]))
            q["inventory_pin"]=key_of(q["inventory"])
            r["survey"].update(source=q["inventory_pin"],views={"power":key_of(v)})
            r["feeds"][0]["source"]=q["inventory_pin"]
            with self.subTest(area=area),self.assertRaises(ValueError):
                query(r,key_of(r))
