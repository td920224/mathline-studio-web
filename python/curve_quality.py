"""Bounded contour subdivision and sampled bidirectional deviation guard."""
import heapq
import numpy as np

def _dist(points, polyline):
    p=np.asarray(points); a=np.asarray(polyline[:-1]); v=np.diff(polyline,axis=0)
    delta=p[:,None,:]-a[None,:,:]
    t=np.clip(np.sum(delta*v,axis=2)/np.maximum(np.sum(v*v,axis=1),1e-12),0,1)
    return np.sqrt(np.min(np.sum((delta-t[:,:,None]*v)**2,axis=2),axis=1))

def deviation(source, rendered):
    """Sampled Hausdorff-like maximum, and source-to-render RMS in px."""
    rendered=np.asarray(rendered,dtype=float)
    # Sample between render vertices to catch spurious excursions between points.
    mids=(rendered[1:]+rendered[:-1])*.5
    d=_dist(source,rendered); r=_dist(np.vstack([rendered,mids]),source)
    return float(max(d.max(),r.max())),float(np.sqrt(np.mean(d*d)))

def segments(pts,n,samples=33):
    coords=np.vstack([pts,pts[0]])
    delta=np.linalg.norm(np.diff(coords,axis=0),axis=1); cumulative=np.r_[0.,np.cumsum(delta)]
    length=float(cumulative[-1]);
    if length<1 or n<1:return
    def sample(a,b,k):
        d=np.linspace(a,b,k);return np.column_stack([np.interp(d,cumulative,coords[:,i]) for i in range(2)])
    # Long / under-budget sections split first by chord error; very small sections
    # use arc length sampling to avoid unnecessary subdivision overhead.
    if length/n<5:
        cuts=np.linspace(0,length,n+1)
    else:
        heap=[]; serial=0
        def insert(a,b):
            nonlocal serial
            q=sample(a,b,17); err=_dist(q,q[[0,-1]])
            j=int(np.argmax(err)); split=a+(b-a)*np.clip(j/16,.2,.8)
            if err[j]<.2:split=(a+b)/2
            serial+=1;heapq.heappush(heap,(-float(err[j])-.02*(b-a),serial,a,b,split))
        insert(0,length)
        while len(heap)<n:
            _,_,a,b,s=heapq.heappop(heap);insert(a,s);insert(s,b)
        cuts=sorted([a for _,_,a,_,_ in heap]+[length])
    for a,b in zip(cuts,cuts[1:]):
        q=sample(a,b,max(samples,min(129,int(np.ceil(b-a))+1)))
        if np.ptp(q,axis=0).max()>=.1:yield q

def appearance(rgb,source,width):
    """Sample median source RGB; estimate local stripe width conservatively.
    This estimates a raster edge, not a guaranteed semantic centerline.
    """
    q=source[np.linspace(0,len(source)-1,min(9,len(source))).round().astype(int)]
    h,w=rgb.shape[:2]
    def pixels(p):
        x=np.clip(np.rint(p[:,0]).astype(int),0,w-1);y=np.clip(np.rint(p[:,1]).astype(int),0,h-1);return rgb[y,x].astype(float)
    c=pixels(q); med=np.rint(np.median(c,axis=0)).astype(int)
    direction=np.gradient(q,axis=0); normal=np.column_stack([-direction[:,1],direction[:,0]])
    normal/=np.maximum(np.linalg.norm(normal,axis=1)[:,None],1e-8)
    # Similar pixels on either side indicate a wider band, capped by user setting.
    a=pixels(q+normal);b=pixels(q-normal)
    similar=(np.linalg.norm(a-c,axis=1)<20).astype(float)+(np.linalg.norm(b-c,axis=1)<20)
    estimate=float(np.clip(width*(.65+.35*np.median(similar)),.1,5))
    return '#%02x%02x%02x'%tuple(med),round(estimate,3)

def allocate_guarded(contours,budget,min_segment=2.5):
    """Prioritize fewer complete contours before spending budget on refinement.
    Closed loops generally require several pieces; assigning one to each noisy
    contour wastes the budget when guarded fitting rejects the whole loop.
    """
    if not contours:return []
    lengths=np.asarray([np.linalg.norm(np.diff(np.vstack([p,p[0]]),axis=0),axis=1).sum() for p in contours])
    caps=np.maximum(1,np.ceil(lengths/min_segment).astype(int))
    # At least four pieces for a nontrivial loop; reserve extra space for the
    # longer contours. Very small contours may need fewer pieces.
    initial=np.minimum(caps,np.maximum(2,np.minimum(12,np.ceil(lengths/12).astype(int))))
    initial=np.minimum(caps,np.maximum(initial,np.minimum(caps,4)))
    order=np.argsort(-lengths,kind='stable');counts=np.zeros(len(contours),dtype=int)
    used=0
    # Spend about 65% on initial coverage; reserve the rest for refinement.
    reserve=max(1,int(budget*.65))
    for i in order:
        cost=int(initial[i]);
        if used+cost>reserve:
            if used:break
            cost=min(cost,budget)
        counts[i]=cost;used+=cost
        if used>=budget:break
    remaining=budget-used
    while remaining>0:
        eligible=np.flatnonzero((counts>0)&(counts<caps))
        if not len(eligible):
            # No more useful detail in selected contours, add others.
            for i in order:
                if counts[i]==0 and initial[i]<=remaining:
                    counts[i]=initial[i];remaining-=int(initial[i])
            eligible=np.flatnonzero((counts>0)&(counts<caps))
            if not len(eligible) or remaining<=0:break
        weights=lengths[eligible];desired=remaining*weights/max(1e-9,float(weights.sum()))
        extra=np.minimum(caps[eligible]-counts[eligible],np.floor(desired).astype(int))
        if not extra.sum():extra[np.argmax(desired)]=1
        counts[eligible]+=extra;remaining-=int(extra.sum())
    return counts.tolist()
