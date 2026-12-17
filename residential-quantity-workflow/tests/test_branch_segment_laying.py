"""Synthetic, source-pinned public queries. No project handles or frozen records."""
import json
from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_laying_applicability as old
import test_slab_transition as structural
import branch_segment_laying as segment
from route_intervals import key_of


class Branch(unittest.TestCase):
    def setUp(self):
        self.t = t = old.Laying()
        t.setUp()
        self.addCleanup(t.doCleanups)
        self.ends = t.survey["device_instances"]
        for d, name, h in zip(self.ends, ("light", "light"), ("31","33")):
            d.update(l="fixtures", at=[dict(h=h, owner=d["h"], k="A", v=name)])
        t.sheet["texts"].pop()  # remove the earlier outgoing clause
        t.book.update(member=None, rules=[])
        self.notes, self.exclusions = [], []
        self.vocab = {"device_names":dict(light="ordinary_lamp",button="light_switch",
                                          inlet="socket",box="panel")}
        self.change = lambda request: None

    def note(self, label="本段采用CC敷设", span="平面[0,1]", system="照明"):
        t = self.t
        head = "→".join(d["h"] for d in self.ends)
        quote = f"{system}支路 {t.line['h']} {head} {span} {label}"
        self.notes.append(dict(source=t.add(quote),quote=quote))

    def request(self):
        t = self.t
        path, _, ident = t.inputs()
        def get(ref):
            return json.loads((t.root/ref["path"]).read_bytes())
        book = json.loads(path.read_bytes())
        m = get(book["manifest"])
        m["vocabulary"] = self.vocab
        book["manifest"] = t.put("m",m)
        seal = book["manifest"]["sha256"]
        if "purpose" in book:
            book["purpose"]=t.put("p2",dict(get(book["purpose"]),manifest=book["manifest"]))
        if "slab" in book:
            slab = get(book["slab"])
            slab["manifest"] = book["manifest"]
            slab["atlas"] = t.put("atlas2",dict(get(slab["atlas"]),manifest_sha256=seal))
            slab["case"] = t.put("case2",dict(get(slab["case"]),atlas_sha256=slab["atlas"]["sha256"]))
            book["slab"] = t.put("s2",slab)
        book["evidence"] = t.put("e",dict(get(book["evidence"]),manifest_sha256=seal))
        req = dict(version=1,catalog=t.put("p",book),scope=deepcopy(t.scope),identity=deepcopy(ident),
                   native_sha256=key_of(t.line), ends=[key_of(x) for x in self.ends],
                   notes=self.notes, exclusions=self.exclusions)
        self.change(req)
        return t.root/"segment", t.put("segment",req)["sha256"], ident

    def check(self, status="SUPPORTED_CANDIDATE"):
        out = segment.query(*self.request())
        self.assertEqual(out["status"], status, out["holds"])
        self.assertIsNone(out["complete_budget"])
        self.assertIsNone(out["construction"])
        self.assertTrue(out["grants"] and all(v is None for v in out["grants"].values()))
        return out

    def reject(self, why):
        args = self.request()
        with self.assertRaisesRegex(ValueError,why):
            segment.query(*args)

    def test_device_pair_without_panel(self):
        self.note()
        r = self.check()
        self.assertEqual(r["kind"],"lamp_pair")
        self.assertIsNone(r["circuit"])
        self.assertIsNone(r["count"])
        self.assertEqual(D(r["horizontal_mm"]),8)

    def test_system_only(self):
        self.check("INSUFFICIENT_EVIDENCE")

    def test_other_device(self):
        self.ends[0]["at"][0]["v"]="inlet"
        self.note(system="设备")
        self.assertEqual(self.check()["kind"],"other_pair")

    def test_no_count(self):
        del self.t.line["xd"]["lnoar"]
        self.note()
        self.assertEqual(D(self.check()["horizontal_mm"]),8)

    def test_no_diameter(self):
        del self.t.line["xd"]["ldm"]
        self.note()
        self.assertIsNone(self.check()["conduit"])

    def test_only_dependent_rule_held(self):
        del self.t.line["xd"]["ldm"]
        self.note("限PC20管本段采用CC敷设","平面[0,1/2]")
        self.note(span="平面[1/2,1]")
        self.check("PARTIAL_CANDIDATE")

    def test_pipe_match(self):
        self.note("限PC20管本段采用CC敷设")
        self.check()

    def test_pipe_missing(self):
        self.t.line["xd"]["ldm"].clear()
        self.note("限PC20管本段采用CC敷设")
        self.check("INSUFFICIENT_EVIDENCE")

    def test_native_floor_is_not_overwritten(self):
        self.t.line["xd"]["linst"][0]["v"]="FC"
        self.note()
        self.check("AMBIGUOUS")

    def test_schedule_unlocated(self):
        self.t.line["xd"]["linst"][0]["v"]="FC"
        self.check("INSUFFICIENT_EVIDENCE")

    def test_exclusion(self):
        self.note("本段不得采用CC敷设")
        self.check("NOT_APPLICABLE")

    def test_prohibition(self):
        self.note()
        self.note("本段不得采用CC敷设")
        self.check("AMBIGUOUS")

    def test_multiple_intervals(self):
        self.t.mixture()
        self.note(span="平面[0,1/2]")
        self.note("本段采用WC敷设","平面[1/2,1]")
        self.assertEqual(len(self.check()["intervals"]),2)

    def test_local_only(self):
        self.note(span="平面[0,1/2]")
        self.check("PARTIAL_CANDIDATE")

    def switch(self):
        self.t.mixture()
        self.ends[1]["at"][0]["v"]="button"
        self.note()

    def test_switch_no_turn(self):
        self.switch()
        self.check("PARTIAL_CANDIDATE")

    def test_switch_with_local_transition(self):
        self.switch()
        self.note("本段采用WC敷设","引下@32")
        r=self.check()
        self.assertEqual(r["kind"],"lamp_switch")
        self.assertIsNone(r["drop_mm"])

    def test_wrong_switch_end(self):
        self.switch()
        self.note("本段采用WC敷设","引下@30")
        self.reject("switch")

    def test_extra_negative(self):
        self.note()
        p = self.t.add("text")
        for note in ("严禁CC","改为WC","不允许使用CC","本段仅限 WC","P3/L1 禁用cc", "消防禁止CC"):
            with self.subTest(note):
                self.t.obj(p)["value"] = note
                self.check("INSUFFICIENT_EVIDENCE")

    def test_proven_other_system(self):
        self.note()
        t=self.t
        self.exclusions.append(dict(source=t.add("仅适用于火灾报警系统：本段禁止CC"),
                                    heading=t.add("火灾报警系统专用说明")))
        self.check()

    def test_fake_exclusion(self):
        self.note()
        self.exclusions.append(dict(source=self.t.add("本段禁止CC"),
                                    heading=self.t.add("火灾报警系统专用说明")))
        self.reject("exclusion")

    def test_wrong_scope(self):
        self.note()
        self.change=lambda r:r["scope"].update(floor="7")
        self.reject("scope")

    def test_swapped_devices(self):
        self.note()
        self.change=lambda r:r["ends"].reverse()
        self.reject("endpoint")

    def test_device_substitution(self):
        self.note()
        self.ends[1]["h"]=self.ends[1]["at"][0]["owner"]="44"
        self.reject("instruction")

    def test_foreign_handle(self):
        self.note()
        self.t.sheet.update(dwg=self.t.put("n.dwg",b"foreign"))
        self.t.sheet["snapshot"]=self.t.sheet["dwg"]["sha256"]
        self.t.sheet["texts"][0]["h"]="00af"
        self.t.legend[0][0][1]="00af"
        self.t.sheet["texts"].pop()
        self.notes.clear()
        self.mapped()
        self.check()

    def test_same_db_collision(self):
        self.note()
        ref=self.notes[0]["source"]
        self.t.obj(ref)["h"]="00af"
        ref[1]="00af"
        self.reject("identity")

    def test_forged_quote(self):
        self.note()
        self.t.obj(self.notes[0]["source"])["value"]="本段禁止CC"
        self.reject("quote")

    def test_reversed(self):
        self.t.line["v"].reverse()
        self.ends.reverse()
        self.note()
        self.assertEqual(D(self.check()["horizontal_mm"]),8)

    def test_polyline(self):
        self.t.line.update(t="LWPOLYLINE",n=[0,0,1],v=[[0,0,0],[4,3,0],[8,0,0]],bulges=[0,0,0])
        self.note(span="平面[0,2]")
        self.assertEqual(D(self.check()["horizontal_mm"]),10)

    def test_arc(self):
        self.t.line.update(t="LWPOLYLINE",n=[0,0,1],bulges=[1,0])
        self.note()
        self.assertTrue(D(self.check("INSUFFICIENT_EVIDENCE")["horizontal_mm"])>12)

    def test_panel_only(self):
        self.ends[0]["at"][0]["v"]="box"
        self.note()
        self.assertEqual(self.check("INSUFFICIENT_EVIDENCE")["kind"],"panel_endpoint")

    def test_unknown_authority(self):
        self.change=lambda r:r.update(approved=True)
        self.reject("request")

    def test_cli(self):
        self.note()
        p,pin,i=self.request()
        self.t.put("i",i)
        root=self.t.root
        subprocess.run([sys.executable,"-B",segment.__file__,"--catalog",str(p),"--sha256",pin,
                        "--identity",str(root/"i"),"--output",str(root/"o")],check=True)
        self.assertEqual(json.loads((root/"o").read_bytes()),segment.query(p,pin,i))

    def slab(self, z=250, **kw):
        t=self.t
        t.survey["window"]=[-4000,-5000,9000,5000]
        self.ends[1]["p"]=t.line["v"][1]=[5000,0,0]
        self.note()
        t.prepare_slab(**kw)
        instance=next(f.__self__ for f,_,_ in t._cleanups if isinstance(getattr(f,"__self__",None), structural.Transition))
        instance.case.update(ledger_complete=True)
        instance.atlas["zones"][1].update(thickness_mm=150)
        instance.atlas["zones"][1]["tops"][0]["value"]=str(3000-z)
        return instance

    def test_elevations(self):
        s=self.slab()
        for z in (0,50,250,350,-350):
            with self.subTest(z):
                s.atlas["zones"][1]["tops"][0]["value"]=str(3000-z)
                _,self.t.slab["sha256"],_=s.inputs()
                r=self.check()
                self.assertEqual(D(r["slab"]["cumulative_mm"]),abs(z))
                self.assertEqual(D(r["reviewable_rise_mm"]),abs(z))

    def test_return(self):
        s=self.slab()
        s.island(-350)
        _,self.t.slab["sha256"],_=s.inputs()
        self.assertEqual(D(self.check()["reviewable_rise_mm"]),700)

    def test_support_endpoint(self):
        s=self.slab()
        s.atlas["zones"].append(structural.beam(-5,5))
        _,self.t.slab["sha256"],_=s.inputs()
        r=self.check()
        self.assertIsNone(r["reviewable_rise_mm"])
        self.assertIn("support_endpoint",r["slab"]["issues"])

    def test_already_counted(self):
        s=self.slab()
        s.component()
        _,self.t.slab["sha256"],_=s.inputs()
        self.assertEqual(D(self.check()["reviewable_rise_mm"]),0)

    def test_missing_ledger(self):
        s=self.slab()
        s.case.update(ledger_complete=False)
        _,self.t.slab["sha256"],_=s.inputs()
        self.assertIsNone(self.check()["reviewable_rise_mm"])

    def mapped(self,wrong=False):
        t=self.t
        quote="本段采用CC敷设"
        ref=t.add(quote)
        self.notes.append(dict(source=ref,quote=quote))
        def bind(req):
            sheet={k:v for k,v in t.sheet.items() if k not in ("dwg","texts")}
            record=dict(sheet,**t.obj(ref))
            data={k:req[k] for k in ("scope","identity","native_sha256","ends")}
            data.update(part="平面[0,1]",system="照明",source_sha256=key_of(record),
                        manifest_sha256=json.loads((t.root/"p").read_bytes())["manifest"]["sha256"])
            if wrong:
                data["ends"]=data["ends"][::-1]
            self.notes[0]["mapping"]=t.put("assignment",data)
        self.change=bind

    def test_literal_clause_mapping(self):
        self.mapped()
        self.check()

    def test_mapping_wrong_device(self):
        self.mapped(True)
        self.reject("mapping scope")

    def test_foreign_instruction_no_target(self):
        self.note()
        self.t.sheet.update(dwg=self.t.put("x",b"other"))
        self.t.sheet["snapshot"]=self.t.sheet["dwg"]["sha256"]
        self.reject("foreign instruction")

    def test_material_uncertain_negative(self):
        self.note()
        self.note("限PC20管本段不得采用CC敷设")
        del self.t.line["xd"]["ldm"]
        self.check("INSUFFICIENT_EVIDENCE")

    def test_default_does_not_replace_explicit(self):
        self.note("未注明时采用WC敷设")
        self.check("INSUFFICIENT_EVIDENCE")

    def test_default_unmarked(self):
        self.note("未注明时采用CC敷设")
        del self.t.line["xd"]["linst"]
        self.check()

    def test_duplicate_switch_authority(self):
        self.switch()
        self.note("本段采用WC敷设","引下@32")
        self.notes.append(self.notes[-1])
        self.reject("duplicate instruction")

    def test_unknown_reference(self):
        self.note()
        self.t.add("其余同上")
        self.check("INSUFFICIENT_EVIDENCE")

    def test_mixed_pipe_case_is_not_exemption(self):
        self.note()
        self.note("限PC20管本段不得采用CC敷设")
        for pipe in ("pc","Pc"):
            with self.subTest(pipe):
                self.t.line["xd"]["lmeth"][0]["v"]=pipe
                self.check("INSUFFICIENT_EVIDENCE")

    def test_hidden_tag(self):
        self.note()
        a=self.ends[0]["at"][0]
        for field,value in (("hidden",True),("invisible",True),("flags",1)):
            with self.subTest(field):
                a[field]=value
                self.check("INSUFFICIENT_EVIDENCE")
                del a[field]

    def test_unknown_role_is_not_other_device(self):
        self.note(system="设备")
        for role in (None,True,0,"","unknown","unresolved"):
            with self.subTest(role):
                self.vocab["device_names"]["light"]=role
                self.check("INSUFFICIENT_EVIDENCE")

    def test_panel_tag_alias(self):
        self.note()
        self.ends[0]["att"]=[dict(h="ABF",owner="30",k="箱号",v="P3")]
        self.check("INSUFFICIENT_EVIDENCE")

    def test_retrace_is_not_countable(self):
        self.t.line.update(t="LWPOLYLINE",n=[0,0,1],v=[[x,0,0] for x in (0,8,0,8)],bulges=[0]*4)
        self.note(span="平面[0,3]")
        r=self.check("INSUFFICIENT_EVIDENCE")
        self.assertIn("retraced_path",r["holds"])
        self.assertEqual(D(r["horizontal_mm"]),24)

    def test_plan_method_is_not_drop_proof(self):
        self.ends[0]["at"][0]["v"]="button"
        self.note("本段采用WC敷设","引下@30")
        out=self.check("PARTIAL_CANDIDATE")
        self.assertEqual(out["intervals"][-1]["status"],"supported")

    def test_unlocated_floor_remains_in_competition(self):
        self.ends[0]["at"][0]["v"]="button"
        self.t.line["xd"]["linst"][0]["v"]="FC"
        self.note("本段采用WC敷设","引下@30")
        self.note()
        out=self.check("AMBIGUOUS")
        self.assertEqual(out["intervals"][-1]["status"],"supported")

    def test_unmapped_method(self):
        self.t.line["xd"]["linst"][0]["v"]="CC WC"
        self.note()
        self.check("PARTIAL_CANDIDATE")


    def test_purpose_note_not_ignored(self):
        self.note()
        self.t.purpose_input(text="禁止CC，改为FC")
        self.check("INSUFFICIENT_EVIDENCE")

    def test_neutral_purpose_text(self):
        self.note()
        self.t.purpose_input(text="普通照明")
        self.check()


class Component(unittest.TestCase):
    def test_existing_events_block_alternative_sum(self):
        from branch_components import subtotal_holds
        for kind in ("device_drop","other","included","native_slope"):
            self.assertIn("existing_vertical",subtotal_holds(dict(holds=[],components=[dict(kind=kind)])))

    def test_obstruction_not_lost(self):
        from branch_components import subtotal_holds
        self.assertIn("obstruction",subtotal_holds(dict(holds=["obstruction"],components=[])))

    def test_risk_is_not_a_known_detour(self):
        from branch_components import subtotal_holds
        self.assertEqual([],subtotal_holds(dict(holds=[],components=[],risks=["rebar"])))

    def test_legend_source_not_interchangeable(self):
        from branch_components import levels
        text=dict(path=["row",7,"text"],sha256="s",expected="底边距地900mm安装")
        addr=dict(text,path=["row",7,"h"],expected="A")
        f=dict(mount=dict(role="mount_height",reference="panel_bottom",scope="west",
                          evidence=[text,addr],unit="mm"),side=dict(value="west"),
               turn=dict(value=dict(count=1,direction="ceiling_to_switch"),scope="D"),
               finish=dict(scope="west",datum="z"),top=dict(datum="z"))
        v=dict(inputs={k:k for k in f},entry_basis="bottom_proxy",datum="z",
               slab_top_m="9.800",local_finish_m="6.800",entry_m="7.700")
        row=dict(vertical_alternatives=[v,v])
        src=dict(facts=f,device=dict(handle="D"))
        _,t,b,h,_=levels(row,src,[text,addr])
        self.assertEqual(t-b-h,2100)
        with self.assertRaisesRegex(ValueError,"installation source"):
            levels(row,src,[text,dict(addr,expected="B")])

    def test_non_wall_geometry(self):
        from branch_components import wall_point
        reg=dict(matrix=[],source_path=["1"],target_path=[],holdout_max_mm=0)
        overlay=dict(registration=dict(architecture=reg),architecture={"F":["pipe",[[0,0],[9,0]]]})
        spatial=dict(bound_transforms=dict(architecture=reg),electric_snapshot="s")
        sv=dict(root_insert=dict(h="1",p=[0,0,0]),snapshot="s")
        with self.assertRaisesRegex(ValueError,"wall evidence"):
            wall_point(dict(p=[2,0,0]),sv,overlay,"F",spatial)
