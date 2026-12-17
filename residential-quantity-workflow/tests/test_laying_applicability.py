"""Synthetic, re-pinned public-query checks. No project-specific handles."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from laying_applicability import query
from route_intervals import key_of


class Laying(unittest.TestCase):
    def put(self, name, obj):
        data = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode()
        (self.root / name).write_bytes(data)
        return dict(path=name, sha256=hashlib.sha256(data).hexdigest())

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.dwg = self.put("test.dwg", b"synthetic")
        base = dict(project_id="S", snapshot=self.dwg["sha256"], drawing_id="floor",
                    space="ModelSpace", parent_path=[])
        self.ident = dict(base, owner="2", handle="AF")
        tags = {s:s for s in ("drawing_id","unit","building","revision")}
        self.drawing = dict(base, building="west", unit="mm", revision="B", frame_tags=tags)
        self.scope = dict(drawing=self.drawing, dwelling="type-I", floor="3")
        frame = dict(h="10", att=[dict(owner="10", k=k, v=self.drawing[k]) for k in tags])
        xd = {k:[dict(v=v,code=1000)] for k,v in dict(linst="CC",linenum="L1",ltype="BV",
                                                    lnoar="3x2.5",lmeth="PC",ldm="20").items()}
        self.line = dict(h="AF", owner="2", t="LINE", v=[[0,0,0],[8,0,0]], l="power", xd=xd)
        device = dict(t="INSERT", owner="2", hidden=False, btr="20", name="symbol",
                      r=0, s=[1,1,1], n=[0,0,1])
        self.panel = dict(device,h="30",p=[0,0,0],at=[dict(h="31",owner="30",k="箱号",v="P3")])
        lamp = dict(device,h="32",p=[8,0,0])
        edge = dict(h="21",owner="20",hidden=False,t="LINE",v=[[0,0,0],[0,1,0]])
        self.survey = dict(base, version=1,frame=frame,all_wire_edges=[self.line],
                           window=[-50,-50,50,50], device_instances=[self.panel,lamp],
                           geometry_definitions=dict(symbol=dict(h="20",base=[0,0,0],members=[edge])))
        self.sheet = dict(base,drawing_id="notes",frame="40",revision="B",building="west",
                          dwg=self.dwg, texts=[])
        self.legend = []
        for k,label in [("CC","在屋面或顶板内暗敷设"),("FC","在底板内暗敷设"),("WC","在墙内暗敷设")]:
            self.legend.append([self.add(k),self.add(label)])
        self.row = {k:self.add(v) for k,v in dict(configuration="P3", circuit="L1",
                    purpose="照明", material="BV-3x2.5-PC20-CC").items()}
        self.spec = self.obj(self.row["material"])
        self.member = dict(source=self.add("P3/L1 照明"),row=self.row,panel="30",ends=["30","32"],
                           system="照明",material="BV-3x2.5-PC20",circuit="L1")
        self.rule = self.clause("统一采用CC敷设")
        self.rules = [self.rule]
        self.book = dict(sheets=[self.sheet],legends=self.legend,rows=[self.row],context=[],
                         member=self.member,rules=self.rules,templates=[])
        self.overrides = {}

    def add(self, value):
        h = format(0x100 + len(self.sheet["texts"]), "X")
        self.sheet["texts"].append(dict(h=h,owner="2",t="TEXT",value=value,p=[1,2]))
        return ["notes",h]

    def obj(self, ref):
        return next(x for x in self.sheet["texts"] if x["h"]==ref[1])

    def clause(self, value, a="0", b="1", **kw):
        return dict(source=self.add(value),quote=value,span=[a,b],system="照明",
                    material="BV-3x2.5-PC20",circuit="L1",via=None,overrides=None,**kw)

    def inputs(self):
        pins = dict(survey=self.put("survey", self.survey),dwg=self.dwg)
        m = dict(version=1,drawing=self.drawing,sources=pins,
                 dwellings={"type-I":dict(floors=getattr(self,"floors",["3"]),locator=dict(window=[-50,-50,50,50]))})
        manifest = self.put("base-project",m)
        if hasattr(self,"slab"):
            manifest=json.loads((self.root/"request").read_bytes())["manifest"]
        target = dict(scope=self.scope,identity=self.ident,native_sha256=key_of(self.line))
        evidence = dict(self.book,version=1,**target,manifest_sha256=manifest["sha256"])
        for obj in [*evidence["rules"],evidence["member"]]:
            if obj is not None:
                obj.update(deepcopy(target))
        if evidence["member"] is not None:
            evidence["member"]["assignments"]=[dict(source=r["source"],span=deepcopy(r["span"]),quote=r["quote"],
                                                via=r["via"],overrides=r["overrides"]) for r in evidence["rules"]]
        for change in self.overrides.values():
            change(evidence)
        catalog = self.put("catalog",dict(version=1,**target,manifest=manifest,
                                          evidence=self.put("book",evidence),
                                          **{k:getattr(self,k) for k in ("slab","purpose","history") if hasattr(self,k)}))
        return self.root/"catalog",catalog["sha256"],self.ident

    def check(self, expected="SUPPORTED_CANDIDATE"):
        out = query(*self.inputs())
        self.assertEqual(out["status"], expected, out["missing"])
        self.assertEqual(out["identity"],self.ident)
        self.assertTrue(out["grants"] and all(x is None for x in out["grants"].values()))
        return out

    def reject(self, reason):
        args = self.inputs()
        with self.assertRaisesRegex(ValueError,reason):
            query(*args)

    def test_uniform_cc(self):
        out = self.check()
        self.assertEqual(out["intervals"][0]["methods"],["CC"])
        self.assertFalse(out["along_slab_candidate"])  # no independent slab registration
        self.assertEqual(out["native"]["source"],"entity_xdata")

    def test_supported_fc(self):
        self.line["xd"]["linst"][0]["v"]="FC"
        self.spec["value"]="BV-3x2.5-PC20-FC"
        self.rule.update(quote="本段采用FC敷设")
        self.obj(self.rule["source"])["value"]=self.rule["quote"]
        out=self.check()
        self.assertEqual(out["intervals"][0]["methods"],["FC"])
        self.assertFalse(out["along_slab_candidate"])

    def test_local_conflict(self):
        self.rules.append(self.clause("本段采用WC敷设","1/2"))
        self.check("AMBIGUOUS")

    def test_fc_not_overwritten_by_panel(self):
        self.line["xd"]["linst"][0]["v"]="FC"
        self.spec["value"]+=" WC"
        out=self.check("AMBIGUOUS")
        self.assertEqual(out["native"]["methods"],["FC"])

    def mixture(self):
        self.line["xd"]["linst"][0]["v"]="CC WC"
        self.spec["value"]+=" WC"

    def test_multiple_methods_no_boundary(self):
        self.mixture()
        self.rules.clear()
        self.check("INSUFFICIENT_EVIDENCE")

    def test_split_at_witness(self):
        self.mixture()
        self.rule["span"][1]="1/3"
        self.rules.append(self.clause("本段采用WC敷设","1/3"))
        out=self.check()
        self.assertEqual([p["methods"] for p in out["intervals"]],[["CC"],["WC"]])
        self.assertFalse(out["along_slab_candidate"])

    def test_partial_span(self):
        self.rule["span"][1]="1/2"
        self.check("PARTIAL_CANDIDATE")

    def test_local_override_must_reference_default(self):
        self.mixture()
        default=self.rule
        default["quote"]=self.obj(default["source"])["value"]="除特殊注明外统一采用CC敷设"
        local=self.clause("本段采用WC敷设","1/2")
        self.rules[:]=[local,default]
        self.check("AMBIGUOUS")
        local["overrides"]=default["source"]
        self.check()

    def test_no_implicit_override(self):
        self.rules.append(self.clause("本段采用WC敷设"))
        self.rules[-1]["overrides"]=self.rule["source"]
        self.reject("override")

    def test_prohibition(self):
        self.rule["quote"]=self.obj(self.rule["source"])["value"]="本段不得采用CC敷设"
        self.check("NOT_APPLICABLE")

    def test_prohibition_competes(self):
        self.rules.append(self.clause("本段不得采用CC敷设"))
        self.check("AMBIGUOUS")

    def test_wrong_same_as(self):
        self.rules[:]=[self.clause("其余同")]
        self.rules[0]["via"]=self.row["material"]
        self.reject("reference")

    def test_no_unscoped_propagation(self):
        self.rules[:]=[self.clause("同上")]
        self.check("INSUFFICIENT_EVIDENCE")

    def test_unrecognized_exception(self):
        self.rules.append(self.clause("局部另详"))
        self.check("INSUFFICIENT_EVIDENCE")

    def test_no_row(self):
        self.book.update(rows=[],member=None)
        self.check("INSUFFICIENT_EVIDENCE")

    def test_unbound_row(self):
        self.book["member"]=None
        self.check("INSUFFICIENT_EVIDENCE")

    def test_wrong_circuit(self):
        self.member["circuit"]="L2"
        self.reject("outgoing")

    def test_wrong_member_device(self):
        self.member["ends"].reverse()
        self.reject("endpoint")

    def test_same_panel_name(self):
        self.survey["device_instances"].append(dict(self.panel,h="33",p=[6,4,0],
            at=[dict(h="34",owner="33",k="箱号",v="P3")]))
        self.check("AMBIGUOUS")

    def test_bonding_instead_of_supply(self):
        self.rule["system"]="保护联结"
        self.reject("clause scope")

    def test_outside(self):
        self.line["v"][1][0]=60
        self.book.update(member=None)
        self.check("INSUFFICIENT_EVIDENCE")

    def test_unconfirmed_end(self):
        self.line["v"][1][0]=7
        self.book.update(member=None)
        self.check("INSUFFICIENT_EVIDENCE")

    def test_unscoped_rule(self):
        self.overrides["x"]=lambda d:d["rules"][0].pop("scope")
        self.reject("clause")

    def test_raw_note_contradiction(self):
        self.obj(self.rule["source"])["value"]="本段不得采用CC敷设"
        self.reject("quote")

    def test_hidden_template_disagrees(self):
        self.book["templates"]=[self.add("FC")]
        self.check("AMBIGUOUS")

    def test_same_native_line_cross_dwg(self):
        pin=self.put("other.dwg",b"other")
        self.sheet.update(dwg=pin,snapshot=pin["sha256"],frame="00af")
        self.check()

    def test_zero_handle(self):
        self.line["h"]=self.ident["handle"]="0000"
        self.reject("handle")

    def test_line_and_text(self):
        self.sheet["texts"].append(dict(h="00Af",owner="2",t="TEXT",p=[1,2],value="note"))
        self.reject("identity")

    def test_owner_alias(self):
        self.ident["owner"]=self.line["owner"]="00af"
        self.reject("owner|reference")

    def test_duplicate_json(self):
        path,_,identity=self.inputs()
        data=path.read_bytes().replace(b'"version": 1',b'"version": 1, "version": 1')
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError,"duplicate"):
            query(path,hashlib.sha256(data).hexdigest(),identity)

    def test_template_does_not_supply_missing(self):
        self.book["templates"]=[self.add("CC")]
        del self.line["xd"]["linst"]
        self.check("INSUFFICIENT_EVIDENCE")

    def test_invalid_fields(self):
        for status,fields in [("missing",None),("empty",[]),("empty",[""]),
                              ("duplicate",["CC","CC"]),("conflicting",["CC","WC"]),
                              ("malformed",[True]),("unsupported",["NCC"]),("unsupported",["C"])]:
            with self.subTest(status=status):
                if fields is None:
                    self.line["xd"].pop("linst",None)
                else:
                    self.line["xd"]["linst"]=[dict(code=1000,v=v) for v in fields]
                result=self.check("AMBIGUOUS" if status=="conflicting" else "INSUFFICIENT_EVIDENCE")
                self.assertEqual(result["native"]["status"],status)

    def test_repin_wrong_scope(self):
        for k in ("dwelling","floor"):
            with self.subTest(k=k):
                self.overrides["wrong"]=lambda d:d["rules"][0]["scope"].update({k:"wrong"})
                self.reject("clause scope")

    def test_wrong_project_or_revision(self):
        for key in ("project_id","revision","building","snapshot","parent_path"):
            with self.subTest(field=key):
                original=self.sheet[key]
                self.sheet[key]="other"
                self.reject("sheet")
                self.sheet[key]=original

    def test_wrong_instance(self):
        self.overrides["bad"]=lambda d:d["member"]["identity"].update(parent_path=["C"])
        self.reject("outgoing")

    def test_wrong_layer_does_not_bind(self):
        self.line["l"]="CC"
        self.line["xd"]["linst"][0]["v"]="FC"
        self.check("AMBIGUOUS")

    def test_source_alias_collision(self):
        self.sheet["texts"].append(dict(self.sheet["texts"][0],h="00100"))
        self.reject("identity")

    def test_source_value_and_position(self):
        self.obj(self.legend[0][1])["value"]="在墙内暗敷设"
        self.reject("legend")

    def test_new_handles(self):
        self.line["h"]=self.ident["handle"]="e7"
        self.check()

    def test_permutation(self):
        other={k:self.add(t) for k,t in dict(configuration="Q",circuit="X2",purpose="动力",
                                              material="XX-9x4-P50-WC").items()}
        self.book["rows"].append(other)
        first=self.check()
        self.sheet["texts"].reverse()
        self.book["rows"].reverse()
        self.legend.reverse()
        self.survey["device_instances"].reverse()
        second=self.check()
        self.assertEqual(first["intervals"],second["intervals"])

    def test_rigid_motion(self):
        for p in self.line["v"]+[d["p"]for d in self.survey["device_instances"]]:
            p[:]=[10-p[1],p[0]+20,0]
        for d in self.survey["device_instances"]:
            d["r"]=1.5707963267948966
        self.check()

    def test_other_legend(self):
        self.legend.append([self.add("CT"),self.add("在桥架内敷设")])
        self.check()

    def test_unconfirmed_schedule(self):
        self.obj(self.member["source"])["value"]="P3/L2 动力"
        self.reject("outgoing")

    def test_changed_rule(self):
        self.rules[:]=[self.clause("统一采用FC敷设")]
        self.check("AMBIGUOUS")

    def test_unchanged_geometry(self):
        self.check()
        self.line["xd"]["linst"][0]["v"]="WC"
        self.check("AMBIGUOUS")

    def test_output_once(self):
        path,pin,ident=self.inputs()
        self.put("id",ident)
        cmd=[sys.executable,"-B",str(ROOT/"laying_applicability.py"),"--catalog",str(path),
             "--sha256",pin,"--identity",str(self.root/"id"),"--output",str(self.root/"out")]
        p=subprocess.run(cmd,capture_output=True)
        self.assertEqual(p.returncode,0,p.stderr)
        raw=(self.root/"out").read_bytes()
        self.assertEqual(json.loads(raw)["status"],"SUPPORTED_CANDIDATE")
        self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
        self.assertEqual((self.root/"out").read_bytes(),raw)

    def test_foreign_native_scope(self):
        for d in (self.line,self.survey,self.panel):
            for key in ("floor","dwelling"):
                with self.subTest(key=key):
                    d[key]="wrong"
                    self.reject("native scope")
                    del d[key]

    def test_floor_substring(self):
        self.floors="13"
        self.reject("source context")

    def test_foreign_database_owner(self):
        pin=self.put("second.dwg",b"second")
        self.sheet.update(dwg=pin,snapshot=pin["sha256"])
        for h in ("040","0101"):
            with self.subTest(handle=h):
                self.sheet["texts"][0]["owner"]=h
                self.reject("owner")

    def test_invisible_attribute(self):
        for k,v in (("flags",1),("invisible",True),("hidden",True)):
            with self.subTest(field=k):
                self.panel["at"][0][k]=v
                self.reject("panel")
                del self.panel["at"][0][k]

    def test_competing_panel_names(self):
        self.panel["at"].append(dict(h="3C",owner="30",k="箱号",v="P4"))
        self.check("AMBIGUOUS")

    def test_wrong_container_types(self):
        self.rule["span"]="01"
        self.reject("interval")
        self.rule["span"]={"0":"x","1":"y"}
        self.reject("interval")
        self.rule["span"]=["0","1"]
        self.member["ends"]={"30":"X","32":"Y"}
        self.reject("endpoint")

    def test_curve_may_leave_window(self):
        self.line.update(t="LWPOLYLINE",n=[0,0,1],bulges=[30])
        self.check("INSUFFICIENT_EVIDENCE")
        self.line["bulges"]=["NaN"]
        self.reject("coordinates")

    def test_competing_row(self):
        other={k:self.add(self.obj(ref)["value"]) for k,ref in self.row.items()}
        self.obj(other["material"])["value"]="BV-3x2.5-PC20-FC"
        self.book["rows"].append(other)
        self.check("AMBIGUOUS")
        self.book["rows"].reverse()
        self.check("AMBIGUOUS")

    def test_unbound_negative_context(self):
        self.book["context"].append(dict(topic="extra",refs=[self.add("本段不得采用CC敷设")]))
        self.check("INSUFFICIENT_EVIDENCE")

    def test_equivalent_address_does_not_hide_conflict(self):
        ref=self.rule["source"]
        self.rules.append(dict(self.rule,source=[ref[0],"00"+ref[1].lower()]))
        self.reject("duplicate clause")

    def test_different_scope_same_sheet(self):
        self.overrides["bad"]=lambda d:d["rules"][0]["identity"].update(owner="3")
        self.reject("clause scope")

    def test_wrong_repeated_owner(self):
        self.obj(self.rule["source"])["owner"]="30"
        self.reject("owner")

    def test_unresolved_lamp_contact(self):
        self.survey["geometry_definitions"]["symbol"]["members"][0].update(hidden=True)
        self.reject("endpoint")

    def test_unsupported_path_interior(self):
        self.line["v"].insert(1,[10,2,0])
        self.reject("path")

    def test_mixed_layer_mismatched_source(self):
        self.line.update(sheet="other")
        self.reject("native context")

    def test_laying_and_clearance_are_different(self):
        out=self.with_slab()
        self.assertTrue(out["along_slab_candidate"])
        self.assertIsNone(out["grants"]["budget"])

    def test_slab_projection_cannot_grant_clearance(self):
        out=self.with_slab(mode="projection")
        self.assertFalse(out["along_slab_candidate"])
        self.assertEqual(out["slab"]["mode"],"projection")

    def test_slab_explicit_hold(self):
        out=self.with_slab(holds=["laying_unconfirmed"])
        self.assertFalse(out["along_slab_candidate"])

    def test_slab_outside_registration(self):
        out=self.with_slab(outside=True)
        self.assertIn("outside_registration",out["slab"]["issues"])
        self.assertFalse(out["along_slab_candidate"])

    def with_slab(self,**options):
        self.prepare_slab(**options)
        return self.check()

    def prepare_slab(self,outside=False,**options):
        import test_slab_transition
        s=test_slab_transition.Transition()
        s.setUp()
        self.addCleanup(s.doCleanups)
        s.root=self.root
        s.sd.update(s.write("s.dwg","structure"))
        s.ed=self.dwg
        s.window=self.survey["window"]
        s.scope.update(building=self.drawing["building"],revision=self.drawing["revision"],identity={k:self.ident[k] for k in s.scope["identity"]},dwelling="east")
        self.scope["dwelling"]="east"
        s.ident=self.ident
        s.survey=self.survey
        s.geo=self.line
        s.drawing=self.drawing
        s.case.update(identity=self.ident,ledger_complete=False,**options)
        if outside:
            s.domain=[[1,-10],[10,-10],[10,10],[1,10]]
            s.set_controls()
        path,pin,_=s.inputs()
        self.slab=dict(path=str(path),sha256=pin)

    def test_separator_not_a_list(self):
        self.mixture()
        self.line["xd"]["linst"][0]["v"]="CC,,//WC"
        self.rule["span"][1]="1/2"
        self.rules.append(self.clause("本段采用WC敷设","1/2"))
        self.check("INSUFFICIENT_EVIDENCE")

    def test_nonpositive_pipe(self):
        self.spec["value"]="BV-3x2.5-PC0-CC"
        self.member["material"]=self.rule["material"]="BV-3x2.5-PC0"
        self.line["xd"]["ldm"][0]["v"]="0"
        self.reject("material")

    def test_extra_line_bulge(self):
        self.line.update(bulges=[1])
        self.reject("LINE geometry")

    def test_opposing_note_removed_from_mapping(self):
        self.add("本段不得采用CC敷设")
        self.assertIn("unmapped_laying_text",self.check("INSUFFICIENT_EVIDENCE")["missing"])

    def test_unknown_method_conflict(self):
        self.line["xd"]["linenum"].append(dict(v="X",code=1001))
        self.check("INSUFFICIENT_EVIDENCE")

    def test_annotation_not_device(self):
        self.panel["at"][0]["k"]="备注"
        self.reject("panel")

    def test_default_does_not_displace_local(self):
        self.rules.append(self.clause("未注明时采用WC敷设"))
        self.check("AMBIGUOUS")

    def test_missing_applicability_witness(self):
        self.overrides["bad"]=lambda d:d["member"]["assignments"].clear()
        self.reject("assignment")

    def test_different_transition_witness(self):
        self.overrides["bad"]=lambda d:d["rules"][0].update(span=["0","1/2"])
        self.reject("assignment")

    def test_controlled_rest_reference(self):
        self.rule["span"][1]="1/3"
        other=self.clause("其余同","1/3")
        other.update(via=self.rule["source"])
        self.rules.append(other)
        self.check()

    def historical(self, change):
        from dwelling_inventory import wire_fields
        if not hasattr(self,"history"):
            self.mixture()
            self.rule["span"][1]="1/2"
            self.rules.append(self.clause("本段采用WC敷设","1/2"))
        args=self.inputs()
        pin=json.loads(args[0].read_bytes())["manifest"]["sha256"]
        origin={k:v for k,v in self.sheet.items() if k not in ("dwg","texts")}
        origin.update(configuration=self.row["configuration"][1],owner="2")
        tokens=[]
        for method in ["CC","WC"]:
            raw=self.spec["value"]
            a=raw.index(method)
            tokens.append(dict(value=method,token=method,raw=raw,wcs=[1,2,0],span=[a,a+2],
                         native_path=["objects",self.spec["h"],"text"],capture_sha256=pin,
                         scope="system_row_design",unit=None,
                         source=dict(origin,handle=self.spec["h"]),row=dict(origin,handle=self.row["circuit"][1])))
        change(tokens)
        row=dict(identity=self.ident,capture_sha256=pin,native_material=wire_fields(self.line),system_fields=dict(methods=tokens),
                 full_body=True,geometry_competition=dict(gaps=[],overlaps=[]),reasons=[],classification="test",
                 region_classes=[],system_applicability=None)
        self.history=self.put("history",dict(inputs=dict(manifest=pin),rows=[row],
                         scope=dict(floor="3",dwelling="type-I",building="west")))

    def test_all_history_tokens(self):
        self.historical(lambda a:None)
        self.check()
        for change in (lambda t:t[1].update(raw="a"), lambda t:t[1].update(span=[0,2]), lambda t:t[0]["source"].update(owner="3"),
                       lambda t:t[1]["source"].update(snapshot="a"*64),
                       lambda t:t[0]["source"].update(parent_path=["A"])):
            self.historical(change)
            self.reject("system source")

    def purpose_input(self, frame="40", alias="DD", **options):
        self.line["hidden"]=False
        for i,a in enumerate(self.survey["frame"]["att"]):
            a["h"]=format(0x60+i,"X")
        for d in self.survey["device_instances"]:
            d.setdefault("at",[])
        self.inputs()
        source=lambda f:dict(path=f,sha256=hashlib.sha256((self.root/f).read_bytes()).hexdigest())
        record=dict(h=alias,text="different note",sheet="notes",frame=frame,revision="B")
        record.update(options)
        obs=dict(drawing=self.drawing,frame="10",sheets=dict(notes=frame),
                 texts=[record],legend=[],symbols={},topics={},survey_sha256=source("survey")["sha256"])
        self.purpose=self.put("purpose",dict(version=1,drawing=self.drawing,meanings=[],zones=[],rules=[],
                  manifest=source("base-project"),observations=self.put("obs",obs),sources=dict(model=self.dwg)))

    def test_same_db_different_purpose_text(self):
        self.purpose_input(alias=self.rule["source"][1])
        self.reject("purpose text")

    def test_same_sheet_different_purpose_frame(self):
        self.purpose_input(frame="4A")
        self.reject("purpose frame")

    def test_no_purpose_support_from_unresolved(self):
        self.purpose_input()
        self.check("INSUFFICIENT_EVIDENCE")

    def test_jump_to_previous_member_held(self):
        self.line["v"][0]=[1,0,0]
        self.book["member"]=None
        self.survey["all_wire_edges"].append(dict(self.line,h="A9",v=[[0,0,0],[1,0,0]]))
        out=self.check("INSUFFICIENT_EVIDENCE")
        self.assertEqual(out["endpoint_coincidences"][0]["handle"],"A9")
        self.assertIsNone(out["grants"]["connection"])

    def test_invisible_native(self):
        for d in [self.line,*self.survey["device_instances"]]:
            d.update(invisible=True)
            self.reject("invisible")
            del d["invisible"]

    def test_incompatible_flags(self):
        for flags in [-2,16]:
            self.panel["at"][0].update(flags=flags)
            self.reject("panel")

    def test_contradictory_closed_path(self):
        self.line.update(t="LWPOLYLINE",n=[0,0,1],closed=False,bulges=[0],flags=1)
        self.reject("path")

    def test_attr_scope_mismatch(self):
        self.panel["at"][0].update(floor="B1",dwelling="garage")
        self.reject("native scope")

    def test_undisclosed_local_exception(self):
        self.book["context"].append(dict(topic="extra",refs=[self.add(" 本段不得采用CC敷设 ")]))
        self.check("INSUFFICIENT_EVIDENCE")

    def test_related_projection_identity(self):
        for updates in (dict(owner="30"),dict(parent_path=["30"]),dict(space="PaperSpace")):
            self.purpose_input(alias=self.rule["source"][1],text=self.rule["quote"],**updates)
            self.reject("purpose text")

    def test_related_projection_path(self):
        for key in ("source_path","target_path"):
            self.purpose_input(registration={key:[self.rule["source"][1]]})
            self.reject("purpose path")

    def test_registration_text_role(self):
        for h in ("00a","001"):
            self.obj(self.rule["source"])["h"]=h
            self.rule["source"][1]=h
            with self.assertRaisesRegex(ValueError,"registration role"):
                self.with_slab()

    def joint(self, alias="DD", **options):
        self.purpose_input(alias=alias,**options)
        self.prepare_slab()
        cat=json.loads((self.root/"purpose").read_bytes())
        cat["manifest"]=json.loads((self.root/"request").read_bytes())["manifest"]
        obs=json.loads((self.root/"obs").read_bytes())
        obs["survey_sha256"]=json.loads((self.root/"project").read_bytes())["sources"]["survey"]["sha256"]
        cat["observations"]=self.put("obs",obs)
        self.purpose=self.put("purpose",cat)

    def test_optional_text_as_registration_insert(self):
        self.joint("00a")
        self.reject("registration role")

    def test_optional_text_as_registration_point(self):
        self.joint("001")
        self.reject("registration role")

    def test_optional_tag_as_registration_point(self):
        self.joint(source_frame_tags={"003":"sheet"})
        self.reject("registration role")

    def test_optional_cross_database_alias(self):
        self.joint("0b")
        self.assertIn("purpose_unconfirmed",self.check("INSUFFICIENT_EVIDENCE")["missing"])

    def unscoped(self, note, *, topic="extra", reverse=False, linked=True):
        address = self.add(note)
        if linked:
            self.book["context"].append(dict(topic=topic, refs=[address]))
        if reverse:
            self.sheet["texts"].reverse()
            self.book["context"].reverse()
        self.prepare_slab()
        out = self.check("INSUFFICIENT_EVIDENCE")
        self.assertIn("unmapped_laying_text", out["missing"])
        self.assertFalse(out["along_slab_candidate"])
        self.assertEqual(out["intervals"], [])
        self.assertEqual(out["circuit_state"], "unconfirmed")

    def test_unmapped_prohibitions_and_replacements(self):
        for note in ("禁止CC", "严禁CC", "禁用CC", "不得使用CC", "不允许使用CC",
                     "禁用CC，改为WC", "仅限WC"):
            with self.subTest(note=note):
                t = Laying()
                t.setUp()
                try:
                    t.unscoped("P3/L1 照明 本段" + note)
                finally:
                    t.doCleanups()

    def test_note_forms_and_order(self):
        for note in ("CC: 本 段 严，禁", "w.c. ONLY", "改\n敷（顶板除外）", "仅 限\nＷＣ",
                     "p3/l1: NOT allowed to use c-c!", "本路，C\u200bC → W C",
                     "本段非顶板走向", "NO ceiling run", "P3/L1: use wall instead",
                     "不\u3000允\u3000许穿顶板", "局部例外，见大样", "参照节点表",
                     "该段改走墙内", "ＷＣ代替ＣＣ", "另见变更单", "其余同图二",
                     "除特别标明者外", "管线由墙内暗埋", "不再执行原做法", "此处不用上板"):
            with self.subTest(note=note):
                t = Laying()
                t.setUp()
                try:
                    t.unscoped(note, reverse=True)
                finally:
                    t.doCleanups()

    def test_unreferenced_note_still_held(self):
        self.unscoped("本段改用 WC", linked=False)

    def test_topic_cannot_exclude_a_prohibition(self):
        self.unscoped("P3/L1 照明段只能走墙", topic="仅消防系统")

    def test_unverified_foreign_scope_still_held(self):
        self.unscoped("仅消防报警系统采用金属管敷设", topic="其他专业")

    def test_unknown_legend_cannot_mask_restriction(self):
        self.legend.append([self.add("XY"), self.add("在禁止区内敷设")])
        self.prepare_slab()
        out = self.check("INSUFFICIENT_EVIDENCE")
        self.assertIn("unmapped_laying_text", out["missing"])
        self.assertFalse(out["along_slab_candidate"])

    def test_neutral_text_and_bound_legends(self):
        self.book["context"].append(dict(topic="索引", refs=[
            self.add("图纸比例 1:100"), self.add("餐厅"), self.add("Office access"),
            self.add("绘图日期 2025.04"), self.add("图纸名称：四层电气平面图")]))
        self.legend.append([self.add("CT"), self.add("在桥架内敷设")])
        self.prepare_slab()
        self.assertTrue(self.check()["along_slab_candidate"])

    def test_scoped_denial_not_reclassified_as_unmapped(self):
        self.obj(self.rule["source"])["value"] = self.rule["quote"] = "本段不得采用CC敷设"
        self.prepare_slab()
        out = self.check("NOT_APPLICABLE")
        self.assertNotIn("unmapped_laying_text", out["missing"])
        self.assertFalse(out["along_slab_candidate"])

    def test_unmapped_holds_partial(self):
        self.rule["span"][1] = "1/2"
        self.unscoped("下半段只许吊顶内明配")

    def test_note_held_by_cli(self):
        self.add("本处不准沿板")
        self.prepare_slab()
        path, pin, ident = self.inputs()
        self.put("id", ident)
        cmd = [sys.executable, "-B", str(ROOT/"laying_applicability.py"), "--catalog", str(path),
               "--sha256", pin, "--identity", str(self.root/"id"), "--output", str(self.root/"result")]
        subprocess.run(cmd, check=True, capture_output=True)
        out = json.loads((self.root/"result").read_bytes())
        self.assertEqual(out["status"], "INSUFFICIENT_EVIDENCE")
        self.assertIn("unmapped_laying_text", out["missing"])
        self.assertFalse(out["along_slab_candidate"])
        self.assertTrue(all(v is None for v in out["grants"].values()))

    def test_unresolved_route_and_detail(self):
        for note in ("沿墙走管", "见大样", "余同", "非沿顶走线", "布管见大样", "按节点表",
                     "走吊顶", "依原详图", "取消原做法", "非板内", "不经顶板", "改经墙身",
                     "F.C./W.C.", "禁\n止走顶", "按变更单", "上翻，走线槽", "墙中穿管"):
            with self.subTest(note=note):
                t = Laying()
                t.setUp()
                try:
                    t.unscoped("P3/L1 照明 " + note)
                finally:
                    t.doCleanups()

    def test_unqualified_directions_without_subject(self):
        for note in ("沿墙走管", "见大样", "余同", "非沿顶走线", "管路调整，按节点表",
                     "避开梁侧", "走墙", "布管有变", "改经墙身", "转走吊顶"):
            with self.subTest(note=note):
                t = Laying()
                t.setUp()
                try:
                    t.unscoped(note, linked=False)
                finally:
                    t.doCleanups()

    def test_neutral_titles_and_separate_purpose(self):
        for title in ("应急照明平面图", "门禁机房", "换热站", "电气设计有限公司", "DRAWING NO. 10"):
            self.add(title)
        self.book["rows"].append({k:self.add(v) for k,v in dict(configuration="X", circuit="L9",
                                  purpose="应急照明", material="BV-3x2.5-PC20-WC").items()})
        self.prepare_slab()
        self.assertTrue(self.check()["along_slab_candidate"])

    def test_neutral_title_cannot_hide_a_qualifier(self):
        self.unscoped("应急照明平面图：门禁机房，管路改走墙")

    def test_slab_restrictions_without_full_outgoing_label(self):
        for value in ("楼板禁埋管线", "P3/L1 禁穿楼板", "禁入楼板", "限走墙体",
                      "墙体内埋管", "P3/L1 取消既有线位", "避让结构梁", "门禁机房禁入"):
            with self.subTest(value=value):
                t = Laying()
                t.setUp()
                try:
                    t.unscoped(value)
                finally:
                    t.doCleanups()

    def test_ordinary_headings(self):
        for title in ("除湿机房", "设计意见栏", "配电箱接线详图"):
            self.add(title)
        self.prepare_slab()
        self.assertTrue(self.check()["along_slab_candidate"])
