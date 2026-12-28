"""Public initialization acceptance, generated input only."""
import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dwelling_input import digest_file, load
from init_project import main
from project_fields import level_rows, wall_plans, evidence


def cells(rows):
    return ("  0\nSECTION\n  2\nENTITIES\n"+"".join(
        f"  0\nTEXT\n  5\n{h}\n330\n{owner}\n 10\n{x}\n 20\n{y}\n  1\n{v}\n"
        for h, owner, v, x, y in rows)+"  0\nENDSEC\n  0\nEOF\n").encode()


class SelectionTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        self.src = self.base / "in"
        self.src.mkdir()
        self.out = self.base / "first"
        self.rev = self.base / "review"
        self.dwg = self.src / "floor.dwg"
        self.dwg.write_bytes(b"AC1032\x00example")
        self.start = ["init-project","--inputs",str(self.src),"--output",str(self.out),
                      "--building","West","--floor","7","--layout","9"]
        self.confirm = ["confirm","--inputs",str(self.src),"--draft",str(self.out),
                        "--output",str(self.rev),"--reviewer","Synthetic"]
        self.edit = self.base / "review.csv"

    def initialize(self):
        main(self.start)
        with (self.out/"review.csv").open(encoding="utf-8-sig",newline="") as f:
            self.rows = list(csv.reader(f))
        return load(self.out / "draft.json")

    def save(self):
        with self.edit.open("w",encoding="utf-8-sig",newline="") as f:
            csv.writer(f).writerows(self.rows)

    def review(self,*extra):
        self.save()
        main(self.confirm + ["--changes",str(self.edit),*extra])

    def test_bare_dwg(self):
        draft = self.initialize()
        self.assertEqual(draft["selection"],dict(building="West",floor="7",layout="9"))
        self.assertEqual(draft["files"][0]["sha256"],digest_file(self.dwg))
        self.assertIsNone(draft["project"]["settings"]["project"])
        self.assertIsNone(draft["project"]["settings"]["revision"])
        self.assertIn("/sources/electric/file",draft["missing"])
        self.assertFalse((self.out/"project.json").exists())
        self.assertFalse(draft["quantity_allowed"])
        self.assertTrue(all(set("value status source sheet native_reference location derivation "
                                "alternatives conflicts review_required".split()) <= f.keys()
                            for f in draft["fields"].values()))

    def test_no_input(self):
        self.dwg.unlink()
        with self.assertRaises(ValueError):
            main(self.start)
        self.assertFalse(self.out.exists())

    def test_separate_output(self):
        with self.assertRaises(ValueError):
            main(self.start[:4]+[str(self.src/"new")]+self.start[5:])
        self.assertFalse((self.src/"new").exists())

    def test_preserve_output(self):
        self.initialize()
        p = self.out/"draft.json"
        before = digest_file(p)
        with self.assertRaises(ValueError):
            main(self.start)
        self.assertEqual(before,digest_file(p))

    def test_non_json_update(self):
        self.initialize()
        row, = [r for r in self.rows if r[1]=="/settings/project"]
        row[-2:] = ["填写","External-Register"]
        self.review()
        data = load(self.rev/"reviewed.json")
        self.assertEqual(data["fields"]["/settings/project"]["status"],"confirmed")
        self.assertEqual(data["project"]["settings"]["project"],"External-Register")
        self.assertIsNone(load(self.out/"draft.json")["project"]["settings"]["project"])
        self.assertFalse((self.rev/"project.json").exists())

    def test_unknown_cannot_self_approve(self):
        self.initialize()
        row, = [r for r in self.rows if r[1]=="/settings/snapshot"]
        row[-2] = "确认"
        with self.assertRaises(ValueError):
            self.review()
        self.assertFalse(self.rev.exists())

    def test_duplicate_review(self):
        self.initialize()
        self.rows.append(self.rows[-1])
        with self.assertRaises(ValueError):
            self.review()
        self.assertFalse(self.rev.exists())

    def test_wrong_sheet_or_scope(self):
        self.initialize()
        self.rows[1][0] = "another-review"
        with self.assertRaises(ValueError):
            self.review()
        self.assertFalse(self.rev.exists())

    def test_changed_capture(self):
        self.initialize()
        self.dwg.write_bytes(b"AC1024\x00replacement")
        with self.assertRaises(ValueError):
            self.review()
        self.assertFalse(self.rev.exists())

    def test_rerun_invalidates_changed_selection(self):
        d = self.initialize()
        d["selection"]["floor"]="8"
        (self.out/"draft.json").write_text(json.dumps(d),"utf8")
        with self.assertRaises(ValueError):
            self.review()
        self.assertFalse(self.rev.exists())

    def test_profile_requires_pin(self):
        self.initialize()
        with self.assertRaises(ValueError):
            main(self.confirm+["--profile",str(self.dwg),"--profile-sha256","f"*64])
        self.assertFalse(self.rev.exists())

    def test_explicit_rule_only(self):
        self.initialize()
        rule = self.base/"rule.txt"
        rule.write_bytes(b"synthetic rule")
        self.review("--rule","dd",str(rule))
        data = load(self.rev/"reviewed.json")
        self.assertEqual(data["project"]["rules"]["dd"],digest_file(rule))
        self.assertFalse(data["quantity_allowed"])

    def test_roles_cannot_share_rule(self):
        self.initialize()
        with self.assertRaises(ValueError):
            self.review("--rule","living",str(self.dwg),"--rule","dd",str(self.dwg))
        self.assertFalse(self.rev.exists())

    def test_nonunique_level_preserves_owners(self):
        path=self.src/"a.dxf"
        path.write_bytes(cells([(h,o,v,x,y) for o,hh in [("1","ABC"),("2","DEF")]
            for h,(v,x,y) in zip(hh,[("7F",0,0),("15.200",100,-10),("3200",2200,150)])]))
        rows=level_rows(path,"7")["section"]
        self.assertEqual({tuple(r["cells"]) for r in rows},{tuple("ABC"),tuple("DEF")})
        self.assertEqual({r["owner"] for r in rows},{"1","2"})

    def test_reject_wrong_side(self):
        path=self.src/"b.dxf"
        path.write_bytes(cells([("A","1","7",0,0),("B","1","15.050",-20,-100),
                                ("C","1","18.250",200,100)]))
        self.assertFalse(level_rows(path,"7")["check"])

    def test_derive_polygon_from_axes(self):
        axes={i:evidence(x,"axis",location=[xy]) for i,x,xy in (
            ("X1",20,"X"),("X2",60,"X"),("Y1",10,"Y"),("Y2",110,"Y"))}
        entries=[("A","X1","Y1"),("A","X2","Y1"),("A","X2","Y2"),("A","X1","Y2")]
        self.assertEqual(wall_plans(entries,axes)["A"],[[20,10],[60,10],[60,110],[20,110]])
        with self.assertRaises(ValueError):
            wall_plans(entries+[("B","X1","Y1")],axes)
        with self.assertRaises(ValueError):
            wall_plans([("A",x,"X1") for _,x,y in entries],axes)
