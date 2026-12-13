"""Adaptive Delaunay geometry with shared vertex RGB values (no raster payload).
Coordinates are selected on a bounded analysis grid; raster render uses pixel centers.
"""
import heapq, math
import cv2
import numpy as np
from surface_models import hex_rgb
MAX_TRIANGLES=12000
MAX_BOX_FACTOR=12

def cross(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])

def weights(ring,x,y):
    a,b,c=ring;d=cross(a,b,c)
    v=((x-a[0])*(c[1]-a[1])-(y-a[1])*(c[0]-a[0]))/d
    z=((b[0]-a[0])*(y-a[1])-(b[1]-a[1])*(x-a[0]))/d
    return 1-v-z,v,z

def box(ring,scale,w,h):
    xs,ys=zip(*ring)
    return (max(0,math.ceil(min(xs)*scale-.5)),max(0,math.ceil(min(ys)*scale-.5)),min(w,math.floor(max(xs)*scale-.5)+1),min(h,math.floor(max(ys)*scale-.5)+1))

def work_ok(regions,w,h):
    for k in range(1,5):
        work=0
        for r in regions:
            l,t,R,B=box(r['rings'][0],k,w*k,h*k);work+=max(0,R-l)*max(0,B-t)
        if work>MAX_BOX_FACTOR*w*h*k*k:return False
    return True

def audit(regions,w,h):
    """Check the oriented boundary chain and shared colors; reject holes/duplicates.
    Positive oriented triangles with internal opposite edges and the rectangle
    as their boundary have winding number one in the interior (away from edges).
    """
    edges={};vertices={};area=0.;boundary=[[],[],[],[]]
    for r in regions:
        p=list(map(tuple,r['rings'][0]));cs=r['triangle']['colors'];area+=cross(*p)/2
        for v,c in zip(p,cs):
            if v in vertices and vertices[v]!=c:raise ValueError('三角網格共用頂點色彩不一致。')
            vertices[v]=c
        for a,b in zip(p,p[1:]+p[:1]):
            k=tuple(sorted((a,b)));sign=1 if a<b else -1
            count,total=edges.get(k,(0,0));edges[k]=(count+1,total+sign)
    if abs(area-w*h)>max(1e-5,1e-7*w*h):raise ValueError('三角網格面積不完整。')
    for (a,b),(count,total) in edges.items():
        if count==2 and total==0:continue
        if count!=1:raise ValueError('三角網格共用邊界重疊或方向無效。')
        if a[1]==b[1]==0 and total==1:boundary[0].append((a[0],b[0]))
        elif a[0]==b[0]==w and total==1:boundary[1].append((a[1],b[1]))
        elif a[1]==b[1]==h and total==-1:boundary[2].append((a[0],b[0]))
        elif a[0]==b[0]==0 and total==-1:boundary[3].append((a[1],b[1]))
        else:raise ValueError('三角網格存在未配對內部邊界。')
    for intervals,extent in zip(boundary,(w,h,w,h)):
        end=0
        for l,r in sorted(intervals):
            if l!=end or r<=l:raise ValueError('三角網格外邊界不連續。')
            end=r
        if end!=extent:raise ValueError('三角網格外邊界未完整覆蓋。')


def fit_colors(a,triangles,cs,cancelled=None):
    """Sparse least squares over shared vertex RGB, matrix-free CG.
    Assemble local 3x3 normal blocks using actual pixel-center samples.
    A small diagonal prior handles vertices with no interior pixel support.
    """
    h,w=a.shape[:2];points=sorted(cs);lookup={p:i for i,p in enumerate(points)}
    prior=np.asarray([cs[p] for p in points],dtype=float);ids=np.asarray([[lookup[p] for p in r] for r in triangles],dtype=np.int32)
    blocks=np.zeros((len(ids),3,3));rhs=np.zeros_like(prior);work=0
    for i,ring in enumerate(triangles):
        if i%128==0 and cancelled and cancelled():raise InterruptedError('運算已取消')
        l,t,r,b=box(ring,1,w,h);work+=max(0,r-l)*max(0,b-t)
        if work>MAX_BOX_FACTOR*w*h:return cs
        if l>=r or t>=b:continue
        for top in range(t,b,64):
            end=min(b,top+64);u,v,z=weights(ring,(np.arange(l,r)+.5)[None,:],(np.arange(top,end)+.5)[:,None]);mask=(u>=-1e-9)&(v>=-1e-9)&(z>=-1e-9)
            if not mask.any():continue
            design=np.stack([u[mask],v[mask],z[mask]],axis=1);data=a[top:end,l:r][mask].astype(float)
            blocks[i]+=design.T@design;rhs[ids[i]]+=design.T@data
    diag=np.bincount(ids.ravel(),weights=np.diagonal(blocks,axis1=1,axis2=2).ravel(),minlength=len(points));reg=.015*np.maximum(diag,1)
    rhs+=reg[:,None]*prior
    def apply(x):
        out=np.einsum('tij,tjc->tic',blocks,x[ids]).reshape(-1,3);return np.stack([np.bincount(ids.ravel(),weights=out[:,j],minlength=len(points)) for j in range(3)],axis=1)+reg[:,None]*x
    x=prior.copy();r=rhs-apply(x);z=r/(diag+reg)[:,None];d=z.copy();rz=np.sum(r*z,axis=0)
    for _ in range(20):
        if cancelled and cancelled():raise InterruptedError('運算已取消')
        ad=apply(d);alpha=np.divide(rz,np.sum(d*ad,axis=0),out=np.zeros(3),where=np.abs(np.sum(d*ad,axis=0))>1e-12);x+=d*alpha;r-=ad*alpha;z=r/(diag+reg)[:,None];new=np.sum(r*z,axis=0)
        if np.max(new)<1e-8:break
        beta=np.divide(new,rz,out=np.zeros(3),where=rz>1e-12);d=z+d*beta;rz=new
    x=np.floor(np.clip(x,0,255)+.5)
    # Accept only if the actual sampled squared-error objective improves.
    def obj(v):return float(np.sum(v*(apply(v)-reg[:,None]*v))-2*np.sum(v*(rhs-reg[:,None]*prior)))
    if obj(x)>obj(prior)+1e-6:return cs
    return {p:x[i].astype(int).tolist() for i,p in enumerate(points)}

def partition(rgb,palette,budget,cancelled=None):
    h,w=rgb.shape[:2];cap=1440
    aw=max(1,round(w*min(1,cap/max(w,h))));ah=max(1,round(h*min(1,cap/max(w,h))))
    a=rgb if (aw,ah)==(w,h) else cv2.resize(rgb,(aw,ah),interpolation=cv2.INTER_AREA)
    # A planar triangulation with V points has at most 2V-2 triangles.
    target=max(4,(min(MAX_TRIANGLES,budget)+2)//2)
    pts={(0,0),(aw,0),(aw,ah),(0,ah)}
    # Variance and local high-frequency structure determine spatial sampling density.
    sums=[cv2.integral(a[:,:,i],sdepth=cv2.CV_64F) for i in range(3)]
    energy=cv2.integral(np.sum(a.astype(np.float64)**2,axis=2),sdepth=cv2.CV_64F)
    gray=cv2.cvtColor(a,cv2.COLOR_RGB2GRAY).astype(np.float32)
    edge=np.abs(cv2.Laplacian(gray,cv2.CV_32F,ksize=3))
    edges=cv2.integral(edge,sdepth=cv2.CV_64F)
    def rect(s,x,y,X,Y):return s[Y,X]-s[y,X]-s[Y,x]+s[y,x]
    heap=[]
    def add(x,y,X,Y):
        if X-x<=1 and Y-y<=1:return
        n=(X-x)*(Y-y);mean=np.array([rect(s,x,y,X,Y)/n for s in sums]);err=max(0,rect(energy,x,y,X,Y)-n*float(mean@mean))
        # Small positive area term keeps coverage in quiet portions of the image.
        score=err+12*rect(edges,x,y,X,Y)+n
        heapq.heappush(heap,(-score,y,x,Y,X))
    add(0,0,aw,ah)
    while heap and len(pts)<target:
        if cancelled and cancelled():raise InterruptedError('運算已取消')
        _,y,x,Y,X=heapq.heappop(heap);mx=(x+X)//2;my=(y+Y)//2
        xs=[x,mx,X] if X-x>1 else [x,X];ys=[y,my,Y] if Y-y>1 else [y,Y]
        # Edge midpoints and center; shared vertices are deduplicated globally.
        candidates=[(mx,my),(mx,y),(mx,Y),(x,my),(X,my)]
        for p in candidates:
            if len(pts)>=target:break
            pts.add(p)
        for t,b in zip(ys,ys[1:]):
            for l,r in zip(xs,xs[1:]):add(l,t,r,b)
    subdiv=cv2.Subdiv2D((0,0,aw+1,ah+1))
    for p in sorted(pts):subdiv.insert(tuple(map(float,p)))
    raw=subdiv.getTriangleList();triangles=set();area2=0
    for item in raw:
        ring=[tuple(map(int,np.rint(p))) for p in np.asarray(item).reshape(3,2)]
        if any(p not in pts for p in ring):continue
        det=cross(*ring)
        if not det:continue
        if det<0:ring[1],ring[2]=ring[2],ring[1];det=-det
        i=min(range(3),key=ring.__getitem__);ring=tuple(ring[i:]+ring[:i])
        if ring not in triangles:triangles.add(ring);area2+=det
    if area2!=2*aw*ah or len(triangles)>min(MAX_TRIANGLES,budget):raise ValueError('三角網格覆蓋驗證未通過，請改用二次曲面或降低精細度。')
    # Sample RGB at shared grid vertices, interpolating adjacent pixel centers.
    def vertex(p):
        x,y=p;xs=[max(0,min(aw-1,x-1)),max(0,min(aw-1,x))];ys=[max(0,min(ah-1,y-1)),max(0,min(ah-1,y))]
        return np.floor(a[np.ix_(ys,xs)].astype(float).mean(axis=(0,1))+.5).astype(int).tolist()
    cs={p:vertex(p) for p in pts};regions=[]
    triangles=sorted(triangles,key=lambda r:(-cross(*r),r));cs=fit_colors(a,triangles,cs,cancelled)
    for ring in triangles:
        xy=[[round(x*w/aw,4),round(y*h/ah,4)] for x,y in ring];colors=[cs[p] for p in ring]
        regions.append({'color':hex_rgb(np.mean(colors,axis=0)),'rings':[xy],'area':round(cross(*xy)/2,6),'triangle':{'colors':colors}})
    if not work_ok(regions,w,h):raise ValueError('三角網格繪製工作量超限，請改用二次曲面或降低精細度。')
    audit(regions,w,h)
    return regions

def paint(canvas,region,scale=1):
    h,w=canvas.shape[:2];ring=region['rings'][0];l,t,r,b=box(ring,scale,w,h)
    if l>=r or t>=b:return
    c=np.asarray(region['triangle']['colors'],dtype=float);x=(np.arange(l,r)+.5)[None,:]/scale
    for top in range(t,b,64):
        end=min(b,top+64);y=(np.arange(top,end)+.5)[:,None]/scale
        u,v,z=weights(ring,x,y);mask=(u>=-1e-9)&(v>=-1e-9)&(z>=-1e-9)
        rgb=np.floor(np.clip(u[...,None]*c[0]+v[...,None]*c[1]+z[...,None]*c[2],0,255)+.5).astype(np.uint8)
        canvas[top:end,l:r][mask]=rgb[mask]

def svg_cells(region):
    p=np.asarray(region['rings'][0]);c=np.asarray(region['triangle']['colors']);delta=np.max(np.ptp(c,axis=0));n=min(4,max(1,math.ceil(delta/32)))
    def point(i,j):return p[0]+(p[1]-p[0])*i/n+(p[2]-p[0])*j/n
    def col(ijk):
        i,j=np.mean(ijk,axis=0);return hex_rgb(c[0]+(c[1]-c[0])*i/n+(c[2]-c[0])*j/n)
    for i in range(n):
        for j in range(n-i):
            keys=[(i,j),(i+1,j),(i,j+1)];yield [point(*k).tolist() for k in keys],col(keys)
            if i+j<n-1:
                keys=[(i+1,j),(i+1,j+1),(i,j+1)];yield [point(*k).tolist() for k in keys],col(keys)
