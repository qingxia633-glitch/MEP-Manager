"""Observe native project expressions. No applicability or measurement grants."""
import re
import unicodedata

from cad_dxf import first, point
import installation_evidence as installation
from legend_material import material, drawing_text, scope_restricted


def normalize(s):
    return unicodedata.normalize("NFKC",s).upper().replace("×","X")


def compact(text):
    return re.sub(r"\s+","",drawing_text(text))


# Compound hosts are explicit relationships, never inferred by two nearby words.
_NOUN=re.compile("等电位(?:联结)?(?:端子)?箱|弱电箱|配电箱|接线盒|暗盒|底盒|插座|开关|探测器|灯具?")
_CONTEXT=re.compile("图例|回路|配管|电源线|出线|统计|安装高度|大样|接线图|布置图|系统图|示意|保护盖|应带|详见|孔洞|说明")
_HOLD=re.compile("不(?!锈钢)|非|未|无须|禁|拆|除外|暂|预留|备用|待定|冲突|改为|改成|仅供|后装|停用|[?]")


def restriction(text):
    value=compact(text)
    return bool(_HOLD.search(value)) or scope_restricted(value)


def semantics(name,note=""):
    """Separate the named object, its modifiers and related objects in a note."""
    text=compact(name)
    context=compact(note)
    host=re.search(r"弱电箱内(?:独立)?(?:强电)?(?:五孔(?:暗装)?(?:插座)?|电源|插座)",text)
    main=text if not host else text[:host.start()]+"插座"+text[host.end():]
    nouns=["灯具" if v=="灯" else "等电位箱" if "等电位" in v else v for v in _NOUN.findall(main)]
    other=_NOUN.findall(context)
    if len(nouns)>1 or re.search("组合|多联面板",text):
        state="compound"
    elif restriction(text+context) or other:
        state="review"
    elif _CONTEXT.search(text):
        state="context"
    else:
        state="single" if nouns else "unknown"
    return dict(entity=nouns[0] if len(nouns)==1 else None,entities=nouns,status=state,
                host="弱电箱" if host else None,
                space=re.findall("卫生间|厨房|客厅|卧室|阳台|走道|楼梯间|弱电间|车库|机房|床头柜?",text),
                service=re.findall("空调|洗衣机|冰箱|油烟机|热水器|壁挂炉|电视|检修|应急|照明",text),
                protection=re.findall(r"IP\d\d|防水|防尘|防溅|密闭|防潮|安全型",text+context),
                mounting=re.findall("暗装|明装|嵌墙|壁装|壁挂(?!炉|采暖|空调)|吊装|吸顶|落地|嵌入",text+context),
                specific_position=None,physical_port=None,assembly=None)


def device(name,note=""):
    s=drawing_text(name+" "+note)
    subject=semantics(name,note)
    poles=[]
    for token in re.findall(r"([单一二三四双\d]+(?:[、/][一二三四\d]+)*)(?:极|P(?![A-Z]))",s):
        poles.extend(re.split("[、/]",token))
    purposes=[p for p in ("普通","床头","厨房","空调","洗衣机","冰箱","油烟机","热水器","壁挂炉")
              if p in compact(name) and subject["entity"]=="插座"]
    if re.search("弱电箱(?:内)?(?:独立)?(?:强电)?电源",s):
        purposes.append("弱电箱电源")
    if "五孔" in s and subject["entity"]=="插座" and not purposes:
        purposes.append("五孔")
    return dict(name=name,design_note=note,semantic=subject,voltage=re.findall(r"(\d+(?:\.\d+)?)\s*V(?![A-Z])",s),
                current=re.findall(r"(\d+(?:\.\d+)?)\s*A(?![A-Z])",s),poles=poles,purpose=purposes,
                installation_height=re.findall(r"(\d+(?:\.\d+)?\s*(?:MM|M|米))(?![A-Z])",s),
                mounting=re.findall("暗装|明装|嵌墙|壁装|壁挂(?!炉|采暖|空调)|吊装|吸顶|落地|嵌入",compact(s)),
                reference=re.findall("底边|顶边|下缘|上缘|中心|距地|完成面|板底|底部",s),
                protection=re.findall(r"IP\d\d|防水|防尘|防溅|密闭|防潮|安全型",s),
                device_type=subject["entities"])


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
    def symbols_at(x,y):
        return [(h,p,tags) for h,p,tags in samples if tags and 0<x-p[0]<1700 and abs(p[1]-y)<440]

    def separate_sample(cell, left):
        # A bare faceplate name can head its own adjacent legend column.
        # Do not discard instructions, competing symbols or unbound cells.
        if len(left)!=1 or not re.fullmatch(r"[一二三四五六七八九\d]+孔插座",compact(cell["text"])):
            return False
        near=symbols_at(*cell["location"][:2])
        return len(near)==1 and near[0][0]!=left[0]["h"] and near[0][2]!=left[0]["tags"]

    for c in cells:
        label=c["text"].strip()
        info=device(label)
        if not info["device_type"] and not info["purpose"]:
            continue
        x,y=c["location"][:2]
        choices=[dict(h=h,tags=tags,attributes=db.attributes(h),location=p)
                 for h,p,tags in symbols_at(x,y)]
        if not choices:
            continue
        related=[z for z in cells if abs(z["location"][1]-y)<150]
        ratings=[z for z in related if 0<z["location"][0]-x<6000 and
                 re.search(r"\d\s*(?:A|V|W|安|伏|瓦)",normalize(z["text"]))]
        mounting=[z for z in related if 10000<z["location"][0]-x<18000
                  and (installation.relevant(z["text"]) or "敷设" in z["text"])
                  and not separate_sample(z,choices)]
        exceptions=[z for z in related if 0<z["location"][0]-x<18000 and
                    z not in ratings+mounting and restriction(z["text"])]
        note=" ".join(z["text"].strip() for z in ratings+mounting+exceptions)
        parsed=device(label,note)
        conflict=(parsed["semantic"]["status"]!="single" or len(choices)>1 or len(ratings)>1
                  or not installation.consistent([label]+[v["text"] for v in ratings+mounting]))
        yield dict(**c,source=sheet["source"],sheet=sheet["sheet"],samples=choices,
                   exceptions=exceptions,ratings=ratings,mounting_cells=mounting,parsed=parsed,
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
        conflict=len(matches)!=1 or any(r["status"]=="conflict" for r,_ in matches) or any(d["status"]=="conflict" for d in fields.values())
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
