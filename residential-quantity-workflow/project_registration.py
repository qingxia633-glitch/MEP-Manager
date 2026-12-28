"""Diagnostic XY mapping of repeated native INSERTs. No entity association."""
import math

from contacts import CONTACT_EPSILON, vector


def _matrix(s):
    x,y,_ = vector(s["insertion"])
    u,v,_ = vector(s["base"])
    sx,sy,_ = vector(s["scale"])
    if sx == 0 or abs(sx) != abs(sy) or type(s["rotation"]) not in (int,float):
        raise ValueError("not a similarity")
    co,si = math.cos(s["rotation"]),math.sin(s["rotation"])
    a,b,c,d = sx*co,-sy*si,sx*si,sy*co
    return [[a,b,x-a*u-b*v],[c,d,y-c*u-d*v]]


def _apply(m,p):
    return [a*p[0]+b*p[1]+t for a,b,t in m]


def _inverse(m):
    (a,b,x),(c,d,y) = m
    det=a*d-b*c
    return [[d/det,-b/det,(b*y-d*x)/det],[-c/det,a/det,(c*x-a*y)/det]]


def _compose(m,n):
    (u,v,x),(w,z,y)=n
    return [[a*u+b*w,a*v+b*z,a*x+b*y+t] for a,b,t in m]


def register(source,targets,anchors):
    """Use declared transforms, never guess alignment from nearest markers."""
    out=dict(original=source,target=None,alternatives=targets,references=anchors,forward=None,
             inverse=None,status="unresolved",review_required=True,association=None,
             scope="repeated definition XY only",tolerance=CONTACT_EPSILON)
    if len(targets)!=1:
        return dict(out,reason="missing or competing instances")
    t=targets[0]
    try:
        keys="source sha256 project building floor layout revision definition unit".split()
        if (any(not source[k] or source[k]!=t[k] for k in keys)
                or any(source.get(k)!=t.get(k) for k in ("project_number","discipline"))
                or source["instance"]==t["instance"] or source["sheet"]==t["sheet"]
                or source["base"]!=t["base"]):
            return dict(out,reason="incompatible frames")
        pts=[vector([*a["local"][:2],0])[:2] for a in anchors]
        ids={tuple(a["path"]) for a in anchors}
        if (len(ids)!=len(pts) or len(pts)<3 or any(p[0]!=source["definition"] for p in ids)
                or len(set(map(tuple,pts)))!=len(pts)):
            return dict(out,reason="nonunique or missing witnesses")
        (x,y),(x1,y1)=pts[:2]
        if not any(abs((x1-x)*(v-y)-(y1-y)*(u-x))>CONTACT_EPSILON*math.dist(pts[0],pts[1])
                   for u,v in pts[2:]):
            return dict(out,reason="collinear")
        left,right=_matrix(source),_matrix(t)
        f=_compose(right,_inverse(left))
        inv=_inverse(f)
        residuals=[]
        for p in pts:
            u,v=_apply(left,p),_apply(right,p)
            residuals.append(dict(source=u,target=v,forward=math.dist(_apply(f,u),v),
                                  inverse=math.dist(_apply(inv,v),u)))
        errors=[r[k] for r in residuals for k in ("forward","inverse")]
        if not all(e<=CONTACT_EPSILON for e in errors):
            return dict(out,reason="transform error")
        (a,b,x),(c,d,y)=f
        return dict(out,target=t,status="candidate",forward=f,inverse=inv,
                    translation=[x,y],rotation=math.atan2(c,a),scale=math.hypot(a,c),
                    mirror=a*d<b*c,residuals=residuals,fit_error=max(errors))
    except (KeyError,ValueError,TypeError,ArithmeticError,IndexError):
        return dict(out,reason="unsupported transform")
