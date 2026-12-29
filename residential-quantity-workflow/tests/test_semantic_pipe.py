"""Synthetic conduit counts. The independent schedule is deliberately stricter."""
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_project_atlas import source, title, rect, row
from legend_material import material
from init_project import initialize

NOTES = {"2×JDG20":2, "JDG20×2":2, "JDG20（2根）":2, "JDG20 共2根":2,
         "JDG20 合计2根":2, "JDG20（共2根）":2, "JDG20 共3根":3}

class Conduits(unittest.TestCase):
    def test_source_to_draft(self):
        with tempfile.TemporaryDirectory() as folder:
            cells=sum((row("TEXT",f"{90+i:X}","A",(10,6),(20,i+7),(40,1),(1,note))
                       for i,note in enumerate(NOTES)),[])
            source(Path(folder)/"review.dxf",title(name="设计说明")+rect()+cells)
            d=initialize(Path(folder),dict(building="B",floor="3",layout="2"))
        self.assertFalse(d["quantity_allowed"])
        self.assertEqual({m["raw"]:m["pipe_terms"][0]["count"] for m in d["atlas"]["materials"]},NOTES)

    def test_single(self):
        notes=dict(NOTES)
        notes.update({"JDG20 ，共 ２ 根":2,"SC20 mm（共两根）":2,r"PVC Φ25\P合计\P三根":3,
                      "总计十二根PC20":12,"SC20（数量：3根）":3,"2根 JDG20 毫米":2,
                      "JDG20 共计3支":3,"JDG20 × 2根":2})
        for note,num in notes.items():
            with self.subTest(note=note):
                r=material(note)
                self.assertEqual(r["pipe_terms"][0]["count"],num)
                self.assertEqual(r["conduits"][0]["count"],num)
                self.assertFalse(r["uncertain"])
                self.assertFalse(r["eligible"])

    def test_ambiguous(self):
        for note in ("JDG20 共2根或3根","JDG20 共2～3根","JDG20 共二至三根","JDG20 共-2根",
                     "JDG20 合计2.5根","JDG20 共0根","JDG20（合计三根，已取消）","JDG20 不计2根",
                     "JDG20与SC25共2根","JDG20、PVC25（合计3根）","JDG20 共2根+SC25",
                     "JDG20 共两套","JDG20 共2","JDG20（注：按需增设2根）","JDG20×2 共3根",
                     "JDG20（余同）","2×JDG20（共3根）","取消2根JDG20","JDG20（共2根",
                     "JDG20 2根导线","JDG20 共2根电线","JDG20 2根/段","JDG20：根数未定",
                     "WL1 WL2 JDG20 合计2根","首段、末段JDG20 共2根","JDG20不超过3根"):
            with self.subTest(note=note):
                r=material(note)
                self.assertTrue(r["uncertain"])
                self.assertTrue(r["pipe_terms"])
                self.assertTrue(all(p["count"] is None for p in r["pipe_terms"]))
                self.assertTrue(all("count" in p for p in r["conduits"]))

    def test_scopes(self):
        for note,scope in (("JDG20每段2根","segment"),("JDG20每回路2根","circuit"),
                           ("JDG20每管穿2根导线","wire_per_pipe")):
            r=material(note)
            self.assertTrue(r["uncertain"])
            self.assertIsNone(r["pipe_terms"][0]["count"])
            self.assertEqual(r["scoped_counts"][0],dict(basis=scope,count=2))
        r=material("BV-3×4-JDG20（共2根）")
        self.assertEqual(r["wire_terms"][0]["count"],3)
        self.assertEqual(r["pipe_terms"][0]["count"],2)
        self.assertFalse(r["eligible"])

    def test_scope_variations(self):
        for note in ("JDG20零根", "JDG20 预留2根", "JDG20 1用1备", "JDG20 2根/户",
                     "JDG20 共两根以上","JDG20 2根（仅首段）", "JDG20 2米", "3路共2根JDG20",
                     "JDG20/PC25", "两段JDG20共2根", "JDG20 2根以下", "JDG20 各两根",
                     "JDG20 2根（另有备用）", "JDG20 共2根（不含预留）","JDG20 3 至 4 根",
                     "JDG20×2（首段除外）","2段 JDG20 共2根","JDG20 2根 仅局部采用",
                     "JDG20 合计2根 管材另定","JDG20 2根/组","JDG20×2～3"):
            with self.subTest(note=note):
                r=material(note)
                self.assertTrue(r["uncertain"])
                self.assertTrue(all(p["count"] is None for p in r["pipe_terms"]))

    def test_independent_acceptance(self):
        from test_power_components import example,register,run,key_of
        from dwelling_events import ledger,accept
        from dwelling_pipeline import tables,bundle
        req=example()
        original=run(req)
        binding=dict(request=key_of(req))
        review=dict(binding=binding,reviewer="匿名复核",purpose="isolated-only",items=[],
                    checks=["scope","sources","services","gaps","rules","intervals"])
        approved=accept(review,binding,[])
        baseline=ledger(req,original,approved)
        info=dict(request=req,graph=original["observation"],holds=[],traces={},witnesses={})
        body=tables(info,baseline,approved)
        with tempfile.TemporaryDirectory() as tmp:
            bundle(Path(tmp),body,info)
            csv=(Path(tmp)/"材料明细.csv").read_text("utf-8-sig")
            self.assertIn("RPE25",csv)
            self.assertNotIn("JDG20",csv)
        for note in NOTES:
            with self.subTest(note=note):
                req=example()
                q=req["schedule"]
                row=q["rows"][0]
                text="BV-3x4-"+note+"-WC"
                row["traces"][text]=row["traces"].pop("BV-3x4-RPE25-WC")
                row["pipe"]="JDG20"
                q["raw"]["203"]["1"]=[text]
                req["feeds"][0]["row"]=key_of(row)
                register(req)
                with self.assertRaisesRegex(ValueError,"unreviewed material expression"):
                    run(req)
                with self.assertRaises(ValueError):
                    accept(review,dict(request=key_of(req)),[])
                with self.assertRaises(ValueError):
                    ledger(req,original,[])

class CountScope(unittest.TestCase):
    def test_amount_needs_one_subject(self):
        for note in ('PVC20，3根PE线','SC20×2毫米','PC20，3根2.5平方铜线',
                     '三到五根JDG25','PC20×3户','PVC20，2根光纤','二、三支PC20','PC20，5根电源线','SC20，5根铜线','2-4根PVC20','零支PC20',
                     'PＣ20，3根绝缘导线','JDG25，4根控制电缆','二至四根PC20','三～五根SC20'):
            with self.subTest(note=note):
                result=material(note)
                self.assertIsNone(result['pipe_terms'][0]['count'])
                self.assertTrue(result['uncertain'])
