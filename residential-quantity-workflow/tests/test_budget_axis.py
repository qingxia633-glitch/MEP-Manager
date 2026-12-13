"""Independent dimensions, local review store, real evidence reader and budget projection."""
from copy import deepcopy
from decimal import Decimal as D
import hashlib
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import design_budget as db
import local_vertical as lv
import test_local_vertical
import test_paired_gap
import test_wire_combination


class AxisTests(unittest.TestCase):
    def setUp(self):
        f = self.f = test_local_vertical.VerticalTests()
        f.setUp()
        self.addCleanup(f.doCleanups)
        self.store = f.base / "reviews"
        self.store.mkdir()
        self.manifest = hashlib.sha256(b"tower manifest").hexdigest()
        self.reg = f.sheet["registration_sha256"]
        ident = f.inv["routes"][0]["identity"]
        self.scope = dict(f.scope, identity={k:v for k,v in ident.items() if k != "handle"})
        self.view = dict(scope=self.scope, body=["home","v1"], window=["window","v2"],
                         regions={"sha256":"b"*64}, spatial_project={"sha256":"c"*64})
        self.result = dict(inventory=f.inv, spatial=f.space, budget=dict(routes=[f.row]),
                           inputs=dict(manifest=self.manifest, sources=dict(spatial=self.reg)))
        f.inv["routes"][0]["layer_kind"] = "lighting"
        f.row.update(count=dict(preferred=2, alternative=None, basis="native_bound_annotation"), rules=[])
        self.native = f.inv["routes"][0]
        self.material = dict(native_fields=dict(wire_type="Cu", wire_size="2x4"), self_count=2,
                             count_status="direct", visible_marks=[
                                 dict(target=f.subject["route"], value=2, interval=[0,1])])
        self.graph = dict(route=f.subject["route"], local_material=self.material, endpoints={},
                          geometric_intersections=dict(overlaps=[], gaps=[], crossings=[]),
                          design_context={}, system_row={}, system_field_status={}, relations=dict(membership=None),
                          configuration_candidate=None, contract_context=[])
        self.cases = f.record["scenarios"]
        self.cases.clear()
        del f.facts["axis"]
        self.axes = {}
        self.clear = {}
        self.add_axis("trial", "11955.123456789", "mm")

    def add_axis(self, name, value, unit, purpose="proxy"):
        case = dict(id=name, purpose=purpose, inputs=dict(self.f.case["inputs"], axis=name))
        self.cases.append(case)
        self.axes[name] = dict(kind="budget_axis", subject=deepcopy(self.f.subject), scenario=deepcopy(case),
                               manifest_sha256=self.manifest, registration_sha256=self.reg,
                               span="bay A", side="room A", unit=unit, value=value,
                               limitations=["web interference"], open_items=["unknown bypass"])

    def complete(self):
        axis = self.axes["trial"]
        axis.update(open_items=[], limitations=[])
        axis["scenario"]["purpose"] = self.cases[0]["purpose"] = "candidate"
        self.clear["trial"] = dict(kind="compatible_design_route", axis=deepcopy(axis),
                                   turn=deepcopy(self.f.facts["turn"]["value"]), interval=[0,1],
                                   clearance=dict(section="coordinated section A3",min_axis_m="11.890",
                                                  max_axis_m="11.970",status="clear"),
                                   transition=dict(node="embedded support B4",path="one_drop_no_detour"))

    def install(self):
        f = self.f
        pin = lambda file,obj: f.pin("reviews/"+file, obj) | {"path":file}
        sources = [dict(f.raw, path=str(f.base / "source.json"))]
        sources.extend([pin("notes.json", self.axes), pin("detail.json", self.clear)])
        facts = deepcopy(f.facts)
        for name, axis in self.axes.items():
            refs = [dict(sha256=sources[1]["sha256"], path=[name], expected=axis)]
            if name in self.clear:
                refs.append(dict(sha256=sources[2]["sha256"],path=[name],expected=self.clear[name]))
            facts[name] = dict(role="budget_axis", basis="assumption", approval="research_only",
                               datum="project zero", scope="bay A", unit=axis["unit"], evidence=refs)
        register = dict(subject=f.subject,registration_sha256=self.reg,facts=facts)
        sources.append(pin("facts.json",dict(records={"selected":register})))
        sheet = deepcopy(f.sheet)
        row, = sheet["records"]
        del row["facts"]
        row["fact_register"] = dict(sha256=sources[-1]["sha256"],key="selected")
        case = dict(kind="design_budget_axes",version=1,manifest_sha256=self.manifest,scope=self.scope,
                    regions_sha256="b"*64,spatial_project_sha256="c"*64,body=["home","v1"],window=["window","v2"],
                    sheet=pin("sheet.json",sheet),sources=sources)
        raw = json.dumps(case).encode()
        digest = hashlib.sha256(raw).hexdigest()
        (self.store / (digest+".json")).write_bytes(raw)
        self.view["budget_axes"] = digest

    def load(self):
        with patch.object(lv, "AXIS_REVIEWS", self.store):
            record, = lv.reviewed_axes(self.view, self.result)
        return record

    def project(self, region="inside"):
        self.install()
        return db.route_row(self.native,self.f.row,self.graph,self.load(),({region},{"inside"}))

    def test_full_precision_proxy_never_issues_or_enters_coverage(self):
        row = self.project()
        case, = row["vertical_alternatives"]
        self.assertEqual(case["axis_basis"], "budget_axis")
        self.assertFalse(case["standard_case"])
        self.assertEqual(D(case["distance_m"]), D("2.555123456789"))
        self.assertEqual(D(case["proxy_wire_m"]), D("9.110246913578"))
        self.assertIsNone(case["conditional_path_m"])
        self.assertIsNone(case["actual_path_m"])
        self.assertIn("unknown bypass", case["axis_review"]["open_items"])
        self.assertIn("budget_construction_pending", case["unresolved"])
        self.assertEqual(row["classification"], "partial")
        for k in ("wire_m","path_m","vertical_choice","formal_wire","formal_conduit","procurement"):
            self.assertIsNone(row[k])
        self.assertIsNone(row["contract"]["wire_basis_m"])
        summary = db.aggregate([row])
        self.assertEqual(summary["body"], dict(numerator=0,denominator=1))
        self.assertEqual(summary["wire_materials"], [])

    def test_exclusive_units_and_separate_sensitivity(self):
        self.add_axis("other", "11.960", "m")
        self.add_axis("screen", "11970", "mm", "sensitivity")
        row = self.project()
        a,b,c = row["vertical_alternatives"]
        self.assertEqual(D(b["proxy_wire_m"]), D("9.120"))
        self.assertNotIn("proxy_wire_m", c)
        self.assertIsNone(c["conditional_path_m"])
        self.assertEqual(D(c["distance_m"]), D("2.570"))
        self.assertIsNone(row["wire_m"])
        self.assertNotEqual(a["id"], b["id"])

    def test_complete_design_is_not_the_standard_midplane(self):
        self.complete()
        row = self.project()
        choice, = row["vertical_alternatives"]
        self.assertFalse(choice["standard_case"])
        self.assertEqual(row["classification"], "complete")
        self.assertEqual(row["vertical_choice"], "trial")
        self.assertEqual(D(row["wire_m"]), D("9.110246913578"))
        self.assertNotIn("板中", row["wire_hypothesis"])
        self.assertIsNone(choice["actual_path_m"])
        self.assertEqual(choice["unresolved"], [])
        self.assertEqual(db.aggregate([row])["body"]["numerator"],1)
        self.assertIsNone(row["formal_wire"])

    def test_incomplete_design_cannot_be_promoted(self):
        self.complete()
        del self.clear["trial"]
        with self.assertRaisesRegex(ValueError, "clearance"):
            self.project()

    def test_open_risk_survives_changed_height(self):
        self.complete()
        self.axes["trial"]["limitations"] = ["clash"]
        self.clear["trial"]["axis"] = deepcopy(self.axes["trial"])
        with self.assertRaisesRegex(ValueError, "clearance"):
            self.project()

    def test_missing_or_foreign_independent_detail(self):
        self.complete()
        self.clear["trial"]["axis"]["side"]="hall"
        with self.assertRaisesRegex(ValueError, "clearance"):
            self.project()

    def test_caller_digest_is_not_an_installed_review(self):
        self.install()
        self.view["budget_axes"]="2"*64
        with self.assertRaisesRegex(ValueError, "review"):
            self.load()

    def test_changed_source_bytes(self):
        self.install()
        (self.store/"notes.json").write_bytes(b'{}')
        with self.assertRaisesRegex(ValueError, "changed source"):
            self.load()

    def test_foreign_scope_or_manifest(self):
        self.install()
        original=deepcopy(self.view)
        for k,v in (("body",["home","v2"]),("scope",dict(self.scope,dwelling="right"))):
            self.view=deepcopy(original)
            self.view[k]=v
            with self.assertRaisesRegex(ValueError, "scope"):
                self.load()
        self.view=original
        self.result["inputs"]["manifest"]="0"*64
        with self.assertRaisesRegex(ValueError, "scope"):
            self.load()

    def test_resealed_wrong_device_instance_and_drawing(self):
        for k,v in (("parent_path",["other"]),("owner","foreign"),("snapshot","e"*64)):
            with self.subTest(field=k):
                self.axes["trial"]["subject"]["device"]=dict(self.f.subject["device"],**{k:v})
                with self.assertRaisesRegex(ValueError,"binding"):
                    self.project()

    def test_wrong_datum_side_span_or_case(self):
        for k,v in (("subject",dict(self.f.subject,datum="local")),("side","B"),("span","C"),
                    ("scenario",dict(self.cases[0],id="other")),("kind","axis_z")):
            original=deepcopy(self.axes)
            self.axes["trial"][k]=v
            with self.assertRaisesRegex(ValueError,"binding"):
                self.project()
            self.axes=original

    def test_cannot_substitute_budget_for_physical_axis(self):
        f=self.f
        f.origin["bad_axis"]=self.axes["trial"]
        f.raw=f.pin("source.json",f.origin)
        for fact in f.facts.values():
            fact["evidence"][0]["sha256"]=f.raw["sha256"]
        for slot in ("route_source", "device_source"):
            f.record[slot]["sha256"]=f.raw["sha256"]
        f.fact("trial","axis_z",None,"bad_axis","bay A",unit="mm")
        self.cases[0]["purpose"]="candidate"
        with self.assertRaisesRegex(ValueError, "unbound physical observation"):
            f.evaluate()

    def test_bottom_proxy_rejects_contradictory_facts(self):
        port = self.f.facts["port"]
        port["value"] = False
        with self.assertRaisesRegex(ValueError, "bottom proxy"):
            self.project()
        self.complete()
        port["value"] = "panel_center"
        with self.assertRaisesRegex(ValueError, "bottom proxy"):
            self.project()
        port.update(value="not_physical_port", reference="box_center")
        with self.assertRaisesRegex(ValueError, "bottom proxy"):
            self.project()
        del port["reference"]
        self.assertEqual(D(self.project()["wire_m"]), D("9.110246913578"))

    def annotated_mount(self, text, unit, prefix, suffix):
        f = self.f
        f.origin["height"] = text
        f.raw = f.pin("source.json", f.origin)
        for fact in f.facts.values():
            fact["evidence"][0]["sha256"] = f.raw["sha256"]
        f.record.update(route_source=f.cite("line"), device_source=f.cite("device"))
        f.fact("mount", "mount_height", None, "height", "room A", unit=unit,
               prefix=prefix, suffix=suffix, reference="panel_bottom")

    def test_registered_units_match_explicit_source_text(self):
        self.complete()
        for text, unit in (("1.4m", "m"), ("1.4m安装", "m"), ("1400 mm", "mm"),
                           ("1400毫米", "mm"), ("1.4米", "m")):
            with self.subTest(source=text):
                self.annotated_mount(text, unit, "", text[len("1400" if unit == "mm" else "1.4"):])
                self.assertEqual(D(self.project()["wire_m"]), D("9.110246913578"))
                self.f.facts["mount"]["unit"] = "mm" if unit == "m" else "m"
                with self.assertRaisesRegex(ValueError, "source unit"):
                    self.project()

    def test_reviewed_annotation_must_preserve_the_whole_number(self):
        self.complete()
        for text, prefix, suffix, unit in (
                ("1.4m", "", ".4m", "m"), ("1.4m", "1.", "m", "m"),
                ("1400mm", "", "0mm", "mm"), ("-1.4m", "-", "m", "m"),
                ("1.4ｍ", "", "ｍ", "mm"), ("1.4(m)", "", "(m)", "mm"),
                ("1.4m或1400mm", "", "m或1400mm", "m")):
            with self.subTest(source=text, prefix=prefix, suffix=suffix):
                self.annotated_mount(text, unit, prefix, suffix)
                with self.assertRaisesRegex(ValueError, "vertical source"):
                    self.project()

    def test_local_finish_cannot_receive_duplicate_offset(self):
        self.f.fact("offset2","finish_offset","-15","note","room A",unit="mm")
        self.cases[0]["inputs"]["finish_offset"]="offset2"
        self.axes["trial"]["scenario"]=deepcopy(self.cases[0])
        with self.assertRaisesRegex(ValueError, "already local"):
            self.project()

    def test_unknown_count_or_overlap_or_exterior_blocks_proxy(self):
        row = self.project("outside")
        self.assertIsNone(row["vertical_alternatives"][0]["proxy_wire_m"])
        self.material.update(visible_marks=[], count_status="native_only")
        row=self.project()
        self.assertIsNone(row["vertical_alternatives"][0]["proxy_wire_m"])
        self.assertIsNone(row["count"])

    def test_wrong_axis_and_turn(self):
        self.axes["trial"]["unit"]="ft"
        with self.assertRaisesRegex(ValueError,"unit"):
            self.project()
        self.axes["trial"]["unit"]="mm"
        self.f.facts["turn"]["value"]["count"]=2
        with self.assertRaisesRegex(ValueError,"turn"):
            self.project()

    def test_open_construction_forbids_full_length(self):
        self.axes["trial"]["value"]="11900"
        a,=self.project()["vertical_alternatives"]
        self.assertIn("axis_in_precast_without_embedment",a["unresolved"])
        self.assertEqual(D(a["proxy_wire_m"]),D("9.000"))
        self.complete()
        with self.assertRaisesRegex(ValueError,"construction"):
            self.project()

    def test_finish_and_axis_changes_are_not_interchangeable(self):
        self.add_axis("higher","11970.123456789","mm")
        a,b=self.project()["vertical_alternatives"]
        f=self.f
        self.cases.pop()
        self.axes.pop("higher")
        f.facts["floor"]["role"]="finish_base"
        f.fact("level","finish_offset","-15","note","room A",unit="mm")
        self.cases[0]["inputs"]["finish_offset"]="level"
        self.axes["trial"]["scenario"]=deepcopy(self.cases[0])
        lowered=self.project()["vertical_alternatives"][0]
        self.assertEqual(D(lowered["proxy_wire_m"]),D(b["proxy_wire_m"]))
        self.assertNotEqual(lowered["axis_m"],b["axis_m"])
        self.assertNotEqual(lowered["local_finish_m"],b["local_finish_m"])
        self.assertNotEqual(lowered["axis_review"]["sha256"],a["axis_review"]["sha256"])

    def test_gap_and_proxy_once(self):
        self.graph["geometric_intersections"]["overlaps"]=[dict(a="wire",b="other",covered="wire")]
        self.assertIsNone(self.project()["vertical_alternatives"][0]["proxy_wire_m"])
        self.graph["geometric_intersections"]["overlaps"]=[]
        p=test_paired_gap.PairTests()
        p.setUp()
        self.addCleanup(p.doCleanups)
        rows,_,g=p.compute()
        rows.append(self.project())
        s=db.aggregate(rows)
        import paired_gap
        paired_gap.finish(g,p.case,rows,s,p.view)
        self.assertEqual(D(s["wire_materials"][0]["combined_m"]),D("0.021"))
        self.assertEqual(s["body"],dict(numerator=2,denominator=3))

    def test_prior_multi_drop_proof_rejects_an_added_complete_member(self):
        x=test_wire_combination.WireCombinationTests()
        x.setUp()
        self.addCleanup(x.doCleanups)
        proof=x.pins()
        self.complete()
        x.rows.append(self.project())
        with self.assertRaisesRegex(ValueError,"incomplete or duplicate"):
            x.apply(proof)

    def test_string_labels_do_not_clear_a_support(self):
        self.complete()
        self.clear["trial"].update(clearance="unknown",transition="unreviewed")
        with self.assertRaisesRegex(ValueError,"clearance"):
            self.project()

    def test_design_clearance_is_for_the_selected_elevation_only(self):
        self.complete()
        self.clear["trial"]["clearance"]["min_axis_m"]="11.956"
        with self.assertRaisesRegex(ValueError,"clearance"):
            self.project()

    def test_length_only_slab_not_promoted_by_other_sources(self):
        self.complete()
        self.f.facts["bay"]["applicability"]="length_only"
        with self.assertRaisesRegex(ValueError,"length-only"):
            self.project()

    def test_pending_route_is_not_cleared_by_adding_another_axis(self):
        self.complete()
        self.add_axis("pending","11.950","m")
        with self.assertRaisesRegex(ValueError,"pending"):
            self.project()

    def test_missing_installed_or_changed_registration(self):
        self.install()
        self.result["inputs"]["sources"]["spatial"]="b"*64
        with self.assertRaisesRegex(ValueError,"registration"):
            self.load()

    def test_proxy_requires_diagnostic_and_source(self):
        self.axes["trial"]["limitations"]=[]
        with self.assertRaisesRegex(ValueError,"limitations"):
            self.project()

    def test_competing_complete_axes_cannot_be_summed(self):
        self.complete()
        self.add_axis("second", "11.940", "m", "candidate")
        self.axes["second"].update(open_items=[], limitations=[])
        self.clear["second"] = dict(self.clear["trial"], axis=self.axes["second"])
        row = self.project()
        self.assertEqual(row["classification"], "competing")
        self.assertIsNone(row["vertical_choice"])
        self.assertIsNone(row["wire_m"])
        self.assertEqual(db.aggregate([row])["wire_materials"], [])

    def ordinary_drop(self):
        # Second independent switch, using the existing midplane evidence reader.
        other = test_local_vertical.VerticalTests()
        other.setUp()
        self.addCleanup(other.doCleanups)
        other.subject["route"]["handle"] = other.row["handle"] = "other"
        other.subject["device"]["handle"] = "other-switch"
        line, = other.inv["routes"]
        switch, = other.inv["devices"]
        line.update(handle="other", end_devices=["other-switch"], layer_kind="lighting")
        line["identity"]["handle"] = "other"
        switch["handle"] = switch["identity"]["handle"] = "other-switch"
        other.space["routes"]["other"] = other.space["routes"].pop("wire")
        other.facts["turn"]["scope"] = "other-switch"
        other.facts["floor"]["role"] = "finish_base"
        other.fact("level", "finish_offset", "0", "note", "room A", unit="m")
        other.case["inputs"]["finish_offset"] = "level"
        other.raw = other.pin("source.json", other.origin)
        for fact in other.facts.values():
            fact["evidence"][0]["sha256"] = other.raw["sha256"]
        other.record.update(route_source=other.cite("line"), device_source=other.cite("device"))
        other.row.update(count=self.f.row["count"], rules=[])
        facts = dict(subject=other.subject, registration_sha256=self.reg, facts=other.record.pop("facts"))
        register = other.pin("facts.json", dict(records={"second":facts}))
        other.record["fact_register"] = dict(sha256=register["sha256"], key="second")
        sheet = other.pin("ordinary.json", other.sheet)
        record, = lv.analyze(other.base, [sheet], [other.raw, register], other.scope, {"sha256":self.reg},
                             other.inv, other.space, {"routes":[other.row]})["routes"]
        graph = deepcopy(self.graph)
        graph["route"] = graph["local_material"]["visible_marks"][0]["target"] = other.subject["route"]
        row = db.route_row(line, other.row, graph, record, ({"inside"}, {"inside"}))
        self.assertEqual(D(row["wire_m"]), D("9.060"))
        return row, other.base

    def test_axis_replay_binds_both_drops(self):
        self.complete()
        row=self.project()
        f=self.f
        axis=row["vertical_alternatives"][0]["axis_review"]["sha256"]
        members=[]
        observations=[]
        geometries={}
        registers={}
        ordinary, other_base = self.ordinary_drop()
        rows=[row,ordinary]
        for i,r in enumerate(rows):
            rid=r["identity"]
            source=r["vertical_sources"]
            pin=source["sheet"]
            file=(self.store if not i else other_base)/pin["path"]
            record=json.loads(file.read_bytes())["records"][0]
            registers[db.key(rid)]=record["fact_register"]
            geometries[db.key(rid)]=dict(t="LWPOLYLINE",closed=False,bulges=[0,0],n=[0,0,1],
                                         v=[[0,i*1000,0],[2000,i*1000,0]])
            members.append(dict(route=rid,device=source["device"],end="end",scenario=r["vertical_choice"],
                                datum=f.subject["datum"]))
            observations.append(dict(route=rid,local_switch=source["device"],end="end",mode=r["vertical_choice"],
                datum=f.subject["datum"],selected_scenario=dict(pin,path=str(file),
                field_path=["records",0,"scenarios",0],expected=record["scenarios"][0])))
        observations[0]["budget_axes"]=axis
        proof=f.pin("proof.json",dict(common_instance=f.scope,members=observations,manifest_sha256=self.manifest))
        case=dict(kind="conditional_wire_combination",version=1,scope=self.scope,manifest_sha256=self.manifest,
                  members=members,evidence=proof)
        s=db.aggregate(rows)
        def apply():
            db.apply_wire_combination(f.base,f.pin("both.json",case),self.scope,self.manifest,
                                      geometries,rows,s,fact_registers=registers)
        with self.assertRaisesRegex(ValueError,"axis binding"):
            apply()
        self.assertIsNone(s["wire_materials"][0]["combined_m"])
        case["budget_axes"]=axis
        apply()
        self.assertEqual(D(s["wire_materials"][0]["combined_m"]),D("18.170246913578"))
        self.assertIsNone(s["whole_dwelling_coverage"])
