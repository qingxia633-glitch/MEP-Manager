"""Independent negative evidence for the four optional queries."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_conduit_sections as pipe
import test_supply_sections as supply
import test_spatial_record as spatial
import spatial_record
import test_leader_target as leaders


class Scope(unittest.TestCase):
    def test_duplicate_path(self):
        for path in (["F", "00f"], ["D"]):
            with self.assertRaises(ValueError):
                pipe.assess([dict(pipe.citation(), path=path)])

    def test_material_disagreement(self):
        for kw in [dict(owner="0"), dict(model="BAD"), dict(size="0")]:
            with self.assertRaises(ValueError):
                pipe.assess([pipe.citation()], debit=pipe.event(**kw))

    def test_wrong_method(self):
        self.assertIsNone(pipe.assess([pipe.citation()], debit=pipe.event(kind="drop"))["design_m"])

    def test_disclosure(self):
        notes=[pipe.citation("SC15/SC20","alternative","pending"),pipe.citation("TC20","table","pending",source="B")]
        self.assertEqual(pipe.assess(notes)["parts"][0]["candidates"],["SC15","SC20","TC20"])

    def test_fractional_review(self):
        e=pipe.event(m="2")
        r=pipe.assess([pipe.citation(interval=("0","7/9"))],debit=e)
        length=r["parts"][0]["eligible_m"]
        self.assertEqual(r["parts"][0]["fraction_m"],"14/9")
        x=pipe.move(m=length,interval=["0","7/9"])
        self.assertTrue(pipe.dl.audit(pipe.scope(),[x],pins=[pipe.key_of(x)])["amounts"])

    def test_straight_identity(self):
        for kw in [dict(parent_path=["A"]),dict(frame="A"),dict(frame="D"),dict(parent_path=["1","01"])]:
            d=leaders.request()
            d["scope"].update(kw)
            d["context"]["scope"].update(kw)
            with self.assertRaises(ValueError):
                leaders.run(d)

    def test_stable_result(self):
        d=leaders.request()
        a=leaders.run(d)
        d["scope"]["project_id"]="changed"
        self.assertEqual(a["scope"]["project_id"],"P")

    def test_section(self):
        for bad in [dict(length_mm="-1"),dict(start=["1","2","3"]),dict(end=["0","0","0"])]:
            x=supply.Supply()
            x.setUp()
            x.row["projection"]["sections"][0].update(bad)
            with self.assertRaises(ValueError):
                supply.run(x.data)

    def test_no_geometry(self):
        x=supply.Supply()
        x.setUp()
        for p in x.row["projection"]["sections"]:
            for k in ("start","end","length_mm"):
                p.pop(k,None)
        self.assertIsNone(supply.run(x.data)["if_follow_m"])

    def test_missing_source(self):
        for src in [[None],[" "]]:
            x=supply.Supply()
            x.setUp()
            x.row["projection"]["events"][0]["sources"]=src
            with self.assertRaises(ValueError):
                supply.run(x.data)

    def test_issues(self):
        x=supply.Supply()
        x.setUp()
        x.row["projection"]["issues"]=["foreign_frame"]
        self.assertIsNone(supply.run(x.data)["if_follow_m"])

    def test_different_top(self):
        x=supply.Supply()
        x.setUp()
        x.data["survey"][1]["projection"]["sections"][0].update(top_mm="950")
        self.assertIsNone(supply.run(x.data)["if_follow_m"])

    def test_pair(self):
        for bad in [["12","34"],[{"1":1,"2":2},["4","2"]]]:
            d=spatial.doc()
            d["design"]=dict(spatial.plan(),xy_mm=bad)
            with self.assertRaises(ValueError):
                spatial.emit(d)

    def test_aliases(self):
        for k,v in [("sheet","other"),("project","other"),("h","B"),("owner","B")]:
            d=spatial.doc()
            d["native"][k]=v
            with self.assertRaises(ValueError):
                spatial.emit(d)

    def test_device(self):
        for h in ("B","00C","D"):
            d=spatial.doc()
            d["design"]=dict(spatial.plan(),vertical=dict(end=0,to_m="3",source="a"*64,device=h))
            with self.assertRaises(ValueError):
                spatial.emit(d)


    def test_multi_wire(self):
        a,b=pipe.move("1","wire",n=2),pipe.move("2","wire",n=3)
        trunk=pipe.move("3")
        def call(pairs,rows=None):
            inputs=[pipe.scope(),rows or [trunk,a,b],[pipe.group([a,b],"parallel")],pairs]
            return spatial_record.occupancy(*inputs,pipe.key_of(inputs))
        links=[dict(pipe="3",bundle=pipe.key_of(x),source="c"*64) for x in (a,b)]
        v=call(links)
        self.assertEqual(len(v["pipes"]),1)
        self.assertEqual(len(v["pipes"]["3"]["occupants"]),2)
        self.assertEqual(len(call([])["unassigned"]),2)
        with self.assertRaises(ValueError):
            call(links*2)
        with self.assertRaises(ValueError):
            call(links,[trunk,trunk,a,b])
        with self.assertRaises(ValueError):
            call(links,[dict(trunk,axis="other"),a,b])

    def test_reused_handle(self):
        for kw in [dict(handles=["01"]),dict(frame="1"),dict(path=["1"])]:
            with self.assertRaises(ValueError):
                pipe.assess([dict(pipe.citation(),**kw)])

    def test_no_support_identity(self):
        x=supply.Supply()
        x.setUp()
        p=x.row["projection"]
        p["sections"][1]["support"]=[None]
        p["events"][0]["support"]=None
        with self.assertRaises(ValueError):
            supply.run(x.data)

    def test_interval_link(self):
        p=pipe.move(interval=["0","1/2"])
        b=pipe.move("00a","wire",interval=["2/4","0"])
        def call(bundle,shared=False):
            other=dict(p,owner="B")
            rows=[p,bundle]+([other] if shared else [])
            links=[dict(pipe=p["physical"],bundle=pipe.key_of(bundle),source="c"*64)]
            inputs=[pipe.scope(),rows,[pipe.group([p,other])] if shared else [],links]
            return spatial_record.occupancy(*inputs,pipe.key_of(inputs))
        self.assertFalse(call(b)["unassigned"])
        self.assertFalse(call(dict(b,owner="B"),True)["unassigned"])
        for shared,h in [(True,"B"),(False,"00a")]:
            with self.assertRaises(ValueError):
                call(dict(b,owner=h,interval=["1/2","1"]),shared)

    def test_self_registration(self):
        x=spatial.Spatial()
        x.setUp()
        r=x.registration([[1,0],[0,1]])
        r["target"]=dict(x.x["scope"],frame="00b",parent_path=["00c"])
        with self.assertRaises(ValueError):
            spatial.emit(dict(x.x,registration=r))

    def test_hidden_dxf(self):
        d=spatial.doc()
        d["native"].update(t="LWPOLYLINE",n=[0,0,1],bulges=[0,0])
        for k,v in {"70":"1","67":"1","410":"Layout1","60":"1","230":"-1"}.items():
            d["native"]["raw_codes"]={"0":["LWPOLYLINE"],"5":["A"],"330":["D"],"10":["0","1000"],"20":["0","0"],k:[v]}
            with self.assertRaises(ValueError):
                spatial.emit(d)

    def test_registered_symbolic_station(self):
        from route_intervals import _wall_features
        from dwelling_inventory import index
        rows=[dict(h=str(i)) for i in range(3)]
        self.assertEqual(list(_wall_features(rows,"reference walls")),["0","1","2"])
        for bad in (rows+[dict(h="0")],rows+[dict(h="00")],[dict(h="A"),dict(h="00a")]):
            with self.assertRaises(ValueError):
                _wall_features(bad,"reference walls")
        with self.assertRaises(ValueError):
            _wall_features(rows,"D1")
        with self.assertRaises(ValueError):
            index(rows)
        with self.assertRaises(ValueError):
            _wall_features(iter(rows),"reference walls")

    def test_codes(self):
        d=spatial.doc()
        d["native"].update(t="LWPOLYLINE",z=0,n=[0,0,1],bulges=[0,0],closed=False)
        good={"0":["LWPOLYLINE"],"5":["A"],"330":["D"],"10":["0","1000"],"20":["0","0"]}
        d["native"]["raw_codes"]=good
        self.assertEqual(spatial.emit(d)["native_m"],"1")
        for k,v in {"0":["LINE"],"5":["AA"],"330":["1"],"10":["0","1001"],"38":["1"]}.items():
            d["native"]["raw_codes"]={**good,k:v}
            with self.assertRaises(ValueError):
                spatial.emit(d)
