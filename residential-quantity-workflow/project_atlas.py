"""Candidate-only discovery from explicit local captures. See PROJECT-ATLAS.md."""
from collections import Counter, defaultdict
import hashlib
import math
from pathlib import Path
import re
from intake_index import stage, check

import contacts as ct
from cad_capture import _polygon_markers
from cad_dxf import Drawing, first, num, point, proxy, vertices
from dwelling_input import load
from project_legend import compact, device, legend_fields, legend_rows, material, normalize, symbols
from project_registration import register
from socket_budget import require


_ROLES = {
    "图例":"图例|图符说明|设备材料表", "说明":"说明|设计总则", "配电系统":"配电系统|供配电系统|配电干线",
    "定位":"定位|点位", "梁":"梁平法|梁配筋", "板":"板配筋|板图", "照明":"照明|灯具",
    "动力":"动力|插座", "弱电":"弱电|智能化", "消防":"消防|火灾报警|火灾自动报警|防火门",
    "防雷":"防雷|避雷|接闪", "接地":"接地|等电位", "强电":"强电|电力", "光伏":"光伏",
    "建筑":"建筑|建施", "结构":"结构|结施|配筋|基础", "目录":"目录|索引表",
}
_TYPES = {
    "图例":"图例|图符说明", "目录":"目录|图纸索引", "说明":"说明|设计总则",
    "系统":"系统|单线图|原理图", "平面":"平面|布置图|布置示意|定位图|标准楼?层动力图", "剖面":"剖面|剖视",
    "立面":"立面", "详图":"详图|大样|节点|安装图|放大图", "表":"材料表|线型表",
}
_NUM=r"[零〇一二三四五六七八九十百\d]+"
_ALIASES={
    "sheet":("图纸编号","图号","图纸号","图纸号码","图纸编码","DRAWINGNO","SHEETNO"),
    "title":("图名","图纸名称","图纸名","图纸标题","DRAWINGTITLE","SHEETTITLE"),
    "revision":("图纸版本","版次","版本","版本号","REVISION","REV"),
    "building":("单体名称","楼栋","栋号","子项名称","楼号"),
    "project_number":("工程编号","项目编号","PROJECTNO"),
    "project":("工程名称","项目名称","PROJECTNAME"),
    "floor":("楼层","楼层编号","层号","FLOOR","LEVEL"),
    "discipline":("专业","专业名称","图别"), "scale":("比例","图纸比例"), "unit":("单位","绘图单位"),
}
_KEYS={alias:key for key,values in _ALIASES.items() for alias in values}


def _norm(s):
    return "".join(normalize(s).split()).translate(str.maketrans("圖紙電層號築統裝說","图纸电层号筑统装说"))


def _number(s):
    if s.isdecimal():
        return int(s)
    digits=dict(zip("零〇一二三四五六七八九",[0,*range(10)]))
    for key,value in (("百",100),("十",10)):
        if key in s:
            a,b=s.split(key,1)
            if key in b:
                raise ValueError("malformed floor")
            return (_number(a) if a else 1)*value+(_number(b) if b else 0)
    return int("".join(str(digits[k]) for k in s))


def _floors(s):
    ranges=[]
    def span(m):
        ranges.append([_number(m[1]),_number(m[2])])
        return " "
    try:
        rest=re.sub(rf"({_NUM})(?:层|F)?[-至到~—]({_NUM})(?:层|F)",span,s)
        levels=[_number(k) for k in re.findall(rf"({_NUM})(?=层|F|[、,](?:{_NUM})(?:层|F))",rest)]
    except (KeyError, ValueError):
        levels,ranges=[],[]
    return dict(levels=levels,ranges=ranges,standard=bool(re.search("标准楼?层",s) and not re.search("非标准楼?层",s)),
                special=re.findall(r"非标准楼?层|屋顶层?|屋面|首层|地下[一二三四五六七八九十\d]*层?|避难层|转换层|设备层",s),
                applicability=None)


def classify(title):
    s=_norm(title or "")
    hits={k:m[0] for k,pattern in _ROLES.items() if (m:=re.search(pattern,s))}
    types=[k for k,pattern in _TYPES.items() if re.search(pattern,s)]
    roles=list(hits) or types
    return dict(title=title,normalized=s,role=roles[0] if roles else None,roles=roles,types=types,
                basis=hits,floors=_floors(s),reason=None if roles else "缺图名或无匹配词",
                status="candidate" if roles else "missing",review_required=True)


def _field(rows,derivation,force=False):
    values={r["value"] for r in rows}
    conflict=force or len(values)>1
    first_row=rows[0] if rows and not conflict else {}
    keys=("value","source","sheet","native_reference","location")
    options=[{k:r.get(k) for k in keys} for r in rows if r is not first_row]
    return dict(value=first_row.get("value"),status="conflict" if conflict else "candidate" if rows else "missing",
                source=first_row.get("source"),sheet=first_row.get("sheet"),
                native_reference=first_row.get("native_reference",[]),location=first_row.get("location"),
                derivation=derivation,alternatives=options,conflicts=["多项竞争"] if conflict else [],
                review_required=True)


def _records(data,encoding):
    # Keep pair alignment. Ignore 330 reactors inside balanced 102 groups.
    lines=iter(data.split(b"\n"))
    row={}
    depth=0
    codes = {}
    for key in lines:
        code = codes.get(key)
        if code is None:
            if not key.strip():
                continue
            code = str(int(key))
            if len(codes)<1024:
                codes[key] = code
        k=code
        value=next(lines,None)
        if value is None:
            raise ValueError("truncated DXF")
        if k=="0":
            require(depth==0,"unbalanced DXF control group")
            if "0" in row:
                yield row
            row={}
        if k=="102":
            v=value.strip()
            depth+=int(v.startswith(b"{"))-int(v.endswith(b"}"))
            require(depth>=0,"invalid DXF control group")
        if not depth and not (k=="330" and "100" in row and first(row,0)!="LAYOUT"):
            value = value.strip()
            row.setdefault(code,[]).append(value.decode() if value.isascii() else value.decode(encoding,"replace"))
    require(row=={"0":["EOF"]} and not depth,"incomplete DXF")


class _Index(Drawing):
    """Read-only text index. Reuse attribute, proxy and transform readers, not the executable dialect."""
    def __init__(self,data,version,encoding):
        self.raw,self.ch,self.defs,self.decoded={},defaultdict(list),{},{}
        self.issues=set()
        self.counts=Counter()
        self.refs=[]
        self.xdata=0
        seen=set()
        section=None
        for r in _records(data,encoding):
            check()
            kind = first(r,0)
            if kind=="SECTION":
                require(section is None,"nested DXF section")
                section=first(r,2)
                continue
            if kind=="ENDSEC":
                section=None
                continue
            if section not in ("TABLES","BLOCKS","ENTITIES","OBJECTS") or "5" not in r:
                continue
            h=first(r,5).upper()
            require(h not in seen and (len(r["5"])==1 or kind=="SORTENTSTABLE"),"duplicate DXF handle")
            seen.add(h)
            self.counts[kind]+=1
            self.xdata+=int("1001" in r)
            if kind=="BLOCK" and int(first(r,70,0))&12:
                self.refs.append(dict(native_reference=[h],block=first(r,2),path=first(r,1),
                                      overlay=bool(int(first(r,70))&8),status="unresolved"))
            if kind not in ("BLOCK_RECORD","BLOCK","INSERT","LWPOLYLINE","ATTRIB","TEXT","MTEXT",
                            "ACAD_PROXY_ENTITY","LAYOUT"):
                continue
            if kind!="LAYOUT" and len(r.get("330",()))!=1:
                self.issues.add((h,"ambiguous_owner"))
                continue
            if any("\ufffd" in v for k in ("1","2","3") for v in r.get(k,())):
                self.issues.add((h,"encoding_loss"))
                if kind in ("ATTRIB","TEXT","MTEXT"):
                    continue
            self.raw[h]=r
            self.ch[self.owner(h)].append(h)
            if kind=="BLOCK_RECORD":
                name=first(r,2).upper()
                require(name and name not in self.defs,"ambiguous block")
                self.defs[name]=h
            if kind=="ACAD_PROXY_ENTITY":
                val=proxy(r) if version=="AC1018" else None
                if val:
                    self.decoded[h]=val
                else:
                    self.issues.add((h,"unparsed_proxy"))
        require(section is None,"incomplete DXF section")
        self.model=self.defs.get("*MODEL_SPACE")
        self.entities=[]
        for h in self.ch.get(self.model,[]):
            r=self.raw[h]
            if r.get("67",["0"])!=["0"] or r.get("410",["Model"])!=["Model"]:
                self.issues.add((h,"foreign_layout"))
            elif not num(r,60):
                self.entities.append(h)


def _cell(db,h):
    obj=db.raw[h]
    if h in db.decoded:
        _,text,p,_=db.decoded[h]
    elif first(obj,0) in ("TEXT","MTEXT") and len(obj.get("1",[]))==1:
        text="".join(obj.get("3",[]))+first(obj,1)
        p=point(obj)
    else:
        return None
    return dict(native_reference=[db.owner(h),h],location=p,text=text,kind=first(obj,0))


def _contains(poly,p):
    sides=[(b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0])
           for a,b in zip(poly,poly[1:]+poly[:1])]
    return min(sides)>=0 or max(sides)<=0


def _rectangles(db,roots,layers):
    def walk(h,path,steps):
        r=db.raw[h]
        kind=first(r,0)
        if kind=="INSERT" and len(steps)<ct.MAX_DEPTH:
            if first(r,2).upper() not in db.defs:
                return
            definition=db.definition(h)
            if definition in path:
                return
            try:
                step=db.transform(h)
            except (ValueError,KeyError):
                db.issues.add((h,"unsupported_frame_transform"))
                return
            for k in db.ch[definition]:
                if not num(db.raw[k],60):
                    yield from walk(k,path+[h,definition],steps+[step])
        elif (kind=="LWPOLYLINE" and first(r,90)=="4" and int(first(r,70,0))&1
              and not any(map(float,r.get("42",[])))):
            try:
                corners=[ct.vector(ct._geometry._transform(p,steps)) for p in vertices(r)]
            except ValueError:
                return
            edges=[(b[0]-a[0],b[1]-a[1]) for a,b in zip(corners,corners[1:]+corners[:1])]
            lengths=[math.hypot(*d) for d in edges]
            if min(lengths)<=ct.CONTACT_EPSILON:
                return
            if any(abs(math.fsum((a*c,b*d)))>ct.CONTACT_EPSILON*lengths[j]
                   for j,((a,b),(c,d)) in enumerate(zip(edges,edges[1:]+edges[:1]))):
                return
            if any(math.hypot(edges[k][0]+edges[k+2][0],edges[k][1]+edges[k+2][1])
                   >ct.CONTACT_EPSILON for k in (0,1)):
                return
            yield dict(native_reference=path+[h],boundary=corners,size=lengths[:2])
    for h in roots:
        r=db.raw[h]
        if first(r,0)=="LWPOLYLINE" or (first(r,0)=="INSERT" and
                (first(r,8) in layers or re.search("图框|图签|BORDER|FRAME",first(r,2),re.I))):
            yield from walk(h,[db.owner(h)],[])


def _sheet(source,space,carrier,layer,p,metadata,frames,conflicts):
    unique={}
    native={}
    for key,values in metadata.items():
        if len(values)!=1:
            conflicts.append(dict(source=source,carrier=carrier,field=key,competing=values))
        else:
            unique[key]=values[0]["value"]
            native[key]=values[0]["native_reference"]
    title=unique.pop("title",None)
    candidates=[f for f in frames if all(all(_contains(f["boundary"],c) for c in other["boundary"])
                                         for other in frames)]
    border=candidates[0] if len(candidates)==1 else None
    if frames and not border:
        conflicts.append(dict(source=source,carrier=carrier,reason="competing frames"))
    return dict(**classify(title),source=source,space=space,layer=layer,native_reference=[space,carrier],
                location=p,frame=border,frame_status="candidate" if border else "unresolved",
                native=native,**{k:unique.get(k) for k in _ALIASES if k!="title"})


def _titles(db,source,space,roots,conflicts):
    groups={}
    directory=[]
    plain=[]
    cells=[]
    for h in roots:
        r=db.raw[h]
        if first(r,0)=="INSERT":
            attrs=defaultdict(list)
            for a in db.attributes(h):
                if a["v"] and not num(db.raw[a["h"]],60):
                    attrs[_norm(a["k"])].append(dict(value=a["v"],native_reference=[space,h,a["h"]]))
            if all(len(attrs.get(k,()))==1 for k in ("DWGNO","NAME","VERNO")):
                if attrs["DWGNO"][0]["value"]!="图号":
                    directory.append(dict(source=source,native_reference=[space,h],location=point(r),
                        sheet=attrs["DWGNO"][0]["value"],title=attrs["NAME"][0]["value"],
                        revision=attrs["VERNO"][0]["value"],attributes=dict(attrs)))
                continue
            metadata=defaultdict(list)
            for k,v in attrs.items():
                if k in _KEYS:
                    metadata[_KEYS[k]].extend(v)
            if "title" in metadata or "sheet" in metadata:
                groups[h]=metadata
        else:
            c=_cell(db,h)
            if c:
                cells.append(c)
                label=re.fullmatch(r"([^:：]{1,24})[:：]\s*(.+)",c["text"])
                if label and _norm(label[1]) in _KEYS:
                    plain.append((_KEYS[_norm(label[1])],dict(c,value=label[2].strip())))
    frames=list(_rectangles(db,roots,{first(db.raw[h],8) for h in groups}))
    sheets=[]
    for h,values in groups.items():
        r=db.raw[h]
        p=point(r)
        matched=[f for f in frames if any(math.dist(p,v)<=ct.CONTACT_EPSILON for v in f["boundary"])]
        sheets.append(_sheet(source,space,h,first(r,8),p,values,matched,conflicts))
    if plain:
        for f in frames:
            meta=defaultdict(list)
            for k,c in plain:
                if _contains(f["boundary"],c["location"]):
                    meta[k].append(c)
            if "title" in meta and "sheet" in meta:
                h=f["native_reference"][-1]
                sheets.append(_sheet(source,space,h,first(db.raw[h],8),f["boundary"][0],meta,[f],conflicts))
    return sheets,directory,cells

def _level(sheet,level):
    """A requested storey is never evidence. Evaluate title and explicit tag independently."""
    if not level.isdecimal():
        return "missing"
    hits=[]
    title=sheet["floors"]
    for item in [title,_floors(_norm(sheet["floor"] or "")+" ")]:
        if item["levels"] or item["ranges"]:
            hits.append(int(level) in item["levels"] or any(a<=int(level)<=b for a,b in item["ranges"]))
    if sheet["floor"] and len(hits)==int(bool(title["levels"] or title["ranges"])):
        return "conflict"
    if any(hits) and (not all(hits) or any(x for x in title["special"] if not x.startswith("非标准"))):
        return "conflict"
    return "candidate" if any(hits) else "missing"


def _index_file(db,record,atlas,selection):
    name=record["name"]
    record.update(layouts=[dict(id=h,name=r["1"][-1],record=db.owner(h))
                           for h,r in db.raw.items() if first(r,0)=="LAYOUT" and "1" in r],
                  model_space=db.model,counts=dict(db.counts),refs=db.refs,xdata=db.xdata,
                  decoded_proxy=len(db.decoded),issues={},sheets=[],frames=[])
    spaces=[db.model] if db.model else []
    spaces.extend(k for n,k in db.defs.items() if n.startswith("*PAPER_SPACE"))
    for owner in spaces:
        roots=db.entities if owner==db.model else [h for h in db.ch[owner] if not num(db.raw[h],60)]
        sheets,directory,cells=_titles(db,name,owner,roots,atlas["conflicts"])
        atlas["directory"].extend(directory)
        inserts=None
        for s in sheets:
            s["sha256"]=record["sha256"]
            atlas["sheets"].append(s)
            record["sheets"].append(s["sheet"])
            if not s["frame"]:
                continue
            record["frames"].append(s["frame"])
            if owner!=db.model:
                continue
            boundary=s["frame"]["boundary"]
            if inserts is None:
                inserts=[(h,point(db.raw[h])) for h in roots if first(db.raw[h],0)=="INSERT"]
            xs,ys,*_=zip(*boundary)
            x0,x1,y0,y1=min(xs),max(xs),min(ys),max(ys)
            def inside(p):
                return x0<=p[0]<=x1 and y0<=p[1]<=y1 and _contains(boundary,p)
            s["cells"]=[c for c in cells if inside(c["location"])]
            s["inserts"]=[h for h,pt in inserts if inside(pt)]
        if owner==db.model:
            _observations(db,atlas,sheets,selection)
    record["issues"]=dict(Counter(reason for _,reason in sorted(db.issues)))


def _observations(db,atlas,sheets,selection):
    views=[]
    for s in sheets:
        cells=s.pop("cells",[])
        inserts=s.pop("inserts",[])
        scope=dict(project=s["project"],building=s["building"],revision=s["revision"],
                   floor=None,layout=None,circuit=None,device=None,segment=None,material=None)
        for c in cells:
            text=c["text"]
            if "目录" in s["types"] and "图集目录" not in s["normalized"] and "线型表" not in s["normalized"]:
                cols=re.split(r"\s{2,}",text.strip(),maxsplit=2)
                if len(cols)>=2 and re.fullmatch(r"[A-Z][A-Z0-9._-]*\d",normalize(cols[0])):
                    atlas["directory"].append(dict(c,source=s["source"],sheet=cols[0],title=cols[1],
                                                   revision=None,remarks=cols[2:]))
            obs=dict(source=s["source"],sheet=s["sheet"],scope=scope,**c)
            parsed=material(text)
            if parsed["wires"] or parsed["conduits"] or parsed["reservation"]["observed"] or parsed["uncertain"]:
                atlas["materials"].append(dict(obs,**parsed))
            if re.search("弱电箱|电位|插座|开关|灯|空调|接线盒|配电箱|探测器|面板",compact(text)):
                atlas["rules"].append(dict(obs,parsed=device(text),applicability=None,review_required=True))
            if re.search("卫生间|阳台|厨房|楼梯|走道|设备平台|板厚|降板|标高|高差|完成面|层板底|标准层|镜像",text):
                atlas["spatial_notes"].append(dict(obs,applicability=None))
            if re.search("详见|参见|见图",text):
                atlas["references"].append(dict(obs,target=None,status="unresolved"))
        if ("图例" in s["types"] and s["unit"] and _norm(s["unit"]) in
                (("CM","厘米") if hasattr(db,"native_cm") else ("MM","毫米"))):
            atlas["legend"].extend(legend_rows(db,s,cells,inserts))
        if s["role"]=="定位":
            atlas["symbols"].extend(symbols(db,s,inserts))
        if ("平面" not in s["types"] or s["building"]!=selection["building"] or
                not (re.search("户内|住宅|住户",s["normalized"]) or s["floors"]["standard"])):
            continue
        candidates=[]
        for h in inserts:
            if first(db.raw[h],2).upper() not in db.defs:
                continue
            definition=db.definition(h)
            if not db.members(definition,"INSERT"):
                continue
            try:
                markers,rooms=_polygon_markers(db,h,{})
                if not markers:
                    continue
                tr=db.transform(h)
            except (ValueError,KeyError,IndexError):
                db.issues.add((h,"underlay_unresolved"))
                continue
            witnesses=[]
            layouts=set()
            for m in markers+rooms:
                world=ct.vector(ct._geometry._transform(m["local"],[tr]))
                if not _contains(s["frame"]["boundary"],world):
                    continue
                entry=dict(source=s["source"],sheet=s["sheet"],value=m["value"],origin=tr["insertion"],
                           native_reference=m["path"],location=m["local"],world=world,review_required=True)
                if m in markers:
                    layouts.add(m["value"])
                    atlas["markers"].append(entry)
                    witnesses.append(dict(path=m["path"][1:],local=m["local"]))
                elif re.search("卫生间|阳台|厨房|楼梯|走道|设备平台|前室|镜像|电梯|连廊",m["value"]):
                    atlas["room_markers"].append(entry)
            if witnesses and selection["layout"] in layouts and _level(s,selection["floor"])=="candidate":
                frame={k:s[k] for k in ("source","sheet","sha256","revision","project","project_number","discipline","building","unit")}
                if hasattr(db,"native_cm"):
                    frame.update(source_unit=s["unit"],unit="mm")
                candidates.append((dict(frame,**tr,instance=h,floor=selection["floor"],
                                        layout=selection["layout"]),witnesses))
        if candidates:
            views.append(candidates)
    for j,group in enumerate(views):
        if len(group)!=1:
            atlas["conflicts"].append(dict(reason="competing underlays",instances=[v for v,_ in group]))
            continue
        source,controls=group[0]
        for other in views[j+1:]:
            if len(other)!=1:
                continue
            target,checks=other[0]
            common=[p for p in controls if p in checks]
            atlas["registration"].append(register(source,[target],common))


def _inventory(path,atlas,selection,normalize_cm=None):
    with stage("read"):
        data=path.read_bytes()
    suffix=path.suffix.lower()
    record=dict(name=path.name,sha256=hashlib.sha256(data).hexdigest(),kind="unsupported",
                status="unsupported",version=None,layouts=None,model_space=None,units=None,
                frames=[],sheets=[],refs=None)
    if suffix==".dwg":
        record["kind"]="dwg"
        if re.fullmatch(rb"AC\d{4}",data[:6]):
            record["version"]=data[:6].decode()
    if suffix==".json":
        doc=load(path)
        require(hashlib.sha256(path.read_bytes()).hexdigest()==record["sha256"],"changed capture")
        if isinstance(doc,dict) and {"root","blocks","sha","errs"}<=doc.keys():
            if doc.get("role") in ("plan","detail"):
                if (doc.get("unit")!="mm" or any(doc.get(k)!=selection[k] for k in ("building","floor"))):
                    atlas["conflicts"].append(dict(source=path.name,reason="foreign wall scope"))
                    return record
                record["role"]=doc["role"]
            record.update(kind="walls",root=doc["root"],snapshot=doc["sha"],
                          status="partial" if doc["errs"] else "candidate")
    if suffix==".dxf":
        header=data[:data.find(b"ENDSEC")].replace(b"\r\n",b"\n")
        def var(name,key):
            v=re.findall(rb"\n\$"+name+rb"\n *"+key+rb"\n *([^\n]+)",header)
            return v[0].strip().decode("ascii") if len(v)==1 else None
        version=var(b"ACADVER",b"1")
        codepage=var(b"DWGCODEPAGE",b"3")
        record.update(kind="dxf",version=version,units=var(b"INSUNITS",b"70"),codepage=codepage)
        if version=="AC1021" or (version=="AC1018" and codepage=="ANSI_936"):
            with stage("dxf_atlas","正在解析图册 · "+path.name):
                db=_Index(data,version,"utf8" if version=="AC1021" else "gb18030")
            if normalize_cm and record["units"]=="5":
                normalize_cm(db)
                record["geometry_unit"]="mm"
            with stage("layers"):
                _index_file(db,record,atlas,selection)
            record.update(status="partial")
    return record


def _summarize(atlas,selection):
    sheets=atlas["sheets"]
    fields=atlas["fields"]
    by_number=defaultdict(list)
    by_title=defaultdict(list)
    for s in sheets:
        if s["sheet"]:
            by_number[_norm(s["sheet"])].append(s)
        if s["title"]:
            by_title[s["normalized"]].append(s)
    for matches in [*by_number.values(),*by_title.values()]:
        if len(matches)>1 and (len({s["revision"] for s in matches})>1 or
                               len({_norm(s["sheet"] or "") for s in matches})==1):
            atlas["conflicts"].append(dict(reason="competing sheets",
                candidates=[[s["source"],s["sheet"],s["title"],s["revision"]] for s in matches]))
    for row in atlas["directory"]:
        matches=by_number[_norm(row["sheet"])]
        row["status"]="missing" if not matches else "conflict"
        if len(matches)==1 and (_norm(row["title"]),row["revision"])==(
                matches[0]["normalized"],matches[0]["revision"]):
            row["status"]="candidate"
        elif len(matches)==1 and row["revision"] is None and _norm(row["title"])==matches[0]["normalized"]:
            row["status"]="revision_unconfirmed"
        elif matches:
            atlas["conflicts"].append(dict(directory=row["native_reference"],sheet=row["sheet"]))
        else:
            atlas["missing"].append(row["sheet"])
    for key in ("project","project_number","revision","building"):
        rows=[dict(s,value=s[key],native_reference=s["native"][key]) for s in sheets if s[key]]
        fields[key]=_field(rows,"图签原文 "+key,
                           key=="building" and bool(rows) and all(r["value"]!=selection[key] for r in rows))
    fields["layers"]=dict(frame=_field([dict(s,value=s["layer"]) for s in sheets if s["layer"]],
                                      "图签实例图层"))
    fields["legend"]=legend_fields(atlas["symbols"],atlas["legend"],_field)
    fields["layout"]=_field([m for m in atlas["markers"] if m["value"]==selection["layout"]],
                            "户型标记，未确认住户实例")
    level=selection["floor"]
    fields["floor"]=_field([dict(s,value=level,native_reference=s["native"].get("floor",s["native_reference"]))
                            for s in sheets if _level(s,level)=="candidate"],
                           "图名及楼层属性候选",any(_level(s,level)=="conflict" for s in sheets))
    for k in ("project","project_number","revision","building","layout","floor"):
        if fields[k]["status"]=="missing":
            atlas["missing"].append(k)
        elif fields[k]["status"]=="conflict":
            atlas["conflicts"].append(dict(field=k,reason="inconsistent or foreign selection"))
    return atlas


def _read_inventory(path,selection):
    from intake_index import survey
    from decimal import localcontext
    part = defaultdict(list)
    with survey(lambda text: None, None) as stages, localcontext() as ctx:
        ctx.prec=220
        part["files"].append(_inventory(path,part,selection))
    return dict(part),dict(stages)


def _read_levels(path,floor):
    from project_fields import level_rows
    from decimal import localcontext
    from time import perf_counter
    from dwelling_input import digest_file
    start=perf_counter()
    digest=digest_file(path)
    with localcontext() as ctx:
        ctx.prec=220
        try:
            rows=level_rows(path,floor)
        except (KeyError,TypeError,ValueError,IndexError,ArithmeticError):
            # Serial discovery records the precise failure under the original policy.
            rows=None
    require(digest_file(path)==digest,"layer input changed")
    return rows,perf_counter()-start,digest


def _parallel(paths,selection,atlas,cache):
    """Only approved single files. Combine independent fragments in original scan order."""
    import intake_index
    timings=cache["workers"]={}
    with stage("parallel_scan","正在并行解析已核原件、图层及标高表"):
        pool=intake_index.pool()
        large=sorted(paths,key=lambda p:-p.stat().st_size)
        tasks={p:pool.submit(_read_inventory,p,selection) for p in large}
        levels={p:pool.submit(_read_levels,p,selection["floor"]) for p in large
                if p.suffix.lower()==".dxf"}
        for p in paths:
            check()
            part,timings[p.name]=tasks[p].result()
            for field,rows in part.items():
                atlas[field].extend(rows)
            if p in levels:
                rows,timings[p.name]['layer_candidates'],digest=levels[p].result()
                require(digest==part['files'][0]['sha256'],'图层与图册原件不一致')
                if rows is not None:
                    cache['layers',p,selection['floor']]=rows
            with stage('merged','已完成图册及图层核查 · '+p.name):
                pass


def scan(input_path,building,floor,layout,*,normalize_cm=None):
    """Only explicit local files. No recursive lookup, dependencies or Xref opens."""
    require(isinstance(input_path,(list,tuple)) and input_path and
            all(type(x) is str and x.strip() for x in (building,floor,layout)),"invalid atlas selection")
    paths=sorted(map(Path,input_path),key=lambda p:p.name.casefold())
    require(len(set(p.name.casefold() for p in paths))==len(paths)
            and all(not p.is_symlink() and p.is_file() for p in paths),"duplicate or missing capture")
    selection=dict(building=building,floor=floor,layout=layout)
    atlas={key:[] for key in ("files sheets directory references markers room_markers registration legend "
                               "symbols materials rules spatial_notes missing conflicts").split()}
    atlas.update(version=1,fields={},selection=selection)
    import intake_index
    cache=intake_index.index()
    if (cache is not None and intake_index.parallel and normalize_cm is None
            and sum(p.stat().st_size for p in paths)>16*1024**2):
        _parallel(paths,selection,atlas,cache)
    else:
        for p in paths:
            atlas["files"].append(_inventory(p,atlas,selection,normalize_cm))
    return _summarize(atlas,selection)
