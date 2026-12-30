"""Independent DXF samples. No CAD fixture copied from the real projects."""
import hashlib
import math
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from review_cad import audit, inspect_frame


def item(kind, h, fields, owner="2", layer="P$0$WIRE-A"):
    return [0, kind, 5, h, 330, owner, 8, layer, *fields]


def line(h, a, b, **kwargs):
    return item("LINE", h, [10, a[0], 20, a[1], 11, b[0], 21, b[1]], **kwargs)


def sample(third=(), gap=90):
    return (line("A", (10, 300), (510, 300)) + line("B", (1010, 300), (510+gap, 300))
            + line("C", (1010+gap, 300), (1650, 300))
            + line("D", (510+gap/2, 200), (510+gap/2, 500))
            + line("E", (1010+gap/2, 100), (1010+gap/2, 700)) + list(third))


class ReviewCAD(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "E.dxf"

    def view(self, items, *, blocks=(), tables=(), units=4, pin=None):
        records = [0,"SECTION",2,"HEADER",9,"$ACADVER",1,"AC1018",9,"$DWGCODEPAGE",3,"ANSI_936",
                   9,"$INSUNITS",70,units,0,"ENDSEC",0,"SECTION",2,"TABLES",
                   0,"BLOCK_RECORD",5,"2",2,"*MODEL_SPACE",0,"LAYER",5,"3",2,"P$0$WIRE-A",70,0,
                   *tables,0,"ENDSEC",0,"SECTION",2,"BLOCKS",*blocks,0,"ENDSEC",
                   0,"SECTION",2,"ENTITIES",*items,0,"ENDSEC",0,"EOF"]
        data = ("\n".join(map(str, records))+"\n").encode("gb18030")
        self.path.write_bytes(data)
        return inspect_frame(self.path, pin or hashlib.sha256(data).hexdigest(),
                             sheet="S", frame="F", box=(-10,-10,5000,5000), origin=[0, 0],
                             scale=50, plans={"u":[[0,0],[5000,0],[5000,5000],[0,5000]]})

    def test_independent_audit(self):
        v = self.view(sample())
        ids = {l["edge"]:l["id"] for l in v["lines"]}
        self.assertEqual(len(ids), 5)
        self.assertFalse(audit(v, list(ids.values())))
        for h in ids:
            self.assertEqual(audit(v,[val for k,val in ids.items() if k!=h]),[[ids[h]]])
        with self.assertRaises(ValueError):
            audit(v,[ids["A"],ids["A"]])
        with self.assertRaises(ValueError):
            audit(v,["A"])

    def test_chain_and_crossing(self):
        for g in (70,90,120):
            v=self.view(sample(gap=g))
            rows={l["edge"]:l for l in v["lines"]}
            self.assertEqual(len({rows[k]["group"] for k in "ABC"}),1)
            self.assertEqual(len({rows[k]["group"] for k in "ADE"}),3)
            accepted=[x for x in v["gaps"] if x["status"]=="confirmed"]
            self.assertEqual(len(accepted),2)
            self.assertAlmostEqual(sum(rows[k]["length"] for k in "ABC")+sum(x["length"] for x in accepted),1.64)

    def test_single_gap_not_a_standard_and_competing_port(self):
        for extra in (line("11",(510,300),(510,400)),line("12",(553,20),(553,900)),
                      line("13",(550,300),(555,300)),line("14",(510,300),(80,300),layer="WIRE-B")):
            v=self.view(sample(extra))
            self.assertFalse(any(g["status"]=="confirmed" and "A" in g["edges"] for g in v["gaps"]))
        v=self.view(line("A",(50,150),(150,150))+line("B",(240,150),(400,150))
                    +line("C",(195,100),(195,200)))
        self.assertEqual([g["status"] for g in v["gaps"]], ["pending"])

    def test_device_occupies_gap(self):
        marker=item("INSERT","21",[2,"S",10,555,20,300],layer="EQUIP-X")
        v=self.view(sample(marker),tables=[0,"BLOCK_RECORD",5,"31",2,"S"],
                    blocks=item("BLOCK","32",[2,"S",70,0,10,0,20,0],"31","0")
                    +line("33",(-45,0),(45,0),owner="31",layer="0"))
        self.assertFalse(any(g["status"]=="confirmed" and "A" in g["edges"] for g in v["gaps"]))
        self.assertEqual(next(l for l in v["lines"] if l["edge"]=="A")["contacts"][1], ["21"])

    def test_real_arc_and_sparse_bulge(self):
        arc=item("ARC","A",[10,500,20,300,40,100,50,270,51,90])
        poly=item("LWPOLYLINE","B",[90,3,10,100,20,200,10,200,20,200,42,-1,10,400,20,200])
        old=item("POLYLINE","C",[70,0])+item("VERTEX","11",[10,500,20,300,42,1],"C")
        old+=item("VERTEX","12",[10,700,20,300],"C")+item("SEQEND","13",[],"C")
        rows={l["edge"]:l for l in self.view(arc+poly+old)["lines"]}
        for h in ("A","C"):
            self.assertAlmostEqual(rows[h]["length"], math.pi/10)
        self.assertAlmostEqual(rows["B"]["length"], 0.1+math.pi/10)
        self.assertAlmostEqual(max(p[1] for p in rows["B"]["local"]),300)
        self.assertEqual(rows["B"]["bulge"],[0,-1,0])

    def test_nested_instance_and_mirror(self):
        def block(h,owner,name):
            return item("BLOCK",h,[2,name,70,0,10,0,20,0],owner,"0")
        tables=[0,"BLOCK_RECORD",5,"31",2,"M",0,"BLOCK_RECORD",5,"32",2,"N"]
        blocks=block("33","31","M")+block("34","32","N")
        blocks+=item("INSERT","35",[2,"N",10,20,20,0,50,90],"31","0")
        blocks+=line("36",(0,0),(30,0),owner="32")
        v=self.view(item("INSERT","37",[2,"M",10,100,20,100,41,-1],layer="0")
                    +item("INSERT","38",[2,"M",10,200,20,100],layer="0"),blocks=blocks,tables=tables)
        self.assertEqual(len({x["id"] for x in v["lines"]}),2)
        self.assertEqual(sorted([round(x) for x in l["local"][1]] for l in v["lines"]),[[80,130],[220,130]])
        self.assertEqual({l["handle"] for l in v["lines"]},{"36"})

    def test_closed_reference_and_tiny_line(self):
        ref=item("LWPOLYLINE","A",[90,4,70,1,10,0,20,0,10,90,20,0,10,90,20,90,10,0,20,90],layer="0")
        leader=item("LEADER","B",[76,2,10,10,20,30,10,20,20,40])
        v=self.view(ref+leader+line("C",(5,5),(5.01,5)))
        self.assertEqual([x["edge"] for x in v["lines"]], ["C"])
        self.assertAlmostEqual(v["lines"][0]["length"],0.00001)
        self.assertEqual({l["handle"] for l in v["references"]},{"A","B"})

    def test_unresolved_xref_proxy(self):
        b=item("BLOCK","A",[2,"N",70,8,1,"unavailable.dwg",10,0,20,0],"31","0")
        v=self.view(item("INSERT","B",[2,"N",10,20,20,20])+item("ACAD_PROXY_ENTITY","C",[91,999]),
                    blocks=b,tables=[0,"BLOCK_RECORD",5,"31",2,"N"])
        self.assertFalse(v["lines"])
        self.assertTrue(any("外参" in s for s in v["issues"]))
        self.assertTrue(any("代理" in s for s in v["issues"]))

    def test_wrong_pin_or_units(self):
        with self.assertRaises(ValueError):
            self.view(sample(),pin="0"*64)
        with self.assertRaises(ValueError):
            self.view(sample(),units=6)

    def test_pinned_xref_and_transform(self):
        # Explicit binding is host-file and definition qualified. Embedded paths are never opened.
        self.view(line("A",(10,10),(30,10)))
        ref = self.path.with_name("trusted.dxf")
        ref.write_bytes(self.path.read_bytes())
        child = hashlib.sha256(ref.read_bytes()).hexdigest()
        b=item("BLOCK","A",[2,"N",70,4,1,"ignore.dwg",10,0,20,0],"31","0")
        self.view(item("INSERT","B",[2,"N",10,20,20,20,50,90]),
                  blocks=b,tables=[0,"BLOCK_RECORD",5,"31",2,"N"])
        host = hashlib.sha256(self.path.read_bytes()).hexdigest()
        def bound(pin):
            return inspect_frame(self.path, host, sheet="X",frame="F",box=(0,0,100,100),
                      origin=[0,0],scale=100,plans={},xrefs={(host,"31"):(ref,pin)})
        line_row, = bound(child)["lines"]
        self.assertEqual(line_row["steps"][0]["xref"],"附着")
        self.assertEqual(line_row["steps"][0]["target"],child)
        self.assertEqual([[round(k) for k in p] for p in line_row["local"]],[[10,30],[10,50]])
        with self.assertRaises(ValueError):
            bound(host)

    def test_mirror_requires_geometry_and_second_source(self):
        from review_cad import _drawing, _mirror
        base=item("BLOCK","A",[2,"N",70,0,10,0,20,0],"31","0")
        blocks=base+item("BLOCK","C",[2,"W",70,0,10,0,20,0],"32","0")
        blocks+=item("INSERT","D",[2,"W",10,0,20,0],"31","0")
        blocks+=item("INSERT","E",[2,"W",10,370,20,0,41,-1],"31","0")
        self.view(item("INSERT","B",[2,"N",10,0,20,0]),blocks=blocks,
                  tables=[0,"BLOCK_RECORD",5,"31",2,"N",0,"BLOCK_RECORD",5,"32",2,"W"])
        db=_drawing(self.path,hashlib.sha256(self.path.read_bytes()).hexdigest())
        self.assertIsNone(_mirror(db,"B",[]))
        self.assertIsNone(_mirror(db,"B",[("W","A-WALL",(),375)]))
        self.assertEqual(_mirror(db,"B",[("W","A-WALL",(),370)])["axis"],185)

    def test_version_and_area_conflict(self):
        a=self.view(sample())["lines"][0]
        b=self.view(sample(gap=60))["lines"][0]
        self.assertNotEqual(a["id"],b["id"])
        pin=hashlib.sha256(self.path.read_bytes()).hexdigest()
        v=inspect_frame(self.path,pin,sheet="X",frame="F",box=(0,0,2000,900),
              origin=[0,0],scale=50,plans={"a":[[0,0],[530,0],[530,800],[0,800]],
                                         "b":[[531,0],[2000,0],[2000,800],[531,800]]})
        self.assertFalse(any("A" in g["edges"] and g["status"]=="confirmed" for g in v["gaps"]))
