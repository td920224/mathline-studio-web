"""Image -> mathematical piecewise curves and vector color regions.
Every visible outline stroke is evaluated from a fitted equation, never copied
from the original image pixels. Color regions use quantized vector polygons.
"""
from __future__ import annotations
from version import WEB_IMAGE_FORMATS

import io
import json
import math
import heapq
from dataclasses import dataclass
from typing import Callable
from html import escape
from typing import Any

import cv2
import numpy as np
from PIL import Image
from image_guard import guarded_image
from four_color import generate_four_color_map

from version import (APP_VERSION, MAX_UPLOAD_BYTES, MAX_SOURCE_PIXELS, MAX_ANALYSIS_SIDE,
                     MAX_EQUATIONS, MAX_RENDER_EQUATIONS, MAX_COLORS, MAX_EXPORT_SIDE, MAX_EXPORT_PIXELS)


class ProcessingCancelled(Exception):
    """Raised at cooperative cancellation points in long image jobs."""


@dataclass(frozen=True)
class Settings:
    budget: int = 1600
    max_side: int = 1200
    mode: str = 'edges'  # edges | ink | hybrid
    threshold: int = 80
    colors: int = 24
    color_detail: str = "balanced"  # smooth | balanced | fine
    include_color: bool = True
    min_contour: int = 9
    line_width: float = 1.05
    precision: str = "standard"  # standard | ultra
    map_policy: str = "legacy"  # legacy | boundary
    coverage: str = "adaptive"  # adaptive | legacy
    curve_policy: str = "guarded"  # guarded | legacy
    stroke_style: str = "fixed"  # fixed | source

    style: str = "none"  # none | starry
    style_strength: int = 65
    style_simplify: int = 55
    style_glow: int = 45
    brush_density: int = 75
    brush_length: int = 45
    brush_swirl: int = 60
    brush_preserve: int = 85
    brush_finish: str = "classic"


def read_image(raw: bytes, max_side: int = 1200) -> np.ndarray:
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError('圖片超過 32 MB，請縮小檔案。')
    if max_side < 64 or max_side > MAX_ANALYSIS_SIDE:
        raise ValueError('分析長邊必須介於 64 到 3200 px。')
    try:
        safe, orientation = guarded_image(raw)
        image = Image.open(io.BytesIO(safe), formats=WEB_IMAGE_FORMATS)
        if max(image.size)>16384 or getattr(image, "n_frames", 1)!=1:
            raise ValueError("僅接受單張靜態圖片，單邊不得超過 16,384 像素。")
        if image.width * image.height > MAX_SOURCE_PIXELS:
            raise ValueError('圖片像素過多，請先縮小。')
        # Let the JPEG decoder reduce its intermediate working set when it can.
        # Resize before RGB/alpha compositing to avoid a full-resolution copy.
        if image.format == 'JPEG':
            image.draft('RGB', (max_side, max_side))
        transforms = {2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180, 4: Image.Transpose.FLIP_TOP_BOTTOM, 5: Image.Transpose.TRANSPOSE, 6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE, 8: Image.Transpose.ROTATE_90}
        if orientation in transforms:
            image = image.transpose(transforms[orientation])
        if max(image.size) > max_side:
            image.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        if image.mode in ('RGBA', 'LA') or 'transparency' in image.info:
            rgba = image.convert('RGBA')
            white = Image.new('RGBA', rgba.size, (255, 255, 255, 255))
            white.alpha_composite(rgba)
            image = white.convert('RGB')
        else:
            image = image.convert('RGB')
        return np.asarray(image).copy()
    except (OSError, ValueError) as e:
        if isinstance(e, ValueError):
            raise
        raise ValueError('無法讀取圖片，請使用 JPG、PNG、WebP 或 BMP。') from e



def _starry_gradient(luma: np.ndarray) -> np.ndarray:
    palette = np.asarray([
        [18, 28, 78],
        [38, 63, 132],
        [78, 122, 196],
        [229, 184, 77],
        [255, 240, 194],
    ], dtype=np.float32) / 255.0
    stops = np.asarray([0.0, 0.26, 0.58, 0.83, 1.0], dtype=np.float32)
    l = np.clip(luma.astype(np.float32), 0.0, 1.0)
    out = np.empty(l.shape + (3,), dtype=np.float32)
    out[:] = palette[-1]
    for i in range(len(stops) - 1):
        left, right = float(stops[i]), float(stops[i + 1])
        if i == len(stops) - 2:
            mask = (l >= left) & (l <= right)
        else:
            mask = (l >= left) & (l < right)
        if np.any(mask):
            mix = ((l[mask] - left) / max(1e-6, right - left))[:, None]
            out[mask] = palette[i] * (1.0 - mix) + palette[i + 1] * mix
    return out


def apply_style(rgb: np.ndarray, cfg: Settings,
                progress:Callable[[int,str],None]|None=None,
                cancelled:Callable[[],bool]|None=None) -> tuple[np.ndarray, dict[str, Any]]:
    if cfg.style == 'none':
        return rgb, {'source_style': 'none', 'source_style_label': '原圖直用'}
    if cfg.style not in ('starry','painterly'):
        raise ValueError('未知的前處理風格。')
    strength = np.clip(cfg.style_strength, 0, 100) / 100.0
    simplify = np.clip(cfg.style_simplify, 0, 100) / 100.0
    glow = np.clip(cfg.style_glow, 0, 100) / 100.0
    if strength == 0:
        return rgb, {'source_style':'starry','source_style_label':'星夜風格（強度 0，原圖）','style_strength':0,'style_simplify':int(cfg.style_simplify),'style_glow':int(cfg.style_glow)}
    if progress:
        progress(5, '正在進行星夜風格前處理')
    if cancelled and cancelled():
        raise ProcessingCancelled()
    work = cv2.bilateralFilter(rgb, 7, 28 + int(20 * simplify), 28 + int(20 * simplify))
    work = cv2.bilateralFilter(work, 5, 22 + int(16 * simplify), 22 + int(16 * simplify))
    color_count = int(round(52 - 34 * simplify))
    quantized = Image.fromarray(work).quantize(
        colors=max(12, color_count),
        method=Image.Quantize.MEDIANCUT,
        dither=Image.Dither.NONE,
    ).convert('RGB')
    base = np.asarray(quantized, dtype=np.uint8).copy()
    if cancelled and cancelled():
        raise ProcessingCancelled()
    base_f = base.astype(np.float32) / 255.0
    luma = (0.2126 * base_f[:, :, 0] + 0.7152 * base_f[:, :, 1] + 0.0722 * base_f[:, :, 2]).astype(np.float32)
    mapped = _starry_gradient(luma)
    styled = np.clip(base_f * (0.62 - 0.22 * strength) + mapped * (0.38 + 0.34 * strength), 0.0, 1.0)
    sat = np.std(base_f, axis=2, keepdims=True)
    styled = np.clip(styled * (0.9 + 0.35 * sat), 0.0, 1.0)
    h, w = base.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    gx = cv2.Sobel(luma, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(luma, cv2.CV_32F, 0, 1, ksize=3)
    tangent = np.arctan2(gy, gx) + math.pi / 2.0
    tangent = cv2.GaussianBlur(tangent, (0, 0), sigmaX=4.0 + 5.0 * strength)
    wave = 0.7 * np.sin(yy / max(14.0, h / 18.0)) + 0.5 * np.cos(xx / max(16.0, w / 20.0))
    amp = 1.0 + 4.5 * strength
    map_x = (xx + amp * np.cos(tangent + wave)).astype(np.float32)
    map_y = (yy + amp * np.sin(tangent + wave)).astype(np.float32)
    remapped = cv2.remap((styled * 255).astype(np.uint8), map_x, map_y, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT101)
    remapped_f = remapped.astype(np.float32) / 255.0
    if cancelled and cancelled():
        raise ProcessingCancelled()
    glow_mask = np.clip((luma - 0.56) / 0.44, 0.0, 1.0)
    glow_mask = cv2.GaussianBlur(glow_mask, (0, 0), sigmaX=2.2 + 7.5 * glow)
    warm = np.asarray([1.0, 0.84, 0.42], dtype=np.float32)
    remapped_f = np.clip(remapped_f + glow_mask[:, :, None] * warm * (0.12 + 0.28 * glow), 0.0, 1.0)
    edge = cv2.Canny(cv2.cvtColor(remapped, cv2.COLOR_RGB2GRAY), 70, 150)
    remapped_f *= (1.0 - (edge.astype(np.float32) / 255.0)[:, :, None] * (0.08 + 0.13 * strength))
    texture = cv2.GaussianBlur(luma, (0, 0), sigmaX=1.5) - cv2.GaussianBlur(luma, (0, 0), sigmaX=5.0)
    remapped_f = np.clip(remapped_f + texture[:, :, None] * np.asarray([0.09, 0.06, 0.02], dtype=np.float32), 0.0, 1.0)
    styled_rgb = np.clip(np.rint(remapped_f * 255.0), 0, 255).astype(np.uint8)
    return styled_rgb, {
        'source_style': 'starry',
        'source_style_label': '星夜風格（梵谷靈感）',
        'style_strength': int(cfg.style_strength),
        'style_simplify': int(cfg.style_simplify),
        'style_glow': int(cfg.style_glow),
    }


def extract_contours(rgb: np.ndarray, cfg: Settings) -> tuple[list[np.ndarray], int]:
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    gray = cv2.GaussianBlur(gray, (3, 3), 0.40 if cfg.precision == "ultra" else 0.65)
    a = max(10, int(cfg.threshold))
    edges = cv2.Canny(gray, a, min(255, int(a * 2.15)), L2gradient=True)
    if cfg.mode == 'color_edges':
        lab=cv2.cvtColor(rgb,cv2.COLOR_RGB2LAB)
        for channel in (1,2):
            plane=cv2.GaussianBlur(lab[:,:,channel],(3,3),.5)
            e=cv2.Canny(plane,max(8,int(a*.55)),max(16,min(255,int(a*1.2))),L2gradient=True)
            edges=cv2.bitwise_or(edges,e)
    if cfg.mode in ('ink', 'hybrid'):
        ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                    cv2.THRESH_BINARY_INV, 25, 10)
        if cfg.mode == 'ink':
            edges = ink
        else:
            # Add strong dark contours while avoiding fully duplicating all Canny edges.
            ink_edges = cv2.Canny(ink, 80, 150)
            edges = cv2.bitwise_or(edges, ink_edges)
    raw, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_NONE)
    valid = []
    for c in raw:
        if len(c) < (3 if cfg.precision == "ultra" else 5):
            continue
        length = float(cv2.arcLength(c, True))
        if length >= cfg.min_contour:
            valid.append((length, c[:, 0, :].astype(np.float64)))
    # Hard limit keeps noisy photos responsive; longest features have priority.
    valid.sort(key=lambda t: t[0], reverse=True)
    valid = valid[:12000 if cfg.precision == "ultra" else 2800]
    valid.sort(key=lambda t: (np.min(t[1][:, 1]), np.min(t[1][:, 0])))
    return [v[1] for v in valid], len(raw)


def allocate_segments(contours: list[np.ndarray], budget: int, min_segment: float = 2.5) -> list[int]:
    if not contours:
        return []
    budget = max(1, min(MAX_EQUATIONS, MAX_RENDER_EQUATIONS, int(budget)))
    lengths = []
    for pts in contours:
        closed = np.vstack([pts, pts[0]])
        lengths.append(float(np.linalg.norm(np.diff(closed, axis=0), axis=1).sum()))
    lengths = np.asarray(lengths)
    if len(lengths) > budget:
        # Keep longest budget contours and skip the rest.
        order = np.argsort(lengths)[::-1]
        result = np.zeros(len(lengths), dtype=int)
        result[order[:budget]] = 1
        return result.tolist()
    # Segment lengths below 2.5px generally create redundant equations.
    caps = np.maximum(1, np.ceil(lengths / min_segment).astype(int))
    counts = np.ones(len(lengths), dtype=int)
    remaining = min(budget, int(caps.sum())) - int(counts.sum())
    while remaining > 0:
        room = caps - counts
        eligible = np.flatnonzero(room > 0)
        if not len(eligible):
            break
        weights = lengths[eligible]
        desired = remaining * weights / max(1e-9, float(weights.sum()))
        extras = np.minimum(room[eligible], np.floor(desired).astype(int))
        if int(extras.sum()) > 0:
            counts[eligible] += extras
            remaining -= int(extras.sum())
        else:
            idx = eligible[np.argmax(desired)]
            counts[idx] += 1
            remaining -= 1
    return counts.tolist()


def _fmt(number: float) -> str:
    return f'{number:.10g}' if number != 0 else '0'


def _polynomial_str(coeffs: np.ndarray, var: str, pivot: float) -> str:
    symbol = f'({var}{-pivot:+.10g})' if abs(pivot) > 1e-7 else var
    terms = []
    for power in range(len(coeffs) - 1, -1, -1):
        a = float(coeffs[power])
        if a == 0:
            continue
        v = '' if power == 0 else f'{symbol}' + (f'^{power}' if power > 1 else '')
        part = f'{_fmt(abs(a))}{v}'
        if not terms:
            terms.append(('-' if a < 0 else '') + part)
        else:
            terms.append((' - ' if a < 0 else ' + ') + part)
    return ''.join(terms) if terms else '0'


def fit_piece(points: np.ndarray, dense: bool = False) -> dict[str, Any]:
    """Fit one segment; return formula and points evaluated from that formula."""
    pts = np.asarray(points, dtype=np.float64)
    count = len(pts)
    a, b = pts[0], pts[-1]
    dx, dy = float(b[0]-a[0]), float(b[1]-a[1])
    t = np.linspace(0.0, 1.0, count)
    diff = b - a
    linear = a[None, :] + t[:, None] * diff[None, :]
    line_error = float(np.sqrt(np.mean(np.sum((pts - linear)**2, axis=1))))

    def mk(kind: str, formula: str, xy: np.ndarray, error: float):
        xy = np.asarray(xy)
        return {'type': kind, 'formula': formula,
                'points': np.round(xy, 4).tolist(), 'rms': round(float(error), 3)}

    if abs(dx) >= abs(dy) and abs(dx) > 1e-7:
        slope = dy / dx
        line_formula = f'y = {_fmt(slope)}x {"+" if a[1]-slope*a[0]>=0 else "-"} {_fmt(abs(a[1]-slope*a[0]))}, {_fmt(min(a[0],b[0]))} ≤ x ≤ {_fmt(max(a[0],b[0]))}'
    elif abs(dy) > 1e-7:
        slope = dx / dy
        line_formula = f'x = {_fmt(slope)}y {"+" if a[0]-slope*a[1]>=0 else "-"} {_fmt(abs(a[0]-slope*a[1]))}, {_fmt(min(a[1],b[1]))} ≤ y ≤ {_fmt(max(a[1],b[1]))}'
    else:
        line_formula = f'(x,y) = ({_fmt(a[0])},{_fmt(a[1])})'
    if line_error <= (0.23 if dense else 0.41) or np.linalg.norm(diff) < 1.0:
        return mk('line', line_formula, np.linspace(a,b,9), line_error)

    candidates = []
    # Circle candidate, characteristic of the supplied video.
    if count >= 5:
        mat = np.column_stack((2*pts[:,0], 2*pts[:,1], np.ones(count)))
        try:
            values, *_ = np.linalg.lstsq(mat, (pts**2).sum(axis=1), rcond=None)
            cx, cy = float(values[0]), float(values[1])
            radius = math.sqrt(max(0, float(values[2]+cx*cx+cy*cy)))
            angles = np.unwrap(np.arctan2(pts[:,1]-cy, pts[:,0]-cx))
            span = float(angles[-1]-angles[0])
            fitted = np.column_stack([cx+radius*np.cos(angles), cy+radius*np.sin(angles)])
            err = float(np.sqrt(np.mean(np.sum((pts-fitted)**2, axis=1))))
            if 0.3 < radius < 2000 and 0.04 < abs(span) < 3.7:
                angs = np.linspace(float(angles[0]), float(angles[-1]), 25 if dense else 13)
                arr = np.column_stack([cx+radius*np.cos(angs),cy+radius*np.sin(angs)])
                formula = f'x = {_fmt(cx)} + {_fmt(radius)}cos θ, y = {_fmt(cy)} + {_fmt(radius)}sin θ, {_fmt(min(angles[0],angles[-1]))} ≤ θ ≤ {_fmt(max(angles[0],angles[-1]))}'
                candidates.append((err, 0.055, 'arc', formula, arr))
        except (ValueError, np.linalg.LinAlgError):
            pass
    # Polynomial y(x) and x(y). Require approximate monotonicity.
    for axis in [0, 1]:
        abscissa = pts[:,axis]
        ordinate = pts[:,1-axis]
        span = float(np.ptp(abscissa))
        if span < 1.0:
            continue
        deltas = np.diff(abscissa)
        if max(np.sum(deltas < -0.01), np.sum(deltas > 0.01)) / max(1,np.sum(np.abs(deltas)>0.01)) < 0.83:
            continue
        pivot = float(np.mean(abscissa))
        for degree in (2,3):
            if len(np.unique(np.round(abscissa, 4))) < degree + 1:
                continue
            try:
                coeff = np.polynomial.polynomial.polyfit(abscissa-pivot,ordinate,degree)
                predicted = np.polynomial.polynomial.polyval(abscissa-pivot,coeff)
                err = float(np.sqrt(np.mean((predicted-ordinate)**2)))
                axis_samples = np.linspace(abscissa[0], abscissa[-1], 25 if dense else 12)
                other_samples = np.polynomial.polynomial.polyval(axis_samples-pivot, coeff)
                xy = np.column_stack([axis_samples,other_samples]) if axis == 0 else np.column_stack([other_samples,axis_samples])
                source = 'x' if axis == 0 else 'y'
                target = 'y' if axis == 0 else 'x'
                formula = f'{target} = {_polynomial_str(coeff,source,pivot)}, {_fmt(min(abscissa[0],abscissa[-1]))} ≤ {source} ≤ {_fmt(max(abscissa[0],abscissa[-1]))}'
                candidates.append((err,0.035*degree,'poly'+str(degree),formula,xy))
            except (np.linalg.LinAlgError, ValueError):
                pass
    # Cubic parametric is universal for smooth 2D local pieces.
    cx = np.polynomial.polynomial.polyfit(t,pts[:,0],3)
    cy = np.polynomial.polynomial.polyfit(t,pts[:,1],3)
    pred = np.column_stack([np.polynomial.polynomial.polyval(t,cx),np.polynomial.polynomial.polyval(t,cy)])
    err = float(np.sqrt(np.mean(np.sum((pts-pred)**2,axis=1))))
    fine = np.linspace(0,1,25 if dense else 13)
    xy = np.column_stack([np.polynomial.polynomial.polyval(fine,cx),np.polynomial.polynomial.polyval(fine,cy)])
    formula = f'x(t) = {_polynomial_str(cx,"t",0)}, y(t) = {_polynomial_str(cy,"t",0)}, 0 ≤ t ≤ 1'
    candidates.append((err,0.17,'param3',formula,xy))
    candidates.append((line_error,0.20,'line',line_formula,np.linspace(a,b,9)))
    # Prefer simpler curves when their errors are similar.
    best = min(candidates, key=lambda q: q[0]+q[1])
    return mk(best[2],best[3],best[4],best[0])


def _segments_for_contour(pts: np.ndarray, n: int, samples: int = 9):
    coords = np.vstack([pts,pts[0]])
    delta = np.linalg.norm(np.diff(coords,axis=0),axis=1)
    cumulative = np.concatenate([[0.0],np.cumsum(delta)])
    if cumulative[-1] < 1:
        return
    # Samples interpolate by true arc distance, not array index.
    for i in range(n):
        distances = np.linspace(i/n*cumulative[-1], (i+1)/n*cumulative[-1], samples)
        sample = np.column_stack((np.interp(distances,cumulative,coords[:,0]),
                                  np.interp(distances,cumulative,coords[:,1])))
        if np.linalg.norm(sample[0]-sample[-1]) < 0.10 and np.linalg.norm(sample[0]-sample[samples//2])<0.1:
            continue
        yield sample


def build_strokes(rgb: np.ndarray,cfg:Settings,
                  progress:Callable[[int,str],None]|None=None,
                  cancelled:Callable[[],bool]|None=None):
    contours,total_raw = extract_contours(rgb,cfg)
    if progress:progress(13,'完成邊緣偵測，正在擬合數學方程式')
    from curve_quality import allocate_guarded
    limit=min(cfg.budget,MAX_RENDER_EQUATIONS)
    allocator=allocate_guarded if cfg.curve_policy=='guarded' else allocate_segments
    allocations = allocator(contours,limit,1.5 if cfg.precision == "ultra" else 2.5)
    strokes=[]
    errors=[]
    type_count={}
    count_done=0
    rejected=0
    max_deviation=0.0
    from curve_quality import segments, deviation, appearance
    target=sum(allocations)
    for contour, n in zip(contours,allocations):
        if n == 0:
            continue
        guarded=cfg.curve_policy=='guarded'
        source_segments=segments(contour,n) if guarded else _segments_for_contour(contour,n,17 if cfg.precision == "ultra" else 9)
        for sample in source_segments:
            dense=cfg.precision == "ultra"
            fit_sample=sample[np.linspace(0,len(sample)-1,17 if dense else 9).round().astype(int)] if guarded else sample
            obj=fit_piece(fit_sample,dense=dense)
            count_done+=1
            if count_done%40==0:
                if cancelled and cancelled():raise ProcessingCancelled()
                if progress:progress(13+int(55*count_done/max(1,target)),'方程式擬合中')
            if guarded:
                err,rms=deviation(sample,obj['points'])
                cap=1.5 if dense else 2.5
                if err>cap:
                    chord=fit_piece(sample[[0,-1]],dense=dense)
                    err,rms=deviation(sample,chord['points'])
                    if err>cap:
                        rejected+=1
                        continue
                    obj=chord
                obj['rms']=round(rms,3)
                max_deviation=max(max_deviation,err)
            if cfg.stroke_style=='source':
                obj['color'],obj['width']=appearance(rgb,sample,cfg.line_width)
            strokes.append(obj)
            errors.append(obj['rms'])
            k=obj['type']
            type_count[k]=type_count.get(k,0)+1
    if cancelled and cancelled():raise ProcessingCancelled()
    if progress:progress(69,'數學曲線已完成')
    return strokes, {'contours_found': total_raw, 'contours_used':sum(x>0 for x in allocations),
                     'equations':len(strokes), 'rms_mean_px':round(float(np.mean(errors)),3) if errors else None,
                     'curve_types': type_count,
                     'requested_equations':cfg.budget, 'curve_policy':cfg.curve_policy, 'stroke_style':cfg.stroke_style,
                     'rejected_segments':rejected, 'sampled_max_deviation_px':round(max_deviation,3) if cfg.curve_policy=='guarded' and strokes else None,
                     'safe_equation_ceiling':MAX_RENDER_EQUATIONS,
                     'safety_limit_applied':cfg.budget>MAX_RENDER_EQUATIONS}


def _large_palette_quantize(rgb: np.ndarray, max_colors: int) -> tuple[np.ndarray, list[str]]:
    """4096-entry-capable quantizer. Never roundtrip label indices through 8-bit P mode.

    Build 3-channel RGB bins with product <= the requested color count, then
    replace every nonempty bin by its actual RGB centroid. Unused bins are not
    returned. The cost is linear in pixel count, not pixels * palette size.
    """
    if not 257 <= max_colors <= 4096:
        raise ValueError('高色彩量化須介於 257 與 4096 色。')
    levels = [1, 1, 1]
    while True:
        candidates = [i for i in range(3) if (levels[i] + 1) * math.prod(levels) // levels[i] <= max_colors]
        if not candidates:
            break
        choice = min(candidates, key=lambda i: (levels[i], i))
        levels[choice] += 1
    source = rgb.astype(np.uint16)
    a = (source[:, :, 0] * levels[0]) // 256
    b = (source[:, :, 1] * levels[1]) // 256
    c = (source[:, :, 2] * levels[2]) // 256
    keys = (a * (levels[1] * levels[2]) + b * levels[2] + c).reshape(-1)
    ids, inverse = np.unique(keys, return_inverse=True)
    counts = np.bincount(inverse, minlength=len(ids))
    flat = rgb.reshape(-1, 3)
    sums = [np.bincount(inverse, weights=flat[:, ch], minlength=len(ids)) for ch in range(3)]
    palette = [f'#{int(np.clip(round(sums[0][i]/counts[i]),0,255)):02x}'
               f'{int(np.clip(round(sums[1][i]/counts[i]),0,255)):02x}'
               f'{int(np.clip(round(sums[2][i]/counts[i]),0,255)):02x}'
               for i in range(len(ids))]
    labels = inverse.reshape(rgb.shape[:2]).astype(np.uint16)
    return labels, palette


def build_fills(rgb: np.ndarray, colors: int = 24, detail: str = "balanced",
                progress:Callable[[int,str],None]|None=None,
                cancelled:Callable[[],bool]|None=None, region_budget=None) -> tuple[list[dict[str, Any]], list[str]]:
    """Quantize Lab colors, vectorize regions; separate from line equations.

    Palette is deterministic for a given input. Detail controls polygon simplification
    and minimum area, trading file size and CPU for small color details.
    """
    if colors < 4:
        return [], []
    if detail not in ("smooth", "balanced", "fine", "ultra"):
        raise ValueError("未知的色彩細節模式。")
    if int(colors) == 4:
        fills, palette, _ = generate_four_color_map(rgb, detail="fine" if detail=="ultra" else detail, progress=progress, cancelled=cancelled)
        return fills, palette
    original_h, original_w = rgb.shape[:2]
    large_palette = colors > 256
    color_cap = 1440 if detail == "ultra" else 480
    if large_palette and max(original_h, original_w) > color_cap:
        scale = color_cap / max(original_h, original_w)
        rgb = cv2.resize(rgb, (max(1, round(original_w*scale)),
                                  max(1, round(original_h*scale))), interpolation=cv2.INTER_AREA)
    h, w = rgb.shape[:2]
    scale_x, scale_y = original_w/w, original_h/h
    if cancelled and cancelled():raise ProcessingCancelled()
    if progress:progress(71,'正在分析色彩分布')
    profiles = {
        "smooth": {"blur": 5, "median": 5, "min_area": max(14, w*h/33000), "epsilon": 1.2, "max_regions": 1400},
        "balanced": {"blur": 3, "median": 3, "min_area": max(6, w*h/160000), "epsilon": 0.55, "max_regions": 3200},
        "fine": {"blur": 0, "median": 3, "min_area": max(2, w*h/550000), "epsilon": 0.28, "max_regions": 8500},
        "ultra": {"blur": 0, "median": 0, "min_area": 1.0, "epsilon": 0.12, "max_regions": 24000},
    }
    cfg = profiles[detail]
    if region_budget is not None: cfg["max_regions"] = min(cfg["max_regions"], region_budget)
    # Avoid applying excessive smoothing to fine gradient and highlight features.
    smooth = cv2.bilateralFilter(rgb, 5, 21, 21) if cfg["blur"] else rgb
    lab = cv2.cvtColor(smooth, cv2.COLOR_RGB2LAB)
    # Stratified sampling; never fit K-means on every pixel of a 2400 px image.
    stride = max(1, math.ceil(math.sqrt(w*h / 48000)))
    sample = lab[::stride, ::stride].reshape(-1, 3).astype(np.float32)
    k = max(4, min(MAX_COLORS, int(colors), len(sample)))
    use_large_palette = colors > 256
    use_median_cut = 64 < k <= 256
    if use_large_palette:
        labels, palette = _large_palette_quantize(smooth, int(colors))
        k = len(palette)
    elif use_median_cut:
        # Color-only extension: use Pillow's deterministic median-cut palette
        # for 65..256 entries. Keep v1.4.0 curve engine unchanged.
        quantized = Image.fromarray(smooth).quantize(
            colors=k, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        labels = np.asarray(quantized, dtype=np.uint8).copy()
        rgb_values = (quantized.getpalette() or [])[:3*k]
        # Flat/low-color input may legitimately contain fewer colors than the
        # requested ceiling. Never fabricate missing palette entries.
        k = min(k, len(rgb_values) // 3)
        palette = ['#%02x%02x%02x' % tuple(rgb_values[i*3:i*3+3])
                   for i in range(k)]
    else:
        cv2.setRNGSeed(2026)
        _, _, centers = cv2.kmeans(
            sample, k, None,
            (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.3),
            3, cv2.KMEANS_PP_CENTERS,
        )
    if cancelled and cancelled():raise ProcessingCancelled()
    if progress:progress(77,'已產生色盤，正在建立色彩區塊')
    if not use_median_cut and not use_large_palette:
        labels = np.empty((h * w,), dtype=np.uint8)
        flat = lab.reshape(-1, 3)
        # Chunking prevents enormous N x K x 3 allocations.
        for i in range(0, len(flat), 16000):
            if cancelled and cancelled():raise ProcessingCancelled()
            pixels = flat[i:i+16000].astype(np.float32)
            distances = ((pixels[:, None, :] - centers[None, :, :])**2).sum(axis=2)
            labels[i:i+len(pixels)] = np.argmin(distances, axis=1)
        labels = labels.reshape(h, w)
    # Smooth the *categorical label map*, not each color's binary mask.
    # Per-mask median filtering creates unassigned white holes when many colors
    # meet; filtering once guarantees every pixel still belongs to a palette.
    if cfg["median"] and not use_large_palette:
        labels = cv2.medianBlur(labels, cfg["median"])
    if not use_median_cut and not use_large_palette:
        palette_lab = np.uint8(np.clip(np.rint(centers), 0, 255)).reshape(1, k, 3)
        palette_rgb = cv2.cvtColor(palette_lab, cv2.COLOR_LAB2RGB)[0]
        palette = ['#%02x%02x%02x' % tuple(map(int, color)) for color in palette_rgb]
    # Bounding boxes for sparse palette entries, computed once. Avoid a full image scan per color where possible.
    bounds = None
    if large_palette and detail == "ultra":
        flat_labels = labels.reshape(-1)
        yy, xx = np.indices((h,w), dtype=np.int32)
        left=np.full(len(palette),w,dtype=np.int32); right=np.full(len(palette),-1,dtype=np.int32)
        top=np.full(len(palette),h,dtype=np.int32); bottom=np.full(len(palette),-1,dtype=np.int32)
        np.minimum.at(left,flat_labels,xx.ravel()); np.maximum.at(right,flat_labels,xx.ravel())
        np.minimum.at(top,flat_labels,yy.ravel()); np.maximum.at(bottom,flat_labels,yy.ravel())
        bounds=list(zip(left,top,right+1,bottom+1)); del xx,yy,flat_labels
    all_regions = []
    serial=0; retained_vertices=0
    for ci, color in enumerate(palette):
        if cancelled and cancelled():raise ProcessingCancelled()
        if progress:progress(84+int(14*ci/max(1,len(palette))),'向量化色彩區域')
        x0,y0,x1,y1 = bounds[ci] if bounds is not None else (0,0,w,h)
        if x1<=x0 or y1<=y0: continue
        mask = (labels[y0:y1,x0:x1] == ci).astype(np.uint8) * 255
        contours, hierarchy = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if hierarchy is None:
            continue
        hierarchy = hierarchy[0]
        for ri, contour in enumerate(contours):
            area = float(cv2.contourArea(contour))
            if hierarchy[ri][3] != -1 or area < cfg["min_area"]:
                continue
            rings = []
            first_hole = int(hierarchy[ri][2])
            to_visit = [ri]
            hole = first_hole
            while hole != -1:
                to_visit.append(hole)
                hole = int(hierarchy[hole][0])
            for rind in to_visit:
                ring = cv2.approxPolyDP(contours[rind], cfg["epsilon"], True)[:, 0, :]
                if len(ring) >= 3:
                    scaled_ring = ring.astype(np.float64) + [int(x0),int(y0)]
                    if large_palette:
                        scaled_ring[:, 0] *= scale_x
                        scaled_ring[:, 1] *= scale_y
                    rings.append(scaled_ring.round(2).tolist())
            if rings:
                region={'color': color, 'rings': rings, 'area': round(area * scale_x * scale_y, 1)}
                # Keep only the largest regions; stable order on ties. Bound working geometry.
                count=sum(map(len,rings)); item=(region['area'],-serial,count,region); serial+=1
                if len(all_regions)<cfg['max_regions']:
                    heapq.heappush(all_regions,item); retained_vertices+=count
                elif item[:2]>all_regions[0][:2]:
                    removed=heapq.heapreplace(all_regions,item); retained_vertices+=count-removed[2]
                if retained_vertices>3_000_000: raise ValueError('色塊幾何過大，請降低精細度或解析度。')
    # Large layers must be drawn before the small details. Region cap is explicit.
    all_regions.sort(key=lambda item: item[:2], reverse=True)
    return [item[3] for item in all_regions], palette

def process_image(raw: bytes, cfg: Settings,
                  progress:Callable[[int,str],None]|None=None,
                  cancelled:Callable[[],bool]|None=None) -> dict[str, Any]:
    if cfg.color_detail not in ("smooth", "balanced", "fine", "ultra"):
        raise ValueError("色彩細節須為 smooth、balanced、fine 或 ultra。")
    if cfg.precision not in ("standard","ultra"):
        raise ValueError("未知曲線精細度。")
    if not 4 <= cfg.colors <= MAX_COLORS:
        raise ValueError("顏色數量須介於 4 到 4096。")
    if not 100 <= cfg.budget <= MAX_EQUATIONS:
        raise ValueError("方程式數量須介於 100 到 2,000,000,000。")
    if not 0.1 <= cfg.line_width <= 5:
        raise ValueError("線寬須介於 0.1 到 5。")
    if cfg.brush_finish not in ('classic','layered'):raise ValueError('未知筆觸模式。')
    if cfg.coverage not in ('adaptive', 'gradient', 'surface', 'mesh', 'hybrid', 'legacy'): raise ValueError('未知色彩覆蓋模式。')
    if cfg.curve_policy not in ('guarded','legacy') or cfg.stroke_style not in ('fixed','source'):raise ValueError('曲線設定無效。')
    if cfg.style not in ('none', 'starry','painterly'):
        raise ValueError('未知前處理風格。')
    for value, label in ((cfg.style_strength, '風格強度'), (cfg.style_simplify, '色彩簡化'), (cfg.style_glow, '星光暈染')):
        if not 0 <= int(value) <= 100:
            raise ValueError(f'{label} 必須介於 0 到 100。')
    if cancelled and cancelled():raise ProcessingCancelled()
    for value in (cfg.brush_density,cfg.brush_length,cfg.brush_swirl,cfg.brush_preserve):
        if type(value) is not int or not 0<=value<=100:raise ValueError('筆觸參數須為 0–100 整數。')
    if cfg.style=='painterly' and cfg.include_color and (cfg.colors==4 or cfg.coverage=='legacy'):raise ValueError('數學油畫請選 5 色以上與自適應色彩。')
    if progress:progress(2,'正在讀取圖片')
    rgb = read_image(raw, cfg.max_side)
    style_stats = {'source_style': 'none', 'source_style_label': '原圖直用'}
    if cfg.style != 'none':
        rgb, style_stats = apply_style(rgb, cfg, progress=progress, cancelled=cancelled)
    if cancelled and cancelled():raise ProcessingCancelled()
    if progress:progress(8,'正在偵測邊緣')
    strokes, stats = build_strokes(rgb, cfg, progress=progress, cancelled=cancelled)
    if cfg.style=='painterly':style_stats.update(source_style='painterly',source_style_label='星夜數學油畫',brush_density=cfg.brush_density,brush_length=cfg.brush_length,brush_swirl=cfg.brush_swirl,brush_preserve=cfg.brush_preserve,brush_finish=cfg.brush_finish)
    map_stats = {}
    coverage_stats = {}
    if cfg.include_color and cfg.colors == 4:
        if cfg.map_policy == "boundary":
            from boundary_map import generate
            fills, palette, map_stats = generate(rgb,progress,cancelled)
        elif cfg.map_policy == "legacy":
            fills, palette, map_stats = generate_four_color_map(
                rgb, detail="fine" if cfg.color_detail=="ultra" else cfg.color_detail, progress=progress, cancelled=cancelled)
        else:raise ValueError("未知地圖模式")
    elif cfg.include_color:
        if cfg.coverage in ('adaptive','gradient','surface','mesh','hybrid'):
            from adaptive_color import partition
            limit = {'smooth':1400,'balanced':3200,'fine':8500,'ultra':24000}[cfg.color_detail]
            brush_budget = limit*45//100 if cfg.style=='painterly' and cfg.style_strength and cfg.brush_density else 0
            base_budget = (limit-brush_budget) * 2 // 3
            fills, palette = build_fills(rgb, cfg.colors, cfg.color_detail, progress=progress, cancelled=cancelled, region_budget=limit-brush_budget-base_budget-1)
            if progress:progress(98,'建立完整覆蓋的自適應底層')
            if cfg.coverage=='mesh':
                from triangle_mesh import partition as mesh_partition
                base=mesh_partition(rgb,palette,base_budget,cancelled)
            else:
                base = partition(rgb, palette, base_budget, cancelled, gradient=cfg.coverage=='gradient',surface=cfg.coverage in ('surface','hybrid'))
            detail_candidates=len(fills);detail_skipped=0
            if cfg.coverage in ('surface','mesh','hybrid'):
                if progress:progress(98,'比較細節色塊與曲面重建誤差')
                if cfg.coverage=='hybrid':
                    fills,detail_skipped,baseline=select_detail_overlays(rgb,base,fills,cancelled,return_canvas=True)
                else:
                    fills,detail_skipped=select_detail_overlays(rgb,base,fills,cancelled)
            coverage_stats = {'coverage_mode':cfg.coverage,'gradient_regions':sum('gradient' in r for r in base),'surface_regions':sum('surface' in r for r in base),'mesh_regions':sum('triangle' in r for r in base),'base_regions':len(base),'detail_regions':len(fills),'detail_candidates':detail_candidates,'detail_work_skipped':detail_skipped, 'geometric_coverage':1.0}
            fills = base + fills
            if cfg.coverage=='hybrid':
                from hybrid_color import refine
                if progress:progress(98,'檢查局部三角網格的實際色彩誤差')
                patches,info=refine(rgb,baseline,limit-brush_budget-len(fills),cancelled)
                del baseline
                fills.extend(patches);coverage_stats.update(info);coverage_stats['mesh_regions']=len(patches)
            if brush_budget:
                from painterly import brush_regions
                if progress:progress(98,'生成向量油畫筆觸')
                fills.extend(brush_regions(rgb,brush_budget,cfg.style_strength,cfg.brush_density,cfg.brush_length,cfg.brush_swirl,cfg.brush_preserve,cancelled,finish=cfg.brush_finish))
            coverage_stats['brush_regions']=sum('brush' in f for f in fills)
            coverage_stats['gradient_regions']=sum('gradient' in f for f in fills)
            coverage_stats['brush_gradient_regions']=sum('brush' in f and 'gradient' in f for f in fills)
        else:
            fills, palette = build_fills(rgb, cfg.colors, cfg.color_detail, progress=progress, cancelled=cancelled)
            coverage_stats = {'coverage_mode':'legacy'}
    else:
        fills, palette = [], []
    if cancelled and cancelled():raise ProcessingCancelled()
    if progress:progress(99,'正在整理專案資料')
    h, w = rgb.shape[:2]
    stats.update({
        'filled_regions': len(fills),
        'palette_size': len(palette),
        'color_detail': cfg.color_detail,
        'requested_colors': cfg.colors,
        'color_region_limit': 8500 if cfg.colors==4 else (24000 if cfg.color_detail=='ultra' else 8500 if cfg.color_detail=='fine' else 3200 if cfg.color_detail=='balanced' else 1400),
        'precision': cfg.precision,
        'color_resolution': (map_stats.get('map_resolution') if cfg.colors==4 else [max(1,round(w*min(1,(1440 if cfg.color_detail=='ultra' else 480)/max(w,h)))),max(1,round(h*min(1,(1440 if cfg.color_detail=='ultra' else 480)/max(w,h))))] if cfg.colors>256 else [w,h]) if cfg.include_color else None,
        'analysis_size': [w, h],
        'color_regions_are_equations': False,
        'color_method': ('Verified four-color planar region adjacency map' if cfg.include_color and cfg.colors == 4
                         else 'Color quantization + vector polygons; separate from equations'),
        **coverage_stats,
        **style_stats,
        **map_stats,
    })
    return {'version': APP_VERSION, 'edition': 'mathline-web', 'width': w, 'height': h,
            'line_width': cfg.line_width, 'palette': palette,
            'strokes': strokes, 'fills': fills, 'stats': stats}

def _svg_poly_path(rings):
    result=[]
    for ring in rings:
        if len(ring)<3: continue
        result.append('M '+' L '.join(f'{_fmt(x)},{_fmt(y)}' for x,y in ring)+' Z')
    return ' '.join(result)


def to_svg(project:dict[str,Any], colored=True, include_lines=True) -> str:
    w,h=project['width'],project['height']
    p=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
       f'<rect width="{w}" height="{h}" fill="white"/>']
    if colored:
        for i,f in enumerate(project['fills']):
            if 'triangle' in f:
                from triangle_mesh import svg_cells
                for ring,color in svg_cells(f):
                    p.append(f'<path d="{_svg_poly_path([ring])}" fill="{color}" shape-rendering="crispEdges"/>')
                continue
            if 'surface' in f:
                from surface_models import svg_strips
                for j,(l,t,r,b,stops) in enumerate(svg_strips(f)):
                    gid=f's{i}_{j}'
                    tags=''.join(f'<stop offset="{k/(len(stops)-1):.6f}" stop-color="{c}"/>' for k,c in enumerate(stops))
                    p.append(f'<defs><linearGradient id="{gid}" x1="0%" x2="100%" y1="0%" y2="0%" color-interpolation="sRGB">{tags}</linearGradient></defs>')
                    p.append(f'<rect x="{_fmt(l)}" y="{_fmt(t)}" width="{_fmt(r-l)}" height="{_fmt(b-t)}" fill="url(#{gid})" shape-rendering="crispEdges"/>')
                continue
            d=_svg_poly_path(f['rings'])
            fill=escape(f['color'])
            if 'gradient' in f:
                g=f['gradient']; a,b=g['start']; c,e=g['end']; c0,c1=map(escape,g['colors'])
                p.append(f'<defs><linearGradient id="g{i}" gradientUnits="userSpaceOnUse" x1="{_fmt(a)}" y1="{_fmt(b)}" x2="{_fmt(c)}" y2="{_fmt(e)}" color-interpolation="sRGB"><stop offset="0" stop-color="{c0}"/><stop offset="1" stop-color="{c1}"/></linearGradient></defs>')
                fill=f'url(#g{i})'
            crisp=' shape-rendering="crispEdges"' if project['stats'].get('map_geometry')=='shared_grid_v1' else ''
            if d: p.append(f'<path d="{d}" fill="{fill}" fill-rule="evenodd"{crisp}/>')
    for s in (project['strokes'] if include_lines else []):
        pts=s['points']
        if len(pts)<2: continue
        path='M '+' L '.join(f'{_fmt(x)},{_fmt(y)}' for x,y in pts)
        title=escape(s['formula'])
        p.append(f'<path d="{path}" fill="none" stroke="{escape(s.get("color","#27272a"))}" stroke-width="{_fmt(s.get("width",project["line_width"]))}" stroke-linecap="round" stroke-linejoin="round"><title>{title}</title></path>')
    p.append('</svg>')
    return '\n'.join(p)


def export_dimensions(project: dict[str, Any], scale: int) -> tuple[int, int]:
    """Validate export sizes instead of silently downsampling or OOMing."""
    if not isinstance(scale, int) or scale not in (1, 2, 3, 4):
        raise ValueError('PNG 輸出倍率必須是 1、2、3、4。')
    w, h = int(project['width'])*scale, int(project['height'])*scale
    if max(w, h) > MAX_EXPORT_SIDE or w*h > MAX_EXPORT_PIXELS:
        raise ValueError(f'輸出尺寸 {w} × {h} 超過上限（邊長 8192 px／總像素 4800 萬），請降低倍率或分析尺寸。')
    return w, h


def paint_fill(canvas, region, scale=1, reference=None):
    """Draw generated geometry; optional MAE gate for constant detail overlays."""
    h,w=canvas.shape[:2]
    if 'triangle' in region:
        from triangle_mesh import paint
        paint(canvas,region,scale)
        return True
    if 'surface' in region:
        from surface_models import paint_surface
        paint_surface(canvas,region,scale)
        return True
    rings = region['rings']
    if not rings or len(rings[0]) < 3:
        return False
    outer = np.rint(np.asarray(rings[0])*scale).astype(np.int32)
    left = max(0, int(outer[:, 0].min()))
    right = min(w, int(outer[:, 0].max())+2)
    top = max(0, int(outer[:, 1].min()))
    bottom = min(h, int(outer[:, 1].max())+2)
    if left >= right or top >= bottom:
        return False
    mask = np.zeros((bottom-top, right-left), dtype=np.uint8)
    offset = np.array([left, top], dtype=np.int32)
    for j, ring in enumerate(rings):
        coords = np.rint(np.asarray(ring)*scale).astype(np.int32)-offset
        if len(coords) >= 3:
            cv2.fillPoly(mask, [coords], 255 if j == 0 else 0)
    color = np.array([int(region['color'][i:i+2], 16) for i in (1, 3, 5)], dtype=np.uint8)
    roi = canvas[top:bottom, left:right]
    if 'gradient' in region:
        g=region['gradient']; a=np.asarray(g['start'])*scale; b=np.asarray(g['end'])*scale; d=b-a
        colors=np.array([[int(c[i:i+2],16) for i in (1,3,5)] for c in g['colors']],dtype=np.float32)
        denom=max(float(d@d),1e-12)
        xx=np.arange(left,right,dtype=np.float32)+.5
        for off in range(0,bottom-top,128):
            end=min(bottom-top,off+128); yy=np.arange(top+off,top+end,dtype=np.float32)+.5
            u=np.clip(((xx[None,:]-a[0])*d[0]+(yy[:,None]-a[1])*d[1])/denom,0,1)
            pixels=np.rint(colors[0]+u[:,:,None]*(colors[1]-colors[0])).astype(np.uint8)
            m=mask[off:end]>0;roi[off:end][m]=pixels[m]
    else:
        if reference is not None:
            # Compare actual sequential PNG pixel error, using bounded row chunks.
            delta=0
            for off in range(0,bottom-top,128):
                end=min(bottom-top,off+128);m=mask[off:end]>0
                if not m.any():continue
                src=reference[top+off:top+end,left:right][m].astype(np.int16)
                old=roi[off:end][m].astype(np.int16)
                delta+=int(np.abs(src-color.astype(np.int16)).sum(dtype=np.int64))-int(np.abs(src-old).sum(dtype=np.int64))
            if delta>=0:return False
        roi[mask > 0] = color
    return True


def select_detail_overlays(rgb,base,details,cancelled=None,return_canvas=False):
    canvas=np.full_like(rgb,255)
    for i,f in enumerate(base):
        if i%128==0 and cancelled and cancelled():raise ProcessingCancelled()
        paint_fill(canvas,f)
    h,w=rgb.shape[:2];work=0;kept=[];skipped=0
    for i,f in enumerate(details):
        if i%128==0 and cancelled and cancelled():raise ProcessingCancelled()
        p=np.asarray(f['rings'][0]);area=(min(w,math.ceil(p[:,0].max())+2)-max(0,math.floor(p[:,0].min())))*(min(h,math.ceil(p[:,1].max())+2)-max(0,math.floor(p[:,1].min())))
        if work+area>40*w*h:skipped+=1;continue
        work+=area
        if paint_fill(canvas,f,reference=rgb):kept.append(f)
    return (kept,skipped,canvas) if return_canvas else (kept,skipped)


def to_png(project: dict[str, Any], colored: bool = True, scale: int = 1,
           include_lines: bool = True) -> bytes:
    """Rasterize generated vectors at selected resolution, never source pixels.

    Allocate a small bounding-box mask for each color region instead of allocating
    a full-size mask thousands of times, which is critical for high-resolution art.
    """
    w, h = export_dimensions(project, scale)
    canvas = np.full((h, w, 3), 255, dtype=np.uint8)
    if colored and project['stats'].get('map_geometry')=='shared_grid_v1':
        from map_topology import geometry_grid,paint_grid
        grid=geometry_grid(project['fills'],project['width'],project['height'],project['stats']['map_resolution'])
        paint_grid(canvas,grid,project['fills'])
    elif colored:
        for region in project['fills']:paint_fill(canvas,region,scale)
    if include_lines:
        for stroke in project['strokes']:
            coords = np.rint(np.asarray(stroke['points'])*scale).astype(np.int32)
            if len(coords) >= 2:
                color=stroke.get('color','#27272a'); rgb=tuple(int(color[i:i+2],16) for i in (1,3,5))
                cv2.polylines(canvas, [coords], False, rgb,
                              max(1, round(stroke.get('width',project['line_width'])*scale)), cv2.LINE_AA)
    stream = io.BytesIO()
    Image.fromarray(canvas, 'RGB').save(stream, format='PNG', optimize=True)
    return stream.getvalue()

def to_equations(project:dict[str,Any]) -> str:
    header=(f'MathLine Studio {APP_VERSION} — 數學曲線清單\n'
            f'尺寸: {project["width"]} × {project["height"]}\n'
            f'方程式數量: {len(project["strokes"])}\n'
            f'備註: 所有線條由擬合方程式評估繪製；彩色色塊是獨立的量化多邊形，不是方程式。\n\n')
    surface_lines=[f'色彩曲面 {i}: C(u,v)=a+b*u+c*v+d*u^2+e*u*v+f*v^2; u,v∈[-1,1]; RGB={f["surface"]["coeff"]}; rect={f["rings"][0]}' for i,f in enumerate(project['fills'],1) if 'surface' in f]
    mesh_lines=[f'三角色彩 {i}: C=λ0*C0+λ1*C1+λ2*C2; λ0+λ1+λ2=1; vertices={f["rings"][0]}; RGB={f["triangle"]["colors"]}' for i,f in enumerate(project['fills'],1) if 'triangle' in f]
    brush_lines=[f'筆觸 {i}: B(t)=(1-t)^2 P0+2(1-t)t P1+t^2 P2; 0≤t≤1; P={f["brush"]["control"]}' for i,f in enumerate(project['fills'],1) if 'brush' in f]
    return header+'\n'.join(f'{i:05d}. [{s["type"]}] {s["formula"]}   [RMS {s["rms"]}px]' for i,s in enumerate(project['strokes'],1))+'\n'+('\n數學油畫筆觸（不計入輪廓方程式）\n'+'\n'.join(brush_lines)+'\n' if brush_lines else '')+('\n二次色彩曲面（RGB 係數，不計入輪廓方程式）\n'+'\n'.join(surface_lines)+'\n' if surface_lines else '')+('\n三角網格重心座標色彩\n'+'\n'.join(mesh_lines)+'\n' if mesh_lines else '')
