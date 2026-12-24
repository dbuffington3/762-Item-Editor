"""Maps: draw a level from above, show its named places and walking points, and move places.

A sector (worldini/sectors/x.ini) names a level ("Pack"); a level is media.pack/<pack>_geom.mesh (what you
see), _phys.mesh (what you bump into) and .azp (everything else, including the path finding in marks.cp).
"""
import array
import math
import os
import re
import struct

import azp
import images
import textdoc
import vfs

_ELEMENT = {0: 4, 1: 8, 2: 12, 3: 16, 4: 4, 5: 4, 6: 4, 7: 8, 8: 4, 9: 4, 10: 8, 11: 4, 12: 8, 15: 4, 16: 8}
_COLOURS = [('WATER', (60, 110, 190)), ('LEAVES', (45, 105, 45)), ('PALM', (45, 105, 45)), ('TREE', (70, 100, 50)),
            ('GRASS', (105, 140, 70)), ('GROUND', (160, 135, 95)), ('BEACH', (205, 190, 140)),
            ('ROAD', (125, 115, 100)), ('ASPHALT', (95, 95, 100)), ('WOOD', (150, 105, 60)),
            ('STONE', (150, 150, 150)), ('WALL', (185, 175, 160)), ('METAL', (110, 135, 150)), ('ROOF', (150, 80, 70))]


def meshes(data):
    """The 'AMF 3' meshes packed one after another in a .mesh file."""
    o = data.find(b'AMF ')
    while o >= 0:
        n = struct.unpack_from('<I', data, o + 6)[0]
        if n > 64:
            raise ValueError('unrecognised mesh file')
        p = o + 6 + 4 * (n + 2)
        stride = 0
        while True:
            stream, offset, kind = struct.unpack_from('<HHB', data, p)
            p += 8
            if stream == 0xFF:
                break
            stride = max(stride, offset + _ELEMENT[kind])
        nv, nf = struct.unpack_from('<II', data, p)
        vo = p + 8
        io = vo + nv * stride
        wide = nv > 65535
        ao = io + nf * 3 * (4 if wide else 2)
        p = ao + nf * 4
        _, _, nm = struct.unpack_from('<III', data, p)
        p += 12
        if nm > 256:
            raise ValueError('unrecognised mesh file')
        textures = []
        for _ in range(nm):
            p += 68
            length = data[p]
            textures.append(data[p + 1:p + 1 + length].decode('cp1251', 'replace'))
            p += 1 + length
        yield {'nv': nv, 'vo': vo, 'io': io, 'ao': ao, 'stride': stride, 'wide': wide,
               'textures': textures, 'bbox': struct.unpack_from('<6f', data, p)}
        o = data.find(b'AMF ', p + 24)


def nav_points(data):
    """[(x, y, z)] of the path finding corner points in marks.cp."""
    o = 7 if data[:4] == b'ACPF' else 0
    _, count = struct.unpack_from('<fI', data, o)
    o += 8
    out = []
    for _ in range(count):
        out.append(struct.unpack_from('<3f', data, o))
        ref = struct.unpack_from('<i', data, o + 40)[0]
        o += 44
        if ref != -1:
            o += 4 + struct.unpack_from('<I', data, o)[0]
        o += 4
    return out


def render(geometry, box, width=1100):
    """Top-down, shaded picture of the meshes inside box=(x0, x1, z0, z1). North (+Z) is up."""
    x0, x1, z0, z1 = box
    s = width / max(x1 - x0, z1 - z0)
    w, h = max(1, int((x1 - x0) * s)), max(1, int((z1 - z0) * s))
    img = bytearray(b'\x18\x18\x1a\xff' * (w * h))
    top = array.array('f', [-1e9]) * (w * h)
    ceiling = 60.0
    for m in meshes(geometry):
        bb = m['bbox']
        if bb[3] < x0 or bb[0] > x1 or bb[5] < z0 or bb[2] > z1 or bb[3] - bb[0] > 900:     # outside, or the sky
            continue
        stride, vo = m['stride'], m['vo']
        verts = [struct.unpack_from('<3f', geometry, vo + i * stride) for i in range(m['nv'])]
        flat = [((v[0] - x0) * s, (z1 - v[2]) * s, v[1]) for v in verts]
        index = array.array('I' if m['wide'] else 'H', geometry[m['io']:m['ao']])
        name = (m['textures'][0] if m['textures'] else '').upper().split('\\')[-1]
        colour = next((c for k, c in _COLOURS if k in name), (170, 160, 140))
        for k in range(0, len(index), 3):
            a, b, c = index[k], index[k + 1], index[k + 2]
            (ax, ay, ah), (bx, by, bh), (cx, cy, ch) = flat[a], flat[b], flat[c]
            den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
            if -1e-9 < den < 1e-9:
                continue
            left, right = max(0, int(min(ax, bx, cx))), min(w - 1, int(max(ax, bx, cx)) + 1)
            upper, lower = max(0, int(min(ay, by, cy))), min(h - 1, int(max(ay, by, cy)) + 1)
            if left > right or upper > lower:
                continue
            p, q, r = verts[a], verts[b], verts[c]
            e0, e1, e2 = q[0] - p[0], q[1] - p[1], q[2] - p[2]
            f0, f1, f2 = r[0] - p[0], r[1] - p[1], r[2] - p[2]
            nx, ny, nz = e1 * f2 - e2 * f1, e2 * f0 - e0 * f2, e0 * f1 - e1 * f0
            light = 0.45 + 0.6 * abs((nx * -0.4 + ny * 0.8 + nz * 0.45) / (math.sqrt(nx * nx + ny * ny + nz * nz) or 1))
            pixel = bytes(min(255, int(v * light)) for v in colour) + b'\xff'
            for y in range(upper, lower + 1):
                py = y + 0.5
                for x in range(left, right + 1):
                    px = x + 0.5
                    u = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / den
                    v = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / den
                    t = 1 - u - v
                    if u < -0.001 or v < -0.001 or t < -0.001:
                        continue
                    height = u * ah + v * bh + t * ch
                    i = y * w + x
                    if top[i] < height < ceiling:
                        top[i] = height
                        img[4 * i:4 * i + 4] = pixel
    return (w, h, img), {'x0': x0, 'z1': z1, 'scale': s}


class Maps:
    def __init__(self, project, cache):
        self.p, self.cache = project, cache
        self._views = {}

    def sectors(self):
        out = []
        for path in sorted(k for k in set(self.p.game.index) | set(self.p.edits)
                           if k.startswith('worldini/sectors/') and k.endswith('.ini')):
            text = self.p.doc(path).text
            name = re.search(r'^\s*Name\s+"([^"]*)"', text, re.M)
            pack = re.search(r'^\s*Pack\s+"([^"]*)"', text, re.M)
            if not pack:
                continue
            level = 'media.pack/' + pack.group(1).lower()
            if self.p.exists(level + '_geom.mesh'):
                out.append({'path': path, 'name': name.group(1) if name else path, 'level': pack.group(1),
                            'places': self.p.exists(path + '.places')})
        return out

    def _level_entry(self, level, entry):
        key = 'media.pack/%s.azp' % level.lower()
        if key not in self.p.game.index:
            return None
        layer = self.p.game.layers[self.p.game.index[key][-1]]
        if layer.kind != 'folder':
            return None
        archive = azp.Azp(layer.files[key])
        return archive.read(entry) if vfs.norm(entry).replace('/', '\\') in archive.index else None

    def view(self, sector):
        """(png bytes, mapping) of a sector's level; drawn once and kept."""
        info = next((s for s in self.sectors() if s['path'] == vfs.norm(sector)), None)
        if not info:
            raise ValueError('No such sector.')
        level = info['level'].lower()
        if level not in self._views:
            geometry = self.p.read('media.pack/%s_geom.mesh' % level)
            marks = self._level_entry(level, 'marks.cp')
            points = nav_points(marks) if marks else []
            if points:
                xs, zs = [p[0] for p in points], [p[2] for p in points]
            else:
                boxes = [m['bbox'] for m in meshes(geometry) if m['bbox'][3] - m['bbox'][0] < 900]
                xs, zs = [v for b in boxes for v in (b[0], b[3])], [v for b in boxes for v in (b[2], b[5])]
            box = (min(xs) - 15, max(xs) + 15, min(zs) - 15, max(zs) + 15)
            picture, mapping = render(geometry, box)
            mapping.update(width=picture[0], height=picture[1],
                           points=[[round(p[0], 2), round(p[2], 2)] for p in points])
            self._views[level] = (images.png(picture, 6), mapping)
        return self._views[level]

    # ---------------------------------------------------------------- places
    def _places(self, path):
        toks = self.p.doc(path).tokens()
        out = []
        for i, t in enumerate(toks):
            if t.quoted or not t.value.endswith('Place'):
                continue
            j, name = i + 1, ''
            if j < len(toks) and toks[j].quoted:
                name, j = toks[j].value, j + 1
            nums = toks[j:j + 3]
            if len(nums) == 3 and all(textdoc.is_number(n.value) for n in nums):
                out.append((t.value, name, nums))
        return out

    def places(self, sector):
        path = vfs.norm(sector) + '.places'
        if not path.startswith('worldini/sectors/') or not self.p.exists(path):
            return []
        return [{'i': i, 'kind': kind, 'name': name, 'x': float(n[0].value), 'y': float(n[1].value),
                 'z': float(n[2].value)} for i, (kind, name, n) in enumerate(self._places(path))]

    def move(self, sector, moves):
        """moves: {place index: [x, y, z]}."""
        path = vfs.norm(sector) + '.places'
        if not path.startswith('worldini/sectors/') or not self.p.exists(path):
            raise ValueError('That sector has no places file.')
        doc = self.p.doc(path)
        places = self._places(path)
        edits = []
        for index, xyz in moves.items():
            for tok, value in zip(places[int(index)][2], xyz):
                value = float(value)
                if not -2000 < value < 2000:
                    raise ValueError('That position is off the map.')
                new = '%.6f' % value
                if abs(float(tok.value) - value) > 5e-7:
                    edits.append((tok.start, tok.end, new))
        if edits:
            doc.splice(edits)
            self.p.save(path, doc.data())
