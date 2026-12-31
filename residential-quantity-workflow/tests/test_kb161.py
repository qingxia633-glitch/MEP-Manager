"""Anonymous drawings only. Direct tests for case recovery, reuse and book comparison."""
import base64
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import experience16 as ex
import learning16 as learn
import reconcile16 as recon
import test_experience16 as fixtures


class Reuse(unittest.TestCase):
    setUp = fixtures.Personal.setUp
    fixture = fixtures.Personal.fixture

    def test_explicit_height_disagrees(self):
        from manual_quantity import update
        for k in ('mount','installation_attributes'):
            h,v=self.fixture()
            h['equipment'][1][k]=['底边距完成面0.75m']
            before=deepcopy(h)
            with self.assertRaises(ValueError):
                update(h,{},v)
            self.assertEqual(h,before)

    def test_local_override_must_not_be_overwritten(self):
        from manual_quantity import update
        h,v=self.fixture()
        update(h,{},dict(v,op='mount_rule',id='b',mode='single',height='1.5'))
        with self.assertRaises(ValueError):
            update(h,{},v)
        self.assertEqual(h['mount_rules']['b']['height_m'],'1.5')

    def test_tampered_automatic(self):
        file=self.lib.backup()
        body=json.loads(Path(file['path']).read_bytes())
        row=body['rows'][0]
        value=dict(json.loads(row[1]),auto=True)
        row[1]=ex.canonical(value)
        row[2]=ex.stamp([ex.EMPTY,value])
        target=self.lib.root/(file['name'][:20]+ex.stamp(body)[:12]+'.case16')
        target.write_text(ex.canonical(body),encoding='utf8')
        with self.assertRaises(ValueError):
            self.lib.restore(target.name)
        self.assertFalse(self.lib.history(self.uid)[0]['auto'])

    def test_repeating_an_edit_is_not_new_learning(self):
        for _ in range(2):
            seen=learn.record(self.lib,'desk',self.scope,[{'op':'mount_rule'}],'mount_rule',{},dict(s=1))
        self.assertFalse(seen)

    def test_recommendation_scope_and_blockers(self):
        h,v=self.fixture()
        h['scope'].update(project='示例',dxf='old')
        device=h['equipment'][0]
        source=dict(device=device,key='key',revision='rev',target='a')
        learn.record(self.lib,'desk',learn.scope_of(h),[v],'batch_mount',{},source)
        query=h['equipment'][1]
        def read():
            return learn.references(self.lib,h,query)
        self.assertEqual(read()['height'],'0.9')
        h['scope']['project']='新项目'
        self.assertIsNone(read()['height'])
        h['scope']['project']='示例'
        query['mount']=['底边距完成面0.75m']
        self.assertIsNone(read()['height'])
        self.assertTrue(read()['warnings'])
        query.pop('mount')
        learn.record(self.lib,'desk',learn.scope_of(h),[],'undo',{},source)
        self.assertIsNone(read()['height'])
        learn.record(self.lib,'desk',learn.scope_of(h),[v],'redo',{},source)
        self.assertEqual(read()['height'],'0.9')


    def test_group_is_one_learning(self):
        first=dict(op='note',id='r1',status='备注',reason='同类提醒')
        group=dict(op='group161',items=[first,dict(first,id='r2')],reason='同类提醒')
        h=dict(scope=self.scope,instance='A',adjustments=group['items'],_actions16=[group],
               log=[dict(edit=group,delta={})],key='k',revision_id='rev',version='version',uid='uid',equipment=[],routes=[])
        learn.capture(self.work,dict(action='apply_change'),h)
        result=self.lib.listing(group='本次学习')
        self.assertEqual(result['total'],1)
        self.assertEqual(result['rows'][0]['facts']['after'],group)

    def test_history_recommendation(self):
        h,v=self.fixture()
        d=h['equipment'][0]
        origin=ex.entry('symbol','插座图例','卧室图示',dict(entity=d['id'],sha256='e'*64),
                        self.scope,dict(device=d),'图形识别','D')
        self.lib.migrate([origin],'immutable')
        target=dict(d,category='',uid='T')
        self.assertEqual(learn.references(self.lib,h,target)['category'],'插座')
        self.assertFalse(learn.references(self.lib,h,dict(target,legend='非标'))['category'])
        self.assertFalse(learn.references(self.lib,h,dict(target,category='开关'))['category'])
        self.lib.change(origin['id'],1,'enable',False)
        self.assertFalse(learn.references(self.lib,h,target)['category'])


    def test_feedback_cannot_accept_individual_ruling_in_another_project(self):
        with self.assertRaises(ValueError):
            self.lib.feedback(self.uid,1,dict(self.scope,project='new'),True,'超出项目')

    def test_conflicting_seed_restore_does_not_switch_active_library(self):
        import gzip
        app=self.work/'app'
        app.mkdir()
        file=self.lib.backup()
        body=json.loads(Path(file['path']).read_bytes())
        row=body['rows'][0]
        value=dict(json.loads(row[1]),text='冲突的规则来源')
        row[1]=ex.canonical(value)
        row[2]=ex.stamp([ex.EMPTY,value])
        target=self.lib.root/(file['name'][:20]+ex.stamp(body)[:12]+'.case16')
        target.write_text(ex.canonical(body),encoding='utf8')
        seed=dict(rows=[self.row],batch=ex.stamp([self.row]))
        (app/'seed.gz').write_bytes(gzip.compress(ex.canonical(seed).encode()))
        with self.assertRaises(ValueError):
            learn.handle(self.work,dict(mode='restore',name=target.name))
        self.assertEqual(learn.library(self.work)[0].root,self.lib.root)

    def test_engineering_feedback_excludes_held_case(self):
        row=ex.entry('f','待核','插座高度',{'source':'测试'},self.scope,{},grade='F')
        self.lib.migrate([row],'held')
        with self.assertRaises(ValueError):
            self.lib.feedback(row['id'],1,self.scope,True,'缺少裁定')



    def test_old_user_directory_is_not_opened(self):
        self.assertEqual(self.lib.root,self.root/'工程经验-V1.6A.1')
        self.assertFalse((self.root/'工程经验').exists())

    def test_import_old_format_without_overwriting(self):
        legacy=ex.Library(self.root/'历史副本')
        legacy.migrate([self.row],'legacy')
        base=legacy.backup()
        legacy.change(self.uid,1,'note','旧版个人说明')
        inc=legacy.backup(True)
        before=self.lib.db.read_bytes()
        for b in (base,inc):
            (self.lib.root/b['name']).write_bytes(Path(b['path']).read_bytes())
        restored=learn.handle(self.work,dict(mode='restore',name=inc['name']))
        self.assertNotEqual(restored['root'],str(self.lib.root))
        self.assertEqual(learn.library(self.work)[0].history(self.uid)[0]['note'],'旧版个人说明')
        self.assertEqual(self.lib.db.read_bytes(),before)

    def test_v1_sqlite_upgrade_in_place_in_test_only(self):
        import sqlite3
        with sqlite3.connect(self.lib.db) as db:
            db.execute('DROP VIEW latest')
            db.execute('PRAGMA user_version=1')
        db.close()
        self.assertEqual(self.lib.listing()['total'],1)
        with self.lib.open() as db:
            self.assertEqual(db.execute('PRAGMA user_version').fetchone(),(2,))



    def symbol(self,key,grade='D',category='图形识别',kind='插座'):
        h,_=self.fixture()
        d=dict(h['equipment'][0],category=kind)
        item=ex.entry(key,'同图例历史','相同型号核查',dict(entity=d['id'],sha256='a'*64),
                      self.scope,dict(device=d),category,grade)
        self.lib.migrate([item],key)
        return item

    def test_historical_error_cannot_be_a_category_hint(self):
        h,_=self.fixture()
        self.symbol('err','E')
        found=learn.references(self.lib,h,dict(h['equipment'][0],category=''))
        self.assertIsNone(found['category'])
        self.assertTrue(found['warnings'])
        self.assertFalse(found['automatic'])

    def test_history_error_precedes_positive_and_scoped_height(self):
        h,v=self.fixture()
        h['scope'].update(project='项目',dxf='图')
        d=h['equipment'][0]
        learn.record(self.lib,'desk',learn.scope_of(h),[v],'batch_mount',{},dict(device=d))
        self.symbol('valid')
        error=self.symbol('error','E','错误案例')
        def read():
            return learn.references(self.lib,h,h['equipment'][1])
        self.assertIsNone(read()['category'])
        self.assertIsNone(read()['height'])
        self.lib.change(error['id'],1,'enable',False)
        self.assertEqual((read()['category'],read()['height']),('插座','0.9'))
        self.lib.change(error['id'],2,'revert',1)
        self.assertIsNone(read()['height'])

    def test_failure_record_blocks_even_with_candidate_grade(self):
        h,_=self.fixture()
        self.symbol('yes')
        self.symbol('conflict','D','冲突失效')
        found=learn.references(self.lib,h,dict(h['equipment'][1],category=''))
        self.assertTrue(found['warnings'])
        self.assertIsNone(found['category'])

    def test_retract_redo_personal_error(self):
        h,_=self.fixture()
        h['scope'].update(project='项目',dxf='图')
        d=h['equipment'][0]
        edit=dict(op='device_move',mode='exclude',id=d['uid'])
        self.symbol('case')
        for op,seq,want in [('device_move',[edit],None),('undo',[],'插座'),('redo',[edit],None)]:
            learn.record(self.lib,'desk',learn.scope_of(h),seq,op,{},dict(device=d))
            self.assertEqual(learn.references(self.lib,h,h['equipment'][1])['category'],want)

    def test_error_type_cannot_be_accepted_as_candidate(self):
        row=self.symbol('typed','D','错误案例')
        self.assertTrue(learn.advise(self.lib,self.scope,'相同型号')[0]['caution'])
        with self.assertRaises(ValueError):
            self.lib.feedback(row['id'],1,self.scope,True,'尝试当作正常提示')

    def test_two_active_categories_conflict(self):
        h,_=self.fixture()
        self.symbol('one')
        self.symbol('two',kind='开关')
        self.assertIsNone(learn.references(self.lib,h,dict(h['equipment'][0],category=''))['category'])


def row(n='2',**kw):
    return dict(dict(工程='甲',户型='东',回路='WL1',图号='T',来源编号='i',规格='BV',单位='米',数量=n,出处='清单1'),**kw)


class Comparison(unittest.TestCase):
    def test_project(self):
        rows=recon.compare([row()],[row(工程='乙')])['明细']
        self.assertEqual(len(rows),2)
        self.assertTrue(all(x['正确数量']=='0' for x in rows))

    def test_repeated_detail(self):
        def legacy(n):
            d=row(n)
            d.pop('工程')
            return d
        data=recon.compare([legacy('1'),legacy('3')],[legacy('2'),legacy('2')])
        self.assertGreater(int(data['总量'][0]['绝对差额']),0)
        self.assertTrue(all(not (x['左行'] and x['右行']) for x in data['明细']))
        for col in ('左行','右行'):
            self.assertEqual(sorted(i for x in data['明细'] for i in x[col]),[0,1])

    def test_decimal_and_recall(self):
        orig=row('1500',单位='毫米')
        data=recon.compare([orig],[row()])['总量'][0]
        self.assertEqual((data['正确数量'],data['正确数量召回率'],data['绝对差额']),('1.5','75%','0.5'))
        self.assertEqual(orig['数量'],'1500')
        self.assertIsNone(recon.compare([row()],[row('0')])['总量'][0]['正确数量召回率'])

    def test_provenance(self):
        s=recon.compare([row()],[row(出处='')],sources=list(recon.SOURCES[1:3]))['明细'][0]
        self.assertIn('来源',s['状态'])
        self.assertIsNone(s['正确数量召回率'])

    def test_units_separate(self):
        a=recon.compare([row(单位='根')],[row(单位='单线米')])
        self.assertEqual(len(a['总量']),2)
        self.assertTrue(all(i['正确数量']=='0' for i in a['总量']))

    def test_adjustment(self):
        a=row('-1.5',调整依据='撤回原增量')
        data=recon.compare([a],[row('-1',调整依据='撤回原增量')])['总量'][0]
        self.assertEqual(data['绝对差额'],'0.5')
        self.assertIsNone(data['正确数量召回率'])
        with self.assertRaises(ValueError):
            recon.compare([row('-1')],[row()])

    def test_multisheet(self):
        from openpyxl import Workbook
        book=Workbook()
        book.active.title='前言'
        s=book.create_sheet('复核')
        s.merge_cells('A1:C1')
        s['A1']='清册'
        s.append(['型号规格','计量单位','工程量'])
        s.append(['PC','毫米',0])
        s.append(['PC','毫米','=SUM(C3)'])
        out=io.BytesIO()
        book.save(out)
        d=dict(op='read',file=base64.b64encode(out.getvalue()).decode(),sheet='复核')
        self.assertEqual(recon.dispatch(dict(d,preview=True))['header'],2)
        with self.assertRaisesRegex(ValueError,'公式'):
            recon.dispatch(d)
