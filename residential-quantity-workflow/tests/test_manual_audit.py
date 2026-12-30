"""Synthetic manual edits via the same make, desk and export boundaries used by the app."""
from decimal import Decimal as D
from copy import deepcopy
import json
from pathlib import Path
import sys
from threading import Event
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from review_delivery import export, INDEX
from review_routes import make
from socket_budget import key_of
import trial_app


class ManualAudit(unittest.TestCase):
    def setUp(self):
        scope = dict(project='合成', building='A', floor='1', revision='A', snapshot='s1',
                     unit='mm', frame='f', sheet='S1', dwelling='D1', panel='P1',
                     panel_ref='P1', parent=[], layout='A', dxf='synthetic.dxf')
        def line(n):
            local = [[200,n*100], [1200,n*100]]
            return dict(sheet='S1', edge=f'E{n}', id=f'line{n}', group=f'g{n}', branch=f'g{n}',
                        contacts=[[],[]], area='A', length=1, local=local,
                        native=[p+[0] for p in local], usable=True, curved=False, branch_area='A')
        view = dict(lines=[line(1),line(2)], sheet='S1', kind='平面', origin=[10,10],
                    gaps=[], frame='f', scale=1, strokes=[], texts=[])
        self.drawing = dict(snapshot='s1', dxf=scope['dxf'], views=[view],
                            plans={'A':[[0,0],[10000,0],[10000,10000],[0,10000]]})
        row = dict(event='id1', circuit='C', edge='E1', device=None, kind='水平', sheet='S1',
                   rule='合成', spec='SC20', core=None, unit='管米', m='1')
        event = dict(id='id1', kind='horizontal', edge='E1', circuit='C', device=None,
                     scope=key_of(scope), material=key_of([row]), design=dict(kind='水平',edge='E1',m='1'))
        self.report = dict(scope=scope, materials=[dict(row,members=['E1'])], events=[event],
                           totals={'SC20':'1'}, circuits=[dict(panel='P1',code='C',method='FC')],
                           equipment=[], lines=[line(1)], issues=[], state='隔离条件分量',
                           revision='residential-delivery-v2', aggregatable=False, total=None,
                           formal=None, installed=None, procurement=None, actual_panel_allowance=None,
                           formal_coverage=None)
        self.native, self.missing = [r['id'] for r in self.build()['routes']]
        self.change = dict(op='manual', id=self.native, reason='合成审核', code='C', sheet='S1',
                           confirmed=True, pipe='SC25', wire='BV 4mm²', pipes=2, cores=3,
                           method='FC', rise='1', steps=['-0.5','0.25'], allowance='0.6')
        self.draw = dict(self.change, id='1'*32, points=[[200,300],[3200,4300]], name='合成补画')

    def build(self, *actions):
        return make(self.report, self.drawing, False, None, list(actions))

    def readback(self, h):
        with TemporaryDirectory() as folder:
            export(Path(folder), [h])
            return json.loads((Path(folder)/INDEX).read_text(encoding='utf8'))['homes'][0]

    def test_all_parts_or_reject(self):
        for op in ('remove_quantity','restore_line'):
            action = dict(op=op, id=self.native, reason='核对')
            with self.subTest(op=op), self.assertRaises(ValueError):
                self.build(self.change, dict(action, horizontal_only=True))
            h = self.build(self.change, action)
            self.assertEqual(h['totals'], {} if op=='remove_quantity' else {'SC20':'1'})
            self.assertEqual(self.readback(h)['materials'], h['materials'])

    def test_missing_not_granted_by_exclusion(self):
        exclude = dict(op='remove_quantity', id=self.missing, reason='漏收排除')
        for actions in ([], [exclude]):
            with self.subTest(actions=actions), self.assertRaises(ValueError):
                self.build(*actions, dict(self.change, id=self.missing))
        self.assertEqual(D(self.build(exclude, self.change)['totals']['SC25']), D('5.50'))

    def test_diagonal_export(self):
        h = self.build(dict(self.draw, points=[[200,300],[1200,1300]]))
        saved = self.readback(h)
        seg = saved['routes'][-1]['segments'][0]
        self.assertLess(abs(D(seg['m']) - D(2).sqrt()), D('1e-26'))
        self.assertEqual(saved['manual_paths'][0]['world_mm'], [[210,310,None],[1210,1310,None]])

    def test_multiplicity_and_wire_only_reserve(self):
        h = self.build(self.draw)
        # Two pipes over 5 + 1 + 0.5 + 0.25 m. Three wires get another 0.6 m each.
        self.assertEqual(D(h['totals']['SC25']), D('13.5'))
        self.assertEqual(D(h['totals']['BV 4mm²']), D('22.05'))
        reserve = [m for m in h['materials'] if m['kind']=='预留']
        self.assertEqual([m['unit'] for m in reserve], ['单线米']*3)

    def test_later_note_survives_replay(self):
        for a in (self.change, self.draw):
            note = dict(op='note', id=a['id'], name='改名', reason='新备注', status='备注')
            saved = self.readback(self.build(a, note))
            r = next(r for r in saved['routes'] if r['id']==a['id'])
            self.assertEqual(r['name'], '改名')
            self.assertIn('新备注', r['remark'])

    def test_rescan_does_not_count_user_paths_as_source(self):
        h = self.build(self.draw)
        ref = dict(sheet='S1', visible=['line1','line2'])
        with patch.object(trial_app, 'review_home', return_value=h):
            result = trial_app.desk(dict(action='rescan', homes=[ref]), None, None)
        self.assertEqual(result['records'][0]['source'], 2)
        self.assertEqual(result['records'][0]['missed'], [])
        self.assertEqual(result['records'][0]['initial'], [self.missing])

    def desk_copy(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve() / ('1'*16)
        root.mkdir()
        spec = dict(ready=True, evidence={})
        self.versions = [dict(id='a'*16, counted=2)]
        for name, value in [('DATA', root.parent), ('checked', lambda _:spec),
                            ('history', lambda _:self.versions),
                            ('restored', lambda _,v:(None,next(r for r in self.versions if r['id']==v),spec)),
                            ('view', lambda _:self.report), ('get_drawing', lambda *args:self.drawing)]:
            self.enterContext(patch.object(trial_app, name, value))
        def run(action='workspace', **kwargs):
            d = dict(action=action, key=root.name, mirror=False, **kwargs)
            return trial_app.desk(d, lambda _:None, Event())
        def apply(edit):
            args = dict(edit=edit, revision=run()['revision_id'])
            preview = run('preview_change', **args)
            return run('apply_change', proof=preview['proof'], **args)
        return root/'核量记录', run, apply

    def test_rehashed_undo_disagreements(self):
        records, run, apply = self.desk_copy()
        apply(self.draw)
        apply(dict(op='undo'))
        target = records/'00000002'/'change.json'
        record = json.loads(target.read_text(encoding='utf8'))
        for field, value in [('actions',[self.draw]), ('future',[dict(self.draw,cores=13)]),
                             ('edit',dict(op='redo')), ('version','b'*16), ('preview','f'*64),
                             ('delta',dict(record['delta'],SC25='50'))]:
            bad = deepcopy(record)
            bad[field] = value
            del bad['digest']
            bad['digest'] = key_of(bad)
            target.write_text(json.dumps(bad), encoding='utf8')
            with self.subTest(field=field), self.assertRaises(ValueError):
                run()
        target.write_text(json.dumps(record), encoding='utf8')
        self.assertEqual(run()['totals'], {'SC20':'1'})
        self.assertEqual(D(apply(dict(op='redo'))['totals']['SC25']), D('13.50'))
        self.assertEqual(apply(dict(op='jump', target=2))['totals'], {'SC20':'1'})
        self.assertEqual(run()['totals'], {'SC20':'1'})

    def test_legacy_note_then_new_device_count(self):
        records, run, apply = self.desk_copy()
        apply(dict(op='note', id=self.native, name='旧版备注', reason='原始核对', status='备注'))
        target = records/'00000001'/'change.json'
        legacy = json.loads(target.read_text(encoding='utf8'))
        del legacy['delta'], legacy['digest']
        legacy['digest'] = key_of(legacy)
        target.write_text(json.dumps(legacy), encoding='utf8')
        self.versions.insert(0,dict(id='b'*16,counted=1))
        self.assertEqual(run()['routes'][0]['name'], '旧版备注')
        apply(self.draw)
        self.assertEqual(run()['count'], 1)
        self.assertEqual(D(run()['totals']['SC25']), D('13.50'))

    def test_export_interleaving(self):
        records, run, apply = self.desk_copy()
        self.enterContext(patch.object(trial_app,'BUNDLE',records.parent.parent))
        member = apply(self.draw)
        def change(msg):
            if '生成分级' in msg:
                apply(dict(op='remove_quantity',id=self.draw['id'],reason='更正'))
        request=dict(action='review_export',homes=[dict(key=records.parent.name,mirror=False,revision=member['revision_id'])])
        with self.assertRaises(ValueError):
            trial_app.dispatch(request,change,Event())
        self.assertFalse(list((trial_app.BUNDLE/'核量导出').glob('*/版本.json')))
        request['homes'][0]['revision']=run()['revision_id']
        result=trial_app.dispatch(request,lambda _:None,Event())
        self.assertTrue((Path(result['path'])/'版本.json').is_file())

    def test_multiple_pipes_geometry_once(self):
        from openpyxl import load_workbook
        with TemporaryDirectory() as tmp:
            h=self.build(dict(self.draw,rise='0.3',steps=['0.2','-0.5'],allowance='0.6',cores=4))
            export(Path(tmp),[h])
            wb=load_workbook(Path(tmp)/'强电计算书.xlsx',data_only=True)
            try:
                table=wb['逐线路计算书']
                row,=[r for r in table.iter_rows(min_row=7,values_only=True) if r[3]=='合成补画' and r[4]=='线路']
                self.assertEqual((row[8],row[9],row[10],row[13],row[14]),(5,0.3,0.7,2,12))
                self.assertAlmostEqual(row[17],26.4)
            finally:wb.close()

    def test_circuit_edit_preserves_partial_interval(self):
        a,b=self.drawing['views'][0]['lines']
        b.update(group=a['group'],branch=a['branch'])
        self.report['lines'].append(deepcopy(b))
        before=self.build()
        r,=before['routes']
        ch=dict(self.change,op='batch_material',ids=[r['id']],rise='0',steps=[],allowance='0',pipes=1,cores=1)
        del ch['id']
        with self.assertRaises(ValueError):self.build(ch)
        first=self.report['materials'][0]
        self.report['materials'].append(dict(first,unit='单线米',core='芯1',spec='BV 4mm²'))
        self.report['events'][0]['material']=key_of([{k:v for k,v in x.items() if k!='members'}for x in self.report['materials']])
        self.report['totals']['BV 4mm²']='1'
        h=self.build(ch)
        self.assertEqual({m['edge']for m in h['materials']},{'E1'})
        self.assertEqual(h['routes'][0]['state'],'部分计量')
        self.assertEqual(D(h['totals']['SC25']),1)
