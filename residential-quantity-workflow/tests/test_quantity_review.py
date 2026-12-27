import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import unittest
from copy import deepcopy

from delivery_ledger import movement
from quantity_review import examine, rollup
from route_intervals import key_of


class Review(unittest.TestCase):
    def setUp(self):
        self.s = dict(identity=dict(project_id="x",drawing_id="EW",snapshot="2"*64,
                                   space="M",parent_path=[]),building="T",floor="F",dwelling="U")
        self.line = dict(owner="AA", use="lamp", circuit="X", system="light", ends=["B","C"],
                         policy="paired", vertical=None, steps=[], reserves=[], overlaps=[], reason=None)
        self.w = movement(self.s,"AA","wire","BV","4","horizontal","AA","2.5",3,"a"*64)
        self.p = movement(self.s,"AA","pipe","PC","25","horizontal","AA","2.5",1,"b"*64)
        self.q = dict(scope=self.s,plan="isolated",layout="mirror",lines=[self.line],
                      events=[self.w,self.p],proofs=[])

    def report(self):
        return examine(self.q,key_of(self.q))

    def test_independent_units(self):
        r = self.report()
        self.assertEqual(r["issues"],[])
        self.assertEqual(r["amounts"],{"wire/BV/4":"7.5","pipe/PC/25":"2.5"})
        self.assertEqual(len(rollup(r["rows"], ["model","circuit"])),2)

    def test_reversal(self):
        self.p["interval"].reverse()
        self.assertFalse(self.report()["issues"])

    def test_partial_overlap(self):
        self.p["interval"]=["0","2/3"]
        self.q["events"].append(dict(self.p,interval=["1","1/3"],axis="P",physical="extra"))
        with self.assertRaises(ValueError): self.report()

    def test_omitted_wire(self):
        self.q["events"].remove(self.w)
        self.assertIn(["AA","pipe_without_disposition"],self.report()["issues"])

    def test_omitted_pipe(self):
        self.q["events"].remove(self.p)
        self.assertIn(["AA","wire_without_pipe"],self.report()["issues"])

    def test_unassigned(self):
        self.q["events"].clear()
        self.assertIn(["AA","no_disposition"],self.report()["issues"])

    def test_control_open(self):
        self.line.update(ends=["B",None],vertical="B",policy="control",steps=None)
        self.q["events"].clear()
        flags=self.report()["issues"]
        for issue in ("open_end","missing_vertical","missing_control","unknown_steps","unknown_count"):
            self.assertIn(["AA",issue],flags)

    def test_empty_pipe_wire(self):
        self.line["policy"]="empty"
        with self.assertRaises(ValueError): self.report()

    def test_duplicate_owner(self):
        self.q["lines"].append(dict(self.line,owner="00aa"))
        with self.assertRaises(ValueError): self.report()

    def test_source_mismatch(self):
        k=key_of(self.q)
        self.p["n"]=2
        with self.assertRaises(ValueError): examine(self.q,k)

    def test_foreign_floor(self):
        self.w["scope"]=dict(self.s,floor="G")
        with self.assertRaises(ValueError): self.report()

    def test_double_scenario(self):
        self.q["events"].append(dict(self.w,axis="exchange",physical="replacement"))
        with self.assertRaises(ValueError): self.report()

    def test_double_vertical(self):
        self.line["vertical"]="C"
        v=dict(self.w,kind="drop",physical="1",axis="drop:C")
        self.q["events"] += [v,dict(v,physical="2",axis="drop:0c")]
        with self.assertRaises(ValueError): self.report()

    def test_repeated_step_or_core(self):
        for k in ("step","reserve"):
            v=dict(self.w,kind=k,physical="1",axis=k+":X",n=1)
            self.line["steps" if k=="step" else "reserves"]=["X"]
            self.q["events"]=[self.w,self.p,v,dict(v,physical="2")]
            with self.assertRaises(ValueError): self.report()

    def test_gap_duplicate(self):
        self.q["lines"].append(dict(self.line,owner="BB",reason="open"))
        v=dict(self.w,kind="gap",owner="AA+BB",axis="gap:gap",physical="1")
        self.q["events"] += [v,dict(v,owner="BB+AA",physical="2",axis="gap:other")]
        with self.assertRaises(ValueError): self.report()

    def test_proven_shared(self):
        self.q["lines"].append(dict(self.line,owner="BB",policy="review"))
        pipe=dict(self.p,owner="BB")
        self.q["events"].append(pipe)
        with self.assertRaises(ValueError): self.report()
        self.q["proofs"]=[dict(mode="shared_pipe",parts=list(map(key_of,[pipe,self.p])),source="c"*64)]
        self.assertEqual(self.report()["amounts"]["pipe/PC/25"],"2.5")

    def test_missing_core(self):
        self.line["reserves"]=None
        self.assertIn(["AA","unknown_reserve"],self.report()["issues"])

    def test_wrong_plan(self):
        self.q["events"].append(dict(self.w,plan="other"))
        with self.assertRaises(ValueError): self.report()

    def test_gap_incidence(self):
        b=dict(self.line,owner="BB")
        self.q["lines"].append(b)
        self.q["events"].extend([dict(x,owner="BB",axis="h:BB",physical="h:BB") for x in [self.p,self.w]])
        self.q["events"].append(dict(self.w,owner="BB+AA",kind="gap",axis="gap:K",physical="gap:K"))
        for owner in ["AA","BB"]:
            self.assertIn([owner,"wire_without_pipe"],self.report()["issues"])
        b["circuit"]="Y"
        with self.assertRaises(ValueError): self.report()

    def test_sharing_empty(self):
        self.q["lines"].append(dict(self.line,owner="BB",policy="empty"))
        pipe=dict(self.p,owner="BB")
        self.q["events"].append(pipe)
        self.q["proofs"]=[dict(mode="shared_pipe",parts=list(map(key_of,[pipe,self.p])),source="c"*64)]
        with self.assertRaises(ValueError): self.report()

    def test_partial_both(self):
        for x in self.q["events"]:
            x.update(interval=["0","1/2"])
        self.assertIn(["AA","incomplete_horizontal"],self.report()["issues"])
