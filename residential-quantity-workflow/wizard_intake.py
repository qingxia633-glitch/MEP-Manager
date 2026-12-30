"""Source-rebuilt single-household drawing components. See WIZARD.md."""
from decimal import Decimal, localcontext
from itertools import pairwise
import math
import os
import re
import secrets
import time

from wizard_units import drawing
from cad_dxf import first, vertices, normal, num
from contacts import CONTACT_EPSILON, residual
from delivery_integrity import publish,check
from dwelling_input import load
from init_project import _inputs
from legend_material import drawing_text, material, scope_restricted
from residential_identity import description, private_name
from socket_budget import key_of, require
import wizard

VERSION = 'residential-intake/1'
ERRORS = (KeyError, IndexError, ValueError, TypeError, ArithmeticError)


def detect(root):
    """Hints from user-selected files only. The actual survey revalidates each choice."""
    from project_atlas import _KEYS, _norm
    values={k:set() for k in ('building','floor','layout')}
    markers=set()
    issues=[]
    drawing_files=[]
    diagnostics=[]
    paths,files=_inputs(root)
    for path,f in zip(paths,files):
        try:
            if f['kind']=='dwg':
                with path.open('rb') as stream:
                    code=stream.read(6)
                ver=code.decode() if re.fullmatch(rb'AC\d{4}',code) else '文件头无法识别'
                from pathlib import Path
                import shutil
                core=any((Path(r'C:\Program Files\Autodesk')/f'AutoCAD {yr}'/'accoreconsole.exe').is_file()
                         for yr in range(2018,2028)) or bool(shutil.which('accoreconsole.exe'))
                oda=bool(shutil.which('ODAFileConverter.exe')) or Path(
                    r'C:\Program Files\ODA\ODAFileConverter\ODAFileConverter.exe').is_file()
                drawing_files.append(dict(file=path.name,header=ver,sha256=f['sha256'],converted=False,
                                          core_detected=core,oda_detected=oda,proxy_support=None))
                detected='、'.join(x for x,ok in [('AutoCAD 核心控制台',core),('ODA 工具',oda)] if ok)
                issues.append(path.name+' · '+ver+' · '+('检测到 '+detected if detected else '未检测到本机转换工具')+
                    '。未自动转换，天正代理完整性未知。请用授权 CAD 将副本另存为中文 AC1018 毫米 DXF，核对图层、颜色、文字、图块及几何后重新导入。')
            elif f['kind']=='json':
                doc=load(path)
                if doc.get('role') in ('plan','detail'):
                    for k in ('building','floor'):
                        values[k].add(doc.get(k))
            else:
                # A file can be indexed without being an executable electrical drawing.
                with path.open('rb') as handle:
                    header=handle.read(65536).replace(b'\r\n',b'\n').split(b'ENDSEC')[0]
                versions=re.findall(rb'\n\$ACADVER\n *1\n *(AC\d+)\n',header)
                units=re.findall(rb'\n\$INSUNITS\n *70\n *(\d+)\n',header)
                info=dict(file=path.name,version=versions[0].decode() if len(versions)==1 else None,
                          units=units[0].decode() if len(units)==1 else None,sha256=f['sha256'],state='待核')
                diagnostics.append(info)
                if info['version']=='AC1021':
                    info['state']='仅编制图册索引，请核对单位和层表'
                    continue
                db=drawing(path,f['sha256'])
                info['state']='可调查，计量范围另核'
                styles={first(r,2) for r in db.raw.values() if first(r,0)=='STYLE'}
                fonts={first(r,7) for r in db.raw.values() if first(r,0) in ('TEXT','MTEXT','ATTRIB') and first(r,7)}
                refs=[first(r,2) for r in db.raw.values() if first(r,0)=='BLOCK' and int(first(r,70,'0'))&12]
                absent={first(r,2) for r in db.raw.values() if first(r,0)=='INSERT' and first(r,2).upper() not in db.defs}
                info.update(external=sorted(refs),missing_blocks=sorted(absent),missing_styles=sorted(fonts-styles),
                            proxies=db.counts['ACAD_PROXY_ENTITY'],decoded=len(db.decoded))
                for label,items in [('外参尚未解析',refs),('缺少块定义',absent),('缺少字体样式定义',fonts-styles)]:
                    if items:
                        issues.append(path.name+' · '+label+' '+str(len(items))+' 项 · '+'、'.join(sorted(items)[:6]))
                markers.update(first(r,1) for r in db.raw.values()
                               if first(r,0)=='ATTRIB' and first(r,2)=='DPT.TYP.' and first(r,70)=='0')
                for h in db.entities:
                    r=db.raw[h]
                    if first(r,0)=='TEXT':
                        m=re.match(r'户型\s*(\S+)\s+户配电箱',first(r,1))
                        if m:
                            values['layout'].add(m[1])
                    elif first(r,0)=='INSERT':
                        attrs={_KEYS.get(_norm(v['k'])):v['v'] for v in db.attributes(h)}
                        if attrs.get('sheet') and attrs.get('title'):
                            values['building'].add(attrs.get('building'))
                            m=re.fullmatch(r'([1-9]\d*)(?:F|层)?',attrs.get('floor',''))
                            if m:
                                values['floor'].add(m[1])
        except ERRORS+(AttributeError,):
            issues.append(path.name+' 无法预读，请核对资料类型、原生标识、单位及版本')
    if not values['layout']:
        values['layout']=markers
    options={k:sorted(v for v in items if description(v)) for k,items in values.items()}
    return dict({k:v[0] if len(v)==1 else '' for k,v in options.items()},options=options,issues=issues,
                drawing_files=drawing_files,diagnostics=diagnostics)


POLICY='diagram-v2'
WALK='diagram-v3'


def _prepare(source,spec,project,policy=None):
    require(policy in (None,POLICY,WALK),'不支持的调查策略')
    try:
        data=wizard._compile(source,spec['selection'],intake=True,diagram=policy in (POLICY,WALK),walk=policy==WALK)
    except ERRORS as e:
        raw=_inputs(source)[1]
        reason='图元编号重复' if 'duplicate DXF handle' in str(e) else '采集结构、编码或原生标识不完整'
        result=dict(selection=spec['selection'],files=raw,questions=[],display=[],issues=[reason+'，请重新采集'],
                    pending=[],counts={},sheets=[],fields={},inventory=[],directory=[],quantity_allowed=False)
        data=result,None,None,{}
    result,_,obs,_=data
    if obs and not obs.get('manual_pieces'):
        details='；'.join(row['material']['raw'] for row in obs['rows'])
        result['questions'].append(dict(id='components',title='本户条件分量范围',
            detail='仅按三图同位且图例唯一的图符计件。逐条复核独立原线和系统行，按一管和明示根数试算图示水平净段。'
                   '不推断实际端口、垂直段、留白、预留、共管或完整回路。'+details,
            options=[dict(id='confirm',label='确认上述范围，冲突和无依据部分暂缓')]))
    if policy:
        result['policy']=policy
        if obs and not obs.get('manual_pieces'):
            if obs.get('wall_review'):
                result['questions'][-1].update(detail='仅按双墙图逐边吻合的闭墙内定位、动力同位图符计件。楼层图只核户箱，图例冲突暂缓。缺少系统正反索引，不计管线。')
            questions={q['id']:q for q in result['questions']}
            # Bind each group to all original statements, without synthesising answers.
            grouped=[]
            for name,title,keys in [('scope','资料、图幅及层表',('sources','placement')),
                                    ('objects','户界、同位与图例',('views','legend'))]:
                members=[questions.pop(k) for k in keys if k in questions]
                grouped.append(dict(id=name,title=title,detail='。'.join(q['detail'] for q in members),
                    options=[dict(id='confirm',label='、'.join(q['options'][0]['label'] for q in members))]))
            result['questions']=grouped+list(questions.values())
        if not obs and result['issues']:
            result['issues'].append('本户各回路暂缓。请重新选择同版电气五图及两份独立墙图，层表需三表齐全或整组不选。')
    result['token']=key_of([VERSION,project,spec,result])
    return data


def _device(d,obs,db):
    from wizard_evidence import compatible
    if (d['state']!='inside' or not d['category'] or len(d['legend_candidates'])!=1
            or d['nested_count']>1 or not (d['axes'] or obs.get('wall_review') and d.get('perimeter')) or not d['attributes']):
        return None
    row=d['legend_candidates'][0]
    text=row['text']+' '+row['parsed']['design_note']
    if (row['status']!='candidate' or row['exceptions'] or len(row['samples'])!=1
            or db.raw[row['samples'][0]['h']].get('330')!=[db.model]
            or row['source']!=d['source'] or db.definition(row['samples'][0]['h'])!=d['definition']
            or (d['child'] and d['child']!=row['text']) or scope_restricted(text)
            or re.search('备用|预留|候选|暂缓|冲突|取消|待核|不装|另计|不计|改为|另详',text)
            or any(other is not d and math.dist(d['local'],other['local'])<=CONTACT_EPSILON
                   for other in obs['devices'])):
        return None
    for v in [d,*d['aliases'].values()]:
        h=v['native_reference'][-1]
        if db.raw[h].get('330')!=[db.model] or any(db.raw[a['h']].get('330')!=[h] for a in v['attributes']):
            return None
        tr=db.transform(h)
        if (tr['insertion'][2]!=0 or tr['normal']!=[0,0,1]
                or any(abs(k)!=1 for k in tr['scale'])):
            return None
    def bound_feed():
        hits=[line for line in obs['lines'] for p in (line['world'][0],line['world'][-1])
              if _endpoint(db,obs['devices'],p)[0] is d]
        if len(hits)==1:
            return hits[0]['circuit']  # set only for one leader and a bound schedule row
    if compatible(db,d,row,obs['views']['定位']['frame']['floor'],bound_feed):
        return row


def _terms(row):
    """Accept only a complete, single-run row. Do not parse breaker numbers as pipe counts."""
    cells=[drawing_text(c['text']).strip() for c in row['cells']]
    def pop(pattern):
        found=[x for x in cells if re.fullmatch(pattern,x)]
        if len(found)==1:
            cells.remove(found[0])
            return found[0]
    if not pop(re.escape(row['label'])) or not pop(r'(?:RCBO?|MCB)-\d+(?:/1P\+N C\d+/\d+MA)?'):
        return
    cores=pop(r'L\.N\.PE|L1\.L2\.N\.PE')
    purpose=pop('普通插座|厨房插座|双速排风控制')
    notation=' '.join(cells)
    if not cores or not purpose or not re.fullmatch(
            r'(?:WDZ-)?(?:BV|BVR|BYJ)[ -][1-9]X[1-9]\d?(?:\.\d+)?[ -](?:PC|PVC|RPE|JDG|SC)[1-9]\d'
            r'[ -](?:FC|CC|WC)(?:[ /](?:WC|FC|CC))?',notation):
        return
    values=material(notation)
    if values['uncertain'] or len(values['pipe_terms'])!=1 or len(values['wire_terms'])!=1:
        return
    pipe,wire=values['pipe_terms'][0],values['wire_terms'][0]
    if pipe['count']==1 and wire['groups']==1 and wire['count']==len(cores.split('.')):
        return dict(pipe=pipe['model']+pipe['diameter'],wire=wire['model']+wire['section'],
                    cores=wire['count'],purpose=purpose,laying=values['laying'],notation=notation)


def _path(db,line):
    from wizard_evidence import native_fields,foreign_layer
    r=db.raw[line['native_reference'][-1]]
    native_fields(r,line['native_reference'][-1])
    require(r.get('330')==[db.model] and len(r.get('8',[]))==1 and
            all(len(r.get(k,[]))<=1 for k in ('38','70','90','210','220','230')),
            '线路原生归属或几何字段竞争')
    require(not foreign_layer(first(r,8)) and '照明' not in first(r,8) and normal(r)==[0,0,1] and not any(num(r,k) for k in (38,60,67))
            and (first(r,0)=='LINE' and not any(num(r,k) for k in (30,31))
                 or first(r,0)=='LWPOLYLINE' and not any(k in r for k in ('30','31','11','21'))
                 and num(r,90)==len(r['10'])),'动力原线专业、图层或平面字段待核')
    raw=list(zip(r['10'],r['20'],strict=True))
    if first(r,0)=='LINE':
        raw.extend(zip(r['11'],r['21'],strict=True))
    require(len(raw)==len(line['world']) and all(re.fullmatch(r'-?\d{1,12}(?:\.\d{1,12})?',x)
            for pair in raw for x in pair),'坐标格式或精度待核')
    pts=[tuple(map(Decimal,p)) for p in raw]
    require(all((x==u)!=(y==v) for (x,y),(u,v) in pairwise(pts)),'仅支持正交原线')
    return pts


def _overlap(a,b):
    for i in (0,1):
        if a[0][i]==a[1][i]==b[0][i]==b[1][i]:
            lo,hi=sorted(p[1-i] for p in a)
            x,y=sorted(p[1-i] for p in b)
            return max(lo,x)<min(hi,y)
    return False


def _endpoint(db,devices,point):
    matches=[]
    for d in devices:
        alias=d['aliases']['动力']
        h=alias['native_reference'][-1]
        if math.dist(point,alias['location'])<=CONTACT_EPSILON:
            matches.append((d,alias['native_reference']))
        elif d['category']=='配电箱':
            hits=[path for path,kind,seg in db.geometry(h) if kind=='line'
                  and residual(point[:2],[p[:2] for p in seg])[0]<=CONTACT_EPSILON]
            if hits:
                matches.append((d,[db.model,*hits[0]] if len(hits)==1 else None))
    return matches[0] if len(matches)==1 else (None,None)


def _line_terms(db,line,obs,accepted,paths):
    label=line['circuit']
    rows=[r for r in obs['rows'] if r['label']==label]
    if len(rows)!=1 or sum(l['circuit']==label for l in obs['lines'])!=1:
        return
    from wizard_evidence import plane_text,foreign_layer
    citations=[obs['panel'][key] for key in ('定位','动力','楼层','系统','reverse')]
    arrows=[obs['panel']['arrow'],line['leaders'][0]['native_reference']]
    if (obs['sheets']['系统'].get('discipline')!='电气' or foreign_layer(obs['sheets']['系统']['title'])
            or any(foreign_layer(first(db.raw[ref[-1]],8)) for ref in arrows)
            or not all(plane_text(db,v['native_reference'][-1]) for v in [*citations,*rows[0]['cells']])):
        return
    terms=_terms(rows[0])
    if not terms:
        return
    pts=paths[line['native_reference'][-1]]
    segs=list(pairwise(pts))
    if any(_overlap(seg,other) for i,seg in enumerate(segs)
           for path in paths.values() for other in (segs[i+1:] if path is pts else pairwise(path))):
        return
    ends=[_endpoint(db,obs['devices'],p) for p in (line['world'][0],line['world'][-1])]
    if any(not ref or v['native_reference'][-1] not in accepted for v,ref in ends) or ends[0][0]==ends[1][0]:
        return
    purpose=terms['purpose']
    for v,_ in ends:
        if v['category']=='配电箱':
            if v['native_reference']!=obs['panel']['device']:
                return
            continue
        name=v['legend_candidates'][0]['text']
        if purpose=='普通插座' and not re.fullmatch(r'普通(?:五孔)?(?:暗装)?插座|带保护接点(?:二三极电源)?插座',name):
            return
        if purpose=='厨房插座' and not re.fullmatch(r'(?:厨房|厨用)(?:五孔|带接地)?插座',name):
            return
        if purpose=='双速排风控制' and name!='双速排风控制接线盒':
            return
    return dict(terms=terms,endpoints=[r for _,r in ends],row=rows[0],leader=line['leaders'][0],
                raw_mm=[[str(v) for v in p] for p in pts],factor='0.001')


def _verify_instances(obs,db):
    """Check model-space extents across definitions, not only sibling polygons."""
    from project_registration import _matrix,_apply
    from wizard_native import _rect
    selected={}
    for view in obs['views'].values():
        selected[tuple(view['boundary'][1::2])]=[_apply(_matrix(view['frame']),p) for p in view['polygon']]
    boundaries={h for h,r in db.raw.items() if re.search('户界',first(r,8))}
    markers={first(db.raw[first(r,330)],330) for r in db.raw.values()
             if first(r,0)=='ATTRIB' and first(r,2)=='DPT.TYP.'}
    definitions={first(db.raw[h],330) for h in boundaries}|markers
    seen=set()
    for h,r in db.raw.items():
        if first(r,0)!='INSERT' or db.definition(h) not in definitions:
            continue
        owner=db.definition(h)
        require(h in db.entities and r.get('330')==[db.model],'嵌套或未核实户底图')
        matrix=_matrix(db.transform(h))
        rects=boundaries.intersection(db.ch[owner])
        require(rects,'户型标记缺少明示户界')
        for k in rects:
            rec=db.raw[k]
            require(rec.get('330')==[owner] and first(rec,60,'0')=='0','户界不可见或归属不清')
            poly=[_apply(matrix,p) for p in _rect(rec)]
            for key,other in selected.items():
                if key!=(h,k):
                    require(any(max(min(a),min(b))>=min(max(a),max(b))-1e-7
                                for a,b in zip(zip(*poly),zip(*other))),'所选户界与其他实例重叠')
            seen.add(k)
    require(seen==boundaries,'未核实的户界来源')


def _scope_conflict(db):
    """An attribute's owner identifies its carrier, not necessarily its scope."""
    for h,r in db.raw.items():
        if first(r,0)!='ATTRIB':
            continue
        text=re.sub(r'\s+','',''.join(r.get('1',[])))
        if re.fullmatch(r'(?:本设备|本件)?(?:不属于|不在|不纳入)(?:本工程|本项目|本户|本层)[。.;；]?',text):
            continue  # Object locally excluded from this scope.
        if (re.search('整层|全层|本户|全户|整户|本层|全部|所有|一律|均|本图|统一|全楼|本项目|本栋|本工程|另有注明|其余|余同',text)
                and re.search('施工|范围|取消|不|另行|例外|排除|作废|甲方|变更|其他专业|改用|另包|预留|利旧|停用|仅限',text)):
            return h
    return None


def _isolation(obs,db):
    """Local exceptions for diagram-v3. Never grant a circuit or an endpoint."""
    from collections import Counter
    from project_atlas import _contains
    from wizard_native import hit
    if obs.get('wall_review') or not obs.get('lines'):
        return set(),set(),False
    local=set()
    projections=[v['native_reference'][-1] for d in obs['devices'] for v in [d,*d['aliases'].values()]]
    for h,r in db.raw.items():
        if (first(r,0)=='ATTRIB' and first(r,2) in ('备注','REMARK')
                and projections.count(db.owner(h))==1 and h in db.ch[db.owner(h)]
                and re.fullmatch(r'明装|暗装|[1-9]\d*V\s+[1-9]\d*A|本设备不属于本工程[。.]?',first(r,1))):
            local.add(h)  # still mandatory in wizard_evidence.compatible
    frame=obs['sheets']['动力']['frame']['boundary']
    counts=Counter(v for _,v,_,tips in db.decoded.values() if tips)
    repeated=any(counts[row['label']]>1 for row in obs['rows'])
    exempt=set()
    for h,(_,text,base,tips) in db.decoded.items():
        if (len(tips)!=1 or counts[text]!=1 or not re.fullmatch('[A-Z]{1,4}[1-9][0-9]*',text)
                or db.owner(h)!=db.model or h not in db.entities
                or not all(_contains(frame,p) for p in [base,*tips])):
            continue
        tip=tips[0]
        lines=[l for l in obs['lines'] if hit(tip,[l])==0]
        if (not lines or any(l['circuit'] is not None for l in lines)
                or any(math.dist(p[:2],tip)<=CONTACT_EPSILON for p in lines[0]['world'])):
            continue
        if len(lines)>1:
            try:
                paths=[_path(db,l) for l in lines]
            except ERRORS:
                continue  # no overlap exception; ordinary leader and material blocks remain
            if len(paths)!=2 or paths[0] not in (paths[1],paths[1][::-1]) or lines[0]['layer']!=lines[1]['layer']:
                continue
            exempt.add('引线无唯一落点 '+text)
        local.add(h)
    return local,exempt,repeated


def _restrictions(obs,db,local=()):
    """Only full, independently recognised cells can be exempt from note review."""
    if obs.get('wall_review'):
        yield '无明确系统图正反索引，仅核图示件'
        return
    _verify_instances(obs,db)
    known={c['native_reference'][-1] for row in obs['rows'] for c in row['cells']
           if c['text']==row['label'] or re.fullmatch(
               r'(?:RCBO?|MCB)-\d+(?:/1P\+N C\d+/\d+mA)?|L1?\.N\.PE|L1\.L2\.N\.PE|普通插座|厨房插座|'
               r'双速排风控制|空调室外机|排风|(?:WDZ-)?(?:BV|BVR|BYJ)[ -][0-9.×xX]+(?:-[A-Z0-9]+-[A-Z]+)?|'
               r'(?:PC|PVC|RPE|JDG|SC)\d+ [A-Z/]+|FC|CC|WC',c['text'])}
    known.update(v['native_reference'][-1] for v in obs['panel'].values() if type(v) is dict)
    legend=set()
    device_owners=set()
    for d in obs['devices']:
        device_owners.update(v['native_reference'][-1] for v in (d,*d['aliases'].values()))
        for row in d['legend_candidates']:
            device_owners.update(s['h'] for s in row['samples'])
            for c in [row,*row['ratings'],*row['mounting_cells']]:
                legend.add(c['native_reference'][-1])
    for h in list(device_owners):
        device_owners.update(db.members(db.definition(h),'INSERT'))
    owners={n['native_reference'][-1]:name for name,group in obs['notes'].items() for n in group}
    levels=r'(?:标准层|非标准层)\s+\d+F(?:-\d+F)?'
    labels=[re.escape(x['sheet'])+r'\s+'+re.escape(x['title']) for x in obs['sheets'].values()]
    labels.append(r'(?:[A-Z0-9.-]+\s+)?(?:电气)?图纸目录')
    catalog=r'(?:'+'|'.join(labels)+r')\s+'+levels
    for h,r in db.raw.items():
        kind=first(r,0)
        if h in local:
            continue
        if kind=='ATTRIB':
            if db.owner(h) in device_owners and first(r,2) in ('A','$TEXT$'):
                value=re.sub(r"\s+","",first(r,1))
                if (not re.search('整层|本户|本层|全部|均按|本图|统一|全楼|本项目|另有注明|范围|其余|余同',value)
                        or re.fullmatch(r'(?:本设备|本件)?(?:不在|不属于|不纳入)本(?:次|期)(?:施工|计量)范围内?(?:[，,、;；。]另行施工)?[。.;；]?',value)):
                    continue  # The independent per-device gate checks every owned value.
            require(first(r,2) in ('图号','图名','工程编号','专业','工程名称','项目名称','楼层','比例',
                    '版本','版次','子项名称','楼栋','单位','A','$TEXT$','DPT.TYP.') and len(r.get('1',[]))==1
                    and not re.search('取消|不计|不装|变更|本段|穿线|管|作废|不在|改用|改为',first(r,1)),
                    '属性文字未核实 '+h)
        if h in db.decoded:
            _,value,_,tips=db.decoded[h]
            if h not in legend:
                require((tips and value in [obs['panel']['panel'],*[row['label'] for row in obs['rows']]])
                        or (not tips and re.fullmatch('相邻户|厨房|客厅|起居室|走道|阳台|卫生间|餐厅',value)),
                        '代理文字未核实 '+h)
                continue
            kind='TEXT'
        require(kind not in ('MTEXT','MLEADER','MULTILEADER','ACAD_TABLE','LEADER','ATTDEF'),
                '存在未核对的多行文字、引线、属性定义或原生表格 '+h)
        if kind!='TEXT':
            continue
        require(r.get('330')==[db.model] and (h in db.decoded or len(r.get('1',[]))==1),
                '块内或未归属文字 '+h)
        text=db.decoded[h][1] if h in db.decoded else first(r,1)
        name=owners.get(h,'图例' if h in legend else '目录')
        sheet=obs['sheets'].get(name,obs['sheets']['图例'])
        if name=='目录' and (re.fullmatch(catalog,text) or re.fullmatch(
                r'另见 [A-Z0-9.-]+ 建筑剖面、[A-Z0-9.-]+ 板图与 [A-Z0-9.-]+ 标高复核表',text)
                or text=='本册电气平面均以同一户底图和户型标识为定位依据，定位图与动力图为同组设备。'):
            continue
        if h in known:
            continue
        if re.fullmatch(re.escape(sheet['title'])+r'(?:\s+(?:标准层|非标准层)\s+\d+F(?:-\d+F)?)?',text):
            continue
        if text.startswith('图纸单位'):
            allowed={'4':('mm','MM','毫米'),'5':('cm','CM','厘米')}[db.header['$INSUNITS']]
            note=re.match(r'图纸单位\s*(?:为|[:：])?\s*([^\s，,；;。]+)',text)
            require(note and note[1] in allowed and sheet['unit'] in allowed,
                    '图纸单位说明与文件头、图签或项目范围不一致 '+h+' '+text)
            identity=r'\s+'.join(re.escape(sheet[k]) for k in ('project','building','revision'))
            if re.fullmatch(r'图纸单位\s+\S+\s+标高单位\s+m\s+'+identity,text):
                continue
        if name=='图例' and (text=='符号及安装说明，均以本层建筑完成面为基准。' or h in legend and re.fullmatch(
                r'(?:住户)?配电箱|接线盒，室外机候选|通风接线盒|普通(?:五孔)?(?:暗装)?插座|带保护接点(?:二三极电源)?插座|备用插座|(?:厨房|厨用)(?:五孔|带接地)?插座|'
                r'双速排风控制接线盒|距完成面 \d+ mm（下缘）|\d+V\s+\d+A|暗装|底边距地[\d.]+m安装',text)):
            continue
        if name=='系统' and re.fullmatch(r'嵌墙暗装，底边距地[\d.]+m 参考尺寸（宽x高x厚）:\d+x\d+x\d+（mm）',text):
            continue
        require(re.search(r'管|穿线|回路|主干|留白|镜像|[一二三四五六七八九\d]+线',text)
                and not re.search('插座|设备|箱|盒|开关|灯|安装|范围外',text.removeprefix(sheet['title'])),'未辨识的范围说明 '+h+' '+text)
        yield '原文范围待核 '+text


def _other_geometry(obs,db):
    """Only exclude a straight path if its whole extent misses the power frame."""
    known={line['native_reference'][-1] for line in obs['lines']}
    frame=obs['sheets']['动力']['frame']['boundary']
    for h in db.entities:
        r=db.raw[h]
        if h in known:
            continue
        if first(r,0) in ('ARC','SPLINE','POLYLINE','ELLIPSE'):
            return True
        if first(r,0) in ('LINE','LWPOLYLINE'):
            try:
                if any(map(float,r.get('42',[]))) or not any(
                    max(a)<min(b) or min(a)>max(b) for a,b in
                    list(zip(zip(*vertices(r)),zip(*frame)))[:2]):
                    return True
            except ERRORS:
                return True
    return False


def _electric_scope(obs):
    """Explicit discipline or mutually corroborating electrical titles for closed-wall pieces."""
    from wizard_evidence import foreign_layer
    sheets=obs['sheets']
    wall=obs.get('wall_review')
    if any(foreign_layer(s.get('title','')) for k,s in sheets.items() if wall or k!='系统'):
        return False
    if all(s.get('discipline')=='电气' for k,s in sheets.items() if wall or k!='系统'):
        return True
    return bool(wall and not obs['lines'] and not obs['rows']
                and set(sheets)=={'定位','动力','楼层','系统','图例'}
                and all(s.get('discipline') is None and s['source'] and s['sheet'] for s in sheets.values())
                and len({s['source'] for s in sheets.values()})==1
                and len({s['sheet'] for s in sheets.values()})==len(sheets)
                and re.search('(?:电气|强电).*图例',sheets['图例']['title'])
                and '配电系统' in sheets['系统']['title']
                and '定位' in sheets['定位']['title']
                and all('动力' in sheets[k]['title'] for k in ('动力','楼层')))


def _components(source,result,scope,omit,direct):
    p=result['project']
    obs=dict(p['evidence'],devices=result['devices'],lines=result['lines'],rows=result['rows'])
    src=p['sources']['electric']
    db=drawing(source/src['file'],src['sha256'])
    pending=list(result['pending'])
    events=[]
    accepted=set()
    def add(obj,kind,spec,proof,n=1):
        ref=obj['native_reference']
        identity=[scope,obj['sheet'],ref]
        events.append(dict(id=key_of([identity,kind]),object=key_of(identity),kind=kind,
                           sheet=obj['sheet'],native_reference=ref,spec=spec,
                           circuit=obj.get('circuit'),multiplier=n,evidence=proof))

    if not _electric_scope(obs):
        return [],pending+['电气图签专业不一致，图示范围暂缓']
    conflict=_scope_conflict(db)
    if conflict is not None:
        return [],pending+['属性声明可能影响多件或多支路，请核实施工范围 '+conflict]
    if obs.get('manual_pieces'):
        from wizard_evidence import compatible
        require(not direct and result['policy'] in (POLICY,WALK)
                and obs['levels'] is None and result['review']['answers'].get('instance')==key_of(obs['instance'])
                and scope['instance']==obs['instance']['native_reference'],'未完成住户独立核对')
        feed=obs.get('feed')
        review=result['review']['answers']
        require(not (obs['lines'] or obs['rows']) or (result['policy']==WALK and feed and
                obs['lines']==[feed['line']] and obs['rows']==[feed['row']]),'户箱审核与线路不符')
        for dev in obs['devices']:
            row,=dev['legend_candidates']
            family=dev.get('family')
            require(not family or (result['policy']==WALK and review.get('family')=='legend'),
                    '未核实图例可见代号')
            require(dev['shape'] and row['status']=='candidate' and len(dev['aliases'])==1
                    and compatible(db,dev,row,scope['floor'],family=family),'图例、属性或住户身份不一致')
            spec=' '.join([row['text'],*[r['text'] for r in row['ratings']]])
            add(dev,'device',spec,dict(instance=obs['instance'],legend=row,aliases=dev['aliases'],
                shape=dev['shape'],display_adjustment=dev['display_adjustment'],**({'family':family} if family else {})))
        if feed and review.get('schedule')=='schedule':
            from wizard_feed import terms,length
            row=feed['row']
            l=feed['line']
            t=terms([c['text'] for c in row['cells']],l['circuit'])
            rec=db.raw[l['native_reference'][-1]]
            raw=[list(pt) for pt in zip(rec['10'],rec['20'],strict=True)]
            require(t and t==feed['terms'] and scope['panel']==row['panel'] and row['label']==l['circuit']
                    and feed['socket'] in [v['native_reference'] for v in obs['devices']]
                    and feed['raw_mm']==raw and feed['factor']=='0.001' and length(raw)>0
                    and feed['background']=={k:v for k,v in rec.items() if int(k)>=1000},
                    '原线、系统行或图示设备不一致')
            add(l,'pipe',t['pipe'],feed)
            add(l,'wire',t['wire'],feed,t['cores'])
            pending.append('本次仅按复核的系统图试算。原线扩展属性保留，实际供电、敷设、端口和现场管轴未确认。')
        elif feed:
            pending.append('户箱引出段的原线扩展属性和系统图待核，暂未计量。')
        require(len(set(omit))==len(omit) and set(omit)<={e['id'] for e in events},'暂缓项与本版不符')
        return events,pending
    notes=[n['text'] for group in obs['notes'].values() for n in group]
    deny=any(scope_restricted(t) or re.search('取消|不计|不装|停用|移位|作废|变更|替换',t) for t in notes)
    if deny or db.omitted:
        pending.append('发现范围限制、变更或未读对象，须复核适用性')
        return [],pending
    try:
        local,exempt,repeated=_isolation(obs,db) if result.get('policy')==WALK else (set(),set(),False)
        limits=list(_restrictions(obs,db,local))
        if repeated:
            limits.append('同一回路代号在多条引线上重复，线路需复核')
    except ERRORS as error:
        return [],pending+['户界或原文范围待核 '+str(error)]
    pending.extend(limits)
    for dev in obs['devices']:
        try:
            row=_device(dev,obs,db)
        except ERRORS:
            row=None
        if not row:
            pending.append(dev['model']+' 图例、墙轴、位置或属性不唯一，未计件')
            continue
        accepted.add(dev['native_reference'][-1])
        spec=' '.join([row['text'],*[r['text'] for r in row['ratings']]])
        add(dev,'device',spec,dict(legend=row,aliases=dev['aliases'],axes=dev['axes'],**({'perimeter':dev['perimeter']} if 'perimeter' in dev else {})))

    if result.get('policy') in (POLICY,WALK) and obs['lines'] and _other_geometry(obs,db):
        limits.append('未支持原线或异层几何，需核对共管和重合')
        pending.append(limits[-1])
    hold=(direct and result.get('policy') not in (POLICY,WALK)) or limits or any(re.search('共用|共管|共享|待确认|断口|留白|另详|预留|临界或户外|未支持|无唯一落点|改为|改用|不穿|不得|严禁',t)
                       for t in notes+pending if t not in exempt)
    paths={}
    if not hold:
        try:
            paths={l['native_reference'][-1]:_path(db,l) for l in obs['lines']}
        except ERRORS:
            hold=True
    for line in obs['lines']:
        try:
            proof=None if hold else _line_terms(db,line,obs,accepted,paths)
        except ERRORS:
            proof=None
        if not proof:
            pending.append(line['sheet']+' · '+(line['circuit'] or '未归属')+' · '+line['native_reference'][-1]+
                           (' 水平段需人工核对' if direct else ' 端点、系统行、几何或共管范围待核'))
            continue
        if hasattr(db,'native_cm'):
            native=db.native_cm[line['native_reference'][-1]]
            require(obs['conversion']['source']==src and
                    [[Decimal(v)*10 for v in point] for point in native]==
                    [[Decimal(v) for v in point] for point in proof['raw_mm']],'厘米图坐标换算不一致')
            proof['conversion']=dict(obs['conversion'],native=native)
        t=proof['terms']
        # The survey described an unstructured row. Preserve it in evidence, and
        # distinguish it from the individually validated, reviewed application.
        label_issue=line['circuit']+' 系统行规格或作用范围待核'
        if label_issue in pending:
            pending.remove(label_issue)
        add(line,'pipe',t['pipe'],proof)
        add(line,'wire',t['wire'],proof,t['cores'])
    require(len(set(omit))==len(omit) and set(omit)<={r['id'] for r in events},'暂缓项与本版可计分量不符')
    return events,pending


def _ledger(events,omit):
    with localcontext() as c:
        c.prec=80
        for e in events:
            if e['id'] in omit:
                continue
            if e['kind']=='device':
                formula=('闭墙复核 · 定位与动力同位 1 件' if 'perimeter' in e['evidence'] else '三图同位 · 仅计定位图 1 件')
                if 'instance' in e['evidence']:
                    formula='局部图符经人工核对 · 对应两图仅计定位图 1 件'
                v=1
            else:
                pts=[tuple(map(Decimal,p)) for p in e['evidence']['raw_mm']]
                mm=sum(abs(x-u)+abs(y-v) for (x,y),(u,v) in pairwise(pts))
                if 'background' in e['evidence']:
                    from wizard_feed import length
                    mm=length(e['evidence']['raw_mm'])
                v=mm*Decimal('0.001')*e['multiplier']
                formula=f"{mm} mm × 0.001 × {e['multiplier']}"
            unit=dict(device='件',pipe='管米',wire='单线米')[e['kind']]
            yield dict({k:v for k,v in e.items() if k!='evidence'},quantity=str(v),unit=unit,formula=formula)


def _build(root,spec,d):
    source=root/'inputs'
    compiled=_prepare(source,spec,root.name,d.get('policy'))
    answers=d['answers']
    reviewer=d['reviewer']
    direct=answers=={} and reviewer==''
    require(answers or direct or not compiled[0]['questions'],'请先选择审核项，或清空审核人后自动识别')
    omit=d.get('omit',[])
    require(type(omit) is list and all(type(k) is str for k in omit)
            and (not omit or not direct),'请用中文审核后选择暂缓分量')
    r=wizard._review(source,d['token'],answers,reviewer,compiled,direct=direct)
    r.update(version=VERSION,request=None,space=None,ledger=[],box_reserve=None,formal_coverage=None,
             complete_circuits=0,omit=omit,project_key=root.name)
    if r['project']:
        p=r['project']
        obs=p['evidence']
        require(private_name(spec['selection']['layout']),'请选择明确的户型')
        scope=dict(spec['selection'],project=root.name,project_number=p['project_number'],
                   revision=p['revision'],snapshot=p['sources']['electric']['sha256'],panel=obs['panel']['panel'])
        if obs.get('manual_pieces'):
            scope['instance']=obs['instance']['native_reference']
        events,pending=_components(source,r,scope,omit,direct)
        require(not omit or set(omit)<={e['id'] for e in events},'没有此暂缓项')
        r['pending']=list(dict.fromkeys(pending))
        r['space']=dict(scope=scope,views=obs['views'],registration=obs['registration'],levels=obs['levels'],
                        devices=r['devices'],lines=r['lines'],physical_ports=None,vertical=None)
        if obs.get('conversion'):
            r['space']['conversion']=obs['conversion']
        if events:
            r['request']=dict(version=VERSION,scope=scope,sources=p['sources'],review=r['review'],
                              basis='direct_graphics' if direct else 'reviewed_graphics',
                              survey=key_of(p),components=events,omit=omit,formal=False)
            r['ledger']=list(_ledger(events,omit))
    else:
        require(not omit,'调查未通过，不能套用原选择')
    return r


def dispatch(root,s,d,progress,cancel):
    from trial_app import checked,folder,history,read_survey,write
    action=d['action']
    def stable():
        require(not cancel.is_set() and s['ready'] is False and checked(root)==s,'已取消或资料发生变化')
    stable()
    progress('核对范围、原图、三表和墙体')
    if action=='preview':
        result=_prepare(root/'inputs',s,root.name,d.get('policy'))[0]
        stable()
        return result
    require(action in ('survey','read','intake_export','open_export'),'此项目请先识别和调查')
    if action=='survey':
        before=history(root)
        result=_build(root,s,d)
        stable()
        if before and before[0]['survey']==key_of(result):
            return dict(result,id=before[0]['id'])
        run=folder(root/'history',secrets.token_hex(8))
        with publish(run) as stage:
            write(stage/'survey.json',result)
            write(stage/'index.json',dict(time=time.time(),inputs=key_of(s),survey=key_of(result)))
            require(history(root)==before,'已有更新，请重新确认')
            stable()
        return dict(result,id=run.name)

    history(root)
    run=folder(root/'history',d['version'])
    saved=read_survey(run,s)
    parent=root/'导出'
    if action in ('intake_export','open_export'):
        require(not parent.is_symlink() and not parent.is_junction(),'导出目录不可用')
    if action=='intake_export':
        from wizard_delivery import deliver
        out=folder(parent,secrets.token_hex(8))
        progress('核对原件并生成计算书和离线包')
        receipt=deliver(out,root,s,run,stable)
        return dict(path=str(out),destination=out.name,receipt=receipt)
    if saved['version']==wizard.VERSION:
        require(action=='read','旧调查不能直接升级，请重新识别')
        rev=saved['review']
        result=wizard.survey(root/'inputs',s['selection'],rev['token'],rev['answers'],rev['reviewer'] or '')
    else:
        require(saved['version']==VERSION,'项目版本不兼容')
        rev=saved['review']
        result=_build(root,s,dict(token=rev['token'],answers=rev['answers'],reviewer=rev['reviewer'] or '',
                                  omit=saved['omit'],policy=saved.get('policy')))
    require(key_of(result)==key_of(saved),'原件重放不一致，未导出')
    stable()
    if action=='read':
        return dict(result,id=run.name)
    out=folder(parent,d['destination'])
    check(out,d.get('receipt'))
    require(key_of(load(out/'survey.json'))==key_of(result),'导出与版本不符')
    os.startfile(out)
    return {}
