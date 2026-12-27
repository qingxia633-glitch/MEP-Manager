import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_spatial_record import doc,plan,step
from copy import deepcopy
import unittest

from building_records import batch
from delivery_ledger import movement
from route_intervals import key_of


def example():
    d=doc()
    d["design"]=plan()
    s=d["scope"]
    sc={k:s[k] for k in ("building","floor","dwelling")}
    sc["identity"]={k:s[k] for k in ("project_id","drawing_id","snapshot","space","parent_path")}
    events=[movement(sc,"A",k,m,z,"horizontal","A","1",n,"c"*64)
            for k,m,z,n in [("pipe","PC","20",1),("wire","BV","2.5",3)]]
    lines=[dict(owner="A",system="lamp",circuit="WL1",use="pair",ends=["E","F"],policy="paired",
                steps=[],reserves=[],overlaps=[],reason=None,vertical=None)]
    return dict(unit="west",layout="120",placement="normal",scope=s,finish_m="4",reference="d"*64,
                routes=[dict(request=d,room=None,devices=["E","F"])],
                review=dict(scope=sc,plan="x",layout="120",lines=lines,events=events,proofs=[]),
                gaps=[],connections=[])


def evaluate(*items):
    return batch(list(items),[key_of(x) for x in items])


class Building(unittest.TestCase):
    def setUp(self):
        self.x=example()
        self.y=deepcopy(self.x)

    def test_units(self):
        r=evaluate(self.x)
        self.assertEqual(r["amounts"],{"wire/BV/2.5":"3","pipe/PC/20":"1"})
        self.assertIsNone(r["formal"])

    def test_two_floors(self):
        self.y["scope"]["floor"]=self.y["review"]["scope"]["floor"]="5"
        self.y["routes"][0]["request"]["design"]["scope"]["floor"]="5"
        self.y["routes"][0]["request"]["design"]["top_m"]="12"
        self.y["finish_m"]="9"
        r=evaluate(self.x,self.y)
        self.assertEqual(len(r["units"]),2)
        self.assertEqual(r,evaluate(self.y,self.x))

    def test_repeated(self):
        with self.assertRaises(ValueError): evaluate(self.x,self.x)

    def test_layout_alias(self):
        self.y["layout"]=self.y["review"]["layout"]="x"
        with self.assertRaises(ValueError): evaluate(self.x,self.y)

    def test_scope(self):
        self.x["review"]["scope"]["floor"]="2"
        with self.assertRaises(ValueError): evaluate(self.x)

    def test_missing_pin(self):
        with self.assertRaises(ValueError): batch([self.x],[])

    def test_extra_route(self):
        self.x["routes"].append(self.x["routes"][0])
        with self.assertRaises(ValueError): evaluate(self.x)

    def test_device(self):
        self.x["routes"][0]["devices"]=["E","G"]
        with self.assertRaises(ValueError): evaluate(self.x)

    def test_conductor_count(self):
        self.x["review"]["events"][-1]["n"]=4
        with self.assertRaises(ValueError): evaluate(self.x)

    def test_geometry(self):
        for v in self.x["review"]["events"]:
            v["m"]="0.999999"
        with self.assertRaises(ValueError): evaluate(self.x)

    def test_native(self):
        self.x["review"]=None
        self.x["routes"][0]["request"]["design"]=None
        r=evaluate(self.x)
        self.assertIsNone(r["amounts"])
        self.assertIsNone(next(iter(r["units"].values()))["records"]["A"]["path"]["installed_axis"])

    def test_no_false_height(self):
        self.x["routes"][0]["request"]["design"]["top_m"]=None
        rec=next(iter(evaluate(self.x)["units"].values()))["records"]["A"]
        self.assertIsNone(rec["path"]["design"]["segments"][0]["a"][-1])

    def test_no_fake_box(self):
        m=self.x["review"]
        m["events"].append(movement(m["scope"],"A","wire","BV","2.5","reserve","L","0.3",1,"a"*64))
        m["lines"][0]["reserves"]=["L"]
        with self.assertRaises(ValueError): evaluate(self.x)

    def test_partial(self):
        ledger=self.x["review"]
        p=ledger["events"][0]
        p.update(m="0.5",interval=["0","1/2"],axis="horizontal:one")
        ledger["events"].append(dict(p,physical="other",axis="horizontal:two",interval=["1/2","1"]))
        result=evaluate(self.x)
        self.assertEqual(result["amounts"]["pipe/PC/20"],"1.0")
        self.assertEqual(result["amounts"]["wire/BV/2.5"],"3")

    def test_stair(self):
        self.x["review"]=None
        self.x["routes"][0]["request"]["design"]["steps"]=[step(["1/2","1/2"],"7","6.95")]
        r=next(iter(evaluate(self.x)["units"].values()))
        self.assertEqual(r["records"]["A"]["path"]["design"]["step_m"],"0.05")

    def test_missing_height_evidence(self):
        self.x["finish_m"]="NaN"
        with self.assertRaises(ValueError): evaluate(self.x)

    def test_unknown_endpoint(self):
        self.x["connections"]=[dict(route="F",end=1,floor="5",source="b"*64)]
        with self.assertRaises(ValueError): evaluate(self.x)

    def test_candidate(self):
        self.x["connections"]=[dict(route="A",end=1,floor="5",source="b"*64)]
        r=evaluate(self.x)
        self.assertIsNone(r["actual_connection"])

    def test_device_as_frame(self):
        self.x["routes"][0]["devices"][0]=self.x["review"]["lines"][0]["ends"][0]="B"
        with self.assertRaises(ValueError): evaluate(self.x)

    def test_whitespace(self):
        s=self.y["scope"]
        s["floor"]=self.y["review"]["scope"]["floor"]="3 "
        self.y["routes"][0]["request"]["design"]["scope"]["floor"]="3 "
        with self.assertRaises(ValueError): evaluate(self.x,self.y)

    def test_hidden_drop(self):
        self.x["routes"][0]["request"]["design"]["vertical"]=dict(device="F",end=1,to_m="5",source="d"*64)
        with self.assertRaises(ValueError): evaluate(self.x)

    def test_one_bundle_per_position(self):
        review=self.x["review"]
        w=review["events"][1]
        other=dict(w,physical="alt")
        review["events"].append(other)
        review["proofs"]=[dict(mode="parallel",parts=[key_of(w),key_of(other)],source="e"*64)]
        with self.assertRaises(ValueError): evaluate(self.x)

    def add_pair(self,offset):
        req=self.y["routes"][0]["request"]
        req["design"].update(route="AA",xy_mm=[[str(offset),"0"],[str(offset+1000),"0"]])
        req["native"].update(h="AA",v=[[offset,0,0],[offset+1000,0,0]])
        self.x["routes"]+=self.y["routes"]
        r=self.x["review"]
        r["lines"].append(dict(r["lines"][0],owner="AA"))
        return r

    def test_parallel_not_shared(self):
        r=self.add_pair(3000)
        p=r["events"][0]
        other=dict(p,owner="AA")
        r["events"].append(other)
        r["proofs"]=[dict(mode="shared_pipe",parts=[key_of(p),key_of(other)],source="a"*64)]
        with self.assertRaises(ValueError): evaluate(self.x)

    def test_gap_source(self):
        r=self.add_pair(1250)
        ev=dict(r["events"][1],kind="gap",owner="A+AA",axis="gap:k",physical="gap:k",m="0.25")
        r["events"].append(ev)
        g=dict(id="k",length_m="0.25",material=dict(count=3,model="BV",section_mm2="2.5"),
               review_sha256="b"*64,ends=[dict(route=dict(r["scope"]["identity"],owner="D",handle=h),
               end=e,wcs=[x,0,0])for h,e,x in (("A","end",1000),("AA","start",1250))])
        self.x["gaps"]=[g]
        self.assertEqual(evaluate(self.x)["amounts"]["wire/BV/2.5"],"3.75")
        ev["m"]=g["length_m"]="25"
        with self.assertRaises(ValueError): evaluate(self.x)
        ev["m"]=g["length_m"]="0.25"
        g["ends"][0]["wcs"][0]=900
        with self.assertRaises(ValueError): evaluate(self.x)

    def test_gap_boundaries(self):
        r=self.add_pair(1250)
        ev=dict(r["events"][1],kind="gap",owner="A+AA",axis="gap:k",physical="gap:k",m="0.25")
        r["events"].append(ev)
        g=dict(id="k",length_m="0.25",material=dict(count=3,model="BV",section_mm2="2.5"),
               review_sha256="b"*64,ends=[dict(route=dict(r["scope"]["identity"],owner="D",handle=h),
               end=e,wcs=[x,0,0])for h,e,x in (("A","end",1000),("AA","start",1250))])
        self.x["gaps"]=[g]
        self.assertTrue(evaluate(self.x)["amounts"])
        for scenario in ("level","bool","axis","transform","vertical"):
            trial=deepcopy(self.x)
            req=trial["routes"][1]["request"]
            if scenario=="level":
                req["design"]["top_m"]="12"
            if scenario=="bool":
                trial["gaps"][0]["ends"][0]["wcs"][-1]=False
            if scenario=="axis":
                trial["review"]["events"][-1]["axis"]="k"
            if scenario=="vertical":
                req["design"]["vertical"]=dict(end=0,device="E",to_m="6",source="b"*64)
                trial["review"]["lines"][-1]["vertical"]="E"
            if scenario=="transform":
                s=req["scope"]
                req["registration"]=dict(source=s,target=dict(s,frame="FF"),axes=[[1,0],[0,1]],
                                          offset_mm=[1,0],datum_delta_m="0",proof="c"*64)
            with self.subTest(scenario=scenario),self.assertRaises(ValueError): evaluate(trial)

    def test_renamed_unit(self):
        self.y["unit"]="another"
        with self.assertRaises(ValueError): evaluate(self.x,self.y)
