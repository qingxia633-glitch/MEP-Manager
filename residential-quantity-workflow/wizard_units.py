"""Opt-in geometric acquisition for a single declared centimetre electrical drawing."""
from decimal import Decimal,localcontext
import math
import re
from cad_dxf import Drawing,first
from socket_budget import require


def to_mm(db):
    """Normalise new in-memory geometry only. Never scale dimensionless insert attributes."""
    require(not hasattr(db,'native_cm'),'禁止重复换算')
    require(set(db.counts)<=set('BLOCK_RECORD BLOCK ENDBLK INSERT ATTRIB SEQEND LINE LWPOLYLINE TEXT ACAD_PROXY_ENTITY'.split()),
            '厘米图含未支持的对象，请用毫米重新采集')
    db.native_cm={}
    with localcontext() as ctx:
        ctx.prec=64
        for h,r in db.raw.items():
            kind=first(r,0)
            keys=['10','20','30','11','21','31','38']
            if kind in ('TEXT','ATTRIB'):
                keys.append('40')
            if kind in ('LINE','LWPOLYLINE'):
                points=list(zip(r['10'],r['20'],strict=True))
                if kind=='LINE':
                    points.extend(zip(r['11'],r['21'],strict=True))
                db.native_cm[h]=[list(p) for p in points]
            for code in keys:
                if code in r:
                    require(all(re.fullmatch(r'-?\d{1,11}(?:\.\d{1,12})?',x) for x in r[code]),
                            '厘米图原生坐标格式或精度待核')
                    r[code]=[format(Decimal(v)*10,'f') for v in r[code]]
    for _,_,base,tips in db.decoded.values():
        for p in [base,*tips]:
            p[:]=[v*10 for v in p]
            require(all(map(math.isfinite,p)),'代理位置换算超界')


def drawing(path,pin):
    db=Drawing(path,pin,allow_cm=True)
    if db.header['$INSUNITS']=='5':
        to_mm(db)
    return db