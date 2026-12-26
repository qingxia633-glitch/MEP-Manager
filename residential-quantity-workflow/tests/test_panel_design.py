"""Independent design service vs actual installed terminal."""
import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from panel_design import unique_landing, validate_service


def sample():
    owner = "D"
    plan = dict(snapshot="e"*64, drawing_id="plan", owner=owner, handle="11")
    system = dict(plan, drawing_id="rows", frame="4", handle="77")
    sub = dict(route=plan, system=system, apartment="A", configuration="box",
               circuit="WL7", panel=dict(plan, handle="2"), lamp=dict(plan, handle="3"))
    design = dict(subject=sub, household=["A", "box", "12"], interval=[0, 1],
                  role="ordinary_lighting", conductors=["L","N","PE"], notes=[],
                  directive="reviewed_dwelling_lighting_feeder", system=system,
                  material=["BV","4"], demand_kw="12", source="a"*64,
                  frame="5", version="R", service="WL7")
    line = dict(h="11", owner=owner, t="LINE", v=[[0,0,0],[10,0,0]])
    lead = dict(h="12", owner=owner, text="WL7", xy=[7,0], snapshot="e"*64,
                frame="5", version="R", drawing="plan", source="b"*64, visible=True)
    return sub, design, [line], lead


class Service(unittest.TestCase):
    def test_interior(self):
        s, d, edges, lead = sample()
        self.assertEqual(str(unique_landing(lead, edges)), "11")
        validate_service(s,d,lead,edges,"BV","4")

    def test_no_guess(self):
        s, d, edges, lead = sample()
        for value in ([12,0], [0,0], [7,0.0001], [7,False]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                unique_landing(dict(lead,xy=value),edges)

    def test_cross(self):
        s,d,e,l = sample()
        other = dict(e[0],h="23",v=[[7,-1,0],[7,1,0]])
        for lines in ([other,*e], [e[0],other], [e[0],e[0]]):
            with self.assertRaises(ValueError):
                unique_landing(l,lines)

    def test_same_name_elsewhere(self):
        s,d,e,l = sample()
        for key,value in dict(snapshot="0"*64,owner="AB",frame="44",version="B",drawing="D",
                              text="WL7备用",visible=False,h="0011").items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_service(s,d,dict(l,**{key:value}),e,"BV","4")

    def test_subject(self):
        s,d,e,l = sample()
        for key,value in dict(panel=s["lamp"],apartment="B",lamp=s["panel"],configuration="panel",
                              system=dict(s["system"],frame="7"),circuit="WL8").items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_service(dict(s,**{key:value}),d,l,e,"BV","4")

    def test_design_is_not_blanket(self):
        s,d,e,l = sample()
        for key,value in dict(interval=[0,.95],role="fire",notes=["禁止接线"],material=["BV","16"],
                              directive="disabled",demand_kw="11",service="备用",conductors=["L","N"]).items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_service(s,dict(d,**{key:value}),l,e,"BV","4")


class Entry(unittest.TestCase):
    def test_wall(self):
        from panel_design import outlet
        for x,y in [(0,0),(123,-456)]:
            for sign in (-1,1):
                a, b = [x,y+sign*10],[x,y+sign*50]
                wall = [[x-50,y],[x+50,y]]
                p = outlet(a,b,[x+9,y],wall,20)
                self.assertEqual(tuple(p),(x,y))
                self.assertEqual(tuple(outlet(a,b,[x,y],wall,20,[x+7,y])),(x+7,y))

    def test_end(self):
        from panel_design import outlet
        for base, wall, opening in [([20,0],[[-50,0],[50,0]],None),
                                    ([0,0],[[5,0],[50,0]],None),
                                    ([0,0],[[-50,40],[50,40]],None),
                                    ([0,0],[[0,0],[0,50]],None),
                                    ([0,0],[[-50,0],[50,0]],[0,7]),
                                    ([0,0],[[-50,0],[50,0]],[15,0])]:
            with self.subTest(base=base,wall=wall), self.assertRaises(ValueError):
                outlet([0,10],[0,50],base,wall,20,opening)

    def test_reference(self):
        from panel_design import reference_size
        self.assertEqual(reference_size("嵌墙暗装，底边距地2.2m\n参考尺寸（宽x高x厚）:300x500x80（mm）"),
                         ("2.2","300","500","80"))
        for value in ("","嵌墙暗装，底边距地2.2m","参考尺寸（宽x高x厚）:300x500x80（cm）",
                      "嵌墙暗装，底边距地2.2m\n参考尺寸（宽x高x厚）:300x500x80（mm）仅用于备用箱"):
            with self.assertRaises(ValueError):
                reference_size(value)


class Reserve(unittest.TestCase):
    def setUp(self):
        from panel_design import per_wire
        self.calc = per_wire
        ids = dict(project_id="P",snapshot="b"*64,space="ModelSpace",parent_path=[],drawing_id="D",owner="2")
        self.row = dict(panel=dict(ids,handle="AA"),route=dict(ids,handle="BB"),end="start",circuit="WL1",
                        model="BV",section="4",cores=["L","N","PE"],included=["L","N","PE"],
                        width_m="0.6",height_m="0.4",prior={},source="1"*64,face="reference")

    def test_every(self):
        self.assertEqual(len(self.calc([self.row])),3)

    def test_two_and_prior(self):
        result = self.calc([dict(self.row,included=["L","N"],prior={"L":"1"})])
        self.assertEqual([float(x["new_m"]) for x in result],[0,1,0])

    def test_mixed(self):
        other = dict(self.row,route=dict(self.row["route"],handle="5"),circuit="WL2",section="6",included=[])
        self.assertEqual([float(x["new_m"]) for x in self.calc([self.row,other])],[1,1,1,0,0,0])

    def test_other_end(self):
        alt = dict(self.row,panel=dict(self.row["panel"],handle="CA"),end="end")
        self.assertEqual(len(self.calc([self.row,alt])),6)

    def test_duplicate(self):
        for alt in (self.row,dict(self.row,circuit="WL2"),dict(self.row,end="end"),
                    dict(self.row,panel=dict(self.row["panel"],handle="00aa")),
                    dict(self.row,route=dict(self.row["route"],handle="6")),
                    dict(self.row,circuit="WL2",route=dict(self.row["route"],handle="6"),face="actual")):
            with self.subTest(case=alt), self.assertRaises(ValueError):
                self.calc([self.row,alt])

    def test_invalid(self):
        for k,v in dict(prior={"L":"1.2"},included=["L","L"],cores=["N","PE"],face="?",
                        depth="0.2",width_m=400,height_m="0",section="unknown").items():
            with self.subTest(key=k), self.assertRaises(ValueError):
                self.calc([dict(self.row,**{k:v})])


class Approval(unittest.TestCase):
    def test_unapproved_design(self):
        import panel_outgoing as p
        self.assertEqual(p.reviewed({},None,None,2),{})

    def test_old_pin(self):
        from unittest.mock import patch
        from hashlib import sha256
        import panel_outgoing as p
        raw = b'{"kind":"panel_outgoing_v1","reviewer":"independent_panel_review","subject":{},"prior":"abc","sources":{}}'
        with patch.object(p,"authority_bytes",return_value=raw), self.assertRaises(ValueError):
            p.reviewed({},"abc",sha256(raw).hexdigest(),2)

    def test_prior_cannot_supply_member(self):
        from panel_design import covered
        a = dict(service={}, index={}, combination={})
        with self.assertRaises(ValueError):
            covered(a)


class Source(unittest.TestCase):
    def test_matrix(self):
        from panel_design import translation
        ok = [[1,0,10],[0,1,-9],[0,0,1]]
        inv = [[1,0,-10],[0,1,9],[0,0,1]]
        translation(dict(matrix=ok,inverse=inv))
        for m in ([], [[1,0,10]], [[4,0,10],*ok[1:]], [[1,0,11],*ok[1:]]):
            with self.assertRaises(ValueError):
                translation(dict(matrix=m,inverse=inv))

    def test_relabelled_sources(self):
        from panel_design import raw_field
        records = {"11":[[5,"11"],[0,"TEXT"],[330,"D"],[1,"L.N.PE"]]}
        self.assertEqual(raw_field(records,"11","D","TEXT"),"L.N.PE")
        for k in ([[60,"1"]],[[5,"11"]],[[330,"D"]],[[1,"备用"]]):
            with self.assertRaises(ValueError):
                raw_field({"11":records["11"]+k},"11","D","TEXT")
        with self.assertRaises(ValueError):
            raw_field(records,"11","A","TEXT")


def collision(self):
    second = dict(self.row,panel=self.row["route"],route=self.row["panel"],circuit="WL2")
    for rows in ([self.row,second],[second,self.row]):
        with self.assertRaises(ValueError):
            self.calc(rows)


Reserve.test_roles = collision

class LedgerScope(unittest.TestCase):
    def test_invalid_wire(self):
        r = Reserve()
        r.setUp()
        for bad in (dict(model="UNKNOWN"),dict(model="SC"),dict(model="RPE"),dict(source="0"*64)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                r.calc([dict(r.row,**bad)])
