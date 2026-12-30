"""Source-separated drawing observations. No geometry or quantity grants. See WIZARD-V4."""
import re
from collections import Counter
from init_project import _title, STATES

_EFFECTS=(
    ('例外',r'除.+外|另有注明|例外'),
    ('其他专业',r'由.{1,18}(?:负责|施工|实施)|另包|不在.{0,16}范围|不属于'),
    ('不预留',r'(?:不|无需|未)预留'),
    ('仅预埋',r'仅预埋|只预埋|不穿线'),
    ('排除',r'不计|取消|不设|不装|不做|作废'),
    ('引用待核',r'其余同|余同|详见|参见|同上'),
    ('一般条件',r'未注明|统一|均按'),
    ('预留',r'预留'),
)


def clauses(text):
    out=[]
    for segment in re.finditer(r'[^；;。]+',text):
        s=segment[0].strip()
        tags=[k for k,p in _EFFECTS if re.search(p,s)]
        if '不预留' in tags and '预留' in tags:
            tags.remove('预留')
        if tags:
            out.append(dict(effect=tags[0],flags=tags,text=s,span=list(segment.span()),
                 scope=re.findall(r'本层|本户|本栋|全楼|整户|厨房|阳台|卧室|卫生间|走道|[A-Z]{1,4}\d+',s),
                 applicable=None))
    return out


def describe(d):
    atlas=d['atlas']
    cfg=[]
    origins={'rules':'项目裁定或合同','sources':'原始采集','refs':'层表图纸','settings':'图纸或本次选择'}
    for path,f in sorted(d['fields'].items()):
        domain=path.split('/')[1]
        cfg.append(dict(pointer=path,name=_title(path),state=STATES[f['status']],
                        origin='通用程序' if f['status']=='determined' and domain!='rules' else origins[domain],
                        file=f['source'],sheet=f['sheet'],evidence=f['native_reference'],reason=f['derivation']))
    observations={}
    for name,kind in [('rules','设备和说明'),('spatial_notes','空间说明'),('references','图纸索引'),('materials','材料或预留')]:
        for row in atlas[name]:
            k=(row['source'],row['sheet'],tuple(row['native_reference']))
            if k not in observations:
                obs={key:row[key] for key in ('source','sheet','native_reference','location','scope','text')}
                obs.update(context=[],clauses=clauses(obs['text']),applicable=None)
                observations[k]=obs
            observations[k]['context'].append(kind)
    cards=[]
    for sheet in atlas['sheets']:
        title=sheet['title'] or ''
        roles=list(dict.fromkeys(sheet['roles']+sheet['types']))
        roles.extend(k for k in ('层高表','设备材料表','大样','配电箱系统','竖向系统','电气平面') if k in title and k not in roles)
        floor=sheet['floors']
        levels=[*floor['special'],*re.findall('架空层|夹层|屋面层|地下室',title),
                *(['标准层'] if floor['standard'] else []),*[f'{x}层' for x in floor['levels']],
                *[f'{x}–{y}层' for x,y in floor['ranges']]]
        cards.append(dict(title=title,sheet=sheet['sheet'],source=sheet['source'],building=sheet['building'],
            space=sheet['space'],roles=roles,levels=list(dict.fromkeys(levels)),unit=sheet['unit'],
            revision=sheet['revision'],frame=sheet['frame_status'],basis=sheet['basis']))
    return dict(version='drawing-observations/1',configuration=cfg,sheets=cards,
                summary=dict(Counter(c['origin'] for c in cfg)),annotations=list(observations.values()),
                room_markers=atlas['room_markers'],markers=atlas['markers'],registration=atlas['registration'],
                model_calls=0,quantity_allowed=False)
