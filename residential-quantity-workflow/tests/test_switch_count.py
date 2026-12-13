"""Object-level design-count evidence. No production approval fixtures."""
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import design_budget as db
import switch_count as sc
import test_budget_axis
import test_paired_gap
import paired_gap


class SwitchTests(unittest.TestCase):
    def setUp(self):
        x = self.x = test_budget_axis.AxisTests()
        x.setUp()
        self.addCleanup(x.doCleanups)
        self.n = x.native
        self.g = x.graph
        self.b = x.f.row
        self.view = x.view
        self.own = dict(wire_type="Cu", wire_size="3x4")
        self.n.update(count_status="unmarked", marks=[], normalized=self.own)
        self.mount = dict(source="S2 #7", bottom_m="1.4", point="bottom_edge",
                          datum="architectural_finished_floor", verified_port=False)
        self.params = dict(assumptions=dict(unmarked_lighting=True), switch_mounts={"pair":self.mount})
        self.b.update(mount_sources=[self.mount], normalized=self.own, rules=["RES-E-008","RES-E-011"],
                      count=dict(preferred=None,raw=3,observed=[],basis="conditional_switch_control_expression",
                                 marks=[],alternative=None))
        x.material.update(native_fields=self.own, capture_sha256="5"*64,
                          self_count=3, count_status="native_only", visible_marks=[])
        self.sw = deepcopy(x.f.subject["device"])
        lamp = dict(self.sw, handle="lamp")
        self.attr = dict(owner="switch", h="tag", k="A", v="pair")
        device = dict(definition="block", owner="space", parent_path=["ref"],
                      instance_attributes=[self.attr], inherited=[])
        def endpoint(identity, kind, info):
            hit = dict(identity=identity, kind=kind, device_evidence=info,
                       witnesses=dict(line_members=[dict(member_path=[identity["handle"],"outline"])]))
            return dict(status="observed", devices=[hit])
        self.g["endpoints"] = dict(start=endpoint(lamp,"ordinary_lamp",{}),
                                   end=endpoint(self.sw,"light_switch",device))
        self.x.result["inputs"]["sources"]["survey"] = "6"*64
        ident = dict(x.scope["identity"], owner="space")
        self.doc = dict(scope=dict(identity=ident, DWG=ident["snapshot"]),
                        sources=[dict(sha256="6"*64)],
                        notes={"a":"Unmarked lighting", "b":"3根 unless excepted", "c":"Local labels first"},
                        legend_rows={"7":dict(glyphs=[dict(h="symbol", attrs=[
                            dict(h="symbol-tag",key="A",owner="symbol",value="pair")])])},
                        wires={"wire":dict(direct=[],owner="space",xd=dict(ltype="Cu",lnoar="3x4"))},
                        incidence_by_existing_witnesses={"wire":["lamp","switch"]},
                        closest_same_block_center_mm_and_handle={"switch":[300,"another"]},
                        switch_shape_witnesses={"switch":dict(symbol="switch",radius=20,
                            instance_attributes=[["tag","A","pair","1"]],
                            witnesses=[dict(segment="wire",end=1,member="outline")])})
        self.item = dict(route=deepcopy(self.g["route"]), switch=deepcopy(self.sw), lamp=lamp, end="end",
                         interval=[0,1], device_evidence=deepcopy(device), switch_type="pair", legend_row="7",
                         mount=deepcopy(self.mount), unmarked_count=3, returns=2, native=deepcopy(self.own),
                         capture_sha256="5"*64, interpretation="single_symbol_shared_phase",
                         run="together_without_branch_or_extra_conductor", limitations=["verify neutral"])
        self.g["design_context"] = dict(project_notes=[dict(handle="a",raw=self.doc["notes"]["a"])])
        self.case = dict(kind="unmarked_switch_counts",version=1,scope=deepcopy(x.scope),
                         manifest_sha256=x.manifest,body=x.view["body"],window=x.view["window"],
                         regions_sha256="b"*64,spatial_project_sha256="c"*64,rule="RES-E-008",heading="a",
                         application="unmarked_lighting_switch", count_clause="b",
                         clauses=deepcopy(self.doc["notes"]), records=[self.item])

    def prepare(self):
        self.x.install()
        self.vertical = self.x.load()
        self.item["sheet_sha256"] = self.vertical["sheet"]["sha256"]
        self.case["budget_axes"] = self.view["budget_axes"]

    def register(self):
        self.case["source"] = self.x.f.pin("research.json", self.doc) | {"path":"../research.json"}
        raw = json.dumps(self.case).encode()
        digest = hashlib.sha256(raw).hexdigest()
        (self.x.store/(digest+".json")).write_bytes(raw)
        self.view["switch_counts"] = digest

    def project(self, *, ready=False, registered=False, state="inside"):
        if not ready:
            self.prepare()
        if not registered:
            self.register()
        with patch.object(sc, "REVIEWS", self.x.store):
            counts = sc.reviewed_switches(self.view,self.x.result,self.params)
        return db.route_row(self.n,self.b,self.g,self.vertical,({state},{"inside"}),
                            switch_case=next(iter(counts.values())))

    def test_proxy_only(self):
        row = self.project()
        self.assertEqual((row["count"],row["count_basis"],row["visible_marks"]),(3,"conditional",[]))
        self.assertIsNone(row["count_evidence"]["preferred"])
        self.assertEqual(row["switch_count"]["expression"]["preferred"],3)
        case, = row["vertical_alternatives"]
        self.assertEqual(Decimal(case["proxy_wire_m"]), Decimal("13.665370370367"))
        self.assertIn("web interference",case["axis_review"]["limitations"])
        self.assertIsNone(row["wire_m"])
        self.assertIsNone(row["contract"]["wire_basis_m"])
        self.assertIsNone(db.aggregate([row])["length_proxies"]["combined_m"])
        self.assertEqual(db.aggregate([row])["body"]["numerator"],0)

    def test_separate_screen(self):
        self.x.add_axis("second","11.920","m","sensitivity")
        a,b = self.project()["vertical_alternatives"]
        self.assertNotIn("proxy_wire_m",b)
        self.assertEqual(Decimal(b["switch_count_sensitivity_m"]), Decimal("13.560"))
        self.assertNotIn("switch_count_sensitivity_m",a)
        self.assertIsNone(b["conditional_path_m"])

    def test_independent_full_clearance(self):
        self.x.complete()
        row = self.project()
        self.assertEqual(row["classification"],"complete")
        self.assertEqual(Decimal(row["wire_m"]),Decimal("13.665370370367"))
        material, = db.aggregate([row])["wire_materials"]
        self.assertEqual(material["assumed_m"],row["wire_m"])
        self.assertIsNone(material["direct_m"])
        for k in ("formal_wire","formal_conduit","procurement"):
            self.assertIsNone(row[k])
        self.assertIsNone(row["vertical_alternatives"][0]["actual_path_m"])

    def test_different_reviewed_count(self):
        self.item.update(unmarked_count=4,returns=3)
        self.item["native"]["wire_size"] = self.own["wire_size"] = "4x4"
        self.doc["wires"]["wire"]["xd"]["lnoar"]="4x4"
        self.b["count"]["raw"] = self.x.material["self_count"] = 4
        self.case["clauses"]["b"]=self.doc["notes"]["b"]="4根 per three-return schedule"
        self.assertEqual(self.project()["count"],4)

    def test_not_a_clearance(self):
        self.x.complete()
        self.x.axes["trial"]["open_items"]=["unknown support"]
        with self.assertRaisesRegex(ValueError,"clearance"):
            self.project()

    def test_no_registration_no_elevation(self):
        self.prepare()
        row = db.route_row(self.n,self.b,self.g,self.vertical,({"inside"},{"inside"}))
        self.assertIsNone(row["count"])
        self.assertIsNone(row["vertical_alternatives"][0]["proxy_wire_m"])

    def test_scope(self):
        self.prepare()
        for k in ("floor","dwelling","identity"):
            with self.subTest(k=k), patch.dict(self.case["scope"],{k:"another"}), self.assertRaises(ValueError):
                self.project(ready=True)

    def test_changed_source(self):
        self.prepare()
        self.register()
        self.x.f.pin("research.json",{})
        with self.assertRaisesRegex(ValueError,"changed source"):
            self.project(ready=True,registered=True)

    def test_original_text(self):
        self.doc["notes"]["b"]="other edition"
        with self.assertRaises(ValueError):
            self.project()

    def test_marker_and_conflict_veto(self):
        self.prepare()
        for status in ("invalid_binding","conflicting","direct"):
            with patch.dict(self.x.material,count_status=status), self.assertRaises(ValueError):
                self.project(ready=True)
        with patch.dict(self.n,marks=[{"value":3}]), self.assertRaises(ValueError):
            self.project(ready=True)
        with patch.dict(self.x.material,visible_marks=[dict(target=self.g["route"],interval=[0,.6],value=3)]), self.assertRaises(ValueError):
            self.project(ready=True)

    def test_self_field_not_authority(self):
        self.x.material["self_count"]=4
        with self.assertRaises(ValueError):
            self.project()

    def test_wrong_objects(self):
        self.prepare()
        for k in ("switch","lamp","route"):
            with self.subTest(k=k), patch.dict(self.item[k],handle="other"), self.assertRaises(ValueError):
                self.project(ready=True)
        with patch.dict(self.item["switch"],parent_path=["copy"]), self.assertRaises(ValueError):
            self.project(ready=True)

    def test_no_point_only(self):
        self.g["endpoints"]["start"]["devices"][0]["witnesses"]={"point_members":[1]}
        with self.assertRaises(ValueError):
            self.project()

    def test_restrictions(self):
        self.prepare()
        for k,v in (("end","start"),("interval",[0,.8]),("interval",[False,True]),
                    ("switch_type","other"),("interpretation","two_way"),("returns",True),
                    ("run","divided"),("limitations",[]),("sheet_sha256","0"*64)):
            with self.subTest(k=k), patch.dict(self.item,{k:v}), self.assertRaises(ValueError):
                self.project(ready=True)

    def test_opposed_symbol(self):
        self.doc["closest_same_block_center_mm_and_handle"]["switch"][0]=0
        with self.assertRaises(ValueError):
            self.project()

    def test_mount_conflict(self):
        self.mount["unmarked_count"]=2
        self.item["mount"]["unmarked_count"]=2
        with self.assertRaises(ValueError):
            self.project()

    def test_rule_disabled(self):
        self.params["assumptions"]["unmarked_lighting"]=False
        with self.assertRaises(ValueError):
            self.project()

    def test_overlap_separate(self):
        self.g["geometric_intersections"]["overlaps"]=[dict(a="wire",b="short",covered="short")]
        row = self.project()
        self.assertEqual((row["count"],row["classification"]),(3,"competing"))
        self.assertIsNone(row["vertical_alternatives"][0]["proxy_wire_m"])

    def test_different_material(self):
        self.doc["wires"]["wire"]["xd"]["ltype"]="Al"
        with self.assertRaises(ValueError):
            self.project()

    def test_gap_once_proxy_never_added(self):
        p=test_paired_gap.PairTests()
        p.setUp()
        self.addCleanup(p.doCleanups)
        rows,_,gap=p.compute()
        rows.append(self.project())
        s=db.aggregate(rows)
        paired_gap.finish(gap,p.case,rows,s,p.view)
        self.assertEqual(Decimal(s["wire_materials"][0]["combined_m"]),Decimal("0.021"))
        self.assertEqual(s["body"],dict(numerator=2,denominator=3))

    def test_drop_combination_requires_count_review(self):
        self.x.complete()
        row=self.project()
        other=test_budget_axis.AxisTests()
        other.setUp()
        self.addCleanup(other.doCleanups)
        ordinary, base=other.ordinary_drop()
        rows=[row,ordinary]
        summary=db.aggregate(rows)
        self.assertIsNone(summary["wire_materials"][0]["combined_m"])
        cases=[]
        observations=[]
        registers={}
        geometry={}
        for i,r in enumerate(rows):
            source=r["vertical_sources"]
            pin=source["sheet"]
            file=(base if i else self.x.store)/pin["path"]
            record=json.loads(file.read_bytes())["records"][0]
            ident=db.key(r["identity"])
            registers[ident]=record["fact_register"]
            geometry[ident]=dict(t="LWPOLYLINE",closed=False,bulges=[0,0],n=[0,0,1],
                                 v=[[0,i*1000,0],[2000,i*1000,0]])
            cases.append(dict(route=r["identity"],device=source["device"],end="end",
                              scenario=r["vertical_choice"],datum=self.x.f.subject["datum"]))
            observations.append(dict(route=r["identity"],local_switch=source["device"],end="end",
                                     mode=r["vertical_choice"],datum=self.x.f.subject["datum"],
                                     selected_scenario=dict(pin,path=str(file),field_path=["records",0,"scenarios",0],
                                                            expected=record["scenarios"][0])))
        observations[0]["budget_axes"]=self.view["budget_axes"]
        case=dict(kind="conditional_wire_combination",version=1,scope=self.x.scope,manifest_sha256=self.x.manifest,
                  members=cases,budget_axes=self.view["budget_axes"])
        def combine():
            case["evidence"]=self.x.f.pin("proof.json",dict(common_instance=self.x.f.scope,
                                        members=observations,manifest_sha256=self.x.manifest))
            db.apply_wire_combination(self.x.f.base,self.x.f.pin("both.json",case),self.x.scope,
                                      self.x.manifest,geometry,rows,summary,fact_registers=registers)
        with self.assertRaisesRegex(ValueError,"switch count"):
            combine()
        case["switch_counts"]=self.view["switch_counts"]
        observations[0]["switch_counts"]="0"*64
        with self.assertRaisesRegex(ValueError,"switch count"):
            combine()
        observations[0]["switch_counts"]=self.view["switch_counts"]
        combine()
        self.assertEqual(Decimal(summary["wire_materials"][0]["combined_m"]),Decimal("22.725370370367"))

    def test_other_revision_and_missing_register(self):
        self.prepare()
        self.register()
        with patch.dict(self.view,switch_counts="d"*64), self.assertRaises((FileNotFoundError, ValueError)):
            self.project(ready=True,registered=True)
        self.doc["scope"]["DWG"]="0"*64
        with self.assertRaises(ValueError):
            self.project(ready=True)

    def test_duplicate_record_and_different_manifest(self):
        self.prepare()
        with patch.dict(self.case,records=[self.item,self.item]), self.assertRaises(ValueError):
            self.project(ready=True)
        with patch.dict(self.case,manifest_sha256="a"*64), self.assertRaises(ValueError):
            self.project(ready=True)

    def test_wrong_lighting_scope_and_missing_count_source(self):
        self.prepare()
        for k,v in (("rule","other"),("count_clause","a"),("application","special"),
                    ("count_clause","unlisted")):
            with self.subTest(k=k), patch.dict(self.case,{k:v}), self.assertRaises(ValueError):
                self.project(ready=True)
        self.doc["notes"]["b"]=self.case["clauses"]["b"]="13根"
        with self.assertRaises(ValueError):
            self.project(ready=True)

    def test_no_cross_space_proxy(self):
        row = self.project(state="outside")
        self.assertIsNone(row["vertical_alternatives"][0]["proxy_wire_m"])
        self.assertNotEqual("complete",row["classification"])

    def test_no_old_gap_proof_for_new_full_member(self):
        self.x.complete()
        row = self.project()
        pair = test_paired_gap.PairTests()
        pair.setUp()
        self.addCleanup(pair.doCleanups)
        rows,_,group=pair.compute()
        rows.append(row)
        pair.case["combine"]["prior"].append(row["identity"])
        with self.assertRaisesRegex(ValueError,"prior switch count"):
            paired_gap.finish(group,pair.case,rows,db.aggregate(rows),pair.view)
        pair.case["combine"]["switch_counts"]=self.view["switch_counts"]
        summary=db.aggregate(rows)
        paired_gap.finish(group,pair.case,rows,summary,pair.view)
        self.assertEqual(len(summary["wire_materials"]),2)
        self.assertEqual(summary["body"],dict(numerator=3,denominator=3))
        self.assertEqual(sum("recovery_m" in m for m in summary["wire_materials"]),1)

    def test_conduit_rule_cannot_stand_in_for_mark_rule(self):
        self.case["rule"]="RES-E-011"
        self.x.complete()
        with self.assertRaisesRegex(ValueError,"switch scope"):
            self.project()

    def test_header_from_different_drawing(self):
        self.g["design_context"]["project_notes"][0]["raw"]="other context"
        with self.assertRaisesRegex(ValueError,"switch scope"):
            self.project()

    def test_inconsistent_mount(self):
        self.item["mount"]["bottom_m"]=self.mount["bottom_m"]="1.2"
        self.x.complete()
        with self.assertRaisesRegex(ValueError,"installation"):
            self.project()
