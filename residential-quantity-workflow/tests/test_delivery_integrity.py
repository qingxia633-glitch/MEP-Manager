import json
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from delivery_integrity import publish, replay, items, seal, check
from dwelling_input import digest_file
from dwelling_register import reconcile
from dwelling_pipeline import spatial, restore, tables, render
from test_power_components import example, run
from dwelling_events import ledger


class DeliveryProtocol(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dest=Path(t.name)/"new"
        self.fresh=self.dest.with_name("independent")
        self.fresh.mkdir()
        self.names={"space.json","ledger.json","report.json","核图计算书.html","runtime.json"}
        self.fill(self.fresh)

    def fill(self,d):
        for k in self.names:
            (d/k).write_text(json.dumps(dict(value="a",times={},steps={},capture={})),encoding="utf8")

    def make(self):
        with publish(self.dest) as folder:
            self.fill(folder)
            return seal(folder,self.names)

    def test_interrupted_side_table_never_published(self):
        from dwelling_pipeline import _write
        with self.assertRaisesRegex(ValueError,"staged bytes"), publish(self.dest) as path:
            generated={k:_write(path/k,"[]") for k in self.names}
            (path/"report.json").write_bytes(b"[")
            seal(path,self.names,generated)
        self.assertFalse(self.dest.exists())

    def test_review_refuses_fragment(self):
        from delivery_integrity import reviewed_package
        with publish(self.dest) as folder:
            (folder/"runtime.json").write_text('{"version":2,"scenario":"trial","mode":"data"}')
            pin=seal(folder,{"runtime.json"})
        with self.assertRaises(ValueError):
            reviewed_package(self.dest,pin)

    def test_valid_source_replay(self):
        replay(self.dest,self.make(),self.fresh,self.names)

    def test_duplicate_publication(self):
        receipt=self.make()
        with self.assertRaises(ValueError):
            self.make()
        check(self.dest,receipt)

    def test_interrupt_before_commit(self):
        with self.assertRaises(KeyboardInterrupt):
            with publish(self.dest) as folder:
                self.fill(folder)
                raise KeyboardInterrupt
        self.assertFalse(self.dest.exists())
        self.make()

    def test_parallel_publisher(self):
        fence=Barrier(2)
        def go(_):
            fence.wait()
            try:
                return self.make()
            except (ValueError,FileExistsError):
                return None
        with ThreadPoolExecutor(2) as pool:
            receipts=list(pool.map(go,range(2)))
        receipt,=[r for r in receipts if r]
        check(self.dest,receipt,self.names)

    def test_builder_or_archive_failure(self):
        for error in (OSError,PermissionError):
            with patch.object(ZipFile,"write",side_effect=error), self.assertRaises(error):
                self.make()
            self.assertFalse(self.dest.exists())

    def test_missing_selected_output(self):
        self.assertIn("人工对量模板.xlsx",items("trial","excel",False))
        self.assertNotIn("核图计算书.html",items("survey","data",False))
        with self.assertRaises(ValueError), publish(self.dest) as folder:
            self.fill(folder)
            seal(folder,items("trial","full",True))
        self.assertFalse(self.dest.exists())

    def test_corrupt_zip_and_receipt(self):
        r=self.make()
        with self.assertRaises(ValueError):
            check(self.dest,"0"*64)
        with ZipFile(self.dest/"核图包.zip","a") as z:
            z.writestr("extra","x")
        with self.assertRaises(ValueError):
            check(self.dest,r)

    def test_archive_cannot_attest_itself(self):
        for name in sorted(self.names):
            dest=self.dest.with_name(name+"-bad")
            with publish(dest) as folder:
                self.fill(folder)
                (folder/name).write_text(json.dumps(dict(value="b",times={},steps={},capture={})),encoding="utf8")
                pin=seal(folder,self.names)
            with self.assertRaisesRegex(ValueError,"replay mismatch"):
                replay(dest,pin,self.fresh,self.names)

    def test_empty_delivery(self):
        with self.assertRaises(ValueError), publish(self.dest):
            pass
        self.assertFalse(self.dest.exists())

    def test_display_does_not_attest(self):
        a=example()
        r=run(a)
        info=dict(request=a,graph=r["observation"],holds=[],traces={},witnesses={})
        result=ledger(a,r,[])
        cfg=dict(quantity=dict(slab_m="12",finish_m="12.10",upper_m="15",level_source="e"*64))
        space=spatial(info,result,cfg)
        self.assertEqual(restore(info,result,cfg,space)["verification"],"display_only")
        body=tables(info,result,[])
        self.assertIn("单页未核验",render(body,info))
        reconcile(body,space)
        body["materials"][0]["core"]="altered"
        with self.assertRaises(ValueError):
            reconcile(body,space)

    def test_simultaneous_level_and_cell_change(self):
        a=example()
        info=dict(request=a,traces={},witnesses={})
        cfg=dict(quantity=dict(slab_m="12",finish_m="12.10",upper_m="16",level_source="e"*64,
            cells=dict(section=[{},dict(text="12.10"),dict(text="3000")],check=[{},dict(text="12"),dict(text="16")],
                       structure=[{},dict(text="12")])))
        with self.assertRaises(ValueError):
            restore(info,None,cfg,spatial(info,None,cfg))
