import json
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import intake_quantity as q
from trial_app import inputs
from socket_budget import key_of


def report(spec,edge='A',layout='a',x=0,sheet='S'):
    sel=dict(spec['selection'],layout=layout)
    values=dict(id='item'+layout,edge=edge,kind='horizontal',world=[[x,0,0],[x+1000,0,0]],
                requires=['scope','schedule'],device=None,end=None,core=None,wire='BV4',pipe='PC20',
                laying='FC/WC',m='1',pipe_m='1',wire_m=dict.fromkeys(['L','N','PE'],'1'),
                circuit='C',sheet=sheet,panel='P',evidence=edge,purpose='测试')
    marker=dict(native_reference=['M',layout],value=layout,location=[x,0,0])
    i=key_of(marker)
    line=dict(native_reference=['M',edge],world=values['world'],factor='0.001',
              raw_mm=[[str(x),'0'],[str(x+1000),'0']],owners=[0,0],contacts=[{},{}])
    sha=spec['sources']['one.json']
    frame=dict(handle='F',unit='mm',sheet=sheet,scale=[1,1,1],base=[0,0,0],insertion=[0,0,0],rotation=0)
    page=dict(sha256=sha,sheet=sheet,source='one.json',space='M',frame=dict(native_reference=['M','F']),
              revision='V',project_number='P',building='B',unit='mm')
    proof=dict(sources=dict(electric=dict(file='one.json',sha256=sha)),instance=i,selection=sel,
               sheets={'动力':page},views={'动力':dict(frame=frame)},power={edge:line},marker_index=0,
               rows=[dict(h='R',panel='P',label='C',sheet='T',laying='FC/WC',model='BV',size='4',pipe='PC20')])
    return dict(version='residential-circuit/1',proof=proof,group=dict(id=i,name=layout,marker=marker,devices=[]),
                issues=[],events=[values])


class Floor(unittest.TestCase):
    def setUp(self):
        t=TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root=Path(t.name)
        p=self.root/'inputs'
        p.mkdir()
        (p/'one.json').write_text('{}')
        self.spec=dict(ready=False,version=1,selection=dict(building='B',floor='4',layout='a'),sources=inputs(p))
        (self.root/'project-card.json').write_text(json.dumps(self.spec))
        self.data=[report(self.spec),report(self.spec,'B','b',2000)]
        mocked=patch('intake_floor._scan',side_effect=lambda *args:(self.data,[],[]))
        mocked.start()
        self.addCleanup(mocked.stop)
        self.view=self.call('open')

    def call(self,op,**kw):
        d=dict(action='estimate_floor_'+op,**kw)
        if op!='open':
            d.setdefault('token',self.view['token'])
        return q.dispatch(self.root,self.spec,d,lambda x:None,threading.Event())

    def choice(self,h):
        return dict(decisions=['scope','schedule'],rules=[r['id'] for r in h['workbench']['rules']],
                    hold=[],drop=[],edits=[],icons=[])

    def batch(self):
        return dict(choices={h['instance']:self.choice(h) for h in self.view['homes']},reviewer='合成')

    def test_operation(self):
        p=self.call('preview',**self.batch())
        self.assertEqual(p['counted'],{'PC20':'2','BV4':'6'})
        self.assertEqual(len(p['materials']),8)
        self.view=self.call('save',confirmation=p['confirmation'],**self.batch())
        self.assertEqual(self.call('open')['counted'],p['counted'])
        with self.assertRaises(ValueError):
            self.call('save',confirmation=p['confirmation'],**self.batch())
        self.view=self.call('undo')
        self.assertFalse(self.view['counted'])
        self.view=self.call('redo')
        self.assertEqual(self.view['counted'],p['counted'])
        d=Path(self.call('export')['path'])
        self.assertTrue(all(list(d.glob('*.'+ext)) for ext in ('xlsx','html','json')))

    def test_scope(self):
        b=self.batch()
        b['choices']=dict(reversed(list(b['choices'].items())))
        b['choices']['other']=self.choice(self.view['homes'][0])
        with self.assertRaises(ValueError):
            self.call('preview',**b)
        with self.assertRaises(ValueError):
            self.call('preview',**self.batch(),counted={'BV4':'120'})

    def test_drift(self):
        (self.root/'inputs'/'one.json').write_text('[]')
        with self.assertRaises(ValueError):
            self.call('preview',**self.batch())

    def test_duplicate_or_overlap(self):
        for h,x in [('A',2000),('B',500)]:
            self.data[1]=report(self.spec,h,'b',x)
            self.view=self.call('open')
            with self.assertRaises(ValueError):
                self.call('preview',**self.batch())

    def test_same_code_on_different_sheet(self):
        self.data[1]=report(self.spec,'A','b',2000,'S2')
        self.view=self.call('open')
        self.assertEqual(self.call('preview',**self.batch())['counted']['PC20'],'2')

    def test_missing_reference(self):
        del self.data[0]['proof']['power']['A']['native_reference']
        self.view=self.call('open')
        with self.assertRaises(ValueError):
            self.call('preview',**self.batch())

    def test_invalid_unit(self):
        self.data[1]['proof']['power']['B']['factor']='1'
        with self.assertRaises(ValueError):
            self.call('open')

    def test_mirror_and_splits(self):
        from intake_space import project, intervals
        frame=self.data[0]['proof']['views']['动力']['frame']
        self.assertEqual(project([30,200],frame,300),[270,200])
        self.assertEqual(project(project([30,200],frame,300),frame,300),[30,200])
        self.assertEqual(intervals('1',['0.2','0.8']),[['0','0.2'],['0.2','0.8'],['0.8','1']])
        with self.assertRaises(ValueError):
            intervals('1',['0.5','0.5'])

    def test_split_join_on_original_geometry(self):
        from intake_space import sections
        h=self.view['homes'][0]
        first=h['workbench']['budget_paths'][0]
        second=dict(first,edge='Z',event='next',budget_mm=[['1000','0'],['1000','1000']],
                    raw_mm=[['1000','0'],['1000','1000']],view_mm=[[1000,0],[1000,1000]])
        h['workbench']['budget_paths'].append(second)
        h['proof']['power']['Z']=dict(contacts=[{},{}])
        for path in (first,second):
            path['status']='confirmed'
        request=dict(event=first['event'],cut='0.250',join='Z',reason='合成折点')
        sections(h,[request])
        self.assertEqual(first['cut_mm'],[250,0])
        self.assertEqual(first['connection']['target'],'next')
        self.assertEqual(first['m'],'1')
        for bad in [dict(cut='1.1'),dict(join='X'),dict(reason=''),dict(cut='-1')]:
            with self.assertRaises(ValueError):
                sections(h,[dict(request,**bad)])
        h['proof']['power']['Z']['contacts'][0]={'dev':[]}
        with self.assertRaises(ValueError):
            sections(h,[request])

    def test_full_rollover_excludes_mirror(self):
        m=dict(offset=5000,source_instance=self.data[0]['group']['id'])
        import intake_floor as f
        with patch.object(f,'_scan',return_value=(self.data,[m],[])):
            f._cache.clear()
            self.view=self.call('open')
            p=self.call('preview',**self.batch())
            self.assertEqual(p['counted'],{'PC20':'2','BV4':'6'})
            self.assertEqual(len(p['homes']),3)
            self.assertEqual(p['homes'][2]['workbench']['budget_paths'][0]['view_mm'],[[5000,0],[4000,0]])
            self.assertEqual(p['homes'][0]['automatic_events'][0]['status'],'suggested')

    def test_not_authorized_by_unknown_owner(self):
        self.data[0]['proof']['power']['A']['owners']=[None,0]
        self.view=self.call('open')
        with self.assertRaises(ValueError):
            self.call('preview',**self.batch())
