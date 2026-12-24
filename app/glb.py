"""Read a binary glTF (.glb) - what ComfyUI and most image-to-3D sites produce - as OBJ text and a picture."""
import json
import math
import struct

_FMT = {5120: 'b', 5121: 'B', 5122: 'h', 5123: 'H', 5125: 'I', 5126: 'f'}
_WIDTH = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}


def _load(blob):
    if blob[:4] != b'glTF':
        raise ValueError('That is not a .glb file.')
    doc, binary, pos = None, b'', 12
    while pos + 8 <= len(blob):
        size, kind = struct.unpack_from('<I4s', blob, pos)
        chunk = blob[pos + 8:pos + 8 + size]
        if kind == b'JSON':
            doc = json.loads(chunk)
        elif kind == b'BIN\0':
            binary = chunk
        pos += 8 + size
    if not doc:
        raise ValueError('That .glb file is damaged.')
    if doc.get('extensionsRequired'):
        raise ValueError('That .glb is compressed (%s). Export it without compression.'
                         % ', '.join(doc['extensionsRequired']))
    return doc, binary


def _view(doc, binary, i):
    v = doc['bufferViews'][i]
    start = v.get('byteOffset', 0)
    return binary[start:start + v['byteLength']], v.get('byteStride')


def _read(doc, binary, i):
    a = doc['accessors'][i]
    data, stride = _view(doc, binary, a['bufferView'])
    fmt = '<%d%s' % (_WIDTH[a['type']], _FMT[a['componentType']])
    stride = stride or struct.calcsize(fmt)
    base = a.get('byteOffset', 0)
    return [struct.unpack_from(fmt, data, base + k * stride) for k in range(a['count'])]


def _matrix(node):
    """Column-major 4x4 of a node, from its matrix or its translation / rotation / scale."""
    if 'matrix' in node:
        return node['matrix']
    x, y, z, w = node.get('rotation', (0, 0, 0, 1))
    sx, sy, sz = node.get('scale', (1, 1, 1))
    tx, ty, tz = node.get('translation', (0, 0, 0))
    return [(1 - 2 * (y * y + z * z)) * sx, 2 * (x * y + z * w) * sx, 2 * (x * z - y * w) * sx, 0,
            2 * (x * y - z * w) * sy, (1 - 2 * (x * x + z * z)) * sy, 2 * (y * z + x * w) * sy, 0,
            2 * (x * z + y * w) * sz, 2 * (y * z - x * w) * sz, (1 - 2 * (x * x + y * y)) * sz, 0,
            tx, ty, tz, 1]


def _multiply(a, b):
    return [sum(a[k * 4 + r] * b[c * 4 + k] for k in range(4)) for c in range(4) for r in range(4)]


def straighten(points):
    """Image-to-3D tools often leave a model turned a few degrees about the vertical. Square it up: turn it
    so its long horizontal axis lies along X or Z, whichever is nearer."""
    n = len(points)
    mx = sum(p[0] for p in points) / n
    mz = sum(p[2] for p in points) / n
    xx = zz = xz = 0.0
    for x, _, z in points:
        x, z = x - mx, z - mz
        xx += x * x
        zz += z * z
        xz += x * z
    if max(xx, zz) < 2 * min(xx, zz):                 # no clear long axis: leave it alone
        return points
    angle = 0.5 * math.atan2(2 * xz, xx - zz)
    angle -= round(angle / (math.pi / 2)) * (math.pi / 2)
    c, s = math.cos(angle), math.sin(angle)
    return [((x - mx) * c + (z - mz) * s + mx, y, -(x - mx) * s + (z - mz) * c + mz) for x, y, z in points]


def to_obj(blob, max_faces=200000):
    """(obj text, texture bytes or None, texture mime type, triangle count)."""
    doc, binary = _load(blob)
    identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    placed = []

    def walk(index, parent, depth):
        node = doc['nodes'][index]
        m = _multiply(parent, _matrix(node))
        if 'mesh' in node:
            placed.append((doc['meshes'][node['mesh']], m))
        if depth < 32:
            for child in node.get('children', []):
                walk(child, m, depth + 1)

    scenes = doc.get('scenes')
    for root in (scenes[doc.get('scene', 0)].get('nodes', []) if scenes else []):
        walk(root, identity, 0)
    if not placed:
        placed = [(m, identity) for m in doc.get('meshes', [])]
    obj, points, base, triangles, texture, mime = [], [], 1, 0, None, None
    for mesh, m in placed:
        for prim in mesh['primitives']:
            if prim.get('mode', 4) != 4:
                continue
            verts = _read(doc, binary, prim['attributes']['POSITION'])
            uv = prim['attributes'].get('TEXCOORD_0')
            uvs = _read(doc, binary, uv) if uv is not None else [(0.0, 0.0)] * len(verts)
            index = [i[0] for i in _read(doc, binary, prim['indices'])] if 'indices' in prim else list(range(len(verts)))
            triangles += len(index) // 3
            if triangles > max_faces:
                raise ValueError('That model has more than %d triangles; reduce it first.' % max_faces)
            points += [tuple(m[r] * x + m[4 + r] * y + m[8 + r] * z + m[12 + r] for r in range(3))
                       for x, y, z in verts]
            obj += ['vt %.6f %.6f' % (u[0], 1.0 - u[1]) for u in uvs]
            for k in range(0, len(index) - 2, 3):
                obj.append('f ' + ' '.join('%d/%d' % (base + i, base + i) for i in index[k:k + 3]))
            base += len(verts)
            if texture is None and 'material' in prim:
                tex = doc['materials'][prim['material']].get('pbrMetallicRoughness', {}).get('baseColorTexture')
                if tex:
                    image = doc['images'][doc['textures'][tex['index']]['source']]
                    if 'bufferView' in image:
                        texture = bytes(_view(doc, binary, image['bufferView'])[0])
                        mime = image.get('mimeType', 'image/png')
    if not triangles:
        raise ValueError('That .glb has no triangles.')
    obj = ['v %.6f %.6f %.6f' % p for p in straighten(points)] + obj
    return '\n'.join(obj) + '\n', texture, mime, triangles
