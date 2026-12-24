"""Read the games' text DirectX .x models, write them, and convert to and from Wavefront OBJ.

A model is a list of parts: {'name', 'verts': [(x,y,z)], 'uvs': [(u,v)], 'faces': [[i,...]], 'texture': str}.
Vertices are in model space (frame transforms applied).
"""
import re

_TOKEN = re.compile(r'"[^"]*"|<[^>]*>|[{};,]|[^\s{};,"<]+')
IDENTITY = (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1)


class Node:
    def __init__(self, kind, name=''):
        self.kind, self.name, self.data, self.children = kind, name, [], []

    def first(self, kind):
        return next((c for c in self.children if c.kind == kind), None)


def parse(text):
    if not text.startswith('xof '):
        raise ValueError('not a DirectX .x file')
    if text[8:12] != 'txt ':
        raise ValueError('binary .x models are not supported')
    body = re.sub(r'(//|#)[^\r\n]*', '', text[text.find('\n') + 1:])
    toks = _TOKEN.findall(body)
    root, i, n = Node('root'), 0, len(toks)
    stack = [root]
    while i < n:
        t = toks[i]
        if t == 'template':                         # type declarations: skip the whole block
            while i < n and toks[i] != '}':
                i += 1
        elif t == '}':
            if len(stack) > 1:
                stack.pop()
        elif t == '{':                              # { reference }
            if i + 1 < n and toks[i + 1] != '}':
                stack[-1].children.append(Node('ref', toks[i + 1]))
            while i < n and toks[i] != '}':
                i += 1
        elif t not in (';', ','):
            node = stack[-1]
            if i + 1 < n and toks[i + 1] == '{':
                child = Node(t)
                node.children.append(child)
                stack.append(child)
                i += 1
            elif i + 2 < n and toks[i + 2] == '{' and toks[i + 1] not in (';', ',', '}'):
                child = Node(t, toks[i + 1])
                node.children.append(child)
                stack.append(child)
                i += 2
            else:
                node.data.append(t)
        i += 1
    return root


def mul(a, b):
    return tuple(sum(a[r * 4 + k] * b[k * 4 + c] for k in range(4)) for r in range(4) for c in range(4))


def _mesh(node, matrix, name, materials):
    d = node.data
    count = int(float(d[0]))
    nums = d[1:1 + count * 3]
    if len(nums) < count * 3:
        raise ValueError('truncated mesh')
    xs = list(map(float, nums))
    m = matrix
    verts = [(x * m[0] + y * m[4] + z * m[8] + m[12],
              x * m[1] + y * m[5] + z * m[9] + m[13],
              x * m[2] + y * m[6] + z * m[10] + m[14]) for x, y, z in zip(xs[0::3], xs[1::3], xs[2::3])]
    pos = 1 + count * 3
    faces = []
    for _ in range(int(float(d[pos]))):
        pos += 1
        k = int(float(d[pos]))
        faces.append([int(float(v)) for v in d[pos + 1:pos + 1 + k]])
        pos += k
    uvs = []
    tc = node.first('MeshTextureCoords')
    if tc:
        vals = list(map(float, tc.data[1:1 + int(float(tc.data[0])) * 2]))
        uvs = list(zip(vals[0::2], vals[1::2]))
    textures, face_mat = [], []
    ml = node.first('MeshMaterialList')
    if ml:
        nfaces = int(float(ml.data[1]))
        face_mat = [int(float(v)) for v in ml.data[2:2 + nfaces]]
        for mat in ml.children:
            if mat.kind == 'ref':                      # a material declared elsewhere in the file
                mat = materials.get(mat.name) or Node('Material')
            if mat.kind == 'Material':
                tex = mat.first('TextureFilename') or mat.first('TextureFileName')
                textures.append(tex.data[0].strip('"') if tex and tex.data else '')
    groups = {}
    for i, face in enumerate(faces):
        mat = face_mat[i] if i < len(face_mat) else (face_mat[-1] if face_mat else 0)
        groups.setdefault(textures[mat] if mat < len(textures) else '', []).append(face)
    for texture, group in groups.items():
        # keep only the vertices this group draws
        used = sorted({i for f in group for i in f if 0 <= i < len(verts)})
        new = {old: k for k, old in enumerate(used)}
        yield {'name': name or node.name, 'verts': [verts[i] for i in used],
               'uvs': [uvs[i] for i in used] if len(uvs) == len(verts) else [],
               'faces': [[new[i] for i in f] for f in group if all(i in new for i in f)],
               'texture': texture}


def parts(text):
    out = []
    root = parse(text)
    materials = {}

    def collect(node):
        for c in node.children:
            if c.kind == 'Material' and c.name:
                materials.setdefault(c.name, c)
            collect(c)

    collect(root)

    def walk(node, matrix, name):
        for c in node.children:
            if c.kind == 'Frame':
                t = c.first('FrameTransformMatrix')
                m = mul(tuple(map(float, t.data[:16])), matrix) if t else matrix
                walk(c, m, c.name)
            elif c.kind == 'Mesh':
                out.extend(_mesh(c, matrix, name, materials))

    walk(root, IDENTITY, '')
    return out


def normals(verts, faces):
    acc = [[0.0, 0.0, 0.0] for _ in verts]
    for f in faces:
        for k in range(1, len(f) - 1):
            a, b, c = verts[f[0]], verts[f[k]], verts[f[k + 1]]
            u = (b[0] - a[0], b[1] - a[1], b[2] - a[2])
            v = (c[0] - a[0], c[1] - a[1], c[2] - a[2])
            n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
            for i in (f[0], f[k], f[k + 1]):
                for j in range(3):
                    acc[i][j] += n[j]
    out = []
    for x, y, z in acc:
        length = (x * x + y * y + z * z) ** 0.5 or 1.0
        out.append((x / length, y / length, z / length))
    return out


def to_obj(model, mtl_name='model.mtl'):
    """(obj text, mtl text). The games are left-handed, Y up: Z is negated and faces reversed."""
    obj, mtl, seen = ['mtllib ' + mtl_name], [], {}
    base = 1
    for n, part in enumerate(model):
        used = sorted({i for f in part['faces'] for i in f})
        remap = {old: base + k for k, old in enumerate(used)}
        tex = part['texture']
        if tex not in seen:
            seen[tex] = 'mat%d' % len(seen)
            mtl.append('newmtl %s\nKd 0.8 0.8 0.8' % seen[tex])
            if tex:
                mtl.append('map_Kd ' + tex)
        obj.append('o %s_%d' % (re.sub(r'\s+', '_', part['name'] or 'part'), n))
        obj.append('usemtl ' + seen[tex])
        obj += ['v %.6f %.6f %.6f' % (x, y, -z) for x, y, z in (part['verts'][i] for i in used)]
        uv = len(part['uvs']) == len(part['verts'])
        obj += ['vt %.6f %.6f' % ((part['uvs'][i][0], 1 - part['uvs'][i][1]) if uv else (0, 0)) for i in used]
        for f in part['faces']:
            obj.append('f ' + ' '.join('%d/%d' % (remap[i], remap[i]) for i in reversed(f)))
        base += len(used)
    return '\n'.join(obj) + '\n', '\n'.join(mtl) + '\n'


def from_obj(text, texture=''):
    """OBJ (Y up, right-handed, as Blender exports by default) to model parts with one texture."""
    v, vt, faces = [], [], []
    for line in text.splitlines():
        p = line.split()
        if not p:
            continue
        if p[0] == 'v':
            v.append((float(p[1]), float(p[2]), -float(p[3])))
        elif p[0] == 'vt':
            vt.append((float(p[1]), 1 - float(p[2]) if len(p) > 2 else 0))
        elif p[0] == 'f':
            face = []
            for ref in p[1:]:
                a = ref.split('/')
                i = int(a[0])
                j = int(a[1]) if len(a) > 1 and a[1] else 0
                face.append((i - 1 if i > 0 else len(v) + i, (j - 1 if j > 0 else len(vt) + j) if j else -1))
            faces.append(face[::-1])
    verts, uvs, index, out = [], [], {}, []
    for face in faces:
        ids = []
        for key in face:
            if key not in index:
                index[key] = len(verts)
                verts.append(v[key[0]])
                uvs.append(vt[key[1]] if 0 <= key[1] < len(vt) else (0.0, 0.0))
            ids.append(index[key])
        out += [[ids[0], ids[k], ids[k + 1]] for k in range(1, len(ids) - 1)]
    if not out:
        raise ValueError('that OBJ file has no faces')
    return [{'name': 'body', 'verts': verts, 'uvs': uvs, 'faces': out, 'texture': texture}]


def bounds(model):
    pts = [part['verts'][i] for part in model for f in part['faces'] for i in f]
    if not pts:
        raise ValueError('the model is empty')
    return tuple(map(min, zip(*pts))), tuple(map(max, zip(*pts)))


def write(model):
    """A text .x file with one mesh per part, laid out like the games' own."""
    out = ['xof 0302txt 0032', '']
    for n, part in enumerate(model):
        used = sorted({i for f in part['faces'] for i in f})
        remap = {old: k for k, old in enumerate(used)}
        verts = [part['verts'][i] for i in used]
        faces = [[remap[i] for i in f] for f in part['faces']]
        uvs = [part['uvs'][i] if i < len(part['uvs']) else (0.0, 0.0) for i in used]

        def vectors(rows):
            return ',\n'.join(';'.join('%.6f' % c for c in r) + ';' for r in rows) + ';'

        def polys():
            return ',\n'.join('%d;%s;' % (len(f), ','.join(map(str, f))) for f in faces) + ';'

        out += ['Frame part%d {' % n,
                ' FrameTransformMatrix {', '  1.0,0.0,0.0,0.0,0.0,1.0,0.0,0.0,0.0,0.0,1.0,0.0,0.0,0.0,0.0,1.0;;', ' }',
                ' Mesh mesh%d {' % n,
                '  %d;' % len(verts), vectors(verts), '  %d;' % len(faces), polys(),
                '  MeshNormals {', '  %d;' % len(verts), vectors(normals(verts, faces)),
                '  %d;' % len(faces), polys(), '  }',
                '  MeshTextureCoords {', '  %d;' % len(uvs), vectors(uvs), '  }',
                '  MeshMaterialList {', '  1;', '  %d;' % len(faces), ',\n'.join('0' for _ in faces) + ';',
                '  Material {', '   1.0;1.0;1.0;1.0;;', '   10.0;', '   0.1;0.1;0.1;;', '   0.0;0.0;0.0;;',
                '   TextureFilename { "%s"; }' % part['texture'], '  }', '  }', ' }', '}', '']
    return '\r\n'.join('\n'.join(out).split('\n'))
