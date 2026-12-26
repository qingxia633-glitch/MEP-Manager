import sys
import unittest
from decimal import Decimal as D
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from wet_branch import face


def wall(h,a,b):
    return dict(h=h,visible=True,v=[a,b])


def sample():
    return dict(wall=wall("1",[0,0],[600,0]), opposite=[wall("2",[0,-100],[600,-100])],
                opening=wall("3",[600,0],[1400,0]), tee=[],
                jamb=[wall("4",[600,0],[600,-100]),wall("5",[1400,0],[1400,-100])],
                leaf=wall("6",[1400,-50],[1400,730]),
                arc=dict(h="7",visible=True,center=[1400,-50],radius=780))


class Mount(unittest.TestCase):
    def setUp(self):
        self.room = [[0,0],[1500,0],[1500,1200],[0,1200]]
        self.data = sample()

    def run_face(self,p=(200,0),v=(200,40)):
        return face(p,v,self.data,self.room)

    def test_direct(self):
        self.assertEqual(self.run_face()["side"],"inside")

    def test_reverse(self):
        with self.assertRaises(ValueError):
            self.run_face(v=(200,-40))

    def test_mirror(self):
        for e in self.data["opposite"]+self.data["jamb"]+[self.data[k] for k in ("opening","leaf","wall")]:
            for p in e["v"]:
                p[0] *= -1
        self.data["arc"]["center"][0] *= -1
        self.room = [[-x,y] for x,y in self.room]
        self.assertEqual(self.run_face((-200,0),(-200,40))["side"],"inside")

    def test_jamb(self):
        for x in (0,600,800,-1):
            with self.assertRaises(ValueError):
                self.run_face((x,0),(x,40))

    def test_other_room(self):
        self.room = [[x+10000,y] for x,y in self.room]
        with self.assertRaises(ValueError):
            self.run_face()

    def test_wrong_back(self):
        self.data["opposite"] = [wall("B",[0,100],[600,100])]
        with self.assertRaises(ValueError):
            self.run_face()

    def test_wrong_door(self):
        self.data["arc"]["center"][0] += 400
        with self.assertRaises(ValueError):
            self.run_face()


class Levels(unittest.TestCase):
    def trial(self,levels, existing=(), reverse=False):
        from wet_branch import components
        return components("route",list(map(D,levels)),reverse,D("7.985"),D("1.25"),existing)

    def test_sequence(self):
        for mm in (50,250,350):
            low = D(11)-D(mm)/1000
            f = self.trial([11,low,11])
            self.assertEqual(D(f["change_m"]),D(2*mm)/1000)
            self.assertEqual(len({e["id"] for e in f["events"]}),2)
            self.assertEqual(D(f["drop_m"]),D("1.765"))

    def test_inverse(self):
        self.assertEqual(self.trial([10,11]),self.trial([11,10],reverse=True))

    def test_floor_is_separate(self):
        self.assertEqual(self.trial(["10.75"])["drop_m"],"1.515")

    def test_prepaid(self):
        a = self.trial([10,11])
        self.assertEqual(self.trial([10,11],a["events"])["new_change_m"],"0")
        for x in ([a["events"][0]]*2,[dict(a["events"][0],step_m="0.3")],[{"kind":"incline"}]):
            with self.assertRaises(ValueError):
                self.trial([10,11],x)

    def test_inverted(self):
        for tops in ([],[6]):
            with self.assertRaises(ValueError):
                self.trial(tops)

    def test_equivalence(self):
        from wet_branch import equivalent
        low = self.trial([10])
        high = self.trial([10,11])
        self.assertIsNone(equivalent([low,high]))
        self.assertIsNone(equivalent([]))
        self.assertEqual(equivalent([low,self.trial([10,10])]),low)


class Single(unittest.TestCase):
    def test_condition(self):
        from wet_branch import single
        self.assertEqual(single("ordinary_single",True,[],[],[],True)["count"],2)

    def test_not_inferred(self):
        from wet_branch import single
        for kind in ("multi","two_way","smart","emergency","socket","dimmer","extra_feed","bond"):
            self.assertIsNone(single(kind,True,[],[],[],True)["count"])

    def test_superseded(self):
        from wet_branch import single
        for key,value in enumerate((False,[3],["special"],["other"],False)):
            args = [True,[],[],[],True]
            args[key] = value
            self.assertIsNone(single("ordinary_single",*args)["count"])

    def test_independent_wire(self):
        from wet_branch import single
        self.assertIsNone(single("ordinary_single",True,[],[],[],True)["wire"])

    def test_geometry_swap(self):
        from wet_branch import signature
        e = {"0":["LINE"],"5":["AC"],"330":["7"],"10":["30"]}
        self.assertNotEqual(signature(e,"7"),signature(dict(e,**{"10":["31"]}),"7"))
        with self.assertRaises(ValueError):
            signature(e,"4")


class Batch(unittest.TestCase):
    def setUp(self):
        from wet_branch import combine, components
        from wet_branch import key_of
        self.a = dict(identity=dict(snapshot="a"*64,handle="DA"),scope=dict(floor="2",dwelling="west"),
                      mount=dict(side="inside",device="B1"),condition=dict(holds=[],wire=["BV","4"],count=2),
                      source="1"*64,mounting_reference_m="1.8",
                      unique_profile=components("trial",[D(10)],False,D(7),D(1)))
        self.b = dict(self.a,identity=dict(self.a["identity"],handle="DF"),
                      mount=dict(side="inside",device="B2"))

        for member in (self.a,self.b):
            member.update(scenarios=[member["unique_profile"]])
        approved = {key_of(v) for v in (self.a,self.b)}
        self.batch = lambda rows: combine(rows,reviewed=approved)

    def test_joint(self):
        self.assertEqual(self.batch([self.a,self.b]),self.batch([self.b,self.a]))
        self.assertEqual(D(self.batch([self.a,self.b])["groups"][0]["wire_m"]),D("15.2"))

    def test_restore(self):
        for k in ("mount","condition","unique_profile","source"):
            r = self.batch([self.a,dict(self.b,**{k:None})])
            self.assertIsNone(r["groups"])
            self.assertEqual(len(r["independent"]),1)

    def test_used(self):
        for b in (self.a,dict(self.b,mount=self.a["mount"]),dict(self.b,scope={"floor":"1"})):
            with self.assertRaises(ValueError):
                self.batch([self.a,b])

    def test_same_mark(self):
        with self.assertRaises(ValueError):
            self.batch([self.a,dict(self.b,identity=dict(self.a["identity"],handle="00da"))])

    def test_other_count(self):
        for n in (True,3,4):
            r = self.batch([dict(self.b,condition=dict(self.b["condition"],count=n))])
            self.assertIsNone(r["groups"])

    def test_segment_incomplete(self):
        for bad in (dict(wire=None),dict(holds=["extra supply"])):
            self.assertIsNone(self.batch([dict(self.b,condition=dict(self.b["condition"],**bad))])["groups"])

    def test_changed_after_review(self):
        from wet_branch import combine
        r = combine([self.a])
        self.assertIsNone(r["groups"])

    def test_competing_projection(self):
        from wet_branch import combine, key_of
        row = dict(self.a,scenarios=[self.a["unique_profile"],None])
        self.assertIsNone(combine([row],reviewed={key_of(row)})["groups"])

    def test_changed_source(self):
        bad = dict(self.a,source="0"*64)
        self.assertIsNone(self.batch([bad])["groups"])

    def test_wrong_database(self):
        with self.assertRaises(ValueError):
            self.batch([self.a,dict(self.b,identity=dict(self.b["identity"],drawing_id="X"))])

    def test_unrecognized_instruction(self):
        from wet_branch import rule_ids
        self.assertEqual(rule_ids({"F":"不适用：至单极照明开关线路如无标注按2根线考虑。"}),[])
        self.assertEqual(rule_ids({"F":"至单极照明开关线路如无标注按2根线考虑。"}),["F"])

    def test_measured_profile(self):
        from wet_branch import combine, key_of
        level = self.a["unique_profile"]
        row = dict(self.a,scenarios=[dict(level,path_m="3.8",wire_if_count_m="7.6")])
        checked = {key_of(row)}
        self.assertIsNotNone(combine([row],reviewed=checked)["groups"])
        row["scenarios"][0]["path_m"]="1.0"
        self.assertIsNone(combine([row],reviewed=checked)["groups"])

    def test_replayed_step(self):
        from wet_branch import combine, key_of, components
        lvl = components("test",[D("9.750"),D(10)],False,D(7),D(1))
        rows = [dict(v,unique_profile=lvl,scenarios=[lvl]) for v in [self.a,self.b]]
        with self.assertRaises(ValueError):
            combine(rows,reviewed={key_of(v) for v in rows})

class Stock(unittest.TestCase):
    def setUp(self):
        from wet_branch import wire_review, key_of
        self.binding = dict(route="AA",scope="approved",endpoints=["F","B"],native=["YJV","4x16"])
        self.rule = dict(case=self.binding,interval=[0,1],role="ordinary_lighting_control",
                         choice=["BV","4"],native_disposition="separate_reference",contrary=[],
                         split=[],other=[],source="3"*64)
        self.query = lambda value: wire_review(self.binding,value,key_of(value))

    def test_missing(self):
        self.assertIsNone(self.query(None))

    def test_section(self):
        for k in ("4","2.5"):
            v = dict(self.rule,choice=["BV",k])
            self.assertEqual(self.query(v),v["choice"])

    def test_different_material(self):
        for k,v in dict(choice=["YJV","16"],role="emergency",interval=[0,.99],other=["PE"],
                        contrary=["power"],split=[.3],source="0"*64,native_disposition="ignored",
                        case=dict(self.binding,route="AB")).items():
            self.assertIsNone(self.query(dict(self.rule,**{k:v})))

    def test_different_review(self):
        from wet_branch import wire_review
        self.assertIsNone(wire_review(self.binding,self.rule,"a"*64))
