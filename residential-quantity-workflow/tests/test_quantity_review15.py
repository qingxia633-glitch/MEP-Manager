"""Independent engineering checks on the new-project decision boundary."""
from pathlib import Path
import copy
import sys
import tempfile
import unittest
from unittest.mock import patch
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import intake_quantity as qr


def event(edge,kind='horizontal',m='1.20',core=None,end=None):
    return dict(id=edge+kind+str(core)+str(end),edge=edge,device='box' if end is not None else None,end=end,
                kind=kind,core=core,circuit='A',wire='BV4',pipe=None if core else 'PC20',m=m,pipe_m=None if core else m,
                wire_m={k:m for k in ([core] if core else ['L','N','PE'])},status='suggested',
                requires=['scope','schedule']+(['bottom'] if kind=='vertical' else ['allowance'] if core else []),
                evidence=['drawing'],world=[])


class DecisionBoundary(unittest.TestCase):
    def setUp(self):
        self.events=[event('X'),event('X','vertical','0.3',end=0)]
        self.events.extend(event('X','allowance','0.6',k,0) for k in ('L','N','PE'))
        self.keys=['scope','schedule','bottom','allowance']

    def total(self, events=None, decisions=None, hold=(), drop=()):
        return qr.summarize(self.events if events is None else events,self.keys if decisions is None else decisions,
                            list(hold),list(drop))

    def test_no_approval(self):
        a=self.total(decisions=[])
        self.assertFalse(a['counted'])
        self.assertEqual(a['mode'],'A')
        self.assertEqual(a['suggested'],{'PC20':'1.50','BV4':'6.30'})

    def test_release(self):
        a=self.total()
        self.assertEqual(a['counted'],{'PC20':'1.50','BV4':'6.30'})
        self.assertFalse(a['suggested'])
        self.assertIsNone(a['formal_quantity'])
        self.assertIsNone(a['actual_panel_allowance'])

    def test_revoked(self):
        self.assertEqual(self.total(decisions=self.keys[:2])['counted'],{'PC20':'1.20','BV4':'3.60'})

    def test_invalid_allowance_end_is_unresolved(self):
        for bad in [None, True, 2]:
            with self.subTest(end=bad):
                rows=self.events[:2]+[dict(e,end=bad) for e in self.events[2:]]
                self.assertEqual(self.total(rows)['counted'],{'PC20':'1.50','BV4':'4.50'})

    def test_hold_main_does_not_leave_its_port_counted(self):
        x=self.total(hold=[self.events[0]['id']])
        self.assertFalse(x['counted'])

    def test_reserve_must_match_feed(self):
        for changed in [dict(sheet='other'),dict(panel='other'),dict(wire='BV6'),dict(circuit='B')]:
            with self.subTest(**changed):
                rows=self.events[:2]+[dict(e,**changed) for e in self.events[2:]]
                self.assertEqual(self.total(rows)['counted'],{'PC20':'1.50','BV4':'4.50'})

    def test_port_provenance(self):
        sources={'doc':'h'}
        data=dict(version='residential-circuit/1',events=self.events,group={'id':'i'},
                  proof=dict(instance='i',selection={},sources=dict(one=dict(file='doc',sha256='h')),
                             power=dict(X=dict(direction=1,contacts=[{}, {'box':[]}])))
                 )
        spec=dict(selection={},sources=sources)
        self.assertEqual(qr.validate_report(data,spec,'i'),{'X'})
        for project,key in [(spec,'j'),(dict(spec,sources={'doc':'other'}),'i'),(dict(spec,selection={'floor':2}),'i')]:
            with self.assertRaises(ValueError):
                qr.validate_report(data,project,key)

    def test_missing_pe(self):
        self.assertEqual(self.total(self.events[:-1])['counted'],{'PC20':'1.50','BV4':'4.50'})

    def test_no_duplicate_or_impersonation(self):
        for i in range(5):
            with self.subTest(i=i),self.assertRaises(ValueError):
                self.total(self.events+[dict(self.events[i],id='other')])

    def test_conflicting_choices(self):
        x=self.events[0]['id']
        for held,excluded in [([x],[x]),(['x'],[]),([x,x],[])]:
            with self.assertRaises(ValueError):
                self.total(hold=held,drop=excluded)

    def test_hold_reserve_atomically(self):
        self.assertEqual(self.total(hold=[self.events[-1]['id']])['counted']['BV4'],'4.50')

    def test_modified_quantity(self):
        for m in ['0','2','-1','NaN','Infinity']:
            with self.subTest(m=m),self.assertRaises(ValueError):
                self.total([dict(self.events[0],m=m)])

    def test_order(self):
        self.assertEqual(self.total()['counted'],self.total(self.events[::-1])['counted'])

    def test_physical_conflict(self):
        with self.assertRaises(ValueError):
            self.total(self.events+[dict(self.events[0],id='alias',circuit='B')])

    def test_field_withdrawal(self):
        with self.assertRaises(ValueError):
            self.total([dict(self.events[0],requires=[])])

    def test_visible_devices(self):
        lamp=dict(source='new',sheet='plan',native_reference=['owner','item'],
                  category='灯具',model='S',legend_candidates=[dict(text='备电'),dict(text='无备电')])
        data=dict(group=dict(devices=[lamp]))
        choices=dict(icons=[],decisions=[])
        row,=qr.figures(data,choices)
        self.assertIsNone(row['amount'])
        choices['icons']=[row['id']]
        with self.assertRaises(ValueError):
            qr.figures(data,choices)
        choices['decisions']=['scope']
        item,=qr.figures(data,choices)
        self.assertEqual(item['amount'],1)
        self.assertEqual(len(item['legends']),2)
        with self.assertRaises(ValueError):
            qr.figures(dict(group=dict(devices=[lamp,lamp])),choices)
        with self.assertRaises(ValueError):
            qr.figures(dict(group=dict(devices=[dict(lamp,sheet='other')])),choices)

    def test_bad_vertical_is_quarantined(self):
        line=dict(self.events[1],from_m='1.3',to_m='1.0')
        proof=dict(power={'X':dict(contacts=[{'box':[]},{}])})
        for change in [dict(device='wrong'),dict(end=1),dict(to_m='1.1'),dict(edge='Y'),
                       dict(pipe='PC25'),dict(sheet='other'),dict(wire='BV6'),dict(circuit='B')]:
            with self.subTest(**change):
                events=[self.events[0],dict(line,**change)]
                self.assertEqual(qr.invalid_ports(events,proof),{line['id']})
        self.assertFalse(qr.invalid_ports([self.events[0],line],proof))

    def test_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'inputs').mkdir()
            from trial_app import inputs
            (root/'inputs/one.json').write_bytes(b'{}')
            spec=dict(selection={'layout':'fixture'},sources=inputs(root/'inputs'),ready=False)
            (root/'project-card.json').write_text(__import__('json').dumps(spec),'utf8')
            self.events[1].update(from_m='0',to_m='0.3')
            report=dict(version='residential-circuit/1',events=self.events,issues=[],group={'id':'i','devices':[]},
                        proof=dict(x=1,instance='i',selection=spec['selection'],
                                   sources=dict(one=dict(file='one.json',sha256=spec['sources']['one.json'])),
                                   power=dict(X=dict(direction=0,contacts=[{'box':[]},{}]))))
            with patch.object(qr,'_read',return_value=report),patch.object(qr,'_labels',return_value=dict.fromkeys(self.keys,'review')):
                def send(op,**data):
                    return qr.dispatch(root,spec,dict(action='estimate_'+op,instance='i',**data),
                                       lambda _:None,threading.Event())
                a=send('open')
                values=dict(decisions=self.keys,hold=[],drop=[],reviewer='复核甲')
                b=send('preview',token=a['token'],**values)
                c=send('save',token=a['token'],confirmation=b['confirmation'],**values)
                self.assertEqual(c['counted'],send('open')['counted'])
                self.assertEqual(send('undo',token=c['token'])['mode'],'A')
                self.assertEqual(send('redo',token=send('open')['token'])['counted'],b['counted'])
                with self.assertRaises(ValueError):
                    send('preview',token=a['token'],**values)
                report['proof']['x']=2
                with self.assertRaises(ValueError):
                    send('open')
