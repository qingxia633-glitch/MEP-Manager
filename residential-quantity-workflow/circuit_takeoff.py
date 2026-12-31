"""Source-rebuilt conditional circuit takeoff. See CIRCUIT-TAKEOFF.md."""
from circuit_supplement import supplement, boxes_by_route
from circuit_patterns import socket_role, system_role, laying_pair
from decimal import Decimal as D, localcontext
from itertools import pairwise
from math import dist
from pathlib import Path
import re
from time import perf_counter
from intake_index import index as survey_index, stage

from auto_requests import _cells
from cad_capture import schedule
from cad_dxf import first, normal, num
from contacts import residual
from dwelling_input import floors, verify_table
from init_project import initialize, _inputs
from power_schedule import _voids
from socket_budget import require, key_of
from wizard_evidence import foreign_layer, native_fields, plane_text
from wizard_feed import _arrows, _face, _paths, length
from wizard_instances import observe_instances, _symbols
from wizard_native import EPS, one
from project_registration import _matrix, _inverse
from wizard_walk import partition

DECISIONS = {
    'scope':'本户采用图签毫米及所列楼层资料。表中标高为米，层高为毫米，所示端部无局部升降。',
    'schedule':'按可见系统行和回路引线计图示单管，核对后台属性差异，排除共管及重复。',
    'bottom':'按安装底边计独立进出端，弱电箱内电源采用箱底。FC/WC 按本层板顶，CC/WC 须另核上层板。',
    'ceiling':'核对上层结构板顶及墙内端段，沿顶范围无局部升降，不与沿地混用。',
    'laundry':'逐段核对厨房至油烟机交叉留白连续、洗衣机图例与位置偏差、回路及图层差异。仅计油烟机至洗衣机实画水平线。',
    'allowance':'本次预算采用附件二 QD.007，按户箱参考宽加高给每芯预留一次。',
    'arms':'弱电箱内电源图示各支路按同回路独立引出，至各首个插座止。',
    'bedside':'床头插座按图示一进一出独立计端，延续至下一只普通插座。',
    'arrival':'单独核对床头下游五孔进端，按同墙图示底边独立引入。未核其余接出端。',
    'crossing':'厨房干线两端之间为交叉留白，横穿线路独立，留白全长只补一次。',
}
BASE = ('scope','schedule')
CORES = ('L','N','PE')
ERRORS = (ValueError, KeyError, TypeError, IndexError, ArithmeticError, AttributeError)


def _classify(events, decisions):
    return [dict(e,status='confirmed' if set(e['requires'])<=set(decisions) else 'suggested')
            for e in events]


def _meters(line):
    raw=line['raw_mm']
    require(len(raw)==len(line['world'])>=2 and all(
        list(map(float,p))==q[:2] and q[2]==0 for p,q in zip(raw,line['world'])), '原图坐标不符')
    for a,b,c in zip(raw,raw[1:],raw[2:]):
        u,v=([D(x)-D(y) for x,y in zip(p,b)] for p in (a,c))
        require(u[0]*v[1]!=u[1]*v[0] or sum(x*y for x,y in zip(u,v))<=0,'原线局部折返重叠')
    # Non-adjacent legs can retrace one another after an endpoint edit.
    # A point contact or a transverse crossing has no shared length.
    legs = list(pairwise([tuple(map(D, pt)) for pt in raw]))
    for i, (a,b) in enumerate(legs):
        dx,dy = b[0]-a[0], b[1]-a[1]
        require(dx or dy, '原线存在零长段')
        axis = 0 if dx else 1
        lo,hi = sorted((a[axis],b[axis]))
        for c,d in legs[i+2:]:
            if all(dx*(q[1]-a[1]) == dy*(q[0]-a[0]) for q in (c,d)):
                left,right = sorted((c[axis],d[axis]))
                require(min(hi,right) <= max(lo,left), '同一线路非相邻段重叠')
    return sum(length([x,y]) for x,y in pairwise(raw))*D('0.001')


def _reserve(row, cabinet):
    require(row['model'] and row['size'] and row['n']==len(CORES) and
            row['traces'].get('.'.join(CORES)), '户箱截面或逐芯依据不全')
    require(all(type(cabinet[k]) is str and re.fullmatch(r'[1-9]\d*',cabinet[k])
                for k in ('width_mm','height_mm')),'户箱尺寸须为正整数毫米')
    w,h=D(cabinet['width_mm']),D(cabinet['height_mm'])
    require(min(w,h)>0,'户箱参考尺寸不完整')
    return {core:(w+h)*D('0.001') for core in CORES}


def _vertical(levels, height, incoming, method='FC/WC'):
    require(type(height) is str and re.fullmatch(r'\d+(?:\.\d+)?',height),'端部高度未取得')
    slab,finish=D(levels['slab_m']),D(levels['finish_m'])
    require(finish>=slab and D(height)>0,'标高或高度方向冲突')
    bottom=finish+D(height)
    side=laying_pair(method)
    require(side is not None,'端部分段敷设范围待核')
    if levels.get('upper_m') is not None:
        require(D(levels['upper_m'])>bottom,'设备底边超出本层')
    if side=='CC/WC':
        upper=levels.get('upper_m')
        require(type(upper) is str and re.fullmatch(r'-?\d+(?:\.\d+)?',upper) and D(upper)>bottom,
                '上层结构板依据不完整或低于底边')
        slab=D(upper)
    return (slab,bottom) if incoming else (bottom,slab)


def _read_levels(root,draft):
    with localcontext() as ctx:
        ctx.prec=220
        start=perf_counter()
        levels=_levels(root,draft)
        return levels,perf_counter()-start


def _level_key(root,d):
    return ('levels',root,d['selection']['floor'],key_of([d['project']['sources'],d['tables']]))


def prefetch_levels(root,d):
    from intake_index import pool
    cache=survey_index()
    if cache is not None and 'workers' in cache:
        subset=dict(selection=d['selection'],project=dict(sources=d['project']['sources']),tables=d['tables'])
        cache[_level_key(root,d)]=pool().submit(_read_levels,root,subset)


def _levels(root, draft):
    """Keep every matching row. A consensus value never identifies a specific section."""
    rows=draft['tables']
    files={}
    refs={}
    for k in ('section','structure','check'):
        path=root/draft['project']['sources'][k]['file']
        with path.open('rb') as stream:
            units=re.findall(rb'\$INSUNITS\s+70\s+(\d+)',stream.read(65536))
        require(units in ([b'0'],[b'4']),'层表单位冲突')
        files[k]=path
        group=rows[k]
        require(group and len({tuple(r['texts']) for r in group})==1 and
                (len(group)==1 or k=='section') and
                len({(r['owner'],tuple(r['cells'])) for r in group})==len(group),
                '缺少同层三表或标高有竞争')
        # Recheck one full tuple with the independent raw-cell reader. All other
        # rows were read from aligned visible DXF pairs by project_fields.
        refs[k]={field:group[0][field] for field in ('owner','cells')}
    data=floors(files,refs,draft['selection']['floor'])
    verify_table(data['cells']['structure'],data['cells']['check'])
    return dict(data,observations=rows,applicability='需核本层及端部适用范围')


def _sheet_cells(db,sheet):
    capture=dict(raw=db.raw,decoded=db.decoded,sheets={sheet['sheet']:sheet['frame']})
    return list(_cells(capture,sheet['sheet'],db.model))


def _profile(db,sheet,row):
    x=row['heading']['location'][0]
    y=row['cells'][2]['location'][1]
    step=row['heading']['height']
    h,t,p=one((v for v in _sheet_cells(db,sheet)
               if abs(v[2][0]-x)<=step and v[2][1]<y and '底边距地' in v[1]),'户箱安装说明')
    m=re.fullmatch(r'嵌墙暗装，底边距地(\d+(?:\.\d+)?)m\s+参考尺寸（宽x高x厚）:'
                   r'([1-9]\d*)x([1-9]\d*)x[1-9]\d*（mm）',t)
    require(m and D(m[1])>0 and not foreign_layer(first(db.raw[h],8)),'户箱底边或规格冲突')
    return dict(native_reference=[db.model,h],text=t,location=p,bottom_m=m[1],
                width_mm=m[2],height_mm=m[3],physical_port=None)


def _weak_legend(db,sheet):
    cells=_sheet_cells(db,sheet)
    pairs=[(h,p,i,q) for h,t,p in cells if t=='DD' for i,u,q in cells if u=='多媒体箱'
           and q[0]>p[0] and abs(q[1]-p[1])<.3*(q[0]-p[0])]
    mark,p,q=one({(h,tuple(p),tuple(q)) for h,p,i,q in pairs},'多媒体箱代号及图例')
    width=q[0]-p[0]
    right=[(h,t) for h,t,r in cells if q[0]<r[0]<q[0]+15*width and abs(r[1]-q[1])<.25*width]
    h,t=one(((h,t) for h,t in right if t not in ('','个')),'多媒体箱安装依据')
    m=re.fullmatch(r'底边距地(\d+(?:\.\d+)?)米安装',t)
    require(m and D(m[1])>0,'多媒体箱底边不明')
    return dict(sheet=sheet['sheet'],code=mark,names=[v[2] for v in pairs],
                native_reference=[db.model,h],text=t,bottom_m=m[1],physical_port=None)


def _id(v):
    return v['native_reference'][-1]


def _point(path,end):
    return path['world'][-end]


def _on(p,path):
    return any(residual(p[:2],[a[:2],b[:2]])[0]<=EPS for a,b in pairwise(path['world']))


def _interference(a,b):
    """A tip inside a foreign interval or retraced geometry blocks inheritance."""
    for x,y in pairwise(a['world']):
        for u,v in pairwise(b['world']):
            if sum(dist(p,q)<=EPS for p in (x,y) for q in (u,v))>=2:
                return True
            for p,q,r in ((x,u,v),(y,u,v),(u,x,y),(v,x,y)):
                if min(dist(p,q),dist(p,r))>EPS and residual(p,[q,r])[0]<=EPS:
                    return True
    return False


def _walk(paths,hits,h,i):
    route=[]
    seen=set()
    while True:
        require(h not in seen,'线路异常闭合')
        seen.add(h)
        route.append((h,i))
        p=_point(paths[h],1-i)
        links=[(k,j) for k,line in paths.items() if k!=h for j in (0,1)
               if dist(p,_point(line,j))<=EPS]
        if hits.get((h,1-i)) or not links:
            return route
        h,i=one(links,'折点分支或竞争')


def _devices(db,obs,choice,feed):
    """Registration includes the locator panel and explicit enclosure/supply contact."""
    sheet=obs['sheets']['定位']
    view=obs['views']['定位']
    devices=list(_symbols(db,sheet,view))
    panel=feed['panel']['symbol']
    socket=one((v for v in choice['devices'] if v['native_reference']==feed['socket']),'本户专指插座')
    tip=socket['location']
    hits=[]
    for v in devices:
        if v['model']!='DD':
            continue
        paths=[path for path,kind,seg in db.geometry(_id(v)) if kind=='line' and residual(tip,seg)[0]<=EPS]
        if paths:
            hits.append((v,paths))
    box,contact=one(hits,'弱电箱轮廓与专用电源插点')
    require(any(a['k']=='$TEXT$' and a['v']=='DD' and a['flags']=='0' for a in box['attributes']),
            '箱体代号不可见')
    alias=one((v for v in devices if v['model']==panel['model'] and v['definition']==panel['definition']
               and dist(v['local'],panel['local'])<=EPS),'定位图户箱投影')
    face=_face(db,alias,_inverse(_matrix(view['frame'])))
    require(all(any(dist(p,q)<=EPS for q in face['local']) for p in feed['panel']['local']),
            '动力与定位户箱轮廓不符')
    for v in (panel,alias,box,feed['standard']['symbol']):
        require(not any(a['v'] for a in v['attributes'] if a['k'] not in ('A','$TEXT$')),
                '箱体有额外安装说明')
    return dict(locator=alias,box=box,contact=contact,inside=socket,
                installation='仅作图示多媒体箱底边依据，保留隐藏属性待核')


def _validate_line(db,line,feed,sheet,*,branch=False):
    r=db.raw[_id(line)]
    layer=feed['line']['layer']
    same=line['layer']==layer or (branch and '$0$' in layer and line['layer']==layer.rsplit('$0$',1)[1])
    require(first(r,0)=='LWPOLYLINE' and same and first(r,8)==line['layer']
            and not foreign_layer(line['layer']) and normal(r)==[0,0,1]
            and not any(num(r,i) for i in (38,60,67,70)) and not {'30','31','11','21'}.intersection(r)
            and all(x==0 for x in map(float,r.get('42',[]))) and
            {k:v for k,v in r.items() if int(k)>=1000}==feed['background'],'原线专业、单位或扩展属性冲突')
    from project_atlas import _contains
    require(all(_contains(sheet['frame']['boundary'],p) for p in line['world']),'跨图幅线路')
    raw=[list(pt) for pt in zip(r['10'],r['20'],strict=True)]
    require(len(raw)==int(first(r,90)) and len(set(map(tuple,raw)))==len(raw),'重复或丢失原段')
    return dict(line,raw_mm=raw)


def _topology(db,obs,choice):
    sheet,view=obs['sheets']['动力'],obs['views']['动力']
    paths={_id(v):v for v in _paths(db,sheet,view)}
    geometry={_id(s):list(db.geometry(_id(s))) for s in _symbols(db,sheet,view)}
    hits={}
    for h,line in paths.items():
        for i in (0,1):
            p=_point(line,i)
            hits[h,i]={}
            for dev,pieces in geometry.items():
                refs=[piece[0] for piece in pieces if db.distance(p,piece)<=EPS]
                if refs:
                    hits[h,i][dev]=refs
    arrows=list(_arrows(db,sheet))
    leaders={h:[a for a in arrows if any(_on(p,line) for p in a['tips'])] for h,line in paths.items()}
    marks=sorted(obs['views']['定位']['markers'],key=lambda m:m['location'][:2])
    index=marks.index(choice['marker'])
    by_point={tuple(p):None for l in paths.values() for p in l['local']}
    owners=partition([m['location'][:2] for m in marks],obs['wall_context'],list(by_point))
    by_point.update(zip(by_point,owners))
    return paths,hits,leaders,{h:[by_point[tuple(p)] for p in line['local']] for h,line in paths.items()},index


def _system(db,draft,feed):
    sheet=one((s for s in draft['atlas']['sheets'] if s['sheet']==feed['row']['sheet']
               and s['source']==feed['row']['directory']['source']),'系统图幅')
    row=feed['row']
    ref=sheet['frame']['native_reference']
    require(ref[0]==db.model and db.owner(ref[1])==db.model,'系统图框归属异常')
    sheets={sheet['sheet']:dict(category='配电系统',boundary=sheet['frame']['boundary'],frame=ref[1])}
    rows=schedule(db,sheets,draft['selection']['layout'],row['panel'])
    for r in rows:
        methods=[m for name in r['traces'] for m in re.findall(r'(?:^|\s)(FC|CC)$',name)]
        if r['laying']:
            require(methods==[r['laying'].split('/')[0]],'系统行敷设冲突或存在未分配的混合区段')
        for path in r['traces'].values():
            for h in path:
                native_fields(db.raw[h],h)
            require(not foreign_layer(first(db.raw[path[-1]],8)) and
                    (len(path)>1 or plane_text(db,path[0])),'系统表文字专业或坐标冲突')
    selected=one((v for v in rows if v['label']==row['label']),'户箱专指行')
    require(selected['panel_h']==_id(row['heading']) and selected['n']==len(CORES) and
            selected['pipe']==row['terms']['pipe'] and selected['model']+selected['size']==row['terms']['wire']
            and all(selected['traces'][v['text']]==[_id(v)] for v in row['cells']),'系统表复核不一致')
    return sheet,rows


def _ledger(db,obs,choice,proof,issues):
    feed=choice['feed']
    panel=_id(feed['panel']['symbol'])
    socket=one((v for v in choice['devices'] if v['native_reference']==feed['socket']),'箱内供电位置')
    supply=_id(socket['aliases']['动力'])
    first_edge=_id(feed['line'])
    row=one((r for r in proof['rows'] if r['label']==feed['row']['label']),'系统行')
    selected=obs['sheets']['动力']
    with stage('geometry'):
        lines,hits,leaders,owners,index=_topology(db,obs,choice)
    known={_id(v['aliases']['动力']):v for v in choice['devices'] if '动力' in v['aliases']}
    power=proof['power']={}
    events={}
    seen=set()
    for h,line in lines.items():
        power[h]=dict(layer=line['layer'],native_reference=line['native_reference'],contacts=[hits[h,i] for i in (0,1)],leaders=leaders[h],
                      owners=owners[h],local=line['local'],world=line['world'])
    proof['marker_index']=index

    def validate(h,leader=None,*,branch=False):
        valid=_validate_line(db,lines[h],feed,selected,branch=branch)
        require(not any(k!=h and _interference(line,valid) for k,line in lines.items()),
                '与其他原线重叠或存在未决分支')
        require(leaders[h]==([] if leader is None else [leader]),'引线竞争')
        if leader:
            tip=one(leader['tips'],'本段引线')
            require(sum(_on(tip,v) for v in lines.values())==1 and
                    all(dist(tip,p[:2])>EPS for p in valid['world']) and
                    not foreign_layer(first(db.raw[_id(leader)],8)), '标注归属不唯一')
        for i,owner in enumerate(owners[h]):
            end=0 if i==0 else 1 if i==len(owners[h])-1 else None
            require(owner==index or owner is None and end is not None and
                    list(hits[h,end])==[supply], '户界不清或跨户')
        require(h not in seen,'原线重复计量')
        power[h]['raw_mm']=valid['raw_mm']
        power[h]['factor']='0.001'
        return _meters(valid)

    def add(kind,h,m,requires,*,r=row,device=None,end=None,core=None,z=(None,None),points=None):
        require(m>0 and r['n']==3 and r['model'] and r['size'] and r['pipe'] and
                re.fullmatch(r'[1-9]\d*(?:\.\d+)?',r['size']) and 'L.N.PE' in r['traces'],
                '材料、根数或长度冲突')
        k=key_of([proof['selection'],choice['id'],selected['sheet'],r['panel'],r['label'],
                  kind, None if core else h,device,end,core])
        require(k not in events,'端部、原线或逐芯预留重复')
        if kind=='horizontal':
            require(h not in seen,'重复管段')
            seen.add(h)
        if points is None:
            points=[] if core else [_point(lines[h],end)] if end is not None else lines[h]['world']
        events[k]=dict(id=k,kind=kind,edge=h,device=device,end=end,core=core,circuit=r['label'],
                       panel=r['panel'],sheet=selected['sheet'],laying=r['laying'],purpose=r['purpose'],
                       role=system_role(r['purpose']),
                       pipe=None if core else r['pipe'],wire=r['model']+r['size'],m=str(m),
                       pipe_m=None if core else str(m),wire_m={c:str(m) for c in ([core] if core else CORES)},
                       world=points,from_m=z[0],to_m=z[1],requires=list(requires),evidence=h,physical_port=None)

    def end_leg(h,i,dev,bottom,incoming,keys):
        side=laying_pair(row['laying'])
        if not side or not proof.get('levels') or not bottom:
            issues.append(f'{h} · {dev} 端部缺少标高、底边或分段敷设依据')
            return
        require(list(hits[h,i])==[dev],'端部接触竞争')
        try:
            z=_vertical(proof['levels'],bottom,incoming,side)
        except ERRORS as exc:
            issues.append(f'{h} · {dev} 端部待核 · {exc}')
            return
        if side=='CC/WC':
            keys+=('ceiling',)
        add('vertical',h,abs(z[0]-z[1]),keys+('bottom',),device=dev,end=i,z=list(map(str,z)))

    pi=one((i for i in (0,1) if list(hits[first_edge,i])==[panel]),'户箱出端')
    require(list(hits[first_edge,1-pi])==[supply],'专指进端不明')
    add('horizontal',first_edge,validate(first_edge,feed['line']['leaders'][0]),BASE)
    power[first_edge]['direction']=pi
    if proof.get('profile'):
        end_leg(first_edge,pi,panel,proof['profile']['bottom_m'],False,BASE)
        for core,m in _reserve(row,proof['profile']).items():
            add('allowance',first_edge,m,BASE+('allowance',),device=panel,end=pi,core=core)
    weak=proof.get('weak') and proof.get('legend',{}).get('bottom_m')
    end_leg(first_edge,1-pi,supply,weak,True,BASE)

    def connected(dev):
        return [(h,i) for (h,i),items in hits.items() if dev in items]

    def run(h,i):
        require(len(hits[h,i])==1,'多端口竞争')
        chain=_walk(lines,hits,h,i)
        measured=[(k,j,validate(k)) for k,j in chain]
        k,j=chain[-1]
        target=one(hits[k,1-j],'支路图示终端')
        require(all(dist(_point(lines[h],n),_point(lines[k],1-j))>EPS
                    for h,n in connected(target) if (h,n)!=(k,1-j)), '设备端部重叠')
        require(target in known and target!=supply and
                not any(leaders[edge] for edge,_ in connected(target)), '支路跨户或末端有其他标注')
        dev=known[target]
        legend=one(dev['legend_candidates'],'终端图例')
        role=socket_role(legend)
        require(legend['status']=='candidate' and role and role['purpose'] in ('ordinary','bedside'),
                '支路用途或额定值冲突')
        return measured,target,legend

    def commit(parts,keys):
        for h,i,m in parts:
            power[h]['direction']=i
            add('horizontal',h,m,keys)

    def arrival(parts,target,legend,keys):
        h,i,_=parts[-1]
        role=socket_role(legend)
        bottom=role['bottom_m']
        require(bottom,'设备底边未明')
        dev=known[target]
        power[h]['target']=dev['native_reference']
        if role['purpose']=='ordinary':
            wall=one((w for w in obs['wall_context']
                      if residual(dev['local']+[0],w['location'][2:])[0]<=EPS),'两图共同墙线')
            power[h]['wall']=wall
        end_leg(h,1-i,target,bottom,True,keys)
        return bottom

    if proof.get('weak'):
        try:
            outbound=[(h,i) for h,i in connected(supply) if h!=first_edge]
            require(len(outbound) in (1,2),'弱箱出口数不明确')
            runs=[run(h,i) for h,i in outbound]
            require(len({t for _,t,_ in runs})==len(runs) and
                    len({k for parts,_,_ in runs for k,_,_ in parts})==sum(len(parts) for parts,_,_ in runs),
                    '支路闭环或重复设备')
            for parts,target,legend in runs:
                keys=BASE+('arms',)
                h,i,_=parts[0]
                commit(parts,keys)
                end_leg(h,i,supply,weak,False,keys)
                try:
                    bedside=socket_role(legend)['purpose']=='bedside'
                    if bedside:
                        keys+=('bedside',)
                        j,n=one(((j,n) for j,n in connected(target) if j!=parts[-1][0]),'床头独立出端')
                        continuation,t,term=run(j,n)
                        require(socket_role(term)['purpose']=='ordinary' and t not in {v for _,v,_ in runs},'床头下游用途不明')
                    bottom=arrival(parts,target,legend,keys)
                    if bedside:
                        commit(continuation,keys)
                        end_leg(j,n,target,bottom,False,keys)
                        arrival(continuation,t,term,keys+('arrival',))
                except ERRORS as exc:
                    issues.append('支路末端待核 · '+str(exc))
        except ERRORS as exc:
            issues.append('弱电箱后续待核 · '+str(exc))
    _later(proof,lines,hits,leaders,owners,index,validate,add,issues,panel,known)
    proof['jumper_candidates']=_jumpers(known,power,events.values(),hits)
    for pair in proof['jumper_candidates']:
        issues.append(' / '.join(pair['ends'])+' 同墙双盒，无实画短接，核对同回路、项目中心距及新增或替代')
    return list(events.values())


def _common_kind(rows):
    """Allow only a shared device classification. Accessory options stay unresolved."""
    if not rows or any(r['exceptions'] for r in rows) or len({r['text'] for r in rows})!=1:
        return
    notes=[a['text'].strip() for r in rows for a in r['ratings']]
    mounts={tuple(a['text'].strip() for a in r['mounting_cells']) for r in rows}
    if len(notes)!=2 or len(mounts)!=1:
        return
    if (len(rows)==2 and all(len(r['ratings'])==1 for r in rows)
            and re.fullmatch(r'防水防尘灯（密闭型IP\d\d）',rows[0]['text']) and mounts=={('吸顶安装',)}):
        basic,backup=sorted(notes,key=len)
        if re.fullmatch(r'\d+W（LED）',basic) and re.fullmatch(
                re.escape(basic)+r'\s+自带蓄电池供电时间大于\d+min',backup):
            return '灯具'
    if (len(rows)==1 and (socket_role(rows[0]) or {}).get('purpose')=='kitchen'
            and len(next(iter(mounts)))==1 and re.fullmatch(
                r'底边距地\d+(?:\.\d+)?m安装',next(iter(mounts))[0])):
        basic,covered=sorted(notes,key=len)
        if re.fullmatch(r'\d+V\s+\d+A',basic) and covered==basic+' 配防溅面板':
            return '插座'


def _common_devices(db,obs,d,choice,proof,issues):
    """Projection and sample equality for accessory-only conflicts. Never choose a row."""
    from wizard_instances import _geometry
    from wizard_evidence import compatible
    legend=[r for r in d['atlas']['legend'] if r['sheet']==obs['sheets']['图例']['sheet']
            and r['source']==obs['sheets']['图例']['source']]
    records={k:list(_symbols(db,obs['sheets'][k],obs['views'][k])) for k in ('定位','动力','照明')}
    extra=supplement(db,obs,records,choice,legend,proof,issues)
    original=choice['devices']
    candidates=[]
    for dev in records['定位']:
        if (not dev['child_path'] or dev['nested_count']!=1 or
                any(dist(t['local'],dev['local'])<=EPS for t in original)):
            continue
        try:
            child=dev['child_path'][-1]
            tags=db.tags(child)
            rows=[r for r in legend if any(a['tags']==tags for a in r['samples'])]
            kind=_common_kind(rows)
            if not kind:
                continue
            side='照明' if kind=='灯具' else '动力'
            anchors=[t for t in original if t.get('display_adjustment') and side in t['aliases']
                     and t['layer']==dev['layer']]
            require(len(anchors)>=3,'图间平移依据不足')
            delta=anchors[0]['display_adjustment']['delta']
            require(all(dist(delta,v['display_adjustment']['delta'])<=EPS for v in anchors),'平移竞争')
            loc=[x+y for x,y in zip(dev['local'],delta)]
            alias=one((t for t in records[side] if dist(t['local'],loc)<=EPS),'原生投影')
            require(sum(dist(t['local'],dev['local'])<=EPS for t in records['定位'])==1 and
                    all(dev[k]==alias[k] for k in ('definition','model')) and
                    all(dev[k]==alias[k] for k in ('layer','signature','visible','child','child_attributes')) and
                    all(dev['transform'][k]==alias['transform'][k] for k in ('scale','rotation','normal')),
                    '设备投影归属冲突')
            code=_geometry(db,child)
            for item in (dev,alias):
                tr=item['transform']
                require(db.owner(_id(item))==db.model and tr['normal']==[0,0,1] and
                        tr['insertion'][2]==0 and abs(tr['scale'][0])==abs(tr['scale'][1])>0,'非平面投影')
                for a in item['attributes']+item['child_attributes']:
                    native_fields(db.raw[a['h']],a['h'])
            point=dev['local']
            family=None
            if kind=='插座':
                # The hidden name is explicitly shared by multiple visible spellings.
                require(tags.get('A')=='空调插座' and dev['visible'] and any(
                    t.get('family') and t['family']['hidden']==tags['A'] and t['visible']!=dev['visible']
                    for t in original),'隐藏名称缺少多样例印证')
                family=dict(hidden=tags['A'],visible=dev['visible'],owners=[child,rows[0]['samples'][0]['h']])
                pts=[p for _,k,seg in db.geometry(_id(dev)) if k=='line' for p in seg]
                from project_registration import _apply
                center=[(min(x)+max(x))/2 for x in zip(*pts)]
                point=_apply(_inverse(_matrix(obs['views']['定位']['frame'])),center)
            candidate=dict(dev,category=kind,aliases={side:alias},legend_candidates=rows,shape=code,
                           state='review',review_point=point,installation=None,physical_port=None,
                           accessory=None,limitation='只核对图示件，蓄电池或防溅面板另核',
                           display_adjustment=dict(delta=delta,witnesses=[a['native_reference'] for a in anchors]))
            for r in rows:
                sample=one(r['samples'],'图例样例')
                sh=sample['h']
                native_fields(db.raw[sh],sh)
                require(db.owner(sh)==db.model and not num(db.raw[sh],60) and _geometry(db,sh)==code and
                        compatible(db,candidate,r,d['selection']['floor'],family=family),'属性或样例冲突')
            if family:
                candidate['family']=family
            candidates.append(candidate)
        except ERRORS:
            continue
    if not candidates:
        return extra
    markers=sorted(obs['views']['定位']['markers'],key=lambda m:m['location'][:2])
    owners=partition([m['location'][:2] for m in markers],obs['wall_context'],
                     [v['review_point'] for v in candidates])
    return extra+[v for v,i in zip(candidates,owners) if i==markers.index(choice['marker'])]


def _investigate(root,d,obs,db,instance_id):
    group=one((c for c in obs['instance_choices'] if c['id']==instance_id),'本次住户实例')
    issues=[]
    proof=dict(selection=d['selection'],sources=d['project']['sources'],sheets=obs['sheets'],
               views=obs['views'],registration=obs['registration'],instance=group['id'],
               drawing_units=db.header['$INSUNITS'],levels=None)
    group=dict(group,devices=group['devices']+_common_devices(db,obs,d,group,proof,issues))
    for device in group['devices']:
        if device['category']=='插座':
            device['role_candidates']=[socket_role(row) for row in device['legend_candidates']]
    result=dict(version='residential-circuit/1',events=[],issues=issues,proof=proof,
                group={k:group[k] for k in ('id','name','devices','marker')},
                formal_quantity=None,purchase_quantity=None,actual_panel_allowance=None,complete=None)
    try:
        cache=survey_index()
        key=_level_key(root,d)
        if cache is not None and key in cache and not isinstance(cache[key],dict):
            with stage('level_wait','正在复核原生标高表'):
                cache[key],seconds=cache[key].result()
                cache['workers']['schedule_validation']={'levels':seconds}
        if cache is None or key not in cache:
            with stage('levels','正在复核剖面及结构原生标高表'):
                proof['levels']=_levels(root,d)
            if cache is not None:
                cache[key]=proof['levels']
        else:
            proof['levels']=cache[key]
    except ERRORS as exc:
        issues.append('三表标高待核 · '+str(exc))
    if not group.get('feed'):
        issues.extend([group['name']+' 未取得唯一户箱首段',*obs['issues']])
        return result
    feed=proof['feed']=group['feed']
    result['group']['internal_supplies']=[t for t in group['devices'] if t['native_reference']==feed['socket']]
    result['group']['devices']=[t for t in group['devices'] if t['native_reference']!=feed['socket']]
    proof['observations']=obs['issues']
    try:
        with stage('system'):
            sheet,proof['rows']=_system(db,d,feed)
        proof['system']=sheet
        for name,label,read in [
                ('profile','户箱安装',lambda:_profile(db,sheet,feed['row'])),
                ('legend','多媒体箱图例',lambda:_weak_legend(db,obs['sheets']['图例'])),
                ('weak','弱电箱专属投影',lambda:_devices(db,obs,group,feed))]:
            try:
                proof[name]=read()
            except ERRORS as exc:
                issues.append(label+'待核 · '+str(exc))
        result['events']=_ledger(db,obs,group,proof,issues)
        result['group']['devices'].extend(boxes_by_route(db,proof,result['events'],issues))
    except ERRORS as exc:
        issues.append('系统行或支路冲突 · '+str(exc))
    return result


def investigate(root,selection,instance_id,*,decisions=()):
    """Recompute from native files. Decisions apply only to this conditional simulation."""
    require(type(decisions) in (list,tuple) and all(type(k) is str and k in DECISIONS for k in decisions)
            and len(decisions)==len(set(decisions)), '无效或重复业务依据')
    root=Path(root)
    start=perf_counter()
    with localcontext() as ctx:
        ctx.prec=220
        d=initialize(root,selection)
        scanned=perf_counter()
        db=[]
        obs=observe_instances(root,d,walk=True,_capture=db.append)
        matched=perf_counter()
        result=_investigate(root,d,obs,db[0],instance_id)
        require(_inputs(root)[1]==d['files'],'调查期间资料已变化，请重新核对')
        result['events']=_classify(result['events'],decisions)
        result['timings']=dict(scan_s=scanned-start,match_s=matched-scanned,
                               takeoff_s=perf_counter()-matched,total_s=perf_counter()-start)
        return result


def _gap(paths,h,i,hits):
    """Unique same-layer facing cut with an interior transverse line, no joined ends."""
    p=_point(paths[h],i)
    candidates=[]
    wires=[dict(h=k,v=path['world']) for k,path in paths.items()]
    sheet=paths[h]['sheet']
    view={sheet:dict(observation=dict(scope=sheet,wires=wires))}
    for k,line in paths.items():
        if k==h or line['layer']!=paths[h]['layer']:
            continue
        for j in (0,1):
            q=_point(line,j)
            if (hits[k,j] or dist(p,q)<=EPS or dist(_point(paths[h],1-i),q)<=EPS
                    or dist(p,_point(line,1-j))<=EPS):
                continue
            if residual(p,[_point(paths[h],1-i),q])[0]>EPS or residual(q,[p,_point(line,1-j)])[0]>EPS:
                continue
            pair=sorted((h,k))
            try:
                item,=_voids([pair],[dict(sheet=sheet,edges=pair)],view)
            except ValueError:
                continue
            if len(item['crossers'])==1:
                candidates.append((k,j,item))
    return one(candidates,'横穿留白')


def _later(proof,lines,hits,leaders,owners,index,validate,add,issues,panel,known):
    power=proof['power']
    for r in proof['rows']:
        if not system_role(r['purpose']):
            continue
        options=[(h,a) for h,arr in leaders.items() for a in arr if a['text']==r['label'] and index in owners[h]]
        if not options:
            continue
        try:
            h,a=one(options,'本户唯一回路引线')
            require(r['n']==3 and r['model'] and r['pipe'] and
                    re.fullmatch(r'RCB[0O]-\d+/1P\+N [CD]\d+/\d+mA',r['breaker']),
                    '出线材料或保护器冲突')
            left,right=(_walk(lines,hits,h,i) for i in (0,1))
            route=list(reversed(left[1:]))+right
            require(len({k for k,_ in route})==len(route),'重复路径')
            batch=[]
            role=system_role(r['purpose'])
            dedicated=role not in ('kitchen','outdoor')
            terminals=[]
            for k,i in route:
                m=validate(k,a if k==h else None)
                for n in (0,1):
                    if not hits[k,n]:
                        continue
                    dev=one(hits[k,n],'独立出线端部')
                    terminals.append(dev)
                    if dev==panel:
                        continue
                    device=known.get(dev) or proof.get('washer_candidates',{}).get(dev)
                    accepted=('kitchen','fridge','hood') if role=='kitchen' else (role,) if dedicated else ()
                    require(device and (socket_role(one(device['legend_candidates'],'末端用途')) or {}).get(
                                'purpose') in accepted,'出线设备用途待核')
                batch.append((k,m))
            if dedicated:
                require(len(set(terminals))==len(terminals)==2 and panel in terminals
                        and laying_pair(r['laying']),'专用回路需核对独立户箱、末端及敷设')
            for k,m in batch:
                add('horizontal',k,m,BASE,r=r)
                power[k]['leader']=a['native_reference']
            if system_role(r['purpose'])!='kitchen' or len(route)!=1:
                continue
            start=[i for i in (0,1) if list(hits[h,i])==[panel] and not hits[h,1-i]]
            if not start:
                continue
            i=1-start[0]
            k,j,gap=_gap(lines,h,i,hits)
            tail=_walk(lines,hits,k,j)
            last,n=tail[-1]
            device=one(hits[last,1-n],'厨房下游设备')
            require(device in known and (socket_role(one(known[device]['legend_candidates'],'厨房末端用途'))
                                          or {}).get('purpose')=='kitchen',
                    '厨房后续设备用途不明')
            parts=[(edge,validate(edge)) for edge,_ in tail]
            require(gap['crossers'][0] not in {h,*(edge for edge,_ in tail)},'横穿与原支路冲突')
            points=[_point(lines[h],i),_point(lines[k],j)]
            raw=[power[h]['raw_mm'][-i],power[k]['raw_mm'][-j]]
            m=_meters(dict(raw_mm=raw,world=points))
            name='/'.join(gap['parts'])
            power[name]=dict(gap=gap,raw_mm=raw,factor='0.001',world=points,leader=a['native_reference'])
            keys=BASE+('crossing',)
            add('gap',name,m,keys,r=r,points=points)
            for edge,m in parts:
                add('horizontal',edge,m,keys,r=r)
                power[edge]['leader']=a['native_reference']
            if proof.get('washer_candidates'):
                proof['laundry']=_laundry(proof,lines,hits,known,device,last,validate)
                extension=proof['laundry']
                for edge,direction,m in extension['parts']:
                    power[edge].update(direction=direction,leader=a['native_reference'])
                    add('horizontal',edge,D(m),keys+('laundry',),r=r)
                issues.append('洗衣机支路 · '+extension['warning'])
        except ERRORS as exc:
            issues.append(r['label']+' 局部支路待核 · '+str(exc))


def _laundry(proof,lines,hits,known,device,last,validate):
    """Trace a separately reviewable offshoot. Do not bill its uncertain bridge."""
    def linked(dev):
        return [(h,i) for (h,i),items in hits.items() if dev in items]

    def onward(dev,skip):
        h,i=one(((k,n) for k,n in linked(dev) if k!=skip),'独立出端')
        require(list(hits[h,i])==[dev],'设备出端竞争')
        return h,i

    links=[]
    for h,i in linked(device):
        if h==last or hits[h,1-i]:
            continue
        try:
            k,j,gap=_gap(lines,h,1-i,hits)
        except ValueError:
            continue
        if len(hits[k,1-j])!=1:
            continue
        target=next(iter(hits[k,1-j]))
        if target in known and (socket_role(one(known[target]['legend_candidates'],'设备图例')) or
                               {}).get('purpose')=='hood':
            links.append((h,i,k,j,gap))
    h,i,k,j,gap=one(links,'厨房至油烟机横穿留白')
    require(dist(_point(lines[h],i),_point(lines[last],0))>EPS and
            dist(_point(lines[h],i),_point(lines[last],1))>EPS and
            list(hits[h,i])==[device] and _gap(lines,k,j,hits)[:2]==(h,1-i),'横穿留白竞争')
    hood=one(hits[k,1-j],'抽油烟机端')
    validate(h)
    validate(k)
    start,end=onward(hood,k)
    require(dist(_point(lines[k],1-j),_point(lines[start],end))>EPS,'重复接入同一图示点')
    route=_walk(lines,hits,start,end)
    edge,n=route[-1]
    target=one(hits[edge,1-n],'洗衣机接入')
    require(target in proof['washer_candidates'] and linked(target)==[(edge,1-n)] and
            gap['crossers'][0] not in {h,k,*(e for e,_ in route)} and
            len({lines[e]['layer'] for e,_ in route})==1,'洗衣机投影、接点或图层竞争')
    parts=[[e,direction,str(validate(e,branch=True))] for e,direction in route]
    delta=proof['washer_candidates'][target]['projection']['placement_delta_mm']
    return dict(parts=parts,from_device=hood,to_device=target,upstream=last,bridge=gap,
                warning=f'定位与动力插点相差 {delta:.6f} mm，核对可见代号、隐藏名称、配件、图层及回路。'
                        '至抽油烟机的中间留白和两侧线段不计，未核设备竖端。')


def _jumpers(known,power,events,hits):
    candidates=[]
    for e in events:
        edge=e['edge']
        if e['kind']!='vertical' or not power[edge].get('wall'):
            continue
        anchor=known[e['device']]
        wall=power[edge]['wall']
        for h,d in known.items():
            if (h==e['device'] or any(h in group for group in hits.values())
                    or d['definition']!=anchor['definition'] or d['shape']!=anchor['shape']
                    or d['legend_candidates']!=anchor['legend_candidates']
                    or d['transform']['rotation']!=anchor['transform']['rotation']
                    or d['transform']['scale']!=anchor['transform']['scale']
                    or residual(d['local']+[0],wall['location'][2:])[0]>EPS):
                continue
            spacing=dist(d['local'],anchor['local'])
            # One drawn symbol scale is a review window only. Never a billable pitch.
            if not EPS<spacing<=abs(anchor['transform']['scale'][0]):
                continue
            candidates.append(dict(ends=[e['device'],h],locator=[_id(anchor),_id(d)],
                                   sheet=e['sheet'],circuit=e['circuit'],panel=e['panel'],edge=edge,
                                   wall=wall['native_reference'],display_mm=spacing,pitch_mm=None,
                                   positions=[anchor['local'],d['local']],physical_port=None))
    return candidates


def replay_jumper(root,selection,instance_id,*,project_path,sha256):
    """Read a pinned project rule independently. Never import old quantities or decisions."""
    import hashlib
    import json

    def unique(pairs):
        require(len(dict(pairs))==len(pairs),'项目参数重复')
        return dict(pairs)

    def invalid(value):
        raise ValueError('项目参数非有限数值')

    payload=Path(project_path).read_bytes()
    require(hashlib.sha256(payload).hexdigest()==sha256,'历史参数来源已变')
    project=json.loads(payload,object_pairs_hook=unique,parse_constant=invalid)
    from dwelling_input import settings_check
    settings_check(project['settings'])
    fresh=investigate(root,selection,instance_id)
    return _jumper_scenario(fresh,project,sha256)


def _jumper_scenario(fresh,project,sha256):
    from interval_geometry import ring, locate, xy
    proof=fresh['proof']
    pair=one(proof['jumper_candidates'],'同墙双盒候选')
    source=proof['sheets']['动力']
    settings=project['settings']
    selected=proof['selection']
    layout=selected['layout']
    require(project['sources']==proof['sources'] and settings['dxf']==source['sha256'] and
            layout==settings['living_layout'] and settings['floor']==selected['floor'] and
            settings['building']==selected['building'] and
            all(settings[k] and settings[k]==source[k] for k in ('building','project_number','revision'))
            and all(re.fullmatch('[0-9a-f]{64}',project['rules'][k]) for k in ('pitch','living')),
            '历史参数不适用于本户或资料版本')
    plans={name:ring(points) for name,points in settings['plans'].items()}
    require(all([name for name,poly in plans.items() if locate(xy(p),poly)!='outside']==[layout]
                and locate(xy(p),plans[layout])=='inside' for p in pair['positions']) and
            pair['display_mm']<=float(settings['neighbour_search_mm']),'双盒不在项目指定范围')
    event=one((e for e in fresh['events'] if e['kind']=='vertical' and e['edge']==pair['edge'] and
               e['device']==pair['ends'][0] and e['circuit']==pair['circuit']),'实画进端')
    pitch=settings['pitch_mm']
    require(type(pitch) is str and re.fullmatch(r'[1-9]\d{0,5}(?:\.\d{1,9})?',pitch),'项目中心距待核')
    amount=D(pitch)*D('0.001')
    return dict(status='scenario_only',basis=sha256,selection=selected,instance=proof['instance'],
                candidate=pair,pitch_mm=pitch,pipe=event['pipe'],wire=event['wire'],pipe_m=str(amount),
                wire_m={core:str(amount) for core in CORES},rules={k:project['rules'][k] for k in ('pitch','living')},
                note='独立项目参数试算，未确认同回路、节距适用性、实际接通或新增与替代，不并入建议或原账',
                formal_quantity=None,purchase_quantity=None)
