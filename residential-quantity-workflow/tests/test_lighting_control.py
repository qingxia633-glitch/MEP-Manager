import unittest
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lighting_control as lc


def crossing(a, b, i, edge="beam"):
    return dict(before=str(a), after=str(b), support=edge, sources=["two faces"],
                interval=[[0, str(i)], [0, str(i+1)]], from_mm=str(a), to_mm=str(b),
                event_id=str(i), absolute_mm=str(abs(b-a)))


def path(*events):
    sections = [dict(segment=0, slabs=["slab"], support=["beam"], top_mm="4000",
                     left=[["beam", 0]], right=[["beam", 2]], start=[1, 1], end=[3, 2], issues=[])]
    return dict(events=list(events), sections=sections, issues=["laying_unconfirmed","ledger_incomplete"],
                cumulative_mm=str(sum(int(e["absolute_mm"]) for e in events)))


class Correspondence(unittest.TestCase):
    def setUp(self):
        self.a = path(crossing(4000,4000,0))
        self.b = deepcopy(self.a)
        self.b["sections"][0]["start"][0] = 2
        self.b["events"][0].update(event_id="different",interval=[[0,"0.2"],[0,"0.6"]])

    def test_same_top_no_detour(self):
        pairs,mm = lc.correspond(self.a,self.b)
        self.assertEqual((len(pairs),mm),(1,0))

    def test_out_and_back(self):
        for d in (50,250,350):
            a = path(crossing(4000,4000-d,0),crossing(4000-d,4000,1))
            pairs,mm = lc.correspond(a,a)
            self.assertEqual((len(pairs),mm),(2,2*d))

    def test_same_number_wrong_support(self):
        self.b["events"][0]["support"] = "other"
        with self.assertRaises(ValueError):
            lc.correspond(self.a,self.b)

    def test_change_entry(self):
        self.b["sections"][0]["left"][0][-1] = 3
        with self.assertRaises(ValueError):
            lc.correspond(self.a,self.b)

    def test_change_order(self):
        a = path(crossing(4000,3750,0),crossing(3750,4000,1))
        b = deepcopy(a)
        b["events"].reverse()
        with self.assertRaises(ValueError):
            lc.correspond(a,b)

    def test_missing_crossing(self):
        with self.assertRaises(ValueError):
            lc.correspond(self.a,path())

    def test_ambiguous_duplicate(self):
        p = path(*self.a["events"]*2)
        with self.assertRaises(ValueError):
            lc.correspond(p,p)

    def test_endpoint_not_zero(self):
        self.b["issues"].append("support_endpoint")
        with self.assertRaises(ValueError):
            lc.correspond(self.a,self.b)

    def test_incomplete_top(self):
        self.b["sections"][0]["top_mm"] = None
        with self.assertRaises(ValueError):
            lc.correspond(self.a,self.b)


class BranchEligibility(unittest.TestCase):
    def setUp(self):
        self.sid = dict(handle="switch")
        self.lid = dict(handle="lamp")
        self.row = dict(identity={"handle":"run"}, full_body=True, category="switch_drop",
                        layer="lighting", classification="partial", vertical_choice=None,
                        vertical_sources={"device":self.sid}, horizontal_wire_m="5", path_m=None,
                        model="BV", section_mm2="2.5", count=2, count_basis="direct", count_evidence={},
                        native_material=dict(wire_type="BV",wire_size="2x2.5",laying="FC"))
        self.proof = dict(use="residential_lighting_control",method="background_FC_only",
                          route=self.row["identity"],switch=self.sid,lamp=self.lid,
                          extent="wall_to_center_and_one_drop",side="room",
                          wire=["BV","2.5",2,"direct"])
        self.s = dict(kind="lamp_switch", identity=self.row["identity"], notes=[],exclusions=[],holds=[],
                      ends=[dict(kind="light_switch",identity=self.sid),dict(kind="ordinary_lamp",identity=self.lid)],
                      native=dict(methods=["FC"],source="entity_xdata",status="observed"),
                      study=dict(vertical_sources=self.row["vertical_sources"],side="room",holds=[],
                                 references=dict(switch=self.sid,lamp=self.lid),subtotal_holds=[]),
                      native_path=dict(v=[[1,3,0],[4,7,0]],bulges=[0,0]),
                      count=dict(value=2,basis="direct",evidence={},switch_basis=None),
                      conductor=["BV","2x2.5"],direct_check=dict(conflicts=[],member=None),
                      slab=dict(components=[],mode="projection"))

    def check(self):
        lc.check_route(self.row,self.s,self.proof)

    def test_direct(self):
        self.check()

    def test_conditional(self):
        self.row.update(count=3,count_basis="conditional",switch_count={"sha256":"a"})
        self.row["native_material"]["wire_size"]="3x2.5"
        self.s["conductor"][1]="3x2.5"
        self.s["count"].update(value=3,basis="conditional",switch_basis=self.row["switch_count"])
        self.proof["wire"][2:]=[3,"conditional"]
        self.check()
        del self.row["switch_count"]
        with self.assertRaises(ValueError):
            self.check()

    def test_no_promotion(self):
        for obj,k,v in [
            (self.s,"kind","lamp_pair"),(self.row,"layer","power"),(self.row,"full_body",False),
            (self.s,"notes",[{"text":"必须沿地板FC"}]),(self.proof,"use","fire"),
            (self.proof,"method","explicit_FC"),(self.proof,"lamp",self.sid),
            (self.proof,"side","other"),(self.proof,"extent","horizontal"),
            (self.s,"conductor",None),(self.s,"conductor",["BV","4x2.5"]),
            (self.s,"holds",["panel_role"]),(self.s["native"],"status","conflicting"),
            (self.row,"horizontal_wire_m",None),(self.s["study"],"holds",["other"]),
            (self.s["slab"],"components",["prior"]),(self.row,"vertical_choice","old"),
            (self.s["native_path"],"v",[[1,2,0],[3,4,50]])]:
            with self.subTest(field=k):
                old=obj[k]
                obj[k]=v
                with self.assertRaises(ValueError):
                    self.check()
                obj[k]=old


class ReviewedSources(unittest.TestCase):
    def test_explicit_methods_are_not_disposable(self):
        for note in ("本段采用FC敷设", "本段不得采用CC敷设", "引下@32 本段不得采用WC敷设",
                     "沿地板暗敷", "照明走楼板底部", "控制线不得沿顶", "墙内禁敷", "灯具走Ｆ Ｃ",
                     "本线照明应改敷", "照明开关控制线路地坪内敷设", "switch MUST NOT run along ceiling"):
            with self.subTest(note=note), self.assertRaises(ValueError):
                lc.check_general(note)

    def test_general_constraints(self):
        lc.check_general("电缆沿地下室电缆托盘敷设")
        lc.check_general("楼板内应分散布置，在交叉处采用线盒等措施。")

    def test_nonzero_transform(self):
        record = dict(structure_scope={"structure":{"snapshot":"1"*64}},design="D",
                      projection="P",unit="m",relation="absolute_elevations",building_source="A")
        record["structure_scope"]["datum"]="P"
        for role,handle,value in (("architectural","1","250"),("structural","2","250.25"),
                                  ("floor_table","3","250.25")):
            record[role] = dict(handle=handle,owner="4",snapshot="1"*64,
                label="±0.000绝对标高",value=value,text=value,
                entities={handle:{"1":value,"330":"4"},"5":{"1":"±0.000绝对标高"}})
        slab=dict(scope=record["structure_scope"])
        study=dict(datum="D",projection_datum="P")
        self.assertEqual(lc.datum_offset(record,slab,study),250)
        from branch_components import projected_top
        self.assertEqual(projected_top({"top_mm":"7500"},Decimal(250)),7750)
        record["architectural"]["value"]="250.25"
        with self.assertRaises(ValueError):
            lc.datum_offset(record,slab,study)

    def test_same_number_no_datum(self):
        with self.assertRaises(ValueError):
            lc.datum_offset(dict(structure_scope={},design="D",projection="P",unit="m",
                            relation="same_number"),{"scope":dict(datum="P")},{"datum":"D"})

    def test_missing_register(self):
        with self.assertRaises(ValueError):
            lc.apply({"lighting_control":True},{},[])

    def test_missing_inventory(self):
        with self.assertRaises(ValueError):
            lc.check_history(None,[],{}, {}, "a")


class Isolation(unittest.TestCase):
    def test_opaque_alternative_instruction(self):
        for s in ("开关支路 AF 30→32 应沿底板埋管","灯至开关段须从底板穿管",
                  "电灯开关只允许走底板","开关支路 AF 30→32 只许走吊顶下"):
            with self.subTest(s=s), self.assertRaises(ValueError):
                lc.check_general(s)

    def test_no_injected_control(self):
        from design_budget import apply_wire_combination
        with self.assertRaisesRegex(ValueError,"external control"):
            apply_wire_combination(None,None,{},None,{},[dict(control={"selection":{}})],{},fact_registers={})

    def test_reverse_direction(self):
        p = path(crossing(4000,3750,0), crossing(3750,4000,1))
        pairs,mm = lc.correspond(p,p)
        events = lc.ledger({"end":"start"}, pairs, ["installation"], Decimal(1600))
        self.assertEqual(mm,500)
        self.assertEqual(events["by_kind"]["slab"][0]["native"]["event_id"],"1")
        self.assertEqual(events["by_kind"]["switch_drop"][0]["order"],2)
        self.assertEqual(events["by_kind"]["slab"][0]["direction"],"-250")

    def test_wrong_floor(self):
        with self.assertRaisesRegex(ValueError,"floor"):
            lc.verify_floor(dict(floor_evidence={"floor":3},structure_scope={"floor":"5"}))


class ProjectBinder(unittest.TestCase):
    def setUp(self):
        self.book = dict(sheets=[{"drawing_id":"SYS","texts":[{"value":"照明"}]}],rows=[],legends=[],templates=[])
        self.route = {"handle":"branch","drawing_id":"plan"}
        self.dispositions = [{"source":["SYS","A"],"quote":"照明","scope":"compatible","reason":"r"}]

    def test_rehashed_general_capture_must_still_match(self):
        from unittest.mock import patch
        from json import dumps
        original=lc.project_scope(self.book,self.dispositions,"m")
        with patch.object(lc,"authority_bytes",return_value=dumps(original).encode()):
            lc.check_project(self.book,self.route,self.dispositions,"m")
            self.book["sheets"][0]["texts"][0]["value"]="地面预埋"
            self.dispositions[0]["quote"]="地面预埋"
            with self.assertRaises(ValueError):
                lc.check_project(self.book,self.route,self.dispositions,"m")

    def test_local_plan_is_never_general(self):
        from unittest.mock import patch
        from json import dumps
        self.dispositions[0]["source"][0]="plan"
        with patch.object(lc,"authority_bytes",return_value=dumps(lc.project_scope(
                self.book,self.dispositions,"m")).encode()), self.assertRaises(ValueError):
            lc.check_project(self.book,self.route,self.dispositions,"m")

    def test_targeted_note(self):
        with self.assertRaises(ValueError):
            lc.check_general("灯具58DC2至开关58E12之间导管必须沿地暗敷，不走顶。")

    def test_occupied_ledger(self):
        for key in lc.EVENTS:
            inv=dict.fromkeys(lc.EVENTS,"not_included")
            inv[key]="included"
            with self.subTest(event=key), self.assertRaises(ValueError):
                lc.empty_inventory(inv)

    def test_alternative_row(self):
        class Locator:
            def get(self, addr):
                x,value={"a":(1,"WL6"),"b":(4,"卫生间电源"),"c":(2,"FC")}[addr[1]]
                return dict(drawing_id="s",p=[x,5],value=value)
        r=dict(circuit="WL4",observations={"circuit":dict(drawing_id="s",p=[1,8])})
        entry=dict(source=["s","c"],purpose=["s","b"],circuit=["s","a"])
        lc.check_other_row(entry, Locator(), [r])
        r["circuit"]="wl6"
        with self.assertRaises(ValueError):
            lc.check_other_row(entry, Locator(), [r])


class SelectedScenario(unittest.TestCase):
    """Exercise the selector with stubbed upstream acquisition, never a passed-in total."""
    def setUp(self):
        import json
        from contextlib import ExitStack
        from unittest.mock import patch
        b = BranchEligibility()
        b.setUp()
        self.row = b.row
        self.row.update(reasons=["path"],horizontal_m="1", vertical_alternatives=[dict(inputs=dict(top="T",finish="F"))])
        b.s["study"]["vertical_sources"].update(end="start", facts={"T":"top","F":"finish"})
        b.s["study"]["references"].update(mount=["height"])
        p = path(crossing(4000,4000,0))
        p["sections"][0]["support"]=[]
        b.s["study"].update(projection=deepcopy(p), datum="z", risks=["retain"],
                            horizontal_mm="1200", wall=dict(position=[1,1]), lamp_center=[5,4])
        b.s["slab"].update(p,scope={})
        b.s.update(native_sha256="geo",grants={"construction":None},sources={"manifest":{"sha256":"test"}},
                   system_comparison={})
        self.view = dict(version=1,scope={"floor":"4","dwelling":"W"},lighting_control="a"*64)
        self.inputs = dict(manifest="test")
        self.review = dict(version=1,kind=lc.SCENARIO,reviewer="fixture",manifest="test",
                           scope=deepcopy(self.view["scope"]),request=dict(path="request"),
                           branch=b.proof,decision={"sha256":lc.DECISION},datum=dict(path="datum"),
                           dispositions=[],histories=[],inventory=dict.fromkeys(lc.EVENTS,"not_included"))
        self.datum = dict(route=b.proof["route"],side="room",installation=b.sid,mount=["height"],
                          installation_zone=["slab"],support=[],top_fact="top",finish_fact="finish",
                          architectural={},structural={},floor_table={})
        def read(base,ref):
            if ref is self.review["request"]:
                return b'{"study":{"view":{}},"native_sha256":"geo"}'
            if ref is self.review["decision"]:
                return "从灯心沿顶板计算至开关贴墙位置，按这个口径做预算".encode()
            return json.dumps(self.datum).encode()
        self.s = b.s
        stack = ExitStack()
        self.addCleanup(stack.close)
        for name,value in dict(load=dict(version=1,scope=deepcopy(self.view["scope"])),
                               check_history=None,check_instructions=None,verify_anchor=None,verify_floor=None,
                               datum_offset=Decimal(250),zero_difference=Decimal(250),
                               levels=("z",Decimal(4250),Decimal(2000),Decimal(900),"room")).items():
            stack.enter_context(patch.object(lc,name,return_value=value))
        stack.enter_context(patch.object(lc,"checked",side_effect=read))
        stack.enter_context(patch.object(lc.branch,"evaluate",return_value=b.s))

    def select(self):
        lc.admit(self.review,"a"*64,self.view,self.inputs,[self.row])

    def test_component_formula_and_no_grant(self):
        self.select()
        self.assertEqual(Decimal(self.row["wire_m"]),Decimal("5.10"))
        self.assertEqual(self.row["horizontal_m"],"1")
        c = self.row["control"]
        self.assertIsNone(c["procurement"])
        self.assertIsNone(c["construction"])
        self.assertIsNone(c["actual_circuit"])
        self.assertEqual(c["risks"],["retain"])
        self.assertEqual(len(c["events"]["by_kind"]["switch_drop"]),1)

    def test_wrong_dwelling(self):
        self.view["scope"]["dwelling"]="E"
        with self.assertRaises(ValueError):
            self.select()

    def test_wrong_floor(self):
        self.view["scope"]["floor"]="6"
        with self.assertRaises(ValueError):
            self.select()

    def test_wrong_mount(self):
        self.datum["mount"]=["elsewhere"]
        with self.assertRaises(ValueError):
            self.select()

    def test_wrong_upper_level(self):
        self.s["study"]["projection"]["sections"][0]["top_mm"]="3999"
        with self.assertRaises(ValueError):
            self.select()

    def test_unknown_field(self):
        self.review["approved"]=True
        with self.assertRaises(ValueError):
            self.select()

    def test_old_combination_not_a_review(self):
        self.view["measurement_policy"]="f"*64
        with self.assertRaises(ValueError):
            self.select()

    def test_support_end_keeps_partial(self):
        self.s["study"]["projection"]["issues"].append("support_endpoint")
        self.select()
        self.assertIsNone(self.row["control"]["rise_m"])
        self.assertIsNone(self.row["path_m"])
        self.assertEqual(self.row["classification"],"partial")

    def test_ambiguous_version(self):
        self.view["version"]=True
        with self.assertRaises(ValueError):
            self.select()


class InstructionReview(unittest.TestCase):
    def test_conflicting_general(self):
        for note in ("住宅灯具与开关之间的导管不得暗敷", "住宅灯具至墙面开关的导管一律明敷",
                     "住宅灯具至墙面开关的导管均在吊顶内明敷", "住宅灯具与开关之间的导管仅可明敷",
                     "住宅灯具与开关之间的导管严禁暗敷"):
            with self.subTest(note=note), self.assertRaises(ValueError):
                lc.check_general(note)

    def test_subject_and_order(self):
        for note in ("全部改走吊顶，住宅开关接灯导管", "灯 控 回 路 导 管：禁 止 暗 配",
                     "明装（住户照明管路）", "导管不得埋设", "住户开关的导管只能沿线槽安装",
                     "住宅开关至灯的导管不许暗埋", "灯至双联开关，导管须沿梁底",
                     "导管:住户灯控\n仅　可　外露安装", "灯控线管不得隐蔽，采用明装",
                     "室内控制线的导管应另行走吊顶", "导管，灯具支线全部穿地板",
                     "管道仅限走线槽", "导管不得暗装", "导管一律走桥架", "仅许桥架布线",
                     "照明，开关配管必须用Ｆ．Ｃ．", "导管 lighting switch: exposed wiring only"):
            with self.subTest(note=note), self.assertRaises(ValueError):
                lc.check_general(note)

    def test_mixed_background_cannot_override(self):
        for note in ("消防电缆可在竖井内明敷，另住宅开关导管不应暗敷。",
                     "仅许明敷！楼板内应分散布置。", "电缆沿地下室电缆托盘敷设；其余管线统一明走",
                     "导管禁止暗敷；照明开关支路除外", "金属管仅走吊顶，灯具及其开关同上"):
            with self.subTest(note=note), self.assertRaises(ValueError):
                lc.check_general(note)


    def test_unparsed_routing_between_devices(self):
        for note in ("住宅灯具与开关间穿金属管于墙外架空", "灯具与墙面开关之间穿金属管，均明铺",
                     "住宅灯具与开关间穿金属管贴壁明铺", "导管不暗敷", "单联单控回路采用明配管",
                     "开关到壁灯按图索引Z，保护管随详图", "灯至开关金属管，参见本页特殊处理"):
            with self.subTest(note=note), self.assertRaises(ValueError):
                lc.check_general(note)

    def test_method_only_and_cross_reference(self):
        for note in ("导管明线安装", "导管应明配", "所有导管只能沿墙表面安装", "住宅灯控回路经天花龙骨上方安装，防火保护",
                     "住宅灯控回路穿金属线管贴墙安装，阻燃保护",
                     "灯具吸吊顶安装时，从接线盒至灯具的导线穿金属软管。开关回路同上。"):
            with self.subTest(note=note), self.assertRaises(ValueError):
                lc.check_general(note)

    def test_count_note_does_not_cover_appended_direction(self):
        note = "除灯具到单联单控开关（接线盒内无N、PE线）代表2根外，均代表3根线。"
        lc.check_general(note)
        with self.assertRaises(ValueError):
            lc.check_general(note + "本类均架空。")

    def test_unrelated_protection(self):
        for note in ("消防配电线路采用矿物绝缘电缆时，可在竖井内明敷。",
                     "明敷时，应穿金属导管或采用封闭式金属槽盒保护。",
                     "电气管线暗敷于楼板内应分散布置。", "电缆沿地下室电缆托盘敷设。"):
            lc.check_general(note)

    def test_undisposed_universal_directive(self):
        from unittest.mock import patch
        book = dict(member=None, rules=[], rows=[], sheets=[])
        catalog = dict(manifest=dict(sha256="M"), evidence=dict(path="book"))
        for note in ("所有导管明装", "所有导管外露安装", "所有导管不暗敷", "所有导管不准隐蔽",
                     "住宅灯控回路经天花龙骨上方安装，防火保护"):
            with self.subTest(note=note), patch.object(lc, "load", return_value=catalog), \
                 patch.object(lc, "check_project"), patch.object(lc.laying, "sources", return_value=(
                     {"drawing":{}}, {}, None, None, None, book, None)), \
                 patch.object(lc.laying, "unmapped_instruction", return_value=False), \
                 patch.object(lc.laying, "Texts") as texts:
                texts.return_value.values = {"a":{"value":note}}
                with self.assertRaisesRegex(ValueError, "directed routing instruction"):
                    lc.check_instructions(Path("request"), {"catalog":{"path":"file"}}, {}, [])

    def test_pinned_corpus_cannot_veto_original(self):
        import json
        from unittest.mock import patch
        for scope in ("compatible", "other_system", "other_circuit", "non_route"):
            for note in ("开关与灯具间导管只准明装", "导管不得暗敷"):
                entry = dict(scope=scope, source=["S", "A"], reason="reviewed", quote=note)
                book = dict(member=None, rules=[], templates=[], rows=[], legends=[], sheets=[note])
                catalog = dict(manifest=dict(sha256="M"), evidence=dict(path="book"))
                baseline = lc.project_scope(book, [entry], "M")
                with self.subTest(scope=scope, note=note), patch.object(lc, "load", return_value=catalog), \
                     patch.object(lc.laying, "sources", return_value=(
                         {"drawing":{}}, {}, None, None, None, book, None)), \
                     patch.object(lc, "authority_bytes", return_value=json.dumps(baseline).encode()), \
                     patch.object(lc.laying, "Texts") as texts:
                    texts.return_value.get.return_value = {"value":note}
                    with self.assertRaisesRegex(ValueError, "routing instruction"):
                        lc.check_instructions(Path("request"), {"catalog":{"path":"file"}},
                                              {"drawing_id":"P"}, [entry])


class DatumReview(unittest.TestCase):
    def record(self, architect="250", structure="250.25"):
        record = dict(structure_scope={"structure":{"snapshot":"3"*64}, "datum":"P"}, design="D",
                      projection="P", unit="m", relation="absolute_elevations", building_source="A")
        for role, h, value in (("architectural","1",architect), ("structural","2",structure),
                               ("floor_table","3",structure)):
            record[role] = dict(handle=h, owner="A", snapshot=h*64, value=value, text=value,
                                entities={h:{"1":value,"330":"A"}})
            self.label(record, role, "±0.000绝对标高")
        return record

    def label(self, record, role, label):
        record[role]["label"] = label
        record[role]["entities"]["B"] = {"1":label, "330":"A"}

    def delta(self, r):
        return lc.datum_offset(r, {"scope":r["structure_scope"]}, dict(datum="D",projection_datum="P"))

    def test_each_role_nonzero(self):
        for role in ("architectural", "structural", "floor_table"):
            for token in ("10.000", "-10.000", "+20.000", "±0.0001", "０．０００８", "10.0000"):
                r = self.record()
                self.label(r, role, token+"绝对标高")
                with self.subTest(role=role, token=token), self.assertRaises(ValueError):
                    self.delta(r)

    def test_ambiguous_or_negated(self):
        for label in ("10.000绝对标高；±0.000", "本子项建筑±0.000不等于绝对标高",
                      "±0.000或+3.000相当于绝对标高", "±0.000绝对标高：249.0",
                      "取消±0.000绝对标高", "±0.000绝对标高（mm）", "±0.000绝对标高：250mm"):
            r = self.record()
            self.label(r, "architectural", label)
            with self.subTest(label=label), self.assertRaises(ValueError):
                self.delta(r)

    def test_dxf_and_fullwidth_zero(self):
        r = self.record()
        self.label(r, "architectural", "本子项建筑±０．０００相当于绝对标高：   。")
        self.label(r, "structural", "3.2 本工程%%P0.000标高相当于绝对标高    米；")
        self.assertEqual(self.delta(r), 250)

    def test_units_and_direction(self):
        self.assertEqual(self.delta(self.record("250.25", "250")), -250)
        self.assertEqual(self.delta(self.record("-25", "-24.999")), 1)
        self.assertEqual(self.delta(self.record("2", "2.000")), 0)
        r = self.record()
        r["unit"]="mm"
        with self.assertRaises(ValueError):
            self.delta(r)

    def test_wrong_source_role(self):
        for role, label in (("structural", "本子项建筑±0.000相当于绝对标高"),
                            ("architectural", "结构±0.000对应绝对标高")):
            r = self.record()
            self.label(r, role, label)
            with self.subTest(role=role), self.assertRaises(ValueError):
                self.delta(r)

    def test_same_amount_wrong_source(self):
        r = self.record("1","1")
        r["floor_table"] = deepcopy(r["structural"])
        r["structure_scope"]["structure"]["snapshot"] = r["structural"]["snapshot"]
        with self.assertRaises(ValueError):
            self.delta(r)

    def test_foreign_building(self):
        r = self.record()
        r["structure_scope"]["building"] = "7#住宅楼"
        self.label(r,"floor_table","8号楼 %%P0.000标高对应绝对标高：250.25")
        with self.assertRaises(ValueError):
            self.delta(r)

    def test_same_value_wrong_text(self):
        r = self.record()
        source = r["architectural"]
        source["text"] = source["entities"]["1"]["1"] = "消防入口标高：250"
        with self.assertRaises(ValueError):
            self.delta(r)


class DatumPlacement(unittest.TestCase):
    """Independent source layout with two instances of a numeric fill."""
    def setUp(self):
        self.blocks = {"1":"*Model_Space", "2":"notes", "3":"row", "4":"fill"}
        self.data = dict(handle="F", label="建筑±0.000对应绝对标高", instance="A", entities={})
        def entity(h, kind, parent, x, y, name="", value=""):
            self.data["entities"][h] = {"0":kind, "5":h, "330":parent, "10":str(x), "20":str(y),
                                        "40":"10", "2":name, "1":value}
        entity("5","INSERT","1",0,0,"notes")
        entity("A","INSERT","2",200,300,"fill")
        entity("B","INSERT","2",100,300,"row")
        entity("C","INSERT","3",0,0,"cell")
        entity("D","ATTRIB","C",5,5,"NOTE",self.data["label"])
        entity("E","INSERT","2",200,320,"fill")
        entity("F","TEXT","4",0,4,value="250.0")

    def test_separate_label_fill(self):
        lc.check_placement(self.data,"architectural",self.blocks)

    def test_wrong_instance_same_value(self):
        self.data["instance"] = "E"
        with self.assertRaises(ValueError):
            lc.check_placement(self.data,"architectural",self.blocks)

    def test_foreign_definition_or_parent(self):
        for handle, code, wrong in (("A","2","row"),("F","330","3"),("A","330","1"),
                                    ("C","330","4"),("D","2","NO"),("A","50","90")):
            data = deepcopy(self.data)
            data["entities"][handle][code] = wrong
            with self.subTest(h=handle, k=code), self.assertRaises(ValueError):
                lc.check_placement(data,"architectural",self.blocks)

    def test_table_requires_own_insert(self):
        self.data["entities"]["F"]["1"] = self.data["label"] = "7号楼±0.000绝对标高：250"
        self.data["entities"]["A"]["330"] = "1"
        lc.check_placement(self.data,"floor_table",self.blocks)
        self.data["instance"] = "B"
        with self.assertRaises(ValueError):
            lc.check_placement(self.data,"floor_table",self.blocks)

    def test_structural_label_cannot_be_from_another_row(self):
        e = self.data["entities"]
        e["D"].update({"330":"3", "0":"TEXT", "1":"本工程±0.000相当于绝对标高"})
        self.data.update(instance="B", label=e["D"]["1"])
        e["B"]["330"] = "1"
        e["F"].update({"330":"1", "10":"160", "20":"305"})
        lc.check_placement(self.data,"structural",self.blocks)
        e["D"]["20"] = "155"
        with self.assertRaises(ValueError):
            lc.check_placement(self.data,"structural",self.blocks)

    def test_primary_sheet_only(self):
        def check(title):
            attr = {"0":"ATTRIB","2":"图号","1":"AW-0002","330":"b"}
            frame = {"图名":title,"子项名称":"测试楼","版本":"A"}
            scope = {"building":"测试楼","revision":"A"}
            lc.check_sheet({"entities":{"a":attr}}, "architectural", scope, {}, {}, {"b":frame}, None)
        with self.assertRaisesRegex(ValueError, "unresolved datum sheet"):
            check("建施设计说明（二）")

    def test_viewport_must_contain_both_anchors(self):
        items = {"a":{"0":"ATTRIB","2":"图号","1":"SW-0001","330":"b"}, "c":{"0":"VIEWPORT","5":"c"}}
        frame = {"图名":"结构设计总说明","子项名称":"测试楼","版本":"A"}
        scope = {"building":"测试楼","revision":"A"}
        viewport = {"330":"1","51":"0","69":"2","45":"100","40":"2","41":"1",
                    "12":"0","22":"0","17":"0","27":"0"}
        def check(points):
            lc.check_sheet({"entities":items}, "structural", scope, {},
                           {"b":{"330":"1"}, "c":viewport}, {"b":frame}, (None,points))
        check([(0,0),(80,0)])
        for x, y in [(110,0),(10,75)]:
            with self.subTest(x=x,y=y), self.assertRaisesRegex(ValueError,"outside note viewport"):
                check([(0,0),(x,y)])
        viewport["330"]="2"
        with self.assertRaisesRegex(ValueError,"unresolved datum sheet"):
            check([(0,0),(80,0)])


class GeneralDisposition(unittest.TestCase):
    """The same physical text cannot acquire compatibility by re-signing it."""
    scopes = (None, "compatible", "other_system", "other_circuit", "non_route")
    prohibitions = ("所有导管均不得预埋在楼板内", "所有导管均不得在楼板内预埋",
                    "所有导管均不得埋入楼板内", "所有导管不得预埋")
    alternatives = ("所有导管均应沿梁底敷设", "所有导管均应沿吊顶内敷设",
                    "所有导管均应敷设于吊顶内")
    prefix = "从竖井至末端线路暗敷于楼板时穿PVC管，明敷时穿金属线槽或"
    tail = "金属电线管沿梁底或吊顶内敷设。"

    def check(self, notes, scope, *, positions=None, other_sheet=False, reverse=False, tail_scope=None):
        import hashlib
        import json
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        with TemporaryDirectory() as d:
            base = Path(d)

            def pin(name, content):
                raw = json.dumps(content, ensure_ascii=False).encode()
                (base / name).write_bytes(raw)
                return dict(path=name, sha256=hashlib.sha256(raw).hexdigest())

            drawing = dict(project_id="P", drawing_id="plan", space="ModelSpace",
                           parent_path=[], revision="A", building="4#", snapshot="f"*64)
            sheets, decisions = {}, []
            for i, note in enumerate(notes):
                sid = "other" if other_sheet and i else "notes"
                if sid not in sheets:
                    dwg = pin(sid, [sid, notes])
                    sheets[sid] = dict(drawing, drawing_id=sid, dwg=dwg, snapshot=dwg["sha256"],
                                       frame="B", texts=[])
                h = format(100+i, "X")
                point = positions[i] if positions else [10, 100-i*10]
                sheets[sid]["texts"].append(dict(h=h, t="TEXT", owner="2", value=note, p=point))
                if scope:
                    decisions.append(dict(scope=(tail_scope if i and tail_scope else scope), reason="review", source=[sid, h], quote=note))
            if reverse:
                decisions.reverse()
                sheets["notes"]["texts"].reverse()
            book = dict(sheets=list(sheets.values()), templates=[], member=None, rules=[], rows=[], legends=[])
            catalog = dict(manifest=dict(sha256="a"*64), evidence=pin("book", book))
            request = dict(catalog=pin("catalog", catalog))
            approval = lc.project_scope(book, decisions, catalog["manifest"]["sha256"])
            # Replace external project and registry I/O only. Use actual Texts,
            # project digest, lookup, method and unmapped instruction checks.
            with patch.object(lc.laying, "sources", return_value=(
                    {"drawing": drawing}, {}, None, ({}, None, "2"), None, book, None)), \
                 patch.object(lc, "authority_bytes", return_value=json.dumps(approval).encode()):
                lc.check_instructions(base / "query", request, drawing, decisions)

    def blocked(self, notes):
        for note in notes:
            for scope in self.scopes:
                with self.subTest(note=note, scope=scope), self.assertRaises(ValueError):
                    self.check([note], scope)

    def test_all_prohibitions(self):
        self.blocked(self.prohibitions)

    def test_all_alternative_paths(self):
        self.blocked(self.alternatives)

    def test_previous_controls(self):
        self.blocked(("所有导管严禁预埋在楼板内。", "所有导管均不得在楼板内暗敷。",
                      "所有导管必须沿梁底敷设。", "所有导管只准沿梁底敷设。"))

    def test_no_subject_or_reversed_order(self):
        self.blocked(("严禁将全部配管埋进混凝土板中", "楼板内禁止穿设导管", "不得在板内布管",
                      "不应埋入结构层的为各类管道", "严禁埋置电气管线", "梁底敷设，适用于所有导管"))

    def test_folding_and_mixed_directives(self):
        self.blocked(("导 管：均 不 得\n预・埋", "导管不得埋（入）楼板", "全部导管，须经吊頂内敷设。",
                      "电缆沿地下室电缆托盘敷设；所有导管不准埋入", "楼板内应分散布置。导管不许预埋",
                      "导管应沿梁底配管；另见明敷保护规则", "导管必须使用线槽；其表面应做防火保护"))

    def test_unqualified_method_without_universal(self):
        self.blocked(("电线管沿梁底敷设", "导管敷设在吊顶内", "金属导管改从地沟内通过",
                      "导管仅允许埋墙敷设", "电气配管不得浇入现浇板", "预埋导管一概取消"))

    def test_scope_is_not_a_circuit_proof(self):
        self.blocked(("消防配电说明。所有管道均应改走桥架", "卫生间电源，导管不得埋入楼板内",
                      "导管 no embedding in slab", "导管ＭＵＳＴ use a suspended route",
                      "导管不得预埋，其他回路除外"))

    def test_backgrounds_and_positive_protection(self):
        for note in ("电缆沿地下室电缆托盘敷设。", "明敷时，应穿金属导管或采用封闭式金属槽盒保护。",
                     "楼板内应分散布置，在交叉处采用线盒等措施。", "导管保护层厚度不应小于30mm。",
                     "消防配电线路采用矿物绝缘电缆时，可在竖井内明敷。",
                     "明配管穿越结构墙体和楼板时应配合土建施工预埋套管。"):
            with self.subTest(note=note):
                self.check([note], "compatible")

    def test_independent_note_not_hidden_by_background(self):
        for scope in self.scopes:
            for reverse in (True, False):
                with self.subTest(scope=scope, reverse=reverse), self.assertRaises(ValueError):
                    self.check(["电缆沿地下室电缆托盘敷设。", self.prohibitions[1]], scope, reverse=reverse)

    def test_conditional_continuation(self):
        for reverse in (True, False):
            self.check([self.prefix, self.tail], "compatible", reverse=reverse)
        self.check([self.prefix+self.tail], "compatible")

    def test_continuation_requires_same_scope_and_order(self):
        for options in ({"other_sheet": True}, {"positions": [[10, 1], [10, 2]]},
                        {"positions": [[10, 2], [100, 1]]}, {"positions": [[10, 1], [10, 1]]}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.check([self.prefix, self.tail], "compatible", **options)

    def test_condition_cannot_absorb_extra_order(self):
        for suffix in (self.tail, self.tail + self.alternatives[1], "所有导管均应沿梁底敷设"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                notes = [suffix] if suffix == self.tail else [self.prefix, suffix]
                self.check(notes, "compatible")

    def test_unmapped_unqualified_orders(self):
        self.blocked(("所有导管均需置于天棚下", "配管全部从梁下通过",
                      "各类导管皆由吊架支承", "导管均设置于地沟内"))

    def test_inconsistent_scope_or_intervening_note(self):
        with self.assertRaises(ValueError):
            self.check([self.prefix, self.tail], "compatible", tail_scope="other_system")
        with self.assertRaises(ValueError):
            self.check([self.prefix, "采取防火保护措施", self.tail], "compatible")
        with self.assertRaises(ValueError):
            self.check([self.prefix, self.tail, self.tail], "compatible",
                       positions=[[1, 5], [1, 4], [1, 4]])

    def test_remote_column_and_ambiguous_lines(self):
        cases = ([[1, 10], [30, 5], [1, 0]], [[1, 10], [8, 10], [1, 0]],
                 [[1, 10], [8, 0], [1, 0]], [[1, 20], [10, 10], [10, 9]])
        for positions in cases:
            with self.subTest(positions=positions), self.assertRaises(ValueError):
                if positions == cases[-1]:
                    notes = [self.prefix, self.tail, "采取防火保护措施"]
                else:
                    notes = [self.prefix, "采取防火保护措施", self.tail]
                self.check(notes, "compatible", positions=positions)

    def test_unassigned_universal_and_method_synonyms(self):
        self.blocked(("所有电气管线均需设置在桥架上", "所有电气管线均需置于梁下",
                      "所有管线均经桥架", "各类配线全部放在夹层", "管道均设于天棚下",
                      "所有金属管道、金属构件应与LEB可靠连接。所有线管均置于梁下"))

    def test_wrapped_material_needs_both_parts(self):
        header = "楼板内暗埋导管"
        tail = "直径不超过楼板厚度的1/3，管道重叠不超过两层。"
        self.blocked((header, header+"。说明要求严格执行。"))
        for reverse in (False, True):
            self.check([self.prefix, self.tail+header, tail], "compatible", reverse=reverse)

    def test_unassigned_split_directive(self):
        for notes in (["所有电气管线", "均需设置在桥架上"], ["所有管线", "均经桥架"]):
            with self.assertRaises(ValueError):
                self.check(notes, None)

    def test_other_row_must_exclude_neighbour(self):
        from types import SimpleNamespace
        data = [dict(drawing_id="diagram", value=v, p=[x, y])
                for v, x, y in (("WL1", 1, 40), ("WL2", 1, 30), ("WL5", 1, 10),
                                ("CC", 2, 10), ("卫生间电源", 3, 11))]
        texts = SimpleNamespace(values=dict(enumerate(data)), get=lambda ref: data[ref[1]])
        rows = [dict(circuit="WL1", observations=dict(circuit=data[0]))]
        item = dict(source=["diagram", 3], circuit=["diagram", 2], purpose=["diagram", 4])
        lc.check_other_row(item, texts, rows, texts.values.values())
        for y in (20, 21):
            data[4]["p"][1] = y
            with self.subTest(y=y), self.assertRaises(ValueError):
                lc.check_other_row(item, texts, rows, texts.values.values())


class BearingTerminal(unittest.TestCase):
    """Synthetic floor, no project handles or budget expectations."""
    def setUp(self):
        import support_endpoint as ep
        self.ep = ep
        self.strip = [[0,0],[4,0],[4,2],[0,2]]
        self.polygons = dict(beam=dict(kind="downstand",vertices=self.strip),
                             deck=dict(kind="slab",vertices=[[-5,-5],[6,-5],[6,9],[-5,9]]))
        self.face = [["beam",2]]
        a = dict(segment=0, start=[1,1,0], end=[1,2,0], left=[], right=self.face,
                 top_mm="3890", slabs=["deck"], support=["beam"], length_mm="1", issues=[])
        b = dict(a, start=a["end"], end=[1,8,0], left=self.face, right=[], support=[], length_mm="6")
        self.path = dict(sections=[a,b], events=[], issues=["support_endpoint"], cumulative_mm=None)
        self.a, self.b = a,b

    def check(self, end="start"):
        strip = self.ep.continuous_area(self.polygons,"deck","beam")
        return self.ep.crossing(self.path,end,"beam","deck",Decimal(3890),strip)

    def test_one_face_only(self):
        self.assertEqual(self.check(),(2,[1,2,0]))

    def test_reverse_terminal(self):
        self.path["sections"].reverse()
        for r in self.path["sections"]:
            r.update(start=r["end"],end=r["start"],left=r["right"],right=r["left"])
        self.assertEqual(self.check("end"),(2,[1,2,0]))

    def test_opposite_face(self):
        self.face[0][1] = 0
        self.a["end"] = self.b["start"] = [1,0,0]
        self.b["end"] = [1,-3,0]
        self.assertEqual(self.check(),(0,[1,0,0]))

    def test_all_in_strip(self):
        self.path["sections"].pop()
        self.assertRaises(ValueError,self.check)

    def test_extra_face(self):
        self.face.append(["beam",0])
        self.assertRaises(ValueError,self.check)

    def test_ambiguous_tangent(self):
        self.a["start"] = [1,0,0]
        self.assertRaises(ValueError,self.check)

    def test_unknown_terminal_level(self):
        self.path["issues"].append("missing_top")
        self.assertRaises(ValueError,self.check)

    def test_support_does_not_erase_step(self):
        for step in (-50,250,-350,350):
            self.b["top_mm"] = str(3890+step)
            with self.subTest(step=step), self.assertRaises(ValueError):
                self.check()

    def test_same_value_different_zone(self):
        self.b["slabs"] = ["other"]
        self.assertRaises(ValueError,self.check)

    def test_upstand_or_unknown(self):
        self.polygons["beam"]["kind"] = "unknown"
        self.assertRaises(ValueError,self.check)

    def test_untouched_face_inset(self):
        self.polygons["wet"] = dict(kind="slab",vertices=[[2,-1],[3,-1],[3,0],[2,0]])
        self.assertRaises(ValueError,self.check)

    def test_hidden_local_change_inside_strip(self):
        self.polygons["hole"] = dict(kind="void",vertices=[[1,1],[2,1],[2,1.5],[1,1.5]])
        self.assertRaises(ValueError,self.check)

    def test_unvisited_side_competing_support(self):
        for kind in ("unknown","downstand","interface"):
            self.polygons["other"] = dict(kind=kind,vertices=[[2,-1],[3,-1],[3,1],[2,1]])
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                self.check()

    def test_missing_far_slab(self):
        self.polygons["deck"]["vertices"] = [[-5,0],[6,0],[6,9],[-5,9]]
        self.assertRaises(ValueError,self.check)

    def test_same_net_is_not_same_traversal(self):
        self.path["events"] = [crossing(3890,3540,1),crossing(3540,3890,2)]
        self.assertRaises(ValueError,self.check)
        other = path(*self.path["events"])
        pairs,rise = lc.correspond(other,deepcopy(other))
        self.assertEqual((len(pairs),rise),(2,700))
        self.assertRaises(ValueError,lc.correspond,other,path())

    def test_level_specific_title(self):
        self.assertTrue(self.ep.covers("三~五层梁平法施工图","4"))
        self.assertTrue(self.ep.covers("12层梁平法施工图","12"))
        for title in ("2层梁平法施工图","13～16层梁平法施工图","4层板配筋图","未确认"):
            self.assertFalse(self.ep.covers(title,"4"))

    def test_already_measured(self):
        for kind in lc.EVENTS:
            inventory = dict.fromkeys(lc.EVENTS,"not_included")
            inventory[kind] = "included"
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                lc.empty_inventory(inventory)


class MultipleReviews(unittest.TestCase):
    def setUp(self):
        import hashlib
        import json
        from unittest.mock import patch
        self.data = {}
        self.rows = []
        self.ids = []
        self.seen = []
        for name in ("east","south","west"):
            data = json.dumps(dict(branch=dict(route=name))).encode()
            h = hashlib.sha256(data).hexdigest()
            self.data[h] = data
            self.ids.append(h)

        def read(p):
            if p.stem not in self.data:
                raise FileNotFoundError()
            return self.data[p.stem]

        def admit(review, digest, view, inputs, rows):
            name = review["branch"]["route"]
            self.seen.append(name)
            if name == inputs.get("fail"):
                raise ValueError("synthetic conflicting instruction")
            complete = name != inputs.get("partial")
            rows.append(dict(classification="complete" if complete else "partial",
                             control=dict(identity=dict(review=digest),selection=complete)))
        for k,fn in (("authority_bytes",read),("admit",admit)):
            mock = patch.object(lc,k,fn)
            mock.start()
            self.addCleanup(mock.stop)

    def apply(self, **inputs):
        return lc.apply(dict(lighting_control=self.ids),inputs,self.rows)

    def test_n_way_order(self):
        self.assertEqual(self.apply(),[])
        self.assertEqual(lc.selection(self.rows),sorted(self.ids))
        before = self.rows
        self.rows = []
        self.ids.reverse()
        self.apply()
        self.assertEqual(before,self.rows)

    def test_old_single_digest(self):
        self.ids = self.ids[1]
        self.apply()
        self.assertEqual(lc.selection(self.rows),self.ids)

    def test_repeat_review(self):
        self.ids.append(self.ids[0])
        self.assertRaises(ValueError,self.apply)
        self.assertFalse(self.seen)

    def test_distinct_reviews_one_route(self):
        import hashlib
        data = self.data[self.ids[0]] + b" "
        h = hashlib.sha256(data).hexdigest()
        self.data[h] = data
        self.ids.append(h)
        self.assertRaises(ValueError,self.apply)

    def test_missing_review(self):
        del self.data[self.ids[1]]
        self.assertEqual(self.apply(),self.ids[1:2])
        self.assertEqual(len(lc.selection(self.rows)),2)

    def test_conflicting_member(self):
        self.assertEqual(self.apply(fail="south"),self.ids[1:2])
        self.assertEqual(lc.selection(self.rows),sorted(self.ids[::2]))

    def test_unresolved_member(self):
        self.assertEqual(self.apply(partial="east"),self.ids[:1])
        self.assertEqual(lc.selection(self.rows),sorted(self.ids[1:]))

    def test_change_digest(self):
        self.data[self.ids[0]] = self.data[self.ids[2]]
        self.assertEqual(self.apply(),self.ids[:1])
        self.assertEqual(len(self.rows),2)


class StructureWitness(unittest.TestCase):
    def setUp(self):
        import support_endpoint as ep
        self.ep = ep
        self.frame = dict(t="INSERT",block="*MODEL_SPACE",layer="title",name="f",p=[500,200])
        self.lower = dict(self.frame,p=[500,-200])
        self.outer = dict(self.frame,layer="plan",name="storey",p=[0,0])
        self.another = dict(self.outer,p=[0,400])
        self.rows = [self.frame,self.lower,self.outer,self.another]
        self.vertices = [[0,0],[120,0],[120,10],[0,10]]
        self.label = dict(value="10x20",p=[60,-8])
        self.plan = {"A":dict(t="TEXT",fields=[[5,"A"],[10,"60"],[20,"-8"]])}

    def row(self, instance):
        self.ep.frame_row(self.rows,self.frame,instance,dict(p=[0,0]),self.vertices)

    def size(self):
        self.ep.section_position(self.plan,"A",self.label,self.vertices)

    def test_correct_drawing_and_section(self):
        self.row(self.outer)
        self.size()

    def test_same_definition_different_sheet(self):
        self.assertRaises(ValueError,self.row,self.another)

    def test_two_possible_insertions(self):
        self.another["p"] = [1,1]
        self.assertRaises(ValueError,self.row,self.outer)

    def test_same_value_wrong_label(self):
        self.label["p"][0] += 5
        self.assertRaises(ValueError,self.size)

    def test_both_labels_remote_from_span(self):
        self.label["p"][0] = 150
        self.plan["A"]["fields"][1][1] = "150"
        self.assertRaises(ValueError,self.size)

    def test_width_mismatch(self):
        self.label["value"] = "20x30"
        self.assertRaises(ValueError,self.size)

    def test_local_override(self):
        self.label.update(block="B",t="TEXT")
        outer = dict(name="plan",p=[0,400])
        inner = dict(name="B",p=[10,10])
        def check(**kw):
            self.ep.check_annotations([self.label,dict(self.label,**kw)],outer,inner,self.label,self.vertices)
        check(value="(Hs+0.200)",p=[10,140])
        for value in ("(Hs+0.200)", "本梁顶标高调整，管道须改道", "另见详图"):
            for block,p in (("B",[60,-5]),("plan",[70,5]),("*MODEL_SPACE",[70,405])):
                with self.subTest(value=value,block=block), self.assertRaises(ValueError):
                    check(value=value,block=block,p=p)


class BeamLevel(unittest.TestCase):
    def setUp(self):
        import support_endpoint as ep
        self.ep = ep
        self.frame = dict(h="F", owner="M", p=[300, 300])
        self.beam = dict(title="九层梁平法施工图", drawing="B", frame="F", path=["P","Q"])
        self.pin = dict(self.beam, convention="structural_floor_surface", table="T",
                        storey="N", surface="H", slab_level="9")
        self.note = "2号楼 ±0.000标高对应绝对标高：123.000"
        layout = {"f":("主楼层号",0,0), "z":("标高（m）",20,0), "s":("结构板面",21,3),
                  "h":("层高（m）",40,0), "datum":(self.note,5,-15), "D":("8",5,30),
                  "L":("22.500",24,20), "H":("25.500",24,40), "N":("9",5,50),
                  "U":("28.500",24,60), "J":("10",5,70)}
        self.cells = {k:dict(h=k if k.isupper() else "header_"+k, block="levels", owner="X",
                             t="TEXT", p=[x,y], value=value,
                             on=True, plot=True, hidden=False) for k,(value,x,y) in layout.items()}
        self.table = dict(t="INSERT",block="*MODEL_SPACE",owner="M",name="levels",h="T",
                          p=[100,100],on=True,plot=True,hidden=False)
        self.rows = [self.table,*self.cells.values()]
        cells = [dict(raw=self.cells[k]["value"],xy_in_owner=self.cells[k]["p"][:],
                      owner_definition="levels") for k in ("D","L","H")]
        self.datum = dict(structure_scope=dict(floor="8",slab_level="9"),floor_table=dict(text=self.note),
                          floor_evidence=dict(structural_table_cells=cells))

    def verify(self, title=None):
        if title:
            self.beam["title"] = self.pin["title"] = title+"梁平法施工图"
        self.ep.beam_level(self.rows,self.frame,0,self.beam,self.datum,self.pin)

    def test_only_target_surface(self):
        self.verify()

    def test_dwelling_only_with_same_section(self):
        for title in ("八层","七~八层"):
            self.assertRaises(ValueError,self.verify,title)

    def test_both_levels(self):
        self.verify("8～10层")

    def test_neither_level(self):
        self.assertRaises(ValueError,self.verify,"6~7层")

    def test_first_and_last_level(self):
        for title in ("9~12层","六~九层"):
            self.verify(title)

    def test_special_or_unqualified_plan(self):
        for title in ("屋面","构架层","夹层","标准层","九层局部"):
            self.assertRaises(ValueError,self.verify,title)

    def test_unknown_convention(self):
        self.pin["convention"] = "dwelling_ceiling"
        self.assertRaises(ValueError,self.verify)
        self.pin = None
        self.assertRaises(ValueError,self.verify)

    def test_reused_title_or_plan(self):
        for field,value in (("frame","G"),("drawing","C"),("path",["A","Q"])):
            with self.subTest(field=field):
                old = self.beam[field]
                self.beam[field] = value
                self.assertRaises(ValueError,self.verify)
                self.beam[field] = old

    def test_wrong_table_row(self):
        self.table["p"][1] = -120
        self.assertRaises(ValueError,self.verify)

    def test_two_inserts(self):
        self.rows.append(dict(self.table,h="duplicate"))
        self.assertRaises(ValueError,self.verify)

    def test_foreign_surface_or_level(self):
        for field,value in (("surface","U"),("storey","D"),("slab_level","8"),("table","other")):
            old = self.pin[field]
            self.pin[field] = value
            self.assertRaises(ValueError,self.verify)
            self.pin[field] = old

    def test_wrong_same_span_top(self):
        self.cells["H"]["value"] = "25.550"
        self.assertRaises(ValueError,self.verify)

    def test_inconsistent_structural_zero(self):
        self.cells["datum"]["value"] = self.note.replace("123","122")
        self.assertRaises(ValueError,self.verify)

    def test_wrong_header_unit(self):
        self.cells["z"]["value"] = "标高（mm）"
        self.assertRaises(ValueError,self.verify)

    def test_wrong_owner_or_hidden(self):
        self.cells["N"]["owner"] = "another"
        self.assertRaises(ValueError,self.verify)
        self.cells["N"].update(owner="X",hidden=True)
        self.assertRaises(ValueError,self.verify)

    def test_slab_level_needs_actual_row(self):
        self.cells["N"]["value"] = "10"
        self.assertRaises(ValueError,self.verify)

    def test_same_value_outside_cell(self):
        self.cells["H"]["p"][0] += 1
        self.assertRaises(ValueError,self.verify)

    def test_other_intervening_surface(self):
        self.rows.append(dict(self.cells["H"], h="other", p=[24,42],value="25.600"))
        self.assertRaises(ValueError,self.verify)

    def test_target_on_wrong_side(self):
        self.cells["N"]["p"][1] = 32
        self.assertRaises(ValueError,self.verify)

    def test_ambiguous_target(self):
        self.rows.append(dict(self.cells["N"], h="other", p=[5,51]))
        self.assertRaises(ValueError,self.verify)

    def test_real_upper_storey_titles(self):
        self.verify("七~十层")
        for first,last,title in ((11,15,"十一~十五"),(16,19,"十六~十九"),(20,23,"二十~二十三"),
                                 (24,27,"二十四~二十七"),(28,29,"二十八~二十九")):
            for level in (first-1,first,last,last+1):
                self.assertEqual(self.ep.covers(title+"层梁平法施工图",str(level)), first <= level <= last)
        for title in ("零十","十零","零八","十十","二十十","二八","十~七"):
            self.assertFalse(self.ep.covers(title+"层梁平法施工图","8"))

    def test_conflicting_datum_or_unit(self):
        for code, value in (("datum",self.note.replace("123","124")), ("z","标高（mm）"),
                            ("s","建筑完成面"), ("U","29.500")):
            self.rows.append(dict(self.cells[code],h="extra",value=value))
            self.assertRaises(ValueError,self.verify)
            self.rows.pop()

    def test_separate_datum_conflict(self):
        self.rows.append(dict(self.cells["datum"], h="extra",p=[4,-10],value=self.note.replace("123","124")))
        self.assertRaises(ValueError,self.verify)

    def test_nonphysical_upper_boundary(self):
        for value in ("Infinity","NaN","2.9e1","28_500"):
            self.cells["U"]["value"] = value
            self.assertRaises(ValueError,self.verify)

    def test_empty_chart_owner(self):
        for item in self.cells.values():
            item["owner"] = ""
        self.assertRaises(ValueError,self.verify)

    def test_repeated_reference_identity(self):
        self.rows.append(dict(self.cells["N"],p=[5,10],value="7"))
        self.assertRaises(ValueError,self.verify)
        self.rows[-1] = dict(self.table,p=[100,400])
        self.assertRaises(ValueError,self.verify)

    def test_second_height_unit(self):
        self.rows.append(dict(self.cells["h"],h="extra",p=[41,0],value="层高（mm）"))
        self.assertRaises(ValueError,self.verify)

    def test_stacked_frame_boundary(self):
        frame = dict(t="INSERT",block="*MODEL_SPACE",name="frame",layer="title",p=[300,300])
        plan = dict(frame,name="plan",layer="other",p=[70,80])
        rows = [frame,dict(frame,p=[300,0]),plan]
        def check():
            self.ep.frame_row(rows,frame,plan,dict(p=[0,0]),[[0,0],[3,0],[3,4],[0,4]])
        check()
        for p in ([300,300],[300.000000000015,200],[300,200],[301,200],[300,0]):
            with self.subTest(p=p):
                rows.append(dict(frame,p=p))
                self.assertRaises(ValueError,check)
                rows.pop()

    def test_alias_of_linked_source(self):
        self.rows.append(dict(self.cells["N"],h="00n",p=[5,10],value="7"))
        self.assertRaises(ValueError,self.verify)


class ContainedLightingRun(unittest.TestCase):
    """No accepted conductor identity can be borrowed from the contained run."""

    def setUp(self):
        from control_overlap import CASES
        self.basis = dict(identity={"handle":"R"}, material=["wire","4",4],
                          interval=[0,1],scope="independent_entire_run", count="review")
        self.claims = {k:dict(retained=deepcopy(self.basis), changes=[],short_pipe=p,short_wire=w)
                       for k,(p,w) in CASES.items()}
        self.line = [[0,0,9],[290,0,9]]
        self.stub = [[29,0,9],[87,0,9]]

    def decide(self):
        from control_overlap import allocations
        return allocations(self.basis,self.claims)

    def test_distinct_bundle_not_counted(self):
        audit = self.decide()
        self.assertEqual(audit["scenarios"]["shared_pipe"]["short_wire"],"distinct")
        self.assertIsNone(audit["short_wire_m"])
        self.assertIsNone(audit["short_conduit_m"])
        self.assertIsNone(audit["long_conduit_m"])

    def test_duplicate_not_subtracted(self):
        self.assertEqual(self.decide()["scenarios"]["duplicate"]["retained"]["interval"], [0,1])

    def test_independent_pipe_not_automatically_included(self):
        audit = self.decide()
        self.assertEqual(audit["scenarios"]["independent"]["short_pipe"], "distinct")
        self.assertIsNone(audit["actual_purpose"])

    def test_missing_unassigned_hypothesis(self):
        del self.claims["unassigned"]
        self.assertRaises(ValueError,self.decide)

    def test_changed_count(self):
        self.claims["shared_pipe"]["retained"]["material"][-1] = 3
        self.assertRaises(ValueError,self.decide)

    def test_changed_wire_identity(self):
        self.claims["duplicate"]["retained"]["identity"]["handle"] = "other"
        self.assertRaises(ValueError,self.decide)

    def test_lost_interval(self):
        self.claims["symbol_link"]["retained"]["interval"] = [.01,1]
        self.assertRaises(ValueError,self.decide)

    def test_competing_tap(self):
        self.claims["unassigned"]["changes"] = ["additional conductor on main"]
        self.assertRaises(ValueError,self.decide)

    def test_subinterval_with_prefix(self):
        from control_overlap import interval
        self.assertEqual(interval(self.line,self.stub)["long"],["1/10","3/10"])

    def test_reversed_overlap(self):
        from control_overlap import interval
        self.assertEqual(interval(self.line[::-1],self.stub),
                         dict(long=["7/10","9/10"],short=["0","1"],same_direction=False))

    def test_adjusted_line_cannot_replace_native(self):
        from control_overlap import interval
        self.line[0][1] = 1
        self.assertRaises(ValueError,interval,self.line,self.stub)

    def test_partial_overlap(self):
        from control_overlap import interval
        self.stub[0][0] = -2
        self.assertRaises(ValueError,interval,self.line,self.stub)

    def test_different_z(self):
        from control_overlap import interval
        self.stub[1][2] = 0
        self.assertRaises(ValueError,interval,self.line,self.stub)


class SupportExit(unittest.TestCase):
    def setUp(self):
        import support_exit
        self.m = support_exit
        self.strip = [(1,7),(1,1),(5,1),(5,7)]
        self.wall = [(5,-4),(5,1),(1,1),(1,-4)]
        self.z = Decimal("4120")

    def path(self, goal=(5,-2), edge=1, reverse=False):
        a,b = (-2,5),goal
        first, last = [["down",0]],[["down",edge]]
        if reverse:
            a,b = b,a
            first,last = last,first
        common = dict(top_mm=str(self.z),slabs=["S"],segment=0,length_mm="1",issues=[])
        return dict(sections=[dict(common,start=a,support=[]),
                              dict(common,support=["down"],left=first,right=last),
                              dict(common,end=b,support=[])])

    def cut(self, path, reverse=False, cap=True):
        from fractions import Fraction
        strip = [tuple(map(Fraction,p)) for p in self.strip]
        return self.m.cut(path,strip,"down","S",self.z,"start" if reverse else "end",cap)

    def test_switch_at_wall(self):
        result,switch = self.cut(self.path())
        self.assertEqual([p["edge"] for p in result],[0,1])
        self.assertEqual(result[-1]["point_mm"],["2","1"])
        self.m.wall_tail(self.strip,1,self.wall,switch,(2,1))

    def test_reverse_switch_at_start(self):
        self.assertEqual(self.cut(self.path(reverse=True),True), self.cut(self.path()))

    def test_different_native_crossing(self):
        path = self.path((6,3),2)
        self.assertEqual(self.cut(path,cap=False)[0][-1]["edge"],2)
        self.assertRaises(ValueError,self.cut,path)

    def test_cap_is_not_native_event(self):
        self.assertRaises(ValueError,self.cut,self.path(),False,False)

    def test_tangent_corner(self):
        self.assertRaises(ValueError,self.cut,self.path((4,-3)))

    def test_exit_corner(self):
        self.assertRaises(ValueError,self.cut,self.path((5,1)))

    def test_on_cap(self):
        self.assertRaises(ValueError,self.cut,self.path((3,1)))

    def test_inside_endpoint(self):
        self.assertRaises(ValueError,self.cut,self.path((3,2)))

    def test_shifted_wall(self):
        self.wall[1] = (5,0)
        self.assertRaises(ValueError,self.m.wall_tail,self.strip,1,self.wall,(5,-2),(2,1))

    def test_unattached_switch(self):
        self.assertRaises(ValueError,self.m.wall_tail,self.strip,1,self.wall,(6,-2),(2,1))

    def test_beyond_wall_end(self):
        self.assertRaises(ValueError,self.m.wall_tail,self.strip,1,self.wall,(5,-5),(2,1))

    def test_third_intersection(self):
        p = self.path()
        p["sections"].append(p["sections"][2])
        self.assertRaises(ValueError,self.cut,p)

    def test_nonzero_exception(self):
        for delta in (-50,250,350):
            p = self.path()
            p["sections"][-1]["top_mm"] = str(self.z + delta)
            with self.subTest(delta=delta):
                self.assertRaises(ValueError,self.cut,p)

    def test_ambiguous_edge(self):
        p = self.path()
        p["sections"][1]["left"].append(["down",1])
        self.assertRaises(ValueError,self.cut,p)

    def test_mismatched_zone(self):
        p = self.path()
        p["sections"][2]["slabs"] = ["wet"]
        self.assertRaises(ValueError,self.cut,p)

    def test_wrong_bearing_top(self):
        p = self.path()
        p["sections"][1]["top_mm"] = "4119"
        self.assertRaises(ValueError,self.cut,p)

    def test_dxf_alias_reference_not_second_entity(self):
        raw = b"0\nLINE\n5\nA\n0\nSORTENTSTABLE\n5\nB\n5\nA\n"
        self.assertEqual(self.m.plan_members(raw,["A"])["A"]["t"],"LINE")

    def test_dxf_duplicate(self):
        self.assertRaises(ValueError,self.m.plan_members,b"0\nTEXT\n5\nA\n0\nLINE\n5\nA\n",["A"])


class WetEvidence(unittest.TestCase):
    """Synthetic registered drawing. Same leaf handles occur in two placements."""

    def setUp(self):
        from tempfile import TemporaryDirectory
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "native.json"
        self.ends = [[0, 0], [5, 0]]
        self.areas, self.proofs = [], []
        for k, x in (("A", 8), ("B", 12)):
            h, b = ["1", k, "F"], ["1", k, "D"]
            text = [dict(handle="E", path=["1", k, "E"], raw="wet", wcs=[x+1, 1])]
            self.areas.append(dict(hatch="F", hatch_path=h, boundary_handles=["D"], boundary_path=b,
                                   polygon_wcs=[[x, 0], [x+2, 0], [x+2, 2], [x, 2]], contains_texts=text))
            self.proofs.append(dict(hatch=h[:], boundary=b[:], room_text=deepcopy(text),
                                    switch_insert_distance_mm=x-5, line_intersection_mm=0))
        self.raw = dict(observed_wet_regions=deepcopy(self.areas), project="demo", floor="8",
                        source_dwg_hashes={"architectural-standard-plan": dict(observed_sha256="c"*64)},
                        registration_tests=dict(architecture=dict(source_instance_path=["1"],
                                                                  target_instance_path=["1", "C"])))
        arch = dict(source_path=["1"], target_path=["1","C"], matrix=[[1,0,0],[0,1,0],[0,0,1]])
        self.spatial = dict(bound_transforms=dict(architecture=arch), wet_regions=[],
                            source_dwg_hashes=deepcopy(self.raw["source_dwg_hashes"]),
                            observed_wet_regions_pending_full_survey=self.areas)
        self.pin()

    def pin(self):
        import hashlib
        import json
        data = json.dumps(self.raw).encode()
        self.file.write_bytes(data)
        self.spatial["source_spatial"] = dict(path=str(self.file), sha256=hashlib.sha256(data).hexdigest())

    def check(self):
        from control_overlap import exclude_wet
        cite = dict(path=["route",0,"architectural_wet_polygons"], expected=self.proofs)
        exclude_wet(self.spatial, self.ends, dict(evidence=[cite]))

    def reject(self):
        with self.assertRaises(ValueError):
            self.check()

    def test_shared_definition_and_reordered_records(self):
        self.check()
        self.areas.reverse()
        self.check()
        self.proofs.reverse()
        self.check()

    def test_separate_database_reuses_handles(self):
        self.check()
        self.raw["source_dwg_hashes"]["architectural-standard-plan"]["observed_sha256"] = "d"*64
        self.spatial["source_dwg_hashes"] = deepcopy(self.raw["source_dwg_hashes"])
        self.pin()
        self.check()

    def test_duplicate_cannot_hide_conflict(self):
        self.proofs[1]["line_intersection_mm"] = 1
        self.reject()
        self.areas.reverse()
        self.reject()
        self.areas[0] = deepcopy(self.areas[1])
        self.reject()

    def test_duplicate_even_without_conflict(self):
        self.areas[1] = deepcopy(self.areas[0])
        self.reject()

    def test_duplicate_citation(self):
        self.proofs[1] = deepcopy(self.proofs[0])
        self.reject()

    def test_matched_duplicates_in_all_lists(self):
        self.proofs[1] = deepcopy(self.proofs[0])
        self.areas[1] = deepcopy(self.areas[0])
        self.raw["observed_wet_regions"] = deepcopy(self.areas)
        self.pin()
        self.reject()

    def test_native_duplicate(self):
        self.raw["observed_wet_regions"][1] = deepcopy(self.areas[0])
        self.pin()
        self.reject()

    def test_omitted_from_both(self):
        self.areas.pop()
        self.proofs.pop()
        self.reject()

    def test_alias_across_all_lists(self):
        for item, keys in ((self.areas[1], ("hatch_path","boundary_path")),
                           (self.proofs[1], ("hatch","boundary"))):
            for key in keys:
                item[key][1] = "00a"
        self.raw["observed_wet_regions"] = deepcopy(self.areas)
        self.pin()
        self.reject()

    def test_boundary_used_twice(self):
        self.areas[1]["boundary_path"] = self.proofs[1]["boundary"] = self.areas[0]["boundary_path"]
        self.raw["observed_wet_regions"] = deepcopy(self.areas)
        self.pin()
        self.reject()

    def test_different_boundary_instance(self):
        self.proofs[0]["boundary"][1] = "C"
        self.reject()

    def test_mismatched_leaf_fields(self):
        for name,val in [("hatch","C"), ("boundary_handles",["E"]), ("boundary_handles",["D","D"])]:
            with self.subTest(name=name):
                self.areas[0] = dict(self.raw["observed_wet_regions"][0], **{name:val})
                self.reject()

    def test_geometry_moved_off_route(self):
        self.ends[1][0] = 9
        self.reject()
        self.areas[0]["polygon_wcs"] = self.areas[1]["polygon_wcs"]
        self.reject()

    def test_geometry_changed_away_from_route(self):
        self.areas[1]["polygon_wcs"][1][0] += 1
        self.reject()

    def test_wrong_room_citation(self):
        self.proofs[0]["room_text"] = self.proofs[1]["room_text"]
        self.reject()

    def test_changed_native_file(self):
        self.file.write_bytes(b"{}")
        self.reject()

    def test_wrong_architecture_database(self):
        self.spatial["source_dwg_hashes"]["architectural-standard-plan"]["observed_sha256"] = "d"*64
        self.reject()

    def test_foreign_registration_instance(self):
        self.spatial["bound_transforms"]["architecture"]["target_path"][0] = "2"
        self.reject()

    def test_boolean_observation(self):
        self.proofs[0]["line_intersection_mm"] = False
        self.reject()

    def test_second_unmatched_survey(self):
        self.spatial["wet_regions"] = [dict(self.areas[0], polygon_wcs=[[1,-1],[1,1],[2,0]])]
        self.reject()

    def test_wrong_root_with_matching_lists(self):
        for key in ("hatch_path","boundary_path"):
            self.areas[1][key][0] = "5"
        for key in ("hatch","boundary"):
            self.proofs[1][key][0] = "5"
        self.raw["observed_wet_regions"] = deepcopy(self.areas)
        self.pin()
        self.reject()

    def test_missing_capture_pin(self):
        self.spatial.pop("source_spatial")
        self.reject()

    def test_nonfinite_observation(self):
        self.proofs[0]["switch_insert_distance_mm"] = float("inf")
        self.reject()

    def test_prevent_repeated_parent_path(self):
        self.areas[1]["boundary_path"] = self.proofs[1]["boundary"] = ["1","1","D"]
        self.areas[1]["hatch_path"] = self.proofs[1]["hatch"] = ["1","1","F"]
        self.raw["observed_wet_regions"] = deepcopy(self.areas)
        self.pin()
        self.reject()

    def check_subject(self, *, wrong=None):
        import hashlib
        import json
        from control_overlap import exclude_wet
        def pin(name, obj):
            path = self.file.parent / name
            data = json.dumps(obj).encode()
            path.write_bytes(data)
            return dict(path=str(path), sha256=hashlib.sha256(data).hexdigest())
        identity = dict(handle="AA", parent_path=["1"])
        row = dict(identity=identity, endpoints=dict(zip(("start","end"), (dict(wcs=p) for p in self.ends))),
                   vertical_sources=dict(device=dict(handle="BB"), end="end"))
        claims = deepcopy(self.proofs[::-1])
        target = dict(scope="BB", source=["survey", claims])
        item = dict(identity=identity, switch="BB", segment_end="end", values=[target])
        route = dict(route="AA", electrical_WCS=self.ends, architectural_wet_polygons=self.proofs)
        doc = dict(coordinate_unit="mm", snapshots=self.spatial["source_dwg_hashes"],
                   transforms=self.spatial["bound_transforms"], routes=[route])
        if wrong == "side":
            item["identity"] = dict(identity, parent_path=["2"])
        if wrong == "route":
            route["route"] = "AB"
        if wrong == "order":
            route["electrical_WCS"] = self.ends[::-1]
        if wrong == "device":
            item["switch"] = target["scope"] = "BA"
        if wrong == "end":
            item["segment_end"] = "start"
        if wrong == "survey":
            doc["snapshots"] = {}
        if wrong == "disagree":
            claims[0]["line_intersection_mm"] = 2
        if wrong == "duplicate":
            claims[0] = claims[1]
        pins = [pin("side", [item]), pin("survey", doc)]
        project = dict(sources=dict(parameters=pin("params", dict(evidence_files=pins))))
        fact = dict(evidence=[dict(sha256=pins[1]["sha256"], path=["routes",0,"architectural_wet_polygons"],
                                  expected=self.proofs),
                              dict(sha256=pins[0]["sha256"], path=[0,"values",0], expected=target)])
        exclude_wet(self.spatial, self.ends, fact, subject=(self.file.parent,project,row))

    def test_companion_order_independent(self):
        self.check_subject()

    def test_foreign_parent_despite_valid_citation(self):
        for field in ("side", "route", "order", "device", "end", "survey"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check_subject(wrong=field)

    def test_conflicting_companion(self):
        for field in ("disagree", "duplicate"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.check_subject(wrong=field)

    def test_structural_duplicates_in_query(self):
        from support_exit import plan_members
        for h in ("A", "00a"):
            with self.subTest(h=h), self.assertRaises(ValueError):
                plan_members(b"0\nLINE\n5\nA\n", ["A", h])

    def test_structural_alias_declarations(self):
        from support_exit import plan_members
        data = b"0\nLINE\n5\nA\n0\nSORTENTSTABLE\n5\nB\n5\nA\n"
        self.assertEqual(set(plan_members(data, ["A"])), {"A"})
        with self.assertRaises(ValueError):
            plan_members(data+b"0\nLINE\n5\n00a\n", ["A"])



class ExplicitWireCount(unittest.TestCase):
    def example(self, n=2, raw=4):
        route = dict(handle="AF", owner="1", snapshot="drawing")
        back = [dict(code=1000,v="KeyOwnWireId"),dict(code=1005,v="175")]
        marker = dict(h="BB",t="INSERT",owner="1",hidden=False,p=[5,0,0],
                      at=[dict(owner="BB",h="BC",k="N",v=str(n))],xd=dict(KeyOwnWireId=back))
        mark = dict(marker="BB",attrib="BC",value=n,target=route,interval=[0,1],raw=str(n),
                    backlink=[[1001,"KeyOwnWireId"],[1000,"KeyOwnWireId"],[1005,"AF"]])
        proof = dict(preferred=n,raw=raw,observed=[n],alternative=raw,basis="native_bound_annotation",
                     marks=[dict(marker="BB",attrib="BC",value=n,target="AF",owner="BB",raw_binding=back)])
        mat = dict(wire_type="BV",wire_size=f"{raw}x2.5")
        line = dict(h="AF",owner="1",v=[[0,0,0],[10,0,0]],hidden=False,
                    xd={k:[dict(v=v,code=1000)] for k,v in zip(("ltype","lnoar"),mat.values())})
        decision = dict(identity=route,scope="full AF",count=n,native=line["xd"],mark=[mark],evidence=proof,production=None)
        row = dict(identity=route,visible_marks=[mark],count_evidence=proof,model="BV",section_mm2="2.5",
                   native_material=mat,system_fields=dict(model=dict(value="BV"),section_mm2=dict(value="2.5")))
        return row,line,dict(device_instances=[marker],snapshot="drawing"),deepcopy(decision)

    def run_count(self,*args):
        from explicit_count import drawing_count
        return drawing_count(*args)

    def test_explicit_over_background(self):
        self.assertEqual(self.run_count(*self.example()),2)

    def test_inverse_review(self):
        self.assertEqual(self.run_count(*self.example(4,2)),4)

    def test_explicit_interval(self):
        for interval in ([0,.5],[0,True],[1,0]):
            a,b,c,d = self.example()
            d["mark"][0]["interval"]=a["visible_marks"][0]["interval"]=interval
            with self.assertRaises(ValueError):
                self.run_count(a,b,c,d)

    def test_ambiguous_visible(self):
        a,b,c,d = self.example()
        a["visible_marks"].append(dict(a["visible_marks"][0],value=4))
        d["mark"]=a["visible_marks"]
        with self.assertRaises(ValueError):
            self.run_count(a,b,c,d)

    def test_annotation_source(self):
        for change in (dict(hidden=True),dict(owner="AF"),dict(p=[5,2,0]),dict(p=[11,0,0]),
                       dict(at=[dict(owner="BB",h="BF",k="N",v="2")]),dict(xd=dict(KeyOwnWireId=[]))):
            a,b,c,d=self.example()
            c["device_instances"][0].update(change)
            with self.assertRaises(ValueError):
                self.run_count(a,b,c,d)

    def test_wrong_backlink_even_resealed(self):
        a,b,c,d=self.example()
        c["device_instances"][0]["xd"]["KeyOwnWireId"][1]["v"]="176"
        d["evidence"]=deepcopy(a["count_evidence"])
        with self.assertRaises(ValueError):
            self.run_count(a,b,c,d)

    def test_competing_material(self):
        for key in ("model","section_mm2"):
            a,b,c,d=self.example()
            a["system_fields"][key]["value"]="other"
            with self.assertRaises(ValueError):
                self.run_count(a,b,c,d)

    def test_foreign_decision(self):
        for change in (dict(scope="full AC"),dict(production=True),dict(count=3),dict(identity={})):
            a,b,c,d=self.example()
            d.update(change)
            with self.assertRaises(ValueError):
                self.run_count(a,b,c,d)

    def test_rebound_adjacent_route(self):
        a,b,c,d = self.example()
        b["h"] = "B0"
        with self.assertRaises(ValueError):
            self.run_count(a,b,c,d)

    def test_native_size_remains_independent(self):
        a,b,c,d = self.example()
        b["xd"]["lnoar"][0]["v"]="4x4"
        d["native"]=deepcopy(b["xd"])
        with self.assertRaises(ValueError):
            self.run_count(a,b,c,d)

    def test_hidden_attribute_or_extra_peer(self):
        for change in (dict(owner="BC"),dict(k="M"),dict(v="4")):
            a,b,c,d=self.example()
            c["device_instances"][0]["at"][0].update(change)
            with self.assertRaises(ValueError):
                self.run_count(a,b,c,d)

    def test_wrong_snapshot(self):
        a,b,c,d = self.example()
        c["snapshot"]="new"
        with self.assertRaises(ValueError):
            self.run_count(a,b,c,d)


class ExplicitScope(unittest.TestCase):
    def check(self, **changes):
        import json, hashlib
        from unittest.mock import patch
        import explicit_count as ec
        text = b"independent test approval"
        text_id = hashlib.sha256(text).hexdigest()
        def data(d):
            return json.dumps(d,sort_keys=True).encode()
        def pin(k,v):
            return dict(path=k,sha256=hashlib.sha256(v).hexdigest())
        claim = data(dict(text_sha256=text_id))
        spec = dict(references={},wet=[],proof={},decision=pin("decision",claim),
                    text=pin("text",text),interval=[0,1],contrary=[],parallel=[],splits=[])
        branch = dict(route="run")
        review = dict(manifest="project",branch=branch,explicit=spec)
        signed = dict(manifest="project",branch=branch,decision=spec["decision"]["sha256"],
                      text=text_id,coverage="entire_same_body_ordinary_finish_single_run",exceptions=[])
        spec.update(changes.get("spec",{}))
        raw = data(review)
        digest = hashlib.sha256(raw).hexdigest()
        signed.update(review=digest)
        signed.update(changes.get("signed",{}))
        def registry(p):
            return data(signed) if p.name.startswith("explicit-") else raw
        with patch.object(ec,"authority_bytes",side_effect=registry), patch.object(Path,"read_bytes",
                autospec=True,side_effect=lambda p: {"decision":claim,"text":text}[p.name]):
            return ec.authority(Path(),review,digest)

    def test_authorized_full_interval(self):
        self.assertIn("text_sha256", self.check())

    def test_competing_uses_and_scope(self):
        for change in (dict(parallel=["control"]),dict(splits=[.8]),dict(interval=[.1,1]),
                       dict(interval=[False,True]),dict(contrary=["WC only"]),dict(extra=True)):
            with self.assertRaises(ValueError):
                self.check(spec=change)

    def test_independent_source(self):
        for change in (dict(branch={"route":"adjacent"}),dict(review="stale"),dict(manifest="other"),
                       dict(text="wrong"),dict(decision="other"),dict(exceptions=["other wire"])):
            with self.assertRaises(ValueError):
                self.check(signed=change)


class ExplicitBearing(unittest.TestCase):
    def near(self, x=-0.000003,y=1, reverse=False, original=None):
        from explicit_count import near_face
        strip = [[0,0],[0,2],[1,2],[1,0]]
        native = original or [[-2,1],[-1,1]]
        selected = [[-2,1],[x,y]]
        return Decimal(near_face(strip,native,selected[::-1] if reverse else selected,int(not reverse)))

    def test_no_snap_in_either_direction(self):
        self.assertGreater(self.near(),0)
        self.assertEqual(self.near(),self.near(reverse=True))

    def test_face_corner_tangent_and_crossing(self):
        for point in ((0,0),(0,1),(0,2),(-.000001,3),(.000001,1),(2,1),(-1,1)):
            with self.assertRaises(ValueError):
                self.near(*point)

    def test_native_crossing_or_contact(self):
        for end in ([0,0],[0,1],[1,1]):
            with self.assertRaises(ValueError):
                self.near(original=[[-1,1],end])

    def section(self, competitor):
        from explicit_count import section_coverage, ring
        strip = ring([[0,0],[0,2],[1,2],[1,0]])
        body = ring([[-2,-2],[-2,3],[3,3],[3,-2]])
        zones = {"common":dict(kind="slab")}
        polys = {"common":body}
        if competitor:
            zones["other"] = dict(kind=competitor)
            polys["other"] = ring([[.3,0],[.3,2],[.4,2],[.4,0]])
        section_coverage(strip,[-.000001,1],(zones,polys,body),"common")

    def test_both_faces_and_between(self):
        self.section(None)
        for kind in ("slab","downstand","void"):
            with self.assertRaises(ValueError):
                self.section(kind)

    def test_changed_levels_and_incomplete_projection(self):
        from explicit_count import ordinary
        part = dict(issues=[],support=[],slabs=["zone"],u=["0","1"],top_mm="5200")
        p = dict(sections=[part],issues=[],events=[],contacts=[])
        ordinary([p,p],"zone",Decimal(5200))
        for change in (dict(issues=["outside_window"]),dict(issues=["outside_body"]),
                       dict(events=[{"absolute_mm":"50"}]),dict(contacts=["edge"]),
                       dict(sections=[dict(part,u=["0","0.9"])]),
                       dict(sections=[dict(part,top_mm="5150")])):
            with self.assertRaises(ValueError):
                ordinary([p,dict(p,**change)],"zone",Decimal(5200))

    def test_decimal_face_not_displaced_by_float(self):
        from explicit_count import checked_clearance
        from fractions import Fraction as F
        from unittest.mock import patch
        precise = [[F(x),F(y)] for x,y in (("9100.1",0),("9100.1",10),("9101.1",10),("9101.1",0))]
        with patch("explicit_count.section_coverage"), self.assertRaises(ValueError):
            checked_clearance([list(map(float,p)) for p in precise],precise,[F("-9100.1"),0],
                              [[-2,5],[-1,5]],[[-2,5],[0,5]],1,None,"ordinary")


class WholeCapture(unittest.TestCase):
    def replay(self, vertices, owner="1", extra=False):
        from explicit_count import clear_paths
        _,line,survey,_ = ExplicitWireCount().example()
        peer = dict(h="CA",owner=owner,t="LINE",v=vertices)
        survey.update(window=[0,-1,3,1],all_wire_edges=[line,peer])
        if extra:
            survey["device_instances"].append(dict(survey["device_instances"][0],h="CC"))
        clear_paths(survey,line,[[0,0,0],[10,-1,0]])

    def test_overlap_outside_old_locator(self):
        with self.assertRaises(ValueError):
            self.replay([[4,0,0],[8,0,0]])

    def test_native_and_changed_taps(self):
        for y in (0,-.5,1e-8):
            with self.assertRaises(ValueError):
                self.replay([[5,y,0],[5,2 if y>=0 else -2,0]])

    def test_other_owner_and_disjoint(self):
        self.replay([[4,0,0],[8,0,0]],owner="2")
        self.replay([[4,1,0],[8,1,0]])

    def test_second_source_binding(self):
        with self.assertRaises(ValueError):
            self.replay([[4,1,0],[8,1,0]],extra=True)


class SwitchMountSource(unittest.TestCase):
    def source(self, **changes):
        from explicit_count import installation
        from unittest.mock import patch
        cell = dict(h="7",text="底边距地1.1m安装",y=2)
        row = dict(header=dict(text="安装方式及安装高度"),cells=[[]]*5+[[cell]],
                   symbol_inserts=[dict(definition_name="legend$0$K",p=[1,3])],lower=dict(y=1),upper=dict(y=4))
        volume = dict(sha_before="electrical",sha_after="electrical",legend=[row])
        volume.update(changes)
        mount = [dict(sha256="sha",path=["building","legend",0,"cells",5,0,k],expected=cell[k])
                 for k in ("text","h")]
        params = dict(evidence_files=[dict(path="volume",sha256="sha")])
        survey = dict(snapshot="electrical",geometry_definitions={"s":dict(members=[
            dict(t="INSERT",name="plan$0$K",hidden=False)])})
        with patch("explicit_count.load",side_effect=[params,{"building":volume}]):
            return installation(Path(),dict(sources=dict(parameters=dict(path="params"))),
                                survey,dict(name="s"),dict(mount=mount))

    def test_legend_volume_bound_by_drawing(self):
        self.assertEqual(self.source(),1100)

    def test_other_legend_same_row(self):
        with self.assertRaises(ValueError):
            self.source(sha_before="other",sha_after="other")
