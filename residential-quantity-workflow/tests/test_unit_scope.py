import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dwelling_inventory import validated_anchor


class Locator(unittest.TestCase):
    def setUp(self):
        self.panels = {"E":[105,0,0],"F":[130,0,0]}
        root = dict(btr="A",h="1",p=[100,0,0],s=[1,1,1],base=[0,0,0],r=0,n=[0,0,1])
        self.tags = [dict(owner="A",h=k,p=[p,1,0],at=[dict(h=k+"1",owner=k,v="T",k="DPT.TYP.")])
                     for k,p in zip("BCD",(3,27,90))]
        self.capture = dict(root_insert=root,label_instances=self.tags,control_transforms=[],label_path=["1"])

    def select(self,key,panel="E"):
        return validated_anchor(self.capture,dict(panel=panel,label_path=["1",key],apartment="T"),self.panels,{})

    def test_near(self):
        self.assertEqual(self.select("B"),"E")
        self.assertEqual(self.select("C","F"),"F")

    def test_distant_same_name(self):
        with self.assertRaises(ValueError):
            self.select("D")

    def test_cross(self):
        with self.assertRaises(ValueError):
            self.select("C")

    def test_equidistant(self):
        self.tags[2]["p"]=self.tags[0]["p"]
        with self.assertRaises(ValueError):
            self.select("B")

    def test_instance_transform(self):
        self.capture["root_insert"]["p"][0] += 45
        with self.assertRaises(ValueError):
            self.select("C","F")

    def test_mirrored_inputs(self):
        self.capture["root_insert"].update(s=[-1,1,1],p=[135,0,0])
        self.assertEqual(self.select("B","F"),"F")
        with self.assertRaises(ValueError):
            self.select("B")

    def test_hidden_attribute(self):
        self.tags[0]["at"][0]["hidden"]=True
        self.capture.update(label_instances=self.tags[:1],frame={})
        with self.assertRaises(ValueError):
            validated_anchor(self.capture,dict(panel="E",label_path=["1","B"],apartment="T"),
                             {"E":self.panels["E"]},{})

    def test_both_modes(self):
        from dwelling_inventory import memberships
        with self.assertRaises(ValueError):
            memberships(dict(self.capture,window=[0,0,40,40]),dict(panel="E",window=[0,0,20,20]),{},{},{},{})

    def test_wrong_plane(self):
        self.tags[0]["p"][2]=30
        with self.assertRaises(ValueError):
            self.select("B")

    def test_singleton(self):
        self.capture.update(frame={},label_instances=self.tags[:1],window=[0,0,200,200],
                            device_instances=[dict(p=[105,0,0],owner="2")])
        self.capture["root_insert"]["owner"]="2"
        loc = dict(panel="E",label_path=["1","B"],apartment="T")
        self.assertEqual(validated_anchor(self.capture,loc,{"E":self.panels["E"]},{}),"E")
        self.capture["root_insert"]["owner"]="99"
        with self.assertRaises(ValueError):
            validated_anchor(self.capture,loc,{"E":self.panels["E"]},{})
