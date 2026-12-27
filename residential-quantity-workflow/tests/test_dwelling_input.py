import tempfile
import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dwelling_input import floors, load, catalog, pin, digest_file


def text(h, v, x, y, owner="1"):
    return f"  0\nTEXT\n  5\n{h}\n330\n{owner}\n 10\n{x}\n 20\n{y}\n  1\n{v}\n"


class InputTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name)
        self.refs = {}
        self.files = {}
        for name, vals in (("section", ["7F","15.200","3200"]),
                           ("structure",["7","15.050"]),("check",["7","15.050","18.250"])):
            p = self.path/(name+".dxf")
            self.files[name] = p
            self.refs[name] = dict(owner="1", cells=["A","B","C"][:len(vals)])
            p.write_bytes(("".join(text(h,x,0 if i==0 else 200,200*i)
                                   for i,(h,x) in enumerate(zip("ABC",vals)))+"  0\nEOF\n").encode())

    def test_layer(self):
        m = floors(self.files,self.refs,"7")
        self.assertEqual((m["finish_m"],m["slab_m"],m["upper_m"]),("15.200","15.050","18.250"))

    def test_wrong_floor(self):
        with self.assertRaises(ValueError):
            floors(self.files,self.refs,"8")

    def test_conflict(self):
        p=self.files["check"]
        p.write_bytes(p.read_bytes().replace(b"15.050",b"15.000"))
        with self.assertRaises(ValueError):
            floors(self.files,self.refs,"7")

    def test_foreign_block(self):
        self.refs["structure"]["owner"]="C"
        with self.assertRaises(ValueError):
            floors(self.files,self.refs,"7")

    def test_cloned_text(self):
        p=self.files["structure"]
        p.write_bytes(text("000a","7",0,0).encode()+p.read_bytes())
        with self.assertRaises(ValueError):
            floors(self.files,self.refs,"7")

    def test_stale_file(self):
        docs = {k:dict(file=v.name,sha256=digest_file(v)) for k,v in self.files.items()}
        self.assertEqual(catalog(self.path,docs),self.files)
        self.files["section"].write_bytes(b"")
        with self.assertRaises(ValueError):
            catalog(self.path,docs)

    def test_extra_input(self):
        with self.assertRaises(ValueError):
            catalog(self.path,{})

    def test_duplicate(self):
        p=self.path/"d.json"
        for s in ('{"a":1,"a":2}', '[NaN]'):
            p.write_text(s)
            with self.assertRaises(ValueError):
                load(p)

    def test_cross_unit(self):
        self.assertNotEqual(pin({"unit":"east"}, {}, {}),pin({"unit":"west"}, {}, {}))

    def test_recomputed_binding(self):
        self.assertNotEqual(pin({},{"file":"1"}, {}),pin({},{"file":"2"}, {}))

    def test_neighbour_section_height_same_value(self):
        p=self.files["section"]
        p.write_bytes(p.read_bytes().replace(b"20\n400",b"20\n3600"))
        with self.assertRaises(ValueError):
            floors(self.files,self.refs,"7")

    def test_section_paper_text(self):
        p=self.files["section"]
        p.write_bytes(p.read_bytes().replace(b"330\n1",b"330\n1\n410\nLayout2"))
        with self.assertRaises(ValueError):
            floors(self.files,self.refs,"7")

    def test_structural_side(self):
        from dwelling_input import verify_table
        a=dict(x="0",y="0")
        b=dict(x="200",y="-140")
        c=dict(x="200",y="120")
        verify_table([a,b],[a,b,c])
        for row,other in (([a,c],[a,b,c]),([a,b],[a,c,b]),([a,b],[a,b,b])):
            with self.assertRaises(ValueError):
                verify_table(row,other)

    def test_no_precomputed_answers_or_unlisted_parameters(self):
        from dwelling_input import settings_check
        settings=dict(project="demo",building="W",revision="B",floor="7",snapshot="1"*64,dxf="2"*64,
                      plans={"near":[[0,0],[0,5],[5,5]]},layers=dict(frame="F",device="E",wire="W"),
                      legend={"plug":dict(category="候选插座",layer="插座")},alias_mm=25,
                      standard_floors=["7"],project_number="Q",living_layout="near",
                      room_search_mm=1200,neighbour_search_mm=200,pitch_mm="100")
        settings_check(settings)
        for patch in (dict(request={}),dict(old_results=[]),dict(approved_lines=["12"]),
                      dict(room_search_mm=True),dict(pitch_mm="0"),dict(alias_mm=float("inf")),
                      dict(legend={"plug":dict(layer="插座",category="电",feed="WL8")})):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                settings_check(dict(settings,**patch))
