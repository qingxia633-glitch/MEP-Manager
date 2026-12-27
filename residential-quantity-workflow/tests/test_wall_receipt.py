"""End-to-end controls for installation observations versus reviewed wall receipts."""
from decimal import Decimal as D
import unittest
from test_socket_budget import full, bank, subject, replay, total, key_of, S
from copy import deepcopy
from socket_events import settle


def bind(q,r,a):
    r["target"]=subject(q,key_of(q),["10","11"])
    a["feed"]=key_of(replay(q,r))
    return q,r,a


def adjacent(n=2):
    q,r,a=full()
    g=bank(n)
    g.update(arrivals=["11"],floor="4")
    q["devices"][-1]["station_mm"]="0"
    for i,d in enumerate(g["members"]):
        d.update(h=("D","E","B2")[i],floor="4")
        if i:
            q["devices"].append(dict(q["devices"][-1],h=d["h"],p=[2000+100*i,0,0],
                wall="east",side="in",station_mm=d["station_mm"],height_m="0.3",
                port="bottom",reference="bottom"))
    a["groups"]=[g]
    return bind(q,r,a)


def change(q,r,a,i,**fields):
    q["devices"][i+2].update(fields)
    return bind(q,r,a)


class WallReceipt(unittest.TestCase):
    def test_original_four(self):
        q,r,a=adjacent()
        for x,z in [("100","1.3"),("1100","0.3"),("1100","1.3")]:
            b=deepcopy(a)
            b["groups"][0]["members"][1].update(station_mm=x,bottom_m=z)
            for pin in (key_of(a),key_of(b)):
                with self.subTest(x=x,z=z,pin=pin),self.assertRaises(ValueError):
                    settle(q,key_of(q),["10","11"],r,key_of(r),b,pin)
        result=total(q,r,a)
        self.assertEqual((D(result["pipe_m"]),D(result["wire_m"])),(D("5.2"),D("17.52")))
        for k in ("formal","actual_box","actual_axis","procurement"):
            self.assertIsNone(result[k])

    def test_each_position(self):
        for i in range(3):
            for k,v in dict(station_mm="45",height_m="0.9",bottom_m="0.300000000001",
                    floor="3",floor_row="8",finish_m="9.1",slab_m="8.85",datum="other",
                    port="side",reference="center",installation_z=0,entry_mm=[0,0,5],
                    box="elsewhere",side="out",wall="turn",direction="back",room="kitchen",
                    power="24V",stock=["L"],service="WL3",circuit="WL3",method="WC",
                    prior=["wall"],conflicts=["height"],scope="foreign",dwelling="foreign",
                    owner="99",device="A",revision="R2",parent_path=["B"],
                    kind="switch",discipline="data",openings=["door"]).items():
                with self.subTest(i=i,k=k),self.assertRaises(ValueError):
                    total(*change(*adjacent(3),i,**{k:v}))

    def test_direct_alias(self):
        for k,v in (("bottom_m","1"),("prior",["vertical"]),("box","b1"),("bottom_mm","30")):
            with self.subTest(k=k),self.assertRaises(ValueError):
                total(*change(*adjacent(),-1,**{k:v}))

    def test_decimal_units(self):
        q,r,a=adjacent()
        a["groups"][0]["members"][0]["bottom_m"]="0.30"
        q["devices"][-1].update(station_m="0.10",height_mm="300",bottom_mm="300.0",
                                    bottom_m="0.300",height_m="0.30",finish_m="9.0")
        self.assertEqual(D(total(*bind(q,r,a))["pipe_m"]),D("5.2"))
        for k,v in dict(height_mm="30",station_m="100",height_m="0.300000000001",
                        height_unit="ft",station_unit="m").items():
            with self.subTest(k=k),self.assertRaises(ValueError):
                total(*change(*deepcopy((q,r,a)),1,**{k:v}))

    def test_real_height_difference(self):
        q,r,a=adjacent(3)
        a["groups"][0]["members"][1]["bottom_m"]="1.30"
        t=total(*change(q,r,a,1,height_m="1.3"))
        self.assertEqual(D(t["pipe_m"]),D("7.3"))
        self.assertEqual([D(p["change_m"]) for p in t["wall"][0]["segments"]],[1,-1])
        self.assertEqual(len(t["ports"]),4)

    def test_station_frame(self):
        for sign in (1,-1):
            q,r,a=adjacent(3)
            g=a["groups"][0]
            for i,d in enumerate(g["members"]):
                d["station_mm"]=str(sign*i*100)
                q["devices"][2+i].update(station_mm=d["station_mm"],station_origin="corner",
                    station_direction="east" if sign==1 else "west",spacing_source=S)
            self.assertEqual(D(total(*bind(q,r,a))["pipe_m"]),D("5.3"))
            for k,v in (("station_origin","other"),("station_direction","north"),("spacing_source","1"*64)):
                with self.subTest(k=k),self.assertRaises(ValueError):
                    total(*change(*deepcopy((q,r,a)),1,**{k:v}))

    def test_partial_station(self):
        for missing in ("station_mm","station_origin","station_direction"):
            q,r,a=adjacent()
            for d in q["devices"][2:]:
                d.update(station_origin="A",station_direction="forward")
            del q["devices"][-1][missing]
            with self.subTest(k=missing),self.assertRaises(ValueError):
                total(*bind(q,r,a))

    def test_distinct_inserts(self):
        q,r,a=adjacent(3)
        for i,d in enumerate(q["devices"][2:]):
            d["tag"]="X1"
            d["p"][0]=2000+i*160
        self.assertEqual(D(total(*bind(q,r,a))["pipe_m"]),D("5.3"))

    def test_withdrawals(self):
        for k,v in dict(spacing=None,form="single",openings=["door"],occupied=["wire"],
                         special=["corner"],inventory=None,arrivals=["11","12"]).items():
            q,r,a=adjacent()
            a["groups"][0][k]=v
            with self.subTest(k=k),self.assertRaises(ValueError):
                total(q,r,a)

    def test_reuse_and_order(self):
        for action in ("repeat","reverse","position","use","bundle","reserve","second","turn","prior"):
            q,r,a=adjacent(3)
            g=a["groups"][0]
            m=g["members"]
            if action=="repeat":m[-1]=deepcopy(m[1])
            if action=="reverse":m.reverse()
            if action=="position":m[-1]["station_mm"]="100"
            if action=="use":m[-1]["h"]="C"
            if action=="bundle":m[-1]["bundle"]="another"
            if action=="reserve":g["allowance_m"]="0.6"
            if action=="second":a["groups"].append(deepcopy(g))
            if action=="turn":m[1]["wall"]="back"
            if action=="prior":q["wires"][1]["prior"]=["pipe"]
            with self.subTest(action=action),self.assertRaises(ValueError):
                total(*bind(q,r,a))

    def test_chain_voltage_and_boxes(self):
        for k,v in [("power","220V"),("box","b0"),("conflicts",["unresolved"])]:
            with self.subTest(field=k),self.assertRaises(ValueError):
                total(*change(*adjacent(),-1,**{k:v}))

    def test_lowered_zone(self):
        q,r,a=adjacent()
        p=a["devices"]["D"]
        p.update(local="wet",slab_m="8.65",finish_m="8.75")
        a["levels"]["11"].append(dict(zone="wet",at="1/2",top_m="8.65",source=S))
        t=total(*change(q,r,a,1,local="wet",slab_m="8.650",finish_m="8.750"))
        self.assertEqual(D(t["pipe_m"]),D("5.45"))
        with self.assertRaises(ValueError):
            total(*change(q,r,a,1,local="dry"))

    def test_occupied_inputs(self):
        for typ,m in (("wires",dict(method="CC",interval=["0","1/2"],prior=["pipe"],
                            bulges=[1,0],conflicts=["duplicate"])),("hits",dict(conflicts=["L"])),
                            ("arrows",dict(circuit="WL4")),("devices",dict(bottom_m="1.65",width_m="0.92"))):
            for k,v in m.items():
                q,r,a=full()
                q[typ][0][k]=v
                with self.subTest(t=typ,k=k),self.assertRaises(ValueError):
                    total(*bind(q,r,a))

    def test_bundle_competition(self):
        from test_building_records import example,evaluate
        x=example()
        e=x["review"]["events"]
        cable=dict(e[1],stock="cable",model="YJV",size="4x10",n=1,physical="YJV")
        for alternate in ([e[0],cable],[*e,cable],[cable,*e]):
            x["review"]["events"]=alternate
            with self.assertRaises(ValueError):
                evaluate(x)
        x["routes"][0]["request"]["design"]["wire_count"]=1
        x["review"]["events"]=[e[0],cable]
        self.assertEqual(evaluate(x)["amounts"]["cable/YJV/4x10"],"1")

    def test_independent_gap(self):
        from test_building_records import Building,evaluate
        case=Building()
        case.setUp()
        r=case.add_pair(1250)
        ev=dict(r["events"][1],kind="gap",owner="A+AA",axis="gap:k",physical="gap:k",m="0.25")
        r["events"].append(ev)
        g=dict(id="k",length_m="0.25",material=dict(count=3,model="BV",section_mm2="2.5"),
               review_sha256="b"*64,ends=[dict(route=dict(r["scope"]["identity"],owner="D",handle=h),
               end=e,wcs=[x,0,0])for h,e,x in (("A","end",1000),("AA","start",1250))])
        case.x["gaps"]=[g]
        self.assertEqual(evaluate(case.x)["amounts"]["wire/BV/2.5"],"3.75")
        for k,v in dict(observation={"unique":False},wire_m="3",procurement="1",
                        contract_quantity="8",electrical_connection=True).items():
            q=deepcopy(case.x)
            q["gaps"][0][k]=v
            with self.subTest(field=k),self.assertRaises(ValueError):
                evaluate(q)
        ev["size"]=g["material"]["section_mm2"]="4"
        with self.assertRaises(ValueError):
            evaluate(case.x)

    def test_other_claims(self):
        for source in ("view","scope","other","owner","tag","unbound","attr","given"):
            q,r,a=adjacent()
            o=q["devices"][-1]
            if source=="view":q["prior"]=["E"]
            if source=="scope":q["scope"]["occupied"]=[{"box":"b1"}]
            if source=="other":q["devices"].append(dict(o,h="EEA",p=[2200,0,0],box="b1",prior=["vertical"]))
            if source in ("owner","tag","attr","given"):
                o.update(tag="X1",attributes=[dict(h="DA",owner="E",k="A",v="X1",flags="1")])
                attr=o["attributes"][0]
                if source=="owner":attr["owner"]="C"
                if source=="tag":attr["v"]="X10"
                if source=="attr":attr.update(k="height_m",v="2")
            if source=="unbound":o["spacing_source"]="b"*64
            with self.subTest(field=source):
                if source=="given":
                    self.assertEqual(D(total(*bind(q,r,a))["pipe_m"]),D("5.2"))
                else:
                    with self.assertRaises(ValueError):
                        total(*bind(q,r,a))

    def test_local_path(self):
        q,r,a=full()
        q["scope"]["origin"]=[20,30]
        q["wires"][1]["v"].insert(1,[1500,0,0])
        for w in q["wires"]:
            w["local"]=[[x-y for x,y in zip(p,[20,30])] for p in w["v"]]
        self.assertEqual(D(total(*bind(q,r,a))["pipe_m"]),D("5.1"))
        q["wires"][1]["v"][1][1]=500
        with self.assertRaises(ValueError):
            total(*bind(q,r,a))

    def test_replayed_step(self):
        from test_level_guard import pair,building
        for to,ok in (("7",False),("7.001",False),("7.03",True)):
            qs=list(pair("0.05"))
            q=qs[1]
            q["routes"][0]["request"]["design"]["steps"]=[building.step(["1/2","1/2"],"7.05",to)]
            q["review"]["lines"][0]["steps"]=["c"*64]
            for event in q["review"]["events"][:]:
                name="step:"+"c"*64
                q["review"]["events"].append(dict(event,kind="step",axis=name,physical=name,m=str(D("7.05")-D(to))))
            table=dict(source=S,building="B",project_id="P",datum="project",unit="mm",rows={})
            for item in qs:
                f=item["scope"]["floor"]
                req=item["routes"][0]["request"]
                table["rows"][f]=dict(scope=key_of(item["scope"]),floor=f,storey="L"+f,
                    registration=req["registration"]["proof"],position=item["reference"],
                    design=req["design"]["source"],source=f*64,resolution="1",
                    finish=str(D(item["finish_m"])*1000),top=str(D(req["design"]["top_m"])*1000))
            for order in (qs,qs[::-1]):
                result=building.batch(order,list(map(key_of,order)),schedule=table,schedule_pin=key_of(table))
                with self.subTest(end=to,first=order[0]["scope"]["floor"]):
                    self.assertEqual(result["amounts"] is not None,ok)
                    self.assertEqual(len(result["units"]),2)

    def test_external_leg(self):
        for start in (2100,2500):
            q,r,a=adjacent()
            q["wires"].append(dict(q["wires"][1],h="12",v=[[start,0,0],[3100,0,0]],
                                   occupied=[dict(box="b1",device="E",circuit="WL2")]))
            with self.subTest(start=start),self.assertRaises(ValueError):
                total(*bind(q,r,a))
        q["wires"][-1]["area"]="boundary"
        with self.assertRaises(ValueError):
            total(*bind(q,r,a))
        q["wires"][-1]["occupied"]=[dict(box="elsewhere",device="99")]
        self.assertEqual(D(total(*bind(q,r,a))["pipe_m"]),D("5.2"))
        q["wires"][-1]["v"][0][0]=2100
        with self.assertRaises(ValueError):
            total(*bind(q,r,a))

    def test_mixed_scope(self):
        for k,v in dict(project_id="p2",parent_path=["DA"],dwg_sha256=S,
                         floor_row="9",slab_m="6.8").items():
            q,r,a=adjacent()
            q["scope"][k]=v
            with self.subTest(scope=k),self.assertRaises(ValueError):
                total(*bind(q,r,a))

    def test_native_straight(self):
        for values in ([0,0],[0.0,0.0],[0,0.001],[0,False],[None,0]):
            q,r,a=full()
            q["wires"][1]["bulges"]=values
            with self.subTest(bulges=values):
                if all(type(v) in (float,int) and v==0 for v in values):
                    self.assertEqual(D(total(*bind(q,r,a))["pipe_m"]),D("5.1"))
                else:
                    with self.assertRaises(ValueError):
                        total(*bind(q,r,a))

    def test_vertical_bundle(self):
        from test_building_records import example,evaluate
        x=example()
        e=x["review"]["events"]
        x["routes"][0]["request"]["design"].update(wire_count=1,
            vertical=dict(end=1,device="F",to_m="5",source="a"*64))
        x["review"]["lines"][0]["vertical"]="F"
        e[1]["n"]=1
        e.extend([dict(v,kind="drop",axis="drop:F",physical="drop:F",m="2") for v in e])
        self.assertEqual(evaluate(x)["amounts"]["wire/BV/2.5"],"3")
        e.append(dict(e[-1],stock="cable",model="YJV",size="4x10",physical="YJV"))
        with self.assertRaises(ValueError):
            evaluate(x)

    def test_unrelated_device(self):
        for i in (-2,0,1):
            for tag in ("数据插座","电视插座","照明配电箱" if i>=0 else "X1"):
                q,r,a=adjacent()
                obj=q["devices"][2+i]
                obj.update(tag=tag,attributes=[dict(k="A",v=tag,h="DE",owner=obj["h"],flags="1")])
                with self.subTest(index=i,tag=tag),self.assertRaises(ValueError):
                    total(*bind(q,r,a))
