"""Cross-house material occupancy and single-request incremental edits."""
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_device_move as moves
from test_review_delivery import fixture
from socket_budget import key_of
from review_delivery import export
import manual_quantity


class Occupancy(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.dest = Path(td.name)
        self.left = fixture()
        self.right = fixture(True)
        self.right["mirror"] = False
        self.right["scope"]["dwelling"] = "other"

    def refresh(self):
        for ev in self.right['events']:
            ev['scope'] = key_of(self.right['scope'])
            rows = [m for m in self.right['materials'] if m['event'] == ev['id']]
            ev['material'] = key_of([{k: v for k, v in m.items() if k != 'route'} for m in rows])

    def test_same_home_two_event_ids_cannot_rebill_segment(self):
        h = self.left
        e = dict(h['events'][0], id='second')
        rows = [dict(m,event=e['id']) for m in h['materials'] if m['event']==h['events'][0]['id']]
        e['material'] = key_of([{k:v for k,v in m.items() if k!='route'} for m in rows])
        h['events'].append(e)
        h['materials'].extend(rows)
        h['event_instances'][e['id']] = key_of([h['uid'],e['id']])
        h['totals'].update({'管甲':'2.60','线甲':'5.20'})
        h['base'] = h['totals'].copy()
        with self.assertRaisesRegex(ValueError, '同户重复实画区间'):
            export(self.dest, [h])

    def test_aliased_same_drop_in_two_events(self):
        h = self.left
        for eid in ('end-a','end-b'):
            row = dict(h['materials'][0], event=eid, kind='竖向', device='switch', m='1')
            ev = dict(h['events'][0], id=eid, kind='vertical', device='switch',
                      design=dict(kind='竖向', edge=row['edge'], m='1'),
                      material=key_of([{k:v for k,v in row.items() if k!='route'}]))
            h['events'].append(ev)
            h['materials'].append(row)
            h['event_instances'][eid] = key_of([h['uid'],eid])
        h['totals']['管甲'] = '3.35'
        h['base'] = h['totals'].copy()
        with self.assertRaisesRegex(ValueError, '重复占用'):
            export(self.dest, [h])

    def test_same_raw_edges_renamed_dwelling(self):
        self.refresh()
        with self.assertRaisesRegex(ValueError, '重复占用'):
            export(self.dest, [self.left, self.right])
        self.assertFalse(list(self.dest.iterdir()))

    def test_same_horizontal_relabelled_device(self):
        # A different terminal label cannot create a second run of the same pipe.
        for row in self.right['events'] + self.right['materials']:
            row['device'] = 'another'
        self.refresh()
        with self.assertRaisesRegex(ValueError, '重复占用'):
            export(self.dest, [self.right, self.left])

    def test_different_instance(self):
        self.right['scope']['parent'] = ['instance-b']
        self.refresh()
        export(self.dest, [self.left, self.right])

    def test_mirror_is_not_in_total(self):
        export(self.dest, [self.left, fixture(True)])


class ManualOccupancy(unittest.TestCase):
    def test_cross_home_manual_material_does_not_create_new_source(self):
        from test_manual_audit import ManualAudit

        def home(label, manual):
            fixture = ManualAudit()
            fixture.setUp()
            fixture.report['scope']['dwelling'] = label
            fixture.report['events'][0]['scope'] = key_of(fixture.report['scope'])
            record = fixture.build()
            if manual:
                record = fixture.build(dict(fixture.change, id=record['routes'][0]['id'],
                                            pipes=2, rise='0', steps=[], allowance='0'))
            record['instance'] = label
            return record

        for a, b in ((True, False), (False, True), (True, True)):
            with self.subTest(left=a, right=b), tempfile.TemporaryDirectory() as root:
                left, right = home('north', a), home('south', b)
                with self.assertRaisesRegex(ValueError, '重复占用'):
                    export(Path(root), [left, right])
                self.assertFalse(list(Path(root).iterdir()))
                export(Path(root), [left])


class MoveStep(unittest.TestCase):
    def setUp(self):
        self.fx = moves.Motion()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)

    def test_isolated_first_edit(self):
        f = self.fx
        original = deepcopy(f.before)
        got = manual_quantity._next_move(f.before, f.move)
        self.assertEqual(got, f.t.build(f.move))
        self.assertEqual(f.before, original)

    def test_prior_edit_and_restore(self):
        f = self.fx
        h = f.t.build(f.terminal)
        a = dict(f.move, path='wall')
        before = deepcopy(h)
        moved = manual_quantity._next_move(h, a)
        self.assertEqual(moved, f.t.build(f.terminal, a))
        self.assertEqual(before, h)
        undo = dict(a, mode='restore', path='keep', start=a['target'], target=a['start'])
        self.assertEqual(manual_quantity._next_move(moved, undo), f.t.build(f.terminal, a, undo))

    def test_foreign_move(self):
        f = self.fx
        with self.assertRaises(ValueError):
            manual_quantity._next_move(f.before, dict(f.move, home='other'))


class IndependentStock(unittest.TestCase):
    def test_resealed_partial_stock_and_stale_native(self):
        from test_circuit_graph import base
        from circuit_graph import analyze
        from editor_topology import source_stamp
        for variant in ('valid', 'missing', 'multiple', 'substitute', 'no_pipe', 'native'):
            with self.subTest(case=variant), tempfile.TemporaryDirectory() as root:
                h = base()
                system = dict(h['drawing']['views'][0], sheet='图甲',frame='系统图框',
                              kind='系统',lines=[],references=[])
                h['drawing']['views'].append(system)
                rows, totals = h['materials'], h['totals']
                if variant=='missing':
                    rows.pop()
                    totals['BV 4mm²']='2'
                if variant=='multiple':
                    rows.append(dict(rows[-1],core='L2'))
                    totals['BV 4mm²']='4'
                if variant=='substitute':
                    rows[-1]['core']='L2'
                if variant=='no_pipe':
                    rows.pop(0)
                    del totals['SC20']
                if variant=='native':
                    h['events'][0]['native']=[[0,0,0],[1100,0,0]]
                h['events'][0]['material']=key_of([{k:v for k,v in m.items() if k!='route'} for m in rows])
                h['base']=totals.copy()
                h['editing_sources']=source_stamp(h)
                self.assertEqual(bool(analyze(h)['routes']), variant=='valid')
                if variant=='valid':
                    export(Path(root), [h])
                else:
                    with self.assertRaises(ValueError):
                        export(Path(root), [h])
                    self.assertFalse(list(Path(root).iterdir()))

    def test_unrelated_edit_cannot_hide_partial_source(self):
        from test_power_network import CircuitAudit
        from circuit_graph import analyze
        for lost in (None, 0, 1, 2, 3):
            with self.subTest(lost=lost):
                case = CircuitAudit()
                case.setUp()
                f = case.f
                if lost is not None:
                    row = f.report['materials'].pop(lost)
                    f.report['events'][0]['material'] = key_of([
                        {k:v for k,v in m.items() if k!='members'} for m in f.report['materials']])
                    if lost:
                        f.report['totals'][row['spec']] = '2'
                    else:
                        del f.report['totals'][row['spec']]
                other = f.build()['routes'][2]['id']
                edited = f.build(dict(op='remove_quantity', id=other, reason='另一段暂缓'))
                self.assertEqual(bool(analyze(edited)['routes']), lost is None)

    def test_resealed_wrong_circuit_or_scale(self):
        from test_circuit_graph import base
        from circuit_graph import analyze
        from editor_topology import source_stamp
        for variant in ('uid', 'route', 'all'):
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as root:
                h = base()
                if variant=='uid':
                    h['circuits'][0]['uid']='other-panel'
                else:
                    h['routes'][0]['m']='1000'
                    if variant=='all':
                        h['routes'][0]['segments'][0]['m']='1000'
                        e=h['events'][0]
                        e['design']['m']='1000'
                        for row in h['materials']:
                            row['m']='1000'
                        e['material']=key_of([{k:v for k,v in m.items() if k!='route'} for m in h['materials']])
                        h['base']=h['totals']={'SC20':'1000','BV 4mm²':'3000'}
                h['editing_sources']=source_stamp(h)
                self.assertFalse(analyze(h)['routes'])
                with self.assertRaises(ValueError):
                    export(Path(root), [h])
