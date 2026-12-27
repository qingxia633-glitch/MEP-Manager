"""Synthetic panel/installation receipts only. No field drawing or service defaults."""
from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_dwelling_book import case, key_of
from socket_budget import feed, subject
from socket_events import group, vertical, allowance, settle

S = "5"*64


def route():
    q = case()
    q["scope"]["dwelling"]="west-unit"
    q["arrows"][0]["label"]="WL2"
    q["rows"][0].update(label="WL2",model="BV",purpose="普通插座+弱电箱电源",pipe="RPE25",
        frame="E",panel_h="C0",sheet="diagram",laying="FC/WC",traces={
        "WL2":["A0"], "BV-3x4-RPE25-WC":["C1"], "FC":["C2"], "普通插座+弱电箱电源":["C3"]})
    for w in q["wires"]:
        w["owner"]="2"
    for obj in q["devices"]:
        obj["owner"]="2"
    chain=["10","11"]
    t=subject(q,key_of(q),chain)
    r=dict(target=t,version=1,source=S,quote="socket policy",status="reviewed",
           options=["1A","2A","3A+D","4A+C"],exceptions=[],local=[],prior=[],
           spans=[dict(h=h,interval=["0","1"],service="WL2",method="FC",source=key_of(h),
                       pipe=h,bundle=h,clear=True) for h in chain])
    return q,r


def replay(q,r):
    return feed(q,key_of(q),["10","11"],r,key_of(r))


def bank(size=3):
    return dict(scope="west-unit",row="WL2",power="230V",stock=["BV","4","3","RPE25"],
        wall="east",side="in",floor="5",room="test",source=S,reason="assembly",
        members=[dict(h=hex(12+i)[2:].upper(),kind="socket",service="WL2",power="230V",
                scope="west-unit",room="test",floor="5",wall="east",side="in",box="b"+str(i),
                stock=["BV","4","3","RPE25"],direction="normal",station_mm=str(100*i),
                bottom_m="0.3",source=key_of(i)) for i in range(size)],
        openings=[],arrivals=["in"],departures=[],special=[],occupied=[],connection="wall",
        spacing=S,form="separate",inventory=S)


def place(h="C"):
    return dict(device=h,wall="east",room="test",entry_mm=[(ord(h)-66)*1000,0,0],floor="5",local="dry",side="in",datum="common",reference="bottom",
            floor_row="5",finish_m="9",slab_m="8.9",height_m="0.3",type="socket",
            port="bottom",method="FC",sources={k:key_of(k) for k in
            ("finish","slab","installation","wall","port","datum")},prior=[],conflicts=[])


def reserve():
    return dict(panel="B",route="10",circuit="WL2",endpoint="bottom",size="4",model="BV",
        contract="attachment2/QD.007",cores=["L","N","PE"],source=S,width_m="0.42",
        height_m="0.22",prior=[],exceptions=[])


def full():
    q,r=route()
    base=replay(q,r)
    devices={h:dict(place(h),floor=q["scope"]["floor"],floor_row=q["scope"]["floor"]) for h in "BCD"}
    devices["B"].update(type="panel",height_m="1.8")
    return q,r,dict(feed=key_of(base),devices=devices,allowance=reserve(),prior=[],gaps=[],
            groups=[],sources=S,levels={h:[dict(zone="dry",at="0",top_m="8.9",source=S)]
                                       for h in ["10","11"]})


def total(q,r,a):
    return settle(q,key_of(q),["10","11"],r,key_of(r),a,key_of(a))


class Power(unittest.TestCase):
    def test_material(self):
        q,r=route()
        self.assertEqual(replay(q,r)["sections"][0]["pipe"],"RPE25")
        self.assertIsNone(replay(q,r)["formal"])

    def test_wrong_panel(self):
        for k,v in [("panel","other"),("panel_ref","C"),("layout","east"),("floor","7")]:
            q,r=route()
            q["scope"][k]=v
            with self.assertRaises(ValueError):
                replay(q,r)

    def test_wrong_row(self):
        for k,v in (("sheet","z"),("label","WL3"),("pipe","RPE20"),("purpose","kitchen"),
                    ("n",2),("traces",{}),("model","YJV")):
            q,r=route()
            q["rows"][0][k]=v
            with self.assertRaises(ValueError):
                replay(q,r)

    def test_revoked(self):
        for k,v in (("status","withdrawn"),("version",0),("exceptions",["kitchen"]),
                    ("prior",["10"]),("options",[]),("quote","")):
            q,r=route()
            r[k]=v
            with self.assertRaises(ValueError):
                replay(q,r)

    def test_remove_tip(self):
        q,r=route()
        q["arrows"]=[]
        with self.assertRaises(ValueError):
            replay(q,r)

    def test_changed_line(self):
        q,r=route()
        q["wires"][0]["xd"]={"explicit":"different"}
        with self.assertRaises(ValueError):
            replay(q,r)

    def test_local(self):
        q,r=route()
        a=dict(h="10",interval=["0","1"],method="FC",pipe="PC25",service="WL2",source=S,
               model="BV",size="4",n=3,target=key_of(r["target"]),change="local")
        r["local"]=[a]
        self.assertEqual([s["pipe"] for s in replay(q,r)["sections"]],["PC25","RPE25"])
        for k,v in (("h","99"),("interval",["0","1/2"]),("target","8"*64),
                    ("service","WL4"),("pipe","NONE"),("n",4)):
            r["local"]=[dict(a,**{k:v})]
            with self.assertRaises(ValueError):
                replay(q,r)
        r["local"]=[a,dict(a,pipe="SC20")]
        with self.assertRaises(ValueError):
            replay(q,r)

    def test_other_system(self):
        q,r=route()
        r["spans"][1]["service"]="WL3"
        with self.assertRaises(ValueError):
            replay(q,r)

    def test_other_meaning(self):
        q,r=route()
        r["spans"][1]["clear"]=False
        self.assertIsNone(replay(q,r)["sections"][1]["pipe"])

    def test_footing(self):
        q,r,a=full()
        t=total(q,r,a)
        self.assertEqual(D(t["pipe_m"]),D("5.1"))
        self.assertEqual(D(t["wire_m"]),D("17.22"))
        self.assertEqual(len(t["ports"]),4)
        self.assertEqual(len(t["reserve"]),3)
        self.assertIsNone(t["actual_box"])

    def test_steps(self):
        q,r,a=full()
        a["levels"]["10"] += [dict(zone="wet",at="1/3",top_m="8.85",source=S),
                              dict(zone="dry",at="2/3",top_m="8.9",source=S)]
        self.assertEqual(D(total(q,r,a)["pipe_m"]),D("5.2"))
        a["levels"]["10"][1]["at"]="2/3"
        with self.assertRaises(ValueError):
            total(q,r,a)

    def test_unresolved(self):
        for k in ("gaps","prior"):
            q,r,a=full()
            a[k]=["occupied"]
            with self.assertRaises(ValueError):
                total(q,r,a)

    def test_repeated(self):
        for k in ("pipe","bundle"):
            q,r=route()
            r["spans"][0][k]="11"
            with self.assertRaises(ValueError):
                replay(q,r)

class Connections(unittest.TestCase):
    def test_group(self):
        for n in (2,3,4):
            g=bank(n)
            v=group(g,key_of(g))
            self.assertEqual(D(v["wall_m"]),D(n-1)/10)
            self.assertIsNone(v["actual_spacing"])
            if n==3:
                p=place()
                path=D(v["wall_m"])+D(vertical(p,key_of(p)))
                self.assertEqual(path,D("0.6"))
                self.assertEqual(path*3,D("1.8"))

    def test_incomplete(self):
        g=bank()
        g["spacing"]=None
        self.assertIsNone(group(g,key_of(g))["wall_m"])

    def test_high(self):
        g=bank()
        g["members"][1]["bottom_m"]="0.7"
        self.assertEqual(D(group(g,key_of(g))["wall_m"]),D("1"))

    def test_foreign(self):
        for k,v in dict(side="out",wall="other",floor="4",room="next",direction="back",
                        kind="switch",service="WL3",power="low",scope="other",
                        stock=["other"],box="b0",h="C",station_mm="0").items():
            g=bank()
            g["members"][1][k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):
                group(g,key_of(g))

    def test_holds(self):
        for k,v in dict(reason="same wall",openings=["door"],special=["AC"],
                        occupied=["charged"],form="shared",arrivals=["a","b"],inventory=None,
                        departures=["in"],connection="floor").items():
            g=bank()
            g[k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):
                group(g,key_of(g))

    def test_height(self):
        for height in ("0.3","0.75","1.3","2.2"):
            p=dict(place(),height_m=height)
            self.assertEqual(D(vertical(p,key_of(p))),D(height)+D("0.1"))

    def test_platform(self):
        p=dict(place(),slab_m="8.65",local="wet")
        self.assertEqual(D(vertical(p,key_of(p))),D("0.65"))

    def test_box(self):
        p=dict(place("B"),type="panel",height_m="1.8")
        self.assertEqual(D(vertical(p,key_of(p))),D("1.9"))
        for k,v in dict(port="insert",floor="6",reference="center",method="CC",sources={},
                        prior=["charged"],conflicts=["wet"],side="",datum="",height_m="NaN").items():
            a=dict(p,**{k:v})
            with self.subTest(k=k),self.assertRaises(ValueError):
                vertical(a,key_of(a))

    def test_allowance(self):
        for k,v in dict(cores=["N","N","PE"],contract="other/QD.007",prior=["L"],height_m="0",
                        circuit="WL1",endpoint="unknown",size="2.5").items():
            a=dict(reserve(),**{k:v})
            with self.subTest(k=k),self.assertRaises(ValueError):
                allowance(a,key_of(a))

    def test_swapped(self):
        for k,v in dict(panel="C",route="11",endpoint="side").items():
            q,r,a=full()
            a["allowance"][k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):
                total(q,r,a)

class Retained(unittest.TestCase):
    def test_floor(self):
        q,r,a=full()
        a["devices"]["C"]["finish_m"]="109"
        with self.assertRaises(ValueError):
            total(q,r,a)

    def test_station(self):
        q,r,a=full()
        q["wires"][1]["v"][-1][:2]=[1000,100000]
        with self.assertRaises(ValueError):
            r["target"]=subject(q,key_of(q),["10","11"])
            a["feed"]=key_of(replay(q,r))
            total(q,r,a)

    def test_extra(self):
        for points in ([[1000,0,0],[1000,2000,0]],[[1200,0,0],[1400,0,0]]):
            q,r,a=full()
            q["wires"].append(dict(q["wires"][1],h="12",v=points))
            with self.assertRaises(ValueError):
                r["target"]=subject(q,key_of(q),["10","11"])
                a["feed"]=key_of(replay(q,r))
                total(q,r,a)

    def test_alias_cells(self):
        for k in ("L.N.PE","BV-4x4-RPE25-WC"):
            q,r=route()
            row=q["rows"][0]
            row["traces"][k]=["C1"]
            if k!="L.N.PE":
                row["breaker"]=k
            with self.assertRaises(ValueError):
                subject(q,key_of(q),["10","11"])

    def test_boolean(self):
        q,r,a=full()
        a["devices"]["C"]["entry_mm"]=[1000,False,False]
        with self.assertRaises(ValueError):
            total(q,r,a)

    def test_added_cell(self):
        q,r=route()
        q["rows"][0]["traces"]["BV-4x4-RPE25-WC"]=["DE"]
        with self.assertRaises(ValueError):
            subject(q,key_of(q),["10","11"])

    def test_group_visit(self):
        q,r,a=full()
        q["devices"].append(dict(q["devices"][-1],h="E",p=[2100,0,0]))
        r["target"]=subject(q,key_of(q),["10","11"])
        a["feed"]=key_of(replay(q,r))
        g=bank(2)
        g.update(arrivals=["11"],floor="4")
        for d,h in zip(g["members"],"DE"):
            d.update(h=h,floor="4")
        a["groups"]=[g]
        self.assertEqual(D(total(q,r,a)["pipe_m"]),D("5.2"))
        for k,v in dict(owner="88",dwelling="other",project="other",p=[2100,0,3000],
                            wall="bad",room="outside",power="24V",side="out",direction="back",
                            installation_z=30,stock=["L"]).items():
            y=deepcopy(q)
            y["devices"][-1][k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):
                rc=dict(r,target=subject(y,key_of(y),["10","11"]))
                total(y,rc,dict(a,feed=key_of(replay(y,rc))))
        q["devices"][-1]["p"]=[2000,0,0]
        r["target"]=subject(q,key_of(q),["10","11"])
        a["feed"]=key_of(replay(q,r))
        with self.assertRaises(ValueError):
            total(q,r,a)
        q["devices"][-1]["p"]=[2100,0,0]
        r["target"]=subject(q,key_of(q),["10","11"])
        a["feed"]=key_of(replay(q,r))
        a["groups"].append(g)
        with self.assertRaises(ValueError):
            total(q,r,a)

    def test_same_floor_zone(self):
        q,r,a=full()
        p=a["levels"]["10"]
        p.extend([dict(p[0],at="1/2",top_m="5.9"),dict(p[0],at="2/3")])
        with self.assertRaises(ValueError):
            total(q,r,a)

    def test_explicit_scope(self):
        for k,v in dict(circuit="WL3",project_id="other",revision="stale").items():
            q,r=route()
            q["rows"][0][k]=v
            with self.assertRaises(ValueError):
                subject(q,key_of(q),["10","11"])

    def test_unknown_opening(self):
        for k,v in dict(wall=None,room="unknown",entry_mm=[1,False,None]).items():
            p=dict(place(),**{k:v})
            with self.assertRaises(ValueError):
                vertical(p,key_of(p))

    def test_known_side(self):
        q,r,a=full()
        a["devices"]["B"]["side"]="unknown"
        with self.assertRaises(ValueError):
            total(q,r,a)

    def test_project_voltage(self):
        g=bank()
        g["power"]="220V"
        for d in g["members"]:
            d["power"]=g["power"]
        self.assertEqual(D(group(g,key_of(g))["wall_m"]),D("0.2"))

class WallScreen(unittest.TestCase):
    def test_limits(self):
        from socket_events import screen
        q,_=route()
        for right,n in [(1040,1),(1041,0)]:
            notes=[dict(h=h,wall="x",face="in",direction="up",station_mm=str(v),
                        extent_mm="40",source=S) for h,v in zip("CD",(1000,right))]
            g=screen(q,key_of(q),notes,key_of([key_of(q),notes]))
            self.assertEqual(len(g),n)
            if n:
                self.assertIsNone(g[0]["length_m"])
            notes[0]["face"]="out"
            self.assertEqual(screen(q,key_of(q),notes,key_of([key_of(q),notes])),[])

    def test_terminal_scope(self):
        for k,v in dict(datum="bad",finish_m="109",local="wet",floor_row="5",slab_m="8.8",
                        entry_mm=[1000,0,3000]).items():
            q,r,a=full()
            q["devices"][1][k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):
                r["target"]=subject(q,key_of(q),["10","11"])
                total(q,r,dict(a,feed=key_of(replay(q,r))))

    def test_screen_context(self):
        from socket_events import screen
        q,_=route()
        q["devices"][1]["floor"]="5"
        notes=[dict(h="C",wall="x",face="in",direction="up",station_mm="0",extent_mm="5",source=S)]
        with self.assertRaises(ValueError):
            screen(q,key_of(q),notes,key_of([key_of(q),notes]))

    def test_local_coordinates(self):
        q,r,a=full()
        q["scope"]["origin"]=[20,30]
        for d in q["devices"]:
            d["local"]=[x-y for x,y in zip(d["p"],q["scope"]["origin"])]
        for shift in (0,2):
            q["devices"][0]["local"][0]+=shift
            r["target"]=subject(q,key_of(q),["10","11"])
            a["feed"]=key_of(replay(q,r))
            if shift:
                with self.assertRaises(ValueError):
                    total(q,r,a)
            else:
                self.assertEqual(D(total(q,r,a)["wire_m"]),D("17.22"))
