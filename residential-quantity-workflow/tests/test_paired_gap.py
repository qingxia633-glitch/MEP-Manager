"""Synthetic, independent dimensions. Exercise the actual trial, view rows and totals."""
import hashlib
import json
import sys
import unittest
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_budget
import test_wire_combination
from design_budget import aggregate, route_row
from interval_geometry import ring
from paired_gap import prepare, finish, validate_scope, read_case
from run import replay_pair


class PairTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.member_kind = "line_members"
        self.fixture = f = test_budget.BudgetTests()
        f.setUp()
        ident = f.inv["identity"]
        ident.update(project_id="P", drawing_id="D", space="M", snapshot="S")
        self.scope = dict(identity=ident, dwelling="East", floor="3", building="Tower", locator={"window":[-2,-2,20,20]})
        self.inputs = dict(manifest=hashlib.sha256(b"synthetic manifest").hexdigest(), sources=dict(survey="2"*64))
        self.view = dict(paired_gap="a"*64,scope=self.scope, body=["home","v"], window=["window","v"],
                         regions=dict(sha256="3"*64), spatial_project=dict(sha256="4"*64))
        self.spatial = {"routes": {}}
        self.domain = (ring([[0,0],[9,0],[9,8],[0,8]]), [ring([[-1,-1],[10,-1],[10,9],[-1,9]])])
        f.inv.update(devices=[test_budget.device(k,"ordinary_lamp") for k in ("X","Y")],
                     routes=[test_budget.route("A", ["X"], [], "0.002"),
                             test_budget.route("B", [], ["Y"], "0.003")],
                     open_ends=[dict(handle="A",endpoint="end",reason="no_observed_contact"),
                                dict(handle="B",endpoint="start",reason="no_observed_contact")])
        self.identity = lambda h:dict(ident,owner="o",handle=h)
        self.gap = dict(a="A",a_side="end",b="B",b_side="start",crossed=["C"],
                        unique=True,length_m="0.002",engineering_approval=None)
        f.inv["gaps"] = [self.gap]
        for a,b,c,y in [("A","B","C",2),("U","V","W",6)]:
            self.line(a,[1,y,0],[3,y,0])
            self.line(b,[5,y,0],[8,y,0])
            self.line(c,[4,y-1,0],[4,y+1,0],"branch")
        for r in f.inv["routes"]:
            h = r["handle"]
            r.update(identity=dict(ident,handle=h), owner="o", vertices=self.native(h)["v"])
        def pair(a,b,c):
            return dict(ends=[dict(route=self.identity(h),end=s,wcs=self.native(h)["v"][i])
                              for h,s,i in [(a,"end",1),(b,"start",0)]], crossed=self.identity(c))
        def witness(a,b,c,y):
            return dict(handles=[a,b,c], before=[3,y], after=[5,y], gap_m="0.002",
                        along_gap="0.5", along_crossed="0.5")
        index = json.dumps(dict(snapshot=ident["snapshot"], rule="same ceiling lighting")).encode()
        (self.base/"index").write_bytes(index)
        self.index = dict(path="index", sha256=hashlib.sha256(index).hexdigest())
        geometry = dict(snapshot=ident, source_sha256=self.index["sha256"], native=witness("A","B","C",2),
                        independent_pattern=witness("U","V","W",6))
        raw = json.dumps(geometry).encode()
        (self.base/"geometry").write_bytes(raw)
        self.geometry = dict(path="geometry",sha256=hashlib.sha256(raw).hexdigest())
        self.case = dict(version=1, kind="paired_gap_design_wire", scope=self.scope,
                         manifest_sha256=self.inputs["manifest"], survey_sha256="2"*64,
                         regions_sha256="3"*64, spatial_project_sha256="4"*64,
                         body=["home","v"],window=["window","v"],scenario="same_slab_cc",
                         pair=pair("A","B","C"),control=pair("U","V","W"),
                         material=dict(model="demo",section_mm2="1.5",count=3,basis="conditional"),
                         lamps=[self.identity("X"),self.identity("Y")],
                         observations=[self.observation("one",["A:end","B:start"])],
                         combine=dict(prior=[],wire_combination_sha256=None))

    def line(self,h,a,b,layer="main"):
        x=dict(h=h,owner="o",t="LINE",v=[a,b],l=layer,closed=False)
        self.spatial["routes"][h]=dict(identity=self.identity(h),native=x,
            endpoint_contacts=[dict(status="not_observed", devices={}) for _ in range(2)])

    def native(self,h):
        return self.spatial["routes"][h]["native"]

    def observation(self,name,ends):
        raw=json.dumps(dict(original=self.scope["identity"], native_geometry=self.geometry,
                            report=dict(endpoints=ends,finite_crossings=[dict(handle="C",t=".5",u=".5")]))).encode()
        (self.base/name).write_bytes(raw)
        return dict(self.scope["identity"],source=dict(path=name,sha256=hashlib.sha256(raw).hexdigest()),
                    observation_field=["report"], source_index=self.index, snapshot_field=["snapshot"],
                    count_clause_field=["rule"], count_clause="same ceiling lighting")

    def compute(self,extra=None):
        f=self.fixture
        validate_scope(self.case,self.view,self.inputs)
        trial=replay_pair(self.base,self.case["observations"],self.scope["identity"],f.p,
                          lambda p:test_budget.calculate_budget(f.inv,p,f.s,test_budget.LIBRARY))
        group=prepare(self.case,f.inv,trial,self.spatial,self.domain)
        rows=[]
        for r,item in zip(f.inv["routes"],trial["routes"]):
            dev=lambda h: dict(identity=self.identity(h),kind="ordinary_lamp",
                               witnesses={self.member_kind:[dict(member_path=[h,"edge"])]})
            endpoint=lambda s: dict(devices=[dev(h) for h in r[s+"_devices"]],
                                    status="observed" if r[s+"_devices"] else "not_observed")
            marks = [dict(target=self.identity(r["handle"]), interval=[0,1], value=m["value"])
                     for m in r["marks"]]
            topo=dict(route=self.identity(r["handle"]),endpoints={s:endpoint(s) for s in ["start","end"]},
                      local_material=dict(native_fields=r["normalized"],count_status="direct" if marks else "native_only",
                                          visible_marks=marks,self_count=3),
                      geometric_intersections=dict(overlaps=f.inv["overlaps"],gaps=[self.gap],crossings=[]),
                      system_row={},system_field_status={},design_context={},relations=dict(membership=None),
                      configuration_candidate=None,contract_context=[])
            rows.append(route_row(r,item,topo,None,({"inside"},{"inside"}),paired_gap=group))
        if extra:
            rows.extend(extra.rows)
        summary=aggregate(rows)
        if extra:
            self.assertEqual(extra.scope,self.scope)
            self.assertEqual(extra.manifest,self.inputs["manifest"])
            extra.summary=summary
            proof=extra.pins()
            extra.rows=rows
            extra.apply(proof)
            self.view["wire_combination"]={"sha256":summary["wire_combination"]["source"]["sha256"]}
            self.case["combine"]=dict(prior=[r["identity"] for r in extra.rows if r.get("vertical_choice")],
                                      wire_combination_sha256=self.view["wire_combination"]["sha256"])
        finish(group,self.case,rows,summary,self.view)
        return rows,summary,group

    def test_positive_finite_gap_once(self):
        rows,s,g=self.compute()
        self.assertEqual([Decimal(r["wire_m"]) for r in rows],[Decimal("0.006"),Decimal("0.009")])
        self.assertEqual(Decimal(g["wire_m"]),Decimal("0.006"))
        self.assertEqual(Decimal(g["group_wire_m"]),Decimal("0.021"))
        m=s["wire_materials"][0]
        self.assertEqual(Decimal(m["assumed_m"]),Decimal("0.015"))
        self.assertEqual(Decimal(m["combined_m"]),Decimal("0.021"))
        self.assertEqual(s["body"],dict(numerator=2,denominator=2))
        self.assertEqual(s["window_lighting"],s["body"])
        self.assertEqual([r["identity"]["handle"] for r in rows],["A","B"])
        self.assertTrue(all(r["circuit"] is None and r["formal_wire"] is None and r["formal_conduit"] is None
                            and r["procurement"] is None for r in rows))
        self.assertIsNone(g["electrical_connection"])
        self.assertIsNone(g["contract_quantity"])
        self.assertIsNone(g["procurement"])

    def test_reverse_repeated_observations(self):
        _,_,g=self.compute()
        self.case["pair"]["ends"].reverse()
        self.case["observations"].append(self.observation("another",["B:start","A:end"]))
        _,s,again=self.compute()
        self.assertEqual(g["id"],again["id"])
        self.assertEqual(Decimal(s["wire_materials"][0]["combined_m"]),Decimal("0.021"))

    def test_missing_combination_preserves_group_only(self):
        self.case.pop("combine")
        _,s,g=self.compute()
        self.assertIsNone(s["wire_materials"][0]["combined_m"])
        self.assertEqual(Decimal(g["group_wire_m"]),Decimal(".021"))

    def test_two_drop_combination(self):
        x=test_wire_combination.WireCombinationTests()
        x.setUp()
        self.addCleanup(x.doCleanups)
        for r in x.rows:
            r.update(model="demo",section_mm2="1.5")
        _,s,_=self.compute(x)
        self.assertEqual(Decimal(s["wire_materials"][0]["combined_m"]),Decimal("20.521"))

    def test_wrong_scope(self):
        for k in ("manifest_sha256","regions_sha256","survey_sha256","spatial_project_sha256","body","scenario"):
            with self.subTest(field=k),self.assertRaises(ValueError):
                validate_scope(dict(self.case,**{k:"other"}),self.view,self.inputs)
        for field in ("dwelling","floor","identity"):
            with self.subTest(field=field),self.assertRaises(ValueError):
                validate_scope(dict(self.case,scope=dict(self.scope,**{field:"other"})),self.view,self.inputs)

    def test_unregistered_digest(self):
        with self.assertRaisesRegex(ValueError,"review"):
            read_case("0"*64)

    def test_source_tamper(self):
        (self.base/"one").write_text("{}")
        with self.assertRaisesRegex(ValueError,"changed source"):
            self.compute()

    def test_identity_mismatch(self):
        for field in ("snapshot","drawing_id","owner","parent_path"):
            with self.subTest(field=field),self.assertRaises(ValueError):
                prior=self.case["pair"]["ends"][0]["route"]
                self.case["pair"]["ends"][0]["route"]=dict(prior,**{field:"foreign"})
                try:
                    self.compute()
                finally:
                    self.case["pair"]["ends"][0]["route"]=prior

    def test_foreign_report_snapshot(self):
        self.replace_observation(lambda r: r["original"].update(snapshot="other"))
        with self.assertRaisesRegex(ValueError, "foreign original"):
            self.compute()

    def replace_observation(self, change):
        path = self.base/"one"
        report = json.loads(path.read_bytes())
        change(report)
        raw = json.dumps(report).encode()
        path.write_bytes(raw)
        self.case["observations"][0]["source"]["sha256"] = hashlib.sha256(raw).hexdigest()

    def test_wrong_fraction_with_new_digest(self):
        self.replace_observation(lambda r: r["report"]["finite_crossings"][0].update(t=".75"))
        with self.assertRaisesRegex(ValueError, "finite intersection"):
            self.compute()

    def test_nested_source_tamper(self):
        (self.base/"geometry").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "changed source"):
            self.compute()

    def test_wrong_open_coordinate(self):
        self.case["pair"]["ends"][0]["wcs"]=[3,2.01,0]
        with self.assertRaises(ValueError):
            self.compute()

    def test_concave_excursion(self):
        self.domain=(ring([[0,0],[9,0],[9,8],[4.5,8],[4.5,1],[3.5,1],[3.5,8],[0,8]]),self.domain[1])
        with self.assertRaisesRegex(ValueError,"inside"):
            self.compute()

    def test_unregistered_space(self):
        self.domain=(self.domain[0],[])
        with self.assertRaisesRegex(ValueError,"inside"):
            self.compute()

    def test_competing_endpoint(self):
        self.line("K",[4.5,2,0],[7,2,0])
        with self.assertRaisesRegex(ValueError,"competing_endpoint"):
            self.compute()

    def test_extra_crossing(self):
        self.line("K",[3.8,1,0],[3.8,3,0],"branch")
        with self.assertRaisesRegex(ValueError,"crossing"):
            self.compute()

    def test_same_drawing_control_not_self(self):
        self.case["control"]=deepcopy(self.case["pair"])
        with self.assertRaises(ValueError):
            self.compute()

    def test_not_same_bypass_width(self):
        self.native("U")["v"][1][0]=2
        self.native("V")["v"][0][0]=6
        with self.assertRaisesRegex(ValueError,"offset"):
            self.compute()

    def test_wrong_crossed_identity(self):
        self.case["pair"]["crossed"]=self.identity("W")
        with self.assertRaises(ValueError):
            self.compute()

    def test_overlap_still_blocks(self):
        self.fixture.inv["overlaps"]=[dict(a="A",b="B",covered="A")]
        with self.assertRaises(ValueError):
            self.compute()

    def test_count_or_material_conflict(self):
        for k,v in [("wire_size","4x1.5"),("wire_type","other"),("laying","other")]:
            with self.subTest(k=k),self.assertRaises(ValueError):
                fields=self.fixture.inv["routes"][0]["normalized"]
                old=fields[k]
                fields[k]=v
                try:
                    self.compute()
                finally:
                    fields[k]=old

    def test_mutually_exclusive_trials(self):
        self.case["observations"].append(self.observation("another",["A:end","V:start"]))
        with self.assertRaises(ValueError):
            self.compute()

    def test_control_must_also_be_open(self):
        self.spatial["routes"]["U"]["endpoint_contacts"][1].update(status="observed", devices={"Z":{}})
        with self.assertRaisesRegex(ValueError, "open"):
            self.compute()

    def test_lamp_point_is_not_an_outline(self):
        self.member_kind = "point_members"
        with self.assertRaisesRegex(ValueError, "outline"):
            self.compute()

    def test_missing_trial_binding(self):
        self.case["observations"] = []
        with self.assertRaisesRegex(ValueError, "missing"):
            self.compute()

    def test_wrong_count_clause(self):
        self.case["observations"][0]["count_clause"] = "other scope"
        with self.assertRaisesRegex(ValueError, "count clause"):
            self.compute()

    def test_wrong_lamp_identity(self):
        self.case["lamps"][0]["owner"] = "wrong"
        with self.assertRaisesRegex(ValueError, "lamp"):
            self.compute()

    def test_no_cross_region_double_count_on_repeated_finish(self):
        rows, summary, group = self.compute()
        # A second window repeats the same native observations. No new accounting unit.
        again = aggregate(rows + deepcopy(rows))
        finish(group, self.case, rows + deepcopy(rows), again, self.view)
        self.assertEqual(again, summary)
        finish(group, self.case, rows, summary, self.view)
        self.assertEqual(Decimal(summary["wire_materials"][0]["combined_m"]), Decimal(".021"))

    def test_wrong_population_cannot_combine(self):
        self.case["combine"]["prior"] = [self.identity("C")]
        with self.assertRaisesRegex(ValueError, "prior"):
            self.compute()

    def test_missing_drop_proof_keeps_pair_only(self):
        self.case["combine"]["wire_combination_sha256"] = "f"*64
        rows, summary, g = self.compute()
        self.assertEqual(Decimal(g["group_wire_m"]), Decimal(".021"))
        self.assertIsNone(summary["wire_materials"][0]["combined_m"])
        self.assertFalse(summary["compatible_combination"])

    def test_nonunique_endpoint_stays_unresolved(self):
        self.fixture.inv["routes"].append(test_budget.route("V", [], ["Y"]))
        self.fixture.inv["gaps"].append(dict(self.gap, b="V"))
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.compute()

    def test_direct_marks_stay_direct(self):
        for r in self.fixture.inv["routes"]:
            r["marks"] = test_budget.route(r["handle"], [], [], mark=3)["marks"]
        self.case["material"]["basis"] = "direct"
        _, summary, _ = self.compute()
        mat = summary["wire_materials"][0]
        self.assertEqual(mat["recovery_basis"], "direct")
        self.assertEqual(Decimal(mat["direct_m"]), Decimal(".015"))
        self.assertIsNone(mat["assumed_m"])
        self.assertEqual(Decimal(mat["combined_m"]), Decimal(".021"))

    def test_one_direct_mark_cannot_change_both_grades(self):
        self.fixture.inv["routes"][0]["marks"] = test_budget.route("A", [], [], mark=3)["marks"]
        self.case["material"]["basis"] = "direct"
        with self.assertRaisesRegex(ValueError, "unqualified"):
            self.compute()

    def test_registration_gap_in_middle(self):
        self.domain = (self.domain[0], [ring([[0,0],[9,0],[9,8],[4.5,8],[4.5,1],[3.5,1],[3.5,8],[0,8]])])
        with self.assertRaisesRegex(ValueError, "entirely inside"):
            self.compute()

    def test_invalid_fraction_rejected(self):
        self.replace_observation(lambda r: r["report"]["finite_crossings"][0].update(u="bad"))
        with self.assertRaisesRegex(ValueError, "invalid engineering"):
            self.compute()

    def test_wrong_assumption_or_basis(self):
        self.case["material"]["basis"] = "direct"
        with self.assertRaisesRegex(ValueError, "unqualified"):
            self.compute()
        self.case["material"]["basis"] = "conditional"
        self.fixture.p["assumptions"]["same_slab_cc"] = False
        with self.assertRaisesRegex(ValueError, "path"):
            self.compute()

    def test_competing_local_mark(self):
        self.fixture.inv["routes"][0]["marks"] = test_budget.route("A", [], [], mark=4)["marks"]
        with self.assertRaisesRegex(ValueError, "count"):
            self.compute()

    def test_other_gap_not_lifted(self):
        self.fixture.inv["gaps"].append(dict(self.gap, a_side="start", unique=False))
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            self.compute()
