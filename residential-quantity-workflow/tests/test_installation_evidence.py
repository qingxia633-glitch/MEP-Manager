"""Independent admission examples. No original project records."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cad_capture import _legend
from dwelling_register import equipment
from review_equipment import apply, select
from socket_budget import key_of


def select_row(*, name="普通灯", label="吸顶灯", note="", layer="照明", method=None,
               height=None, attribute="", change=None, counted=False, inspect_only=False):
    def icon(h):
        return dict(h=h, local=[2, 3], p=[2, 3, 0], layer="E-"+layer, tag="M",
                    area="unit", definition="D", attributes=[],
                    transform=dict(base=0, rotation=0, normal=1, scale=1))
    views = [dict(scope=dict(sheet=v, floor="7", revision="A", snapshot="S"), devices=[icon(h)])
             for v, h in (("L", "11"), ("P", "22"))]
    if attribute:
        key, value = attribute if isinstance(attribute,tuple) else ("安装",attribute)
        views[1]["devices"][0]["attributes"].append(dict(k=key, v=value, h="23"))
    card = dict(id="11", native=key_of(views[0]["devices"][0]), category=name, model="M",
                installation=method, height=height, system=None, room=None, contract=None,
                aliases=[dict(view="P", h="22")])
    sample = dict(sheet="G", symbol="3", label=["4", label, [1, 1], []],
                  installation=[["5", note, [2, 1], []]] if note else [])
    index = dict(legend={"M": sample}, sheets={v: dict(attrs=dict(专业="电气", 图名=t, 版本="A"))
                 for v, t in (("L", "定位"), ("P", "照明动力"), ("G", "图例"))})
    report = dict(scope=dict(layout="unit", revision="A", floor="7", snapshot="S"),
                  state="隔离条件分量", devices=[dict(id="11", category=name, quantity=1 if counted else None)])
    if change:
        change(index, views, report)
    card["legend"] = key_of(sample)
    inv = dict(location="L", views=views, cards=[card])
    rows = equipment(report, dict(request=dict(schedule=dict(inventory=inv))), index, 1)
    if inspect_only:
        return rows[0]["reviewable"]
    binding = dict(request=key_of([inv, report, index]))
    if rows[0]["reviewable"]:
        proof = select(rows, binding, [1], "Inspector", "isolated")
        apply(rows, binding, proof)
    else:
        try:
            select(rows, binding, [1], "Inspector", "isolated")
        except ValueError:
            pass
        else:
            raise AssertionError("pending row signed")
    return rows[0]["conditional"]


def socket(**kwargs):
    return select_row(name="厨房五孔插座", label="厨房五孔暗装插座", layer="插座", **kwargs)


class Installation(unittest.TestCase):
    def test_luminaire(self):
        for text in ("壁挂安装", "壁装", "吊装", "吊杆安装", "嵌入式", "落地", "墙面明装",
                     "安装于墙上", "吸顶或吊装", "吸顶，改为壁挂", r"{\fX;壁\~挂}", "壁灯"):
            with self.subTest(text=text):
                self.assertIsNone(select_row(note=text))

    def test_outlet(self):
        for text in ("明装", "墙面明装", "明 安 装", "明式安装", "暗装或明装", "明装、暗装"):
            with self.subTest(text=text):
                self.assertIsNone(socket(note=text))

    def test_axes(self):
        for text in ("吸顶安装", "明装", "顶棚明装", "", "吸顶安装（明装）"):
            with self.subTest(text=text):
                self.assertEqual(1, select_row(note=text))
        for text in ("壁装", "嵌墙暗装", "暗装", "嵌入式", "墙面安装", ""):
            with self.subTest(text=text):
                self.assertEqual(1, socket(note=text))

    def test_card(self):
        self.assertIsNone(select_row(note="暗装", method="明装"))
        self.assertIsNone(socket(method="落地", note="壁装"))
        self.assertIsNone(socket(method="嵌入", note="明装"))

    def test_projection(self):
        self.assertIsNone(socket(attribute="明装"))
        self.assertIsNone(select_row(attribute="落地式"))
        self.assertEqual(1, socket(attribute="墙面暗装"))

    def test_vertical_reference(self):
        for note in ("底边距地0.8m安装", "中心距地750mm", "顶边距地0.75米", "底边距板底0.75m",
                     "底边距地0.75m，底边距地1m", "底边距地0.75m或1.3m", "底边距地-0.75m"):
            with self.subTest(note=note):
                self.assertIsNone(socket(height="底边0.75", note=note))

    def test_exact_units(self):
        for note in ("下缘距地750mm", "底边距地0.75米安装", "底边距地７５０毫米", "底部距地75cm"):
            with self.subTest(note=note):
                self.assertEqual(1, socket(height="底边0.75", note=note))

    def test_foreign_context(self):
        for key in ("floor", "snapshot", "revision"):
            with self.subTest(key=key):
                self.assertIsNone(select_row(change=lambda i, v, r: v[1]["scope"].update({key: "foreign"})))
        self.assertIsNone(select_row(change=lambda i, v, r: i["sheets"]["G"]["attrs"].update(版本="B")))
        self.assertIsNone(select_row(change=lambda i, v, r: r["devices"][0].update(model="other")))

    def test_floor_and_legend(self):
        def decide(title, **tags):
            def mutate(index, views, report):
                index["sheets"]["G"]["attrs"].update(图名=title, **tags)
            return select_row(change=mutate)
        self.assertIsNone(decide("图例（仅适用于5层）"))
        self.assertIsNone(decide("图例", 楼层="6F"))
        self.assertEqual(1, decide("图例（六至八层）"))
        self.assertEqual(1, decide("图例", 楼层="7"))
        self.assertIsNone(select_row(attribute=("REMARK", "仅5层安装，7层不安装")))

    def test_precount(self):
        with self.assertRaises(ValueError):
            select_row(name="普通五孔插座", label="单相五孔暗装插座", layer="插座", note="明装", counted=True)


    def test_bound_attribute_key_and_value(self):
        for key, value in (("安装面","墙"), ("安装方式","不吸顶"), ("安装方式","吸顶已取消"),
                           ("安装位置","侧墙"), ("REMARK","本层不安装"), ("安装高度","另定")):
            with self.subTest(key=key, value=value):
                self.assertIsNone(select_row(attribute=(key, value)))
        for key, value in (("底边距地(mm)","1300"), ("中心距地","750mm"), ("房间","卫生间"),
                           ("安装参照","中心"), ("安装方式","明"), ("安装高度","待定")):
            with self.subTest(key=key, value=value):
                self.assertIsNone(socket(height="底边0.75", attribute=(key,value)))
        self.assertEqual(1, socket(height="底边0.75", attribute=("底边距地(mm)", "750")))
        self.assertEqual(1, socket(attribute=("安装面","墙")))
        self.assertEqual(1, socket(note="不锈钢面板，壁装"))
        self.assertEqual(1, socket(note="壁挂炉配套，暗装"))
        self.assertIsNone(socket(attribute=("安装高度(mm)","1300"), height="底边0.75"))

    def test_non_equivalent_height(self):
        for note in ("底边距地1.3~0.75m", "底边距地1.3/0.75m", "底边距地1.3，底边距地0.75m",
                     "底边距地≥0.75m", "底边距地0.75m，安装位置另定", "卫生间"):
            with self.subTest(note=note):
                self.assertIsNone(socket(height="底边0.75", note=note))

    def test_other_dimensions(self):
        for note in ("面板宽86mm", "墙面暗装，外形尺寸86×86mm", "面板86mm×86mm",
                     "底边距地面0.75m，墙装"):
            with self.subTest(note=note):
                self.assertEqual(1, socket(height="底边0.75", note=note))

    def test_other_scope(self):
        for note in ("本灯不吸顶安装", "吸顶安装已作废", "沿顶板吊线安装", "墙体安装",
                     "侧墙安装", "吊顶内嵌装", "五层吸顶安装", "安装方式另定"):
            with self.subTest(note=note):
                self.assertIsNone(select_row(note=note))

    def test_device_pointer(self):
        def pointers(index, views, report):
            index["pointers"]={"P":{"22":[dict(h="77", text="壁装", unique=True)]}}
        self.assertIsNone(select_row(change=pointers))
        def unrelated(index, views, report):
            index["pointers"]={"P":{"33":[dict(h="77", text="壁装", unique=True)]}}
        self.assertEqual(1, select_row(change=unrelated))

    def test_review_rechecks_index(self):
        from review_equipment import candidates
        from unittest.mock import patch
        def attempt(index, views, report):
            self.index=index
            self.report=report
        import dwelling_register
        original=dwelling_register.equipment
        def keep(report, info, index, radius):
            self.request=info["request"]
            return original(report, info, index, radius)
        with patch(__name__+".equipment",side_effect=keep):
            self.assertEqual(1, select_row(change=attempt))
        self.report["equipment"]=original(self.report,dict(request=self.request),self.index,1)
        self.report["scope"]["project"]="Q"
        self.request["scope"]=self.report["scope"]
        self.index.update(alias_mm=1,pointers={})
        docs={"request.json":self.request,"source_index.json":self.index,"report.json":self.report,
              "设备计件清册.json":self.report["equipment"]}
        binding=dict(request=key_of(self.request),selection={"project":"Q"})
        with patch("review_equipment.load", side_effect=lambda p: docs[p.name]):
            self.assertEqual(candidates(Path("trial"),binding),self.report["equipment"])
            self.index["legend"]["M"]["notes"]=[["77","壁挂安装",[4,4],[]]]
            with self.assertRaises(ValueError):
                candidates(Path("trial"),binding)

    def test_notes_and_floor_scope(self):
        for key,value in (("安装楼层","5"), ("适用楼层","五"), ("安装面","壁"), ("安装方式","拆除"),
                          ("REMARK","仅5层"), ("REMARK","5F吸顶安装"), ("REMARK","吸顶灯停用")):
            with self.subTest(key=key, value=value):
                self.assertIsNone(select_row(attribute=(key,value)))
        self.assertIsNone(socket(attribute=("明暗","明")))
        for note in ("仅5层", "5F吸顶安装", "吸顶灯拆除", "吸顶灯停用", "本层不安装"):
            with self.subTest(note=note):
                self.assertIsNone(select_row(note=note))
        self.assertEqual(1,select_row(note="7层吸顶安装"))
        self.assertEqual(1,select_row(attribute=("安装楼层","7")))
        for field in ("图名第二行","楼层"):
            with self.subTest(field=field):
                self.assertIsNone(select_row(change=lambda i,v,r:
                    i["sheets"]["G"]["attrs"].update({field:"7层除外"})))

    def test_height_assignment(self):
        for text in ("底边距地=0.75m", "安装高度=750mm", "底边距地：0.75m"):
            with self.subTest(text=text):
                self.assertEqual(1,socket(height="底边0.75", note=text))
        self.assertIsNone(socket(height="底边0.75",attribute=("安装高度(mm)","+1300")))

    def test_unresolved_position(self):
        for note in ("安装位置施工时现场确定", "安装位置由甲方确定", "安装位置另行协商", "安装位置待深化"):
            with self.subTest(note=note):
                self.assertIsNone(socket(note="底边距地0.75m，"+note))
        self.assertEqual(1,socket(note="7层底边距地0.75m，墙内暗装"))

    def test_reference_not_a_method(self):
        from project_legend import device
        from installation_evidence import relevant
        self.assertFalse(relevant("详竖井或系统图"))
        self.assertEqual(["暗装"],device("壁挂空调三孔暗装插座")["mounting"])
        self.assertIn("壁挂",device("壁挂灯")["mounting"])
        self.assertIsNone(select_row(note="壁挂或吸顶"))

    def test_native_cells(self):
        class DB:
            model = "A"
            entities = ["1", "4", "5", "6", "7"]
            raw = {"1": {"0":["INSERT"], "8":["E"], "10":["10"], "20":["10"]}, "2":{}, "3":{}}
            decoded = {"2":["2", "厨房五孔暗装插座", [100,10], []],
                       "3":["3", "底边距地1.3m安装", [12000,10], []]}
            def tags(self,h): return {"A":"S"}
            def attributes(self,h): return []
            def owner(self,h): return "A"
        for h, kind, y, text, hidden in (("4","MTEXT",10,"明装",0), ("5","TEXT",10,"壁装",0),
                                        ("6","TEXT",10,"落地",1), ("7","TEXT",800,"吊装",0)):
            DB.raw[h] = {"0":[kind], "10":["15000"], "20":[str(y)], "1":[text], "60":[str(hidden)]}
        config = dict(layers=dict(device="E"), legend=dict(K=dict(text="厨房五孔暗装插座", sample="S")))
        sheets = {"s":dict(category="图例", boundary=[[0,0],[20000,2000]])}
        row = _legend(DB(), sheets, config)["K"]
        self.assertEqual({c[0] for c in row["notes"]}, {"4", "5"})

    def test_projected_execution_scope(self):
        for text in ("本次不计", "利旧", "仅预留", "合同外", "二期", "由他方施工", "拆除",
                     "已取消", "既有", "改用配电箱", "仅预留底盒", "原有", "完整保留", "本期暂缓"):
            with self.subTest(text=text):
                self.assertIsNone(select_row(attribute=("REMARK", text)))

    def test_circuit_and_service(self):
        for note, other in (("回路:WL1", "回路:WL2"), ("WL1", "WL2"),
                            ("强电", "弱电"), ("应急照明专用", "普通照明专用"),
                            ("", "组合设备"), ("", "仅弱电"), ("", "仅供空调")):
            with self.subTest(note=note, other=other):
                self.assertIsNone(select_row(note=note, attribute=("备注", other)))
        self.assertEqual(1, select_row(note="回路：WL1", attribute=("回路","wl1")))
        self.assertEqual(1, select_row(attribute=("REMARK", "强电")))
        self.assertEqual(1, select_row(attribute=("REMARK", "照明")))
        self.assertEqual(1, select_row(attribute=("REMARK", "编号A或B")))

    def test_legend_and_projection_do_not_override_scope(self):
        for text in ("利旧", "仅预留", "不安装", "弱电", "明装", "改用空调专用插座"):
            self.assertIsNone(socket(note="墙装，暗装", attribute=("REMARK",text)))
        self.assertEqual(1, socket(note="厨房", attribute=("REMARK", "墙面暗装")))
        self.assertEqual(1, socket(note="暗装", attribute=("REMARK", "床头灯另列")))

    def test_explicit_composite_or_reassignment(self):
        for text in ("改用洗衣机专用插座", "改接弱电", "插座和开关组合", "改作应急照明",
                     "空调专用插座", "改为明装", "停用", "变更为吊灯"):
            with self.subTest(text=text):
                self.assertIsNone(socket(attribute=("REMARK", text)))
        self.assertEqual(1, socket(attribute=("REMARK", "壁挂空调插座另列")))

    def test_same_height_different_measurement(self):
        for text in ("中心距地0.75m", "顶部距地750毫米", "底边距结构面0.75m", "底边距地0.75m，仅预留"):
            self.assertIsNone(socket(note=text, height="底边0.75"))
        self.assertEqual(1, socket(height="底边0.75", attribute=("REMARK", "底边距地750mm")))

    def test_different_profession_and_layer(self):
        self.assertIsNone(select_row(change=lambda i,v,r: i["sheets"]["G"]["attrs"].update(专业="暖通")))
        self.assertIsNone(select_row(change=lambda i,v,r: v[1]["devices"][0].update(layer="电气-弱电-照明")))
        self.assertIsNone(select_row(change=lambda i,v,r: i["sheets"]["P"]["attrs"].update(图名="弱电照明平面")))
        self.assertEqual(1, select_row(change=lambda i,v,r: v[1]["devices"][0].update(layer="参考$0$设备-照明")))

    def test_mounting_service_token_boundary(self):
        from project_legend import device
        self.assertEqual(["暗装"], device("壁挂 空调三孔暗装插座")["mounting"])
        self.assertIn("壁挂", device("壁挂 灯")["mounting"])

    def test_exclusive_installation(self):
        for text in ("除七层外，各层吸顶安装", "七层免装", "本层免设", "装于侧壁", "侧壁安装",
                     "悬挂安装", "悬挂于楼板下", "吸顶，另改吊挂"):
            with self.subTest(text=text):
                self.assertIsNone(select_row(attribute=("REMARK",text)))
        for word in ("高于", "高过", "大于", "低于", "超过", "以上", "以下", "约"):
            with self.subTest(word=word):
                self.assertIsNone(socket(note="底边距地须"+word+"1.3m", height="底边1.3"))
        self.assertEqual(1, socket(note="安装高度1.3米，侧壁暗装", height="底边1.3"))
        self.assertEqual(1, select_row(note="吸顶安装，七层适用"))

    def test_crossed_admission_dimensions(self):
        from itertools import product
        # Independent compatibility table, not production expressions.
        kinds = (("普通灯", "吸顶灯", "照明"), ("厨房五孔插座", "厨房五孔暗装插座", "插座"),
                 ("床头柜插座", "床头柜插座", "插座"))
        for (kind, label, layer), plane, finish, scope, ref in product(
                kinds, ["", "壁装", "吸顶", "吊装", "落地"], ["", "暗装", "明装"],
                ["", "7层", "5层", "利旧"], ["", "底边距地750mm", "中心距地750mm"]):
            with self.subTest(kind=kind, plane=plane, finish=finish, scope=scope, ref=ref):
                # Every row of this matrix has an explicit positive *bottom*
                # clearance. A floor-standing support needs its own subject.
                good = (plane != "落地" and scope in ("", "7层") and ref != "中心距地750mm"
                        and (kind != "普通灯" or plane in ("", "吸顶"))
                        and (kind != "厨房五孔插座" or finish != "明装"))
                result = select_row(name=kind, label=label, layer=layer, note=plane + finish,
                                    height="底边0.75", attribute=("REMARK", scope + ref))
                self.assertEqual(1 if good else None, result)

    def test_point_note_cannot_expand_material_eligibility(self):
        from power_components import _admit
        row = dict(label="WL8", purpose="普通插座+弱电箱电源")
        card = dict(model="X1", category="普通五孔插座", part="插座盒候选",
                    system=None, circuit=None, contract=None, installation=None, height="底边0.45")
        remark = dict(k="REMARK", v="墙面暗装，底边距地450mm", flags="0")
        loc = dict(layer="EQUIP-插座", tag="X1", attributes=[], kind="socket", p=[0,1,0])
        dev = dict(loc, attributes=[remark])
        args = (dev, (card,loc), row, row["purpose"])
        with self.assertRaises(ValueError):
            _admit(*args)
        _admit(*args, diagram_only=True)
        for note in ("墙面暗装，底边距地300mm", "明装", "取消", "仅预留", "底边距地450", "暗装，改回路"):
            with self.subTest(note=note), self.assertRaises(ValueError):
                remark["v"] = note
                _admit(*args, diagram_only=True)

    def test_base_and_device_are_separate(self):
        for text in ("落地，安装明装", "本体底边贴地", "落地安装"):
            self.assertIsNone(select_row(name="床头柜插座", label="床头柜插座", layer="插座",
                                         height="底边0.75", note=text))
        for text in ("立柱落地，插座明装", "地面出线", "支架落地", "明装", "安装底座落地"):
            self.assertEqual(1, select_row(name="床头柜插座", label="床头柜插座", layer="插座",
                                           height="底边0.75", note=text))
        self.assertEqual(1, select_row(name="接线盒", label="接线盒", layer="动力",
                                       height="底边0", note="落地"))

    def test_compound_and_named_subject(self):
        for k,v in (("设备类型","灯具带插座组合"), ("设备名称","双联开关"),
                    ("是否安装","否"), ("是否安装","0"), ("用途","应急照明"),
                    ("用途","生活给水"), ("是否取消","是"), ("专业","暖通")):
            with self.subTest(k=k,v=v):
                self.assertIsNone(select_row(attribute=(k,v)))
        for text in ("厨房五孔插座及双联双控开关组合安装", "床头柜插座与双联开关共面板"):
            self.assertIsNone(socket(note=text))
        self.assertEqual(1, select_row(attribute=("设备名称","吸顶灯")))
        self.assertEqual(1, select_row(attribute=("是否安装","是")))
        self.assertEqual(1, select_row(attribute=("用途","普通照明")))

    def test_direct_quantity_endpoint(self):
        from installation_evidence import check_endpoint
        sample = dict(sheet="G", label=["1","单相五孔暗装插座"], notes=[["2","中心距地0.90m安装"]])
        index = dict(sheets={s:dict(attrs={"图名":name,"专业":"电气"}) for s,name in
                             (("G","图例"),("P","户内动力"),("L","户内定位"))},
                     legend={"X1":sample}, pointers={})
        card = dict(height="底边0.3",category="普通五孔插座",model="X1")
        args = (index, "7", [("L",dict(h="1")),("P",dict(h="2"))],card,"WL8")
        self.assertFalse(check_endpoint(*args))
        sample["notes"]=[["3","底边距地300mm，暗装"]]
        self.assertTrue(check_endpoint(*args))
        index["pointers"]={"P":{"2":[dict(text="底边距地0.4m", unique=True)]}}
        self.assertFalse(check_endpoint(*args))
        index["pointers"]={}
        index["sheets"]["G"]["attrs"]["图名"]="图例，仅适用于8层"
        self.assertFalse(check_endpoint(*args))

    def test_reference_and_alternative_units(self):
        from auto_requests import _height_witness
        primary = ("H", "底边距地0.3m安装")
        self.assertEqual(primary, _height_witness([("F","底边距地300mm安装"), primary]))
        self.assertEqual(primary, _height_witness([primary, ("F","底边距地300mm安装")]))
        for text in ("中心距地0.9m安装","底边距地900mm安装","底边距地300","底边距地0.30m安装"):
            self.assertIsNone(_height_witness([primary, ("F",text)]))

    def test_material_independent_of_piece_request(self):
        def material(index, views, report):
            report["materials"] = [dict(device="22")]
        with self.assertRaises(ValueError):
            socket(note="中心距地0.9m安装", height="底边0.3", change=material)
        self.assertEqual(1, socket(note="底边距地300mm安装", height="底边0.3", change=material))

    def test_device_subtype_not_just_noun(self):
        for k in ("设备名称", "REMARK"):
            for val in ("应急灯","消防应急照明灯","开关","单相五孔插座"):
                with self.subTest(k=k, val=val):
                    self.assertIsNone(select_row(attribute=(k,val)))
            for val in ("冰箱三孔暗装插座", "厨房三孔插座", "空调插座", "床头柜插座"):
                with self.subTest(k=k, val=val):
                    self.assertIsNone(socket(attribute=(k,val)))
            self.assertEqual(1, socket(attribute=(k,"厨房五孔暗装插座")))
        self.assertIsNone(socket(note="洗衣机插座"))
        self.assertIsNone(select_row(note="应急灯"))
        self.assertEqual(1, socket(note="壁挂炉另列"))

    def test_negative_flags_are_values(self):
        for flag in ("是否取消","是否利旧","是否预留"):
            for v in ("否","0","NO"):
                with self.subTest(flag=flag,v=v):
                    self.assertEqual(1,select_row(attribute=(flag,v)))
            for v in ("是","待核","1"):
                self.assertIsNone(select_row(attribute=(flag,v)))

    def test_multimedia_legend_height_and_scope(self):
        from auto_requests import _height_witness
        row = [("D","底边距地0.5米安装"), ("K","个")]
        self.assertEqual(row[0],_height_witness(row,unit="米"))
        for t in ("底边离地2.5米安装","本户WL2回路仅预留空管","中心距地0.50m","取消","箱体高度待定"):
            self.assertIsNone(_height_witness(row+[("S",t)],unit="米"))

    def test_circuit_and_height_in_one_attribute(self):
        for note in ("底边距地750mm，回路WL2", "回路WL2，底边距地0.75m"):
            self.assertEqual(1,socket(height="底边0.75",note=note,attribute=("回路","WL2")))
            self.assertIsNone(socket(height="底边0.75",note=note,attribute=("回路","WL3")))

    def test_independent_ownership_and_legend(self):
        self.assertIsNone(select_row(change=lambda i,v,r:v[0]["devices"][0].update(area="outside")))
        self.assertFalse(select_row(name="普通灯",label="防水吸顶灯",inspect_only=True))
        self.assertTrue(select_row(name="普通灯",label="吸顶灯",inspect_only=True))

    def test_review_selection_cannot_be_repeated_or_rebound(self):
        rows=[dict(reviewable=True,conditional=None,diagram=1)]
        with self.assertRaises(ValueError):
            select(rows,"a",[1,1],"Inspector","drawing")
        approved=select(rows,"a",[1],"Inspector","drawing")
        with self.assertRaises(ValueError):
            apply(rows,"b",approved)
        self.assertIsNone(rows[0]["conditional"])
        apply(rows,"a",approved)
        self.assertEqual(1,rows[0]["conditional"])

    def test_full_panel_legend_and_height(self):
        from unittest.mock import patch
        from auto_requests import _details
        scope = dict(sheet="P", panel_ref="A", building="w", revision="v", floor="6",
                     unit="mm",snapshot="abc",dxf="d")
        row = dict(sheet="S",panel_h="a",frame="F",h="b")
        attrs = dict(子项名称="w",版本="v",单位="mm",专业="电气")
        sheets = {k:dict(attrs=dict(attrs,图名=v,图号=k),frame="F") for k,v in
                  (("S","系统图"),("L","图例材料表"))}
        labels = [("p","嵌墙暗装，底边距地1.6m 参考尺寸（宽x高x厚）:300x200x80（mm）",[10,20])]
        cells = [("a1","单相五孔暗装插座",[100,200]),("i","",[80,200]),
                 ("b1","单相二、三极床头柜插座",[100,100]),("j","",[80,100]),
                 ("c","多媒体箱",[100,0]),("d","DD",[80,0]),("v","底边距地0.6米安装",[260,0])]
        for y in [100,200]:
            cells.extend([(str(y),"250V 10A",[145,y]),(str(y+1),"底边距地0.4m安装",[210,y])])
        raw = {h:{"0":["INSERT" if h in ("i","j") else "TEXT"]} for h,t,p in cells}
        raw.update(a={"0":["TEXT"],"10":["10"]},b={"0":["TEXT"],"40":["5"],"20":["50"]})
        for n,(h,k,v,f) in enumerate([("i","A","带保护接点暗装插座","9"),
                                     ("j","A","空调插座","1"),("j","$TEXT$","CT","0")]):
            raw["x"+str(n)]={"0":["ATTRIB"],"330":[h],"2":[k],"1":[v],"70":[f]}
        sample=dict(notes=[])
        capture=dict(sheets=sheets,raw=raw,index=dict(legend={"box":sample}),
                     inventory=dict(cards=[dict(model="box",aliases=[dict(view="P",h="A")])]))
        with patch("auto_requests._cells",side_effect=lambda c,s,o:cells if s=="L" else labels):
            raw["e"]={"0":["TEXT"]}
            cells.append(("e","本行6层底边距地600mm安装",[235,0]))
            self.assertEqual("0.6",_details(capture,scope,row,"O")[-1]["box"])
            for text in ("本行7层底边距地600mm安装","本行6层底边距地900mm安装","本行6层仅预留"):
                cells[-1]=("e",text,[235,0])
                with self.assertRaises(ValueError):
                    _details(capture,scope,row,"O")
            cells.pop()
            sample["notes"]=[["n","底边距地1600mm"]]
            self.assertEqual("1.6",_details(capture,scope,row,"O")[-1]["panel"])
            for text in ("底边距地1.8m安装","中心距地1.6m","明装"):
                sample["notes"]=[["n",text]]
                with self.assertRaises(ValueError):
                    _details(capture,scope,row,"O")

    def test_preflight_without_diagram_selection(self):
        from unittest.mock import patch
        from auto_requests import _preflight
        q=dict(inventory=dict(location="L"))
        sheets={k:dict(attrs=dict(图名=name,专业="电气")) for k,name in
                (("S","系统图"),("P","动力"),("L","定位"),("G","图例"))}
        sample=dict(sheet="G",notes=[["u","底边距地300mm"]])
        capture=dict(index=dict(sheets=sheets,legend={"M":sample},pointers={}))
        scope=dict(panel_ref="A",sheet="P",floor="7")
        placed=dict(scope=scope,devices=[dict(h="A")],hits=[])
        bound=dict(A=(dict(height="底边0.3",model="M",category="配电箱"),dict(h="B")))
        feed=dict(arm=None)
        row=dict(label="WL2",sheet="S")
        pool=dict(status="tip_candidate",edges=[])
        with patch("auto_requests._feed",return_value=(row,pool)), patch("auto_requests._admit"), \
                patch("auto_requests._geometry"):
            def run():
                _preflight(q,{},placed,feed,bound,capture)
            run()
            sample["notes"]=[["u","中心距地900mm"]]
            with self.assertRaises(ValueError):
                run()
            sample["notes"]=[]
            sheets["S"]["attrs"]["图名第二行"]="仅适用于8层"
            with self.assertRaises(ValueError):
                run()

            sheets["S"]["attrs"]["图名第二行"]="六至八层"
            sheets["T"]=dict(attrs=dict(图名="标准层动力平面图",专业="电气",楼层="8"))
            capture["index"]["panel_link"]=dict(views=["T","P","L"])
            with self.assertRaises(ValueError):
                run()
            sheets["T"]["attrs"]["楼层"]="7"
            run()

    def test_hidden_agreement_is_not_a_material_grant(self):
        from power_components import _admit
        row = dict(label="WL8", purpose="普通插座+弱电箱电源")
        card = dict(model="X1", category="普通五孔插座", part="插座盒候选",
                    system=None, circuit=None, contract=None, installation=None, height="底边0.45")
        loc = dict(layer="EQUIP-插座", tag="X1", attributes=[], kind="socket", p=[0,1,0])
        dev = dict(loc, attributes=[dict(k="REMARK",v="底边距地450mm",flags="1")])
        args = (dev,(card,loc),row,row["purpose"])
        _admit(*args,diagram_only=True)
        with self.assertRaises(ValueError):
            _admit(*args)

    def test_purpose_tag_is_not_a_reservation(self):
        for key in ("用途", "设备用途", "供电用途"):
            for value,expected in (("床头",1),("空调",None),("备用",None),("床头备用",None)):
                with self.subTest(key=key,value=value):
                    self.assertEqual(expected,select_row(name="床头柜插座",label="床头柜插座",
                        layer="插座", attribute=(key,value)))
        self.assertEqual(1,select_row(attribute=("设备用途","普通照明")))
        self.assertIsNone(select_row(attribute=("设备用途","应急照明")))

    def test_same_instructions_in_attributes_and_prose(self):
        for value in ("本次不施工", "禁止施工", "不予实施", "免施工", "供电用途：应急照明",
                      "设备用途=应急照明", "用途：应急照明，吊装", "防水防尘吸顶灯", "是否施工：否"):
            with self.subTest(value=value):
                self.assertIsNone(select_row(attribute=("REMARK",value)))
                self.assertIsNone(select_row(note=value))
        for value in ("供电用途：普通照明", "设备用途=照明", "设备用途：照明，明装", "吸顶灯", "不锈钢"):
            with self.subTest(value=value):
                self.assertEqual(1,select_row(attribute=("REMARK",value)))
                self.assertEqual(1,select_row(note=value))
        for value in ("孔数：三孔", "3孔", "供电用途：冰箱", "冰箱专用", "厨房五孔插座，孔数=3"):
            self.assertIsNone(socket(attribute=("REMARK",value)))
            self.assertIsNone(socket(note=value))
        self.assertIsNone(socket(attribute=("孔数","三")))
        self.assertEqual(1,socket(attribute=("孔数","5")))
        self.assertEqual(1,socket(note="孔数:五孔，厨房暗装"))

    def test_floor_numeric_part_does_not_grant_basement(self):
        from auto_requests import _height_witness
        level = ("H","底边距地0.3m安装")
        for s in ("仅适用负七层","仅-7层","仅适用B7层","地下七层","B7F","仅−７层","地库7层"):
            with self.subTest(s=s):
                self.assertIsNone(select_row(note=s))
                self.assertIsNone(_height_witness([level,("e",s)],floor="7"))
        for s in ("7层","6至8层","6-8层","7F"):
            self.assertEqual(level,_height_witness([level,("e",s)],floor="7"))

    def test_floor_comparisons_are_not_literal_assignments(self):
        from auto_requests import _height_witness
        for s in ("适用楼层>7层","低于7层","7层以外","仅高于七层","楼层＜7F","7层之外",
                  "仅大于7层", "只适用于七层以上各层", "除第七层外"):
            with self.subTest(s=s):
                self.assertIsNone(_height_witness([("H","底边距地0.3m安装"),("n",s)],floor="7"))
                self.assertIsNone(select_row(attribute=("REMARK",s)))

    def test_inline_and_typed_keys_have_the_same_scope(self):
        cases=[("楼层","5",None), ("层号","5",None), ("适用楼层","7",1),
               ("安装楼层","5",None), ("本次安装","否",None), ("是否取消","否",1),
               ("是否预留","否",1), ("是否预留","是",None), ("是否利旧","否",1),
               ("安装面","壁",None), ("安装方式","吊",None), ("安装面","顶",1)]
        for key,value,want in cases:
            with self.subTest(key=key,value=value):
                self.assertEqual(want, select_row(attribute=(key,value)))
                for sep in ("＝", "："):
                    text="设备用途：照明；"+key+sep+value
                    self.assertEqual(want, select_row(attribute=("REMARK",text)))
                    self.assertEqual(want, select_row(note=text))

    def test_intersect_explicit_scopes(self):
        for note in ("仅适用7层；仅适用5层","仅适用7层，适用楼层：5层",
                     "楼层：7；层号：6", "适用7层，5层专用"):
            with self.subTest(note=note):
                self.assertIsNone(select_row(note=note))
        for note in ("仅适用7、8层","仅适用7,8层", "仅适用6至8层，适用楼层：7层"):
            self.assertEqual(1,select_row(note=note))

    def test_generic_label_is_not_an_approved_signature(self):
        self.assertFalse(select_row(label="灯具",inspect_only=True))

    def test_unparsed_applicability_is_not_an_empty_note(self):
        from auto_requests import _height_witness
        for text in ("仅F-7","仅适用F8","限定楼层未标","仅适用于裙房","仅适用地下室",
                     "仅适用7层；仅F-7","仅F-7；是否安装=是"):
            with self.subTest(text=text):
                self.assertIsNone(select_row(note=text))
                self.assertIsNone(_height_witness([("u","底边距地0.4m安装"),("x",text)],floor="7"))

    def test_positive_range_needs_a_real_lower_storey(self):
        from auto_requests import _height_witness
        witness = ("n","底边距地0.4m安装")
        for left in ("F","层","负","B","第","楼层",""):
            for marker in ("-", "−"):
                for suffix in ("7F","7层","七层"):
                    tag="仅"+left+marker+suffix
                    with self.subTest(tag=tag):
                        self.assertIsNone(_height_witness([witness,("p",tag)],floor="7"))
        for tag in ("负7至8层","地下6-8层","B6-8层","B7、8层"):
            self.assertIsNone(_height_witness([witness,("p",tag)],floor="7"))
        for tag in ("6F-8F","六层-八层","7-9层","7层","第七层"):
            self.assertEqual(witness,_height_witness([witness,("p",tag)],floor="7"))

    def test_neighbouring_legend_sample_is_not_an_installation_instruction(self):
        from project_legend import legend_rows
        class DB:
            raw = {k:{"10":[str(x)],"20":["100"]} for k,x in (("A",50),("B",10850),("C",10890))}
            def tags(self,h): return {"A":"插座","$TEXT$":h}
            def attributes(self,h): return []
        def rows(note, symbols):
            cells = [dict(text=t,location=[x,100]) for t,x in
                     (("洗衣机插座",500),(note,11500),("底边距地1m安装",15500))]
            return list(legend_rows(DB(),dict(source="E",sheet="S"),cells,symbols))
        left,right = rows("五孔插座","AB")
        self.assertEqual("candidate",left["status"])
        self.assertEqual(["底边距地1m安装"],[r["text"] for r in left["mounting_cells"]])
        self.assertEqual("B",right["samples"][0]["h"])
        for n, symbols in (("五孔插座","A"),("五孔插座","ABC"),("预留五孔插座","AB"),
                           ("五孔插座另计","AB"),("五孔插座和开关","AB"),("底边距地2m安装","AB")):
            with self.subTest(n=n,symbols=symbols):
                self.assertEqual("conflict",rows(n,symbols)[0]["status"])

    def reference_ports(self, target, note):
        from test_power_components import socket, register
        from power_components import _ports
        data=socket()
        q=data["schedule"]
        inv=q["inventory"]
        current=inv["views"][0]
        copy=dict(h="BC",attributes=[dict(k="REMARK",v=note,h="BD")])
        extra=dict(current,scope=dict(current["scope"],sheet="other",frame="CA"),
                   devices=[copy],wires=[],hits=[],arrows=[])
        inv["views"].append(extra)
        cards={c["id"]:c for c in inv["cards"]}
        cards[target]["aliases"].append(dict(view="other",h="BC"))
        register(data)
        report=dict(devices={h:dict(evidence=c) for h,c in cards.items()})
        _ports(data["feeds"][0]["arm"],q,dict(current,scope=data["scope"]),report)

    def test_panel_profile_applies_to_standard_plan_and_other_projections(self):
        self.reference_ports("B","嵌墙暗装，底边距地1700mm")
        for text in ("底边距地0.9米安装","明装","中心距地1.7m","仅5层","取消"):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError,"conflicting height reference"):
                self.reference_ports("B",text)

    def test_enclosure_is_a_height_source_even_without_an_event_on_it(self):
        self.reference_ports("AB","底边距地500mm")
        for text in ("底边距地0.9米安装","中心距地0.5m","仅预留底盒","本期不施工"):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError,"conflicting height reference"):
                self.reference_ports("AB",text)

    def test_reviewed_title_block_building_and_drawing_are_bound(self):
        def with_titles(i,v,r):
            r["scope"].update(building="Unit",unit="mm")
            for n,page in i["sheets"].items():
                page["attrs"].update(子项名称="Unit",工程编号="P1",图号=n,单位="mm")
        self.assertEqual(1,select_row(change=with_titles))
        for sheet in ("G","P","L"):
            for k in ("子项名称","工程编号","图号","单位"):
                def edit(i,v,r):
                    with_titles(i,v,r)
                    i["sheets"][sheet]["attrs"][k]="other"
                with self.subTest(sheet=sheet,k=k):
                    self.assertIsNone(select_row(change=edit))

    def test_sample_cannot_move_from_legend_to_another_plan(self):
        for title,role in (("动力平面图","动力"),("图例","动力"),("动力","图例")):
            def move(i,v,r):
                i["sheets"]["G"]["attrs"]["图名"]=title
                i["sheets"]["G"]["category"]=role
            self.assertIsNone(select_row(change=move))

    def test_host_drawing_is_not_a_power_circuit(self):
        from installation_evidence import reference_matches
        host=dict(model="DD",category="DD弱电箱候选",id="H",aliases=[dict(view="W",h="Q")])
        inventory=dict(location="P",views=[dict(scope=dict(sheet=s),devices=[dict(h=h)])
                                           for s,h in (("P","H"),("W","Q"))])
        attrs=dict(图名="标准层弱电平面图",专业="电气")
        index=dict(sheets={"P":dict(attrs=dict(图名="定位",专业="电气")),
                           "W":dict(attrs=attrs,category="弱电")})
        def check():
            return reference_matches(inventory,host,"底边距地0.45米安装","7",index)
        self.assertTrue(check())
        for title in ("弱电平面图仅限8层","火灾报警弱电平面图","弱电平面图取消"):
            attrs["图名"]=title
            self.assertFalse(check())
