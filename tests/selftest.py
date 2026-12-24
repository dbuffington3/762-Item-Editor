"""Drive every editing path the way the page does, against your own install. Nothing is written to the game:
all changes go to a temporary folder that is deleted afterwards.

    python tests/selftest.py "D:\\Games\\7.62" ["D:\\Games\\7.62 Hard Life" ...]
"""
import base64
import io
import os
import shutil
import sys
import tempfile
import traceback
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app'))
import catalog          # noqa: E402
import images           # noqa: E402
import server as S      # noqa: E402

failures = []


def check(name, fn):
    try:
        note = fn()
        print('  ok    %-34s %s' % (name, note if note is not None else ''))
    except Exception as e:
        failures.append(name)
        print('  FAIL  %-34s %s: %s' % (name, type(e).__name__, e))
        traceback.print_exc(limit=-3)


def want(condition, message='unexpected result'):
    if not condition:
        raise AssertionError(message)


def run(game):
    print('==', game)
    a = S.APP_STATE
    a.open(game)
    c = a.catalog
    weapons = S.item_list({'cat': 'weapon'})
    pick = None
    for row in weapons:                          # a weapon with everything: icon, model, price
        it = S.item({'cat': 'weapon', 'id': row['id']})
        if it['has_icon'] and it['model'] and it['price'] is not None:
            pick = it
            break
    want(pick, 'no complete weapon found')
    wid = pick['id']
    weight = next(f for f in pick['fields'] if f['label'] == 'Weight')
    copy = 'itemkit selftest rifle'

    check('list every category', lambda: ', '.join('%s %d' % (k, len(S.item_list({'cat': k})))
                                                   for k in catalog.CATEGORIES if c.records(k)))

    def every_page():
        n = 0
        for cat in catalog.CATEGORIES:
            for row in S.item_list({'cat': cat})[::7]:
                S.item({'cat': cat, 'id': row['id']})
                n += 1
        return '%d item pages' % n
    check('open every 7th item', every_page)

    def edit():
        S.edit({'cat': 'weapon', 'id': wid, 'changes': {str(weight['i']): '1234'}})
        now = S.item({'cat': 'weapon', 'id': wid})
        want(next(f for f in now['fields'] if f['label'] == 'Weight')['value'] == '1234')
    check('change a stat', edit)

    def words():
        S.text({'id': wid, 'name': 'Selftest name', 'description': 'Line one.\nLine two.'})
        S.price({'id': wid, 'price': '4321'})
        now = S.item({'cat': 'weapon', 'id': wid})
        want(now['name'] == 'Selftest name' and 'Line two' in now['description'], repr(now['name']))
        want(float(now['price']) == 4321, repr(now['price']))
    check('name, description, price', words)

    def clone():
        S.clone({'cat': 'weapon', 'source': wid, 'id': copy, 'name': 'Selftest copy'})
        now = S.item({'cat': 'weapon', 'id': copy})
        want(now['name'] == 'Selftest copy' and now['has_icon'] and now['model'])
    check('copy as new item', clone)

    def shop():
        for kind in sorted({s['type'] for s in c.shops()}):
            target = next(s for s in c.shops() if s['type'] == kind)
            S.shop_add({'shop': target['path'], 'id': copy, 'level': '1', 'price': '99'})
            want(any(s['path'] == target['path'] for s in S.item({'cat': 'weapon', 'id': copy})['shops']),
                 'not listed in ' + target['path'])
        return 'every shop type'
    check('put in a shop', shop)

    def model():
        data = S.APP_STATE.assets.export_obj(pick['model'], wid)
        z = zipfile.ZipFile(io.BytesIO(data))
        obj = z.read(next(n for n in z.namelist() if n.endswith('.obj'))).decode()
        png = base64.b64encode(images.png((8, 8, bytearray(b'\x80\x40\x20\xff' * 64)))).decode()
        body = {'cat': 'weapon', 'id': copy, 'obj': obj, 'texture': png, 'preview': True}
        shown = S.import_model(body)
        want(shown['triangles'] > 0)
        S.import_model(dict(body, preview=False))
        now = S.item({'cat': 'weapon', 'id': copy})
        want(now['model'] != pick['model'], 'model path did not change')
        back = S.model({'cat': 'weapon', 'id': copy})
        want(sum(len(p['faces']) for p in back['parts']) >= shown['triangles'])
        for part in back['parts']:
            want(S.APP_STATE.assets.texture(part['texture']), 'texture did not load')
        want(S.item({'cat': 'weapon', 'id': wid})['model'] == pick['model'], 'the original changed too')
        return '%d triangles out and back' % shown['triangles']
    check('export and import a model', model)

    def icon():
        png = base64.b64encode(images.png((40, 20, bytearray(b'\x20\xc0\x20\xff' * 800)))).decode()
        S.import_icon({'cat': 'weapon', 'id': copy, 'png': png})
        got = images.png_read(S.icon({'cat': 'weapon', 'id': copy})[0])
        want((got[0], got[1]) == (40, 20), 'icon is %dx%d' % got[:2])
    check('replace an icon', icon)

    def person():
        for row in S.people({}):
            p = S.person({'path': row['path']})
            skill = next((f for f in p['fields'] if f['group'] == 'Skills'), None)
            if skill and p['gear']:
                break
        else:
            raise AssertionError('nobody has both skills and gear')
        S.person_save({'path': p['path'], 'changes': {str(skill['i']): '77'}, 'gear': {'0': copy}})
        now = S.person({'path': p['path']})
        want(next(f for f in now['fields'] if f['i'] == skill['i'])['value'] == '77')
        want(now['gear'][0]['id'] == copy, repr(now['gear'][0]))
        return p['name']
    check('change a character', person)

    def place():
        sector = next(s for s in S.sectors({}) if s['places'] and a.maps.places(s['path']))
        first = a.maps.places(sector['path'])[0]
        S.places_save({'path': sector['path'], 'moves': {'0': [first['x'] + 3, first['y'], first['z']]}})
        want(abs(a.maps.places(sector['path'])[0]['x'] - first['x'] - 3) < 1e-4)
        picture = images.png_read(S.mapview({'path': sector['path']})[0])
        return '%s, %d sectors, picture %dx%d' % (sector['level'], len(S.sectors({})), picture[0], picture[1])
    check('draw a map and move a place', place)

    def saved():
        again = catalog.Catalog(catalog.Project(a.game, a.project.folder))
        want(copy.lower() in again.records('weapon'), 'copy lost on reopening')
        want(not a.project.stale(), 'reported stale: %s' % a.project.stale())
        return '%d files changed' % len(a.project.edits)
    check('reopen the project', saved)

    def revert():
        S.revert_file({'paths': sorted(a.project.edits)})
        want(not a.project.edits and copy.lower() not in c.records('weapon'))
        want(S.item({'cat': 'weapon', 'id': wid})['name'] == pick['name'])
    check('undo everything', revert)


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    temp = tempfile.mkdtemp(prefix='itemkit-selftest-')
    S.WORK, S.CONFIG = temp, os.path.join(temp, 'settings.json')
    S.APP_STATE.settings = {}
    try:
        for game in sys.argv[1:]:
            check('open ' + os.path.basename(game), lambda: run(game))
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    print('\n%s' % ('All passed.' if not failures else 'FAILED: ' + ', '.join(failures)))
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
