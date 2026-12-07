"""Synthetic native records only."""
import copy
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dwelling_inventory import build_inventory, outline_distance

ID = {"project_id":"work", "drawing_id":"lighting", "snapshot":"a"*64, "space":"ModelSpace", "parent_path":[]}
LOC = {"window":[0,0,20,20]}
VOC = {"device_names":{"lamp fixture":"ordinary_lamp"}, "layers":{"wire":"lighting"}, "device_layers":["symbols"]}


def edge(h, a, b):
    return {"h":h,"t":"LWPOLYLINE","n":[0,0,1],"closed":False,"owner":"D","hidden":False,
            "v":[[*a,0],[*b,0]],"l":"wire","bulges":[0,0],"xd":{}}


def data():
    e = edge("AA",(2,3),(10,3))
    marker = {"h":"BC","owner":"D","p":[6,4,0],"l":"marks","name":"mark","btr":"E","at":[
        {"h":"BD","owner":"BC","k":"N","v":"3"}],"xd":{"KeyOwnWireId":[
        {"code":1000,"v":"KeyOwnWireId"},{"code":1005,"v":str(int(e["h"],16))}]}}
    return {"snapshot":ID["snapshot"],"window":[-30,-30,40,40],"all_wire_edges":[e],
            "device_instances":[marker],"endpoints":{},"geometry_definitions":{},
            "notes":{"AA":[{"N":"99"}]}}


def outline_survey(kind="ARC"):
    s = data()
    device = {"h":"C1","name":"sensor","btr":"EE","owner":"D","p":[3,3,0],"l":"symbols",
              "at":[],"s":[1,1,1],"r":0,"norm":"0,0,1","base":[0,0,0],"hidden":False}
    s["device_instances"].append(device)
    nested = dict(device, name="symbol", owner="EE", p=[0,0,0], btr="EF", t="INSERT")
    member = dict(h="CF", owner="EF", t=kind, n=[0,0,1], p=[0,0,0], radius=1, hidden=False)
    if kind == "ARC":
        member.update(start=0, end=math.pi)
    s["geometry_definitions"] = {
        "sensor":{"h":"EE","base":[0,0,0],"members":[dict(nested,h="DA"),dict(nested,h="DB")]},
        "symbol":{"h":"EF","base":[0,0,0],"members":[member]}}
    return s


class InventoryTest(unittest.TestCase):
    def inv(self, survey):
        return build_inventory(survey, ID, LOC, VOC)

    def test_outline_distance_keeps_circle_perimeter_contract(self):
        circle = dict(t="CIRCLE", n=[0, 0, 1], p=[1, 0, 0], radius=3)
        transform = dict(insertion=[10, 0, 0], base=[0, 0, 0], rotation=0,
                         scale=[2, 2, 1], normal=[0, 0, 1])
        self.assertEqual(outline_distance([18, 0, 0], circle, [transform]), 0)
        self.assertEqual(outline_distance([18, 0, 0], circle,
                                          [dict(transform, scale=[2, 1, 1])]), math.inf)

    def test_binding_uses_native_marker_and_attribute_owner(self):
        s=data()
        r=self.inv(s)["routes"][0]
        self.assertEqual(r["marks"][0]["value"],3)
        self.assertEqual(r["marks"][0]["attrib"],"BD")
        self.assertEqual(r["identity"]["handle"],"AA")
        s["device_instances"][0]["at"][0]["owner"]="BA"
        r=self.inv(s)["routes"][0]
        self.assertEqual((r["count_status"],r["marks"]),("invalid_binding",[]))

    def test_rectangle_clip_is_candidate_only_and_unseen_rows_are_not_zero(self):
        s=data()
        s["all_wire_edges"] += [edge("AB",(-2,4),(22,4)),edge("AC",(21,21),(23,23))]
        r={i["handle"]:i for i in self.inv(s)["routes"]}
        self.assertEqual(r["AB"]["scope_status"],"boundary_review")
        self.assertNotIn("AC",r)
        del s["all_wire_edges"][0]["bulges"]
        self.assertIsNone(self.inv(s)["routes"][0]["length_m"])

    def test_wrong_snapshot_and_duplicate_native_identity_stop(self):
        s=data(); s["snapshot"]="b"*64
        with self.assertRaises(ValueError): self.inv(s)
        s=data(); s["all_wire_edges"].append(copy.deepcopy(s["all_wire_edges"][0]))
        with self.assertRaises(ValueError): self.inv(s)

    def test_collinear_overlap_and_interior_crossing_separate(self):
        s=data()
        s["all_wire_edges"] += [edge("AB",(3,3),(8,3)),edge("AC",(7,1),(7,9))]
        result=self.inv(s)
        self.assertEqual(result["overlaps"][0]["covered"],"AB")
        self.assertEqual(len(result["crossings"]),2)
        self.assertFalse(result["gaps"])

    def test_open_end_on_containing_route_is_geometrically_supported(self):
        s=data()
        s["all_wire_edges"] += [edge("BC1",(3,3),(7,3)),edge("BC2",(9,3),(9,8))]
        result=self.inv(s)
        ends={(e["handle"],e["endpoint"]) for e in result["open_ends"]}
        self.assertNotIn(("BC1","end"),ends)
        self.assertNotIn(("BC1","start"),ends)
        self.assertIn(("BC2","start"),ends)
        short=next(r for r in result["routes"] if r["handle"]=="BC1")
        self.assertEqual(short["overlap_endpoint_support"],[["AA"],["AA"]])
        self.assertFalse(short["start_devices"] or short["end_devices"])

    def test_target_window_must_remain_in_verified_survey(self):
        with self.assertRaises(ValueError):
            build_inventory(data(),ID,{"window":[-100,1,2,3]},VOC)

    def test_reported_outline_requires_actual_transformed_geometry(self):
        s=data()
        fixture={"h":"C1","name":"sensor","btr":"EE","owner":"D","p":[3,3,0],"l":"symbols",
                 "at":[{"h":"AD","owner":"C1","k":"A","v":"lamp fixture"}],"s":[1,1,1],
                 "r":0,"norm":"0,0,1","base":[0,0,0],"hidden":False}
        s["device_instances"].append(fixture)
        s["geometry_definitions"]={"sensor":{"h":"EE","base":[0,0,0],"members":[{
            "h":"CF","owner":"EE","t":"CIRCLE","n":[0,0,1],"p":[0,0,0],"radius":1,"hidden":False}]}}
        reported={"member_path":["C1","CF"],"type":"CIRCLE","gap":0}
        s["endpoints"]={"AA":[[{"instance":"C1","exact_outline_members":[reported]}],
                                [{"instance":"C1","exact_outline_members":[reported]}]]}
        inv=self.inv(s)
        r=inv["routes"][0]
        self.assertEqual(r["start_devices"],["C1"])
        self.assertEqual(r["end_devices"],[])
        self.assertIn("reported_outline_witness_not_reproduced",{i["reason"] for i in inv["contact_limitations"]})

    def test_repeated_outline_deduplicates_within_endpoint_device_and_full_member_path(self):
        s = outline_survey()
        s["all_wire_edges"] = [edge("AA",(2,3),(4,3)),edge("AB",(2,3),(2,8))]
        s["device_instances"].append(dict(s["device_instances"][-1], h="C2"))
        first = {"member_path":["C1","DA","CF"],"type":"ARC","gap":0}
        second = dict(first, member_path=["C1","DB","CF"])
        other = dict(first, member_path=["C2","DA","CF"])
        start = [{"instance":"C1","exact_outline_members":[first,second]},
                 {"instance":"C1","exact_outline_members":[copy.deepcopy(first)]},
                 {"instance":"C2","exact_outline_members":[other]}]
        single = [{"instance":"C1","exact_outline_members":[first]}]
        s["endpoints"] = {"AA":[start,single],"AB":[single,[]]}
        inv = self.inv(s)
        a, b = (r["contact_evidence"] for r in inv["routes"])
        self.assertEqual(a[0]["devices"]["C1"]["reported_outline_members"],[first,second])
        self.assertEqual((a[0]["device_count"],a[0]["witness_count"],a[0]["status"]),(2,3,"competing"))
        self.assertEqual([(r["device_count"],r["witness_count"]) for r in (a[1],*b)],[(1,1),(1,1),(0,0)])
        self.assertIsNone(inv["physical_ports"])

    def test_conflicting_outline_content_retained_without_confirming_contact(self):
        s = outline_survey()
        first = {"member_path":["C1","DA","CF"],"type":"ARC","gap":0}
        inconsistent = dict(first, gap=2)
        s["endpoints"] = {"AA":[[{"instance":"C1","exact_outline_members":[inconsistent,first,first]}],[]]}
        route = self.inv(s)["routes"][0]
        start = route["contact_evidence"][0]
        self.assertEqual(route["start_devices"],[])
        self.assertEqual((start["status"],start["device_count"],start["witness_count"]),("conflicting",0,0))
        conflict, = start["outline_conflicts"]
        self.assertEqual((conflict["device"],conflict["member_path"]),("C1",first["member_path"]))
        self.assertCountEqual(conflict["observations"],[first,inconsistent])
        # A distinct member can still independently witness contact with this device.
        second = dict(first, member_path=["C1","DB","CF"])
        s["endpoints"]["AA"][0][0]["exact_outline_members"].append(second)
        start = self.inv(s)["routes"][0]["contact_evidence"][0]
        self.assertEqual((start["device_count"],start["witness_count"]),(1,1))
        self.assertEqual(start["devices"]["C1"]["reported_outline_members"],[second])
        self.assertEqual(len(start["outline_conflicts"]),1)

    def test_auto_circle_and_report_share_one_member_identity_per_endpoint(self):
        survey = outline_survey("CIRCLE")
        survey["all_wire_edges"] = [edge("AA", (2, 3), (4, 3))]
        first = {"member_path": ["C1", "DA", "CF"], "type": "CIRCLE", "gap": 0}
        survey["endpoints"] = {"AA": [[{"instance": "C1",
            "exact_outline_members": [first, copy.deepcopy(first)]}], []]}
        inventory = self.inv(survey)
        start, end = inventory["routes"][0]["contact_evidence"]
        for endpoint in (start, end):
            self.assertEqual((endpoint["device_count"], endpoint["witness_count"]), (1, 2))
            paths = [w["member_path"] for w in endpoint["devices"]["C1"]["circle_members"]]
            self.assertCountEqual(paths, [["C1", "DA", "CF"], ["C1", "DB", "CF"]])
        witness = next(w for w in start["devices"]["C1"]["circle_members"]
                       if w["member_path"] == first["member_path"])
        self.assertEqual(witness["reported_observation"], first)
        self.assertIsNone(inventory["physical_ports"])
        self.assertIsNone(inventory["circuit_approval"])

    def test_circle_conflict_withholds_only_competing_member_path(self):
        survey = outline_survey("CIRCLE")
        path = ["C1", "DA", "CF"]
        claimed = dict(type="CIRCLE", member_path=path, gap=0)
        disputed = dict(claimed, gap=2)
        survey["endpoints"] = {"AA": [[{"instance": "C1",
            "exact_outline_members": [claimed, disputed]}], []]}
        inventory = self.inv(survey)
        start = inventory["routes"][0]["contact_evidence"][0]
        self.assertEqual((start["device_count"], start["witness_count"]), (1, 1))
        witness, = start["devices"]["C1"]["circle_members"]
        self.assertEqual(witness["member_path"], ["C1", "DB", "CF"])
        conflict, = start["outline_conflicts"]
        self.assertEqual(conflict["member_path"], path)
        self.assertCountEqual(conflict["observations"], [claimed, disputed])
        self.assertEqual(conflict["native_observation"]["member_path"], path)

    def test_single_wrong_report_cannot_merge_with_true_circle(self):
        for replacement in (dict(type="ARC"), dict(gap=0.5), dict(gap=False)):
            with self.subTest(replacement=replacement):
                survey = outline_survey("CIRCLE")
                members = survey["geometry_definitions"]["sensor"]["members"]
                members.pop()
                path = ["C1", "DA", "CF"]
                report = {"type": "CIRCLE", "member_path": path, "gap": 0, **replacement}
                survey["endpoints"] = {"AA": [[{"instance": "C1",
                    "exact_outline_members": [report]}], []]}
                start = self.inv(survey)["routes"][0]["contact_evidence"][0]
                self.assertEqual((start["status"], start["device_count"], start["witness_count"]),
                                 ("conflicting", 0, 0))
                conflict, = start["outline_conflicts"]
                self.assertEqual(conflict["observations"], [report])
                self.assertEqual(conflict["native_observation"]["member_path"], path)

    def test_report_cannot_admit_circle_with_unverified_visibility(self):
        for level in ("device", "insert", "circle"):
            with self.subTest(level=level):
                survey = outline_survey("CIRCLE")
                definition = survey["geometry_definitions"]["sensor"]
                definition["members"] = definition["members"][:1]
                member = survey["geometry_definitions"]["symbol"]["members"][0]
                nodes = {"device": survey["device_instances"][-1],
                         "insert": definition["members"][0], "circle": member}
                del nodes[level]["hidden"]
                report = dict(type="CIRCLE", member_path=["C1", "DA", "CF"], gap=0)
                survey["endpoints"] = {"AA": [[{"instance": "C1",
                    "exact_outline_members": [report]}], []]}
                inventory = self.inv(survey)
                start = inventory["routes"][0]["contact_evidence"][0]
                self.assertEqual((start["device_count"], start["witness_count"]), (0, 0))
                self.assertTrue(inventory["contact_limitations"])

    def test_mixed_panel_component_stays_unassigned(self):
        s=data()
        for h,x in (("AE",2),("AF",10)):
            s["device_instances"].append({"h":h,"name":"cabinet","btr":"EE","owner":"D",
                "p":[x,3,0],"l":"symbols","at":[{"h":h+"1","owner":h,"k":"A","v":"cabinet"}],
                "s":[1,1,1],"r":0,"norm":"0,0,1","base":[0,0,0]})
        s["geometry_definitions"]={"cabinet":{"h":"EE","base":[0,0,0],"members":[
            {"h":"CC","owner":"EE","t":"POINT","p":[0,0,0]}]}}
        s.update(root_insert={"h":"A1","owner":"D","btr":"F2"},
                 control_transforms=[],label_path=["A1"],label_instances=[{
                 "h":"CE","owner":"F2","at":[{"owner":"CE","k":"DPT.TYP.","v":"unit-X","h":"CD"}]}])
        loc={"label_path":["A1","CE"],"apartment":"unit-X","partition_axis":"x","panel":"AE"}
        v=dict(VOC,device_names={"cabinet":"panel"})
        inv=build_inventory(s,ID,loc,v)
        self.assertEqual(inv["routes"][0]["scope_status"],"ambiguous_scope")
        self.assertEqual([d["scope_status"] for d in inv["devices"]],["ambiguous_scope"]*2)
        s["label_instances"][0]["owner"]="different-definition"
        with self.assertRaisesRegex(ValueError,"label_owner_chain"):
            build_inventory(s,ID,loc,v)

    def test_mark_default_suppressed_if_native_binding_is_missing(self):
        s=data()
        del s["device_instances"][0]["xd"]["KeyOwnWireId"]
        s["all_wire_edges"].append(edge("AB",(1,2),(2,3)))
        r=self.inv(s)
        self.assertEqual({e["count_status"] for e in r["routes"]},{"invalid_binding"})
        self.assertEqual(r["marker_issues"][0]["marker"],"BC")

    def test_geometry_gap_verified_only_for_finite_single_crossing(self):
        s=data()
        s["all_wire_edges"]=[edge("A0",(1,10),(5,10)),edge("A1",(7,10),(12,10)),
                             edge("A2",(6,6),(6,15))]
        s["device_instances"]=[]
        inv=self.inv(s)
        self.assertEqual([(g["a"],g["b"],g["crossed"],g["unique"]) for g in inv["gaps"]],
                         [("A0","A1",["A2"],True)])
        s["all_wire_edges"].append(edge("A3",(6.1,6),(6.1,15)))
        inv=self.inv(s)
        self.assertFalse(inv["gaps"][0]["unique"])

    def test_near_parallel_overlaid_native_segments_remain_overlap(self):
        s=data()
        s["all_wire_edges"]=[edge("AA",(3,4.00000000001),(5,3.99999999999)),
                             edge("AB",(2,4),(8,4))]
        inv=self.inv(s)
        self.assertEqual(inv["overlaps"][0]["covered"],"AA")
        self.assertFalse(inv["crossings"])
