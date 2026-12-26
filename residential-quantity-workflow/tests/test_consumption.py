"""Atomic vouchers must survive one-shot iterable consumption."""
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_delivery_ledger import dl, scope, move, group


def stream(values):
    yield from values


class Consumption(unittest.TestCase):
    def setUp(self):
        self.pair=[move(),move("B",physical="A",interval=["1","0"])]
        self.proof=group(self.pair)

    def verify(self,rows,groups,expected,prior=()):
        # Pins come from the independent records, before any query iterator is made.
        pins=[dl.key_of(x) for x in rows+groups]
        for wrap in (list,tuple,iter,stream):
            with self.subTest(container=wrap.__name__):
                def issue():
                    return dl.audit(scope(),wrap(rows),groups=wrap(groups),pins=wrap(pins),
                                    prior=wrap(prior),prior_pin=dl.key_of(list(prior)) if prior else None)
                if expected is None:
                    with self.assertRaises(ValueError):
                        issue()
                else:
                    self.assertEqual(issue()["amounts"],expected)

    def test_foreign_proof(self):
        self.verify(self.pair[:1],[self.proof],None)

    def test_one_debit_reverse(self):
        self.verify(self.pair[::-1],[self.proof],{"pipe/PC/20":"2"})

    def test_groups_iterator_in_isolation(self):
        rows=self.pair[:1]
        with self.assertRaisesRegex(ValueError,"foreign allocation"):
            dl.audit(scope(),rows,groups=iter([self.proof]),pins=list(map(dl.key_of,rows+[self.proof])))

    def test_missing_and_competing(self):
        for v in ([],[self.proof]*2,[self.proof,dict(self.proof,source="f"*64)]):
            self.verify(self.pair,v,None)
        self.verify([],[],None)

    def test_partial_and_reordered(self):
        split=[dict(x,interval=["0","1/2"]) for x in self.pair]
        tails=[dict(x,physical=x["owner"]+"2",axis="tail",interval=["1/2","1"]) for x in self.pair]
        proofs=[group(split),group(tails,"parallel")]
        for p in (proofs,proofs[::-1]):
            self.verify(tails+split,p,{"pipe/PC/20":"6"})

    def test_foreign_dwelling_or_database(self):
        for s in (dict(scope(),dwelling="B"),dict(scope(),identity=dict(scope()["identity"],snapshot="c"*64))):
            rows=[self.pair[0],dict(self.pair[1],scope=s)]
            self.verify(rows,[group(rows)],None)

    def test_historical_shared(self):
        prior=dl.audit(scope(),self.pair,pins=list(map(dl.key_of,self.pair+[self.proof])),
                       groups=[self.proof])["events"]
        for o in ("A","B","00b"):
            self.verify([move(o,axis="different",physical="new")],[],None,prior)
        self.verify([move("C",axis="y")],[],{"pipe/PC/20":"2"},prior)

    def test_independent_bundles(self):
        wires=[move("A","wire",n=2),move("B","wire",n=3)]
        self.verify(self.pair+wires,[group(wires,"parallel"),self.proof],
                    {"pipe/PC/20":"2","wire/BV/4":"10"})

    def test_invalid_pin_carrier(self):
        x=move()
        for bad in ({dl.key_of(x):False},dl.key_of(x),None):
            with self.assertRaises((ValueError,TypeError)):
                dl.audit(scope(),[x],pins=bad)

    def test_one_iterator_cannot_name_two_inputs(self):
        rows=self.pair[:1]
        it=iter(rows)
        with self.assertRaises(ValueError):
            dl.audit(scope(),it,groups=it,pins=[dl.key_of(rows[0])])

class Boundaries(unittest.TestCase):
    def test_malformed_parts(self):
        pair=[move(),move("B",physical="A")]
        proof=group(pair)
        bad=dict(proof,parts=dict.fromkeys(proof["parts"],False))
        with self.assertRaises(ValueError):
            dl.audit(scope(),pair,groups=[bad],pins=list(map(dl.key_of,pair+[bad])))

    def test_amount_isolated(self):
        row=move()
        pins=[dl.key_of(row)]
        def evidence():
            row["m"]="20"
            yield pins[0]
        result=dl.audit(scope(),[row],pins=evidence())
        row["m"]="100"
        self.assertEqual(result["events"][0]["m"],"2")
        self.assertEqual(result["amounts"],{"pipe/PC/20":"2"})

    def test_foreign_leg(self):
        import test_branch_trace as t
        x=t.Chain()
        x.setUp()
        with self.assertRaises(ValueError):
            t.bt.trace(x.db,iter([dict(x.first,owner="E"),x.end]),x.legs,x.links)
        self.assertEqual(t.bt.trace(x.db,iter(x.legs),x.legs,x.links)["circuit"],"L2")

    def test_competing_uses(self):
        import branch_trace as bt
        out=bt.purpose(["outlet","bond_box"],"SEB",{"outlet":"11","lamp":"12"},iter(["power"]))
        self.assertEqual(out["alternatives"],["local_bond","power"])
        self.assertIsNone(out["candidate"])

    def test_empty_break(self):
        import branch_trace as bt
        with self.assertRaises(ValueError):
            bt.breaks(dict(snapshot="a"*64,owner="D"),[],iter([]))

    def test_leader_alias(self):
        from panel_design import unique_landing
        from test_branch_trace import edge
        v=edge("A",(0,0),(50,0))
        w=dict(edge("B",(30,-50),(30,50)),owner="00d")
        with self.assertRaises(ValueError):
            unique_landing(dict(h="F",owner="D",xy=[30,0]),[v,w])

    def test_index_alias(self):
        from dwelling_inventory import index
        with self.assertRaises(ValueError):
            index([dict(h="A"),dict(h="00a")])

    def test_duplicate_keys(self):
        import tempfile,hashlib
        from budget import load_evidence
        with tempfile.TemporaryDirectory() as tmp:
            raw=b'{"pairs":{"AA":"E","AA":"W"}}'
            (Path(tmp)/"input").write_bytes(raw)
            with self.assertRaises(ValueError):
                load_evidence(Path(tmp),dict(path="input",sha256=hashlib.sha256(raw).hexdigest()))

    def test_empty_delivery(self):
        from wet_branch import combine
        with self.assertRaises(ValueError):
            combine(iter([]))

    def test_review_container(self):
        from wet_branch import combine
        import test_wet_branch as t
        x=t.Batch()
        x.setUp()
        rows=[x.a,x.b]
        pins=list(map(dl.key_of,sorted(rows,key=lambda v:dl.key_of(v["identity"]))))[::-1]
        for bad in (dict.fromkeys(pins,False),"".join(pins)):
            with self.assertRaises(ValueError):
                combine(rows,reviewed=bad)
        self.assertEqual(combine(rows,reviewed=iter(pins)),x.batch(rows))

    def test_wire_bases(self):
        from design_budget import wire_totals
        rows=[dict(wire_m="2",count_basis="direct"),dict(wire_m="3",count_basis="conditional")]
        self.assertEqual(wire_totals(iter(rows),True),dict(direct_m="2",assumed_m="3",combined_m="5"))

    def test_staircase(self):
        from wet_branch import components
        from decimal import Decimal as D
        route=[D(10),D("9.75"),D(10)]
        r=components("A",iter(route),False,D(7),D(1))
        self.assertEqual(D(r["change_m"]),D("0.50"))
        self.assertEqual(D(components("A",route,False,D(7),D(1),iter(r["events"]))["new_change_m"]),0)

    def test_same_axis_alias(self):
        from material_audit import group as journal
        with self.assertRaises(ValueError):
            journal([dict(owner=h,id=h,kind="horizontal",stock="wire",model="BV",size="2.5",
                          m="2",n=1,use="lighting") for h in ("A","00a")])
