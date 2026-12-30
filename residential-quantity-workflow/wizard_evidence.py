"""Recheck installation evidence on source instances. See WIZARD-V3.md."""
import re

import installation_evidence as installation
from cad_dxf import first, normal, num
from decimal import Decimal
from socket_budget import require


def _values(db, h):
    """Include attributes omitted from drawing display (60) as possible contradictions."""
    tags=set()
    for key in db.ch[h]:
        r=db.raw[key]
        if first(r,0)!='ATTRIB':
            continue
        require(r.get('330')==[h] and len(r.get('1',[]))==len(r.get('2',[]))==1
                and len(r.get('70',['0']))==1 and first(r,70,'0').isdigit(),'属性来源不完整')
        tag=first(r,2)
        require(tag and tag not in tags,'属性重名')
        tags.add(tag)
        value=first(r,1)
        if value:
            yield tag,value


def foreign_layer(name):
    from installation_evidence import foreign_system
    return (not name or foreign_system(name) or re.search(
        r'取消|不计|停用|作废|拆除|废弃|待拆|其他专业|弱电|消防|报警|综合布线|给排水|暖通|'
        r'(?<![A-Z])(?:FIRE|FAS|ELV|HVAC|CANCELLED|DEMOLITION)(?![A-Z])',name.upper()))


def plane_text(db,key):
    """Only horizontal, unaligned model TEXT uses the observed insertion point directly."""
    r=db.raw[key]
    native_fields(r,key)
    return (first(r,0)=='TEXT' and r.get('330')==[db.model] and normal(r)==[0,0,1]
            and not foreign_layer(first(r,8))
            and all(len(r.get(str(k),[]))<=1 and num(r,k)==0 for k in (60,67,71,72,73))
            and all(len(r.get(str(k),[]))<=1 and abs(num(r,k))<=1e-7 for k in (30,31,38,50,51)))


def _legend_plane(db, row, shaped):
    sample,=row['samples']
    h=sample['h']
    native_fields(db.raw[h],h)
    if foreign_layer(first(db.raw[h],8)):
        return False
    t=db.transform(h)
    x,y,z=map(abs,t['scale'])
    if (db.raw[h].get('330')!=[db.model] or t['normal']!=[0,0,1] or t['insertion'][2]!=0
            or x!=y or not shaped and (x!=1 or z!=1)):
        return False
    for cell in (row,*row['ratings'],*row['mounting_cells']):
        key=cell['native_reference'][-1]
        r=db.raw[key]
        if first(r,0)!='TEXT':
            # The atlas's existing decoded proxy contract is independent of native TEXT.
            if key not in db.decoded:
                return False
            continue
        if not plane_text(db,key):
            return False
    return True


_UNITS={'V':'V','伏':'V','伏特':'V','A':'A','安':'A','安培':'A',
        'W':'W','瓦':'W','瓦特':'W','HZ':'HZ','赫兹':'HZ'}
_ELECTRIC=re.compile(r'(\d+(?:\.\d+)?)(HZ|V|A|W|伏特?|安培?(?!装)|瓦特?|赫兹)(?![A-Z])')
_FEED=re.compile(r'(?:回路(?:编号)?|CIRCUIT)[:=为]?([A-Z]{1,4}[1-9]\d*)(?![A-Z0-9.-])')


def _ratings(texts):
    values={}
    for raw in texts:
        s=installation.normalized(raw)
        for n,u in _ELECTRIC.findall(s):
            if values.setdefault(_UNITS[u],Decimal(n))!=Decimal(n):
                return False
    return True


def compatible(db, device, row, floor, bound_feed=None, *, family=None):
    if not _legend_plane(db,row,device.get('shape')):
        return False
    texts=[row['text'],*[cell['text'] for cell in row['mounting_cells']+row['ratings']]]
    owners={row['samples'][0]['h']}
    for sym in (device,*device['aliases'].values()):
        if foreign_layer(first(db.raw[sym['native_reference'][-1]],8)):
            return False
        owners.add(sym['native_reference'][-1])
    for owner in list(owners):
        children=db.members(db.definition(owner),'INSERT')
        if len(children)>1:
            return False
        for child in children:
            if db.raw[child].get('330')!=[db.definition(owner)] or db.members(db.definition(child),'INSERT'):
                return False
            owners.add(child)
    for h in owners:
        for tag,value in _values(db,h):
            if family and h in family['owners'] and tag=='A' and value==family['hidden']:
                continue  # Explicitly reviewed as a family tag, never an installation rule.
            if tag not in ('A','$TEXT$','REMARK','备注',*installation._TYPED):
                return False
            if tag=='A' and re.fullmatch(r'[a-zA-Z0-9_.+-]+',value) and not _ELECTRIC.search(value.upper()):
                continue
            raw=installation.normalized(value)
            if tag in installation._FEED_KEYS:
                raw='回路:'+raw
            feed=_FEED.fullmatch(raw) or re.fullmatch(
                r'(?:供电|电源)'+_FEED.pattern,raw) or installation._FEED.fullmatch(raw)
            if feed:
                if not bound_feed or bound_feed()!=feed[1]:
                    return False
                continue
            if '回路' in raw or 'CIRCUIT' in raw or installation._FEED.search(raw):
                return False
            statement=installation.attribute_text(tag,value)
            if (not statement and tag not in installation._TYPED or
                    re.search('管|穿线|取消|作废|不计|不装|改为|改用|变更|本段|不做|不设|均按|其余同|余同|除.+外|另有注明|其他专业|范围[之以]?外|不在|不属于|不纳入|不含|不包括|排除|非本[次期标]|另包|另行施工',statement)
                    or not installation._same_subject(statement,row['text']) and
                    not (tag=='A' and device.get('shape') and statement.startswith('普通') and
                         installation._same_subject(statement[2:],row['text'],explicit=True))):
                return False
            texts.append(statement)
    # "距完成面" is a finished-floor datum, even without 建筑 or 地面.
    return _ratings(texts) and installation.consistent(
        [re.sub(r'(?<!建筑)(?<!地面)完成面','建筑完成面',s) for s in texts],floor)


def native_fields(record, name):
    """Single-valued fields are not lists of optional alternate coordinates."""
    kind=first(record,0)
    fields='5 8 60 67 410 330 210 220 230 38'.split()
    if kind in ('INSERT','TEXT','ATTRIB','BLOCK','LINE','CIRCLE','ARC','POINT'):
        fields.extend('1 2 10 20 30 11 21 31 40 41 42 43 50 51 66 70 71'.split())
        require('10' in record and '20' in record, '原生位置不完整 '+name)
    if kind=='SOLID':
        fields.extend(str(start+i) for start in (10,20,30) for i in range(4))
    if kind=='LWPOLYLINE':
        fields.extend(['70','90'])
    if kind=='ACAD_PROXY_ENTITY':
        fields.extend(['91','93'])
    require(all(len(record.get(code,[]))<=1 for code in fields),'原生字段重复 '+name)


def survey_fields(db):
    entities=set(db.entities)
    for h,r in db.raw.items():
        if first(r,0) in ('LINE','LWPOLYLINE') and h in entities:
            continue  # Model-space paths are independently checked before issuing pipe/wire.
        if first(r,0) in ('INSERT','TEXT','ATTRIB','BLOCK','LINE','CIRCLE','ARC','POINT','LWPOLYLINE','ACAD_PROXY_ENTITY'):
            native_fields(r,h)


def wall_identities(root, sources):
    from dwelling_input import load
    for role in ('plan','detail'):
        source=load(root/sources[role]['file'])
        for block in source['blocks'].values():
            handles=[line['h'] for line in block['items']]
            require(all(isinstance(h,str) and re.fullmatch('[1-9A-F][0-9A-F]*',h) for h in handles) and
                    len(handles)==len(set(handles)),'墙图块内原生身份重复或不完整')


def other_rows(db,body,row,role,floor):
    """Allow only fully aligned sibling storeys with the same complete columns."""
    from decimal import Decimal
    selected=[db.raw[h] for h in row['cells']]
    x,y=Decimal(first(selected[0],10)),Decimal(first(selected[0],20))
    siblings={}
    offsets=[(Decimal(first(r,10)),Decimal(first(r,20))-y) for r in selected]
    pattern=r'([1-9]\d{0,2})'+('F' if role=='section' else '')
    for h in body:
        rec=db.raw[h]
        if h in row['cells'] or first(rec,0)!='TEXT' or Decimal(first(rec,10))!=x:
            continue
        match=re.fullmatch(pattern,first(rec,1))
        if not match:
            continue
        label=match[1]
        dy=Decimal(first(rec,20))
        require(label not in siblings and label!=floor and abs(dy-y)>=1000,'楼层行重叠或重复')
        cells=[]
        for i,(col,offset) in enumerate(offsets):
            candidates=[k for k in body if first(db.raw[k],0)=='TEXT'
                        and Decimal(first(db.raw[k],10))==col and Decimal(first(db.raw[k],20))==dy+offset]
            require(len(candidates)==1,'其他楼层存在缺列或竞争列')
            k=candidates[0]
            r=db.raw[k]
            require(k not in row['cells'] and first(r,8)==first(selected[i],8)
                    and len(r.get('1',[]))==1 and r.get('60',['0'])==['0']
                    and (k==h if i==0 else re.fullmatch(r'-?\d+(?:\.\d+)?',first(r,1))),
                    '其他楼层存在非数值或异层文字')
            cells.append(k)
        siblings[label]=cells
    return siblings
