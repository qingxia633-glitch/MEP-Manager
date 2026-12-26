"""Target evidence is never a measured scope."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_reserved_conduit import fixture
from leader_target import query, key_of


def request(x=25,y=1,text="预留1xRPE25 CC WC"):
    scope,edges,notes=fixture(text,x,y)
    scope.update(project_id="P",revision="B",frame="FA",dwelling="X",parent_path=[],floor="F",building="B")
    return dict(scope=scope,edges=edges,annotation=notes[0],context=dict(scope=scope.copy(),
                scale=50,clear=True,mirrored=False,endpoint="unclassified",target="A",domain=["A"]))


def run(d):
    return query(d,key_of(d))


class TestTarget(unittest.TestCase):
    def test_on(self):
        v=run(request(y=0))
        self.assertEqual(v["status"],"direct")
        self.assertEqual(v["candidate"],"A")
        self.assertIsNone(v["pipe_m"])

    def test_short(self):
        v=run(request())
        self.assertEqual(v["status"],"short")
        self.assertIsNone(v["interval"])
        self.assertEqual(v["nearest"]["distance_mm"],"1")

    def test_past(self):
        v=run(request(y=-1))
        self.assertEqual(v["status"],"overshoot")
        self.assertLess(float(v["nearest"]["along_mm"]),0)
        self.assertTrue(v["nearest"]["shaft_hit"])

    def test_finite_only(self):
        self.assertIsNone(run(request(x=81))["candidate"])

    def test_arrow_reversed(self):
        d=request()
        for k in ("10","20"):
            d["annotation"]["raw"][k].reverse()
        self.assertNotEqual(run(d)["status"],"short")

    def test_other_line(self):
        d=request()
        d["edges"].append(dict(h="1",owner="D",t="LINE",v=[[0,1,0],[80,1,0]]))
        self.assertIsNone(run(d)["candidate"])

    def test_parallel_tie(self):
        d=request()
        d["edges"].append(dict(h="1",owner="D",t="LINE",v=[[0,2,0],[80,2,0]]))
        self.assertIsNone(run(d)["candidate"])

    def test_wrong_body(self):
        d=request()
        d["annotation"]["text"]["5"]=["F"]
        with self.assertRaises(ValueError):
            run(d)

    def test_negative(self):
        for text in ["禁止预留管","预留管，另穿线","本段预留管","本段穿线","仅留接线盒"]:
            v=run(request(y=0,text=text))
            self.assertIsNone(v["candidate"])
            self.assertIsNone(v["pipe_m"])

    def test_scope(self):
        for k in ("revision","frame","dwelling","floor","snapshot"):
            d=request()
            d["context"]["scope"][k]="other"
            with self.assertRaises(ValueError):
                run(d)

    def test_view(self):
        for kw in [dict(clear=False),dict(mirrored=True),dict(endpoint="region"),dict(endpoint="device")]:
            d=request()
            d["context"].update(kw)
            self.assertIsNone(run(d)["candidate"])

    def test_paper_scale(self):
        d=request()
        d["context"]["scale"]=100
        v=run(d)
        self.assertEqual(v["nearest"]["paper_mm"],"0.01")
        d["scope"]["unit"]="cm"
        d["context"]["scope"]["unit"]="cm"
        with self.assertRaises(ValueError):
            run(d)

    def test_rotate(self):
        d=request()
        a=d["annotation"]["raw"]
        a["10"],a["20"]=[str(500-int(y)) for y in a["20"]],a["10"]
        d["edges"][0].update(v=[[500,0,0],[500,80,0]],h="A9")
        d["context"].update(domain=["A9"],target="A9")
        self.assertEqual(run(d)["candidate"],"A9")

    def test_unreviewed(self):
        d=request()
        pin=key_of(d)
        d["context"]["domain"]=[]
        with self.assertRaises(ValueError):
            query(d,pin)
        self.assertIsNone(run(d)["candidate"])
