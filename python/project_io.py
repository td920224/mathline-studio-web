"""Strict loader for locally saved MathLine Studio .json projects.

Saving JSON is not equivalent to trusting arbitrary uploaded JSON.  The load
boundary normalizes an old 1.x project to the current schema and rejects
invalid geometry before it reaches the renderer.
"""
from __future__ import annotations
import json
import math
import re
from typing import Any
from version import APP_VERSION, MAX_RENDER_EQUATIONS, MAX_COLORS, MAX_ANALYSIS_SIDE

MAX_PROJECT_BYTES = 96 * 1024 * 1024
MAX_FILL_REGIONS = 24000
MAX_TOTAL_VERTICES = 3_000_000
_COLOR = re.compile(r'^#[0-9a-fA-F]{6}$')
_TYPES = {'line', 'arc', 'poly2', 'poly3', 'param3'}


def _number(value: Any) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or abs(value) > 1_000_000:
        raise ValueError('專案含有無效或超出範圍的幾何座標。')
    return float(value)


def _point(value: Any) -> list[float]:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError('專案的座標格式錯誤。')
    return [_number(value[0]), _number(value[1])]


def validate_project(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError('專案格式錯誤：預期為 JSON 物件。')
    release = value.get('version', '')
    edition = value.get('edition')
    if edition is not None and edition != 'mathline-web':
        raise ValueError('未知的專案類型。')
    if edition == 'mathline-web' and isinstance(release, str) and release.startswith('1.') and release != APP_VERSION:
        raise ValueError('此 Web 專案版本尚未支援。')
    if not isinstance(release, str) or not (release in (APP_VERSION, '0.1.0', '0.2.0', '0.3.0', '0.4.0', '0.5.0', '0.6.0', '0.7.0', '0.8.0', '0.9.0', '0.10.0', '0.11.0', '0.12.0', '0.13.0', '0.14.0', '0.15.0', '0.16.0', '0.16.1', '0.16.2', '0.16.3') or re.fullmatch(r'1\.\d+\.\d+', release)):
        raise ValueError('目前僅支援 Web 0.1.0–1.0.0 或 Desktop 1.x 專案。')
    w, h = value.get('width'), value.get('height')
    if type(w) is not int or type(h) is not int or not 1 <= w <= MAX_ANALYSIS_SIDE or not 1 <= h <= MAX_ANALYSIS_SIDE:
        raise ValueError('專案的畫布尺寸不正確。')
    line_width = _number(value.get('line_width', 1.05))
    if not .1 <= line_width <= 5:
        raise ValueError('專案線寬超出範圍。')
    palette = value.get('palette', [])
    strokes = value.get('strokes', [])
    fills = value.get('fills', [])
    if not isinstance(palette, list) or len(palette) > MAX_COLORS or any(not isinstance(c,str) or not _COLOR.fullmatch(c) for c in palette):
        raise ValueError('專案色盤格式錯誤。')
    if not isinstance(strokes,list) or len(strokes) > MAX_RENDER_EQUATIONS:
        raise ValueError('專案方程式數量超出上限。')
    if not isinstance(fills,list) or len(fills) > MAX_FILL_REGIONS:
        raise ValueError('專案色塊數量超出上限。')
    normalized_strokes = []
    for s in strokes:
        if not isinstance(s, dict) or s.get('type') not in _TYPES:
            raise ValueError('專案含有無效的曲線類型。')
        formula, points = s.get('formula'), s.get('points')
        if not isinstance(formula, str) or not formula or len(formula) > 1024 or any(ord(c)<32 and c not in '\t\n\r' for c in formula):
            raise ValueError('專案方程式文字無效。')
        if not isinstance(points,list) or not 2 <= len(points) <= 64:
            raise ValueError('專案曲線點數不正確。')
        rms = s.get('rms', 0)
        normalized_strokes.append({'type':s['type'], 'formula':formula,
                                   'points':[_point(p) for p in points], 'rms':_number(rms)})
        if 'color' in s:
            if not isinstance(s['color'],str) or not _COLOR.fullmatch(s['color']):raise ValueError('曲線顏色無效。')
            normalized_strokes[-1]['color']=s['color']
        if 'width' in s:
            v=_number(s['width'])
            if not .1<=v<=5:raise ValueError('曲線線寬無效。')
            normalized_strokes[-1]['width']=v
    normalized_fills = []
    vertices = sum(len(s['points']) for s in normalized_strokes)
    surface_count=0;surface_area=0.;surface_pixels=[0]*4;mesh_regions=[];patch_regions=[]
    for f in fills:
        if not isinstance(f,dict) or not isinstance(f.get('color'),str) or not _COLOR.fullmatch(f['color']):
            raise ValueError('專案色塊顏色無效。')
        rings = f.get('rings')
        if not isinstance(rings,list) or not 1 <= len(rings) <= 8192:
            raise ValueError('專案色塊輪廓格式錯誤。')
        normalized_rings = []
        for ring in rings:
            if not isinstance(ring,list) or not 3 <= len(ring) <= 100000:
                raise ValueError('專案色塊頂點數超出限制。')
            vertices += len(ring)
            if vertices > MAX_TOTAL_VERTICES:
                raise ValueError('專案總頂點數量超出安全上限。')
            normalized_rings.append([_point(p) for p in ring])
        area=f.get('area',0)
        if type(area) not in (int,float) or not math.isfinite(area) or not 0<=area<=MAX_ANALYSIS_SIDE**2:
            raise ValueError('專案色塊面積超出範圍。')
        normalized_fills.append({'color':f['color'], 'rings':normalized_rings, 'area':float(area)})
        if 'triangle' in f:
            from triangle_mesh import cross,MAX_TRIANGLES
            field=f['triangle'];cs=field.get('colors') if isinstance(field,dict) else None
            if any(k in f for k in ('surface','gradient','brush')) or len(normalized_rings)!=1 or len(normalized_rings[0])!=3:raise ValueError('三角網格格式無效。')
            ring=normalized_rings[0]
            if any(not (0<=x<=w and 0<=y<=h) for x,y in ring) or cross(*ring)<=1e-8:raise ValueError('三角網格座標無效。')
            if not isinstance(cs,list) or len(cs)!=3 or any(not isinstance(c,list) or len(c)!=3 or any(type(v) is not int or not 0<=v<=255 for v in c) for c in cs):raise ValueError('三角網格 RGB 無效。')
            normalized_fills[-1]['triangle']={'colors':cs}
            if 'patch' in field:
                patch=field['patch']
                if release not in ('0.13.0', '0.14.0', '0.15.0', '0.16.0', '0.16.1', '0.16.2', '0.16.3', APP_VERSION) or not isinstance(patch,list) or len(patch)!=4 or any(type(v) is not int for v in patch):raise ValueError('局部三角網格標記無效。')
                normalized_fills[-1]['triangle']['patch']=patch;patch_regions.append(normalized_fills[-1])
            else:mesh_regions.append(normalized_fills[-1])
            if len(mesh_regions)+len(patch_regions)>MAX_TRIANGLES:raise ValueError('三角網格數量超限。')
        if 'surface' in f:
            from surface_models import MAX_SURFACES,MAX_COEFF
            field=f['surface']; coeff=field.get('coeff') if isinstance(field,dict) else None
            if 'brush' in f or 'gradient' in f or not isinstance(coeff,list) or len(coeff)!=3 or any(not isinstance(c,list) or len(c)!=6 for c in coeff):raise ValueError('色彩曲面格式無效。')
            coeff=[[_number(v) for v in c] for c in coeff]
            if any(abs(v)>MAX_COEFF for c in coeff for v in c):raise ValueError('色彩曲面係數超限。')
            if len(normalized_rings)!=1 or len(normalized_rings[0])!=4:raise ValueError('色彩曲面需要矩形。')
            ring=normalized_rings[0]; l,t=ring[0];r,b=ring[2]
            if not (0<=l<r<=w and 0<=t<b<=h) or ring!=[[l,t],[r,t],[r,b],[l,b]]:raise ValueError('色彩曲面矩形無效。')
            surface_count+=1;surface_area+=(r-l)*(b-t)
            if surface_count>MAX_SURFACES or surface_area>2.001*w*h:raise ValueError('色彩曲面總工作量超限。')
            for k in range(1,5):
                surface_pixels[k-1]+=(math.ceil(r*k-.5)-math.ceil(l*k-.5))*(math.ceil(b*k-.5)-math.ceil(t*k-.5))
                if surface_pixels[k-1]>2*w*h*k*k:raise ValueError('色彩曲面像素工作量超限。')
            normalized_fills[-1]['surface']={'coeff':coeff}
        if 'brush' in f:
            b=f['brush']; c=b.get('control') if isinstance(b,dict) else None
            if not isinstance(c,list) or len(c)!=3:raise ValueError('筆觸控制點無效。')
            control=[_point(p) for p in c]
            if any(not (0<=x<=w and 0<=y<=h) for x,y in control):raise ValueError('筆觸超出畫布。')
            normalized_fills[-1]['brush']={'control':control}
        if 'gradient' in f:
            g=f['gradient']
            if not isinstance(g,dict):raise ValueError('漸層格式無效。')
            a,b=_point(g.get('start')),_point(g.get('end'));cs=g.get('colors')
            if not isinstance(cs,list) or len(cs)!=2 or any(not isinstance(c,str) or not _COLOR.fullmatch(c) for c in cs):raise ValueError('漸層色彩無效。')
            if math.dist(a,b)<1e-5 or any(abs(v)>MAX_ANALYSIS_SIDE*4 for v in a+b):raise ValueError('漸層座標無效。')
            normalized_fills[-1]['gradient']={'start':a,'end':b,'colors':cs}

    if mesh_regions:
        from triangle_mesh import work_ok,audit
        if normalized_fills[:len(mesh_regions)]!=mesh_regions:raise ValueError('三角網格必須位於色彩底層。')
        if not work_ok(mesh_regions,w,h):raise ValueError('三角網格總工作量超限。')
        audit(mesh_regions,w,h)
    if patch_regions:
        from triangle_mesh import work_ok
        from hybrid_color import audit_patches
        if mesh_regions:raise ValueError('局部與全域三角網格不可混用。')
        first=next(i for i,f in enumerate(normalized_fills) if 'patch' in f.get('triangle',{}))
        if first==0 or any('brush' in f for f in normalized_fills[:first]) or normalized_fills[first:first+len(patch_regions)]!=patch_regions or any('brush' not in f for f in normalized_fills[first+len(patch_regions):]):raise ValueError('局部三角網格圖層順序無效。')
        if not work_ok(patch_regions,w,h):raise ValueError('局部三角網格工作量超限。')
        audit_patches(patch_regions,w,h)
        meta=value.get('stats')
        if isinstance(meta,dict) and (meta.get('color_mode')=='four_color_map' or meta.get('map_geometry')=='shared_grid_v1'):raise ValueError('四色地圖不得含有局部三角色彩補強。')
    # Do not trust user-supplied aggregate data: recalculate essential counts.
    stats = value.get('stats', {})
    if not isinstance(stats,dict):
        stats = {}
    allowed = ('contours_found','contours_used','rms_mean_px','curve_types','color_detail','color_method','requested_equations','safe_equation_ceiling','safety_limit_applied','requested_colors','color_region_limit','source_style','source_style_label','style_strength','style_simplify','style_glow','brush_density','brush_length','brush_swirl','brush_preserve')
    stats = {k:v for k,v in stats.items() if k in allowed and isinstance(v,(str,int,float,dict,type(None)))}
    for field in ('contours_found','contours_used'):
        if field in stats and (type(stats[field]) is not int or not 0<=stats[field]<=1_000_000):
            stats.pop(field)
    if 'rms_mean_px' in stats and stats['rms_mean_px'] is not None:
        if type(stats['rms_mean_px']) not in (int,float) or not math.isfinite(stats['rms_mean_px']):
            stats.pop('rms_mean_px')
    if 'curve_types' in stats:
        ct=stats['curve_types']
        if not isinstance(ct,dict):ct={}
        stats['curve_types']={k:v for k,v in ct.items()
                             if k in _TYPES and type(v) is int and 0<=v<=MAX_RENDER_EQUATIONS}
    for field in ('color_detail','color_method','source_style','source_style_label'):
        if field in stats and (not isinstance(stats[field],str) or len(stats[field])>200):
            stats.pop(field)
    for field in ('requested_equations','safe_equation_ceiling','requested_colors','color_region_limit','style_strength','style_simplify','style_glow','brush_density','brush_length','brush_swirl','brush_preserve'):
        if field in stats and type(stats[field]) is not int:
            stats.pop(field)
    # Preserve verified numeric display metadata, never execute formula text.
    original = value.get('stats', {})
    if isinstance(original, dict):
        for key in ('map_regions','map_edges','map_conflicts','requested_colors','requested_equations','safe_equation_ceiling','color_region_limit'):
            x=original.get(key)
            if type(x) is int and 0 <= x <= 2_000_000_000: stats[key]=x
        if original.get('color_mode') == 'four_color_map': stats['color_mode']='four_color_map'
        if type(original.get('safety_limit_applied')) is bool: stats['safety_limit_applied']=original['safety_limit_applied']
    for field in ('color_resolution','map_resolution'):
        v=original.get(field) if isinstance(original,dict) else None
        if isinstance(v,list) and len(v)==2 and all(type(x) is int and 1<=x<=MAX_ANALYSIS_SIDE for x in v):stats[field]=v
    if isinstance(original,dict) and original.get('precision') in ('standard','ultra'):stats['precision']=original['precision']
    if isinstance(original,dict) and original.get('coverage_mode') in ('adaptive','gradient','surface','mesh','hybrid','legacy'): stats['coverage_mode']=original['coverage_mode']
    for field in ('base_regions','detail_regions','detail_candidates','detail_work_skipped'):
        v=original.get(field) if isinstance(original,dict) else None
        if type(v) is int and 0<=v<=MAX_FILL_REGIONS: stats[field]=v
    for field,allowed_values in [('curve_policy',('guarded','legacy')),('stroke_style',('fixed','source'))]:
        if isinstance(original,dict) and original.get(field) in allowed_values:stats[field]=original[field]
    v=original.get('rejected_segments') if isinstance(original,dict) else None
    if type(v) is int and 0<=v<=MAX_RENDER_EQUATIONS:stats['rejected_segments']=v
    stats['surface_regions']=surface_count
    stats['mesh_regions']=len(mesh_regions)+len(patch_regions)
    stats['hybrid_patches']=len(patch_regions)//2
    if patch_regions:stats['coverage_mode']='hybrid'
    if isinstance(original,dict) and original.get('brush_finish') in ('classic','layered'):stats['brush_finish']=original['brush_finish']
    stats['brush_regions']=sum('brush' in f for f in normalized_fills)
    stats['gradient_regions']=sum('gradient' in f for f in normalized_fills)
    stats['brush_gradient_regions']=sum('gradient' in f and 'brush' in f for f in normalized_fills)
    stats['curve_types']={k:sum(s['type']==k for s in normalized_strokes) for k in _TYPES}
    stats['rms_mean_px']=round(sum(s['rms'] for s in normalized_strokes)/len(normalized_strokes),4) if normalized_strokes else None
    stats.update({'equations':len(strokes), 'palette_size':len(palette),
                  'filled_regions':len(fills), 'analysis_size':[w,h],
                  'color_regions_are_equations':False})
    if isinstance(original,dict) and original.get('map_geometry')=='shared_grid_v1':
        from map_topology import audit_geometry
        if 'map_resolution' not in stats:raise ValueError('四色拓撲缺少格網尺寸。')
        _,audit=audit_geometry(normalized_fills,palette,w,h,stats['map_resolution'])
        stats.update(audit,color_mode='four_color_map')
    elif stats.get('color_mode')=='four_color_map':
        stats['map_verified']=False  # historic aggregate metadata, not evidence
    return {'version':APP_VERSION,'edition':'mathline-web','width':w,'height':h,'line_width':line_width,
            'palette':palette,'strokes':normalized_strokes,'fills':normalized_fills,'stats':stats}


def load_project_bytes(raw: bytes) -> dict[str, Any]:
    if not raw or len(raw) > MAX_PROJECT_BYTES:
        raise ValueError('專案檔案為空白或超過 96 MiB。')
    try:
        def reject_constant(value):
            raise ValueError('專案含有非有限數值。')
        def unique_pairs(pairs):
            result={}
            for key,val in pairs:
                if key in result: raise ValueError('JSON 含重複欄位。')
                result[key]=val
            return result
        value=json.loads(raw,parse_constant=reject_constant,object_pairs_hook=unique_pairs)
    except (UnicodeError, ValueError, TypeError, RecursionError) as exc:
        raise ValueError('JSON 檔案損毀或格式錯誤。') from exc
    return validate_project(value)
