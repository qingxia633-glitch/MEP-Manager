import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_dwelling_book import case, key_of
from equipment_schedule import inventory, replay


def sample():
    v=case()
    for w in v["wires"]:
        w["owner"]="2"
    cards=[]
    for d in v["devices"]:
        d["owner"]="2"
        cards.append(dict(id=d["h"],native=key_of(d),category=d["kind"],model="X",height=None,
            installation=None,room=None,system="power",circuit=None,part="outlet",
            legend="5"*64,contract=None,aliases=[]))
    return dict(views=[v],location="power",layout="west",dwelling="A",cards=cards)


class Board(unittest.TestCase):
    def test_schedule(self):
        q=sample()
        out=inventory(q,key_of(q))
        self.assertEqual(out["inside"],{"socket":2,"panel":1})
        self.assertTrue(all(x["quantity"] is None for x in out["boxes"]))
        self.assertIsNone(out["formal"])
        self.assertEqual(replay(q,key_of(q),out),out)

    def test_route_recovery(self):
        q=sample()
        out=inventory(q,key_of(q))
        out["views"][0]["observation"]["wires"][0]["v"][0][2]=50
        with self.assertRaises(ValueError):
            replay(q,key_of(q),out)

    def test_candidate_missing(self):
        q=sample()
        q["cards"].pop()
        with self.assertRaises(ValueError):
            inventory(q,key_of(q))

    def test_foreign(self):
        q=sample()
        q["cards"][1]["native"]="e"*64
        with self.assertRaises(ValueError):
            inventory(q,key_of(q))

    def test_duplicate(self):
        q=sample()
        q["views"]*=2
        with self.assertRaises(ValueError):
            inventory(q,key_of(q))

    def test_boundary(self):
        q=sample()
        q["views"][0]["devices"][1]["area"]="boundary"
        q["cards"][1]["native"]=key_of(q["views"][0]["devices"][1])
        out=inventory(q,key_of(q))
        self.assertEqual(out["inside"]["socket"],1)
        self.assertEqual(out["boundary"],{"socket":1})

    def test_another_database(self):
        q=sample()
        q["cards"][1]["aliases"]=[dict(view="other",h="C")]
        with self.assertRaises(ValueError):
            inventory(q,key_of(q))

    def test_trace(self):
        q=sample()
        q["views"][0]["hits"].pop()
        self.assertTrue(inventory(q,key_of(q))["unbound_ends"])

    def test_no_new_rows(self):
        q=sample()
        q["cards"][0]["quantity"]=1
        with self.assertRaises(ValueError):
            inventory(q,key_of(q))

    def test_context(self):
        for k,v in (("floor","5"),("owner","C"),("dwelling","other")):
            q=sample()
            obj=q["views"][0]["devices"][1]
            obj[k]=v
            q["cards"][1]["native"]=key_of(obj)
            with self.subTest(k=k),self.assertRaises(ValueError):
                inventory(q,key_of(q))

    def test_foreign_alias(self):
        q=sample()
        v=case()
        v["scope"].update(sheet="new",snapshot="3"*64)
        v["devices"][1]["area"]="east"
        q["views"].append(v)
        q["cards"][1]["aliases"]=[dict(view="new",h="C")]
        with self.assertRaises(ValueError):
            inventory(q,key_of(q))
