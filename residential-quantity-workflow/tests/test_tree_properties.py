"""Deterministic public metamorphic and admission tests. Seed and reduced operation in subTest."""
from copy import deepcopy
from decimal import Decimal as D
import random
import unittest

from test_socket_tree import scheme, wall, call, query, bind, key_of, add, batch, observe, S


def change_points(t,fn):
    q=t["view"]
    for d in q["devices"]:
        d["p"]=fn(d["p"])
    for w in q["wires"]:
        w["v"]=[fn(p) for p in w["v"]]
    for x in q["hits"]:
        x["at"]=fn(x["at"])
    for x in q["arrows"]:
        x["tip"]=fn(x["tip"])
    for v in t["plan"]["devices"].values():
        v["entry_mm"]=fn(v["entry_mm"])
    return bind(t)


def level(t,floor):
    t["view"]["scope"]["floor"]=floor
    for d in t["plan"]["devices"].values():
        d.update(floor=floor,floor_row=floor)
    return bind(t)


def split():
    t=scheme()
    p=t["plan"]
    q=t["view"]
    q["wires"][1]["v"][-1]=[1800,0,0]
    q["wires"].append(dict(q["wires"][1],h="13",v=[[1800,0,0],[1000,0,0]]))
    q["hits"][2]["edge"]="13"
    p["ports"]["C"]["edges"][1]="13"
    p["stock"]["13"]=dict(p["stock"]["11"],conduit="p13",bundle="w13")
    p["levels"]["13"]=deepcopy(p["levels"]["11"])
    p["joints"]["11:1"]=dict(edges=["11","13"],kind="bend",box=None,source=S)
    t["paths"][0].insert(1,"13")
    return bind(t)


class Properties(unittest.TestCase):
    def blocked(self,t):
        with self.assertRaises(ValueError):
            call(t)

    def test_seeded(self):
        for seed in range(18):
            rng=random.Random(seed)
            t=scheme()
            q=t["view"]
            for k in ("devices","wires","hits"):
                rng.shuffle(q[k])
            rng.shuffle(t["paths"])
            dx,dy=rng.randrange(-50000,50001),rng.randrange(-50000,50001)
            transform=lambda p: [dx-p[1],dy+p[0],p[2]]
            change_points(t,transform)
            x=call(t)
            with self.subTest(seed=seed,operation="rotation/order/translation"):
                self.assertEqual((D(x["pipe_m"]),D(x["wire_m"])),(D("6.9"),D("22.62")))
            for path in t["paths"]:
                h=path[-1]
                t1=deepcopy(t)
                v=t1["plan"]["stock"]
                with self.subTest(seed=seed,remove=h):
                    v[h]["pipe"]=None
                    y=call(t1)
                    self.assertIsNone(y["pipe_m"])
                    self.assertIsNotNone(y["wire_m"])
                for key in ("bundle","conduit"):
                    bad=deepcopy(t)
                    stock=bad["plan"]["stock"]
                    stock[h][key]=stock["10"][key]
                    with self.subTest(seed=seed,edge=h,claim=key):
                        self.blocked(bad)

    def test_direction_mirror(self):
        t=change_points(scheme(),lambda p:[-p[0],p[1],p[2]])
        for w in t["view"]["wires"]:
            w["v"].reverse()
        for x in t["view"]["hits"]:
            x["end"]=1-x["end"]
        self.assertEqual(D(call(t)["pipe_m"]),D("6.9"))

    def test_recombine(self):
        before,after=call(split()),call(scheme())
        self.assertEqual(D(before["wire_m"]),D(after["wire_m"]))
        self.assertEqual(len(before["reserve"]),3)

    def test_step_sequence(self):
        for d in ["0.05","0.25","0.35"]:
            t=scheme()
            t["plan"]["levels"]["12"].extend([
                dict(zone="low",at="1/3",top_m=str(D("8.9")-D(d)),source=S),
                dict(zone="dry",at="2/3",top_m="8.9",source=S)])
            self.assertEqual(D(call(t)["pipe_m"]),D("6.9")+2*D(d))

    def test_multiple_levels(self):
        data=[level(scheme(),str(i)) for i in range(1,6)]
        a=batch(data,key_of(data),floor="3")
        self.assertEqual(len(a["circuits"]),5)
        self.assertEqual({e["scope"]["floor"] for e in a["selected"]},{"3"})
        self.assertEqual(len(a["selected"]),12)

    def test_coincident_devices(self):
        t=scheme()
        q=t["view"]
        q["devices"].append(dict(q["devices"][1],h="DC",area="boundary"))
        self.blocked(t)

    def test_same_display_renamed(self):
        t=scheme()
        a=deepcopy(t)
        a["view"]["scope"]["sheet"]="new name"
        a["view"]["scope"]["revision"]="R2"
        bind(a)
        with self.assertRaises(ValueError):
            batch([t,a],key_of([t,a]))

    def test_subtree_withdrawal(self):
        t=scheme()
        before=call(t)
        q=t["view"]
        p=t["plan"]
        q["devices"].pop()
        q["wires"].pop()
        del q["hits"][-2:]
        p["ports"]["C"]["edges"].pop()
        p["ports"].pop("E")
        p["devices"].pop("E")
        for k in ("stock","levels"):
            p[k].pop("12")
        t["paths"].pop()
        with self.assertRaises(ValueError):
            query(t,before["binding"])
        y=call(t)
        self.assertEqual(D(y["pipe_m"]),D("5.1"))
        self.assertEqual(D(call(scheme())["wire_m"])-D(y["wire_m"]),D("5.4"))

    def test_gap_and_dispute(self):
        mutations=[("gaps",["open"]),("prior",["wall"]),("conflicts",["revision"])]
        for k,v in mutations:
            t=scheme()
            t["plan"][k]=v
            self.blocked(t)

    def test_new_digest(self):
        variants=[("stock","10","pipe","UNKNOWN"),("stock","11","wire",["BV","4",4]),
                  ("stock","12","cores",["L","L","PE"]),("ports","C","kind","terminal"),
                  ("ports","D","box","boxC"),("devices","E","height_m","-0.1"),
                  ("devices","C","datum","foreign"),("devices","D","height_m","0.3m"),
                  ("devices","D","floor","04"),("devices","C","prior",["r"]),
                  ("stock","11","source","0"*64),("ports","D","edges",["12"])]
        for section,k,attr,value in variants:
            t=scheme()
            t["plan"][section][k][attr]=value
            with self.subTest(variant=(section,k,attr,value)):
                self.blocked(t)

    def test_invalid_reserve(self):
        for k,v in [("cores",["L","N","PE","PE"]),("prior",["box"]),("width_m","-1"),("panel","D")]:
            t=scheme()
            t["plan"]["allowance"][k]=v
            self.blocked(t)

    def test_occupancy_outside(self):
        for field in [dict(box="boxC"),dict(prior=[dict(box="boxC")]),dict(device="D")]:
            t=scheme()
            q=t["view"]
            q["devices"].append(dict(q["devices"][1],h="FA",area="east",p=[5000,0,0],**field))
            self.blocked(t)

    def test_loop(self):
        t=scheme()
        t["paths"][0].append("10")
        self.blocked(t)

    def test_wrong_context(self):
        for k,v in [("dwelling","joint"),("floor","4.0"),("panel_ref","C"),("unit","m")]:
            t=scheme()
            t["view"]["scope"][k]=v
            self.blocked(t)

    def test_wall_duplicate_and_foreign(self):
        for k,v in [("bottom_m","-0.1"),("service","WL3"),("box","boxD"),("side","out"),
                    ("stock",["BV","6","3","RPE25"]),("wall","west")]:
            t=wall()
            t["plan"]["groups"][0]["members"][1][k]=v
            self.blocked(t)

    def test_wall_occupied(self):
        t=wall()
        q=t["view"]
        add(q,"13","AA","A2",[2400,0,0])
        t["plan"]["groups"][0]["inventory"]=key_of(q)
        self.blocked(t)

    def test_explicit_precedes_project(self):
        t=wall()
        g=t["plan"]["groups"][0]
        g["reason"]="dimension"
        g["spacing"]=S
        g["members"][1]["station_mm"]="125"
        t["plan"]["pitch"]=None
        self.assertEqual(D(call(t)["pipe_m"]),D("7.025"))

    def test_separation(self):
        t=wall()
        t["view"]["devices"][-1]["p"]=[3100,0,0]
        t["plan"]["groups"][0]["inventory"]=key_of(t["view"])
        self.blocked(t)

    def test_multiple_group_and_mid(self):
        for mid in [True,False]:
            t=wall()
            p,q=t["plan"],t["view"]
            g=p["groups"][0]
            if mid:
                q["devices"][-1]["p"][0]=1150
                # Move the extra outlets onto a common independent face at C.
                g.update(arrivals=["10"],departures=["11"])
                g["members"][0].update(h="C",box="boxC")
                p["pitch"]["extents"]={"C":"160","AA":"160"}
            else:
                q["devices"].append(dict(q["devices"][-1],h="AB",p=[2300,0,0]))
                g["members"].append(dict(g["members"][1],h="AB",station_mm="200",box="boxAB"))
                p["pitch"]["extents"]["AB"]="160"
            g["inventory"]=key_of(q)
            g["spacing"]=key_of(p["pitch"])
            if mid:
                self.blocked(t)  # Two outgoing legs on one terminal cannot use a one-out proof.
            else:
                self.assertEqual(D(call(t)["pipe_m"]),D("7.1"))
