"""Bounded container filtering before Pillow. Not a codec security patch.
Only read an inline orientation SHORT from the first bounded EXIF IFD.
"""
import re, struct, zlib
from version import MAX_UPLOAD_BYTES, MAX_SOURCE_PIXELS
MAX_PARTS = 65536
PNG_SIG = b'\x89PNG\r\n\x1a\n'

def invalid():
    raise ValueError('圖片容器格式無效或中繼資料超出安全限制。')

def dimensions(w,h):
    if not (1<=w<=16384 and 1<=h<=16384):
        raise ValueError("圖片尺寸無效，單邊不得超過 16,384 像素。")
    if w*h>MAX_SOURCE_PIXELS: raise ValueError("圖片像素過多，請先縮小。")

def orientation(data):
    data=data[:65536]
    if data.startswith(b'Exif\0\0'): data=data[6:]
    if len(data)<8 or data[:2] not in (b'II',b'MM'): return 1
    endian='<' if data[:2]==b'II' else '>'
    magic, off=struct.unpack_from(endian+'HI',data,2)
    if magic!=42 or off<8 or off+2>len(data): return 1
    n=struct.unpack_from(endian+'H',data,off)[0]
    if n>256 or off+2+12*n+4>len(data): return 1
    for i in range(n):
        at=off+2+i*12
        tag,typ,count=struct.unpack_from(endian+'HHI',data,at)
        if tag==274 and typ==3 and count==1:
            value=struct.unpack_from(endian+'H',data,at+8)[0]
            return value if 1<=value<=8 else 1
    return 1

def png(raw):
    out=bytearray(PNG_SIG); pos=8; orient=1; seen_exif=False; seen_idat=False; ended_idat=False; seen_palette=False; seen_trns=False; color=None; depth=None; palette_entries=0
    for i in range(MAX_PARTS):
        if pos+12>len(raw): invalid()
        n=int.from_bytes(raw[pos:pos+4],'big'); end=pos+12+n
        if end>len(raw): invalid()
        kind=raw[pos+4:pos+8]; data=memoryview(raw)[pos+8:end-4]
        if not re.fullmatch(rb'[A-Za-z]{4}',kind): invalid()
        if i==0 and (kind!=b'IHDR' or n!=13): invalid()
        if i and kind==b'IHDR': invalid()
        if kind==b'IHDR':
            w,h,depth,color,compression,filtering,interlace=struct.unpack('>IIBBBBB',data)
            dimensions(w,h)
            if depth not in {0:(1,2,4,8,16),2:(8,16),3:(1,2,4,8),4:(8,16),6:(8,16)}.get(color,()) or compression or filtering or interlace not in (0,1): invalid()
        if kind==b'PLTE':
            if seen_palette or seen_trns or seen_idat or color in (0,4) or n<3 or n>768 or n%3: invalid()
            palette_entries=n//3
            if color==3 and palette_entries>2**depth: invalid()
            seen_palette=True
        if kind==b'tRNS':
            if seen_trns or seen_idat or color not in (0,2,3): invalid()
            if (color==0 and n!=2) or (color==2 and n!=6) or (color==3 and (not seen_palette or not 1<=n<=palette_entries)): invalid()
            seen_trns=True
        if kind==b'IDAT':
            if ended_idat or (color==3 and not seen_palette): invalid()
        elif seen_idat: ended_idat=True
        if kind in (b'acTL',b'fcTL',b'fdAT'): raise ValueError('僅接受單張靜態圖片。')
        if kind==b'eXIf' and not seen_exif:
            orient=orientation(bytes(data[:65536])); seen_exif=True
        if kind in (b'IHDR',b'PLTE',b'IDAT',b'IEND',b'tRNS'):
            if zlib.crc32(data,zlib.crc32(kind))!=int.from_bytes(raw[end-4:end],'big'): invalid()
            out.extend(memoryview(raw)[pos:end])
        elif not (kind[0]&32): invalid()
        if kind==b'IDAT': seen_idat=True
        if kind==b'IEND':
            if n or not seen_idat or end!=len(raw): invalid()
            return bytes(out),orient
        pos=end
    invalid()

def jpeg(raw):
    out=bytearray(b'\xff\xd8'); pos=2; orient=1; seen_exif=False; scan=False; seen_scan=False
    # Single FF + marker: linear search. Stuffed/restart bytes remain in scan.
    marker=re.compile(rb'\xff[^\xff\x00\xd0-\xd7]')
    for _ in range(MAX_PARTS):
        if scan:
            match=marker.search(raw,pos)
            if not match: invalid()
            start=match.start()
            while start>pos and raw[start-1]==255: start-=1
            out.extend(memoryview(raw)[pos:start]); pos=start; scan=False
        if pos>=len(raw) or raw[pos]!=255: invalid()
        start=pos
        while pos<len(raw) and raw[pos]==255: pos+=1
        if pos>=len(raw): invalid()
        code=raw[pos]; pos+=1
        if code==0xd9:
            if not seen_scan or pos!=len(raw): invalid()
            out.extend(b'\xff\xd9'); return bytes(out),orient
        if code in (0,0xd8,1) or 0xd0<=code<=0xd7 or pos+2>len(raw): invalid()
        n=int.from_bytes(raw[pos:pos+2],'big'); end=pos+n
        if n<2 or end>len(raw): invalid()
        data=memoryview(raw)[pos+2:end]
        if code==0xe1 and not seen_exif and bytes(data[:6])==b'Exif\0\0':
            orient=orientation(bytes(data)); seen_exif=True
        keep_app=(code==0xe0 and bytes(data[:5])==b'JFIF\0' and len(data)==14 and bytes(data[-2:])==b'\0\0') or (code==0xee and bytes(data[:5])==b'Adobe' and len(data)==12)
        if keep_app or not (0xe0<=code<=0xef or code==0xfe): out.extend(memoryview(raw)[start:end])
        pos=end
        if code==0xda: scan=True; seen_scan=True
    invalid()

def webp(raw):
    if len(raw)<12 or int.from_bytes(raw[4:8],'little')+8!=len(raw): invalid()
    out=bytearray(b'RIFF\0\0\0\0WEBP'); pos=12; orient=1; seen_exif=False; image=False
    for _ in range(MAX_PARTS):
        if pos==len(raw):
            if not image: invalid()
            out[4:8]=(len(out)-8).to_bytes(4,'little');return bytes(out),orient
        if pos+8>len(raw): invalid()
        kind=raw[pos:pos+4]; n=int.from_bytes(raw[pos+4:pos+8],'little');end=pos+8+n+(n&1)
        if end>len(raw): invalid()
        if kind in (b'ANIM',b'ANMF'): raise ValueError('僅接受單張靜態圖片。')
        if kind==b'EXIF' and not seen_exif:
            orient=orientation(raw[pos+8:pos+8+min(n,65536)]);seen_exif=True
        if kind==b'VP8X':
            if n!=10 or pos!=12: invalid()
            if raw[pos+8]&2: raise ValueError('僅接受單張靜態圖片。')
            chunk=bytearray(raw[pos:end]);chunk[8]&=0x10
            out.extend(chunk)
        elif kind in (b'VP8 ',b'VP8L',b'ALPH'):
            if kind!=b'ALPH':
                if image: invalid()
                image=True
            out.extend(memoryview(raw)[pos:end])
        pos=end
    invalid()

def bmp(raw):
    if len(raw)<26: invalid()
    declared,offset,header=struct.unpack_from('<I4xII',raw,2)
    if declared!=len(raw) or header not in (12,40,52,56,108,124) or 14+header>len(raw) or not 14+header<=offset<len(raw): invalid()
    if header==12:
        w,h,planes,bpp=struct.unpack_from('<HHHH',raw,18); compression=0
    else:
        w,h,planes,bpp,compression=struct.unpack_from('<iiHHI',raw,18)
    dimensions(w,abs(h))
    if planes!=1 or bpp not in (1,4,8,16,24,32) or compression not in (0,3) or (compression==3 and bpp not in (16,32)): invalid()
    if header==40 and compression==3 and offset<66: invalid()
    stride=((w*bpp+31)//32)*4
    if stride*abs(h)>len(raw)-offset: invalid()
    # V5 linked/embedded profiles are not needed for the RGB renderer.
    if header==124 and any(raw[126:134]): invalid()
    return raw,1

def guarded_image(raw):
    if not raw or len(raw)>MAX_UPLOAD_BYTES: invalid()
    if raw.startswith(PNG_SIG): return png(raw)
    if raw.startswith(b'\xff\xd8'): return jpeg(raw)
    if raw.startswith(b'RIFF') and raw[8:12]==b'WEBP': return webp(raw)
    if raw.startswith(b'BM'): return bmp(raw)
    raise ValueError('僅支援 JPG、PNG、WebP、BMP。')
