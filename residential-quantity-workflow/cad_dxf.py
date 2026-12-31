"""Limited AC1018 textual acquisition. No Xref resolution or layout flattening.

Input is pinned at the caller's snapshot boundary. Objects and references are
separate. Geometry is diagnostic only; no inferred connection or installation.
"""
from collections import Counter, defaultdict
from fractions import Fraction
import hashlib
import math
from pathlib import Path
import re
from intake_index import stage, check
import struct

import contacts as ct
from interval_geometry import Segment
from socket_budget import require


def first(r, code, default=""):
    return r.get(str(code), [default])[0]


def num(r, code, default=0):
    n = float(first(r, code, default))
    require(math.isfinite(n), "invalid DXF coordinate")
    return n


def point(r, start=10):
    return [num(r, k) for k in (start,start+10,start+20)]


def normal(r):
    return [num(r,210), num(r,220), num(r,230,1)]


def vertices(r):
    if first(r,0) == "LINE":
        return [point(r),point(r,11)]
    require(first(r,0)=="LWPOLYLINE" and len(r["10"]) == int(first(r,90)) and
            normal(r)==[0,0,1], "unsupported polyline")
    return [ct.vector([x,y,num(r,38)]) for x,y in zip(r["10"],r["20"],strict=True)]


def proxy(r):
    """Only known first-field forms, including single and two-line arrows."""
    code = first(r,91)
    if code not in ("525","526","537"):
        return None
    try:
        raw = bytes.fromhex("".join(r["310"]))
        n = int(first(r,93))
        if raw[:8]!=b"\x08"+bytes(7) or not (0<n<=8*(len(raw)-8)):
            return None

        def take(pos, bits):
            require(pos+bits<=n, "truncated proxy")
            start, end = pos//8, (pos+bits+7)//8
            v = int.from_bytes(raw[8+start:8+end], "big") >> (end*8-pos-bits)
            return v & ((1<<bits)-1)

        def string(pos):
            size = take(pos,8)
            v = take(pos+8,size*8).to_bytes(size,"big")
            require(v.endswith(b"\0"), "unterminated proxy")
            text = v[:-1].decode("gb18030")
            require(text and text.replace("\r","").replace("\n","").isprintable(), "invalid text")
            return text, pos+8+size*8

        def coord(pos):
            v, = struct.unpack("<d",take(pos,64).to_bytes(8,"big"))
            require(math.isfinite(v),"invalid proxy")
            return v

        def pair(pos):
            return [coord(pos),coord(pos+64)]

        arrows = []
        if code=="525":
            text, pos = string(390)
            p = pair(186)
            mode = take(pos,2)
            pos += 2
            if mode==1:
                other, pos = string(pos)
                text += "\n"+other
            elif mode!=2:
                return None
            count = take(pos,8)
            if pos+8+128*count+66 != n:
                return None
            arrows = [pair(pos+8+i*128) for i in range(count)]
        else:
            text, pos = string(94)
            p = [coord(pos+2),coord(pos+68)]
        return [first(r,5),text,p,arrows]
    except (ArithmeticError, KeyError, ValueError, struct.error):
        return None


def _records(data):
    """Group by entity after retaining header variables. Never open referenced paths."""
    row = {}
    it = iter(data.split(b"\n"))
    codes = {}
    for key in it:
        code = codes.get(key)
        if code is None:
            if not key.strip():
                continue
            code = str(int(key))
            if len(codes)<1024:
                codes[key] = code
        value = next(it,None)
        if value is None:
            raise ValueError("incomplete group pair")
        if code=="0" and row:
            yield row
            row = {}
        value = value.strip()
        row.setdefault(code,[]).append(value.decode() if value.isascii() else value.decode("gb18030","replace"))
    require(row=={"0":["EOF"]}, "incomplete DXF")


def _handle(value):
    require(re.fullmatch(r"[1-9A-F][0-9A-F]{0,15}",value),"invalid or noncanonical handle")
    return value


class Drawing:
    def __init__(self, source, pin, *, allow_cm=False):
        data = Path(source).read_bytes()
        require(hashlib.sha256(data).hexdigest()==pin,"changed drawing, recapture required")
        self.raw, self.decoded, self.defs = {}, {}, {}
        self.ch = defaultdict(list)
        self.counts = Counter()
        self.issues = set()
        section = None
        header = {}
        for r in _records(data):
            check()
            kind = first(r,0)
            if kind=="SECTION":
                require(section is None,"nested DXF section")
                section = first(r,2)
                if section=="HEADER":
                    # Only these explicitly supported single-valued variables.
                    for k,c in (("$ACADVER","1"),("$DWGCODEPAGE","3"),("$INSUNITS","70")):
                        marker = b"$"+k[1:].encode()+b"\r\n"
                        prefix = data[:data.find(b"ENDSEC")].replace(b"\r\n",b"\n")
                        fields = prefix.split(marker.replace(b"\r\n",b"\n"))
                        require(len(fields)==2,"ambiguous DXF header")
                        code,value,*_ = fields[1].splitlines()
                        require(code.strip().decode()==c, "wrong variable type")
                        header[k] = value.strip().decode()
                continue
            if kind=="ENDSEC":
                section = None
                continue
            if section not in ("TABLES","BLOCKS","ENTITIES","OBJECTS") or not kind:
                continue
            if "5" not in r:
                require(section!="ENTITIES","unidentifiable entity")
                continue
            h = _handle(first(r,5))
            require(h not in self.raw and (kind=="SORTENTSTABLE" or len(r["5"])==1),
                    "ambiguous entity")
            self.raw[h] = r
            self.counts[kind] += 1
            if kind=="BLOCK_RECORD":
                key = first(r,2).upper()
                require(key and key not in self.defs,"ambiguous block definition")
                self.defs[key] = h
            if kind=="ACAD_PROXY_ENTITY":
                x = proxy(r)
                if x:
                    self.decoded[h] = x
                else:
                    self.issues.add((h,"unparsed_proxy"))
            if any("\ufffd" in v for k in ("1","3") for v in r.get(k,())):
                self.issues.add((h,"encoding_loss"))
            self.ch[self.owner(h)].append(h)
        require(not section and header.get("$ACADVER")=="AC1018"
                and header.get("$DWGCODEPAGE")=="ANSI_936" and header.get("$INSUNITS") in (("0","4","5") if allow_cm is True else ("0","4")),
                "only AC1018/ANSI_936, mm by title and settings")
        self.header = header
        self.model = self.defs["*MODEL_SPACE"]
        self.entities = []
        self.omitted = Counter()
        for h in self.ch[self.model]:
            r = self.raw[h]
            if r.get("67",["0"])!=["0"] or r.get("410",["Model"])!=["Model"]:
                require(first(r,0)=="TEXT","model space geometry conflicts with entity layout")
                self.issues.add((h,"foreign_layout_text"))
                self.omitted[first(r,0)] += 1
                continue
            if r.get("60",["0"])!=["0"]:
                self.decoded.pop(h,None)
                self.omitted[first(r,0)] += 1
                continue
            self.entities.append(h)

    def owner(self,h):
        return self.raw[h].get("330",[""])[-1]

    def definition(self,h):
        r = self.raw[h]
        require(r["0"]==["INSERT"] and len(r["2"])==1,"invalid insert")
        return self.defs[first(r,2).upper()]

    def members(self,h,kind):
        return [k for k in self.ch[h] if first(self.raw[k],0)==kind and not num(self.raw[k],60)]

    def attributes(self,h):
        attrs = []
        for k in self.members(h,"ATTRIB"):
            r = self.raw[k]
            require(len(r["1"])==len(r["2"])==1,"multiple attribute values")
            attrs.append(dict(h=k,k=first(r,2),v=first(r,1),flags=first(r,70)))
        return attrs

    def tags(self,h):
        values = [a for a in self.attributes(h) if a["k"] in ("A","$TEXT$")]
        record = {t["k"]:t["v"] for t in values}
        require(len(record)==len(values),"ambiguous attributes")
        return record

    def transform(self,h):
        b = self.definition(h)
        block, = self.members(b,"BLOCK")
        r = self.raw[h]
        require(not num(r,60) and num(r,70,1)==num(r,71,1)==1,"inactive or arrayed instance")
        return ct.insert_transform(dict(h=h,n=normal(r),p=point(r),r=math.radians(num(r,50)),
                 s=[num(r,i,1) for i in (41,42,43)]), dict(h=b,base=point(self.raw[block])))

    def geometry(self,h,path=(),steps=()):
        b = self.definition(h)
        require(b not in path and len(steps)<ct.MAX_DEPTH,"cyclic or deep symbol")
        steps = [*steps,self.transform(h)]
        prefix = [*path,h,b]
        def world(p):
            return ct.vector(ct._geometry._transform(p,steps))
        for k in self.ch[b]:
            r = self.raw[k]
            if num(r,60):
                continue
            kind = first(r,0)
            full = prefix+[k]
            if kind=="INSERT":
                yield from self.geometry(k,prefix,steps)
            elif kind=="LINE":
                start,end = map(world,vertices(r))
                if start!=end:
                    yield full,"line",[start,end]
            elif kind in ("POLYLINE","LWPOLYLINE"):
                flags = int(first(r,70,"0"))
                obj = dict(h=k,t=kind,flags=flags,n=normal(r),closed=bool(flags&1))
                if kind=="POLYLINE":
                    vs = [self.raw[v] for v in self.members(k,"VERTEX")]
                    require("AcDb2dPolyline" in r["100"] and all("AcDb2dVertex" in v["100"] for v in vs),
                            "unsupported legacy polyline")
                    obj.update(type="Polyline2D",z=num(r,30),v=[point(v)+[num(v,42)] for v in vs],
                               vertex_flags=[int(first(v,70,"0")) for v in vs],
                               smooth_surface_type=int(first(r,75,"0")))
                else:
                    vs = vertices(r)
                    bulges = r["42"] if any(map(float,r.get("42",[]))) else [0]*len(vs)
                    obj.update(z=num(r,38),v=[p[:2]+[float(bu)] for p,bu in zip(vs,bulges,strict=True)])
                arcs = {a["vertex_indices"][0]:a for a in ct.polyline_arcs(obj,steps)}
                for i in range(len(vs) if flags&1 else len(vs)-1):
                    if i in arcs:
                        w = arcs[i]
                        a,z = [tuple(map(Fraction,p)) for p in w["wcs"]]
                        yield full,"bulge",(Segment(a,z,Fraction(w["wcs_bulge"])),w["transform_error_bound"])
                    else:
                        a,z = [world(obj["v"][j][:2]+[obj["z"]]) for j in (i,(i+1)%len(vs))]
                        if a!=z:
                            yield full,"line",[a,z]
            elif kind in ("CIRCLE","ARC"):
                try:
                    circ = ct.circle_geometry(dict(n=normal(r),p=point(r),radius=num(r,40)),steps)
                except ValueError as exc:
                    self.issues.add((k,str(exc)))
                    continue
                if kind=="ARC":
                    a,z = map(math.radians,[num(r,50),num(r,51)])
                    x,y,w = point(r)
                    c = circ["wcs_center"]
                    p = world([x+num(r,40)*math.cos(a),y+num(r,40)*math.sin(a),w])
                    sign = math.prod(-1 if t["scale"][0]*t["scale"][1]<0 else 1 for t in steps)
                    circ["angle"] = [math.atan2(p[1]-c[1],p[0]-c[0]),sign,(z-a)%math.tau]
                yield full,"circle",circ
            elif kind not in ("BLOCK","ENDBLK","SEQEND","TEXT","ATTDEF","MTEXT"):
                self.issues.add((k,"unresolved_"+kind))

    @staticmethod
    def distance(p,piece):
        _,kind,c = piece
        if kind=="line":
            return ct.residual(p,c)[0]
        if kind=="bulge":
            err = ct.arc_contact(p,c[0])[0]
            bound = c[1]+math.ulp(err)
            require(not err-bound<=ct.CONTACT_EPSILON<err+bound,"insufficient contact precision")
            return err
        center = c["wcs_center"]
        if "angle" in c:
            a,d,z = c["angle"]
            rel = (d*(math.atan2(p[1]-center[1],p[0]-center[0])-a))%math.tau
            if rel>z:
                rad = c["wcs_radius"]
                return min(math.dist(p,[center[0]+rad*math.cos(t),center[1]+rad*math.sin(t),center[2]])
                           for t in (a,a+z*d))
        return ct.circle_distance(p,c)
