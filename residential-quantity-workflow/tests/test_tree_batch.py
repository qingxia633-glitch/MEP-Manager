"""Public comparison boundaries. Independent synthetic evidence, no installed claims."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
import unittest

from test_tree_properties import wall, scheme, level, bind, key_of, batch, call
import test_tree_admission as fixtures
from tree_projection import study


def multi(items, **lens):
    return batch(items, key_of(items), **lens)


def unit(t, n):
    return fixtures.Admission().residence(t, n)


class BatchSafety(unittest.TestCase):
    def compare(self, q):
        r = multi(q)
        self.assertFalse(r["selected"])
        self.assertIs(r["aggregatable"], False)
        self.assertIsNone(r["amounts"])
        self.assertEqual(len(r["selections"]), len(q))
        for tree in q:
            rows = r["selections"][key_of(tree)]
            self.assertEqual(len(rows), 12)
            self.assertEqual({e["source"] for e in rows}, {key_of(tree)})
            self.assertTrue(all(e["aggregatable"] is False for e in rows))
            for key, value in (("pipe_m", "6.900"), ("wire_m", "22.620")):
                self.assertEqual(sum(Decimal(x[key] or "0") for x in rows), Decimal(value))
        for c in r["circuits"]:
            self.assertIsNone(c["installation"])
            self.assertIs(c["aggregatable"], False)
            for k in ("formal", "procurement", "coverage", "actual_axis", "actual_box"):
                self.assertIsNone(c[k])
        return r

    def test_labels_are_not_placements(self):
        for k in ("project", "building", "floor"):
            b = level(scheme(), "5") if k == "floor" else scheme()
            if k != "floor":
                b["view"]["scope"][k] += "2"
            with self.subTest(k=k):
                self.compare([scheme(), bind(b)])

    def test_cli_comparison(self):
        q = [scheme(), level(scheme(), "5")]
        cmd = [sys.executable, "-B", str(Path(__file__).resolve().parents[1]/"socket_tree.py"), key_of(q)]
        for opts in ([], ["--floor", "5"]):
            with self.subTest(opts=opts):
                p = subprocess.run(cmd+opts, input=json.dumps(q).encode(), capture_output=True)
                self.assertEqual(p.returncode, 0, p.stderr)
                r = json.loads(p.stdout)
                self.assertEqual(r, multi(q, **({"floor":"5"} if opts else {})))
                self.assertEqual(len(r["selected"]), 12 if opts else 0)
                self.assertIs(r["aggregatable"], False)

    def test_standard_floor_projection(self):
        b = level(scheme(), "5")
        for d in b["plan"]["devices"].values():
            d.update(finish_m="12", slab_m="11.9")
            d["sources"].update(slab=key_of("slab-5"), finish=key_of("finish-5"))
        for profile in b["plan"]["levels"].values():
            profile[0].update(top_m="11.9", source=key_of("row-5"))
        a = scheme()
        self.compare([a,b])
        self.assertEqual(multi([a,b], floor="5")["selected"], multi([b])["selected"])
        for x in (None, "8.9"):
            bad = deepcopy(b)
            bad["plan"]["devices"]["D"]["slab_m"] = x
            with self.assertRaises(ValueError):
                multi([a,bad], floor="4")

    def test_unit_and_nested_instances(self):
        a, b = scheme(), scheme()
        for t,n in [(a,"1"),(b,"2")]:
            t["view"]["scope"]["parent"] = ["F1","A"+n+"1"]
            unit(t,n)
        r = self.compare([a,b])
        self.assertFalse(multi([a,b], dwelling="west-unit")["selected"])
        self.assertEqual(multi([a,b], scenario=key_of(a))["selected"], r["selections"][key_of(a)])
        self.assertFalse(multi([a], scenario=key_of(b))["selected"])

    def test_snapshot_and_reissued_labels(self):
        b = scheme()
        b["view"]["scope"].update(snapshot="9"*64)
        self.compare([unit(scheme(),"1"),unit(b,"2")])
        a = scheme()
        b = scheme()
        b["view"]["scope"].update(dwelling="west-up", revision="R2", sheet="Plan")
        with self.assertRaises(ValueError):
            multi([a,bind(b)])

    def test_order_and_withdrawal(self):
        a,b = scheme(), level(scheme(), "5")
        r = self.compare([a,b])
        self.assertEqual(r["selections"], multi([b,a])["selections"])
        self.assertEqual(r["selections"][key_of(a)], multi([a])["selected"])
        for other in ([a], [a,a], [b,a]):
            with self.assertRaises(ValueError):
                batch(other,r["pin"])
        with self.assertRaises(ValueError):
            multi([a,a])
        with self.assertRaises(ValueError):
            batch(iter([a,b]), r["pin"])

    def test_lens_reconciliation(self):
        q = [scheme()]
        table = {}
        for end in ("11","12"):
            rows = multi(q, branch=end)["selected"]
            self.assertEqual(len(rows), 9)
            for e in rows:
                self.assertEqual(table.setdefault(e["observation_event"],e),e)
        all_rows = multi(q)["selected"]
        self.assertEqual(len(table),12)
        self.assertEqual(table, {e["observation_event"]:e for e in all_rows})
        self.assertEqual(sum(Decimal(e["wire_m"]) for e in table.values()),Decimal("22.62"))
        self.assertFalse(multi(q,branch="11",edge="12")["selected"])
        for k in ("pipe","wire"):
            for e in multi(q, material=k)["selected"]:
                self.assertEqual(table[e["observation_event"]],e)

    def test_partial_withdrawal(self):
        a,b = scheme(),level(scheme(),"5")
        b["plan"]["stock"]["12"]["pipe"] = None
        r = multi([a,b])
        self.assertFalse(r["selected"])
        self.assertIsNone(r["circuits"][1]["pipe_m"])
        self.assertEqual(r["circuits"][0],call(a))
        self.assertIsNone(r["amounts"])

    def test_owner_mandatory(self):
        t = scheme()
        for d in t["view"]["devices"]+t["view"]["wires"]:
            d["owner"] = None
        with self.assertRaises(ValueError):
            call(t)

    def test_conflicting_physical_row(self):
        t = scheme()
        v = t["view"]
        v["rows"].append(dict(v["rows"][0], h="AB", panel="other",sheet="renamed", n=4))
        with self.assertRaises(ValueError):
            call(t)

    def test_study_reused_run(self):
        x = fixtures.Admission().study()
        v,g = x["view"], x["group"]
        v["wires"].append(dict(v["wires"][1], h="13"))
        v["hits"].extend([dict(i,edge="13") for i in v["hits"] if i["edge"]=="11"])
        g["edges"].append("13")
        g["ends"]["13"]=deepcopy(g["ends"]["11"])
        x["pin"]=key_of(v)
        with self.assertRaises(ValueError):
            study(x,key_of(x))

    def test_study_no_top_as_bottom(self):
        for k in ("reference","port"):
            x = fixtures.Admission().study()
            x["view"]["devices"][1][k]="top"
            x["pin"]=key_of(x["view"])
            with self.assertRaises(ValueError):
                study(x,key_of(x))

    def test_same_panel_reference(self):
        for identity in ({"dwelling":"west-unit"},{"panel_ref":"0b"},{"scope":"west-unit"}):
            t = scheme()
            v = t["view"]
            v["rows"].append(dict(v["rows"][0], h="AB", panel="other",sheet="alias", panel_h="D1",
                                  source="9"*64, layout="east", **identity))
            with self.subTest(**identity), self.assertRaises(ValueError):
                call(t)

    def test_occupied_outside(self):
        for extra in ({"p":["1000","0","0"]}, {"allowance":scheme()["plan"]["allowance"]},
                      {"events":[{"kind":"up","edge":"11","ref":"D"}]}):
            t = scheme()
            obj = dict(t["view"]["devices"][1], h="AE", area="east", p=[5000,0,0])
            obj.update(extra)
            t["view"]["devices"].append(obj)
            with self.subTest(**extra), self.assertRaises(ValueError):
                call(t)

    def test_public_claim(self):
        for name in ("共享走廊","非住宅","non-residential","共有走廊","非居住区域","not residential"):
            t = scheme()
            t["view"]["scope"]["dwelling"] = name
            with self.subTest(name=name), self.assertRaises(ValueError):
                call(unit(t,"1"))

    def test_box_numbers(self):
        t = scheme()
        t["plan"]["ports"]["C"]["box"]="B11"
        t["plan"]["ports"]["D"]["box"]="B101"
        self.assertEqual(Decimal(call(t)["pipe_m"]), Decimal("6.9"))
        t["plan"]["ports"]["D"]["box"]="b011"
        with self.assertRaises(ValueError):
            call(t)

    def test_port_numeric_identity(self):
        t = scheme()
        t["plan"]["devices"]["D"]["entry_mm"] = [2000.0,0,0]
        self.assertEqual(Decimal(call(t)["pipe_m"]), Decimal("6.9"))
        for x in (True, "2000", 2000.000001):
            t["plan"]["devices"]["D"]["entry_mm"][0]=x
            with self.assertRaises(ValueError):
                call(t)

    def test_foreign_device_xdata(self):
        t = scheme()
        t["view"]["devices"][2]["xd"]={"1001":["linenum","ltype"],"1000":["WL3","YJV"]}
        with self.assertRaises(ValueError):
            call(t)

    def test_shared_inventory_before_lens(self):
        t = scheme()
        v = t["view"]
        v["devices"].append(dict(v["devices"][1],h="AA",p=[4700,0,0],area="east"))
        for claim in ({"occupied":[{"device":"0c"}]}, {"prior":[{"box":"boxC"}]},
                      {"conduit":"P0010"}, {"bundle_id":"W010"}):
            with self.subTest(claim=claim), self.assertRaises(ValueError):
                bad = deepcopy(t)
                bad["view"]["devices"][-1].update(claim)
                call(bad)

    def test_peer_prior_binding(self):
        # Disjoint root, handles, positions and box ids, same drawing and parent.
        west = scheme()
        east = scheme()
        v,p = east["view"],east["plan"]
        v["scope"].update(layout="east",dwelling="east-unit",panel="EastDB",panel_ref="9B")
        east["row"]="9A0"
        v["rows"][0].update(panel="EastDB",layout="east",panel_h="AC", h=east["row"],
                            traces={k:["9"+a[0]] for k,a in v["rows"][0]["traces"].items()})
        for item in v["devices"]+v["wires"]:
            item.update(h="9"+item["h"],area="east")
        for d in v["devices"]:
            d["p"]=[d["p"][0]+5000,d["p"][1],0]
        for w in v["wires"]:
            w["v"]=[[x+5000,y,z] for x,y,z in w["v"]]
        for hit in v["hits"]:
            hit.update(device="9"+hit["device"],edge="9"+hit["edge"])
            hit["path"][0]=hit["device"]
            hit["at"]=[hit["at"][0]+5000,hit["at"][1],0]
        v["arrows"][0]["tip"][0]+=5000
        v["arrows"][0]["h"]="9A1"
        east["paths"]=[["9"+e for e in path] for path in east["paths"]]
        for k in ("devices","ports","levels","stock"):
            p[k]={"9"+h:d for h,d in p[k].items()}
        for h,d in p["devices"].items():
            d.update(device=h,entry_mm=[d["entry_mm"][0]+5000,d["entry_mm"][1],0])
        for port in p["ports"].values():
            port.update(box="E"+port["box"],edges=["9"+h for h in port["edges"]])
        for h,r in p["stock"].items():
            r.update(bundle="EW"+h,conduit="EP"+h)
        p["allowance"].update(panel="9B",route="910")
        self.compare([west,bind(east)])
        for kind in ("arrows","hits","rows","arrow-alias","row-alias","row-other-service"):
            b=deepcopy(east)
            w,other=west["view"],b["view"]
            if kind in ("arrows","arrow-alias"):
                other["wires"].append(deepcopy(w["wires"][0]))
                other["arrows"].append(dict(w["arrows"][0],h="A1" if kind=="arrows" else "A2",label="WL3"))
            elif kind=="hits":
                other["wires"].append(deepcopy(w["wires"][0]))
                other["devices"].append(deepcopy(w["devices"][0]))
                other[kind].append(dict(w[kind][0],service="WL3"))
            else:
                row=deepcopy(w["rows"][0])
                row["n"]=4
                row["traces"]["BV-4x4-RPE25-WC"]=row["traces"].pop("BV-3x4-RPE25-WC")
                if kind=="row-alias":
                    row.update(source="7"*64,panel_ref="B")
                elif kind=="row-other-service":
                    row["label"]="WL3"
                    row["traces"]["WL3"]=row["traces"].pop("WL2")
                other["rows"].append(row)
            with self.subTest(kind=kind):
                call(b)
                for pair in ([west,b],[b,west]):
                    with self.assertRaises(ValueError):
                        multi(pair,dwelling="west-unit")
        for claim in ({"bundle_id":"W010"}, {"conduit":"P010"}, {"prior":[{"device":"00C"}]},
                      {"occupied":[{"box":"boxC"}]}, {"circuit":"WL3"}):
            b=deepcopy(east)
            b["view"]["devices"].append(dict(west["view"]["devices"][1],**claim))
            call(b)
            for pair in ([west,b],[b,west]):
                with self.subTest(claim=claim), self.assertRaises(ValueError):
                    multi(pair,dwelling="west-unit")
        b = deepcopy(east)
        b["view"]["devices"].append(dict(b["view"]["devices"][1], h="AB", p=[9900,0,0],
                                           area="other", device="0C"))
        call(b)
        for pair in ([west,b],[b,west]):
            with self.assertRaisesRegex(ValueError,"peer allocation"):
                multi(pair)
        for key in ("conduit","bundle"):
            b=deepcopy(east)
            b["plan"]["stock"]["910"][key]=west["plan"]["stock"]["10"][key]
            with self.assertRaises(ValueError):
                multi([west,b])

    def test_study_visible_role_conflict(self):
        x = fixtures.Admission().study()
        d = x["view"]["devices"][2]
        attrs = [dict(h="F4", k="A", v="带保护接点暗装插座", flags="9", owner="F2")]
        d["nested"] = [["F2", "F3", attrs]]
        x["pin"] = key_of(x["view"])
        self.assertEqual(Decimal(study(x,key_of(x))["known_vertical_m"]),Decimal(".8"))
        attrs[0]["owner"]="F3"
        x["pin"] = key_of(x["view"])
        with self.assertRaisesRegex(ValueError,"nested service"):
            study(x,key_of(x))
        attrs[:] = [dict(h="F4", k="A", v="空调插座", flags="1", owner="F2"),
                    dict(h="F5", k="$TEXT$", v="CT", flags="0", owner="F2")]
        x["pin"] = key_of(x["view"])
        with self.assertRaisesRegex(ValueError,"nested service"):
            study(x,key_of(x))

    def test_adjacent_box_text_coordinates(self):
        for p in ([2150,0,0], ["2150","0","0"]):
            t=wall()
            v=t["view"]
            v["wires"].append(dict(v["wires"][0],h="29",v=[p,[3000,0,0]]))
            t["plan"]["groups"][0]["inventory"]=key_of(v)
            with self.subTest(point=p), self.assertRaisesRegex(ValueError,"unallocated line"):
                call(t)
