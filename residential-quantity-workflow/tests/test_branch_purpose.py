"""Independent synthetic bounds for the read-only purpose entry."""
import hashlib
import json
import math
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from branch_purpose import query
from route_intervals import key_of


def pin(path, data):
    raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
    path.write_bytes(raw)
    return dict(path=path.name, sha256=hashlib.sha256(raw).hexdigest())


def attr(owner, tag, value, flags=0):
    return dict(h=owner + tag, owner=owner, k=tag, v=value, flags=flags)


def reference(h, text, sheet="notes"):
    return dict(h=h, text=text, sheet=sheet, frame=sheet + "Frame", revision="b")


class BranchPurpose(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dwg = pin(self.root / "model", b"synthetic drawing")
        self.scope = dict(project_id="Demo", drawing_id="floor", snapshot=self.dwg["sha256"],
                          space="ModelSpace", parent_path=[])
        self.drawing = dict(self.scope, building="west", revision="b", unit="mm",
                            frame_tags={k:k for k in ("drawing_id", "building", "revision", "unit")})
        frame = dict(h="frame", att=[attr("frame", k, self.drawing[k]) for k in self.drawing["frame_tags"]])
        self.edge = dict(h="path", owner="space", t="LINE", hidden=False, l="power",
                         v=[[0, 0, 0], [10, 0, 0]])
        self.ident = dict(self.scope, handle="path", owner="space")
        self.defs, self.devices = {}, []
        self.native = dict(self.scope, version=1, frame=frame, all_wire_edges=[self.edge],
                           device_instances=self.devices, geometry_definitions=self.defs)
        self.legends, self.symbols, self.members = [], {}, []
        self.room = reference("Z", "studio", "plan")
        self.note = reference("article", "Each wall switch controls a luminaire")
        self.obs = dict(drawing=deepcopy(self.drawing), frame="frame",
                        sheets={s:s+"Frame" for s in ("notes", "plan", "legend")},
                        texts=[self.room, self.note], legend=self.legends, symbols=self.symbols)
        self.index_topics(area=self.room, control=self.note)
        self.zone = dict(name="test area", use="studio", label=deepcopy(self.room), members=self.members)
        self.rule = dict(roles=["switch", "lamp"], use="studio", purpose="lighting_control",
                         basis={"control":deepcopy(self.note)})
        self.catalog = dict(version=1, drawing=self.drawing, meanings=[], zones=[self.zone],
                            rules=[self.rule], sources={"acquisition":self.dwg})
        self.make_device("d1", 0, "switch", "X")
        self.make_device("d2", 10, "lamp", "Y")

    def index_topics(self, **refs):
        for topic, ref in refs.items():
            self.obs.setdefault("topics", {})[key_of(ref)] = dict(topic=topic, uses=["studio"])

    def make_device(self, h, x, role, mark):
        name = h + "block"
        a = attr(h, "model", role, 1)
        attrs = [a, attr(h, "label", mark), attr(h, "default", "wrong role", 1)]
        native = dict(h=h, t="INSERT", owner="space", name=name, btr=name, hidden=False,
                      p=[x,0,0], s=[1,1,1], r=0, norm="0,0,1",
                      at=[{k:v for k,v in t.items() if k!="flags"} for t in attrs])
        member = dict(h=h+"line", t="LINE", owner=name, hidden=False, v=[[0,-1,0],[0,1,0]])
        block = dict(name=name, h=name, base=[0,0,0], members=[member])
        self.devices.append(native)
        self.defs[name] = block
        self.members.append(dict(identity=dict(self.scope, handle=h, owner="space"), native=key_of(native)))
        shape = [["LINE", [0,-1,0,1]]]
        self.symbols[h] = dict(attrs=attrs, definition=key_of(block), shape=shape)
        label = reference(h+"text", "Example " + role, "legend")
        self.legends.append(dict(label=label, insert=h+"icon", shape=shape,
                                 attrs=[attr(h+"icon", "label", mark)]))
        self.catalog["meanings"].append(dict(label=deepcopy(label), role=role, instance=["model",role],
                                             visible=[["label",mark]]))

    def run_case(self):
        survey = pin(self.root / "survey", self.native)
        self.obs["survey_sha256"] = survey["sha256"]
        self.catalog["manifest"] = pin(self.root / "project", dict(version=1, drawing=self.drawing,
                                                                  sources=dict(dwg=self.dwg,survey=survey)))
        self.catalog["observations"] = pin(self.root / "extract", self.obs)
        path = self.root / "catalog"
        return query(path, pin(path, self.catalog)["sha256"], self.ident)

    def unresolved(self):
        result = self.run_case()
        self.assertEqual(result["status"], "INSUFFICIENT_EVIDENCE")
        self.assertFalse(result["candidates"])
        self.assertTrue(result["missing"])

    def test_control_source_and_boundary(self):
        result = self.run_case()
        self.assertEqual(result["status"], "SUPPORTED_CANDIDATE")
        self.assertEqual(result["candidates"][0]["basis"]["control"], self.note)
        self.assertEqual(result["candidates"][0]["purpose"], "lighting_control")
        device = result["ends"]["start"][0]
        self.assertEqual(device["path"], ["d1"])
        self.assertEqual(device["attributes"][2]["flags"], 1)
        self.assertEqual(device["matches"][0]["insert"], "d1icon")
        self.assertEqual(result["allowed"], ["purpose_review"])
        self.assertFalse(any(result["grants"].values()))

    def test_reverse_order(self):
        self.edge["v"].reverse()
        self.assertEqual(self.run_case()["ends"]["start"][0]["identity"]["handle"], "d2")
        self.assertEqual(self.run_case()["status"], "SUPPORTED_CANDIDATE")

    def test_other_handles_rigid_transform_and_legend_order(self):
        self.edge.update(h="another", v=[[4,7,0],[4,17,0]])
        self.ident["handle"] = "another"
        for i, dev in enumerate(self.devices):
            dev.update(p=[4,7+i*10,0], r=math.pi/2)
            self.members[i]["native"] = key_of(dev)
        self.legends.reverse()
        self.assertEqual(self.run_case()["candidates"][0]["purpose"], "lighting_control")

    def test_competing(self):
        self.obs["texts"].append(reference("feed", "Distribution to load"))
        self.index_topics(feed=self.obs["texts"][-1])
        self.catalog["rules"].append(dict(self.rule, purpose="supply", basis={"feed":self.obs["texts"][-1]}))
        result = self.run_case()
        self.assertEqual(result["status"], "AMBIGUOUS")
        self.assertEqual({c["purpose"] for c in result["candidates"]}, {"lighting_control","supply"})

    def test_other_use(self):
        note = reference("bell", "Alarm signalling")
        self.obs["texts"].append(note)
        self.index_topics(specific=note)
        self.rule.update(purpose="other", basis={"specific":deepcopy(note)})
        self.assertEqual(self.run_case()["candidates"][0]["basis"]["specific"], note)

    def test_same_shape_different_attributes(self):
        self.assertEqual([v[0]["role"] for v in self.run_case()["ends"].values()], ["switch","lamp"])

    def test_missing_endpoint(self):
        self.edge["v"][1][0] += 1
        self.unresolved()

    def test_no_contacts_layer_only(self):
        self.edge.update(l="lighting", v=[[3,0,0],[5,0,0]])
        self.unresolved()

    def test_competing_contacts(self):
        self.make_device("d3", 0, "switch", "V")
        self.unresolved()

    def test_no_legend(self):
        self.legends.clear()
        self.unresolved()

    def test_duplicate_legend(self):
        self.legends.append(deepcopy(self.legends[0]))
        self.unresolved()

    def test_wrong_design_text(self):
        self.note["text"] = "Not applicable to lighting"
        self.unresolved()

    def test_duplicate_clause(self):
        self.obs["texts"].append(deepcopy(self.note))
        self.unresolved()

    def test_scope_mismatch(self):
        self.rule["use"] = "wet"
        self.unresolved()

    def test_foreign_version(self):
        self.legends[0]["label"]["revision"] = "c"
        self.unresolved()

    def test_foreign_project(self):
        self.obs["drawing"]["project_id"] = "foreign"
        with self.assertRaisesRegex(ValueError, "context"):
            self.run_case()

    def test_identity(self):
        for k, v in (("owner","elsewhere"),("parent_path",["fake"]),("handle","other"),
                     ("drawing_id","other"),("snapshot","unknown"),("project_id","unrelated")):
            with self.subTest(k=k), self.assertRaisesRegex(ValueError, "identity"):
                self.ident = dict(self.scope, handle="path", owner="space")
                self.ident[k] = v
                self.run_case()

    def test_replaced_instance(self):
        self.devices[0]["name"] = "d2block"
        self.devices[0]["btr"] = "d2block"
        self.unresolved()

    def test_misreported_member_type(self):
        self.defs["d1block"]["members"][0]["t"] = "POINT"
        self.unresolved()

    def test_hidden_only(self):
        self.symbols["d1"]["attrs"][1]["flags"] = 1
        self.unresolved()

    def test_no_instance_attributes(self):
        self.devices[0]["at"] = []
        self.symbols["d1"]["attrs"] = []
        self.members[0]["native"] = key_of(self.devices[0])
        self.unresolved()

    def test_similar_visible_value(self):
        self.devices[0]["at"][1]["v"] = "X+"
        self.symbols["d1"]["attrs"][1]["v"] = "X+"
        self.members[0]["native"] = key_of(self.devices[0])
        self.unresolved()

    def test_misbound_attribute_owner(self):
        self.symbols["d1"]["attrs"][1]["owner"] = "d2"
        self.unresolved()

    def test_duplicate_attribute(self):
        self.symbols["d1"]["attrs"].append(attr("d1","label","V"))
        self.unresolved()

    def test_ambiguous_area(self):
        self.catalog["zones"].append(deepcopy(self.zone))
        self.unresolved()

    def test_dynamic_instance(self):
        self.devices[0]["dynamic"] = True
        self.members[0]["native"] = key_of(self.devices[0])
        self.unresolved()

    def test_wrong_source_pin(self):
        self.run_case()
        path = self.root / "catalog"
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        (self.root / "extract").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "changed source"):
            query(path, digest, self.ident)

    def test_inapplicable_reference_rebound(self):
        self.rule["basis"]["control"] = deepcopy(self.room)
        self.unresolved()

    def test_visible_variant_cannot_select_foreign_alias_geometry(self):
        self.legends[1]["shape"] = [["LINE", [2,3,4,5]]]
        self.catalog["meanings"][1].update(alias=deepcopy(self.note), alias_shape="other")
        self.unresolved()

    def test_duplicate_icon_with_missing_label(self):
        self.legends.append(dict(self.legends[1], label=reference("unknown","other label","legend")))
        self.unresolved()

    def test_foreign_detail_sheet_and_missing_pe(self):
        detail = reference("dt", "local bonding arrangement")
        pe = reference("pe", "connection to socket")
        box = reference("box", "bonding bar")
        self.index_topics(detail=detail, socket_pe=pe, bond_box=box)
        self.obs["texts"].extend([detail,pe,box])
        for name, role in zip(self.catalog["meanings"], ["socket", "bond_box"]):
            name["role"] = role
        self.rule.update(roles=["socket","bond_box"], purpose="local_bonding",
                         basis=dict(detail=detail,socket_pe=pe,bond_box=box))
        self.assertEqual(self.run_case()["status"], "SUPPORTED_CANDIDATE")
        self.rule["use"] = "other"
        self.unresolved()
        self.rule["use"] = "studio"
        pe.update(sheet="plan",frame="planFrame")
        self.unresolved()
        self.rule["basis"].pop("socket_pe")
        self.unresolved()

    def test_unresolved_member_path(self):
        self.defs["d1block"]["members"][0]["owner"] = "d2block"
        self.unresolved()

    def test_duplicate_instance_conflict(self):
        self.devices[0]["at"].append(dict(self.devices[0]["at"][1], h="bad", v="Z"))
        self.symbols["d1"]["attrs"].append(attr("d1","label","Z"))
        self.members[0]["native"] = key_of(self.devices[0])
        self.unresolved()

    def test_nested_identity(self):
        inner = self.devices[0]
        inner.update(owner="wrapper", h="child")
        for item in inner["at"] + self.symbols["d1"]["attrs"]:
            item["owner"] = "child"
        block = dict(h="wrapper", name="outer", base=[0,0,0], members=[inner])
        self.defs["outer"] = block
        self.symbols["child"] = self.symbols.pop("d1")
        root = dict(inner, name="outer", h="root", owner="space", btr="wrapper",
                    at=[dict(h="name",owner="root",k="model",v="switch")])
        self.devices[0] = root
        self.symbols["root"] = dict(attrs=[dict(root["at"][0],flags=1)], definition=key_of(block),shape=[])
        self.members[0].update(identity=dict(self.scope, handle="root",owner="space"),native=key_of(root))
        observed = self.run_case()
        self.assertEqual(observed["status"], "SUPPORTED_CANDIDATE")
        self.assertEqual(observed["ends"]["start"][0]["path"], ["root","child"])
        inner["btr"] = "d2block"
        self.unresolved()

    def test_pure_point_contact_not_a_port(self):
        member = self.defs["d1block"]["members"][0]
        member.update(t="POINT", p=[0,0,0])
        self.symbols["d1"]["definition"] = key_of(self.defs["d1block"])
        self.unresolved()

    def test_space_owner(self):
        self.edge["owner"] = self.ident["owner"] = "other-space"
        with self.assertRaisesRegex(ValueError, "identity"):
            self.run_case()

    def test_cross_object_handle_collision(self):
        self.edge["h"] = self.ident["handle"] = "d1"
        with self.assertRaisesRegex(ValueError, "identity"):
            self.run_case()

    def test_shape_after_rehash(self):
        block = self.defs["d1block"]
        block["members"][0]["v"][1][1] = 20
        self.symbols["d1"]["definition"] = key_of(block)
        self.unresolved()

    def test_uses_cannot_be_a_string(self):
        self.obs["topics"][key_of(self.note)]["uses"] = "no studio occupancy"
        self.unresolved()

    def test_room_binding(self):
        self.obs["topics"][key_of(self.room)]["uses"] = ["elsewhere"]
        self.unresolved()

    def test_spec_binding(self):
        ref = reference("spec", "lamp characteristic", "legend")
        self.obs["texts"].append(ref)
        self.index_topics(legend_spec=ref)
        self.obs["topics"][key_of(ref)]["uses"] = ["elsewhere"]
        self.catalog["meanings"][1]["spec"] = ref
        self.unresolved()

    def test_foreign_legend_even_if_interpretation_copied(self):
        self.legends[0]["label"].update(project_id="foreign")
        self.catalog["meanings"][0]["label"].update(project_id="foreign")
        self.unresolved()

    def test_two_markers_one_insert(self):
        self.legends.append(dict(self.legends[0],attrs=[attr("d1icon","label","Z")]))
        self.unresolved()

    def test_unknown_visibility(self):
        self.defs["d1block"]["members"][0]["hidden"] = None
        self.symbols["d1"]["definition"] = key_of(self.defs["d1block"])
        self.unresolved()

    def test_bad_version(self):
        self.native["version"] = 999
        with self.assertRaisesRegex(ValueError, "context"):
            self.run_case()

    def test_attribute_handle_reused(self):
        self.symbols["d1"]["attrs"][1]["h"] = self.devices[0]["at"][1]["h"] = "d2label"
        self.members[0]["native"] = key_of(self.devices[0])
        with self.assertRaisesRegex(ValueError, "identity"):
            self.run_case()

    def test_duplicated_competitor_cannot_disappear(self):
        icon = dict(self.legends[0], insert="third", attrs=[attr("third","label","X")],
                    label=reference("conflict","Signal","legend"))
        self.legends.append(icon)
        self.catalog["meanings"].append(dict(self.catalog["meanings"][0], label=icon["label"],
                                             role="signal"))
        self.unresolved()
        self.legends.append(deepcopy(icon))
        self.unresolved()

    def test_legend_attribute_collision(self):
        for other in ("d2label", "d2iconlabel"):
            with self.subTest(other=other):
                self.legends[0]["attrs"][0]["h"] = other
                self.unresolved()

    def test_icon_project(self):
        self.legends[0].update(project_id="foreign")
        self.unresolved()

    def test_edge_project(self):
        self.edge.update(project_id="foreign")
        with self.assertRaisesRegex(ValueError, "identity"):
            self.run_case()
