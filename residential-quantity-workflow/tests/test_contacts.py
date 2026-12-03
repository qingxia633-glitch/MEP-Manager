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


class ContactTests(unittest.TestCase):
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
