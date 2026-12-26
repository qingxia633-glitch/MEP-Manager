"""Synthetic wet-area relationship checks. No link implied by co-location."""
from pathlib import Path
import sys
import unittest
from copy import deepcopy
sys.path.insert(0,str(Path(__file__).resolve().parent))
from test_project_rules import decision,target
import bathroom_service as wet
from route_intervals import key_of


def sample():
    t=target()
    t.update(component='control',circuit=None,panel=None,row=None)
    base=dict(identity=dict(t['scope']['identity'],owner='2',handle='A'),scope=dict(t['scope'],revision='X'),
              mount=dict(device='D',lamp='E',wall='AB',side='inside'),geometry_m='2.4',horizontal_m='1',
              legend=dict(kind='ordinary_single',height_m='1.3'),conflicts=[],
              limits=[dict(type='pending',start='0',end='1',pipe=None)],
              vertical=dict(events=[],drop_m='1.4',top_m='8',height_m='1.3',finish_m='5.3',change_m='0',new_change_m='0'))
    return base,t


def run(mode,normal=None,reserve=None,wire=None,**params):
    b,t=sample()
    packet=dict(target=t,source=key_of(b),lamp='E',switch='D',wall='AB',relation=mode,
                basis='d'*64,other_bundles=[],contrary=[],normal=normal,reserve=reserve,wire=wire)
    packet.update(params)
    return wet.compare(b,t,packet,key_of(packet))


def pipe(k='p'):
    return dict(physical=k,material=['RPE','25'],evidence='b'*64,interval=['0','1'])


class WetComparison(unittest.TestCase):
    def test_unknown(self):
        v=run('unknown')
        self.assertEqual(v['two_core_study_m'],'4.8')
        self.assertIsNone(v['reserve_m'])
        self.assertIsNone(v['wire_m'])

    def test_empty(self):
        r=run('empty_only',reserve=pipe())
        self.assertEqual(r['pipe_study'],{'RPE25':'2.4'})
        self.assertEqual(r['wire_m'],'0')

    def test_normal(self):
        r=run('normal_only',normal=pipe())
        self.assertEqual(r['pipe_study'],{'RPE25':'2.4'})
        self.assertIsNone(r['wire_m'])

    def test_separate(self):
        v=run('separate',pipe(),pipe('r'))
        self.assertEqual(v['pipe_study'],{'RPE25':'4.8'})

    def test_double(self):
        with self.assertRaises(ValueError):
            run('separate',pipe(),pipe())

    def test_compatible(self):
        v=run('dual_purpose',pipe(),pipe())
        self.assertEqual(v['pipe_study'],{'RPE25':'2.4'})
        self.assertIsNone(v['reserve_m'])

    def test_wrong_shared(self):
        with self.assertRaises(ValueError):
            run('dual_purpose',pipe(),pipe('r'))

    def test_local(self):
        p=dict(pipe('r'),interval=['0','1/2'])
        self.assertEqual(run('separate',pipe(),p)['reserve_m'],'1.2')

    def test_other_scope(self):
        v=run('other_contract')
        self.assertIsNone(v['normal_m'])
        self.assertIsNone(v['wire_m'])

    def test_foreign_work(self):
        for d in [dict(lamp='B'),dict(wall='A'),dict(switch='F'),dict(source='0'*64),
                  dict(other_bundles=['fan']),dict(contrary=['emergency'])]:
            with self.assertRaises(ValueError):
                run('normal_only',pipe(),**d)

    def test_unbound_wire(self):
        with self.assertRaises(ValueError):
            run('normal_only',pipe(),wire=['BV','4'])

    def test_no_silent_reuse(self):
        with self.assertRaises(ValueError):
            run('unknown',pipe())
        with self.assertRaises(ValueError):
            run('empty_only',reserve=dict(pipe(),interval=['0','1/2']))

    def test_vertical(self):
        for name,k,v in [('vertical','events',['already']),('vertical','height_m','1.2'),
                         ('vertical','change_m','0.25'),('vertical','top_m','8.25'),
                         ('mount','side','outside'),('legend','kind','fan')]:
            b,t=sample()
            b[name][k]=v
            with self.assertRaises(ValueError):
                wet.control_length(b,t)

    def test_policy(self):
        b,t=sample()
        a=dict(decision('1A'),target=t,exceptions=['special','reserve'],material=None)
        from project_rules import resolve,fingerprint
        self.assertEqual(resolve([a],fingerprint([a]),t)['option'],'1A')

    def test_real_requires_independent_scope(self):
        b,t=sample()
        from project_rules import fingerprint
        from unittest.mock import patch
        for update in (dict(type_id="B"),dict(frame="BC"),{}):
            u=dict(t,**update)
            note=dict(target=u,source=key_of(b),lamp="E",switch="D",wall="AB",basis="b"*64,
                      other_bundles=[],contrary=[],normal=None,reserve=pipe(),wire=None,relation="empty_only")
            decisions=[dict(decision("1A"),target=u,exceptions=["special","reserve"],basis=key_of(note),material=None)]
            with patch.object(wet.wet_delivery,"query",return_value=b):
                with self.assertRaises(ValueError):
                    wet.query("src","s","e",u,note,key_of(note),decisions,fingerprint(decisions))

    def test_precise_drop(self):
        from decimal import Decimal as D
        b,t=sample()
        b["horizontal_m"]="1."+"3"*70
        b["geometry_m"]="2.7"+"3"*69
        self.assertEqual(wet.control_length(b,t),D(b["geometry_m"]))

    def test_no_stripping_source(self):
        b,t=sample()
        b["limits"][0]["type"]="reserve"
        b["wire_state"]="EXCLUDED_BY_SCOPE"
        r=dict(target=t,source=key_of(b),lamp="E",switch="D",wall="AB",basis="b"*64,
               other_bundles=[],contrary=[],normal=pipe(),reserve=None,wire=None,relation="normal_only")
        with self.assertRaises(ValueError): wet.compare(b,t,r,key_of(r))
