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
