"""Two independent synthetic switch drops, one conditional conductor subtotal."""
import hashlib
import json
import sys
import unittest
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from design_budget import aggregate, apply_wire_combination, key
from test_design_budget import sample


class WireCombinationTests(unittest.TestCase):
    def write_pin(self, name, obj):
        raw = json.dumps(obj, sort_keys=True).encode()
        (self.base / name).write_bytes(raw)
        return {"path": name, "sha256": hashlib.sha256(raw).hexdigest()}

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.manifest = hashlib.sha256(b"synthetic manifest").hexdigest()
        self.rows = [sample("wire-A", 2, "direct", "3.125"),
                     sample("wire-B", 3, "conditional", "4.75")]
        identity = {k: v for k, v in self.rows[0]["identity"].items() if k not in ("handle", "owner")}
        self.instance = dict(building="Tower", dwelling="East", floor="3", locator={"window":[-2, -2, 20, 20]})
        self.scope = dict(self.instance, identity=identity)
        self.sheet_instance = deepcopy(self.instance)
        self.registration = hashlib.sha256(b"synthetic registration").hexdigest()
        self.sheet_registration = self.registration
        self.native, self.records, self.members = {}, [], []
        self.fact_registers = {}
        for i, row in enumerate(self.rows):
            route = row["identity"]
            device = dict(route, handle="switch-" + str(i))
            vertices = [[1, i * 4, 0], [3, i * 4, 0]]
            self.native[key(route)] = dict(v=vertices, bulges=[0, 0], t="LWPOLYLINE", closed=False, n=[0, 0, 1])
            chosen = dict(id="local-" + str(i), purpose="candidate", inputs={"span": "bay-" + str(i)})
            register = dict(sha256=hashlib.sha256(b"synthetic endpoint facts").hexdigest(),
                            key="endpoint-" + str(i))
            self.fact_registers[key(route)] = deepcopy(register)
            self.records.append(dict(route=route, device=device, end="end", datum="Floor datum",
                                     fact_register=register, scenarios=[chosen]))
            row.update(vertical_sources=dict(device=device, end="end", registration={"sha256": self.registration}),
                       vertical_choice=chosen["id"],
                       vertical_alternatives=[dict(chosen, standard_case=True, status="conditional",
                           datum="Floor datum", turn_xy_wcs_mm=vertices[-1][:2],
                           conditional_path_m=row["path_m"], unresolved=[])],
                       wire_hypothesis="Ceiling with one local drop.",
                       conduits=[dict(scheme="system", code="Pipe", size="S", path_m=row["path_m"])])
            self.members.append(dict(route=route, device=device, end="end", scenario=chosen["id"], datum="Floor datum"))
        self.summary = aggregate(self.rows)

    def pins(self):
        sheet = self.write_pin("vertical.json", dict(instance=self.sheet_instance, records=self.records,
                                                     registration_sha256=self.sheet_registration))
        observed = []
        for i, row in enumerate(self.rows):
            row["vertical_sources"]["sheet"] = sheet
            member = self.members[i]
            observed.append(dict(route=member["route"], local_switch=member["device"], end=member["end"],
                datum=member["datum"], mode=member["scenario"],
                selected_scenario=dict(sheet, field_path=["records", i, "scenarios", 0],
                                       expected=self.records[i]["scenarios"][0])))
        evidence = self.write_pin("observations.json", dict(common_instance=self.instance, manifest_sha256=self.manifest, members=observed))
        return dict(version=1, kind="conditional_wire_combination", scope=deepcopy(self.scope),
                    manifest_sha256=self.manifest, members=deepcopy(self.members), evidence=evidence)

    def apply(self, case):
        pin = self.write_pin("case.json", case)
        apply_wire_combination(self.base, pin, self.scope, self.manifest, self.native, self.rows, self.summary,
                               fact_registers=self.fact_registers)

    def reject(self, case):
        before = deepcopy(self.summary)
        with self.assertRaises(ValueError):
            self.apply(case)
        self.assertEqual(self.summary, before)

    def test_positive_uses_both_exact_amounts_only_for_conductors(self):
        old = deepcopy(self.summary)
        self.assertIsNone(old["wire_materials"][0]["combined_m"])
        self.apply(self.pins())
        material = self.summary["wire_materials"][0]
        self.assertEqual(Decimal(material["direct_m"]), Decimal("6.25"))
        self.assertEqual(Decimal(material["assumed_m"]), Decimal("14.25"))
        self.assertEqual(Decimal(material["combined_m"]), Decimal("20.50"))
        for field in ("body", "window_lighting", "exclusive_conduit_schemes", "whole_dwelling_coverage"):
            self.assertEqual(self.summary[field], old[field])

    def test_absent_case_preserves_legacy_withholding(self):
        self.assertFalse(self.summary["compatible_combination"])
        self.assertIsNone(self.summary["wire_materials"][0]["combined_m"])
        self.assertNotIn("wire_combination", self.summary)
        self.assertEqual(self.summary["window_lighting"], {"numerator": 2, "denominator": 2})

    def test_wrong_scope_or_manifest(self):
        for field in ("snapshot", "manifest_sha256", "dwelling"):
            with self.subTest(field=field):
                case = self.pins()
                if field == "snapshot":
                    case["scope"]["identity"][field] = "different version"
                elif field == "dwelling":
                    case["scope"][field] = "West"
                else:
                    case[field] = "0" * 64
                self.reject(case)

    def test_wrong_native_instance_endpoint_or_mode(self):
        for field in ("parent_path", "device", "end", "scenario"):
            with self.subTest(field=field):
                case = self.pins()
                member = case["members"][0]
                if field == "parent_path":
                    member["route"][field] = ["other instance"]
                elif field == "device":
                    member[field] = case["members"][1]["device"]
                else:
                    member[field] = "start" if field == "end" else "alternative"
                self.reject(case)

    def test_wrong_subject_in_rehashed_vertical_source(self):
        self.records[0]["device"] = deepcopy(self.records[1]["device"])
        self.reject(self.pins())

    def test_uncovered_or_repeated_local_drop(self):
        for duplicate in (False, True):
            with self.subTest(duplicate=duplicate):
                case = self.pins()
                case["members"].pop()
                if duplicate:
                    case["members"].append(deepcopy(case["members"][0]))
                self.reject(case)

    def test_intersecting_centerlines_do_not_qualify(self):
        second = self.rows[1]
        crossing = [[2, -1, 0], [2, 1, 0]]
        self.native[key(second["identity"])]["v"] = crossing
        second["vertical_alternatives"][0]["turn_xy_wcs_mm"] = crossing[-1][:2]
        self.reject(self.pins())

    def test_foreign_floor_in_rehashed_source_sheet(self):
        self.sheet_instance["floor"] = "other floor"
        self.reject(self.pins())

    def test_shared_device_in_both_valid_source_records(self):
        common_device = self.members[0]["device"]
        self.members[1]["device"] = common_device
        self.records[1]["device"] = common_device
        self.rows[1]["vertical_sources"]["device"] = common_device
        self.reject(self.pins())

    def test_curved_native_route_requires_independent_geometry_evidence(self):
        self.native[key(self.rows[0]["identity"])]["bulges"] = [0.25, 0]
        self.reject(self.pins())

    def test_other_registration_in_rehashed_source_sheet(self):
        self.sheet_registration = hashlib.sha256(b"other registration").hexdigest()
        self.reject(self.pins())

    def test_rehashed_sheet_cannot_substitute_fact_register_or_record_key(self):
        original = self.records[0]["fact_register"]
        for field, value in (("sha256", hashlib.sha256(b"other endpoint facts").hexdigest()),
                             ("key", self.records[1]["fact_register"]["key"])):
            with self.subTest(field=field):
                self.records[0]["fact_register"] = dict(original, **{field: value})
                self.reject(self.pins())
