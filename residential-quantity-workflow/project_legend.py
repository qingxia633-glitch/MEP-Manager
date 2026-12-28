"""Observe native project expressions. No applicability or measurement grants."""
import re
import unicodedata

from cad_dxf import first, point


def normalize(s):
    return unicodedata.normalize("NFKC",s).upper().replace("×","X")


# Keep model modifiers verbatim. Never infer a bare model from an unknown family.
_WIRE=re.compile(r"(?<![A-Z0-9-])((?:(?:WDZ[A-D]?N?|NH|ZR)-)?(?:BYJ|BVR|BV|RVV|RYJS|RVS|YJY|YJV))"
                 r"(?![A-Z])(?:[- ]*([1-9]\d*)\s*[X*]\s*(\d+(?:\.\d+)?)(?![\d.]))?")
_PIPE=re.compile(r"(?<![A-Z])(?:[1-9]\d*\s*[X*]\s*)?(PVC|RPE|JDG|PC|SC)\s*[-Φ]?\s*([1-9]\d*)(?![.0-9A-Z])")
_LAYING=re.compile(r"(?<![A-Z0-9])(?:CC|FC|WC|WS|CT|CE|SCE|WE|F|BE|BC)(?![A-Z0-9])")
_CIRCUIT=re.compile(r"(?<![A-Z0-9])((?:W[A-Z]{0,3}|LA|AL|LP)[-]?[1-9]\d*)(?![A-Z0-9])")


def material(text):
    s=normalize(text)
    wires=[dict(model=m,count=int(n) if n else None,section=sec or None)
           for m,n,sec in _WIRE.findall(s)]
    pipes=[dict(model=m,diameter=d) for m,d in _PIPE.findall(s)]
    return dict(raw=text,wires=wires,conduits=pipes,circuits=_CIRCUIT.findall(s),
                laying=_LAYING.findall(s),reserved="预留" in s or "空管" in s,
                multiple=len(wires)>1 or len(pipes)>1,eligible=False,review_required=True)


def device(name,note=""):
    s=normalize(name+" "+note)
    poles=[]
    for token in re.findall(r"([单一二三四双\d]+(?:[、/][一二三四\d]+)*)(?:极|P(?![A-Z]))",s):
        poles.extend(re.split("[、/]",token))
    purposes=[p for p in ("普通","床头","厨房","空调","洗衣机","冰箱","油烟机","热水器","壁挂炉")
              if p in s and "插座" in s]
    if re.search("弱电箱(?:内)?(?:独立)?(?:强电)?电源",s):
        purposes.append("弱电箱电源")
    if "五孔" in s and "插座" in s and not purposes:
        purposes.append("五孔")
    return dict(name=name,design_note=note,voltage=re.findall(r"(\d+(?:\.\d+)?)\s*V(?![A-Z])",s),
                current=re.findall(r"(\d+(?:\.\d+)?)\s*A(?![A-Z])",s),poles=poles,purpose=purposes,
                installation_height=re.findall(r"(\d+(?:\.\d+)?\s*(?:MM|M|米))(?![A-Z])",s),
                mounting=re.findall("暗装|明装|嵌墙|壁装|吊装|吸顶|落地|嵌入",s),
                reference=re.findall("底边|顶边|下缘|上缘|中心|距地|完成面|板底|底部",s),
                protection=re.findall(r"IP\d\d|防水|防尘|防溅|密闭|防潮|安全型",s),
                device_type=re.findall("插座|开关|灯具?|配电箱|弱电箱|接线盒|等电位(?:联结)?(?:端子)?箱",name))


def symbols(db, sheet, inserts):
    """Expose raw model and nested identity separately from the symbol meaning."""
    for h in inserts:
        tags=db.tags(h)
        nested=[]
        if first(db.raw[h],2).upper() in db.defs:
            nested=db.members(db.definition(h),"INSERT")
        children=[db.tags(k) for k in nested]
        child=children[0] if len(children)==1 else {}
        label=tags.get("$TEXT$")
        model=tags.get("A") or child.get("$TEXT$")
        if label and label=="DD":
            model=label
        if not model:
            continue
        layer=first(db.raw[h],8).split("$")[-1]
        path=[db.model,h]
        detail=None
        if child:
            detail=path+[db.definition(h),nested[0]]
        yield dict(source=sheet["source"],sheet=sheet["sheet"],native_reference=path,
                   location=point(db.raw[h]),attributes=db.attributes(h),layer=layer,
                   child_path=detail,child=child.get("A"),visible=child.get("$TEXT$"),
                   nested_count=len(children),model=model,signature=tags,
                   child_attributes=db.attributes(nested[0]) if child else [])


def legend_rows(db,sheet,cells,inserts):
    """Same windows as cad_capture._legend. Keep every competing row for review."""
    samples=[(h,point(db.raw[h]),db.tags(h)) for h in inserts]
    for c in cells:
        label=c["text"].strip()
        info=device(label)
        if not info["device_type"] and not info["purpose"]:
            continue
        x,y=c["location"][:2]
        choices=[dict(h=h,tags=tags,attributes=db.attributes(h),location=p)
                 for h,p,tags in samples if tags and 0<x-p[0]<1700 and abs(p[1]-y)<440]
        if not choices:
            continue
        related=[z for z in cells if abs(z["location"][1]-y)<150]
        ratings=[z for z in related if 0<z["location"][0]-x<6000 and
                 re.search(r"\d\s*(?:A|V|W|安|伏|瓦)",normalize(z["text"]))]
        mounting=[z for z in related if 10000<z["location"][0]-x<18000
                  and re.search(r"装|距地|完成面|下缘|上缘|安装|敷设|吊|壁|嵌|吸顶",z["text"])]
        note=" ".join(z["text"].strip() for z in ratings+mounting)
        parsed=device(label,note)
        # Separate columns for reference height and mounting method are complementary.
        complementary=(len(mounting)==2 and len(parsed["installation_height"])==1
                       and len(parsed["mounting"])==1 and
                       any(not device("",v["text"])["mounting"] for v in mounting))
        conflict=(len(choices)>1 or len(ratings)>1 or len(parsed["installation_height"])>1
                  or ("明装" in parsed["mounting"] and "暗装" in parsed["mounting"])
                  or (len(mounting)>1 and not complementary))
        yield dict(**c,source=sheet["source"],sheet=sheet["sheet"],samples=choices,
                   ratings=ratings,mounting_cells=mounting,parsed=parsed,
                   status="conflict" if conflict else "candidate",
                   review_required=True)


def legend_fields(models,rows,field):
    """Candidate signatures only. No category, kind, installation or part defaults."""
    def observed(item,key,path,attrs,tag):
        values=[x["h"] for x in attrs if x["k"]==tag]
        return dict(item,value=item[key],native_reference=path+values)

    out={}
    for key in sorted({m["model"] for m in models}):
        group=[m for m in models if m["model"]==key]
        fields=out[key]={}
        fields["layer"]=field([dict(m,value=m["layer"].split("-")[-1]) for m in group],
                              "定位图块实例图层后缀")
        for k,tag in (("child","A"),("visible","$TEXT$")):
            values=[observed(m,k,m["child_path"],m["child_attributes"],tag) for m in group if m[k]]
            if values:
                fields[k]=field(values,"定位图唯一子块属性 "+tag)
        matches=[]
        for m in group:
            sig=m["child"] or m["signature"].get("A")
            display=m["visible"] if m["child"] else m["signature"].get("$TEXT$")
            if not sig or m["nested_count"]>1:
                continue
            for row in rows:
                if row["source"]!=m["source"]:
                    continue
                for sample in row["samples"]:
                    tags=sample["tags"]
                    if (tags.get("A")==sig and tags.get("$TEXT$")==display
                            and (row,sample) not in matches):
                        matches.append((row,sample))
        if not matches:
            continue
        conflict=len(matches)!=1 or any(d["status"]=="conflict" for d in fields.values())
        fields["text"]=field([dict(r,value=r["text"].strip()) for r,_ in matches],
                             "同文件图例列及样例属性候选",conflict)
        ratings=[dict(z,source=r["source"],sheet=r["sheet"],value=z["text"].strip())
                 for r,_ in matches for z in r["ratings"]]
        if ratings:
            fields["rating"]=field(ratings,"同排规格",conflict or len(ratings)>1)
        if "child" not in fields:
            for k,tag in (("sample","A"),("sample_text","$TEXT$")):
                vals=[dict(r,value=s["tags"][tag],native_reference=[s["h"],a["h"]],location=s["location"])
                      for r,s in matches for a in s["attributes"] if a["k"]==tag and a["v"]]
                if vals:
                    fields[k]=field(vals,"样例属性 "+tag,conflict)
    return out
