"""V1.3 tests use only independently generated drawing bytes and public survey APIs."""
import unittest

import test_wizard_v2 as v2


class IndependentIntake(unittest.TestCase):
    setUp=v2.Diagram.setUp
    prepare=v2.Diagram.prepare
    review=v2.Diagram.review
    call=v2.Diagram.call
    check=v2.Diagram.check
    revise=v2.Diagram.revise

    def test_hidden_mounting_statement_in_symbol_conflicts_with_visible_legend(self):
        self.prepare(1)
        self.revise(lambda s:s.replace('2\nA\n1\nT\n','2\nA\n1\n明暗：明（壁装）\n'))
        for auto in (True,False):
            result=self.review(auto=auto)
            self.check(result,1)
            self.assertTrue(any('属性' in v for v in result['pending']))

    def test_hidden_mounting_consistent_with_visible_legend(self):
        self.prepare(1)
        self.revise(lambda s:s.replace('2\nA\n1\nT\n','2\nA\n1\n明暗：暗（壁装）\n'))
        self.check(self.review(auto=True),2,'2.2','6.6')

    def test_unknown_hidden_values_cannot_grant_a_piece(self):
        self.prepare(1)
        original=(self.source/'电气.dxf').read_bytes().decode('gb18030')
        for word in ('不做','不设','不预留','预留不穿线','安装高度：2m','消防插座','除厨房外'):
            with self.subTest(word=word):
                self.revise(lambda s:original.replace('2\nA\n1\nT\n', '2\nA\n1\n'+word+'\n'))
                self.check(self.review(auto=True),1)

    def test_repeated_insertion_fields(self):
        self.prepare(1)
        original=(self.source/'电气.dxf').read_bytes().decode('gb18030')
        for extra in ('10\n0','20\n0','30\n0\n30\n3100','41\n1\n41\n0','50\n0\n50\n90'):
            with self.subTest(extra=extra):
                self.revise(lambda s:original.replace('2\n插座\n10\n43113','2\n插座\n10\n43113\n'+extra))
                self.check(self.review(auto=True),0)

    def test_wall_identity_is_not_geometry(self):
        import json
        from trial_app import inputs
        self.prepare(1)
        path=self.source/'detail.json'
        doc=json.loads(path.read_bytes())
        first,second=next(iter(doc['blocks'].values()))['items']
        second['h']=first['h']
        path.write_text(json.dumps(doc),encoding='utf8')
        self.spec['sources']=inputs(self.source)
        (self.root/'project-card.json').write_text(json.dumps(self.spec),encoding='utf8')
        self.preview=self.call('preview')
        self.check(self.review(auto=True),0)

    def test_independent_floor_rows(self):
        from trial_app import inputs
        import json
        self.prepare(1)
        for name,values in [('建筑剖面图',[('4F',0,0),('15.10',900,0),('3000',2200,0)]),
                            ('结构层表',[('4',0,0),('15.00',900,-320)]),
                            ('独立复核层表',[('4',0,0),('15.00',900,-320),('18.00',900,320)])]:
            path=self.source/(name+'.dxf')
            data=path.read_bytes().decode('gb18030')
            marker=data.index('0\nENDSEC',data.index('ENTITIES'))
            owner=data.split('0\nBLOCK_RECORD\n5\n')[1].splitlines()[0]
            row=''.join(f'0\nTEXT\n5\nA9{n}\n330\n{owner}\n8\n注释\n1\n{v}\n10\n{x}\n20\n{y-2100}\n40\n160\n'
                        for n,(v,x,y) in enumerate(values))
            path.write_bytes((data[:marker]+row+data[marker:]).encode('gb18030'))
        self.spec['sources']=inputs(self.source)
        (self.root/'project-card.json').write_text(json.dumps(self.spec),encoding='utf8')
        self.preview=self.call('preview')
        self.check(self.review(auto=True),2,'2.2','6.6')

    def test_competing_marker_or_tie_has_no_unique_group(self):
        from wizard_instances import groups
        def marker(x,n):
            return dict(value='户',location=[x,0,0],native_reference=['A','B',n])
        markers=[marker(0,'1'),marker(100,'2'),marker(300,'3')]
        first,second,ambiguous=({'local':v} for v in ([12,9],[107,19],[50,0]))
        result=groups(markers,[ambiguous,second,first],'户')
        self.assertEqual([r['devices'] for r in result],[[first],[second]])
        with self.assertRaises(ValueError):
            groups([*markers,marker(0,'4')],[first],'户')
        self.assertFalse(groups(markers,[first,second],'其他户'))

    def test_selection_requires_an_explicit_instance(self):
        from wizard_instances import select
        obs={'instance_choices':[dict(id='x',marker={'value':'一'},devices=[{'name':'一'}])]}
        for answers in ({},{'instance':'x'},{'scope':'confirm','instance':'y','objects':'confirm'}):
            with self.assertRaises(ValueError):
                select(dict(obs),answers)
        sample=dict(obs)
        select(sample,{'instance':'x','scope':'confirm','objects':'confirm'})
        self.assertEqual(sample['devices'],[{'name':'一'}])

    def test_opposite_side_of_continuous_wall_is_not_included(self):
        from wizard_instances import groups
        def marker(x,n):
            return dict(value=n,location=[x,0,0],native_reference=['A','B',n])
        base,other=marker(0,'首户'),marker(100,'次户')
        walls=[dict(location=['X','墙',[30,-50,0],[30,50,0]])]
        inner,outer=({'local':[x,10]} for x in (30,40))
        r=groups([base,other],[outer,inner],'首户',walls)
        self.assertEqual(r[0]['devices'],[inner])
