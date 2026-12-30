"""Independent evidence and denial examples for the new survey."""
from decimal import Decimal as D
import unittest

import circuit_takeoff as c


def legend(name, volts='250V 10A', height='底边距地0.3m安装'):
    return dict(text=name, ratings=[dict(text=volts)], mounting_cells=[dict(text=height)],
                status='candidate', exceptions=[])


class SurveyEvidence(unittest.TestCase):
    def test_synonym_and_bottom(self):
        for text in ('单相二、三极暗插座','单相5孔暗装插座','普通五孔暗装插座','单相二三极组合暗装插座'):
            with self.subTest(text=text):
                role=c.socket_role(legend(text, height='底距地面300mm暗装'))
                self.assertEqual(role['purpose'],'ordinary')
                self.assertEqual(role['bottom_m'],'0.3')
                self.assertEqual(role['voltage'],'250')
                self.assertEqual(role['mount'],'暗装')

    def test_dedicated_is_not_general(self):
        for text, role in [('1位暗装床头柜单相二三极安全型插座','bedside'),
                           ('床头五孔插座','bedside'),('厨用五孔暗装插座','kitchen'),
                           ('油烟机三孔暗装插座','hood'),('洗衣机三孔暗装插座','washer')]:
            with self.subTest(text=text):
                self.assertEqual(c.socket_role(legend(text))['purpose'],role)
        for text in ('电视五孔暗装插座','普通三孔暗装插座','厨房排风机插座','3位普通5孔插座',
                     '三相五孔暗装插座','厨房床头五孔插座','明装五孔插座','单相五孔插座取消'):
            self.assertIsNone(c.socket_role(legend(text)))

    def test_conflicting_evidence(self):
        row=legend('单相五孔暗装插座')
        for change in (dict(exceptions=['取消']),dict(ratings=[dict(text='380V 10A')]),
                       dict(ratings=[dict(text='250V 10A'),dict(text='220V 16A')])):
            self.assertIsNone(c.socket_role(dict(row,**change)))
        for height in ('中心距地0.3m安装','底边距地300安装','底边距地0.3m或0.5m'):
            self.assertIsNone(c.socket_role(legend(row['text'],height=height))['bottom_m'])

    def test_circuit_purpose(self):
        for text in ('空调外机','空调室外机','空调室外机电源'):
            self.assertEqual(c.system_role(text),'outdoor')
        for text in ('厨房插座','厨用插座','厨房电源插座'):
            self.assertEqual(c.system_role(text),'kitchen')
        for text in ('空调室内机','厨房照明','厨房插座备用','空调内外机','空调室外机取消'):
            self.assertIsNone(c.system_role(text))

    def test_native_side(self):
        floor=dict(slab_m='8.9',finish_m='9.0',upper_m='11.9')
        for method in ('CC/WC','WC CC','ＷＣ／ＣＣ'):
            self.assertEqual(c._vertical(floor,'0.5',True,method),(D('11.9'),D('9.5')))
            self.assertEqual(c._vertical(floor,'0.5',False,method),(D('9.5'),D('11.9')))
        self.assertEqual(c._vertical(floor,'0.5',True,'WC/FC'),(D('8.9'),D('9.5')))
        for method in ('CC/FC/WC','SCE','WC','CC/未知',None):
            with self.assertRaises(ValueError):
                c._vertical(floor,'0.5',True,method)
        for upper in ('9.3',None):
            with self.assertRaises(ValueError):
                c._vertical(dict(floor,upper_m=upper),'0.5',True,'CC/WC')

    def test_self_retracing_line(self):
        for raw in ([0,20,10],[0,10,20,15]):
            with self.assertRaises(ValueError):
                c._meters(dict(raw_mm=[[str(x),'0'] for x in raw],world=[[x,0,0]for x in raw]))

    def test_invalid_core_profile(self):
        row=dict(model='BV',size='4',n=3,traces={'L.N.PE':['S']})
        for width in ('Infinity', True, '12e3'):
            with self.assertRaises(ValueError):
                c._reserve(row,dict(width_mm=width,height_mm='300'))


class SurveyBranch(unittest.TestCase):
    def setUp(self):
        # A unique vertical cut from K to H, crossed by an unrelated horizontal line.
        def line(a,b):
            return dict(world=[[*a,0],[*b,0]],layer='wire',sheet='diagram')
        self.lines=dict(initial=line((-5,0),(0,0)),left=line((0,1),(0,3)),
                        right=line((0,5),(0,7)),other=line((-5,4),(5,4)),
                        one=line((1,7),(3,7)),two=line((3,10),(3,7)),three=line((3,10),(5,10)))
        self.hits={(k,i):{} for k in self.lines for i in (0,1)}
        for k,i,name in [('initial',1,'K'),('left',0,'K'),('right',1,'H'),('one',0,'H'),('three',1,'W')]:
            self.hits[k,i]={name:[]}
        self.proof=dict(washer_candidates={'W':dict(projection=dict(placement_delta_mm=4.0))})
        self.known={'H':dict(legend_candidates=[legend('抽油烟机三孔暗装插座')])}

    def branch(self):
        def check(k,*,branch=False):
            a,b=self.lines[k]['world']
            return D(sum(abs(x-y) for x,y in zip(a,b)))/1000
        return c._laundry(self.proof,self.lines,self.hits,self.known,'K','initial',check)

    def test_unique_reversed_fold_and_segment_order(self):
        result=self.branch()
        self.assertEqual(result['parts'],[['one',0,'0.002'],['two',1,'0.003'],['three',0,'0.002']])
        self.assertEqual(result['bridge']['crossers'],['other'])
        self.assertEqual(result['to_device'],'W')

    def test_identical_endpoint_does_not_resolve_a_second_symbol(self):
        self.hits['three',1]['X']=[]
        with self.assertRaises(ValueError):
            self.branch()

    def test_competing_branch_at_fold(self):
        self.lines['branch']=dict(world=[[3,7,0],[6,7,0]],sheet='diagram',layer='wire')
        self.hits['branch',0]=self.hits['branch',1]={}
        with self.assertRaises(ValueError):
            self.branch()

    def test_unrelated_appliance(self):
        self.known['H']['legend_candidates']=[legend('冰箱三孔暗装插座')]
        with self.assertRaises(ValueError):
            self.branch()

    def test_detached_bridge(self):
        self.lines['other']['world']=[[2,4,0],[8,4,0]]
        with self.assertRaises(ValueError):
            self.branch()

    def test_layer_change_inside_chain(self):
        self.lines['two']['layer']='other'
        with self.assertRaises(ValueError):
            self.branch()

    def test_missing_projection(self):
        self.proof['washer_candidates'].clear()
        with self.assertRaises(ValueError):
            self.branch()


class SurveyProjectScenario(unittest.TestCase):
    def setUp(self):
        self.sources=dict(electric=dict(file='power.dxf',sha256='d'*64))
        settings=dict(living_layout='A',floor='3',building='B',dxf='d'*64,project_number='test',
                      revision='X',plans={'A':[[0,0],[2000,0],[2000,2000],[0,2000]]},
                      neighbour_search_mm=250,pitch_mm='125')
        self.project=dict(sources=self.sources,settings=settings,rules=dict(pitch='a'*64,living='b'*64))
        self.pair=dict(positions=[[300,500],[300,651]],display_mm=151,edge='line',ends=['S','T'],circuit='L')
        self.data=dict(proof=dict(selection=dict(layout='A',building='B',floor='3'),sources=self.sources,
                       sheets={'动力':dict(sha256='d'*64,project_number='test',revision='X',building='B')},
                       instance='unitA',jumper_candidates=[self.pair]),
                       events=[dict(kind='vertical',edge='line',device='S',circuit='L',wire='BV4',pipe='PC20')])

    def test_project_pitch_not_symbol_scale_or_display_distance(self):
        result=c._jumper_scenario(self.data,self.project,'f'*64)
        self.assertEqual(result['pipe_m'],'0.125')
        self.assertEqual(result['wire_m'],dict(L='0.125',N='0.125',PE='0.125'))
        self.assertEqual(result['status'],'scenario_only')
        self.assertIsNone(result['formal_quantity'])
        self.assertEqual(len(self.data['events']),1)

    def test_cross_version_or_wrong_layout(self):
        for k,v in [('floor','4'),('living_layout','B'),('building','C'),('project_number','elsewhere'),
                    ('revision','Y'),('dxf','c'*64),('pitch_mm','0'),('pitch_mm','NaN')]:
            with self.subTest(key=k),self.assertRaises(ValueError):
                c._jumper_scenario(self.data,dict(self.project,settings={**self.project['settings'],k:v}),'f'*64)

    def test_overlapping_households(self):
        plans=self.project['settings']['plans']
        plans['B']=plans['A']
        with self.assertRaises(ValueError):
            c._jumper_scenario(self.data,self.project,'f'*64)

    def test_no_selected_pair_or_more_than_one(self):
        for values in [[],[self.pair,self.pair]]:
            self.data['proof']['jumper_candidates']=values
            with self.assertRaises(ValueError):
                c._jumper_scenario(self.data,self.project,'f'*64)

    def test_changed_project_file_and_duplicate_keys(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from hashlib import sha256
        with TemporaryDirectory() as temp:
            f=Path(temp)/'fixture.json'
            f.write_bytes(b'{"a":1,"a":2}')
            for pin in ['x'*64,sha256(f.read_bytes()).hexdigest()]:
                with self.assertRaises(ValueError):
                    c.replay_jumper(temp,{},'unitA',project_path=f,sha256=pin)
