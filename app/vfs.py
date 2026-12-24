"""One view of a game's files, whichever kind of install it is.

Paths are lower case with forward slashes. Both game families use the same names (ini/items/weaponinfo,
actors/items/x.act, bmp/items/x.e5b): the newer one relative to its Data folder, the older one relative to
the game folder. Layers are listed lowest first; a later layer replaces the whole file.
"""
import hashlib
import json
import os
import zipfile

import azp

E5_FOLDERS = ('ini', 'actorsini', 'actors', 'bmp', 'media', 'inventoryini', 'shopini', 'worldini', 'sounds',
              'quests', 'media.pack')
OUTPUT_MOD = 'itemkit'
OUTPUT_ID = 762000001
MANIFEST = 'itemkit_installed.json'


def norm(path):
    return path.replace('\\', '/').strip('/').lower()


def file_md5(path):
    with open(path, 'rb') as f:
        return hashlib.md5(f.read()).hexdigest()


def real_path(root, rel):
    """rel under root, matching whatever case is already on disk."""
    cur = root
    for part in rel.replace('\\', '/').split('/'):
        hit = None
        if os.path.isdir(cur):
            hit = next((n for n in os.listdir(cur) if n.lower() == part.lower()), None)
        cur = os.path.join(cur, hit or part)
    return cur


def read_json(path, default):
    try:
        with open(path, encoding='utf-8-sig') as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


class Layer:
    def __init__(self, name, kind, path, files):
        self.name, self.kind, self.path, self.files = name, kind, path, files   # files: {norm: opaque key}
        self._zip = self._azp = None

    def read(self, key):
        item = self.files[key]
        if self.kind == 'folder':
            with open(item, 'rb') as f:
                return f.read()
        if self.kind == 'zip':
            self._zip = self._zip or zipfile.ZipFile(self.path)
            return self._zip.read(item)
        self._azp = self._azp or azp.Azp(self.path)
        return self._azp.read(item)


def zip_layer(path, name):
    with zipfile.ZipFile(path) as z:
        files = {norm(i.filename): i for i in z.infolist() if not i.is_dir()}
    return Layer(name, 'zip', path, files)


def azp_layer(path, name):
    archive = azp.Azp(path)
    layer = Layer(name, 'azp', path, {norm(e[0]): e for e in archive.entries})
    layer._azp = archive
    return layer


def folder_layer(path, name, only=None):
    """only: top-level folder names to include (the old games keep their files beside the exe)."""
    files = {}
    ours = {norm(k): v for k, v in read_json(os.path.join(path, MANIFEST), {}).get('files', {}).items()}
    for top in os.listdir(path):
        full = os.path.join(path, top)
        if only and top.lower() not in only:
            continue
        if os.path.isfile(full):
            if not only:
                files[norm(top)] = full
            continue
        for base, _, names in os.walk(full):
            for n in names:
                p = os.path.join(base, n)
                rel = norm(os.path.relpath(p, path))
                entry = ours.get(rel)
                if entry and file_md5(p) == entry['md5']:       # our own installed edit is not part of the game
                    if not entry.get('backup'):
                        continue
                    p = os.path.join(path, entry['backup'])     # the loose file that was there before it
                files[rel] = p
    return Layer(name, 'folder', path, files)


def detect(path):
    """(kind, root) for a game folder, or a file or folder just inside it; raises ValueError."""
    path = os.path.normpath(str(path or '').strip().strip('"'))
    if os.path.isfile(path):
        path = os.path.dirname(path)
    for root in (path, os.path.dirname(path)):
        if os.path.isfile(os.path.join(root, 'Data', 'HardLife.zip')):
            return 'hl', root
        if os.path.isfile(real_path(root, 'INI/vfs.ini')):
            return 'e5', root
    raise ValueError('That is not a 7.62 game folder. It should hold either Data\\HardLife.zip or INI\\vfs.ini.')


def hl_mods(root):
    """Every mod the game could load: [{folder, path, name, id, start_after}]."""
    found = []
    places = [os.path.join(root, 'Mods')]
    apps = os.path.dirname(os.path.dirname(root))
    places.append(os.path.join(apps, 'workshop', 'content', '306290'))
    for place in places:
        if not os.path.isdir(place):
            continue
        for folder in sorted(os.listdir(place)):
            p = os.path.join(place, folder)
            if not os.path.isdir(p) or folder == OUTPUT_MOD:
                continue
            info = read_json(os.path.join(p, 'modinfo.config'), {})
            ident = info.get('steam_id') or (int(folder) if folder.isdigit() else 0)
            found.append({'folder': folder, 'path': p, 'name': info.get('name') or folder, 'id': ident,
                          'start_after': info.get('start_after') or []})
    return found


def order_mods(mods, enabled):
    """The enabled mods in load order: the order listed, moved only as far as start_after demands."""
    by_id = {m['id']: m for m in mods}
    queue = [by_id[i] for i in enabled if i in by_id]
    done, out = set(), []

    def add(m, seen):
        if m['id'] in done or m['id'] in seen:
            return
        for dep in m['start_after']:
            if dep in by_id and by_id[dep] in queue:
                add(by_id[dep], seen | {m['id']})
        done.add(m['id'])
        out.append(m)

    for m in queue:
        add(m, set())
    return out


def vfs_list(text):
    """Archive names in INI/vfs.ini, highest priority first."""
    out = []
    for line in text.splitlines():
        line = line.split('//')[0].strip()
        if line.upper() == 'END':
            break
        out += [p for p in line.split('"')[1::2] if p]
    return out


class Game:
    def __init__(self, path, lang='en', mods=None):
        """mods: for the newer game, the mod ids to load; for the older, the archive names. None = as the game has it."""
        self.kind, self.root = detect(path)
        self.lang = lang
        self.layers, self.available, self.enabled = [], [], []
        getattr(self, '_open_' + self.kind)(mods)
        self.index = {}
        for n, layer in enumerate(self.layers):
            for key in layer.files:
                self.index.setdefault(key, []).append(n)

    def _open_hl(self, mods):
        data = os.path.join(self.root, 'Data')
        self.layers.append(zip_layer(os.path.join(data, 'HardLife.zip'), 'HardLife.zip'))
        lang_zip = os.path.join(data, 'HardLife_En.zip')
        if self.lang == 'en' and os.path.isfile(lang_zip):
            self.layers.append(zip_layer(lang_zip, 'HardLife_En.zip'))
        self.layers.append(folder_layer(data, 'Data folder'))
        all_mods = hl_mods(self.root)
        listed = read_json(os.path.join(self.root, 'Mods', 'global.config'), [])
        listed = [i for i in listed if i != OUTPUT_ID]
        wanted = listed if mods is None else [int(i) for i in mods]
        chosen = order_mods(all_mods, wanted)
        self.enabled = [m['id'] for m in chosen]
        self.available = [{'id': m['id'], 'name': m['name']} for m in all_mods]
        for m in chosen:
            own = os.path.join(m['path'], 'Data')
            if os.path.isdir(own):
                self.layers.append(folder_layer(own, m['name']))
            for stem in ('Data', 'Language'):
                z = os.path.join(m['path'], '%s_%s.zip' % (stem, self.lang))
                if os.path.isfile(z):
                    self.layers.append(zip_layer(z, '%s (%s)' % (m['name'], os.path.basename(z))))

    def _open_e5(self, mods):
        with open(real_path(self.root, 'INI/vfs.ini'), encoding='cp1251', errors='replace') as f:
            listed = vfs_list(f.read())
        present = [n for n in listed if os.path.isfile(real_path(self.root, n))]
        extra = sorted(n for n in os.listdir(self.root)
                       if n.lower().endswith('.azp') and n.lower() not in {p.lower() for p in listed}
                       and _is_content(os.path.join(self.root, n)))
        self.available = [{'id': n, 'name': n} for n in present + extra]
        self.enabled = present if mods is None else [n for n in present + extra if n in mods]
        for name in reversed(self.enabled):
            self.layers.append(azp_layer(real_path(self.root, name), name))
        self.layers.append(folder_layer(self.root, 'loose files', E5_FOLDERS))

    def has(self, path):
        return norm(path) in self.index

    def read(self, path):
        key = norm(path)
        if key not in self.index:
            raise FileNotFoundError(path)
        return self.layers[self.index[key][-1]].read(key)

    def sources(self, path):
        """Names of every layer holding the file, the winner last."""
        return [self.layers[n].name for n in self.index.get(norm(path), [])]

    def list(self, prefix):
        prefix = norm(prefix) + '/'
        return sorted(k for k in self.index if k.startswith(prefix))


def _is_content(path):
    """An archive left out of vfs.ini that still holds item data (a mod that is switched off)."""
    try:
        return any(norm(e[0]).startswith('ini/items/') for e in azp.Azp(path).entries)
    except (ValueError, OSError):
        return False
