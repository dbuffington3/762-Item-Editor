"""Icons, portraits, models and textures of a project, and bringing new ones in."""
import base64
import io
import math
import re
import zipfile

import images
import textdoc
import vfs
import xmodel


class Assets:
    def __init__(self, project):
        self.p = project
        self.clear()

    def clear(self):
        self._sheets, self._pngs = {}, {}

    def find(self, path):
        """path, or the same name with another picture extension (the games often mix .tga and .dds)."""
        if self.p.exists(path):
            return vfs.norm(path)
        stem = vfs.norm(path).rsplit('.', 1)[0]
        for ext in ('.tga', '.dds', '.bmp', '.png'):
            if self.p.exists(stem + ext):
                return stem + ext
        return None

    def sheet(self, path):
        if path not in self._sheets:
            if len(self._sheets) > 40:
                self._sheets.clear()
            self._sheets[path] = images.load(self.p.read(path))
        return self._sheets[path]

    def sprite(self, descriptor):
        """The picture an .e5b / .e6b file cuts out of its sheet, or None."""
        if not descriptor or not self.p.exists(descriptor):
            return None
        text = self.p.read(descriptor).decode('cp1251', 'replace')
        master = re.search(r'MasterName\s+"([^"]+)"', text)
        if not master:
            return None
        sheet = self.find(descriptor.rsplit('/', 1)[0] + '/' + vfs.norm(master.group(1)))
        if not sheet:
            return None
        img = self.sheet(sheet)

        def num(key, default=None):
            m = re.search(r'\b%s\s+([-\d.]+)' % key, text)
            return float(m.group(1)) if m else default

        x, y = num('StartX', 0), num('StartY', 0)
        if descriptor.endswith('.e6b') and num('EndX') is not None:
            w, h = img[0], img[1]
            return images.crop(img, round(x * w), round(y * h), round((num('EndX') - x) * w),
                               round((num('EndY') - y) * h))
        return images.crop(img, int(x), int(y), int(num('Width', img[0])), int(num('Height', img[1])))

    def png(self, key, make):
        if key not in self._pngs:
            if len(self._pngs) > 4000:
                self._pngs.clear()
            try:
                img = make()
                self._pngs[key] = images.png(img, 4) if img and img[0] and img[1] else None
            except (ValueError, IndexError, KeyError, OSError):
                self._pngs[key] = None
        return self._pngs[key]

    def icon(self, descriptor):
        return self.png('icon:%s' % descriptor, lambda: self.sprite(descriptor))

    def portrait(self, actor):
        def make():
            stem = 'bmp/hud/largefaces/' + vfs.norm(actor)
            for ext in ('.e6b', '.e5b'):
                if self.p.exists(stem + ext):
                    return self.sprite(stem + ext)
            small = 'bmp/hud/faces/' + vfs.norm(actor)
            for ext in ('.e6b', '.e5b'):
                if self.p.exists(small + ext):
                    return self.sprite(small + ext)
            direct = self.find(stem + '.tga') or self.find(small + '.tga')
            return self.sheet(direct) if direct else None
        return self.png('face:%s' % actor.lower(), make) if actor else None

    # ---------------------------------------------------------------- models
    def texture_path(self, name):
        name = vfs.norm(name).rsplit('/', 1)[-1]
        return self.find('media/items/' + name) if name else None

    def texture(self, name):
        path = self.texture_path(name)
        return self.png('tex:%s' % path, lambda: images.load(self.p.read(path))) if path else None

    def model(self, path):
        """{'parts': [...], 'points': [(name, x, y, z)]} of an .act model."""
        parts = xmodel.parts(self.p.read(path).decode('cp1251', 'replace'))
        return {'parts': parts, 'points': self.points(path)}

    def points(self, model_path):
        """Where the muzzle, scope, magazine and so on attach: the bone positions in <model>.inf."""
        inf = model_path + '.inf'
        if not self.p.exists(inf):
            return []
        toks = textdoc.Doc(self.p.read(inf)).tokens()
        out = []
        for i, t in enumerate(toks):
            if t.quoted:
                nums = []
                for u in toks[i + 1:]:
                    if u.quoted:
                        break
                    nums += [float(v) for v in re.split(r'[,;]+', u.value) if textdoc.is_number(v)]
                if len(nums) >= 16:
                    out.append((t.value, nums[12], nums[13], nums[14]))
        return out

    def export_obj(self, model_path, name):
        """A zip with the model as OBJ, its textures as PNG and its attach points, for Blender and friends."""
        model = self.model(model_path)
        stem = re.sub(r'[^A-Za-z0-9_.-]+', '_', name)
        files = {}
        for part in model['parts']:
            if part['texture']:
                png = self.texture(part['texture'])
                png_name = vfs.norm(part['texture']).rsplit('/', 1)[-1].rsplit('.', 1)[0] + '.png'
                if png:
                    files[png_name] = png
                part['texture'] = png_name
        obj, mtl = xmodel.to_obj(model['parts'], stem + '.mtl')
        files[stem + '.obj'] = obj.encode('utf-8')
        files[stem + '.mtl'] = mtl.encode('utf-8')
        files['attach_points.txt'] = ''.join('%s  %.4f %.4f %.4f\n' % (n, x, y, -z)
                                             for n, x, y, z in model['points']).encode('utf-8')
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
            for n, data in files.items():
                z.writestr(n, data)
        return out.getvalue()


def transform(parts, turn=(0, 0, 0), scale=1.0, offset=(0, 0, 0)):
    """Turn (degrees about X, then Y, then Z), scale, then move every vertex."""
    a, b, c = (math.radians(v) for v in turn)

    def move(v):
        x, y, z = v
        y, z = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
        x, z = x * math.cos(b) + z * math.sin(b), -x * math.sin(b) + z * math.cos(b)
        x, y = x * math.cos(c) - y * math.sin(c), x * math.sin(c) + y * math.cos(c)
        return (x * scale + offset[0], y * scale + offset[1], z * scale + offset[2])

    return [dict(p, verts=[move(v) for v in p['verts']]) for p in parts]


def fit(parts, target):
    """Scale and centre parts so their longest side matches the longest side of target."""
    lo, hi = xmodel.bounds(parts)
    tlo, thi = xmodel.bounds(target)
    size = max(h - l for l, h in zip(lo, hi)) or 1.0
    scale = max(h - l for l, h in zip(tlo, thi)) / size
    offset = tuple((tl + th) / 2 - (l + h) / 2 * scale for l, h, tl, th in zip(lo, hi, tlo, thi))
    return transform(parts, scale=scale, offset=offset)


def import_model(catalog, assets, cat, ident, obj_text, texture_png, turn=(0, 0, 0), scale=1.0,
                 offset=(0, 0, 0), auto_fit=True, preview=False, max_faces=40000):
    """Give an item a new model made from an OBJ file. Attach points are carried over from its old model."""
    p = catalog.p
    rec = catalog.record(cat, ident)
    _, old = catalog.asset_fields(cat, rec)
    if not old or not p.exists(old):
        raise ValueError('This item has no model of its own to replace.')
    stem = re.sub(r'[^a-z0-9]+', '_', ident.lower()).strip('_')[:40] or 'model'
    stem = 'ik_' + stem
    parts = xmodel.from_obj(obj_text, stem + '.tga' if texture_png else '')
    faces = len(parts[0]['faces'])
    if faces > max_faces:
        raise ValueError('That model has %d triangles. The game\'s weapons have a few thousand; reduce it below %d '
                         '(in Blender: Decimate modifier) and try again.' % (faces, max_faces))
    before = xmodel.parts(p.read(old).decode('cp1251', 'replace'))
    if not texture_png:
        parts[0]['texture'] = next((q['texture'] for q in before if q['texture']), '')
    parts = transform(parts, turn=turn)
    if auto_fit:
        parts = fit(parts, before)
    parts = transform(parts, scale=scale, offset=offset)
    lo, hi = xmodel.bounds(parts)
    old_lo, old_hi = xmodel.bounds(before)
    info = {'triangles': faces, 'size': [round(h - l, 3) for l, h in zip(lo, hi)],
            'old_size': [round(h - l, 3) for l, h in zip(old_lo, old_hi)]}
    if preview:
        return dict(info, parts=parts, points=assets.points(old))
    new = 'actors/items/%s.act' % stem
    new_fields = {}
    for i, t in enumerate(rec.tokens):
        if t.quoted and vfs.norm(t.value).endswith('.act') and 'actors/' + vfs.norm(t.value) == old:
            new_fields[i] = 'Items\\%s.act' % stem
    if not new_fields:
        raise ValueError('Could not find the model line for this item.')
    if texture_png:
        picture = images.png_read(base64.b64decode(texture_png))
        if picture[0] > 2048 or picture[1] > 2048:
            raise ValueError('Make the texture 2048 pixels or smaller.')
        p.save('media/items/%s.tga' % stem, images.tga_write(picture))
    p.save(new, xmodel.write(parts).encode('cp1251', 'replace'))
    for suffix in ('.inf',):
        if p.exists(old + suffix):
            p.save(new + suffix, p.read(old + suffix))
    side = old.rsplit('.', 1)[0] + '.att'
    if p.exists(side):
        p.save(new.rsplit('.', 1)[0] + '.att', p.read(side))
    catalog.edit(cat, ident, new_fields)
    assets.clear()
    return dict(info, model=new)


def import_icon(catalog, assets, cat, ident, png_base64):
    """Give an item a new icon from a PNG."""
    p = catalog.p
    rec = catalog.record(cat, ident)
    picture = images.png_read(base64.b64decode(png_base64))
    w, h = picture[0], picture[1]
    if not (8 <= w <= 256 and 8 <= h <= 256):
        raise ValueError('Icons are small: between 8 and 256 pixels each way (the game uses 58x29 for rifles).')
    stem = 'ik_' + (re.sub(r'[^a-z0-9]+', '_', ident.lower()).strip('_')[:40] or 'icon')
    fields = {i: stem + '.e5b' for i, t in enumerate(rec.tokens) if t.value.lower().endswith(('.e5b', '.e6b'))}
    if not fields:
        raise ValueError('This item has no icon line to replace.')
    p.save('bmp/items/%s.tga' % stem, images.tga_write(picture))
    p.save('bmp/items/%s.e5b' % stem, ('MasterName "%s.tga"\r\nStartX 0\r\nStartY 0\r\nWidth %d\r\nHeight %d\r\n'
                                         % (stem, w, h)).encode('ascii'))
    catalog.edit(cat, ident, fields)
    assets.clear()
    return {'icon': stem + '.e5b'}
