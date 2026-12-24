"""Decode the games' TGA, DDS and BMP pictures and write PNG, with nothing but the standard library.

An image is (width, height, rgba) where rgba is a bytes-like object, top row first.
"""
import struct
import zlib


def load(data):
    if data[:4] == b'DDS ':
        return dds(data)
    if data[:2] == b'BM':
        return bmp(data)
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return png_read(data)
    return tga(data)


def tga(data):
    idlen, cmap_type, kind = data[0], data[1], data[2]
    cmap_first, cmap_len, cmap_bits = struct.unpack_from('<HHB', data, 3)
    w, h, bits, desc = struct.unpack_from('<HHBB', data, 12)
    if kind not in (1, 2, 3, 9, 10, 11) or not w or not h or bits not in (8, 15, 16, 24, 32):
        raise ValueError('unsupported TGA (type %d, %d bits)' % (kind, bits))
    pos = 18 + idlen
    palette = None
    if cmap_type:
        size = (cmap_bits + 7) // 8
        palette = [data[pos + i * size:pos + (i + 1) * size] for i in range(cmap_len)]
        pos += cmap_len * size
    step = (bits + 7) // 8
    total = w * h * step
    if kind >= 9:                                   # run-length packets
        out = bytearray()
        while len(out) < total and pos < len(data):
            head = data[pos]
            pos += 1
            n = (head & 0x7F) + 1
            if head & 0x80:
                out += data[pos:pos + step] * n
                pos += step
            else:
                out += data[pos:pos + n * step]
                pos += n * step
        px = bytes(out[:total])
    else:
        px = data[pos:pos + total]
    if len(px) < total:
        px = px + b'\0' * (total - len(px))
    if palette is not None:
        px = b''.join(palette[i - cmap_first] for i in px)
        step = (cmap_bits + 7) // 8
    rgba = bytearray(b'\xff' * (w * h * 4))
    if step >= 3:
        rgba[0::4] = px[2::step]
        rgba[1::4] = px[1::step]
        rgba[2::4] = px[0::step]
        if step == 4:
            rgba[3::4] = px[3::4]
    elif step == 1:
        rgba[0::4] = rgba[1::4] = rgba[2::4] = px
    else:
        for i in range(w * h):
            v = px[i * 2] | px[i * 2 + 1] << 8
            rgba[i * 4:i * 4 + 3] = bytes(((v >> 10 & 31) * 255 // 31, (v >> 5 & 31) * 255 // 31, (v & 31) * 255 // 31))
    if not desc & 0x20:                             # stored bottom row first
        rgba = _flip(rgba, w, h)
    return w, h, rgba


def bmp(data):
    start = struct.unpack_from('<I', data, 10)[0]
    head, w, h = struct.unpack_from('<Iii', data, 14)
    bits, comp = struct.unpack_from('<HI', data, 28)
    if bits not in (8, 24, 32) or comp not in (0, 3):
        raise ValueError('unsupported BMP (%d bits, compression %d)' % (bits, comp))
    flip, h = h > 0, abs(h)
    stride = (w * bits // 8 + 3) & ~3
    pal = None
    if bits == 8:
        at = 14 + head
        pal = [data[at + i * 4:at + i * 4 + 3] for i in range((start - at) // 4)]
    rgba = bytearray(b'\xff' * (w * h * 4))
    for y in range(h):
        row = data[start + y * stride:start + y * stride + stride]
        if pal:
            row = b''.join(pal[i] for i in row[:w])
        step = 3 if pal or bits == 24 else 4
        o = y * w * 4
        rgba[o:o + w * 4:4] = row[2:w * step:step]
        rgba[o + 1:o + w * 4:4] = row[1:w * step:step]
        rgba[o + 2:o + w * 4:4] = row[0:w * step:step]
    return w, h, _flip(rgba, w, h) if flip else rgba


def _565(v):
    r, g, b = v >> 11, v >> 5 & 63, v & 31
    return (r << 3 | r >> 2, g << 2 | g >> 4, b << 3 | b >> 2)


def dds(data):
    h, w = struct.unpack_from('<II', data, 12)
    pf_flags = struct.unpack_from('<I', data, 80)[0]
    fourcc = data[84:88]
    pos = 128
    if not w or not h or w > 8192 or h > 8192:
        raise ValueError('bad DDS size')
    if not pf_flags & 4:
        bits, rm, gm, bm, am = struct.unpack_from('<IIIII', data, 88)
        step = bits // 8
        if step not in (2, 3, 4):
            raise ValueError('unsupported DDS pixel size %d' % bits)
        chans = []
        for mask in (rm, gm, bm, am if pf_flags & 1 else 0):
            shift = (mask & -mask).bit_length() - 1 if mask else 0
            chans.append((mask, shift, (mask >> shift) or 1))
        rgba = bytearray(b'\xff' * (w * h * 4))
        for i in range(w * h):
            v = int.from_bytes(data[pos + i * step:pos + (i + 1) * step], 'little')
            for c, (mask, shift, top) in enumerate(chans):
                if mask:
                    rgba[i * 4 + c] = ((v & mask) >> shift) * 255 // top
        return w, h, rgba
    if fourcc not in (b'DXT1', b'DXT3', b'DXT5'):
        raise ValueError('unsupported DDS format %r' % fourcc)
    rgba = bytearray(w * h * 4)
    for by in range(0, h, 4):
        for bx in range(0, w, 4):
            alpha = None
            if fourcc == b'DXT3':
                bits = int.from_bytes(data[pos:pos + 8], 'little')
                alpha = [(bits >> 4 * i & 15) * 17 for i in range(16)]
                pos += 8
            elif fourcc == b'DXT5':
                a0, a1 = data[pos], data[pos + 1]
                bits = int.from_bytes(data[pos + 2:pos + 8], 'little')
                if a0 > a1:
                    table = [a0, a1] + [((7 - i) * a0 + i * a1) // 7 for i in range(1, 7)]
                else:
                    table = [a0, a1] + [((5 - i) * a0 + i * a1) // 5 for i in range(1, 5)] + [0, 255]
                alpha = [table[bits >> 3 * i & 7] for i in range(16)]
                pos += 8
            c0, c1, codes = struct.unpack_from('<HHI', data, pos)
            pos += 8
            a, b = _565(c0), _565(c1)
            if c0 > c1 or fourcc != b'DXT1':
                table = [a + (255,), b + (255,),
                         tuple((2 * x + y) // 3 for x, y in zip(a, b)) + (255,),
                         tuple((x + 2 * y) // 3 for x, y in zip(a, b)) + (255,)]
            else:
                table = [a + (255,), b + (255,),
                         tuple((x + y) // 2 for x, y in zip(a, b)) + (255,), (0, 0, 0, 0)]
            table = [bytes(t) for t in table]
            for i in range(16):
                x, y = bx + (i & 3), by + (i >> 2)
                if x < w and y < h:
                    o = (y * w + x) * 4
                    rgba[o:o + 4] = table[codes >> 2 * i & 3]
                    if alpha:
                        rgba[o + 3] = alpha[i]
    return w, h, rgba


def _flip(rgba, w, h):
    line = w * 4
    return bytearray(b''.join(rgba[y * line:(y + 1) * line] for y in range(h - 1, -1, -1)))


def crop(img, x, y, w, h):
    iw, ih, px = img
    x, y = max(0, x), max(0, y)
    w, h = max(0, min(w, iw - x)), max(0, min(h, ih - y))
    return w, h, bytearray(b''.join(px[((y + r) * iw + x) * 4:((y + r) * iw + x + w) * 4] for r in range(h)))


def png(img, level=6):
    w, h, px = img
    raw = b''.join(b'\0' + bytes(px[y * w * 4:(y + 1) * w * 4]) for y in range(h))

    def chunk(tag, body):
        return struct.pack('>I', len(body)) + tag + body + struct.pack('>I', zlib.crc32(tag + body))

    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, level)) + chunk(b'IEND', b''))


def png_read(data):
    """8-bit RGB/RGBA/grey/palette PNG without interlacing - what picture editors write by default."""
    pos, idat, palette, trns = 8, [], None, b''
    while pos + 8 <= len(data):
        n, tag = struct.unpack_from('>I4s', data, pos)
        body = data[pos + 8:pos + 8 + n]
        if tag == b'IHDR':
            w, h, depth, colour, _, _, interlace = struct.unpack('>IIBBBBB', body)
        elif tag == b'PLTE':
            palette = body
        elif tag == b'tRNS':
            trns = body
        elif tag == b'IDAT':
            idat.append(body)
        pos += 12 + n
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(colour)
    if depth != 8 or interlace or not channels or w * h > 1 << 24:
        raise ValueError('save the picture as an ordinary 8-bit PNG')
    raw = zlib.decompress(b''.join(idat))
    line = w * channels
    prev, rows = bytearray(line), []
    for y in range(h):
        f = raw[y * (line + 1)]
        row = bytearray(raw[y * (line + 1) + 1:(y + 1) * (line + 1)])
        for i in range(line):
            a = row[i - channels] if i >= channels else 0
            b = prev[i]
            c = prev[i - channels] if i >= channels else 0
            if f == 1:
                row[i] = row[i] + a & 255
            elif f == 2:
                row[i] = row[i] + b & 255
            elif f == 3:
                row[i] = row[i] + (a + b) // 2 & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                row[i] = row[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c) & 255
        rows.append(row)
        prev = row
    rgba = bytearray(b'\xff' * (w * h * 4))
    flat = b''.join(rows)
    if colour == 6:
        rgba = bytearray(flat)
    elif colour == 2:
        for c in range(3):
            rgba[c::4] = flat[c::3]
    elif colour == 0:
        rgba[0::4] = rgba[1::4] = rgba[2::4] = flat
    elif colour == 4:
        rgba[0::4] = rgba[1::4] = rgba[2::4] = flat[0::2]
        rgba[3::4] = flat[1::2]
    else:
        for i, v in enumerate(flat):
            rgba[i * 4:i * 4 + 3] = palette[v * 3:v * 3 + 3]
            if v < len(trns):
                rgba[i * 4 + 3] = trns[v]
    return w, h, rgba


def tga_write(img):
    """32-bit uncompressed TGA, the format of the games' icon sheets."""
    w, h, px = img
    out = bytearray(px)
    out[0::4], out[2::4] = px[2::4], px[0::4]
    return struct.pack('<BBBHHBHHHHBB', 0, 0, 2, 0, 0, 0, 0, 0, w, h, 32, 0x28) + bytes(out)
