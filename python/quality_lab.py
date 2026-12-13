"""Bounded, local full-reference comparison of the final PNG renderer."""
from __future__ import annotations
import base64, io, math
import cv2
import numpy as np
from PIL import Image
from engine import read_image, to_png

CAPS={'tablet':550,'student':850,'research':1200}

def metrics(ref, out):
    if ref.shape != out.shape or ref.ndim != 3 or ref.shape[2] != 3 or not ref.size:
        raise ValueError('比較圖片尺寸不一致。')
    delta=ref.astype(np.float32)-out.astype(np.float32)
    mae=float(np.mean(np.abs(delta),dtype=np.float64)); mse=float(np.mean(delta*delta,dtype=np.float64))
    error=np.mean(np.abs(delta),axis=2)
    # Standard local luminance SSIM (BT.601 RGB coefficients; Gaussian valid window).
    a=cv2.cvtColor(ref.astype(np.float32),cv2.COLOR_RGB2GRAY).astype(np.float64)
    b=cv2.cvtColor(out.astype(np.float32),cv2.COLOR_RGB2GRAY).astype(np.float64)
    c1=(.01*255)**2; c2=(.03*255)**2
    n=min(11,*a.shape); n-=1-n%2
    if n>=3:
        def avg(x): return cv2.GaussianBlur(x,(n,n),1.5,borderType=cv2.BORDER_REFLECT_101)
        ma,mb=avg(a),avg(b)
        va=np.maximum(0,avg(a*a)-ma*ma); vb=np.maximum(0,avg(b*b)-mb*mb); cov=avg(a*b)-ma*mb
        k=n//2
        s=((2*ma*mb+c1)*(2*cov+c2))/((ma*ma+mb*mb+c1)*(va+vb+c2))
        ssim=float(np.mean(s[k:-k,k:-k])); method=f'Gaussian {n}×{n}, sigma 1.5, valid'
    else:
        ma,mb=a.mean(),b.mean(); va,vb=a.var(),b.var(); cov=np.mean((a-ma)*(b-mb))
        ssim=float((2*ma*mb+c1)*(2*cov+c2)/((ma*ma+mb*mb+c1)*(va+vb+c2))); method='global (small image)'
    return {'mae':mae,'mse':mse,'rmse':math.sqrt(mse),'psnr_db':None if mse==0 else 10*math.log10(255**2/mse), 'psnr_infinite':mse==0,'ssim':max(-1.,min(1.,ssim)),'ssim_method':method,'mean_pixel_error_p95':float(np.percentile(error,95)), 'pixel_error_gt_25':float(np.mean(error>25))},error

def png64(rgb):
    b=io.BytesIO(); Image.fromarray(rgb).save(b,format='PNG'); return base64.b64encode(b.getvalue()).decode('ascii')

def heatmap(error):
    # Fixed 0–255 scale; never renormalize per picture. RGB palette blue→cyan→yellow→red.
    stops=np.array([0,64,128,192,255]); palette=np.array([[20,30,75],[35,105,210],[35,205,205],[250,215,70],[225,45,40]])
    return np.stack([np.rint(np.interp(error,stops,palette[:,i])).astype(np.uint8) for i in range(3)],axis=-1)

def compare(raw, p, source_size, profile, view, progress=None):
    if profile not in CAPS or view not in ('pure','color','line'):raise ValueError('品質分析選項無效。')
    if view!='line' and not p['fills']:raise ValueError('此專案沒有彩色區域，請選純線稿。')
    if progress:progress(10,'讀取同一張原圖')
    ref=read_image(raw,source_size)
    w,h=p['width'],p['height']
    if ref.shape[:2]!=(h,w):raise ValueError('原圖分析尺寸與專案不同，請重新生成。')
    if progress:progress(30,'以最終 PNG 引擎重新繪製')
    out=np.asarray(Image.open(io.BytesIO(to_png(p,view!='line',1,view!='pure'))).convert('RGB'))
    factor=min(1,CAPS[profile]/max(w,h)); cw,ch=max(1,round(w*factor)),max(1,round(h*factor))
    if (cw,ch)!=(w,h):
        ref=cv2.resize(ref,(cw,ch),interpolation=cv2.INTER_AREA);out=cv2.resize(out,(cw,ch),interpolation=cv2.INTER_AREA)
    if progress:progress(70,'計算色彩誤差與結構相似度')
    values,error=metrics(ref,out)
    st=p['stats']; info={'curves':len(p['strokes']),'regions':len(p['fills']),'palette':len(p['palette']),'surfaces':sum('surface' in f for f in p['fills']),'triangles':sum('triangle' in f for f in p['fills']),'hybrid_patches':sum('patch' in f.get('triangle',{}) for f in p['fills'])//2,'brushes':sum('brush' in f for f in p['fills']),'source_style':st.get('source_style','unknown'),'color_mode':st.get('color_mode','unknown')}
    if progress:progress(90,'建立本機比較圖與固定尺度熱圖')
    return {'analysis_size':[w,h],'comparison_size':[cw,ch],'view':view,'metrics':values,'complexity':info,'images':{'original':png64(ref),'reconstruction':png64(out),'heatmap':png64(heatmap(error))}}
