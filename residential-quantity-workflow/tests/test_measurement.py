"""Independent planar dimensions and object binding for the optional measurement ledger."""
from copy import deepcopy
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import measurement as m
from interval_geometry import ring
from route_intervals import key_of


def point(x, y=0):
    return [x, y, 0]


def device(name, x):
    return dict(h=name, owner="2", btr="b", name=name, s=[2,2,2], r=0, p=point(x),
                n=[0,0,1], base=point(0), hidden=False, t="INSERT")


class MeasurementTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        store = patch.object(m, "REVIEWS", self.base)
        store.start()
        self.addCleanup(store.stop)
        self.view = dict(scope=dict(dwelling="west", floor=5, identity=dict(drawing_id="e")))
        self.plan = dict(version=1, kind="budget_measurement", manifest_sha256="a"*64,
                         view_sha256=key_of(self.view))
        self.line = dict(t="LWPOLYLINE", v=[point(1), point(5)], bulges=[0,0], h="r", owner="2", n=[0,0,1])
        self.domain = self.area(-20)
        self.ident = dict(project_id="proj", drawing_id="e", space="model", snapshot="B",
                          owner="2", parent_path=[], handle="r")
        self.survey = dict(root_insert=dict(p=point(0)), device_instances=[device("L", -2),device("R",6)],
            geometry_definitions={h:dict(h="b", base=point(0), members=[
                dict(h="c", owner="b", hidden=False, t="CIRCLE", n=[0,0,1], p=point(1), radius=0.5),
                dict(h="p", owner="b", hidden=False, t="POINT", p=point(1))]) for h in ("L","R")})
        self.survey["geometry_definitions"]["R"]["members"][0]["radius"] = 1.5
        self.anchors = [dict(device=dict(self.ident, handle=h), end=end, method="lamp_center",
                             member_path=[h,"c"]) for end,h in [("start","L"),("end","R")]]
        endpoints = {a["end"]:dict(wcs=p, status="observed", devices=[dict(identity=deepcopy(a["device"]),
                     kind="ordinary_lamp", device_evidence=dict(definition="b"),
                     witnesses=dict(circle_members=[dict(member_path=a["member_path"])]))])
                     for a,p in zip(self.anchors,self.line["v"])}
        self.row = dict(identity=deepcopy(self.ident), category="lamp_pair", classification="complete",
                        count_basis="direct", full_body=True, count=2, model="X", section_mm2="6",
                        path_m="0.004", vertical_choice=None, horizontal_m="0.004", wire_m="0.008",
                        endpoints=endpoints, inputs_compatible=True)
        self.spec = dict(routes=[self.ident], anchors=self.anchors, vertical="design", scenario=None)
        self.plan["groups"] = [self.spec]
        self.summary = dict(wire_materials=[dict(model="X", section_mm2="6", combined_m="0.008",
                                                 routes=[self.row["identity"]])])

    def area(self, x):
        polygon = ring([[x,-10],[20,-10],[20,20],[x,20]])
        return polygon, [polygon]

    def run_case(self, rows=None, lines=None):
        raw = json.dumps(self.plan).encode()
        pin = hashlib.sha256(raw).hexdigest()
        (self.base/(pin+".json")).write_bytes(raw)
        return m.measure(dict(self.view,measurement_policy=pin), "a"*64, self.survey, rows or [self.row],
                         self.summary, lines or [self.line], self.domain)

    def test_noncoincident_centers(self):
        result = self.run_case()
        self.assertEqual(D(result["groups"][0]["horizontal_m"]), D("0.008"))
        self.assertEqual(D(result["materials"][0]["wire_m"]), D("0.016"))
        self.assertEqual(self.row["wire_m"], "0.008")
        self.assertIsNone(result["formal_wire"])
        self.assertIsNone(result["procurement"])

    def test_noncollinear(self):
        self.survey["device_instances"][1]["p"][1] = 6
        self.survey["geometry_definitions"]["R"]["members"][0]["radius"] = 45**0.5/2
        self.assertEqual(D(self.run_case()["groups"][0]["horizontal_m"]),D("0.010"))

    def test_native(self):
        for a in self.anchors:
            a.update(method="native")
            del a["member_path"]
        self.assertEqual(D(self.run_case()["groups"][0]["wire_m"]),D("0.008"))

    def test_explicit_point_does_not_supply_contact(self):
        self.anchors[0].update(method="box_point",member_path=["L","p"])
        self.assertEqual(D(self.run_case()["groups"][0]["horizontal_m"]),D(".008"))
        self.row["endpoints"]["start"]["devices"][0]["witnesses"] = {"point_members":[{}]}
        with self.assertRaises(ValueError):
            self.run_case()

    def test_wrong_instance_or_member(self):
        for change in [dict(device=dict(self.ident,handle="z")),dict(member_path=["R","c"]),
                       dict(device=dict(self.ident,handle="L",parent_path=["missing"])),dict(end="end")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.anchors[0].update(change)
                self.run_case()
            self.anchors[0].update(device=dict(self.ident,handle="L"),member_path=["L","c"],end="start")

    def test_foreign_view(self):
        for key,val in [("dwelling","east"),("identity",dict(drawing_id="wrong")),("floor",4)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                x=self.view["scope"][key]
                self.view["scope"][key]=val
                self.run_case()
            self.view["scope"][key]=x

    def test_foreign_manifest(self):
        self.plan["manifest_sha256"]="c"*64
        with self.assertRaises(ValueError):
            self.run_case()

    def test_outside(self):
        self.domain=self.area(0.5)
        with self.assertRaises(ValueError):
            self.run_case()

    def test_no_duplicate(self):
        self.plan["groups"]*=2
        with self.assertRaises(ValueError):
            self.run_case()

    def test_competition(self):
        for state in ["competing","partial","use_unresolved","missing"]:
            with self.subTest(state=state), self.assertRaises(ValueError):
                self.row["classification"]=state
                self.run_case()

    def test_unresolved_combination(self):
        self.summary["wire_materials"][0]["combined_m"]=None
        res=self.run_case()
        self.assertIsNone(res["materials"][0]["wire_m"])
        self.assertIsNone(res["materials"][0]["millimetre_wire_m"])
        self.assertIsNotNone(res["groups"][0]["wire_m"])

    def test_millimetres_only_for_comparison(self):
        self.survey["device_instances"][1]["p"][0]=6.5
        self.survey["geometry_definitions"]["R"]["members"][0]["radius"] = 1.75
        r=self.run_case()["groups"][0]
        self.assertEqual(D(r["wire_m"]),D(".017"))
        self.assertEqual(D(r["millimetre_wire_m"]),D(".018"))

    def test_real_detour_keeps_vertices(self):
        v=[point(0),point(0,3),point(4,3),point(4)]
        line=dict(self.line,v=v,bulges=[0]*4)
        self.assertEqual(m.adjusted(line,[point(0,-1),point(4,-1)],self.domain)[0],12)
        self.assertEqual(line["v"],v)

    def test_keeps_internal_arc(self):
        line=dict(self.line,v=[point(-1),point(0),point(4),point(5)],bulges=[0,1,0])
        self.assertAlmostEqual(float(m.adjusted(line,[point(-2),point(6)],self.domain)[0]),10.28318530718)

    def test_terminal_arc_not_flattened(self):
        with self.assertRaises(ValueError):
            m.adjusted(dict(self.line,bulges=[1,0]),[point(0),point(8)],self.domain)

    def test_no_reversal(self):
        with self.assertRaises(ValueError):
            m.adjusted(self.line,[point(7),point(2)],self.domain)

    def switch(self):
        self.row.update(category="switch_drop",vertical_choice="v",path_m="1.504",wire_m="3.008",
                        vertical_sources=dict(end="end",device=self.anchors[1]["device"],
                            facts={"f":dict(reference="panel_bottom",role="mount_height")}),
                        vertical_alternatives=[dict(id="v", inputs=dict(mount="f"), datum="tower",
                          axis_basis="midplane", status="conditional", unresolved=[], entry_basis="bottom_proxy", entry_m="9.40",
                          slab_top_m="11.0",local_finish_m="8.20",distance_m="1.5",conditional_path_m="1.504")])
        self.row["endpoints"]["end"]["devices"][0]["kind"]="light_switch"
        proof = dict(p=point(6)[:2],v=self.line["v"])
        path=self.base/"wall.json"
        path.write_text(json.dumps(proof),encoding="utf8")
        self.anchors[1]=dict(end="end",device=self.anchors[1]["device"],method="wall_insert",
                    source=dict(path=path.name,sha256=hashlib.sha256(path.read_bytes()).hexdigest()),
                    point_path=["p"],vertices_path=["v"],origin_mm=[0,0])
        self.spec.update(scenario="v",vertical="slab_top")
        return self.row["vertical_alternatives"][0]

    def test_slab_top(self):
        self.switch()
        r=self.run_case()["groups"][0]
        self.assertEqual(D(r["vertical_m"]),D("1.6"))
        self.assertEqual(D(r["wire_m"]),D("3.212"))
        self.assertIsNone(r["actual_path_m"])

    def test_different_floor_finish_height(self):
        self.switch().update(slab_top_m="20.1",local_finish_m="17.08",entry_m="18.58")
        r=self.run_case()["groups"][0]
        self.assertEqual(D(r["vertical_m"]),D("1.52"))
        self.assertEqual(D(r["installation_height_m"]),D("1.5"))

    def test_fine_axis_kept(self):
        self.switch()
        self.spec["vertical"]="design"
        self.assertEqual(D(self.run_case()["groups"][0]["vertical_m"]),D("1.50"))

    def test_wall_source(self):
        self.switch()
        self.anchors[1]["origin_mm"]=[1,0]
        with self.assertRaises(ValueError):
            self.run_case()

    def test_construction_hold(self):
        self.switch()["unresolved"]=["transition"]
        with self.assertRaises(ValueError):
            self.run_case()

    def pair(self):
        self.line["v"]=[point(1),point(2)]
        other=dict(self.line,h="r2",v=[point(3),point(5)])
        self.row.update(category="paired_horizontal",horizontal_m=".001",path_m=".001",wire_m=".002")
        second=deepcopy(self.row)
        second["identity"]["handle"]="r2"
        second.update(horizontal_m=".002",path_m=".002",wire_m=".004")
        self.spec.update(routes=[self.ident,second["identity"]],recovery_id="g")
        self.summary["wire_materials"][0]["routes"].append(second["identity"])
        self.summary["paired_gap"]=dict(id="g",ends=[dict(route=r["identity"],end=e,wcs=point(x))
                   for r,e,x in [(self.row,"end",2),(second,"start",3)]],combination="conditional_wire_only",
                   length_m=".001",wire_m=".002",intervals=[])
        for r,k,p in [(self.row,"end",2),(second,"start",3)]:
            r["endpoints"][k]=dict(devices=[],wcs=point(p))
        return lambda: self.run_case([self.row,second],[self.line,other])

    def test_pair_once(self):
        pair = self.pair()
        res=pair()
        self.assertEqual(res["route_count"],2)
        self.assertEqual(D(res["groups"][0]["wire_m"]),D(".016"))
        self.assertEqual(D(res["groups"][0]["original_wire_m"]),D(".008"))
        self.spec["recovery_id"]="other"
        with self.assertRaises(ValueError):
            pair()

    def test_gap_lost_by_moving_centers(self):
        pair = self.pair()
        self.survey["geometry_definitions"]["L"]["members"][0]["radius"] = 1.5
        left, right = self.survey["device_instances"]
        left["p"] = point(-4)
        self.assertEqual(D(pair()["groups"][0]["horizontal_m"]), D(".010"))
        # Both circles still touch at 1 and 5. One center now lies beyond BOTH cuts.
        for l,r in [(2,6),(-4,0)]:
            left["p"], right["p"] = point(l), point(r)
            with self.subTest(left=l,right=r), self.assertRaisesRegex(ValueError, "gap"):
                pair()

    def test_wrong_wall_record(self):
        self.switch()
        self.anchors[1]["source"]["sha256"]="e"*64
        with self.assertRaises(ValueError):
            self.run_case()

    def test_unreviewed_length_override(self):
        self.spec["manual_m"]=2
        with self.assertRaises(ValueError):
            self.run_case()

    def test_no_link_to_unrelated_outline(self):
        self.survey["device_instances"][0]["owner"]="elsewhere"
        with self.assertRaises(ValueError):
            self.run_case()

    def test_pair_native_preserves_three_parts(self):
        pair = self.pair()
        for a in self.anchors:
            a.update(method="native")
            del a["member_path"]
        g=pair()["groups"][0]
        self.assertEqual(D(g["horizontal_m"]), D(g["original_horizontal_m"]))
        self.assertEqual(D(g["wire_m"]), D(g["original_wire_m"]))

    def test_wall_requires_two_finite_scalar_ordinates(self):
        self.switch()
        pin=self.anchors[1]["source"]
        file=self.base/pin["path"]
        for point_value in ([[1,2],[3,4]], [6,False], ["6",0], [6,None], [6,float("nan")]):
            file.write_text(json.dumps(dict(p=point_value,v=self.line["v"])),encoding="utf8")
            pin["sha256"]=hashlib.sha256(file.read_bytes()).hexdigest()
            with self.subTest(xy=point_value), self.assertRaises(ValueError):
                self.run_case()

    def test_invalid_wall_selector(self):
        self.switch()
        for path in (["p",2],["p",-1],["v",True],["p","x"],[]):
            self.anchors[1]["point_path"]=path
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.run_case()
