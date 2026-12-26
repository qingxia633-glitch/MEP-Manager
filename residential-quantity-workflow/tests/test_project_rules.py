"""Synthetic project decisions, exact finite scope and withdrawal."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import project_rules as rules
from route_intervals import key_of


def target():
    return dict(scope=dict(identity=dict(project_id='Demo', drawing_id='S', snapshot='c'*64,
                                        space='Model', parent_path=[]),
                           floor='4', building='B', dwelling='West'),
                type_id='A', revision='X', frame='BB', discipline='electrical',
                system='ordinary_lighting', circuit='WL1', panel='AA', row='AF',
                line='A', component='horizontal', interval=['0', '1'])


def decision(action='2A', identity='item'):
    return dict(id=identity, version=1, target=target(), status='reviewed',
                user=dict(text='Confirmed', document='a'*64, option=action),
                basis='e'*64, exceptions=['special', 'four_cores'],
                material=['RPE','20'])


class Rules(unittest.TestCase):
    def setUp(self):
        self.rule=decision()
        self.other=decision('2A','other')
        self.other['target']['line']='B'

    def test_exact_scope(self):
        self.assertEqual(rules.resolve([self.rule], rules.fingerprint([self.rule]), target())['option'],'2A')

    def test_identity_mismatch(self):
        for k,v in [('type_id','other'),('revision','Y'),('frame','BC'),('circuit','WL2'),
                    ('panel','B'),('line','C'),('row','2'),('component','drop'),
                    ('interval',['0','1/2'])]:
            with self.subTest(k=k):
                self.assertIsNone(rules.resolve([self.rule], rules.fingerprint([self.rule]), dict(target(),**{k:v})))

    def test_foreign_origin(self):
        for k,v in [('floor','5'),('building','D'),('dwelling','East'),('identity',dict(target()['scope']['identity'],project_id='Else'))]:
            t=target()
            t['scope'][k]=v
            self.assertIsNone(rules.resolve([self.rule], rules.fingerprint([self.rule]), t))

    def test_no_cross_discipline(self):
        for k,v in [('system','fire'),('discipline','water'),('panel','00'),('frame','00'),('line','0A')]:
            a=decision();a['target'][k]=v
            with self.assertRaises(ValueError):
                rules.resolve([a],rules.fingerprint([a]),a['target'])

    def test_scope_integrity(self):
        pin=rules.fingerprint([self.rule])
        for k,v in [('version',True),('basis',''),('exceptions',[]),('material',['PC','20']),
                    ('exceptions',['unknown']),('user',dict(self.rule['user'],text=''))]:
            a=dict(self.rule,**{k:v})
            with self.assertRaises(ValueError):
                rules.resolve([a],rules.fingerprint([a]),target())
        self.rule['user']['text']='edited'
        with self.assertRaises(ValueError):
            rules.resolve([self.rule],pin,target())

    def test_duplicate(self):
        for row in (self.rule,dict(self.rule,id='also'),dict(self.rule,version=2)):
            a=[self.rule,row]
            with self.assertRaises(ValueError):
                rules.resolve(a,rules.fingerprint(a),target())

    def test_order(self):
        a=[self.rule,self.other]
        pin=rules.fingerprint(a)
        self.assertEqual(pin,rules.fingerprint(a[::-1]))
        self.assertEqual(rules.resolve(a,pin,target()),rules.resolve(a[::-1],pin,target()))

    def test_research_and_withdrawal(self):
        for state in ['withdrawn','research']:
            a=[dict(self.rule,status=state)]
            self.assertIsNone(rules.resolve(a,rules.fingerprint(a),target()))
        self.assertIsNone(rules.resolve([],rules.fingerprint([]),target()))



def graph():
    return {'A':('panel','B'), 'C':('B','D'), 'E':('D','switch')}


class Circuit(unittest.TestCase):
    def test_tree(self):
        self.assertEqual(rules.trace(graph(),'panel'),{'A':['A'],'C':['A','C'],'E':['A','C','E']})

    def test_reverse(self):
        self.assertEqual(rules.trace({h:p[::-1] for h,p in graph().items()},'panel'),rules.trace(graph(),'panel'))

    def test_island(self):
        self.assertNotIn('E',rules.trace(dict(graph(),E=('other','switch')),'panel'))

    def test_cycles(self):
        self.assertEqual(rules.trace(dict(graph(),F=('B','switch')),'panel'),{})

    def test_parallel_feed(self):
        self.assertEqual(rules.trace(dict(graph(),F=('panel','switch')),'panel'),{})

    def test_disconnected_single(self):
        self.assertEqual(rules.trace({'0':('B','D')},'panel'),{})

    def test_branch(self):
        self.assertEqual(rules.trace(dict(graph(),F=('D','other')),'panel')['F'],['A','C','F'])


class Sections(unittest.TestCase):
    def setUp(self):
        from test_conduit_sections import citation, event
        self.r=event(n=3)
        self.root=dict(citation('BV-3x2.5-RPE20-WC CC','system'),method='CC/WC')
        self.local=citation('PC25','local',source='E')
        self.source=[self.root]
        self.term='BV-3x2.5-RPE20-WC CC'

    def choose(self,**extra):
        return rules.section(dict(self.r,**extra),self.source,self.term)

    def test_non_four(self):
        for n in (2,3):
            self.assertEqual(self.choose(n=n),('RPE20','system'))

    def test_four(self):
        self.assertIsNone(self.choose(n=4)[0])

    def test_local(self):
        self.source.append(self.local)
        self.assertEqual(self.choose(),('PC25','local'))

    def test_partial(self):
        self.source.append(dict(self.local,interval=['0','1/2']))
        self.assertIsNone(self.choose()[0])

    def test_unknown_local(self):
        for status in ['pending','conflict','excluded']:
            self.source=[self.root,dict(self.local,status=status)]
            self.assertIsNone(self.choose()[0])

    def test_contrary(self):
        self.source.append(dict(self.local,method='FC'))
        self.assertIsNone(self.choose()[0])

    def test_multiple_specs(self):
        self.source.extend([self.local,dict(self.local,text='PC20')])
        self.assertIsNone(self.choose()[0])

    def test_gap(self):
        self.assertIsNone(self.choose(kind='gap')[0])

    def test_extraneous_target(self):
        for k,v in [('text','BV-3x2.5-RPE25-WC CC'),('method','FC'),('status','conflict'),('system','emergency')]:
            self.source=[dict(self.root,**{k:v})]
            self.assertIsNone(self.choose()[0])

    def test_source_order(self):
        self.source.append(self.local)
        a=self.choose()
        self.source.reverse()
        self.assertEqual(a,self.choose())

class Rechecks(unittest.TestCase):
    def test_different_text_one_document(self):
        records=[decision(),decision(identity="B")]
        records[1]["target"]["line"]="AB"
        records[1]["user"]["text"]="Revoked"
        with self.assertRaises(ValueError): rules.index(records,rules.fingerprint(records))

    def test_parent_and_fields(self):
        for row in (["D3",["D3"],"D5","X"],["D3",[],"D4","X"],["D3",["D1"],"D5","X"]):
            with self.assertRaises(ValueError):
                rules.schedule_roles({"WL1":["D1",[],"D4","照明"],"WL2":row})

    def test_shared_definition(self):
        rules.schedule_roles({"WL1":["D1",["D3"],"D4","照明"],"WL2":["D5",["D7"],"D4","插座"]})

    def test_no_conflict(self):
        for changed in [dict(status='conflict'),dict(alternatives=[{}]),dict(value='WL2')]:
            self.assertFalse(rules.unregistered(dict(dict(status='unresolved',alternatives=[],value=None),**changed)))

    def test_duplicate_ledger(self):
        with self.assertRaises(ValueError):
            rules.dispositions([["a",{}],["a",{}]])

    def test_foreign_local(self):
        item=dict(frame='BB',sheet='S',path=[],handles=['D'])
        for replacement in [dict(frame="B"),dict(sheet="T"),dict(path=["B"]),dict(handles=["EE"])]:
            with self.assertRaises(ValueError):
                rules.local_source(dict(item,**replacement),target(),{"EE"})
        rules.local_source(item,target(),{"EE"})

    def test_wrong_axis_and_prior_alias(self):
        from conduit_sections import _design_axis
        event=dict(kind="drop",id="B")
        scope=target()["scope"]
        release=dict(axis="drop:B",physical="design:"+key_of([scope,"B","drop"]))
        _design_axis(event,release,scope,[])
        for changed in (dict(axis="drop:E"),dict(physical="design:other")):
            with self.assertRaises(ValueError):
                _design_axis(event,dict(release,**changed),scope,[])
        for axis in ("drop:0b","box:B","drop:invalid"):
            with self.assertRaises(ValueError):
                _design_axis(event,release,scope,[dict(kind=axis.split(":")[0],stock="pipe",axis=axis)])

    def test_no_native_reassignment(self):
        inventory={"WL1":["A",[],"B","照明"],"WL2":["D",[],"E","插座"]}
        for occupied in ("D","E"):
            with self.assertRaises(ValueError):
                rules.schedule_roles(inventory,{occupied})

    def test_declared_attributes(self):
        d=dict(identity={"handle":"A"},device_evidence={
            "definition":"B","instance_attributes":[{"h":"C","owner":"A"}],
            "inherited":[{"owner":"B","h":"D"}]})
        self.assertEqual(rules.device_roles(d),set("ABCD"))
        d["device_evidence"]["instance_attributes"][0]["owner"]="B"
        with self.assertRaises(ValueError): rules.device_roles(d)
