import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_review_cad as cad


class Plot(unittest.TestCase):
    setUp = cad.ReviewCAD.setUp
    view = cad.ReviewCAD.view

    def test_true_colour_and_hidden(self):
        lines = self.view(cad.line("A",(0,0),(10,10))+[62,1,420,0x123456]+
                          cad.line("B",(0,0),(10,10))+[60,1])["lines"]
        self.assertEqual(lines[0]["pen"]["rgb"], "#123456")
        self.assertTrue(all(l["pen"]["off"] or not l["usable"] for l in lines if l["edge"]=="B"))
        v=self.view(cad.line("A",(10,10),(20,20),layer="WIRE-X"),tables=[0,"LAYER",5,"4",2,"WIRE-X",70,0,62,-1])
        self.assertTrue(v["lines"][0]["pen"]["off"])

    def test_layer_and_explicit(self):
        v = self.view(cad.line("A",(0,0),(90,90))+[62,2,370,25,6,"DASHED"]+
                      cad.line("B",(0,0),(80,80),layer="WALL"),
                      tables=[0,"LAYER",5,"4",2,"WALL",70,0,62,1])
        self.assertEqual(v["pens"][0]["rgb"], "#ff0000")
        self.assertEqual(v["lines"][0]["pen"]["weight"],25)
        self.assertEqual(v["lines"][0]["pen"]["type"],"DASHED")

    def test_nested_byblock(self):
        blocks = cad.item("BLOCK","32",[2,"S",70,0,10,0,20,0],"31","0")
        blocks += cad.line("33",(0,0),(20,30),owner="31",layer="0")+[62,0]
        v = self.view(cad.item("INSERT","21",[2,"S",10,555,20,300,62,3],layer="0"),
                      blocks=blocks,tables=[0,"BLOCK_RECORD",5,"31",2,"S"])
        self.assertEqual(v["pens"][0]["rgb"],"#00ff00")


class Personal(unittest.TestCase):
    def setUp(self):
        import tempfile
        import zipfile
        import trial_boot
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).absolute()/'个人 资料'/('核量'*14)
        self.package=Path(tmp.name)/'程序.zip'
        self.boot=trial_boot.bootstrap
        self.sha=trial_boot.sha
        with zipfile.ZipFile(self.package,'x') as z:
            z.writestr('app/start','original')
            z.writestr('工作资料/甲/记录','seed')
        self.pin=self.sha(self.package)

    def open(self,fresh=False):
        return self.boot(self.package,self.pin,self.home,fresh)

    def test_history_survives_repair_and_restart(self):
        d=self.open()
        (d/'工作资料/甲/记录').write_bytes(b'mine')
        self.assertEqual(d,self.open())
        new=self.open(True)
        self.assertNotEqual(d,new)
        self.assertEqual((new/'工作资料/甲/记录').read_bytes(),b'seed')
        self.assertEqual((d/'工作资料/甲/记录').read_bytes(),b'mine')

    def test_damaged_source_rejected_without_overwrite(self):
        p=self.open()/'app/start'
        p.write_bytes(b'edited')
        with self.assertRaises(ValueError):self.open()
        self.assertEqual(p.read_bytes(),b'edited')
        self.assertEqual((self.open(True)/'app/start').read_bytes(),b'original')

    def test_missing_personal_version(self):
        (self.open()/'发行版本.txt').unlink()
        with self.assertRaises(FileNotFoundError):self.open()

    def test_release_mismatch(self):
        self.pin='a'*64
        with self.assertRaises(ValueError):self.open()
        self.assertFalse(self.home.exists())

    def test_archive_scope(self):
        import zipfile
        for name in ('a/../x','/x','a\\b','a:d','APP/Start'):
            with self.subTest(name=name):
                entry=zipfile.ZipInfo('test')
                entry.filename=name  # bypass host separator normalization on the writer
                with zipfile.ZipFile(self.package,'a') as z:z.writestr(entry,'x')
                self.pin=self.sha(self.package)
                with self.assertRaises(ValueError):self.open()
                self.setUp()

    def test_scene_bindings(self):
        from trial_seed import matches
        seed={'versions':{'甲':[{'cad':'a','floor':'4'},{'omit':['A']}]}}
        spec,receipt=seed['versions']['甲']
        self.assertTrue(matches(seed,'甲',spec,receipt))
        self.assertFalse(matches(seed,'乙',spec,receipt))
        self.assertFalse(matches(seed,'甲',dict(spec,floor='5'),receipt))
        self.assertFalse(matches(seed,'甲',spec,{'omit':[]}))

    def test_root_dependency_is_part_of_cache_key(self):
        from unittest.mock import patch
        import trial_seed
        base=self.home
        (base/'app').mkdir(parents=True)
        path=base/'evidence_identity.py'
        path.write_bytes(b'A')
        with patch.object(trial_seed,'digest',side_effect=lambda p: self.sha(p) if p.is_relative_to(base) else 'runtime'):
            stamp=trial_seed.environment(base)
            path.write_bytes(b'B')
            self.assertNotEqual(stamp,trial_seed.environment(base))
            path.unlink()
            self.assertNotEqual(stamp,trial_seed.environment(base))


class LocalConversion(unittest.TestCase):
    view=cad.ReviewCAD.view

    def setUp(self):
        import trial_convert as tc
        import threading
        from unittest.mock import patch
        cad.ReviewCAD.setUp(self)
        self.view(cad.sample(cad.item("TEXT","AA",[10,50,20,30,40,1,1,"X"])))
        self.root=self.path.parent
        (self.root/'draft.json').write_text('{}')
        d=self.root/'inputs'
        d.mkdir()
        self.dwg=d/'原件.dwg'
        self.dwg.write_bytes(b'AC1027not a real project')
        self.pin=tc.hashlib.sha256(self.dwg.read_bytes()).hexdigest()
        self.cancel=threading.Event()
        self.convert=lambda **k:tc.convert(self.root,self.dwg.name,k.get('pin',self.pin),
                       k.get('ok',True),lambda _:None,self.cancel)
        self.host=self.enterContext(patch.object(tc,'core',return_value=Path('mock')))
        self.launch=self.enterContext(patch.object(tc.subprocess,'Popen'))

    def test_mock_isolated(self):
        from unittest.mock import MagicMock
        def mock(cmd,**kw):
            self.assertNotIn(str(self.dwg),cmd)
            copy=Path(cmd[cmd.index('/i')+1])
            self.assertEqual(copy.read_bytes(),self.dwg.read_bytes())
            copy.write_bytes(b'host changes')
            (kw['cwd']/'result.dxf').write_bytes(self.path.read_bytes())
            proc=MagicMock()
            proc.__enter__.return_value.poll.return_value=0
            proc.__enter__.return_value.returncode=0
            return proc
        self.launch.side_effect=mock
        result=self.convert()
        self.assertEqual(result['texts'],1)
        self.assertIsNone(result['quantity'])
        self.assertIsNone(result['source_equivalence'])
        self.assertEqual(self.dwg.read_bytes(),b'AC1027not a real project')
        self.assertTrue((Path(result['path'])/'来源对照.txt').exists())

    def test_copy_refuses_wrong_source(self):
        for args in [{'ok':False},{'pin':'9'*64}]:
            with self.assertRaises(ValueError):self.convert(**args)
        self.host.return_value=None
        with self.assertRaises(ValueError):self.convert()
        self.launch.assert_not_called()

    def test_cancel_isolated(self):
        self.cancel.set()
        self.launch.return_value.__enter__.return_value.poll.return_value=None
        with self.assertRaisesRegex(ValueError,'停止'):self.convert()
        self.assertEqual(self.dwg.read_bytes(),b'AC1027not a real project')
