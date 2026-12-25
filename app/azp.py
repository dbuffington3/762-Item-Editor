"""Pure-stdlib reader/writer for E5/E6 engine .azp archives (7.62 High Calibre family).

Directory cipher reduced from sbobovyc/GameTools 762_HighCalibre/azp.py (GPL v3,
(C) 2017 Stanislav Bobovych); treat this module as GPL v3.

Layout: 'AZP' u8 ver(1) | u32 data_start | u32 6 | u32 count | directory (encrypted) | data
Entry:  u32 name_len | name | u32 offset | u32 stored | u32 size   (stored != size -> zlib)
"""
import struct, zlib

KEY = 0xF69DA025


class Cipher:
    def __init__(self, key=KEY):
        self.dx, self.ax = key & 0xFFFF, key >> 16

    def run(self, data, encrypt=False):
        ax, dx = self.ax, self.dx
        out = bytearray(len(data))
        for i, b in enumerate(data):
            t = ax * dx
            ax, dx = t & 0xFFFF, t >> 16
            ax = ((ax - 1) ^ dx) & 0xFFFF
            low = ax & 0xFF
            out[i] = b ^ low
            c, p = (out[i], b) if encrypt else (b, out[i])
            hi = ax & 0xFF00
            ax, dx = hi | c, hi | p
        self.ax, self.dx = ax, dx
        return bytes(out)


class Azp:
    def __init__(self, path, encoding='cp1251'):
        self.path, self.encoding = path, encoding
        with open(path, 'rb') as f:
            head = f.read(16)
            if head[:3] != b'AZP':
                raise ValueError('not an AZP archive: %s' % path)
            self.version = head[3]
            self.data_start, self.unk, count = struct.unpack('<III', head[4:])
            f.seek(0, 2)
            self.file_size = f.tell()
            f.seek(16)
            if count > 200000:
                raise ValueError('implausible entry count %d' % count)
            c = Cipher()

            def u32():
                return struct.unpack('<I', c.run(f.read(4)))[0]

            self.entries = []          # (name, offset, stored, size) in directory order
            for _ in range(count):
                n = u32()
                if not 0 < n < 1024:
                    raise ValueError('bad name length %d in %s' % (n, path))
                name = c.run(f.read(n)).decode(encoding)
                off, stored, size = u32(), u32(), u32()
                if off + stored > self.file_size:
                    raise ValueError('entry past EOF: %s' % name)
                self.entries.append((name, off, stored, size))
            self.dir_end = f.tell()
        self.index = {norm(e[0]): e for e in self.entries}

    def read(self, name):
        e = self.index[norm(name)] if isinstance(name, str) else name
        with open(self.path, 'rb') as f:
            f.seek(e[1])
            raw = f.read(e[2])
        data = raw
        if e[2] != e[3]:
            data = zlib.decompress(raw)
        elif raw[:1] == b'x':
            # the compressed length can equal the original length (298 small files in the
            # shipped archives), so stored == size does not prove the entry is stored raw
            try:
                out = zlib.decompress(raw)
                if len(out) == e[3]:
                    data = out
            except zlib.error:
                pass
        if len(data) != e[3]:
            raise ValueError('size mismatch: %s' % e[0])
        return data


def norm(name):
    return name.replace('/', '\\').lstrip('\\').lower()


def write(path, files, encoding='cp1251'):
    """files: iterable of (name, bytes). Never point this at a game archive in place.

    Every entry is compressed, even when that makes it longer: the game inflates
    all of them and has no path for raw bytes."""
    items = []
    for name, data in files:
        stored = zlib.compress(data, 9)
        items.append((name.encode(encoding), stored, len(data)))
    dir_len = sum(16 + len(n) for n, _, _ in items)
    off, plain = 16 + dir_len, bytearray()
    for n, stored, size in items:
        plain += struct.pack('<I', len(n)) + n + struct.pack('<III', off, len(stored), size)
        off += len(stored)
    with open(path, 'wb') as f:
        f.write(b'AZP\x01' + struct.pack('<III', 16 + dir_len, 6, len(items)))
        f.write(Cipher().run(bytes(plain), encrypt=True))
        for _, stored, _ in items:
            f.write(stored)
