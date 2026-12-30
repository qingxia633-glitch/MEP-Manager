"""Independent schematic labels and local copies, no live inference or CAD host."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest
from copy import deepcopy

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dwelling_input import digest_file
from init_project import _inputs
from test_project_atlas import source, row
from test_semantic_candidates import sample, src
from trial_convert import inspect_copy
from evidence_knowledge import explain_rows, explain_survey, entry_status, audit_conversion


class Notes(unittest.TestCase):
    def test_limited_plain_specification(self):
        for label in ("WDZN-RYJ-2x1.5-JDG20", "ZN-RVS-2×1.5 JDG20 WC",
                      "wdzn-kyjy-2*1.5  jdg20 CC WC"):
            with self.subTest(label=label):
                original = sample(label)
                r, = explain_rows([original])
                self.assertEqual(r["literal"]["section"], "1.5")
                self.assertEqual(r["literal"]["diameter"], "20")
                self.assertEqual(r["literal"]["count"], "2")
                self.assertEqual(r["source"]["text"], label)
                self.assertIsNone(r["applicability"])
                self.assertIs(r["eligible"], False)
                self.assertEqual(r["model"], "NOT_RUN")
                self.assertEqual(r["key"], original["key"])

    def test_no_combination_or_implicit_units(self):
        for text in ("WDZN-RYJ-2x1.5-JDG20 取消", "BV-2x4-SC20+SC20", "BV-0x1.5-PC20",
                     "2(BV-2x4-RPE25)", "余同", "BV-2x4-PC20\nFC", "BV-2x4-PC20\tCC",
                     "XYZ-2x1.5-JDG20", "BV-2x4-PC20 除另有注明外", "BV-2x4-PC20 2管"):
            with self.subTest(text=text):
                r, = explain_rows([sample(text)])
                self.assertIsNone(r["literal"])
                self.assertIsNone(r["applicability"])

    def test_highlights_and_exceptions(self):
        for text, expected in [
            ("除另有注明外，开关、插座暗装", {"例外", "明暗装", "多对象"}),
            ("灯具余同本层", {"引用"}),
            ("厨房回路不预留", {"否定预留", "回路用途"}),
            ("强电箱不再预留", {"否定预留"}),
            ("插座面板下缘距完成面300mm", {"安装高度"}),
            ("开关距地0.3m\t插座距地1.1m", {"跨行或跨栏", "多对象"}),
            (r"WL4 沿地敷设\P沿顶", {"跨行或跨栏", "敷设", "回路用途"}),
            ("WL6 空调室外机", {"回路用途"}),
            ("仅预留接线盒，后期由甲方安装", {"预留", "施工范围"}),
            ("普通插座明装或暗装", {"明暗装", "条件"}),
            ("插座距地300", {"安装高度"}),
            ("一般照明配线，未注明时穿两根线", {"条件"}),
            ("图例 设备材料表", {"图例说明"}),
        ]:
            with self.subTest(text=text):
                r, = explain_rows([sample(text)])
                self.assertTrue(expected <= set(r["topics"]))
                self.assertTrue(r["warnings"])
                for item in r["evidence"]:
                    self.assertEqual(text[item["start"]:item["end"]], item["quote"])
                if "否定预留" in expected:
                    self.assertNotIn("预留", r["topics"])
                self.assertFalse(r["eligible"])

    def test_model_bounded(self):
        original = sample("余同")
        def reply(request):
            self.assertNotIn("source", request)
            return dict(version="focus/1", key=request["key"],
                        focus=[dict(topic="引用", quote="余同", start=0, end=2)])
        r, = explain_rows([original], provider=reply)
        self.assertEqual(r["focus"][0]["quote"], "余同")
        self.assertFalse(r["eligible"])
        self.assertTrue(r["warnings"])
        for edit in [lambda v: v.update(quantity=1), lambda v: v.update(approved=True),
                     lambda v: v.update(version="focus/2"), lambda v: v.update(key="foreign"),
                     lambda v: v["focus"][0].update(start=False),
                     lambda v: v["focus"][0].update(quote="300mm"),
                     lambda v: v["focus"][0].update(start=1),
                     lambda v: v["focus"][0].update(topic="安装高度"),
                     lambda v: v["focus"].append(v["focus"][0])]:
            def fake(request):
                v = reply(request)
                edit(v)
                return v
            with self.assertRaises(ValueError):
                explain_rows([original], provider=fake)
        self.assertEqual(original, sample("余同"))

    def test_provenance(self):
        originals = [sample("暗装", path="A"), sample("明装", path="B")]
        self.assertEqual(len(explain_rows(originals)), 2)
        with self.assertRaises(ValueError):
            explain_rows([originals[0], sample("明装", path="A")])
        for key, value in [("eligible", True), ("state", "已审核"), ("version", 0)]:
            row = deepcopy(originals[0])
            row["candidate"][key] = value
            with self.assertRaises(ValueError):
                explain_rows([row])

    def test_survey(self):
        s = src("余同")
        file = dict(name=s["source"], sha256=s.pop("sha256"), kind="dxf", bytes=99)
        obs = dict(version="drawing-observations/1", annotations=[dict(s, applicable=None)],
                   quantity_allowed=False)
        data = dict(files=[file], discovery=obs)
        record, = explain_survey(data)
        self.assertEqual(record["key"], sample("余同")["key"])
        for bad in [dict(data, files=[]), dict(data, files=[file, file]),
                    dict(data, discovery=dict(obs, version="old")),
                    dict(data, discovery=dict(obs, quantity_allowed=0)),
                    dict(data, discovery=dict(obs, annotations=[dict(s, applicable=True)]))]:
            with self.assertRaises(ValueError):
                explain_survey(bad)


class ImportAudit(unittest.TestCase):
    def setUp(self):
        t = TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.dwg = self.root / "A.dwg"
        self.dwg.write_bytes(b"AC1018synthetic")
        self.dxf = self.root / "B.dxf"
        self.original = self.root / "C.dxf"

    def draw(self, path, *, x=4, colour=1, layer="甲", owner="A", units=4, note="箱"):
        lines = row("LINE", "D", owner, (8, layer), (62, colour),
                    (10, 0), (20, 0), (11, x), (21, 3))
        source(path, lines + row("TEXT", "E", "A", (10, 0), (20, 1), (1, note)))
        if units != 4:
            path.write_bytes(path.read_bytes().replace(b"INSUNITS\n70\n4", b"INSUNITS\n70\n5"))

    def test_channels_and_replayed_manifest(self):
        self.draw(self.dxf)
        wall = self.root / "wall.json"
        wall.write_text('{"approved":true}')
        paths, files = _inputs(self.root)
        a, b, c = entry_status(paths, files)
        self.assertEqual(a["channel"], "DWG")
        self.assertEqual(b["channel"], "DXF")
        self.assertEqual(c["state"], "阻断")
        self.assertTrue(all(r["eligible"] is False for r in (a, b, c)))
        self.draw(self.dxf, colour=7)
        with self.assertRaises(ValueError):
            entry_status(paths, files)

    def test_duplicate_copies(self):
        self.draw(self.dxf)
        self.draw(self.original)
        a, b, c = entry_status(*_inputs(self.root))
        self.assertEqual((b["state"], c["state"]), ("阻断", "阻断"))

    def audit(self, **overrides):
        receipt = dict(source=self.dwg.name, original=digest_file(self.dwg),
                       version="AC1018", converter="CAD", copy=self.dxf.name,
                       created=1, inspect=inspect_copy(self.dxf))
        receipt.update(overrides)
        return audit_conversion(self.dwg, self.dxf, receipt, self.original, digest_file(self.original))

    def test_conversion_is_not_equivalence(self):
        self.draw(self.original)
        self.draw(self.dxf)
        report = self.audit()
        self.assertIsNone(report["source_equivalence"])
        self.assertFalse(report["eligible"])
        self.assertEqual(report["same_lines"], 1)
        for kwargs, category in [({"x":8}, "坐标"), ({"colour":2}, "颜色"), ({"layer":"乙"}, "图层"),
                                 ({"owner":"B"}, "身份"), ({"note":"开关"}, "文字"), ({"units":5}, "单位")]:
            with self.subTest(category=category):
                self.draw(self.dxf, **kwargs)
                r = self.audit()
                self.assertGreater(r["differences"][category], 0)
                self.assertIsNone(r["source_equivalence"])
                self.assertFalse(r["eligible"])
                if category in {"坐标","身份","单位"}:
                    self.assertEqual(r["same_lines"], 0)

    def test_mismatched_receipts_and_duplicates(self):
        self.draw(self.original)
        self.draw(self.dxf)
        for mutation in (dict(original="e"*64), dict(copy="else.dxf"), dict(approved=True),
                         dict(version="AC1032"), dict(inspect={"quantity": 1})):
            with self.assertRaises(ValueError):
                self.audit(**mutation)
        self.dxf.write_bytes(self.dxf.read_bytes().replace(b"5\nE\n", b"5\nD\n"))
        with self.assertRaises(ValueError):
            inspect_copy(self.dxf)

    def proxy_file(self, path, offset, graphic, name="TCH_MULTILEADER", body=None, duplicate=False):
        self.draw(path)
        # Independent synthetic leader, one tip. The reference decoder expects code 525.
        text = b"AL2\x00"
        bits = "0"*390 + f"{len(text):08b}" + "".join(f"{c:08b}" for c in text)
        bits += "10" + "00000001" + "0"*(128+66)
        payload = int(bits.ljust((len(bits)+7)//8*8,"0"),2).to_bytes((len(bits)+7)//8, "big")
        classes = "0\nSECTION\n2\nCLASSES\n"
        for i in range(offset):
            classes += f"0\nCLASS\n1\nKind{i}\n2\nType{i}\n3\nApp\n281\n0\n"
        classes += (f'0\nCLASS\n1\n{name}\n2\nTDbSymbMultiLeader\n3\nTCH_KERNAL\n281\n1\n'
                    * (2 if duplicate else 1)) + "0\nENDSEC\n"
        entity = (f"0\nACAD_PROXY_ENTITY\n5\nF\n330\nA\n8\nEL\n100\nAcDbEntity\n100\nAcDbProxyEntity\n"
                  f"90\n498\n91\n{500+offset}\n70\n0\n92\n{len(graphic)}\n310\n{graphic.hex()}\n"
                  f"93\n{len(bits)}\n310\n{(body or payload).hex()}\n94\n0\n")
        path.write_bytes(path.read_bytes().replace(b"0\nSECTION\n2\nTABLES", classes.encode() +
                         b"0\nSECTION\n2\nTABLES").replace(b"0\nENDSEC\n0\nEOF",
                         entity.encode()+b"0\nENDSEC\n0\nEOF"))
        return payload

    def test_proxy_class_order_and_graphics_do_not_identify_a_label(self):
        body = self.proxy_file(self.original, 25, b"\x08" + bytes(7))
        for offset in (0, 3, 27):
            self.proxy_file(self.dxf, offset, bytes(16))
            r = self.audit()
            self.assertEqual(r["after"]["decoded_arrows"], 0)
            self.assertEqual(r["proxy_review"]["same_payload_arrows"], 1)
            self.assertIsNone(r["source_equivalence"])
        for changed in (dict(name="OTHER"), dict(duplicate=True),
                        dict(body=b"\xf0"+body[1:]), dict(body=body[:-1])):
            self.proxy_file(self.dxf, 27, bytes(16), **changed)
            self.assertEqual(self.audit()["proxy_review"]["same_payload_arrows"], 0)

    def test_unstated_unit_cannot_prove_equal_length(self):
        for path in (self.original, self.dxf):
            self.draw(path)
            path.write_bytes(path.read_bytes().replace(b"INSUNITS\n70\n4", b"INSUNITS\n70\n0"))
        report = self.audit()
        self.assertEqual(report["same_lines"], 0)
        self.assertEqual(report["raw_xyz_equal"], 1)
        self.assertEqual(report["raw_squared_equal"], 1)

    def test_unrelated_class_conflict_preserves_order_and_is_disclosed(self):
        self.proxy_file(self.original, 25, b"\x08" + bytes(7))
        self.proxy_file(self.dxf, 27, bytes(16))
        self.dxf.write_bytes(self.dxf.read_bytes().replace(b"\nKind1\n", b"\nKind0\n"))
        review = self.audit()["proxy_review"]
        self.assertEqual(review["same_payload_arrows"], 1)
        self.assertEqual(review["converted_conflicts"], ["Kind0"])
        self.assertIsNone(review["binding"])


class TextVariants(unittest.TestCase):
    def test_negative_reservations_stop_at_column_boundaries(self):
        for text in ("无预留", "预留已取消", "不再另行预留", "不另行预留", "预留管已作废", "无须预留", "不需要预留空管"):
            with self.subTest(text=text):
                item, = explain_rows([sample(text)])
                self.assertIn("否定预留", item["topics"])
                self.assertNotIn("预留", item["topics"])
        for text in ("不得\n预留", "不\t预留", "预留\n取消"):
            item, = explain_rows([sample(text)])
            self.assertNotIn("否定预留", item["topics"])
            self.assertIn("跨行或跨栏", item["topics"])

    def test_label_spacing_and_independent_cells(self):
        for text, topic in (("感 烟 探 测 器", "设备"), ("楼梯间", "空间范围"), ("等电位联结", "接地与等电位"),
                            ("点位标高距离完成面", "安装高度"), ("未标注", "条件")):
            with self.subTest(text=text):
                item, = explain_rows([sample(text)])
                self.assertIn(topic, item["topics"])
                self.assertEqual(item["source"]["text"], text)
                self.assertFalse(item["eligible"])
        item, = explain_rows([sample("探\t测器")])
        self.assertNotIn("设备", item["topics"])
