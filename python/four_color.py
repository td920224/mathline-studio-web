"""Four-color theorem-inspired region-map coloring.

The image is partitioned into *connected* regions.  The dual adjacency graph
only includes shared horizontal/vertical pixel edges, not corner contacts.
The resulting assignment is independently checked against every graph edge.

Four-color theorem: every planar region map has a proper coloring using at
most four colors.  This is a CARTOGRAPHIC option, not photo-accurate color
reconstruction; a photo represented with only four colors cannot preserve its
original colors.  The source labels are retained as a valid seed/fallback
because connected components of a 4-label segmentation are properly colored
by their initial labels.  No incorrect coloring is ever returned.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Callable

import cv2
import numpy as np
from PIL import Image

MAP_MAX_SIDE = 840  # Color-region topology only; mathematical outline is unchanged.
MAP_MAX_REGIONS = 50_000
_MAP_PALETTE_FALLBACK = [(223, 126, 65), (76, 136, 182), (107, 171, 119), (172, 113, 164)]


def regions_and_graph(labels: np.ndarray) -> tuple[np.ndarray, dict[int, set[int]], dict[int, int]]:
    """4-connected region labels + dual graph using shared edges only."""
    if labels.ndim != 2 or labels.dtype != np.uint8:
        raise ValueError('Expected a 2D uint8 category map.')
    regions = np.full(labels.shape, -1, dtype=np.int32)
    preferred: dict[int, int] = {}
    next_region = 0
    for label in np.unique(labels):
        count, subregions = cv2.connectedComponents(
            (labels == label).astype(np.uint8), connectivity=4, ltype=cv2.CV_32S
        )
        count -= 1
        if next_region + count > MAP_MAX_REGIONS:
            raise ValueError('四色地圖區域過多，請改選較簡單圖片或較低解析度。')
        active = subregions > 0
        regions[active] = subregions[active] + (next_region - 1)
        for region in range(next_region, next_region + count):
            preferred[region] = int(label)
        next_region += count
    if np.any(regions < 0):
        raise RuntimeError('Region segmentation left unassigned pixels.')
    graph = {region: set() for region in range(next_region)}
    n = next_region
    # Horizontal and vertical shared pixel edges ONLY. Do not use diagonal
    # contacts: meeting at a point is not geographical adjacency.
    for a, b in ((regions[:, :-1], regions[:, 1:]),
                 (regions[:-1, :], regions[1:, :])):
        mask = a != b
        if not np.any(mask):
            continue
        left = a[mask].astype(np.int64)
        right = b[mask].astype(np.int64)
        low = np.minimum(left, right)
        high = np.maximum(left, right)
        codes = np.unique(low * n + high)
        for code in codes:
            u, v = divmod(int(code), n)
            graph[u].add(v)
            graph[v].add(u)
    return regions, graph, preferred


def validate_coloring(graph: Mapping[int, set[int]], coloring: Mapping[int, int]) -> int:
    conflicts = 0
    for u, neighbors in graph.items():
        if u not in coloring or coloring[u] not in (0, 1, 2, 3):
            raise ValueError('未完成四種顏色的區域配置。')
        for v in neighbors:
            if v not in coloring or coloring[v] not in (0, 1, 2, 3):
                raise ValueError('鄰接圖有未完成的區域配置。')
            if coloring[u] == coloring[v] and u < v:
                conflicts += 1
    return conflicts


def four_color_graph(graph: Mapping[int, set[int]],
                     preferred: Mapping[int, int] | None = None) -> dict[int, int]:
    """DSATUR-style four-coloring with bounded exact search if greedy fails.

    For image segmentation, initial labels are already a verified 4-color seed.
    They are preferred so that the result is deterministic and never fails on
    the image's valid planar map. For standalone maps without a seed, we do
    backtracking search; if resource limits are hit, raise instead of silently
    permitting color conflicts.
    """
    nodes = sorted(graph)
    if not nodes:
        return {}
    if preferred is not None:
        if set(preferred) != set(graph) or any(not 0 <= c <= 3 for c in preferred.values()):
            raise ValueError('起始地圖色彩配置不完整。')
        if validate_coloring(graph, preferred) != 0:
            raise ValueError('起始地圖相鄰區域同色。')
    colors: dict[int, int] = {}
    saturation = {n: set() for n in nodes}
    degrees = {n: len(graph[n]) for n in nodes}
    # Deterministic saturation-first order. Valid preferences are tried before
    # other colors, preserving the source map's nearest-color approximation.
    def vertex() -> int:
        return max((v for v in nodes if v not in colors),
                   key=lambda v: (len(saturation[v]), degrees[v], -v))

    if preferred is not None:
        # Seed is already validated above. Do not perform O(V²) DSATUR just
        # to return the same colors; the standalone unseeded solver remains.
        return dict(preferred)

    if len(nodes) > 250:
        raise ValueError('大型地圖請提供已驗證的四色初始配置。')
    remaining_attempts = 100_000

    def solve() -> bool:
        nonlocal remaining_attempts
        if len(colors) == len(nodes):
            return True
        remaining_attempts -= 1
        if remaining_attempts < 0:
            raise ValueError('四色著色搜尋超出計算預算。')
        v = vertex()
        used = saturation[v]
        for c in range(4):
            if c in used:
                continue
            colors[v] = c
            changed = []
            for neighbor in graph[v]:
                if c not in saturation[neighbor]:
                    saturation[neighbor].add(c)
                    changed.append(neighbor)
            if solve():
                return True
            del colors[v]
            for neighbor in changed:
                saturation[neighbor].remove(c)
        return False

    if not solve():
        raise ValueError('此區域鄰接圖無法使用四種顏色正確著色。')
    assert validate_coloring(graph, colors) == 0
    return colors


def generate_four_color_map(rgb: np.ndarray, *, detail: str,
                            progress: Callable[[int, str], None] | None = None,
                            cancelled: Callable[[], bool] | None = None
                            ) -> tuple[list[dict], list[str], dict]:
    """Color connected map regions with 4 map colors; outline engine untouched."""
    if detail not in {'smooth', 'balanced', 'fine'}:
        raise ValueError('未知的色彩細節模式。')
    h, w = rgb.shape[:2]
    scale = min(1.0, MAP_MAX_SIDE / max(h, w))
    mw, mh = max(1, round(w * scale)), max(1, round(h * scale))
    work = cv2.resize(rgb, (mw, mh), interpolation=cv2.INTER_AREA) if scale < 1 else rgb
    if cancelled and cancelled():
        raise _cancelled()
    if progress:
        progress(72, '四色定理：建立地圖區域（共邊判定）')
    # For white-background drawings, reserve a background color instead of
    # wasting three of the four palette entries on almost-identical whites.
    # This is strictly a color-layer change; the baseline outline fitting
    # stays untouched.
    white_mask = np.all(work >= 247, axis=2)
    reserve_white = float(white_mask.mean()) >= 0.25 and np.count_nonzero(~white_mask) >= 9
    if reserve_white:
        foreground = work[~white_mask].reshape(1, -1, 3)
        quantized = Image.fromarray(foreground).quantize(
            colors=3, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
        labels = np.zeros((mh, mw), dtype=np.uint8)
        labels[~white_mask] = np.asarray(quantized, dtype=np.uint8).reshape(-1) + 1
        raw = quantized.getpalette() or []
        used_rgb = [(255, 255, 255)] + [tuple(raw[i*3:i*3+3]) if len(raw)>=i*3+3 else None
                                        for i in range(3)]
    else:
        quantized = Image.fromarray(work).quantize(
            colors=4, method=Image.Quantize.MEDIANCUT,
            dither=Image.Dither.NONE)
        labels = np.asarray(quantized, dtype=np.uint8).copy()
        raw = quantized.getpalette() or []
        used_rgb = [tuple(raw[i*3:i*3+3]) if len(raw)>=i*3+3 else None
                    for i in range(4)]
    median = {'smooth': 5, 'balanced': 3, 'fine': 1}[detail]
    if median > 1: labels = cv2.medianBlur(labels, median)
    regions, graph, initial = regions_and_graph(labels)
    if cancelled and cancelled():
        raise _cancelled()
    coloring = four_color_graph(graph, preferred=initial)
    conflicts = validate_coloring(graph, coloring)
    if conflicts:
        raise RuntimeError('四色著色鄰接檢查未通過。')
    # A low-contrast photo can create four near-white quantization centers.
    # Keep image-derived colors where visibly distinct; otherwise substitute
    # legible cartographic colors. This mode prioritizes adjacency over fidelity.
    chosen = []
    def lab_color(c):
        return cv2.cvtColor(np.uint8([[c]]), cv2.COLOR_RGB2LAB)[0, 0].astype(float)
    def color_gap(candidate, previous):
        value = lab_color(candidate)
        return min((float(np.linalg.norm(value - lab_color(p))) for p in previous),
                   default=float('inf'))
    for item in used_rgb:
        if item is not None and color_gap(item, chosen) >= 34:
            chosen.append(item)
        else:
            chosen.append(max(_MAP_PALETTE_FALLBACK,
                              key=lambda candidate: color_gap(candidate, chosen)))
    palette = ['#%02x%02x%02x' % tuple(c) for c in chosen]
    # Only 4 entries. A lookup table avoids per-component pixel loops.
    lut = np.array([coloring[i] for i in range(len(coloring))], dtype=np.uint8)
    output_labels = lut[regions]
    from map_topology import vectorize, audit_geometry
    if progress:progress(85, '四色定理：建立精確共用格網邊界')
    fills = vectorize(regions, coloring, palette, w, h, cancelled)
    if progress:progress(95, '四色定理：獨立檢查向量覆蓋及鄰接')
    _, audit = audit_geometry(fills,palette,w,h,[mw,mh],expected=regions)
    if progress:progress(98, '四色定理：幾何與鄰接驗證通過')
    return fills, palette, {
        'color_mode':'four_color_map', 'map_white_background_reserved':bool(reserve_white),
        'map_note':'Exact shared grid-cell geometry; adjacency by edges only; quantized segmentation, not semantic map recognition',
        **audit,
    }


def _cancelled():
    # Delay circular import until cancellation is actually requested.
    from engine import ProcessingCancelled
    return ProcessingCancelled()
