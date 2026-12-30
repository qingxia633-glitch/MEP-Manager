"""Read-only building scenarios. No claims about an unobserved floor. See REVIEW-MODEL-V14.md."""
from collections import defaultdict
from decimal import Decimal, localcontext
import re

from socket_budget import key_of, require


def _home(h, floor, copy):
    s = h['scope']
    uid = key_of([h['uid'],floor,'reference']) if copy else h['uid']
    def instance(token):
        return key_of([uid,token]) if copy and token else token
    route={m['event']:m['route'] for m in h['materials']}
    return dict(uid=uid, source_uid=h['uid'], instance=h['instance'], template=s['layout'],
                dwelling=s['dwelling'] if not copy else None, mirror=h['mirror'],
                levels=dict(h.get('levels') or {}) if not copy else None,
                revision=h.get('revision_id'), panel=s['panel'], panel_ref=s['panel_ref'],
                circuits=[dict(code=c['code'],uid=instance(c.get('uid'))) for c in h['circuits']],
                devices=[dict(id=d['id'],sheet=d['sheet'],room=d.get('room'),uid=instance(d.get('uid')))
                         for d in h['equipment']],
                routes=[dict(id=instance(r['id']),source_id=r['id'],sheet=r['sheet'],circuit=r['circuit'])
                        for r in h['routes']],
                events=[dict(id=instance(h['event_instances'][e['id']]),source_id=h['event_instances'][e['id']],
                             route=instance(route[e['id']]),circuit=e['circuit'],edge=e['edge'])
                        for e in h['events']], totals=dict(h['totals']),
                mode='楼层复制参考' if copy else '镜像参考' if h['mirror'] else '原户条件分量')


def _preview(homes, copies, links):
    from review_delivery import _validate, _text

    require(type(homes) is list and homes and type(copies) is list and type(links) is list,
            '请提供已重算的住户和楼层范围')
    project, building = (homes[0]['scope'][k] for k in ('project','building'))
    groups = defaultdict(list)
    require(len({h['uid'] for h in homes})==len(homes),'不同楼层须使用各自的住户实例')
    for h in homes:
        s = h['scope']
        require((project,building)==(s['project'],s['building']) and _text(s['layout']),
                '不可跨工程、楼栋或缺少户型汇总')
        groups[s['floor']].append(h)

    floors, endpoints, units = {}, set(), {}
    totals, reference = defaultdict(Decimal), defaultdict(Decimal)
    def add(floor, source, residents, height):
        require(_text(floor) and floor not in floors,'楼层为空或重复')
        actual, ref = defaultdict(Decimal), defaultdict(Decimal)
        items=[]
        for h in residents:
            scenario = floor!=source or h['mirror']
            items.append(_home(h,floor,floor!=source))
            endpoints.update((floor,h['uid'],r['id']) for r in h['routes'])
            for m in h['materials']:
                k=m['spec']
                require(units.setdefault(k,m['unit'])==m['unit'],'同一材料跨楼层单位不一致')
                (ref if scenario else actual)[k]+=Decimal(m['m'])
                (reference if scenario else totals)[k]+=Decimal(m['m'])
        floors[floor]=dict(floor=floor,source=source,height_m=height,homes=items,
                           totals=_format(actual),reference=_format(ref),
                           mode='原层' if floor==source else '复制参考，不按层高重算')
    for floor,residents in groups.items():
        _validate(residents)
        levels=[h.get('levels') or {} for h in residents if not h['mirror']]
        heights={Decimal(z['upper_m'])-Decimal(z['slab_m']) for z in levels
                 if z.get('upper_m') is not None and z.get('slab_m') is not None}
        height=next(iter(heights)) if len(heights)==1 else None
        add(floor,floor,residents,format(height,'f') if height and height>0 else None)
    for c in copies:
        require(set(c)<= {'source','floor','height_m','include'} and c['source'] in groups,
                '请指定已验收来源层，复制层不接受附加计量')
        height=c['height_m']
        require(_text(height) and re.fullmatch(r'[0-9]{1,4}(?:\.[0-9]{1,12})?',height)
                and Decimal(height)>0,'请填写正数层高（米）')
        src={h['uid']:h for h in groups[c['source']]}
        keys=c.get('include',list(src))
        require(type(keys) is list and keys and len(keys)==len(set(keys)) and set(keys)<=src.keys(),
                '来源户重复或不存在')
        add(c['floor'],c['source'],[src[k] for k in keys],height)
    candidates, seen = [], set()
    for item in links:
        require(set(item)=={'a','b','source'} and _text(item['source']) and
                all(type(item[k]) is list and tuple(item[k]) in endpoints for k in ('a','b')),
                '跨层关联须提供两条已定位线路与依据')
        a,b = tuple(item['a']),tuple(item['b'])
        pair=frozenset([a,b])
        require(a[0]!=b[0] and pair not in seen,'请核对重复或同层的关联')
        seen.add(pair)
        candidates.append(dict(a=list(a),b=list(b),source=item['source'],status='跨层待核',m=None))
    return dict(version='building-preview-v1.4',project=project,building=building,
                floors=list(floors.values()),links=candidates,units=units,
                totals=_format(totals),reference=_format(reference),formal=None,
                coverage=None,installed=None,procurement=None)


def _format(amounts):
    return {k:format(v,'f') for k,v in amounts.items()}


def preview(homes, copies=None, links=None):
    """Use current full review homes. Copy and link endpoints reference the source uid."""
    with localcontext() as ctx:
        ctx.prec=500
        try:
            return _preview(homes, [] if copies is None else copies, [] if links is None else links)
        except (KeyError,TypeError,IndexError,ArithmeticError,AttributeError) as exc:
            raise ValueError('楼层资料不完整，请按当前版本重新核量') from exc
