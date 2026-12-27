"""Independent synthetic cross-place contracts, evaluated with fresh content pins."""
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_guard129 import building, position, variation
from test_dwelling_book import case, key_of, socket_trial, index_view


def pair(delta):
    x = building.example()
    y = position(variation(x, floor="4"), 0)
    y["finish_m"] = str(D(4)+D(delta))
    y["routes"][0]["request"]["design"].update(top_m=str(D(7)+D(delta)), source="6"*64)
    position(x, 0)
    x["reference"] = "7"*64
    x["routes"][0]["request"]["registration"]["proof"] = "8"*64
    return x, y


def projected(z):
    q = case()
    for p in q["wires"][1]["v"]:
        p[2] = z
    return q


def trial(q):
    return socket_trial(q, key_of(q), ["10", "11"])


class Levels(unittest.TestCase):
    def test_shift(self):
        for delta in ("0", "1e-15", "1e-11", "3"):
            for order in (1, -1):
                with self.subTest(delta=delta, order=order):
                    x, y = pair(delta)[::order]
                    try:
                        value = building.evaluate(x, y)["amounts"]
                    except ValueError:
                        self.assertEqual(delta, "0")
                        continue
                    self.assertEqual(value, {"pipe/PC/20":"2", "wire/BV/2.5":"6"}
                                     if delta == "3" else None)

    def test_socket_z(self):
        self.assertEqual(trial(projected(0))["wire_scenario_m"], "6")
        for z in (3000, -45, 1e-13):
            q = projected(z)
            with self.subTest(z=z):
                self.assertTrue(index_view(q, key_of(q))["contacts"]["11"][1])
                with self.assertRaises(ValueError):
                    trial(q)

    def test_symbol_z(self):
        q = case()
        q["devices"][1]["p"][2] = 3000
        with self.assertRaises(ValueError):
            trial(q)

    def test_reverse_overlap(self):
        q = case()
        q["wires"][1]["v"][0][0] = 900
        with self.assertRaises(ValueError):
            trial(q)

    def test_plane(self):
        q = projected(51)
        for obj in q["devices"]:
            obj["p"][2] = 51
        for p in q["wires"][0]["v"]+[q["arrows"][0]["tip"]]:
            p[2] = 51
        self.assertEqual(trial(q)["projected_m"], "2")

    def test_datum(self):
        x,y = pair("3")
        y["routes"][0]["request"]["registration"]["datum_delta_m"] = "3"
        with self.assertRaises(ValueError):
            building.evaluate(x,y)

    def test_split(self):
        for d in ("0.05", "0.001", "0.00000000001"):
            qs = list(pair(d))
            table = dict(source="7"*64, building="B", project_id="P", datum="project", unit="mm", rows={})
            for q in qs:
                f = q["scope"]["floor"]
                req = q["routes"][0]["request"]
                table["rows"][f] = dict(scope=key_of(q["scope"]), floor=f, storey="L"+f,
                    registration=req["registration"]["proof"], position=q["reference"],
                    design=req["design"]["source"], source=f*64, resolution="1",
                    finish=str(D(q["finish_m"])*1000), top=str(D(req["design"]["top_m"])*1000))

            def total():
                return building.batch(qs, list(map(key_of, qs)), schedule=table,
                                      schedule_pin=key_of(table))["amounts"]

            self.assertIsNone(building.evaluate(*qs)["amounts"])
            if d=="0.00000000001":
                with self.assertRaises(ValueError):
                    total()
                continue
            if d=="0.001":
                self.assertIsNone(total())
                continue
            self.assertEqual(total()["pipe/PC/20"], "2")
            table["rows"]["4"]["storey"] = "L3"
            self.assertIsNone(total())
            table["unit"] = "m"
            with self.assertRaises(ValueError):
                total()

    def test_thin_uncalibrated(self):
        x,y=pair("1e-11")
        for r in [x,y]:
            r["routes"][0]["request"]["design"]["top_m"]=str(D(r["finish_m"])+D("1e-11"))
        self.assertIsNone(building.evaluate(x,y)["amounts"])

    def test_placed_source(self):
        for offset in [0,500,3000]:
            x=pair(3)[0]
            y=position(variation(x,parent_path=["AB"]),offset)
            if not offset:
                y["routes"][0]["request"]["design"]["xy_mm"]=[[3000,0],[4000,0]]
            if offset==3000:
                y["placement"]="mirrored"
            with self.subTest(offset=offset),self.assertRaises(ValueError):
                building.evaluate(x,y)

    def test_ambiguous_node(self):
        q=case()
        q["wires"].append(dict(q["wires"][1],h="12",v=[[1000,0,0],[1000,1000,0]]))
        q["devices"].append(dict(q["devices"][1],h="E"))
        q["hits"].append(dict(q["hits"][2],edge="12",end=0,device="E",path=["E","F","EE"]))
        with self.assertRaises(ValueError):
            trial(q)

    def test_context(self):
        for k,v in dict(parent_path=["A"],project="other",owner="E",unit="m",z=3000,
                        floor="9",snapshot="1"*63).items():
            q=case()
            q["wires"][1][k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):
                trial(q)

    def test_transform(self):
        q=case()
        q["devices"][1]["transform"]=dict(handle="C",definition="F",scale=[1,1,1],
                     normal=[0,0,1],rotation=0,base=[0,0,0],insertion=[1000,0,3000])
        with self.assertRaises(ValueError):
            trial(q)

    def test_near_repeat(self):
        x=pair(3)[0]
        y=position(variation(x,parent_path=["AB"]),500)
        y["routes"][0]["request"]["registration"]["offset_mm"][1]="1e-11"
        with self.assertRaises(ValueError):
            building.evaluate(x,y)

    def test_explicit_sources(self):
        for name,k,s in [("rows","project","other"),("hits","floor","5"),("arrows","space","PaperSpace")]:
            q=case()
            q[name][0][k]=s
            with self.subTest(table=name),self.assertRaises(ValueError):
                trial(q)

    def test_role(self):
        q=case()
        for x in q["devices"]+q["wires"]:
            x["owner"]="B"
        with self.assertRaises(ValueError):
            trial(q)
