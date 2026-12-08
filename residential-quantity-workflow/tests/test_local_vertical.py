"""Synthetic switch-drop cases, independent of any project fixture."""
import copy
import hashlib
import json
import sys
import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_vertical import analyze


class VerticalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.scope = dict(building="Tower", floor="F", dwelling="Left", locator={"window":[0,0,4,4]})
        identity = dict(project_id="example", drawing_id="drawing", snapshot="d"*64,
                        parent_path=["ref"], owner="space", space="ModelSpace")
        line = dict(identity, handle="wire")
        device = dict(identity, handle="switch")
        self.inv = {"routes":[dict(identity={k:v for k,v in line.items() if k!="owner"},
                                   owner="space", handle="wire", vertices=[[0,0,0],[2000,0,0]],
                                   length_m="2.000", start_devices=["lamp"], end_devices=["switch"])],
                    "devices":[dict(identity={k:v for k,v in device.items() if k!="owner"},
                                    handle="switch", evidence={"owner":"space"}, kind="light_switch")]}
        self.row = dict(handle="wire", category="switch_drop", horizontal_m="2.000",
                        scope_status="inside_research_window")
        self.space = {"routes":{"wire":{"per_segment_grid_t":[["0","1"]]}}}
        self.origin = {"line":line, "device":device, "bay":"bay A", "side":"room A",
                       "z":"12.000", "slab":"h=140", "finish":"8.000", "height":"1400",
                       "pre":"65", "port":"9.430", "axis":"11.935","note":"test design note"}
        self.subject = dict(instance=self.scope,route=line,device=device,end="end",datum="project zero")
        for key,kind,value,scope in (("actual_port","port_z","9.430","room A"),
                                     ("actual_axis","axis_z","11.935","bay A")):
            self.origin[key] = dict(kind=kind,value=value,unit="m",datum="project zero",
                                    subject=self.subject,scope=scope)
        self.origin["embedment"] = dict(kind="embedded_detail",scope="bay A",subject=self.subject,embedded=True)
        self.origin["wrong_panel"] = dict(self.origin["embedment"],scope="other bay")
        self.origin["not_embedded"] = dict(self.origin["embedment"],embedded=False)
        self.origin["unrelated_flag"] = True
        self.raw = self.pin("source.json",self.origin)
        self.record = dict(route=line, device=device, end="end", datum="project zero",facts={},scenarios=[])
        self.sheet = dict(version=1,instance=self.scope, registration_sha256="a"*64, records=[self.record])
        self.record.update(route_source=self.cite("line"),device_source=self.cite("device"))
        self.facts=self.record["facts"]
        self.fact("bay","span","bay A","bay","bay A",applicability="local_candidate")
        self.fact("depth","total_thickness",None,"slab","bay A",unit="mm",prefix="h=")
        self.fact("top","top_base",None,"z","bay A",unit="m")
        self.fact("offset","top_offset","0","note","bay A",unit="m")
        self.fact("build","composite","precast plus topping","note","bay A")
        self.fact("pre","precast_thickness",None,"pre","bay A",unit="mm")
        self.fact("axis","midplane","midplane","note","bay A")
        self.fact("side","installation_side","room A","side","room A")
        self.fact("floor","finish_local",None,"finish","room A",unit="m")
        self.fact("mount","mount_height",None,"height","room A",unit="mm",reference="panel_bottom")
        self.fact("port","bottom_proxy","panel_bottom","note","room A")
        self.fact("turn","turn",dict(direction="ceiling_to_switch",count=1,segment=0,t="1",
                  position="endpoint_proxy",span="bay A",side="room A"),"note","switch")
        self.case = dict(id="ordinary",purpose="candidate", inputs=dict(span="bay",thickness="depth",
                         top="top",top_offset="offset",assembly="build",precast="pre",axis="axis",
                         side="side",finish="floor",mount="mount",port="port",turn="turn"))
        self.record["scenarios"].append(self.case)

    def cite(self,key):
        return dict(sha256=self.raw["sha256"],path=[key],expected=self.origin[key])

    def fact(self,key,role,value,source,scope,**kwargs):
        obs=dict(role=role,scope=scope,basis="design" if value is None else "assumption",
                 evidence=[self.cite(source)],approval="research_only",**kwargs)
        if value is not None:
            obs["value"]=value
        if role in {"top_base","top_local","finish_base","finish_local","axis_z","port_z"}:
            obs["datum"]="project zero"
        self.facts[key]=obs

    def pin(self,name,data):
        raw=json.dumps(data).encode()
        (self.base/name).write_bytes(raw)
        return dict(path=name,sha256=hashlib.sha256(raw).hexdigest())

    def evaluate(self, mutate_register=None, mutate_selector=None):
        selector=copy.deepcopy(self.sheet)
        row=selector["records"][0]
        register={"records":{"case":{"subject":self.subject,
                                     "registration_sha256":self.sheet["registration_sha256"],
                                     "facts":row.pop("facts")}}}
        if mutate_register:
            mutate_register(register["records"]["case"])
        pinned=self.pin("register.json",register)
        row["fact_register"]={"key":"case","sha256":pinned["sha256"]}
        if mutate_selector:
            mutate_selector(row)
        result=analyze(self.base,[self.pin("sheet.json",selector)],[self.raw,pinned],self.scope,
                       {"sha256":"a"*64},self.inv,self.space,{"routes":[self.row]})
        self.results=result["routes"][0]["scenarios"]
        return self.results[0]

    def test_single_drop_and_separate_accounts(self):
        obs=self.evaluate()
        self.assertEqual(D(obs["distance_m"]),D("2.530"))
        self.assertEqual(D(obs["conditional_path_m"]),D("4.530"))
        self.assertEqual(D(obs["slab_bottom_m"]),D("11.860"))
        self.assertEqual(D(obs["topping_m"]),D("0.075"))
        self.assertEqual(D(obs["precast_top_m"]),D("11.925"))
        self.assertEqual(obs["turn_xy_wcs_mm"],[2000,0])
        for key in ("formal_path_m","material_quantity","procurement_quantity","actual_path_m"):
            self.assertIsNone(obs[key])

    def test_sensitivity_and_compatible_other_units(self):
        for role,value,expected in [("depth","170","2.515"),("floor","7.980","2.550"),
                                    ("floor","7.985","2.545")]:
            with self.subTest(role=role,value=value):
                old=self.facts[role].copy()
                self.facts[role].update(basis="assumption",value=value)
                self.assertEqual(D(self.evaluate()["distance_m"]),D(expected))
                self.facts[role]=old

    def test_direct_port_and_direct_axis(self):
        self.fact("port","port_z",None,"actual_port","room A",unit="m")
        self.fact("axis","axis_z",None,"actual_axis","bay A",unit="m")
        self.assertEqual(D(self.evaluate()["distance_m"]),D("2.505"))
        self.assertIsNone(self.evaluate()["actual_path_m"])

    def test_offset_from_design_reference(self):
        self.fact("port","port_offset","10","note","room A",unit="mm",reference="panel_bottom")
        self.assertEqual(D(self.evaluate()["distance_m"]),D("2.520"))
        self.facts["port"]["reference"]="box_center"
        with self.assertRaisesRegex(ValueError,"reference"):
            self.evaluate()

    def test_missing_evidence_preserves_independent_components(self):
        for key in ("span","side","axis","port","assembly","turn"):
            with self.subTest(key=key):
                saved=self.case["inputs"].pop(key)
                obs=self.evaluate()
                self.assertIsNone(obs["conditional_path_m"])
                self.assertTrue(obs["unresolved"])
                self.assertIsNotNone(obs["horizontal_m"])
                self.case["inputs"][key]=saved

    def test_precast_and_total_are_distinct(self):
        self.case["inputs"]["thickness"]="pre"
        with self.assertRaisesRegex(ValueError,"role"):
            self.evaluate()
        self.case["inputs"]["thickness"]="depth"
        self.facts["pre"].update(basis="assumption",value="100")
        obs=self.evaluate()
        self.assertIn("axis_in_precast_without_embedment",obs["unresolved"])
        self.assertIsNotNone(obs["distance_m"])
        self.assertIsNone(obs["actual_path_m"])

    def test_outside_registration_wrong_direction_or_multiple_turns(self):
        self.space["routes"]["wire"]["per_segment_grid_t"]=[["0","0.7"]]
        self.assertIsNone(self.evaluate()["conditional_path_m"])
        self.space["routes"]["wire"]["per_segment_grid_t"]=[["0","1"]]
        for k,v in (("count",2),("direction","floor_to_switch"),("t","0.4")):
            old=self.facts["turn"]["value"][k]
            self.facts["turn"]["value"][k]=v
            self.assertIsNone(self.evaluate()["conditional_path_m"])
            self.facts["turn"]["value"][k]=old

    def test_reject_foreign_panel_face_and_datum(self):
        for key,field,value in [("top","scope","other panel"),("port","scope","other face"),
                                ("top","datum","sea level")]:
            old=self.facts[key][field]
            self.facts[key][field]=value
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.evaluate()
            self.facts[key][field]=old

    def test_changed_source_and_false_binding(self):
        self.facts["depth"]["evidence"][0]["expected"]="h=90"
        with self.assertRaisesRegex(ValueError,"source"):
            self.evaluate()
        self.facts["depth"]["evidence"][0]=self.cite("slab")
        (self.base/"source.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"changed source"):
            self.evaluate()

    def test_duplicate_cases_rejected(self):
        self.record["scenarios"].append(copy.deepcopy(self.case))
        with self.assertRaisesRegex(ValueError,"duplicate"):
            self.evaluate()

    def test_competing_span_and_sensitivity_stay_separate(self):
        alt=copy.deepcopy(self.case)
        alt.update(id="different bay",purpose="sensitivity")
        for slot in ("span","thickness","top","top_offset","assembly","precast","axis","turn"):
            key=alt["inputs"][slot]
            obs=copy.deepcopy(self.facts[key])
            if slot=="turn":
                obs["value"]["span"]="bay B"
            else:
                obs["scope"]="bay B"
            if slot=="span":
                obs.update(value="bay B",basis="assumption",applicability="sensitivity_only")
            if slot=="thickness":
                obs.update(value="170",basis="assumption")
            self.facts[key+"B"]=obs
            alt["inputs"][slot]=key+"B"
        self.record["scenarios"].append(alt)
        self.evaluate()
        self.assertEqual([D(r["conditional_path_m"]) for r in self.results],[D("4.530"),D("4.515")])
        alt["purpose"]="candidate"
        with self.assertRaisesRegex(ValueError,"comparison slab"):
            self.evaluate()

    def test_untyped_height_cannot_be_actual_port_or_axis(self):
        for key,role,scope in (("port","port_z","room A"),("axis","axis_z","bay A")):
            saved=self.facts[key]
            self.fact(key,role,None,"finish",scope,unit="m")
            with self.subTest(role=role),self.assertRaisesRegex(ValueError,"unbound physical observation"):
                self.evaluate()
            self.facts[key]=saved

    def test_precast_embedment_requires_affirmative_bound_detail(self):
        self.facts["pre"].update(basis="assumption",value="100")
        self.case["inputs"]["embedment"]="detail"
        for key,error in (("wrong_panel","unbound"),("unrelated_flag","unbound"),
                          ("not_embedded","affirmative")):
            self.fact("detail","embedded_detail",None,key,"bay A")
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,error):
                self.evaluate()
        self.fact("detail","embedded_detail",None,"embedment","bay A")
        obs=self.evaluate()
        self.assertEqual(D(obs["conditional_path_m"]),D("4.530"))
        self.assertIsNone(obs["actual_path_m"])
        self.assertIsNone(obs["formal_path_m"])

    def test_foreign_register_registration_and_instance(self):
        for mutate in (lambda row:row.update(registration_sha256="b"*64),
                       lambda row:row.update(subject=dict(self.subject,end="start"))):
            with self.assertRaisesRegex(ValueError,"foreign fact register"):
                self.evaluate(mutate_register=mutate)

    def test_selector_cannot_redefine_facts(self):
        with self.assertRaisesRegex(ValueError,"independent vertical fact register"):
            self.evaluate(mutate_selector=lambda row:row.update(facts=self.facts))

    def test_already_local_finish_cannot_be_lowered_twice(self):
        self.fact("offset2","finish_offset","-15","note","room A",unit="mm")
        self.case["inputs"]["finish_offset"]="offset2"
        with self.assertRaisesRegex(ValueError,"already local"):
            self.evaluate()

    def test_native_owner_path_and_foreign_snapshot(self):
        for key,value in (("parent_path",["another"]),("snapshot","b"*64),("owner","other")):
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,"foreign native identity"):
                self.evaluate(mutate_selector=lambda row:row["route"].update({key:value}))

    def test_graphic_contact_cannot_prove_located_wall_transition(self):
        self.facts["turn"]["value"]["position"]="located"
        with self.assertRaisesRegex(ValueError,"unbound located"):
            self.evaluate()

    def test_read_only_dwelling_selection_in_file_entry(self):
        from test_entry import EntryTests
        from run import run
        fixture=EntryTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.m["dwellings"]["second"]=copy.deepcopy(fixture.m["dwellings"]["left"])
        fixture.params["floors"]["level"]["local_vertical_sources"]={"second":[fixture.pin("foreign.json",{})]}
        fixture.m["sources"]["parameters"]=fixture.pin("parameters.json",fixture.params)
        self.assertNotIn("local_vertical",fixture.invoke()["budget"])
        with self.assertRaises(KeyError):
            run(fixture.path,"second","level")
