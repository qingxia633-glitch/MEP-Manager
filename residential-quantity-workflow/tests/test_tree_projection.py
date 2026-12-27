from copy import deepcopy
from decimal import Decimal as D
import unittest

from test_socket_tree import scheme, bind, key_of, call, S
from tree_projection import bedside, observe
from tree_space import store, recover


def sample():
    a=dict(h="FA",k="A",flags="1",v="空调插座")
    b=dict(h="FB",k="$TEXT$",flags="0",v="CT")
    d=dict(h="C",definition="F",nested=[["12","13",[a,b]]])
    r=dict(instance="20",attrs=[dict(a,h="21"),dict(b,h="22")],
           sheet="legend",source=S,scope="1"*64,labels=["单相二、三极床头柜插座","250V 10A","底边距地0.75m安装"])
    return dict(device=d,legend=r,view="1"*64)


class Projection(unittest.TestCase):
    def test_ct(self):
        x=sample()
        v=bedside(x,key_of(x))
        self.assertEqual(v["height_m"],"0.75")
        self.assertIsNone(v["circuit"])
        self.assertEqual(v["hidden"],"空调插座")

    def test_conflict(self):
        for k,v in (("flags","1"),("k","A"),("v","BG"),("h","FA")):
            x=sample()
            x["device"]["nested"][0][2][1][k]=v
            with self.assertRaises(ValueError):
                bedside(x,key_of(x))

    def test_legend_scope(self):
        for k,v in [("scope",S),("labels",["AC","250V 10A","底边距地0.75m安装"])]:
            x=sample()
            x["legend"][k]=v
            with self.assertRaises(ValueError):
                bedside(x,key_of(x))

    def test_open_trajectory(self):
        t=scheme()
        q=t["view"]
        q["hits"].pop()
        r=observe(q,key_of(q),["10","11","12"])
        self.assertEqual(len(r["open"]),1)
        self.assertIsNone(r["material"])

    def test_frames(self):
        for transform in ([1,0,0,1,0,0],[0,-1,1,0,20,50],[-1,0,0,1,30,0]):
            x=dict(kind="tree",request=scheme(),transform=transform,source=S,unit="m")
            k=key_of(x)
            data=store(x,k)
            self.assertEqual(data,recover(x,k,data))
            self.assertIsNone(data["installed"])
            self.assertEqual(D(data["result"]["pipe_m"]),D("6.9"))
            d=deepcopy(data)
            d["links"][0]["xy"][0][0]="111"
            with self.assertRaises(ValueError):
                recover(x,k,d)

    def test_units(self):
        for unit,scale in [("m",1),("mm",1000)]:
            x=dict(kind="tree",request=scheme(),transform=[1,0,0,1,0,0],source=S,unit=unit)
            data=store(x,key_of(x))
            self.assertEqual(D(data["links"][0]["xy"][1][0]),scale)
            self.assertEqual(D(data["result"]["wire_m"]),D("22.62"))

    def test_scale_rejected(self):
        x=dict(kind="tree",request=scheme(),transform=[1000,0,0,1,0,0],source=S,unit="mm")
        with self.assertRaises(ValueError):
            store(x,key_of(x))
