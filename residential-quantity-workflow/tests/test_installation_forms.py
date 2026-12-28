"""Source and notation transformations. The truth table is independent of extraction."""
import hashlib
import itertools
from pathlib import Path
import tempfile
import unittest

from test_installation_evidence import select_row, socket
from cad_capture import _legend
from cad_dxf import Drawing
from review_equipment import apply, select
from socket_budget import key_of


# Expected eligibility in the complete legend/plan fixture, not a mounting vocabulary.
TRUTH = ((socket, "明暗", "明", "壁装", None),
         (socket, "明暗", "暗", "壁装", 1),
         (socket, "明暗", "明装", "壁装", None),
         (select_row, "安装面", "地面", "明装", None),
         (select_row, "安装面", "顶板", "明装", 1),
         (select_row, "安装方式", "吊", "明装", None),
         (select_row, "安装面", "壁", "暗装", None))


def variants(value, extra):
    for a, b in (("(", ")"), ("（", "）"), (" ( ", " )")):
        yield value + a + extra + b
        yield a + extra + b + value
        yield extra + a + value + b
    for mark in ("/", "／", "、", ",", "，", ";", "；", "。", "\n", r"\P"):
        yield value + mark + extra
        yield extra + mark + value


def project(key, text, *, nested=False, pointer=False, both=False):
    def set_value(index, views, report):
        for v in views if both else views[1:]:
            d = v["devices"][0]
            record = dict(k=key, v=text, flags="0", h=d["h"]+"A")
            if pointer:
                index.setdefault("pointers", {})[v["scope"]["sheet"]] = {
                    d["h"]: [dict(h="33", text=key+"="+text, unique=True)]}
            elif nested:
                label = index["legend"]["M"]
                label["attrs"] = [dict(k="A",v=label["label"][1])]
                for view in views:
                    view["devices"][0]["nested"] = [["A","B",list(label["attrs"])]]
                d["nested"][0][2].append(record)
            else:
                d["attributes"].append(record)
    return set_value


class Forms(unittest.TestCase):
    def test_core_examples(self):
        for check, key, value, extra, expected in TRUTH:
            for v in (value, value+"（"+extra+"）"):
                with self.subTest(key=key, value=v):
                    self.assertEqual(expected, check(note=key+"："+v))
                    self.assertEqual(expected, check(attribute=(key, v)))

    def test_equivalent_presentation(self):
        for check, key, value, extra, expected in TRUTH:
            for v in variants(value, extra):
                for sep in ("：", "=", " : ", " ＝ "):
                    with self.subTest(key=key, sep=sep, v=v):
                        self.assertEqual(expected, check(note=key+sep+v))

    def test_attribute_carriers(self):
        for check, key, value, extra, expected in TRUTH:
            for v, how in itertools.product(variants(value, extra), ({}, {"nested": True},
                    {"pointer": True}, {"both": True})):
                with self.subTest(key=key, v=v, how=how):
                    self.assertEqual(expected, check(change=project(key, v, **how)))

    def test_raw_dxf_text_and_mtext(self):
        # Native AC1018 note and INSERT. The already decoded symbol name is the
        # independent fixture anchor, never parsed from the note being tested.
        header = [0,"SECTION",2,"HEADER",9,"$ACADVER",1,"AC1018",9,"$DWGCODEPAGE",3,"ANSI_936",
                  9,"$INSUNITS",70,4,0,"ENDSEC",0,"SECTION",2,"TABLES",0,"BLOCK_RECORD",
                  5,"A",2,"*MODEL_SPACE",0,"ENDSEC",0,"SECTION",2,"ENTITIES",
                  0,"INSERT",5,1,330,"A",2,"sample",8,"E",10,10,20,10,
                  0,"ATTRIB",5,2,330,1,2,"A",1,"S",0,"TEXT",5,3,330,"A",1,"label"]
        for check, key, value, extra, expected in TRUTH:
            for kind in ("TEXT", "MTEXT"):
                label = "吸顶灯" if check is select_row else "厨房五孔暗装插座"
                note = key+"="+value+"("+extra+")"
                chunks = [1,note] if kind=="TEXT" else [3,note[:3],1,note[3:]]
                body = header+[0,kind,5,4,330,"A",10,15000,20,10]+chunks+[0,"ENDSEC",0,"EOF"]
                body[body.index("S")] = label
                data = "\r\n".join(map(str,body)).encode("gb18030")
                with self.subTest(note=note, kind=kind), tempfile.TemporaryDirectory() as d:
                    path = Path(d)/"legend.dxf"
                    path.write_bytes(data)
                    db = Drawing(path, hashlib.sha256(data).hexdigest())
                    db.decoded["3"] = ["3",label,[100,10],[]]
                    sheets = {"G":dict(category="图例",boundary=[[0,0],[20000,2000]])}
                    cfg = dict(layers=dict(device="E"),legend=dict(M=dict(text=label,sample=label)))
                    sample = _legend(db,sheets,cfg)["M"]
                    self.assertEqual([note], [n[1] for n in sample["notes"]])
                    def bind(i,views,r):
                        i["legend"]["M"] = sample
                        for view in views:
                            view["devices"][0]["nested"] = [["A","B",[dict(k="A",v=label)]]]
                    self.assertEqual(expected,check(change=bind))

    def test_critical_field_cannot_be_disguised_as_annotation(self):
        for raw in ("安装面:未知(明装)", "明暗：不详（壁装）", "明暗：?", "明暗:明、暗",
                    "明暗：暗（明）", "安装方式:明(暗)", "明暗:暗(明暗:明)", "明暗：暗/明",
                    "明暗:暗，明暗:明（备注）", "明暗:明（不锈钢面板）", "安装面:地面（暗装）"):
            with self.subTest(raw=raw):
                self.assertIsNone(socket(note=raw, height="底边0.75"))

    def test_equivalent_units_and_multiple_fields(self):
        for token in ("0.75m", "75cm", "750毫米", "750 mm"):
            for extra in ("孔数:5", "暗装", "墙面", "明暗:暗", "回路:WL2", "不锈钢面板"):
                for parts in itertools.permutations(("底边距地"+token, extra)):
                    with self.subTest(fields=parts):
                        self.assertEqual(1, socket(height="底边0.75", note="，".join(parts)))

    def test_restricted_values_are_not_exact_heights(self):
        for note in ("底边距地−750mm", "底边距地最小750mm", "底边距地750mm以上",
                     "底边距地不小于750mm", "中心距地750毫米（壁装）", "高度:未知（暗装）"):
            with self.subTest(note=note):
                self.assertIsNone(socket(height="底边0.75", note=note))

    def test_constraints_each_apply(self):
        for note in ("仅适用7层、仅适用5层", "楼层：7层（仅适用6层）", "仅限5楼",
                     "只限5楼", "回路：WL2，回路：LP5", "本次无需施工", "无需安装", "壁式安装",
                     "用途为应急照明", "安装方式：吸顶（取消）", "吸顶安装，改用吊杆"):
            with self.subTest(note=note):
                self.assertIsNone(select_row(note=note))
        for note in ("适用6、7层", "7层（明装）", "吸顶安装（本体）", "安装面:顶板（明装）",
                     "是否预留:否（吸顶安装）", "用途：照明（明装）"):
            with self.subTest(note=note):
                self.assertEqual(1, select_row(note=note))

    def test_monotonic_effect_and_source_binding(self):
        for note in ("明暗：暗（壁装）", "底边距地750mm", "厨房"):
            def missing(i,v,r):
                i["legend"]["M"].pop("label")
            self.assertIsNone(socket(note=note, change=missing))
            self.assertEqual(1, socket(note=note, attribute=("REMARK",note)))
            for a,b in itertools.permutations((note,"明暗：明（壁装）")):
                self.assertIsNone(socket(note=a, attribute=("REMARK",b)))
        rows = [dict(reviewable=True, conditional=None, diagram=1)]
        prev = select(rows,key_of(["one"]),[1],"Reviewer","synthetic")
        with self.assertRaises(ValueError):
            apply(rows,key_of(["other"]),prev)
        self.assertIsNone(rows[0]["conditional"])

    def test_scope_and_execution_without_false_negatives(self):
        for raw in ("适用7至8层且限于8至9层", "适用7层并仅限8层", "是否施工=否", "安装=否", "本次无需安装", "无须施工", "毋须安装", "缓装",
                    "停工", "仅适用负第7层", "仅适用7层/仅适用8层", "楼层：7层（5层专用）",
                    "供洗衣机使用", "安装方式为明", "明敷安装", "用途为冰箱"):
            with self.subTest(raw=raw):
                self.assertIsNone(socket(note=raw))
        for raw in ("6、7、8层底边距地750mm", "7层底边距地750mm",
                    "是否施工=是（本层）", "楼层:7(本层)", "用途为厨房", "是否预留=否/暗装"):
            with self.subTest(raw=raw):
                self.assertEqual(1,socket(height="底边0.75",note=raw))

    def test_disjoint_assignment_and_target(self):
        for field,value in (("用途","普通照明"),("设备名称","吸顶灯"),("专业","强电"),
                            ("层号","7"),("是否取消","否"),("安装面","顶板")):
            for text in ("（"+field+"："+value+"）", field+"="+value+"（本层）",
                         field+":"+value+r"\P是否预留:否", "是否施工=是、"+field+"="+value):
                with self.subTest(text=text):
                    self.assertEqual(1,select_row(note=text))

    def test_charged_device_has_independent_guard(self):
        def charged(note):
            return select_row(name="普通五孔插座",label="单相五孔暗装插座",layer="插座",
                              height="底边0.75",note=note,counted=True)
        for bad in ("（安装方式：明）", "明暗:明(壁装)", "底边距地−750mm", "无需安装"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                charged(bad)
        self.assertEqual(1,charged("明暗:暗（壁装）"))

    def test_title_predicates_and_lists(self):
        from installation_evidence import sheet_applies
        for link in ("，","；","且","并","并且","、","/","同时","（"):
            for end, good in (("限于8至9层",False), ("限于6至7层",True)):
                title = "适用5至8层"+link+end+("）" if link=="（" else "")
                with self.subTest(title=title):
                    self.assertEqual(good,sheet_applies({"图名第二行":title},"7"))
        for xs in itertools.permutations("678"):
            self.assertTrue(sheet_applies({"楼层":"、".join(xs)+"层"},"7"))

    def test_meter_and_height_reference(self):
        for note in ("底边距地750mm，250V 10A", "墙面暗装；底边距地75cm；250V 10A"):
            self.assertEqual(1,socket(height="底边0.75",note=note))
        for note in ("上端距地750mm", "底边距结构地面0.75m", "上沿距地0.75m",
                     "安装标高基准:未知", "装于顶板(改为墙面)"):
            with self.subTest(note=note):
                self.assertIsNone(socket(height="底边0.75",note=note))


    def test_distinguish_dimensions_and_reference(self):
        for raw in ("底边距地750mm，外形尺寸宽400mm×高200mm×厚100mm",
                    "底边距地750mm；明装开关另列"):
            with self.subTest(raw=raw):
                self.assertEqual(1,socket(note=raw,height="底边0.75"))
        for raw in ("箱顶距地750mm", "箱体上端距地750mm", "底边距结构板顶面750mm",
                    "明装插座另列", "明装另列", "底边距地750mm；本次不安装"):
            with self.subTest(raw=raw):
                self.assertIsNone(socket(note=raw,height="底边0.75"))

    def test_title_duplicate_guard(self):
        from cad_capture import _sheets
        class Frame:
            entities = ["A"]
            raw = {"A":{"0":["INSERT"],"8":["F"],"10":["0"],"20":["0"]}}
            issues = set()

            def attributes(self,h):
                cells = dict(图号="P",图名="照明动力",版本="A",单位="mm",子项名称="Unit",比例="1:50",专业="电气")
                return [dict(k=k,v=v) for k,v in list(cells.items()) + list(pair)]
        for key in ("安装楼层", "适用楼层", "层号", "FLOOR", "floor", "ＬＥＶＥＬ"):
            for pair in itertools.permutations(((key,"5"),(key,"7"))):
                with self.subTest(pair=pair), self.assertRaisesRegex(ValueError,"competing title"):
                    _sheets(Frame(),dict(layers=dict(frame="F")))

    def test_alias_observation_reaches_feed(self):
        import json
        import test_power_components as fixture
        from power_components import query
        for target in ("B","AB","C","D","no_arm"):
            notes = ["本次安装", "本次不安装", "是否施工:否", "仅限99层"]
            if target=="C":
                notes.extend(["弱电箱外设置", "安装在弱电箱外，墙面明装", "弱电箱内设置"])
            if target=="D":
                notes.extend(["明暗:明（壁装）", "顶边距地300mm", "底边距地900mm"])
            for text in notes:
                with self.subTest(endpoint=target,text=text):
                    data = json.loads(json.dumps(fixture.example() if target=="no_arm" else fixture.socket()))
                    symbol = "B" if target=="no_arm" else target
                    q = data["schedule"]
                    inventory = q["inventory"]
                    view = inventory["views"][0]
                    old = next(d for d in view["devices"] if d["h"]==symbol)
                    alias = dict(old,h="BC",attributes=[dict(k="REMARK",v=text,h="BD",flags="0",owner="BC")])
                    scope = dict(view["scope"],sheet="other",frame="CA",panel=None,panel_ref=None,underlay=None)
                    inventory["views"].append(dict(view,scope=scope,devices=[alias],wires=[],hits=[],arrows=[]))
                    card = next(c for c in inventory["cards"] if c["id"]==symbol)
                    card["aliases"].append(dict(view="other",h="BC"))
                    q["inventory_pin"] = key_of(inventory)
                    fixture.register(data)
                    if text in ("本次安装", "弱电箱内设置"):
                        self.assertIn("WL8" if target=="no_arm" else "WL2",query(data,key_of(data))["partial"])
                    else:
                        with self.assertRaisesRegex(ValueError, "conflicting"):
                            query(data,key_of(data))

    def test_intersect_scope_in_prose(self):
        for raw in ("9至12层中仅11层安装", "9至12层但限于11层", "9至12层（仅11层安装）"):
            for level in ("10","11","12"):
                from installation_evidence import sheet_applies
                with self.subTest(raw=raw,level=level):
                    self.assertEqual(level=="11",sheet_applies({"图名第二行":raw},level))

    def test_scope_and_flag_ownership(self):
        for note in ("是否施工=是/否", "是否预留:否/是", "是否施工:是（否）", "是否安装:1（0）",
                     "7至10层范围内仅限9层安装", "7至10层中只限8层安装", "供电回路=WL2/LP5"):
            with self.subTest(note=note):
                self.assertIsNone(socket(note=note,attribute=("回路","WL2")))
        for key, value in (("是否施工","是/否"),("是否预留","否/是"),
                           ("底边距地(mm)","750、1020"),("底边距地(mm)","1020/750")):
            with self.subTest(key=key, value=value):
                self.assertIsNone(socket(attribute=(key,value),height="底边0.75"))
        self.assertEqual(1,socket(note="厨房五孔暗装插座，底边距地750mm，回路WL2",height="底边0.75"))

    def test_compact_shorthand(self):
        for sep in (" ",r"\~","·","+","", "  "):
            for check,key,bad,good,extra in ((socket,"明暗","明","暗","壁装"),
                    (select_row,"安装面","壁","顶","明装"), (select_row,"安装方式","吊","吸顶","明装")):
                for v,expected in ((bad,None),(good,1)):
                    for parts in ((v,extra),(extra,v)):
                        val = sep.join(parts)
                        with self.subTest(tag=key,value=val):
                            self.assertEqual(expected,check(note=key+"="+val))
                            self.assertEqual(expected,check(attribute=(key,val)))

    def test_detached_modifier_and_rating(self):
        for extra in ("应急照明", "应急", "防水", "消防应急", "应急专用"):
            for text in ("吸顶灯（"+extra+"）",extra+"，吸顶灯", extra):
                with self.subTest(text=text):
                    self.assertIsNone(select_row(note=text))
                    self.assertIsNone(select_row(attribute=("REMARK",text)))
        self.assertEqual(1,select_row(note="吸顶灯（普通照明）"))
        self.assertEqual(1,select_row(note="吸顶灯（照明）"))
        self.assertEqual(1,select_row(note="吸顶灯（额定220V）"))

    def test_standard_floors_is_a_collection(self):
        from cad_capture import capture
        cfg = dict(layout="T", plans=["T"], floor="7", snapshot="f"*64, dxf="a"*64, alias_mm=.1)
        for floors in ("17", {"7":False}, [7], [True,"7"]):
            with self.subTest(floors=floors), self.assertRaisesRegex(ValueError,"unbound layout"):
                capture("unused",dict(cfg,standard_floors=floors))

    def test_host_relation_is_not_a_single_device_mount(self):
        from cad_capture import _installation_pointers
        class Notes:
            model = "A"
            raw = {"AA":{}}
            def owner(self,h):
                return self.model
        view = dict(scope=dict(boundary=[[0,0],[100,100]]),devices=[dict(h="D",p=[3,4,0])])
        for text,expected in (("弱电箱电源\n弱电箱内设置",False),
                              ("弱电箱电源\n弱电箱外设置",True),
                              ("弱电箱电源\n弱电箱内设置，取消",True)):
            Notes.decoded = {"AA":(None,text,[2,2],[[3,4],[4,3]])}
            out = _installation_pointers(Notes(),{"P":view},{"P":{}})
            self.assertEqual(expected,"D" in out.get("P",{}))
        self.assertEqual(1,socket(note="250V 10A 配防溅面板"))
        self.assertIsNone(socket(note="防溅插座"))

    def test_add_rating_to_a_restriction(self):
        for key, good, bad, check in (("安装面","顶 明装","壁 明装",select_row),
                                     ("明暗","暗 壁装","明 壁装",socket),
                                     ("安装面","顶板","地面",select_row)):
            for rating in ("额定220V", "250V 10A", "IP54"):
                for val,want in ((good,1),(bad,None)):
                    for parts in ((val,rating),(rating,val)):
                        with self.subTest(key=key, parts=parts):
                            self.assertEqual(want,check(note=key+"："+" ".join(parts)))
        for clause in ("楼层>7","安装楼层低于7","楼层＜7","楼层>=8"):
            self.assertIsNone(select_row(note="楼层：7至9层（"+clause+"）"))

    def test_same_row_before_height_use(self):
        from auto_requests import _height_witness
        cell = ("1","底边距地0.3m安装")
        for note,want in (("孔数:3",None),("孔数:五",cell),("明暗:明(壁装)",None),
                          ("明暗:暗(壁装)",cell),("安装:否",None)):
            with self.subTest(note=note):
                self.assertEqual(want,_height_witness([cell,("2",note)],subject="单相五孔暗装插座"))

    def test_compound_short_value_has_no_two_word_limit(self):
        from installation_evidence import relevant
        for note in ("安装面:壁+明装+吸顶", "壁明", "安装面：壁明装额定220V",
                     "壁·明装+吸顶", "吸顶+壁+明装"):
            with self.subTest(note=note):
                self.assertTrue(relevant(note))
                self.assertIsNone(select_row(note=note))
        for note in ("（明）","明暗：明+壁装+接地"):
            self.assertTrue(relevant(note))
            self.assertIsNone(socket(note=note))
        self.assertEqual(1,select_row(note="吸顶+顶板+明装"))

    def test_typed_height_operators_and_units(self):
        from installation_evidence import relevant
        for raw in ("H>0.75M","H≥0.75M","H(mm)=1500","H(mm)=750/1500",
                    "高度（cm）：150", "标高(m)=-0.75"):
            with self.subTest(raw=raw):
                self.assertTrue(relevant(raw))
                self.assertIsNone(socket(height="底边0.75",note=raw))
        self.assertEqual(1,socket(height="底边0.75",note="H(mm)=750"))

    def test_scope_ranges_in_one_enumeration(self):
        for text in ("2-4层、6-8层", "六至八层、十至十二层", "6层、7层、9层"):
            self.assertEqual(1,select_row(note="适用楼层："+text))
        self.assertIsNone(select_row(note="适用楼层：2-4层、8-10层"))

    def test_schematic_cannot_replace_a_plan(self):
        for title in ("户内照明系统图","户内照明系统原理图","户内照明大样图",
                      "户内照明配电系统单线图","户内照明材料表","户内照明安装详图","户内照明立面图"):
            self.assertIsNone(select_row(change=lambda i,v,r:i["sheets"]["P"]["attrs"].update(图名=title)))
        for amount in (0,-1,True,3,.5):
            with self.subTest(amount=amount), self.assertRaises(ValueError):
                select_row(name="普通五孔插座",label="单相五孔暗装插座",layer="插座",
                           change=lambda i,v,r:r["devices"][0].update(quantity=amount))

    def test_conflicting_enumerated_fields(self):
        for field,values in (("孔数",["五","三"]),("用途",["厨房","照明"]),("是否取消",["否","是"])):
            for order in itertools.permutations(values):
                note = "、".join(order)
                with self.subTest(key=field,note=note):
                    self.assertIsNone(socket(attribute=(field,note)))
                    self.assertIsNone(socket(note=field+"="+note))

    def test_duplicate_rows_cannot_replace_another_device(self):
        def duplicate(i, views, report):
            report["devices"].append(dict(report["devices"][0]))
        with self.assertRaises(ValueError):
            select_row(change=duplicate)
        rows = [dict(id="D",sheet="P",reviewable=True,diagram=1,conditional=None)]*2
        with self.assertRaises(ValueError):
            select(rows,"a",[1,2],"Inspector","fixture")

    def test_line_endpoint_rechecked_before_continuation(self):
        from unittest.mock import patch
        from continuation_review import path_check
        from test_power_components import socket as fixture
        req = fixture()
        inv = req["schedule"]["inventory"]
        v = dict(inv["views"][0],scope=req["scope"])
        sheets = {v["scope"]["sheet"]:dict(attrs=dict(专业="电气",图名="动力平面图"))}
        row = dict(source="S",label="WL2",purpose="普通插座+弱电箱电源",panel=req["scope"]["panel"])
        info = dict(request=req,graph=dict(rows={"WL2":row},pools=[]))
        dev = next(d for d in v["devices"] if d["h"]=="D")
        w = next(w for w in v["wires"] if w["h"]=="11")
        edge = {"11":dict(native=dict(w,bulge=None),native_m="1")}
        feed = dict(code="WL2",first="11",background=w["xd"],conflicts=[],prior=[])
        for note,ok in (("取消",False),("回路:WL3",False),("回路:WL2",True)):
            index = dict(sheets=sheets,legend={},pointers={v["scope"]["sheet"]:{"D":[dict(unique=True,text=note)]}})
            def run():
                path_check(info,feed,v,dict(edges=[]),edge,["11"],dev,index)
            with self.subTest(note=note), patch("continuation_review._geometry"):
                if ok:
                    run()
                else:
                    with self.assertRaisesRegex(ValueError,"continuation endpoint"):
                        run()

    def test_key_bound_unit_cannot_hide_predicate(self):
        from installation_evidence import relevant
        for key in ("H","底边距地","安装高度"):
            for restriction in (">750", "≥750", "≠750", "为900", "＜750", "约750", "不小于750", "≤750"):
                text = key+"(mm)"+restriction
                with self.subTest(text=text):
                    self.assertTrue(relevant(text))
                    self.assertIsNone(socket(note=text,height="底边0.75"))
                    self.assertIsNone(socket(attribute=("REMARK",text),height="底边0.75"))
            for mark in (":","=","为"):
                self.assertEqual(1,socket(note=key+"(mm)"+mark+"750",height="底边0.75"))

    def test_storey_and_use_retain_field_constraints(self):
        from installation_evidence import relevant
        for text in ("层号>7", "FLOOR>7", "LEVEL>7", "8楼", "供电用途=厨房、普通"):
            self.assertTrue(relevant(text))
            self.assertIsNone(socket(note=text))
        for key in ("楼层", "FLOOR"):
            self.assertEqual(1,socket(attribute=(key,"3、7、8")))
            self.assertIsNone(socket(attribute=(key,"2、4、8")))

    def test_reviewer_must_not_coerce_flags_or_quantities(self):
        row = dict(id="A",sheet="P",reviewable=True,diagram=1,conditional=None)
        for edit in (dict(reviewable="false"),dict(diagram=True),dict(diagram=1.0),dict(id="")):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                select([dict(row,**edit)],"a",[1],"Inspector","fixture")
        def survey(i,v,r):
            r.update(state="调查")
        with self.assertRaises(ValueError):
            select_row(name="普通五孔插座",label="单相五孔暗装插座",layer="插座",counted=True,change=survey)

    def test_legend_must_remain_bound(self):
        def remove(i,v,r):
            del i["legend"]["M"]["sheet"]
        def other(i,v,r):
            r["devices"][0]["area"]="other"
        for edit in (remove,other):
            with self.subTest(edit=edit):
                self.assertIsNone(select_row(change=edit))

    def test_plan_names_and_role_exclusions(self):
        for name in ("定位","户内定位","户内定位图","设备定位图","户内定位平面图",
                     "户内定位系统图","户内定位立面图"):
            expected = None if "系统" in name or "立面" in name else 1
            with self.subTest(name=name):
                self.assertEqual(expected,select_row(change=lambda i,v,r:i["sheets"]["L"]["attrs"].update(图名=name)))

    def test_typed_mounting_with_secondary_specification(self):
        for spec in ("额定电压：220V", "额定功率=20W", "AC220V", "额定220V 50Hz", "DC24V",
                     "电流:10A", "功率20W", "频率=50Hz", "220V/50Hz"):
            for check, field, bad, good, extra in (
                (select_row, "安装面", "壁", "顶", "明装"),
                (select_row, "安装方式", "吊", "吸顶", "明装"),
                (socket, "明暗", "明", "暗", "壁装")):
                for word, expected in ((bad,None),(good,1)):
                    for parts in ((word,extra,spec),(spec,word,extra),(extra,word,spec)):
                        val = " ".join(parts)
                        with self.subTest(field=field, val=val):
                            self.assertEqual(expected,check(attribute=(field,val)))
                            self.assertEqual(expected,check(note=field+"："+val))

    def test_detached_floor_comparison_remains_a_limit(self):
        from installation_evidence import sheet_applies
        for field in ("层号","楼层","FLOOR"):
            for aside in (">7","＜7","≠7","≥8","低于7","高于7","大于7","不含7","除7外","8以上","8~9"):
                value="7至9层（"+aside+"）"
                with self.subTest(field=field, value=value):
                    self.assertFalse(sheet_applies({field:value},"7"))
                    self.assertFalse(sheet_applies({"图名第二行":field+":"+value},"7"))
                    self.assertIsNone(select_row(note=field+":"+value))
            for aside in ("本层", "7", "额定电压：220V"):
                self.assertTrue(sheet_applies({field:"7至9层（"+aside+"）"},"7"))

    def test_projection_uniqueness_before_indexing(self):
        for first in (True,False):
            for index in (0,1):
                def edit(i,views,report):
                    group=views[index]["devices"]
                    group.insert(0 if first else 1, dict(group[0], area="other"))
                with self.subTest(first=first,index=index), self.assertRaises(ValueError):
                    select_row(change=edit)

    def test_repeated_view_does_not_supply_a_second_witness(self):
        def edit(i,views,report):
            views.append(dict(views[0],devices=[]))
        with self.assertRaises(ValueError):
            select_row(change=edit)

    def test_enclosing_qualification_survives_other_fields(self):
        from installation_evidence import sheet_applies
        for key in ("层号", "适用楼层", "LEVEL"):
            for middle in ("", "（安装方式=明装）", "（是否安装=是）"):
                for restriction in ("≠7", "7之外","7之上","7之下", "＞7", "不包括7", "7不适用"):
                    s = "6-8层"+middle+"（"+restriction+"）"
                    with self.subTest(key=key, value=s):
                        self.assertFalse(sheet_applies({key:s},"7"))
                        self.assertIsNone(select_row(note=key+":"+s))
                        self.assertIsNone(select_row(attribute=(key,s)))
            for v in ("6、7、8", "7,8,9", "6/8/7", "6,7至8"):
                self.assertEqual(1, select_row(note=key+"："+v))
                self.assertEqual(1, select_row(attribute=(key,v)))

    def test_nameplate_fields_do_not_change_mounting(self):
        for extra in itertools.permutations(("额定220V", "IP54", "50Hz")):
            for method,expect in (("壁",None),("吊",None),("顶",1)):
                for seq in itertools.permutations((method,"明装"," ".join(extra))):
                    with self.subTest(seq=seq):
                        self.assertEqual(expect,select_row(note="安装面："+" ".join(seq)))

    def test_distinct_sheets_cannot_redeclare_top_level_records(self):
        def move(i,views,report):
            for v in views:
                v["scope"].update(dxf="D",snapshot="S",parent=[])
            views[1]["devices"].append(dict(views[0]["devices"][0],h="0011"))
        def frame(i,views,report):
            for v in views:
                v["scope"].update(dxf="D",snapshot="S",parent=[],frame="AF")
                i["sheets"][v["scope"]["sheet"]].update(frame="AF")
        for edit in (move,frame):
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                select_row(change=edit)

    def test_equipment_scope_is_not_a_free_label(self):
        for field,value in (("layout","other"),("parent",["B"]),("unit","cm"),("space","PaperSpace")):
            def edit(i,views,report):
                report["scope"].update(unit="mm",space="ModelSpace")
                for info in i["sheets"].values():
                    info["attrs"]["单位"]="mm"
                views[1]["scope"][field]=value
            with self.subTest(field=field), self.assertRaises(ValueError):
                select_row(change=edit)

    def test_numeric_nameplate_after_floor_enumeration(self):
        for key in ("适用楼层","层号"):
            for end in ("220V/50Hz", "10A", "24V", "15W", "AC220V"):
                for floors,expect in (("6、7、8",1),("6、8、9",None)):
                    for sep in ("，","；","/"):
                        value = floors+sep+end
                        with self.subTest(key=key, value=value):
                            self.assertEqual(expect,select_row(note=key+"="+value))
                            self.assertEqual(expect,select_row(attribute=(key,value)))

    def test_inline_mounting_survives_descriptive_rating(self):
        for heading in ("额定电压为220V","功率为12W","交流220V","50Hz额定功率为20W","220V～50Hz","电压 220 伏"):
            for val,expect in (("壁",None),("顶",1)):
                for seq in itertools.permutations((heading,val,"明装")):
                    with self.subTest(seq=seq):
                        self.assertEqual(expect,select_row(attribute=("安装面"," ".join(seq))))

    def test_missing_projection_database_must_not_split_identity(self):
        def edit(i,views,report):
            report["scope"].update(dxf="Q")
            views[0]["scope"].update(dxf="Q")
            for v in views:
                v["scope"]["frame"]="AA"
                i["sheets"][v["scope"]["sheet"]]["frame"]="AA"
            for page in i["sheets"].values():
                page["attrs"]["工程编号"]="Ex"
        with self.assertRaises(ValueError):
            select_row(change=edit)

    def test_review_must_not_downgrade_a_project_to_a_sketch(self):
        from unittest.mock import patch
        from review_equipment import candidates
        import dwelling_register
        docs={}
        def save(i,v,r):
            docs.update({"source_index.json": dict(i,alias_mm=1,pointers={}),"report.json":r})
        original=dwelling_register.equipment
        def expose(r,info,i,radius):
            req=info["request"]
            docs["request.json"]=req
            rows=original(r,info,i,radius)
            r["equipment"]=docs["设备计件清册.json"]=[dict(row) for row in rows]
            return rows
        with patch("test_installation_evidence.equipment",side_effect=expose):
            self.assertEqual(1,select_row(change=save))
        req=docs["request.json"]
        req["scope"]=docs["report.json"]["scope"]
        req["schedule"]["inventory_pin"]=key_of(req["schedule"]["inventory"])
        binding=dict(request=key_of(req),selection={},project=key_of("example"))
        with patch("review_equipment.load",side_effect=lambda p:docs[p.name]), self.assertRaises(ValueError):
            candidates(Path("trial"),binding)

    def test_top_level_occurrences_are_not_aliases(self):
        for kind in ("arrows","rows","wires","underlay","attributes"):
            def edit(i,v,r):
                target=v[1]
                if kind=="underlay":
                    target["scope"][kind]="11"
                elif kind=="attributes":
                    target["devices"][0]["attributes"]=[dict(k="REMARK",v="",h="11")]
                else:
                    target[kind]=[dict(h="11")]
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                select_row(change=edit)

    def test_extra_use_and_unreadable_mounting(self):
        self.assertIsNone(socket(note="电视插座"))
        self.assertIsNone(select_row(note="安装面:另图"))
        self.assertIsNone(select_row(change=lambda i,v,r:i["sheets"]["P"]["attrs"].update(图名="照明系统平面图")))

    def test_repeated_top_level_attribute_is_not_two_observations(self):
        def reuse(i,views,report):
            for v in views:
                v["devices"][0]["attributes"]=[dict(h="3A",k="安装面",v="顶板")]
        with self.assertRaises(ValueError):
            select_row(change=reuse)

    def test_qualifiers_and_rating_do_not_change_the_measured_height(self):
        for spec in ("220V/50Hz", "额定功率=30W", "额定电压为220伏", "50Hz", "IP54"):
            for z,expect in (("1.2米",1),("750mm",None),("1.2米及900mm",None)):
                for parts in itertools.permutations(("层号=6、7、8",spec,"安装高度="+z)):
                    val="，".join(parts)
                    with self.subTest(note=val):
                        self.assertEqual(expect,select_row(height="底边1.2",note=val))
                        self.assertEqual(expect,select_row(height="底边1.2",attribute=("REMARK",val)))

    def test_review_checks_all_project_records(self):
        from copy import deepcopy
        from unittest.mock import patch
        from review_equipment import candidates
        import dwelling_register
        docs={}
        def save(i,v,r):
            docs.update({"source_index.json":dict(i,alias_mm=1,pointers={}),"report.json":r})
        original=dwelling_register.equipment
        def expose(r,info,i,radius):
            docs["request.json"]=info["request"]
            rows=original(r,info,i,radius)
            r["equipment"]=docs["设备计件清册.json"]=[dict(row) for row in rows]
            return rows
        with patch("test_installation_evidence.equipment",side_effect=expose):
            self.assertEqual(1,select_row(change=save))
        req=docs["request.json"]
        scope=docs["report.json"]["scope"]
        scope.update(project="P",building="T",dwelling="Example",dxf="D")
        req.update(scope=scope,version=1)
        index=docs["source_index.json"]
        for v in req["schedule"]["inventory"]["views"]:
            v["scope"].update(dxf="D")
            index["sheets"][v["scope"]["sheet"]]["attrs"]["子项名称"]="T"
        index["sheets"]["G"]["attrs"]["子项名称"]="T"
        index.update(project="P",snapshot="S",dwelling="Example",dxf="D")
        selection={k:scope[k] for k in ("project","building","floor","revision","layout","dwelling")}
        binding=dict(request=key_of(req),selection=selection,project=key_of("project"))
        review=dict(binding=binding,reviewer="audit",purpose="isolated-only",items=[],
                    checks=["scope","sources","services","gaps","rules","intervals"])
        menu=dict(binding=binding,review=key_of(review),options=[],pending=[])
        docs.update({"isolated-review.json":review,"proposal.json":dict(binding=binding,offers=[]),
                     "接续建议.json":menu,"survey.json":dict(menu=menu)})
        docs["space.json"]=dict(scope=scope,source_binding=binding,request=binding["request"],events=[],
                                views=[],relationships=dict(events=[],transforms=[]))
        docs["ledger.json"]=dict(review=binding["request"],materials=[],space=[],totals={},total=None,
                                 formal=None,actual_panel_allowance=None,formal_coverage=None,installed=None,
                                 procurement=None,aggregatable=False)
        docs["report.json"].update(materials=[],totals={})
        docs["components.json"]=dict(materials=[],review=binding["request"],partial={})
        # Only the calculation is stubbed. The archived component comparison,
        # binding, eligibility checks and projection replay must all run.
        def exercise(trial,proof):
            with patch("review_equipment.load",side_effect=lambda p:trial[p.name]), \
                 patch("power_components.query",return_value=docs["components.json"]):
                return candidates(Path("trial"),proof)
        self.assertTrue(exercise(docs,binding)[0]["reviewable"])
        # A balanced archival ledger cannot create an event absent from the application.
        trial=deepcopy(docs)
        row=dict(event="E",unit="管米",spec="K",m="2",core=None,circuit="F",edge="EE",device=None,room=None)
        event=dict(id="E",kind="horizontal",scope=key_of(scope),material=key_of([row]),
                   device=None,edge="EE",circuit="F")
        trial["report.json"].update(materials=[row],totals={"K":"2"})
        trial["ledger.json"].update(materials=[row],totals={"K":"2"},space=[event])
        trial["space.json"]["events"]=[event]
        trial["space.json"]["relationships"]=dwelling_register.reconcile(trial["report.json"],trial["space.json"])
        with self.assertRaises(ValueError):
            exercise(trial,binding)
        trial=deepcopy(docs)
        del trial["source_index.json"]["dxf"]
        with self.assertRaises(ValueError):
            exercise(trial,binding)
        for key,v in (("selection",{}),("project",None),("project",key_of("other"))):
            with self.subTest(field=key,v=v), self.assertRaises(ValueError):
                exercise(docs,dict(binding,**{key:v}))
        for name,key,value in (("space","source_binding",{}),("space","events",[1]),
                 ("ledger","review",None),("report","materials",[1]),("isolated-review","binding",{}),
                 ("components","materials",["substituted"]),("source_index","dwelling","another"),
                 ("isolated-review","reviewer",""),("isolated-review","purpose","withdrawn"),
                 ("isolated-review","checks",[]),("isolated-review","items",[key_of("other")]),
                 ("接续建议","review",key_of("other")),("survey","menu",{})):
            trial=deepcopy(docs)
            trial[name+".json"]=dict(trial[name+".json"],**{key:value})
            if name=="isolated-review" and key!="binding":
                trial["接续建议.json"]["review"]=key_of(trial["isolated-review.json"])
            with self.subTest(name=name,key=key), self.assertRaises(ValueError):
                exercise(trial,binding)

    def test_installation_inside_a_descriptive_phrase(self):
        for key,check,bad,good in (("安装面",select_row,"壁明装","顶明装"),
                                   ("明暗",socket,"明壁装","暗壁装")):
            for extra in ("本体", "本体颜色白色", "室内"):
                for word,expected in ((bad,None),(good,1)):
                    for value in (extra+word, word+extra):
                        with self.subTest(key=key, value=value):
                            self.assertEqual(expected,check(note=key+"："+value))
