"""Residual-driven local piecewise affine patches over an existing color model.

No source pixels are persisted. Candidate patches are fitted to pixel centres;
only strictly positive measured MAE gains on the final color-only 1x raster
are accepted. Local shared vertices guarantee continuity inside a patch, not
across its outer boundary. No global optimality is claimed.
"""
from functools import lru_cache
import math
import numpy as np
from triangle_mesh import paint, weights, audit, cross, MAX_TRIANGLES
from surface_models import hex_rgb

MAX_PATCHES = 1024
MAX_PATCH_SIDE = 128
MIN_GAIN = 0.25  # mean channel error improvement in an accepted rectangle

@lru_cache(maxsize=12)
def design(w, h, diagonal):
    # Two positively oriented triangles; coefficients are shared RGB vertices.
    points = ((0,0),(w,0),(w,h),(0,h))
    faces = ((0,1,2),(0,2,3)) if diagonal == 0 else ((0,1,3),(1,2,3))
    x,y=np.meshgrid(np.arange(w)+.5,np.arange(h)+.5)
    A=np.zeros((h,w,4),dtype=np.float64)
    for face in faces:
        u,v,z=weights([points[i] for i in face],x,y)
        mask=(u>=-1e-9)&(v>=-1e-9)&(z>=-1e-9)
        A[mask]=0
        for i,weight in zip(face,(u,v,z)): A[:,:,i][mask]=weight[mask]
    A=A.reshape(-1,4)
    return points,faces,A,np.linalg.pinv(A)

def candidate(src,old,minimum=MIN_GAIN):
    h,w=src.shape[:2]
    if not (2<=w<=MAX_PATCH_SIDE and 2<=h<=MAX_PATCH_SIDE): return None
    data=src.reshape(-1,3).astype(np.float64)
    error=int(np.abs(src.astype(np.int16)-old.astype(np.int16)).sum(dtype=np.int64))
    if error < minimum*data.size:return None
    best=None
    for diagonal in (0,1):
        points,faces,A,pinv=design(w,h,diagonal)
        colors=np.floor(np.clip(pinv@data,0,255)+.5).astype(int)
        # Validate with the actual triangle painter, including rounding rules.
        raster=np.zeros_like(src);regions=[]
        for face in faces:
            ring=[list(points[i]) for i in face]; cs=[colors[i].tolist() for i in face]
            r={'color':hex_rgb(np.mean(cs,axis=0)),'rings':[ring],'area':float(cross(*ring)/2),'triangle':{'colors':cs}}
            paint(raster,r);regions.append(r)
        gain=error-int(np.abs(src.astype(np.int16)-raster.astype(np.int16)).sum(dtype=np.int64))
        if gain>=minimum*data.size and (best is None or gain>best[0]):best=(gain,regions)
    return best

def refine(rgb,baseline,budget,cancelled=None):
    """Choose disjoint coarse/fine candidates by exact absolute error gain.

    Three scales partition the canvas; candidates use <= 6 image-passes of
    fitting work and <= 2*MAX_PATCHES triangles. The fixed cost of every
    candidate is two geometry units. Greedy ranking is by total gain/unit.
    """
    h,w=rgb.shape[:2]; cap=min(MAX_PATCHES,MAX_TRIANGLES//2,max(0,budget//2))
    if not cap:return [],{'hybrid_patches':0,'hybrid_candidates':0,'hybrid_mae_gain':0.0}
    side=max(4,min(32,math.ceil(max(w,h)/112)))
    candidates=[]
    for step in (side*4,side*2,side):
        for y in range(0,h,step):
            for x in range(0,w,step):
                if cancelled and cancelled():raise InterruptedError('運算已取消')
                X,Y=min(w,x+step),min(h,y+step)
                fit=candidate(rgb[y:Y,x:X],baseline[y:Y,x:X])
                if fit:candidates.append((fit[0],x,y,X,Y,fit[1]))
    used=np.zeros((math.ceil(h/side),math.ceil(w/side)),dtype=bool)
    selected=[];gain=0
    for g,x,y,X,Y,regions in sorted(candidates,key=lambda q:(-q[0],q[2],q[1],q[4],q[3])):
        if len(selected)//2>=cap:break
        cells=used[y//side:math.ceil(Y/side),x//side:math.ceil(X/side)]
        if cells.any():continue
        cells[:]=True;gain+=g
        for r in regions:
            r['rings']=[[[u+x,v+y] for u,v in r['rings'][0]]]
            r['triangle']['patch']=[x,y,X,Y]
            selected.append(r)
    return selected,{'hybrid_patches':len(selected)//2,'hybrid_candidates':len(candidates),'hybrid_mae_gain':round(gain/(3*w*h),6)}

def audit_patches(regions,w,h):
    """Check pairs, shared vertices and rectangle coverage, reject overlaps.

    Coordinates are integer grid points, groups contiguous; sweep rows through
    at most MAX_PATCHES bounded rectangles. No metadata claim is trusted.
    """
    if not regions or len(regions)%2 or len(regions)//2>MAX_PATCHES:raise ValueError('局部三角網格數量無效。')
    rects=[]
    for i in range(0,len(regions),2):
        a,b=regions[i:i+2];rect=a['triangle']['patch'];l,t,r,d=rect
        if b['triangle']['patch']!=rect or not(0<=l<r<=w and 0<=t<d<=h and 2<=r-l<=MAX_PATCH_SIDE and 2<=d-t<=MAX_PATCH_SIDE):raise ValueError('局部三角網格區域無效。')
        translated=[]
        for region in (a,b):
            ring=region['rings'][0]
            if any((x,y) not in ((l,t),(r,t),(r,d),(l,d)) for x,y in ring):raise ValueError('局部三角網格頂點無效。')
            translated.append({'rings':[[[x-l,y-t] for x,y in ring]],'triangle':{'colors':region['triangle']['colors']}})
        audit(translated,r-l,d-t);rects.append(rect)
    # Rectangles are bounded and disjoint; pairwise check capped at 1024^2.
    for i,(l,t,r,d) in enumerate(rects):
        for L,T,R,D in rects[:i]:
            if l<R and L<r and t<D and T<d:raise ValueError('局部三角網格區域重疊。')
