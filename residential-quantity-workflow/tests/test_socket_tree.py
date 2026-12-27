"""All inputs are synthetic. Expected amounts come from the stated design rule."""
from copy import deepcopy
from decimal import Decimal as D
import json
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_socket_budget import full, place, S, key_of, bank
from socket_tree import query, batch, restore
from tree_projection import observe


def add(q, h, start, end, p):
    source = next(d for d in q["devices"] if d["h"] == start)
    q["devices"].append(dict(source, h=end, p=p))
    q["wires"].append(dict(q["wires"][0], h=h, v=[source["p"], p]))
    for i, name in enumerate((start, end)):
        q["hits"].append(dict(edge=h, end=i, device=name, path=[name, "F", "EE"],
                              at=q["wires"][-1]["v"][i], error=0))


def scheme():
    q, _, a = full()
    add(q, "12", "C", "E", [1000, 1000, 0])
    a["devices"]["E"] = dict(a["devices"]["D"], device="E", entry_mm=[1000, 1000, 0])
    a.pop("feed")
    a["levels"]["12"] = deepcopy(a["levels"]["11"])
    ports = {"B": ["10"], "C": ["10", "11", "12"], "D": ["11"], "E": ["12"]}
    a["ports"] = {d: dict(box="box"+d, kind="bottom" if d=="B" else
                  "parallel" if d=="C" else "terminal", edges=e, source=S) for d,e in ports.items()}
    a["joints"] = {}
    a["stock"] = {h: dict(pipe="RPE25", conduit="p"+h, wire=["BV","4",3],
                   bundle="w"+h, cores=["L","N","PE"], method="FC", source=S)
                   for h in a["levels"]}
    a["pitch"] = None
    a["conflicts"] = []
    return dict(version=1, view=q, paths=[["10","11"],["10","12"]],
                view_pin=key_of(q), plan=a, row="A0", rule=S)


def bind(t):
    t["view_pin"] = key_of(t["view"])
    return t


def call(t):
    return query(bind(t),key_of(t))


def wall():
    t=scheme()
    a=t["plan"]
    q=t["view"]
    q["devices"].append(dict(q["devices"][2],h="AA",p=[2150,0,0]))
    g=bank(2)
    g.update(arrivals=["11"],floor="4")
    a["pitch"]=dict(mm="100",source=S,extents={"D":"160","AA":"160"})
    g["spacing"]=key_of(a["pitch"])
    g["inventory"]=key_of(q)
    for k,d in zip(["D","AA"],g["members"]):
        d.update(h=k,floor="4",box="box"+k)
    a["groups"]=[g]
    return bind(t)


class Tree(unittest.TestCase):
    def test_fork(self):
        y=call(scheme())
        # 3 m horizontal, panel 1.9, five 0.4 m socket ports. Reserve 3 times 0.64.
        self.assertEqual(D(y["pipe_m"]),D("6.9"))
        self.assertEqual(D(y["wire_m"]),D("22.62"))
        self.assertEqual(len(y["reserve"]),3)
        self.assertEqual(len(y["sections"]),3)
        self.assertIsNone(y["formal"])

    def test_wall(self):
        t=wall()
        self.assertEqual(D(call(t)["wire_m"]),D("22.92"))
        t["plan"]["groups"][0]["members"][1]["bottom_m"]="0.45"
        self.assertEqual(D(call(t)["pipe_m"]),D("7.15"))

    def test_wall_wrong_side(self):
        t=wall()
        t["plan"]["groups"][0]["members"][1]["side"]="out"
        with self.assertRaises(ValueError):
            call(t)

    def test_winding(self):
        t=scheme()
        t["plan"]["levels"]["10"].extend([
            dict(zone="lower",at="1/3",top_m="8.85",source=S),
            dict(zone="dry",at="2/3",top_m="8.9",source=S)])
        self.assertEqual(D(call(t)["pipe_m"]),D("7.00"))

    def test_stale(self):
        t=scheme()
        pin=key_of(t)
        t["paths"].pop()
        with self.assertRaises(ValueError):
            query(t,pin)
        with self.assertRaises(ValueError):
            call(t)

    def test_tee(self):
        t=scheme()
        a,q=t["plan"],t["view"]
        q["devices"].pop(1)
        q["hits"]=[v for v in q["hits"] if v["device"]!="C"]
        a["ports"].pop("C")
        a["devices"].pop("C")
        a["joints"]["10:1"]=dict(edges=["10","11","12"],source=S,kind="junction",box="independent")
        self.assertEqual(D(call(t)["pipe_m"]),D("5.7"))
        a["joints"].clear()
        with self.assertRaises(ValueError):
            call(t)

    def test_open(self):
        t=scheme()
        q=t["view"]
        q["hits"].pop()
        self.assertTrue(observe(q,key_of(q),["10","11","12"])["open"])
        with self.assertRaises(ValueError):
            call(t)

    def test_missing(self):
        for k in ["pipe","wire"]:
            t=scheme()
            t["plan"]["stock"]["11"][k]=None
            y=call(t)
            self.assertIsNone(y[k+"_m"])
            self.assertIsNotNone(y["pipe_m" if k=="wire" else "wire_m"])
            self.assertEqual(len(y["sections"]),3)

    def test_absent_height(self):
        t=scheme()
        t["plan"]["devices"]["D"]["height_m"]=None
        y=call(t)
        self.assertIsNone(y["pipe_m"])
        self.assertEqual(sum(D(s["horizontal_m"]) for s in y["sections"]),3)

    def test_replay(self):
        t=scheme()
        y=call(t)
        self.assertEqual(y,restore(t,key_of(t),y))
        y["sections"][0]["horizontal_m"]="8"
        with self.assertRaises(ValueError):
            restore(t,key_of(t),y)

    def test_batch_duplicate(self):
        t=scheme()
        with self.assertRaises(ValueError):
            batch([t,t],key_of([t,t]))

    def test_cli(self):
        t=scheme()
        cmd=[sys.executable,"-B",str(Path(__file__).resolve().parents[1]/"socket_tree.py"),key_of([t])]
        r=subprocess.run(cmd,input=json.dumps([t]),capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(D(json.loads(r.stdout)["circuits"][0]["pipe_m"]),D("6.9"))
