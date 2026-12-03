"""Synthetic residential budget contract examples. All dimensions are invented."""
import copy
import hashlib
import json
import tempfile
import sys
import unittest
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from budget import calculate_budget


IDENTITY = {"project_id": "example", "drawing_id": "plan", "snapshot": "a"*64, "parent_path": []}
LIBRARY = {"version": "1.0", "rules": [
    {"id": f"RES-E-{i:03d}", "工程含义": str(i), "证据状态": "test",
     "用户确认状态": "test only", "正式签发授权": False}
    for i in range(1, 32)]}


def device(handle, kind, tag=None):
    attributes = [{"h": "attr-"+handle, "k": "A", "v": tag, "owner": handle}] if tag else []
    return {"handle": handle, "kind": kind, "evidence": {"instance_attributes": attributes}}


def route(handle, start, end, length="2", mark=None):
    marks = [] if mark is None else [{"marker": "m-"+handle, "attrib": "n-"+handle,
                                     "owner": "m-"+handle, "target": handle, "value": mark}]
    return {"handle": handle, "start_devices": start, "end_devices": end, "length_m": length,
            "scope_status": "anchored_candidate", "layer_kind": "lighting", "marks": marks,
            "normalized": {"circuit": "example-branch", "wire_type": "demo", "wire_size": "3x1.5",
                           "conduit": "old", "diameter": "10", "laying": "alternative"}}


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.inv = {"identity": copy.deepcopy(IDENTITY), "devices": [
            device("L1", "ordinary_lamp"), device("L2", "wet_lamp"),
            device("SW", "light_switch", "switch-style"), device("BX", "panel")],
            "routes": [route("alpha", ["L1"], ["L2"], mark=4),
                       route("beta", ["L1"], ["SW"], mark=2),
                       route("gamma", ["BX"], ["L1"])], "gaps": [], "overlaps": []}
        self.p = {"floor": {"lower_m": "10", "upper_m": "13.4", "finish_m": "10.2"},
                  "slab_mm": ["200"], "switch_mounts": {"switch-style": {"bottom_m": "1.1",
                                                                        "unmarked_count": 2}},
                  "system": {"purpose": "lighting", "circuit": "EXAMPLE-BRANCH", "wire_type": "demo",
                             "cross_section_mm2": "1.5", "default_count": 3,
                             "product_basis": "individual_conductor", "raw": "synthetic system"},
                  "contract": {"panel_half_perimeter": True, "lamp_tail_included": True},
                  "assumptions": dict.fromkeys(("same_slab_cc", "slab_center", "ordinary_finish_proxy",
                                                "switch_bottom_as_port", "panel_top_entry",
                                                "unmarked_lighting", "gap_trial"), True),
                  "confirmed_planar": [], "provenance": {"sources": ["synthetic-parameter-book"]}}
        self.s = {"routes": {r["handle"]: {"both_hulls": "inside", "wet_switch_proven": False,
                                            "wet_switch_boundary": False} for r in self.inv["routes"]}}

    def run_case(self):
        return calculate_budget(self.inv, self.p, self.s, LIBRARY)

    def row(self, result, handle):
        return next(r for r in result["routes"] if r["handle"] == handle)

    def test_separate_path_count_contract_reserve_unknown_dimensions(self):
        result = self.run_case()
        s = result["scenarios"][0]
        self.assertEqual(D(s["known_complete_wire_m"]), D("16"))
        self.assertEqual(D(s["modeled_physical_path_m"]), D("6"))
        self.assertEqual(D(self.row(result, "beta")["scenarios"][0]["vertical_m"]), D("2"))
        self.assertIsNone(self.row(result,"gamma")["box"]["wire_reserve_m"])
        self.assertIsNone(result["formal_quantity"])
        self.assertIsNone(result["procurement"])

    def test_native_count_alternatives_are_not_summed(self):
        result = self.run_case()
        self.assertEqual({D(x["known_complete_wire_m"]) for x in result["scenarios"]},
                         {D("16"), D("18")})
        self.assertEqual(self.row(result,"alpha")["count"]["preferred"], 4)

    def test_missing_or_wet_spatial_and_missing_proxy(self):
        for kind in ("missing", "wet", "boundary", "outside", "no_proxy"):
            with self.subTest(kind=kind):
                s = copy.deepcopy(self.s); p = copy.deepcopy(self.p)
                if kind=="missing":
                    s["routes"].pop("beta")
                elif kind=="no_proxy":
                    p["assumptions"]["switch_bottom_as_port"]=False
                elif kind=="outside":
                    s["routes"]["beta"]["both_hulls"]="outside"
                else:
                    s["routes"]["beta"]["wet_switch_"+("proven" if kind=="wet" else "boundary")]=True
                actual=calculate_budget(self.inv,p,s,LIBRARY)
                self.assertIsNone(self.row(actual,"beta")["scenarios"][0]["wire_m"])

    def test_rejected_scope_or_mark_cannot_fall_back_to_system_count(self):
        self.inv["routes"][1]["count_status"]="invalid_binding"
        self.inv["routes"][0]["scope_status"]="ambiguous_scope"
        result=self.run_case()
        self.assertIsNone(self.row(result,"beta")["count"]["preferred"])
        self.assertIsNone(result["scenarios"][0]["known_complete_wire_m"])

    def test_overlap_strictly_covered_path_is_only_counted_once(self):
        self.inv["routes"].append(route("stub",["L1"],[], length="0.2"))
        self.inv["overlaps"]=[{"a":"stub","b":"alpha","covered":"stub","length_m":"0.2"}]
        actual=self.run_case()
        self.assertEqual(self.row(actual,"stub")["category"],"overlap_review")
        self.assertEqual(D(actual["scenarios"][0]["known_complete_wire_m"]), D("16"))

    def test_gap_pair_forward_and_reverse(self):
        self.inv["routes"] += [route("left",["L1"],[],length="1"),route("right",[],["L2"],length="2")]
        gap={"a":"left","b":"right","a_side":-1,"b_side":0,"crossed":["gamma"],
             "length_m":"0.25","unique":True}
        self.inv["gaps"]=[gap,dict(gap,a="right",b="left",a_side=0,b_side=-1)]
        unreviewed=self.run_case()
        self.assertTrue(unreviewed["gap_components"][0]["geometric_candidate"])
        self.assertFalse(any(s["gap_included"] for s in unreviewed["scenarios"]))
        self.p["gap_trials"]=[dict(IDENTITY,endpoints=[["left","end"],["right","start"]],
                                   crossed="gamma",evidence_ref="synthetic pair review")]
        actual=self.run_case()
        self.assertEqual(len(actual["gap_components"]),1)
        first=[s for s in actual["scenarios"] if s["count_policy"]=="design"]
        self.assertEqual({D(s["modeled_subtotal_m"]) for s in first},{D("25"),D("25.75")})
        self.inv["routes"][-1]["scope_status"]="boundary_review"
        incomplete=self.run_case()
        self.assertFalse(any(s["gap_included"] for s in incomplete["scenarios"]))
        self.assertIsNone(self.row(incomplete,"right")["scenarios"][0]["wire_m"])

    def test_invalid_socket_marker_cannot_use_system_default(self):
        from budget import count_evidence
        r=dict(handle="demo",count_status="invalid_binding",marks=[])
        counts=count_evidence(r,{"assumptions":{"unmarked_socket":True}},3,3,{},"socket_pair")
        self.assertIsNone(counts["preferred"])

    def test_source_note_cannot_confirm_matching_or_foreign_identity(self):
        self.p["confirmed_planar"]=[dict(IDENTITY, snapshot="b"*64,handle="alpha",evidence_ref="case note")]
        self.assertEqual(self.row(self.run_case(),"alpha")["status"],"conditional")
        self.p["confirmed_planar"][0]["snapshot"]=IDENTITY["snapshot"]
        self.assertEqual(self.row(self.run_case(),"alpha")["status"],"conditional")

    def planar_example(self):
        native = dict(IDENTITY, space="ModelSpace", handle="alpha")
        self.inv["identity"]["space"] = native["space"]
        self.inv["routes"][0]["identity"] = native
        scope = {"building":"tower", "floor":"level", "dwelling":"west",
                 "locator":{"window":[0,0,10,10]}}
        conditions = {"laying":"CC", "path_basis":"native_planar",
                      "same_ceiling_plane":True, "no_extra_rise_or_detour":True}
        proof = dict(native, **scope, decision="internal_budget_confirmed",
                     rule_id="RES-E-003", conditions=conditions)
        return native, scope, proof

    def test_path_confirmation_with_competing_and_agreeing_wire_counts(self):
        native, scope, proof = self.planar_example()
        alpha = self.inv["routes"][0]
        with tempfile.TemporaryDirectory() as target:
            base = Path(target)
            data = json.dumps({"rows":[proof]}).encode()
            (base/"case.json").write_bytes(data)
            pin = {"path":"case.json","sha256":hashlib.sha256(data).hexdigest()}
            self.p["confirmed_planar"] = [dict(native,evidence_ref=dict(pin,row_handle="alpha"))]
            # Another route keeps both household scenarios present even when alpha's counts agree.
            for raw, status, alternative, subtotal in (
                (3,"conditional",6,None), (4,"internal_confirmed",8,"8")
            ):
                with self.subTest(raw_count=raw):
                    alpha["normalized"]["wire_size"] = f"{raw}x1.5"
                    result = calculate_budget(self.inv,self.p,self.s,LIBRARY,confirmation_base=base,
                                              confirmation_pins=[pin],instance_scope=scope)
                    row = self.row(result,"alpha")
                    self.assertEqual(row["planar_confirmation"]["status"],"instance_confirmed")
                    self.assertEqual(row["status"],status)
                    scenarios = {s["count_policy"]:s for s in result["scenarios"]}
                    self.assertEqual(set(scenarios),{"design","native_alternative"})
                    for policy, wire in (("design",8),("native_alternative",alternative)):
                        scenario = scenarios[policy]
                        piece, = [p for p in scenario["wire_components"] if p["handle"]=="alpha"]
                        self.assertEqual((D(piece["path_m"]),D(piece["wire_m"])),(D(2),D(wire)))
                        self.assertEqual(scenario["confirmed_wire_m"],subtotal)

    def test_confirmed_subtotal_uses_contributors_in_each_slab_scenario(self):
        from budget import summarize
        row = {"status":"internal_confirmed","category":"lamp_pair","count":{"preferred":4,"alternative":None},
               "scenarios":[{"wire_m":D(8),"path_m":D(2),"reserve_per_wire_m":D(0)},{"wire_m":None}]}
        scenarios = summarize({"alpha":row},[],[D(100),D(200)],self.p)
        self.assertEqual([s["confirmed_wire_m"] for s in scenarios],[D(8),None])

    def test_scoped_planar_record_from_disk(self):
        native, scope, proof = self.planar_example()
        self.inv["routes"][0]["normalized"]["wire_size"] = "4x1.5"
        with tempfile.TemporaryDirectory() as target:
            base = Path(target)
            def replay(rows, *, target_scope=scope, claim=None, missing=False, pinned=True, record_ids=(None,)):
                raw = json.dumps({"rows":rows}).encode()
                pin = {"path":"case.json","sha256":hashlib.sha256(raw).hexdigest()}
                (base/pin["path"]).write_bytes(raw)
                if missing:
                    (base/pin["path"]).unlink()
                self.p["confirmed_planar"] = [dict(native, evidence_ref=dict(pin,row_handle="alpha",
                    **({"record_id":key} if key else {})), **(claim or {})) for key in record_ids]
                result = calculate_budget(self.inv,self.p,self.s,LIBRARY,confirmation_base=base,
                                          confirmation_pins=[pin] if pinned else [],instance_scope=target_scope)
                row = self.row(result,"alpha")
                self.assertEqual(D(row["scenarios"][0]["wire_m"]),D("8"))
                self.assertIsNone(row["formal_wire"])
                return row["status"]
            for label, rows, options in (
                ("documented instance",[proof],{}), ("repeat use",[proof],{}),
                ("different floor",[proof],{"target_scope":dict(scope,floor="other")}),
                ("different dwelling",[proof],{"target_scope":dict(scope,dwelling="other")}),
                ("other native locator",[proof],{"target_scope":dict(scope,locator={"window":[1,1,11,11]})}),
                ("claim disagrees",[proof],{"claim":{"floor":"elsewhere"}}),
                ("missing file",[proof],{"missing":True}), ("unlisted file",[proof],{"pinned":False}),
                ("absent floor",[{k:v for k,v in proof.items() if k!="floor"}],{}),
                ("no decision",[dict(proof,decision="candidate")],{}),
                ("other rule",[dict(proof,rule_id="RES-E-004")],{}),
                ("unconfirmed conditions",[dict(proof,conditions=dict(proof["conditions"],no_extra_rise_or_detour=False))],{}),
                ("duplicate scoped source",[proof,dict(proof,decision="candidate")],{}),
            ):
                with self.subTest(label=label):
                    self.assertEqual(replay(rows,**options),"internal_confirmed" if label in
                                     ("documented instance","repeat use") else "conditional")
            first = dict(proof,record_id="first")
            other = dict(proof,record_id="second",floor="elsewhere")
            for refs in ((None,),("first","second")):
                self.assertEqual(replay([first,other],record_ids=refs),"internal_confirmed")
            self.assertEqual(replay([first,dict(other,floor=scope["floor"],decision="candidate")],
                                    record_ids=("first",)),"conditional")
            self.assertEqual(replay([dict(proof,project_id="foreign")],
                                    target_scope=dict(scope,project_id="foreign")),"conditional")
            for key in native:
                with self.subTest(foreign_source_field=key):
                    value = ["foreign"] if key=="parent_path" else "foreign"
                    self.assertEqual(replay([dict(proof,**{key:value})]),"conditional")

    def test_mismatched_or_disabled_system_preserves_raw_and_blocks_quantity(self):
        self.inv["routes"][1]["normalized"]["wire_type"]="other"
        result=self.run_case()
        self.assertIsNone(self.row(result,"beta")["scenarios"][0]["wire_m"])
        self.assertEqual(self.row(result,"beta")["normalized"]["wire_type"],"other")
        self.assertEqual(D(result["scenarios"][0]["known_complete_wire_m"]),D("8"))

    def test_ambiguous_device_and_wrong_annotation_owner(self):
        self.inv["routes"][1]["end_devices"]=["SW","L2"]
        self.inv["routes"][0]["marks"][0]["owner"]="bad"
        result=self.run_case()
        self.assertIsNone(result["scenarios"][0]["known_complete_wire_m"])

    def test_missing_or_formalized_rule_library_rejected(self):
        for mutation in (lambda r:r.pop(),lambda r:r[0].update({"正式签发授权":True})):
            lib=copy.deepcopy(LIBRARY); mutation(lib["rules"])
            with self.assertRaises(ValueError):
                calculate_budget(self.inv,self.p,self.s,lib)


if __name__ == "__main__":
    unittest.main()

