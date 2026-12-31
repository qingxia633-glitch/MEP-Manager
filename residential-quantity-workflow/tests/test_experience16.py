"""Public workbench and journal regressions. No user profile or project access."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import os
import tempfile
import unittest
from unittest.mock import patch

from experience16 import Library, entry, stamp
from learning16 import advise, relation, record, contour, capture, roots, library, handle


class Personal(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        env=patch.dict(os.environ,CAD4_TEST_HOME=t.name,CAD4_AUTOTEST='1',CAD4_FROZEN='')
        env.start()
        self.addCleanup(env.stop)
        self.work=self.root/'我的核量台-test'
        self.work.mkdir()
        (self.work/'发行版本.txt').write_text('session')
        self.lib=library(self.work)[0]
        self.scope=dict(project='demo',sheet='A',contract='left',target='a')
        self.row=entry('a','端部','插座安装高度',dict(hash='test'),self.scope,{},'安装高度','C')
        self.lib.migrate([self.row],'test')
        self.uid=self.row['id']

    def test_duplicate_origin(self):
        self.assertEqual(self.lib.migrate([self.row],'test'),0)
        self.assertEqual(self.lib.migrate([self.row],'test2'),0)
        self.assertEqual(len(self.lib.history(self.uid)),1)

    def test_batch_rollback(self):
        with self.assertRaises(ValueError):
            self.lib.migrate([dict(self.row,id='b'),dict(self.row,text='改动')],'second')
        self.assertFalse(self.lib.history('b'))

    def test_interruption(self):
        with self.assertRaises(OSError):
            with self.lib.open() as db:
                self.lib.append(db,self.row,'失败')
                raise OSError()
        self.assertEqual(len(self.lib.history(self.uid)),1)

    def test_incremental(self):
        a=self.lib.backup()
        self.lib.change(self.uid,1,'note','新注释')
        b=self.lib.backup(True)
        self.assertEqual((b['parent'],b['changes']),(a['name'],1))
        restored=self.lib.restore(b['name'])
        self.assertEqual(Library(restored['root']).history(self.uid),self.lib.history(self.uid))

    def test_corrupt_parent(self):
        a=self.lib.backup()
        b=self.lib.backup(True)
        Path(a['path']).write_bytes(b'{}')
        with self.assertRaises(ValueError):
            self.lib.restore(b['name'])

    def test_stale_version(self):
        self.lib.change(self.uid,1,'enable',False)
        with self.assertRaises(ValueError):self.lib.change(self.uid,1,'note','过期')
        self.assertFalse(advise(self.lib,self.scope,'插座'))
        self.lib.change(self.uid,2,'revert',1)
        self.assertTrue(advise(self.lib,self.scope,'插座'))

    def test_cross_contract(self):
        self.lib.migrate([dict(self.row,category='合同规则',id='c',text='另一合同')],'contract')
        self.assertFalse(advise(self.lib,dict(self.scope,contract='b'),'合同'))

    def test_cross_project_never_promotes(self):
        v=advise(self.lib,dict(self.scope,project='other'),'安装')[0]
        self.assertFalse(v['automatic'])
        self.assertIn('project',v['unverified'])
        self.assertIsNone(v['delta'])

    def test_scope_feedback(self):
        self.lib.feedback(self.uid,1,self.scope,False,'回路不符')
        self.assertFalse(advise(self.lib,self.scope,'插座'))
        self.assertTrue(advise(self.lib,dict(self.scope,target='b'),'插座'))
        self.assertEqual(self.lib.history(self.uid)[0]['corrections'],1)

    def test_renew_rejection(self):
        r=self.lib.feedback(self.uid,1,self.scope,False,'错户')
        self.lib.change(r['id'],1,'enable',False)
        self.assertTrue(advise(self.lib,self.scope,'插座'))
        self.lib.feedback(self.uid,2,self.scope,False,'错户')
        self.assertFalse(advise(self.lib,self.scope,'插座'))

    def test_history_fork(self):
        for a,b in [('A',1),('C',3)]:
            record(self.lib,'space',self.scope,[dict(op=a),dict(op='B')],'B',b,dict(s=1))
        active=[r for r in self.lib.listing(group='本次学习')['rows'] if r['active']]
        self.assertEqual([r['facts']['delta'] for r in active],[3])

    def test_preview_sketch(self):
        capture(self.work,dict(action='apply_change'),dict(scope=self.scope,instance='I',
            adjustments=[dict(op='sketch')],log=[dict(edit=dict(op='sketch'),delta=0)],
            key='1',revision_id='rev',version='v1',uid='a',equipment=[],routes=[]))
        self.assertEqual(self.lib.listing()['total'],1)

    def test_disable_feedback(self):
        self.lib.toggle(False)
        with self.assertRaises(ValueError):self.lib.feedback(self.uid,1,self.scope,True,'不写入')

    def test_enable_cannot_revive_undo(self):
        for op,seq in [('mount_rule',[dict(height='1')]),('undo',[])]:
            record(self.lib,'k',self.scope,seq,op,{},dict(s=1))
        v=self.lib.listing(group='本次学习')['rows'][0]
        self.assertFalse(self.lib.change(v['id'],2,'enable',True)['active'])

    def test_retry_same_saved_operation(self):
        for _ in range(2):
            record(self.lib,'x',self.scope,[dict(op='mount_rule')],'mount_rule',{},dict(s=1))
        self.assertEqual(self.lib.listing(group='本次学习')['rows'][0]['version'],1)

    def test_idempotent_replay(self):
        for op,seq in [('mount_rule',[dict(height='1')]),('undo',[]),('redo',[dict(height='1')]),('redo',[dict(height='1')])]:
            record(self.lib,'k',self.scope,seq,op,{},dict(s=1))
        v=self.lib.listing(group='本次学习')['rows'][0]
        self.assertTrue(v['active'])
        self.assertEqual((v['version'],v['uses'],v['grade']),(3,0,'D'))

    def test_opt_out(self):
        self.lib.toggle(False)
        self.assertFalse(record(self.lib,'k',self.scope,[{}],'device',{},dict(s=1)))
        self.assertEqual(self.lib.listing()['total'],1)

    def test_preview_no_learning(self):
        capture(self.work,dict(action='preview_change'),{})
        self.assertEqual(self.lib.listing()['total'],1)

    def test_mirror_not_a_second_install(self):
        capture(self.work,dict(action='apply_change'),dict(mirror=True))
        self.assertEqual(self.lib.listing()['total'],1)

    def test_floor_mirror(self):
        r=dict(instance='r',selection=self.scope)
        v=dict(homes=[r,dict(r,instance='m',mirror=True)],token='a',initial_choice=dict(choices=dict(r={},m={})),
               revisions=[dict(choices=dict(r={},m=dict(edit='镜像'))) ],cursor=1)
        capture(self.work,dict(action='estimate_floor_save',key='k'),v)
        self.assertEqual(self.lib.listing()['total'],1)

    def test_practice(self):
        f=self.root/'练习副本-1'
        self.assertFalse(roots(f)[1])
        self.assertNotEqual(roots(f)[0],roots(self.work)[0])
        with self.assertRaises(ValueError):handle(f,dict(mode='backup'))

    def test_frozen(self):
        with patch.dict(os.environ,CAD4_FROZEN='K0'):
            self.assertFalse(roots(self.work)[1])
            self.assertEqual(handle(self.work,dict(mode='list'))['total'],0)
            with self.assertRaises(ValueError):handle(self.work,dict(mode='toggle',on=True))

    def test_duplicate_projection(self):
        a=dict(model='same',uid='F',shape=[1])
        self.assertEqual(relation(a,a)['state'],'需要人工复核')

    def test_different_rating(self):
        a=dict(model='socket',legend='双孔',category='插座',attributes=['16A'])
        self.assertEqual(relation(a,dict(a,attributes=['10A']))['state'],'存在冲突')

    def fixture(self):
        def item(i):
            return dict(uid=i,id=i,category='插座',model='socket',legend='五孔',legend_id='ok',
                        sheet='plan',area='H',conditional=1,decision='原独立审核')
        view=dict(sheet='plan',devices=[dict(id=i,area='H',local=[j*900,0],layer='E') for j,i in enumerate('ab')],
                  texts=[],strokes=[])
        h=dict(scope=dict(sheet='plan',layout='H'),mirror=False,routes=[],events=[],equipment=[item(i) for i in 'ab'],
               drawing=dict(views=[view]),levels=dict(slab_m='-0.1',finish_m='0'))
        v=dict(op='batch_mount',id='a',ids=['a','b'],confirmed=True,reason='按图复核',height='0.9',point='底边',datum='完成面')
        return h,v

    def test_batch_accept(self):
        from manual_quantity import update
        h,v=self.fixture()
        update(h,{},v)
        self.assertEqual(set(h['mount_rules']),{'a','b'})

    def test_batch_foreign_layer(self):
        from manual_quantity import update
        h,v=self.fixture()
        h['drawing']['views'][0]['devices'][1]['layer']='other'
        with self.assertRaises(ValueError):update(h,{},v)
        self.assertNotIn('mount_rules',h)

    def test_batch_local_exception(self):
        from manual_quantity import update
        h,v=self.fixture()
        update(h,{},dict(v,op='mount_rule',mode='single',id='b',slab='-0.35',finish='-0.2'))
        with self.assertRaises(ValueError):update(h,{},v)
        self.assertEqual(set(h['mount_rules']),{'b'})

    def test_normalize_primitives(self):
        import math
        for kind in ['line','arc','circle']:
            a=contour([dict(kind=kind,points=[[1,0]],radius=1)],[0,0])
            b=contour([dict(kind=kind,points=[[2,0]],radius=2)],[2,2],2,math.pi/2,True)
            self.assertEqual(a,b)
