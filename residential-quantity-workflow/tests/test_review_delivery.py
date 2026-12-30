"""Independent synthetic acceptance via export(), no real project data."""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
import json
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from review_delivery import export
from socket_budget import key_of
from delivery_integrity import publish


def fixture(mirror=False):
    scope = dict(project="住宅甲", building="楼甲", floor="3", revision="B", dwelling="3X",
                 layout="X", panel="箱甲", panel_ref="23", snapshot="a"*64,
                 unit="mm", sheet="图1", frame="A", parent=[])
    uid = "east" if mirror else "west"
    rid = "L-" + uid
    segments = [
        dict(edge="25", m="1.25", local=[[0,0],[1250,0]]),
        dict(edge="26", m="2", local=[[1350,0],[3350,0]])]
    route = dict(id=rid, number="03", name="=1+2", start="点1", end="点2", circuit="P",
                 sheet="图1", edges=["25","26"], segments=segments, gaps=[dict(a="25",b="26",m="0.1")],
                 m="3.35", state="隔离条件分量", remark="</script><script>alert(1)</script>", method="WC")
    home = dict(revision="residential-delivery-v2", scope=scope, instance=uid, uid=uid, mirror=mirror,
                state="隔离条件分量", formal=None, installed=None, procurement=None, total=None,
                actual_panel_allowance=None, formal_coverage=None, aggregatable=False,
                routes=[route], materials=[], events=[], equipment=[], issues=[],
                adjustments=[], simulation=[], changes=None, drawing=dict(views=[]),
                circuits=[dict(panel="箱甲", code="P", purpose="动力", sheet="图2", status="部分")],
                lines=[dict(s,sheet="图1") for s in segments],
                totals={"管甲":"1.35","管乙":"2","线甲":"2.70","线乙":"2"})
    for edge, length, spec, cores in (("25","1.25","甲","LN"),("25 / 26","0.1","甲","LN"),("26","2","乙","L")):
        event = key_of((uid,edge))
        gap = edge == "25 / 26"
        shared = dict(event=event, circuit="P", kind="水平", sheet="图1", edge=edge, room=None,
                      device=None, rule="交叉留白恢复" if gap else "实画", m=length)
        rows = [dict(shared, spec="管"+spec, unit="管米", core=None)]
        rows.extend(dict(shared, spec="线"+spec, unit="单线米", core=core) for core in cores)
        home["events"].append(dict(id=event, scope=key_of(scope), material=key_of(rows),
            edge=edge, circuit="P", kind="gap" if gap else "horizontal", device=None, native=None,
            design=dict(m=length,edge=edge,kind="水平"), basis={"observed":{"parts":["25","26"]}} if gap else None))
        home["materials"].extend(dict(m,route=rid) for m in rows)
    home["base"] = home["totals"].copy()
    home["event_instances"] = {e["id"]:key_of([uid,e["id"]]) for e in home["events"]}
    return home


class Delivery(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dest = Path(folder.name) / "核量"
        self.dest.mkdir()

    def test_inconsistent_length_rehashed(self):
        h=fixture()
        rows=h['materials'][:3]
        for row in rows:row['m']='125'
        h['events'][0].update(material=key_of([{k:v for k,v in r.items() if k!='route'} for r in rows]))
        h['events'][0]['design']['m']='125'
        h['totals'].update({'管甲':'125.1','线甲':'250.2'})
        with self.assertRaises(ValueError):export(self.dest,[h])

    def test_opposing_gap_scope(self):
        h=fixture()
        h['events'][1]['basis']['observed']['sheet']='其他图'
        with self.assertRaises(ValueError):export(self.dest,[h])

    def test_connection_not_gap(self):
        h=fixture()
        h['events'][1]['basis']['cross_connect']=True
        with self.assertRaises(ValueError):export(self.dest,[h])

    def test_wrong_household(self):
        from review_delivery import _validate
        h=fixture()
        h['equipment']=[dict(sheet='图1',id='a',area='Y',conditional=1,decision='原独立审核',
                             extra=None,pending=None)]
        with self.assertRaises(ValueError):_validate([h])

    def test_disguised_horizontal(self):
        h=fixture()
        h['events'][0]['kind']='vertical'
        for row in h['materials'][:3]:row['route']=None
        with self.assertRaises(ValueError):export(self.dest,[h])

    def test_unrelated_breaker(self):
        h=fixture()
        h['circuits'][0]['code']='Q'
        with self.assertRaises(ValueError):export(self.dest,[h])

    def test_portable_review(self):
        from openpyxl import load_workbook
        data = [fixture(),fixture(True)]
        before = deepcopy(data)
        export(self.dest,data)
        self.assertEqual(data,before)
        moved = self.dest.parent / "移动 到中文"
        shutil.move(self.dest / "核图包.zip", moved)
        copy = self.dest.parent / "重新打开"
        with ZipFile(moved) as z:
            self.assertIsNone(z.testzip())
            z.extractall(copy)
        html = (copy/"离线核图.html").read_text(encoding="utf8")
        self.assertNotIn("</script><script>alert",html)
        self.assertIn("L-west",html)
        idx = json.loads((copy/"线路空间索引.json").read_text(encoding="utf8"))
        self.assertIsNone(idx["formal"])
        book = load_workbook(copy/"强电计算书.xlsx")
        required = ("整层算量汇总 分户对量 配电箱汇总 逐回路工程量 逐线路计算书 线路索引 导管材料汇总 "
                    "导线材料汇总 设备计件 暗盒及其他材料 待核工程问题 人工调整记录 排重记录 原始依据 版本差异 人工对量模板 材料事件")
        self.assertFalse(set(required.split()) - set(book.sheetnames))
        lines = book["逐线路计算书"]
        self.assertFalse(lines.sheet_properties.outlinePr.summaryBelow)
        self.assertEqual(sum(not lines.row_dimensions[i].hidden for i in range(7,lines.max_row+1)),2)
        row = dict(zip((c.value for c in lines[6]),lines[7]))
        self.assertEqual(row["稳定线路ID"].value, "L-west")
        self.assertEqual(row["线路名称"].data_type,"s")
        self.assertEqual(row["线路名称"].value,"=1+2")
        self.assertEqual(row["备注"].value, data[0]["routes"][0]["remark"])
        self.assertEqual(row["稳定线路ID"].hyperlink.target,"离线核图.html")
        self.assertEqual(row["稳定线路ID"].hyperlink.location,"L-west")
        self.assertEqual(row["导线规格"].value,"线甲、线乙")
        self.assertEqual(row["连续水平长度(m)"].value,3.35)
        self.assertEqual(book["材料事件"].max_row-6,16)
        self.assertTrue(book["线路索引"].auto_filter.ref)
        self.assertIn("SUMIF",book["整层算量汇总"]["E7"].value)
        template = load_workbook(copy/"人工对量模板.xlsx").active
        self.assertIsNone(template["F7"].value)
        self.assertIn("F7-E7",template["G7"].value)

    def test_invalid_direct(self):
        for key,value in (("revision","old"),("state","候选待核"),("aggregatable",True),
                          ("formal",0),("materials",[]),("totals",{}),("events",[])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                export(self.dest,[dict(fixture(),**{key:value})])
        self.assertFalse(list(self.dest.iterdir()))

    def test_bad_binding(self):
        for target,key,value in [
            ("materials","unit","单线米"),("materials","route","L-other"),("materials","m","NaN"),
            ("materials","core","PE"),("events","scope","wrong"),("events","edge","26"),
            ("routes","m","3.25"),("routes","edges",["25","25"]),("routes","sheet","异图")]:
            home = fixture()
            home[target][0][key] = value
            with self.subTest(target=target,key=key), self.assertRaises(ValueError):
                export(self.dest,[home])
        self.assertFalse(list(self.dest.iterdir()))

    def test_resealed_duplicate(self):
        home = fixture()
        home["materials"].insert(0,deepcopy(home["materials"][0]))
        home["totals"]["管甲"] = "2.60"
        home["events"][0]["material"] = key_of([{k:v for k,v in m.items() if k!="route"} for m in home["materials"][:4]])
        with self.assertRaises(ValueError):
            export(self.dest,[home])
        self.assertFalse(list(self.dest.iterdir()))

    def test_mixing(self):
        for other in [fixture(),dict(fixture(True),mirror=False)]:
            with self.assertRaises(ValueError):
                export(self.dest,[fixture(),other])
        self.assertFalse(list(self.dest.iterdir()))

    def test_shared_pending_boundary_never_counted(self):
        homes = [fixture(),dict(fixture(True),mirror=False)]
        h = homes[1]
        h["scope"]["dwelling"] = "other"
        for seg in h["routes"][0]["segments"]:
            seg["edge"] += "A"
        r = h["routes"][0]
        r["edges"] = ["25A","26A"]
        r["gaps"][0].update(a="25A",b="26A")
        for e in h["events"]:
            e.update(edge=e["edge"].replace("25","25A").replace("26","26A"),scope=key_of(h["scope"]))
            e["design"]["edge"] = e["edge"]
            if e["kind"]=="gap":
                e["basis"]["observed"]["parts"] = r["edges"]
            rows = [m for m in h["materials"] if m["event"]==e["id"]]
            for m in rows:
                m["edge"] = e["edge"]
            e["material"] = key_of([{k:v for k,v in m.items() if k!="route"} for m in rows])
        for home in homes:
            home["equipment"].append(dict(id="界",sheet="图1",area="boundary",conditional=None,
                pending=1,extra=None,diagram=None,reviewable=False,decision="待核",aliases=[],no=1,
                category="插座",model="待核",room=None,box=None,panel=None,junction=None))
        with tempfile.TemporaryDirectory() as good:
            export(Path(good),homes)
        homes[0]["equipment"][0].update(conditional=1,pending=None,decision="原独立审核")
        with self.assertRaises(ValueError):
            export(self.dest,homes)

    def test_no_overwrite(self):
        file = self.dest/"强电计算书.xlsx"
        file.write_bytes(b"prior")
        with self.assertRaises(ValueError):
            export(self.dest,[fixture()])
        self.assertEqual(file.read_bytes(),b"prior")

    def test_failure_in_transaction(self):
        final = self.dest/"新建"
        with patch("openpyxl.Workbook.save",side_effect=OSError("磁盘空间不足")), self.assertRaises(OSError):
            with publish(final) as location:
                export(location,[fixture()])
        self.assertFalse(final.exists())

    def test_valid_breaker_belongs_to_another_route(self):
        h=fixture()
        h['circuits'].append(dict(h['circuits'][0],code='Q'))
        h['routes'][0]['circuit']='Q'
        with self.assertRaises(ValueError):export(self.dest,[h])

    def test_substituted_material_proof(self):
        h=fixture()
        h['events'][0]['material']=h['events'][1]['material']
        with self.assertRaises(ValueError):export(self.dest,[h])
