"""Bounded deterministic vector brush layer, sampled quadratic Bezier ribbons."""
import math
import cv2
import numpy as np

def brush_regions(rgb, budget, strength=65, density=75, length=45, swirl=60, preserve=85, cancelled=None, finish="classic"):
    if budget<=0 or not strength or not density:return []
    h,w=rgb.shape[:2]
    if min(h,w)<4:return []
    scale=min(1.,1000/max(h,w)); aw=max(4,round(w*scale));ah=max(4,round(h*scale))
    a=cv2.resize(rgb,(aw,ah),interpolation=cv2.INTER_AREA)
    gray=cv2.cvtColor(a,cv2.COLOR_RGB2GRAY).astype(np.float32)/255
    gx=cv2.Sobel(gray,cv2.CV_32F,1,0);gy=cv2.Sobel(gray,cv2.CV_32F,0,1)
    xx=cv2.GaussianBlur(gx*gx,(0,0),2);yy=cv2.GaussianBlur(gy*gy,(0,0),2);xy=cv2.GaussianBlur(gx*gy,(0,0),2)
    theta=.5*np.arctan2(2*xy,xx-yy)+math.pi/2
    coherence=np.sqrt((xx-yy)**2+4*xy*xy)/(xx+yy+1e-6);energy=np.sqrt(xx+yy)
    rng=np.random.default_rng(701); result=[]; count=min(budget,max(1,round(budget*density/100)))
    t=np.linspace(0,1,9)[:,None]; taper=(.2+.8*np.sin(np.pi*t[:,0])**.65)[:,None]
    layers=[(count//3,1.45),(count-count//3,.82)] if finish=="classic" else [(count//4,1.65),(count//2,1.02),(count-count//4-count//2,.58)]
    for n,factor in layers:
        if not n:continue
        nx=max(1,round(math.sqrt(n*aw/ah)));ny=max(1,math.ceil(n/nx));sx=aw/nx;sy=ah/ny;spacing=math.sqrt(sx*sy)
        for i in range(n):
            if i%128==0 and cancelled and cancelled():raise InterruptedError('運算已取消')
            cx=min(aw-1,(i%nx+rng.uniform(.15,.85))*sx);cy=min(ah-1,(i//nx+rng.uniform(.15,.85))*sy);ix,iy=int(cx),int(cy)
            local=float(theta[iy,ix]);vortex=math.atan2((cy-ah*.32)/ah,(cx-aw*.68)/aw)+math.pi/2
            weight=swirl/100*(1-float(coherence[iy,ix])*.85)*(1-min(1.,float(energy[iy,ix]))*preserve/100)
            angle=.5*math.atan2((1-weight)*math.sin(2*local)+weight*math.sin(2*vortex),(1-weight)*math.cos(2*local)+weight*math.cos(2*vortex))+rng.uniform(-.16,.16)
            d=np.array([math.cos(angle),math.sin(angle)]);normal=np.array([-d[1],d[0]]);center=np.array([cx,cy])
            half=spacing*factor*(.43+.85*length/100)*(1-.65*preserve/100*min(1.,float(energy[iy,ix])))
            width=max(.65,spacing*factor*.28)*(.55+.45*strength/100);bend=half*(.10+.55*swirl/100)*rng.choice([-1.,1.])
            control=np.clip(np.array([center-d*half,center+normal*bend,center+d*half]),[0,0],[aw-1,ah-1])
            pts=(1-t)**2*control[0]+2*(1-t)*t*control[1]+t*t*control[2]
            deriv=2*((1-t)*(control[1]-control[0])+t*(control[2]-control[1]));norm=np.linalg.norm(deriv,axis=1)
            if np.min(norm)<1e-5:continue
            normals=np.column_stack([-deriv[:,1],deriv[:,0]])/norm[:,None]
            samples=a[np.clip(np.rint(pts[:,1]).astype(int),0,ah-1),np.clip(np.rint(pts[:,0]).astype(int),0,aw-1)].astype(float);c=a[iy,ix].astype(float)
            if np.max(np.linalg.norm(samples-c,axis=1))>105-65*preserve/100:continue
            ring=np.clip(np.vstack([pts+normals*width*taper,(pts-normals*width*taper)[::-1]]),[0,0],[aw,ah])*[w/aw,h/ah]
            area=abs(float(cv2.contourArea(ring.astype(np.float32))))
            if area<.05:continue
            c=np.clip(c+rng.uniform(-24,24)*strength/100,0,255).round().astype(int)
            f={'color':'#%02x%02x%02x'%tuple(c),'rings':[ring.round(3).tolist()],'area':round(area,3),'brush':{'control':(control*[w/aw,h/ah]).round(3).tolist()}}
            if finish=='layered':
                # Tinted cross-section: light bristle edge and dark paint ridge, not a raster texture.
                centerline=pts[len(pts)//2];nrm=normals[len(pts)//2];scale_xy=np.array([w/aw,h/ah]);p0=(centerline-nrm*width)*scale_xy;p1=(centerline+nrm*width)*scale_xy
                light=np.clip(c+np.array([27,22,10])*strength/100,0,255).round().astype(int);dark=np.clip(c-np.array([23,20,13])*strength/100,0,255).round().astype(int)
                f['gradient']={'start':p0.round(4).tolist(),'end':p1.round(4).tolist(),'colors':['#%02x%02x%02x'%tuple(dark),'#%02x%02x%02x'%tuple(light)]}
            result.append(f)
    return result
