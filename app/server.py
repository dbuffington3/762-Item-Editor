"""itemkit: a local editor for 7.62 items and people. Listens on 127.0.0.1 only.

    python app/server.py [--port 8770] [--game "D:\\Games\\7.62"] [--open]
"""
import argparse
import base64
import hashlib
import json
import os
import re
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

sys.dont_write_bytecode = True
APP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP)                 # the bundled Python does not add the script's folder itself
ROOT = os.path.dirname(APP)

import assets as assets_mod            # noqa: E402
import catalog                         # noqa: E402
import comfy                           # noqa: E402
import glb                             # noqa: E402
import maps as maps_mod                # noqa: E402
import install                         # noqa: E402
import vfs                             # noqa: E402

WORK = os.path.join(ROOT, 'work')
CONFIG = os.path.join(WORK, 'settings.json')
LOCK = threading.RLock()               # one request touches the catalogue at a time


def steam_libraries():
    roots = []
    try:
        import winreg
        for hive, key, value in ((winreg.HKEY_CURRENT_USER, r'Software\Valve\Steam', 'SteamPath'),
                                 (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Valve\Steam', 'InstallPath')):
            try:
                with winreg.OpenKey(hive, key) as k:
                    roots.append(winreg.QueryValueEx(k, value)[0])
            except OSError:
                pass
    except ImportError:
        pass
    roots.append(os.path.join(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)'), 'Steam'))
    out = []
    for root in roots:
        out.append(root)
        try:
            with open(os.path.join(root, 'steamapps', 'libraryfolders.vdf'), encoding='utf-8', errors='replace') as f:
                out += [m.replace('\\\\', '\\') for m in re.findall(r'"path"\s+"([^"]*)"', f.read())]
        except OSError:
            pass
    return list({os.path.normcase(os.path.normpath(p)): os.path.normpath(p) for p in out}.values())


def find_games():
    found = []
    for lib in steam_libraries():
        common = os.path.join(lib, 'steamapps', 'common')
        if not os.path.isdir(common):
            continue
        for name in sorted(os.listdir(common)):
            if '7.62' in name or 'brigade' in name.lower():
                try:
                    kind, root = vfs.detect(os.path.join(common, name))
                    found.append({'path': root, 'kind': kind, 'name': name})
                except ValueError:
                    pass
    return found


class App:
    def __init__(self):
        self.settings = vfs.read_json(CONFIG, {})
        self.game = self.project = self.catalog = self.assets = self.maps = None
        self.error = ''

    def remember(self):
        os.makedirs(WORK, exist_ok=True)
        with open(CONFIG, 'w', encoding='utf-8') as f:
            json.dump(self.settings, f, indent=1)

    def open(self, path, mods=None, lang='en'):
        game = vfs.Game(path, lang=lang, mods=mods)
        # one set of edits per game folder and mod selection: files differ between them
        stamp = hashlib.md5(json.dumps([os.path.normcase(game.root), lang, game.enabled]).encode()).hexdigest()[:8]
        folder = os.path.join(WORK, 'projects', '%s-%s' % (game.kind, stamp))
        project = catalog.Project(game, folder)
        cat = catalog.Catalog(project)
        cat.records('weapon')
        self.game, self.project, self.catalog, self.assets = game, project, cat, assets_mod.Assets(project)
        self.maps = maps_mod.Maps(project, os.path.join(folder, 'maps'))
        self.settings.update(path=game.root, lang=lang)
        self.settings.setdefault('mods', {})[os.path.normcase(game.root)] = game.enabled if mods is not None else None
        self.error = ''
        self.remember()

    def open_last(self, path=None):
        path = path or self.settings.get('path') or next((g['path'] for g in find_games()), None)
        if not path:
            return
        try:
            key = os.path.normcase(vfs.detect(path)[1])
            self.open(path, self.settings.get('mods', {}).get(key), self.settings.get('lang', 'en'))
        except (ValueError, OSError) as e:
            self.error = str(e)

    def need(self):
        if not self.catalog:
            raise ValueError(self.error or 'Choose your game folder first.')
        return self.catalog


APP_STATE = App()


# ---------------------------------------------------------------- answers
def state(q):
    a = APP_STATE
    out = {'games': find_games(), 'error': a.error, 'open': None}
    if a.catalog:
        out['open'] = {
            'path': a.game.root, 'kind': a.game.kind, 'lang': a.game.lang,
            'mods': [dict(m, on=m['id'] in a.game.enabled) for m in a.game.available],
            'edits': sorted(a.project.edits), 'stale': a.project.stale(), **install.status(a.project),
            'categories': [{'key': k, 'label': v[0], 'count': len(a.catalog.records(k))}
                           for k, v in catalog.CATEGORIES.items() if a.catalog.records(k)],
            'running': install.running_game(),
        }
    return out


def brief(cat, rec):
    c = APP_STATE.catalog
    if cat == 'weapon':
        return '%s · %s' % (c.value(cat, rec, 'Class'), c.value(cat, rec, 'Caliber'))
    if cat in ('clip', 'ammo'):
        return c.value(cat, rec, 'Caliber')
    if cat == 'box':
        return c.value(cat, rec, 'Ammo')
    if cat == 'addon':
        return ', '.join('%s %s' % s for s in c.addon_plugs(rec)[:1])
    if cat == 'gear':
        return c.value(cat, rec, 'Class')
    return ''


def item_list(q):
    c = APP_STATE.need()
    cat = q['cat']
    rows = [{'id': r.name, 'name': c.display(r.name), 'info': brief(cat, r)} for r in c.records(cat).values()]
    return sorted(rows, key=lambda r: r['name'].lower())


def item(q):
    c, a = APP_STATE.need(), APP_STATE.assets
    cat, ident = q['cat'], q['id']
    rec = c.record(cat, ident)
    path = catalog.CATEGORIES[cat][1]
    icon, model = c.asset_fields(cat, rec)
    display, description = c.names().get(rec.name.lower(), ('', ''))
    toks = rec.tokens
    fields = [{'i': i, 'label': label, 'value': toks[i].value, 'quoted': toks[i].quoted,
               'locked': toks[i].value == rec.name and i <= 1} for label, i in c.fields(cat, rec)]
    shops = {s['path']: s for s in c.shops()}
    used = c.usage().get(rec.name.lower(), [])
    files = [{'path': path, 'from': c.p.game.sources(path), 'edited': vfs.norm(path) in c.p.edits}]
    for side in c.side_files(rec.name):
        files.append({'path': side, 'from': c.p.game.sources(side), 'edited': side in c.p.edits})
    for asset in (icon, model, model and model + '.inf'):
        if asset and c.p.exists(asset):
            files.append({'path': asset, 'from': c.p.game.sources(asset), 'edited': vfs.norm(asset) in c.p.edits})
    sounds = [t.value for t in toks if t.quoted and t.value.lower().endswith('.wav')]
    return {
        'id': rec.name, 'cat': cat, 'name': display or rec.name, 'description': description,
        'price': c.price(rec.name), 'fields': fields, 'files': files, 'sounds': sounds,
        'has_icon': bool(icon and c.p.exists(icon)), 'model': model if model and c.p.exists(model) else None,
        'related': [{'heading': h, 'cat': k, 'items': sorted(
            ({'id': i, 'name': c.display(i)} for i in ids), key=lambda x: x['name'].lower())}
            for h, k, ids in c.related(cat, rec.name)],
        'shops': [shops[p] for p in used if p in shops],
        'carried': [p for p in used if p.startswith('inventoryini/')],
        'raw': c.p.doc(path).text[rec.start:rec.end],
    }


def all_shops(q):
    return APP_STATE.need().shops()


def people(q):
    c = APP_STATE.need()
    rows = [dict(v, folder=k.rsplit('/', 1)[0][len('actorsini'):].strip('/')) for k, v in c.people().items()]
    return sorted(rows, key=lambda r: (r['folder'], r['name'].lower()))


def person(q):
    c = APP_STATE.need()
    path = vfs.norm(q['path'])
    if path not in c.people():
        raise ValueError('No such character.')
    fields = [{'i': i, 'group': g, 'label': label, 'value': t.value}
              for i, (g, label, t) in enumerate(c.person_fields(path))]
    inv = c.inventory_path(path)
    gear = []
    if inv and c.p.exists(inv):
        index = {}
        for cat in catalog.CATEGORIES:
            for low in c.records(cat):
                index.setdefault(low, cat)
        gear = [{'i': i, 'id': t.value, 'name': c.display(t.value), 'cat': index.get(t.value.lower()),
                 'stage': stage, 'variant': variant}
                for i, (t, stage, variant) in enumerate(c.gear_list(inv))]
    sharers = [name for other, name in c.gear_users(inv) if other != path]
    return dict(c.people()[path], fields=fields, inventory=inv, gear=gear, sharers=sharers,
                files=[{'path': p, 'from': c.p.game.sources(p), 'edited': p in c.p.edits}
                       for p in (path, inv) if p and c.p.exists(p)])


def model(q):
    c, a = APP_STATE.need(), APP_STATE.assets
    _, path = c.asset_fields(q['cat'], c.record(q['cat'], q['id']))
    if not path or not c.p.exists(path):
        raise ValueError('This item has no model.')
    return a.model(path)


def compare(q):
    c = APP_STATE.need()
    cat = q['cat']
    out = []
    for ident in q['ids'].split('\n')[:6]:
        rec = c.record(cat, ident)
        out.append({'id': rec.name, 'name': c.display(rec.name), 'price': c.price(rec.name),
                    'fields': {label: rec.tokens[i].value for label, i in c.fields(cat, rec)}})
    return out


def sectors(q):
    APP_STATE.need()
    return APP_STATE.maps.sectors()


def sector(q):
    APP_STATE.need()
    _, mapping = APP_STATE.maps.view(q['path'])
    path = vfs.norm(q['path']) + '.places'
    return {'map': mapping, 'places': APP_STATE.maps.places(q['path']), 'edited': path in APP_STATE.project.edits}


def comfy_status(q):
    return comfy.status(q.get('url') or None)


def comfy_poll(q):
    return {'result': comfy.poll(q['url'], q['job'])}


GET = {'/api/comfy': comfy_status, '/api/comfy-job': comfy_poll, '/api/sectors': sectors, '/api/sector': sector, '/api/state': state, '/api/list': item_list, '/api/item': item, '/api/shops': all_shops,
       '/api/people': people, '/api/person': person, '/api/model': model, '/api/compare': compare,
       '/api/dirs': lambda q: list_dirs(q.get('path', ''))}


def list_dirs(path):
    """A folder browser for choosing the game (the bundled Python has no window toolkit)."""
    if not path:
        drives = ['%s:\\' % d for d in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ' if os.path.exists('%s:\\' % d)]
        return {'path': '', 'up': None, 'dirs': [{'name': d, 'path': d} for d in drives], 'game': False}
    path = os.path.abspath(path)
    try:
        names = sorted((e.name for e in os.scandir(path) if e.is_dir()), key=str.lower)
    except OSError as e:
        raise ValueError('Cannot open that folder: %s' % e.strerror)
    try:
        vfs.detect(path)
        is_game = True
    except ValueError:
        is_game = False
    up = os.path.dirname(path)
    return {'path': path, 'up': '' if up == path else up, 'game': is_game,
            'dirs': [{'name': n, 'path': os.path.join(path, n)} for n in names]}


def done(result=None):
    APP_STATE.assets.clear()
    return {'ok': True, 'result': result, 'edits': sorted(APP_STATE.project.edits)}


def open_game(b):
    APP_STATE.open(b['path'], b.get('mods'), b.get('lang', 'en'))
    return {'ok': True}


def edit(b):
    APP_STATE.need().edit(b['cat'], b['id'], b['changes'])
    return done()


def text(b):
    APP_STATE.need().set_text(b['id'], b['name'], b['description'])
    return done()


def price(b):
    APP_STATE.need().set_price(b['id'], str(b['price']))
    return done()


def clone(b):
    return done(APP_STATE.need().clone(b['cat'], b['source'], b['id'], b.get('name', '')))


def shop_add(b):
    APP_STATE.need().add_to_shop(b['shop'], b['id'], str(b.get('level', 1)), str(b.get('price', 100)))
    return done()


def undo(b):
    APP_STATE.need().undo_record(b['cat'], b['id'])
    return done()


def revert_file(b):
    c = APP_STATE.need()
    for path in b.get('paths') or [b['path']]:
        c.p.revert(path)
    c.reload()
    return done()


def person_save(b):
    APP_STATE.need().edit_person(b['path'], b.get('changes', {}), b.get('gear'))
    return done()


def do_install(b):
    APP_STATE.need()
    return done(install.install(APP_STATE.project))


def uninstall(b):
    APP_STATE.need()
    return done(install.remove(APP_STATE.game))


def import_model(b):
    c = APP_STATE.need()
    out = assets_mod.import_model(
        c, APP_STATE.assets, b['cat'], b['id'], b['obj'], b.get('texture'), turn=tuple(map(float, b.get('turn', (0, 0, 0)))),
        scale=float(b.get('scale', 1)), offset=tuple(map(float, b.get('offset', (0, 0, 0)))),
        auto_fit=bool(b.get('fit', True)), preview=bool(b.get('preview')))
    return out if b.get('preview') else done(out)


def import_icon(b):
    return done(assets_mod.import_icon(APP_STATE.need(), APP_STATE.assets, b['cat'], b['id'], b['png']))


def places_save(b):
    APP_STATE.need()
    APP_STATE.maps.move(b['path'], b['moves'])
    return done()


def comfy_start(b):
    return {'job': comfy.start(b['url'], b['image'], b.get('faces', 5000), b.get('texture', 1024), b.get('seed', 42))}


def glb_convert(b):
    obj, tex, mime, triangles = glb.to_obj(base64.b64decode(b['glb']))
    return {'obj': obj, 'texture': base64.b64encode(tex).decode() if tex else None, 'mime': mime,
            'triangles': triangles}


POST = {'/api/places': places_save, '/api/comfy-start': comfy_start, '/api/glb': glb_convert, '/api/open': open_game, '/api/edit': edit, '/api/text': text, '/api/price': price, '/api/clone': clone,
        '/api/shop-add': shop_add, '/api/undo': undo, '/api/revert-file': revert_file, '/api/person-save': person_save,
        '/api/install': do_install, '/api/uninstall': uninstall, '/api/import-model': import_model,
        '/api/import-icon': import_icon}


# ---------------------------------------------------------------- pictures and downloads
def icon(q):
    c = APP_STATE.need()
    descriptor, _ = c.asset_fields(q['cat'], c.record(q['cat'], q['id']))
    return APP_STATE.assets.icon(descriptor), 'image/png', None


def portrait(q):
    APP_STATE.need()
    return APP_STATE.assets.portrait(q.get('actor', '')), 'image/png', None


def texture(q):
    APP_STATE.need()
    return APP_STATE.assets.texture(q.get('name', '')), 'image/png', None


def sound(q):
    c = APP_STATE.need()
    path = 'sounds/' + vfs.norm(q['name'])
    if not path.endswith(('.wav', '.ogg')) or '..' in path or not c.p.exists(path):
        return None, 'audio/wav', None
    return c.p.read(path), 'audio/wav' if path.endswith('.wav') else 'audio/ogg', None


def mapview(q):
    APP_STATE.need()
    return APP_STATE.maps.view(q['path'])[0], 'image/png', None


def export_obj(q):
    c = APP_STATE.need()
    rec = c.record(q['cat'], q['id'])
    _, path = c.asset_fields(q['cat'], rec)
    if not path or not c.p.exists(path):
        raise ValueError('This item has no model.')
    name = re.sub(r'[^A-Za-z0-9_.-]+', '_', rec.name) + '.zip'
    return APP_STATE.assets.export_obj(path, rec.name), 'application/zip', name


BINARY = {'/mapview': mapview, '/icon': icon, '/portrait': portrait, '/texture': texture, '/sound': sound, '/export': export_obj}
TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8'}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype='application/json; charset=utf-8', filename=None, cache=False):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode('utf-8', 'replace')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'max-age=300' if cache else 'no-store')
        if filename:
            self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + quote(filename))
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        """Refuse other sites reaching this server through the browser (rebinding, cross-site posts)."""
        ok = ('127.0.0.1:%d' % self.server.server_port, 'localhost:%d' % self.server.server_port)
        origin = self.headers.get('Origin')
        return self.headers.get('Host') in ok and (origin is None or urlparse(origin).netloc in ok)

    def do_GET(self):
        u = urlparse(self.path)
        if not self.local():
            return self.send(403, {'error': 'local only'})
        q = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        try:
            if u.path in GET:
                if u.path.startswith('/api/comfy'):
                    out = GET[u.path](q)
                else:
                    with LOCK:
                        out = GET[u.path](q)
                return self.send(200, out)
            if u.path in BINARY:
                with LOCK:
                    data, ctype, name = BINARY[u.path](q)
                if data is None:
                    return self.send(404, {'error': 'not found'})
                return self.send(200, data, ctype, name, cache=u.path != '/export')
            name = 'index.html' if u.path == '/' else u.path.lstrip('/')
            page = os.path.join(ROOT, 'web', name)
            ext = os.path.splitext(name)[1]
            if ext in TYPES and re.fullmatch(r'[\w.-]+', name) and os.path.isfile(page):
                with open(page, 'rb') as f:
                    return self.send(200, f.read(), TYPES[ext])
            self.send(404, {'error': 'not found'})
        except Exception as e:                  # the page shows the message
            self.send(400, {'error': str(e) or type(e).__name__})

    def do_POST(self):
        length = self.headers.get('Content-Length', '')
        length = int(length) if length.isdigit() else 0
        if not self.local() or self.headers.get('Content-Type') != 'application/json' or length > 40_000_000:
            self.rfile.read(min(length, 40_000_000))    # or Windows may drop the reply
            return self.send(403, {'error': 'local only'})
        if self.path not in POST:
            self.rfile.read(length)
            return self.send(404, {'error': 'not found'})
        try:
            body = json.loads(self.rfile.read(length) or b'{}')
            if self.path in ('/api/comfy-start', '/api/glb'):
                out = POST[self.path](body)
            else:
                with LOCK:
                    out = POST[self.path](body)
            self.send(200, out)
        except Exception as e:
            self.send(400, {'error': str(e) or type(e).__name__})


class Server(ThreadingHTTPServer):
    # on Windows "reuse" would let a second copy share the port and answer half the requests
    allow_reuse_address = False


def main():
    ap = argparse.ArgumentParser(description='Editor for 7.62 items and people.')
    ap.add_argument('--port', type=int, default=8770)
    ap.add_argument('--game')
    ap.add_argument('--open', action='store_true', help='open the browser')
    a = ap.parse_args()
    url = 'http://127.0.0.1:%d' % a.port
    try:
        server = Server(('127.0.0.1', a.port), Handler)
    except OSError:
        print('Port %d is busy. itemkit may already be running: %s' % (a.port, url))
        if a.open:
            webbrowser.open(url)
        return
    APP_STATE.open_last(a.game)
    print('itemkit is running at %s\nClose this window (or press Ctrl+C) to stop it.' % url)
    if a.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
