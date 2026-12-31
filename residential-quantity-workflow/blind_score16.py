"""Independent V1.6A rehearsal only. Never import product code or open project folders."""
import argparse
import hashlib
import json
import re
from collections import Counter,defaultdict
from decimal import Decimal as D,localcontext
from pathlib import Path

CATEGORIES='照明 普通插座 厨房 卫生间 空调 配电箱'.split()


def require(ok,why):
    if not ok:
        raise ValueError(why)


def text(value):
    return type(value) is str and bool(value.strip())


def decimal(x):
    require(type(x) in (int,str,float) and re.fullmatch(r'-?[0-9]{1,18}(\.[0-9]{1,250})?',str(x)),'无效十进制值')
    return D(str(x))


def fmt(x):
    v=format(x,'f')
    return v.rstrip('0').rstrip('.') if '.' in v else v


def ratio(a,b):
    return None if not b else fmt(D(a)/b)


def component(kind,start,end,copies,basis):
    """Independent checked end elevations and approved budget allowance, all in metres."""
    require(type(copies) is int and 1<=copies<=1000 and text(basis),'请核对根数及依据')
    with localcontext() as c:
        c.prec=300
        if kind=='预留':
            require(end is None and decimal(start)>0,'预留以单芯长度为准')
            return fmt(decimal(start)*copies)
        require(kind in ('竖向','高差'),'未知分量')
        return fmt(abs(decimal(start)-decimal(end))*copies)


def _raw(data):
    """Read pairs, never follow references. Require complete ENTITIES and one header."""
    pairs=iter(data.splitlines())
    section=None
    current=None
    seen=set()
    units=None
    tag=None
    for code in pairs:
        v=next(pairs,None)
        require(v is not None and code.strip().isdigit(),'DXF 组码不完整')
        k=int(code)
        if k==0:
            if current:
                yield current
                current=None
            value=v.strip()
            if value==b'SECTION':
                require(not section,'嵌套分区')
                section='name'
            elif value==b'ENDSEC':
                section=None
            elif value==b'EOF':
                require(not section and next(pairs,None) is None and b'ENTITIES' in seen and units in (b'0',b'4'),'图纸不完整或单位不支持')
                yield ('HEADER',units)
                return
            elif section in (b'ENTITIES',b'BLOCKS') or (section==b'TABLES' and value==b'LAYER'):
                current=(value.decode('ascii'),defaultdict(list,section=section.decode()))
        elif section=='name':
            section=v.strip()
            require(section not in (b'TABLES',b'BLOCKS') or b'ENTITIES' not in seen,'层表和块定义必须先于实体')
            require(k==2 and section not in seen,'分区重复')
            seen.add(section)
        elif section==b'HEADER':
            if k==9:
                tag=v.strip()
            elif tag==b'$INSUNITS' and k==70:
                require(units is None,'单位重复')
                units=v.strip()
        elif current and k in (1,2,5,8,10,11,20,21,30,31,38,39,42,60,62,67,70,90,210,220,230,330,410):
            current[1][k].append(v.strip().decode('gb18030','replace'))
    raise ValueError('未见 DXF 文件尾')


def _plan(kind,d):
    for k,expected in ((67,0),(60,0),(38,0),(39,0),(210,0),(220,0),(230,1)):
        require(k not in d or (len(d[k])==1 and decimal(d[k][0])==expected),'空间、可见性或法向待核')
    require(410 not in d or d[410]==['Model'],'布局待核')
    require(all(decimal(z)==0 for k in (30,31) for z in d[k]),'存在立体几何')
    if kind=='LINE':
        require(all(len(d[k])==1 for k in (10,20,11,21)),'直线端点缺失')
        xy=[[d[k][0],d[k+10][0]] for k in (10,11)]
    elif kind=='LWPOLYLINE':
        require(all(decimal(z)==0 for z in d[42]),'存在弧')
        require(d.get(70,['0'])==['0'] and d[90]==[str(len(d[10]))] and
                len(d[10])==len(d[20])>=2 and not d[30],'多段线闭合或顶点不明')
        xy=list(map(list,zip(d[10],d[20])))
    else:
        require(len(d[10])==len(d[20])==1,'插点缺失')
        xy=[[d[10][0],d[20][0]]]
    coords=[tuple(map(decimal,p)) for p in xy]
    with localcontext() as c:
        c.prec=220
        if len(coords)>1:
            spans=[((x-a)**2+(y-b)**2).sqrt() for (a,b),(x,y) in zip(coords,coords[1:])]
            require(min(spans)>0,'零长线段')
            return dict(xy=xy,m=fmt(sum(spans)/1000))
    return dict(xy=xy)


def inspect(data,sha256,frame=None,sheet=None):
    require(hashlib.sha256(data).hexdigest()==sha256,'原件摘要不符')
    items={}
    notes=defaultdict(dict)
    failed={}
    units=None
    locations={}
    hidden=set()
    external=set()
    block=None
    attrs=[]
    for pos,(t,d) in enumerate(_raw(data)):
        if t=='HEADER' and type(d) is bytes:
            units=d
            continue
        def first(k,default=''):
            return d.get(k,[default])[0]
        if d['section']=='TABLES':
            if int(first(62,'7'))<0 or int(first(70,'0'))&1:
                hidden.add(first(2).casefold())
            continue
        if d['section']=='BLOCKS':
            if t=='BLOCK':
                block=first(2)
                if int(first(70,'0'))&12:
                    external.add(block.casefold())
            elif t=='ENDBLK':
                block=None
                continue
        h=first(5) or '@'+str(pos)
        require(len(d.get(5,[]))<=1 and h.upper() not in locations,'实体身份重复')
        h=h.upper()
        row=locations[h]=dict(handle=h,type=t,owner=first(330),layer=first(8),
            layout=first(410,'图纸空间' if first(67)=='1' else '模型空间'),
            block=block,source=sha256,xy=[first(10),first(20)],category='未解析')
        if not first(5):
            failed[h]='缺少实体编号，仅记录顺序'
        elif t in ('BLOCK','INSERT') and first(2).casefold() in external:
            row['category']='外参'
            failed[h]='外参未追读'
        elif 'PROXY' in t:
            row['category']='代理'
            failed[h]='需对应宿主核验'
        elif d['section']=='BLOCKS':
            row['category']='块定义'
            failed[h]='块定义内坐标，须按实例变换核对'
        elif t not in ('LINE','LWPOLYLINE','TEXT','INSERT','ATTRIB'):
            failed[h]=t+' 未解析'
        elif len(d[330])!=1 or not text(first(330)):
            failed[h]='归属不唯一'
        elif first(8).casefold() in hidden or len(d.get(8,[]))>1:
            failed[h]='隐藏或不明图层'
        elif t=='ATTRIB':
            attrs.append((h,d))
        else:
            try:
                if t in ('TEXT','INSERT'):
                    k=1 if t=='TEXT' else 2
                    require(len(d[k])==1 and text(first(k)) and '�' not in first(k),'文字或块名缺失')
                items[h]=dict(type=t,owner=first(330),layer=first(8),label=first(1 if t=='TEXT' else 2),**_plan(t,d))
            except ValueError as exc:
                failed[h]=str(exc)
    for h,d in attrs:
        owner=d[330][0]
        if (items.get(owner,{}).get('type')!='INSERT' or len(d[2])!=1 or len(d[1])!=1
                or not text(d[2][0]) or not text(d[1][0]) or d.get(67,['0'])!=['0']
                or d.get(410,['Model'])!=['Model'] or d.get(60,['0'])!=['0'] or int(d.get(70,['0'])[0])&1):
            failed[h]='属性隐藏、缺失或归属不明'
            continue
        key=d[2][0]
        if key in notes[owner]:
            if notes[owner][key]:
                failed[notes[owner][key][0]]='属性重复'
            failed[h]='属性重复'
            notes[owner][key]=None
        else:
            notes[owner][key]=[h,d[1][0]]
    require(units is not None,'单位缺失')
    for h,row in locations.items():
        if h not in failed:
            row['category']='已识别未复核'
    if frame is not None or sheet is not None or units!=b'4':
        require(not any(locations[h]['type']=='ATTRIB' and locations[h]['owner']==frame for h in failed),
                '图签附属属性未核清')
        title=notes.get(frame,{})
        require(text(sheet) and items.get(frame) and items[frame]['type']=='INSERT' and
                title.get('图号') and title['图号'][1]==sheet and title.get('单位') and title['单位'][1]=='mm',
                '需核对图签归属及毫米单位')
    out=dict(sha256=sha256,space='ModelSpace',frame=frame,sheet=sheet,title=notes.get(frame,{}),
             lines={},devices={},labels={},unresolved=failed,locations=locations,
             review_queue=[dict(locations[h],reason=reason) for h,reason in failed.items()],scope='整份模型空间顶层观测。归户、图幅范围及电气联系另核')
    for h,obj in items.items():
        if obj:
            if obj['type']=='INSERT':
                out['devices'][h]=dict(obj,attributes=notes.get(h,{}))
            elif obj['type']=='TEXT':
                out['labels'][h]=obj
            else:
                out['lines'][h]=obj
    return out


def omissions(inventory,reviewed):
    keys=inventory['lines'].keys()|inventory['devices'].keys()
    require(set(reviewed)<=keys and len(reviewed)==len(set(reviewed)),'未见对象或重复核对')
    return sorted((keys-set(reviewed))|inventory['unresolved'].keys())


WARNING='未解析对象可能影响设备、线路、竖向与材料。待核范围不可视为零，未核实原图前不能判断整户完整性。'


def coverage(manifest,inputs,reviews,checked):
    """Independent expected file pins, sheet register and pre-conversion handles.
    The inventory represents file observations, never electrical truth.
    """
    require(type(manifest) is dict and manifest and set(inputs)<=set(manifest)
            and set(checked)<=set(inputs),'原件清单或图幅核验范围不符')
    pending,missing,unknown,unreviewed=[],[],[],[]
    decisions={}
    undecided=[]
    for r in reviews:
        key=r['source'],r['handle']
        require(key not in decisions and r['source'] in inputs and r['state'] in ('计量','排除','核阅')
                and all(text(r.get(k)) for k in ('basis','reviewer'))
                and (r['state']!='计量' or text(r.get('ledger'))),'复核重复、缺依据或计量来源不明')
        decisions[key]=r
    inventory={}
    unresolved=[]
    for pin,expected in manifest.items():
        require(re.fullmatch('[a-f0-9]{64}',pin) and set(expected)=={'sheets','handles'},'冻结范围不完整')
        for group in expected.values():
            require(type(group) is list and len(group)==len(set(group)) and all(map(text,group)),'身份清单错误')
        sheets=expected['sheets']
        done=checked.get(pin,[])
        require(type(done) is list and set(done)<=set(sheets) and len(done)==len(set(done)),'核验图幅未登记')
        pending.extend([pin,k] for k in sheets if k not in done)
        if not sheets or not expected['handles']:
            unknown.append(pin)
        if pin not in inputs:
            continue
        doc=inspect(inputs[pin],pin)
        inventory[pin]=doc
        missing.extend([pin,k] for k in expected['handles'] if k not in doc['locations'])
        unresolved.extend(doc['review_queue'])
        for h,row in doc['locations'].items():
            if h not in doc['unresolved'] and (pin,h) not in decisions:
                unreviewed.append(row)
    for (pin,h),r in decisions.items():
        doc=inventory[pin]
        if r['state']=='核阅' and (h in doc['lines'] or h in doc['devices']):
            undecided.append(r)
        require(h in doc['locations'] and h not in doc['unresolved'] and
                (r['state']!='计量' or h in doc['lines'] or h in doc['devices']),'未解析、未见或非计量对象')
    absent=sorted(set(manifest)-set(inputs))
    return dict(file_coverage=ratio(len(inputs),len(manifest)),missing_files=absent,
                unchecked_sheets=pending,scope_unknown=unknown,unreviewed=unreviewed,
                unresolved=unresolved,conversion_missing=missing,warning=WARNING,
                xrefs=[r for r in unresolved if r['category']=='外参'],
                proxies=[r for r in unresolved if r['category']=='代理'],
                excluded=[r for r in reviews if r['state']=='排除'],
                measured=[r for r in reviews if r['state']=='计量'],reviews=reviews,
                undecided=undecided,complete=not any((undecided,pending,missing,unknown,unreviewed,absent,unresolved)))



def review_html(c):
    """Portable, offline working copy. Annotations never update the score."""
    from html import escape
    parts=['<!doctype html><meta charset="utf-8"><title>独立图纸核验</title>',
           '<style>body{margin:4%;background:#102532;color:#e5f3f7;font:16px/1.6 sans-serif}'
           'h1,h2{color:#68decb}strong{color:#ffc97b}section{break-inside:avoid;padding:12px;'
           'border-bottom:1px solid #548094;overflow-wrap:anywhere}textarea{width:94%;height:54px}'
           '@media print{body,h1,h2,strong{color:black;background:white}}</style>',
           '<h1>原图覆盖核验 · 演练</h1><strong>'+WARNING+'</strong>',
           '<p>正式 34 项未运行。按摘要打开同版原图，以空间、块定义、实体编号与坐标定位。'
           '坐标为原始组码，块内点须核对实例变换。页面批注仅用于打印，关闭即失效，不回写工程或评分。</p>']
    def show(v):
        return escape(str(v)) if v not in ('',None) else '未取得'
    parts.append('<p>指定副本读取比例 '+show(c['file_coverage'])+'　外参 '+str(len(c['xrefs']))+
                 '　代理 '+str(len(c['proxies']))+'　外参及代理已含在未解析中。</p>')
    for key,label in [('unresolved','未解析对象'),('unreviewed','已识别未复核'),('unchecked_sheets','未检查图幅'),
                      ('missing_files','缺少文件'),('scope_unknown','范围未取得'),('conversion_missing','转换对照缺失'),
                      ('unlinked_outputs','缺原图计量复核的输出'),('undecided','已阅待裁定'),('excluded','明确排除'),('measured','已计量')]:
        if key not in c:
            continue
        parts.append('<h2>'+label+' · '+str(len(c[key]))+'</h2>')
        for row in c[key]:
            if type(row) is dict and 'xy' in row:
                parts.append('<section><b>'+'　'.join(show(row.get(k)) for k in ('category','type','handle','reason')
                                                     if row.get(k))+'</b><br>原件 '+show(row['source'])+
                             '<br>空间 '+show(row['layout'])+'　块 '+show(row['block'])+'　归属 '+show(row['owner'])+
                             '　图层 '+show(row['layer'])+'　原始点 '+show(row['xy'])+
                             '<br><label>审核依据和可能影响<br><textarea></textarea></label></section>')
            else:
                parts.append('<section>'+show(row)+'</section>')
    return ''.join(parts)


def crosscheck(plan,system,records):
    """Keep explicit references, including disagreements. Never infer a circuit from text."""
    result=[]
    for r in records:
        edge=plan['lines'].get(r['edge'])
        label=system['labels'].get(r['row'])
        tag=plan['labels'].get(r['mark'])
        valid=(edge and label and tag and label['label']==tag['label'] and text(label['label'])
               and r.get('plan')==plan['sha256'] and r.get('system')==system['sha256']
               and plan['frame'] and system['frame'] and r.get('frames')==[plan['frame'],system['frame']]
               and text(r.get('basis')) and r.get('verified') is True)
        result.append(dict(edge=r['edge'],mark=tag,row=label,status='标注相符，连接另核' if valid else '待核'))
    return result


def _validate(r,reference):
    require(type(r) is dict and text(r.get('id')) and r.get('category') in CATEGORIES,'缺少完整实例或类别')
    allowed={'id','category','kind','unit','spec','core','panel','circuit','amount','state','source','formula','reason','basis'}
    require(set(r)<=allowed|({'verified','reviewer','expected_members'} if reference else set()),'对照与程序字段不能互用')
    if reference:
        require(type(r.get('verified')) is bool,'请提供核验状态')
        if not r['verified']:
            return
        require(all(text(r.get(k)) for k in ('source','reviewer','basis','panel','circuit')),'复算依据或回路不完整')
    require(r.get('state') in ('应计','待核','不计'),'未声明计量状态')
    if r['state']=='应计':
        require(decimal(r.get('amount'))>=0 and all(text(r.get(k)) for k in ('kind','unit','spec','core')),'规格、单位、分项或数量不明')
        if reference:
            require(text(r.get('formula')),'缺少复算式')
    else:
        require(r.get('amount') is None and text(r.get('reason')),'待核或不计须留空并说明原因')


def score(truth,predicted):
    require(type(truth) is list and type(predicted) is list and truth,'请提供独立对照清册及预测清册')
    for r in truth:
        _validate(r,True)
    for r in predicted:
        _validate(r,False)
    require(len({r['id'] for r in truth})==len(truth),'独立清册身份重复')
    allowed=[t for t in truth if t['verified']]
    known={t['id'] for t in allowed}
    out=_score(allowed,predicted)
    out.update(coverage=None,warning=WARNING,unverified=[t['id'] for t in truth if not t['verified']],
               unmatched=[r['id'] for r in predicted if r['id'] not in known],
               by_category={k:_score([r for r in allowed if r['category']==k],predicted) for k in CATEGORIES})
    catalogue={t['id'] for t in truth}
    out['unknown']=len(out['unverified'])+sum(r['id'] not in catalogue for r in predicted)
    # Frozen rows 05/06 count detection independently of the class (07).
    # Retain legacy verified-subset precision but never label it as row 31.
    counts=out['counts']
    outputs=[r for r in predicted if r['state']=='应计']
    hits=counts.get('device_hits',0)
    devices=counts.get('devices',0)
    out['frozen_metrics']={
        '05':ratio(hits,sum(r['kind']=='设备' for r in outputs)),
        '06':ratio(hits,devices),'07':ratio(counts.get('classes',0),devices),
        '08':out['circuit_accuracy'],'10':ratio(counts.get('right_spec',0),out['eligible']),
        '15':out['duplicates'],'16':out['missing'],'17':out['false_release'],'18':out['held'],
        '27':ratio(counts.get('traceable',0),len(outputs)),'29':ratio(out['correct'],len(truth)),
        '30':ratio(out['correct'],out['eligible']),'31':ratio(out['correct'],len(outputs)),
        '34':ratio(out['overreported'],len(outputs)),
        'unknown_outputs':sum(r['id'] not in known for r in outputs)}
    if out['unknown'] or out['unmatched']:
        out['complete_circuits']=None
        for part in out['by_category'].values():
            part['complete_circuits']=None
    return out


def _score(truth,predicted):
    expected={r['id']:r for r in truth}
    groups=defaultdict(list)
    for r in predicted:
        if r['id'] in expected:
            groups[r['id']].append(r)
    tally=Counter()
    totals=defaultdict(Counter)
    details=[]
    circuits=defaultdict(list)
    with localcontext() as c:
        c.prec=320
        for id,t in expected.items():
            all_rows=groups[id]
            rows=[r for r in all_rows if r['state']=='应计']
            wanted=t['state']=='应计'
            count=len(rows)
            tally['reported']+=count
            tally['duplicates']+=max(0,count-1)
            tally['false_release']+=0 if wanted else count
            tally['traceable']+=sum(all(text(r.get(k)) for k in ('source','formula','basis')) and
                                     r.get('source')==t.get('source') for r in rows)
            circuit=(t['panel'],t['circuit'])
            if not wanted:
                closed=(len(all_rows)==1 and all_rows[0]['state']==t['state'] and all_rows[0]['reason']==t['reason'])
                tally['held' if t['state']=='待核' else 'excluded']+=int(closed)
                tally['pending' if t['state']=='待核' else 'non_counted']+=1
                circuits[circuit].append(closed and t['state']=='不计')
            else:
                tally['eligible']+=1
                tally['missing']+=int(not count)
                tally['assigned']+=int(any((r.get('panel'),r.get('circuit'))==circuit for r in rows))
            def matches(r,fields):
                return all(t.get(k)==r.get(k) for k in fields)
            fields='category kind panel circuit spec core unit'.split()
            good=wanted and any(matches(r,fields) and decimal(r['amount'])==decimal(t['amount']) for r in rows)
            if wanted:
                circuits[circuit].append(good and len(all_rows)==1)
                tally['correct']+=int(good)
                if good:
                    totals[t['kind'],t['spec'],t['core'],t['unit']]['correct_quantity']+=decimal(t['amount'])
                tally['right_spec']+=int(any(matches(r,fields[-3:]) for r in rows))
                tally['total_'+t['kind']]+=1
                tally['correct_'+t['kind']]+=int(good and len(all_rows)==1)
                if t['kind']=='竖向':
                    tally['ends']+=1
                    tally['correct_ends']+=int(good and count==1)
                if t['kind']=='设备':
                    tally['devices']+=1
                    tally['device_hits']+=int(any(r['kind']=='设备' for r in rows))
                    tally['classes']+=int(any(matches(r,['kind','spec','category']) for r in rows))
                if t['kind']=='水平':
                    tally['lines']+=1
                    tally['line_hits']+=int(any(matches(r,['kind','panel','circuit']) for r in rows))
            tally['device_outputs']+=sum(r['kind']=='设备' for r in rows)
            partial=defaultdict(Counter)
            if wanted:
                rows.sort(key=lambda r:(not matches(r,fields),abs(decimal(r['amount'])-decimal(t['amount']))))
            for side,events in [('truth',[t] if wanted else []),('output',rows)]:
                for index,e in enumerate(events):
                    key=(e['kind'],e['spec'],e['core'],e['unit'])
                    partial[key,e.get('panel'),e.get('circuit'),index][side]+=decimal(e['amount'])
            for (key,panel,code,index),values in partial.items():
                v=values['output']-values['truth']
                values.update(absolute=abs(v),net=v,extra=max(0,v),missing=max(0,-v))
                totals[key].update(values)
                details.append(dict(id=id,panel=panel,circuit=code,copy=index,material=key,**{k:fmt(n) for k,n in values.items()}))
        inventory=defaultdict(list)
        for row in truth:
            inventory[row['panel'],row['circuit']].append(row['id'])
        listed=all(row.get('expected_members')==sorted(inventory[row['panel'],row['circuit']]) for row in truth)
        materials=[dict(material=k,quantity_coverage=ratio(g['correct_quantity'],g['truth']),relative=ratio(g['absolute'],g['truth']),
                        **{j:fmt(g[j]) for j in ('truth','output','extra','missing','absolute','net')}) for k,g in totals.items()]
        return dict(correct=tally['correct'],eligible=tally['eligible'],missing=tally['missing'],
                    duplicates=tally['duplicates'],false_release=tally['false_release'],held=tally['held'],
                    overreported=tally['reported']-tally['correct'],precision=ratio(tally['correct'],tally['reported']),
                    component_accuracy={k:ratio(tally['correct_'+k],tally['total_'+k]) for k in ('设备','水平','竖向','预留','高差')},
                    device_recall=ratio(tally['classes'],tally['devices']),device_precision=ratio(tally['classes'],tally['device_outputs']),
                    circuit_accuracy=ratio(tally['assigned'],tally['eligible']),line_recall=ratio(tally['line_hits'],tally['lines']),
                    vertical_accuracy=ratio(tally['correct_ends'],tally['ends']),traceability=ratio(tally['traceable'],tally['reported']),
                    complete_circuits=ratio(sum(all(v) for v in circuits.values()),len(circuits)) if listed else None,counts=dict(tally),
                    materials=materials,details=details)


def grade(truth,predicted,meta):
    require(all(text(meta.get(k)) for k in ('actor','engine','source','scope')) and
            meta.get('stage') in list('ABCD') and meta.get('mode') in ('K0','K1'),'运行范围不完整')
    require(all(decimal(meta[k])>=0 for k in ('automatic_seconds','manual_seconds')) and
            type(meta['decisions']) is int and meta['decisions']>=0 and
            (meta['stage']!='A' or meta['decisions']==0),'操作统计无效')
    require(all(row.get('reviewer')!=meta['actor'] for row in truth),'不能由本轮操作人兼任复算人')
    pin=hashlib.sha256(json.dumps(truth,sort_keys=True).encode()).hexdigest()
    return dict(warning=WARNING,meta=meta,truth_sha256=pin,score=score(truth,predicted),formal='NOT_RUN')


def compare_locked(raw,expected,submission,inputs=None):
    """Require a previously recorded external pin. The pin cannot authenticate the reviewer."""
    require(hashlib.sha256(raw).hexdigest()==expected,'独立计算书未封存或已变化')
    book=json.loads(raw)
    current=type(book) is dict and book.get('version')=='independent/1.6A.1'
    require(type(submission) is dict and set(submission)==({'meta','predicted','reviews','checked'}
            if current else {'meta','predicted'}),'程序输出不得携带对照答案')
    require(type(book) is dict and set(book)==({'version','source','scope','rows'}|({'manifest'} if current else set()))
            and (current or book['version']=='independent/1.6A' and inputs is None) and
            all(book[k]==submission['meta'].get(k) for k in ('scope','source')),'复算清册版本、原件或范围不一致')
    result=dict(grade(book['rows'],submission['predicted'],submission['meta']),locked_sha256=expected)
    if current:
        require(type(inputs) is dict,'必须提供采集结果，无采集时传空清单')
        c=coverage(book['manifest'],inputs,submission['reviews'],submission['checked'])
        s=result['score']
        s['coverage']=c
        for r in c['measured']:
            require(any(x['id']==r['ledger'] and x['state']=='应计' and x.get('source')==r['source']+'#'+r['handle']
                        for x in submission['predicted']),'无法核对计量来源')
        measured={r['source']+'#'+r['handle'] for r in c['measured']}
        c['unlinked_outputs']=[r['id'] for r in submission['predicted']
                               if r['state']=='应计' and r.get('source') not in measured]
        if c['unlinked_outputs']:
            c['complete']=False
        if not c['complete'] or s['traceability']!='1':
            for part in [s,*s['by_category'].values()]:
                part['complete_circuits']=None
    return result


def improvement(a,b):
    x,y=a['meta'],b['meta']
    require(x['mode']=='K0' and y['mode']=='K1' and a['truth_sha256']==b['truth_sha256'] and
            a.get('locked_sha256')==b.get('locked_sha256') and
            all(x[k]==y[k] for k in ('actor','stage','engine','scope','source')),'两次输入、范围、程序或操作配置不一致')
    return {k:b['score'][k]-a['score'][k] for k in ('correct','missing','duplicates','false_release','overreported')} | {
        k:fmt(decimal(y[k])-decimal(x[k])) for k in ('decisions','automatic_seconds','manual_seconds')}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description='仅供独立复算人员使用。请指定已授权的单份文件')
    parser.add_argument('action',choices=['inspect','grade','improvement'])
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--sha256')
    parser.add_argument('--review-html',type=Path,help='另存独立图面定位与审核页')
    parser.add_argument('--drawing',type=Path,action='append',help='逐份指定已授权的原图副本')
    parser.add_argument('--reference',type=Path)
    parser.add_argument('--frame')
    parser.add_argument('--sheet')
    args=parser.parse_args()
    content=args.source.read_bytes()
    if args.action=='inspect':
        value=inspect(content,args.sha256,args.frame,args.sheet)
    elif args.action=='grade':
        require(args.reference and args.reference.resolve()!=args.source.resolve(),'另行指定独立清册')
        inputs=None
        if args.drawing:
            inputs={}
            for path in args.drawing:
                raw=path.read_bytes()
                inputs[hashlib.sha256(raw).hexdigest()]=raw
        value=compare_locked(args.reference.read_bytes(),args.sha256,json.loads(content),inputs)
    else:
        value=improvement(*json.loads(content))
    if args.review_html:
        require(args.action=='grade' and value['score']['coverage'],'图面审核页需要绑定来源的新版独立清册')
        with args.review_html.open('x',encoding='utf8') as page:
            page.write(review_html(value['score']['coverage']))
    with args.output.open('x',encoding='utf8') as f:
        json.dump(value,f,ensure_ascii=False,allow_nan=False)
