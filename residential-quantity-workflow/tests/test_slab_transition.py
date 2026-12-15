"""Independent synthetic fixtures for the file-bound public query."""
import copy
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from decimal import Decimal as D

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from route_intervals import key_of
from slab_transition import query


def box(x, right, low=-1000, high=1000):
    return [[x, low], [right, low], [right, high], [x, high]]


def slab(name, x, right, z, thickness=120):
    return dict(id=name, kind="slab", vertices=box(x, right), locator="plan/" + name,
                thickness_mm=thickness, tops=[dict(kind="structural_top", zone=name,
                datum="local", unit="mm", value=str(z), locator="table/" + name)])


def beam(x=2300, y=2700):
    return dict(id="girder", kind="downstand", locator="support/2",
                vertices=[[x,-700], [x,700], [y,700], [y,-700]])


class Transition(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.geo = dict(h="F", owner="2", v=[[0,0,0], [5000,0,0]], t="LINE",
                        xd={"linst":[{"v":"CC","code":1000}]})
        self.ed = self.write("e.dwg", "electric")
        self.sd = self.write("s.dwg", "structure")
        identity = dict(project_id="S", drawing_id="E", snapshot=self.ed["sha256"],
                        space="ModelSpace", parent_path=[])
        self.ident = dict(identity, handle="F", owner="2")
        tags = {k:k for k in ("drawing_id","building","revision","unit")}
        self.drawing = dict(identity, building="block", revision="A", unit="mm", frame_tags=tags)
        frame = dict(h="B", att=[dict(k=k, v=self.drawing[k], owner="B") for k in tags])
        self.survey = dict(identity, frame=frame, all_wire_edges=[self.geo])
        self.scope = dict(identity=identity, building="block", revision="A", dwelling="east",
                          floor="3", slab_level="4", datum="local", structure=dict(
                              snapshot=self.sd["sha256"], drawing_id="S1", revision="C",
                              parent_path=["FF"], space="ModelSpace"))
        self.window=[-4000,-5000,9000,5000]
        self.more_pins=[]
        self.selectors=dict(structure="structure")
        self.reg = dict(source_instance_path=["A"], target_instance_path=["B"],
                        fit=[], holdout=[])
        self.domain = box(-500,5500,-3600,3600)
        self.set_controls()
        self.atlas = dict(version=1, scope=self.scope, unit="mm", structure=self.sd,
                          origin_mm=[0,0], frame_locator="plan/FF", source_path=["A"],
                          target_path=["B"], zones=[slab("a",-100,2500,3000),slab("b",2500,5100,2750)])
        self.case = dict(version=1, scope=self.scope, identity=self.ident, scenario="overhead",
                         basis="schedule/fixture", mode="along_slab", risks=[], holds=[],
                         ledger_complete=True, components=[])

    def set_controls(self):
        n = 0
        for group in ("fit", "holdout"):
            self.reg[group] = []
            for p in self.domain:
                n += 1
                v = dict(native_handle=str(n), xy=p)
                self.reg[group].append(dict(source=v, target=v.copy(), signature=str(n),
                                            residual_target_mm=0, reverse_error_mm=0))

    def write(self, name, obj):
        data = json.dumps(obj, allow_nan=False).encode()
        (self.root/name).write_bytes(data)
        return dict(path=name, sha256=hashlib.sha256(data).hexdigest())

    def inputs(self):
        matrix = [[1,0,0],[0,1,0],[0,0,1]]
        controls = dict(project="S", floor="3", registration_tests=dict(structure=self.reg),
                        source_dwg_hashes={k:dict(observed_sha256=v["sha256"]) for k,v in
                         [("electrical-architectural-underlay",self.ed),("structural-standard-plan",self.sd)]})
        binding = dict(source_path=["A"], target_path=["B"], matrix=matrix, inverse=matrix,
                       holdout_hull=self.domain, holdout_max_mm=0, scale=1)
        sp = dict(source_dwg_hashes=controls["source_dwg_hashes"],electric_snapshot=self.ed["sha256"], source_spatial=self.write("points", controls),
                  bound_transforms=dict(structure=binding))
        pins = dict(dwg=self.ed, spatial=self.write("reg",sp), survey=self.write("native",self.survey))
        manifest = self.write("project",dict(version=1,drawing=self.drawing,sources=pins,
                              dwellings=dict(east=dict(floors=["3"],locator=dict(window=self.window))),
                              registration_sources=[self.ed,self.sd,sp["source_spatial"]]+self.more_pins,registration_selectors=self.selectors))
        atlas = self.write("structure",dict(self.atlas,manifest_sha256=manifest["sha256"]))
        case = self.write("path",dict(self.case,native_sha256=key_of(self.geo),atlas_sha256=atlas["sha256"]))
        p = self.write("request",dict(version=1,scope=self.scope,manifest=manifest,atlas=atlas,case=case))
        return self.root/"request",p["sha256"],self.ident

    def inspect(self):
        r = query(*self.inputs())
        self.assertTrue(r["grants"])
        self.assertTrue(all(x is None for x in r["grants"].values()))
        self.assertEqual(r["identity"], self.ident)
        return r

    def verified(self, order, steps, total, excluded=0):
        r = self.inspect()
        self.assertEqual(r["issues"], [])
        self.assertEqual(r["status"], "verified")
        self.assertEqual(r["sequence"], order)
        self.assertEqual(len(r["events"]), len(steps))
        self.assertEqual([D(e["delta_mm"]) for e in r["events"]], list(map(D, steps)))
        self.assertEqual([D(e["absolute_mm"]) for e in r["events"]], [abs(D(s)) for s in steps])
        self.assertTrue(all(e["sources"] and e["interval"] and e["event_id"] for e in r["events"]))
        self.assertEqual(len(set(e["event_id"] for e in r["events"])), len(steps))
        cumulative = sum(abs(D(s)) for s in steps)
        self.assertEqual(D(r["cumulative_mm"]), cumulative)
        self.assertEqual(D(r["included_mm"]), excluded)
        self.assertEqual(D(r["additional_mm"]), cumulative-excluded)
        self.assertEqual(D(r["trial_mm"]), D(total))
        return r

    def held(self, code):
        r = self.inspect()
        self.assertIn(code,r["issues"])
        self.assertIsNone(r["trial_mm"])
        self.assertIsNone(r["additional_mm"])
        return r

    def poly(self, xs):
        self.geo.update(t="LWPOLYLINE",v=[[x,0,0] for x in xs],n=[0,0,1],bulges=[0]*(len(xs)-1))

    def test_same_zone(self):
        self.atlas["zones"] = [slab("a",-10,5010,0)]
        self.verified(["a"],[],5000)

    def test_downstand(self):
        self.atlas["zones"]=[slab("a",-10,2500,0),slab("b",2500,5010,0),beam()]
        self.assertEqual(self.verified(["a","b"],[0],5000)["events"][0]["support"],"girder")

    def test_thickness_only(self):
        self.atlas["zones"]=[slab("a",-10,2500,0,95),slab("b",2500,5010,0,170)]
        self.verified(["a","b"],[0],5000)

    def test_fifty(self):
        self.atlas["zones"][1]["tops"][0].update(value="2950")
        self.verified(["a","b"],[-50],5050)

    def test_down(self):
        self.verified(["a","b"],[-250],5250)

    def test_offset(self):
        self.atlas["zones"][1]["tops"][0].update(unit="m",value="3.000",
                offset=dict(unit="m",value="-0.350",locator="legend/1"))
        self.verified(["a","b"],[-350],5350)

    def test_up(self):
        self.atlas["zones"][1]["tops"][0]["value"]="3350"
        self.verified(["a","b"],[350],5350)

    def island(self,z):
        self.atlas["zones"]=[dict(slab("a",-1,5001,0),exclude=["b"]),slab("b",1200,3800,z)]

    def test_return_350(self):
        self.island(-350)
        self.verified(["a","b","a"],[-350,350],5700)

    def test_return_250(self):
        self.island(-250)
        self.verified(["a","b","a"],[-250,250],5500)

    def test_fractional_height_short_span(self):
        self.island("-0.001")
        self.atlas["zones"][1]["vertices"]=box(1,1.000000001)
        self.verified(["a","b","a"],["-0.001","0.001"],"5000.002")

    def test_direction_and_order(self):
        self.atlas["zones"]=[slab("a",-10,40,0),slab("b",40,85,50),
                             slab("c",85,99,-250),slab("d",99,5010,-200)]
        r=self.verified(list("abcd"),[50,-300,50],5400)
        self.atlas["zones"].reverse()
        self.assertEqual(self.inspect()["events"],r["events"])
        self.geo["v"].reverse()
        self.verified(list("dcba"),[-50,300,-50],5400)

    def test_collinear_vertices(self):
        self.poly([0,37,93,2500,2502,5000])
        r=self.verified(["a","b"],[-250],5250)
        self.assertEqual(r["events"][0]["interval"],[[2,"1"],[3,"0"]])

    def test_same_coordinates_revisited(self):
        self.poly([0,5000,0,5000])
        self.verified(list("abab"),[-250,250,-250],15750)

    def test_rigid_rotation_translation(self):
        for p in self.atlas["zones"]:
            p["vertices"]=[[120-y,x-2700]for x,y in p["vertices"]]
        self.geo.update(v=[[120,-2700,0],[120,2300,0]])
        self.verified(["a","b"],[-250],5250)

    def test_tangent_vertex(self):
        self.island(99)
        self.atlas["zones"][1]["vertices"]=[[20,0],[30,50],[10,50]]
        self.assertTrue(self.verified(["a"],[],5000)["contacts"])

    def test_boundary_run(self):
        self.island(-50)
        self.atlas["zones"][1]["vertices"]=box(20,100,0,100)
        self.held("boundary_run")

    def test_endpoint_on_edge(self):
        self.geo["v"][1][0]=2500
        r=self.verified(["a"],[],2500)
        self.assertTrue(r["contacts"])

    def test_common_vertex(self):
        self.atlas["zones"]=[dict(slab(str(i),l,r,i*10),vertices=box(l,r,b,t))for i,(l,r,b,t)in
                enumerate([(-1,2500,0,800),(2500,5001,0,800),(-1,2500,-800,0),(2500,5001,-800,0)])]
        self.geo["v"]=[[0,-500,0],[5000,500,0]]
        r=self.inspect()
        self.assertEqual(r["sequence"],["2","1"])
        self.assertEqual(len(r["events"]),1)
        self.assertEqual(D(r["events"][0]["delta_mm"]),-10)

    def test_arc_crossing(self):
        self.poly([0,5000])
        self.geo["bulges"]=[1]
        for z in self.atlas["zones"]:
            z["vertices"]=[[x,y*3] for x,y in z["vertices"]]
        r=self.inspect()
        self.assertEqual(len(r["events"]),1)
        self.assertAlmostEqual(float(r["trial_mm"]),math.pi*2500+250)
        self.assertEqual(r["sections"][0]["u"],["0","1/2"])

    def test_major_minor(self):
        self.poly([2000,3000])
        self.atlas["zones"]=[dict(slab("a",0,5000,0),vertices=box(0,5000,-2000,2000),exclude=["b"]),
                             dict(slab("b",1500,3500,-40),vertices=box(1500,3500,-1500,-600))]
        for b,order,n in [(2,["a","b","a"],2),(.5,["a"],0),(-2,["a"],0)]:
            self.geo["bulges"]=[b]
            r=self.inspect()
            self.assertEqual(r["sequence"],order)
            self.assertEqual(len(r["events"]),n)
            self.assertGreater(D(r["horizontal_mm"]),1000)

    def test_arc_tangent(self):
        self.geo={k:self.geo[k]for k in ("h","owner","xd")}
        self.geo.update(t="ARC",n=[0,0,1],radius=1000,p=[2500,0,0],start=0,end=math.pi)
        self.survey["all_wire_edges"]=[self.geo]
        self.island(-20)
        self.atlas["zones"][0]["vertices"]=box(-10,5010,-1900,1900)
        self.atlas["zones"][1]["vertices"]=box(1300,3700,1000,1500)
        self.assertEqual(self.inspect()["sequence"],["a"])

    def test_outside_control(self):
        self.domain=box(200,5100)
        self.set_controls()
        self.held("outside_registration")

    def test_void(self):
        self.atlas["zones"].pop()
        self.held("uncovered")

    def test_overlap(self):
        self.atlas["zones"][1]["vertices"]=box(2000,5100)
        self.held("overlap")

    def test_missing_height(self):
        self.atlas["zones"][1]["tops"]=[]
        self.held("missing_top")

    def test_conflict(self):
        v=self.atlas["zones"][1]["tops"]
        v.append(dict(v[0],value="23",locator="detail/c"))
        self.held("conflicting_top")

    def test_one_sided(self):
        self.atlas["zones"].append(beam(2400,5010))
        self.held("support_endpoint")

    def test_ordinary_beam_not_transition(self):
        self.atlas["zones"].append(beam())
        self.held("support_unproven")

    def test_confirmed_transition(self):
        self.atlas["zones"].append(dict(beam(),kind="interface"))
        self.verified(["a","b"],[-250],5250)

    def test_candidate_only(self):
        self.case["mode"]="projection"
        r=self.held("laying_unconfirmed")
        self.assertEqual(D(r["cumulative_mm"]),250)

    def test_holds(self):
        self.case.update(holds=["upstand"],risks=["truss"])
        self.assertEqual(self.held("upstand")["risks"],["truss"])

    def test_ledger_missing(self):
        self.case.update(ledger_complete=False)
        self.held("ledger_incomplete")

    def component(self, kind="included", **kw):
        row=dict(kind=kind,source="schedule/6",unit="mm",value="-250",
                 interval=[[0,"1/2"],[0,"1/2"]],before="a",after="b")
        self.case["components"].append(dict(row,**kw))

    def test_included(self):
        self.component()
        self.verified(["a","b"],[-250],5250,250)

    def test_partial_inclusion_with_revisit(self):
        self.poly([0,5000,0])
        self.component()
        self.verified(["a","b","a"],[-250,250],10500,250)

    def test_equal_drop(self):
        self.case["components"]=[dict(kind="device_drop",source="drop/4",at=[0,"1"],value="-250",unit="mm")]
        self.verified(["a","b"],[-250],5250)

    def test_wrong_direction(self):
        self.component(value="250")
        self.held("unmatched_vertical")

    def test_wrong_location(self):
        self.component(interval=[[0,"1/4"],[0,"1/4"]])
        self.held("unmatched_vertical")

    def test_uncertain_other_vertical(self):
        self.case["components"]=[dict(kind="other",source="leg/2",at=[0,"1/2"],value="-250",unit="mm")]
        self.held("unmatched_vertical")

    def test_twice(self):
        self.component()
        self.component(source="secondary/8")
        self.held("duplicate_vertical")

    def test_slope(self):
        self.geo["v"][1][2]=-250
        self.held("unresolved_3d")
        self.component(kind="native_slope")
        r=self.inspect()
        self.assertEqual(D(r["additional_mm"]),0)
        self.assertEqual(r["native_mm"],r["trial_mm"])
        self.assertAlmostEqual(float(r["trial_mm"]),math.hypot(5000,250))

    def test_slope_mismatch(self):
        self.geo["v"][1][2]=-350
        self.component(kind="native_slope")
        self.held("unresolved_3d")

    def test_unsupported(self):
        self.geo.update(t="SPLINE")
        self.held("unsupported_geometry")

    def test_wrong_level_or_zone(self):
        for k,v in (("kind","finish"),("zone","c"),("datum","foreign"),("unit","ft"),
                    ("value","-250mm"),("value",True),("value","NaN")):
            with self.subTest(field=k,value=v):
                self.setUp()
                self.atlas["zones"][0]["tops"][0][k]=v
                with self.assertRaises(ValueError):
                    self.inspect()

    def test_projection_mismatch(self):
        self.reg["fit"][0]["target"]["xy"]=[0,1]
        with self.assertRaises(ValueError):
            self.inspect()

    def test_wrong_source(self):
        for k in ("snapshot","drawing_id","owner","parent_path"):
            with self.subTest(field=k):
                args=list(self.inputs())
                args[-1]=dict(self.ident,**{k:["B"]if k=="parent_path"else"other"})
                with self.assertRaises(ValueError):
                    query(*args)

    def test_rehashed_case(self):
        self.case["scope"]=dict(self.scope,slab_level="7")
        with self.assertRaises(ValueError):
            self.inspect()

    def test_source_chain(self):
        self.atlas["target_path"]=["bad"]
        with self.assertRaises(ValueError):
            self.inspect()

    def test_duplicate_zone(self):
        self.atlas["zones"].append(copy.deepcopy(self.atlas["zones"][0]))
        with self.assertRaises(ValueError):
            self.inspect()

    def test_mutated_source_file(self):
        args=self.inputs()
        self.write("structure",{})
        with self.assertRaises(ValueError):
            query(*args)

    def test_cli_and_output_collision(self):
        plan,pin,identity=self.inputs()
        self.write("id",identity)
        out=self.root/"result"
        cmd=[sys.executable,"-B",str(ROOT/"slab_transition.py"),"--catalog",str(plan),
             "--sha256",pin,"--identity",str(self.root/"id"),"--output",str(out)]
        subprocess.run(cmd,check=True)
        snapshot=out.read_bytes()
        self.assertEqual(json.loads(snapshot),self.inspect())
        self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
        self.assertEqual(snapshot,out.read_bytes())

    def test_subangular_interval(self):
        self.geo={k:self.geo[k] for k in ("h","owner","xd")}
        self.geo.update(t="ARC",n=[0,0,1],radius=1000,p=[2500,0,0],start=0,end=math.pi)
        self.survey["all_wire_edges"]=[self.geo]
        self.island(-250)
        self.atlas["zones"][0]["vertices"]=box(-10,5010,-1900,1900)
        self.atlas["zones"][1]["vertices"]=box(3400,3600,10,10+1e-13)
        self.held("unsupported_geometry")

    def test_foreign_offset(self):
        self.atlas["zones"][1]["tops"][0].update(value="3000",offset=dict(
            kind="finish",datum="foreign",zone="a",unit="mm",value="-150",locator="finish"))
        with self.assertRaises(ValueError):
            self.inspect()

    def test_contradictory_locator(self):
        self.atlas["zones"][1]["tops"][0]["locator"]="table/a"
        with self.assertRaises(ValueError):
            self.inspect()

    def test_foreign_component(self):
        self.component(scenario="foreign",identity={"handle":"Other"},source="table/a")
        with self.assertRaises(ValueError):
            self.inspect()

    def test_foreign_slope(self):
        self.geo["v"][1][2]=-250
        self.component(kind="native_slope",identity={"owner":"x"},at=[0,"1"])
        with self.assertRaises(ValueError):
            self.inspect()

    def test_ledger_source_is_top(self):
        self.component(source="table/a")
        with self.assertRaises(ValueError):
            self.inspect()

    def test_device_alias(self):
        self.survey["device_instances"]=[dict(h="000f",owner="2")]
        with self.assertRaises(ValueError):
            self.inspect()

    def test_mixed_owner(self):
        self.survey["all_wire_edges"].append(dict(self.geo,h="E",owner="3"))
        with self.assertRaises(ValueError):
            self.inspect()

    def test_controls_alias(self):
        self.reg["holdout"][0]["source"]["native_handle"]="01"
        with self.assertRaises(ValueError):
            self.inspect()

    def test_control_signatures(self):
        for c in self.reg["fit"]+self.reg["holdout"]:
            c["signature"]="same"
        with self.assertRaises(ValueError):
            self.inspect()

    def test_wrong_window(self):
        self.window=[8000,5000,9000,6000]
        self.held("outside_window")

    def test_mixed_role(self):
        self.selectors["architecture"]="structure"
        with self.assertRaises(ValueError):
            self.inspect()

    def test_missing_registration_source(self):
        self.more_pins=[dict(path="missing",sha256="1"*64)]
        with self.assertRaises((ValueError,FileNotFoundError)):
            self.inspect()

    def test_foreign_top_role(self):
        self.atlas["zones"][1]["tops"][0]["drawing_id"]="foreign"
        with self.assertRaises(ValueError):
            self.inspect()

    def test_component_alias(self):
        self.poly([0,5000,0,5000])
        self.component()
        self.component(source=" schedule/6 ",interval=[[2,"1/2"],[2,"1/2"]])
        with self.assertRaises(ValueError):
            self.inspect()

    def test_rounded_arc_endpoint(self):
        self.geo={k:self.geo[k] for k in ("h","owner","xd")}
        self.geo.update(t="ARC",n=[0,0,1],radius=1000,p=[2500,0,0],start=0,end=math.pi)
        self.survey["all_wire_edges"]=[self.geo]
        self.island(-250)
        self.atlas["zones"][0]["vertices"]=box(-10,5010,-1900,1900)
        self.atlas["zones"][1]["vertices"]=box(3400,3600,-10,1e-13)
        self.held("unsupported_geometry")

    def test_zone_conflict(self):
        self.atlas["zones"][1].update(unit="m",slab_level="other",parent_path=["OUT"])
        with self.assertRaises(ValueError):
            self.inspect()

    def test_native_unit(self):
        self.geo.update(unit="m")
        with self.assertRaises(ValueError):
            self.inspect()

    def test_invalid_line_bulge(self):
        self.geo["bulges"]=[1]
        self.held("unsupported_geometry")

    def test_duplicate_json(self):
        path,_,identity=self.inputs()
        data=path.read_bytes().replace(b'{"version":',b'{"version":1,"version":',1)
        path.write_bytes(data)
        with self.assertRaises(ValueError):
            query(path,hashlib.sha256(data).hexdigest(),identity)

    def test_explicit_void(self):
        self.atlas["zones"].append(dict(id="pit",kind="void",vertices=box(2100,2101),locator="plan/pit"))
        self.held("uncovered")

    def test_mid_support_excursion(self):
        self.island(-60)
        self.atlas["zones"][1]["vertices"]=box(2490,2500)
        self.atlas["zones"].append(dict(beam(),kind="interface"))
        self.held("support_unproven")

    def test_bent_detour(self):
        self.poly([0,100,4900,5000])
        self.geo.update(v=[[0,0,0],[0,500,0],[5000,500,0],[5000,0,0]])
        r=self.verified(["a","b"],[-250],6250)
        self.assertEqual(r["events"][0]["interval"],[[1,"1/2"],[1,"1/2"]])

    def test_source_entry_with_other_datum(self):
        self.case.update(datum="other")
        with self.assertRaises(ValueError):
            self.inspect()

    def test_explicit_conflicting_survey_unit(self):
        self.survey["unit"]="m"
        with self.assertRaises(ValueError):
            self.inspect()

    def test_arc_conditioning(self):
        self.geo={k:self.geo[k] for k in ("h","owner","xd")}
        self.geo.update(t="ARC",n=[0,0,1],radius=1000,p=[2500,0,0],start=0,end=math.pi)
        self.survey["all_wire_edges"]=[self.geo]
        self.island(-250)
        self.atlas["zones"][0]["vertices"]=box(-10,5010,-1900,1900)
        e=math.ulp(1000.0)
        for vertices in ([[500,1000-e],[4500,1000+e],[4500,1600],[500,1600]],
                         box(3400,3600,18.01742804818462,18.01742804818472)):
            with self.subTest(ring=vertices):
                self.atlas["zones"][1]["vertices"]=vertices
                self.held("unsupported_geometry")

    def test_foreign_survey_window(self):
        self.survey.update(window=[6000,3000,7000,4000])
        with self.assertRaises(ValueError):
            self.inspect()

    # All mutations go through inputs(), including every changed file and upstream pin.
    def reject_native(self, reason="native"):
        with self.assertRaisesRegex(ValueError, reason):
            self.inspect()

    def native_scene(self):
        attr = dict(h="16", owner="15", k="tag", v="value")
        nested = dict(h="15", t="INSERT", owner="12", btr="19", at=[attr])
        definition = dict(h="12", name="lamp", members=[nested])
        device = dict(h="11", owner="2", t="INSERT", btr="12",
                      at=[dict(h="14", owner="11", k="a", v="b")])
        label = dict(h="18", owner="19", t="INSERT", btr="1A", at=[])
        self.survey.update(geometry_definitions={"lamp":definition},
                           device_instances=[device], label_instances=[label],
                           root_insert=copy.deepcopy(device), control_transforms=[copy.deepcopy(nested)],
                           label_path=["11","15"])
        self.survey["frame"]["att"][0]["h"]="1B"
        self.assertEqual(self.inspect()["trial_mm"],"5250")
        return definition, device, nested, label

    def test_owner_self(self):
        self.geo["owner"]=self.ident["owner"]="F"
        self.reject_native()

    def test_owner_self_normalized(self):
        self.geo["owner"]=self.ident["owner"]="000f"
        self.reject_native()

    def test_null_handle(self):
        self.geo["h"]=self.ident["handle"]="0"
        self.reject_native()

    def test_padded_null_handle(self):
        self.geo["h"]=self.ident["handle"]="0000"
        self.reject_native()

    def test_invalid_native_handles(self):
        for h in ("-F","FG","0xF","1.2"," 1","1_2","１","f"*17,False,12):
            with self.subTest(h=h):
                self.geo["h"]=self.ident["handle"]=h
                self.reject_native()

    def test_null_owner(self):
        self.geo["owner"]=self.ident["owner"]="000"
        self.reject_native()

    def test_line_definition_collision(self):
        self.survey["geometry_definitions"]={"lamp":dict(h="00f",name="lamp",members=[])}
        self.reject_native()

    def test_line_member_collision(self):
        self.survey["geometry_definitions"]={"lamp":dict(h="A1",name="lamp",base=[0,0,0],
            members=[dict(h="00f",owner="A1",t="LINE",hidden=False,v=[[0,0,0],[100,0,0]])])}
        self.reject_native()

    def test_line_nested_attrib_collision(self):
        _,_,m,_ = self.native_scene()
        m["at"][0]["h"]="0f"
        self.survey["control_transforms"][0]=copy.deepcopy(m)
        self.reject_native()

    def test_line_label_collision(self):
        self.native_scene()[3]["h"]="000f"
        self.reject_native()

    def test_duplicate_away_from_selected_line(self):
        self.native_scene()[3]["at"]=[dict(h="001b",owner="18",k="tag",v="value")]
        self.reject_native()

    def test_shared_definition_is_reference(self):
        self.native_scene()
        self.survey["device_instances"].append(dict(h="20",owner="02",t="INSERT",btr="0012"))
        self.assertEqual(self.inspect()["status"],"verified")

    def test_external_dwg_equal_handle(self):
        self.native_scene()
        self.reg["fit"][0]["target"]["native_handle"]="00f"
        self.assertNotEqual(self.ed["sha256"],self.sd["sha256"])
        self.assertEqual(self.inspect()["status"],"verified")

    def test_repeated_root_and_parent_references(self):
        _,d,_,_ = self.native_scene()
        d["xd"]={"tag":[]}
        self.survey["all_wire_edges"].append(dict(self.geo,h="C"))
        self.assertEqual(self.inspect()["additional_mm"],"250")

    def test_foreign_frame_snapshot(self):
        self.survey["frame"]["snapshot"]="0"*64
        self.reject_native()

    def test_foreign_frame_attribute_source(self):
        a=self.survey["frame"]["att"][0]
        a.update(source="dwg",source_file_sha256=self.ed["sha256"])
        self.assertEqual(self.inspect()["status"],"verified")
        a["source_file_sha256"]=self.sd["sha256"]
        self.reject_native()

    def test_nested_member_foreign_source(self):
        self.native_scene()[2]["at"][0]["project_id"]="other"
        self.reject_native()

    def test_device_context_mismatch(self):
        self.native_scene()[1]["space"]="PaperSpace"
        self.reject_native()

    def test_foreign_label_source(self):
        self.native_scene()[3]["drawing_id"]="foreign"
        self.reject_native()

    def test_control_projection_divergence(self):
        self.native_scene()
        self.survey["control_transforms"][0]["at"][0]["v"]="changed"
        self.reject_native()

    def test_wrong_member_owner(self):
        self.native_scene()[0]["members"].append(dict(h="20",owner="0019",t="LINE"))
        self.reject_native()

    def test_wrong_attribute_owner(self):
        self.native_scene()[3]["at"]=[dict(h="20",owner="11",k="key",v="value")]
        self.reject_native()

    def test_btr_cannot_use_route_handle(self):
        self.native_scene()[3]["btr"]="0F"
        self.reject_native()

    def test_owner_reserved_before_other_entities(self):
        self.survey["frame"]["att"][0]["h"]="002"
        self.reject_native()

    def test_conflicting_observation_with_full_pins(self):
        valid=self.inputs()[1]
        self.survey["limitations"]=[dict(t="ELLIPSE",h="00F",reason="unsupported")]
        request,digest,identity=self.inputs()
        self.assertNotEqual(valid,digest)
        self.assertEqual(hashlib.sha256(request.read_bytes()).hexdigest(),digest)
        with self.assertRaisesRegex(ValueError,"native"):
            query(request,digest,identity)

    def test_wrong_source_on_unselected_edge(self):
        self.survey["all_wire_edges"].append(dict(self.geo,h="10",revision="foreign"))
        self.reject_native()

    def test_wrong_source_path(self):
        self.native_scene()[3]["parent_path"]=["11","99"]
        self.reject_native()

    def test_label_path_cannot_reference_line(self):
        self.survey["label_path"]=["0f"]
        self.reject_native()

    def test_wrong_frame_owner_even_on_additional_tag(self):
        self.survey["frame"]["att"].append(dict(h="C",owner="0c",k="other",v="x"))
        self.reject_native()

    def test_independent_duplicate_not_projection(self):
        self.native_scene()
        self.survey["device_instances"] *= 2
        self.reject_native()

    def test_control_snapshot_is_per_database(self):
        p=self.reg["fit"][0]["target"]
        p.update(snapshot=self.sd["sha256"],drawing_id="S1")
        self.assertEqual(self.inspect()["status"],"verified")
        p["snapshot"]=self.ed["sha256"]
        self.reject_native()

    def test_foreign_electrical_control(self):
        self.reg["fit"][2]["source"]["drawing_id"]="foreign"
        self.reject_native()

    def test_frame_owner_reference_alias(self):
        self.survey["frame"]["att"][0]["owner"]="0b"
        self.assertEqual(self.inspect()["status"],"verified")

    def test_projection_handle_alias(self):
        self.native_scene()
        self.survey["root_insert"].update(h="011",owner="02",btr="012")
        self.survey["control_transforms"][0]["at"][0]["h"]="0016"
        self.assertEqual(self.inspect()["status"],"verified")

    def test_tag_only_does_not_hide_handle(self):
        self.survey["frame"]["att"][0]["handle"]="f"
        self.reject_native()

    def test_label_must_be_insert(self):
        self.survey["label_instances"]=[dict(h="14",owner="2",t="LINE")]
        self.reject_native()

    def test_conflicting_named_definition(self):
        self.native_scene()
        self.survey["device_instances"].append(dict(h="24",t="INSERT",owner="2",btr="30",name="lamp"))
        self.reject_native()

    def test_explicit_sheet_and_project(self):
        for key in ("sheet","project","dwg_sha256"):
            with self.subTest(key=key):
                self.survey["frame"][key]="other"
                self.reject_native()
                del self.survey["frame"][key]

    def test_source_control_vs_model_route(self):
        self.reg["fit"][0]["source"]["native_handle"]="00f"
        self.reject_native()

    def test_control_contradictory_alias(self):
        for side in ("source","target"):
            p=self.reg["fit"][0][side]
            for key in ("h","handle"):
                with self.subTest(side=side,alias=key):
                    p[key]="00f"
                    self.reject_native()
                    del p[key]

    def test_control_self_owner(self):
        self.reg["fit"][0]["target"]["owner"]="001"
        self.reject_native()

    def test_control_vs_own_placement(self):
        self.reg["fit"][0]["target"]["native_handle"]="0b"
        self.reject_native()

    def test_control_definition_member_reference(self):
        self.survey["device_instances"]=[dict(h="A",owner="2",t="INSERT",btr="D0")]
        member=dict(h="C0",t="POINT",owner="D0")
        self.survey["geometry_definitions"]={"s":dict(h="D0",members=[member])}
        p=self.reg["fit"][0]["source"]
        p.update(native_handle="00c0",owner="d0")
        self.assertEqual(self.inspect()["status"],"verified")
        p["owner"]="E1"
        self.reject_native()

    def test_tag_only_forbids_nested_entity(self):
        self.survey["frame"]["att"][0]["at"]=[dict(h="00F",owner="B")]
        self.reject_native()

    def test_label_owner_by_explicit_path(self):
        label=dict(h="E0",owner="D0",t="INSERT")
        self.survey.update(label_path=["C0"],device_instances=[dict(h="C0",owner="2",t="INSERT",btr="D0")],
                           label_instances=[label])
        self.assertEqual(self.inspect()["status"],"verified")
        label["owner"]="E1"
        self.reject_native()

    def test_unsupported_primitive_owner(self):
        self.survey["limitations"]=[dict(h="EA",owner="f",t="ELLIPSE")]
        self.reject_native()

    def test_control_cannot_occupy_definition(self):
        self.survey["device_instances"]=[dict(h="A",owner="2",t="INSERT",btr="D0")]
        self.reg["fit"][0]["source"]["native_handle"]="00d0"
        self.reject_native()

    def test_control_owner_across_fit_holdout(self):
        for side in ("source","target"):
            first=self.reg["fit"][0][side]
            last=self.reg["holdout"][1][side]
            first["owner"]="D0"
            last["owner"]="00d0"
            self.assertEqual(self.inspect()["status"],"verified")
            last["owner"]="E0"
            self.reject_native()
            del first["owner"],last["owner"]

    def test_control_cannot_own_peer(self):
        for side in ("source","target"):
            for first,last in (("fit","holdout"),("holdout","fit")):
                with self.subTest(side=side,first=first):
                    row=self.reg[first][1][side]
                    row["owner"]=self.reg[last][0][side]["native_handle"]
                    self.reject_native()
                    del row["owner"]

    def test_projection_alternate_handle_spelling(self):
        d=dict(h="A",native_handle="A",owner="2",t="INSERT",btr="D0")
        self.survey.update(device_instances=[d],root_insert=dict(d,native_handle="00a"))
        self.assertEqual(self.inspect()["status"],"verified")
        self.survey["root_insert"]["native_handle"]="00f"
        self.reject_native()

    def test_typed_control_cannot_be_model_space(self):
        self.survey["device_instances"]=[dict(h="A",owner="2",t="INSERT",btr="D0")]
        self.reg["fit"][1]["target"].update(native_handle="0002",owner="D0")
        self.assertEqual(self.inspect()["status"],"verified")
        self.reg["fit"][1]["source"].update(native_handle="0002",owner="D0")
        self.reject_native()

    def test_registration_paths_use_normalized_references(self):
        self.atlas.update(source_path=["00a"],target_path=["00b"])
        self.assertEqual(self.inspect()["status"],"verified")
        self.reg.update(source_instance_path=["0A"],target_instance_path=["0B"])
        self.assertEqual(self.inspect()["status"],"verified")
        self.reg["source_instance_path"]=["0C"]
        with self.assertRaisesRegex(ValueError,"foreign frame"):
            self.inspect()
