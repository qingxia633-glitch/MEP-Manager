"""Native fields, object scopes and conditional panel reserve. All inputs are synthetic."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from panel_system_row import analyze


class Binding(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.pins = []
        self.snap = self.put("drawing", b"synthetic source drawing")["sha256"]
        self.identity = dict(project_id="demo", drawing_id="P", snapshot=self.snap, space="ModelSpace", parent_path=[])
        self.drawing = dict(self.identity, building="Tower", revision="B",
                            frame_tags={"drawing_id":"sheet","building":"building","revision":"rev","unit":"unit"})
        self.scope = dict(building="Tower", floor="5", dwelling="south", locator={"window":[0,0,50,50]})
        self.survey_id = dict(self.identity, owner="M", handle="BOX")
        self.system = {"source":{"panel_title":"CFG","circuit":"LAB","material":"MAT","purpose":"USE"},
                       "product_basis":"individual_conductor","wire_type":"TESTWIRE"}
        self.panel = dict(identity=dict(self.identity, handle="BOX"), handle="BOX", kind="panel", block="cabinet",
                          evidence=dict(owner="M",definition="shared"))
        self.route = dict(identity=dict(self.identity, handle="LINE"),owner="M",handle="LINE",marks=[],
                          layer_kind="lighting",normalized=dict(circuit="a1",wire_type="TESTWIRE",wire_size="2x4",conduit="T",diameter="9",laying="F"))
        self.inv = dict(devices=[self.panel],routes=[self.route],overlaps=[])
        self.row = dict(self.identity,drawing_id="S",revision="B",building="Tower",owner="M",frame="TITLE",
                        configuration="CFG",handle="LAB")
        def text(h, val, x, y):
            return dict(h=h,type="TEXT",owner="M",text=val,insert=[x,y,0])
        self.objects = {v["h"]:v for v in [text("CFG","CAB-A",1,80),text("LAB","A1",15,51),
                        text("USE","lighting",40,51),text("MAT","TESTWIRE-3x4-T20-W C",30,51)]}
        self.objects["RUN"] = dict(h="RUN",owner="M",type="LWPOLYLINE",xyseb=[[10,50,0,0,0],[48,50,0,0,0]],
                                   xdata={"linenum":[[1000,"a1"]]})
        self.objects["BOX"] = dict(h="BOX",owner="M",type="INSERT",definition="shared",name="cabinet",attributes=[])
        self.objects["LINE"] = dict(h="LINE",owner="M",type="LWPOLYLINE",xdata={"lnoar":[[1000,"2x4"]]})
        self.title = dict(h="TITLE",owner="M",type="INSERT",attributes=[
            dict(h="T"+tag,tag=tag,text=value,owner="TITLE") for tag,value in
            [("sheet","S"),("rev","B"),("building","Tower"),("unit","mm")]])
        self.capture = dict(origin=self.put("drawing", b"synthetic source drawing"),frames={"TITLE":self.title},
                            objects=self.objects,scope_marks=[])
        self.view = dict(title_id="TITLE",frame_instance="BORDER",sheet="S",issue="B",building="Tower",bounds=[0,0,100,100])
        self.layout = dict(version=1,scope=dict(self.drawing,**self.scope),panel=self.survey_id,
                           system_drawing="S",system_snapshot=self.snap,system_parent_path=[],system_space="ModelSpace",
                           row_window=[10,49,49,52],row_graphic="RUN",observations=[],selection_evidence=[])
        self.library={"rules":[{"id":"RES-E-022","合同依据":"QP.7"}]}
        self.facts=[]

    def put(self,name,doc):
        data=doc if isinstance(doc,bytes) else json.dumps(doc,ensure_ascii=False).encode()
        (self.base/name).write_bytes(data)
        pin=dict(path=name,sha256=hashlib.sha256(data).hexdigest())
        self.pins.append(pin)
        return pin

    def fact(self,kind,**values):
        bases={"panel_configuration_index":"design_index","outgoing_member":"outgoing_schedule",
               "contract_rule":"applicable_contract","entering_conductors":"verified_entry_schedule",
               "panel_face_dimensions":"selected_panel_face"}
        self.facts.append(dict(kind=kind,panel=self.survey_id,scope=self.scope,basis=bases[kind],
                               review_status="verified",**values))

    def evaluate(self):
        reg={"panel":self.survey_id,"instance_scope":self.scope,"row":self.row,"roles":{k:self.system["source"][k] for k in ("panel_title","circuit","material","purpose")},
             "graphic":"RUN","window":[10,49,49,52]}
        self.layout["row_registry"]={"source":self.put("row-index",reg),"path":[]}
        pin=self.put("native", self.capture)
        self.layout.update(plan_capture=pin,system_capture=pin)
        border={"input_instance":"BORDER","bounds":[0,0,100,100],"paths":[["BORDER","outer"]]}
        self.layout["visible_border"]={"source":self.put("visible",border),"path":[]}
        view=self.put("view",{"view":self.view})
        self.layout["view"]={"source":view,"path":["view"]}
        fs=self.put("facts",{"records":self.facts})
        self.layout["observation_register"]={"source":fs,"path":["records"]}
        return analyze(self.base,self.put("layout",self.layout),self.pins,self.drawing,self.scope,
                       self.inv,self.system,self.library)

    def mark(self,value=2,target="LINE"):
        self.capture["scope_marks"]=[dict(h="MARK",owner="M",type="INSERT",attributes=[
            dict(h="N1",owner="MARK",type="ATTRIB",tag="N",flags=0,text=str(value))],
            xdata={"KeyOwnWireId":[[1001,"KeyOwnWireId"],[1000,"KeyOwnWireId"],[1005,target]]})]
        self.objects["MARK"]=self.capture["scope_marks"][0]
        self.route["marks"]=[dict(marker="MARK",attrib="N1",owner="MARK",target="LINE",value=value)]

    def test_fields_have_exact_native_spans(self):
        r=self.evaluate()
        fields=r["row"]["fields"]
        self.assertEqual([fields[k]["value"] for k in ("model","conductor_count","section_mm2","conduit_code","conduit_size")],
                         ["TESTWIRE",3,"4","T","20"])
        self.assertEqual([f["value"] for f in fields["methods"]],["W","C"])
        for f in [fields["model"],fields["section_mm2"],*fields["methods"]]:
            self.assertEqual(f["raw"][slice(*f["span"])],f["token"])
            self.assertEqual(f["source"]["handle"],"MAT")
            self.assertEqual(f["wcs"],[30,51,0])
        self.assertIsNone(r["row"]["cable_cores"])
        self.assertIsNone(r["row"]["circuit_count"])

    def test_distinct_boxes_same_definition(self):
        import copy
        other=copy.deepcopy(self.panel)
        other.update(handle="OTHER",identity=dict(self.identity,handle="OTHER"))
        self.inv["devices"].append(other)
        r=self.evaluate()
        self.assertEqual(r["panel"]["identity"]["handle"],"BOX")
        self.assertEqual(r["configuration_status"],"candidate")
        self.assertIsNone(r["panel"]["box_tag"])

    def test_equal_material_in_distinct_configurations(self):
        first=self.evaluate()["row"]
        self.objects["SECOND"]=dict(self.objects["CFG"],h="SECOND",text="CAB-B")
        self.system["source"]["panel_title"]="SECOND"
        self.row=dict(self.row,configuration="SECOND")
        second=self.evaluate()["row"]
        self.assertNotEqual(first["identity"],second["identity"])
        self.assertEqual(first["fields"]["model"]["value"],second["fields"]["model"]["value"])

    def test_wrong_system_frame(self):
        self.title["attributes"][1]["text"]="obsolete"
        with self.assertRaisesRegex(ValueError,"frame"):self.evaluate()

    def test_wrong_row_material(self):
        self.objects["MAT"]["insert"][1]=30
        with self.assertRaisesRegex(ValueError,"row window"):self.evaluate()

    def test_wrong_graphic_number(self):
        self.objects["RUN"]["xdata"]["linenum"]=[[1000,"A2"]]
        with self.assertRaisesRegex(ValueError,"row graphic"):self.evaluate()

    def test_local_and_row_counts_keep_separate_subjects(self):
        self.mark()
        r=self.evaluate()
        self.assertEqual(r["row"]["fields"]["conductor_count"]["value"],3)
        local=r["routes"][0]
        self.assertEqual([m["value"] for m in local["visible_marks"]],[2])
        self.assertIsNone(local["design_membership"])
        self.assertEqual(local["system_fields"],{})
        self.assertIsNone(local["physical_port"])

    def test_wrong_marker_target(self):
        self.mark(target="OTHER")
        with self.assertRaisesRegex(ValueError,"backlink"):self.evaluate()

    def test_hidden_attribute(self):
        self.mark()
        self.capture["scope_marks"][0]["attributes"][0]["flags"]=1
        with self.assertRaisesRegex(ValueError,"visible"):self.evaluate()

    def test_visible_conflict_and_no_default_precedence(self):
        self.mark(4)
        l=self.evaluate()["routes"][0]
        self.assertEqual((l["self_count"],l["visible_marks"][0]["value"],l["count_status"]),(2,4,"conflicting"))
        self.assertIsNone(l["preferred_count"])

    def test_overlapping_routes_keep_separate_identities(self):
        import copy
        other=copy.deepcopy(self.route)
        other.update(handle="SHORT",identity=dict(self.identity,handle="SHORT"))
        self.objects["SHORT"]=dict(self.objects["LINE"],h="SHORT")
        self.inv["routes"].append(other)
        self.inv["overlaps"]=[dict(a="LINE",b="SHORT",classification="collinear")]
        r=self.evaluate()
        self.assertEqual([l["identity"]["handle"] for l in r["routes"]],["LINE","SHORT"])
        self.assertTrue(all(not l["visible_marks"] and l["self_count"]==2 for l in r["routes"]))
        self.assertEqual(r["overlaps"],self.inv["overlaps"])

    def reserve_inputs(self):
        self.fact("panel_face_dimensions",width="400",height="300",unit="mm")
        self.fact("entering_conductors",entries=[dict(route=dict(self.route["identity"],owner="M"),
                  end="end",conductors=["wire-red","wire-blue"])])
        self.fact("contract_rule",code="QP.7",formula="panel_face_half_perimeter_per_wire",
                  scope_of_work="wire",code_cell="A5",source_cell="E5",text="Each entering wire includes the panel half-perimeter.",
                  cell_reference={"source":self.put("contract",{"A5":"QP.7","E5":"Each entering wire includes the panel half-perimeter."}),"path":[]})

    def test_complete_design_reference_and_reserve_basis(self):
        self.reserve_inputs()
        self.fact("panel_configuration_index",row=self.row,index_id="schedule-A",box_tag="CAB/05")
        self.fact("outgoing_member",row=self.row,route=dict(self.route["identity"],owner="M"),
                  fields=["model","section_mm2"],index_id="outgoing-4")
        r=self.evaluate()
        self.assertEqual(r["configuration_status"],"design_index_bound")
        self.assertEqual(set(r["routes"][0]["system_fields"]),{"model","section_mm2"})
        terms=r["reserve"]["conditional_expression"]
        self.assertEqual(terms["operation"],"count_times_panel_half_perimeter")
        self.assertEqual(r["reserve"]["conditional_single_wire_m"],"1.400")
        self.assertIsNone(r["reserve"]["formal_single_wire_m"])

    def test_size_missing_or_foreign(self):
        self.reserve_inputs()
        self.facts[0]["panel"]=dict(self.survey_id,handle="MULTIMEDIA")
        self.assertIsNone(self.evaluate()["reserve"]["conditional_single_wire_m"])

    def test_switch_count_is_not_entering_conductors(self):
        self.reserve_inputs()
        del self.facts[1]
        self.mark()
        self.assertIsNone(self.evaluate()["reserve"]["conditional_single_wire_m"])

    def test_duplicate_entering_wire(self):
        self.reserve_inputs()
        self.facts[1]["entries"][0]["conductors"]=["red","red"]
        with self.assertRaisesRegex(ValueError,"duplicate"):self.evaluate()

    def test_other_floor_design_index(self):
        self.fact("panel_configuration_index",row=self.row,index_id="i",box_tag="tag")
        self.facts[-1]["scope"]=dict(self.scope,floor="6")
        self.assertEqual(self.evaluate()["configuration_status"],"candidate")

    def test_unclassified_wire_product(self):
        self.system["product_basis"]="cable"
        r=self.evaluate()["row"]
        self.assertIsNone(r["fields"]["conductor_count"]["value"])
        self.assertIsNone(r["cable_cores"])

    def test_two_competing_indices_do_not_bind_one_box(self):
        self.fact("panel_configuration_index",row=self.row,index_id="one",box_tag="x")
        self.fact("panel_configuration_index",row=dict(self.row,configuration="different"),index_id="two",box_tag="x")
        self.assertEqual(self.evaluate()["configuration_status"],"conflicting")

    def test_other_box_instance_path_is_not_the_selected_panel(self):
        self.layout["panel"]=dict(self.survey_id,parent_path=["OUTER"])
        with self.assertRaisesRegex(ValueError,"unique surveyed"):self.evaluate()

    def test_no_reserve_from_different_clause(self):
        self.reserve_inputs()
        self.facts[-1]["code"]="pipe"
        with self.assertRaisesRegex(ValueError,"source cells"):self.evaluate()

    def test_native_rule_preference_keeps_conflict(self):
        self.mark(4)
        txt=self.put("design-text",{"type":"TEXT","text":"show the local conductor count"})
        scope={k:self.drawing[k] for k in ("project_id","building","snapshot","revision")}
        policy=dict(scope=scope,interpretation="prefer_visible_bound_count",layer_kind="lighting",
                    clause="sample-note",citations=[dict(source=txt,path=[],expected_text="show the local conductor count")])
        pin=self.put("policy",policy)
        self.layout["count_rule"]=dict(source=pin,path=[])
        val=self.evaluate()["routes"][0]
        self.assertEqual((val["preferred_count"],val["self_count"],val["count_status"]),(4,2,"conflicting"))
        self.route["layer_kind"]="power"
        self.assertIsNone(self.evaluate()["routes"][0]["preferred_count"])

    def test_inconsistent_row_index_blocks_before_projection(self):
        self.row=dict(self.row,configuration="competing-header")
        with self.assertRaisesRegex(ValueError,"reviewed row binding"):self.evaluate()

    def test_wrong_native_marker_application(self):
        self.mark()
        self.objects["MARK"]["xdata"]["KeyOwnWireId"][0][1]="UnrelatedApplication"
        with self.assertRaisesRegex(ValueError,"backlink"):self.evaluate()

    def test_cable_size_not_read_as_individual_wire_count(self):
        self.route["normalized"]["wire_type"]="POWER-CABLE"
        val=self.evaluate()["routes"][0]
        self.assertIsNone(val["self_count"])
        self.assertEqual(val["native_fields"]["wire_size"],"2x4")

    def test_source_is_really_pin_checked(self):
        self.capture["origin"]=dict(self.capture["origin"],sha256="0"*64)
        with self.assertRaisesRegex(ValueError,"snapshot"):self.evaluate()

    def test_unrelated_outer_frame(self):
        self.view["frame_instance"]="unrelated"
        with self.assertRaisesRegex(ValueError,"visible frame"):self.evaluate()

    def test_contract_source_row_cannot_be_spliced(self):
        self.reserve_inputs()
        f=self.facts[-1]
        cells={"A5":"QP.7","E5":f["text"],"A8":"QP.4","E8":"conduit included"}
        f.update(source_cell="E8",text=cells["E8"],cell_reference={"source":self.put("spliced",cells),"path":[]})
        with self.assertRaisesRegex(ValueError,"one row"):self.evaluate()

    def test_unverified_dimension_cannot_complete_the_formula(self):
        self.reserve_inputs()
        self.facts[0]["review_status"]="candidate"
        r=self.evaluate()
        self.assertIn("face_dimensions",r["reserve"]["unresolved"])
        self.assertIsNone(r["reserve"]["conditional_single_wire_m"])

    def test_different_panel_tag_conflicts_with_design_index(self):
        self.layout["panel_tag_attribute"]="ID"
        self.objects["BOX"]["attributes"]=[dict(owner="BOX",tag="ID",h="A0",text="B/2")]
        self.fact("panel_configuration_index",row=self.row,index_id="sheet",box_tag="B/1")
        result=self.evaluate()
        self.assertEqual(result["configuration_status"],"conflicting")
        self.assertEqual(result["panel"]["box_tag"],"B/2")

    def test_membership_cannot_transfer_conductor_fields_to_a_different_product(self):
        self.fact("panel_configuration_index",row=self.row,index_id="schedule-A",box_tag="CAB/05")
        self.fact("outgoing_member",row=self.row,route=dict(self.route["identity"],owner="M"),
                  fields=["conductor_count","section_mm2"],index_id="outgoing-4")
        self.route["normalized"].update(wire_type="SAMPLE-CABLE",wire_size="4x16")
        self.objects["LINE"]["xdata"]["lnoar"]=[[1000,"4x16"]]
        result=self.evaluate()
        r=result["routes"][0]
        self.assertEqual(r["design_membership"],"outgoing-4")
        self.assertEqual(r["field_comparison"]["model"],"competing")
        self.assertEqual(r["native_fields"]["wire_size"],"4x16")
        self.assertIsNone(r["self_count"])
        self.assertEqual(r["system_fields"],{})
        self.assertEqual(result["row"]["fields"]["conductor_count"]["value"],3)

    def test_bound_member_with_matching_wire_product_and_no_local_count(self):
        self.fact("panel_configuration_index",row=self.row,index_id="schedule-A",box_tag="CAB/05")
        self.fact("outgoing_member",row=self.row,route=dict(self.route["identity"],owner="M"),
                  fields=["conductor_count"],index_id="outgoing-4")
        self.route["normalized"]["wire_size"]=""
        self.objects["LINE"]["xdata"]["lnoar"]=[]
        local=self.evaluate()["routes"][0]
        self.assertIsNone(local["self_count"])
        self.assertEqual(local["visible_marks"],[])
        self.assertEqual(local["system_fields"]["conductor_count"]["value"],3)
        self.assertIsNone(local["actual_circuit"])

    def test_invalid_inventory_binding_blocks_row_count_fallback(self):
        self.fact("panel_configuration_index",row=self.row,index_id="schedule-A",box_tag="CAB/05")
        self.fact("outgoing_member",row=self.row,route=dict(self.route["identity"],owner="M"),
                  fields=["conductor_count"],index_id="outgoing-4")
        self.route.update(count_status="invalid_binding")
        self.route["normalized"]["wire_size"]=""
        self.objects["LINE"]["xdata"]["lnoar"]=[]
        local=self.evaluate()["routes"][0]
        self.assertEqual(local["count_status"],"invalid_binding")
        self.assertIsNone(local["preferred_count"])
        self.assertEqual(local["system_fields"],{})
