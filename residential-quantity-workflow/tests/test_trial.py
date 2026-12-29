import unittest,sys,json,tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trial_app as app
class LocalTrial(unittest.TestCase):
    def test_single_source_file(self):
        for name in ('../A.dxf','file:D.dxf','x.exe','/E.dxf','a/b.json','a\\c.dwg','CON.dxf'):
            with self.subTest(name=name),self.assertRaises(ValueError):
                app.filename(name)
        self.assertEqual(app.filename('楼层 1.dxf'),'楼层 1.dxf')
    def test_content_and_membership(self):
        with tempfile.TemporaryDirectory() as t:
            d=Path(t)
            (d/'A.dxf').write_bytes(b'abc')
            pin=app.inputs(d)
            (d/'A.dxf').write_bytes(b'abc1')
            self.assertNotEqual(pin,app.inputs(d))
            (d/'a').mkdir()
            with self.assertRaises(ValueError):app.inputs(d)
    def test_selection_only_removes(self):
        for bad in ([3],[1,1],[True],[0]):
            with self.assertRaises(ValueError):app.subset([1,2],bad)
        self.assertEqual(app.subset([1,2],[2]),[1])
    def test_changes(self):
        self.assertEqual(app.changes({'管':'0.4'},{'管':'0.3','线':'1'}),{'管':'0.1','线':'-1'})

    def test_reopening_requires_explicit_scope(self):
        scope={'floor':'1','dwelling':'A'}
        for k in scope:
            with self.subTest(k=k),self.assertRaises(ValueError):
                app.assert_scope({'scope':dict(scope,**{k:'2'})},scope)
        app.assert_scope({'scope':scope},scope)

    def test_version_identifies_both_source_and_result(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)
            obj={'status':'surveyed','formal_quantity':None}
            app.write(p/'survey.json',obj)
            with self.assertRaises(ValueError):app.read_survey(p,{'x':1})
            app.write(p/'index.json',dict(inputs=app.key_of({'x':1}),survey=app.key_of(obj)))
            self.assertEqual(app.read_survey(p,{'x':1}),obj)
            (p/'survey.json').write_text('{"formal_quantity":1}',encoding='utf8')
            with self.assertRaises(ValueError):app.read_survey(p,{'x':1})
    def test_export_dependencies(self):
        from unittest.mock import patch
        with patch.object(app,'EXCEL',Path('absent.exe')):
            self.assertFalse(app.excel_ready())

    def test_cancelled_publication(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)/'new'
            with self.assertRaises(InterruptedError):
                with app.publish(root) as p:
                    app.write(p/'partial.json',{})
                    raise InterruptedError
            self.assertFalse(root.exists())

    def test_export_cannot_sign_a_standalone_archive(self):
        with tempfile.TemporaryDirectory()as t:
            d=Path(t)
            with self.assertRaises(ValueError):
                app.export(d,'a'*16,d/'copy')
            self.assertFalse((d/'copy').exists())

class WindowsNames(unittest.TestCase):
    def test_device_stems_even_on_posix(self):
        from unittest.mock import patch
        from pathlib import PurePosixPath
        with patch.object(app,'Path',PurePosixPath):
            for name in ('CON.dxf','AUX.json','nul.dwg','COM1.dxf','LPT9.dxf',
                         'con .a.dxf','pRn.旧.JSON','COM¹.DWG','lpt².dxf','CONIN$.json','CONOUT$.dwg'):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    app.filename(name)

    def test_legal_names(self):
        for name in ('四层 强电.DxF','B 户 施工图.v2.JSON','NUL设备.dwg','com10.dxf','lpt0.json','a.b.dxf'):
            self.assertEqual(app.filename(name),name)

    def test_conflicting_upload(self):
        from unittest.mock import patch
        from io import BytesIO
        with tempfile.TemporaryDirectory() as tmp,patch.object(app,'RUNS',Path(tmp)):
            key=app.create(dict(name='测试',building='北栋',floor='3',layout='甲'))['key']
            app.upload(key,'图A.Dxf',BytesIO(b'old'),3)
            with self.assertRaisesRegex((ValueError,FileExistsError),'同名'):
                app.upload(key,'图a.dxf',BytesIO(b'new'),3)
            self.assertEqual((Path(tmp)/key/'inputs'/'图A.Dxf').read_bytes(),b'old')


class Recalculation(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.record={'omit':[2]}
        self.rows=[dict(id='a'*16)]
        for name,value in [('project',(Path('project'),{'ready':True})),('history',self.rows),
                           ('restored',(None,self.record,None))]:
            self.enterContext(patch.object(app,name,return_value=value))
        self.execute=self.enterContext(patch.object(app,'calculate',return_value={'id':'next'}))

    def run_request(self,**kwargs):
        app.dispatch(dict(action='run',latest='a'*16,**kwargs),lambda _:None,None)
        return self.execute.call_args.args[2]

    def test_defaults_preserve_deferral(self):
        self.assertEqual(self.run_request(mode='continue'),[2])

    def test_no_silent_reset(self):
        with self.assertRaises(ValueError):
            self.run_request(omit=[])
        self.execute.assert_not_called()

    def test_explicit_baseline(self):
        self.assertEqual(self.run_request(mode='baseline',confirm=True),[])
        with self.assertRaises(ValueError):
            self.run_request(mode='baseline',confirm=1)

    def test_historical_selection_changes_only_one(self):
        self.assertEqual(self.run_request(mode='toggle',device=3,defer=True),[2,3])
        self.assertEqual(self.run_request(mode='toggle',device=2,defer=False),[])
        self.assertEqual(self.record['omit'],[2])

    def test_no_op_or_ambiguous_toggle(self):
        for n,state in ((2,True),(3,False),(True,True),(3,'false')):
            with self.subTest(n=n,state=state), self.assertRaises(ValueError):
                self.run_request(mode='toggle',device=n,defer=state)

    def test_stale_page(self):
        self.rows[0]['id']='b'*16
        with self.assertRaisesRegex(ValueError,'最新'):
            self.run_request(mode='continue')
        self.execute.assert_not_called()

    def test_confirm_first_run(self):
        self.rows.clear()
        app.dispatch(dict(action='run',latest=None,mode='continue'),lambda _:None,None)
        self.assertEqual(self.execute.call_args.args[2],[])

    def test_export_link_is_scoped(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp,patch.object(app.os,'startfile',create=True) as start:
            p=Path(tmp)
            dest=p/'导出'/('b'*16)
            dest.mkdir(parents=True)
            app.write(dest/'回执.json',dict(receipt='xyz'))
            with patch.object(app,'project',return_value=(p,dict(ready=True))):
                for name in ('..','a'*16,'b'*16):
                    with self.assertRaises(ValueError):
                        app.dispatch(dict(action='open_export',destination=name,version='a'*16),lambda _:None,None)
                start.assert_not_called()
                self.record['receipt']='xyz'
                app.dispatch(dict(action='open_export',destination='b'*16,version='a'*16),lambda _:None,None)
                start.assert_called_once_with(dest)

    def test_reset_replays_latest(self):
        from unittest.mock import patch
        with patch.object(app,'restored',side_effect=ValueError('回执无效')):
            with self.assertRaisesRegex(ValueError,'回执'):
                self.run_request(mode='baseline',confirm=True)
            self.execute.assert_not_called()


class VersionChain(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.a,self.b='a'*16,'b'*16
        self.add(self.a,None,200)

    def add(self,k,prev,t):
        p=self.root/'history'/k
        p.mkdir(parents=True)
        app.write(p/'index.json',dict(previous=prev,time=t,omit=[1]))

    def test_clock_rollback(self):
        self.add(self.b,self.a,100)
        self.assertEqual([x['id'] for x in app.history(self.root)],[self.b,self.a])

    def test_missing_index(self):
        (self.root/'history'/self.b).mkdir()
        with self.assertRaises(ValueError):app.history(self.root)

    def test_ambiguous_latest(self):
        self.add(self.b,None,300)
        with self.assertRaises(ValueError):app.history(self.root)

    def test_missing_parent(self):
        self.add(self.b,'e'*16,300)
        with self.assertRaises(ValueError):app.history(self.root)

    def test_incomplete_upload(self):
        from unittest.mock import patch
        from io import BytesIO
        with patch.object(app,'RUNS',self.root):
            key=app.create(dict(name='测试',building='楼',layout='甲',floor='一'))['key']
            with self.assertRaises(ValueError):app.upload(key,'A.dxf',BytesIO(b'a'),2)
            self.assertFalse((self.root/key/'inputs'/'A.dxf').exists())
