"""Human-reviewed closed wall outlines, graphical pieces only. See wizard-v2.md."""
from itertools import pairwise
import math
import re

from cad_dxf import first,vertices
from socket_budget import require
from wizard_native import one,EPS,_view,_align,_legend


def _edges(poly):
    return pairwise(poly+poly[:1])


def _witnesses(h,poly,axes):
    for a,b in _edges(poly):
        key=sorted([a+[0],b+[0]])
        axis=one((k for k,v in axes.items() if v['location'][2:]==key),'两墙图同段')
        yield dict(path=[h,a,b],axis=axis,witness=axes[axis])


def outlines(db,definition,axes):
    """Single rectangular or L-shaped outline with every edge independently present."""
    result={}
    for h in db.members(definition,'LWPOLYLINE'):
        r=db.raw[h]
        pts=vertices(r)
        poly=[p[:2] for p in pts]
        require(r.get('330')==[definition] and r.get('70')==['1'] and
                re.search('墙|WALL',first(r,8),re.I) and r.get('60',['0'])==['0'] and
                not any(map(float,r.get('42',[]))) and all(p[2]==0 for p in pts) and
                len(poly) in (4,6) and len(set(map(tuple,poly)))==len(poly),'墙线不符合闭合直墙条件')
        edges=list(_edges(poly))
        for i,(a,b) in enumerate(edges):
            require((a[0]==b[0])!=(a[1]==b[1]) and
                    (a[0]==b[0])!=(edges[i-1][0][0]==a[0]),'墙线退化或斜交')
            for j,(c,d) in enumerate(edges):
                if j>i+1 and (i,j)!=(0,len(edges)-1):
                    require(any(max(min(x),min(y))>min(max(x),max(y))
                                for x,y in zip(zip(a,b),zip(c,d))),'闭合墙线自交')
        list(_witnesses(h,poly,axes))
        result[h]=poly
    return result


def _text_scope(db,handles,notes,legend,arrow):
    # No authorisation to reinterpret unknown annotations, even in a different column.
    require(not db.omitted and not any(notes[k] for k in notes if k!='系统'),'图纸存在其他说明，范围待核')
    cells={v['native_reference'][-1] for v in notes['系统']}
    sample={v['native_reference'][-1] for r in legend for v in (r,*r['mounting_cells'])}
    for h,r in db.raw.items():
        kind=first(r,0)
        require(kind not in ('MTEXT','MLEADER','MULTILEADER','ACAD_TABLE','LEADER','ATTDEF'),'表格或复杂附注未核')
        if kind=='TEXT':
            require(h in cells and len(r.get('1',[]))==1 and re.fullmatch(
                r'[A-Za-z0-9./+ \-]+|(?:厨房|普通|卫生间|客厅|卧室)?插座|(?:玄关|阳台|室内|客厅|卧室|餐厅|走道|卫生间|厨房)?(?:照明|灯)|空调室外机',
                first(r,1)),'系统说明待核')
        if kind=='ATTRIB':
            require(first(r,2) in ('图号','图名','工程编号','设计单位','专业','工程名称','项目名称','楼层','比例','版本','版次',
                                   '子项名称','楼栋','单位','A','$TEXT$','DPT.TYP.') and len(r.get('1',[]))==1 and
                    not re.search('不计|不装|改|取消|停用|另|待核|移|废|预留|范围',first(r,1)),'其他属性待核')
        if h in db.decoded:
            _,text,_,tips=db.decoded[h]
            if tips:
                require(h==arrow or h in handles['动力'] and re.fullmatch(r'[A-Z]+\d+',text),'引线内容待核')
            elif h in sample:
                require(h in handles['图例'] and re.fullmatch(
                    r'(?:户内照明)?配电箱|普通五孔插座|冰箱三孔插座|室外机接线盒|底边距地\d+[.]\d+m安装',text),
                    '图例范围待核')
            else:
                require(text in ('厨房','客厅','机位','阳台','卫生间','餐厅','卧室'),'未核原文 '+text)


def reviewed_symbols(db,draft,sheets,handles,notes):
    axes=draft['axes']
    views={k:_view(db,sheets[k],draft['selection'],handles[k],walls=axes) for k in ('定位','动力','楼层')}
    base=views['定位']
    owner=base['boundary'][2]
    require({h for h,r in db.raw.items() if first(r,0)=='INSERT' and db.definition(h)==owner}
            =={v['frame']['instance'] for v in views.values()},'存在其他同底图实例')
    require(not any('户界' in first(r,8) for r in db.raw.values()),'另有显式户界，请按原户界复核')
    require(not any(first(r,0)=='ATTRIB' and first(r,2)=='DPT.TYP.' and
                    first(db.raw[first(r,330)],330)!=owner for r in db.raw.values()),'其他户底图待核')
    perimeter=list(_witnesses(base['boundary'][-1],base['polygon'],axes))
    devices,walls,registration=_align(db,views,axes,perimeter=perimeter)
    issues=['两份墙图与同一底图闭墙逐边吻合，仅作图示边界。无明确索引，标高、原线及系统行不计。']
    legend=[r for r in draft['atlas']['legend'] if r['source']==sheets['图例']['source'] and r['sheet']==sheets['图例']['sheet']]
    table=_legend(devices,legend,issues)
    panel=one((v for v in devices if v['category']=='配电箱'),'图例明确的户箱')
    floor_box=one(views['楼层']['devices'],'楼层图户箱')
    require(floor_box['state']=='inside' and all(floor_box[k]==panel[k] for k in ('definition','signature','layer'))
            and math.dist(panel['local'],floor_box['local'])<=EPS,'楼层图户箱不对应')
    panel['aliases']['楼层']=floor_box
    arrow=one((h for h in handles['楼层'] if h in db.decoded and db.decoded[h][3]),'楼层图箱引线')
    _,label,_,tips=db.decoded[arrow]
    require(re.fullmatch(r'[A-Za-z]+[0-9]+',label) and len(tips)==1 and
            math.dist(floor_box['location'][:2],tips[0])<=EPS,'箱引线无法定位')
    _text_scope(db,handles,notes,legend,arrow)
    links=dict(panel=label,device=panel['native_reference'],arrow=[db.model,arrow],system=None)
    return dict(views=views,walls=walls,registration=registration,sheets=sheets,notes=notes,
                devices=devices,lines=[],legend=table,panel=links,rows=[],issues=issues,wall_review=True)
