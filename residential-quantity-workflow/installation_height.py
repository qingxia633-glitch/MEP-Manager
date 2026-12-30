"""Household budget reference points. Source and scope are supplied by the review ledger."""
from decimal import Decimal as D
import re


from review_routes import fmt
from socket_budget import require


POINTS=('底边','中心','顶边','接线点')
DATUM=('完成面','结构面')
# Anchored grammar: exceptions, ranges, qualifiers and trailing alternatives are not evidence.
_HEIGHT=re.compile(
    r'(?:安装高度[:,=]?)?(底边|中心|顶边|接线点)?(?:安装高度)?'
    r'(?:(?:距|离)(建筑完成面|地面|地|完成面|结构面|结构板顶))?'
    r'[:,=]?([0-9]{1,6}(?:\.[0-9]{1,9})?|\.[0-9]{1,9})(毫米|厘米|mm|cm|米|m)(?:安装)?[。.;,]?')


def parse_height(text):
    if type(text) is not str or not 0<len(text)<=120:
        return
    # Only convert full-width ASCII. Superscripts and circled characters are not numerals here.
    value=''.join(chr(ord(c)-0xfee0) if '！'<=c<='～' else c for c in text).lower()
    if re.search(r'[0-9.]\s+[0-9.]',value):
        return
    compact=re.sub(r'\s+','',value)
    m=_HEIGHT.fullmatch(compact)
    if not m or not (m[1] or m[2] or '安装高度' in compact):
        return
    point,face,n,unit=m.groups()
    height=D(n)/{'mm':1000,'毫米':1000,'cm':100,'厘米':100,'m':1,'米':1}[unit]
    if height>=100:
        return
    return dict(height_m=fmt(height),point=point,
                datum=('结构面' if face.startswith('结构') else '完成面') if face else None)


def observed(d):
    values=[]
    for name in ('mount','installation_attributes'):
        items=d.get(name) or []
        if not isinstance(items,list):
            return dict(reason='安装依据格式不明确')
        values.extend(items)
    if not values:
        return dict(reason='缺少安装说明')
    parsed=[parse_height(value) for value in values]
    if not all(parsed) or len({(D(v['height_m']),v['point'],v['datum']) for v in parsed})!=1:
        return dict(reason='安装说明不确定、含例外或存在冲突')
    item=parsed[0]
    if not item['point'] or not item['datum']:
        item['reason']='请确认安装基点和参照面'
    return dict(item,source='图例或设备属性',raw=values)


def installation(h,d):
    rule=h.get('mount_rules',{}).get(d.get('uid'))
    result=dict(rule) if rule else observed(d)
    if (d.get('category') in ('配电箱','弱电箱','箱内电源') and result.get('point')!='接线点'
            and not (result.get('box_height_m') and result.get('offset_m') is not None)):
        result['reason']='需核对箱体尺寸及计量终点，或直接指定接线点'
    return result


def changed(h,d):
    edit=h.get('device_edits',{}).get(d.get('uid'),{})
    return (edit.get('excluded') or edit.get('pending') or edit.get('category',d.get('category'))!=d.get('category'))


def anchors(h):
    sheet=h['scope']['sheet']
    for d in h['equipment']:
        if d.get('area')!=h['scope']['layout']:
            continue
        refs=[(k,p) for s,k,p in [(d['sheet'],d['id'],d.get('point')),*d.get('projections',[])]
              if s==sheet and p and len(p)>=2]
        edit=h.get('device_edits',{}).get(d.get('uid'),{})
        for device,p in refs:
            yield d,device,edit.get('to_local_mm',p[:2]) if len(refs)==1 else p[:2],len(refs)==1


def unique_anchor(h,xy):
    from math import dist
    candidates=[(d,k,unique) for d,k,p,unique in anchors(h) if dist(p,xy)<=1e-6]
    if len(candidates)==1 and candidates[0][2]:
        return candidates[0][:2]
    return None,None


def local_levels(h,rule):
    levels=h.get('levels') or {}
    return {k:rule.get(k,levels.get(k)) for k in ('finish_m','slab_m','top_m','ceiling_m','drop_m')}


def elevation(h,rule):
    lev=local_levels(h,rule)
    if rule.get('reason') or rule.get('height_m') is None or rule.get('datum') not in DATUM or rule.get('point') not in POINTS:
        return None,rule.get('reason') or '缺少安装基点或高度'
    if ('slab_m' in rule)!=('finish_m' in rule):
        return None,'请成对核实本处板顶与完成面'
    if lev['slab_m'] is None or lev['finish_m'] is None:
        return None,'缺少本处结构板顶或建筑完成面标高'
    slab,finish=D(lev['slab_m']),D(lev['finish_m'])
    if finish<slab:
        return None,'本处完成面低于结构板顶，请核对参照面'
    if lev['drop_m'] and D(lev['drop_m']) and 'slab_m' not in rule:
        return None,'降板处请指定本处板顶和完成面'
    if rule.get('point')!='接线点' and rule.get('box_height_m') and 'offset_m' not in rule:
        return None,'请核对箱体接线点相对安装基点的偏移'
    target=(slab if rule['datum']=='结构面' else finish)+D(rule['height_m'])+D(rule.get('offset_m','0'))
    if target<slab:return None,'接线点低于结构板顶，请核对实际降板'
    return target,None


def setting(a,h):
    from manual_quantity import metres
    height=metres(a.get('height'))
    require(height<100 and a.get('point') in POINTS and a.get('datum') in DATUM,'请填写安装高度、基点与参照面')
    rule=dict(height_m=fmt(height),point=a['point'],datum=a['datum'],reason_text=a['reason'],
              source='单设备例外' if a['mode']=='single' else '同户同类缺省')
    for name in ('slab','finish','top','offset','box_height','ceiling'):
        if a.get(name) not in (None,''):
            require(a['mode']=='single','局部标高不能批量外推')
            rule[name+'_m']=fmt(metres(a[name],name not in ('box_height',)))
    # A local datum changes the scope of the pair. Sharing one level requires
    # the user's explicit choice; the drawing still supplies the actual value.
    pair={'slab','finish'}
    supplied={name for name in pair if name+'_m' in rule}
    reuse=a.get('reuse')
    require(reuse in (None,'','slab','finish') and
            (not reuse or supplied==pair-{reuse}),'沿用的标高须与本处填写项互补')
    if supplied:
        area=a.get('level_scope','局部')
        require(area in ('房间','局部'),'请明确房间或本处标高')
        if not reuse and supplied!=pair:
            missing='建筑完成面' if 'slab' in supplied else '结构板顶'
            raise ValueError('标高待复核：请在安装高度设置补齐本处'+missing+'，或核实后明确沿用本户对应标高')
        if reuse:
            key=reuse+'_m'
            value=(h.get('levels') or {}).get(key)
            require(value is not None,'本户对应标高缺失，无法沿用')
            rule[key]=fmt(D(value))
        rule['level_sources']={name+'_m':'明确沿用本户' if reuse==name else area for name in sorted(pair)}
        require(D(rule['finish_m'])>=D(rule['slab_m']),'本处完成面低于结构板顶')
    if a.get('side'):
        require(a['mode']=='single' and type(a['side']) is str and len(a['side'])<=48,'请核对安装侧')
        rule['side']=a['side']
    if 'box_height_m' in rule:
        size=D(rule['box_height_m'])
        require(size>0 and 'offset_m' in rule,'请明确箱高与接线点相对基点的偏移')
        offset=D(rule['offset_m'])
        low={'底边':0,'中心':-size/2,'顶边':-size,'接线点':0}[rule['point']]
        require(low<=offset<=low+size,'接线点在箱体之外')
    require(rule['point']!='接线点' or not D(rule.get('offset_m','0')),'以接线点为基点时不能另加偏移')
    return rule
