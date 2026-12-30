"""Independent symbol witnesses only. No quantities or approvals. See CIRCUIT-EVIDENCE."""
from math import dist

from cad_dxf import first, num
from circuit_patterns import socket_role
from socket_budget import key_of, require
from wizard_evidence import compatible, native_fields, foreign_layer
from wizard_feed import _paths
from wizard_instances import _sample, _geometry
from wizard_native import EPS, one
from wizard_walk import partition


def _id(item):
    return item['native_reference'][-1]


def _direct_lamp(db,obs,records,choice,legend):
    """A near tie cannot be resolved by reducing the grouping margin."""
    panel=choice['feed']['panel']['symbol']
    fixtures=records['照明']
    box=one((v for v in fixtures if v['definition']==panel['definition'] and
             v['model']==panel['model'] and dist(v['local'],panel['local'])<=EPS),'照明户箱投影')
    require(all(box['transform'][k]==panel['transform'][k] for k in ('scale','rotation','normal'))
            and db.owner(_id(box))==db.model,'照明户箱变换')
    sheet=obs['sheets']['照明']
    paths=list(_paths(db,sheet,obs['views']['照明']))
    shapes={_id(v):list(db.geometry(_id(v))) for v in fixtures}
    def touches(p):
        return [k for k,items in shapes.items() if any(db.distance(p,g)<=EPS for g in items)]
    targets=[]
    for line in paths:
        if len(line['world'])!=2 or foreign_layer(line['layer']):
            continue
        for i,p in enumerate(line['world']):
            if any(db.distance(p,g)<=EPS for g in shapes[_id(box)]) and touches(p)==[_id(box)]:
                connected=touches(line['world'][1-i])
                if len(connected)==1:
                    targets.append((line,connected[0]))
    for line,other in targets:
        mate=one((v for v in fixtures if _id(v)==other),'照明图端部图示件')
        if any(other==_id(v['aliases']['照明']) for v in choice['devices'] if '照明' in v['aliases']):
            continue
        if not any(v['definition']==mate['definition'] and v['category']=='灯具' for v in choice['devices']):
            continue
        require(sum(k==other for _,k in targets)==1 and
                sum(dist(v['local'],mate['local'])<=.001 for v in fixtures)==1,'灯具端口或投影竞争')
        dev=one((v for v in records['定位'] if dist(v['local'],mate['local'])<=.001),'灯具定位投影')
        peers=[v for v in choice['devices'] if v['definition']==mate['definition'] and
               '照明' in v['aliases'] and v.get('display_adjustment')]
        require(peers and all(dist([b-a for a,b in zip(dev['local'],mate['local'])],
                                   v['display_adjustment']['delta'])<=EPS for v in peers),'灯具平移不一致')
        _paired(db,dev,mate)
        row,shape=_sample(db,dev,legend)
        item=dict(dev,aliases={'照明':mate},category='灯具',legend_candidates=[row],shape=shape,
                  display_adjustment=peers[0]['display_adjustment'],installation=None,physical_port=None,
                  state='review',review_point=dev['local'],panel_witness=dict(panel=box,path=line),
                  limitation='绕墙分组临界，按本户照明箱直达图示复核，不认定供电')
        require(row['parsed']['semantic']['entity']=='灯具' and
                compatible(db,item,row,sheet['floor'] or obs['views']['定位']['frame']['floor']),'照明样例冲突')
        return item


def _paired(db,left,right):
    require(all(left[k]==right[k] for k in ('definition','layer','model','signature','child','visible',
                                             'nested_count','child_attributes'))
            and left['nested_count']==1 and not foreign_layer(left['layer'])
            and all(left['transform'][k]==right['transform'][k] for k in ('scale','rotation','normal')),
            '图示件投影不一致')
    for item in (left,right):
        tr=item['transform']
        require(db.owner(_id(item))==db.model and tr['normal']==[0,0,1] and tr['insertion'][2]==0
                and abs(tr['scale'][0])==abs(tr['scale'][1])>0 and not num(db.raw[_id(item)],60)
                and all(a['k']=='A' or not a['v'] for a in item['attributes']),'图示件另有说明')
        for a in item['attributes']+item['child_attributes']:
            native_fields(db.raw[a['h']],a['h'])


def _symbol_digest(db,h):
    # Compare the complete geometric fields. Bulge values are retained, never sampled.
    entries=[]
    for k in db.ch[db.definition(h)]:
        r=db.raw[k]
        if first(r,0) in ('BLOCK','ENDBLK','ATTDEF'):
            continue
        require(first(r,0) in ('LINE','CIRCLE','POINT','LWPOLYLINE') and not num(r,60)
                and db.owner(k)==db.definition(h),'盒体图形未核')
        native_fields(r,k)
        entries.append({n:v for n,v in r.items() if n not in ('5','330','8')})
    require(len(entries)>=2,'盒体图形不足')
    return key_of(entries)


def _row(db,dev,legend):
    child=dev['child_path'][-1]
    tags=db.tags(child)
    row=one((r for r in legend if any(s['tags']==tags for s in r['samples'])),'图例样例用途')
    sample=one(row['samples'],'图例样例')
    h=sample['h']
    native_fields(db.raw[h],h)
    require(not row['exceptions'] and db.owner(h)==db.model and not num(db.raw[h],60) and
            db.owner(child)==dev['definition'] and
            sorted((a['k'],a['v'],a['flags']) for a in sample['attributes'])==
            sorted((a['k'],a['v'],a['flags']) for a in dev['child_attributes']),'样例标记冲突')
    return row,h


def _projection_sets(db,records,legend):
    """A code alone does not link a socket or identify a junction box."""
    for dev in records['定位']:
        if not dev['child_path'] or dev['nested_count']!=1:
            continue
        try:
            row,h=_row(db,dev,legend)
            role=socket_role(row)
            box=row['text']=='接线盒' and row['status']=='candidate' and dev['model']=='接线盒'
            if not box and not (role and role['purpose']=='washer' and dev['visible']):
                continue
            digest=_symbol_digest if box else _geometry
            code=digest(db,h)
            require(code==digest(db,dev['child_path'][-1]),'图例形状不符')
            def same(item):
                return item['definition']==dev['definition'] and item['layer']==dev['layer']
            if box:
                left,right=([v for v in records[k] if same(v)] for k in ('定位','动力'))
                require(len(left)==len(right)>=2,'接线盒投影见证不足')
                pairs=[(v,one((t for t in right if dist(v['local'],t['local'])<=.001),'盒体投影')) for v in left]
                require(len({_id(v) for _,v in pairs})==len(pairs),'接线盒投影重复')
                offsets=[[y-x for x,y in zip(a['local'],b['local'])]for a,b in pairs]
                require(all(dist(v,offsets[0])<=EPS for v in offsets),'盒体平移冲突')
                mate=one((b for a,b in pairs if a is dev),'接线盒图示')
                evidence=dict(delta=offsets[0],pairs=[[_id(a),_id(b)] for a,b in pairs])
            else:
                # Allow a spelling/placement hypothesis only inside the same symbol footprint.
                strokes=[p for _,kind,seg in db.geometry(_id(dev)) if kind=='line' for p in seg]
                span=max(max(col)-min(col) for col in zip(*strokes))
                limit=span/2
                mate=one((v for v in records['动力'] if dist(v['local'],dev['local'])<=limit),'专用插座投影')
                require(sum(dist(v['local'],mate['local'])<=limit for v in records['定位'])==1 and
                        row['parsed']['semantic']['service']==['洗衣机'] and
                        dev['child']==db.tags(h).get('A') and
                        dev['visible']==db.tags(h).get('$TEXT$') and
                        len(row['ratings'])==1 and role['bottom_m'] and
                        row['parsed']['semantic']['entity']=='插座','专用图例竞争')
                evidence=dict(placement_delta_mm=dist(mate['local'],dev['local']),symbol_span_mm=span)
            _paired(db,dev,mate)
            yield dict(dev,category='接线盒' if box else '插座',aliases={'动力':mate},legend_candidates=[row],
                       state='review',shape=code,review_point=dev['local'],projection=evidence,
                       installation=None,physical_port=None,limitation='只核图示，另核位置、用途及隐藏名')
        except (TypeError,ValueError,KeyError,ArithmeticError,IndexError):
            continue


def supplement(db,obs,records,choice,legend,proof,issues):
    if not choice.get('feed'):
        return []
    markers=sorted(obs['views']['定位']['markers'],key=lambda m:m['location'][:2])
    pts=[m['location'][:2]for m in markers]
    index=markers.index(choice['marker'])
    walls=obs['wall_context']
    output=[]
    try:
        lamp=_direct_lamp(db,obs,records,choice,legend)
        if lamp and partition(pts,walls,[lamp['local']])==[None]:
            output.append(lamp)
            issues.append(_id(lamp)+' · '+lamp['limitation'])
    except (TypeError,ValueError,KeyError,ArithmeticError,IndexError) as exc:
        issues.append('照明箱直达件待核 · '+str(exc))
    candidates=list(_projection_sets(db,records,legend))
    owners=partition(pts,walls,[p for v in candidates for p in (v['local'],v['aliases']['动力']['local'])])
    proof['washer_candidates']={}
    proof['box_candidates']=[]
    for n,v in enumerate(candidates):
        if owners[2*n:2*n+2]!=[index,index]:
            continue
        if any(_id(v)==_id(original) for original in choice['devices']):
            continue
        if v['category']=='接线盒':
            proof['box_candidates'].append(v)
        else:
            proof['washer_candidates'][_id(v['aliases']['动力'])]=v
    return output


def boxes_by_route(db,proof,events,issues):
    candidates=proof.get('box_candidates',[])
    result=[]
    for dev in candidates:
        item=dev['aliases']['动力']
        pieces=list(db.geometry(_id(item)))
        ends=[(e['edge'],i) for e in events if e['kind']=='horizontal' and
              e.get('role')=='outdoor' for i,p in enumerate((e['world'][0],e['world'][-1]))
              if not proof['power'][e['edge']]['contacts'][i] and
              any(db.distance(p,g)<=.001 for g in pieces)]
        if len(ends)==1 and len(candidates)==1:
            result.append(dict(dev,route_hint=list(ends[0])))
            issues.append(_id(dev)+' · 图示接线盒，室外机用途、隐藏地面名称和实际端口另核')
    return result
