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


class Admission(unittest.TestCase):
    def refresh(self, a):
        q=a["schedule"]
        inv=q["inventory"]
        for d,c in zip(inv["views"][0]["devices"],inv["cards"],strict=True):
            c["native"]=key_of(d)
        q["inventory_pin"]=key_of(inv)
        return register(a)

    def case(self, i, make=example, native=False, **changes):
        a=make()
        inv=a["schedule"]["inventory"]
        items=inv["views"][0]["devices"] if native else inv["cards"]
        items[i].update(changes)
        return self.refresh(a)

    def reject(self, a):
        with self.assertRaises(ValueError):
            run(a)

    def test_foreign_panel(self):
        self.reject(self.case(0,system="weak"))

    def test_foreign_destination(self):
        for name in ("fire","water","弱电","unknown"):
            self.reject(self.case(1,system=name))

    def test_reviewed_and_unspecified(self):
        for i in (0,1):
            for name in ("power",None):
                self.assertEqual(run(self.case(i,system=name))["materials"]["wire:BV:4"]["m"],"3")

    def test_unselected_device_not_a_veto(self):
        a=self.case(2,system="fire",category="感烟火灾探测器",circuit="WL7")
        self.assertEqual(run(a)["partial"]["WL8"]["edges"],["10"])

    def test_unbound_terminal_circuit(self):
        self.reject(self.case(1,circuit="WL7"))

    def test_foreign_card_semantics(self):
        for i,change in [(0,dict(model="DD")),(0,dict(category="弱电箱")),
                         (1,dict(category="数据插座TD")),(1,dict(model="感烟火灾探测器")),
                         (1,dict(part="火灾报警"))]:
            for make in (socket,example):
                self.reject(self.case(i,make,**change))

    def test_dd_host_and_power_interface(self):
        a=self.case(3,socket,system="weak")
        self.assertEqual(D(run(a)["partial"]["WL2"]["pipe_m"]),5)
        self.reject(self.case(1,socket,system="weak"))
        a["feeds"][0]["arm"]["study"]["weak"]["C"]["installation"]=[]
        self.reject(a)

    def test_wrong_dd_label(self):
        self.reject(self.case(3,socket,True,attributes=[dict(h="AA",k="$TEXT$",v="BE",flags="0")]))

    def test_hidden_and_visible_conflicts(self):
        for k,v in [("A","感烟火灾探测器"),("system","fire"),("circuit","WL7"),("stock","SC50")]:
            attrs=[dict(h="77",k=k,v=v,flags="1"),dict(h="78",k="$TEXT$",v="X1",flags="0")]
            self.reject(self.case(1,native=True,attributes=attrs))
            self.reject(self.case(1,native=True,nested=[["AA","AB",attrs]]))

    def test_native_competing_role(self):
        for change in [dict(layer="EQUIP-消防"),dict(tag="数据插座"),dict(xd={"1001":["linenum"],"1000":["WL7"]})]:
            self.reject(self.case(1,native=True,**change))

    def test_nested_identity(self):
        for child,target,attr in [("0010","F","AA"),("10","F","AA"),("AA","10","AB"),
                                  ("AA","AF","10"),("AA","AF","B")]:
            self.reject(self.case(1,native=True,nested=[[child,target,[dict(h=attr,k="A",v="",flags="1")]]]))

    def test_foreign_layer(self):
        a=example()
        q=a["schedule"]
        q["geometry"]["10"]["8"]=["FIRE-ALARM"]
        q["inventory"]["views"][0]["wires"][0]["layer"]="FIRE-ALARM"
        self.reject(self.refresh(a))

    def test_card_reference_is_not_evidence(self):
        a=example()
        a["schedule"]["inventory"]["cards"][1]["native"]=key_of("new")
        a["schedule"]["inventory_pin"]=key_of(a["schedule"]["inventory"])
        self.reject(register(a))

    def test_system_function(self):
        a=example()
        r=a["schedule"]["rows"][0]
        r["use"]="socket"
        a["feeds"][0]["row"]=key_of(r)
        self.reject(register(a))

    def test_breaker_cannot_hide_specification(self):
        a=example()
        q=a["schedule"]
        r=q["rows"][0]
        r["breaker"]="BV-3x6-RPE32-WC"
        r["traces"][r["breaker"]]=r["traces"].pop("C20")
        q["raw"]["202"]["1"]=[r["breaker"]]
        a["feeds"][0]["row"]=key_of(r)
        self.reject(register(a))

    def test_arm_evidence_binding(self):
        for k in ("reference","datum"):
            a=socket()
            a["feeds"][0]["arm"][k]["source" if k=="reference" else "evidence"]="b"*64
            self.reject(a)

    def test_survey_digest(self):
        a=example()
        a["survey"]["source"]="c"*64
        self.reject(a)

    def test_external_link_aliases(self):
        for a1,a2 in (("CD","0cd"),("C","in"),("in","IN")):
            a=wall()
            a["group"].update(arrivals=[a1],departures=[a2])
            with self.assertRaises(ValueError):
                wall_adjustment(a,key_of(a))

    def test_legacy_deduction_is_scenario_only(self):
        a=wall()
        g=a["group"]
        a["replaces"]=[dict(id=key_of("id"+h),device=h,direction=direction,
            finish_m="9",slab_m="8.9",span=key_of("span"),source=key_of(h),
            floor=g["floor"],group=key_of(g)) for h,direction in [("C","down"),("D","up")]]
        self.assertTrue(wall_adjustment(a,key_of(a))["study_only"])
        g["arrivals"]=[a["replaces"][0]["id"].upper()]
        for x in a["replaces"]:
            x["group"]=key_of(g)
        with self.assertRaises(ValueError):
            wall_adjustment(a,key_of(a))

    def test_competing_pool(self):
        a=example()
        q=a["schedule"]
        t=schedule.Schedule()
        t.q,t.raw=q,q["raw"]
        t.system("WL9",0x300)
        t.system("WL10",0x400)
        q["pools"][0]["edges"]=["10"]
        q["pools"].append(dict(q["pools"][0],edges=["11"],arrows=["A2"],labels=["WL9","WL10"]))
        q["raw"]["A2"]=dict(schedule.proxy(["WL9","WL10"],[800,1200]),**{"5":["A2"]})
        self.reject(register(a))
        # Stop before the outlet. The competing tip alone must still prevent payment.
        v=q["inventory"]["views"][0]
        v["wires"][0]["v"][1]=[900,0,0]
        q["geometry"]["10"]["10"][-1]="900"
        v["hits"]=[x for x in v["hits"] if not (x["device"]=="C" and x["edge"]=="10")]
        self.reject(self.refresh(a))

    def test_wrong_plane(self):
        self.reject(self.case(1,native=True,p=[1000,0,100]))

    def test_repeated_witness_is_not_another_port(self):
        a=socket()
        hits=a["schedule"]["inventory"]["views"][0]["hits"]
        hits.append(deepcopy(hits[1]))
        self.assertEqual(run(self.refresh(a))["materials"],run(socket())["materials"])

    def test_air_port(self):
        def air():
            a=example()
            q=a["schedule"]
            r=q["rows"][0]
            r.update(purpose="空调室外机",use="空调室外机",size="6",pipe="RPE32",laying="FC/WC")
            for k,v in (("厨房插座","空调室外机"),("CC","FC"),("BV-3x4-RPE25-WC","BV-3x6-RPE32-WC")):
                r["traces"][v]=r["traces"].pop(k)
                q["raw"][r["traces"][v][0]]["1"]=[v]
            a["feeds"][0]["row"]=key_of(r)
            return self.refresh(a)
        self.assertEqual(run(air())["materials"]["wire:BV:6"]["m"],"3")
        for k,v in (("model","X7"),("system","fire"),("circuit","WL2")):
            self.reject(self.case(1,air,**{k:v}))

    def test_attribute_as_contact_member(self):
        self.reject(self.case(1,native=True,attributes=[dict(h="EE",k="REMARK",v="",flags="1")]))

    def test_missing_power_role(self):
        self.reject(self.case(1,model=None))

    def test_foreign_nested_definition(self):
        self.reject(self.case(1,native=True,nested=[["A0","F1",[]]]))

    def test_panel_and_feed_plane(self):
        self.reject(self.case(0,native=True,p=[0,0,15]))

    def test_wrong_circuit_in_placement(self):
        self.reject(self.case(1,installation="WL7消防专用"))

    def test_unrelated_unmeasured_port(self):
        a=example()
        q=a["schedule"]
        v=q["inventory"]["views"][0]
        v["hits"]=[h for h in v["hits"] if h["device"]!="D"]
        q["inventory"]["cards"][2]["system"]="weak"
        self.assertEqual(run(self.refresh(a))["partial"]["WL8"]["edges"],["10"])

    def test_competing_material_replay(self):
        a=socket()
        r=run(a)
        r["materials"]["wire:BV:4"]["entries"][0]["circuit"]="WL3"
        with self.assertRaises(ValueError):
            replay(a,key_of(a),r)

    def test_aliased_perimeter_span(self):
        a=wall()
        g=a["group"]
        a["replaces"]=[dict(id=key_of("id"+h),device=h,direction=direction,
            finish_m="9",slab_m="8.9",span=key_of("idC"),source=key_of(h),
            floor=g["floor"],group=key_of(g)) for h,direction in [("C","down"),("D","up")]]
        with self.assertRaises(ValueError):
            wall_adjustment(a,key_of(a))

    def projected(self):
        a=example()
        q=a["schedule"]
        inv=q["inventory"]
        v=inv["views"][0]
        v["devices"].append(dict(v["devices"][-1],h="E",p=[3000,0,0]))
        inv["cards"].append(deepcopy(inv["cards"][-1]))
        v["scope"]["origin"]=a["scope"]["origin"]=[0,0]
        for w in v["wires"]:
            w["local"]=[p[:2] for p in w["v"]]
        loc=dict(scope=dict(v["scope"],sheet="locator",frame="AB",panel=None,panel_ref=None),
                 devices=[],wires=[],hits=[],arrows=[],rows=[])
        for d,c,h in zip(v["devices"],inv["cards"],["90","91","92","93"]):
            d["local"]=d["p"][:2]
            d["transform"]=dict(handle=d["h"],definition="F",insertion=d["p"],base=[0,0,0],
                                rotation=0,normal=[0,0,1],scale=[1,1,1])
            ref=dict(d,h=h,transform=dict(d["transform"],handle=h))
            loc["devices"].append(ref)
            c.update(id=h,native=key_of(ref),aliases=[dict(view="power",h=d["h"])])
        inv["location"]="locator"
        inv["views"].append(loc)
        q["inventory_pin"]=key_of(inv)
        return register(a)

    def test_placement_aliases(self):
        a=self.projected()
        self.assertEqual(run(a)["materials"],run(example())["materials"])
        q=a["schedule"]
        _,left,right,_=q["inventory"]["cards"]
        left["aliases"],right["aliases"]=right["aliases"],left["aliases"]
        q["inventory_pin"]=key_of(q["inventory"])
        self.reject(register(a))

    def test_locator_system_and_database(self):
        for field in ("system","snapshot","parent"):
            a=self.projected()
            q=a["schedule"]
            inv=q["inventory"]
            if field=="system":
                inv["cards"][1]["system"]="fire"
            else:
                inv["views"][1]["scope"][field]="d"*64 if field=="snapshot" else ["BC"]
            q["inventory_pin"]=key_of(inv)
            self.reject(register(a))

    def test_cli_service_conflict(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"case.json"
            for i,name,code in ((0,"weak",2),(1,"fire",2),(1,None,0)):
                a=self.case(i,system=name)
                p.write_text(json.dumps(a),encoding="utf-8")
                r=subprocess.run([sys.executable,"-B",str(Path(__file__).resolve().parents[1]/
                    "power_components.py"),"query",str(p),key_of(a)],capture_output=True)
                self.assertEqual(r.returncode,code)
                if code:
                    self.assertFalse(r.stdout)
                else:
                    self.assertEqual(json.loads(r.stdout),run(a))

    def test_material_circuit_ownership(self):
        for make in (socket,example):
            r=run(make())
            index={e["identity"]:code for code,part in r["partial"].items() for e in part["events"]}
            self.assertTrue(index)
            self.assertEqual(set(index),set(r["locations"]))
            for spec,stock in r["materials"].items():
                for line in stock["entries"]:
                    self.assertEqual(line["circuit"],index[line["event"]])
                    self.assertEqual(line["core"] is None,spec.startswith("pipe:"))

    def test_explicit_foreign_panel_name(self):
        for name in ("弱电箱","DD","FA-01"):
            a=example()
            q=a["schedule"]
            a["scope"]["panel"]=q["inventory"]["views"][0]["scope"]["panel"]=name
            q["rows"][0]["panel"]=name
            q["raw"]["CC"]["1"]=[name]
            a["feeds"][0]["row"]=key_of(q["rows"][0])
            self.reject(self.refresh(a))

    def test_foreign_circuit_series(self):
        a=example()
        q=a["schedule"]
        row=q["rows"][0]
        row["label"]="FA2"
        row["traces"]["FA2"]=row["traces"].pop("WL8")
        q["raw"]["200"]["1"]=["FA2"]
        q["raw"]["A1"]=schedule.proxy(["FA2"],[800])
        q["pools"][0]["labels"]=["FA2"]
        q["inventory"]["views"][0]["arrows"][0]["label"]="FA2"
        a["feeds"][0].update(code="FA2",row=key_of(row))
        self.reject(self.refresh(a))

    def test_alias_shift_cannot_supply_its_own_controls(self):
        a=self.projected()
        q=a["schedule"]
        inv=q["inventory"]
        for v,h in zip(inv["views"],("FF","94")):
            d=deepcopy(v["devices"][-1])
            d.update(h=h,p=[4000,0,0],local=[4000,0])
            d["transform"].update(handle=h,insertion=d["p"])
            v["devices"].append(d)
        inv["cards"].append(dict(inv["cards"][-1],id="94",native=key_of(d),
                                 aliases=[dict(view="power",h="FF")]))
        inv["cards"][1]["system"]="fire"
        for c,h in zip(inv["cards"][1:],["FF","C","D","E"]):
            c["aliases"]=[dict(view="power",h=h)]
        q["inventory_pin"]=key_of(inv)
        self.reject(register(a))

    def test_anchors_are_not_merely_aliases(self):
        for case in ("plane","purpose","layer"):
            a=self.projected()
            q=a["schedule"]
            inv=q["inventory"]
            d=inv["views"][1]["devices"][-1]
            if case=="plane":
                d["p"][2]=d["transform"]["insertion"][2]=999
            if case=="purpose":
                inv["cards"][-1].update(system="fire",category="消防声光报警器",model="DD")
            if case=="layer":
                d["layer"]="FA-ALARM"
            inv["cards"][-1]["native"]=key_of(d)
            q["inventory_pin"]=key_of(inv)
            self.reject(register(a))

    def test_explicit_power_terminology(self):
        for i in range(3):
            self.assertEqual(run(self.case(i,socket,system="强电"))["materials"],run(socket())["materials"])

    def test_empty_layer_suffix_and_foreign_contract(self):
        self.reject(self.case(1,native=True,layer="FA-ALARM$"))
        self.reject(self.case(1,contract="仅弱电线路"))

    def test_owner_as_nested_definition(self):
        a=example()
        v=a["schedule"]["inventory"]["views"][0]
        for d in v["devices"]:
            d["definition"]=d["owner"]
        for hit in v["hits"]:
            hit["path"][1]="2"
        self.reject(self.refresh(a))

    def test_kitchen_insert_template(self):
        for model,category,visible in (("X7","冰箱三孔插座","B"),("X8","油烟机三孔插座","Y"),
                                       ("X9","厨房五孔插座","C")):
            a=example()
            inv=a["schedule"]["inventory"]
            inv["cards"][1].update(model=model,category=category)
            d=inv["views"][0]["devices"][1]
            d.update(tag=model,kind="other",nested=[["30","31",[
                dict(h="32",k="A",v="空调插座",flags="1"),
                dict(h="33",k="$TEXT$",v=visible,flags="0")]]])
            self.assertEqual(run(self.refresh(a))["partial"]["WL8"]["pipe_m"],"1")
            d["nested"][0][2][1]["v"]="CT"
            self.reject(self.refresh(a))
            d["nested"]=[]
            self.reject(self.refresh(a))

    def shared_terminal(self):
        a=example()
        q=a["schedule"]
        t=schedule.Schedule()
        t.q,t.raw=q,q["raw"]
        row=t.system("WL9",0x300)
        q["pools"][0]["edges"]=["10"]
        q["pools"].append(dict(q["pools"][0],edges=["11"],arrows=["A2"],labels=["WL9"]))
        q["raw"]["A2"]=dict(schedule.proxy(["WL9"],[1200]),**{"5":["A2"]})
        v=q["inventory"]["views"][0]
        v["arrows"].append(dict(h="A2",tip=[1200,0,0],label="WL9"))
        a["feeds"].append(dict(a["feeds"][0],code="WL9",first="11",leader="A2",row=key_of(row)))
        return a

    def test_same_terminal_two_outgoings(self):
        a=self.shared_terminal()
        self.reject(self.refresh(a))
        both=deepcopy(a)
        a["feeds"].pop()
        self.reject(self.refresh(a))
        q=both["schedule"]
        v=q["inventory"]["views"][0]
        v["wires"][1]["v"][1]=[1100,0,0]
        q["geometry"]["11"]["10"][-1]="1100"
        v["hits"]=[h for h in v["hits"] if not (h["device"]=="C" and h["edge"]=="11")]
        self.assertEqual(set(run(self.refresh(both))["partial"]),{"WL8","WL9"})

    def test_competition_survives_subdivision(self):
        for gap in (0,10):
            a=self.shared_terminal()
            q=a["schedule"]
            v=q["inventory"]["views"][0]
            for i,(x,new) in enumerate([(900,"12"),(1100,"13")]):
                w=v["wires"][i]
                h=w["h"]
                start=x-gap if i else x+gap
                v["wires"].append(dict(w,h=new,v=[[start,0,0],w["v"][1]]))
                w["v"][1]=[x,0,0]
                q["geometry"][h]["10"][-1]=str(x)
                q["geometry"][new]=dict(q["geometry"][h],**{"5":[new],"10":[str(start),"1000"]})
                q["pools"][i]["edges"].append(new)
                for hit in v["hits"]:
                    if hit["device"]=="C" and hit["edge"]==h:
                        hit["edge"]=new
            for f in a["feeds"]:
                with self.subTest(gap=gap,label=f["code"]):
                    single=self.refresh(dict(a,feeds=[f]))
                    if gap:
                        self.assertEqual(D(run(single)["partial"][f["code"]]["pipe_m"]),D("0.9"))
                    else:
                        self.reject(single)
