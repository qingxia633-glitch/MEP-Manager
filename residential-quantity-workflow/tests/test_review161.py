import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trial_app as app


class Transactions(unittest.TestCase):
    def batch(self,*ids,op='note'):
        return app.review_step([],dict(op='group161',items=[dict(op=op,id=i) for i in ids]),None,False)

    def test_repeat(self):
        with self.assertRaises(ValueError):
            self.batch('a','a')

    def test_empty(self):
        with self.assertRaises(ValueError):
            self.batch()

    def test_no_embedded_jump(self):
        with self.assertRaises(ValueError):
            self.batch('x',op='jump')

    def test_group_undo(self):
        e,actions,future=self.batch('a','b')
        self.assertEqual(len(actions),1)
        self.assertEqual([a['id'] for a in app.unfold161(actions)],['a','b'])
        def step(op,a,f):
            return app.review_step([dict(actions=a,future=f)],dict(op=op),None,False)[1:]
        a,f=step('undo',actions,future)
        self.assertEqual(a,[])
        self.assertEqual(step('redo',a,f),(actions,[]))

    def test_route_scope(self):
        h=dict(routes=[dict(id='a'),dict(id='b')],materials=[dict(route='a'),dict(route='b')])
        self.assertEqual(app.selection161(h,['b']),[dict(route='b')])
        for ids in ([],['x'],['a','a'],['a','x']):
            with self.assertRaises(ValueError):
                app.selection161(h,ids)

    def test_controls(self):
        page=app.page_bytes().decode()
        for key in ('scope161','progress161','box161','quick161','immediate161','guidance161','room161','precision161'):
            self.assertIn(key,page)

    def test_exact_export_and_independent_event(self):
        from tempfile import TemporaryDirectory
        from openpyxl import load_workbook
        def material(route,event,x):
            return dict(route=route,event=event,circuit='X1',sheet='plan',edge='wire',kind='端部',
                        spec='示例',unit='管米',m=x)
        h=dict(instance='原户',revision_id='rev',scope=dict(project='例',building='G',floor='8',layout='L'),
               routes=[dict(id='a',circuit='X1',sheet='plan',name='=材料')],
               materials=[material('a','e','1.111111111111111111111111111111'),
                          material(None,'f','0.2')])
        with TemporaryDirectory() as tmp:
            p=Path(tmp)
            app.export161(p,h,['a'],2,'X1')
            book=load_workbook(p/'所选线路.xlsx')
            self.assertEqual(book['选线汇总']['D2'].value,'1.311111111111111111111111111111')
            self.assertEqual(book.active['C3'].data_type,'s')
            book.close()
            app.export161(p,h,['a'],3)
            book=load_workbook(p/'所选线路.xlsx')
            self.assertEqual(book['选线汇总']['D2'].value,'1.111111111111111111111111111111')
            book.close()
            with self.assertRaises(ValueError):
                app.export161(p,h,['a'],3,'other')

    def test_practice_path_not_from_client(self):
        import threading
        with self.assertRaises(ValueError):
            app.dispatch(dict(action='open_practice',ticket='unknown',path='arbitrary'),None,threading.Event())

    def test_preferences(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        with TemporaryDirectory() as tmp, patch.object(app,'BUNDLE',Path(tmp)):
            app.prefs161(dict(pro=True,digits=4))
            self.assertTrue(app.prefs161()['pro'])
            for obj in (dict(digits=100),dict(height=-1),dict(amount=1),dict(pro='false')):
                with self.assertRaises(ValueError):
                    app.prefs161(obj)
            self.assertEqual(app.prefs161(),dict(pro=True,digits=4))

    def test_page_entrypoints(self):
        src=app.page_bytes().decode()
        for key in ('home','quit','openP','create','save','enter161','createCopyV','manageV'):
            self.assertEqual(src.count('function '+key+'()' if key=='save' else 'function '+key+'('),1,key)
