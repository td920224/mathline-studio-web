"""Boundary-first flat-map segmentation. No semantic region recognition.
White exterior is separate from the four region colors. Thin white separators
are assigned to their nearest region after connected components are found.
"""
import heapq
import cv2
import numpy as np
from four_color import regions_and_graph, four_color_graph, validate_coloring, MAP_MAX_SIDE
from map_topology import vectorize, audit_geometry, MAX_MAP_FILLS

PALETTE=['#e8b43a','#527fbd','#87b76d','#b579ad','#ffffff']

def segment(rgb):
    h,w=rgb.shape[:2];scale=min(1,MAP_MAX_SIDE/max(w,h));mw,mh=max(1,round(w*scale)),max(1,round(h*scale))
    work=cv2.resize(rgb,(mw,mh),interpolation=cv2.INTER_AREA) if scale<1 else rgb
    white=np.all(work>=247,axis=2)
    # Opening removes narrow white dividers but retains wide exterior white.
    opened=cv2.morphologyEx(white.astype(np.uint8),cv2.MORPH_OPEN,np.ones((3,3),np.uint8))
    n,cc=cv2.connectedComponents(opened,connectivity=4)
    exterior_ids=np.unique(np.concatenate((cc[0],cc[-1],cc[:,0],cc[:,-1])))
    exterior=np.isin(cc,exterior_ids[exterior_ids>0])
    if not exterior.any():raise ValueError('邊界優先模式需要接觸圖框的近白色背景；其他圖片請選傳統四色。')
    fg=work[~white];
    if not len(fg):return np.zeros((mh,mw),np.int32), {0:set()}, {0}
    # Find common solid colors before any 4-color assignment. Suppress rare
    # anti-alias colors; this mode targets flat drawings, not photographs.
    codes=(fg[:,0].astype(np.uint32)<<16)|(fg[:,1].astype(np.uint32)<<8)|fg[:,2]
    vals,counts=np.unique(codes,return_counts=True);chosen=[]
    for i in np.argsort(-counts,kind='stable'):
        if counts[i]<max(2,len(fg)*.0008):break
        c=np.array([(int(vals[i])>>16)&255,(int(vals[i])>>8)&255,int(vals[i])&255],np.int16)
        if all(np.linalg.norm(c-p)>22 for p in chosen):chosen.append(c)
        if len(chosen)>=32:break
    if not chosen:raise ValueError('無法辨識平面圖的主要實色；請改用傳統四色。')
    best=np.full((mh,mw),1e9,np.float32); cat=np.zeros((mh,mw),np.uint8);f=work.astype(np.float32)
    for i,c in enumerate(chosen,1):
        d=np.sum((f-c)**2,axis=2);mask=d<best;best[mask]=d[mask];cat[mask]=i
    # White lines and uncertain anti-alias pixels act as separators. Each solid
    # component receives its own ID even if its source color is identical.
    seed=np.full((mh,mw),-1,np.int32);seed[exterior]=0;next_id=1
    for i in range(1,len(chosen)+1):
        mask=((cat==i)&(~white)&(~exterior)&(best<=18**2)).astype(np.uint8)
        n,c,stats,_=cv2.connectedComponentsWithStats(mask,connectivity=4)
        ids=np.flatnonzero(stats[:,cv2.CC_STAT_AREA]>=2);ids=ids[ids!=0]
        # Tiny anti-alias speckles are uncertain, not independent regions.
        if next_id+len(ids)>512 or (next_id+len(ids))*mw*mh>150_000_000:
            raise ValueError('平面地圖辨識工作量超限，請降低分析尺寸或改用傳統四色。')
        lut=np.full(n,-1,np.int32);lut[ids]=np.arange(next_id,next_id+len(ids),dtype=np.int32)
        mapped=lut[c];seed[mapped>=0]=mapped[mapped>=0];next_id+=len(ids)
    if next_id==1:raise ValueError('沒有辨識到實色區域。')
    _,nearest=cv2.distanceTransformWithLabels((seed<0).astype(np.uint8),cv2.DIST_L2,5,labelType=cv2.DIST_LABEL_PIXEL)
    lut=np.full(int(nearest.max())+1,-1,np.int32);lut[nearest[seed>=0]]=seed[seed>=0]
    assigned=lut[nearest]
    if np.any(assigned<0):raise RuntimeError('地圖分割未覆蓋。')
    # Split any disconnected pieces created by nearest assignment. Background
    # components must actually touch the frame, not enclosed white holes.
    regions=np.full_like(assigned,-1); bg=set();counter=0
    for i in range(next_id):
        n,c=cv2.connectedComponents((assigned==i).astype(np.uint8),connectivity=4)
        border=set(np.concatenate((c[0],c[-1],c[:,0],c[:,-1])).tolist())
        count=n-1
        if counter+count>MAX_MAP_FILLS:raise ValueError('地圖區域過多，請降低解析度。')
        mask=c>0;regions[mask]=c[mask]+counter-1
        if i==0:bg.update(counter+k-1 for k in border if k>0)
        counter+=count
    from map_topology import graph_edges
    graph={i:set() for i in range(counter)}
    for u,v,_ in graph_edges(regions):graph[u].add(v);graph[v].add(u)
    return regions,graph,bg

def color_regions(graph,bg):
    g={i:set(v for v in ns if v not in bg) for i,ns in graph.items() if i not in bg}
    # Heap DSATUR, deterministic; bounded exact fallback for small maps.
    colors={}; sat={i:set() for i in g}; heap=[(0,-len(ns),i) for i,ns in g.items()];heapq.heapify(heap)
    while heap:
        s,d,i=heapq.heappop(heap)
        if i in colors or -s!=len(sat[i]):continue
        available=set(range(4))-sat[i]
        if not available:
            colors=four_color_graph(g);break
        c=min(available);colors[i]=c
        for j in g[i]:
            if j not in colors and c not in sat[j]:sat[j].add(c);heapq.heappush(heap,(-len(sat[j]),-len(g[j]),j))
    if validate_coloring(g,colors):raise ValueError('四色配置未通過驗證。')
    colors.update({i:4 for i in bg});return colors

def generate(rgb,progress=None,cancelled=None):
    if progress:progress(72,'先辨識實色區域與白色分隔線')
    regions,graph,bg=segment(rgb)
    if cancelled and cancelled():
        from engine import ProcessingCancelled
        raise ProcessingCancelled()
    coloring=color_regions(graph,bg);h,w=rgb.shape[:2];mh,mw=regions.shape
    fills=vectorize(regions,coloring,PALETTE,w,h,cancelled)
    _,audit=audit_geometry(fills,PALETTE,w,h,[mw,mh],expected=regions)
    return fills,list(PALETTE),dict(audit,color_mode='four_color_map',map_white_background_reserved=True,map_note='Boundary-first flat-map segmentation; white exterior separate; not administrative recognition')
