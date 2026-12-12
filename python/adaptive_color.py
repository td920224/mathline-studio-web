"""Bounded, deterministic rectangular vector partition; no raster embedded.
Priority is within-region RGB squared error. Palette
matching uses the nearest existing quantized color, preserving the color cap.
"""
import heapq
import numpy as np
import cv2

def partition(rgb, palette, budget, cancelled=None, gradient=False, surface=False):
    h,w=rgb.shape[:2]
    colors=np.array([[int(c[i:i+2],16) for i in (1,3,5)] for c in palette], dtype=np.float64)
    if not len(colors): raise ValueError('空色盤')
    # Bounded analysis grid, with exact shared edges in the original canvas.
    cap=1440
    a=rgb if max(h,w)<=cap else cv2.resize(rgb,(max(1,round(w*cap/max(h,w))),max(1,round(h*cap/max(h,w)))),interpolation=cv2.INTER_AREA)
    ah,aw=a.shape[:2]
    sums=[cv2.integral(a[:,:,c],sdepth=cv2.CV_64F) for c in range(3)]
    energy=cv2.integral(np.sum(a.astype(np.float64)**2,axis=2),sdepth=cv2.CV_64F)
    def node(x,y,X,Y):
        n=(X-x)*(Y-y)
        mean=np.array([(s[Y,X]-s[y,X]-s[Y,x]+s[y,x])/n for s in sums])
        variance=max(0.0, float(energy[Y,X]-energy[y,X]-energy[Y,x]+energy[y,x]-n*np.dot(mean,mean)))
        return (x,y,X,Y,n,mean,variance)
    def children(p):
        x,y,X,Y,_,_,variance=p
        if variance<1e-6:return []
        if X-x<=1 and Y-y<=1:return []
        xs=[x,(x+X)//2,X] if X-x>1 else [x,X]
        ys=[y,(y+Y)//2,Y] if Y-y>1 else [y,Y]
        return [node(l,t,r,b) for t,b in zip(ys,ys[1:]) for l,r in zip(xs,xs[1:])]
    heap=[]; leaves={}; serial=0
    smooth={};checked_pixels=0
    def exact_smooth(p):
        # Reserve models for smooth fields, but check all analysis pixels before stopping subdivision.
        nonlocal checked_pixels
        if not surface:return False
        x,y,X,Y,n,_,variance=p
        if n<256 or min(X-x,Y-y)<8 or checked_pixels+n>3*aw*ah or len(smooth)>=512 or variance<1:return False
        from surface_models import fit_surface, eval_rgb, sampling
        model=fit_surface(a,x,y,X,Y)
        if not model:return False
        xs,ys,A,_,_,_,_=sampling(X-x,Y-y)
        cc=np.asarray(model['coeff']);actual=a[np.ix_(y+ys,x+xs)].reshape(-1,3).astype(float)
        if np.max(np.abs(np.clip(A@cc.T,0,255)-actual))>3:return False
        checked_pixels+=n
        u=2*(np.arange(X-x)+.5)/(X-x)-1
        for start in range(y,Y,64):
            if cancelled and cancelled():raise InterruptedError('運算已取消')
            end=min(Y,start+64);v=2*(np.arange(start,end)+.5-y)/(Y-y)-1
            if np.max(np.abs(eval_rgb(cc,u[None,:],v[:,None])-a[start:end,x:X]))>3:return False
        smooth[(x,y,X,Y)]=model;return True
    def insert(p):
        nonlocal serial
        serial+=1; key=serial; leaves[key]=p
        ch=[] if exact_smooth(p) else children(p)
        if ch:
            gain=p[6]
            # A zero immediate gain need not imply uniform pixels: permit further subdivision.
            heapq.heappush(heap,(-gain,key,ch))
    root=node(0,0,aw,ah); insert(root)
    while heap and len(leaves)<budget:
        if cancelled and cancelled(): raise InterruptedError('運算已取消')
        _,key,ch=heapq.heappop(heap)
        if len(leaves)+len(ch)-1>budget:continue
        del leaves[key]
        for q in ch:insert(q)
    # Root prevents hairline antialias seams; leaves cover every point by construction.
    surface_count=0;remaining_smooth=len(smooth)
    def region(p):
        nonlocal surface_count,remaining_smooth
        x,y,X,Y,n,mean,_=p; raw=(x,y,X,Y); x=x*w/aw;X=X*w/aw;y=y*h/ah;Y=Y*h/ah
        index=int(np.argmin(np.sum((colors-mean)**2,axis=1)))
        result={'color':palette[index],'rings':[[[round(x,4),round(y,4)],[round(X,4),round(y,4)],[round(X,4),round(Y,4)],[round(x,4),round(Y,4)]]],'area':round((X-x)*(Y-y),3)}
        if gradient or surface:
            from color_models import fit_gradient
            model=fit_gradient(a,*raw,w/aw,h/ah)
            if model:result['gradient']=model
            if surface:
                from surface_models import fit_surface, MAX_SURFACES
                if raw in smooth or surface_count+remaining_smooth<MAX_SURFACES:
                    field=smooth.get(raw)
                    if field is not None:remaining_smooth-=1
                    else:field=fit_surface(a,*raw,gradient=model,sx=w/aw,sy=h/ah,flat_color=result['color'])
                    if field:
                        result.pop('gradient',None);result['surface']=field;surface_count+=1
        return result
    if surface and len(leaves)==1:return [region(root)]
    return [region(root)]+[region(p) for p in sorted(leaves.values(),key=lambda p:(-p[4],p[1],p[0]))]
