"""Chinese survey review, rebuilt on each submission. See WIZARD.md."""
from pathlib import Path
from collections import defaultdict
import re

from dwelling_input import floors, verify_table
from init_project import initialize, _inputs
from project_atlas import _level, _KEYS, _norm
from cad_dxf import Drawing, first, point, _records
from project_fields import level_rows
from project_fields import SOURCES, LABELS, TABLES
from residential_identity import description
from socket_budget import digest, key_of, require
from wizard_units import to_mm,drawing
from wizard_native import role, accepts_floor, position, hit, observe


VERSION = "residential-survey/1"


def preflight(project, *, choice_roles=(), devices_only=False, planar=False):
    """Report missing and mistyped *survey* dependencies together."""
    issues=[]
    def mapping(value):
        return value if type(value) is dict else {}
    def text(value):
        return type(value) is str and value.strip()==value and value.isprintable() and value

    project=mapping(project)
    settings=mapping(project.get("settings"))
    sources=mapping(project.get("sources"))
    for group,keys in ((settings,("building","floor","project_number","revision")),
                       (mapping(settings.get("layers")),("frame","device") if devices_only else ("frame","device","wire"))):
        for key in keys:
            if not text(group.get(key)):
                issues.append(LABELS[key]+"缺失、竞争或类型错误")
    for name,label in SOURCES.items():
        if planar and name in TABLES:
            continue
        src=mapping(sources.get(name))
        if not text(src.get("file")) or not digest(src.get("sha256")):
            issues.append("请补核"+label+"文件及采集摘要")
    if not digest(settings.get("dxf")) or settings.get("dxf")!=mapping(
            sources.get("electric")).get("sha256"):
        issues.append("电气文件与图册摘要不一致")
    for k,n in TABLES.items():
        if planar or k in choice_roles:
            continue
        refs=mapping(mapping(project.get("refs")).get(k))
        cells=refs.get("cells")
        if (type(cells) is not list or len(cells)!=n or
                not all(text(v) and re.fullmatch(r"[1-9A-F][0-9A-F]*",v)
                        for v in [refs.get("owner"),*cells]) or len(set(cells))!=n):
            issues.append(SOURCES[k]+"缺少唯一、完整的同组原生行")
    return issues


def _table_objects(path, db):
    """A model definition pair in BLOCKS does not belong to the table in ENTITIES."""
    section=None
    pair=[]
    active=None
    body=[]
    for r in _records(path.read_bytes()):
        kind=first(r,0)
        if kind=="SECTION":
            section=first(r,2)
        elif kind=="ENDSEC":
            require(active is None,"模型定义未闭合")
            section=None
        elif kind in ("BLOCK","ENDBLK"):
            require(section=="BLOCKS" and len(r.get("330",[]))==1,"模型定义所在节或归属错误")
            owner=first(r,330)
            if kind=="BLOCK":
                require(active is None and db.defs.get(first(r,2).upper())==owner,
                        "嵌套定义或名称与记录不一致")
                active=owner
            else:
                require(active==owner,"模型定义结束标记不匹配")
                active=None
            if owner==db.model:
                require(r.get("70",["0"])==["0"] and r.get("1",[""])==[""]
                        and (kind!="BLOCK" or (point(r)==[0,0,0] and
                             r.get("3",r["2"])==r["2"]==[first(db.raw[owner],2)])),
                        "模型定义含未支持的属性")
                pair.append(first(r,5))
        elif section=="ENTITIES" or first(r,5) in db.entities:
            require(section=="ENTITIES" and r.get("330")==[db.model],"层表混入其他空间或定义对象")
            body.append(first(r,5))
    require(len(pair) in (0,2) and set(pair+body)==set(db.entities),"模型定义或表格对象不完整")
    return body


def bind_table(path,pin,role_name,rows,settings,*,diagram=False):
    """Accept one explicitly labelled borderless document, never infer a sheet."""
    db=Drawing(path,pin)
    require(db.header["$INSUNITS"]=="4" and not db.issues and not db.omitted,
            "无框层表单位、可见性或布局不明确")
    require(role_name in TABLES and len(rows)==1 and rows==level_rows(path,settings["floor"])[role_name],
            "无框层表需要唯一的原生行")
    row=rows[0]
    require(row["owner"]==db.model and len(row["cells"])==TABLES[role_name]
            and set(row["cells"])<=set(db.entities),"层表不是同一模型空间的显式原始行")
    from wizard_evidence import survey_fields,other_rows
    survey_fields(db)
    fields={}
    body=_table_objects(path,db)
    siblings=other_rows(db,body,row,role_name,settings["floor"]) if diagram else {}
    if siblings:
        fields["other_rows"]=dict(text="其他楼层 "+ "、".join(siblings),references=siblings)
        excluded={h for group in siblings.values() for h in group}
        body=[h for h in body if h not in excluded]
    if diagram and settings.get("project") and len(body)==len(row["cells"])+1:
        rest=set(body)-set(row["cells"])
        if len(rest)==1:
            h,=rest
            header=db.raw[h]
            expected=" ".join(settings[k] for k in ("project","building","revision"))
            if (first(header,0)=="TEXT" and header.get("1")==[expected] and
                    all(db.raw[k].get("60",["0"])==["0"] and db.raw[k].get("330")==[db.model] and
                        first(db.raw[k],8)==first(header,8) for k in body)):
                fields["header"]=dict(text=expected,native_reference=[db.model,h],location=point(header))
                return dict(file=path.name,sha256=pin,identity=fields,frame=None,role=role_name,
                            review_role=True,unit_source="$INSUNITS",**row)
    for h in body:
        r=db.raw[h]
        require(r.get("330")==[db.model],"记录所属空间不唯一")
        if first(r,0)=="LINE" or (first(r,0)=="LWPOLYLINE" and first(r,70,"0")=="0"):
            continue
        require(first(r,0)=="TEXT" and len(r.get("1",[]))==1,"无框层表存在未核对的图形或属性")
        if h in row["cells"]:
            continue
        text=first(r,1)
        for cell in re.split("[；;]",text):
            m=re.fullmatch(r"([^:：]{1,24})[:：]\s*(.+)",cell.strip())
            key=_KEYS.get(_norm(m[1])) if m else None
            require(key in ("title","project_number","building","revision","floor","unit","project","sheet")
                    and key not in fields,"无框表含无归属文字、其他行或重复表头，需逐项标注工程编号、楼栋、版次、单位、图名")
            fields[key]=dict(value=m[2].strip(),text=text,native_reference=[db.model,h],location=point(r))
    required={"project_number","building","revision","unit","title"}
    require(required<=fields.keys() and all(fields[k]["value"]==settings[k]
            for k in ("project_number","building","revision"))
            and fields["unit"]["value"] in ("mm","MM","毫米"),"缺少明确的工程编号、楼栋、版次、单位或表名")
    if "floor" in fields:
        require(fields["floor"]["value"] in (settings["floor"],settings["floor"]+"F",settings["floor"]+"层"),
                "无框层表楼层不符")
    if "project" in fields:
        require(fields["project"]["value"]==settings.get("project"),"无框表项目名称不同")
    title=_norm(fields["title"]["value"])
    patterns={"section":r"建筑剖面(?:图|层高表|标高表)?",
              "structure":r"结构(?:层表|板标高表|标高表|板配筋图)",
              "check":r"(?:独立复核层表|(?:结构)?板标高复核表|结构标高复核表)"}
    require(re.fullmatch(patterns[role_name],title),"无框表标题与原始行作用不符")
    return dict(file=path.name,sha256=pin,identity=fields,frame=None,role=role_name,**row)


def _scope(d,issues,root,*,planar=False,diagram=False):
    selection=d["selection"]
    p=d["project"]
    a=d["atlas"]
    if any(f["kind"]=="dwg" for f in d["files"]):
        issues.append("DWG 已登记，请另行提供采集后的六份资料")
    count=3 if planar else 6
    if len(d["files"])!=count or len({f["sha256"] for f in d["files"]})!=count:
        issues.append("此调查需要六份相互独立的原始采集")
    electric=p["sources"]["electric"]["file"]
    cm=diagram and any(f["name"]==electric and f["units"]=="5" and
                       f.get("geometry_unit")=="mm" for f in a["files"])
    if any(f["kind"]=="dxf" and (f["units"]!=("5" if cm and f["name"]==electric else "4") or f["version"]!="AC1018"
            or f["codepage"]!="ANSI_936" or f.get("refs")) for f in a["files"]):
        issues.append("需无外参的 AC1018 中文 DXF，电图单位须与图签一致，层表须明确毫米")
    for f in a["files"]:
        if f["kind"]=="walls" and (not f.get("role") or not digest(f.get("snapshot"))):
            issues.append(f["name"]+" 需先核墙图角色、版本及适用层")
    if a["conflicts"] or a["missing"]:
        issues.append("图册存在冲突或缺项，请核对图号、所属工程、版本及选定楼层")
    if not d["axes"]:
        issues.append("建筑平面和详图缺少可对应的直墙")
    sheets={}
    all_sheets=a["sheets"]
    if not all(s["building"]==selection["building"] and s["project"] and
               s["project_number"]==p["settings"]["project_number"] and
               s["revision"]==p["settings"]["revision"] and s["unit"] in (("cm","CM","厘米") if cm and s["source"]==electric else ("mm","MM","毫米"))
               and _level(s,selection["floor"])=="candidate" and s["frame"]
               and s["frame_status"]=="candidate" for s in all_sheets):
        issues.append("请核对图签、楼栋楼层、图框和原图单位的适用范围")
    for row in a["directory"]:
        for note in row.get("remarks",[]):
            if re.search(r"层|[0-9]F",note) and not accepts_floor(note,selection["floor"]):
                issues.append("目录适用层冲突 "+row["sheet"])
    for name in ("定位","动力","楼层","图例","系统"):
        options=[s for s in all_sheets if s["source"]==electric and role(s)==name]
        if len(options)==1:
            sheets[name]=options[0]
        else:
            issues.append(f"{name}图需唯一，当前 {len(options)} 个候选")
    tables={}
    for key in (() if planar else TABLES):
        src=p["sources"][key]
        matches=[s for s in all_sheets if s["source"]==src["file"]]
        if not matches and src["file"] and d["tables"][key]:
            try:
                settings=dict(p["settings"],project=a["fields"]["project"]["value"])
                tables[key]=bind_table(root/src["file"],src["sha256"],key,d["tables"][key],settings,diagram=diagram)
            except (ValueError,KeyError,TypeError,ArithmeticError,IndexError) as exc:
                issues.append(SOURCES[key]+"无框层表待核 "+str(exc))
        elif len(matches)!=1:
            issues.append(SOURCES[key]+"的图签范围不唯一")
    if any(v.get("review_role") for v in tables.values()) and not all(
            tables.get(k,{}).get("review_role") for k in TABLES):
        issues.append("无框表头不一致，须同组复核三表角色")
    return sheets,tables


def _conflicts(d):
    groups=defaultdict(list)
    for path in d["conflicts"]:
        if path.startswith("/settings/legend/"):
            model,key=path.rsplit("/",2)[-2:]
            choices=[a["value"] for a in d["fields"][path]["alternatives"] if a.get("value")]
            groups[model].append(LABELS[key]+" "+" / ".join(choices))
    return [dict(title="图例待核 · "+model,object=model,detail="；".join(details))
            for model,details in groups.items()]


def _display(obs):
    for d in obs["devices"]:
        name=" / ".join(r["text"]+" "+r["parsed"]["design_note"] for r in d["legend_candidates"])
        x,y=d["local"]
        yield dict(title="图示设备 · "+d["model"],object=d["native_reference"][-1],
                   detail=f'{d["sheet"]} 局部坐标 ({x:.2f}, {y:.2f}) mm  '+(name or "图例待核"))
    for line in obs["lines"]:
        yield dict(title="动力原线 · "+(line["circuit"] or "待核"),
                   object=line["native_reference"][-1],
                   detail=f'{line["sheet"]}  {line["layer"]}  {len(line["world"])-1} 段  未签发')
    for row in obs["rows"]:
        yield dict(title="系统回路 · "+row["label"],object=row["label"],
                   detail=row["sheet"]+"  "+"  ".join(c["text"] for c in row["cells"]))


def _questions(d,obs,*,planar=False):
    def question(key,title,detail,label):
        return dict(id=key,title=title,detail=detail,options=[dict(id="confirm",label=label)])
    s=d["selection"]
    if planar or all(v["file"] for v in d["project"]["sources"].values()):
        files="、".join(SOURCES[k]+" "+v["file"] for k,v in d["project"]["sources"].items() if v["file"])
        yield question("sources","核对资料范围",files,
                       f'确认 {s["building"]} {s["floor"]} 层 {s["layout"]} 户型的'+("三份" if planar else "六份")+"资料")
    for k,rows in d["tables"].items():
        if len(rows)>1:
            yield dict(id="table/"+k,title="选取"+SOURCES[k],detail="请核对原图位置，同值不代表同一来源",
                       options=[dict(id=str(i),label=" ".join(row["texts"])+"  坐标 "+
                                     ", ".join(row["location"][0])) for i,row in enumerate(rows,1)])
    if obs:
        levels="；".join(SOURCES[k]+" "+" ".join(rows[0]["texts"]) if len(rows)==1
                         else SOURCES[k]+" 待选原图行" for k,rows in d["tables"].items())
        titles="、".join(s["sheet"]+" "+s["title"] for s in obs["sheets"].values())
        for k,proof in obs.get("borderless_tables",{}).items():
            titles+="；无框"+SOURCES[k]+" "+" ".join(v["text"] for v in proof["identity"].values())
        if obs.get("conversion"):
            titles+="。电图以厘米绘制，按 1 厘米等于 10 毫米换算，图签比例不参与"
        if obs.get("wall_review"):
            titles+="。三表仅有工程名、楼栋、版本，缺明确表名和工程编号。按原行和单位核对角色，标高不参与计量"
        yield question("placement","核对图幅和层表",titles+
                       "。"+("未选三表，标高未知" if planar else levels),
                       "仅按平面图示调查" if planar else "确认图幅和三表用于本层调查")
        poly=obs["views"]["定位"]["polygon"]
        paired=obs["registration"]["动力"]
        yield question("views","核对户界与设备同位关系",
                       f'户界 {poly} mm，{len(obs["walls"])} 段共同直墙。动力图'
                       +("有镜像" if paired["mirror"] else "无镜像")+
                       f'。户箱 {obs["panel"]["panel"]}，户内 {len(obs["devices"])} 个图符。',
                       ("核对闭墙和户型标记，按定位与动力图同位图符计件，楼层图只核户箱" if obs.get("wall_review") else "确认同户同组图示，临界点除外"))
        entries=[v["model"]+" → "+r["text"]+" "+r["parsed"]["design_note"]
                 +("，子块属性 "+v["child"] if v["child"] else "")
                 for v in obs["devices"] for r in v["legend_candidates"]]
        yield question("legend","批量复核图例和样例属性","；".join(dict.fromkeys(entries)),
                       "记录图例原文，保留冲突与例外待核")
    conflicts=_conflicts(d)
    if conflicts:
        yield question("conflicts","批量隔离竞争图例","；".join(c["title"]+" "+c["detail"] for c in conflicts),
                       "保留全部竞争项，不作自动选用")


def _drawing_layers(root,d):
    """Only offer an observed layer. Cross-view and leader checks still apply."""
    p=d["project"]
    src=p["sources"]["electric"]
    layers=p["settings"]["layers"]
    if not src["file"] or d["issues"]:
        return
    if not layers.get("device"):
        values={r["layer"] for r in d["atlas"]["symbols"] if r["source"]==src["file"]}
        if len(values)==1:
            layers["device"],=values
    if not layers.get("wire"):
        db=drawing(root/src["file"],src["sha256"])
        paths=[db.raw[h] for h in db.entities if first(db.raw[h],0) in ("LINE","LWPOLYLINE")]
        values={first(r,8).split("$")[-1] for r in paths}
        if len(values)==1 and all(r.get("330")==[db.model] and len(r.get("8",[]))==1 for r in paths):
            layers["wire"],=values


def _compile(root,selection,*,intake=False,diagram=False,walk=False):
    root=Path(root)
    d=initialize(root,selection,normalize_cm=to_mm if diagram else None)
    p=d["project"]
    choices={k:rows for k,rows in d["tables"].items() if len(rows)>1}
    if diagram:
        _drawing_layers(root,d)
    missing_wire=intake and not p["settings"]["layers"].get("wire")
    planar=(diagram and len(d["files"])==3 and
            {f["name"] for f in d["files"]}=={p["sources"][k]["file"] for k in ("plan","detail","electric")}
            and not any(p["sources"][k]["file"] for k in TABLES))
    issues=preflight(p,choice_roles=choices,devices_only=missing_wire,planar=planar)+d["issues"]
    sheets,tables=_scope(d,issues,root,planar=planar,diagram=diagram)
    obs=None
    if not issues:
        try:
            obs=observe(root,d,sheets,devices_only=missing_wire,wall_review=any(t.get("review_role") for t in tables.values()))
            if tables:
                obs["borderless_tables"]=tables
            if not choices:
                verified=None if planar else _levels(root,p,devices_only=missing_wire)
                obs["levels"]=None if obs.get("wall_review") else verified
            if sheets["动力"]["unit"] in ("cm","CM","厘米"):
                obs["conversion"]=dict(source_unit="cm",to_mm="10",source=p["sources"]["electric"],
                    authority="INSUNITS=5 + all electrical title units + matching wall captures")

        except (ValueError,KeyError,TypeError,ArithmeticError,IndexError) as exc:
            issues.append("原始资料暂不能唯一定位或交叉验证，请核对 "+str(exc))
            obs=None
    if issues and diagram and p["sources"]["electric"]["file"] and len(d["atlas"]["markers"])>=3:
        from wizard_instances import observe_instances
        try:
            independent=observe_instances(root,d,walk=walk)
            independent["issues"].extend("整册待核 · "+v for v in issues)
            obs,issues,choices=independent,[],{}
        except (ValueError,KeyError,TypeError,ArithmeticError,IndexError) as exc:
            issues.append("独立图示件未取得完整对应 "+str(exc))
    require(_inputs(root)[1]==d["files"],"资料已变化，请重新生成审核选项")
    if obs and obs.get("manual_pieces"):
        from wizard_instances import preview as instance_preview
        questions=instance_preview(obs,selection)
    else:
        questions=list(_questions(d,obs,planar=planar)) if p["sources"]["electric"]["file"] else []
    display=_conflicts(d)
    if obs:
        display.extend(_display(obs))
    result=dict(version=VERSION,selection=selection,questions=questions,display=display,
                issues=issues,counts=d["status_counts"],quantity_allowed=False,
                files=d["files"],pending=obs["issues"] if obs else [])
    if obs and obs.get("manual_pieces"):
        result["groups"]=obs["instance_choices"]
        result["context"]=dict(markers=obs["views"]["定位"]["markers"],walls=obs["wall_context"])
    if intake:
        result.update(fields=d["fields"],sheets=d["atlas"]["sheets"],
                      inventory=d["atlas"]["files"],directory=d["atlas"]["directory"])
    if walk:
        from wizard_discovery import describe
        result["discovery"]=describe(d)
    result["token"]=key_of([result,p,obs,choices])
    return result,p,obs,choices


def _levels(root,p,*,devices_only=False):
    require(not preflight(p,devices_only=devices_only),"调查配置缺少完整层表")
    data=floors({k:root/v["file"] for k,v in p["sources"].items()},p["refs"],p["settings"]["floor"])
    verify_table(data["cells"]["structure"],data["cells"]["check"])
    return data


def preview(root,selection):
    return _compile(root,selection)[0]


def survey(root,selection,token,answers,reviewer):
    return _review(root,token,answers,reviewer,_compile(root,selection))


def _review(root,token,answers,reviewer,compiled,*,direct=False):
    require(type(answers) is dict and all(type(k) is str and type(v) is str
            for k,v in answers.items()),"请从本次审核列表选择")
    require(not answers or description(reviewer),"请填写审核人")
    require(type(token) is str and type(reviewer) is str,"请提供本批次和审核人")
    result,p,obs,choices=compiled
    selection=result["selection"]
    require(result["token"]==token,"资料、户型或审核批次变化，请重新核对")
    options={q["id"]:{v["id"] for v in q["options"]} for q in result["questions"]}
    require(all(k in options and v in options[k] for k,v in answers.items()),"存在无效或过期的审核选项")
    review=dict(reviewer=reviewer if answers else None,answers=answers,token=token)
    result.update(status="pending",project=None,devices=[],lines=[],rows=[],review=review,
                  formal_quantity=None,purchase_quantity=None)
    for k,rows in choices.items():
        if "table/"+k in answers:
            row=rows[int(answers["table/"+k])-1]
            p["refs"][k]={f:row[f] for f in ("cells","owner")}
            review.setdefault("selected_rows",{})[k]=row
    if "conflicts" in answers:
        review["isolated"]=[v for v in result["display"] if v["title"].startswith("图例待核")]
    if result["issues"] or obs is None:
        return result
    if direct:
        require(not answers and not reviewer,"自动识别不得附带代答")
        if (obs.get("manual_pieces") or choices or (result.get("policy") not in ("diagram-v2","diagram-v3") and
                (result["pending"] or result["counts"].get("conflict")))):
            result["issues"].append("存在候选竞争或待核项，请先进行中文复核")
            return result
    for q in result["questions"]:
        if not direct and q["id"] not in answers:
            result["issues"].append("尚未确认 "+q["title"])
    if result["issues"]:
        return result
    if choices:
        try:
            obs["levels"]=_levels(Path(root),p,devices_only=not obs["lines"])
        except (ValueError,KeyError,ArithmeticError,IndexError) as exc:
            result["issues"].append("原始三表行不一致，请重新选取 "+str(exc))
            return result
        require(_inputs(Path(root))[1]==result["files"],"层表来源发生变化")
    if obs.get("manual_pieces"):
        from wizard_instances import select
        select(obs,answers)
        result["display"].extend(_display(obs))
        result.pop("groups")
        result.pop("context")
    for key in ("devices","lines","rows"):
        result[key]=obs.pop(key)
    project=dict(version=VERSION,selection=selection,sources=p["sources"],refs=p["refs"],
                 project_number=p["settings"]["project_number"],revision=p["settings"]["revision"],
                 layers=p["settings"]["layers"],review=review,evidence=obs,
                 rules=None,quantity_allowed=False)
    result.update(status="surveyed",project=project)
    return result
