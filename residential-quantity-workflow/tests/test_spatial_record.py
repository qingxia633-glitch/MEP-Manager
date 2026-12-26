"""Synthetic path retention. Quantities are never a coordinate source."""
from copy import deepcopy
from decimal import Decimal as D
import math
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from spatial_record import recover, key_of


def doc():
    s=dict(project_id="P",building="B",floor="3",dwelling="west",drawing_id="S",snapshot="e"*64,
           revision="R",frame="B",parent_path=["C"],space="ModelSpace",unit="mm",datum="project")
    edge=dict(h="A",owner="D",t="LINE",v=[[0,0,0],[1000,0,0]])
    return dict(version=1,scope=s,native=edge,registration=None,design=None,source="b"*64)


def plan():
    return dict(scope=doc()["scope"],route="A",xy_mm=[["0","0"],["1000","0"]],top_m="7",
                steps=[],vertical=None,extras=[],source="a"*64,wire_count=3)


def step(pos,a,b):
    return dict(interval=pos,from_m=a,to_m=b,source="c"*64)


def emit(r):
    return recover(r,key_of(r))


class Spatial(unittest.TestCase):
    def setUp(self):
        self.x=doc()
        self.x["design"]=plan()

    def test_flat_is_not_a_datum(self):
        a=emit(doc())
        self.assertIsNone(a["design"])
        self.assertIsNone(a["installed_axis"])
        self.assertEqual(a["native"]["v"][0][2],0)

    def test_unknown_height(self):
        self.x["design"]["top_m"]=None
        self.assertIsNone(emit(self.x)["design"]["segments"][0]["a"][2])

    def test_shared(self):
        a=emit(self.x)
        self.assertEqual(len(a["design"]["segments"]),1)
        self.assertEqual(D(a["design"]["wire_m"]),3)
        self.assertIsNone(a["design"]["physical_pipe"])

    def test_extra(self):
        self.x["design"]["extras"]=[dict(id="L",m="0.6",source="f"*64)]
        a=emit(self.x)["design"]
        self.assertEqual(D(a["geometry_m"]),1)
        self.assertEqual(D(a["wire_m"]),D("3.6"))
        self.assertEqual(len(a["segments"]),1)
        self.x["design"]["extras"]*=2
        with self.assertRaises(ValueError):
            emit(self.x)

    def test_drop(self):
        self.x["design"]["vertical"]=dict(end=1,to_m="4.3",device="F",source="f"*64)
        a=emit(self.x)["design"]
        self.assertEqual(D(a["geometry_m"]),D("3.7"))
        self.assertEqual(a["segments"][-1]["b"][-1],"4.3")

    def test_steps(self):
        for b,d in (("6.95","1.1"),("6.75","1.5"),("6.65","1.7")):
            self.x["design"]["steps"]=[step(["1/3","1/3"],"7",b),step(["2/3","2/3"],b,"7")]
            self.assertEqual(D(emit(self.x)["design"]["geometry_m"]),D(d))

    def test_step_window(self):
        self.x["design"]["steps"]=[step(["1/3","2/3"],"7","6.75")]
        v=emit(self.x)["design"]
        self.assertFalse(v["located"])
        self.assertEqual(D(v["geometry_m"]),D("1.25"))
        self.assertIsNone(v["segments"][1]["a"][2])

    def test_repeated(self):
        self.x["design"]["steps"]=[step(["1/3","1/3"],"7","6.75")]*2
        with self.assertRaises(ValueError):
            emit(self.x)

    def test_3d(self):
        self.x["native"]["v"][1][2]=250
        self.x["design"]["steps"]=[step(["1/2","1/2"],"7","6.75")]
        with self.assertRaises(ValueError):
            emit(self.x)
        self.x["design"]=None
        self.assertGreater(D(emit(self.x)["native_m"]),1)

    def test_wrong_floor(self):
        self.x["design"]["scope"]["floor"]="1"
        with self.assertRaises(ValueError):
            emit(self.x)

    def test_same_xy(self):
        a,b=doc(),doc()
        for field,val in (("floor","2"),("dwelling","east"),("parent_path",["3"])):
            b=deepcopy(a)
            b["scope"][field]=val
            self.assertNotEqual(emit(a)["id"],emit(b)["id"])

    def test_change_units(self):
        a=doc()
        a["scope"]["unit"]="m"
        self.assertEqual(D(emit(a)["native_m"]),1000)
        a["scope"]["unit"]="page"
        with self.assertRaises(ValueError):
            emit(a)

    def registration(self,axes):
        return dict(source=self.x["scope"],target=dict(self.x["scope"],drawing_id="other",snapshot="2"*64),
                    axes=axes,offset_mm=["100","200"],datum_delta_m="0.25",proof="d"*64)

    def test_rigid(self):
        for axes,x,y in [([[1,0],[0,1]],1100,200),([[0,-1],[1,0]],100,1200),([[-1,0],[0,1]],-900,200)]:
            self.x["registration"]=self.registration(axes)
            a=emit(self.x)
            self.assertEqual(list(map(D,a["design"]["segments"][0]["b"])),[x,y,D("7.25")])
            self.assertEqual(a["native"]["v"][1],[1000,0,0])

    def test_shear(self):
        self.x["registration"]=self.registration([[1,1],[0,1]])
        with self.assertRaises(ValueError):
            emit(self.x)

    def test_arc(self):
        a=doc()
        a["native"]=dict(h="A",owner="D",t="ARC",n=[0,0,1],radius=1000,p=[0,0,0],start=0,end=math.pi/2)
        a["registration"]=self.registration([[-1,0],[0,1]])
        result=emit(a)
        self.assertLess(result["original_segments"][0]["sweep"],0)
        self.assertAlmostEqual(float(result["native_m"]),math.pi/2)

    def test_dogleg_not_replaced(self):
        self.x["native"]=dict(h="A",owner="D",t="LWPOLYLINE",n=[0,0,1],bulges=[0,0],
                              v=[[0,0,0],[0,500,0],[1000,500,0]])
        with self.assertRaises(ValueError):
            emit(self.x)
        self.x["design"]=None
        self.assertEqual(D(emit(self.x)["native_m"]),D("1.5"))

    def test_source_swap(self):
        h=key_of(self.x)
        self.x["native"]["h"]="B1"
        with self.assertRaises(ValueError):
            recover(self.x,h)
        with self.assertRaises(ValueError):
            emit(self.x)
