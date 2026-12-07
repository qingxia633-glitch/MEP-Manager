import math
import sys
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from contacts import endpoint_contacts


def solid_model():
    # World base (40, 50, 6), mirrored scale + 90 degrees.
    parent = dict(h="A1", name="shell", btr="B1", p=[40, 50, 6],
                  s=[-2, 3, 2], r=math.pi / 2, norm="0,0,1", hidden=False)
    child = dict(h="A2", t="INSERT", owner="B1", name="symbol", btr="B2",
                 p=[5, 6, 2], s=[3, -2, 2], r=-math.pi / 2,
                 n=[0, 0, 1], hidden=False)
    members = [
        dict(h="E1", owner="B2", t="LINE", v=[[1, 2, 1], [3, 2, 1]], hidden=False),
        dict(h="E2", owner="B2", t="LINE", v=[[2, 2, 1], [2, 3, 1]], hidden=False),
        dict(h="E3", owner="B2", t="POINT", p=[1, 2, 1], hidden=False),
    ]
    definitions = {
        "shell": dict(name="shell", h="B1", base=[4, 4, 1], members=[child]),
        "symbol": dict(name="symbol", h="B2", base=[1, 2, 1], members=members),
    }
    # Native LINE E1 travels from (34,48,8) to (52,48,8).
    route = dict(h="C1", t="LINE", v=[[43, 48, 8], [34, 48, 8]],
                 n=[0, 0, 1], hidden=False)
    return [route], [parent], definitions


def circle_model():
    routes, devices, defs = solid_model()
    devices[0].update(p=[0, 0, 0], s=[1, 1, 1], r=0)
    defs["shell"].update(base=[0, 0, 0], members=[
        dict(h="E4", owner="B1", t="CIRCLE", p=[4, 6, 2], radius=3, n=[0, 0, 1],
             hidden=False)
    ])
    routes[0]["v"] = [[7, 6, 2], [4, 6, 2]]
    return routes, devices, defs


class ContactTests(unittest.TestCase):
    def test_circle_perimeter_discovered_without_report(self):
        routes, devices, defs = circle_model()
        res = endpoint_contacts(routes, devices, defs)
        start, finish = res["edges"]["C1"]
        self.assertEqual(list(start["devices"]), ["A1"])
        self.assertEqual(finish["devices"], {})
        self.assertIsNone(res["physical_ports"])

    def test_circle_nested_mirror_rotation_bases_and_uniform_xy_scale(self):
        routes, devices, defs = solid_model()
        devices[0]["s"] = [-2, 2, 3]
        defs["shell"]["members"][0]["s"] = [3, 3, -2]
        defs["symbol"]["members"] = [
            dict(h="E4", owner="B2", t="CIRCLE", p=[2, 2, 2], radius=1,
                 n=[0, 0, 1], hidden=False)
        ]
        # Child maps the circumference point (3,2,2) to (5,0,0).
        # Parent maps it to (48,48,3). World centre is (42,48,3).
        routes[0]["v"] = [[48, 48, 3], [42, 48, 3]]
        start, end = endpoint_contacts(routes, devices, defs)["edges"]["C1"]
        self.assertEqual(list(start["devices"]), ["A1"])
        witness, = start["devices"]["A1"]["circle_members"]
        self.assertEqual(witness["member_path"], ["A1", "A2", "E4"])
        self.assertLess(witness["residual"], 1e-10)
        self.assertEqual(witness["local_center"], [2, 2, 2])
        self.assertEqual(witness["local_radius"], 1)
        self.assertLess(math.dist(witness["wcs_center"], [42, 48, 3]), 1e-10)
        self.assertEqual(witness["wcs_radius"], 6)
        self.assertEqual([t["base"] for t in witness["transforms"]], [[4, 4, 1], [1, 2, 1]])
        self.assertFalse(end["devices"])

    def test_circle_residual_is_spatial_distance_to_perimeter(self):
        routes, devices, defs = circle_model()
        for point, hit in (([6, 6, 2], False), ([7.000002, 6, 2], False),
                           ([7, 6, 2.01], False), ([7.0000008, 6, 2.0000008], False),
                           ([7.0000004, 6, 2.0000004], True)):
            with self.subTest(point=point):
                routes[0]["v"][0] = point
                evidence = endpoint_contacts(routes, devices, defs)["edges"]["C1"][0]
                self.assertEqual(bool(evidence["devices"]), hit)

    def test_circle_nonuniform_scale_is_unresolved(self):
        routes, devices, defs = circle_model()
        devices[0]["s"] = [2, 1, 1]
        # The real ellipse is centred at (8,6,2). Its Y endpoint at y=9
        # must not be admitted by a circle approximation.
        routes[0]["v"] = [[8, 9, 2], [8, 12, 2]]
        res = endpoint_contacts(routes, devices, defs)
        self.assertTrue(all(not e["devices"] for e in res["edges"]["C1"]))
        self.assertTrue(any(e["path"] == ["A1", "E4"] for e in res["limitations"]))

    def test_hidden_circle_and_hidden_ancestor_do_not_contribute(self):
        for target in ("device", "child", "circle"):
            with self.subTest(target=target):
                routes, devices, defs = circle_model()
                circle = defs["shell"]["members"][0]
                circle["owner"] = "B2"
                child = dict(devices[0], h="A2", t="INSERT", owner="B1", name="symbol", btr="B2")
                defs["shell"]["members"] = [child]
                defs["symbol"].update(base=[0, 0, 0], members=[circle])
                {"device": devices[0], "child": child, "circle": circle}[target]["hidden"] = True
                res = endpoint_contacts(routes, devices, defs)
                self.assertFalse(res["edges"]["C1"][0]["devices"])
                self.assertTrue(res["limitations"])

    def test_incomplete_circle_keeps_diagnostic_and_other_valid_witness(self):
        routes, devices, defs = circle_model()
        members = defs["shell"]["members"]
        for invalid in (dict(radius=0), dict(radius=-3), dict(radius=True),
                        dict(radius=float("nan")), dict(p=[4, 6]), dict(n=[0, 0, 0]),
                        dict(n=[1, 0, 0])):
            with self.subTest(invalid=invalid):
                members[1:] = [dict(members[0], h="E5", **invalid)]
                res = endpoint_contacts(routes, devices, defs)
                witnesses = res["edges"]["C1"][0]["devices"]["A1"]["circle_members"]
                self.assertEqual([w["member_path"] for w in witnesses], [["A1", "E4"]])
                self.assertTrue(any(x["path"] == ["A1", "E5"] for x in res["limitations"]))

    def test_circles_compete_as_devices_but_preserve_each_independent_member(self):
        routes, devices, defs = circle_model()
        devices.append(dict(devices[0], h="A3"))
        members = defs["shell"]["members"]
        members.append(dict(members[0], h="E5"))
        start = endpoint_contacts(routes, devices, defs)["edges"]["C1"][0]
        self.assertEqual(start["status"], "competing")
        self.assertEqual(set(start["devices"]), {"A1", "A3"})
        for handle, hits in start["devices"].items():
            self.assertCountEqual([w["member_path"] for w in hits["circle_members"]],
                                  [[handle, "E4"], [handle, "E5"]])

    def test_mirrored_rotated_scaled_chain_and_nonzero_bases(self):
        routes, devices, defs = solid_model()
        res = endpoint_contacts(routes, devices, defs)
        first, last = res["edges"]["C1"]
        self.assertEqual(set(first["devices"]), {"A1"})
        hits = first["devices"]["A1"]
        self.assertEqual([m["member_path"] for m in hits["line_members"]],
                         [["A1", "A2", "E1"], ["A1", "A2", "E2"]])
        self.assertEqual(hits["point_members"], [])
        self.assertEqual(last["devices"]["A1"]["point_members"][0]["member_path"], ["A1", "A2", "E3"])
        self.assertEqual(first["status"], "observed")
        self.assertLess(hits["line_members"][0]["residual"], 1e-10)

    def test_near_geometry_outside_finite_segment_and_wrong_z(self):
        routes, devices, defs = solid_model()
        for p in ([54, 48, 8], [40, 48.01, 8], [43, 48, 8.01]):
            with self.subTest(p=p):
                routes[0]["v"][0] = p
                self.assertEqual(endpoint_contacts(routes, devices, defs)["edges"]["C1"][0]["devices"], {})

    def test_shared_definition_and_coincident_devices_remain_competitors(self):
        routes, devices, defs = solid_model()
        devices += [dict(deepcopy(devices[0]), h="A3"), dict(deepcopy(devices[0]), h="A4", p=[100, 0, 0])]
        end = endpoint_contacts(routes, list(reversed(devices)), defs)["edges"]["C1"][0]
        self.assertEqual(end["status"], "competing")
        self.assertEqual(list(end["devices"]), ["A1", "A3"])

    def test_incomplete_transforms_and_hidden_instances_do_not_contribute(self):
        for change in ("scale", "normal", "missing", "hidden", "identity", "array", "cycle"):
            with self.subTest(change=change):
                routes, devices, defs = solid_model()
                sub = defs["shell"]["members"][0]
                if change == "scale":
                    sub["s"] = [0, 2, 1]
                elif change == "normal":
                    sub["n"] = [1, 0, 0]
                elif change == "missing":
                    del sub["r"]
                elif change == "hidden":
                    sub["hidden"] = True
                elif change == "identity":
                    sub["btr"] = "B4"
                elif change == "array":
                    sub["array"] = True
                else:
                    sub.update(name="shell", btr="B1")
                res = endpoint_contacts(routes, devices, defs)
                self.assertEqual(res["edges"]["C1"][0]["devices"], {})
                self.assertTrue(res["limitations"])

    def test_vertical_line_uses_finite_3d_distance(self):
        routes, devices, defs = solid_model()
        defs["symbol"]["members"] = [dict(h="E4", owner="B2", t="LINE", hidden=False,
                                          v=[[1, 2, 1], [1, 2, 3]])]
        routes[0]["v"] = [[34, 48, 12], [34, 48, 17]]
        first, last = endpoint_contacts(routes, devices, defs)["edges"]["C1"]
        self.assertIn("A1", first["devices"])
        self.assertFalse(last["devices"])


if __name__ == "__main__":
    unittest.main()
