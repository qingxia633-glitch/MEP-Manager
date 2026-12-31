"""V1.6A read-only book comparison. No project, registry or learning writes."""
import base64
import csv
import hashlib
import io
import json
import re
import unicodedata
import zipfile
from collections import defaultdict
from decimal import Decimal as D, localcontext

FIELDS='工程 楼栋 楼层 户型 户实例 房间 配电箱 回路 设备 图号 线路 来源编号 事件 分项 芯号 材料名称 规格 单位 数量 计算式 备注 调整依据 外部来源'.split()
MATERIAL=['材料名称','规格','单位']
DIMENSIONS=FIELDS[:FIELDS.index('材料名称')]
ALIASES=['工程名称 项目 项目名称全称 工程编号','楼号 楼栋号 栋号 单体','层 层号','户号 户型编号 住户','实例编号','房间名称 房号','箱号 配电箱号 箱',
         '空开回路 回路编号 回路号','设备编号 设备序号 设备号','图纸 图纸编号 图幅','稳定线路ID 线路编号 路径 稳定编号',
         '原线 来源ID 原始编号 图元 图线','事件ID','类型 分量 事项','芯 芯别 芯/管','名称 项目名称 材料名 设备名称',
         '材料规格 型号 规格型号 型号规格 材料','计量单位 数量单位','工程量 合计数量 条件量 人工量 原精度 原精度米 原始精度',
         '算式 计算公式 公式','说明 依据 计量依据 差异说明','调整原因 核减依据','出处 原始来源 工程量来源']
SOURCES=('软件自动算量','软件审核后算量','独立复算计算书','外部Excel工程量')
MAX=10000


def check(ok, message):
    if not ok:
        raise ValueError(message)


def clean(x):
    if x is None:
        return ''
    check(type(x) in (str,int,float) and len(str(x))<=4096 and '\0' not in str(x),'表格字段过长或格式不符')
    return str(x).strip()


def number(s,adjustment=''):
    s=clean(s)
    if s.startswith('-'):
        check(adjustment,'负数请填写调整依据')
        check(s[1:]==s[1:].strip(),'请检查调整数值')
        return number(s[1:]).copy_negate()
    check(re.fullmatch(r'[0-9]{1,20}(?:\.[0-9]{1,500})?',s),'数量须填写非负十进制数。公式请先另存为数值副本')
    return D(s)


def fmt(n):
    return format(n,'f').rstrip('0').rstrip('.') if n%1 else str(int(n))


def cells(raw,sheet):
    if not raw.startswith(b'PK'):
        try:
            data=raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            data=raw.decode('gb18030')
        return ['文本'],list(csv.reader(io.StringIO(data),delimiter='\t' if '\t' in data else ','))
    from openpyxl import load_workbook
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        check(len(z.infolist())<500 and sum(x.file_size for x in z.infolist())<32*1024**2,
              '工作簿过大，请另存需要的工作表')
        for x in z.infolist():
            name=x.filename.lower()
            check(not ('vba' in name or 'macrosheet' in name or name.endswith('.bin')),'不导入宏或二进制嵌入对象')
            if name.endswith(('.xml','.rels')):
                xml=z.read(x).replace(b'\0',b'').upper()
                check(b'<!DOCTYPE' not in xml and b'<!ENTITY' not in xml,'工作簿含外部声明')
    wb=load_workbook(io.BytesIO(raw),read_only=True,keep_links=False,data_only=False)
    try:
        names=[w.title for w in wb.worksheets if w.sheet_state=='visible']
        check(names and (sheet is None or sheet in names),'请选可见工作表')
        ws=wb[sheet or names[0]]
        check((ws.max_row or 0)<=MAX+100 and (ws.max_column or 0)<=80,'工作表超过 10000 行或 80 列')
        rows=[]
        ws.reset_dimensions()
        for row in ws.rows:
            check(len(row)<=80 and len(rows)<=MAX+100,'工作表范围过大')
            rows.append([clean(c.value) if c.data_type not in ('f','e') else '【公式或错误值，未执行】' for c in row])
        return names,rows
    finally:
        wb.close()


def key(s):
    return re.sub(r'[\s_()（）]','',unicodedata.normalize('NFKC',clean(s))).upper()


def hints(labels):
    found={}
    for k,names in zip(FIELDS,ALIASES):
        choices=[key(k)]+list(map(key,names.split()))
        matches=[(choices.index(key(s)),i) for i,s in enumerate(labels) if key(s) in choices]
        if len(matches)==1:
            found[k]=matches[0][1]
        elif k=='数量' and len([s for s in labels if key(s) in ('原精度','原精度米','原始精度')])==1:
            found[k]=next(i for i,s in enumerate(labels) if key(s) in ('原精度','原精度米','原始精度'))
    return found


def read(d):
    raw=base64.b64decode(d['file'],validate=True)
    check(0<len(raw)<=8*1024**2,'导入文件限 8 MiB')
    sheets,grid=cells(raw,d.get('sheet'))
    check(0<len(grid)<=MAX+100 and max(map(len,grid))<=80,'请检查工作表范围')
    header=d.get('header') or max(range(min(len(grid),50)),key=lambda i:len(hints(grid[i])))+1
    check(type(header) is int and 1<=header<=len(grid),'表头行超出范围')
    labels=grid[header-1]
    mapping=d.get('mapping',hints(labels))
    check(type(mapping) is dict and set(mapping)<=set(FIELDS) and
          all(type(i) is int and 0<=i<len(labels) for i in mapping.values()) and
          len(set(mapping.values()))==len(mapping),'同一列不能匹配两个字段')
    result=dict(sheets=sheets,sheet=d.get('sheet') or sheets[0],header=header,labels=labels,
                fields=FIELDS,mapping=mapping,unknown=[s for i,s in enumerate(labels) if s and i not in mapping.values()],
                preview=grid[header:header+5],digest=hashlib.sha256(raw).hexdigest(),rows=[])
    result['skipped']=0
    if d.get('preview'):
        return result
    check({'数量','单位'}<=mapping.keys() and {'规格','材料名称'}&mapping.keys(),'请匹配数量、单位及材料名称或规格')
    for j,line in enumerate(grid[header:],header+1):
        if not any(clean(x) for x in line):
            continue
        def cell(k):
            check(labels.count(k)==1 and labels.index(k)<len(line),f'第{j}行缺少唯一的{k}列')
            return clean(line[labels.index(k)])
        if '有效分量' in labels:
            marker=cell('有效分量')
            check(marker in ('0','1') and (marker=='0' or (cell('类别') in ('原户','修改演练') and cell('状态')=='已选')),
                  f'第{j}行的有效分量与原户审核状态冲突')
            if marker=='0':
                result['skipped']+=1
                continue
        elif ('口径' in labels and cell('口径')=='镜像参考') or ('类别' in labels and cell('类别')=='镜像'):
            result['skipped']+=1
            continue
        elif ('状态' in labels and '芯' in labels and '计量依据' in labels and
              cell('状态') not in ('隔离条件','修改演练')):
            result['skipped']+=1
            continue
        elif labels[:5]==['材料','单位','原户当前条件量','逐行复核','原精度米'] and len(line)==1 and line[0].startswith('整层原户已核分量'):
            result['skipped']+=1
            continue
        if labels[:3]==['稳定编号','回路','范围'] and cell('范围')=='无计量事件':
            result['skipped']+=1
            continue
        record={k:clean(line[i]) if i<len(line) else '' for k,i in mapping.items()}
        check(not any(re.fullmatch('合计|总计|小计',clean(x)) for x in line),'第%d行含汇总，请单独导入明细或汇总'%j)
        check(not any('【公式或错误值，未执行】' in x for x in record.values()),'第%d行映射到公式或错误值，未执行。请另存数值或取消映射'%j)
        try:
            validate(record)
        except ValueError as exc:
            raise ValueError(f'第{j}行 {exc}') from exc
        record['出处']=f"{result['sheet']} 第{j}行 / {result['digest']}"
        result['rows'].append(record)
    check(result['rows'],'没有可用数据行')
    return result


def validate(r):
    check(type(r) is dict and set(r)<=set(FIELDS+['出处']),'请核对行字段')
    row={k:clean(r.get(k)) for k in FIELDS+['出处']}
    check(row['单位'] and (row['规格'] or row['材料名称']),'材料或单位缺失')
    number(row['数量'],row['调整依据'])
    return row


def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def normalize(row):
    # Normalise only generic length, never conduit, wire or counts.
    units={'mm':'0.001','毫米':'0.001','m':'1','米':'1'}
    factor=units.get(row['单位'].lower())
    if not factor:
        return row
    with localcontext() as ctx:
        ctx.prec=600
        return dict(row,单位='米',数量=fmt(D(row['数量'])*D(factor)))


def percentage(amount,total):
    if total<=0:
        return None
    if not amount:
        return '0%'
    ratio=amount/total*100
    return (fmt(ratio) if ratio==ratio.to_integral_value() else format(ratio,'.10g'))+'%'


def metrics(left,right,extra,missing,correct,scorable):
    return {'软件数量':fmt(left),'对照数量':fmt(right),'差额':fmt(left-right),'绝对差额':fmt(extra+missing),
            '多算':fmt(extra),'漏算':fmt(missing),'相对差异':percentage(extra+missing,right),
            '正确数量':fmt(correct),'可核召回':scorable,
            '正确数量召回率':percentage(correct,right) if scorable else None}


def summary(detail,group):
    groups=defaultdict(list)
    for r in detail:
        groups[tuple(r[k] for k in group)].append(r)
    result=[]
    for keys,rows in groups.items():
        nums=[sum(D(r[k]) for r in rows) for k in ('软件数量','对照数量','多算','漏算','正确数量')]
        result.append(dict(zip(group,keys))|metrics(*nums,all(r['可核召回'] for r in rows))|{'待核条数':sum(i['状态']!='一致' for i in rows)})
    return result


def distinct(groups):
    for (a,m),(ls,rs) in groups.items():
        if len(ls)<=1 and len(rs)<=1:
            yield a,m,ls,rs,False
        else:
            # No ordering, quantity proximity or zero net delta proves allocation.
            for j in ls:
                yield a,m,[j],[],True
            for j in rs:
                yield a,m,[],[j],True


def compare(left,right,decisions=None,sources=None):
    explicit=sources is not None
    decisions={} if decisions is None else decisions
    sources=list(SOURCES[1:3]) if sources is None else sources
    check(type(sources) is list and len(sources)==2 and all(x in SOURCES for x in sources)
          and type(decisions) is dict,'来源或决定无效')
    for side in (left,right):
        check(type(side) is list and 0<len(side)<=MAX,'两侧分别需要 1 至 10000 条记录')
    raw=[[validate(r) for r in side] for side in (left,right)]
    books=[[normalize(r) for r in side] for side in raw]
    dims=[k for k in DIMENSIONS if all(any(r[k] for r in side) for side in books)]
    mat=[k for k in MATERIAL if all(any(r[k] for r in side) for side in books)]
    check(len(mat)>1,'材料字段口径不同，请重新匹配')
    groups={}
    by_identity=defaultdict(set)
    for n,rows in enumerate(books):
        for j,r in enumerate(rows):
            a=tuple(r[k] for k in dims)
            m=tuple(r[k] for k in mat)
            check(any(m[:-1]),'请统一材料名称及规格列')
            groups.setdefault((a,m),[[],[]])[n].append(j)
            by_identity[a].add(m)
    detailed=bool(set(dims)&{'来源编号','事件','线路','设备'})
    collapsed=[k for k in DIMENSIONS+MATERIAL if k not in dims+mat and any(r[k] for side in books for r in side)]
    pin=digest([sources,raw])
    result=[]
    with localcontext() as ctx:
        ctx.prec=600
        for a,m,ls,rs,duplicate in distinct(groups):
            item=dict(zip(dims+mat,a+m))
            pairs=[[side[j] for j in indices] for side,indices in zip(books,[ls,rs])]
            vals=[sum((D(x['数量']) for x in p),D(0)) for p in pairs]
            diff=vals[0]-vals[1]
            flags=[]
            partial=bool(collapsed)
            # A column present in both books need not identify every row. Blank IDs
            # cannot corroborate one another or authorize a drawing jump.
            required={'工程','楼栋','楼层','户型','户实例','配电箱','回路','图号','线路','来源编号','事件','规格'}
            if item['单位']=='单线米':
                required.add('芯号')
            if item['单位'] in ('件','台','个'):
                required.add('设备')
            missing=[k for k in item if k in required and not item[k]]
            if missing:
                flags.append('身份缺失待核（'+'、'.join(missing)+'）')
                partial=True
            sourced=all(x['外部来源'] or (name!='外部Excel工程量' and x['出处'])
                        for name,p in zip(sources,pairs) for x in p)
            if explicit and not sourced:
                flags.append('缺少来源待核')
            if explicit and not item.get('工程'):
                flags.append('工程未核')
            if collapsed:
                flags.append('字段不全待核')
                partial=True
            if not detailed:
                flags.append('仅共同粒度' if '回路' in dims else '仅总量')
            if not ls or not rs:
                flags.append('无法匹配')
                if any(a) and len(by_identity[a])>1:
                    flags.append('疑似材料错误')
            if duplicate:
                flags.append('疑似重复计量，未分配')
                partial=True
            if min(vals)<0:
                flags.append('负数调整')
            if diff:
                flags.append('多算' if diff>0 else '漏算')
            if ls and rs and sorted(x['计算式'] for x in pairs[0])!=sorted(x['计算式'] for x in pairs[1]):
                flags.append('算式待核')
            rid=digest([pin,a,m,ls,rs])
            scorable=bool(detailed and item.get('工程') and sourced and not partial and min(vals)>=0)
            item.update(metrics(*vals,max(diff,D(0)),max(-diff,D(0)),min(vals) if scorable else D(0),scorable))
            item.update(id=rid,状态='、'.join(flags) or '一致',定位=ls if detailed and not partial and any(item.get(k) for k in ('来源编号','事件','设备','线路')) else [],
                        左行=ls,右行=rs,复核意见='',复核量=None,判断原因='')
            if rid in decisions:
                d=decisions[rid]
                check(type(d) is dict,'复核决定格式无效')
                reason=clean(d.get('reason'))
                op=d.get('choice')
                check(reason and op in ('采用软件','采用对照','手工修改','暂缓'),'请选择复核意见并说明原因')
                check((op!='采用软件' or ls) and (op!='采用对照' or rs),'缺失量不能按零采用')
                value=fmt(number(d.get('value'),reason)) if op=='手工修改' else {'采用软件':fmt(vals[0]),'采用对照':fmt(vals[1])}.get(op)
                item.update(复核意见=op,复核量=value,判断原因=reason)
            result.append(item)
        check(set(decisions)<={i['id'] for i in result},'比较范围已变，旧决定失效')
        out={'明细':result,'口径':dims+mat,'缺列':collapsed,'总量':summary(result,['单位']),'材料':summary(result,mat)}
        for axis in ('回路','房间','设备','线路'):
            group=[k for k in ('工程','楼栋','楼层','户型','户实例','图号','配电箱','回路',axis) if k in dims]
            out[axis]=summary(result,list(dict.fromkeys(group))+mat) if axis in dims else []
        return out


def export(out,d):
    buf=io.StringIO()
    writer=csv.writer(buf)
    def write(row):
        writer.writerow(["'"+v if type(v) is str and v.lstrip().startswith(('=','+','-','@')) and
                         not re.fullmatch(r'-[\d.]+',v) else v for v in row])
    write(['工程差异计算书','左侧减右侧','相对差异按逐项绝对差合计除以右侧数量','逐行取较小非负量之和除以对照量，缺依据不报召回，重复键为未分配双侧敞口，仅供复核',*d['sources']])
    for k in ('总量','材料','回路','房间','设备','线路','明细'):
        write([k])
        for i,r in enumerate(out[k]):
            labels=[x for x in r if x not in ('id','定位','左行','右行')]
            if i==0:
                write(labels+(['左侧行号','右侧行号'] if k=='明细' else []))
            write([r[x] for x in labels]+([','.join(str(n+1) for n in r[j]) for j in ('左行','右行')] if k=='明细' else []))
    for side,name in zip(['left','right'],d['sources']):
        write([name])
        fields=FIELDS+['出处']
        write(['行号']+fields)
        for j,r in enumerate(d[side],1):
            write([j]+[r.get(k) for k in fields])
    return dict(csv=buf.getvalue())


def dispatch(d):
    if d['op']=='read':
        try:
            return read(d)
        except (KeyError,UnicodeError,zipfile.BadZipFile,csv.Error) as e:
            raise ValueError('请检查工作表名称和文件格式') from e
    check(d['op'] in ('compare','export'),'未知对量操作')
    out=compare(d['left'],d['right'],d.get('decisions'),d['sources'])
    return export(out,d) if d['op']=='export' else out
