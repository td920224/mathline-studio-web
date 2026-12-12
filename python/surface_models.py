"""Bounded quadratic RGB fields on axis-aligned rectangles, in normalized coordinates.
Canvas and PNG evaluate the coefficients at pixel centers. SVG uses vector strips.
No input raster is stored. Selection uses disjoint checkerboard sample sets.
"""
from functools import lru_cache
import math
import numpy as np

MAX_SURFACES=4096
MAX_COEFF=1024.

def basis(u,v):
    return np.stack(np.broadcast_arrays(np.ones_like(u+v),u,v,u*u,u*v,v*v),axis=-1)

def eval_rgb(coeff,u,v):
    return np.clip(basis(np.asarray(u),np.asarray(v))@np.asarray(coeff).T,0,255)

def hex_rgb(c):
    return '#%02x%02x%02x'%tuple(np.floor(np.clip(c,0,255)+.5).astype(int))

@lru_cache(maxsize=256)
def sampling(w,h):
    xs=np.unique(np.linspace(0,w-1,min(9,w)).round().astype(int));ys=np.unique(np.linspace(0,h-1,min(9,h)).round().astype(int))
    u,v=np.meshgrid(2*(xs+.5)/w-1,2*(ys+.5)/h-1)
    a=basis(u,v).reshape(-1,6)
    i,j=np.indices(u.shape);train=((i+j)%2==0).ravel();test=~train
    if np.linalg.matrix_rank(a[train])<6:return None
    return xs,ys,a,train,test,np.linalg.pinv(a[train]),np.linalg.pinv(a)

def fit_surface(image,x,y,X,Y,gradient=None,sx=1.,sy=1.,flat_color=None):
    w,h=X-x,Y-y
    if min(w,h)<3 or w*h<16:return None
    spec=sampling(w,h)
    if spec is None:return None
    xs,ys,a,train,test,pinv,all_pinv=spec
    c=image[np.ix_(y+ys,x+xs)].reshape(-1,3).astype(float)
    coeff=(pinv@c[train]).T
    if np.max(np.abs(coeff))>MAX_COEFF:return None
    pred=np.clip(a[test]@coeff.T,0,255)
    flat=c[train].mean(axis=0) if flat_color is None else np.array([int(flat_color[i:i+2],16) for i in (1,3,5)])
    baseline=float(np.mean((c[test]-flat)**2))
    if gradient:
        gx,gy=np.meshgrid((x+xs+.5)*sx,(y+ys+.5)*sy)
        p=np.column_stack([gx.ravel(),gy.ravel()])[test];start=np.asarray(gradient['start']);d=np.asarray(gradient['end'])-start
        t=np.clip((p-start)@d/max(float(d@d),1e-12),0,1)
        cs=np.array([[int(k[i:i+2],16) for i in (1,3,5)] for k in gradient['colors']]);g=cs[0]+t[:,None]*(cs[1]-cs[0]);baseline=min(baseline,float(np.mean((c[test]-g)**2)))
    error=float(np.mean((c[test]-pred)**2))
    # Require improvement over both existing renderable alternatives. Do not spend a model on nearly constant fields.
    if baseline<1 or error>baseline*.80 or baseline-error<.75:return None
    coeff=(all_pinv@c).T
    if np.max(np.abs(coeff))>MAX_COEFF:return None
    coeff=np.round(coeff,5)
    return {'coeff':coeff.tolist()}

def bounds(region):
    ring=region['rings'][0]
    return ring[0][0],ring[0][1],ring[2][0],ring[2][1]

def pixel_bounds(region,scale,w,h):
    l,t,r,b=bounds(region)
    return max(0,math.ceil(l*scale-.5)),max(0,math.ceil(t*scale-.5)),min(w,math.ceil(r*scale-.5)),min(h,math.ceil(b*scale-.5))

def paint_surface(canvas,region,scale):
    h,w=canvas.shape[:2];l,t,r,b=bounds(region);L,T,R,B=pixel_bounds(region,scale,w,h)
    if L>=R or T>=B:return
    coeff=np.asarray(region['surface']['coeff'],dtype=np.float64)
    u=2*((np.arange(L,R,dtype=float)+.5)/scale-l)/(r-l)-1
    # Rows are bounded, avoiding large temporary arrays for large PNG exports.
    for start in range(T,B,64):
        end=min(B,start+64);v=2*((np.arange(start,end,dtype=float)+.5)/scale-t)/(b-t)-1
        c=eval_rgb(coeff,u[None,:],v[:,None]);canvas[start:end,L:R]=np.floor(c+.5).astype(np.uint8)

def svg_strips(region):
    l,t,r,b=bounds(region);coeff=np.asarray(region['surface']['coeff']);ny=min(8,max(1,math.ceil(b-t)));nx=min(8,max(2,math.ceil(r-l)))
    for j in range(ny):
        y0=t+(b-t)*j/ny;y1=t+(b-t)*(j+1)/ny;v=2*(j+.5)/ny-1
        stops=[hex_rgb(eval_rgb(coeff,2*i/nx-1,v)) for i in range(nx+1)]
        yield l,y0,r,y1,stops
