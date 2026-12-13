"""Transport-independent browser boundary. No network, no disk persistence."""
from __future__ import annotations
import io, json, math, zipfile, stat
from pathlib import PurePosixPath
from engine import Settings, process_image, to_png, to_svg, to_equations
from project_io import load_project_bytes
from version import APP_VERSION, WEB_IMAGE_FORMATS
from image_guard import guarded_image

from web_limits import PROFILES, GLOBAL
MIB = 1024**2
MAX_JSON = GLOBAL['json_mib'] * MIB
MAX_SIDE = PROFILES['research']['size']
MAX_CURVES = PROFILES['research']['budget']
MAX_PALETTE = PROFILES['research']['colors']
MAX_VERTICES = GLOBAL['vertices']
MAX_PNG_PIXELS = GLOBAL['png_pixels']
MAX_BATCH_OUTPUT = GLOBAL['batch_output_mib'] * MIB

def profile(params):
    if not isinstance(params, dict): raise ValueError('參數格式無效。')
    name=params.get('profile','student')
    if not isinstance(name,str) or name not in PROFILES: raise ValueError('未知的使用模式。')
    return PROFILES[name]

def settings(params):
    limits=profile(params)
    def integer(key, default, lo, hi):
        x = params.get(key, default)
        if type(x) not in (int, float) or not math.isfinite(x) or int(x) != x or not lo <= x <= hi:
            raise ValueError(f'{key} 超出網頁版允許範圍 ({lo}–{hi})。')
        return int(x)
    mode = params.get('mode', 'edges'); detail = params.get('detail', 'balanced')
    if mode not in ('edges','ink','hybrid','color_edges') or detail not in ('smooth','balanced','fine','ultra'):
        raise ValueError('不支援的分析模式。')
    precision=params.get('precision','standard')
    if precision not in ('standard','ultra') or (params.get('profile','student')!='research' and (precision=='ultra' or detail=='ultra')): raise ValueError('極致精細度僅限研究模式。')
    width = params.get('line_width', 1.05)
    if type(width) not in (int,float) or not math.isfinite(width) or not .1 <= width <= 5:
        raise ValueError('線寬超出範圍。')
    colored = params.get('colored', True)
    if type(colored) is not bool: raise ValueError('色彩開關無效。')
    map_policy=params.get('map_policy','legacy')
    if map_policy not in ('legacy','boundary'):raise ValueError('地圖辨識模式無效。')
    coverage=params.get('coverage','adaptive')
    if coverage not in ('adaptive','gradient','surface','mesh','hybrid','legacy'): raise ValueError('色彩覆蓋模式無效。')
    curve_policy=params.get('curve_policy','guarded');stroke_style=params.get('stroke_style','fixed')
    if curve_policy not in ('guarded','legacy') or stroke_style not in ('fixed','source'):raise ValueError('曲線設定無效。')
    style = params.get('style', 'none')
    if style not in ('none', 'starry','painterly'): raise ValueError('前處理風格無效。')
    finish=params.get('brush_finish','classic')
    if finish not in ('classic','layered'):raise ValueError('筆觸模式無效。')
    return Settings(budget=integer('budget', 1800, 100, limits['budget']), max_side=integer('size',850,256,limits['size']),
        mode=mode,threshold=integer('threshold',80,20,200),colors=integer('colors',24,4,limits['colors']),
        color_detail=detail,include_color=colored,min_contour=integer('min_contour',9,4,35),line_width=width,precision=precision,
        map_policy=map_policy,coverage=coverage,curve_policy=curve_policy,stroke_style=stroke_style,style=style,style_strength=integer('style_strength',65,0,100),style_simplify=integer('style_simplify',55,0,100),style_glow=integer('style_glow',45,0,100),brush_density=integer('brush_density',75,0,100),brush_length=integer('brush_length',45,0,100),brush_swirl=integer('brush_swirl',60,0,100),brush_preserve=integer('brush_preserve',85,0,100),brush_finish=finish)

def bounded(project):
    if max(project['width'],project['height']) > MAX_SIDE or len(project['strokes']) > MAX_CURVES or len(project['palette']) > MAX_PALETTE or len(project['fills']) > 24000:
        raise ValueError('專案超出網頁版上限，請使用桌面版或較小的設定。')
    if any(len(f['rings'])>8192 or any(len(r)>100000 for r in f['rings']) for f in project['fills']):
        raise ValueError('單一色塊輪廓過於複雜，請降低細節。')
    vertices = sum(len(s['points']) for s in project['strokes']) + sum(len(r) for f in project['fills'] for r in f['rings'])
    if vertices > MAX_VERTICES: raise ValueError('專案幾何資料過大，請降低細節。')
    return project

def encode(p):
    data=json.dumps(p,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode('utf-8')
    if len(data)>MAX_JSON: raise ValueError('專案超出 96 MiB。')
    return data

def validate_image(raw, params):
    from PIL import Image
    limits=profile(params)
    if not raw or len(raw)>limits['file_mib']*MIB: raise ValueError(f"圖片不得超過 {limits['file_mib']} MiB。")
    try:
        safe, _ = guarded_image(raw)
        with Image.open(io.BytesIO(safe), formats=WEB_IMAGE_FORMATS) as im:
            if im.format not in WEB_IMAGE_FORMATS: raise ValueError('僅支援 JPG、PNG、WebP、BMP。')
            if max(im.width, im.height)>16384: raise ValueError('圖片單邊不得超過 16,384 像素。')
            if getattr(im,'n_frames',1)!=1: raise ValueError('僅接受單張靜態圖片。')
            if im.width*im.height > limits['source_pixels']: raise ValueError(f"圖片不得超過 {limits['source_pixels']//10000} 萬像素。")
    except (OSError, Image.DecompressionBombError) as exc: raise ValueError('圖片無效或過大。') from exc
    return settings(params)

def analyze(raw, params, progress=None):
    return bounded(process_image(raw,validate_image(raw,params),progress=progress))

def load(raw):
    if not raw or len(raw)>MAX_JSON: raise ValueError('專案不得超過 96 MiB。')
    return bounded(load_project_bytes(raw))

def batch(raw, params, progress=None):
    limits=profile(params)
    max_file=limits['file_mib']*MIB
    if not raw or len(raw)>max_file: raise ValueError(f"ZIP 不得超過 {limits['file_mib']} MiB。")
    out=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src:
        infos=src.infolist()
        if len(infos)>128: raise ValueError('ZIP 項目過多。')
        items=[]; seen=set()
        for e in infos:
            p=PurePosixPath(e.filename.replace('\\','/'))
            if p.is_absolute() or '..' in p.parts or ':' in e.filename or e.flag_bits & 1 or stat.S_ISLNK(e.external_attr >> 16): raise ValueError('ZIP 路徑、連結或加密格式不允許。')
            if e.is_dir() or e.filename.startswith('__MACOSX/'): continue
            name=p.as_posix().casefold()
            if name in seen: raise ValueError('ZIP 含重複檔案路徑。')
            seen.add(name)
            if p.suffix.lower() in ('.jpg','.jpeg','.png','.webp','.bmp'): items.append(e)
        if not 1<=len(items)<=limits['batch'] or sum(e.file_size for e in items)>limits['batch_mib']*MIB or any(e.file_size>max_file for e in items):
            raise ValueError(f"ZIP 僅允許 1–{limits['batch']} 張圖片，解壓合計不超過 {limits['batch_mib']} MiB。")
        with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED) as dst:
            for i,e in enumerate(items):
                def step(n,msg):
                    if progress: progress(int((i+n/100)*99/len(items)),f'{i+1}/{len(items)}：{msg}')
                with src.open(e) as entry:
                    payload=entry.read(max_file+1)
                if len(payload)>max_file or len(payload)!=e.file_size: raise ValueError('ZIP 解壓資料大小異常。')
                p=analyze(payload,params,step)
                del payload
                dst.writestr(f'image_{i+1:02}.svg',to_svg(p))
                dst.writestr(f'image_{i+1:02}_equations.txt',to_equations(p))
                if out.tell()>MAX_BATCH_OUTPUT: raise ValueError('批次輸出過大。')
    if out.tell()>MAX_BATCH_OUTPUT: raise ValueError('批次輸出過大。')
    return out.getvalue()

def tablet_project(raw, params):
    if params.get('profile')=='tablet' and len(raw)>16*MIB:raise ValueError('平板專案上限 16 MiB。')
    p=load(raw)
    if params.get('profile')=='tablet' and (max(p['width'],p['height'])>850 or len(p['strokes'])>2500 or len(p['fills'])>8500 or len(p['palette'])>128):raise ValueError('專案超出平板模式上限。')
    return p

def dispatch(op, raw, params, progress=None):
    profile(params)  # validate even for load/export
    if op=='analyze': return encode(analyze(raw,params,progress))
    if op=='compare':
        from model_lab import analyze_contour
        cfg=validate_image(raw,params)
        if params.get('profile')!='research': raise ValueError('模型比較需研究模式。')
        i,j=params.get('contour',1),params.get('segment',1)
        if type(i) is not int or type(j) is not int or not 1<=i<=12000 or not 1<=j<=10: raise ValueError('輪廓或片段編號無效。')
        if progress:progress(15,'重新擷取原始輪廓並比較數學模型')
        return json.dumps(analyze_contour(raw,cfg,i,j),allow_nan=False,ensure_ascii=False).encode('utf-8')
    if op=='quality':
        from quality_lab import compare
        # Framed bytes: uint32 LE source length, source bytes, project JSON.
        lim=profile(params)
        if len(raw)<5 or len(raw)>4+lim['file_mib']*MIB+MAX_JSON:raise ValueError('品質分析資料超過上限。')
        n=int.from_bytes(raw[:4],'little')
        if not 0<n<=lim['file_mib']*MIB or 4+n>=len(raw):raise ValueError('品質分析資料格式錯誤。')
        size=params.get('source_size')
        if type(size) is not int or not 256<=size<=lim['size']:raise ValueError('原圖分析尺寸超過本模式上限。')
        source=raw[4:4+n];validate_image(source,{'profile':params.get('profile','student'),'size':size})
        p=tablet_project(raw[4+n:],params)
        if max(p['width'],p['height'])>lim['size'] or len(p['strokes'])>lim['budget'] or len(p['palette'])>lim['colors']:raise ValueError('專案超過本模式上限，請選擇生成時的模式或重新生成。')
        return encode(compare(source,p,size,params.get('profile','student'),params.get('view'),progress))
    if op=='load': return encode(tablet_project(raw,params))
    if op=='batch': return batch(raw,params,progress)
    if op=='export':
        p=tablet_project(raw,params); fmt=params.get('format'); color=params.get('color'); lines=params.get('lines')
        if type(color) is not bool or type(lines) is not bool: raise ValueError('匯出選項無效。')
        if fmt=='json': return encode(p)
        if fmt=='txt': return to_equations(p).encode('utf-8')
        if fmt=='svg': return to_svg(p,color,lines).encode('utf-8')
        if fmt=='png':
            scale=params.get('scale',1)
            if type(scale) is not int or (params.get('profile')=='tablet' and scale>2) or scale not in (1,2,3,4) or (p['width']*p['height']*scale**2>MAX_PNG_PIXELS or max(p['width'],p['height'])*scale>GLOBAL['png_side']):
                raise ValueError('PNG 超過網頁版像素或邊長上限。')
            return to_png(p,color,scale,lines)
    raise ValueError('不支援的操作。')
