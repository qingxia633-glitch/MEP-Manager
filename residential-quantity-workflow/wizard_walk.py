"""Suggestions only. Two discretisations must agree. See WIZARD-V4.md."""
from collections import deque
from math import hypot
from intake_index import index as survey_index, stage, check


def partition(markers,walls,targets,*,margin=.10):
    """Shortest orthogonal open-space walk on both independently witnessed wall drawings.

    Grid sizes in mm are for display grouping only. They are never a length
    tolerance. Unobserved areas, near ties and unstable results stay unassigned.
    """
    unknown=[None]*len(targets)
    if not walls or not 2<=len(markers)<=16:
        return unknown
    cache = survey_index()
    def solve(step):
        def grid(p):
            return tuple(round(v/step) for v in p[:2])
        bounds=[(min(col),max(col)) for col in zip(*(grid(p) for wall in walls for p in wall['location'][2:]))]
        (xmin,xmax),(ymin,ymax)=bounds
        width=xmax-xmin+3
        height=ymax-ymin+3
        if width*height*len(markers)>4000000:
            return unknown
        def index(x,y):
            return (y-ymin+1)*width+x-xmin+1
        wall=bytearray(width*height)
        for z in walls:
            a,b=map(grid,z['location'][2:])
            if a[0]!=b[0] and a[1]!=b[1]:
                return unknown
            for i in range(min(index(*a),index(*b)),max(index(*a),index(*b))+1,
                           width if a[0]==b[0] else 1):
                wall[i]=1
        for y in range(height):
            wall[y*width]=wall[y*width+width-1]=1
        wall[:width]=wall[-width:]=bytes([1])*width
        options=[]
        for p in targets:
            x,y=grid(p)
            close=[(hypot(i*step-p[0],j*step-p[1]),index(i,j)) for i in range(x-2,x+3)
                   for j in range(y-2,y+3) if xmin<=i<=xmax and ymin<=j<=ymax and not wall[index(i,j)]]
            options.append([k for d,k in close if d<=min(close)[0]+1e-6])
        scores=[[] for _ in options]
        for ordinal,m in enumerate(markers):
            x,y=grid(m)
            if not (xmin<=x<=xmax and ymin<=y<=ymax):
                continue
            seed=index(x,y)
            if wall[seed]:
                return unknown
            key = ('walk',step,width,height,seed,bytes(wall))
            if cache is not None and key in cache:
                dist = cache[key]
            else:
                dist = distances(wall, width, seed)
                if cache is not None and len(cache)<40:
                    cache[key] = dist
            for pts,s in zip(options,scores):
                best=min((dist[k] for k in pts if dist[k]),default=0)
                if best:
                    s.append((best,ordinal))
        out=[]
        for s in scores:
            s.sort()
            out.append(s[0][1] if s and (len(s)==1 or s[0][0]*(1+margin)<s[1][0]) else None)
        return out

    def distances(wall,width,seed):
        check()
        dist=[0]*len(wall)
        dist[seed]=1
        q=deque([seed])
        while q:
            i=q.popleft()
            for j in (i-1,i+1,i-width,i+width):
                if not wall[j] and not dist[j]:
                    dist[j]=dist[i]+1
                    q.append(j)
        return tuple(dist)
    with stage('dwelling'):
        return [a if a==b else None for a,b in zip(solve(40),solve(50))]
