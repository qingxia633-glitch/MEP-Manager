import json
import math
import sys
import tempfile
import unittest
from decimal import Decimal as D, localcontext
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from route_intervals import load_region, scope_key
from interval_geometry import segments, partition, ring, ring_covered

BOX = ring([(0, 0), (4, 0), (4, 4), (0, 4)])
WIDE = ring([(-20, -20), (20, -20), (20, 20), (-20, 20)])
IDENT = dict(project_id="p", drawing_id="d", snapshot="s", space="ModelSpace", parent_path=[])


def line(a, b):
    return dict(t="LINE", v=[[*a, 0], [*b, 0]])


class IntervalTests(unittest.TestCase):
    def cut(self, raw, boundary=BOX, coverage=None):
        length, result = partition(raw, boundary, [WIDE] if coverage is None else coverage)
        self.assertEqual(D(result[0]["t"][0]), 0)
        self.assertEqual(D(result[-1]["t"][1]), 1)
        self.assertTrue(all(a["end"] == b["start"] and a["t"][1] == b["t"][0]
                            for a, b in zip(result, result[1:])))
        self.assertEqual(sum(r["native_start"] for r in result), 1)
        self.assertEqual(sum(r["native_end"] for r in result), 1)
        self.assertTrue(all(D(r["length_mm"]) > 0 for r in result))
        native_parts = {}
        measured = F(0)
        with localcontext() as ctx:
            ctx.prec = 80
            for row in result:
                lo, hi = map(F, row["u"])
                native = F(row["native_segment_length_mm"])
                native_parts[row["segment"]] = native
                part = native*(hi-lo)
                self.assertEqual(D(row["length_mm"]), D(part.numerator)/D(part.denominator))
                measured += part
            self.assertEqual(measured, sum(native_parts.values()))
            self.assertEqual(D(length), D(measured.numerator)/D(measured.denominator))
        return result

    def test_crossing_interval_parameters(self):
        rows = self.cut(line((-2, 2), (6, 2)))
        self.assertEqual([r["spatial_class"] for r in rows], ["outside", "inside", "outside"])
        self.assertEqual([r["u"] for r in rows], [["0","1/4"], ["1/4","3/4"], ["3/4","1"]])

    def test_entire_area_checks_edges_against_concave_registration_scope(self):
        cover = ring([(0,0),(6,0),(6,6),(4,6),(4,2),(2,2),(2,6),(0,6)])
        self.assertTrue(ring_covered(ring([(0,0),(2,0),(2,2),(0,2)]), cover))
        self.assertTrue(ring_covered(list(reversed(cover)), cover))
        self.assertFalse(ring_covered(ring([(1,1),(5,1),(5,4),(1,4)]), cover))

    def test_inside_and_outside(self):
        for y, expected in [(2,"inside"), (6,"outside")]:
            self.assertEqual(self.cut(line((1,y), (3,y)))[0]["spatial_class"], expected)

    def test_shared_edge_is_observed_once_per_region(self):
        other = ring([(4,0), (9,0), (9,4), (4,4)])
        raw = line((4,0), (4,4))
        for poly in (BOX, other):
            rows = self.cut(raw, poly)
            self.assertEqual([(r["spatial_class"],D(r["length_mm"])) for r in rows], [("boundary",4)])

    def test_tangent_vertex_has_no_positive_inside_length(self):
        self.assertEqual([r["geometry"] for r in self.cut(line((-1,1), (1,-1)))], ["outside"]*2)

    def test_corner_not_double_split(self):
        self.assertEqual([r["geometry"] for r in self.cut(line((-1,-1), (5,5)))],
                         ["outside","inside","outside"])

    def test_concave_multiple_entries_and_reverse(self):
        poly = ring([(0,0),(6,0),(6,6),(4,6),(4,2),(2,2),(2,6),(0,6)])
        a, b = (-1,4), (7,4)
        rows = self.cut(line(a,b), poly)
        reverse = self.cut(line(b,a), list(reversed(poly)))
        self.assertEqual([r["geometry"] for r in rows], ["outside","inside","outside","inside","outside"])
        for x, y in zip(rows, reversed(reverse)):
            self.assertEqual(x["start"], y["end"])
            self.assertEqual(x["length_mm"], y["length_mm"])
            self.assertEqual(F(x["u"][0]), 1-F(y["u"][1]))

    def test_polyline_native_vertex_and_global_parameter(self):
        raw = dict(t="LWPOLYLINE", n=[0,0,1], bulges=[0,0], v=[[1,1,0],[3,1,0],[3,2,0]])
        rows = self.cut(raw)
        self.assertEqual([r["segment"] for r in rows], [0,1])
        self.assertAlmostEqual(float(rows[0]["t"][1]), 2/3)

    def test_bulged_arc_and_reverse_have_true_lengths(self):
        half = ring([(0,-2),(2,-2),(2,2),(0,2)])
        for a, b, bulge, states in [((-1,0),(1,0),1,["outside","inside"]),
                                    ((1,0),(-1,0),-1,["inside","outside"])]:
            raw = dict(t="LWPOLYLINE", n=[0,0,1], v=[[*a,0],[*b,0]], bulges=[bulge,0])
            rows = self.cut(raw, half)
            self.assertEqual([r["geometry"] for r in rows], states)
            for row in rows:
                self.assertAlmostEqual(float(row["length_mm"]), math.pi/2)

    def test_shallow_arc_sagitta_cuts_and_mirrored_classification(self):
        for ox, oy in [(0, 0), (750000, -250000)]:
            for sign in (1, -1):
                for reverse in (False, True):
                    with self.subTest(offset=(ox,oy), sign=sign, reverse=reverse):
                        v = [[ox,oy,0],[ox+100000,oy,0]]
                        b = F(sign, 10**9)
                        raw = dict(t="LWPOLYLINE", n=[0,0,1], v=v[::-1] if reverse else v,
                                   bulges=[-b if reverse else b])
                        seg, = segments(raw)
                        sagitta = 50000*b
                        self.assertLess(abs(seg.point(F(1,2))[1] - (oy-sagitta)), F(1,10**17))
                        def area(cut):
                            return ring([(ox-1,oy-cut),(ox+100001,oy-cut),
                                         (ox+100001,oy-sign),(ox-1,oy-sign)])
                        wide = ring([(ox-1,oy-2),(ox+100001,oy-2),(ox+100001,oy+2),(ox-1,oy+2)])
                        rows = self.cut(raw, area(3*sagitta/2), [wide])
                        self.assertEqual([r["spatial_class"] for r in rows], ["outside"])
                        # First two terms of L/chord, remainder less than b**4.
                        self.assertLess(abs(D(rows[0]["length_mm"]) -
                                            (D(100000) + D(2)/3 * D("1e-13"))), D("1e-21"))
                        # Rotate the whole query through 90 degrees in WCS.
                        rotated = dict(raw, v=[[-y,x,z] for x,y,z in raw["v"]])
                        turn = lambda loop: ring([(-y,x) for x,y in loop])
                        self.assertEqual([r["spatial_class"] for r in
                                          self.cut(rotated, turn(area(3*sagitta/2)), [turn(wide)])],
                                         ["outside"])
                        rows = self.cut(raw, area(sagitta/2), [wide])
                        self.assertEqual([r["spatial_class"] for r in rows], ["outside","inside","outside"])
                        # At half the sagitta the circular chord half-width follows
                        # x*x = 2*R*d - d*d measured from the arc extremum.
                        radius = 100000*(1+b*b)/(4*abs(b))
                        depth = abs(sagitta/2)
                        half_width = math.sqrt(2*radius*depth-depth**2)
                        self.assertAlmostEqual(abs(float(rows[1]["start"][0])-ox-50000), half_width, places=7)

    def test_major_arc_independent_sweep_radius_and_sections(self):
        # On the unit circle (1,0) -> (0,-1) counterclockwise passes
        # through the upper semicircle and then the lower left quadrant.
        upper = ring([(-2,0),(2,0),(2,2),(-2,2)])
        vertices = [[1,0,0],[0,-1,0]]
        for sign in (1, -1):
            raw = dict(t="LWPOLYLINE", n=[0,0,1], v=vertices if sign==1 else vertices[::-1],
                       bulges=[sign*(1+math.sqrt(2))])
            seg, = segments(raw)
            self.assertAlmostEqual(seg.sweep, sign*3*math.pi/2, places=13)
            self.assertAlmostEqual(float(seg.radius2), 1, places=13)
            self.assertAlmostEqual(float(seg.length), 3*math.pi/2, places=13)
            rows = self.cut(raw, upper)
            if sign < 0:
                rows.reverse()
            self.assertEqual([r["spatial_class"] for r in rows], ["inside","outside"])
            for r, length in zip(rows, [math.pi, math.pi/2]):
                self.assertAlmostEqual(float(r["length_mm"]), length, places=13)
            # The transverse boundary crossing has zero arclength.
            self.assertAlmostEqual(float(rows[0]["end" if sign==1 else "start"][0]), -1, places=13)

    def test_oblique_minor_and_major_arcs_reverse_the_same_cuts(self):
        box = ring([(-3,-8),(1,-8),(1,8),(-3,8)])
        vertices = [[-5,1,0],[7,2,0]]
        for bulge in (0.55, -0.55, 1.5):
            raw = dict(t="LWPOLYLINE", n=[0,0,1], v=vertices, bulges=[bulge,0])
            forward = self.cut(raw,box)
            backward = self.cut(dict(raw,v=vertices[::-1],bulges=[-bulge,0]),box)
            self.assertEqual(len(forward), len(backward))
            for a, b in zip(forward,reversed(backward)):
                self.assertEqual(F(a["u"][0]), 1-F(b["u"][1]))
                self.assertEqual(a["start"], b["end"])
                self.assertEqual(a["length_mm"], b["length_mm"])
                self.assertEqual(a["spatial_class"], b["spatial_class"])

    def test_arc_tangent_and_finite_sweep(self):
        arc = dict(t="ARC", p=[0,0,3], radius=2, n=[0,0,1], start=0, end=math.pi)
        tangent = ring([(-4,2),(4,2),(4,4),(-4,4)])
        rows = self.cut(arc, tangent)
        self.assertEqual([r["geometry"] for r in rows], ["outside","outside"])
        self.assertAlmostEqual(sum(float(r["length_mm"]) for r in rows), 2*math.pi)
        self.assertEqual(rows[0]["start"], ["2","0","3"])

    def test_nonplanar_line_uses_native_xyz_length(self):
        rows = self.cut(dict(t="LINE", v=[[2,2,0],[2,2,3]]))
        self.assertEqual([(r["geometry"], D(r["length_mm"])) for r in rows], [("inside",3)])

    def test_partial_registration_preserves_unresolved_interval(self):
        cover = ring([(0,0),(2,0),(2,4),(0,4)])
        rows = self.cut(line((1,2),(3,2)), coverage=[cover])
        self.assertEqual([r["geometry"] for r in rows], ["inside","inside"])
        self.assertEqual([r["spatial_class"] for r in rows], ["inside","unresolved"])

    def test_absent_or_invalid_boundary(self):
        raw = line((1,1), (3,1))
        self.assertEqual(self.cut(raw, [])[0]["spatial_class"], "unresolved")
        self.assertEqual(self.cut(raw, coverage=[])[0]["spatial_class"], "unresolved")
        for pts in [[(0,0),(4,4),(0,4),(4,0)], [(0,0),(4,0),(2,0),(0,4)]]:
            with self.assertRaises(ValueError):
                ring(pts)

    def test_unsupported_geometry_is_not_a_chord(self):
        for raw in [dict(t="SPLINE", v=[[0,0,0],[2,2,0]]),
                    dict(t="LWPOLYLINE", n=[0,1,0], bulges=[1], v=[[0,0,0],[2,2,0]])]:
            with self.assertRaises(ValueError):
                partition(raw, BOX, [WIDE])

    def test_identity_across_windows_and_instance_scopes(self):
        native = dict(h="sample", owner="definition")
        keys = {scope_key(IDENT, native) for region in (BOX, WIDE) if self.cut(line((1,1),(2,2)),region)}
        self.assertEqual(len(keys), 1)
        for field, val in [("parent_path",["instance"]),("snapshot","next"),("drawing_id","other")]:
            self.assertNotIn(scope_key(dict(IDENT, **{field:val}), native), keys)
        self.assertNotIn(scope_key(IDENT, dict(native, owner="other")), keys)

    def test_missing_registration_stays_unresolved_across_schemes(self):
        import hashlib
        with tempfile.TemporaryDirectory() as name:
            path = Path(name)/"boundary.json"
            raw = json.dumps({"snapshot":"s","corners":[[0,0],[4,0],[4,4],[0,4]]}).encode()
            path.write_bytes(raw)
            spec = dict(id="sample",version="a",kind="platform",basis="candidate",
                        boundary=dict(source=dict(path=path.name,sha256=hashlib.sha256(raw).hexdigest()),
                                      vertices_path=["corners"],snapshot_path=["snapshot"]))
            meta, poly, coverage = load_region(path.parent, spec, IDENT, [0,0,4,4])
            self.assertTrue(meta["limitation"])
            self.assertEqual(self.cut(line((1,1),(3,1)),poly,coverage)[0]["spatial_class"], "unresolved")
            with self.assertRaisesRegex(ValueError, "foreign boundary"):
                load_region(path.parent, spec, dict(IDENT,snapshot="later"), [0,0,4,4])
