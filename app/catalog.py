"""The items, people and shops of one game, read from its files plus the user's unsaved-to-game edits.

Edits never touch the game. Each changed game file is kept whole under <project>/files/, and the catalog
reads that copy in preference to the game's. install.py puts the copies into the game.
"""
import hashlib
import json
import os
import re

import textdoc
import vfs
from textdoc import is_number

ITEMS = 'ini/items/'
SLOTS = ('Laser', 'Light', 'Scope', 'Bipod', 'Silencer', 'ILauncher', 'Bayonet', 'Magazine', 'Stock')
CATEGORIES = {
    # key: (label, file, how a record starts)
    'weapon': ('Weapons', ITEMS + 'weaponinfo', textdoc.keyword('ITEM')),
    'addon': ('Attachments', ITEMS + 'addoninfo', textdoc.keyword('Addon')),
    'clip': ('Magazines', ITEMS + 'clipinfo', textdoc.keyword('CLIP')),
    'box': ('Ammo boxes', ITEMS + 'clipinfo', textdoc.keyword('BOX')),
    'ammo': ('Ammunition', ITEMS + 'ammoinfo', textdoc.ammo),
    'grenade': ('Grenades', ITEMS + 'grenadeinfo', textdoc.named),
    'mine': ('Mines', ITEMS + 'mineinfo', textdoc.keyword('Mine')),
    'armour': ('Armour', ITEMS + 'armourinfo', textdoc.named),
    'gear': ('Gear and medicine', ITEMS + 'items', textdoc.named),
    'key': ('Quest items', ITEMS + 'keyitems', textdoc.named),
}
KEYS = {
    'weapon': 'Class Caliber Weight PrepareTime SingleFireTime BurstFireTime SpeedModifier Resource DirtResource '
              'MisfireProb HeatCapacity Single Burst CutOff BurstHitStart MaxRange EffectiveRange RangeCurvature '
              'Balance Unfold ClipInSound ClipOutSound ReLockSound ShootSound ATT StdPlug ACTOR IMAGE HANDS USEPREFIX',
    'addon': 'Sound DayScope NightScope Collimator Distance ViewAngle ShadowImpact BlocksAiming Visible SingleUse '
             'SilencingValue ShootSound GrenadeType GrenadeCount IsLauncher ACTOR IMAGE WEIGHT Resource USEPREFIX '
             + ' '.join(SLOTS),
    'clip': 'CLIP CHAIN ForceDouble ACTOR USEPREFIX IMAGE DEFAMMO',
    'ammo': 'ACTOR IMAGE WEIGHT SHOTGUN USEPREFIX',
    'grenade': 'WaveAmmo',
    'mine': 'Type Hidden ActivationTime ActionSound ExplForce ACTOR IMAGE WEIGHT',
    'armour': 'Body Head Slot Slots Covers ACTOR IMAGE WEIGHT USEPREFIX',
    'gear': 'Usages Speed Energy ADuration HealsDamages FOR Uniform',
    'key': 'UseString',
    'box': '',
}
KEYS = {k: {w.lower(): w for w in v.split()} for k, v in KEYS.items()}
# names for values identified only by their position before the first key word
POSITIONAL = {
    'weapon': ['ID'],
    'addon': ['ID'],
    'mine': ['ID'],
    'clip': ['ID', 'Caliber', 'Plug', 'Rounds', 'Weight', 'Double clip', 'Number'],
    'box': ['ID', 'Ammo', 'Rounds', 'Model', 'Icon'],
    'ammo': ['ID', 'Caliber', 'Number 1 (bullet mass, g?)', 'Number 2 (muzzle velocity, m/s?)']
            + ['Number %d' % i for i in range(3, 13)] + ['Silenced sound', 'Case model', 'Bullet model', 'Number 13'],
    'grenade': ['ID', 'Type', 'Explosion sound', 'Ready sound'] + ['Number %d' % i for i in range(1, 12)],
    'gear': ['ID', 'Class', 'Subclass', 'Model', 'Icon'],
    'key': ['ID', 'Subclass', 'Icon', 'Model'],
    'armour': ['ID'],
}
SKILLS = 'HP EN EYE HRN LRK TMP STR STM DXT AGT REA INT EXP SHT SNP GFT HWP THR HtH CAM SAP MED STH LED CHA TRD'.split()


def md5(data):
    return hashlib.md5(data).hexdigest()


class Project:
    """The game plus the edits made here."""

    def __init__(self, game, folder):
        self.game, self.folder = game, folder
        self.files = os.path.join(folder, 'files')
        self.index_path = os.path.join(folder, 'edits.json')
        self.edits = vfs.read_json(self.index_path, {})      # {path: md5 of the game file it was made from}
        self._docs = {}

    def _copy(self, path):
        return os.path.join(self.files, *vfs.norm(path).split('/'))

    def exists(self, path):
        return vfs.norm(path) in self.edits or self.game.has(path)

    def read(self, path):
        if vfs.norm(path) in self.edits:
            with open(self._copy(path), 'rb') as f:
                return f.read()
        return self.game.read(path)

    def doc(self, path):
        key = vfs.norm(path)
        if key not in self._docs:
            self._docs[key] = textdoc.Doc(self.read(key) if self.exists(key) else b'')
        return self._docs[key]

    def save(self, path, data):
        """Keep data as the new content of a game file; drop the edit if it equals the game's again."""
        key = vfs.norm(path)
        self._docs.pop(key, None)
        original = self.game.read(key) if self.game.has(key) else None
        if data == original:
            return self.revert(key)
        target = self._copy(key)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, 'wb') as f:
            f.write(data)
        self.edits.setdefault(key, md5(original) if original is not None else '')
        self._write_index()

    def revert(self, path):
        key = vfs.norm(path)
        self._docs.pop(key, None)
        if key in self.edits:
            del self.edits[key]
            if os.path.isfile(self._copy(key)):
                os.remove(self._copy(key))
            self._write_index()

    def stale(self):
        """Edited files whose game original has changed since (a patch or a mod update)."""
        return [k for k, was in self.edits.items() if was and (not self.game.has(k) or md5(self.game.read(k)) != was)]

    def _write_index(self):
        os.makedirs(self.folder, exist_ok=True)
        with open(self.index_path, 'w', encoding='utf-8') as f:
            json.dump(self.edits, f, indent=1)


class Catalog:
    def __init__(self, project):
        self.p = project
        self.reload()

    # ---------------------------------------------------------------- reading
    def reload(self):
        self._records, self._names, self._usage, self._people = {}, None, None, None
        self.p._docs.clear()

    def records(self, cat):
        """{lower name: Record}. A later duplicate wins, as the games read top to bottom."""
        _, path, starts = CATEGORIES[cat]
        doc = self.p.doc(path) if self.p.exists(path) else None
        # positions are only good for the exact text they came from; magazines and boxes share a file
        if cat not in self._records or self._records[cat][0] is not doc:
            out = {}
            if doc:
                recs = textdoc.split(doc, starts)
                if cat in ('gear', 'key', 'armour', 'grenade'):
                    recs = [r for r in recs if _looks_like(cat, r)]
                for r in recs:
                    out[r.name.lower()] = r
            self._records[cat] = (doc, out)
        return self._records[cat][1]

    def record(self, cat, name):
        r = self.records(cat).get(name.lower())
        if not r:
            raise ValueError('There is no %s called %s' % (cat, name))
        return r

    def names(self):
        """{lower id: (display name, description)} from ITEMINFO."""
        if self._names is None:
            self._names = {}
            if self.p.exists(ITEMS + 'iteminfo'):
                for name, start, end, body in info_blocks(self.p.doc(ITEMS + 'iteminfo').text):
                    m = re.search(r'e?alName\s*"?([^"\r\n]*)"?', body)
                    rest = body[m.end():] if m else body
                    self._names[name.lower()] = (m.group(1).strip() if m else '', rest.strip())
        return self._names

    def display(self, ident):
        return self.names().get(ident.lower(), ('', ''))[0] or ident

    def fields(self, cat, rec):
        """[(label, token index)] for every value in a record, in file order."""
        keys, positional = KEYS[cat], POSITIONAL[cat]
        out, key, n, lead = [], None, 0, 0
        toks = rec.tokens
        begin = 1 if not toks[0].quoted else 0              # skip the opening ITEM / CLIP / BOX word
        i = begin
        while i < len(toks):
            t = toks[i]
            low = t.value.lower()
            is_key = not t.quoted and not is_number(t.value) and (
                low in keys or (cat in ('addon', 'mine', 'gear') and t.first and i > begin))
            if cat == 'gear' and i < begin + 3:
                is_key = False
            if is_key and not (cat == 'clip' and low == 'clip' and lead <= 6):
                key, n = keys.get(low, t.value), 0
                if key == 'ATT' and i + 1 < len(toks):
                    key = 'ATT ' + toks[i + 1].value
                    i += 1
            elif key is None:
                label = positional[lead] if lead < len(positional) else 'Value %d' % (lead + 1)
                out.append((label, i))
                lead += 1
            else:
                n += 1
                out.append((key if n == 1 else '%s #%d' % (key, n), i))
            i += 1
        return out

    def value(self, cat, rec, key):
        for label, i in self.fields(cat, rec):
            if label.lower() == key.lower():
                return rec.tokens[i].value
        return ''

    def slots(self, rec):
        """{slot: [plugs]} from a weapon's ATT lines."""
        out, toks = {}, rec.tokens
        for i, t in enumerate(toks):
            if not t.quoted and t.value == 'ATT' and i + 1 < len(toks):
                slot, plugs = toks[i + 1].value, []
                for u in toks[i + 2:]:
                    if u.quoted:
                        plugs.append(u.value)
                    elif not is_number(u.value):
                        break
                out[slot] = [p for p in plugs if p]
        return out

    def addon_plugs(self, rec):
        """[(slot, plug)] an attachment mounts on."""
        low = {s.lower(): s for s in SLOTS}
        toks = rec.tokens
        return [(low[t.value.lower()], toks[i + 1].value) for i, t in enumerate(toks[:-1])
                if not t.quoted and t.value.lower() in low and toks[i + 1].quoted]

    def related(self, cat, name):
        """[(heading, category, [ids])] - what works with what."""
        rec = self.record(cat, name)
        out = []
        if cat == 'weapon':
            slots = self.slots(rec)
            caliber = self.value(cat, rec, 'Caliber').lower()
            by_slot = {}
            for r in self.records('addon').values():
                for slot, plug in self.addon_plugs(r):
                    if plug.lower() in (p.lower() for p in slots.get(slot, [])):
                        by_slot.setdefault(slot, []).append(r.name)
            mags = {p.lower() for p in slots.get('Magazine', [])}
            out.append(('Magazines', 'clip', [r.name for r in self.records('clip').values()
                                              if self.value('clip', r, 'Plug').lower() in mags]))
            out.append(('Ammunition', 'ammo', [r.name for r in self.records('ammo').values()
                                               if self.value('ammo', r, 'Caliber').lower() == caliber]))
            out += [(slot, 'addon', sorted(set(ids))) for slot, ids in by_slot.items()]
        elif cat == 'addon':
            mine = [(s, p.lower()) for s, p in self.addon_plugs(rec)]
            out.append(('Fits these weapons', 'weapon', [
                w.name for w in self.records('weapon').values()
                if any(p in (x.lower() for x in self.slots(w).get(s, [])) for s, p in mine)]))
        elif cat == 'clip':
            plug = self.value(cat, rec, 'Plug').lower()
            caliber = self.value(cat, rec, 'Caliber').lower()
            out.append(('Fits these weapons', 'weapon', [
                w.name for w in self.records('weapon').values()
                if plug in (x.lower() for x in self.slots(w).get('Magazine', []))]))
            out.append(('Holds', 'ammo', [r.name for r in self.records('ammo').values()
                                          if self.value('ammo', r, 'Caliber').lower() == caliber]))
        elif cat == 'ammo':
            caliber = self.value(cat, rec, 'Caliber').lower()
            out.append(('Fired by', 'weapon', [w.name for w in self.records('weapon').values()
                                               if self.value('weapon', w, 'Caliber').lower() == caliber]))
            out.append(('Ammo boxes', 'box', [r.name for r in self.records('box').values()
                                              if self.value('box', r, 'Ammo').lower() == name.lower()]))
        elif cat == 'box':
            ammo = self.value(cat, rec, 'Ammo')
            out.append(('Contains', 'ammo', [ammo] if ammo.lower() in self.records('ammo') else []))
        return [(h, c, ids) for h, c, ids in out if ids]

    # ---------------------------------------------------------------- where things come from
    def usage(self):
        """{lower id: [file paths]} of shops and inventories that mention the id."""
        if self._usage is None:
            self._usage = {}
            paths = [k for k in set(self.p.game.index) | set(self.p.edits)
                     if (k.startswith('shopini/') and k.endswith('.ini'))
                     or (k.startswith('inventoryini/') and k.endswith('.inv'))]
            for path in sorted(paths):
                text = self.p.doc(path).text
                pattern = r'^\s*(?:Item|Name)\s+"([^"\r\n]*)"'
                for ident in set(re.findall(pattern, text, re.M | re.I)):
                    self._usage.setdefault(ident.lower(), []).append(path)
        return self._usage

    def shops(self):
        out = []
        for path in sorted(k for k in set(self.p.game.index) | set(self.p.edits)
                           if k.startswith('shopini/') and k.endswith('.ini')):
            text = self.p.doc(path).text
            name = re.search(r'^\s*Name\s+"([^"]*)"', text, re.M)
            kind = re.search(r'^\s*Type\s+(\d+)', text, re.M)
            out.append({'path': path, 'name': name.group(1) if name else path,
                        'type': int(kind.group(1)) if kind else 1})
        return out

    def side_files(self, ident):
        """Which other item files have a row for this id."""
        out = []
        needle = '"%s"' % ident.lower()
        for name in ('iteminfo', 'itemsrotation', 'flashparam.ini', 'itembones.ini', 'itemlevels.ini'):
            if self.p.exists(ITEMS + name) and needle in self.p.doc(ITEMS + name).text.lower():
                out.append(ITEMS + name)
        if self.p.exists('ini/economy.ini') and needle in self.p.doc('ini/economy.ini').text.lower():
            out.append('ini/economy.ini')
        return out

    # ---------------------------------------------------------------- assets
    def asset_fields(self, cat, rec):
        """(icon descriptor path or None, model path or None)."""
        icon = model = None
        for t in rec.tokens:
            low = t.value.lower()
            if low.endswith(('.e5b', '.e6b')) and not icon:
                icon = 'bmp/items/' + vfs.norm(t.value)
            elif low.endswith('.act') and not model and t.quoted:
                model = 'actors/' + vfs.norm(t.value)
        if cat == 'ammo':
            actor = self.value(cat, rec, 'ACTOR')
            model = 'actors/' + vfs.norm(actor) if actor.lower().endswith('.act') else model
        if model and not model.startswith('actors/items/') and not self.p.exists(model):
            model = 'actors/items/' + model.rsplit('/', 1)[-1]
        return icon, model

    def price(self, ident):
        if not self.p.exists('ini/economy.ini'):
            return None
        m = re.search(r'^\s*Item\s+"%s"\s+([\d.]+)' % re.escape(ident), self.p.doc('ini/economy.ini').text,
                      re.M | re.I)
        return m.group(1) if m else None

    # ---------------------------------------------------------------- editing
    def _check_value(self, doc, tok, new):
        if any(c in new for c in '"\r\n'):
            raise ValueError('A value cannot contain quotes or line breaks.')
        if not doc.can_hold(new):
            raise ValueError("That text has characters the game's files cannot hold.")
        if tok.quoted:
            return '"%s"' % new
        new = new.strip()
        if not new or re.search(r'\s', new) or '//' in new:
            raise ValueError('This value is a single word or number, without spaces.')
        if is_number(tok.value) and not is_number(new):
            raise ValueError('"%s" must stay a number.' % tok.value)
        return new

    def edit(self, cat, name, changes):
        """changes: {token index: new value} within one record."""
        path = CATEGORIES[cat][1]
        rec = self.record(cat, name)
        doc = self.p.doc(path)
        edits = []
        for index, new in changes.items():
            index = int(index)
            tok = rec.tokens[index]
            if tok.value == name and index <= 1:
                raise ValueError('The ID links the item to other files. Use "Copy as new item" to make a renamed one.')
            edits.append((tok.start, tok.end, self._check_value(doc, tok, str(new))))
        doc.splice(edits)
        self.p.save(path, doc.data())

    def set_text(self, ident, display, description):
        """Change (or add) an item's display name and description."""
        path = ITEMS + 'iteminfo'
        doc = self.p.doc(path)
        if '"' in display or '\n' in display:
            raise ValueError('The name cannot contain quotes or line breaks.')
        if re.search(r'^\s*(END\s*$|ITEM\s+")', description, re.M):
            raise ValueError('A description line cannot start with END or ITEM.')
        if not doc.can_hold(display + description):
            raise ValueError("That text has characters the game's files cannot hold.")
        nl = doc.newline
        description = nl.join(description.replace('\r\n', '\n').split('\n'))
        block = 'ITEM "%s"%sRealName "%s"%s%s%sEND' % (ident, nl, display, nl, description, nl)
        hit = [b for b in info_blocks(doc.text) if b[0].lower() == ident.lower()]
        if hit:
            _, start, end, _ = hit[-1]
            doc.splice([(start, end, block)])
        else:
            doc.splice([(len(doc.text), len(doc.text), nl + block + nl)])
        self.p.save(path, doc.data())
        self._names = None

    def set_price(self, ident, price):
        path = 'ini/economy.ini'
        if not is_number(price) or float(price) < 0:
            raise ValueError('The price must be a number.')
        doc = self.p.doc(path)
        m = re.search(r'^[ \t]*Item\s+"%s"[ \t]+([\d.]+)' % re.escape(ident), doc.text, re.M | re.I)
        if m:
            doc.splice([(m.start(1), m.end(1), str(price))])
        else:
            doc.splice([(len(doc.text), len(doc.text), '%sItem\t"%s"\t%s%s' % (doc.newline, ident, price, doc.newline))])
        self.p.save(path, doc.data())

    def clone(self, cat, source, new_id, display):
        """Copy an item and every row about it under a new id. Returns the files changed."""
        new_id = new_id.strip()
        path = CATEGORIES[cat][1]
        rec = self.record(cat, source)
        if not new_id or any(c in new_id for c in '"\r\n'):
            raise ValueError('Give the new item an ID without quotes.')
        taken = [c for c in CATEGORIES if new_id.lower() in self.records(c)]
        if taken or new_id.lower() in self.names():
            raise ValueError('Something is already called "%s".' % new_id)
        doc = self.p.doc(path)
        if not doc.can_hold(new_id + display):
            raise ValueError("That text has characters the game's files cannot hold.")
        source_name = next(t for t in rec.tokens[:2] if t.value == rec.name and t.quoted)
        block = doc.text[rec.start:source_name.start] + '"%s"' % new_id + doc.text[source_name.end:rec.end]
        nl = doc.newline
        # straight after the original, so a file that ends in END or a comment stays well formed
        doc.splice([(rec.end, rec.end, nl + nl + block)])
        self.p.save(path, doc.data())
        changed = [path]

        old_display, description = self.names().get(rec.name.lower(), ('', ''))
        if self.p.exists(ITEMS + 'iteminfo'):
            self.set_text(new_id, display or old_display or new_id, description)
            changed.append(ITEMS + 'iteminfo')
        quoted = '"%s"' % re.escape(rec.name)
        # one-line rows: copy the line with the new name
        for side, lead in ((ITEMS + 'itemsrotation', r''), (ITEMS + 'flashparam.ini', r''),
                           (ITEMS + 'itemlevels.ini', r''), ('ini/economy.ini', r'Item\s+')):
            if not self.p.exists(side):
                continue
            d = self.p.doc(side)
            m = re.search(r'^[ \t]*%s(%s)[^\r\n]*' % (lead, quoted), d.text, re.M | re.I)
            if m:
                line = d.text[m.start():m.start(1)] + '"%s"' % new_id + d.text[m.end(1):m.end()]
                d.splice([(m.end(), m.end(), d.newline + line)])
                self.p.save(side, d.data())
                changed.append(side)
        bones = ITEMS + 'itembones.ini'
        if self.p.exists(bones):
            d = self.p.doc(bones)
            m = re.search(r'^[ \t]*ITEM\s+(%s)\s+BONES[^\r\n]*(?:\r?\n[ \t]*"[^\r\n]*)*' % quoted, d.text,
                          re.M | re.I)
            if m:
                row = d.text[m.start():m.start(1)] + '"%s"' % new_id + d.text[m.end(1):m.end()]
                d.splice([(m.end(), m.end(), d.newline + row)])
                self.p.save(bones, d.data())
                changed.append(bones)
        return changed

    def add_to_shop(self, shop, ident, level='1', price='100'):
        shop = vfs.norm(shop)
        if not shop.startswith('shopini/') or not self.p.exists(shop):
            raise ValueError('No such shop.')
        doc = self.p.doc(shop)
        if any(c in ident for c in '"\r\n') or not doc.can_hold(ident):
            raise ValueError('Bad item ID.')
        kind = re.search(r'^\s*Type\s+(\d+)', doc.text, re.M)
        row = 'Item "%s"' % ident
        if kind and kind.group(1) == '0':
            if not (is_number(level) and is_number(price)):
                raise ValueError('Level and price must be numbers.')
            row += '  Level %s  Price %s' % (level, price)
        ends = list(re.finditer(r'^[ \t]*END\b', doc.text, re.M))
        at = ends[-1].start() if ends else len(doc.text)
        doc.splice([(at, at, row + doc.newline)])
        self.p.save(shop, doc.data())
        self._usage = None

    # ---------------------------------------------------------------- people
    def people(self):
        """{path: summary} for every character file."""
        if self._people is None:
            self._people = {}
            for path in sorted(k for k in set(self.p.game.index) | set(self.p.edits)
                               if k.startswith('actorsini/') and k.endswith('.ini')):
                text = self.p.doc(path).text
                name = re.search(r'^\s*Name\b\s*"([^"]*)"', text, re.M)
                if not name:
                    continue
                actor = re.search(r'^\s*Actor\b\s*"([^"]*)"', text, re.M)
                shown = ''.join(c for c in name.group(1) if c.isprintable())   # some carry a control byte
                self._people[path] = {'path': path, 'name': shown, 'actor': actor.group(1) if actor else ''}
        return self._people

    def person_fields(self, path):
        """[(group, label, token)] of a character file."""
        toks = self.p.doc(path).tokens()
        out, i, group = [], 0, 'About'
        skills = {s.lower(): s for s in SKILLS}
        singles = {k.lower(): k for k in ('Name', 'Default_Hint_Name', 'Room', 'SideType', 'Biography', 'Actor',
                                          'Rank', 'FromFile')}
        while i < len(toks):
            low = toks[i].value.lower()
            if not toks[i].quoted and low in singles and i + 1 < len(toks):
                out.append(('About', singles[low], toks[i + 1]))
                i += 2
                continue
            if not toks[i].quoted and low in skills and i + 1 < len(toks):
                if toks[i + 1].value.upper() == 'RND' and i + 3 < len(toks):
                    out += [('Skills', skills[low] + ' min', toks[i + 2]), ('Skills', skills[low] + ' max', toks[i + 3])]
                    i += 4
                    continue
                if is_number(toks[i + 1].value):
                    out.append(('Skills', skills[low], toks[i + 1]))
                    i += 2
                    continue
            i += 1
        return out

    def inventory_path(self, path):
        for _, label, tok in self.person_fields(path):
            if label == 'FromFile':
                return 'inventoryini/' + vfs.norm(tok.value)
        return None

    def gear_users(self, inv):
        """Names of the characters who carry this inventory file; many soldiers share one."""
        if getattr(self, '_gear_users', None) is None:
            self._gear_users = {}
            for path, who in self.people().items():
                used = self.inventory_path(path)
                if used:
                    self._gear_users.setdefault(used, []).append((path, who['name']))
        return self._gear_users.get(inv, [])

    def gear_list(self, inv):
        """(name token, stage, variant) for every item in an inventory file, in order (nested contents
        included).  A file holds one loadout per game stage, each with one or more variants."""
        toks = self.p.doc(inv).tokens()
        out, stage, variant = [], '', 0
        for i, t in enumerate(toks[:-1]):
            after = toks[i + 1]
            if t.quoted:
                continue
            if t.value == 'Stage':
                stage, variant = after.value, 0
            elif t.value == 'VARIANT' and after.quoted:
                variant += 1
            elif t.value == 'Name' and after.quoted:
                out.append((after, stage, variant))
        return out

    def gear_tokens(self, inv):
        return [tok for tok, _, _ in self.gear_list(inv)]

    def edit_person(self, path, changes, gear=None):
        path = vfs.norm(path)
        if path not in self.people():
            raise ValueError('No such character.')
        doc = self.p.doc(path)
        fields = self.person_fields(path)
        edits = []
        for index, new in changes.items():
            tok = fields[int(index)][2]
            edits.append((tok.start, tok.end, self._check_value(doc, tok, str(new))))
        inv = self.inventory_path(path)
        if edits:
            doc.splice(edits)
            self.p.save(path, doc.data())
            self._people = self._gear_users = None
        if gear and inv and self.p.exists(inv):
            d = self.p.doc(inv)
            toks = self.gear_tokens(inv)
            d.splice([(toks[int(i)].start, toks[int(i)].end, self._check_value(d, toks[int(i)], str(v)))
                      for i, v in gear.items()])
            self.p.save(inv, d.data())
            self._usage = None

    def undo_record(self, cat, name):
        """Put one record back as the game has it, leaving other edits in the same file alone."""
        _, path, starts = CATEGORIES[cat]
        if vfs.norm(path) not in self.p.edits:
            return
        doc = self.p.doc(path)
        rec = self.record(cat, name)
        original = textdoc.Doc(self.p.game.read(path))
        was = {r.name.lower(): r for r in textdoc.split(original, starts)}.get(name.lower())
        new = original.text[was.start:was.end] if was else ''
        doc.splice([(rec.start, rec.end, new)])
        self.p.save(path, doc.data())


def info_blocks(text):
    """(id, start, end, body) of each ITEM ... END block in ITEMINFO."""
    heads = list(re.finditer(r'^[ \t]*ITEM\s+"([^"\r\n]*)"?', text, re.M))
    for n, m in enumerate(heads):
        limit = heads[n + 1].start() if n + 1 < len(heads) else len(text)
        end = re.compile(r'^[ \t]*END\b', re.M).search(text, m.end(), limit)
        yield m.group(1), m.start(), end.end() if end else limit, text[m.end():end.start() if end else limit]


def _looks_like(cat, rec):
    """Weed out quoted strings inside a record that happen to start a line."""
    nxt = rec.tokens[1].value if len(rec.tokens) > 1 else ''
    if cat == 'armour':
        return nxt in ('Body', 'Head', 'Slot')
    if cat == 'grenade':
        return nxt[:1] in ('H', 'R', 'L')
    if cat == 'key':
        return nxt == 'None'
    return nxt not in ('UseString',) and nxt not in KEYS['gear']
