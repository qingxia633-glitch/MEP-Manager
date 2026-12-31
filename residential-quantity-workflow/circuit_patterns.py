"""Scoped review vocabulary. Preserve the native row alongside parsed attributes."""
from decimal import Decimal
import re
import unicodedata


def _text(value):
    if not isinstance(value,str):
        return ''
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC',value)).upper()


def system_role(text):
    value=_text(text)
    for pattern,role in [('洗衣机','washer'),('电?冰箱','fridge'),('空调','aircon'),('阳台','balcony')]:
        if re.fullmatch(pattern+r'(?:专用|独立)?(?:电源)?(?:插座|回路)',value):
            return role
    if re.fullmatch(r'厨(?:房用?|用)(?:电源)?插座',value):
        return 'kitchen'
    if re.fullmatch(r'空调(?:室)?外机(?:电源)?',value):
        return 'outdoor'


def laying_pair(text):
    if not isinstance(text,str):
        return
    parts=re.fullmatch(r'\s*(FC|CC|WC)(?:\s*[/、,+]\s*|\s+)(FC|CC|WC)\s*',
                       unicodedata.normalize('NFKC',text).upper())
    if parts and parts.groups().count('WC')==1:
        return next(k for k in parts.groups() if k!='WC')+'/WC'


def _height(text):
    match=re.fullmatch(r'底(?:边)?距(?:建筑完成面|地面?)(\d+(?:\.\d+)?)(MM|M|米)(?:安装|暗装)?',_text(text))
    if match and Decimal(match[1])>0:
        value=Decimal(match[1])/(1000 if match[2]=='MM' else 1)
        return format(value.normalize(),'f')


def socket_role(row):
    """Complete token coverage avoids matching ordinary sockets inside special-purpose names."""
    if row.get('exceptions')!=[]:
        return
    value=_text(row.get('text')).removeprefix('1位')
    if not value.endswith('插座'):
        return
    value=value[:-2]
    groups={
        'purpose':r'(?:床头柜?|普通|厨房用?|厨用|抽?油烟机|电?冰箱|洗衣机|空调|阳台|卫生间|卫浴)(?:专用)?',
        'phase':r'单相',
        'holes':r'(?:五|5|三|3)孔|(?:二|2)[、,+]?(?:三|3)极(?:组合)?|(?:三|3)极',
        'mount':r'暗装|暗',
        'safety':r'安全型?', 'splash':r'防溅型?',
    }
    tokens={}
    while value:
        for field,pattern in groups.items():
            match=re.match(pattern,value)
            if match and field not in tokens:
                tokens[field]=match[0]
                value=value[match.end():]
                break
        else:
            return
    purpose=tokens.get('purpose','普通').removesuffix('专用')
    kind={'普通':'ordinary','厨房':'kitchen','厨用':'kitchen','床头':'bedside','床头柜':'bedside',
          '电冰箱':'fridge','空调':'aircon','阳台':'balcony','卫浴':'bathroom','卫生间':'bathroom',
          '厨房用':'kitchen','抽油烟机':'hood','油烟机':'hood','冰箱':'fridge','洗衣机':'washer'}[purpose]
    shape=tokens.get('holes','')
    poles=(['3'] if shape in ('三极','3极') else ['2','3']) if '极' in shape else []
    five=len(poles)==2 or shape in ('五孔','5孔')
    if not shape or (kind not in ('balcony','bathroom') and (kind in ('ordinary','bedside','kitchen'))!=five):
        return
    ratings=set()
    for cell in row.get('ratings',[]):
        literal=_text(cell['text']).replace('伏','V').replace('安培','A').replace('安','A')
        literal=re.sub(r'配(?:开关及)?防溅(?:面板|盖)?$', '', literal)
        m=re.fullmatch(r'(?:AC)?(220|230|250)V[/,]?([1-9]\d?)A',literal)
        if m:
            ratings.add((m[1],m[2]))
        else:
            m=re.fullmatch(r'([1-9]\d?)A[/,]?(?:AC)?(220|230|250)V',literal)
            if not m:
                return
            ratings.add((m[2],m[1]))
    if len(ratings)!=1:
        return
    voltage,current=ratings.pop()
    cells=row.get('mounting_cells',[])
    bottom=_height(cells[0]['text']) if len(cells)==1 else None
    return dict(purpose=kind,holes=5 if five else 3,stated_poles=poles,phase=tokens.get('phase'),
                mount='暗装' if 'mount' in tokens else None,voltage=voltage,current=current,
                bottom_m=bottom,datum='图示地面至底边' if bottom else None,
                applicable='普通插座' if kind in ('ordinary','bedside') else
                           '厨房插座' if kind in ('hood','kitchen','fridge') else None,
                exceptions=row['exceptions'],accessory_review='splash' in tokens or 'safety' in tokens or
                           len(row['ratings'])>1 or '防溅' in row['ratings'][0]['text'])
