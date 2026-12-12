"""Local rank-one affine RGB model, rendered as a two-stop linear gradient.
Only geometry and fitted coefficients (endpoint colors) survive export.
"""
import numpy as np

def fit_gradient(image, x, y, X, Y, sx=1., sy=1.):
    # Sample at most 8x8 points, bounded even on a very large root.
    xs=np.unique(np.linspace(x,X-1,min(8,X-x)).round().astype(int))
    ys=np.unique(np.linspace(y,Y-1,min(8,Y-y)).round().astype(int))
    if len(xs)*len(ys)<4 or X-x<3 or Y-y<3:return None
    xx,yy=np.meshgrid((xs+.5-x)*sx,(ys+.5-y)*sy)
    xy=np.column_stack([xx.ravel(),yy.ravel()]); c=image[np.ix_(ys,xs)].reshape(-1,3).astype(float)
    center=xy.mean(axis=0); z=xy-center; m=c.mean(axis=0)
    # Fit RGB slopes in image coordinates, then choose the dominant spatial direction.
    slopes=np.linalg.lstsq(z,c-m,rcond=None)[0]
    u,_,_=np.linalg.svd(slopes,full_matrices=False); d=u[:,0]
    v=z@d; denom=float(v@v)
    if denom<1e-8:return None
    slope=(v@(c-m))/denom
    corners=np.array([[0,0],[(X-x)*sx,0],[0,(Y-y)*sy],[(X-x)*sx,(Y-y)*sy]])
    proj=(corners-center)@d; lo,hi=float(proj.min()),float(proj.max())
    c0=np.clip(np.rint(m+slope*lo),0,255);c1=np.clip(np.rint(m+slope*hi),0,255)
    if np.linalg.norm(c1-c0)<5:return None
    t=np.clip((v-lo)/(hi-lo),0,1); pred=c0+t[:,None]*(c1-c0)
    # Reject weak or poor gradients, especially across sharp edges.
    flat=float(np.mean((c-m)**2)); err=float(np.mean((c-pred)**2))
    if flat<1 or err>flat*.80:return None
    p0=center+d*lo+[x*sx,y*sy];p1=center+d*hi+[x*sx,y*sy]
    def hexcolor(a):return '#%02x%02x%02x'%tuple(a.astype(int))
    return {'start':p0.round(4).tolist(),'end':p1.round(4).tolist(),'colors':[hexcolor(c0),hexcolor(c1)]}
