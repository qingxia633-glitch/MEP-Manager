from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import json
import sqlite3
from contextlib import closing
import sys
from copy import deepcopy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from semantic_candidates import parse, simulate, summarize
from semantic_knowledge import Knowledge

def src(text="普通插座",path="A",project="P",floor="3"):
    return dict(text=text,source="s.dxf",sheet="S-01",location=[1,2,3],native_reference=["2",path],
                sha256="a"*64,scope=dict(project=project,building="1栋",floor=floor,layout="K",revision="A"))

def sample(*args,**kwargs):
    r=src(*args,**kwargs)
    return summarize(dict(materials=[r],rules=[],files=[dict(name="s.dxf",sha256=r["sha256"])]))[0]

class Deterministic(unittest.TestCase):
    def test_dimension_and_limits_are_not_height(self):
        for note in ("插座距地300mm处为预埋孔","插座距地300mm，实际以现场为准","插座距地300毫米到500毫米","插座距地300mm为宜","插座距地300毫米上下","插座距地300mm以上","插座距地300mm以下","插座距地≥300mm",
                     "插座箱体高300mm","插座箱体H=300mm","插座距地300毫米以内",
                     "插座距地至少0.3米","插座距地300mm起","插座距地300mm至500mm"):
            with self.subTest(note=note):
                c=parse(src(note))
                self.assertIsNone(c["height_mm"])
                self.assertEqual(c["state"],"待核")
        self.assertEqual(parse(src("插座距地300mm"))["height_mm"],"300")

    def test_device(self):
        for text in ("厨房插座 暗装 底边距地0.3米","底边距地300mm 厨房插座 暗装",
                     r"厨房插座\P暗装（底边距地300MM）","厨房插座\t暗装\t底边距地0.3m"):
            with self.subTest(text=text):
                c=parse(src(text))
                self.assertEqual(c["device"]["semantic"]["entity"],"插座")
                self.assertEqual(c["height_mm"],"300")
                self.assertEqual(c["source"]["text"],text)
                self.assertFalse(c["eligible"])

    def test_hold(self):
        for text in ("同上","插座余同","除注明外插座高300mm","插座及开关共用说明","插座 取消",
                     "插座仅厨房适用","预留插座","灯具改为插座","插座，卧室除外","插座距地300mm或500mm",
                     "WL1、WL2 JDG20 共三根","插座 底边距地-0.3m","未安装插座"):
            with self.subTest(text=text):
                c=parse(src(text))
                self.assertEqual(c["state"],"待核")
                self.assertIsNone(c["applicability"])
                self.assertIsNone(c["height_mm"])

    def test_repeated_identity(self):
        a,b=sample(path="A"),sample(path="B")
        self.assertNotEqual(a["key"],b["key"])
        self.assertNotEqual(a["key"],sample(floor="2")["key"])

    def test_wire(self):
        c=parse(src("WL1 BV-3×2.5-JDG20 共2根"))
        self.assertEqual(c["material"]["wire_terms"][0]["count"],3)
        self.assertEqual(c["material"]["pipe_terms"][0]["count"],2)
        self.assertEqual(c["material"]["circuits"],["WL1"])

class Protocol(unittest.TestCase):
    def test_mock(self):
        s=src("JDG20 共2根")
        self.assertEqual(parse(s,simulate)["provider"],"offline-mock")
        self.assertEqual(parse(s)["provider"],"rules")

    def test_rejected(self):
        s=src("JDG20 共2根")
        for edit in (lambda c:c.update(approved=True),lambda c:c.update(eligible=0),
                     lambda c:c["source"].update(native_reference=["F","A"]),
                     lambda c:c["source"].update(text="JDG20"),
                     lambda c:c["material"]["pipe_terms"][0].update(count=3),
                     lambda c:c.update(quantity=100),lambda c:c.update(version=0),
                     lambda c:c["source"].update(location=[1,2,True])):
            def bad(source):
                data=simulate(source)
                edit(data)
                return data
            with self.assertRaises(ValueError):
                parse(s,bad)
        self.assertEqual(s,src("JDG20 共2根"))

    def test_missing(self):
        for key in ("location","native_reference","text","sheet","sha256","scope"):
            s=src()
            del s[key]
            with self.assertRaises(ValueError):
                parse(s)

class KnowledgeTest(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path=Path(d.name)/"local.sqlite"
        self.k=Knowledge(self.path)
        self.a,self.b=sample(),sample(path="D")

    def test_confirm_and_revoke(self):
        rid=self.k.confirm([self.a,self.b],"先核图例","合成复核")
        k=Knowledge(self.path)
        self.assertEqual(k.suggest(self.b)[0]["id"],rid)
        self.assertEqual(len(k.impact(rid)),2)
        self.assertIn("跨项目",k.suggest(sample(project="R"))[0]["reason"])
        k.revoke(rid,"撤回人")
        self.assertFalse(k.suggest(self.a))
        self.assertEqual(k.history()[0]["status"],"已撤销")

    def test_conflict_and_version(self):
        rid=self.k.confirm([self.a],"查看原始图例","甲")
        self.k.confirm([self.a],"核对平面","乙")
        self.assertTrue(all("冲突" in x["reason"] for x in self.k.suggest(self.a)))
        new=self.k.replace(rid,"核对平面","丙")
        self.k.recalculated(new,"重新生成调查 1","丙")
        self.assertEqual(len(self.k.suggest(self.a)),1)
        self.assertEqual(self.k.history()[0]["version"],2)
        self.assertTrue(self.k.history()[0]["recalculations"])

    def test_bad_batch(self):
        tampered=deepcopy(self.a)
        tampered["candidate"]["eligible"]=True
        for rows in ([],[self.a,self.a],[tampered],[self.a,sample("开关")],
                     [self.a,sample(project="Q")],[self.a,sample(floor="8")]):
            with self.assertRaises(ValueError):
                self.k.confirm(rows,"查看原图","合成")
        self.assertFalse(self.k.history())

    def test_native_conflict_and_expired(self):
        with self.assertRaises(ValueError):
            self.k.confirm([sample("灯具8套"),sample("灯具11套")],"核对","甲")
        rid=self.k.record([self.a],"核对","甲",level="项目",conditions="本项目",
                          exceptions="无",effective="2000-01-01",expires="2001-01-01")
        with self.assertRaises(ValueError):
            self.k.recalculated(rid,"历史记录","甲")
        self.assertFalse(self.k.history()[0]["recalculations"])

    def test_stored_evidence_rechecked(self):
        rid=self.k.confirm([self.a],"核对","甲")
        original=self.k.history()[0]
        original.pop("id")
        for edit in (lambda r:r.update(parent=991,version=99),lambda r:r.update(approval="已批准"),lambda r:r.update(eligible=True),
                     lambda r:r.update(quantity_allowed=True,formal_quantity=999),
                     lambda r:r["basis"][0].update(native_reference=["2","B"]),
                     lambda r:r.update(basis=[src("灯具")],targets=[sample("灯具")["key"]]),
                     lambda r:r["context"].update(project="Q"),
                     lambda r:r.update(recalculations=[dict(quantity=999)])):
            r=deepcopy(original)
            edit(r)
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("UPDATE notes SET entry=? WHERE id=?",(json.dumps(r),rid))
            for func in (self.k.history,lambda:self.k.suggest(self.a),lambda:self.k.replace(rid,"新","乙"),
                         lambda:self.k.revoke(rid,"乙"),lambda:self.k.recalculated(rid,"重算","乙")):
                with self.assertRaises(ValueError):
                    func()
            with closing(sqlite3.connect(self.path)) as db:
                self.assertEqual(db.execute("SELECT entry FROM notes").fetchall(),[(json.dumps(r),)])
