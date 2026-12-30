"""Synthetic geometry and source-rebuilt public API, no project answers."""
import unittest
from decimal import Decimal
import test_wizard_intake as old


class Diagram14(unittest.TestCase):
    setUp=old.NewProject.setUp
    prepare=old.NewProject.prepare
    review=old.NewProject.review
    check=old.NewProject.check
    revise=old.NewProject.revise

    def call(self,action,**data):
        if action in ('preview','survey'):
            data.setdefault('policy','diagram-v3')
        return old.NewProject.call(self,action,**data)

    def test_replay_and_scope(self):
        self.prepare(1)
        first=self.review(auto=True)
        self.check(first,2,'2.2','6.6')
        self.assertTrue(first['discovery']['configuration'])
        self.assertEqual(self.call('read',version=first['id']),first)
        self.assertTrue(self.call('intake_export',version=first['id']))
        with self.assertRaises(ValueError):
            self.review(policy='diagram-v2')
        self.check(self.review(),2,'2.2','6.6')
        p=self.source/'电气.dxf'
        p.write_bytes(p.read_bytes()+b'\n')
        with self.assertRaises(ValueError):
            self.call('read',version=first['id'])

    def test_unreviewed_exception(self):
        self.prepare(1)
        self.revise(lambda s:s.replace('2\nA\n1\nT\n','2\nA\n1\n本件由其他专业负责\n'))
        self.check(self.review(auto=True),1)
        self.check(self.review(),1)


    def test_path_and_schedule_source(self):
        self.prepare(1)
        src=(self.source/'电气.dxf').read_bytes().decode('gb18030')
        layer='P$POWER-支路'
        for a,b in [(layer,layer+'-消防专用'),(layer,layer+'-已取消'),(layer,layer+'\n30\n110'),
                    ('X2','X2\n30\n500'),('普通插座','普通插座\n230\n-1'),
                    ('BV-3x2.5-PC20-FC','BV-3x2.5-PC20-FC\n72\n1\n11\n48000\n21\n5000')]:
            with self.subTest(key=a,value=b):
                self.revise(lambda _:src.replace('\n'+a+'\n','\n'+b+'\n'))
                self.check(self.review(auto=True),2)
                self.check(self.review(),2)

    def test_remark_ownership(self):
        from test_wizard_evidence import BoundEvidence
        self.prepare(2)
        src=(self.source/'电气.dxf').read_bytes().decode('gb18030')
        for note,expected in [('明装',(2,'6.4','19.2')),('400V 12A',(2,'6.4','19.2')),
                              ('本设备不属于本工程',(2,'6.4','19.2')),
                              ('本户全部不属于本工程',(0,)),('明装，其余同本设备',(0,)),('其他安装说明',(0,))]:
            with self.subTest(note=note):
                data=BoundEvidence.augment(self,src,note,43426).replace('$TEXT$','备注')
                self.assertEqual(data.count('备注'),1)
                self.revise(lambda _:data)
                self.check(self.review(auto=True),*expected)

    def test_diagonal_ambiguity_keeps_no_exemption(self):
        from intake_fixture import Document
        self.prepare(1)
        doc=Document(65535)
        doc.owners['*Model_Space']='1001'
        doc.path([(41913,4607),(42113,4807)],'P$POWER-支路')
        extra=doc.objects['*Model_Space']
        self.revise(lambda s:s.replace('0\nENDSEC\n0\nEOF\n',extra+'0\nENDSEC\n0\nEOF\n'))
        self.check(self.review(auto=True),2)
        self.check(self.review(),2)

    def test_isolated_arrow(self):
        from intake_fixture import Document
        self.prepare(2)
        src=(self.source/'电气.dxf').read_bytes().decode('gb18030')
        # Second branch leaves the same panel vertically. Extra leader hits only the first.
        for label,tip,duplicate,expected in [
                ('RT8',(42126,4914),False,(3,'6.4','19.2')),
                ('RT8',(42126,4914),True,(3,'6.4','19.2')),
                ('X5',(42126,4914),True,(3,)),
                ('X5',(42126,4914),False,(3,)),
                ('RT8',(42126,4954),False,(0,)),
                ('RT8',(41026,4914),True,(0,)),
                ('所有回路取消',(42126,4914),False,(0,))]:
            with self.subTest(label=label,tip=tip,duplicate=duplicate):
                doc=Document(65535)
                doc.owners['*Model_Space']='2001'
                doc.label(label,(42226,5000),tip)
                if duplicate:
                    doc.path([(43426,4914),(41026,4914)],'WIRE-X')
                extra=doc.objects['*Model_Space']
                self.revise(lambda _:src.replace('0\nENDSEC\n0\nEOF\n',extra+'0\nENDSEC\n0\nEOF\n'))
                r=self.review(auto=True)
                self.check(r,*expected)
                self.assertEqual(r,self.call('read',version=r['id']))


class Spatial(unittest.TestCase):
    def test_grid_respects_wall_and_tie(self):
        from wizard_walk import partition
        walls=[{'location':[axis,'A',a,b]} for axis,a,b in [
            ('X',[0,0],[0,8000]),('X',[4000,0],[4000,8000]),('X',[8000,0],[8000,8000]),
            ('Y',[0,0],[8000,0]),('Y',[0,8000],[8000,8000])]]
        markers=[[1000,4000],[5000,4000]]
        self.assertEqual(partition(markers,walls,[[3900,4000],[4100,4000]]),[0,1])
        self.assertEqual(partition(markers,walls[:1]+walls[2:],[[3000,4000]]),[None])

    def test_unknown_source(self):
        from wizard_walk import partition
        self.assertEqual(partition([[0,0],[1000,500]],[],[[100,200]]),[None])

    def test_schedule_unique_fields(self):
        from wizard_feed import terms
        row=['L.N.PE','RCB0-32/1P+N C20/30mA','K6','BYJ-3x6-PC20-WC','FC','普通插座+弱电箱电源']
        r=terms(row,'K6')
        self.assertEqual((r['wire'],r['cores'],r['pipe']),('BYJ6',3,'PC20'))
        for bad in [row*2,row+['K9'],row+['共同敷设'],row[:-1]+['消防电源'],
                    row[:3]+['BV-4x6-PC20-WC']+row[4:],row[1:],row[:-1]+['普通插座']]:
            self.assertIsNone(terms(bad,'K6'))
        self.assertIsNone(terms(row,'K5'))

    def test_length_exact_raw(self):
        from wizard_feed import length
        self.assertEqual(length([['-0.25','-0.1'],['2.75','3.9']]),Decimal(5))
        for bad in [[['10','20']]*2,[['10','5'],['10','NaN']],[['10','5']]]:
            with self.assertRaises(ValueError):
                length(bad)

    def test_alignment_and_competition(self):
        from wizard_feed import match_face
        a=[[0,0],[300,0],[300,100],[0,100]]
        b=[[-180,0],[420,0],[420,200],[-180,200]]
        c=[[-180,0],[420,0],[420,-200],[-180,-200]]
        self.assertTrue(match_face(a,b))
        self.assertFalse(match_face(a,c))
        self.assertFalse(match_face(a,[[x+500,y] for x,y in b]))

    def test_wall_titles_require_positive_sources(self):
        from wizard_intake import _electric_scope
        from copy import deepcopy
        labels={'定位':'住户定位图','图例':'电气设备图例','系统':'住户配电系统',
                '动力':'户内动力平面图','楼层':'本层动力布置'}
        obs=dict(wall_review=True,lines=[],rows=[],
                 sheets={k:dict(source='共同图册',title=t,discipline=None,sheet='F'+str(n+1))
                         for n,(k,t) in enumerate(labels.items())})
        self.assertTrue(_electric_scope(obs))
        self.assertFalse(_electric_scope(dict(obs,wall_review=False)))
        self.assertFalse(_electric_scope(dict(obs,lines=[{}])))
        for sheet,field,value in [('定位','discipline','给排水'),('定位','discipline','电气'),
                                  ('图例','title','设备图例'),('图例','title','强电图例已作废'),
                                  ('楼层','title','动力消防图'),('系统','title','配电系统已拆除'),
                                  ('动力','source','外部图'),('楼层','sheet','F1')]:
            bad=deepcopy(obs)
            bad['sheets'][sheet][field]=value
            self.assertFalse(_electric_scope(bad))
        for sheet in obs['sheets'].values():
            sheet['discipline']='电气'
        self.assertTrue(_electric_scope(obs))
        obs['sheets']['图例']['discipline']='消防'
        self.assertFalse(_electric_scope(obs))

    def test_conditions(self):
        from wizard_discovery import clauses
        a=clauses('除厨房外，未注明均按明装；卫生间不预留；走道仅预埋。其余同A3，详见系统图。')
        self.assertEqual(a[0]['effect'],'例外')
        self.assertEqual([v['effect'] for v in a[1:]],['不预留','仅预埋','引用待核'])
        self.assertTrue(all(v['applicable'] is None for v in a))


class Branch(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace
        self.raw={'0':['LWPOLYLINE'],'10':['-8.25','4.25'],'20':['1','1']}
        self.db=SimpleNamespace(raw={'A1':self.raw})
        self.lines=[dict(native_reference=['D','A1'],world=[[-8.25,1,0],[4.25,1,0]],layer='线')]
        self.panel=dict(edges=[(['D','E','F'],[[-8.25,0,0],[-8.25,2,0]])])
        self.dev=dict(category='插座',native_reference=['G','H'],aliases={'动力':dict(location=[4.25,1,0])},
                      legend_candidates=[dict(text='单相五孔插座')])
        self.arrows=[dict(text='K5',tips=[[0,1]])]

    def bind(self):
        from wizard_feed import _incident
        return _incident(self.db,self.lines,self.panel,[self.dev],self.arrows)

    def test_unique_touched_segment(self):
        self.assertEqual(self.bind()['raw_mm'],[['-8.25','1'],['4.25','1']])
        self.lines[0]['world'].reverse()
        self.assertEqual(self.bind()['edge'],['D','E','F'])

    def test_other_end_or_duplicate_blocks(self):
        for seg in [[[0,1,0],[0,2,0]],[[1,0,0],[1,1,0]],[[1,1,0],[3,1,0]],[[4.25,1,0],[8,1,0]]]:
            self.lines[1:]=[dict(world=seg)]
            with self.assertRaises(ValueError):
                self.bind()
        self.lines[1:]=self.lines[:1]
        with self.assertRaises(ValueError):
            self.bind()

    def test_label_competes(self):
        for tips in [[],[[0,2]],[[4.25,1]],[[0,1],[3,1]]]:
            self.arrows[0]['tips']=tips
            with self.assertRaises(ValueError):
                self.bind()
        self.arrows=[dict(text=c,tips=[[0,1]]) for c in ('K5','K7')]
        with self.assertRaises(ValueError):
            self.bind()

    def test_raw_conflict(self):
        for field,items in [('30',['0']),('70',['1']),('1000',['OTHER']),('1001',['X'])]:
            self.raw[field]=items
            with self.assertRaises(ValueError):
                self.bind()
            self.raw.pop(field)
        for label in ['消防','弱电','报警','照明']:
            self.lines[0]['layer']=label
            with self.assertRaises(ValueError):
                self.bind()

    def test_group_choices(self):
        from wizard_instances import select
        feed=dict(line=self.lines[0],row=dict(panel='KK3'))
        group=dict(walk=True,id='C',marker='P',devices=[self.dev,dict(family=True)],feed=feed)
        for answer in ['legend',None,'skip']:
            obs=dict(instance_choices=[group])
            select(obs,dict(instance='C',scope='confirm',objects='confirm',family=answer,schedule='skip'))
            self.assertEqual(len(obs['devices']),2 if answer=='legend' else 1)
            self.assertEqual(obs['feed'],feed)  # retained as evidence, no ledger
            self.assertNotIn('ledger',obs)
        for answer in [{},dict(scope='confirm',objects='confirm',instance='foreign')]:
            with self.assertRaises(ValueError):
                select(dict(instance_choices=[group]),answer)
