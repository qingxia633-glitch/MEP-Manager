"""Synthetic public entry regressions for the new-project workbench."""
from pathlib import Path
import json
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import intake_quantity as review
from trial_app import inputs


def span(name='X', circuit='A', kind='horizontal', length='1', **values):
    item = dict(id=name+kind, edge=name, sheet='plan', panel='panel', circuit=circuit,
                kind=kind, wire='BV4', pipe='PC20', laying='FC/WC', device=None, end=None,
                core=None, m=length, pipe_m=length, wire_m=dict.fromkeys(['L','N','PE'], length),
                requires=['scope','schedule'], evidence=name, world=[[0,0,0],[1000,0,0]])
    return dict(item, **values)


class Workbench(unittest.TestCase):

    def test_moving_endpoint_over_first_segment(self):
        from decimal import Decimal as D, localcontext
        pts = [[0,0,0],[1000,0,0],[1000,-500,0],[-200,-500,0],[-200,0,0],[700,20,0]]
        with localcontext() as ctx:
            ctx.prec = 80
            tail = D(900**2+20**2).sqrt()
            ctx.prec = 220
            m = str((D(3200)+tail)/1000)
        self.report['proof']['power']['X'].update(world=pts, raw_mm=[[str(x),str(y)] for x,y,z in pts])
        e = self.report['events'][0]
        e.update(world=pts, m=m, pipe_m=m, wire_m=dict.fromkeys(e['wire_m'],m))
        self.report['events'][-1]['world'] = [pts[-1]]
        self.entry = self.call('open')
        self.token = self.entry['token']
        edit = next(a for a in self.changes() if 'dx_mm' in a)
        edit.update(dx_mm='0', dy_mm='-20', height_m='0.3')
        with self.assertRaisesRegex(ValueError, '重叠'):
            self.save(edits=[edit])
        self.assertEqual(self.call('open')['token'], self.token)

    keys = ['scope','schedule','bottom']

    def test_nonempty_does_not_prove_scope(self):
        for missing in ['scope','schedule']:
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                review.summarize([span(requires=[k for k in self.keys if k!=missing])],self.keys,[],[])

    def test_gap_requires_both_spans(self):
        gap=span('X/Y',kind='gap',requires=['scope','schedule','crossing'])
        for second in [[], [span('Y','B')]]:
            r=review.summarize([span(),gap]+second,self.keys+['crossing'],[],[])
            self.assertEqual(r['events'][1]['status'],'incomplete')

    def test_single_core_may_not_drop_schedule(self):
        rows=[span(kind='allowance',id=c,core=c,device='panel',end=0,wire_m={c:'1'},
                   requires=['allowance'],pipe_m=None,pipe=None) for c in ['L','N','PE']]
        with self.assertRaises(ValueError):
            review.summarize([span(),*rows],['allowance'],[],[])

    def test_laundry_does_not_cancel_its_parent(self):
        crossing=self.keys+['crossing']
        all_rules=crossing+['laundry']
        events=[span(),span('X/Y',kind='gap',requires=crossing),span('Y',requires=crossing)]
        events.extend(span(edge,requires=all_rules) for edge in ('Z','U','V'))
        for i,e in enumerate(events):
            with self.subTest(i=i):
                result=review.summarize(events,all_rules,[e['id']],[])
                active=[p['edge'] for p in result['events'] if p['status']=='confirmed']
                self.assertEqual(active,[] if i==0 else ['X'] if i<3 else ['X','X/Y','Y'])

    def test_ceiling_requires_upper_level_decision(self):
        leg=span(kind='vertical',device='socket',end=0,requires=self.keys,laying='CC/WC')
        with self.assertRaises(ValueError):
            review.summarize([span(laying='CC/WC'),leg],self.keys,[],[])

    def test_ceiling_height_recalculation(self):
        self.keys=self.keys+['ceiling']
        for row in self.report['proof']['rows']:
            row['laying']='CC/WC'
        for e in self.report['events']:
            e['laying']='CC/WC'
        leg=self.report['events'][-1]
        leg.update(requires=self.keys,m='2.7',pipe_m='2.7',from_m='12',
                   wire_m=dict.fromkeys(leg['wire_m'],'2.7'))
        with patch.object(review,'_labels',return_value=dict.fromkeys(self.keys,'test')):
            self.entry=self.call('open')
            self.token=self.entry['token']
            dev=next(v for v in self.changes() if 'dx_mm' in v)
            saved=self.save(decisions=self.keys,edits=[dev])
            self.assertEqual(saved['events'][-1]['m'],'2.5')
            self.assertEqual(saved['events'][-1]['from_m'],'12')

    def test_drawing_factor_rechecked_before_adjustment(self):
        self.report['proof']['power']['X']['factor']='1'
        with self.assertRaises(ValueError):
            self.call('open')

    def test_budget_controls_bound_to_source(self):
        edit=self.changes()[0]
        self.report['proof']['revision']='second'
        self.token=self.call('open')['token']
        with self.assertRaises(ValueError):
            self.call('preview',**self.choices,edits=[edit])

    def test_export_drift_no_publication(self):
        with patch.object(review,'_export',side_effect=lambda stage,x:
                          (self.root/'inputs'/'file.json').write_bytes(b'{"updated":1}')):
            with self.assertRaisesRegex(ValueError,'原件已变动'):
                self.call('export')
        self.assertFalse(list((self.root/'导出').iterdir()))

    def test_duplicate_control_wrong_material_and_stale_preview(self):
        edits=self.changes()
        values=dict(self.choices,edits=edits)
        p=self.call('preview',**values)
        for changed in [edits+[edits[0]],[dict(edits[0],material='manual')]]:
            with self.assertRaises(ValueError):
                self.call('preview',**self.choices,edits=changed)
        with self.assertRaises(ValueError):
            self.call('save',confirmation=p['confirmation'],**self.choices,edits=[])
        self.assertFalse((self.root/'分量审核').exists())

    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        folder=self.root/'inputs'
        folder.mkdir()
        (folder/'file.json').write_bytes(b'{}')
        self.spec=dict(selection=dict(floor='4',layout='L'),sources=inputs(folder),ready=False)
        (self.root/'project-card.json').write_text(json.dumps(self.spec),'utf8')
        self.report=dict(version='residential-circuit/1',issues=[],
                         group=dict(id='i',devices=[dict(native_reference=['owner','d'],source='drawing',
                            sheet='locator',category='插座',model='S',legend_candidates=[dict(text='插座')],
                            aliases={'动力':dict(native_reference=['owner','socket'])})]),
                         events=[span(),span('Y','B',world=[[0,800,0],[1000,800,0]]),
                                 span(kind='vertical',length='0.4',from_m='8.9',to_m='9.3',
                                      device='socket',end=1,requires=self.keys,world=[[1000,0,0]])])
        self.report['proof']=dict(instance='i',selection=self.spec['selection'],
            sources=dict(one=dict(file='file.json',sha256=self.spec['sources']['file.json'])),
            levels=dict(slab_m='8.9',finish_m='9',upper_m='12'),
            rows=[dict(label=k,panel='panel',sheet='system',h=k,traces={'L.N.PE':['t']},n=3,
                       model='BV',size=size,pipe=pipe,laying='FC/WC')
                  for k,size,pipe in [('A','4','PC20'),('B','4','PC20'),('C','6','PC25')]],
            power=dict(X=dict(direction=0,contacts=[{}, {'socket':[['owner','socket']]}],
                              raw_mm=[['0','0'],['1000','0']],factor='0.001',world=self.report['events'][0]['world']),
                       Y=dict(contacts=[{},{}],raw_mm=[['0','800'],['1000','800']],factor='0.001',
                              world=self.report['events'][1]['world'])))
        for name,value in [('_read',self.report),('_labels',dict.fromkeys(self.keys,'test'))]:
            p=patch.object(review,name,return_value=value)
            p.start()
            self.addCleanup(p.stop)
        self.choices=dict(decisions=self.keys,reviewer='模拟核对')
        self.entry=self.call('open')
        self.token=self.entry['token']

    def call(self,op,**kw):
        return review.dispatch(self.root,self.spec,dict(instance='i',action='estimate_'+op,
                         token=getattr(self,'token',None),**kw),lambda _:None,threading.Event())

    def save(self,**kw):
        data=dict(self.choices,**kw)
        prev=self.call('preview',**data)
        saved=self.call('save',**data,confirmation=prev['confirmation'])
        self.assertEqual(prev['counted'],saved['counted'])
        self.token=saved['token']
        return saved

    def test_unknown_edits_and_imported_results_blocked(self):
        for bad in [dict(edits=[{}]),dict(rules=['other']),dict(events=[]),dict(counted={'PC20':'90'})]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                self.call('preview',**self.choices,**bad)

    def test_undo_record_choice_must_replay(self):
        saved=self.save()
        self.call('undo')
        root=next((self.root/'分量审核').iterdir())
        path=root/'000001.json'
        record=json.loads(path.read_bytes())
        record.pop('digest')
        record['choice']=saved['choice']
        path.write_text(json.dumps(dict(record,digest=review._digest(record))),'utf8')
        with self.assertRaises(ValueError):
            self.call('open')

    def test_scope_excludes_other_system_row(self):
        rules=self.entry['workbench']['rules']
        allowed=[v['id'] for v in rules if v.get('circuit')!='B']
        result=self.save(rules=allowed)
        self.assertEqual(result['counted'],{'PC20':'1.4','BV4':'4.2'})
        self.assertEqual(result['suggested'],{'PC20':'1','BV4':'3'})
        self.assertEqual(self.call('open')['counted'],result['counted'])

    def changes(self):
        controls=self.entry['workbench']['controls']
        return [dict(id=c['id'],reason='独立试改',**(dict(height_m='0.5',dx_mm='200',dy_mm='0')
                if c['kind']=='device' else dict(material='PC25 / BV6'))) for c in controls if c['circuit']=='A']

    def test_combined_preview_replay_and_paths(self):
        edits=self.changes()
        self.assertEqual(len(edits),2)
        self.save()
        saved=self.save(edits=edits)
        self.assertEqual(saved['counted'],{'PC20':'1','BV4':'3','PC25':'1.8','BV6':'5.4'})
        self.assertEqual(self.report['events'][0]['world'][-1][0],1000)
        self.assertEqual(self.call('open')['workbench'],saved['workbench'])
        undo=self.call('undo')
        self.assertEqual(undo['counted'],{'PC20':'2.4','BV4':'7.2'})
        self.token=undo['token']
        redo=self.call('redo')
        self.assertEqual(redo['counted'],saved['counted'])
        self.token=redo['token']
        dest=Path(self.call('export')['path'])
        result=json.loads((dest/'本户试算与空间依据.json').read_bytes())
        paths=result['workbench']['budget_paths']
        self.assertEqual(len(paths),3)
        self.assertEqual(paths[0]['budget_mm'][-1],['1200','0'])
        self.assertEqual(paths[-1]['budget_mm'],[['1200','0']])
        self.assertEqual(paths[-1]['to_m'],'9.5')
        self.assertIn('<svg',(dest/'支路核对.html').read_text('utf8'))
        self.assertIsNone(result['formal_quantity'])

    def test_invalid_edit_no_write(self):
        dev=next(v for v in self.changes() if 'dx_mm' in v)
        for change in [dict(height_m='NaN'),dict(height_m='4'),dict(dx_mm='-1000'),dict(id='other'),
                       dict(reason=''),dict(m='1'),dict(dy_mm=True)]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.call('preview',**self.choices,edits=[dict(dev,**change)])
        self.assertFalse((self.root/'分量审核').exists())

    def test_unknown_boundary_isolated_and_foreign_contact_rejected(self):
        dev=next(v for v in self.changes() if 'dx_mm' in v)
        for dx,dy in [('0','800'),('10000','0'),('0','-10000')]:
            with self.subTest(dx=dx,dy=dy),self.assertRaises(ValueError):
                self.call('preview',**self.choices,edits=[dict(dev,dx_mm=dx,dy_mm=dy)])
        result=self.save(edits=[dev])
        self.assertTrue(result['scenario_only'])
        self.assertEqual(result['drawing_counted'],{'PC20':'2.4','BV4':'7.2'})
        self.assertNotEqual(result['counted'],result['drawing_counted'])

    def test_two_ends_are_moved_once(self):
        other=dict(self.report['group']['devices'][0],native_reference=['owner','two'],
                   aliases={'动力':dict(native_reference=['owner','second'])})
        self.report['group']['devices'].append(other)
        self.report['proof']['power']['X']['contacts'][0]={'second':[['owner','second']]}
        leg=dict(self.report['events'][-1],id='second-leg',device='second',end=0,
                 from_m='9.3',to_m='8.9',world=[[0,0,0]])
        self.report['events'].append(leg)
        self.entry=self.call('open')
        self.token=self.entry['token']
        edits=[dict(id=c['id'],height_m='0.3',dx_mm='100' if c['device']=='second' else '200',
                    dy_mm='0',reason='sim') for c in self.entry['workbench']['controls'] if c['kind']=='device']
        self.assertEqual(len(edits),2)
        result=self.save(edits=edits)
        self.assertEqual(result['events'][0]['m'],'1.1')
        self.assertEqual(result['workbench']['budget_paths'][0]['budget_mm'],[['100','0'],['1200','0']])

    def test_partial_leg_cannot_move_device(self):
        self.report['events'].pop(0)
        x=self.call('open')
        self.assertEqual(x['events'][-1]['status'],'incomplete')
        self.assertFalse(any(c['kind']=='device' for c in x['workbench']['controls']))

    def test_same_handle_foreign_alias_cannot_control(self):
        alias=self.report['group']['devices'][0]['aliases']['动力']
        alias.update(sheet='other',native_reference=['foreign','socket'])
        x=self.call('open')
        self.assertFalse(any(c['kind']=='device' for c in x['workbench']['controls']))
