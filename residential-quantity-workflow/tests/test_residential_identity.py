"""Synthetic public replays. Every changed placement and source is re-pinned."""
import sys
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_level_guard import pair, building, key_of, position, variation
from test_wall_receipt import adjacent, bind, total
from test_equipment_schedule import inventory, sample
from socket_events import group, vertical
from test_socket_budget import bank, place


def levels():
    units = list(pair("0.05"))
    t = dict(source="7"*64, building="B", project_id="P", datum="project", unit="mm", rows={})
    for u in units:
        f = u["scope"]["floor"]
        req = u["routes"][0]["request"]
        t["rows"][f] = dict(scope=key_of(u["scope"]), floor=f, storey="L"+f,
            registration=req["registration"]["proof"], position=u["reference"],
            design=req["design"]["source"], source=f*64, resolution="1",
            finish=str(Decimal(u["finish_m"])*1000), top=str(Decimal(req["design"]["top_m"])*1000))
    return units, t


def check(units, t):
    return building.batch(units, list(map(key_of, units)), schedule=t, schedule_pin=key_of(t))


def rename(layout, unit="west-unit"):
    q, r, a = adjacent()
    q["scope"].update(layout=layout, dwelling=unit)
    q["rows"][0]["layout"] = layout
    for d in q["devices"]+q["wires"]:
        d["area"] = layout
    for g in a["groups"]:
        for m in [g]+g["members"]:
            m["scope"] = unit
    return q, r, a


UNSET = "unknown UNRESOLVED unresolved 待定 未确认 未核实 待核实 待确认 不明确 待复核 尚未确定 NULL TBD N/A UNKNOWN".split()
OUTSIDE = "户界 临界 边界 公共区域 公共部位 平台 公共平台 待核实 未划分 未分配 boundary joint public platform".split()


class Storeys(unittest.TestCase):
    def test_source_rows(self):
        units, t = levels()
        for order in (units, units[::-1]):
            self.assertEqual(check(order, t)["amounts"], {"pipe/PC/20":"2", "wire/BV/2.5":"6"})
        t["rows"]["4"]["storey"] = "L3"
        self.assertIsNone(check(units, t)["amounts"])

    def test_invalid_storeys(self):
        for v in UNSET + ["L３","l3","L3\u200b","Ｌ３","L03","L\u00a03","L3\ufeff","ℒ3","L٣","L3\u202e"]:
            units, t = levels()
            t["rows"]["4"]["storey"] = v
            with self.subTest(v=v), self.assertRaises(ValueError):
                check(units, t)

    def test_unsupported_storeys(self):
        for v in ["B1","RF","夹层","设备层","4~6层","屋面","L0"]:
            units, t = levels()
            t["rows"]["4"]["storey"] = v
            with self.subTest(v=v), self.assertRaises(ValueError):
                check(units, t)

    def test_wrong_row(self):
        units, t = levels()
        t["rows"]["4"]["storey"] = "L9"
        self.assertIsNone(check(units, t)["amounts"])

    def test_row_metadata(self):
        for key, v in dict(status="unknown",datum="other",structural_floor="5",source="0"*64,
                           frame="C",parent_path=["DD"],floor="5",top="7000",finish="4000").items():
            units, t = levels()
            t["rows"]["4"][key] = v
            with self.subTest(key=key), self.assertRaises(ValueError):
                check(units, t)

    def test_no_schedule_aliases(self):
        for f in ["3\u200b","３","03","L3","unresolved","4层","3\u2009","M"]:
            x, y = pair("3")
            y = position(variation(y, floor=f), 0)
            with self.subTest(f=f), self.assertRaises(ValueError):
                building.evaluate(x, y)

    def test_invalid_raw_location(self):
        for k in ("floor","datum","dwelling"):
            x = variation(building.example(), **{k:"未确认"})
            with self.subTest(k=k), self.assertRaises(ValueError):
                building.evaluate(x)

    def test_movement(self):
        for k in ["axis","physical","model","size","use","system","circuit"]:
            x = building.example()
            r = x["review"]
            r["events" if k in ("axis","physical","model","size") else "lines"][0][k] = "UNRESOLVED"
            with self.subTest(k=k), self.assertRaises(ValueError):
                building.evaluate(x)

    def test_duplicate_row_source(self):
        units, t = levels()
        t["rows"]["4"]["source"] = t["rows"]["3"]["source"]
        self.assertIsNone(check(units, t)["amounts"])


class Residence(unittest.TestCase):
    def test_unproven(self):
        for v in UNSET+OUTSIDE+["east","east\u200b","公共走道","西侧公区","ＰＵＢＬＩＣ","unassigned"]:
            with self.subTest(v=v), self.assertRaises(ValueError):
                total(*bind(*rename(v)))

    def test_unresolved_unit(self):
        for v in UNSET+OUTSIDE+["east-unit","west\u200b-unit","5F-128"]:
            with self.subTest(v=v), self.assertRaises(ValueError):
                total(*bind(*rename("west",v)))

    def test_independent_location(self):
        for layout, dwelling in [("north","north-unit"),("134","4F-134"),("east","east-unit")]:
            q, r, a = rename(layout, dwelling)
            self.assertEqual(Decimal(total(*bind(q,r,a))["wire_m"]), Decimal("17.52"))

    def test_inventory(self):
        for v in UNSET + OUTSIDE:
            q = sample()
            q["layout"] = q["views"][0]["scope"]["layout"] = v
            with self.subTest(v=v), self.assertRaises(ValueError):
                inventory(q,key_of(q))

    def test_two_plans_on_one_locator_sheet(self):
        q = sample()
        v = q["views"][0]
        v["scope"]["layout"] = "joint"
        q.update(layout="42",dwelling="4F-42")
        for d,card in zip(v["devices"],q["cards"]):
            d["area"] = "42"
            card["native"] = key_of(d)
        v["devices"].append(dict(v["devices"][0],h="AA",area="51"))
        result = inventory(q,key_of(q))
        self.assertEqual(set(result["cards"]),{"B","C","D"})
        self.assertIsNone(result["formal"])
        for wrong in ["4F-51","5F-42","A","公共区域"]:
            q["dwelling"] = wrong
            with self.subTest(unit=wrong), self.assertRaises(ValueError):
                inventory(q,key_of(q))
        q["dwelling"] = "4F-42"
        v["devices"].pop()
        with self.assertRaises(ValueError):
            inventory(q,key_of(q))

    def test_card_keeps_literal_notes(self):
        q = sample()
        q["cards"][0].update(category="户内箱，候选",height="底边见详图，未取得接口")
        result = inventory(q,key_of(q))
        self.assertEqual(result["cards"]["B"]["evidence"],q["cards"][0])
        self.assertIsNone(result["cards"]["B"]["quantity"])

    def test_bad_wall_receipt(self):
        for k in ("box","room","side","wall","scope","floor"):
            g = bank()
            if k == "box":
                g["members"][0][k] = "待定"
            else:
                for d in [g]+g["members"]:
                    d[k] = "UNRESOLVED"
            with self.subTest(k=k), self.assertRaises(ValueError):
                group(g,key_of(g))

    def test_bad_vertical(self):
        for k in ("local","room","wall","datum","side","floor"):
            p = place()
            p[k] = "未核实"
            if k == "floor":
                p["floor_row"] = p[k]
            with self.subTest(k=k), self.assertRaises(ValueError):
                vertical(p,key_of(p))

    def test_unassigned_material(self):
        for k in ("pipe","bundle"):
            q, r, a = adjacent()
            r["spans"][0][k] = "UNRESOLVED"
            with self.subTest(k=k), self.assertRaises(ValueError):
                total(*bind(q,r,a))

    def test_possible_alias_outside_group(self):
        from test_socket_occupancy import extra
        for label in ("B1","b01","b１","b1\u200b","公共区域"):
            q,r,a = adjacent()
            extra(q,box=label)
            with self.subTest(label=label), self.assertRaises(ValueError):
                total(*bind(q,r,a))

    def test_bound_custom_residence(self):
        for layout, unit in (("双庭","春日北户"),("Garten","Wohnung Ost"),("南棟","さくら")):
            q,r,a = rename(layout,unit)
            s = q["scope"]
            rec = dict(role="private_dwelling",status="reviewed",unit="45",
                       source="3"*64,location=key_of([s,unit,"45"]))
            s["residence"] = rec
            self.assertEqual(Decimal(total(*bind(q,r,a))["wire_m"]),Decimal("17.52"))
            for field,value in dict(role="platform",status="unconfirmed",unit="46",source="0"*64).items():
                s["residence"] = dict(rec,**{field:value})
                with self.subTest(field=field), self.assertRaises(ValueError):
                    total(*bind(q,r,a))
            s.update(residence=rec,parent=["AA"])
            with self.assertRaises(ValueError):
                total(*bind(q,r,a))

    def test_unknown_enclosure(self):
        for label in ("待定","b０","b0\u200b","UNRESOLVED"):
            q, r, a = adjacent()
            a["groups"][0]["members"][1]["box"] = label
            with self.subTest(label=label), self.assertRaises(ValueError):
                total(*bind(q,r,a))



class ReviewReplays(unittest.TestCase):
    def test_row_is_not_a_route(self):
        for field in ("source","height"):
            units, t = levels()
            y = units[1]
            req = y["routes"][0]["request"]
            req["native"]["h"] = req["design"]["route"] = y["review"]["lines"][0]["owner"] = "AA"
            for e in y["review"]["events"]:
                e.update(owner="AA",physical="horizontal:AA",axis="horizontal:AA")
            self.assertIsNotNone(check(units,t)["amounts"])
            if field=="source":
                t["rows"]["4"]["source"] = t["rows"]["3"]["source"]
            else:
                y["finish_m"] = "4"
                req["design"]["top_m"] = "7"
                t["rows"]["4"].update(finish="4000",top="7000")
            for order in (units,units[::-1]):
                self.assertIsNone(check(order,t)["amounts"])

    def test_pending_unit(self):
        for v in ("待定","公共区域","UNRESOLVED","platform"):
            x = building.example()
            x["unit"] = v
            with self.subTest(v=v), self.assertRaises(ValueError):
                building.evaluate(x)

    def test_unknown_allowance(self):
        from delivery_ledger import movement
        from spatial_record import recover
        for token in ("L","待定","TBD","pending","UNKNOWN","UNRESOLVED","N/A"):
            x = building.example()
            req = x["routes"][0]["request"]
            req["design"]["extras"] = [dict(id=token,m="0.6",source="f"*64)]
            review = x["review"]
            review["lines"][0]["reserves"] = [token]
            review["events"].append(movement(review["scope"],"A","wire","BV","2.5","reserve",token,"0.6",1,"f"*64))
            if token == "L":
                self.assertEqual(building.evaluate(x)["amounts"]["wire/BV/2.5"],"3.6")
                continue
            with self.subTest(token=token), self.assertRaises(ValueError):
                recover(req,key_of(req))
            with self.subTest(token=token), self.assertRaises(ValueError):
                building.evaluate(x)

    def test_unreviewed_panel(self):
        q,r,a = adjacent()
        q["scope"]["panel"] = q["rows"][0]["panel"] = "待确认"
        with self.assertRaises(ValueError):
            total(*bind(q,r,a))

    def test_unallocated_device_at_panel_branch(self):
        from test_socket_occupancy import outside,extra
        q,r,a = adjacent()
        w = outside(q)
        d = extra(q,box="b2",p=w["v"][1],station_mm="400",circuit="WL2",panel_ref="B")
        q["hits"].extend(dict(edge="12",end=i,device=h,path=[h,"F","EF"],at=w["v"][i],error=0)
                         for i,h in enumerate(("B","EEA")))
        with self.assertRaises(ValueError):
            total(*bind(q,r,a))
        d.update(circuit="WL3",service="WL3")
        self.assertEqual(Decimal(total(*bind(q,r,a))["wire_m"]),Decimal("17.52"))

    def test_non_private_room(self):
        for label in ("公共区域","公共平台","boundary","joint"):
            q,r,a = adjacent()
            q["devices"][1]["room"] = a["devices"]["C"]["room"] = label
            with self.subTest(label=label), self.assertRaises(ValueError):
                total(*bind(q,r,a))

    def test_ambiguous_decimal_key(self):
        from test_socket_occupancy import extra
        for label in ("b١","b۱","b१"):
            q,r,a = adjacent()
            extra(q,box=label)
            with self.subTest(label=label), self.assertRaises(ValueError):
                total(*bind(q,r,a))

    def test_other_membership(self):
        for area in ("west","boundary"):
            q = sample()
            d = q["views"][0]["devices"][1]
            d.update(area=area,scope="B")
            q["cards"][1]["native"] = key_of(d)
            with self.subTest(area=area), self.assertRaises(ValueError):
                inventory(q,key_of(q))

    def test_unknown_raw_floor(self):
        for name in ("floor_row","structural_floor","storey"):
            x = building.example()
            x["routes"][0]["request"]["native"][name] = "未定"
            with self.subTest(field=name), self.assertRaises(ValueError):
                building.evaluate(x)

    def test_ambiguous_datum(self):
        for bad in ("未设置","无数据","未填写","不确定","尚待确认","unknown datum","?","N/A"):
            p = place()
            p["datum"] = bad
            with self.subTest(datum=bad), self.assertRaises(ValueError):
                vertical(p,key_of(p))

    def test_rollup_identity(self):
        from quantity_review import examine,rollup
        q = building.example()["review"]
        p = next(x for x in examine(q,key_of(q))["rows"] if x["stock"]=="pipe")
        for k in ("system","layout","use","circuit","physical"):
            with self.subTest(k=k), self.assertRaises(ValueError):
                rollup([dict(p,**{k:"UNRESOLVED"})],["axis"])
        with self.assertRaises(ValueError):
            rollup([p,dict(p,physical="alternative")],["axis"])

    def test_vertical_alias(self):
        from test_delivery_ledger import move,scope
        from delivery_ledger import audit
        for stock in ("pipe","wire"):
            drop, box = [move(stock=stock,kind=k,axis=k+":F",physical=k+":F") for k in ("drop","box")]
            if stock=="wire":
                cable = move(stock="cable",kind="drop",axis="drop:F",physical="other")
                with self.assertRaises(ValueError):
                    audit(scope(),[cable],pins=[key_of(cable)],prior=[drop],prior_pin=key_of([drop]))
            for new, prior in (([drop,box],[]),([box],[drop])):
                with self.subTest(stock=stock,prior=bool(prior)), self.assertRaises(ValueError):
                    audit(scope(),new,pins=list(map(key_of,new)),prior=prior,prior_pin=key_of(prior))

    def test_conflict_on_arrow(self):
        from test_socket_occupancy import outside
        q,r,a = adjacent()
        w = outside(q,area="boundary",v=[[0,100,0],[0,1000,0]])
        q["hits"].append(dict(edge="12",end=0,device="B",path=["B","F","EF"],at=w["v"][0],error=0))
        q["arrows"].append(dict(h="A2",label="WL3",tip=[0,500,0],service="WL2"))
        with self.assertRaises(ValueError):
            total(*bind(q,r,a))

    def test_same_panel_other_caption(self):
        from copy import deepcopy
        q,r,a = adjacent()
        other = deepcopy(q["rows"][0])
        other.update(h="D0",panel="DB2",n=5,pipe="PC20",panel_h="00c0",
                     traces={"WL2":["D0"],"BV-5x4-PC20-WC":["D1"],"FC":["D2"],"普通插座+弱电箱电源":["D3"]})
        q["rows"].append(other)
        with self.assertRaises(ValueError):
            total(*bind(q,r,a))
        other["panel_h"] = "C5"
        self.assertEqual(Decimal(total(*bind(q,r,a))["wire_m"]),Decimal("17.52"))

    def test_shared_spacing_evidence(self):
        from test_socket_occupancy import extra
        for field in ("wall","side"):
            q,r,a = adjacent()
            for d in q["devices"][2:]:
                d.update(station_origin="A",station_direction="forward",spacing_source=a["groups"][0]["spacing"])
            e = extra(q,box="b2",station_mm="100")
            del e[field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                total(*bind(q,r,a))

    def test_other_entry(self):
        from test_socket_occupancy import extra
        q,r,a = adjacent()
        extra(q,box="b2",station_mm="400",entry_mm=[1000,0,0])
        with self.assertRaises(ValueError):
            total(*bind(q,r,a))

    def test_unknown_placement_is_not_an_exemption(self):
        for unit in ("待定","公共区域","UNRESOLVED"):
            q = building.example()
            q.update(unit=unit,placement="unknown")
            with self.subTest(unit=unit), self.assertRaises(ValueError):
                building.evaluate(q)

    def test_names_are_not_reserved_words(self):
        for layout, unit in (("未来城","未央南户"),("Republic Heights","Commonwealth")):
            q,r,a = rename(layout,unit)
            s = q["scope"]
            s["residence"] = dict(role="private_dwelling",status="reviewed",source="2"*64,
                                  unit="5",location=key_of([s,unit,"5"]))
            for m, box in zip(a["groups"][0]["members"],["一号暗盒","二号暗盒"]):
                m["box"] = box
            with self.subTest(layout=layout):
                self.assertEqual(Decimal(total(*bind(q,r,a))["wire_m"]),Decimal("17.52"))

    def test_competing_feed_must_be_distinguishable(self):
        from test_socket_occupancy import outside
        for code in ("wl2","WL２","ＷＬ２","WL2\u200b","WL02","UNRESOLVED","待核实"):
            for label in (False,True):
                q,r,a = adjacent()
                w = outside(q,area="boundary",v=[[0,100,0],[0,1000,0]])
                q["hits"].append(dict(edge="12",end=0,device="B",path=["B","F","EF"],at=w["v"][0],error=0))
                if label:
                    q["arrows"].append(dict(h="A2",label=code,tip=[0,500,0]))
                else:
                    w["circuit"] = code
                with self.subTest(code=code,label=label), self.assertRaises(ValueError):
                    total(*bind(q,r,a))

    def test_incomplete_outside_position(self):
        from test_socket_occupancy import extra
        for v in ([1000,0],["1000","0","0"],None):
            q,r,a = adjacent()
            for d in q["devices"][2:]:
                d.update(station_origin="A",station_direction="forward",spacing_source=a["groups"][0]["spacing"])
            e = extra(q,box="b2",station_mm="400")
            if v is None:
                del e["station_mm"]
            else:
                e["entry_mm"] = v
            with self.subTest(v=v), self.assertRaises(ValueError):
                total(*bind(q,r,a))

    def test_ambiguous_plan(self):
        from quantity_review import examine,rollup
        q = building.example()["review"]
        row = examine(q,key_of(q))["rows"][0]
        with self.assertRaises(ValueError):
            rollup([dict(row,plan="UNRESOLVED")],["plan"])

    def test_rollup_checks_full_source(self):
        from quantity_review import examine,rollup
        from copy import deepcopy
        q = building.example()["review"]
        p = examine(q,key_of(q))["rows"][0]
        for k,v in dict(building="UNRESOLVED",project_id="未定",drawing_id="unknown",space="待核",
                        snapshot="0"*64,parent_path=["C","00c"]).items():
            row = deepcopy(p)
            if k=="building":
                row["building"] = row["scope"][k] = v
            else:
                row["scope"]["identity"][k] = v
            if k=="project_id":
                row["project"] = v
            with self.subTest(field=k), self.assertRaises(ValueError):
                rollup([row],["stock"])
