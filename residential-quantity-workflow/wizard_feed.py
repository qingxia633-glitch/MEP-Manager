"""Reviewed diagram-only home runs for a socket inside a communication cabinet.

See WIZARD-V4.md. Neither the XDATA nor a panel symbol establishes an actual feed.
"""
from decimal import Decimal, localcontext
from itertools import pairwise
import math
import re

from cad_dxf import first, normal, num, point, vertices
from contacts import residual
from project_atlas import _contains
from project_registration import _matrix, _inverse, _apply
from socket_budget import require
from wizard_evidence import native_fields,foreign_layer,plane_text
from wizard_instances import _symbols
from wizard_native import EPS, one
from wizard_walk import partition


def length(raw):
    require(len(raw)==2 and all(len(p)==2 for p in raw) and all(
        re.fullmatch(r'-?\d{1,12}(?:\.\d{1,14})?',v) for p in raw for v in p),'两端原始坐标不完整')
    with localcontext() as ctx:
        ctx.prec=80
        a,b=raw
        mm=sum((Decimal(x)-Decimal(y))**2 for x,y in zip(a,b)).sqrt()
        require(mm>0,'零长度原线')
        return mm


def terms(cells,label):
    if len(cells)!=6:
        return
    core,breaker,code,material,lay,purpose=cells
    if not (re.fullmatch('[A-Z]{1,4}[1-9][0-9]*',code) and label==code and
            core=='L.N.PE' and re.fullmatch(r'RCB[0O]-\d+/1P\+N C\d+/\d+mA',breaker) and
            lay in ('FC','CC') and re.fullmatch(r'普通插座[+＋、]弱电箱电源',purpose)):
        return
    m=re.fullmatch(r'((?:WDZ-)?(?:BV|BYJ|BVR))-3[xX×]([1-9]\d?(?:\.\d+)?)-((?:PC|PVC|JDG|SC|RPE)[1-9]\d)-WC',material)
    if m:
        return dict(cores=3,wire=m[1]+m[2],pipe=m[3],laying=['WC',lay],
                    purpose=purpose,notation=material+' '+lay)


def match_face(a,b):
    """Overlapping axis-aligned box symbols, same orientation on the shared back face."""
    def bounds(p):
        return [(min(c),max(c)) for c in zip(*p)]
    for (lo,hi),(x,y) in zip(bounds(a),bounds(b)):
        if min(hi,y)-max(lo,x)<min(hi-lo,y-x)*.75 or hi-lo<=EPS:
            return False
    return True


def _face(db,sym,inverse):
    h=sym['native_reference'][-1]
    require(sym['signature']=={'A':sym['model']} and
            re.fullmatch(r'(?:照明|家居|住户)?配电箱',sym['model']) and not sym['child_attributes'] and sym['nested_count']<=1
            and db.owner(h)==db.model and db.raw[h].get('60',['0'])==['0']
            and sym['transform']['normal']==[0,0,1] and sym['transform']['insertion'][2]==0,
            '箱体标识不唯一')
    segs=[(ref,p) for ref,kind,p in db.geometry(h) if kind=='line' and len(ref)==3
          and first(db.raw[ref[-1]],0)=='LWPOLYLINE']
    require(len({tuple(ref) for ref,_ in segs})==1,'箱框有竞争')
    corners={tuple(p) for _,s in segs for p in s}
    require(len(corners)==4 and all(p[2]==0 for p in corners)
            and all((abs(a[0]-b[0])<=EPS)!=(abs(a[1]-b[1])<=EPS) for _,(a,b) in segs)
            and len({frozenset(map(tuple,p)) for _,p in segs})==4,'户箱轮廓不清')
    return dict(symbol=sym,edges=segs,local=[_apply(inverse,p) for p in sorted(corners)])


def _touch(point,face):
    hits=[ref for ref,s in face['edges'] if residual(point[:2],[p[:2] for p in s])[0]<=EPS]
    return hits[0] if hits and len(set(map(tuple,hits)))==1 else None


def _schedule(db,pages,base,atlas,panel,label):
    choices=[]
    for s in pages:
        if '系统' not in s['types'] or '配电系统' not in s['roles'] or not s['frame']:
            continue
        items=[]
        for h in db.entities:
            r=db.raw[h]
            if first(r,0)=='TEXT' and _contains(s['frame']['boundary'],point(r)):
                items.append(dict(native_reference=[db.model,h],text=first(r,1),location=point(r),height=num(r,40)))
        for title in items:
            if title['text']==panel:
                choices.append((s,title,items))
    s,title,items=one(choices,'配电系统图户箱标题')
    require(s['space']==db.model and s['frame_status']=='candidate' and
            all(s[k] and s[k]==base[k] for k in ('unit','project','project_number','revision','building','discipline'))
            and not s['floor'],'系统图图签不一致')
    directory=one((r for r in atlas['directory'] if r['source']==s['source'] and r['sheet']==s['sheet']),'系统图目录')
    require(directory['title']==s['title'] and directory['revision']==s['revision']
            and not directory.get('remarks'),'系统图目录不一致')
    x,y=title['location'][:2]
    height=title['height']
    row=one((v for v in items if v['text']==label and x<v['location'][0]<x+60*height
             and y-40*height<v['location'][1]<y),'户箱出线行')
    cells=sorted((v for v in items if abs(v['location'][1]-row['location'][1])<row['height']/2
                  and x<v['location'][0]<x+60*height),key=lambda v:v['location'][0])
    for v in [title,*cells]:
        h=v['native_reference'][-1]
        r=db.raw[h]
        native_fields(r,h)
        require(v['height']>0 and plane_text(db,h),'非水平系统文字')
    t=terms([v['text'] for v in cells],label)
    require(t and len({c['location'][0] for c in cells})==len(cells),'保护器、根数、用途或规格不一致')
    return dict(panel=panel,sheet=s['sheet'],label=label,cells=cells,heading=title,
                directory=directory,material=dict(raw=t['notation']),terms=t,eligible=False)


def _arrows(db,s):
    for h,(_,text,base,tips) in db.decoded.items():
        if tips and _contains(s['frame']['boundary'],base):
            r=db.raw[h]
            native_fields(r,h)
            require(db.owner(h)==db.model and not num(r,60),'引线来源不明')
            yield dict(native_reference=[db.model,h],text=text,base=base,tips=tips)


def _paths(db,s,view):
    from intake_index import native_rows
    yield from native_rows('paths',db,s,view,_read_paths)


def _read_paths(db,s,view):
    inv=_inverse(_matrix(view['frame']))
    for h in db.entities:
        r=db.raw[h]
        if first(r,0) not in ('LINE','LWPOLYLINE'):
            continue
        pts=vertices(r)
        if not any(_contains(s['frame']['boundary'],p) for p in pts):
            continue
        native_fields(r,h)
        require(not any(map(float,r.get('42',[]))) and db.owner(h)==db.model and
                not any(num(r,c) for c in (38,60,67)) and all(p[2]==0 for p in pts),'动力图有非平面或曲线实体')
        yield dict(native_reference=[db.model,h],world=pts,local=[_apply(inv,p) for p in pts],
                   layer=first(r,8),sheet=s['sheet'],leaders=[],circuit=None,pipe_axis=None)


def _incident(db,lines,panel,devices,arrows):
    hits=[]
    for l in lines:
        if len(l['world'])!=2:
            continue
        for a,b in (l['world'],l['world'][::-1]):
            edge=_touch(a,panel)
            if not edge:
                continue
            for dev in devices:
                alias=dev['aliases'].get('动力')
                if (alias and dev['category']=='插座' and not dev.get('family') and
                        '五孔' in dev['legend_candidates'][0]['text'] and math.dist(b,alias['location'])<=EPS):
                    hits.append((l,edge,dev))
    l,edge,dev=one(hits,'户箱至插座原线')
    h=l['native_reference'][-1]
    r=db.raw[h]
    require(first(r,0)=='LWPOLYLINE' and not num(r,70) and
            not foreign_layer(l['layer']) and '照明' not in l['layer'] and normal(r)==[0,0,1] and
            len(r['10'])==len(r['20'])==2 and not any(c in r for c in ('30','31','11','21')),
            '原线专业或平面不符')
    def on(point,line):
        return any(residual(point[:2],[p[:2] for p in seg])[0]<=EPS for seg in pairwise(line['world']))
    leaders=[ar for ar in arrows if any(on(p,l) for p in ar['tips'])]
    leader=one(leaders,'一条回路标注')
    tip=one(leader['tips'],'唯一回路引线落点')
    require(sum(on(tip,other) for other in lines)==1 and
            all(math.dist(p[:2],tip)>EPS for p in l['world']),'引线落点竞争')
    for other in lines:
        if other is l:
            continue
        for p,q in pairwise(other['world']):
            if residual(p[:2],[a[:2] for a in l['world']])[0]<=EPS or residual(q[:2],[a[:2] for a in l['world']])[0]<=EPS or any(
                    residual(x[:2],[p[:2],q[:2]])[0]<=EPS for x in l['world']):
                raise ValueError('其他线路与原线相接或重叠')
    raw=[list(pt) for pt in zip(r['10'],r['20'])]
    length(raw)
    background={k:v for k,v in r.items() if int(k)>=1000}
    require(not background or (set(background)=={'1000','1001'} and
            len(background['1000'])==len(set(background['1001']))==len(background['1001']) and
            sum(all(db.raw[z['native_reference'][-1]].get(k)==v for k,v in background.items())
                for z in lines if z['layer']==l['layer'])>=3),'扩展属性需要逐条调查')
    l.update(leaders=leaders,circuit=leader['text'])
    return dict(line=l,edge=edge,socket=dev['native_reference'],raw_mm=raw,
                factor='0.001',background=background)


def propose(db,views,sheets,atlas,pages,walls,candidates,markers,index):
    boxes={}
    for k in ('动力','楼层'):
        inv=_inverse(_matrix(views[k]['frame']))
        boxes[k]=[_face(db,s,inv) for s in _symbols(db,sheets[k],views[k]) if '配电箱' in s['model']]
    both=boxes['动力']+boxes['楼层']
    owners=partition(markers,walls,[v['symbol']['local'] for v in both])
    panel,floor=[one((v for v in bs if owners[both.index(v)]==index),'本户可复核配电箱') for bs in boxes.values()]
    require(match_face(panel['local'],floor['local']) and sum(match_face(panel['local'],f['local']) for f in boxes['楼层'])==1
            and sum(match_face(floor['local'],f['local']) for f in boxes['动力'])==1,'箱体投影竞争')
    def points_to(t,box):
        rect=list(zip(*(p for _,seg in box['edges'] for p in seg)))
        return all(min(axis)-EPS<=v<=max(axis)+EPS for v,axis in zip(t,rect))
    arrow=one((a for a in _arrows(db,sheets['楼层']) if any(points_to(t,floor) for t in a['tips'])),'箱号引线')
    require(sum(points_to(arrow['tips'][0],b) for b in boxes['楼层'])==1,'箱号指向竞争')
    require(len(arrow['tips'])==1 and re.fullmatch('[A-Za-z]+[1-9][0-9]*',arrow['text']),'户箱标注待核')
    lines=list(_paths(db,sheets['动力'],views['动力']))
    proof=_incident(db,lines,panel,candidates,list(_arrows(db,sheets['动力'])))
    row=_schedule(db,pages,sheets['动力'],atlas,arrow['text'],proof['line']['circuit'])
    dev=one((d for d in candidates if d['native_reference']==proof['socket']),'弱电箱插座')
    h=dev['native_reference'][-1]
    geom=[s for _,kind,s in db.geometry(h) if kind=='line']
    note=one((a for a in _arrows(db,sheets['定位']) if
        re.fullmatch('弱电箱电源\\s+弱电箱内设置',a['text']) and
        any(residual(tip,[p[:2] for p in s])[0]<=EPS for s in geom for tip in a['tips'])),'定位图箱内插座注记')
    for label in [arrow,note,*proof['line']['leaders']]:
        require(not foreign_layer(first(db.raw[label['native_reference'][-1]],8)),'标注图层专业或有效性待核')
    return dict(proof,panel=panel,standard=floor,arrow=arrow,row=row,note=note,
                physical_port=None,confirmed_supply=None,terms=row['terms'])
