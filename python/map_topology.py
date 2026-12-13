"""Exact rectilinear vectorization of a segmented pixel-cell map.

Geometry is derived from category cells, not a copy of source RGB. Shared
edges use the same grid coordinates in both regions. No simplification that
moves boundaries. All rings use even-odd fill, including holes and pinches.
"""
from __future__ import annotations
import numpy as np

MAX_MAP_SIDE=840
MAX_MAP_FILLS=8500
MAX_MAP_VERTICES=3_000_000


def graph_edges(grid):
    n=int(grid.max())+1
    codes=[]
    for a,b in ((grid[:,:-1],grid[:,1:]),(grid[:-1,:],grid[1:,:])):
        mask=a!=b
        x,y=a[mask].astype(np.int64),b[mask].astype(np.int64)
        codes.append(np.minimum(x,y)*n+np.maximum(x,y))
    unique, counts=np.unique(np.concatenate(codes),return_counts=True)
    return [[int(k)//n,int(k)%n,int(c)] for k,c in zip(unique,counts)]


def vectorize(regions, coloring, palette, width, height, cancelled=None):
    mh,mw=regions.shape; stride=mw+1
    count=len(coloring)
    if count>MAX_MAP_FILLS:
        raise ValueError('四色區域超過 8,500；請降低分析尺寸或改用平滑色塊。未捨棄任何區域。')
    edges=[set() for _ in range(count)]
    padded=np.pad(regions,1,constant_values=-1)
    # Each cell boundary oriented with the region on the right, clockwise.
    for d,(neighbor,dx,dy) in enumerate(((padded[:-2,1:-1],0,0),(padded[1:-1,2:],1,0),(padded[2:,1:-1],1,1),(padded[1:-1,:-2],0,1))):
        ys,xs=np.nonzero(regions!=neighbor)
        for y,x,r in zip(ys.tolist(),xs.tolist(),regions[ys,xs].tolist()):
            edges[r].add(((y+dy)*stride+x+dx)*4+d)
    del padded
    delta=(1,stride,-1,-stride)
    areas=np.bincount(regions.ravel(),minlength=count)
    fills=[]; vertices=0
    for r,pending in enumerate(edges):
        if cancelled and cancelled():
            from engine import ProcessingCancelled
            raise ProcessingCancelled()
        rings=[]
        ordered=iter(sorted(pending))
        while pending:
            first=next(e for e in ordered if e in pending); edge=first; ring=[]
            while True:
                p,d=divmod(edge,4);pending.remove(edge);q=p+delta[d]
                # At a corner contact, prefer a right turn to separate cells.
                candidates=[q*4+nd for nd in ((d+1)%4,d,(d-1)%4,(d+2)%4)]
                nxt=next((e for e in candidates if e==first or e in pending),None)
                if nxt is None:raise RuntimeError('四色邊界無法閉合。')
                if nxt%4!=d:ring.append(q)
                if nxt==first:break
                edge=nxt
            if len(ring)<4:raise RuntimeError('四色輪廓退化。')
            vertices+=len(ring)
            if vertices>MAX_MAP_VERTICES or len(ring)>100000 or len(rings)>=8192:
                raise ValueError('四色邊界過於複雜，請降低分析尺寸。')
            rings.append([[round((p%stride)*width/mw,8),round((p//stride)*height/mh,8)] for p in ring])
        fills.append({'color':palette[coloring[r]],'rings':rings,'area':round(int(areas[r])*width*height/(mw*mh),6)})
    return fills


def geometry_grid(fills, width, height, resolution):
    """Independent scanline parity reconstruction; fail on holes/overlaps.

    Each ring is grid-aligned. Bound work by total edge length and output grid.
    This uses geometry only, including on project reload, not saved audit claims.
    """
    mw,mh=resolution
    if not (1<=mw<=min(width,MAX_MAP_SIDE) and 1<=mh<=min(height,MAX_MAP_SIDE) and 1<=len(fills)<=MAX_MAP_FILLS):
        raise ValueError('四色拓撲尺寸或區域數無效。')
    rows=[[] for _ in range(mh)]; work=0
    for i,f in enumerate(fills):
        if 'gradient' in f or 'brush' in f or 'surface' in f or 'triangle' in f:raise ValueError('四色拓撲不允許漸層或筆觸。')
        for ring in f['rings']:
            points=[]
            for x,y in ring:
                gx,gy=x*mw/width,y*mh/height
                a,b=round(gx),round(gy)
                if not(0<=a<=mw and 0<=b<=mh and abs(gx-a)<1e-5 and abs(gy-b)<1e-5):raise ValueError('四色共用邊界不在格點上。')
                points.append((a,b))
            for (x,y),(u,v) in zip(points,points[1:]+points[:1]):
                if (x==u)==(y==v):raise ValueError('四色邊界須為非退化水平或垂直線。')
                work+=abs(u-x)+abs(v-y)
                if work>4*mw*mh:raise ValueError('四色邊界長度超過格網安全限制。')
                if x==u:
                    for k in range(min(y,v),max(y,v)): rows[k].append((x,i))
    out=np.full((mh,mw),-1,np.int32)
    for y,events in enumerate(rows):
        events.sort();active=set();last=0;j=0
        while j<len(events):
            x=events[j][0]
            if x>last:
                if len(active)!=1:raise ValueError('四色幾何有未覆蓋或重疊區域。')
                out[y,last:x]=next(iter(active));last=x
            while j<len(events) and events[j][0]==x:
                r=events[j][1]
                if r in active:active.remove(r)
                else:active.add(r)
                j+=1
        if last!=mw or active:raise ValueError('四色幾何未完整封閉。')
    if np.any(out<0) or len(np.unique(out))!=len(fills):raise ValueError('四色幾何缺少區域。')
    return out


def audit_geometry(fills,palette,width,height,resolution,expected=None):
    from four_color import regions_and_graph
    background=len(palette)==5 and palette[-1].lower()=='#ffffff'
    if len(palette)!=(5 if background else 4) or len({c.lower() for c in palette})!=len(palette):raise ValueError('四色色盤必須有四個不同顏色，另可有獨立白色背景。')
    grid=geometry_grid(fills,width,height,resolution)
    if expected is not None and not np.array_equal(grid,expected):raise RuntimeError('向量化改變原分割拓撲。')
    lookup={c.lower():i for i,c in enumerate(palette)}
    try: colors=np.array([lookup[f['color'].lower()] for f in fills],np.uint8)
    except KeyError as e:raise ValueError('四色幾何顏色不在色盤。') from e
    edges=graph_edges(grid)
    if background:
        if not np.any(colors==4):raise ValueError('獨立白色背景缺失。')
        exterior=set(np.concatenate((grid[0],grid[-1],grid[:,0],grid[:,-1])).tolist())
        if any(i not in exterior for i,c in enumerate(colors) if c==4):raise ValueError('白色背景必須接觸圖框。')
    if any(colors[u]==colors[v] for u,v,_ in edges):raise ValueError('四色幾何存在相鄰同色。')
    # Compare each region with a connected component of its actual output color.
    # A region id must be exactly one connected component, not a disconnected union.
    components,graph,_=regions_and_graph(colors[grid])
    if len(graph)!=len(fills) or len(np.unique(grid.astype(np.int64)*len(graph)+components))!=len(fills):
        raise ValueError('四色幾何區域不是獨立四連通區。')
    areas=np.bincount(grid.ravel(),minlength=len(fills))
    return grid,{'map_geometry':'shared_grid_v1','map_verified':True,'map_regions':len(fills),
        'map_edges':len(edges),'map_conflicts':0,'map_resolution':list(resolution),'map_coverage':1.0,
        'map_used_colors':int(len(set(colors.tolist())-({4} if background else set()))),'map_background_separate':background,'map_small_regions':int(np.count_nonzero(areas<=4)),
        'map_boundary_units':sum(e[2] for e in edges),
        'map_topology':{'regions':[[i,int(colors[i]),int(areas[i])] for i in range(len(fills))], 'edges':edges}}


def paint_grid(canvas,grid,fills):
    """Rasterize exact cell geometry using consistently rounded shared boundaries."""
    h,w=canvas.shape[:2];mh,mw=grid.shape
    lut=np.array([[int(f['color'][k:k+2],16) for k in (1,3,5)] for f in fills],np.uint8)
    xb=np.floor(np.arange(mw+1,dtype=float)*w/mw+.5).astype(int)
    yb=np.floor(np.arange(mh+1,dtype=float)*h/mh+.5).astype(int)
    xi=np.repeat(np.arange(mw),np.diff(xb))
    for y in range(mh):canvas[yb[y]:yb[y+1]]=lut[grid[y,xi]]
