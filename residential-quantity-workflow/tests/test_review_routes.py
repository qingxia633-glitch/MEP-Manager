import unittest
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from review_routes import associate


class Evidence(unittest.TestCase):
    def setUp(self):
        self.lines = [dict(edge=e,sheet=s) for e in "abcd" for s in "XY"]
        self.obs = [dict(kind='gap',id=e,edge='display only',basis=dict(
            cross_connect=False,restore=True,observed=dict(sheet='X',parts=list(e),crossers=['d'])))
            for e in ('ab','bc')]
        self.rows = [dict(sheet='X',edge='display only',event=e) for e in ('ab','bc')]

    def test_multi(self):
        associate(self.lines,self.obs,self.rows)
        self.assertEqual([x['members'] for x in self.rows],[list("abc")]*2)
        self.assertEqual(self.lines[4]['peers'],list("abc"))
        self.assertEqual(self.lines[1]['peers'],['a'])
        self.assertEqual(self.lines[-2]['peers'],['d'])

    def test_wrong_sheet(self):
        self.rows[0]['sheet']='Y'
        with self.assertRaises(ValueError):associate(self.lines,self.obs,self.rows)

    def test_crossing(self):
        self.obs[0]['basis']['cross_connect']=True
        with self.assertRaises(ValueError):associate(self.lines,self.obs,self.rows)

from review_routes import make, principal, trial, key_of
from decimal import Decimal
from copy import deepcopy


class IndependentHorizontal(unittest.TestCase):
    def setUp(self):
        self.scope = dict(unit='mm',sheet='S',layout='X',dxf='origin',panel='P',panel_ref='panel')
        circuit = dict(code='Q',panel='P',pipe='PC20',wire='BV 3×2.5',method='FC',sheet='sys',breaker='K')
        self.report = dict(scope=self.scope,materials=[],events=[],equipment=[],totals={},circuits=[circuit])
        self.lines = [dict(id='s'+e,edge=e,sheet='S',branch='xy',group=e,area='X',branch_area='X',
                           layer='P',contacts=c,length=1,usable=True,curved=False,
                           native=[[0,0,0],p],local=[[0,0],p[:2]])
                      for e,p,c in [('x',[1000,0,0],[[],['a']]),('y',[0,1000,0],[[],['b']])]]
        self.drawing = dict(views=[dict(sheet='S',lines=self.lines,gaps=[])])
        self.rule = dict(circuit='Q',kind='same-unit-horizontal',scope=key_of(self.scope),
                         source='origin',authority='人工已核',ports=['a','b'],edges=['x','y'],**circuit)
        self.act = dict(op='apply',code='Q',reason='用户审核')
        self.bind()

    def bind(self):
        self.rule['geometry']=key_of([principal(l) for l in self.lines[:2]])
        self.act.update(id=self.run_view([])['routes'][0]['id'],digest=key_of(self.rule))

    def run_view(self,actions,mirror=False):
        return make(self.report,self.drawing,mirror,self.rule,actions)

    def reject(self):
        with self.assertRaises(ValueError):self.run_view([self.act])

    def test_reversal_undo(self):
        result=self.run_view([self.act])
        self.assertEqual(result['totals'],{'PC20':'2','BV 2.5mm²':'6'})
        self.assertEqual(self.run_view([])['events'],[])
        self.lines.reverse()
        self.assertEqual(self.run_view([self.act])['totals'],result['totals'])

    def test_duplicate(self):
        with self.assertRaises(ValueError):self.run_view([self.act,self.act])

    def test_no_mirror_grant(self):
        self.assertIsNone(self.run_view([],True)['routes'][0]['offer'])
        self.assertEqual(self.run_view([])['routes'][0]['offer'],self.rule)

    def test_mirror(self):
        with self.assertRaises(ValueError):self.run_view([self.act],True)
        self.assertNotEqual(self.run_view([],True)['uid'],self.run_view([])['uid'])

    def test_wrong_sheet(self):
        self.scope['sheet']='T'
        self.reject()

    def test_wrong_dwelling(self):
        self.lines[0]['branch_area']='Y'
        self.reject()

    def test_wrong_code(self):
        self.act['code']='P'
        self.reject()

    def test_changed_evidence(self):
        self.lines[1]['native'][1][1]=999
        self.reject()

    def test_occupied(self):
        self.report['materials']=[dict(members=['x'],sheet='S',kind='水平',circuit='Q',unit='管米',edge='x')]
        self.reject()

    def test_countermand(self):
        self.report['circuits'][0]['pipe']='SC20'
        self.reject()

    def test_curve(self):
        self.lines[0]['curved']=True
        self.reject()

    def test_pending(self):
        self.lines[0]['usable']=False
        self.reject()

    def test_actual_z(self):
        self.lines[0]['native'][1][2]=3
        self.bind()
        self.reject()

    def test_endpoint_competition(self):
        self.lines[0]['contacts'][1].append('other')
        self.bind()
        self.reject()

    def test_cover(self):
        self.lines.append(dict(self.lines[1],id='u',branch='u',edge='U',native=[[0,250,0],[0,550,0]]))
        self.reject()

    def test_renaming(self):
        note=dict(op='note',status='备注',name='走廊',reason='更正',id=self.act['id'])
        state=self.run_view([note])
        self.assertEqual(state['routes'][0]['name'],'走廊')
        self.assertFalse(state['events'])

    def test_drawn_only(self):
        edit=dict(op='sketch',id='W',code='Q',sheet='S',reason='手绘',cores=2,method='CC',
                  points=[[1,2],[301,402],[601,802]],pipe='PC25',wire='BV 4mm²')
        state=self.run_view([edit])
        self.assertEqual(Decimal(state['simulation'][0]['wire_m']),2)
        self.assertFalse(state['materials'])
        edit['points']=[[0,100],[0,300]]
        with self.assertRaises(ValueError):self.run_view([edit])

    def test_zero_width(self):
        with self.assertRaises(ValueError):
            trial(dict(cores=3,method='FC',points=[[3,4],[3,4]],pipe='PC25',wire='BV 4mm²'),None,[])

    def test_missing_independent_of_approval(self):
        self.report['lines']=[dict(sheet='S',edge='x')]
        q=make(self.report,self.drawing,False,None,[])
        self.assertTrue(q['routes'][0]['missing'])
        self.report['lines'].append(dict(sheet='S',edge='y'))
        q=make(self.report,self.drawing,False,None,[])
        self.assertFalse(q['routes'][0]['missing'])

    def test_partial_mapping_not_a_grant(self):
        self.report['lines']=[dict(sheet='T',edge='y')]
        self.assertTrue(self.run_view([])['routes'][0]['missing'])
        self.assertFalse(self.run_view([self.act])['routes'][0]['missing'])

    def test_conflicting_sources_with_same_amount(self):
        self.rule['source']='revised'
        self.bind()
        self.reject()

    def test_backtracking(self):
        with self.assertRaises(ValueError):
            trial(dict(cores=3,method='FC',points=[[0,0],[1000,0],[200,0]],pipe='PC25',wire='BV 4mm²'),None,[])

class Public(unittest.TestCase):
    def test_rescan_entry(self):
        import trial_app as app
        with self.assertRaisesRegex(ValueError,'核查住户'):
            app.dispatch(dict(action='rescan',homes=[]),None,None)
