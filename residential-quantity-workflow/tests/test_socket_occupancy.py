"""Public settlement controls for unselected installations. Synthetic pinned views only."""
from copy import deepcopy
from decimal import Decimal as D
from random import Random
import unittest

from test_wall_receipt import adjacent, bind, key_of, total
from test_socket_budget import full
from socket_events import settle


def extra(q, area="boundary", **fields):
    item = dict(q["devices"][-1], h="EEA", p=[2400,0,0], area=area, box="b1",
                dwelling="west-unit", floor="4", service="WL2")
    item.update(fields)
    q["devices"].append(item)
    return item


def outside(q, **fields):
    item = dict(q["wires"][-1], h="12", area="east", v=[[3200,0,0],[3500,0,0]])
    item.update(fields)
    q["wires"].append(item)
    return item


class Occupancy(unittest.TestCase):
    def blocked(self,q,r,a):
        # Ensure the freshly bound feed actually reached the settlement boundary.
        bind(q,r,a)
        with self.assertRaises(ValueError):
            total(q,r,a)

    def accepted(self,q,r,a,pipe="5.2"):
        t = total(*bind(q,r,a))
        self.assertEqual((D(t["pipe_m"]),D(t["wire_m"])),(D(pipe),3*D(pipe)+D("1.92")))
        self.assertEqual(len(t["reserve"]),3)
        for k in ("formal","actual_axis","procurement","actual_box"):
            self.assertIsNone(t[k])

    def test_classification_is_not_ownership(self):
        for area in ("west","boundary","east","128","96","joint","platform","public","unknown"):
            with self.subTest(area=area):
                q,r,a=adjacent()
                extra(q,area)
                self.blocked(q,r,a)

    def test_reissued_placement_does_not_erase_prior(self):
        for area in ("boundary","east"):
            q,r,a=adjacent()
            e=q["devices"][-1]
            e.update(box="b1",dwelling="west-unit",floor="4",circuit="WL2",
                     service="WL2",room="test",scope="west-unit",direction="normal")
            extra(q,area,prior=["vertical"])
            del q["devices"][2]["station_mm"],e["station_mm"],e["height_m"]
            for x,z in (("100","0.3"),("100","1.3"),("1100","0.3"),("1100","1.3")):
                with self.subTest(area=area,x=x,z=z):
                    a["groups"][0]["members"][1].update(station_mm=x,bottom_m=z)
                    self.blocked(q,r,a)

    def test_foreign_labels_not_evidence(self):
        for attrs in (dict(dwelling="east-unit"),dict(floor="5"),dict(floor="9",floor_row="8"),
                      dict(scope="other",dwelling="east-unit",layout="east"),
                      dict(parent_path=["C9"]),dict(frame="F0"),dict(circuit="WL7"),
                      dict(service="data",power="24V"),dict(kind="panel"),dict(service="fire")):
            q,r,a=adjacent()
            extra(q,"east",**attrs)
            with self.subTest(fields=attrs):
                self.blocked(q,r,a)

    def test_absent_ownership_does_not_clear_box(self):
        for field in ("floor","dwelling","service"):
            q,r,a=adjacent()
            del extra(q)[field]
            self.blocked(q,r,a)

    def test_missing_or_empty_area(self):
        for area in (""," ",None):
            q,r,a=adjacent()
            e=extra(q,area)
            if area is None:
                del e["area"]
            with self.assertRaises(ValueError):
                total(q,r,a)

    def test_every_box_including_chain(self):
        for i in range(5):
            q,r,a=adjacent(3)
            box="b"+str(i-2) if i>=2 else "chain"+str(i)
            q["devices"][i]["box"]=box
            extra(q,box=box)
            with self.subTest(i=i):
                self.blocked(q,r,a)

    def test_ungrouped_device_and_panel(self):
        for i in (0,1,2):
            q,r,a=full()
            q["devices"][i]["box"]="b1"
            extra(q,"east")
            self.blocked(q,r,a)

    def test_unselected_claims(self):
        for name in ("prior","conflicts","occupied"):
            for claim in (dict(box="b0"),dict(device="E"),dict(device="00e"),dict(device="B")):
                for via in ("wire","device"):
                    q,r,a=adjacent()
                    item=outside(q) if via=="wire" else extra(q,box="other")
                    item[name]=[claim]
                    with self.subTest(name=name,via=via,claim=claim):
                        self.blocked(q,r,a)

    def test_explicit_aliases(self):
        for via in ("device","wire"):
            for ref in (dict(device="00d"),dict(device="E"),dict(box="b1")):
                q,r,a=adjacent()
                item=outside(q) if via=="wire" else extra(q,box="other")
                item.update(ref)
                self.blocked(q,r,a)

    def test_anonymous_competing_claim(self):
        for claim in (None,{},{"device":None},{"box":""},{"unrelated":True}):
            q,r,a=adjacent()
            outside(q,occupied=[claim])
            self.blocked(q,r,a)

    def test_coincident_copy_in_chain_without_group(self):
        q,r,a=full()
        extra(q,p=[1000,0,0])
        self.blocked(q,r,a)

    def test_distinct_boxes_and_shared_definition(self):
        for area in ("west","east","boundary"):
            q,r,a=adjacent()
            extra(q,area,box="b2",station_mm="400")
            outside(q,prior=[dict(device="EEA",box="b2")])
            self.accepted(q,r,a)

    def test_independently_bound_views_reuse_local_ids(self):
        for dwelling,floor,layout,parent,sign in (("west-unit","4","west",[],1),
                ("east-unit","4","east",["A5"],-1),("west-up","5","west",["A6"],1)):
            q,r,a=adjacent()
            q["scope"].update(dwelling=dwelling,layout=layout,floor=floor,parent=parent)
            q["rows"][0]["layout"]=layout
            for d in q["devices"]+q["wires"]:
                d.update(area=layout,dwelling=dwelling,floor=floor,parent_path=parent)
            if sign<0:
                for d in q["devices"]:d["p"][0]*=-1
                for d in q["wires"]:
                    for p in d["v"]:p[0]*=-1
                for h in q["hits"]:h["at"]=deepcopy(next(w for w in q["wires"] if w["h"]==h["edge"])["v"][-h["end"]])
                q["arrows"][0]["tip"][0]*=-1
            delta=D(3) if floor=="5" else D(0)
            for item in a["devices"].values():
                item.update(floor=floor,floor_row=floor,finish_m=str(9+delta),slab_m=str(D("8.9")+delta))
                item["entry_mm"][0]*=sign
                item["sources"]["finish"]=key_of([parent,floor])
            for zone in a["levels"].values():zone[0].update(top_m=str(D("8.9")+delta),source=key_of(floor))
            g=a["groups"][0]
            for v in [g]+g["members"]:v.update(scope=dwelling,floor=floor)
            self.accepted(q,r,a)

    def test_order_and_repeated_query(self):
        for seed in range(4):
            q,r,a=adjacent()
            extra(q,box="remote")
            for k in ("wires","devices","hits"):Random(seed).shuffle(q[k])
            self.accepted(q,r,a)
            self.accepted(q,r,a)
            next(d for d in q["devices"] if d["h"]=="EEA")["box"]="b1"
            self.blocked(q,r,a)

    def test_ordered_iterables(self):
        q,r,a=adjacent()
        def run(chain):
            return settle(q,key_of(q),chain,r,key_of(r),a,key_of(a))
        for wrap in (list,tuple,iter,lambda it:(x for x in it)):
            self.assertEqual(run(wrap(["10","11"])),total(q,r,a))
            with self.assertRaises(ValueError):run(wrap(["11","10"]))
        with self.assertRaises(ValueError):run({"10","11"})
        g=iter(["10","11"])
        run(g)
        with self.assertRaises(ValueError):run(g)

    def test_disjoint_occupancy_does_not_approve_a_repeat(self):
        for kind in ("vertical","horizontal","reserve"):
            q,r,a=adjacent()
            extra(q,box="b2")
            a["prior"]=[kind]
            self.blocked(q,r,a)

    def test_allocation_on_other_observation(self):
        for name in ("prior","occupied","conflicts"):
            for table in ("hits","arrows","rows"):
                q,r,a=adjacent()
                outside(q)
                extra(q,"east",p=[3200,0,0],box="other")
                obj=dict(hits=dict(edge="12",end=0,device="EEA",path=["EEA","F","EE"],at=[3200,0,0],error=0),
                         arrows=dict(h="A2",label="WL3",tip=[3200,0,0]),
                         rows=dict(q["rows"][0],h="A3",label="WL3"))[table]
                q[table].append(obj)
                self.accepted(q,r,a)
                obj[name]=[dict(device="E",box="b1")]
                with self.subTest(table=table,flag=name):
                    self.blocked(q,r,a)

    def test_disguised_off_chain_debit(self):
        for claim in (dict(bundle="10"),dict(route="10",panel="B"),dict(pipe_id="10"),
                      dict(kind="reserve",cores=["L"]),dict(occupied=[dict(box="b1")])):
            q,r,a=adjacent()
            outside(q,prior=[dict(claim,box="other")])
            with self.subTest(claim=claim):
                self.blocked(q,r,a)

    def test_hidden_insertion_identity(self):
        for obj in (dict(transform=dict(handle="E",insertion=[2100,0,0])),
                    dict(attributes=[dict(h="DB",owner="E",k="A",v="X10",flags="1")]),
                    dict(attributes=[dict(h="00e",owner="EEA",k="A",v="X10",flags="1")])):
            q,r,a=adjacent()
            extra(q,box="other",**obj)
            self.blocked(q,r,a)

    def test_relabelled_assembly_station(self):
        q,r,a=adjacent()
        for d in q["devices"][2:]:
            d.update(station_origin="A",station_direction="forward",spacing_source=a["groups"][0]["spacing"])
        e=extra(q,"east",box="other",station_mm="400")
        self.accepted(q,r,a)
        e["station_mm"]="100.00"
        self.blocked(q,r,a)

    def test_removed_contact_at_shared_node(self):
        q,r,a=adjacent()
        q["hits"]=[h for h in q["hits"] if h["device"]!="C"]
        del a["devices"]["C"]
        q["devices"][1]["prior"]=[dict(device="C",box="b2")]
        self.blocked(q,r,a)

    def test_ambiguous_target_labels(self):
        for value in ("unknown","joint","boundary","public","platform"):
            q,r,a=adjacent()
            q["scope"]["layout"]=q["rows"][0]["layout"]=value
            for d in q["devices"]+q["wires"]:d["area"]=value
            with self.subTest(label=value),self.assertRaises(ValueError):
                total(*bind(q,r,a))

    def test_competing_panel_pointer(self):
        for area in ("west","boundary","east","unknown"):
            q,r,a=adjacent()
            outside(q,area=area,dwelling="west-unit",floor="4",circuit="WL2")
            q["arrows"].append(dict(h="A2",label="WL2",tip=[3200,0,0]))
            with self.subTest(area=area),self.assertRaises(ValueError):
                total(*bind(q,r,a))

    def test_explicit_resident_removed_from_schedule(self):
        from test_equipment_schedule import sample,inventory
        for area in ("east","unknown","public"):
            q=sample()
            v=q["views"][0]
            v["scope"]["dwelling"]="A"
            v["devices"][1].update(area=area,dwelling="A",floor="4",box="BOX")
            del q["cards"][1]
            with self.subTest(area=area),self.assertRaises(ValueError):
                inventory(q,key_of(q))

    def test_one_vertical_not_two_bundles(self):
        from test_building_records import example,evaluate
        for kind,interval in (("box",["0","1"]),("drop",["1/2","1"])):
            x=example()
            e=x["review"]["events"]
            x["routes"][0]["request"]["design"].update(wire_count=1,
                vertical=dict(end=1,device="F",to_m="5",source="a"*64))
            x["review"]["lines"][0]["vertical"]="F"
            e[1]["n"]=1
            e.extend([dict(v,kind="drop",axis="drop:F",physical="drop:F",m="2") for v in e])
            self.assertEqual(evaluate(x)["amounts"]["wire/BV/2.5"],"3")
            if kind=="drop":e[-1]["interval"]=["0","1/2"]
            e.append(dict(e[-1],stock="cable",model="YJV",size="4x10",physical="YJV",
                          kind=kind,axis=kind+":F",interval=interval))
            with self.subTest(kind=kind),self.assertRaises(ValueError):
                evaluate(x)

    def test_unresolved_storey_is_not_an_independent_floor(self):
        from test_level_guard import pair,building
        units=list(pair("0.05"))
        table=dict(source="7"*64,building="B",project_id="P",datum="project",unit="mm",rows={})
        for q in units:
            floor=q["scope"]["floor"]
            req=q["routes"][0]["request"]
            table["rows"][floor]=dict(scope=key_of(q["scope"]),floor=floor,storey="L"+floor,
                registration=req["registration"]["proof"],position=q["reference"],
                design=req["design"]["source"],source=floor*64,resolution="1",
                finish=str(D(q["finish_m"])*1000),top=str(D(req["design"]["top_m"])*1000))

        def check():
            return building.batch(units,list(map(key_of,units)),schedule=table,schedule_pin=key_of(table))

        self.assertEqual(check()["amounts"]["pipe/PC/20"],"2")
        table["rows"]["4"]["storey"]="unknown"
        with self.assertRaises(ValueError):check()

    def test_nested_service_vs_relabel(self):
        for tag in (None,"X1"):
            q,r,a=adjacent()
            obj=q["devices"][-1]
            if tag:obj["tag"]=tag
            obj["nested"]=[["AA","DA",[
                dict(h="CA",k="A",v="空调插座",flags="1"),
                dict(h="CB",k="$TEXT$",v="CT",flags="0")]]]
            self.blocked(q,r,a)
        obj["nested"]=[["AA","DA",[dict(h="CA",k="A",v="带保护接点暗装插座",flags="9")]]]
        self.accepted(q,r,a)

    def test_extra_opening_cannot_reclaim_served_box(self):
        q,r,a=adjacent()
        extra(q,box="other",openings=[dict(box="b1",device="E")])
        self.blocked(q,r,a)

    def test_wire_and_cable_same_terminal_in_two_views(self):
        from test_guard129 import building,variation
        x=building.example()
        y=variation(x,dwelling="east")
        z=y["routes"][0]["request"]
        z["native"]["h"]=z["design"]["route"]=y["review"]["lines"][0]["owner"]="AB"
        z["native"]["v"]=[[1000,1000,0],[1000,0,0]]
        z["design"]["xy_mm"]=[[1000,1000],[1000,0]]
        for e in y["review"]["events"]:
            e["owner"]="AB"
            e["physical"]=e["axis"]="horizontal:AB"
        for item in (x,y):
            v=item["review"]
            v["lines"][0]["vertical"]="F"
            item["routes"][0]["request"]["design"].update(wire_count=1,
                vertical=dict(end=1,device="F",to_m="5",source="a"*64))
            e=v["events"][1]
            e["n"]=1
            if item is y:e.update(stock="cable",model="YJV",size="4x10")
            v["events"].append(dict(e,kind="drop",axis="drop:F",physical="drop:F",m="2"))
            self.assertIsNotNone(building.evaluate(item)["amounts"])
        for order in ((x,y),(y,x)):
            with self.assertRaises(ValueError):building.evaluate(*order)
        x["review"]["events"][-1].update(stock="pipe",model="PC",size="20")
        with self.assertRaises(ValueError):building.evaluate(x,y)

    def test_panel_contact_distinct_from_allocation(self):
        for label in ("WL1","WL3","WL2"):
            q,r,a=adjacent()
            w=outside(q,area="boundary",circuit=label,v=[[0,100,0],[0,1000,0]])
            q["arrows"].append(dict(h="A2",label=label,tip=[0,500,0]))
            q["hits"].append(dict(edge="12",end=0,device="B",path=["B","F","EF"],
                                  at=w["v"][0],error=0))
            if label=="WL2":
                with self.assertRaises(ValueError):total(*bind(q,r,a))
            else:
                self.accepted(q,r,a)
                q["hits"][-1]["occupied"]=[dict(device="B")]
                self.blocked(q,r,a)

    def test_foreign_transform_is_not_local_ownership(self):
        q,r,a=adjacent()
        e=extra(q,"east",box="b3",dwelling="east-unit",station_mm="450")
        e["transform"]=dict(handle=e["h"],definition=e["definition"],insertion=e["p"],
                            scale=[1,1,1],normal=[0,0,1],base=[0,0,0],rotation=0)
        self.accepted(q,r,a)
        e["box"]="b1"
        self.blocked(q,r,a)

    def test_other_pointer_scope_chain(self):
        for field in ("arrow","line","hit","device"):
            q,r,a=adjacent()
            w=outside(q,circuit="WL2")
            d=extra(q,box="b3",dwelling="east-unit",p=[3200,0,0])
            h=dict(edge="12",end=0,device="EEA",path=["EEA","F","EF"],at=d["p"],error=0)
            mark=dict(h="A2",label="WL2",tip=[3200,0,0])
            q["arrows"].append(mark)
            q["hits"].append(h)
            self.accepted(q,r,a)
            if field=="line":w.update(panel_ref="00b")
            else:dict(arrow=mark,hit=h,device=d)[field].update(dwelling="west-unit")
            with self.subTest(field=field),self.assertRaises(ValueError):
                total(*bind(q,r,a))

    def test_second_panel_feed_without_pointer(self):
        for field in ("circuit","service"):
            for arrow in (False,True):
                q,r,a=adjacent()
                w=outside(q,area="boundary",v=[[0,100,0],[0,1000,0]])
                q["hits"].append(dict(edge="12",end=0,device="B",path=["B","F","EF"],
                                      at=w["v"][0],error=0))
                if arrow:q["arrows"].append(dict(h="A2",label="WL1",tip=[0,500,0]))
                self.accepted(q,r,a)
                w[field]="WL2"
                with self.subTest(field=field,arrow=arrow):
                    self.blocked(q,r,a)

    def test_shared_nested_owner_not_new_occupancy(self):
        for edits in (dict(owner="E"),dict(h="E"),dict(occupied=[dict(box="b1")]),
                      dict(h="AA"),dict(flags="1")):
            q,r,a=adjacent()
            attr=dict(h="CA",k="A",v="带保护接点暗装插座",flags="9")
            for o in q["devices"][-2:]:
                o.update(tag="X1",nested=[["AA","DA",[dict(attr)]]])
            self.accepted(q,r,a)
            for o in q["devices"][-2:]:
                o["nested"][0][2][0].update(edits)
            with self.subTest(edits=edits):
                self.blocked(q,r,a)
