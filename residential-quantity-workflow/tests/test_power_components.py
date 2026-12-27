"""Synthetic plan, panel text, 1A/2A and independent design components."""
import json
import sys
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path
import subprocess
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).parent))
from test_socket_budget import bank, S, key_of
import test_power_schedule as schedule
from power_components import query, replay, wall_adjustment


def register(data):
    q=data["schedule"]
    views=q["inventory"]["views"]
    data["survey"]=dict(site=key_of(data["scope"]),source=q["inventory_pin"],
                        frames={v["scope"]["sheet"]:v["scope"]["frame"] for v in views},
                        views={v["scope"]["sheet"]:key_of(v) for v in views},
                        diagram=key_of(q["rows"]),outlets=key_of([q["pools"],q["inventory"]["cards"],data["decision"]]))
    for f in data["feeds"]:
        a=f["arm"]
        if a:
            panel=a["study"]["panel"]
            cards={c["id"]:c for c in q["inventory"]["cards"]}
            a["reference"]=dict(source=a["source"],target=[data["scope"]["panel_ref"],q["inventory"]["location"],
                a["box"],a["location"],a["socket"],a["note"],panel["profile"]],height_m="0.5",panel_note=panel["note"],
                location_card=key_of(cards[a["location"]]),box_card=key_of(cards[a["box"]]),walls=key_of(a["arrivals"]))
    return data


def example():
    t = schedule.Schedule()
    t.setUp()
    t.inv["dwelling"]="west-unit"
    t.q["inventory_pin"] = key_of(t.inv)
    s = dict(t.v["scope"], dwelling=t.inv["dwelling"])
    row = t.row
    feed = dict(row=key_of(row), code=row["label"], leader="A1", first="10",
                source=S, conflicts=[], prior=[], background={}, arm=None)
    return register(dict(version=1, scope=s, schedule=t.q, feeds=[feed], decision=S))


def socket():
    a = example()
    q = a["schedule"]
    v = q["inventory"]["views"][0]
    r = q["rows"][0]
    r.update(label="WL2", laying="FC/WC", use="socket", breaker="RCB0-32/1P+N C20/30mA",
             purpose="普通插座+弱电箱电源")
    for k,new in [("WL8","WL2"),("厨房插座",r["purpose"]),("CC","FC"),("C20",r["breaker"])]:
        h, = r["traces"].pop(k)
        r["traces"][new]=[h]
        q["raw"][h]["1"]=[new]
    q["pools"][0]["labels"]=["WL2"]
    q["raw"]["A1"]=schedule.proxy(["WL2"], [800])
    v["arrows"][0]["label"]="WL2"
    # Separate arrival and departure at opposite symbol contacts.
    v["wires"][1]["v"]=[[2010,0,0],[1010,0,0]]
    v["devices"][2]["p"]=[2010,0,0]
    q["geometry"]["11"]["10"]=["2010","1010"]
    for hit in v["hits"]:
        if hit["edge"]=="11":
            hit["at"]=v["wires"][1]["v"][hit["end"]]
    for d,c in zip(v["devices"], q["inventory"]["cards"]):
        if d["kind"]=="socket":
            d["tag"]="X1"
            c.update(native=key_of(d),model="X1")
    v["devices"].append(dict(v["devices"][1],h="AB",p=[1200,100,0],kind="other",tag="DD"))
    q["inventory"]["cards"].append(dict(q["inventory"]["cards"][1],id="AB",model="DD",
        category="DD",native=key_of(v["devices"][-1])))
    q["inventory_pin"]=key_of(q["inventory"])
    view=dict(v,scope=a["scope"],rows=[r])
    def end(h,role,z):
        return dict(device=h,role=role,height_m=z,slab_m="2.9",finish_m="3",source=S)
    weak=end("C","DD",None)
    g=dict(name="fixture",layout="west",edges=["10","11"],source=S,
           ends={"10":[end("B","panel","1.7"),weak],"11":[end("D","five","0.3"),weak]})
    panel=dict(profile="B9",note="嵌墙暗装，底边距地1.7m\n参考尺寸（宽x高x厚）:400x200x100（mm）",row=r,source=S)
    study=dict(group=g,floor=dict(floor="4",source=S,finish_m="3",slab_m="2.9"),panel=panel,
               source=S,five=["单相五孔暗装插座","250V 10A","底边距地0.3m安装"],ct=None,
               weak={"C":dict(leader="A9",installation=["弱电箱电源","弱电箱内设置"],source=S)})
    arm=dict(study=study, box="AB", location="C", socket="C", legend="底边距地0.5米安装",
             rule="1A", contract="attachment2/QD.007", ports=["10","11"], floor="4",
             note="A9",arrivals={},datum=dict(floor="4",finish_m="3",slab_m="2.9",evidence=S,
             placement=key_of(a["scope"])), basis=key_of([a["scope"],study]), source=S, exceptions=[])
    a["feeds"][0].update(row=key_of(r),code="WL2",arm=arm)
    return register(a)


def run(a):
    return query(a,key_of(a))


def wall():
    g=bank(2)
    return dict(version=1,group=g,circuit=S,decision=S,rule="2A",dimension_mm=None,
                project_mm="100", existing=None, replaces=[], conflicts=[])


class Components(unittest.TestCase):
    def test_dd(self):
        r=run(socket())["partial"]["WL2"]
        # 2m native + 1.8 panel + 2*0.6 DD, plus three separate .60 reserves
        self.assertEqual(D(r["pipe_m"]),5)
        self.assertEqual(D(r["wire_m"]),D("16.8"))
        self.assertEqual(len(r["events"]),8)
        self.assertIsNone(r["complete"])

    def test_kitchen(self):
        r=run(example())
        self.assertEqual(D(r["partial"]["WL8"]["pipe_m"]),1)
        self.assertEqual(D(r["partial"]["WL8"]["wire_m"]),3)
        self.assertIsNone(r["formal"])
        self.assertIsNone(r["total"])
        self.assertEqual(set(r["unmeasured"]),{"11"})

    def test_repeated(self):
        a=example()
        a["feeds"]*=2
        with self.assertRaises(ValueError):
            run(a)

    def test_change_after_review(self):
        a=example()
        p=key_of(a)
        a["decision"]="b"*64
        with self.assertRaises(ValueError):
            query(a,p)

    def test_single_wall_add(self):
        a=wall()
        r=wall_adjustment(a,key_of(a))
        self.assertEqual(D(r["delta_pipe_m"]),D("0.1"))
        self.assertEqual(D(r["delta_wire_m"]),D("0.3"))

    def test_in_and_out(self):
        v=run(socket())["partial"]["WL2"]["events"]
        ports={e["edge"]:D(e["to_m"])-D(e["from_m"]) for e in v if e["device"]=="C"}
        self.assertEqual(ports,{"10":D(".6"), "11":D("-.6")})

    def test_dd_extra_reference(self):
        a=socket()
        a["feeds"][0]["arm"]["ports"]+=["10"]
        self.reject(a)

    def reject(self,a):
        with self.assertRaises(ValueError):
            run(a)

    def test_wrong_context(self):
        for key in ("floor","revision","project","dwelling","building","snapshot","sheet","frame"):
            a=socket()
            a["scope"][key]="new"
            self.reject(a)

    def test_arm_without_floor(self):
        for k,v in [("floor","3"),("legend","未知"),("location","AB"),("box","C"),
                    ("exceptions",["box"]),("note","A8"),("rule","2A"),("contract","QD.007")]:
            a=socket()
            a["feeds"][0]["arm"][k]=v
            self.reject(a)

    def test_floor_disagrees(self):
        for k in ("floor","slab_m","finish_m"):
            a=socket()
            a["feeds"][0]["arm"]["datum"][k]="5"
            self.reject(a)

    def test_single_arm_incomplete(self):
        a=socket()
        a["feeds"][0]["arm"]["ports"].pop()
        self.reject(a)

    def test_panel_claim(self):
        for k,v in [("first","11"),("source","0"*64),("conflicts",["CC"]),
                    ("prior",["panel"]),("leader","BB"),("row","9"*64)]:
            a=example()
            a["feeds"][0][k]=v
            self.reject(a)

    def test_no_dd_role(self):
        a=socket()
        a["feeds"][0]["arm"]=None
        self.reject(a)

    def test_schedule_only(self):
        a=example()
        a["feeds"]=[]
        r=run(a)
        self.assertEqual(r["partial"],{})
        self.assertIsNone(r["total"])

    def test_cli(self):
        a=socket()
        cmd=[sys.executable,"-B",str(Path(__file__).resolve().parents[1]/"power_components.py")]
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"drawing.json"
            p.write_text(json.dumps(a),encoding="utf8")
            out=subprocess.check_output(cmd+["query",str(p),key_of(a)])
            self.assertEqual(json.loads(out),run(a))
            p.write_text('{"version":1,'+json.dumps(a)[1:],encoding="utf8")
            bad=subprocess.run(cmd+["query",str(p),key_of(a)],capture_output=True)
            self.assertNotEqual(bad.returncode,0)
            self.assertFalse(bad.stdout)

    def test_replay_alias(self):
        a=socket()
        r=run(a)
        self.assertEqual(replay(a,key_of(a),r),r)
        r["partial"]["WL2"]["events"][0]["device"]="D"
        with self.assertRaises(ValueError):
            replay(a,key_of(a),r)

    def test_source_conflict(self):
        for k,v in [("floor","5"),("circuit","WL3"),("prior",["11"]),("owner","03"),
                    ("installation_z",0),("conflicts",["new"]),("stock",["unknown"])]:
            a=example()
            q=a["schedule"]
            q["inventory"]["views"][0]["wires"][0][k]=v
            q["inventory_pin"]=key_of(q["inventory"])
            self.reject(register(a))

    def test_dd_reverse(self):
        a=socket()
        q=a["schedule"]
        v=q["inventory"]["views"][0]
        v["wires"][1]["v"].reverse()
        q["geometry"]["11"]["10"].reverse()
        for hit in v["hits"]:
            if hit["edge"]=="11":
                hit["end"]=1-hit["end"]
        q["inventory_pin"]=key_of(q["inventory"])
        arm=a["feeds"][0]["arm"]
        arm["study"]["group"]["ends"]["11"].reverse()
        arm["basis"]=key_of([a["scope"],arm["study"]])
        self.assertEqual(D(run(register(a))["partial"]["WL2"]["pipe_m"]),5)

    def test_wall_dimension(self):
        a=wall()
        a.update(project_mm=None,dimension_mm="86")
        self.assertEqual(D(wall_adjustment(a,key_of(a))["delta_pipe_m"]),D(".086"))

    def test_wall_unknown_circuit(self):
        a=wall()
        a["circuit"]=None
        self.assertTrue(wall_adjustment(a,key_of(a))["study_only"])

    def test_wall_side(self):
        for k,v in [("wall","west"),("side","out"),("floor","6"),("box","B00"),
                    ("service","WL3"),("scope","east"),("bottom_m","0.75")]:
            a=wall()
            a["group"]["members"][1][k]=v
            with self.assertRaises(ValueError):
                wall_adjustment(a,key_of(a))

    def test_wall_existing(self):
        a=wall()
        a["existing"]=dict(members=["D","C"],source=S,id="b"*64,path_m="0.153")
        self.assertEqual(D(wall_adjustment(a,key_of(a))["delta_pipe_m"]),0)

    def test_wall_ambiguous(self):
        a=wall()
        a["replaces"]=[{}]
        with self.assertRaises(ValueError):
            wall_adjustment(a,key_of(a))

    def test_box_card_and_role(self):
        for k,v in (("circuit","WL3"),("model","SEB")):
            a=socket()
            q=a["schedule"]
            q["inventory"]["cards"][-1][k]=v
            q["inventory_pin"]=key_of(q["inventory"])
            self.reject(a)

    def test_competing_native_port(self):
        for i in (1,2,3):
            a=socket()
            q=a["schedule"]
            dev=q["inventory"]["views"][0]["devices"][i]
            dev["port"]="top"
            q["inventory"]["cards"][i]["native"]=key_of(dev)
            q["inventory_pin"]=key_of(q["inventory"])
            self.reject(a)

    def test_missing_hits(self):
        a=example()
        q=a["schedule"]
        q["inventory"]["views"][0]["hits"]=[]
        q["inventory_pin"]=key_of(q["inventory"])
        self.reject(register(a))

    def test_same_sheet(self):
        a=example()
        q=a["schedule"]
        q["rows"][0]["sheet"]="power"
        a["feeds"][0]["row"]=key_of(q["rows"][0])
        self.reject(a)

    def test_outside_pool(self):
        for p in ([950,0,0],[900,300,0]):
            a=example()
            q=a["schedule"]
            v=q["inventory"]["views"][0]
            v["wires"].append(dict(v["wires"][0],h="15",v=[p,[900,0,0]]))
            q["inventory_pin"]=key_of(q["inventory"])
            self.reject(register(a))

    def test_note_as_wire(self):
        a=socket()
        arm=a["feeds"][0]["arm"]
        arm["note"]=arm["study"]["weak"]["C"]["leader"]="10"
        arm["basis"]=key_of([a["scope"],arm["study"]])
        self.reject(a)

    def test_wall_missing_dimension(self):
        for pitch in (None,"125"):
            a=wall()
            a["dimension_mm"]=pitch
            a["group"]["reason"]="dimension"
            a["group"]["members"][1]["station_mm"]="240"
            with self.assertRaises(ValueError):
                wall_adjustment(a,key_of(a))

    def test_wall_foreign_policy(self):
        a=wall()
        a["project_mm"]="999"
        with self.assertRaises(ValueError):
            wall_adjustment(a,key_of(a))

    def test_unreviewed_pe(self):
        a=socket()
        a["feeds"][0]["arm"]["exceptions"]=["PE loop"]
        self.reject(a)

    def test_foreign_raw_layout(self):
        for k in ("raw","geometry"):
            a=example()
            obj=next(iter(a["schedule"][k].values()))
            obj.update({"67":["1"],"410":["Layout1"]})
            self.reject(register(a))

    def test_direct_plate(self):
        a=socket()
        a["feeds"][0]["arm"]["legend"]="底边距地5米安装"
        self.reject(a)

    def test_diagram_relabel(self):
        a=example()
        q=a["schedule"]
        q["rows"][0]["sheet"]="new"
        a["feeds"][0]["row"]=key_of(q["rows"][0])
        self.reject(a)

    def test_plane_mismatch(self):
        a=example()
        q=a["schedule"]
        q["inventory"]["views"][0]["scope"]["building"]="Other"
        q["inventory_pin"]=key_of(q["inventory"])
        self.reject(a)

    def test_wall_replaces_one_pair(self):
        a=wall()
        g=a["group"]
        a["replaces"]=[dict(id=key_of("id"+h),device=h,direction=direction,
            finish_m="9",slab_m="8.9",span=key_of("span"),source=key_of(h),
            floor=g["floor"],group=key_of(g)) for h,direction in [("C","down"),("D","up")]]
        r=wall_adjustment(a,key_of(a))
        self.assertEqual(D(r["delta_pipe_m"]),D("-.7"))
        self.assertEqual(D(r["delta_wire_m"]),D("-2.1"))
        a["replaces"].reverse()
        self.assertEqual(D(wall_adjustment(a,key_of(a))["delta_pipe_m"]),D("-.7"))
        a["replaces"].pop()
        with self.assertRaises(ValueError):
            wall_adjustment(a,key_of(a))

    def test_wall_same_dimension(self):
        a=wall()
        a["group"]["reason"]="dimension"
        a["group"]["members"][1]["station_mm"]=a["dimension_mm"]="180"
        self.assertEqual(D(wall_adjustment(a,key_of(a))["delta_pipe_m"]),D(".18"))

    def test_explicit_incompatible_spec(self):
        for k,v in [("pipe","SC50"),("method","FC"),("power","380V")]:
            a=example()
            q=a["schedule"]
            q["inventory"]["views"][0]["wires"][0][k]=v
            q["inventory_pin"]=key_of(q["inventory"])
            self.reject(register(a))

    def test_other_service_at_box(self):
        for k,v in [("circuit","WL9"),("kind","panel")]:
            a=socket()
            q=a["schedule"]
            inv=q["inventory"]
            o=inv["views"][0]["devices"][-1]
            o[k]=v
            inv["cards"][-1]["native"]=key_of(o)
            q["inventory_pin"]=key_of(inv)
            self.reject(register(a))

    def test_prior_route(self):
        a=socket()
        q=a["schedule"]
        v=q["inventory"]["views"][0]
        v["wires"].append(dict(v["wires"][0],h="14",v=[[0,0,0],[0,1000,0]],service="WL2"))
        v["hits"].append(dict(v["hits"][0],edge="14"))
        q["inventory_pin"]=key_of(q["inventory"])
        self.reject(register(a))

    def test_unknown_device(self):
        a=example()
        q=a["schedule"]
        v=q["inventory"]["views"][0]
        v["devices"][1]["kind"]="unknown"
        q["inventory"]["cards"][1]["native"]=key_of(v["devices"][1])
        q["inventory_pin"]=key_of(q["inventory"])
        self.reject(register(a))

    def test_dxf_scope(self):
        a=example()
        a["schedule"]["geometry"]["10"]["dwelling"]="Elsewhere"
        self.reject(register(a))

    def test_components_by_stock(self):
        r=run(socket())
        self.assertEqual({k:D(v["m"]) for k,v in r["materials"].items()},
                         {"pipe:RPE25":5,"wire:BV:4":D("16.8")})
        self.assertEqual(len(r["materials"]["pipe:RPE25"]["entries"]),5)
        self.assertEqual(len(r["materials"]["wire:BV:4"]["entries"]),18)
        self.assertFalse(r["aggregatable"])
        self.assertIsNone(r["installed"])

    def test_spatial_intervals(self):
        r=run(socket())
        for e in r["partial"]["WL2"]["events"]:
            p=r["locations"][e["identity"]]
            if e["kind"]=="allowance":
                self.assertIsNone(p)
            else:
                self.assertIsNone(p["construction_axis"])
                self.assertEqual(len(p["vertices_mm"]),2 if e["kind"]=="horizontal" else 1)
                self.assertEqual(p["from_m"],e["from_m"])
        r["locations"].clear()
        with self.assertRaises(ValueError):
            replay(socket(),r["review"],r)

    def test_withdrawn_stocks(self):
        a=socket()
        a["feeds"]=[]
        r=run(a)
        self.assertEqual(r["materials"],{})
        self.assertEqual(r["locations"],{})
        self.assertIsNone(r["total"])

    def test_resealed_box_model(self):
        a=socket()
        q=a["schedule"]
        q["inventory"]["cards"][-1]["model"]="SEB"
        q["inventory_pin"]=key_of(q["inventory"])
        self.reject(register(a))

    def test_unbound_sha(self):
        a=example()
        with self.assertRaises(ValueError):
            query(a,key_of("other"))

    def test_incomplete_extra_port(self):
        a=socket()
        a["feeds"][0]["arm"]["ports"].append("BB")
        self.reject(a)

    def test_claim_at_view(self):
        for key in ("other","conflicts","prior","rows"):
            a=example()
            q=a["schedule"]
            q["inventory"]["views"][0][key]=["10"]
            q["inventory_pin"]=key_of(q["inventory"])
            self.reject(register(a))

    def test_shifted_socket(self):
        for shift in (0.0000001,-0.0000001):
            a=example()
            q=a["schedule"]
            v=q["inventory"]["views"][0]
            v["hits"]=[h for h in v["hits"] if h["device"]!="C"]
            v["devices"][1]["p"]=[1000,shift,0]
            q["inventory"]["cards"][1]["native"]=key_of(v["devices"][1])
            q["inventory_pin"]=key_of(q["inventory"])
            self.reject(register(a))

    def test_line_interior(self):
        for bend in (True,False):
            a=example()
            q=a["schedule"]
            v=q["inventory"]["views"][0]
            v["wires"]=v["wires"][:1]
            line=v["wires"][0]
            line["v"]=[[0,0,0]]+([[1000,0,0]] if bend else [])+[[2000,0,0]]
            v["hits"]=[v["hits"][0],dict(v["hits"][3],edge="10",end=1)]
            q["geometry"].pop("11")
            q["geometry"]["10"].update({"10":[str(p[0]) for p in line["v"]],
                                        "20":["0"]*len(line["v"]),"90":[str(len(line["v"]))]})
            q["pools"][0]["edges"]=["10"]
            q["inventory_pin"]=key_of(q["inventory"])
            self.reject(register(a))
            v["devices"].pop(1)
            q["inventory"]["cards"].pop(1)
            q["inventory_pin"]=key_of(q["inventory"])
            self.assertEqual(D(run(register(a))["partial"]["WL8"]["pipe_m"]),2)

    def test_wrong_attribute_owner(self):
        a=socket()
        q=a["schedule"]
        d=q["inventory"]["views"][0]["devices"][1]
        d["attributes"]=[dict(h="B8",k="A",v="X1",flags="0",owner="B")]
        q["inventory"]["cards"][1]["native"]=key_of(d)
        q["inventory_pin"]=key_of(q["inventory"])
        self.reject(register(a))

    def test_owner_or_definition_as_profile(self):
        for h in ("2","F","BB"):
            a=socket()
            arm=a["feeds"][0]["arm"]
            arm["study"]["panel"]["profile"]=h
            arm["basis"]=key_of([a["scope"],arm["study"]])
            self.reject(register(a))

    def test_legend_role(self):
        for h in ("10","B9","A9"):
            a=socket()
            arm=a["feeds"][0]["arm"]
            arm["study"]["ct"]=dict(scope=a["scope"]["snapshot"],source=S,sheet="other",instance=h,
                attrs=[dict(h="FA",k="A",v="空调插座",flags="1",owner=h),
                       dict(h="FB",k="$TEXT$",v="CT",flags="0",owner=h)],
                labels=["单相二、三极床头柜插座","250V 10A","底边距地0.75m安装"])
            arm["basis"]=key_of([a["scope"],arm["study"]])
            self.reject(register(a))

    def test_projection_requires_independent_anchors(self):
        from power_components import _projection
        attrs=dict(definition="D",rotation=0,base=[0,0,0],normal=[0,0,1],scale=[1,1,1])
        locs={k:dict(area="A",kind="socket",h=k,tag="X1",local=[0,i*100],p=[0,i*100,0],
                     transform=deepcopy(attrs)) for i,k in enumerate("ABC")}
        v=dict(scope=dict(layout="A",sheet="P"),
               devices=[dict(deepcopy(d),h=h) for d,h in zip(locs.values(),"DEF")])
        cards=[dict(id=k,aliases=[dict(view="P",h=h)]) for k,h in zip("ABC","DEF")]
        _projection(v,locs,cards,"D","A",["F"])
        for bad in (cards[:2],cards[:1]):
            with self.assertRaises(ValueError):
                _projection(v,locs,bad,"D","A",[])
        for name,value in (("local",[0,300]),("transform",dict(attrs,rotation=1))):
            altered=deepcopy(locs)
            altered["A"][name]=value
            with self.assertRaises(ValueError):
                _projection(v,altered,cards,"D","A",[])

    def test_unknown_profile_end(self):
        a=socket()
        a["feeds"][0]["arm"]["ports"]=["10","11","12"]
        self.reject(a)

    def test_third_outlet_cannot_disappear(self):
        a=socket()
        q=a["schedule"]
        arm=a["feeds"][0]["arm"]
        inv=q["inventory"]
        v=inv["views"][0]
        q["pools"][0]["edges"].append("12")
        w=dict(v["wires"][1],h="12",v=[[1000,1010,0],[1000,10,0]])
        q["geometry"]["12"]=dict(q["geometry"]["11"],**{"5":["12"],"10":["1000","1000"],"20":["1010","10"]})
        v["wires"].append(w)
        d=dict(v["devices"][2],h="AC",p=w["v"][0])
        inv["cards"].append(dict(inv["cards"][2],id="AC",native=key_of(d)))
        v["devices"].append(d)
        for i,h in enumerate(("AC","C")):
            v["hits"].append(dict(edge="12",end=i,device=h,path=[h,"F","EE"],at=w["v"][i],error=0))
        q["inventory_pin"]=key_of(inv)
        g=arm["study"]["group"]
        g["edges"].append("12")
        g["ends"]["12"]=[dict(g["ends"]["11"][0],device="AC"),g["ends"]["11"][1]]
        arm["basis"]=key_of([a["scope"],arm["study"]])
        self.reject(register(a))
        arm["ports"].append("12")
        self.assertEqual(D(run(a)["partial"]["WL2"]["pipe_m"]),D("6.6"))
        arm["ports"]=["11","10","10"]
        self.reject(a)

    def test_disguised_underlay(self):
        a=socket()
        q=a["schedule"]
        v=q["inventory"]["views"][0]
        v["scope"]["underlay"]=a["scope"]["underlay"]="A9"
        arm=a["feeds"][0]["arm"]
        arm["basis"]=key_of([a["scope"],arm["study"]])
        arm["datum"]["placement"]=key_of(a["scope"])
        q["inventory_pin"]=key_of(q["inventory"])
        self.reject(register(a))

    def test_distinct_peer_cards_and_points(self):
        from power_components import _projection
        attrs=dict(definition="D",rotation=0,base=[0,0,0],normal=[0,0,1],scale=[1,1,1])
        locs={k:dict(area="A",kind="socket",h=k,tag="X1",local=[0,i*100],
                     p=[0,i*100,0],transform=deepcopy(attrs)) for i,k in enumerate("AB")}
        v=dict(scope=dict(layout="A",sheet="P"),
               devices=[dict(deepcopy(d),h=h) for d,h in zip(locs.values(),"DE")])
        v["devices"].append(dict(v["devices"][1],h="F",local=[0,100.0000001]))
        cards=[dict(id="A",aliases=[dict(view="P",h="D")]),
               dict(id="B",aliases=[dict(view="P",h=h) for h in "EF"])]
        with self.assertRaises(ValueError):
            _projection(v,locs,cards,"D","A",[])

    def test_competing_terminal_height(self):
        for model,z in (("X1","底边0.75"),("CT","底边0.3"),("X1","底边0.3，另设高位")):
            a=socket()
            q=a["schedule"]
            q["inventory"]["cards"][2].update(model=model,height=z)
            q["inventory_pin"]=key_of(q["inventory"])
            self.reject(register(a))

    def test_positive_terminal_card(self):
        a=socket()
        q=a["schedule"]
        q["inventory"]["cards"][2].update(height="底边0.30")
        q["inventory_pin"]=key_of(q["inventory"])
        self.assertEqual(D(run(register(a))["partial"]["WL2"]["pipe_m"]),5)

    def test_explicit_box_interface(self):
        for index in (0,1,3):
            for key,val in (("height","底边1.65"),("installation","箱顶进线"),("system","消防")):
                a=socket()
                q=a["schedule"]
                q["inventory"]["cards"][index][key]=val
                q["inventory_pin"]=key_of(q["inventory"])
                self.reject(register(a))

    def test_generic_height_and_explicit_role(self):
        a=socket()
        q=a["schedule"]
        c=q["inventory"]["cards"][1]
        c.update(height="底边0.3",category="普通五孔插座")
        q["inventory_pin"]=key_of(q["inventory"])
        r=run(register(a))["partial"]["WL2"]
        self.assertEqual(D(r["pipe_m"]),5)
        self.assertEqual(r["study"]["dd_basis"]["retained_locator"]["height"],"底边0.3")
        c.update(installation="明确指定箱内0.3")
        q["inventory_pin"]=key_of(q["inventory"])
        self.reject(register(a))

    def test_self_contact(self):
        for xy in ([(0,0),(2100,0),(2100,100),(2000,100),(2000,0)],
                   [(0,0),(1000,0),(1100,100),(1000,100),(1000,0),(2000,0)]):
            a=example()
            q=a["schedule"]
            v=q["inventory"]["views"][0]
            v["wires"]=v["wires"][:1]
            v["devices"].pop(1)
            q["inventory"]["cards"].pop(1)
            v["wires"][0]["v"]=[[x,y,0]for x,y in xy]
            v["hits"]=[v["hits"][0],dict(v["hits"][3],edge="10",end=1)]
            q["geometry"].pop("11")
            q["geometry"]["10"].update({"10":[str(x)for x,y in xy],"20":[str(y)for x,y in xy],
                                        "90":[str(len(xy))]})
            q["pools"][0]["edges"]=["10"]
            q["inventory_pin"]=key_of(q["inventory"])
            self.reject(register(a))
