from decimal import Decimal as D
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import service_ranges as s
import test_branch_trace as prior


def site():
    return dict(snapshot="e"*64,owner="D",frame="C",drawing_id="plan",dwelling="unit",
                project_id="project",building="west",floor="3",space="model",parent_path=[],unit="mm")


class Separate(unittest.TestCase):
    def setUp(self):
        self.g=prior.Gap()
        self.g.setUp()
        self.g.db.update(site())
        row=self.at()
        self.proof=dict(basis=row["basis"],stock="wire",cores=["L","N","PE"],
                        model=["BV","4"],full=True,other=[],source="a"*64,existing=[])

    def at(self,proof=None,pin=None):
        return s.gap(self.g.db,self.g.edges,self.g.pair,proof,pin)

    def test_one_gap_many_crossings(self):
        self.assertIsNone(self.at()["quantity"])
        row=self.at(self.proof,s.key_of(self.proof))
        self.assertEqual(D(row["quantity"]),D(".012"))
        self.assertIsNone(row["pipe_m"])
        self.assertEqual(len(row["geometry"]["crossers"]),2)
        self.assertIsNone(row["circuit"])

    def test_pipe_not_wire(self):
        p=dict(self.proof,stock="pipe",model=["SC","20"],cores=[])
        r=self.at(p,s.key_of(p))
        self.assertEqual(D(r["pipe_m"]),D(".004"))
        self.assertIsNone(r["wire_m"])

    def test_removed(self):
        self.assertIsNone(self.at(self.proof)["quantity"])
        self.g.edges.pop()
        self.assertIsNone(self.at(self.proof,s.key_of(self.proof))["quantity"])

    def test_inert(self):
        for field,value in (("existing",[1]),("other",["PE"]),("cores",["L","L"]),
                            ("cores",["?"]),("model",["TBD","4"]),("source","0"*64),
                            ("full",1),("stock","cable"),("approved",False)):
            p=dict(self.proof,**{field:value})
            self.assertIsNone(self.at(p,s.key_of(p))["quantity"])

    def test_reverse(self):
        first=self.at()
        self.g.pair.reverse()
        self.assertEqual(first,self.at())

    def test_other_dwelling(self):
        self.g.db["dwelling"]="neighbor"
        self.assertIsNone(self.at(self.proof,s.key_of(self.proof))["quantity"])


class Allocation(unittest.TestCase):
    def setUp(self):
        self.db=site()
        self.lines=[prior.edge("10",(5,0),(30,0)),prior.edge("B",(0,0),(80,0))]
        self.r=s.fragment(self.db,*self.lines)
        self.ruling=dict(basis=self.r["basis"],source="e"*64,pipe="common",
                         wire="separate",other=[],full=True)

    def test_no_shortcut(self):
        self.assertIsNone(self.r["wire"])
        self.assertIsNone(self.r["pipe"])

    def test_common_not_empty(self):
        r=s.fragment(self.db,*self.lines,self.ruling,s.key_of(self.ruling))
        self.assertEqual(r["pipe"],"NO_EXTRA_PIPE")
        self.assertEqual(r["wire"],"SEPARATE_BUNDLE")
        self.assertIsNone(r["wire_m"])

    def test_repeated_drawing(self):
        p=dict(self.ruling,pipe="duplicate",wire="duplicate")
        r=s.fragment(self.db,*self.lines,p,s.key_of(p))
        self.assertEqual((r["pipe"],r["wire"]),("NO_EXTRA_PIPE","NO_EXTRA_WIRE"))
        self.assertEqual(r["geometry"],self.r["geometry"])

    def test_withdraw_or_extend(self):
        self.assertIsNone(s.fragment(self.db,*self.lines,self.ruling,None)["pipe"])
        self.lines[0]["v"][0][0]+=1
        self.assertIsNone(s.fragment(self.db,*self.lines,self.ruling,s.key_of(self.ruling))["wire"])

    def test_independent(self):
        p=dict(self.ruling,pipe="separate",wire=None)
        r=s.fragment(self.db,*self.lines,p,s.key_of(p))
        self.assertEqual(r["pipe"],"SEPARATE_PIPE")
        self.assertIsNone(r["wire"])


class Matching(unittest.TestCase):
    def setUp(self):
        self.scope=site()
        self.row=dict(wire=["BV","4"],count=3,pipe="RPE25",path=["WC","CC"],use="socket")
        self.systems={"L1":self.row,"L2":dict(self.row)}
        self.lines={"A":"socket","B":"socket"}
        self.cases=[dict(assignment={"A":a,"B":b},source="e"*64,spans={
            h:dict(trace=s.key_of(h),allowance="excluded",steps=[],shared=[],split=[],ends=["box","load"],
                   owner=h,full=True) for h in self.lines}) for a,b in (("L1","L2"),("L2","L1"))]

    def at(self):
        return s.invariant(self.scope,self.lines,self.systems,self.cases,
                           s.key_of([self.scope,self.lines,self.systems,self.cases]))

    def test_full(self):
        r=self.at()
        self.assertEqual(r["conditional"],self.row)
        self.assertIsNone(r["assignment"])
        self.assertIsNone(r["budget_m"])

    def test_missing_case(self):
        self.cases.pop()
        self.assertIsNone(self.at()["conditional"])

    def test_assignment_collapsed(self):
        self.cases[1]["assignment"]=self.cases[0]["assignment"]
        self.assertIsNone(self.at()["conditional"])

    def test_no_swap(self):
        for opt in (dict(shared=["X"]),dict(split=["X"]),dict(steps=["F"]),
                    dict(allowance="unknown"),dict(trace="1"*64),dict(owner="B"),dict(full=1)):
            self.cases[0]["spans"]["A"].update(opt)
            self.assertIsNone(self.at()["conditional"])
            self.setUp()

    def test_different_spec(self):
        self.systems["L1"]["pipe"]="RPE20"
        self.assertIsNone(self.at()["conditional"])

    def test_different_case_use(self):
        self.lines["A"]="fan"
        self.assertIsNone(self.at()["conditional"])


class Lookup(unittest.TestCase):
    def test_candidates(self):
        text="普通照明分支回路2～3根线穿PC20管，4～6根PC25管；应急照明分支回路2～3根穿SC15（JDG20）管，4～5根穿SC20（JDG25）管。"
        self.assertEqual(s.branch_options(text,4,"ordinary"),["PC25"])
        self.assertEqual(s.branch_options(text,3,"emergency"),["SC15","JDG20"])
        self.assertEqual(s.branch_options(text,7,"ordinary"),[])
        self.assertEqual(s.branch_options("不采用"+text,3,"ordinary"),[])
        self.assertEqual(s.branch_options(text,3,"unknown"),[])
        self.assertEqual(s.branch_options(text+"本户除外",3,"ordinary"),[])

class ProofBoundary(unittest.TestCase):
    def test_missing_context(self):
        g=Separate()
        g.setUp()
        for k,v in (("owner","0"),("unit","ft"),("dwelling",True),("floor",None)):
            g.g.db[k]=v
            try:
                z=g.at()
                p=dict(g.proof,basis=z["basis"])
                self.assertIsNone(g.at(p,s.key_of(p))["quantity"])
            except ValueError:
                pass
            g.setUp()

    def test_decimal_isolation(self):
        from decimal import localcontext
        a=Allocation()
        a.setUp()
        a.lines[0]["v"]=[[5,5,0],[30,30,0]]
        a.lines[1]["v"]=[[0,0,0],[80,80,0]]
        with localcontext() as ctx:
            ctx.prec=110
            one=s.fragment(a.db,*a.lines)
            ctx.prec=25
            self.assertEqual(one,s.fragment(a.db,*a.lines))

    def test_path_scope(self):
        for k,v in (("owner","0A"),("unit","ft"),("dwelling",True),("floor",None)):
            a=Matching()
            a.setUp()
            a.scope[k]=v
            self.assertIsNone(a.at()["conditional"])

    def test_invalid_schedule(self):
        for k,v in (("count",10**8),("use",True)):
            a=Matching()
            a.setUp()
            for r in a.systems.values():
                r[k]=v
            if k=="use":
                a.lines=dict.fromkeys(a.lines,v)
            self.assertIsNone(a.at()["conditional"])

    def test_once_only_input_pins_catalog(self):
        a=Separate()
        a.setUp()
        def once(p=None):
            return s.gap(a.g.db,iter(a.g.edges),a.g.pair,p,s.key_of(p))
        original=once()
        p=dict(a.proof,basis=original["basis"])
        self.assertIsNotNone(once(p)["quantity"])
        a.g.edges.append(prior.edge("AA",(200,0),(300,0)))
        self.assertIsNone(once(p)["quantity"])
        self.assertEqual(once(),a.at())
