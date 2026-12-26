from pathlib import Path
from decimal import Decimal as D
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import delivery_ledger as dl


def scope():
    return dict(identity=dict(project_id="P",drawing_id="Sheet",snapshot="d"*64,
                              space="Model",parent_path=[]),building="B",floor="3",dwelling="A")


def move(owner="A",stock="pipe",**kw):
    model,size = {"wire":("BV","4"),"pipe":("PC","20"),"cable":("YJV","3x4"),
                  "device":("socket","10A"),"box":("terminal","86")}[stock]
    row = dict(scope=scope(),owner=owner,axis="axis",physical=owner,kind="horizontal",
               stock=stock,model=model,size=size,interval=["0","1"],m="2",n=1,source="a"*64)
    return dict(row,**kw)


def group(items,mode="shared_pipe"):
    return dict(mode=mode,parts=sorted(dl.key_of(x) for x in items),source="e"*64)


def run(items,groups=(),pins=None,prior=()):
    if pins is None:
        pins=[dl.key_of(v) for v in [*items,*groups]]
    return dl.audit(scope(),items,groups=groups,pins=pins,prior=prior)


class DeliveryLedger(unittest.TestCase):
    def test_pipe_three(self):
        for count in (1,3,5):
            r=run([move(),move(stock="wire",n=count)])
            self.assertEqual(r["amounts"],{"pipe/PC/20":"2","wire/BV/4":str(count*2)})

    def test_distinct_wire(self):
        a,b=move(stock="wire",n=2),move("B","wire",size="2.5",n=3)
        rows=[a,b]
        r=run(rows+[move()],[group(rows,"parallel")])
        self.assertEqual(r["amounts"],{"pipe/PC/20":"2","wire/BV/4":"4","wire/BV/2.5":"6"})

    def test_same_geometry(self):
        for physical in ("A","B"):
            with self.assertRaises(ValueError):
                run([move(),move("B",physical=physical)])

    def test_reverse(self):
        rows=[move(),move("B",physical="A",interval=["1","0"])]
        self.assertEqual(run(rows,[group(rows)]),run(rows[::-1],[group(rows)]))
        self.assertEqual(run(rows,[group(rows)])["amounts"],{"pipe/PC/20":"2"})

    def test_same_material_parallel(self):
        rows=[move(),move("B")]
        self.assertEqual(run(rows,[group(rows,"parallel")])["amounts"],{"pipe/PC/20":"4"})

    def test_partial(self):
        shared=[move(interval=["0","1/2"]),move("B",physical="A",interval=["1","1/2"])]
        rows=shared+[move(interval=["1/2","1"],axis="tail",physical="extra",size="25")]
        self.assertEqual(run(rows,[group(shared)])["amounts"],{"pipe/PC/20":"2","pipe/PC/25":"2"})

    def test_repeated_interval(self):
        for a,b in (("1","0"),("1/3","4/5"),("1","7/8")):
            with self.assertRaises(ValueError):
                run([move(),move(interval=[a,b],axis="another",physical="extra")])

    def test_repeated_identity(self):
        for kind in ("horizontal","drop","gap","step","box"):
            with self.assertRaises(ValueError):
                run([move(kind=kind),move("B",kind=kind,axis="renamed",physical="A")])

    def test_repeated_witness(self):
        rows=[move(),move("B",physical="A")]
        g=group(rows)
        for items in (rows[:1],rows+[move("C",physical="A")]):
            with self.assertRaises(ValueError):
                run(items,[g])

    def test_different_spec(self):
        for changes in (dict(size="25"),dict(m="3"),dict(kind="gap"),dict(physical="B")):
            rows=[move(),dict(move("B",physical="A"),**changes)]
            with self.assertRaises(ValueError):
                run(rows,[group(rows)])

    def test_unit(self):
        for changes in (dict(n=3),dict(n=True),dict(m="0"),dict(m="-2"),dict(m="NaN"),
                        dict(m=True),dict(interval=["-1","1"]),dict(kind="reserve")):
            with self.assertRaises(ValueError):
                run([move(**changes)])

    def test_missing_or_fake(self):
        row=move()
        for pins in ([],[dl.key_of(row)]*2,{dl.key_of(row):False},"junk"+dl.key_of(row)):
            with self.assertRaises(ValueError):
                run([row],pins=pins)

    def test_no_cross(self):
        for k in ("floor","dwelling","building","identity"):
            with self.assertRaises(ValueError):
                run([move("B",scope=dict(scope(),**{k:"other"}))])

    def test_equipment(self):
        r=run([move(stock="device",kind="item",m="1"),move("B","box",kind="item",m="1")])
        self.assertEqual(r["amounts"],{"device/socket/10A":"1","box/terminal/86":"1"})

    def test_existing(self):
        r=run([move()])
        with self.assertRaises(ValueError):
            run([move("B",physical="A")],prior=r["events"])

    def test_cable(self):
        r=run([move(stock="cable")])
        self.assertEqual(r["amounts"],{"cable/YJV/3x4":"2"})

    def test_no_material_from_name(self):
        for name in ("NONE","TBD","PCC","WRONG"):
            with self.assertRaises(ValueError):
                run([move(model=name)])

    def test_multiple_allowances(self):
        rows=[move(stock="wire",kind="reserve",axis=x,physical=x,m="0.64") for x in ("L","N","PE")]
        self.assertEqual(D(run(rows)["amounts"]["wire/BV/4"]),D("1.92"))
        with self.assertRaises(ValueError):
            run(rows+[rows[0]])

    def test_share_not_wire(self):
        rows=[move(stock="wire"),move("B","wire",physical="A")]
        with self.assertRaises(ValueError):
            run(rows,[group(rows)])

    def test_scope_exclusion(self):
        self.assertEqual(dl.state("EXCLUDED_BY_SCOPE"),"0")
        for state in ("UNKNOWN","NOT_APPLICABLE","WITHDRAWN","PARTIAL","CONFLICT"):
            self.assertIsNone(dl.state(state))
        with self.assertRaises(ValueError):
            dl.state("CONFIRMED")

    def test_existing_owner_relabel(self):
        for v in (move(axis="new",physical="new"),move(size="32",physical="extra")):
            with self.assertRaises(ValueError):
                run([v],prior=[move()])

    def test_bare_scope(self):
        wrong=scope()
        wrong["identity"]={"snapshot":"e"*64}
        row=move(scope=wrong)
        with self.assertRaises(ValueError):
            dl.audit(wrong,[row],pins=[dl.key_of(row)])

    def test_one_axis_one_length(self):
        with self.assertRaises(ValueError):
            run([move(),move(stock="wire",m="0.75")])

    def test_parallel_bundles(self):
        rows=[move(stock="wire"),move(stock="wire",physical="extra",size="2.5")]
        self.assertEqual(len(run(rows,[group(rows,"parallel")])["events"]),2)
        with self.assertRaises(ValueError):
            run(rows)

    def test_owner_alias(self):
        rows=[move(),move("00a",physical="other")]
        with self.assertRaises(ValueError):
            run(rows,[group(rows,"parallel")])

    def test_foreign_unit(self):
        for unit in ("feet","m",None):
            s=dict(scope(),unit=unit)
            x=move(scope=s)
            with self.assertRaises(ValueError):
                dl.audit(s,[x],pins=[dl.key_of(x)])

    def test_reused_drop(self):
        with self.assertRaises(ValueError):
            run([move(kind="drop",physical="a1"),move(kind="drop",axis="new",physical="b1")])

    def test_prior_pin(self):
        past=[move()]
        new=move("B",physical="B",axis="different")
        pins=[dl.key_of(new)]
        r=dl.audit(scope(),[new],pins=pins,prior=past,prior_pin=dl.key_of(past))
        self.assertEqual(r["events"],[new])
        for other in (past+past,[move("B",physical="beta",axis="bb")],
                      [move("C",physical="C",axis="different")]):
            with self.assertRaises(ValueError):
                dl.audit(scope(),[new],pins=pins,prior=other,prior_pin=dl.key_of(other))
        with self.assertRaises(ValueError):
            dl.audit(scope(),[new],pins=pins,prior=past,prior_pin="a"*64)

    def test_erased_prior(self):
        x=move()
        with self.assertRaises(ValueError):
            dl.audit(scope(),[x],pins=[dl.key_of(x)],prior=[],prior_pin=dl.key_of([x]))

    def test_parallel_history(self):
        past=[move(stock="wire"),move(stock="wire",physical="extra",size="2.5")]
        y=move("B",physical="new",axis="next")
        r=dl.audit(scope(),[y],pins=[dl.key_of(y)],prior=past,prior_pin=dl.key_of(past))
        self.assertEqual(r["events"],[y])

    def test_equipment_renamed(self):
        a=move(stock="device",kind="item",m="1")
        with self.assertRaises(ValueError):
            run([a,dict(a,physical="extra",axis="new")])

    def test_shared_history_retains_both_routes(self):
        rows=[move(),move("B",physical="A")]
        past=run(rows,[group(rows)])["events"]
        self.assertEqual(len(past),1)
        for h in ("A","B"):
            x=move(h,axis="new",physical="booked")
            with self.assertRaises(ValueError):
                dl.audit(scope(),[x],pins=[dl.key_of(x)],prior=past,prior_pin=dl.key_of(past))
        x=move("C",axis="new",physical="free")
        self.assertEqual(dl.audit(scope(),[x],pins=[dl.key_of(x)],prior=past,
                                  prior_pin=dl.key_of(past))["events"],[x])

class JointDelivery(unittest.TestCase):
    def mixed(self,types,pipes,wires):
        import wet_delivery
        rows=[]
        for i,kind in enumerate(types):
            owner="AB"[i]
            section=dict(type=kind,start="0",end="1",sources=["s"],methods=["CC","WC"],pipe=pipes[i])
            r=wet_delivery.admit([section],"3",wires[i],2)
            for stock in ("pipe","wire"):
                if r[stock+"_state"]=="CONDITIONAL":
                    for axis,m in (("horizontal","2"),("drop","1")):
                        rows.append(dl.movement(scope(),owner,stock,*r[stock],axis,owner,m,
                                                r["count"] if stock=="wire" else 1,"b"*64))
        if not rows:
            with self.assertRaises(ValueError):
                run(rows)
            return {}
        self.assertEqual(run(rows),run(rows[::-1]))
        return run(rows)["amounts"]

    def test_reverse_and_withdraw(self):
        pipes=[["PC","20"],["SC","25"]]
        wires=[["BV","2.5"]]*2
        p={"pipe/SC/25":"3","pipe/PC/20":"3"}
        for n,kinds in enumerate([["reserve","reserve"],["wired","reserve"],["wired","wired"]]):
            want=dict(p)
            if n:
                want["wire/BV/2.5"]=str(n*6)
            self.assertEqual(self.mixed(kinds,pipes,wires),want)
        self.assertEqual(self.mixed(["wired","reserve"],pipes,[None,None]),p)
        self.assertEqual(self.mixed(["wired","reserve"],[None,None],wires),{"wire/BV/2.5":"6"})
        self.assertEqual(self.mixed(["pending","pending"],pipes,wires),{})
