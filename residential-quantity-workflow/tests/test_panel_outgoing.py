"""Synthetic scoped evidence. No project handles, products or values from the trial."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import panel_outgoing as panel
from route_intervals import key_of


def raw(value):
    return json.dumps(value, ensure_ascii=False).encode()


def length(v, unit="m"):
    return dict(value=str(v), unit=unit)


class Outgoing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.origin = dict(project_id="Trial", drawing_id="Plan", snapshot="1"*64,
                           space="ModelSpace", parent_path=[])
        self.scope = dict(identity=self.origin, building="B", floor="7", dwelling="East", locator={"window":[0,0,6000,6000]})
        def obj(h):
            return dict(self.origin, owner="A", handle=h)
        self.route, self.box, self.light = obj("BC"), obj("D"), obj("E")
        self.system = dict(obj("BC"), drawing_id="Sys", snapshot="2"*64, frame="F", configuration="B",
                           revision="A", building="B")
        self.material = dict(circuit="wl1",wire_type="BV",wire_size="3x4",conduit="SC",diameter="20",laying="FC")
        def end(i, kind):
            return dict(status="observed",devices=[dict(identity=i,kind=kind)])
        self.fields = {k:dict(value=v, row=self.system) for k,v in dict(
            configuration="ALh10",circuit="WL1",purpose="照明",model="BV",conductor_count=3,section_mm2="4").items()}
        part = dict(status="partitioned",intervals=[dict(t=["0","1"],geometry="inside",segment=0,
                    native_start=True,native_end=True,start=["0","0","0"],end=["3000","0","0"],length_mm="3000")])
        self.row = dict(identity=self.route,layer="lighting",in_body=True,full_body=True,in_window=True,
            region_intervals=[part,deepcopy(part)],classification="partial",category="panel_endpoint",
            endpoints=dict(start=end(self.box,"panel"),end=end(self.light,"ordinary_lamp")),
            model="BV",section_mm2="4",count=3,count_basis="conditional",native_material=self.material,
            horizontal_m="3",horizontal_wire_m="9",wire_m=None,path_m=None,vertical_choice=None,
            vertical_sources=None,vertical_alternatives=[],visible_marks=[],geometry_competition=dict(overlaps=[],gaps=[],crossings=[]),
            count_evidence=dict(preferred=3,raw=3,alternative=None,basis="conditional_unmarked_lighting_expression",marks=[],observed=[]),
            contract=dict(pipe_basis_m="3",panel_reserve_m=None),system_fields=self.fields,
            conduits=[dict(scheme="native",code="SC",size="20",methods=["FC"]),
                      dict(scheme="system",code="RPE",size="20",methods=["WC","CC"])])
        self.cells = dict(A11="QD.007",B11="配线",D11="m",E11="加计配电箱预留半周长")
        self.source = dict(source=dict(path=["attachment","cells","QD.007"]),cells=self.cells)
        self.base = dict(scope=self.scope,rows=[self.row],inputs=dict(manifest="b"*64),
            panel_condition=dict(conditional_single_wire_m=None),contract_sources=[self.source],
            summary=dict(wire_materials=[],body=dict(numerator=0,denominator=1),window_lighting=dict(numerator=0,denominator=1)))
        self.records={}
        self.observations=[dict(kind="contract_rule",basis="applicable_contract",panel=self.box,scope={k:v for k,v in self.scope.items() if k!="identity"},
            review_status="verified",code="QD.007",formula="panel_face_half_perimeter_per_wire",scope_of_work="wire",
            code_cell="A11",source_cell="E11",text=self.cells["E11"],cell_reference=self.source["source"])]
        self.row.update(circuit=dict(status="unresolved",value=None,alternatives=[]),
            system_applicability={k:dict(status="unresolved",design_comparison="consistent")
                                 for k in ("model","section_mm2","conductor_count")})
        for k,v in self.fields.items():
            v["source"]=dict(self.system,handle=dict(configuration="B",circuit="BC",purpose="16").get(k,"17"))
        self.anchor = dict(value="T",path=["CC"],world=[1,2,0],parent_names=["detail"],
            source=[dict(h="CC",t="INSERT",hidden=False,btr="13",name="detail",owner="A",s=[1,1,1],r=0,
                         base=[0,0,0],p=[1,2,0],n=[0,0,1],at=[dict(h="CD",owner="CC",v="T",k="DPT.TYP.")])])
        self.selection = dict(panel=dict(identity=self.box,box_tag=None,attributes=[]),row=dict(identity=self.system,fields=self.fields,graphic="18"),
            configuration_status="candidate",selection_evidence=[dict(value=self.anchor)],unverified_observation_sources=[],
            routes=[dict(identity=self.route,count_status="native_only",self_count=3,design_membership=None)])
        self.subject = dict(scope=self.scope, route=self.route, panel=self.box, lamp=self.light, end="start",
            system=self.system, configuration="ALh10",circuit="WL1", type_path=["CC","CD"], apartment="T")
        self.path = dict(basis="reviewed_panel_route",horizontal="native_endpoints",direction="above",
            datum="structure-A",finish=length(10),stations=[dict(at="0",z=length(14)),dict(at="1",z=length(14))],
            conflicts=[],included=[],material_effect="invariant",conduit=None)
        self.face = dict(basis="selected_panel_face",width=length(600,"mm"),height=length("0.4"))
        self.entry = dict(end="start",side="top",offset=length(400,"mm"),approach="straight")
        self.install = dict(basis="bottom_above_finish",case="ordinary",bottom=length("1.5"),datum="structure-A")
        self.service = dict(purpose="照明",box_tag="DB1",outlet="Q1",wire="BV",section="4",
                            conductors=["L","N","PE"],interval=[0,1],other_uses=[],splits=[])
        self.schedule = dict(end="start",outlet="Q1",included=["L","N","PE"],excluded=[],already=[])
        self.contract = dict(attachment=2,sheet="工程量计算规则（安装）",code="QD.007",work="wire",
                             rule="half_per_wire",version="2025",reference=key_of(self.source))
        self.combo = dict(members=[],drops=[],recovery=None,already=[])
        self.data = dict(index=dict(box_tag="DB1",type="T",configuration="ALh10"),service=self.service,
            face=self.face,installation=self.install,entry=self.entry,path=self.path,contract=self.contract,
            schedule=self.schedule,combination=self.combo)
        self.wrong = {}
        self.request = dict(version=1,route=self.route,review=None)

    def register(self):
        facts={}
        if "alternatives" not in self.path:
            digest=key_of([self.service,self.install,self.entry,self.path["stations"],self.path["direction"],
                           self.path["finish"],self.row["horizontal_m"]])
            self.path["alternatives"]=[dict(observation={k:c[k] for k in ("code","size","methods")},wire_basis=digest)
                                       for c in self.row["conduits"]]
        for role,value in self.data.items():
            fact=dict(role=role,subject=self.wrong.get(role,self.subject),origin=dict(document=sha256(role.encode()).hexdigest(),
                      locator="page 8 / "+role),value=value)
            data=raw(fact)
            h=sha256(data).hexdigest()
            (self.root/(h+".json")).write_bytes(data)
            facts[role]=h
        review=dict(kind="panel_outgoing_v1",subject=self.subject,prior=key_of([self.base,self.records,self.observations]),
                    reviewer="independent_panel_review",sources=facts)
        data=raw(review)
        self.request["review"]=sha256(data).hexdigest()
        (self.root/(key_of(self.subject)+".json")).write_bytes(data)

    def evaluate(self, register=True):
        if register:
            self.register()
        request = self.root/"input.json"
        request.write_bytes(raw(self.request))
        with patch.object(panel,"REVIEWS",self.root):
            return panel.attach(self.base,self.selection,request,self.records,self.observations)

    def reject(self, register=True):
        with self.assertRaises(ValueError):
            self.evaluate(register)


    def test_design_without_physical_schedule(self):
        self.assertEqual(self.evaluate()["combined_m"],"18.3")

    def test_unrelated_schedule(self):
        self.records["terminal_schedule"]=[(dict(device=d,terminal=t,function="备用"),{}) for d,t in
            ((self.box,"Q10"),(dict(self.box,snapshot="5"*64),"Q1"),(self.light,"Q1"))]
        self.assertEqual(self.evaluate()["status"],"complete")

    def test_split_function(self):
        row=dict(device=self.box,terminal="Q1",function="照明")
        self.records["terminal_schedule"]=[(row,{}),(dict(row,function="不得接线"),{})]
        self.reject()
        self.records["terminal_schedule"]=[(dict(row,remark="严禁接线"),{})]
        self.reject()

    def test_bound_lamp_function(self):
        self.records["termination"]=[(dict(device=self.light,terminal="X",route=self.route,end="end"),{})]
        self.records["terminal_schedule"]=[(dict(device=self.light,terminal="X",function="动力"),{})]
        self.reject()

    def test_alias_occupied(self):
        self.records["termination"]=[(dict(device=self.box,terminal="q1",route=dict(self.route,handle="C1"),end="start"),{})]
        self.reject()

    def test_competing_alias(self):
        self.records["terminal_schedule"]=[(dict(device=self.box,terminal=t,function="备用"),{}) for t in ("Ｑ１"," q1 ")]
        self.reject()

    def test_invisible_alias(self):
        for char in ("\u200b","\ufeff","\u2060","\u034f","\ufe0f","\x00"):
            with self.subTest(code=ord(char)):
                self.records["terminal_schedule"]=[(dict(device=self.box,terminal="Q"+char+"1",function="动力"),{})]
                self.reject()

    def test_competing_bound_metadata(self):
        self.records["terminal_schedule"]=[(dict(device=self.box,terminal="Q1",function="照明"),{})]
        self.records["termination"]=[(dict(device=self.box,terminal="Q1",route=self.route,end="start",function="禁止"),{})]
        self.reject()
        self.records.pop("termination")
        source=dict(panel=self.box,system_row=self.system,outgoing_terminal="Q1")
        self.row["circuit"]=dict(status="verified",value=source)
        self.records["circuit_register"]=[(dict(source,route=self.route,function="动力"),{})]
        self.reject()

    def test_duplicated_source_key(self):
        import electrical_topology as topo
        directory=self.root/"reviewed-electrical-records"
        directory.mkdir()
        docs=[dict(device=self.box,terminal="Q1",function="照明")]
        body=raw(dict(scope=self.scope,type="terminal_schedule",document_id="A",rows=docs))
        with patch.object(topo,"__file__",str(self.root/"electrical_topology.py")):
            for key in (b'function', b'terminal', b'rows', None):
                with self.subTest(key=key):
                    altered=body if key is None else body.replace(b'"'+key+b'":',b'"'+key+b'":"power","'+key+b'":')
                    (directory/"port.json").write_bytes(altered)
                    index=raw(dict(version=1,scope=self.scope,
                                   documents=[dict(path="port.json",sha256=sha256(altered).hexdigest())]))
                    if key is None:
                        index=index.replace(b'"documents":',b'"documents":[],"documents":')
                    (directory/(key_of(self.scope)+".json")).write_bytes(index)
                    with self.assertRaisesRegex(ValueError,"duplicate"):
                        topo.reviewed_records(self.scope)

    def test_unassigned_aliases(self):
        for value in ("ＵＮＫＮＯＷＮ","U N K N O W N","unassigned","未分配","备用","SPARE","停用","未使用"):
            with self.subTest(value=value):
                self.service["outlet"]=self.schedule["outlet"]=value
                self.path.pop("alternatives",None)
                self.reject()

    def test_upper(self):
        r=self.evaluate()
        self.assertEqual(r["status"],"complete")
        self.assertEqual(float(r["vertical_m"]),2.1)
        self.assertEqual(float(r["path_wire_m"]),15.3)
        self.assertEqual(float(r["allowance_m"]),3)
        self.assertEqual(float(r["combined_m"]),18.3)
        self.assertIsNone(r["pipe_m"])
        self.assertIsNone(r["procurement"])
        self.assertIsNone(self.row["wire_m"])

    def test_lower(self):
        self.entry.update(side="bottom",offset=length(0))
        self.path.update(direction="below",stations=[dict(at="0",z=length(10)),dict(at="1",z=length(10))])
        self.assertEqual(float(self.evaluate()["vertical_m"]),1.5)

    def test_stagger(self):
        self.install.update(case="staggered",bottom=length(1700,"mm"))
        self.assertEqual(float(self.evaluate()["vertical_m"]),1.9)

    def test_conduit_separate(self):
        self.row["conduits"]=self.row["conduits"][:1]
        self.row["conduits"][0].update(methods=["WC","CC"])
        self.path.update(conduit=dict(code="SC",size="20",methods=["WC","CC"]))
        r=self.evaluate()
        self.assertEqual(float(r["pipe_m"]),5.1)
        self.assertEqual(float(r["contract_pipe_basis_m"]),3)

    def test_partial_schedule(self):
        self.schedule.update(included=["PE","N"],excluded=["L"])
        self.assertEqual(float(self.evaluate()["allowance_m"]),2)

    def test_cross_database(self):
        self.assertEqual(self.evaluate()["status"],"complete")

    def test_no_review(self):
        self.assertIsNone(self.evaluate(False)["combined_m"])

    def test_duplicate_json(self):
        with self.assertRaises(ValueError):
            panel.decode(b'{"route":1,"route":2}')

    def test_reorder(self):
        r=self.evaluate()
        del self.path["alternatives"]
        self.schedule["included"].reverse()
        self.service["conductors"].reverse()
        self.assertEqual(self.evaluate()["combined_m"],r["combined_m"])

    def test_steps(self):
        self.path["stations"]=[dict(at=a,z=length(z,"mm")) for a,z in
            [("0",14000),("0.25",13950),("0.5",13600),("0.75",13950),("1",14000)]]
        r=self.evaluate()
        self.assertEqual(float(r["rise_m"]),.8)
        self.assertEqual(float(r["path_wire_m"]),17.7)

    def test_prior_combination(self):
        def entity(i):
            return dict(self.box,handle=format(i,"X"))
        old=[entity(300+i) for i in range(8)]
        drops=[dict(route=o,device=entity(600+i),end="start",datum="structure-A")for i,o in enumerate(old[:6])]
        self.base["rows"] += [dict(identity=o,classification="complete",vertical_choice="drop" if i<6 else None,
            model="BV",section_mm2="4",wire_m="1")for i,o in enumerate(old)]
        self.base["summary"].update(wire_materials=[dict(model="BV",section_mm2="4",routes=old,
            combined_m="8.1",recovery_m=".1")],wire_combination=dict(members=drops),
            paired_gap=dict(id="f"*64,ends=[dict(route=o) for o in old[-2:]],wire_m=".1"))
        self.combo.update(members=old,drops=drops,recovery="f"*64)
        self.assertEqual(float(self.evaluate()["combined_m"]),26.4)
        self.combo["members"]=list(reversed(old))
        self.assertEqual(float(self.evaluate()["combined_m"]),26.4)
        self.combo["members"].append(old[0])
        self.reject()

    def test_without_combination(self):
        del self.data["combination"]
        result=self.evaluate()
        self.assertIsNone(result["combined_m"])
        self.assertEqual(float(result["path_wire_m"]),15.3)

    def test_withdraw(self):
        for name in list(self.data):
            source=self.data.pop(name)
            try:
                r=self.evaluate()
                self.assertIsNone(r["combined_m"])
            finally:
                self.data[name]=source

    def test_source_file_withdrawn(self):
        self.register()
        (self.root/(self.request["review"]+".json")).write_bytes(b"{}")
        path=self.root/(key_of(self.subject)+".json")
        h=json.loads(path.read_bytes())["sources"]["face"]
        (self.root/(h+".json")).write_bytes(b"{}")
        self.reject(False)

    def test_forged_review(self):
        self.register()
        self.request["review"]="0"*64
        self.reject(False)

    def test_obsolete(self):
        self.register()
        self.base["summary"]["body"]["denominator"]=2
        self.reject(False)

    def test_alias_request(self):
        self.register()
        self.request["route"]=dict(self.route,handle="00bc",owner="0a")
        self.assertEqual(self.evaluate(False)["status"],"complete")

    def test_alias_conflict(self):
        self.base["rows"].append(dict(self.row,identity=dict(self.route,owner="00a",handle="00bc")))
        self.reject()

    def test_wrong_scope(self):
        for role in self.data:
            for field in ("floor","building","dwelling","locator"):
                s=deepcopy(self.subject)
                s["scope"][field]="other"
                self.wrong={role:s}
                with self.subTest(role=role,field=field):
                    self.reject()

    def test_mixed_face(self):
        self.wrong["face"]=dict(self.subject,panel=dict(self.box,handle="BD"))
        self.reject()

    def test_wrong_row(self):
        self.wrong["service"]=dict(self.subject,system=dict(self.system,frame="AC"))
        self.reject()

    def test_cross_sheet_alias(self):
        self.fields["circuit"]["row"]=dict(self.system,snapshot=self.origin["snapshot"])
        self.reject()

    def test_drop_alias(self):
        self.combo["drops"]=[dict(route=self.route,device=self.box,end="start")]
        self.reject()

    def test_no_plan(self):
        self.row["endpoints"]["end"]["devices"][0]["kind"]="panel"
        self.reject()

    def test_no_conduit_from_competition(self):
        self.path["conduit"]=dict(code="SC",size="20",methods=["FC"])
        self.reject()

    def test_unknown_review_without_record(self):
        self.request.update(review="e"*64)
        self.reject(False)


    def test_unassigned_terminal(self):
        self.service["outlet"]=self.schedule["outlet"]="Unknown"
        self.reject()

    def test_missing_level_identifier(self):
        self.path["datum"]=self.install["datum"]="未确认"
        self.reject()

    def test_inconsistent_plan_chord(self):
        self.row.update(horizontal_m="4",horizontal_wire_m="12")
        for part in self.row["region_intervals"]:
            part["intervals"][0]["length_mm"]="4000"
        self.reject()

    def test_two_lamp_terminals(self):
        self.records["termination"]=[(dict(route=self.route,device=self.light,terminal=t,end="end"),{}) for t in ("A","B")]
        self.reject()

    def test_wrong_function(self):
        self.records["terminal_schedule"]=[(dict(device=self.box,terminal="Q1",function=f),{})
                                           for f in ("lighting","power")]
        self.reject()

    def test_peer_landing(self):
        self.records["termination"]=[(dict(route=dict(self.route,handle="02"),device=self.box,
                                           terminal="Q1",end="start"),{})]
        self.reject()

    def test_lost_load_connection(self):
        self.records["termination"]=[(dict(route=self.route,device=self.light,terminal="X",end="end"),{})]
        self.reject()

    def test_valid_termination(self):
        self.records["termination"]=[(dict(route=self.route,device=self.box,terminal="Q1",end="start"),{})]
        self.records["terminal_schedule"]=[(dict(device=self.box,terminal="Q1",function="lighting"),{})]
        self.assertEqual(self.evaluate()["status"],"complete")

    def test_hidden_attribute(self):
        self.anchor["source"][-1]["at"][0]["hidden"]=True
        self.reject()

    def test_reused_graphic(self):
        self.selection["row"]["graphic"]="000bc"
        self.reject()

    def test_scope_other_box(self):
        self.observations.append(dict(self.observations[0],kind="panel_configuration_index",row=dict(self.system,handle="9"),
                                      box_tag="other",index_id="I"))
        self.reject()

    def test_hidden_anchor(self):
        self.anchor["source"][0]["hidden"]=True
        self.reject()

    def test_material_alias(self):
        self.system.update(snapshot=self.route["snapshot"],handle="12")
        for k,field in self.fields.items():
            field["source"]=dict(self.system,handle=dict(circuit="12",configuration="B",purpose="16").get(k,"00bc"))
        self.reject()

    def test_no_witness(self):
        self.path["alternatives"]=[]
        self.reject()

    def test_installed_good(self):
        selected={k:v for k,v in self.system.items() if k!="handle"}
        source=dict(panel=self.box,system_row=self.system,outgoing_terminal="Q1")
        self.records=dict(panel_index=[(dict(panel=self.box,configuration=selected,index="I"),{})],
                          circuit_register=[(dict(source,route=self.route),{})])
        self.row["circuit"]=dict(status="verified",value=source)
        self.assertEqual(self.evaluate()["status"],"complete")
        self.service["outlet"]=self.schedule["outlet"]="Q2"
        del self.path["alternatives"]
        self.reject()

    def test_dual_configuration(self):
        self.records = dict(panel_index=[(dict(panel=self.box,index="X",configuration=self.system),{})])
        self.reject()

    def test_different_terminal(self):
        self.row["circuit"]=dict(status="verified",value=dict(panel=self.box,system_row=self.system,outgoing_terminal="other"))
        del self.data["combination"]
        self.reject()

    def test_system_alias(self):
        self.system["configuration"]="00bC"
        self.reject()

    def test_system_zero(self):
        self.system["handle"]="000"
        self.reject()

    def test_clashing_type(self):
        self.anchor["source"][-1]["at"][0]["h"]="00bc"
        self.subject["type_path"][-1]="00bc"
        self.reject()

    def test_global_level(self):
        route=dict(self.route,handle="15")
        drop=dict(route=route,device=dict(self.light,handle="16"),datum="shifted")
        self.base["rows"].append(dict(identity=route,classification="complete",vertical_choice="down",
                                     model="BV",section_mm2="4",wire_m="4"))
        self.base["summary"].update(wire_combination=dict(members=[drop]),wire_materials=[dict(
            model="BV",section_mm2="4",routes=[route],combined_m="4")])
        self.combo.update(members=[route],drops=[drop])
        self.reject()

    def test_prior_circuit_conflict(self):
        self.row["circuit"]=dict(status="conflict",value=None,alternatives=["one","two"])
        self.reject()

    def test_unsupported_configuration(self):
        self.selection["unverified_observation_sources"]=[{"source":"other"}]
        self.reject()

    def test_previous_material_conflict(self):
        self.row["system_applicability"]=dict(section_mm2=dict(status="conflict"))
        self.reject()

    def test_negative_clause(self):
        self.cells["E11"]="不得另加配电箱预留半周长长度"
        self.observations[0]["text"]=self.cells["E11"]
        self.contract.update(reference=key_of(self.source))
        self.reject()

    def test_change_route_extent(self):
        self.row["region_intervals"][1]["intervals"][0]["start"]=["1","0","0"]
        self.reject()

    def test_change_reference(self):
        self.row["region_intervals"][0]["intervals"][0]["end"][2]="1"
        self.reject()

    def test_horizontal_ambiguity(self):
        self.row["count_evidence"]["observed"]=[4]
        self.reject()

    def test_wrong_conductor_identity(self):
        self.service["conductors"]=["L","N","UNKNOWN"]
        self.schedule["included"]=self.service["conductors"]
        self.reject()

    def test_hidden_debit(self):
        self.base["panel_condition"]["conditional_single_wire_m"]="1"
        self.reject()

    def test_reuse_source_locator(self):
        self.register()
        p=self.root/(key_of(self.subject)+".json")
        doc=json.loads(p.read_bytes())
        doc["sources"]["face"]=doc["sources"]["installation"]
        p.write_bytes(raw(doc))
        self.request["review"]=sha256(raw(doc)).hexdigest()
        self.reject(False)


def invalid(table, key, field, bad):
    def test(self):
        getattr(self,key)[field]=deepcopy(bad)
        self.reject()
    setattr(Outgoing,"test_reject_"+table,test)


for case in [
    ("config","data","index",dict(box_tag="DB1",type="T",configuration="ALh8")),
    ("mirror","subject","type_path",["CA","CD"]),("tag","service","box_tag","other"),
    ("foreign","selection","configuration_status","conflicting"),
    ("no_service","service","outlet",""),("wrong_service","service","purpose","power"),
    ("wire","service","wire","YJV"),("section","service","section","2.5"),
    ("through","service","other_uses",["extra"]),("tap","service","splits",[".5"]),
    ("partial","service","interval",[0,.4]),("count","service","conductors",["L","N"]),
    ("bottom_as_entry","entry","offset",length(0)),("unplaced","entry","side","unknown"),
    ("rear","entry","side","rear"),("side","entry","side","side"),
    ("offset","entry","offset",length("0.2")),("reverse","path","direction","below"),
    ("elbow","entry","approach","bend"),("alternate_height","install","case","unknown"),
    ("wrong_ref","install","basis","center"),("datum","install","datum","other"),
    ("icon","face","basis","block"),("zero","face","width",length(0)),
    ("negative","face","height",length(-2)),("unknown_unit","face","width",length(23,"inch")),
    ("unit","face","width",dict(value="2m",unit="mm")),("bool","face","height",length(True)),
    ("step","path","stations",[dict(at="0",z=length(14))]),
    ("vertical","path","included",["existing_3d"]),("plan_a","path","basis","lighting_control_A"),
    ("conflict","path","conflicts",["contrary"]),("competition","path","material_effect","unknown"),
    ("owner","subject","end","end"),("wrong_box_end","entry","end","end"),
    ("outlet","schedule","outlet","Q2"),("other_end","schedule","end","end"),
    ("double","schedule","included",["L","N","L"]),("double_case","schedule","included",["L","l","N"]),
    ("duplicate","schedule","already",["N"]),("gap","schedule","included",["L"]),
    ("extra","schedule","included",["L","N","PE","X"]),("both","schedule","excluded",["PE"]),
    ("attachment","contract","attachment",3),("rule","contract","code","QD.004"),
    ("sheet","contract","sheet","other"),("legacy","contract","version","2026"),
    ("swapped","contract","reference","0"*64),("prepaid","combo","already",["drop"]),
    ("obsolete","combo","recovery","1"*64),("unseen","row","in_window",False),
    ("exterior","row","full_body",False),("claimed","row","wire_m","9"),
    ("repeat","row","horizontal_wire_m","18"),("hidden","row","visible_marks",[{}]),
    ("already","row","vertical_choice","switch"),("method","request","amount",42)
]:
    invalid(*case)

def port_case(i,role,valid):
    def run(self):
        for linked in [False,True]:
            with self.subTest(linked=linked):
                self.records={"terminal_schedule":[(dict(device=self.box,terminal="Q1",function=role),{})]}
                if linked:
                    self.records["termination"]=[(dict(device=self.box,terminal="Q1",route=self.route,end="start"),{})]
                if valid:
                    self.assertEqual(self.evaluate()["combined_m"],"18.3")
                else:
                    self.reject()
    setattr(Outgoing,"test_schedule_"+i,run)


for i,v in (("en","Lighting"),("zh","照明"),("fold"," ＬＩＧＨＴＩＮＧ "),("general","普通照明")):
    port_case(i,v,True)
for i,v in (("power","power"),("spare","spare"),("unused","备用（严禁接线）"),("fire","消防专用"),
            ("negated","非照明"),("unassigned","unassigned"),("combination","lighting / power"),
            ("nl","照明\n禁用"),("not","NOT LIGHTING"),("unknown","TBD"),("pe","PE"),
            ("undef","—"),("scope","应急照明"),("parts",["照明","严禁接线"])):
    port_case(i,v,False)


def port_id_case(label, value, valid):
    def check(self):
        self.schedule["outlet"] = self.service["outlet"] = value
        for linked in (False, True):
            with self.subTest(schedule=linked):
                row = dict(device=self.box, terminal=value, function="照明")
                self.records["terminal_schedule"] = [(row, {})] if linked else []
                if valid:
                    self.assertEqual(self.evaluate()["combined_m"], "18.3")
                else:
                    self.reject()
    setattr(Outgoing, "test_port_id_"+label, check)


for label, value in (("zh","照明出线二"),("index","端子12"),("code","ＷＬ１"),("block","Xt1:2"),
                     ("full","ｑｆ２"),("numeric","12"),("ordinal","出线一"),("letter","A")):
    port_id_case(label, value, True)
for label, value in (("closed","禁用"),("forbid","严禁接线"),("waiting","待分配"),("ban","禁止接线"),
                     ("open","未接线"),("none","无"),("idle","不使用"),("role","照明"),("en","disabled"),
                     ("compound","Q1停用"),("split","Q 1"),("annotated","X1:备用"),("control","Q1\n"),
                     ("invisible","Q\u200d1"),("spare","SPARE1"),("foreign","ＦＩＲＥ１"),
                     ("compat","Q①"),("zero","0"),("mixed","q1-not-in-use"),("numbered","待分配2"),
                     ("tab","Q\t1"),("nonsense","Q1//2"),("circuit","WL1照明回路")):
    port_id_case(label, value, False)


def duplicated_port(self):
    r = dict(device=self.box, terminal="Q1", function="照明")
    self.records["terminal_schedule"] = [(r, {}), (dict(r), {})]
    self.reject()


Outgoing.test_duplicate_bound_schedule = duplicated_port


def port_scope(self):
    for label in ("out-2", "插座出线2", "消防端子81"):
        self.records["terminal_schedule"] = [(dict(device=self.box, terminal=label, function="动力"), {})]
        self.assertEqual(self.evaluate()["status"], "complete")


def tag_state(self):
    self.service["box_tag"] = self.data["index"]["box_tag"] = "禁用"
    self.reject()


def hidden_tag(self):
    a = dict(h="F00", owner=self.box["handle"], tag="N", text="DB1", flags=1)
    self.selection["panel"].update(box_tag="DB1", attributes=[a], tag_evidence=[a])
    self.reject()


Outgoing.test_port_scope = port_scope
Outgoing.test_tag_state = tag_state
Outgoing.test_hidden_box_tag = hidden_tag
port_id_case("out", "out-2", True)
port_id_case("outzh", "出线端子2", True)


def box_codes(self):
    for label in ("B/2","CAB/05","4AL1","AL-1","DB1-A","B/1","SPARE1","UNUSED2"):
        with self.subTest(label=label):
            self.service["box_tag"] = self.data["index"]["box_tag"] = label
            self.selection["panel"]["box_tag"] = label
            self.path.pop("alternatives", None)
            if label in ("SPARE1","UNUSED2"):
                self.reject()
            else:
                self.assertEqual(self.evaluate()["status"], "complete")


Outgoing.test_box_codes = box_codes


def port_annotations(self):
    for name in ("Q1:严禁接线", "禁用 Q1", "Q1禁用", "Q1/待分配", "Q1 DISABLED", "停用ｑ１"):
        with self.subTest(name=name):
            self.records["terminal_schedule"] = [(dict(device=self.box, terminal=name, function="备用"), {})]
            self.reject()
    for name in ("Q10", "Q1-2", "out-2", "Q1:2"):
        with self.subTest(name=name):
            self.records["terminal_schedule"] = [(dict(device=self.box, terminal=name, function="备用"), {})]
            self.assertEqual(self.evaluate()["status"], "complete")


Outgoing.test_port_annotations = port_annotations


def port_tokens(self):
    for name, other in [("1","消防端子81"),("Q1","Q10备用"),("A","AUX3"),("1","插座出线12")]:
        with self.subTest(terminal=name,other=other):
            self.service["outlet"] = self.schedule["outlet"] = name
            self.path.pop("alternatives", None)
            self.records["terminal_schedule"] = [(dict(device=self.box,terminal=other,function="动力"),{})]
            self.assertEqual(self.evaluate()["status"], "complete")


Outgoing.test_port_tokens = port_tokens
