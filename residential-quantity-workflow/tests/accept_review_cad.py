"""Opt-in real acceptance. Expects the two registered full books and a fresh raw scan, never a user profile."""
from collections import Counter
from decimal import Decimal as D, localcontext
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import review_cad
from review_routes import make
from trial_app import view


def distance(a,b):
    return sum((D(str(x))-D(str(y)))**2 for x,y in zip(a,b)).sqrt()/1000


class RealDrawing(unittest.TestCase):
    def setUp(self):
        self.v={w["sheet"]:w for w in drawing["views"]}
        self.power=self.v["EW-0037"]
        self.lines={p["edge"]:p for p in self.power["lines"]}

    def test_real_recovery(self):
        self.assertEqual(len(self.lines),46)
        self.assertEqual(Counter(p["area"] for p in self.lines.values()),{"128":24,"96":19,"boundary":3})
        self.assertEqual(self.lines["58F74"]["area"],"boundary")
        self.assertAlmostEqual(self.lines["58F5E"]["length"],.0019,places=6)
        branch={"5924C","5924D","5924E"}
        mapped={p["id"] for h,p in self.lines.items() if h not in branch}
        self.assertEqual(len(mapped),43)
        missing,=review_cad.audit(self.power,mapped)
        self.assertEqual(set(missing),{self.lines[h]["id"] for h in branch})
        mapped.update(missing)
        self.assertFalse(review_cad.audit(self.power,mapped))
        for k in mapped:
            self.assertEqual(review_cad.audit(self.power,mapped-{k}),[[k]])
        self.assertEqual(self.lines["5924C"]["contacts"],[["58ECC"],[]])
        self.assertEqual(self.lines["5924E"]["contacts"],[[],["59248"]])
        for a,b in (("5924C","5924D"),("5924D","5924E")):
            self.assertEqual(self.lines[a]["native"][-1],self.lines[b]["native"][0])
        with localcontext() as ctx:
            ctx.prec=90
            m=sum(distance(*self.lines[h]["native"]) for h in branch)
            self.assertEqual(f"{m:.6f}","1.942695")
            self.assertEqual(f"{m*3:.6f}","5.828084")

    def test_gap_and_transverse(self):
        for a,b,cross,expected in [("58F44","58F45","58F43","1.976352"),
                                   ("58F3E","58F3F","58F6F","1.324229"),
                                   ("58F6F","58F70","58F74","2.980000")]:
            g,=[g for g in self.power["gaps"] if set(g["edges"])=={a,b}]
            self.assertEqual(g["status"],"confirmed")
            self.assertEqual(g["cross"],cross)
            self.assertNotEqual(self.lines[cross]["group"],g["group"])
            self.assertEqual({h for h,l in self.lines.items() if l["group"]==g["group"]},{a,b})
            m=distance(*(self.lines[h]["native"][-end] for h,end in zip(g["edges"],g["ends"])))
            self.assertAlmostEqual(float(m),g["length"],places=12)
            m+=sum(distance(*self.lines[h]["native"]) for h in (a,b))
            self.assertEqual(f"{m:.6f}",expected)

    def test_material_reverse(self):
        report=view(books/"128"/"full")
        scope=report["scope"]
        self.assertEqual(scope["dxf"],drawing["dxf"])
        h=make(report,drawing,False,None,[])
        items=[m for m in h["materials"] if m["kind"]=="水平" and m["edge"] in
               ("58F44","58F45","58F44 / 58F45")]
        self.assertEqual(len(items),12)
        self.assertEqual(sum(m["rule"]=="交叉留白恢复" for m in items),4)
        route,={m["route"] for m in items}
        r,=[s for s in h["routes"] if s["id"]==route]
        self.assertEqual(set(r["edges"]),{"58F3B","58F44","58F45"})
        self.assertEqual(f"{D(r['m']):.6f}","4.159963")
        self.assertEqual(h["totals"],report["totals"])
        self.assertEqual(len(h["materials"]),len(report["materials"]))

    def test_other_views(self):
        v=self.v["EW-0036"]
        self.assertEqual(Counter(l["layer"].split("$")[-1] for l in v["lines"]),
                         {"WIRE-照明":29,"WIRE-动力":18})
        expected={f"{i:X}" for i in [*range(0x58E8F,0x58E9A),*range(0x58EA3,0x58EAC)]}
        self.assertEqual({l["edge"] for l in v["lines"] if l["area"]=="96"},expected)
        self.assertEqual({p["handle"] for w in (v,self.power) for p in w["references"] if p["kind"]=="LWPOLYLINE"},
                         {"58FA5","58FA6"})
        self.assertEqual(v["mirror"]["axis"],17050)
        for household in ("128","96"):
            h=make(view(books/household/"full"),drawing,False,None,[])
            self.assertEqual(h["scope"]["snapshot"],drawing["snapshot"])
            for c in h["circuits"]:
                self.assertTrue(any(t[2]==c["code"] for t in self.v[c["sheet"]]["texts"]))


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("inputs",type=Path)
    parser.add_argument("books",type=Path)
    args=parser.parse_args()
    books=args.books
    drawing=review_cad.scan(args.inputs,books/"128"/"full")
    unittest.main(argv=[sys.argv[0],"-v"])
