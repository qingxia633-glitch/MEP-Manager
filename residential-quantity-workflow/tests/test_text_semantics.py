"""Independent drawing expressions and negative cases, no project fixture."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from test_project_atlas import row, rect, source, title
from init_project import main
from dwelling_register import family, equipment
from project_legend import device, material
from review_equipment import select, apply


def candidate(name,label,layer="照明",role="照明",quantity=None):
    symbol=dict(local=[6,7],area="unit",p=[6,7,0],layer="E-"+layer,tag="Y",
                transform=dict(base=0,rotation=0,normal=1,scale=1),definition="lamp")
    card=dict(id="B",model="sym",category=name,aliases=[dict(view="plan",h="C")],
              native="fixture",legend="sample",system="power",room=None,contract=None)
    views=[dict(scope=dict(sheet=v),devices=[dict(symbol,h=h)])
           for v,h in (("loc","B"),("plan","C"))]
    inv=dict(views=views,location="loc",cards=[card])
    atlas=dict(legend={"sym":dict(label=["D",label,[3,4],[]],symbol="X")},
               sheets={v:dict(attrs=dict(专业="电气",图名=role+"平面图",版本="A"))
                       for v in ("loc","plan")})
    report=dict(state="隔离条件分量",scope=dict(layout="unit",revision="A"),
                devices=[dict(id="B",category=name,quantity=quantity)])
    return equipment(report,dict(request=dict(schedule=dict(inventory=inv))),atlas,1)


class DeviceEvidence(unittest.TestCase):
    def test_noun_first(self):
        for prefix in ("防水","防溅","厨房","床头","空调","卫生间","厨房防水","空调室外机"):
            for item in ("五孔插座","开关","接线盒","配电箱","照明灯"):
                with self.subTest(prefix=prefix,item=item):
                    entity={"五孔插座":"插座","照明灯":"灯具"}.get(item,item)
                    self.assertEqual(device(prefix+item)["semantic"]["entity"],entity)
                    self.assertIn("灯" if entity=="灯具" else entity,family(prefix+item))

    def test_roles(self):
        d=device("厨房防水五孔插座","暗装")["semantic"]
        self.assertIn("厨房",d["space"])
        self.assertNotIn("厨房",d["service"])
        self.assertIn("防水",d["protection"])
        self.assertIn("空调",device("空调插座")["semantic"]["service"])
        self.assertEqual(family("卫生间等电位箱"),"等电位箱")

    def test_accessory(self):
        self.assertEqual(family("弱电箱"),"弱电箱")
        self.assertEqual(family("弱电箱内独立五孔"),"箱内电源")
        self.assertEqual(device("弱电箱内独立五孔")["semantic"]["host"],"弱电箱")
        self.assertNotEqual(family("弱电箱内"),"箱内电源")

    def test_unknown_and_compound(self):
        for name in ("防水","厨房","空调室外机","床头","双联","单联","未知"):
            self.assertIsNone(device(name)["semantic"]["entity"])
        for name in ("带开关插座","多联组合面板","厨房插座及开关","配电箱附灯具"):
            self.assertEqual(device(name)["semantic"]["status"],"compound")

    def test_contradictory_layers(self):
        for name,label in (("防水五孔插座","防水插座"),("防水开关","防水开关"),
                           ("防水接线盒","防水接线盒"),("防水灯具","防水开关"),
                           ("防水灯","防水灯带插座"),("普通灯","吸顶灯，取消")):
            with self.subTest(name=name,label=label):
                rows=candidate(name,label)
                self.assertFalse(rows[0]["reviewable"])
                with self.assertRaises(ValueError):
                    select(rows,"project",[1],"review","synthetic")

    def test_legitimate_projection(self):
        for args in [("普通灯","吸顶灯"),("防水吸顶灯","防水灯具"),
                     ("接线盒","接线盒","动力","动力"),
                     ("厨房五孔插座","厨房五孔暗装插座","插座","动力"),
                     ("床头柜插座","床头柜插座","插座","动力")]:
            rows=candidate(*args)
            proof=select(rows,"project",[1],"review","synthetic")
            apply(rows,"project",proof)
            self.assertEqual(rows[0]["conditional"],1)
            self.assertIsNone(rows[0]["installed"])

    def test_forged_reviewable(self):
        rows=candidate("防水灯","防水开关")
        rows[0].update(category="防水灯",reviewable=True)
        with self.assertRaises(ValueError):
            select(rows,"project",[1],"review","synthetic")

    def test_reject_supplied_count_conflict(self):
        with self.assertRaises(ValueError):
            candidate("普通五孔插座","防水开关","插座","动力",1)

    def test_kitchen_compound(self):
        for text in ("厨房五孔开关","厨房五孔插座+开关","厨房五孔插座，利旧",
                     "非厨房五孔插座","厨房五孔插座取消安装"):
            self.assertFalse(candidate("厨房五孔插座",text,"插座","动力")[0]["reviewable"])


class PipeExpressions(unittest.TestCase):
    def test_scale(self):
        for phrase in ("2×JDG20","２＊ＪＤＧ２０","2xJDG20","2根JDG20","JDG20两根",
                       "2 × \n JDG 20",r"2\U+00D7JDG20",r"2×\PJDG20"):
            with self.subTest(phrase=phrase):
                item=material(phrase)
                self.assertEqual(item["raw"],phrase)
                self.assertEqual(item["pipe_terms"][0]["count"],2)
                self.assertFalse(item["eligible"])

    def test_pipe_list(self):
        self.assertEqual([(p["model"],p["diameter"],p["count"])
            for p in material("JDG20+JDG25+2×PC25+2×SC50")["pipe_terms"]],
            [("JDG","20",1),("JDG","25",1),("PC","25",2),("SC","50",2)])

    def test_wire_pipe_separation(self):
        for text,n,g in (("BV-3×4-RPE25",1,1),("BV-3×4-2×RPE25",2,1),
                         ("2×(BV-3×4)-2×PC25",2,2)):
            data=material(text)
            self.assertEqual(data["wire_terms"][0]["groups"],g)
            self.assertEqual(data["wire_terms"][0]["count"],3)
            self.assertEqual(data["pipe_terms"][0]["count"],n)
            self.assertEqual(data["circuits"],[])

    def test_multi_core_group(self):
        data=material("2×(YJV-4×35+1×16)-SC100")
        cable,=data["wire_terms"]
        self.assertEqual((cable["groups"],cable["count"],cable["section"]),(2,4,"35"))
        self.assertEqual(cable["additional"],[dict(count=1,section="16")])
        self.assertEqual(data["pipe_terms"][0]["count"],1)

    def test_grouped_fire(self):
        data=material("WDZN-RYJS-2×1.5-JDG20")
        self.assertEqual(data["circuits"],[])
        w,=data["wire_terms"]
        self.assertEqual((w["count"],w["groups"],w["section"]),(2,1,"1.5"))
        self.assertIsNone(data["pipe_terms"][0]["axis"])

    def test_reference(self):
        data=material("JDG25，余同")
        self.assertTrue(data["reference_required"])
        self.assertFalse(data["eligible"])

    def test_contested(self):
        for t in ("2×JDG20三根","0×PC25","2×(PC20+PC25)","2.5×SC50"):
            a=material(t)
            self.assertTrue(a["uncertain"])
            self.assertFalse(a["eligible"])


class Reservations(unittest.TestCase):
    def test_negative(self):
        for t in ("不预留","非预留管 PC25","BV-3×4-SC20 不预留","无需预留","取消预留",
                  "原预留取消","不得预留","不 得 预 留","不再预留","无须预留"):
            with self.subTest(expression=t):
                a=material(t)
                self.assertIs(a["reserved"],False)
                self.assertNotEqual(a["reservation"]["wiring"],"power")

    def test_positive(self):
        for t in ("预留","预留SC20","预留空管","预留线","SC20 预留","预留接线盒"):
            self.assertIs(material(t)["reserved"],True)

    def test_target(self):
        for t,k in (("预留空管","pipe"),("预留接线盒","junction"),("预留插座位置","position"),
                    ("空调预留回路","circuit"),("备用回路","circuit"),("预留导线","wire")):
            self.assertEqual(material(t)["reservation"]["target"],k)

    def test_wiring(self):
        for t,k in (("只预留管不穿线","none"),("预留管并穿铁丝","pilot"),("预留管并穿引线","pilot"),
                    ("预留管并穿BV线","power"),("本次不穿线","none"),("本次穿线","specified")):
            self.assertEqual(material(t)["reservation"]["wiring"],k)

    def test_uncertain(self):
        for t in ("除注明预留外均穿线","除不预留区域外","并非不预留","不得不预留",
                  "如有需要预留","预留管，另一路不预留","预留及本次安装","预留空管并穿电源线"):
            with self.subTest(expression=t):
                self.assertIsNone(material(t)["reserved"])
                self.assertIn(material(t)["reservation"]["status"],("conflict","conditional","unknown"))

    def test_history(self):
        for t,k in (("原预留管利用","reuse"),("利旧管穿新线","reuse"),("已预留","existing"),
                    ("本次安装范围外","excluded"),("后期施工","future")):
            self.assertEqual(material(t)["reservation"]["stage"],k)
            self.assertIsNot(material(t)["reserved"],True)

    def test_public_dxf(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            src=root/"src"
            src.mkdir()
            phrases=["JDG20","2×JDG20","非预留管 PC25","预留插座位置","防水五孔插座","本次不穿线"]
            source(src/"demo.dxf",title(name="设计说明")+rect()+sum((row("TEXT",f"{80+i:X}","A",
                   (10,6),(20,i+7),(40,1),(1,t)) for i,t in enumerate(phrases)),[]))
            main(["init-project","--inputs",str(src),"--building","B","--floor","3","--layout","2",
                  "--output",str(root/"out")])
            a=json.loads((root/"out/draft.json").read_bytes())["atlas"]
            seen={r["raw"]:r for r in a["materials"]}
            self.assertEqual(seen["2×JDG20"]["pipe_terms"][0]["count"],2)
            self.assertFalse(seen["非预留管 PC25"]["reserved"])
            self.assertEqual(seen["预留插座位置"]["reservation"]["target"],"position")
            self.assertIn("本次不穿线",seen)
            self.assertEqual(next(r for r in a["rules"] if r["text"]=="防水五孔插座")["parsed"]["semantic"]["entity"],"插座")


class IndependentVariants(unittest.TestCase):
    def test_circuit_and_root_are_independent(self):
        data=material("3回路共穿2根JDG25")
        self.assertEqual(data["circuit_counts"],[3])
        self.assertEqual(data["pipe_terms"][0]["count"],2)
        self.assertIsNone(data["pipe_terms"][0]["shared"])

    def test_partial_reserve(self):
        for text in ("2×JDG20（备用1根）","3根PC25其中预留1根","3×SC50（2用1备）"):
            data=material(text)
            self.assertEqual(data["allocations"][0]["count"],1)
            self.assertTrue(data["uncertain"])
            self.assertIsNone(data["reserved"])

    def test_unknown_multiplier_scope(self):
        for text in ("2×(BV-3×4-RPE25)","2×(JDG20+PC25)"):
            data=material(text)
            self.assertEqual(data["groups"][0]["multiplier"],2)
            self.assertTrue(data["uncertain"])
            self.assertTrue(all(p["count"] is None for p in data["pipe_terms"]))

    def test_cad_prefix_and_lists(self):
        for text in ("2SC25","SC25(2根)","SC25×2",r"2\~SC25","2(SC25)"):
            self.assertEqual(material(text)["pipe_terms"][0]["count"],2)
        self.assertEqual(material("2×YJV-3×6")["wire_terms"][0]["cable_count"],2)
        self.assertTrue(material("JDG20或SC25")["uncertain"])

    def test_limit_standalone_context(self):
        for t in ("配电箱出线","插座安装高度","插座（甲供）","厨房插座配管","普通灯，拆除"):
            self.assertNotEqual(device(t)["semantic"]["status"],"single")

    def test_legend_exclusion_column(self):
        from cad_capture import _legend
        class DB:
            model="A"
            entities=["1"]
            raw={"1":{"0":["INSERT"],"8":["E"],"10":["10"],"20":["10"]},"2":{},"3":{}}
            decoded={"2":["2","普通灯",[100,10],[]],"3":["3","本次不安装",[12000,10],[]]}
            def tags(self,h): return {"A":"S"}
            def attributes(self,h):return []
            def owner(self,h):return "A"
        config=dict(layers=dict(device="E"),legend=dict(K=dict(text="普通灯",sample="S")))
        sheets={"s":dict(category="图例",boundary=[[0,0],[20000,2000]])}
        with self.assertRaises(ValueError):
            _legend(DB(),sheets,config)

    def test_application_scope(self):
        from cad_capture import schedule
        from unittest.mock import patch
        class DB:
            model="C"
            entities=list("ABCDE")
            raw={}
        for v in ("普通插座","普通插座+弱电箱电源","取消普通插座","非普通插座","普通插座预留回路"):
            for i,t in enumerate(["AL","WL1","RCB",v,"L.N.PE"]):
                DB.raw["ABCDE"[i]]={"0":["TEXT"],"1":[t],"10":[str(i*10)],"20":["100" if i==0 else "60"],"40":["5"]}
            sheets={"s":dict(category="配电系统",frame="F",boundary=[[0,0],[120,120]])}
            with patch("cad_capture._system"):
                row,=schedule(DB(),sheets,"U","AL")
            self.assertEqual(row["use"]=="socket",v in ("普通插座","普通插座+弱电箱电源"))

    def test_section_is_not_a_prefix(self):
        for mark in ("BV-3 × 4 PC25","BV-3 × 4　PC25","WL1-BV-3×4-PC25"):
            data=material(mark)
            self.assertEqual(data["pipe_terms"][0]["count"],1)
            self.assertEqual(data["wire_terms"][0]["section"],"4")
        self.assertEqual(material("WL1-2×(YJV-4×35+1×16)-SC100")["wire_terms"][0]["groups"],2)

    def test_reject_partial_quantity(self):
        for mark in ("2至3根JDG20","JDG20 2~3根","JDG20 0根","BV-3×0-JDG20","-2×JDG20"):
            self.assertTrue(material(mark)["uncertain"],mark)
        for mark in ("十二根JDG20","JDG20十二根"):
            self.assertEqual(material(mark)["pipe_terms"][0]["count"],12)

    def test_scope_qualifiers(self):
        for note in ("预留？","预留与否由甲方确定","仅有设备时预留","取消原预留管","不得留空管",
                     "预留做法作废","非本次施工","不得不穿线","预留不属本合同范围"):
            self.assertIsNot(material("SC20 "+note)["reserved"],True,note)

    def test_scope_separation(self):
        for note in ("免预留","免做预留","预留管另计","预留管及接线盒","预留管，另预留接线盒",
                     "预留管甲方自理","预留待施工","预留管交房后实施","待甲方确认后预留"):
            self.assertIsNot(material("SC20 "+note)["reserved"],True,note)
        for note in ("禁穿电源线","不准穿线","无需另穿电源线","不负责穿线","穿线取消"):
            self.assertIn(material("SC20 "+note)["reservation"]["wiring"],("none",None),note)
        for note in ("不取消预留","未取消预留","非利旧预留管"):
            self.assertIsNone(material("SC20 "+note)["reservation"]["stage"])
        self.assertIs(material("SC20 预留空管")["reservation"]["empty_pipe"],True)
        self.assertIsNone(material("SC20 预留")["reservation"]["empty_pipe"])

    def test_pipe_sets_and_scoped_exclusion(self):
        for t in ("2组JDG20","2套JDG20"):
            m=material(t)
            self.assertTrue(m["uncertain"])
            self.assertIsNone(m["pipe_terms"][0]["count"])
            self.assertEqual(m["pipe_terms"][0]["sets"],2)
        self.assertTrue(material("本次不施工")["reservation"]["observed"])

    def test_restricted_placement(self):
        for t in ("照明（已作废）","照明（取消）","照明（非本期）","照明（原有）"):
            self.assertFalse(candidate("普通灯","吸顶灯","照明",t)[0]["reviewable"])
        self.assertFalse(candidate("普通灯","吸顶灯","拆除-照明")[0]["reviewable"])

    def test_diameter_cannot_multiply_contents(self):
        for t in ("PC25（BV-3×4）","JDG20（备用PC25）","JDG20（另设2根PC25）"):
            self.assertEqual(material(t)["groups"],[])
        self.assertFalse(material("2根JDG20，不预留1根")["allocations"])

    def test_cancellation_subject(self):
        for t in ("SC20 预留管，穿线取消","SC20 预留管，取消原穿线","SC20 管预留，接线盒取消"):
            self.assertIsNone(material(t)["reserved"])
        for t in ("二期施工","由甲方自理","合同外","另包","仅示意"):
            self.assertEqual(device("插座",t)["semantic"]["status"],"review")

    def test_exclusion_on_another_action(self):
        d=material("2×JDG20，预留1根、不穿线")
        self.assertEqual(d["allocations"][0]["count"],1)
        self.assertIsNone(d["reserved"])
        self.assertEqual(d["conduits"][0]["count"],2)
        self.assertIsNone(material("2套JDG20")["conduits"][0]["count"])
        self.assertEqual(material("2×(BV-3×4)")["wires"][0]["groups"],2)
