"""Synthetic reviewed inputs. Exercise the public batch and partition boundaries."""
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_building_records as building
import test_quantity_review as material
from quantity_review import rollup


def variation(x, **fields):
    y=deepcopy(x)
    y["unit"]="east"
    for k,v in fields.items():
        for s in (y["scope"],y["routes"][0]["request"]["design"]["scope"],
                  y["review"]["scope"],y["review"]["scope"]["identity"]):
            if k in s:
                s[k]=v
    return y


def position(y,dx,reflect=1):
    s=y["scope"]
    y["reference"]="2"*64
    y["routes"][0]["request"]["registration"]=dict(
        source=s,target=dict(s,frame="FF"),axes=[[reflect,0],[0,1]],
        offset_mm=[dx,0],datum_delta_m="0",proof="3"*64)
    return y


class Identity(unittest.TestCase):
    def setUp(self):
        self.x=building.example()

    def refuse(self,y):
        for order in ((self.x,y),(y,self.x)):
            with self.assertRaises(ValueError):
                building.evaluate(*order)

    def test_label(self):
        y=variation(self.x,dwelling="east")
        self.refuse(y)
        y["unit"]=self.x["unit"]
        self.refuse(y)

    def test_scope(self):
        for k,v in dict(frame="FF",frame_alias="00b",building="new",revision="new",
                        drawing_id="Sheet2",datum="local",project_id="new").items():
            with self.subTest(k=k):
                self.refuse(variation(self.x,**{k.split("_alias")[0]:v}))

    def test_owner(self):
        y=variation(self.x)
        for alias in ("1F","000d"):
            y["routes"][0]["request"]["native"]["owner"]=alias
            self.refuse(y)

    def test_alternative(self):
        y=variation(self.x,snapshot="a"*64,revision="new")
        self.assertEqual(building.evaluate(y)["amounts"],building.evaluate(self.x)["amounts"])
        self.refuse(y)

    def test_database(self):
        y=variation(self.x,drawing_id="Other",snapshot="f"*64,dwelling="east")
        y["reference"]="7"*64
        y["routes"][0]["request"]["source"]="8"*64
        self.assertEqual(building.evaluate(self.x,y)["amounts"]["pipe/PC/20"],"2")

    def test_unlocated(self):
        self.refuse(variation(self.x,parent_path=["AB"]))
        self.refuse(variation(self.x,parent_path=["00c"]))

    def test_insertions(self):
        self.pair()
        for sign in (-1,1):
            y=position(variation(self.x,parent_path=["AB"]),3000,sign)
            y["placement"]="mirrored" if sign==-1 else "normal"
            result=building.evaluate(self.x,y)
            self.assertEqual(result,building.evaluate(y,self.x))
            self.assertEqual(result["amounts"]["wire/BV/2.5"],"6")

    def test_same_occurrence(self):
        self.refuse(position(variation(self.x,parent_path=["AB"]),1000,-1))
        self.refuse(position(variation(self.x),3000))

    def test_floor(self):
        self.refuse(variation(self.x,floor="4"))

    def test_old_comparison(self):
        y=variation(self.x,floor="4")
        y["finish_m"]="9"
        y["routes"][0]["request"]["design"]["top_m"]="12"
        result=building.evaluate(self.x,y)
        self.assertIsNone(result["amounts"])
        self.assertEqual(len(result["units"]),2)

    def test_reviewed_floor(self):
        y=position(variation(self.x,floor="4"),0)
        y["finish_m"]="9"
        y["routes"][0]["request"]["design"]["top_m"]="12"
        y["routes"][0]["request"]["design"]["source"]="6"*64
        position(self.x,0)
        self.x["reference"]="7"*64
        self.x["routes"][0]["request"]["registration"]["proof"]="8"*64
        self.assertEqual(building.evaluate(self.x,y)["amounts"]["wire/BV/2.5"],"6")



    def pair(self,offset=3000):
        position(self.x,0)
        self.x["reference"]="7"*64
        self.x["routes"][0]["request"]["registration"]["proof"]="8"*64
        return position(variation(self.x,parent_path=["AB"]),offset)

    def test_version_renumbering(self):
        y=variation(self.x,revision="next",snapshot="2"*64)
        r=y["routes"][0]["request"]
        r["source"]="3"*64
        r["native"]["h"]=r["design"]["route"]=y["review"]["lines"][0]["owner"]="AA"
        for e in y["review"]["events"]:
            e["owner"]="AA"
        self.assertTrue(building.evaluate(y)["amounts"])
        self.refuse(y)

    def test_no_common_registration(self):
        self.refuse(position(variation(self.x,parent_path=["AB"]),3000))
        for k,v in (("snapshot","5"*64),("revision","new"),("datum","local"),("frame","FA")):
            y=self.pair()
            y["routes"][0]["request"]["registration"]["target"][k]=v
            self.refuse(y)

    def test_same_design_axis(self):
        y=self.pair()
        y["routes"][0]["request"]["design"]["xy_mm"]=[["-2000","0"],["-3000","0"]]
        self.refuse(y)

    def test_drift_is_not_new_location(self):
        y=self.pair(0)
        y["routes"][0]["request"]["registration"]["axes"][0][0]="1.000000000000001"
        self.refuse(y)

    def test_datum_collapse(self):
        self.pair()
        y=position(variation(self.x,floor="4"),0)
        y["finish_m"]="9"
        r=y["routes"][0]["request"]
        r["design"].update(source="6"*64,top_m="12")
        r["registration"]["datum_delta_m"]="-5"
        self.refuse(y)


    def test_shared_component(self):
        y=variation(self.x,dwelling="east")
        r=y["routes"][0]["request"]
        r["native"]["h"]=r["design"]["route"]=y["review"]["lines"][0]["owner"]="AB"
        for e in y["review"]["events"]:
            e["owner"]="AB"
        self.refuse(y)
        r["native"]["v"]=[[1000,1000,0],[1000,0,0]]
        r["design"]["xy_mm"]=[[1000,1000],[1000,0]]
        for e in y["review"]["events"]:
            e["physical"]=e["axis"]="horizontal:AB"
        self.assertEqual(building.evaluate(self.x,y)["amounts"]["pipe/PC/20"],"2")
        for q in (self.x,y):
            d=q["routes"][0]["request"]
            d["design"]["vertical"]=dict(end=1,device="F",to_m="5",source="7"*64)
            v=q["review"]
            v["lines"][0]["vertical"]="F"
            for e in v["events"][:]:
                v["events"].append(building.movement(v["scope"],d["native"]["h"],e["stock"],
                                                     e["model"],e["size"],"drop","F","2",e["n"],"c"*64))
            self.assertEqual(building.evaluate(q)["amounts"]["pipe/PC/20"],"3")
        self.refuse(y)


    def test_shared_label_changes(self):
        y=variation(self.x,dwelling="east")
        r=y["routes"][0]["request"]
        r["native"]["h"]=r["design"]["route"]=y["review"]["lines"][0]["owner"]="AB"
        for e in y["review"]["events"]:
            e["owner"]="AB"
        self.refuse(variation(y,floor="9"))
        r["native"]["v"]=[[1000,1000,0],[1000,0,0]]
        r["design"]["xy_mm"]=[[1000,1000],[1000,0]]
        for e in y["review"]["events"]:
            e["physical"]=e["axis"]="horizontal:AB"
        self.assertEqual(building.evaluate(self.x,y)["amounts"]["pipe/PC/20"],"2")
        for q in (self.x,y):
            d=q["routes"][0]["request"]
            d["design"]["vertical"]=dict(end=1,device="F",to_m="5",source="7"*64)
            v=q["review"]
            v["lines"][0]["vertical"]="F"
            for e in v["events"][:]:
                v["events"].append(building.movement(v["scope"],d["native"]["h"],e["stock"],
                                                     e["model"],e["size"],"drop","F","2",e["n"],"c"*64))
            self.assertEqual(building.evaluate(q)["amounts"]["pipe/PC/20"],"3")
        self.refuse(variation(y,floor="9"))
        self.refuse(variation(y,parent_path=["AB"]))
        for e in y["review"]["events"][2:]:
            e.update(kind="box",physical="box:F",axis="box:F")
        self.assertEqual(building.evaluate(y)["amounts"]["pipe/PC/20"],"3")
        self.refuse(y)

class Partition(unittest.TestCase):
    def setUp(self):
        f=material.Review()
        f.setUp()
        f.q["lines"].append(dict(f.line,owner="AB",circuit="Y"))
        for x,z in ((f.w,"2.5"),(f.p,"20")):
            f.q["events"].append(dict(x,owner="AB",size=z,axis="AB",physical="AB"+x["stock"]))
        self.events=f.report()["rows"]
        self.keys=["model","size","circuit"]

    def test_streams(self):
        orig=rollup(self.events,self.keys)
        self.assertEqual(len(orig),4)
        for fn in (list,tuple,iter,lambda a:(k for k in a)):
            self.assertEqual(rollup(iter(self.events[::-1]),fn(self.keys)),orig)

    def test_safe_partition(self):
        for d in ("project","floor","layout","circuit","stock","unit","device","use","owner","interval"):
            self.assertEqual(len(rollup(self.events,[d])),4)

    def test_bad_dimensions(self):
        for keys in ([],["unit","unit"],["missing"],"model",b"size",{"circuit"},dict(size=1),None,[[]]):
            with self.subTest(k=keys),self.assertRaises(ValueError):
                rollup(self.events,keys)

    def test_alias(self):
        g=iter(self.events)
        with self.assertRaises(ValueError):
            rollup(g,g)

    def test_duplicates(self):
        with self.assertRaises(ValueError):
            rollup(self.events+self.events,self.keys)

    def test_tamper(self):
        for k,bad in (("unit","count"),("size",None),("amount",None),("amount","NaN"),
                      ("amount","1"),("model","unknown"),("stock","socket")):
            with self.subTest(key=k),self.assertRaises(ValueError):
                rollup([dict(self.events[0],**{k:bad})],self.keys)

    def test_yield_aliases(self):
        def stream():
            mutable={}
            for x in self.events:
                mutable.clear()
                mutable.update(x)
                yield mutable
        self.assertEqual(rollup(stream(),self.keys),rollup(self.events,self.keys))

    def test_precision(self):
        v="0."+"1"*122
        z=dict(next(x for x in self.events if x["stock"]=="pipe"),m=v,amount=v)
        self.assertEqual(rollup([z],["size"])[0]["amount"],v)

    def test_two_ledgers(self):
        x=building.example()
        y=deepcopy(x)
        for part in y["review"]["events"]:
            part["physical"]="alt:"+part["physical"]
        events=[]
        for item in (x,y):
            events.extend(next(iter(building.evaluate(item)["units"].values()))["ledger"]["rows"])
        with self.assertRaises(ValueError):
            rollup(events,["owner","circuit"])

    def test_pipe_precision(self):
        import delivery_ledger as dl
        f=material.Review()
        f.setUp()
        e=dict(f.p,m="2."+"1"*180)
        self.assertEqual(dl.audit(f.s,[e],pins=[building.key_of(e)],groups=[])["amounts"]["pipe/PC/25"],e["m"])

    def test_cross_circuit(self):
        f=material.Review()
        f.setUp()
        f.q["lines"].append(dict(f.line,owner="BB",circuit="Y",use="outlet"))
        pipe=dict(f.p,owner="BB")
        f.q["events"].append(pipe)
        f.q["proofs"]=[dict(mode="shared_pipe",parts=list(map(building.key_of,[pipe,f.p])),source="c"*64)]
        ledger=f.report()["rows"]
        self.assertEqual(len(rollup(ledger,["size"])),2)
        with self.assertRaises(ValueError):
            rollup(ledger,["circuit"])
        with self.assertRaises(ValueError):
            rollup(ledger,["interval"])

    def test_proven_parallel_on_one_axis(self):
        f=material.Review()
        f.setUp()
        second=dict(f.w,physical="independent",size="2.5")
        f.q["events"].append(second)
        f.q["proofs"]=[dict(mode="parallel",parts=list(map(building.key_of,[second,f.w])),source="c"*64)]
        groups=rollup(f.report()["rows"],["size"])
        self.assertEqual(sorted(x["amount"] for x in groups),["2.5","7.5","7.5"])

    def test_labelled_alternatives(self):
        f=material.Review()
        f.setUp()
        before=f.report()["rows"]
        for event in f.q["events"]:
            event.update(axis="new"+event["axis"],physical="new"+event["physical"])
        with self.assertRaises(ValueError):
            rollup(before+f.report()["rows"],["owner"])

    def test_orders_equivalent(self):
        f=material.Review()
        f.setUp()
        x=f.report()["rows"]
        f.q["events"].reverse()
        self.assertEqual(x,f.report()["rows"])

    def test_parallel_cannot_reuse_one_design_count(self):
        x=building.example()
        r=x["review"]
        wire=r["events"][1]
        other=dict(wire,physical="parallel",size="4")
        r["events"].append(other)
        r["proofs"]=[dict(mode="parallel",parts=list(map(building.key_of,[wire,other])),source="d"*64)]
        self.assertTrue(material.examine(r,building.key_of(r))["amounts"]["wire/BV/4"])
        with self.assertRaisesRegex(ValueError,"multiple bundles on one design count"):
            building.evaluate(x)
