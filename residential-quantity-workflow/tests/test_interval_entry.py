"""Exercise the public file boundary with synthetic inputs and independently expected intervals."""
import hashlib
import json
import shutil
import subprocess
import tempfile
import sys
from decimal import Decimal
from pathlib import Path
import unittest

import test_entry

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from route_intervals import verified_hull


class FileIntervalTests(unittest.TestCase):
    def setUp(self):
        fixture = test_entry.EntryTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.base, self.pin = fixture.base, fixture.pin
        self.entry = ROOT/"route_intervals.py"
        self.manifest, self.identity, self.survey = fixture.m, fixture.id, fixture.s
        # One native with an endpoint outside both windows.
        self.route = self.survey["all_wire_edges"][0]
        self.route.update(t="LINE", v=[[-2,2,0],[6,2,0]])
        self.survey["window"] = [-3,-3,10,10]
        self.manifest["sources"]["survey"] = self.pin("survey.json", self.survey)
        self.doc = dict(snapshot=self.identity["snapshot"], left=[[0,0],[4,0],[4,4],[0,4]],
                        right=[[4,0],[8,0],[8,4],[4,4]])
        self.boundary = self.pin("areas.json", self.doc)
        self.regions = [dict(id=k, version="survey-1", basis="candidate", kind="survey_window",
                             boundary=dict(source=self.boundary, vertices_path=[k], snapshot_path=["snapshot"]))
                        for k in ("left", "right")]

    def invoke(self, output):
        manifest = self.base/"manifest.json"
        selection = self.base/"selection.json"
        manifest.write_text(json.dumps(self.manifest), encoding="utf8")
        selection.write_text(json.dumps(dict(version=1, identity=self.identity, regions=self.regions)),
                             encoding="utf8")
        return subprocess.run([sys.executable, "-B", str(self.entry),
                               "--manifest",str(manifest), "--regions",str(selection),
                               "--output",str(self.base/output)], capture_output=True)

    def architectural_input(self, reviewed=True):
        # A private copy of the installed CLI and its dependencies. The project
        # input directory is separate and never supplies a registry location.
        install = tempfile.TemporaryDirectory()
        self.addCleanup(install.cleanup)
        root = Path(install.name)
        for folder in (ROOT.name, "model-core", "regional-device-inventory", "geometry-connection",
                       "project-evidence-discovery", "project-drawing-registry", "local-spatial-registration",
                       "quantity-eligibility"):
            (root/folder).mkdir()
            for module in (ROOT.parent/folder).glob("*.py"):
                shutil.copyfile(module, root/folder/module.name)
        shutil.copyfile(ROOT.parent/"evidence_identity.py", root/"evidence_identity.py")
        self.entry = root/ROOT.name/"route_intervals.py"
        reg = HoldoutTests().sample()
        target = self.pin("architecture.dwg", b"synthetic architecture")
        self.doc.update(target=target["sha256"], reviewed=dict(source_path=["source instance"],
            target_path=["target instance"], matrix=reg["matrix"], inverse=reg["inverse"], holdout_max_mm=0))
        self.boundary = self.pin("areas.json", self.doc)
        r = self.regions[0]
        self.regions = [r]
        r.update(kind="platform", boundary=dict(source=self.boundary, vertices_path=["left"],
                 snapshot_path=["snapshot"], target_snapshot_path=["target"], registration_scope_path=["left"],
                 reviewed_registration_path=["reviewed"]))
        reg.update(candidate=self.doc["left"], inputs={"areas.json":self.boundary["sha256"]},
                   chains=[dict(file="native.dwg", sha256=self.identity["snapshot"], chain=[dict(h="source instance")]),
                           dict(file=target["path"], sha256=target["sha256"], chain=[dict(h="target instance")])])
        captures = {}
        for side, chain in zip(("source", "target"), reg["chains"]):
            step, = chain["chain"]
            step.update(owner="model", definition="wall-def", visible=True, scale=[1,1,1],
                        base=[0,0,0], normal=[0,0,1], insertion=[0,0,0], rotation=0)
            polys = []
            for row in reg["rows"]:
                vertex = [*row[side]["xy"], 0]
                vertices = [vertex, [vertex[0]+1, vertex[1]+2, 0]]
                signature = hashlib.sha256(json.dumps(
                    [vertices, "wall", True, False, [0,0,1], 0]).encode()).hexdigest()
                row[side].update(signature=signature, vertex_index=0, local_xy_and_bulge=vertex)
                polys.append(dict(h=row[side]["handle"], owner="wall-def", v=vertices, layer="wall",
                                  visible=True, closed=False, elevation=0, normal=[0,0,1]))
            captures[side] = dict(chain, polys=polys)
        native = self.pin("walls.json", captures)
        reg["inputs"][native["path"]] = native["sha256"]
        self.manifest["spatial_witness_bases"] = {"reviewed": dict(native=native,
            selection=self.pin("original-selection.json", reg), frames=["source", "target"])}
        r["witness_basis"] = "reviewed"
        if reviewed:
            # Freeze these once before any per-case changes to the request.
            scope = dict(drawing=dict(self.identity, revision="r"),
                         region=dict(id="left", version="survey-1", kind="platform"))
            basis = self.manifest["spatial_witness_bases"]["reviewed"]
            record = dict(version=1, scope=scope, frames=["source", "target"],
                          instances=[dict(file="native.dwg", snapshot=self.identity["snapshot"],
                                          path=["source instance"]),
                                     dict(file="architecture.dwg", snapshot=target["sha256"],
                                          path=["target instance"])],
                          boundary=dict(sha256=self.boundary["sha256"], vertices_path=["left"],
                                        registration_scope_path=["left"], reviewed_registration_path=["reviewed"]),
                          native_sha256=native["sha256"], selection_sha256=basis["selection"]["sha256"])
            directory = self.entry.parent/"reviewed-spatial-selections"
            directory.mkdir()
            name = hashlib.sha256(json.dumps(scope, sort_keys=True, ensure_ascii=False,
                                             separators=(",", ":")).encode()).hexdigest()
            self.review_path = directory/(name + ".json")
            self.review_path.write_text(json.dumps(record), encoding="utf8")
        return reg

    def test_partial_architectural_coverage_for_platform(self):
        reg = self.architectural_input()
        self.regions[0]["registration"] = self.pin("reg.json",reg)
        self.route["v"] = [[0,0.5,0],[2,0.5,0]]
        self.manifest["sources"]["survey"] = self.pin("survey.json",self.survey)
        proc = self.invoke("bounded.json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        region, = json.loads((self.base/"bounded.json").read_bytes())["regions"]
        observed, = region["routes"].values()
        self.assertEqual([r["spatial_class"] for r in observed["intervals"]], ["unresolved","inside","unresolved"])
        self.assertFalse(region["complete_area_covered"])
        self.assertEqual([list(map(Decimal, r["t"])) for r in observed["intervals"]],
                         [[0, Decimal("0.25")], [Decimal("0.25"), Decimal("0.5")], [Decimal("0.5"), 1]])
        self.assertEqual(region["reviewed_selection_record_sha256"],
                         hashlib.sha256(self.review_path.read_bytes()).hexdigest())

    def test_architecture_requires_an_independent_selection_record(self):
        reg = self.architectural_input(reviewed=False)
        self.regions[0]["registration"] = self.pin("reg.json", reg)
        proc = self.invoke("unreviewed.json")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn(b"missing reviewed spatial selection", proc.stderr)
        self.assertFalse((self.base/"unreviewed.json").exists())

    def assert_rejected(self, reason):
        proc = self.invoke("denied.json")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn(reason.encode(), proc.stderr)
        self.assertFalse((self.base/"denied.json").exists())

    def test_project_side_record_cannot_register_a_selection(self):
        reg = self.architectural_input()
        self.regions[0]["registration"] = self.pin("reg.json", reg)
        adjacent = self.base/"reviewed-spatial-selections"
        adjacent.mkdir()
        self.review_path.rename(adjacent/self.review_path.name)
        self.assert_rejected("missing reviewed spatial selection")

    def test_fit_and_holdout_roles_require_the_registered_archive(self):
        reg = self.architectural_input()
        self.route["v"] = [[0,0.5,0],[2,0.5,0]]
        self.manifest["sources"]["survey"] = self.pin("survey.json", self.survey)
        for i, row in enumerate(reg["rows"]):
            row["group"] = "holdout" if i < 3 else "fit"
        reg["common_projected_hull"] = [[0,0],[2,0],[0,2]]
        edited = self.pin("regrouped.json", reg)
        self.regions[0]["registration"] = edited
        self.assert_rejected("reviewed witness selection mismatch")
        self.manifest["spatial_witness_bases"]["reviewed"]["selection"] = edited
        self.assert_rejected("unreviewed spatial witness selection")

    def test_review_applies_only_to_its_region_version(self):
        reg = self.architectural_input()
        self.regions[0]["registration"] = self.pin("reg.json", reg)
        self.regions[0]["version"] = "different"
        self.assert_rejected("missing reviewed spatial selection")

    def publish_candidate_registration(self, reg):
        """Prepare a consistent new project snapshot. Leave the installation record untouched."""
        basis = self.manifest["spatial_witness_bases"]["reviewed"]
        capture = json.loads((self.base/basis["native"]["path"]).read_bytes())
        for name, frame in zip(basis["frames"], reg["chains"]):
            capture[name].update(frame)
        basis["native"] = self.pin("walls.json", capture)
        boundary = self.pin("areas.json", self.doc)
        self.regions[0]["boundary"]["source"] = boundary
        reg["inputs"] = {"areas.json":boundary["sha256"], "walls.json":basis["native"]["sha256"]}
        self.regions[0]["registration"] = basis["selection"] = self.pin("candidate.json", reg)

    def test_foreign_snapshot_record_cannot_be_reused(self):
        reg = self.architectural_input()
        drawing = self.pin("native.dwg", b"another synthetic drawing edition")
        self.manifest["sources"]["dwg"] = drawing
        for item in (self.identity, self.manifest["drawing"], self.survey, self.doc):
            item["snapshot"] = drawing["sha256"]
        self.manifest["sources"]["survey"] = self.pin("survey.json", self.survey)
        reg["chains"][0]["sha256"] = drawing["sha256"]
        self.publish_candidate_registration(reg)
        self.assert_rejected("missing reviewed spatial selection")

    def test_foreign_instance_record_cannot_be_reused(self):
        reg = self.architectural_input()
        reg["chains"][1]["chain"][0]["h"] = "another target instance"
        self.doc["reviewed"]["target_path"] = ["another target instance"]
        self.publish_candidate_registration(reg)
        self.assert_rejected("reviewed selection instance mismatch")

    def test_unregistered_capture_and_archive_pair(self):
        reg = self.architectural_input()
        basis = self.manifest["spatial_witness_bases"]["reviewed"]
        original = json.loads((self.base/basis["native"]["path"]).read_bytes())
        basis["native"] = self.pin("new-walls.json", dict(original, edition="other"))
        reg["inputs"]["new-walls.json"] = basis["native"]["sha256"]
        self.regions[0]["registration"] = basis["selection"] = self.pin("new-archive.json", reg)
        self.assert_rejected("unreviewed spatial capture")

    def test_rehashed_derived_holdouts_cannot_extend_native_coverage(self):
        reg = self.architectural_input()
        self.route["v"] = [[0,0.5,0],[2,0.5,0]]
        self.manifest["sources"]["survey"] = self.pin("survey.json",self.survey)
        points = [[-1,-1],[10,-1],[-1,10]]
        for row, point in zip(reg["rows"][3:], points):
            for side in ("source", "target"):
                row[side]["xy"] = point
        reg["common_projected_hull"] = points
        self.regions[0]["registration"] = self.pin("expanded.json", reg)
        proc = self.invoke("wrong.json")
        self.assertEqual(proc.returncode, 2, proc.stderr)
        self.assertIn(b"native witness WCS mismatch", proc.stderr)
        self.assertFalse((self.base/"wrong.json").exists())

    def test_substituted_capture_is_not_bound_to_archived_selection(self):
        reg = self.architectural_input()
        basis = self.manifest["spatial_witness_bases"]["reviewed"]
        capture = json.loads((self.base/basis["native"]["path"]).read_bytes())
        capture["source"]["polys"][0]["v"][1][0] += 1
        basis["native"] = self.pin("replacement.json", capture)
        reg["inputs"]["replacement.json"] = basis["native"]["sha256"]
        self.regions[0]["registration"] = self.pin("reg.json", reg)
        proc = self.invoke("bad.json")
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b"unbound native wall capture", proc.stderr)
        self.assertFalse((self.base/"bad.json").exists())

    def test_shallow_arc_outside_from_native_file(self):
        self.route.update(t="LWPOLYLINE", n=[0,0,1], v=[[0,0,0],[100000,0,0]], bulges=[1e-9,0])
        self.survey["window"] = [-1000,-1000,101000,1000]
        self.manifest["sources"]["survey"] = self.pin("survey.json", self.survey)
        self.regions = self.regions[:1]
        self.doc["left"] = [[-1000,-1000],[101000,-1000],[101000,-0.000075],[-1000,-0.000075]]
        self.regions[0]["boundary"]["source"] = self.pin("areas.json", self.doc)
        proc = self.invoke("shallow.json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        region, = json.loads((self.base/"shallow.json").read_bytes())["regions"]
        route, = region["routes"].values()
        row, = route["intervals"]
        self.assertEqual((row["t"], row["spatial_class"]), (["0","1"], "outside"))

    def test_registration_requires_independent_native_source_and_selected_vertex(self):
        reg = self.architectural_input()
        for reason in ["unbound native witness basis", "reviewed witness selection mismatch"]:
            with self.subTest(reason=reason):
                self.regions[0]["witness_basis"] = "unregistered" if reason.startswith("unbound") else "reviewed"
                reg["rows"][0]["source"]["vertex_index"] = 1
                self.regions[0]["registration"] = self.pin("reg.json", reg)
                proc = self.invoke("wrong.json")
                self.assertEqual(proc.returncode, 2)
                self.assertIn(reason.encode(), proc.stderr)
                self.assertFalse((self.base/"wrong.json").exists())

    def test_rehashed_wrong_native_registration_instance_is_rejected(self):
        reg = self.architectural_input()
        reg["chains"][1]["chain"][0]["h"] = "different instance"
        self.regions[0]["registration"] = self.pin("reg.json",reg)
        proc = self.invoke("wrong.json")
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b"wrong registration instance",proc.stderr)
        self.assertFalse((self.base/"wrong.json").exists())

    def test_rehashed_enlarged_registration_scope_is_rejected(self):
        reg = self.architectural_input()
        reg["candidate"] = [[-5,-5],[9,-5],[9,9],[-5,9]]
        self.regions[0]["registration"] = self.pin("reg.json",reg)
        proc = self.invoke("wider.json")
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b"registration scope mismatch",proc.stderr)

    def test_joint_partition_is_unique_across_two_windows(self):
        process = self.invoke("result.json")
        self.assertEqual(process.returncode, 0, process.stderr)
        data = json.loads((self.base/"result.json").read_bytes())
        self.assertEqual(len(data["routes"]), 1)
        key, parent = next(iter(data["routes"].items()))
        self.assertEqual(parent["native"], self.route)
        pieces = parent["joint_spatial_sections"]
        self.assertEqual([Decimal(r["length_mm"]) for r in pieces], [2,4,2])
        self.assertEqual(sum(Decimal(r["length_mm"]) for r in pieces), Decimal(parent["native_length_mm"]))
        self.assertTrue(all(len(r["observations"]) == 2 for r in pieces))
        self.assertEqual([list(r["routes"]) for r in data["regions"]], [[key],[key]])
        self.assertIsNone(parent["electrical_service"])
        self.assertIsNone(parent["material_allocation"])
        self.assertTrue(all(data[k] is None for k in ("procurement","formal_wire","formal_conduit","dwelling_budget_coverage")))

    def test_shared_edge_once_and_both_references(self):
        self.route["v"] = [[4,1,0],[4,3,0]]
        self.manifest["sources"]["survey"] = self.pin("survey.json", self.survey)
        proc = self.invoke("shared.json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads((self.base/"shared.json").read_bytes())
        key, parent = next(iter(data["routes"].items()))
        self.assertEqual(len(parent["joint_spatial_sections"]), 1)
        self.assertEqual(Decimal(parent["joint_spatial_sections"][0]["length_mm"]), 2)
        for reg in data["regions"]:
            row, = reg["routes"][key]["intervals"]
            self.assertEqual(row["spatial_class"], "boundary")

    def test_changed_boundary_file_rejected_before_output(self):
        (self.base/"areas.json").write_text("{}", encoding="utf8")
        proc = self.invoke("absent.json")
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b"changed source", proc.stderr)
        self.assertFalse((self.base/"absent.json").exists())

    def test_unavailable_region_preserves_native_parent(self):
        self.regions[0].pop("boundary")
        proc = self.invoke("incomplete.json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads((self.base/"incomplete.json").read_bytes())
        key, parent = next(iter(data["routes"].items()))
        rows = data["regions"][0]["routes"][key]["intervals"]
        self.assertEqual([r["spatial_class"] for r in rows], ["unresolved"])
        self.assertEqual(Decimal(parent["native_length_mm"]), 8)

    def test_duplicate_region_reference_rejected(self):
        self.regions[1]["id"] = self.regions[0]["id"]
        proc = self.invoke("bad.json")
        self.assertEqual(proc.returncode, 2)
        self.assertIn(b"duplicate region", proc.stderr)


class HoldoutTests(unittest.TestCase):
    def sample(self):
        rows = []
        for i, p in enumerate([[0,0],[2,0],[0,2],[0,1],[1,0],[1,1]]):
            witness = dict(handle=str(i), signature=str(i), xy=p)
            rows.append(dict(group="fit" if i < 3 else "holdout", source=witness, target=dict(witness),
                             forward_mm=0, reverse_mm=0))
        m = [[1,0,0],[0,1,0],[0,0,1]]
        return dict(rows=rows, matrix=m, inverse=m, common_projected_hull=[[0,1],[1,0],[1,1]])

    def test_hull_is_checked_against_two_sided_observations(self):
        self.assertEqual(len(verified_hull(self.sample(), 0)), 3)
        reg = self.sample()
        reg["common_projected_hull"][0] = [-10,1]
        with self.assertRaisesRegex(ValueError, "registration domain mismatch"):
            verified_hull(reg, 0)

    def test_reused_holdout_feature_is_rejected(self):
        reg = self.sample()
        reg["rows"][-1]["source"]["handle"] = reg["rows"][0]["source"]["handle"]
        with self.assertRaisesRegex(ValueError, "reused registration feature"):
            verified_hull(reg, 0)
