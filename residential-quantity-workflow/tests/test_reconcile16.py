"""Synthetic comparison books only. No dependency on historic project answers."""
import base64
import io
import sys
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reconcile16 as r


def row(n='2', **fields):
    return dict({'材料名称':'导管', '规格':'PC20', '单位':'管米', '数量':n,
                 '回路':'A', '户型':'西', '来源编号':'D1'}, **fields)


def book(text):
    return dict(op='read', file=base64.b64encode(text.encode()).decode())


class Compare(unittest.TestCase):
    def test_opposite(self):
        a,b = row('3'),row('1', 回路='B',来源编号='D2')
        out = r.compare([a,b],[row(),row(回路='B',来源编号='D2')])
        self.assertEqual([(i['多算'],i['漏算'],i['绝对差额']) for i in out['总量']],[('1','1','2')])
        self.assertEqual(len(out['回路']),2)

    def test_same_handle(self):
        for k in '楼栋 楼层 户型 配电箱 回路 图号 设备 线路 房间 芯号 事件'.split():
            with self.subTest(k=k):
                items = r.compare([row(**{k:'1'})],[row(**{k:'2'})])['明细']
                self.assertEqual(len(items),2)
                self.assertEqual({i['差额'] for i in items},{'2','-2'})

    def test_spec(self):
        out = r.compare([row()],[row(规格='PC25')])
        self.assertEqual(len(out['材料']),2)
        self.assertTrue(all('材料' in i['状态'] for i in out['明细']))

    def test_aggregate(self):
        total = {k:v for k,v in row('4').items() if k not in ('回路','户型','来源编号')}
        out = r.compare([row(),row(回路='B',来源编号='D2')],[total])
        self.assertFalse(out['回路'])
        self.assertFalse(out['明细'][0]['定位'])
        self.assertIn('总量',out['明细'][0]['状态'])

    def test_duplicate(self):
        for x in (row(),row('4')):
            self.assertIn('重复',r.compare([row(),x],[row()])['明细'][0]['状态'])

    def test_different_cores(self):
        a = [row(芯号='L'),row(芯号='N')]
        self.assertTrue(all('重复' not in i['状态'] for i in r.compare(a,a)['明细']))

    def test_import(self):
        raw=book('标题\n名称,型号,计量单位,工程量,其他项目\n管,20,m,1.245,空')
        data=r.dispatch(raw)
        self.assertEqual(data['header'],2)
        self.assertEqual(data['unknown'],['其他项目'])
        self.assertEqual(data['rows'][0]['数量'],'1.245')
        self.assertRaises(ValueError,r.dispatch,dict(raw,mapping={'单位':2,'数量':2}))

    def test_failure(self):
        for n in (None,True,'NaN','-1','1e300','1/2','=2',''):
            self.assertRaises(ValueError,r.compare,[row(n)],[row()])
        self.assertRaises(ValueError,r.compare,[{}],[row()])
        self.assertRaises(ValueError,r.compare,[],[row()])
        with self.assertRaises(ValueError):
            r.dispatch(book('名称,数量,单位,工程量\n灯,2,个,4'))

    def test_macro(self):
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w') as z:
            z.writestr('xl/vbaProject.bin',b'')
        self.assertRaisesRegex(ValueError,'宏',r.dispatch,dict(op='read',file=base64.b64encode(b.getvalue()).decode()))

    def test_unavailable_and_zero(self):
        i=r.compare([row()],[row('0')])['明细'][0]
        self.assertIsNone(i['相对差异'])
        n='1.'+'0'*92+'1'
        self.assertEqual(r.compare([row(n)],[row('1')])['明细'][0]['差额'],'0.'+'0'*92+'1')

    def test_decision(self):
        a,b=[row('1',备注='<img>')],[row()]
        d=dict(op='compare',left=a,right=b,sources=['软件自动算量','独立复算计算书'])
        i=r.dispatch(d)['明细'][0]
        for k,n in [('采用软件','1'),('采用对照','2'),('手工修改','0'),('暂缓',None)]:
            choice={i['id']:dict(choice=k,reason='核对',value='0')}
            j=r.dispatch(dict(d,decisions=choice))['明细'][0]
            self.assertEqual(j['复核量'],n)
            with self.assertRaises(ValueError):
                r.dispatch(dict(d,left=[row('3')],decisions=choice))
        self.assertRaises(ValueError,r.dispatch,dict(d,decisions={i['id']:dict(choice='手工修改',value=1,reason='')}))

    def test_csv_injection(self):
        out=r.dispatch(dict(op='export',left=[row(备注='=1+2')],right=[row()],sources=['软件自动算量','外部Excel工程量']))
        self.assertIn("'=1+2",out['csv'])

    def test_conditional_floor(self):
        raw=book('住户,类别,图幅,箱,回路,图线,材料,单位,状态,数量,原精度米,有效分量,事件,户实例\n'
                 '西,原户,S,P,C,H,BV,单线米,已选,2,2.0000001,1,A,项目户一\n'
                 '东,镜像,S,P,C,H,BV,单线米,已选,2,2.0000001,0,A,项目户二\n'
                 '西,原户,S,P,C,H,BV,单线米,暂缓,2,2.0000001,0,B,项目户一')
        out=r.dispatch(raw)
        self.assertEqual(len(out['rows']),1)
        x=out['rows'][0]
        self.assertEqual([x[k] for k in ('来源编号','户实例','配电箱','数量')],['H','项目户一','P','2.0000001'])
        self.assertEqual(out['skipped'],2)
        raw=book('类别,材料,单位,数量,状态,有效分量\n镜像,管,m,1,已选,1')
        self.assertRaises(ValueError,r.dispatch,raw)

    def test_old_book_filters(self):
        out=r.dispatch(book('户号,事件ID,来源事件ID,口径,材料规格,单位,数量,原精度\n'
                            '西,D1,X,原户条件量,管,管米,2,2.0000001\n东,D2,X,镜像参考,管,管米,2,2.0000001'))
        self.assertEqual(len(out['rows']),1)
        self.assertEqual(out['rows'][0]['事件'],'D1')

    def test_no_false_match(self):
        s=r.compare([row(户型='甲'),row(户型='乙')],[row('4',户型='')])['明细'][0]
        self.assertNotEqual(s['状态'],'一致')
        self.assertFalse(s['定位'])

    def test_no_percentage_truncation(self):
        x=r.compare([row('100000000000000000')],[row('1')])['明细'][0]
        self.assertGreater(float(x['相对差异'][:-1]),1e18)

    def test_clear_percentage(self):
        self.assertEqual(r.compare([row('0.000200')],[row('0.0002')])['明细'][0]['相对差异'],'0%')

    def test_distinct_materials_when_spec_missing(self):
        x=r.compare([row(规格='A'),row(规格='B')],[row('4',规格='')])['明细'][0]
        self.assertNotEqual(x['状态'],'一致')
        self.assertFalse(x['定位'])

    def test_duplicate_headers(self):
        self.assertRaises(ValueError,r.dispatch,book('名称,原精度,单位,原精度\n灯,1,件,1'))

    def test_incomplete_shared_identity(self):
        for k in ('楼栋','楼层','户型','户实例','图号','配电箱','回路','线路','来源编号','事件','规格','芯号','设备'):
            with self.subTest(field=k):
                unit={'设备':'件','芯号':'单线米'}.get(k,'管米')
                missing=row(单位=unit,**{k:''})
                good=row(单位=unit,**({'来源编号':'other'}|{k:'known'}))
                results=r.compare([missing,good],[missing,good])['明细']
                self.assertIn('待核',results[0]['状态'])
                self.assertFalse(results[0]['定位'])
                self.assertEqual(results[1]['状态'],'一致')
