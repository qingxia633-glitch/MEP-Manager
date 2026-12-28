"""Independent synthetic geometry and admission-negative tests for observations."""
from copy import deepcopy
from decimal import Decimal as D
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_auto_requests import acquire, plan, walls, key_of
from branch_continuity import analyze, _projections, _interchange


def crossing():
    cap, cfg = plan()
    view = cap["views"]["power"]
    view["hits"] = [p for p in view["hits"] if p["device"] != "C"]
    view["devices"][1]["p"] = [1000, 100, 0]
    cap["inventory"]["cards"][1]["native"] = key_of(view["devices"][1])
    for line, end in zip(view["wires"], (950, 1050)):
        line["v"][1] = [end, 0, 0]
        cap["raw"][line["h"]]["10"][1] = str(end)
    view["wires"].append(dict(view["wires"][0], h="12", v=[[990,-400,0], [990,400,0]]))
    cap["raw"]["12"] = {**cap["raw"]["10"], "5":["12"], "10":["990","990"], "20":["-400","400"]}
    return cap,cfg


def study(cap,cfg):
    info = acquire(cap,cfg)
    original = deepcopy(info)
    result = analyze(info,cfg,info["result"],cap)
    assert original == info
    json.dumps(result,allow_nan=False)
    return result


class Cuts(unittest.TestCase):
    def test_asymmetric_crossing_excludes_measured_and_crosser(self):
        result = study(*crossing())
        gap, = result["gaps"]
        self.assertEqual(gap["parts"], ["10","11"])
        self.assertEqual(gap["crossers"], ["12"])
        self.assertEqual(gap["status"], "crossing_candidate")
        self.assertEqual(gap["geometry"]["angle_deg"], 0)
        point, = gap["geometry"]["intersections"]
        self.assertEqual(point["at_mm"], [990,0,0])
        self.assertEqual(point["angle_deg"], 90)
        self.assertEqual(D(gap["drawn_m"]), D(".95"))
        self.assertEqual(D(gap["blank_m"]), D(".1"))
        self.assertIsNone(gap["quantity"])
        self.assertIsNone(result["total"])
        self.assertFalse(result["aggregatable"])

    def test_crossing_retracted(self):
        cap,cfg = crossing()
        cap["views"]["power"]["wires"].pop()
        del cap["raw"]["12"]
        r = study(cap,cfg)
        self.assertEqual(r["gaps"],[])
        self.assertTrue(r["open_ends"])

    def test_reverse_crosser(self):
        cap,cfg = crossing()
        cap["views"]["power"]["wires"][-1]["v"].reverse()
        cap["raw"]["12"]["20"].reverse()
        gap, = study(cap,cfg)["gaps"]
        self.assertEqual(gap["geometry"]["intersections"][0]["at_mm"], [990,0,0])

    def test_text_and_device_cover_are_not_passage(self):
        for k in ("text","symbol"):
            cap,cfg = crossing()
            if k=="text":
                cap["raw"]["BA"] = {"0":["TEXT"],"1":["test"],"5":["BA"],"330":["2"],
                                    "10":["985"],"20":["0"],"40":["5"]}
            else:
                cap["_symbols"] = {"power":{"C":[(["C","F","EE"],"line",[[1001,-2,0],[1001,2,0]])]}}
            gap, = study(cap,cfg)["gaps"]
            self.assertIn("E" if k=="text" else "D", gap["classes"])
            self.assertNotEqual(gap["status"], "crossing_candidate")

    def test_foreign_review_and_bad_unit(self):
        cap,cfg = crossing()
        info = acquire(cap,cfg)
        for field,value in (("floor","5"),("project","Elsewhere"),("dwelling","other"),
                            ("unit","cm"),("parent",["A1"]),("snapshot","f"*64)):
            bad = deepcopy(info)
            bad["request"]["scope"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                analyze(bad,cfg,None,cap)
        info["result"]["review"] = "a"*64
        with self.assertRaises(ValueError):
            analyze(info,cfg,info["result"],cap)

    def test_stale_gap_not_replayed(self):
        cap,cfg = crossing()
        info = acquire(cap,cfg)
        info["traces"]["power"]["gaps"][0]["crossers"] = []
        with self.assertRaises(ValueError):
            analyze(info,cfg,None,cap)


class Mounting(unittest.TestCase):
    def test_deviation_does_not_change_contact(self):
        r = _projections([65,.02],walls())
        self.assertTrue(r["matched_pair"])
        self.assertFalse(r["exact_contact"])
        self.assertEqual(r["projections"][0]["projected_mm"],[65,0])
        self.assertEqual(r["projections"][0]["residual_mm"],.02)
        self.assertEqual(r["projections"][0]["axis"],"x")

    def test_nearest_tie_and_corner(self):
        for vertices in ([[0,.04,0],[200,.04,0]], [[65.02,0,0],[65.02,20,0]]):
            docs = walls()
            lines = docs[0]["blocks"]["Flat-COMP-QT"]["items"]
            lines.append(dict(lines[0],h="25",v=vertices))
            r = _projections([65,.02],docs)
            self.assertFalse(r["matched_pair"])
            self.assertFalse(r["projections"][0]["unique"])

    def test_repeated_or_displaced_reference(self):
        a,b = walls()
        b["blocks"]["Flat-COMP-QT"]["items"][0]["v"][0][0] = 1
        for pair in ([a],[a,a],[a,b],[]):
            self.assertFalse(_projections([60,0],pair)["matched_pair"])

    def test_finite_segment_not_extension(self):
        self.assertFalse(_projections([202,0],walls())["matched_pair"])


class Permutations(unittest.TestCase):
    def setUp(self):
        self.row = dict(model="BVR",size="6",n=2,pipe="PC32",laying="FC/WC",
                        purpose="试验插座",use="试验插座")
        self.paths = [["A","B"],["C"]]
        self.rows = {k:dict(self.row,label=k) for k in ("M8","M2")}
        self.segments = {"A":[[0,0,0],[0,1000,0]], "B":[[0,1000,0],[2000,1000,0]],
                         "C":[[0,0,0],[3000,0,0]]}

    def test_common_does_not_assign_circuits(self):
        r = _interchange(self.paths,self.rows,self.segments)
        self.assertEqual(len(r["assignments"]),2)
        self.assertIsNone(r["circuit"])
        self.assertIsNone(r["quantity"])
        self.assertEqual(D(r["if_separate"]["pipe_m"]),6)
        self.assertEqual(D(r["if_separate"]["wire_m"]),12)

    def test_partial_overlap_and_reversal_block(self):
        for ends in ([[0,400,0],[0,800,0]],self.segments["A"][::-1]):
            self.segments["C"] = ends
            self.assertIsNone(_interchange(self.paths,self.rows,self.segments)["if_separate"])

    def test_common_requires_use_count_and_laying(self):
        for k,v in (("n",3),("model","BV"),("purpose","照明"),("use","预留"),("size",None),
                    ("pipe","RPE32"),("laying","CC/WC")):
            rows = deepcopy(self.rows)
            rows["M8"][k] = v
            with self.subTest(key=k):
                self.assertIsNone(_interchange(self.paths,rows,self.segments)["if_separate"])
