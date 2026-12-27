import unittest
import tempfile
import sys
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_power_components import example, run
from dwelling_events import ledger
from dwelling_pipeline import render, bundle, tables, spatial, restore, to_csv


class Delivery(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.out = Path(d.name)
        self.a = example()
        r = run(self.a)
        self.info = dict(request=self.a,graph=r["observation"],holds=[],traces={},witnesses={})
        self.result = ledger(self.a,r,[])
        self.body = tables(self.info,self.result,[])
        self.cfg = dict(quantity=dict(slab_m="12",finish_m="12.10",upper_m="15",level_source="e"*64))

    def test_two_possible_links_do_not_select_the_last(self):
        view = self.a["schedule"]["inventory"]["views"][0]
        cards = self.a["schedule"]["inventory"]["cards"]
        cards[1]["aliases"] = [dict(view="power",h="C"),dict(view="power",h="D")]
        self.assertNotIn('<tr data-edge="D"><td>C</td>',render(self.body,self.info))

    def test_standalone(self):
        html = render(self.body,self.info)
        self.assertIn("<svg",html)
        self.assertIn('data-edge="10"',html)
        self.assertNotIn("https://",html)
        self.assertIn("WL8",html)

    def test_escape(self):
        self.body["title"] = '<script>alert("a")</script>'
        self.assertNotIn(self.body["title"],render(self.body,self.info))

    def test_unapproved(self):
        survey = tables(self.info,None,[])
        self.assertEqual(survey["totals"],{})
        self.assertEqual(survey["materials"],[])
        self.assertTrue(all(x["quantity"] is None for x in survey["devices"]))

    def test_spatial_origin(self):
        z = spatial(self.info,self.result,self.cfg)
        self.assertIsNone(z["construction"])
        self.assertEqual(z["views"][0]["frame"],"A")
        self.assertIsNone(z["events"][0]["port"])
        restore(self.info,self.result,self.cfg,z)

    def test_foreign_source(self):
        z = spatial(self.info,self.result,self.cfg)
        self.a["scope"]["snapshot"]="9"*64
        with self.assertRaises(ValueError):
            restore(self.info,self.result,self.cfg,z)

    def test_changed_event(self):
        z = spatial(self.info,self.result,self.cfg)
        z["events"][0]["design"]["m"]="7"
        with self.assertRaises(ValueError):
            restore(self.info,self.result,self.cfg,z)

    def test_changed_height(self):
        z = spatial(self.info,self.result,self.cfg)
        self.cfg["quantity"]["finish_m"]="12.25"
        with self.assertRaises(ValueError):
            restore(self.info,self.result,self.cfg,z)

    def test_no_excel_formula_in_csv(self):
        to_csv(self.out/"v.csv",[{"room":" =2+1"}],["room"])
        self.assertIn("' =2+1",(self.out/"v.csv").read_text("utf-8-sig"))

    def test_full_set(self):
        bundle(self.out,self.body,self.info)
        self.assertTrue((self.out/"核图计算书.html").exists())
        self.assertEqual(len(list(self.out.glob("*.csv"))),4)
        with self.assertRaises(FileExistsError):
            bundle(self.out,self.body,self.info)

    def test_dd_host_and_endpoint_different_references(self):
        from test_power_components import socket
        q=socket()
        r=run(q)
        body=tables(dict(self.info,request=q,graph=r["observation"]),None,[])
        d={z["id"]:z for z in body["devices"]}
        self.assertEqual(d["C"]["category"],"弱电箱内五孔电源")
        self.assertIsNone(d["C"]["height"])
        self.assertIsNone(d["C"]["quantity"])
        self.assertIn("0.5",d["AB"]["height"])

    def test_two_altered_spatial_projections_are_not_evidence(self):
        record=spatial(self.info,self.result,self.cfg)
        self.result["space"][0]["design"]["m"]=record["events"][0]["design"]["m"]="7"
        with self.assertRaises(ValueError):
            restore(self.info,self.result,self.cfg,record)

    def test_display_no_previous_selection_for_unlocated_object(self):
        h=render(self.body,self.info)
        self.assertIn("resetView()",h)
        self.assertIn("if(!target){resetView()",h)

    def test_missing_axis_is_not_a_model(self):
        x=spatial(self.info,self.result,self.cfg)
        self.assertIsNone(x["physical_axis"])
        self.assertIsNone(x["actual_service_ports"])
        self.assertEqual(x["readiness"]["实体管轴"],"缺证")

    def test_coordinated_floor_record_edit(self):
        from test_power_components import socket
        q=socket()
        info=dict(self.info,request=q)
        r=ledger(q,run(q),[])
        datum=q["feeds"][0]["arm"]["datum"]
        cfg=dict(quantity=dict(slab_m="2.9",finish_m="3",upper_m="6",level_source=datum["evidence"]))
        z=spatial(info,r,cfg)
        restore(info,r,cfg,z)
        for key,bad in (("slab_m","1"),("finish_m","3.5"),("level_source","f"*64)):
            with self.subTest(key=key),self.assertRaises(ValueError):
                other=dict(quantity=dict(cfg["quantity"],**{key:bad}))
                restore(info,r,other,dict(z,ordinary_floor=other["quantity"]))
