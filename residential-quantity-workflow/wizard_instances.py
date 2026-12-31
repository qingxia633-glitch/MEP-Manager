"""Repeated underlays without a surveyed perimeter. See WIZARD-V3.md.

Proximity ONLY orders a review group. It cannot establish membership, units,
contract scope, height or supply. A group has no ledger until explicit review.
"""
from collections import Counter
import math
import re

from cad_dxf import first,point
from project_atlas import _contains
from project_registration import _matrix,_inverse,_apply,register
from project_legend import symbols
from socket_budget import require,key_of
from wizard_evidence import compatible,native_fields,wall_identities
from wizard_native import EPS,one,role
from wizard_units import drawing


def _crosses_wall(start,end,walls):
    # An intervening wall is a reason to withhold a suggestion. A clear
    # sightline is not proof of ownership, supply or an installation path.
    for wall in walls:
        axis,_,a,b=wall['location']
        i=int(axis=='Y')
        j=1-i
        if min(start[i],end[i])+EPS<a[i]<max(start[i],end[i])-EPS:
            t=(a[i]-start[i])/(end[i]-start[i])
            hit=start[j]+t*(end[j]-start[j])
            if min(a[j],b[j])-EPS<=hit<=max(a[j],b[j])+EPS:
                return True
    return False


def groups(markers,devices,layout,walls=()):
    require(len(markers)>=2 and len({tuple(m['native_reference']) for m in markers})==len(markers),
            '底图住户标志不唯一')
    result=[]
    for i,m in enumerate(sorted(markers,key=lambda m:m['location'][:2]),1):
        if m['value']!=layout:
            continue
        p=m['location'][:2]
        radius=min(math.dist(p,n['location'][:2]) for n in markers if n is not m)/2
        require(radius>EPS,'重合户型标志')
        nearby=[v for v in devices if math.dist(p,v['local'])<radius-EPS and not _crosses_wall(p,v['local'],walls)]
        if nearby:
            result.append(dict(id=key_of(m),marker=m,devices=nearby,
                               name=f'{layout} 户型 · 图中从左数第 {i} 个住户标记'))
    return result


def select(obs,answers):
    require(answers.get('scope')==answers.get('objects')=='confirm','需要先核对图纸适用性和图示范围')
    chosen=one((c for c in obs.pop('instance_choices') if c['id']==answers.get('instance')),'已核对的住户实例')
    obs.update(devices=chosen['devices'],instance=chosen['marker'])
    if chosen.get('walk'):
        obs['walk']=chosen['walk']
        if answers.get('family')!='legend':
            obs['devices']=[d for d in obs['devices'] if not d.get('family')]
        if chosen.get('feed'):
            f=chosen['feed']
            obs.update(feed=f,lines=[f['line']],rows=[f['row']],panel={'panel':f['row']['panel']})


def _geometry(db,insert):
    """Compare definition coordinates, never infer a quantity or world scale from block size."""
    shape=[]
    for h in db.ch[db.definition(insert)]:
        r=db.raw[h]
        kind=first(r,0)
        if kind in ('BLOCK','ENDBLK','ATTDEF','SEQEND'):
            continue
        require(kind in ('LINE','CIRCLE','ARC','POINT','SOLID','POLYLINE') and
                first(r,60,'0')=='0','样例几何含未支持图元')
        native_fields(r,h)
        def record(record):
            return {k:v for k,v in record.items() if k.isdigit() and
                    (10<=int(k)<=59 or 70<=int(k)<=79 or 210<=int(k)<=230)}
        vertices=[record(db.raw[k]) for k in db.members(h,'VERTEX')]
        shape.append([kind,record(r),vertices])
    require(len(shape)>=2,'样例几何不足')
    return key_of(shape)


def _frame(db,atlas,sheet,selection):
    markers=[m for m in atlas['markers'] if m['sheet']==sheet['sheet'] and m['source']==sheet['source']]
    root=one({m['native_reference'][0] for m in markers},'同一图幅底图')
    require(root in db.entities,'底图归属不清')
    tr=db.transform(root)
    for m in markers:
        path=m['native_reference']
        for h in [*path[::2],path[-1]]:
            native_fields(db.raw[h],h)
        require(db.owner(root)==db.model and all(db.owner(h)==prev for prev,h in zip(path[1::2],path[2::2]))
                and db.owner(path[-1])==path[-2] and all(db.definition(h)==b for h,b in zip(path[:-2:2],path[1::2]))
                and db.raw[path[-1]].get('70')==['0'] and _contains(sheet['frame']['boundary'],m['world'])
                and math.dist(_apply(_matrix(tr),m['location']),m['world'][:2])<=EPS,
                '原生户型标记有冲突')
    frame={k:sheet[k] for k in ('source','sheet','sha256','unit','revision','project','project_number','discipline')}
    frame.update(**selection,**tr,instance=root)
    return dict(frame=frame,markers=markers)


def _symbols(db,sheet,view):
    from intake_index import native_rows
    yield from native_rows('symbols',db,sheet,view,_read_symbols)


def _read_symbols(db,sheet,view):
    matrix=_inverse(_matrix(view['frame']))
    inserts=[h for h in db.entities if first(db.raw[h],0)=='INSERT' and
             _contains(sheet['frame']['boundary'],point(db.raw[h]))]
    for sym in symbols(db,sheet,inserts):
        h=sym['native_reference'][-1]
        native_fields(db.raw[h],h)
        yield dict(sym,definition=db.definition(h),local=_apply(matrix,sym['location']),transform=db.transform(h))


def _sample(db,sym,legend):
    if not (sym['child_path'] and sym['child'] and sym['nested_count']==1):
        return
    h=sym['child_path'][-1]
    tags=db.tags(h)
    rows=[r for r in legend if any(sample['tags']==tags for sample in r['samples'])]
    if len(rows)!=1:
        return
    row=rows[0]
    if row['status']!='candidate' or row['exceptions'] or len(row['samples'])!=1:
        return
    # The number of gangs is not a pole count or a control mode.
    if row['parsed']['semantic']['entity']=='开关' and sym['child']!=row['text']:
        return
    sample=row['samples'][0]['h']
    native_fields(db.raw[sample],sample)
    if db.owner(sample)!=db.model or first(db.raw[sample],60,'0')!='0':
        return
    code=_geometry(db,h)
    if code!=_geometry(db,sample):
        return
    return row,code


def family_tag(db,dev,row,legend):
    """Hidden family name is shared by different visible legend entries."""
    name=dev['child']
    code=dev['visible']
    if (not name or not code or not re.fullmatch(r'[A-Z]{1,4}',code)
            or not re.fullmatch('空调插座',name) or dev['category']!='插座'
            or not re.search('冰箱|抽油烟机|床头柜',row['text'])):
        return
    def matches(attrs,expected):
        return sorted((v['k'],v['v'],v['flags']) for v in attrs)==sorted([('A',name,'1'),('$TEXT$',expected,'0')])
    owners=[row['samples'][0]['h']]
    for d in [dev,*dev['aliases'].values()]:
        if not matches(d['child_attributes'],code):
            return
        owners.append(d['child_path'][-1])
    if not matches(row['samples'][0]['attributes'],code):
        return
    peers=[dict(text=z['text'],reference=z['native_reference'],symbol=z['samples'][0]['h'],
                display=z['samples'][0]['tags']['$TEXT$']) for z in legend if z['status']=='candidate'
            and len(z['samples'])==1 and '插座' in z['text'] and z['samples'][0]['tags'].get('$TEXT$')
            and matches(z['samples'][0]['attributes'],z['samples'][0]['tags']['$TEXT$'])]
    if len({p['display'] for p in peers})>=3 and len({p['text'] for p in peers})>=3:
        return dict(hidden=name,visible=code,owners=owners,peers=peers)


def _pairs(db,views,sheets,atlas,selection,issues,*,walk=False):
    records={k:list(_symbols(db,sheets[k],views[k])) for k in ('定位','动力','照明')}
    legend=[r for r in atlas['legend'] if r['sheet']==sheets['图例']['sheet'] and r['source']==sheets['图例']['source']]
    # Underlay registration need not exactly align separately placed symbol sets.
    # Require a full, corresponding non-collinear set and a single observed offset.
    def key(v):
        return v['definition'],v['model'],v['layer']
    offsets={}
    for side in ('动力','照明'):
        for group in {key(v) for v in records[side]}:
            def ordered(k):
                return sorted((v for v in records[k] if key(v)==group),key=lambda v:v['local'][1])
            left,right=ordered('定位'),ordered(side)
            if len(left)!=len(right) or len(left)<3:
                continue
            u,v=left[0]['local'],left[-1]['local']
            if not any(abs((v[0]-u[0])*(w['local'][1]-u[1])-(v[1]-u[1])*(w['local'][0]-u[0]))>
                       EPS*math.dist(u,v) for w in left[1:-1]):
                continue
            delta=[b-a for a,b in zip(left[0]['local'],right[0]['local'])]
            if math.hypot(*delta)>0.001:
                continue  # maximum display-only discrepancy in declared drawing millimetres
            residuals=[math.dist([x+y for x,y in zip(a['local'],delta)],b['local']) for a,b in zip(left,right)]
            if max(residuals)<=EPS:
                offsets[side,group]=dict(delta=delta,residuals=residuals,
                    pairs=[[a['native_reference'],b['native_reference']] for a,b in zip(left,right)])
    if walk:
        # Display-only translation witnessed by multiple independent definitions
        # on a layer. Check the complete new signature set in both directions.
        for side in ('动力','照明'):
            for group in sorted({key(v) for v in records[side]}):
                if (side,group) in offsets:
                    continue
                refs=[offsets[k] for k in sorted(offsets) if k[0]==side and
                      k[1][-1]==group[-1] and 'witnesses' not in offsets[k]]
                if len(refs)<2 or any(math.dist(t['delta'],refs[0]['delta'])>EPS for t in refs):
                    continue
                delta=refs[0]['delta']
                ll,rr=([v for v in records[k] if key(v)==group] for k in ('定位',side))
                if len(ll)!=len(rr) or len(ll)<2:
                    continue
                hits=[[v for v in rr if math.dist([a+b for a,b in zip(u['local'],delta)],v['local'])<=EPS]
                      for u in ll]
                if all(len(xs)==1 for xs in hits) and len({xs[0]['native_reference'][-1] for xs in hits})==len(ll):
                    offsets[side,group]=dict(delta=delta,witnesses=refs,
                        pairs=[[u['native_reference'],xs[0]['native_reference']] for u,xs in zip(ll,hits)])
    def near(d,kind):
        correction=offsets.get((kind,key(d)),{}).get('delta',[0,0])
        target=[x+y for x,y in zip(d['local'],correction)]
        return [v for v in records[kind] if math.dist(v['local'],target)<=EPS]
    for sym in records['定位']:
        try:
            result=_sample(db,sym,legend)
            if not result:
                continue
            row,code=result
            name=row['parsed']['semantic']['entity']
            side={'灯具':'照明','开关':'照明','插座':'动力'}.get(name)
            if not side or len(near(sym,'定位'))!=1 or len(near(sym,side))!=1:
                continue
            alias=near(sym,side)[0]
            if not all(sym[k]==alias[k] for k in ('definition','signature','model','child','visible','layer')):
                continue
            dev=dict(sym,aliases={side:alias},category=name,legend_candidates=[row],
                     axes=[],state='review',installation=None,physical_port=None,shape=code,display_adjustment=offsets.get((side,key(sym))))
            for item in (sym,alias):
                h=item['native_reference'][-1]
                tr=item['transform']
                require(db.owner(h)==db.model and tr['normal']==[0,0,1] and tr['insertion'][2]==0
                        and abs(tr['scale'][0])==abs(tr['scale'][1])>0,'图符平面不明')
                for attr in [*item['attributes'],*item['child_attributes']]:
                    native_fields(db.raw[attr['h']],attr['h'])
            if walk:
                family=family_tag(db,dev,row,legend)
                if family:
                    dev['family']=family
            if compatible(db,dev,row,selection['floor'],family=dev.get('family')):
                yield dev
        except (ValueError,KeyError,ArithmeticError,TypeError,IndexError):
            issues.append(sym['sheet']+' '+sym['model']+' 归属、图例或图元未核实')


def _local_notes(db,sheets):
    # The reviewed path accepts only individually legible, noncompeting plan notes.
    # Free TEXT and unsupported annotations cannot silently override an accepted legend.
    pages=[sheets[k]['frame']['boundary'] for k in ('定位','动力','照明')]
    def local(point_xy):
        return any(_contains(frame,point_xy) for frame in pages)
    for h in db.entities:
        r=db.raw[h]
        if first(r,0) in ('TEXT','MTEXT','LEADER','MLEADER','MULTILEADER','ACAD_TABLE'):
            require('10' in r and '20' in r and not local(point(r)),'户内图幅有未核对的说明或表格')
        if h in db.decoded:
            _,text,p,tips=db.decoded[h]
            if local(p) or any(local(t) for t in tips):
                require(not re.search('取消|变更|改用|停用|不做|不设|不计|照明|灯|开关|插座|图纸单位|作废|待核|另有注明|除.+外',text),
                        '户内局部标注需核对 '+text)


def _walk(db,views,sheets,atlas,pages,axes,candidates,layout,issues):
    from wizard_walk import partition
    from wizard_feed import propose
    ordered=sorted(views['定位']['markers'],key=lambda m:m['location'][:2])
    pts=[m['location'][:2] for m in ordered]
    require(len(set(map(tuple,pts)))==len(pts),'户型标记重合')
    # A socket insertion often lies exactly on a wall face. Use the drawn
    # symbol interior for review grouping, retaining the raw insertion for every
    # identity, leader, measurement and contact check.
    inverse=_inverse(_matrix(views['定位']['frame']))
    for v in candidates:
        v['review_point']=v['local']
        if v['category']=='插座':
            strokes=[_apply(inverse,p) for _,kind,seg in db.geometry(v['native_reference'][-1])
                     if kind=='line' for p in seg]
            if strokes:
                v['review_point']=[(min(col)+max(col))/2 for col in zip(*strokes)]
    owners=partition(pts,axes,[v['review_point'] for v in candidates])
    choices=[]
    for i,m in enumerate(ordered):
        if m['value']!=layout:
            continue
        subset=[v for v,o in zip(candidates,owners) if o==i]
        if not subset:
            continue
        choice=dict(id=key_of(m),marker=m,devices=subset,
                    name=f'{layout} 户型 · 从左数第 {i+1} 个住户标记',
                    walk=dict(grid_mm=[40,50],tie_fraction='0.10',scope='仅推荐，须逐件核图'))
        try:
            f=propose(db,views,sheets,atlas,pages,axes,candidates,pts,i)
            j=one((j for j,v in enumerate(candidates) if v['native_reference']==f['socket']),'插座')
            require(owners[j] in (None,i),'设备归属与箱号不一致')
            if owners[j] is None:
                # Also require the endpoint on the same side of the partition
                # when the shortest walk differs by less than the review margin.
                require(partition(pts,axes,[candidates[j]['local']],margin=0)==[i],'箱端插座有竞争')
                subset.append(candidates[j])
            choice['feed']=f
        except (ValueError,KeyError,ArithmeticError,TypeError,IndexError) as ex:
            issues.append(choice['name']+' · 户箱支路待核 '+str(ex))
        choices.append(choice)
    return choices


def observe_instances(root,d,*,walk=False,_capture=None):
    a=d['atlas']
    selection=d['selection']
    p=d['project']
    src=p['sources']['electric']
    e=one((f for f in a['files'] if f['name']==src['file']),'电气原件')
    require(not any(f['kind']=='dwg' for f in d['files']) and
            e['units'] in ('0','4') and not e['refs'] and not d['issues'] and d['axes']
            and selection['floor'].isdecimal() and int(selection['floor'])>0
            and len({v['sha256'] for v in d['files']})==len(d['files']),'来源、单位或选层未核')
    wall_identities(root,p['sources'])
    from intake_index import index, stage
    cache = index()
    key = ('drawing', root/e['name'], src['sha256'])
    if cache is not None and key in cache:
        db = cache[key]
    else:
        with stage('dxf_geometry','正在核实电气原生对象与布局'):
            db=drawing(root/e['name'],src['sha256'])
        if cache is not None:
            cache[key] = db
    pages=[s for s in a['sheets'] if s['source']==e['name']]
    require(len({s['sheet'] for s in pages})==len(pages) and not db.omitted,'电气目录重复或隐藏对象')
    sheets={}
    for name in ('定位','动力','照明','图例','楼层'):
        def match(s):
            if name=='楼层':
                return role(s)==name and s['floors']['standard']
            if name=='照明':
                return s['roles']==['照明'] and '户内' in s['title'] and '平面' in s['types']
            return role(s)==name
        sheet=one(filter(match,pages),name+'图')
        sheets[name]=sheet
        require(sheet['space']==db.model and sheet['frame_status']=='candidate' and
                sheet['building']==selection['building'] and sheet['discipline']=='电气' and
                sheet['unit'] in ('mm','MM','毫米') and not sheet['floor'] and
                not any(sheet['floors'][k] for k in ('levels','special','ranges')) and
                all(sheet[k] and sheet[k]==p['settings'][k] for k in ('project_number','revision'))
                and sheet['project'] and sheet['project']==sheets['定位']['project'],'图签范围存在冲突')
        entry=one((r for r in a['directory'] if r['source']==e['name'] and r['sheet']==sheet['sheet']),'目录')
        require(entry['title']==sheet['title'] and entry['revision']==sheet['revision'] and
                not entry.get('remarks'),'图签与目录不一致')
    _local_notes(db,sheets)
    views={k:_frame(db,a,sheets[k],selection) for k in ('定位','动力','照明','楼层')}
    base=views['定位']
    markers=base['markers']
    anchors=[dict(local=m['location'],path=m['native_reference'][1:]) for m in markers]
    def identity(view):
        return sorted((m['native_reference'][1:],m['location'],m['value']) for m in view['markers'])
    registration={}
    for key in ('动力','照明','楼层'):
        view=views[key]
        reg=register(base['frame'],[view['frame']],anchors)
        require(reg['status']=='candidate' and identity(base)==identity(view),'底图标记或配准不一致')
        registration[key]=reg
    pending=['仅核对图中选中的独立图示件，隔墙或超出局部参考范围的图符暂缓。未确认户界、墙图版本、镜像、供电、标高和实际端口。',
             '整册未解析对象及图幅冲突保留待核。未参与独立图示计件的图纸问题不影响已核对项。']
    pending.extend(f'{k} · {v} 项' for k,v in e.get('issues',{}).items())
    candidates=list(_pairs(db,views,sheets,a,selection,pending,walk=walk))
    if walk:
        require(all(abs(v['frame']['scale'][0])==1 for v in views.values()),'底图比例待核')
        pending[0]='图中共同墙线和绕墙距离仅供分组。屏幕编号须逐件核对。标高、实际端口、镜像和整户范围仍未核实。'
        choices=_walk(db,views,sheets,a,pages,list(d['axes'].values()),candidates,selection['layout'],pending)
    else:
        choices=groups(markers,candidates,selection['layout'],list(d['axes'].values()))
    require(choices,'无可独立核对图符')
    # This is a display extent, not a legal or inferred unit polygon.
    points=[m['location'][:2] for m in markers]+[v['local'] for v in candidates]
    x,y=zip(*points)
    base['polygon']=[[min(x),min(y)],[max(x),min(y)],[max(x),max(y)],[min(x),max(y)]]
    base['extent_only']=True
    if _capture is not None:
        _capture(db)  # Reuse this exact scan for the in-process circuit investigation.
    return dict(views=views,sheets=sheets,registration=registration,instance_choices=choices,
                wall_context=list(d['axes'].values()),levels=None,panel={'panel':None},issues=pending,
                devices=[],lines=[],rows=[],notes={},manual_pieces=True)


def preview(obs,selection):
    def confirm(key,title,detail,label):
        return dict(id=key,title=title,detail=detail,options=[dict(id='confirm',label=label)])
    summaries=[]
    for c in obs['instance_choices']:
        counts=Counter(v['legend_candidates'][0]['text'] for v in c['devices'])
        summaries.append(dict(id=c['id'],label=c['name']+' · '+'、'.join(f'{k} {v} 件' for k,v in counts.items())))
    titles='、'.join(s['sheet']+' '+s['title'] for s in obs['sheets'].values())
    qs=[confirm('scope','楼层与资料适用范围',
                titles+'。图签为毫米，不能单由文件头确认绘图单位。标准层未明示具体楼层，须对照原图核实。',
                f"确认适用于 {selection['building']} {selection['floor']} 层，按毫米图示核对"),
            dict(id='instance',title='核对住户位置',detail='仅列有独立图符依据的局部。原图中从左至右编号，不复制到镜像。',
                 options=summaries),
            confirm('objects','逐件核对下图标出的位置与图例',
                    '圆点按户型标记邻域筛选，不能判断户界。请核对每个圆点确属所选住户，且图例、安装说明和本层用途均适用。若有疑问请保持待核。',
                    '仅按图示计入所选组，管线、竖向、预留和其他设备暂缓')]
    choices=obs['instance_choices']
    if any(c.get('walk') for c in choices):
        qs[2].update(detail='双墙图共同线按两种网格绕墙分组。请逐件核对同户、本层、图例、专业及安装说明。该分组本身不能证明归属。',
                     options=[dict(id='confirm',label='已核实本组每个编号均属本户，仅核对图示件')])
        families=sorted({v['family']['visible']+' → '+v['legend_candidates'][0]['text']
                         for c in choices for v in c['devices'] if v.get('family')})
        if families:
            qs.append(dict(id='family',title='可见图例与隐藏名称',
                detail='多种图例样例共用隐藏名称“空调插座”。请逐个核对可见代号和样例图形。'+'、'.join(families),
                options=[dict(id='skip',label='暂缓这些插座'),dict(id='legend',label='核实共用块名，仅按本图可见代号和对应图例计件')]))
        rows=[]
        for c in choices:
            if not c.get('feed'):
                continue
            from wizard_feed import length
            f=c['feed']
            row=f['row']
            t=f['terms']
            rows.append(c['name']+' · '+row['sheet']+' · '+row['panel']+' · '+' '.join(v['text'] for v in row['cells'])+
                '。箱至弱电箱内插座原线 '+format(length(f['raw_mm']),'.4f')+' 毫米。原线扩展属性 '+
                ' / '.join(f['background'].get('1000',[]))+'。')
        if rows:
            qs.append(dict(id='schedule',title='户箱支路 · 选择本次试算依据',
                detail=''.join(rows)+'扩展属性与系统图分别保留。请核对箱号、回路引线、标注及作用范围，仅在确认按系统图单独一管、无共管和重复时试算。',
                options=[dict(id='skip',label='暂缓管线，仅核设备'),dict(id='schedule',label='本次采用系统图明示规格、根数，单管只计原线水平净段')]))
    return qs
