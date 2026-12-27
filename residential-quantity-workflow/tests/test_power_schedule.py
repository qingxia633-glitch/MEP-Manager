import struct
import unittest
from copy import deepcopy
from decimal import Decimal

import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from power_schedule import query
from route_intervals import key_of
from test_equipment_schedule import sample


def proxy(labels, tips):
    data = "/".join(labels).encode("ascii") + b"\0"
    start = 408 + 8*len(data)
    size = start + 128*len(tips) + 66
    n = (size + 7)//8
    bits = 0
    for i, part in [(186, struct.pack("<dd", 800, 300)), (390, bytes([len(data)])),
                    (398, data), (start, b"".join(struct.pack("<dd", x, 0) for x in tips))]:
        bits |= int.from_bytes(part, "big") << (8*(n-len(part))-i)
    payload = bytes([8])+bytes(7)+bits.to_bytes(n, "big")
    return {"0":["ACAD_PROXY_ENTITY"], "5":["A1"], "330":["2"], "91":["525"],
            "92":["8"], "93":[str(size)], "310":[payload.hex()]}


def entity(h, kind, name):
    return {"0":[kind], "5":[h], "330":["2"], "1":[name]}


class Schedule(unittest.TestCase):
    def setUp(self):
        self.inv = sample()
        self.v = self.inv["views"][0]
        self.v["rows"] = []
        self.v["scope"]["dxf"] = "b"*64
        self.v["arrows"][0]["label"] = "WL8"
        self.raw = {"A1": proxy(["WL8"], [800]), "BB": entity("BB","INSERT","frame"),
                    "CC": entity("CC","TEXT","DB")}
        self.pool = dict(sheet="power", layout="west", source="b"*64, labels=["WL8"],
                         edges=["10","11"], arrows=["A1"])
        self.q = dict(inventory=self.inv, inventory_pin="", rows=[], pools=[self.pool],
                      raw=self.raw, pairs=[])
        self.row = self.system("WL8", 0x200)
        self.paths()

    def paths(self):
        self.q["geometry"] = {
            w["h"]:{"0":["LWPOLYLINE"], "5":[w["h"]], "8":[w["layer"]], "330":[w["owner"]],
                    "10":[str(a[0]) for a in w["v"]], "20":[str(a[1]) for a in w["v"]],
                    "90":[str(len(w["v"]))], "70":["0"]}
            for w in self.v["wires"] if w["h"] in self.pool["edges"]}

    def system(self, name, start):
        r = dict(label=name, h=f"{start:X}", layout="west", panel="DB", panel_h="CC", frame="BB",
                 sheet="system", use="厨房插座", purpose="厨房插座", breaker="C20", n=3, model="BV",
                 size="4", pipe="RPE25", laying="CC/WC", source="1"*64, traces={})
        for i, item in enumerate([name,"厨房插座","C20","BV-3x4-RPE25-WC","CC","L.N.PE"]):
            h = f"{start+i:X}"
            self.raw[h] = entity(h,"TEXT",item)
            r["traces"][item] = [h]
        self.raw["CC"].update({"10":["-1000"],"20":["0"]})
        for i, path in enumerate(r["traces"].values()):
            self.raw[path[0]].update({"10":[str([0,300,-150,100,200,-300][i])],
                                      "20":[str(-start)],"40":["40"]})
        self.q["rows"].append(r)
        return r

    def run_query(self, **filters):
        self.q["inventory_pin"] = key_of(self.inv)
        return query(self.q, key_of(self.q), **filters)

    def reject(self):
        with self.assertRaises(ValueError):
            self.run_query()

    def dual(self):
        self.system("WL9", 0x300)
        self.v["arrows"] = []
        self.pool["labels"].append("WL9")
        self.raw["A1"] = proxy(["WL8","WL9"], [800,1200])

    def test_swap_label_rows(self):
        self.dual()
        a,b=self.q["rows"]
        for k in ("h","label"):
            a[k],b[k]=b[k],a[k]
        for row,x,y in ((a,"WL8","WL9"),(b,"WL9","WL8")):
            del row["traces"][x]
            row["traces"][y]=[row["h"]]
        self.reject()

    def test_missing_text_position(self):
        del self.raw["200"]["20"]
        self.reject()

    def test_wrong_cell_position(self):
        self.raw["201"]["20"]=["300"]
        self.reject()

    def test_wrong_plan_contact_context(self):
        self.v["hits"][0]["project_id"]="Different"
        self.reject()

    def test_other_pointer_owner(self):
        self.v["arrows"][0]["owner"]="5"
        self.reject()

    def test_wrong_box(self):
        self.v["scope"]["panel_ref"]="C"
        self.reject()

    def test_wrong_system_panel(self):
        self.v["scope"]["panel"]="Other"
        self.reject()

    def test_missing_household_binding(self):
        self.v["scope"].update(panel=None,panel_ref=None)
        self.reject()

    def test_pinned_joint_plan(self):
        self.inv.update(layout="90",dwelling="4F-90")
        self.row["layout"]=self.pool["layout"]="90"
        self.v["scope"].update(layout="joint",panel=None,panel_ref=None)
        for x in self.v["wires"]+self.v["devices"]:
            x["area"]="90"
        for d,c in zip(self.v["devices"],self.inv["cards"],strict=True):
            c["native"]=key_of(d)
        self.v["devices"].append(dict(self.v["devices"][0],area="130",h="CA",p=[5000,0,0]))
        scope=dict(self.v["scope"],panel="DB",panel_ref="B",dwelling="4F-90",layout="90")
        pin=key_of(dict(self.v,scope=scope,rows=self.q["rows"]))
        self.q["placement"]=dict(sheet="power",panel_ref="B",view=pin)
        self.assertEqual(self.run_query(reviewed_panel=pin)["rows"]["WL8"]["panel"],"DB")
        self.reject()
        self.row["panel"]=self.raw["CC"]["1"][0]="Other"
        self.q["placement"]["view"]=key_of(dict(self.v,scope=dict(scope,panel="Other"),rows=self.q["rows"]))
        with self.assertRaises(ValueError):
            self.run_query(reviewed_panel=pin)

    def test_distinct_dimensions(self):
        r = self.run_query()
        self.assertEqual(r["pools"][0]["landings"], [["10"]])
        self.assertEqual(Decimal(r["pools"][0]["native_m"]), 2)
        self.assertEqual(len(r["edges"]), 2)
        self.assertEqual(len(r["devices"]), 3)
        self.assertEqual(sum(r["inside"].values()), 3)
        self.assertEqual(len(self.run_query(material="pipe", spec="RPE25")["records"]), 1)
        self.assertEqual(len(self.run_query(device="C", material="device")["records"]), 1)
        self.assertIsNone(r["formal"])
        self.assertIsNone(r["procurement"])
        for line in r["records"]:
            self.assertIsNone(line["conditional"])
            self.assertIsNone(line["confirmed"])
            self.assertIsNone(line["measurable"])

    def test_bend(self):
        self.v["wires"][0]["v"].insert(1, [500, 1200, 0])
        self.v["arrows"][0]["tip"] = [0,0,0]
        self.raw["A1"] = proxy(["WL8"], [0])
        self.paths()
        self.assertEqual(Decimal(self.run_query()["pools"][0]["native_m"]), Decimal("3.6"))

    def test_dual_no_order_binding(self):
        self.dual()
        for points in ([800,1200], [1200,800]):
            self.raw["A1"] = proxy(["WL8","WL9"], points)
            r = self.run_query()
            self.assertEqual(r["pools"][0]["status"], "competing_labels")
            self.assertTrue(all(x["service"] is None for x in r["edges"]))
            self.assertEqual(len(r["edges"]),2)

    def test_dual_cannot_split(self):
        self.dual()
        self.pool["labels"].pop()
        self.reject()

    def test_wrong_proxy_owner(self):
        self.raw["A1"]["330"] = ["3"]
        self.reject()

    def test_tip_mismatch(self):
        self.raw["A1"] = proxy(["WL8"], [1200])
        self.reject()

    def test_false_measurement_input(self):
        self.pool["expected_m"] = "2"
        self.reject()

    def test_wire_in_two_pools(self):
        self.q["pools"].append(dict(self.pool, labels=["OTHER"], arrows=[], edges=["10"]))
        self.reject()

    def test_alias_handle(self):
        self.pool["edges"].append("010")
        self.reject()

    def test_cross_drawing(self):
        self.pool["source"] = "3"*64
        self.reject()

    def test_other_plan(self):
        self.row["layout"] = "east"
        self.reject()

    def test_relabeled_system(self):
        for field, wrong in [("panel","DB2"), ("pipe","SC15"), ("n",5), ("size","6"),
                             ("model","YJV"), ("laying","FC/WC"), ("purpose","空调室外机")]:
            with self.subTest(field=field):
                before = self.row[field]
                self.row[field] = wrong
                self.reject()
                self.row[field] = before

    def test_missing_system_source(self):
        del self.raw["201"]
        self.reject()

    def test_hidden_text(self):
        self.raw["201"]["60"] = ["1"]
        self.reject()

    def test_repeat_system_label(self):
        self.system("WL8", 0x300)
        self.reject()

    def test_replay_device(self):
        self.inv["cards"].append(deepcopy(self.inv["cards"][0]))
        self.reject()

    def test_no_service_by_device_type(self):
        d = self.v["devices"][1]
        d["xd"] = {"1001":["socket"], "1000":["AC"]}
        d["attributes"] = [{"h":"888","k":"A","v":"CT","flags":"0"}]
        self.inv["cards"][1]["native"] = key_of(d)
        self.assertIsNone(self.run_query()["edges"][0]["service"])

    def test_incoming_foreign(self):
        self.v["wires"][1]["area"] = "east"
        self.assertIn("outside_or_boundary", self.run_query()["pools"][0]["holds"])

    def test_unknown_filter(self):
        with self.assertRaises(ValueError):
            self.run_query(free_text="socket")

    def test_bad_pin(self):
        with self.assertRaises(ValueError):
            query(self.q,"3"*64)

    def test_different_z(self):
        self.v["wires"][0]["v"].insert(1, [100,0,99])
        self.reject()

    def test_no_arc_chord(self):
        self.v["wires"][0]["bulge"] = 1
        self.reject()

    def test_gap_pair_cross_pool(self):
        self.pool["edges"] = ["10"]
        self.q["pairs"] = [["10","11"]]
        self.reject()

    def test_rebound_xy_differs(self):
        self.q["geometry"]["10"]["10"][0] = "-1"
        self.reject()

    def test_hidden_path(self):
        self.q["geometry"]["10"]["60"] = ["1"]
        self.reject()

    def test_bulge_on_raw(self):
        self.q["geometry"]["10"]["42"] = ["0.001"]
        self.reject()

    def test_mismatched_extended_attribute(self):
        self.q["geometry"]["10"]["1000"] = ["YJV"]
        self.reject()

    def test_stale_location(self):
        self.v["devices"][0]["local"] = [30, 50]
        self.inv["cards"][0]["native"] = key_of(self.v["devices"][0])
        self.reject()

    def test_other_frame(self):
        self.v["scope"]["boundary"] = [[10,10,0],[20,10,0],[20,20,0],[10,20,0]]
        self.reject()

    def test_disguised_legend(self):
        self.v["devices"][0]["legend_sample"] = True
        self.inv["cards"][0]["native"] = key_of(self.v["devices"][0])
        self.reject()

    def test_conflicting_owner_handle(self):
        self.v["devices"][0]["attributes"] = [dict(h="0CC",k="A",v="socket",flags="0")]
        self.inv["cards"][0]["native"] = key_of(self.v["devices"][0])
        self.reject()

    def prepare_gap(self):
        self.v["hits"] = []
        self.v["wires"][0]["v"] = [[0,0,0],[900,0,0]]
        self.v["wires"][1]["v"] = [[2000,800,0],[2000,0,0],[1100,0,0]]
        self.v["wires"].append(dict(self.v["wires"][0],h="12",v=[[1000,-200,0],[1000,500,0]]))
        self.q["pairs"] = [["10","11"]]
        self.paths()

    def test_gap_bend(self):
        self.prepare_gap()
        r = self.run_query()
        self.assertEqual(Decimal(r["gaps"][0]["mm"]), 200)
        self.assertEqual(r["gaps"][0]["crossers"], ["12"])
        self.assertIsNone(r["gaps"][0]["recovery_m"])
        self.assertEqual(Decimal(r["pools"][0]["native_m"]),Decimal("2.6"))

    def test_gap_repeated(self):
        self.prepare_gap()
        self.q["pairs"].append(["11","10"])
        self.reject()

    def test_no_crossing_witness(self):
        self.prepare_gap()
        self.v["wires"].pop()
        self.reject()

    def test_gap_bend_interferes(self):
        self.prepare_gap()
        self.v["wires"][1]["v"][:1] = [[990,-500,0],[990,500,0]]
        self.paths()
        self.reject()

    def test_incomplete_sources(self):
        self.q["geometry"].pop("11")
        self.reject()

    def test_changed_breaker_source(self):
        self.raw["202"]["1"] = ["C32"]
        self.reject()
