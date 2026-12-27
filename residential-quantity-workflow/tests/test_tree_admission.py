"""Re-sign every attack and exercise public service boundaries."""
from copy import deepcopy
from decimal import Decimal as D
import unittest

from test_socket_tree import scheme, wall, call, bind, batch, key_of, S
from tree_space import store, recover


def revised(t):
    u=deepcopy(t)
    u["view"]["scope"].update(revision="rev2",snapshot="9"*64)
    return bind(u)


class Admission(unittest.TestCase):
    def reject(self,t):
        with self.assertRaises(ValueError):
            call(t)

    def test_other_service(self):
        for k,v in (("service","WL4"),("stock",["YJV","4","3","SC20"]),("circuit","WL3")):
            t=scheme()
            t["view"]["devices"][2][k]=v
            self.reject(t)

    def test_hidden_competition(self):
        t=scheme()
        t["view"]["wires"][2]["xd"]={"1001":["linenum","ltype"],"1000":["WP1","YJV"]}
        self.reject(t)

    def test_missing_no_misleading_claim(self):
        t=scheme()
        t["plan"]["devices"]["D"]["height_m"]=None
        t["view"]["devices"][1]["occupied"]=[{"box":"boxC"}]
        self.reject(t)

    def test_detached_polyline_tee(self):
        t=scheme()
        t["view"]["wires"][2]["v"].insert(1,[2000,0,0])
        # touch D in the middle of a leg, no D port on that leg
        t["view"]["wires"][2]["v"].insert(1,[1800,350,0])
        self.reject(t)

    def test_cannot_turn_revision_into_dwelling(self):
        t=scheme()
        u=revised(t)
        u["view"]["scope"]["dwelling"]="west-up"
        data=[t,bind(u)]
        with self.assertRaises(ValueError):
            batch(data,key_of(data))

    def test_valid_different_buildings(self):
        t=scheme()
        u=deepcopy(t)
        u["view"]["scope"]["building"]="B2"
        data=[t,bind(u)]
        self.assertEqual(len(batch(data,key_of(data))["circuits"]),2)

    def test_wall_device_lens(self):
        q=[wall()]
        self.assertEqual([x["kind"] for x in batch(q,key_of(q),device="AA")["selected"]],["wall"])

    def test_device_lens(self):
        q=[scheme()]
        self.assertEqual(sorted(x["kind"] for x in batch(q,key_of(q),device="C")["selected"]),
                         ["down","down","horizontal","horizontal","horizontal","up"])

    def test_mid_arrival(self):
        t=wall()
        p,q=t["plan"],t["view"]
        q["devices"][-1]["p"]=[1000,150,0]
        q["devices"].pop(3)
        q["wires"].pop()
        q["hits"]=q["hits"][:-2]
        t["paths"].pop()
        for tab in ("devices","ports"):
            del p[tab]["E"]
        for tab in ("stock","levels"):
            del p[tab]["12"]
        p["ports"]["C"]["edges"].remove("12")
        g=p["groups"][0]
        g.update(arrivals=["10"],departures=["11"],inventory=key_of(q))
        g["members"][0].update(h="C",box="boxC")
        p["pitch"]["extents"]={"C":"160","AA":"160"}
        g["spacing"]=key_of(p["pitch"])
        self.assertEqual(D(call(t)["pipe_m"]),D("5.2"))
        g["inventory"]=S
        self.reject(t)

    def test_wrong_group_dimension(self):
        t=wall()
        g=t["plan"]["groups"][0]
        g.update(inventory=S,spacing=S,reason="dimension")
        t["plan"]["pitch"]=None
        self.reject(t)

    def test_recover_vertical(self):
        t=scheme()
        t["plan"]["levels"]["11"].extend([
            dict(zone="sunken",at="1/2",top_m="8.85",source=S),
            dict(zone="dry",at="3/4",top_m="8.9",source=S)])
        req=dict(request=t,kind="tree",transform=[0,1,-1,0,0,0],source=S,unit="m")
        a=store(req,key_of(req))
        v=a["vertical"]
        self.assertEqual(len(v),8)
        self.assertTrue(all(r["kind"]!="reserve" for r in v))
        i=next(r for r in v if r["kind"]=="level")
        self.assertEqual(list(map(D,i["xy"])),[0,D("-1.5")])
        self.assertEqual([D(i[k]) for k in ("from_m","to_m")],[D("8.9"),D("8.85")])
        self.assertEqual(recover(req,key_of(req),a),a)
        i["xy"][0]="1"
        with self.assertRaises(ValueError):
            recover(req,key_of(req),a)

    def test_orphan_circuit(self):
        for tag in ("circuit","service"):
            t=scheme()
            q=t["view"]
            q["wires"].append(dict(q["wires"][0],h="13",v=[[5500,0,0],[6500,0,0]],
                                   dwelling=q["scope"]["dwelling"],**{tag:"WL2"}))
            self.reject(t)

    def test_reused_receipt_port(self):
        t=scheme()
        t["view"]["devices"][2]["attributes"]=[dict(h="EE",k="REMARK",v="")]
        self.reject(t)

    def test_missing_versus_wrong_installation(self):
        t=scheme()
        t["plan"]["devices"]["D"]["height_m"]=None
        t["view"]["devices"][1]["wall"]="other"
        self.reject(t)

    def test_wrong_plan_extent(self):
        t=scheme()
        t["view"]["scope"]["boundary"]=[[0,0,0],[0,500,0],[500,500,0],[500,0,0]]
        self.reject(t)

    def test_unknown_group_receipt(self):
        t=wall()
        t["plan"]["devices"]["E"]["height_m"]=None
        t["plan"]["groups"][0]["members"][1]["side"]="out"
        self.reject(t)

    def test_closed_detour(self):
        t=scheme()
        t["view"]["wires"][1]["v"][1:1]=[[1400,0,0],[1700,400,0],[1400,400,0],[1400,0,0]]
        self.reject(t)

    def test_outside_duplicate_occupancy(self):
        t=scheme()
        q=t["view"]
        q["wires"].append(dict(q["wires"][0],h="13",v=[[5500,0,0],[6500,0,0]],conduit="p010"))
        self.reject(t)

    def test_owner_role(self):
        t=scheme()
        t["view"]["hits"][0]["path"][-1]="2"
        self.reject(t)

    def test_owner_attribute(self):
        t=scheme()
        t["view"]["devices"][3]["attributes"]=[dict(h="2",k="REMARK",v="",flags="1",owner="E")]
        self.reject(t)

    def test_wrong_contact_study(self):
        from tree_projection import observe
        for table,patch in [("hits",{"project_id":"DemoB"}),("devices",{"owner":"90"}),
                            ("wires",{"area":"other"})]:
            t=scheme()
            q=t["view"]
            q[table][1].update(patch)
            with self.assertRaises(ValueError):
                observe(q,key_of(q),["10","11","12"])

    def study(self):
        t=scheme()
        v=t["view"]
        end=lambda h:dict(device=h,role="five",height_m="0.3",finish_m="9",slab_m="8.9",source=S)
        group=dict(name="floor",layout="west",edges=["11"],ends={"11":[end("D"),end("C")]},source=S)
        for d in v["devices"][1:]:
            d["tag"]="X1"
        return dict(view=v,pin=key_of(v),group=group,floor=dict(floor="4",finish_m="9",slab_m="8.9",source=S),
                    panel=None,five=["单相五孔暗装插座","250V 10A","底边距地0.3m安装"],ct=None,weak={},source=S)

    def test_missing_study_floor(self):
        from tree_projection import study
        r=self.study()
        self.assertEqual(D(study(r,key_of(r))["known_vertical_m"]),D("0.8"))
        for e in r["group"]["ends"]["11"]+[r["floor"]]:
            e["slab_m"]=None
        with self.assertRaises(ValueError):
            study(r,key_of(r))

    def test_study_contrary_bottom(self):
        from tree_projection import study
        r=self.study()
        r["view"]["devices"][1]["bottom_m"]="1.3"
        r["pin"]=key_of(r["view"])
        with self.assertRaises(ValueError):
            study(r,key_of(r))

    def test_room_and_device(self):
        t=scheme()
        t["plan"]["devices"]["C"]["room"]="living"
        self.assertFalse(batch([t],key_of([t]),device="B",room="living")["selected"])

    def test_missing_height_with_prior(self):
        for k in ("prior","conflicts","occupied","openings"):
            t=scheme()
            t["plan"]["devices"]["C"]["height_m"]=None
            t["view"]["devices"][1][k]=[dict(device="C")]
            self.reject(t)

    def test_missing_local_receipt(self):
        t=scheme()
        t["plan"]["devices"]["C"].update(height_m=None,conflicts=["other method"])
        self.reject(t)

    def test_reversed_platform(self):
        t=scheme()
        for d in t["plan"]["devices"].values():
            d.update(finish_m="8.8")
        self.reject(t)

    def test_assembly_overlap(self):
        t=wall()
        q=t["view"]
        q["devices"][-1]["p"]=[1850,0,0]
        t["plan"]["groups"][0]["inventory"]=key_of(q)
        self.reject(t)

    def residence(self,t,num):
        s=t["view"]["scope"]
        s["residence"]=dict(role="private_dwelling",status="reviewed",unit=num,source=S,
                            location=key_of([s,s["dwelling"],num]))
        return bind(t)

    def test_origin_collision(self):
        a=self.residence(scheme(),"1")
        t=scheme()
        q,p=t["view"],t["plan"]
        q["devices"][0]["h"]=q["hits"][0]["device"]=q["hits"][0]["path"][0]="B1"
        q["scope"]["panel_ref"]=p["allowance"]["panel"]="B1"
        for k in ("devices","ports"):
            p[k]["B1"]=p[k].pop("B")
        p["devices"]["B1"]["device"]="B1"
        data=[a,self.residence(t,"2")]
        with self.assertRaises(ValueError):
            batch(data,key_of(data))

    def test_origin_parent(self):
        a=self.residence(scheme(),"1")
        t=scheme()
        t["view"]["scope"]["parent"]=["FF"]
        data=[a,self.residence(t,"2")]
        self.assertEqual(len(batch(data,key_of(data))["circuits"]),2)

    def test_revision_alias(self):
        a=scheme()
        data=[a,self.residence(revised(a),"1")]
        with self.assertRaises(ValueError):
            batch(data,key_of(data))

    def test_pitch_scope(self):
        for size in ("100000","0.1","101"):
            t=wall()
            p=t["plan"]
            p["pitch"]["mm"]=p["groups"][0]["members"][1]["station_mm"]=size
            p["groups"][0]["spacing"]=key_of(p["pitch"])
            self.reject(t)

    def test_pitch_station_only(self):
        t=wall()
        t["plan"]["groups"][0]["members"][1]["station_mm"]="101"
        self.reject(t)

    def test_material_count_override(self):
        for k,v in [("pipe","PC25"),("wire",["BV","2.5",3]),("wire",["BV","4",2])]:
            t=scheme()
            t["plan"]["stock"]["11"][k]=v
            self.reject(t)

    def test_wrong_dwelling_study(self):
        from tree_projection import study
        for k,v in [("dwelling","joint"),("floor","unknown")]:
            r=self.study()
            r["view"]["scope"][k]=v
            if k=="floor":
                r["floor"][k]=v
            r["pin"]=key_of(r["view"])
            with self.assertRaises(ValueError):
                study(r,key_of(r))

    def test_study_panel(self):
        from tree_projection import study
        r=self.study()
        r["group"]["edges"]=["10"]
        pair=r["group"]["ends"].pop("11")
        pair[0].update(device="B",role="panel",height_m="1.8")
        r["group"]["ends"]["10"]=pair
        r["panel"]=dict(profile="AB",note="嵌墙暗装，底边距地1.8m 参考尺寸（宽x高x厚）:420x220x50（mm）",
                        source=S,row=r["view"]["rows"][0])
        self.assertEqual(D(study(r,key_of(r))["if_one_reserve_m"]),D("0.64"))
        for k,v in [("width_mm","500"),("box_height_mm","500"),("port","top")]:
            t=deepcopy(r)
            t["view"]["devices"][0][k]=v
            t["pin"]=key_of(t["view"])
            with self.assertRaises(ValueError):
                study(t,key_of(t))

    def test_detached_device(self):
        for circuit in ("WL3","WL2"):
            t=scheme()
            q=t["view"]
            q["devices"].append(dict(q["devices"][1],h="DA",p=[5700,0,0],circuit=circuit))
            if circuit=="WL3":
                self.assertEqual(call(t)["status"],"conditional")
            else:
                self.reject(t)

    def test_independent_wall_preserved(self):
        t=wall()
        t["plan"]["devices"]["E"]["height_m"]=None
        y=call(t)
        self.assertIsNone(y["wire_m"])
        self.assertEqual([D(e["wire_m"]) for e in y["events"] if e["kind"]=="wall"],[D("0.30")])
        t["plan"]["groups"][0]["arrivals"]=["12"]
        self.reject(t)

    def test_unknown_panel_height(self):
        for item,key,val in [("view","port","top"),("plan","sources",{})]:
            t=scheme()
            t["plan"]["devices"]["B"]["height_m"]=None
            t[item]["devices"]["B" if item=="plan" else 0][key]=val
            self.reject(t)

    def test_unknown_not_event(self):
        t=scheme()
        t["plan"]["devices"]["E"]["height_m"]=None
        y=call(t)
        self.assertFalse([e for e in y["events"] if e["ref"]=="E"])
        self.assertIn("missing height E",{x["reason"] for x in y["holds"]})

    def test_ambiguous_service_alias(self):
        for k,v in (("scope","west-unit"),("panel_ref","0B"),("panel_ref","b")):
            for which in ("devices","wires"):
                t=scheme()
                q=t["view"]
                other=dict(q[which][1],h="DA",area="boundary",circuit="WL2",**{k:v})
                if which=="devices":
                    other.update(p=[5700,0,0])
                else:
                    other.update(v=[[5500,0,0],[6500,0,0]])
                q[which].append(other)
                self.reject(t)

    def test_configurable_pitch(self):
        from socket_tree import query
        t=wall()
        p=t["plan"]
        p["pitch"]["mm"]=p["groups"][0]["members"][1]["station_mm"]="90"
        p["groups"][0]["spacing"]=key_of(p["pitch"])
        self.reject(t)
        self.assertEqual(D(query(t,key_of(t),project_pitch_mm="90")["pipe_m"]),D("6.99"))
        e=dict(kind="tree",request=t,transform=[1,0,0,1,0,0],source=S,unit="mm")
        v=store(e,key_of(e),project_pitch_mm="90")
        self.assertEqual(recover(e,key_of(e),v,project_pitch_mm="90"),v)
        with self.assertRaises(ValueError):
            recover(e,key_of(e),v)

    def test_batch_multi_material(self):
        t=scheme()
        self.assertEqual(len(batch([t],key_of([t]),spec="RPE25")["selected"]),9)
        self.assertEqual(len(batch([t],key_of([t]),spec="BV-3x4")["selected"]),12)
        self.assertFalse(batch([t],key_of([t]),material="wire",spec="RPE25")["selected"])

    def test_study_negative_floor_cover(self):
        from tree_projection import study
        r=self.study()
        for item in [r["floor"],*r["group"]["ends"]["11"]]:
            item["slab_m"]="9.2"
        with self.assertRaises(ValueError):
            study(r,key_of(r))
