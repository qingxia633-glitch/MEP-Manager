"""Synthetic conduit alternatives and exact independent finite intervals."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_delivery_ledger import move, scope, group, dl
import conduit_sections as cs
from route_intervals import key_of


def citation(text="PC20",mode="local",status="applies",interval=("0","1"),source="A"):
    return dict(sheet="Plan",frame="D",path=[],handles=[source],text=text,
                scope=scope(),status=status,mode=mode,interval=list(interval),
                evidence="a"*64,system="ordinary",exclude=None,method="CC")


def event(**params):
    return dict(dict(owner="1",kind="horizontal",n=4,stock="wire",id="1",m="3",
                     use="lighting",model="BV",size="2.5"),**params)


def assess(notes, *, debit=None, reason=None, **override):
    row=debit or event()
    basis=key_of([scope(),row])
    record=dict(basis=basis,clauses=notes,holds=[] if reason is None else [reason],
                clearance="b"*64,history=[],**override)
    return cs.partition(scope(),row,record,key_of(record))


class Pipe(unittest.TestCase):
    def test_single_pipe_no_multiplier(self):
        self.assertEqual(assess([citation()])["design_m"],"3")

    def test_partial(self):
        r=assess([citation(interval=("0","1/3"))])
        self.assertIsNone(r["design_m"])
        self.assertEqual(r["parts"][0]["eligible_m"],"1")
        self.assertIsNone(r["parts"][1]["eligible_m"])

    def test_change(self):
        r=assess([citation(interval=("0","1/3")),citation("RPE25",interval=("1/3","1"),source="B")])
        self.assertEqual([p["spec"] for p in r["parts"]],["PC20","RPE25"])
        self.assertEqual(r["design_m"],"3")

    def test_table_does_not_win(self):
        a=citation("普通照明分支回路2～3根线穿PC20管，4～6根PC25管；应急照明分支回路2～3根穿SC15（JDG 20）管，4～5根穿SC20（JDG25）管。","branch")
        b=citation(source="F")
        r=assess([a,b])
        self.assertEqual(r["parts"][0]["candidates"],["PC20","PC25"])
        self.assertIsNone(r["design_m"])
        self.assertEqual(r["parts"],assess([b,a])["parts"])

    def test_unknown_material(self):
        for s in ("SC0","SC21","JDG2000","RPE?","TBD20","禁止PC20","PC20另穿线"):
            self.assertIsNone(assess([citation(s)])["design_m"])

    def test_material_scope(self):
        for v in ("unknown","site","system","other_cores"):
            self.assertIsNone(assess([citation()],reason=v)["design_m"])

    def test_active_negative(self):
        self.assertIsNone(assess([citation(),citation("PC20",source="E",status="conflict")])["design_m"])

    def test_wrong_source(self):
        for kw in (dict(scope=dict(scope(),floor="5")),dict(evidence="0"*64),dict(frame="0"),
                   dict(interval=["0","2"]),dict(interval=["0","0"]),dict(method="unknown")):
            with self.assertRaises(ValueError):
                assess([dict(citation(),**kw)])

    def test_duplicate_source(self):
        with self.assertRaises(ValueError):
            assess([citation(),citation("SC20",source="00a")])

    def test_no_reserve(self):
        with self.assertRaises(ValueError):
            assess([citation()],debit=event(kind="reserve"))

    def test_previous(self):
        with self.assertRaises(ValueError):
            cs.partition(scope(),event(),{},key_of({"old":True}))
        self.assertIsNone(assess([])["design_m"])

    def test_omit_competition(self):
        with self.assertRaises(ValueError):
            assess([citation(status="excluded")])

    def test_accounting(self):
        for n in (1,2,3,6):
            self.assertEqual(assess([citation("SC15")],debit=event(n=n))["design_m"],"3")

    def test_role(self):
        self.assertIsNone(assess([dict(citation(),system="emergency")])["design_m"])

    def test_wire_only(self):
        self.assertIsNone(assess([citation("BV-3x2.5-RPE20-WC CC","system","pending")])["design_m"])
