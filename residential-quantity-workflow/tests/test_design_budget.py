"""Independent quantity and non-additivity examples for the design-only report."""
import sys
import unittest
from copy import deepcopy
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from design_budget import aggregate, classify, conduit_options, contract_items, select_vertical


def sample(handle, count, basis, length, parent=()):
    return dict(identity=dict(project_id="P", drawing_id="D", snapshot="S", parent_path=list(parent),
                              space="M", owner="O", handle=handle),
                classification="complete", layer="lighting", in_window=True, in_body=True,
                full_body=True, inputs_compatible=True, vertical_choice=None, model="Copper",
                section_mm2="4", count=count, count_basis=basis, path_m=length,
                wire_m=str(Decimal(length)*count), wire_hypothesis=None, conduits=[])


class BudgetCases(unittest.TestCase):
    def test_count_subtotals_and_duplicate_observations(self):
        a = sample("A", 2, "direct", "1.23456789")
        b = sample("B", 3, "conditional", "2")
        view = aggregate([a, b, deepcopy(a)])
        total = view["wire_materials"][0]
        self.assertEqual(Decimal(total["direct_m"]), Decimal("2.46913578"))
        self.assertEqual(Decimal(total["assumed_m"]), 6)
        self.assertEqual(Decimal(total["combined_m"]), Decimal("8.46913578"))
        self.assertEqual(view["body"]["denominator"], 2)

    def test_same_handle_different_instance(self):
        a = sample("A", 2, "direct", "1")
        b = sample("A", 2, "direct", "1", ["other"])
        self.assertEqual(aggregate([a, b])["body"]["denominator"], 2)

    def test_disagreeing_duplicate_rejected(self):
        a = sample("A", 2, "direct", "1")
        with self.assertRaisesRegex(ValueError, "conflicting"):
            aggregate([a, dict(a, wire_m="9")])

    def test_unproven_compatibility_withholds_sum(self):
        a = sample("A", 2, "direct", "1")
        b = dict(sample("B", 3, "conditional", "2"), inputs_compatible=False)
        self.assertIsNone(aggregate([a, b])["wire_materials"][0]["combined_m"])

    def test_unresolved_stays_in_denominator(self):
        a = sample("A", 2, "direct", "1")
        b = dict(sample("B", 3, "conditional", "2"), classification="missing", wire_m=None)
        self.assertEqual(aggregate([a, b])["body"]["numerator"], 1)
        self.assertEqual(aggregate([a, b])["body"]["denominator"], 2)

    def test_open_and_count_conflict(self):
        self.assertEqual(classify("lighting", True, True, None, "1"), "competing")
        self.assertEqual(classify("lighting", True, False, None, "1"), "partial")
        self.assertEqual(classify("lighting", True, False, None, None), "missing")
        self.assertEqual(classify("power", True, True, None, None), "use_unresolved")

    def test_floor_method_cannot_borrow_ceiling(self):
        opts = conduit_options({"conduit":"ST","diameter":"25","laying":"FC"}, {}, [], "4.25", True)
        self.assertIsNone(opts[0]["path_m"])

    def test_contract_requires_applicable_text(self):
        self.assertIsNone(contract_items([], "2.5", "8")["pipe_basis_m"])
        records = [dict(cells={"A1":"QD.004","B1":"配管","E1":"按设计图示尺寸以长度计算，不考虑结构板及墙体内的垂直深度，该部分含在综合单价中"})]
        items = contract_items(records, "2.5", "8")
        self.assertEqual(items["pipe_basis_m"], "2.5")
        self.assertIsNone(items["panel_reserve_m"])
        self.assertIsNone(items["wire_basis_m"])

    def test_missing_vertical_record(self):
        self.assertEqual(select_vertical(None), ([], None))

    def test_overlapping_paths_have_no_additive_contract_basis(self):
        from design_budget import pipe_component
        pair = [{"a":"L","b":"S","covered":"S"}]
        self.assertIsNone(pipe_component("S", "1", pair))
        self.assertEqual(pipe_component("L", "4", pair), "4")
        self.assertIsNone(pipe_component("L", "4", [dict(pair[0], covered=None)]))

    def test_frozen_value_independently_compared(self):
        from design_budget import frozen_components
        one = dict(count_policy="design", gap_included=False, known_complete_wire_m="2",
                   wire_components=[dict(handle="A", path_m="1", count=2, wire_m="2", paired=False)])
        a = frozen_components([one], {"A"})
        self.assertNotEqual(a, frozen_components([dict(one, known_complete_wire_m="9")], {"A"}))
        with self.assertRaises(ValueError):
            frozen_components([one, dict(one, known_complete_wire_m="9")], {"A"})

    def test_unresolved_area_keeps_identifiable_objects(self):
        from design_budget import interval_states
        pieces = [{"spatial_class":"unresolved", "geometry":"inside"}]
        self.assertEqual(interval_states(pieces, False), {"unresolved"})
        self.assertEqual(interval_states([dict(pieces[0], geometry="outside")], True), {"exterior_unqualified"})
        self.assertEqual(interval_states([], True), {"unresolved"})

    def test_alternative_pipes_are_separate(self):
        opts = conduit_options({"conduit":"ST","diameter":"15","laying":"FC"},
            {"conduit_code":{"value":"RF"},"conduit_size":{"value":"16"},"methods":[{"value":"CC"}]},
            [{"code":"PF","size":"20"}], "4.2", True)
        row = dict(sample("R",2,"direct","4.2"), conduits=opts)
        schemes = aggregate([row])["exclusive_conduit_schemes"]
        self.assertFalse(schemes[0]["complete_scheme"])
        self.assertEqual([x["known_components"][0]["path_m"] for x in schemes[1:]], ["4.2","4.2"])
        self.assertTrue(all("combined_m" not in x for x in schemes))

    def test_separate_local_scenarios_require_common_evidence(self):
        a = dict(sample("A",2,"direct","2"), vertical_choice="left")
        b = dict(sample("B",2,"direct","3"), vertical_choice="right")
        self.assertIsNone(aggregate([a,b])["wire_materials"][0]["combined_m"])

    def test_clause_continuation_and_emergency_exclusion(self):
        from design_budget import branch_clauses
        ctx = {"project_notes":[{"raw":"普通照明分支回路1～2根穿PA15管，3～5根PA20管；应急照明分支回路3～5根穿ST25管","handle":"T"}],
               "source":{"sha256":"sample"}}
        self.assertEqual([(r["code"],r["size"]) for r in branch_clauses(ctx,4)], [("PA","20")])
        self.assertEqual(branch_clauses(ctx,None), [])

    def test_conductor_count_and_formal_separation_in_full_projection(self):
        from design_budget import route_row
        n = sample("S",2,"direct","3.00000098")
        ident=n["identity"]
        native=dict(identity={k:v for k,v in ident.items() if k!="owner"},owner=ident["owner"],
                    length_m="3.00000098",layer_kind="lighting")
        counts=dict(preferred=2,raw=2,alternative=None,basis="native_bound_annotation")
        budget=dict(category="lamp_pair",roles=["ordinary_lamp","ordinary_lamp"],rules=[],
                    count=counts,scenarios=[dict(path_m="3.00000098",vertical_m="0")])
        mark=dict(target=ident,interval=[0,1],value=2)
        mat=dict(identity=ident,count_status="direct",self_count=2,visible_marks=[mark],
                 native_fields=dict(wire_size="2x4",wire_type="TypeX",conduit="ST",diameter="20",laying="FC"))
        graph=dict(route=ident,local_material=mat,geometric_intersections=dict(overlaps=[],gaps=[]),
                   endpoints={},relations=dict(membership=None),configuration_candidate=[],system_row={},
                   system_field_status={},design_context={},contract_context=[])
        def calculate():
            return route_row(native,budget,graph,None,[{"inside"},{"inside"}])
        row=calculate()
        self.assertEqual(Decimal(row["wire_m"]),Decimal("6.00000196"))
        self.assertEqual(row["classification"],"complete")
        self.assertTrue(all(row[k] is None for k in ("formal_wire","formal_conduit","procurement")))
        mark["target"]=dict(ident,owner="other")
        self.assertIsNone(calculate()["wire_m"])
        graph["route"]=dict(ident,parent_path=["elsewhere"])
        with self.assertRaisesRegex(ValueError,"foreign"):
            calculate()

    def test_joint_case_checks_before_summing_exclusive_verticals(self):
        facts={"f":{"value":"0"},"t":{"value":"0"},
               "turn":{"value":{"direction":"ceiling_to_switch","count":1}}}
        case=dict(id="a",purpose="candidate",axis_basis="midplane",entry_basis="bottom_proxy",
                  conditional_path_m="4",inputs=dict(finish_offset="f",top_offset="t",turn="turn"))
        samples=[case,dict(case,id="b",purpose="sensitivity")]
        register=dict(facts=facts,scenarios=samples)
        alternatives,choice=select_vertical(register)
        self.assertEqual(len(alternatives),2)
        self.assertEqual(choice["id"],"a")
        samples.append(dict(case,id="other span",conditional_path_m=None))
        self.assertIsNone(select_vertical(register)[1])
        facts["f"]["value"]="-20"
        self.assertFalse(any(s["standard_case"] for s in select_vertical(register)[0]))

    def test_region_only_route_is_retained_without_budget(self):
        from design_budget import spatial_only
        r=sample("L",2,"direct","15")
        row=spatial_only(dict(identity=r["identity"],native_length_mm="15000",native={"l":"EDGE"},
                              endpoint_contacts=[]), [{"inside"},{"outside"}])
        self.assertTrue(row["in_body"])
        self.assertEqual(Decimal(row["horizontal_m"]),15)
        self.assertIsNone(row["wire_m"])
        self.assertEqual(aggregate([row])["body"]["denominator"],1)

    def test_replacement_history_and_hash_do_not_change_frozen_quantity(self):
        import json
        import hashlib
        from tempfile import TemporaryDirectory
        from design_budget import historical, key
        identity=sample("X",2,"direct","1")["identity"]
        native=dict(handle="X",identity={k:v for k,v in identity.items() if k!="owner"},
                    owner=identity["owner"],layer_kind="lighting")
        observation=dict(identity=native["identity"], building="tower",floor="2",dwelling="unit",
                         locator={"window":[1,2,3,4]}, inputs={"sources":{"survey":"observed"}},
                         inventory={"routes":[native]},budget={"scenarios":[dict(
                             count_policy="design",gap_included=False, known_complete_wire_m="2",
                             wire_components=[dict(handle="X",path_m="1",count=2,wire_m="2")])]})
        archive=deepcopy(observation)
        with TemporaryDirectory() as temp:
            path=Path(temp)/"prior.json"
            def replay():
                raw=json.dumps(archive).encode()
                path.write_bytes(raw)
                pin={"path":path.name,"sha256":hashlib.sha256(raw).hexdigest()}
                return historical(path.parent,pin,observation,{key(identity)})
            self.assertEqual(replay()["wire_m"],"2")
            archive["budget"]["scenarios"][0]["known_complete_wire_m"]="9"
            with self.assertRaisesRegex(ValueError,"independent window replay"):
                replay()
            archive["budget"]["scenarios"][0]["known_complete_wire_m"]="2"
            archive["budget"]["scenarios"][0]["wire_components"][0]["count"]=1
            with self.assertRaisesRegex(ValueError,"independent window replay"):
                replay()
