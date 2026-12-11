"""Object-scoped installed electrical records; all identities here are fictitious."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

MODULE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MODULE))
from electrical_topology import electrical_relations, conditional_wire, reviewed_records


def identity(handle, **extra):
    return dict(project_id="example", drawing_id="plan", snapshot="s", space="model",
                parent_path=["insert"], owner="block", handle=handle, **extra)


class RelationTests(unittest.TestCase):
    def setUp(self):
        self.route = identity("segment")
        self.a, self.b, self.panel = map(identity, ["lamp", "switch", "box"])
        self.row = dict(identity("line"), drawing_id="diagram", frame="title", configuration="cfg")
        self.ends = [[self.a], [self.b]]
        self.fields = {"model": {"value": "M"}, "conductor_count": {"value": 3}}
        self.comparison = {"model": "consistent", "conductor_count": "competing"}
        self.sources = {}

    def record(self, kind, **data):
        rows = self.sources.setdefault(kind, [])
        rows.append((data, {"document": kind, "row": len(rows)}))

    def query(self):
        return electrical_relations(self.route, self.ends, self.panel,
                                    self.row, self.fields, self.comparison, self.sources)

    def terminal(self, device, name):
        self.record("terminal_schedule", device=device, terminal=name, function="contact")

    def box(self, panel=None):
        self.record("panel_index", panel=panel or self.panel,
                    configuration={k:v for k,v in self.row.items() if k!="handle"}, index="sheet/detail")

    def member(self, panel=None, row=None):
        self.record("circuit_register", route=self.route, panel=panel or self.panel,
                    system_row=row or self.row, outgoing_terminal="out-2")

    def control(self):
        self.record("control_record", route=self.route, controller=self.b, load=self.a,
                    operation="close", before="deenergized", response="energized")

    def test_terminal_and_state_specific_internal_test(self):
        self.terminal(self.b, "common")
        self.terminal(self.b, "switched")
        self.record("termination", device=self.b, terminal="common", route=self.route, end="end")
        for state,result in [("closed","conducting"), ("open","isolated")]:
            self.record("continuity_record", device=self.b, terminals=["common","switched"],
                        position=state, result=result)
        r=self.query()
        self.assertEqual(r["physical_terminals"]["end"]["status"], "verified")
        self.assertEqual({x["value"]["result"] for x in r["internal_contacts"]}, {"conducting","isolated"})
        self.assertTrue(all(x["status"]=="verified" for x in r["internal_contacts"]))
        self.assertEqual(r["membership"]["status"], "unresolved")

    def test_wrong_terminal_instance_end_or_snapshot(self):
        self.terminal(self.b,"c")
        for obj,end,port in [(self.b,"end","other"),(self.a,"start","c"),
                             (dict(self.b,parent_path=["other"]), "end","c"),
                             (dict(self.b,snapshot="old"),"end","c"),(self.b,"start","c")]:
            with self.subTest(obj=obj,end=end,port=port):
                self.sources.pop("termination",None)
                self.record("termination",device=obj,terminal=port,route=self.route,end=end)
                self.assertEqual(self.query()["physical_terminals"][end]["status"],"unresolved")

    def test_control_independent_of_feed_and_terminal(self):
        self.control()
        r=self.query()
        self.assertEqual(r["control"]["value"]["controller"], self.b)
        self.assertEqual(r["membership"]["status"], "unresolved")
        self.assertEqual(r["physical_terminals"]["end"]["status"], "unresolved")

    def test_positive_membership_and_individual_material(self):
        self.box()
        self.member()
        for field in self.fields:
            self.record("material_schedule", route=self.route,panel=self.panel,system_row=self.row,
                        field=field,value=self.fields[field]["value"],interval=[0,1])
        r=self.query()
        self.assertEqual(r["membership"]["status"],"verified")
        self.assertEqual(r["applicable_fields"]["model"]["value"],"M")
        self.assertNotIn("conductor_count",r["applicable_fields"])
        self.assertEqual(r["control"]["status"],"unresolved")

    def test_same_label_different_box_config_or_snapshot(self):
        self.box()
        for panel,row in [(identity("other"),self.row),(self.panel,dict(self.row,configuration="other")),
                          (self.panel,dict(self.row,snapshot="old"))]:
            self.sources.pop("circuit_register",None)
            self.member(panel,row)
            self.assertNotEqual(self.query()["membership"]["status"],"verified")

    def test_competing_panel_indices_or_membership(self):
        self.box()
        self.member()
        for kind in ["panel_index","circuit_register"]:
            with self.subTest(kind=kind):
                data,ref=self.sources[kind][0]
                variant=copy.deepcopy(data)
                if kind=="panel_index":
                    variant["configuration"]["configuration"]="alternative"
                else:
                    variant["panel"]=identity("other")
                self.record(kind,**variant)
                self.assertNotEqual(self.query()["membership"]["status"],"verified")
                self.sources[kind].pop()

    def test_panel_index_alone_cannot_allocate_material(self):
        self.box()
        self.assertEqual(self.query()["membership"]["status"],"unresolved")
        self.assertFalse(self.query()["applicable_fields"])

    def test_duplicate_graphics_open_end_and_coincident_route(self):
        self.ends=[[self.b],[self.b]]
        self.terminal(self.b,"c")
        self.record("termination",device=self.b,terminal="c",route=identity("overlap"),end="start")
        self.assertEqual(self.query()["physical_terminals"]["start"]["status"],"unresolved")
        self.assertFalse(self.query()["internal_contacts"])
        self.ends=[[],[]]
        self.control()
        self.assertNotEqual(self.query()["control"]["status"],"verified")

    def test_conflicting_physical_terminal_records(self):
        for port in ["x","y"]:
            self.terminal(self.a,port)
            self.record("termination",device=self.a,terminal=port,route=self.route,end="start")
        self.assertEqual(self.query()["physical_terminals"]["start"]["status"],"conflict")

    def test_unresolved_second_termination_cannot_hide_conflict(self):
        self.terminal(self.a,"x")
        for port in ["x","unmapped"]:
            self.record("termination",device=self.a,terminal=port,route=self.route,end="start")
        self.assertEqual(self.query()["physical_terminals"]["start"]["status"],"conflict")

    def test_conflicting_or_static_response_cannot_verify_control(self):
        self.control()
        self.record("control_record",route=self.route,controller=self.b,load=self.a,
                    operation="close",before="energized",response="deenergized")
        self.assertEqual(self.query()["control"]["status"],"conflict")
        self.sources["control_record"][-1][0]["before"]="deenergized"
        with self.assertRaisesRegex(ValueError,"switching operation"):
            self.query()

    def test_unrelated_product_cannot_inherit_section(self):
        self.box()
        self.member()
        self.fields["section_mm2"]={"value":"4"}
        self.comparison.update(model="competing",section_mm2="consistent")
        self.record("material_schedule",route=self.route,panel=self.panel,system_row=self.row,
                    field="section_mm2",interval=[0,1],value="4")
        field=self.query()["applicable_fields"]["section_mm2"]
        self.assertEqual(field["status"],"unresolved")
        self.assertIsNone(field["value"])

    def test_project_note_preserves_scope_and_span(self):
        from electrical_topology import conduit_clauses
        text="分项 普通照明分支回路2～5根线穿AB18管；其他分项见图"
        r=conduit_clauses([dict(handle="NOTE",raw=text)],3)[0]
        self.assertEqual(text[slice(*r["span"])],r["raw"])
        self.assertEqual((r["conduit_code"],r["conduit_size"],r["branch_scope"]),("AB","18","普通照明分支回路"))
        self.assertTrue(r["count_in_range"])
        self.assertEqual(r["status"],"project_clause_candidate")

    def material_claim(self,name,value,interval):
        self.record("material_schedule",route=self.route,panel=self.panel,system_row=self.row,
                    field=name,value=value,interval=interval)

    def test_partial_exception_blocks_full_route_field(self):
        self.box()
        self.member()
        self.material_claim("model","M",[0,1])
        self.material_claim("model","other",[0.2,0.6])
        out=self.query()["applicable_fields"]["model"]
        self.assertEqual(out["status"],"conflict")
        self.assertIsNone(out["value"])

    def test_material_product_conflicts_block_dependent_values(self):
        self.box()
        self.member()
        for product,dependent,v in [("model","section_mm2","4"),("conduit_code","conduit_size","20")]:
            with self.subTest(product=product):
                self.fields[product]={"value":"M"}
                self.fields[dependent]={"value":v}
                self.comparison.update({dependent:"consistent",product:"consistent"})
                self.material_claim(product,"other",[0,1])
                self.material_claim(dependent,v,[0,1])
                out=self.query()["applicable_fields"]
                self.assertEqual(out[product]["status"],"conflict")
                self.assertNotEqual(out.get(dependent,{}).get("status"),"verified")

    def test_material_invalid_interval_cannot_match_full(self):
        self.box()
        self.member()
        for interval in [[False,True],[0,2],[0.5,0.5],[1,0]]:
            with self.subTest(interval=interval):
                self.sources.pop("material_schedule",None)
                self.material_claim("model","M",interval)
                with self.assertRaisesRegex(ValueError,"material interval"):
                    self.query()

    def test_incomplete_competing_index_or_register_fails_closed(self):
        self.box()
        self.member()
        for kind,key,change in [("panel_index","index",{"configuration":{"configuration":"other"}}),
                                ("circuit_register","outgoing_terminal",{"panel":identity("other")})]:
            with self.subTest(kind=kind):
                self.record(kind,**dict(self.sources[kind][0][0],**change,**{key:""}))
                with self.assertRaisesRegex(ValueError,"incomplete reviewed"):
                    self.query()
                self.sources[kind].pop()

    def test_control_with_another_unlocated_load_keeps_qualification_open(self):
        self.control()
        self.record("control_record",**dict(self.sources["control_record"][0][0],load=identity("elsewhere")))
        result=self.query()["control"]
        self.assertNotEqual(result["status"],"verified")
        self.assertIsNone(result["value"])

    def test_full_precision_conditional_product(self):
        ident=self.route
        path="4.000000123456789012345678901234567891"
        trial={"route":ident,"scenarios":[{"id":"a","purpose":"candidate","conditional_path_m":path,
                "distance_m":"1","horizontal_m":"3.000000123456789012345678901234567891"},
                {"id":"b","purpose":"sensitivity","conditional_path_m":None}]}
        r=conditional_wire([trial],ident,{"count_status":"direct","preferred_count":2})
        self.assertEqual(r[0]["conditional_wire_m"],"8.000000246913578024691357802469135782")
        self.assertIsNone(r[1]["conditional_wire_m"])
        self.assertIsNone(conditional_wire([trial],ident,{"count_status":"conflict","preferred_count":2})[0]["conditional_wire_m"])


class TrustTests(unittest.TestCase):
    def test_isolated_install_reads_whole_scoped_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            copy_path=root/"electrical_topology.py"
            shutil.copyfile(MODULE/copy_path.name,copy_path)
            spec=importlib.util.spec_from_file_location("isolated_topology",copy_path)
            module=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            scope={"manifest":"test-only","floor":"unit"}
            self.assertEqual(module.reviewed_records(scope),{})
            directory=root/"reviewed-electrical-records"
            directory.mkdir()
            data={"scope":scope,"type":"terminal_schedule","document_id":"schedule-A",
                  "rows":[{"device":identity("fixture"),"terminal":"t","function":"load"}]}
            source=root/"synthetic.json"
            source.write_text(json.dumps(data),encoding="utf8")
            pin={"path":str(source),"sha256":hashlib.sha256(source.read_bytes()).hexdigest()}
            anchor=directory/(module.key_of(scope)+".json")
            anchor.write_text(json.dumps({"version":1,"scope":scope,"documents":[pin]}),encoding="utf8")
            row, citation=module.reviewed_records(scope)["terminal_schedule"][0]
            self.assertEqual(row,data["rows"][0])
            self.assertEqual(citation["sha256"],pin["sha256"])
            self.assertFalse(module.reviewed_records(dict(scope,floor="other")))
            source.write_text("{}",encoding="utf8")
            with self.assertRaisesRegex(ValueError,"changed source"):
                module.reviewed_records(scope)


class PublicEntryTests(unittest.TestCase):
    def test_public_entry_checks_installation_records_and_geometry_independently(self):
        from test_budget import LIBRARY
        from test_inventory import edge
        from test_panel_system_row import Binding
        from electrical_topology import key_of
        import subprocess

        fixture = Binding()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.drawing["unit"]="mm"
        fixture.layout["scope"]=dict(fixture.drawing,**fixture.scope)
        fixture.system.update(purpose="lighting",circuit="a1",cross_section_mm2="4")
        folder = fixture.base
        install = folder/"install"
        for name in (MODULE.name,"quantity-eligibility","model-core","regional-device-inventory",
                     "local-spatial-registration","geometry-connection","project-evidence-discovery","project-drawing-registry"):
            dest = install/name
            dest.mkdir(parents=True)
            for source in (MODULE.parent/name).glob("*.py"):
                shutil.copyfile(source,dest/source.name)
        shutil.copyfile(MODULE.parent/"evidence_identity.py", install/"evidence_identity.py")
        devices = []
        for handle,role,x,y in [("FIX","Lamp",5,5),("SW","Switch",15,5),("BOX","Cabinet",35,35)]:
            devices.append(dict(h=handle,owner="M",name="cabinet" if role=="Cabinet" else "symbol",
                btr="shared" if role=="Cabinet" else "sym",at=[dict(h="att"+handle,owner=handle,k="A",v=role)],
                l="symbols",p=[x,y,0],s=[1,1,1],r=0,norm="0,0,1",hidden=False))
        geometry = {"symbol":dict(h="sym",base=[0,0,0],members=[
            dict(h="p",owner="sym",t="POINT",p=[0,0,0],hidden=False)])}
        routes = []
        for h,start,end in [("LINE",(5,5),(15,5)),("CROSS",(10,1),(10,10)),
                            ("OVER",(6,5),(8,5)),("GAP",(15.5,5),(20,5))]:
            r = edge(h,start,end)
            r.update(owner="M",xd={"lnoar":[dict(code=1000,v="2x4")],"ltype":[dict(code=1000,v="TESTWIRE")]})
            routes.append(r)
            fixture.objects.setdefault(h,dict(h=h,owner="M",type="LWPOLYLINE",xdata={"lnoar":[[1000,"2x4"]]}))
        # Reuse the panel reader's native diagram and source pins for this CLI fixture.
        fixture.evaluate()
        survey=dict(fixture.identity,window=[0,0,50,50],device_instances=devices,
                    all_wire_edges=routes,geometry_definitions=geometry,endpoints={},
                    frame=dict(h="PFRAME",att=[dict(owner="PFRAME",k=t,v=fixture.drawing[k])
                                               for k,t in fixture.drawing["frame_tags"].items()]))
        # Paths are local to this disposable synthetic project.
        pins = list({p["path"]:p for p in fixture.pins}.values())
        level=dict(provenance={"floor":"test"},panel_row_sources={"south":next(p for p in pins if p["path"]=="layout")})
        params=dict(fixture.identity,floors={"5":level},systems={"one":fixture.system},evidence_files=pins)
        manifest=dict(version=1,drawing=dict(fixture.drawing,unit="mm"),
                      dwellings={"south":dict(floors=["5"],system="one",locator=fixture.scope["locator"])},
                      sources=dict(dwg=fixture.capture["origin"],parameters=fixture.put("parameters",params),
                                   survey=fixture.put("survey",survey),rules=fixture.put("rules",LIBRARY)),
                      rule_version="1.0",vocabulary=dict(layers={"wire":"lighting"},device_layers=["symbols"],
                        device_names={"Lamp":"ordinary_lamp","Switch":"light_switch","Cabinet":"panel"}))
        manifest_path=folder/"project.json"
        manifest_path.write_text(json.dumps(manifest),encoding="utf8")
        program=install/MODULE.name/"run.py"

        def invoke(route, name, expected=0):
            dest=folder/(name+".json")
            proc=subprocess.run([sys.executable,"-B",str(program),"--manifest",str(manifest_path),
                                 "--dwelling","south","--floor","5","--route",route,"--output",str(dest)],
                                cwd=folder,capture_output=True)
            self.assertEqual(proc.returncode,expected,proc.stderr.decode(errors="replace"))
            self.assertEqual(dest.exists(),expected==0)
            return json.loads(dest.read_bytes())["route_topology"] if expected==0 else None

        empty=invoke("LINE","no-records")
        self.assertEqual(empty["relations"]["control"]["status"],"unresolved")
        self.assertEqual(len(empty["design_control_candidates"]),1)
        route,panel,row=empty["route"],empty["panel"]["identity"],empty["system_row"]["identity"]
        lamp,sw=[empty["endpoints"][side]["devices"][0]["identity"] for side in ("start","end")]
        data={"terminal_schedule":[dict(device=sw,terminal=t,function=t) for t in ("input","output")],
              "termination":[dict(route=route,end="end",device=sw,terminal="input")],
              "continuity_record":[dict(device=sw,terminals=["input","output"],position="closed",result="conducting")],
              "control_record":[dict(route=route,controller=sw,load=lamp,operation="close",
                                     before="deenergized",response="energized")],
              "panel_index":[dict(panel=panel,index="commissioning-box-index",
                                  configuration={k:v for k,v in row.items() if k!="handle"})],
              "circuit_register":[dict(route=route,panel=panel,system_row=row,outgoing_terminal="Q-1")],
              "material_schedule":[dict(route=route,panel=panel,system_row=row,field="model",
                                        interval=[0,1],value="TESTWIRE")]}
        directory=program.with_name("reviewed-electrical-records")
        directory.mkdir()
        scope=empty["scope"]
        authority=directory/(key_of(scope)+".json")
        refs=[]
        for kind,rows in data.items():
            body=json.dumps(dict(scope=scope,type=kind,document_id=kind,rows=rows)).encode()
            path=folder/(kind+".evidence")
            path.write_bytes(body)
            refs.append(dict(path=str(path),sha256=hashlib.sha256(body).hexdigest()))
        authority.write_text(json.dumps(dict(version=1,scope=scope,documents=refs)),encoding="utf8")
        ok=invoke("LINE","valid")
        r=ok["relations"]
        self.assertEqual(r["physical_terminals"]["end"]["value"]["terminal"],"input")
        self.assertEqual(r["internal_contacts"][0]["value"]["result"],"conducting")
        self.assertEqual(r["control"]["value"],dict(controller=sw,load=lamp))
        self.assertEqual(r["membership"]["value"]["system_row"],row)
        self.assertEqual(set(r["applicable_fields"]),{"model"})
        self.assertIsNone(ok["formal_wire"])
        for other in ("CROSS","OVER","GAP"):
            with self.subTest(other=other):
                result=invoke(other,other)
                self.assertNotEqual(result["route"],route)
                self.assertEqual(result["relations"]["membership"]["status"],"unresolved")
                self.assertEqual(result["relations"]["control"]["status"],"unresolved")
        # A project-side copy and self-declared membership cannot select the installed registry.
        manifest.update(reviewed_electrical_records=str(authority), actual_circuit="A1", verified=True)
        original_manifest=manifest_path.read_bytes()
        manifest_path.write_text(json.dumps(manifest),encoding="utf8")
        unregistered=invoke("LINE","unregistered-scope")
        self.assertEqual(unregistered["relations"]["membership"]["status"],"unresolved")
        self.assertEqual(unregistered["relations"]["physical_terminals"]["end"]["status"],"unresolved")
        manifest_path.write_bytes(original_manifest)
        (folder/"circuit_register.evidence").write_text("{}",encoding="utf8")
        invoke("LINE","changed",expected=2)
