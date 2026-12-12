"""Finite polyline symbol contacts. Expectations use unit-circle points, not the solver."""
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from contacts import endpoint_contacts
from dwelling_inventory import observations
from test_contacts import circle_model, solid_model


def model(bulge=1, closed=False, last=0, light=False):
    routes, devices, defs = circle_model()
    member = dict(h="E5", owner="B1", t="POLYLINE", type="Polyline2D", n=[0, 0, 1],
                  hidden=False, z=2, closed=closed, v=[[-1, 0, 2, bulge], [1, 0, 2, last]])
    member.update(flags=int(closed), smooth_surface_type=0, vertex_flags=[0,0])
    if light:
        member.update(t="LWPOLYLINE", type="LwPolyline", v=[[-1, 0, bulge], [1, 0, last]])
    defs["shell"]["members"] = [member]
    routes[0]["v"] = [[0, -1, 2], [0, 1, 2]]
    return routes, devices, defs


def ends(parts):
    return endpoint_contacts(*parts)["edges"]["C1"]


class PolylineArcTests(unittest.TestCase):
    def test_semicircle_domain_and_witness(self):
        for light in (True, False):
            with self.subTest(light=light):
                start, end = ends(model(light=light))
                self.assertEqual(start["status"], "observed")
                self.assertEqual(end["status"], "not_observed")
                w, = start["devices"]["A1"]["arc_members"]
                self.assertEqual(w["member_path"], ["A1","E5"])
                self.assertEqual(w["vertex_indices"], [0, 1])
                self.assertAlmostEqual(w["parameter"], 0.5)
                self.assertAlmostEqual(w["signed_sweep"], math.pi)
                self.assertAlmostEqual(math.dist(w["wcs_contact"], [0,-1,2]), 0)
                self.assertLess(w["residual"], 1e-12)

    def test_closed_last_vertex_and_reversal(self):
        parts = model(0, True, -1)
        w, = ends(parts)[0]["devices"]["A1"]["arc_members"]
        self.assertEqual(w["vertex_indices"], [1,0])
        self.assertLess(w["signed_sweep"], 0)
        parts[2]["shell"]["members"][0]["closed"] = False
        self.assertFalse(ends(parts)[0]["devices"])

    def test_quarter_and_three_quarter_arcs_both_orientations(self):
        for sign in (1, -1):
            for degrees in (90,270):
                with self.subTest(sign=sign, degrees=degrees):
                    b = sign * math.tan(math.radians(degrees)/4)
                    parts = model(b)
                    parts[0][0]["v"] = [[0,-b,2],[0,1/b,2]]
                    start, end = ends(parts)
                    w, = start["devices"]["A1"]["arc_members"]
                    self.assertAlmostEqual(w["signed_sweep"], sign * math.radians(degrees))
                    self.assertAlmostEqual(w["parameter"], .5)
                    self.assertFalse(end["devices"])

    def test_shallow_arc_not_chord(self):
        parts = model(1e-9)
        parts[2]["shell"]["members"][0]["v"] = [[0,0,2,1e-9],[100000,0,2,0]]
        parts[0][0]["v"] = [[50000,-.00005,2],[50000,0,2]]
        hit, miss = ends(parts)
        self.assertEqual(hit["status"], "observed")
        self.assertFalse(miss["devices"])

    def test_spatial_near_miss_and_finite_end_cap(self):
        parts = model()
        parts[0][0]["v"] = [[1.0000004,0.0000004,2], [0,-1.0000008,2.0000008]]
        start, end = ends(parts)
        w, = start["devices"]["A1"]["arc_members"]
        self.assertEqual(w["parameter"], 1)
        self.assertGreater(w["residual"], .0000005)
        self.assertFalse(end["devices"])

    def test_mirrored_nested_base_and_scale(self):
        routes, devices, defs = solid_model()
        devices[0]["s"] = [-2,2,3]
        defs["shell"]["members"][0]["s"] = [3,3,-2]
        defs["symbol"]["members"] = [dict(model()[2]["shell"]["members"][0], owner="B2",
                                          v=[[1,2,2,1],[3,2,2,0]])]
        # Two quarter-turns cancel and one reflection reverses the WCS sweep.
        routes[0]["v"] = [[42,54,3],[42,42,3]]
        start, end = ends((routes,devices,defs))
        w, = start["devices"]["A1"]["arc_members"]
        self.assertEqual(w["member_path"], ["A1","A2","E5"])
        self.assertEqual(len(w["transforms"]),2)
        self.assertAlmostEqual(w["signed_sweep"], -math.pi)
        self.assertFalse(end["devices"])

    def test_transform_rounding_cannot_admit_a_cap_outside_tolerance(self):
        for shift in (0,100_000_000):
            with self.subTest(shift=shift):
                parts=model()
                parts[1][0]["p"]=[shift,0,0]
                parts[2]["shell"]["members"][0]["v"]=[[1.005e-6,0,2,1],[32,0,2,0]]
                parts[0][0]["v"]=[[shift,0,2],[shift,0,12]]
                result=endpoint_contacts(*parts)
                self.assertFalse(result["edges"]["C1"][0]["devices"])
                if shift:
                    self.assertIn("polyline_contact_threshold_unresolved",
                                  {x["reason"] for x in result["limitations"]})

    def test_unresolvable_world_coordinates_remain_unobserved(self):
        parts=model()
        parts[1][0]["p"]=[1e17,0,0]
        parts[2]["shell"]["members"][0]["v"]=[[1,0,2,1],[33,0,2,0]]
        # The exact start is one mm from this point; rounding the insertion
        # plus local X to binary64 collapses both onto the same coordinate.
        parts[0][0]["v"]=[[1e17,0,2],[1e17,0,12]]
        result=endpoint_contacts(*parts)
        self.assertFalse(result["edges"]["C1"][0]["devices"])
        self.assertIn("insufficient_polyline_transform_precision",
                      {issue["reason"] for issue in result["limitations"]})

    def test_no_qualification_for_unsupported_or_invisible(self):
        for update in (dict(type="Polyline3d"), dict(hidden=None), dict(n=[1,0,0]),
                       dict(closed=None), dict(v=[[0,0,2,True],[1,0,2,0]]),dict(z=0)):
            with self.subTest(update=update):
                parts = model()
                parts[2]["shell"]["members"][0].update(update)
                res = endpoint_contacts(*parts)
                self.assertFalse(res["edges"]["C1"][0]["devices"])
                self.assertTrue(res["limitations"])
        parts = model()
        parts[1][0]["s"] = [2,1,1]
        self.assertTrue(endpoint_contacts(*parts)["limitations"])

    def test_unverified_fit_modes_never_qualify_even_with_a_report(self):
        for change in (dict(flags=None), dict(flags=2), dict(flags=4), dict(flags=8),
                       dict(flags=1), dict(smooth_surface_type=6), dict(vertex_flags=[0,8,0]),
                       dict(type="Polyline3D"), dict(hidden=None)):
            with self.subTest(change=change):
                routes, devices, defs = model()
                member = defs["shell"]["members"][0]
                member.update(v=[[-2,0,2,0],[-1,0,2,1],[1,0,2,0]],
                              flags=0, smooth_surface_type=0, vertex_flags=[0,0,0])
                member.update(change)
                routes[0]["v"] = [[-1.5,0,2],[0,-1,2]]
                report = dict(type="POLYLINE", member_path=["A1","E5"], gap=0)
                evidence = [dict(instance="A1", exact_outline_members=[report])]
                survey = dict(geometry_definitions=defs, endpoints={"C1":[evidence,evidence]})
                result = observations(survey,{"C1":routes[0]},{"A1":devices[0]})
                self.assertTrue(result["limitations"])
                self.assertTrue(all(not x["devices"] for x in result["edges"]["C1"]))
        parts=model(light=True)
        parts[2]["shell"]["members"][0]["type"]="Spline"
        self.assertFalse(ends(parts)[0]["devices"])

    def test_report_cannot_reinstate_ambiguous_path(self):
        routes, devices, defs = model()
        member = defs["shell"]["members"][0]
        member["v"] = [[-2,0,2,0], [-1,0,2,1], [1,0,2,0]]
        member["vertex_flags"] = [0,0,0]
        routes[0]["v"][0] = [-1.5,0,2]
        report = dict(type="POLYLINE", member_path=["A1","E5"], gap=0)
        survey = dict(geometry_definitions=defs,endpoints={"C1":[[dict(
            instance="A1",exact_outline_members=[report])],[]]})
        def check():
            return observations(survey,{"C1":routes[0]},{"A1":devices[0]})["edges"]["C1"][0]
        self.assertEqual(check()["witness_count"],1)
        defs["shell"]["members"].append(dict(member, hidden=True))
        self.assertFalse(check()["devices"])

    def test_frozen_capture_only_accepts_additional_native_mode_fields(self):
        import hashlib
        import json
        from copy import deepcopy
        from tempfile import TemporaryDirectory
        from contacts import POLYLINE_MODE_FIELDS
        from run import frozen_survey
        enriched = {"geometry_definitions":model()[2]}
        original = deepcopy(enriched)
        for field in POLYLINE_MODE_FIELDS:
            del original["geometry_definitions"]["shell"]["members"][0][field]
        with TemporaryDirectory() as directory:
            path = Path(directory)/"old.json"
            path.write_bytes(json.dumps(original).encode())
            pin = dict(path=path.name, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            pins = {"survey":{"sha256":"current"}}
            self.assertEqual(frozen_survey(enriched,pins,path.parent,pin["sha256"],[pin]),original)
            with self.assertRaisesRegex(ValueError, "foreign frozen window survey"):
                frozen_survey(enriched,pins,path.parent,pin["sha256"],[])
            enriched["geometry_definitions"]["shell"]["members"][0]["closed"]=True
            with self.assertRaisesRegex(ValueError, "outside supplemental"):
                frozen_survey(enriched,pins,path.parent,pin["sha256"],[pin])

    def test_members_and_instances_stay_independent(self):
        routes,devices,defs = model(closed=True,last=1)
        defs["shell"]["members"].append(dict(circle_model()[2]["shell"]["members"][0],
                                                p=[0,0,2],radius=1))
        devices.append(dict(devices[0],h="A3"))
        routes[0]["v"][0] = [-1,0,2]
        res=endpoint_contacts(routes,devices,defs)
        s=res["edges"]["C1"][0]
        self.assertEqual(s["status"],"competing")
        self.assertEqual(set(s["devices"]),{"A1","A3"})
        for h,hit in s["devices"].items():
            self.assertEqual([w["vertex_indices"] for w in hit["arc_members"]],[[0,1],[1,0]])
            self.assertEqual(len(hit["circle_members"]),1)
        self.assertIsNone(res["physical_ports"])

    def test_arc_contact_supplies_no_electrical_relation(self):
        from electrical_topology import electrical_relations
        from test_topology import identity
        start, end = ends(model())
        self.assertTrue(start["devices"]["A1"]["arc_members"])
        devices = [[identity(h) for h in endpoint["devices"]] for endpoint in (start,end)]
        result = electrical_relations(identity("C1"),devices,identity("panel"),identity("row"),{},{},{})
        self.assertEqual(result["physical_terminals"]["start"]["status"],"unresolved")
        self.assertEqual(result["internal_contacts"],[])
        self.assertEqual(result["control"]["status"],"unresolved")
        self.assertEqual(result["membership"]["status"],"unresolved")
        self.assertFalse(result["applicable_fields"])

    def test_duplicate_report_and_conflicting_report(self):
        routes,devices,defs=model()
        w=dict(type="POLYLINE",member_path=["A1","E5"],gap=0)
        reports=[w,dict(w)]
        survey=dict(geometry_definitions=defs,endpoints={"C1":[[dict(instance="A1",exact_outline_members=reports)],[]]})
        def replay():
            return observations(survey,{"C1":routes[0]},{"A1":devices[0]})["edges"]["C1"][0]
        s=replay()
        self.assertEqual(s["witness_count"],1)
        self.assertEqual(s["devices"]["A1"]["arc_members"][0]["reported_observation"],w)
        reports.append(dict(w,gap=1))
        s=replay()
        self.assertEqual(s["status"],"conflicting")
        self.assertEqual(s["device_count"],0)
