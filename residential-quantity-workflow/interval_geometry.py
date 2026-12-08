"""Finite WCS path sections in a simple polygon. All linear predicates are rational."""
import math
from decimal import Decimal, localcontext
from fractions import Fraction as F
from itertools import pairwise

from dwelling_inventory import coordinate, require


def number(value):
    require(not isinstance(value, bool), "invalid numeric ordinate")
    return F(value)


def decimal(value):
    return Decimal(value.numerator) / Decimal(value.denominator)


def xy(point):
    require(len(point) == 2, "WCS XY required")
    return tuple(map(number, point))


def sub(a, b):
    return tuple(x-y for x, y in zip(a, b))


def at(a, b, u):
    return tuple(x + (y-x)*u for x, y in zip(a, b))


def cross(a, b):
    return a[0]*b[1] - a[1]*b[0]


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def edges(points):
    return zip(points, points[1:] + points[:1])


def line_cuts(a, b, c, d):
    """Finite intersection parameters on AB, including both ends of a shared run."""
    v, w, q = sub(b, a), sub(d, c), sub(c, a)
    den = cross(v, w)
    if den:
        t, u = cross(q, w)/den, cross(q, v)/den
        return [t] if 0 <= t <= 1 and 0 <= u <= 1 else []
    if cross(q, v):
        return []
    lo, hi = sorted(dot(sub(p, a), v)/dot(v, v) for p in (c, d))
    lo, hi = max(F(0), lo), min(F(1), hi)
    return [lo, hi] if lo <= hi else []


def ring(raw):
    pts = [xy(p) for p in raw]
    if pts and pts[-1] == pts[0]:
        pts.pop()
    require(len(pts) >= 3 and len(set(pts)) == len(pts), "invalid polygon vertices")
    segments = list(edges(pts))
    require(sum(cross(a, b) for a, b in segments) != 0, "zero area")
    for i, (a, b) in enumerate(segments):
        for j in range(i+1, len(pts)):
            c, d = segments[j]
            cuts = set(line_cuts(a, b, c, d))
            expected = {F(1)} if j == i+1 else {F(0)} if i == 0 and j == len(pts)-1 else set()
            require(cuts == expected, "self-intersecting or overlapping polygon edges")
    return pts


def locate(point, polygon):
    if not polygon:
        return "unresolved"
    x, y = point
    inside = False
    for a, b in edges(polygon):
        side = cross(sub(b, a), sub(point, a))
        if not side and dot(sub(point, a), sub(point, b)) <= 0:
            return "boundary"
        if (a[1] > y) != (b[1] > y) and (side > 0) == (b[1] > a[1]):
            inside = not inside
    return "inside" if inside else "outside"


def ring_covered(polygon, cover):
    """A simple hole-free cover contains the queried area if it contains its entire rim."""
    if not polygon or not cover or any(locate(p, cover) == "outside" for p in polygon):
        return False
    for a, b in edges(polygon):
        cuts = {F(0), F(1)}
        for c, d in edges(cover):
            cuts.update(line_cuts(a, b, c, d))
        if any(locate(at(a, b, (lo+hi)/2), cover) == "outside" for lo, hi in pairwise(sorted(cuts))):
            return False
    return True


class Segment:
    def __init__(self, a, b, bulge):
        self.a, self.b = a, b
        self.sweep = 0
        v = sub(b, a)
        require(dot(v, v) > 0, "zero length segment")
        if not bulge:
            self.length = decimal(dot(v, v)).sqrt()
            return
        require(a[2] == b[2], "inclined bulge unsupported")
        mid = at(a, b, F(1, 2))
        f = (1-bulge**2)/(4*bulge)
        self.center = (mid[0]-v[1]*f, mid[1]+v[0]*f)
        start = sub(a[:2], self.center)
        self.radius2 = dot(start, start)
        self.sweep = 4*math.atan(bulge)
        require(self.sweep != 0 and abs(self.sweep) < math.tau, "bulge sweep beyond angular precision")
        if abs(bulge) <= F(1, 8):
            # L/chord = (1+b²)*atan(b)/b. Sum the small-angle series at
            # working precision so the excess over the chord survives.
            square = decimal(bulge**2)
            power, factor, k = square, Decimal(1), 1
            while True:
                updated = factor + 2*power / ((2*k-1)*(2*k+1))
                if updated == factor:
                    break
                factor, power, k = updated, -power*square, k+1
            self.length = decimal(dot(v, v)).sqrt()*factor
        else:
            self.length = decimal(self.radius2).sqrt()*Decimal.from_float(abs(self.sweep))

    @classmethod
    def native_arc(cls, row):
        require(row.get("n") == [0, 0, 1], "unsupported ARC plane")
        center = tuple(map(F, coordinate(row["p"])))
        radius = number(row["radius"])
        start, end = map(number, (row["start"], row["end"]))
        sweep = float(end-start) % math.tau
        require(radius > 0 and 0 < sweep < math.tau, "invalid ARC radius or angles")

        def endpoint(angle):
            # Exact quadrant coordinates where the reported radian is cardinal.
            theta = float(angle) % math.tau
            quadrant = theta / (math.pi/2)
            if quadrant.is_integer():
                c, s = [(1,0), (0,1), (-1,0), (0,-1)][int(quadrant) % 4]
            else:
                c, s = F(math.cos(theta)), F(math.sin(theta))
            return center[0]+radius*c, center[1]+radius*s, center[2]

        obj = cls.__new__(cls)
        obj.a, obj.b = endpoint(start), endpoint(end)
        obj.center, obj.radius2, obj.sweep = center[:2], radius**2, sweep
        obj.length = decimal(radius)*Decimal.from_float(sweep)
        return obj

    def arc_frame(self):
        # Evaluate angles once in the same orientation for either traversal.
        if self.b < self.a:
            return sub(self.b[:2], self.center), -self.sweep, True
        return sub(self.a[:2], self.center), self.sweep, False

    def point(self, u):
        if not self.sweep or u in (0, 1):
            return at(self.a, self.b, u)
        # Rotate from the nearer native endpoint, using a canonical tie at
        # the midpoint for reverse traversal. cos(theta)-1 is ill-conditioned
        # for shallow arcs; the half-angle identity retains the displacement.
        from_end = u > F(1, 2) or (u == F(1, 2) and self.b < self.a)
        origin = self.b if from_end else self.a
        x, y = sub(origin[:2], self.center)
        angle = self.sweep * float(u-1 if from_end else u)
        require(angle != 0, "interior arc parameter beyond angular precision")
        dc = -2*F(math.sin(angle/2))**2
        s = F(math.sin(angle))
        return origin[0]+dc*x-s*y, origin[1]+s*x+dc*y, origin[2]

    def arc_parameter(self, p):
        if p == self.a[:2]:
            return F(0)
        if p == self.b[:2]:
            return F(1)
        start, sweep, reverse = self.arc_frame()
        v = sub(p, self.center)
        turn = math.atan2(cross(start, v), dot(start, v))
        u = F((math.copysign(1, sweep)*turn % math.tau)/abs(sweep))
        return 1-u if reverse else u

    def cuts(self, p, q):
        if not self.sweep:
            if self.a[:2] == self.b[:2]:
                return []
            return line_cuts(self.a[:2], self.b[:2], p, q)
        # Solve on the finite polygon edge. Explicit endpoint roots give both
        # incident edges the identical rational vertex at a corner.
        v, delta = sub(q, p), sub(p, self.center)
        a, b = dot(v, v), 2*dot(delta, v)
        c = dot(delta, delta)-self.radius2
        disc = b*b-4*a*c
        if disc < 0:
            return []
        if c == 0:
            roots = (F(0), -b/a)
        elif a+b+c == 0:
            roots = (F(1), c/a)
        else:
            n, d = math.isqrt(disc.numerator), math.isqrt(disc.denominator)
            root = F(n, d) if n*n == disc.numerator and d*d == disc.denominator else F(decimal(disc).sqrt())
            roots = ((-b-root)/(2*a), (-b+root)/(2*a))
        hits = [self.arc_parameter(at(p, q, u)) for u in roots if 0 <= u <= 1]
        return [u for u in hits if 0 <= u <= 1]


def segments(native):
    kind = native["t"]
    require(kind in ("LINE", "LWPOLYLINE", "ARC") and not native.get("closed")
            and not native.get("hidden"), "unsupported native geometry")
    if kind == "ARC":
        return [Segment.native_arc(native)]
    points = [tuple(map(F, coordinate(p))) for p in native["v"]]
    require(len(points) >= 2, "incomplete route")
    if kind == "LINE":
        require(len(points) == 2, "invalid LINE vertex count")
        bulges = [0]
    else:
        require(native.get("n") == [0, 0, 1] and len({p[2] for p in points}) == 1,
                "unsupported polyline plane")
        bulges = native["bulges"]
        require(len(bulges) in (len(points)-1, len(points)), "missing native bulges")
    return [Segment(a, b, number(bulges[i])) for i, (a, b) in enumerate(pairwise(points))]


def classify(p, polygon, covers):
    geometric = locate(p, polygon)
    registered = bool(covers) and all(locate(p, cover) in ("inside", "boundary") for cover in covers)
    return geometric, geometric if registered else "unresolved"


def partition(native, polygon, covers):
    """Partition in source order. t is normalized 3D arclength, u is local to the primitive."""
    with localcontext() as ctx:
        ctx.prec = 80
        parts = segments(native)
        total = sum(F(s.length) for s in parts)
        offset = F(0)
        rows = []
        for i, segment in enumerate(parts):
            cuts = {F(0), F(1)}
            for loop in [polygon, *covers]:
                for a, b in edges(loop):
                    cuts.update(segment.cuts(a, b))
            for lo, hi in pairwise(sorted(cuts)):
                geom, state = classify(segment.point((lo+hi)/2)[:2], polygon, covers)
                start = offset+F(segment.length)*lo
                end = offset+F(segment.length)*hi
                require(decimal(start/total) < decimal(end/total), "parameter span below working precision")
                rows.append(dict(segment=i, native_start=(i == 0 and lo == 0),
                                 native_end=(i == len(parts)-1 and hi == 1), u=[str(lo), str(hi)], t=[str(decimal(start/total)), str(decimal(end/total))],
                                 start=[str(decimal(x)) for x in segment.point(lo)],
                                 end=[str(decimal(x)) for x in segment.point(hi)],
                                 native_segment_length_mm=str(segment.length),
                                 length_mm=str(decimal(end-start)), geometry=geom, spatial_class=state))
            offset += F(segment.length)
        return str(decimal(total)), rows
