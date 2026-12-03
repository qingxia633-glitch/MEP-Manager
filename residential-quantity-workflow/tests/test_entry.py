"""Exercise the file entry, changed sources, independent profile and output boundaries."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_inventory import data, ID, LOC, VOC
from test_budget import LIBRARY

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from run import run, write_new
from spatial import evaluate, polygon


class WetEvidenceTests(unittest.TestCase):
    pentagon = [(0, 4), (-4, 1), (-3, -3), (3, -3), (4, 1)]
    star = [pentagon[0], pentagon[2], pentagon[4], pentagon[1], pentagon[3]]

    def inspect(self, loops, point, cover=None):
        reg = {"holdout_hull":cover if cover is not None else [[-12,-12],[12,-12],[12,12],[-12,12]],
               "matrix":[[1,0,0],[0,1,0]], "source_path":["survey"], "target_path":["architecture"]}
        evidence = {"bound_transforms":{"a":reg, "b":dict(reg, target_path=["structure"])},
                    "wet_regions":[{"hatch":str(i), "boundary_handles":["loop"], "contains_texts":["room"],
                                    "polygon_wcs":loop} for i,loop in enumerate(loops)]}
        inventory = {"devices":[{"handle":"S","kind":"light_switch","point":point}],
                     "routes":[{"handle":"R","vertices":[point,[8,6]],"start_devices":["S"],"end_devices":[]}]}
        return evaluate(inventory, evidence, {"architecture":"a", "structure":"b"})

    def test_convex_native_cycle_accepts_both_windings_and_boundary(self):
        rectangle = [(0,0),(4,0),(4,3),(0,3)]
        for loop in (rectangle, self.pentagon):
            for order in (loop[2:]+loop[:2], list(reversed(loop))):
                with self.subTest(order=order):
                    self.assertEqual(len(polygon(order)), len(order))
                    row = self.inspect([order], order[1])["routes"]["R"]
                    self.assertTrue(row["wet_switch_boundary"])
                    self.assertTrue(row["wet_mount_or_boundary"])
                    self.assertFalse(row["wet_switch_proven"])
                    self.assertTrue(self.inspect([order], [1,1])["routes"]["R"]["wet_switch_proven"])
                    self.assertFalse(self.inspect([order], [9,9])["routes"]["R"]["wet_mount_or_boundary"])

    def test_self_crossing_permutation_of_convex_vertices_is_invalid(self):
        with self.assertRaises(ValueError):
            polygon(self.star)

    def test_invalid_or_missing_contour_cannot_authorize_ordinary_finish(self):
        from budget import bounded_dry_proxy
        dry_elsewhere = [(7,7),(8,7),(8,8),(7,8)]
        for bad in (self.star, [(0,0),(0,1),(0,2)], None):
            with self.subTest(contour=bad):
                report = self.inspect([dry_elsewhere, bad], [-3,-2])
                self.assertEqual(report["status"], "invalid wet-region evidence")
                self.assertEqual(report["wet_region_errors"][0]["hatch"], "1")
                row = report["routes"]["R"]
                self.assertEqual(row["both_hulls"], "inside")
                self.assertIsNone(row["wet_switch_proven"])
                self.assertIsNone(row["wet_mount_or_boundary"])
                self.assertFalse(bounded_dry_proxy(row))

    def test_malformed_degenerate_or_nonconvex_vertices_are_rejected(self):
        invalid = [[(0,0),(1,0),(1,1),(0,0)], [(0,0),(1,1),(2,2)],
                   [(0,0),(2,0),(1,1),(2,2),(0,2)], [(0,0),(1,0),[1]],
                   [(0,0),(1,0),(True,1)], [(0,0),(1,0),(float("nan"),1)]]
        for loop in invalid:
            with self.subTest(loop=loop), self.assertRaises(ValueError):
                polygon(loop)

    def test_invalid_registration_polygon_has_no_dry_space_qualification(self):
        from budget import bounded_dry_proxy
        report = self.inspect([self.pentagon], [8,7], cover=self.star)
        self.assertEqual(report["status"], "invalid registration coverage")
        self.assertTrue(report["reason"])
        self.assertFalse(bounded_dry_proxy(report["routes"].get("R", {})))


class EntryTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        def pin(name,obj):
            path=self.base/name
            raw=obj if isinstance(obj,bytes) else json.dumps(obj).encode()
            path.write_bytes(raw)
            return {"path":name,"sha256":hashlib.sha256(raw).hexdigest()}
        self.pin=pin
        dwg=pin("native.dwg",b"synthetic drawing bytes")
        self.id=dict(ID,snapshot=dwg["sha256"])
        self.drawing=dict(self.id,building="tower",revision="r",unit="mm",
                          frame_tags={"building":"building","revision":"revision","unit":"unit","drawing_id":"sheet"})
        self.s=data() | self.id
        self.s["frame"]={"h":"FRAME","att":[{"owner":"FRAME","k":tag,"v":self.drawing[k]}
                                  for k,tag in self.drawing["frame_tags"].items()]}
        self.params=dict(self.id,floors={"level":{"provenance":{"floor":"example contract"}}},
                         systems={"branch":{}},evidence_files=[pin("source.txt",b"reviewed test profile")])
        self.m={"version":1,"drawing":self.drawing,"dwellings":{"left":{"floors":["level"],"system":"branch",
                "locator":LOC}},"sources":{"dwg":dwg,"survey":pin("survey.json",self.s),
                "rules":pin("library.json",LIBRARY),"parameters":pin("parameters.json",self.params)},
                "rule_version":"1.0","vocabulary":VOC}
        self.path=self.base/"manifest.json"

    def invoke(self):
        self.path.write_text(json.dumps(self.m),encoding="utf-8")
        return run(self.path,"left","level")

    def test_cli_discovers_native_records_and_never_overwrites(self):
        self.invoke()
        dest=self.base/"result.json"
        cmd=[sys.executable,"-B",str(ROOT/"run.py"),"--manifest",str(self.path),"--dwelling","left",
             "--floor","level","--output",str(dest)]
        subprocess.run(cmd,check=True,capture_output=True)
        raw=dest.read_bytes()
        result=json.loads(raw)
        self.assertEqual(len(result["inventory"]["routes"]),1)
        self.assertEqual(len(result["rule_applications"]),31)
        self.assertIsNone(result["formal_quantity"])
        self.assertIsNone(result["procurement_quantity"])
        self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
        self.assertEqual(raw,dest.read_bytes())

    def test_file_entry_separates_instance_confirmation_and_reusable_rule(self):
        for handle, x in (("C1",2),("C2",10)):
            self.s["device_instances"].append({
                "h":handle,"name":"fixture","owner":"D","btr":"EE","p":[x,3,0],"l":"symbols",
                "s":[1,1,1],"r":0,"norm":"0,0,1","at":[
                    {"h":"A"+handle,"owner":handle,"k":"A","v":"lamp fixture"}]})
        self.s["geometry_definitions"]={"fixture":{"h":"EE","base":[0,0,0],"members":[
            {"h":"EF","owner":"EE","t":"POINT","p":[0,0,0]}]}}
        self.s["all_wire_edges"][0]["xd"]={k:[{"code":1000,"v":v}] for k,v in
                                          {"linenum":"branch","ltype":"demo","lnoar":"3x1.5"}.items()}
        self.m["sources"]["survey"]=self.pin("survey.json",self.s)
        self.params["systems"]["branch"]={"purpose":"lighting","circuit":"branch","wire_type":"demo",
                                          "cross_section_mm2":"1.5","product_basis":"individual_conductor"}
        level=self.params["floors"]["level"]
        level.update(assumptions={"same_slab_cc":True},contract={"lamp_tail_included":True})
        self.params["floors"]["other"]=level
        self.m["dwellings"]["left"]["floors"].append("other")
        self.m["dwellings"]["second"]={"floors":["level"],"locator":LOC,"system":"branch"}
        source=dict(self.id,handle="AA",building="tower",floor="level",dwelling="left",locator=LOC,
                    decision="internal_budget_confirmed",rule_id="RES-E-003",
                    conditions={"laying":"CC","path_basis":"native_planar",
                                "same_ceiling_plane":True,"no_extra_rise_or_detour":True})
        pin=self.pin("instance.json",{"rows":[source]})
        self.params["confirmation_sources"]=[pin]
        self.params["confirmed_planar"]=[dict(self.id,handle="AA",evidence_ref=dict(pin,row_handle="AA"))]
        self.m["sources"]["parameters"]=self.pin("parameters.json",self.params)
        def check(result, status):
            row,=result["budget"]["routes"]
            self.assertEqual(row["status"],status)
            self.assertEqual(row["scenarios"][0]["wire_m"],"0.024")
            self.assertIsNone(result["formal_quantity"])
            return row["planar_confirmation"]
        self.assertEqual(check(self.invoke(),"internal_confirmed")["row_pointer"],"/rows/0")
        check(run(self.path,"left","other"),"conditional")
        check(run(self.path,"second","level"),"conditional")
        (self.base/"instance.json").write_bytes(b"changed source")
        check(self.invoke(),"conditional")
        (self.base/"instance.json").unlink()
        self.assertEqual(check(self.invoke(),"conditional")["reason"],"missing_or_unverified_confirmation_source")
        bad_ref=self.params["confirmed_planar"][0]["evidence_ref"]
        bad_ref["sha256"]=[]
        self.m["sources"]["parameters"]=self.pin("parameters.json",self.params)
        self.assertEqual(check(self.invoke(),"conditional")["reason"],"missing_source_row_reference")
        self.params["evidence_files"].append(pin)
        self.m["sources"]["parameters"]=self.pin("parameters.json",self.params)
        with self.assertRaises(FileNotFoundError):
            self.invoke()

    def test_drawing_bytes_are_rechecked(self):
        (self.base/"native.dwg").write_bytes(b"other")
        with self.assertRaisesRegex(ValueError,"changed source"):
            self.invoke()

    def test_frame_identity_and_owner_are_checked(self):
        self.s["frame"]["att"][0]["owner"]="other"
        self.m["sources"]["survey"]=self.pin("survey.json",self.s)
        with self.assertRaisesRegex(ValueError,"frame"):
            self.invoke()

    def test_foreign_parameter_profile_is_rejected(self):
        self.params["snapshot"]="b"*64
        self.m["sources"]["parameters"]=self.pin("parameters.json",self.params)
        with self.assertRaisesRegex(ValueError,"foreign project"):
            self.invoke()

    def test_existing_sources_must_still_match(self):
        (self.base/"source.txt").write_text("changed")
        with self.assertRaisesRegex(ValueError,"changed source"):
            self.invoke()

    def test_caller_cannot_supply_route_answers_as_locator(self):
        self.m["dwellings"]["left"]["locator"]=dict(LOC,routes=["answer"])
        with self.assertRaisesRegex(ValueError,"locator"):
            self.invoke()

    def test_real_panel_and_real_label_cannot_be_swapped(self):
        from run import verify_anchor
        loc={"panel":"P1","label_path":["LABEL-B"],"apartment":"b"}
        source=self.pin("anchors.json",{"dwg":"snap","pairs":{"P1":{"path":["LABEL-A"],"value":"a"}}})
        with self.assertRaisesRegex(ValueError,"verified locator"):
            verify_anchor(self.base,source,{"snapshot":["dwg"],"pairs":["pairs"]},loc,"snap")

    def test_gap_trial_scope_is_measured_after_source_pinning(self):
        from run import reviewed_gap_trials
        proof=self.pin("pair.json",{"pair":{"endpoints":["P:end","Q:start"],"finite_crossings":[{"handle":"X"}]}})
        ref=dict(self.id,source=proof,observation_field=["pair"])
        trial=reviewed_gap_trials(self.base,[ref],self.id)[0]
        self.assertEqual(trial["endpoints"],[["P","end"],["Q","start"]])
        with self.assertRaisesRegex(ValueError,"foreign"):
            reviewed_gap_trials(self.base,[dict(ref,drawing_id="different")],self.id)

    def test_wet_room_boundary_and_partial_scope(self):
        area=[[0,0],[10,0],[10,10],[0,10]]
        reg={"holdout_hull":area,"matrix":[[1,0,0],[0,1,0],[0,0,1]],"source_path":["s"],"target_path":["t"]}
        evidence={"bound_transforms":{"a":reg,"b":reg},"wet_regions":[{"hatch":"room","boundary_handles":["edge"],
                    "contains_texts":[{"raw":"wet"}],"polygon_wcs":[[1,1],[4,1],[4,4],[1,4]]}]}
        inv={"devices":[{"handle":"sw","kind":"light_switch","point":[1,3,0]}],
             "routes":[{"handle":"line","vertices":[[1,3,0],[12,3,0]],"start_devices":["sw"],"end_devices":[]}]}
        r=evaluate(inv,evidence,{"architecture":"a","structure":"b"})["routes"]["line"]
        self.assertEqual(r["both_hulls"],"partial")
        self.assertTrue(r["wet_switch_boundary"])
        self.assertFalse(r["wet_switch_proven"])
        with self.assertRaisesRegex(ValueError,"different instances"):
            evaluate(inv,dict(evidence,wet_room_hatch_path=["different"]),{"architecture":"a","structure":"b"})
        inv["devices"][0]["point"]=[25,30,0]
        unknown=evaluate(inv,evidence,{"architecture":"a","structure":"b"})["routes"]["line"]
        self.assertIsNone(unknown["wet_switch_proven"])
        with self.assertRaises(ValueError):
            polygon([[0,0],[1,1],[2,2]])
