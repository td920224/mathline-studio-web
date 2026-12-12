"""Compare models on one arc-length sampled source contour, not rendered geometry."""
import numpy as np
from engine import read_image, extract_contours, _segments_for_contour, apply_style

def compare_points(points):
    p=np.asarray(points,dtype=float)
    if p.ndim!=2 or p.shape[1]!=2 or not 5<=len(p)<=128 or not np.isfinite(p).all():
        raise ValueError('模型比較需要 5–128 個有限二維座標。')
    t=np.linspace(0,1,len(p)); models=[]
    def add(kind, formula, pred, parameters):
        err=np.linalg.norm(p-pred,axis=1)
        models.append(dict(kind=kind,formula=formula,parameters=parameters,rms=float(np.sqrt(np.mean(err**2))),max_error=float(err.max()),points=pred.round(6).tolist(),residuals=err.round(6).tolist()))
    def poly(v,deg): return np.polynomial.polynomial.polyfit(t,v,deg)
    def fmt(c):return ' + '.join(f'({v:.10g})'+(f't^{i}' if i else '') for i,v in enumerate(c))
    cx,cy=poly(p[:,0],1),poly(p[:,1],1)
    add('line',f'x(t) = {fmt(cx)}; y(t) = {fmt(cy)}',np.column_stack([np.polynomial.polynomial.polyval(t,cx),np.polynomial.polynomial.polyval(t,cy)]),4)
    centered=p-p.mean(axis=0)
    if np.linalg.matrix_rank(centered)>=2:
        mat=np.column_stack([2*centered,np.ones(len(p))]); values,*_=np.linalg.lstsq(mat,(centered**2).sum(axis=1),rcond=None)
        center=values[:2]+p.mean(axis=0); radius=np.sqrt(max(0,values[2]+np.sum(values[:2]**2)))
        if .1<radius<1e6:
            angles=np.unwrap(np.arctan2(p[:,1]-center[1],p[:,0]-center[0])); ac=poly(angles,1); theta=np.polynomial.polynomial.polyval(t,ac)
            add('arc',f'x = {center[0]:.10g} + {radius:.10g} cos(θ); y = {center[1]:.10g} + {radius:.10g} sin(θ); θ(t) = {fmt(ac)}',center+radius*np.column_stack([np.cos(theta),np.sin(theta)]),5)
    axis=int(np.argmax(np.ptp(p,axis=0))); u=p[:,axis]; v=p[:,1-axis]; pivot=float(u.mean()); scale=float(np.ptp(u)); names=['x','y']
    for deg in (2,3):
        if scale>1e-8 and len(np.unique(u))>=deg+1:
            coef=np.polynomial.polynomial.polyfit((u-pivot)/scale,v,deg); pred=p.copy();pred[:,1-axis]=np.polynomial.polynomial.polyval((u-pivot)/scale,coef)
            add('poly'+str(deg),f'{names[1-axis]} = '+fmt(coef).replace('t','z')+f'; z = ({names[axis]} − ({pivot:.10g})) / {scale:.10g}',pred,deg+1)
    cx,cy=poly(p[:,0],3),poly(p[:,1],3)
    add('param3',f'x(t) = {fmt(cx)}; y(t) = {fmt(cy)}',np.column_stack([np.polynomial.polynomial.polyval(t,cx),np.polynomial.polynomial.polyval(t,cy)]),8)
    return {'source':p.round(6).tolist(),'models':models,'sample_count':len(p),'metric':'in-sample paired 2D RMS (px)'}

def analyze_contour(raw,cfg,index,segment):
    rgb=read_image(raw,cfg.max_side); rgb,_=apply_style(rgb,cfg); contours,total=extract_contours(rgb,cfg)
    if not contours: raise ValueError('找不到可比較的輪廓。')
    # Order by perimeter; deterministic ties use the original contour order.
    contours.sort(key=lambda c:float(np.linalg.norm(np.diff(np.vstack([c,c[0]]),axis=0),axis=1).sum()),reverse=True)
    if not 1<=index<=len(contours): raise ValueError(f'輪廓編號須介於 1–{len(contours)}。')
    samples=list(_segments_for_contour(contours[index-1],10,33))
    if not 1<=segment<=len(samples): raise ValueError(f'此輪廓有 {len(samples)} 個有效片段，請調整片段編號。')
    result=compare_points(samples[segment-1]);result.update(contour=index,segment=segment,contour_count=len(contours),segment_count=len(samples),width=int(rgb.shape[1]),height=int(rgb.shape[0]))
    return result
