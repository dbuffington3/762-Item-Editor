"""Lossless reading and editing of the games' data files.

A Doc keeps the decoded text untouched. Tokens remember where they sit, so an edit replaces exactly the
characters of one value and everything else - comments, spacing, line endings, encoding - survives.
"""
import re

import azp

_TOKEN = re.compile(r'(?P<comment>//[^\r\n]*)|(?P<str>"[^"\r\n]*"?)|(?P<word>(?:(?!//)[^\s"])+)')


class Token:
    __slots__ = ('start', 'end', 'raw', 'quoted', 'value', 'first')

    def __init__(self, start, raw, first):
        self.start, self.end, self.raw, self.first = start, start + len(raw), raw, first
        self.quoted = raw.startswith('"')
        self.value = raw[1:-1] if self.quoted and raw.endswith('"') and len(raw) > 1 else raw.lstrip('"')


def decrypt_if_needed(data):
    """(plain bytes, encrypted?). Some .ini files are stored with the archive cipher."""
    if not data:
        return data, False
    sample = data[:200]
    bad = sum(1 for b in sample if b < 9 or 13 < b < 32 or b == 127)
    if bad * 12 < len(sample):
        return data, False
    plain = azp.Cipher().run(data)
    good = sum(1 for b in plain[:200] if not (b < 9 or 13 < b < 32 or b == 127))
    return (plain, True) if good * 10 >= len(plain[:200]) * 9 else (data, False)


def encrypt(data):
    return azp.Cipher().run(data, encrypt=True)


class Doc:
    def __init__(self, data):
        data, self.encrypted = decrypt_if_needed(data)
        self.encoding, self.bom = 'cp1251', b''
        if data.startswith(b'\xef\xbb\xbf'):
            self.encoding, self.bom = 'utf-8', data[:3]
            data = data[3:]
        errors = 'surrogateescape'
        self.text = data.decode(self.encoding, errors)

    def data(self):
        out = self.bom + self.text.encode(self.encoding, 'surrogateescape')
        return encrypt(out) if self.encrypted else out

    def can_hold(self, s):
        try:
            s.encode(self.encoding)
            return True
        except UnicodeEncodeError:
            return False

    def tokens(self, start=0, end=None):
        text = self.text
        end = len(text) if end is None else end
        out, line_end = [], start
        first = True
        for m in _TOKEN.finditer(text, start, end):
            if '\n' in text[line_end:m.start()]:
                first = True
            line_end = m.end()
            if m.lastgroup != 'comment':
                out.append(Token(m.start(), m.group(), first))
                first = False
        return out

    def splice(self, edits):
        """edits: [(start, end, replacement)] that do not overlap."""
        parts, at = [], 0
        for start, end, new in sorted(edits):
            parts += [self.text[at:start], new]
            at = end
        self.text = ''.join(parts) + self.text[at:]

    @property
    def newline(self):
        return '\r\n' if '\r\n' in self.text else '\n'


class Record:
    def __init__(self, name, tokens, start, end):
        self.name, self.tokens, self.start, self.end = name, tokens, start, end


def split(doc, starts):
    """Cut a file into records. starts(tokens, i) -> index of the name token if a record begins at i, else None."""
    toks = doc.tokens()
    heads = []
    for i in range(len(toks)):
        name_at = starts(toks, i)
        if name_at is not None:
            heads.append((i, name_at))
    records = []
    last = len(toks)
    if last and not toks[-1].quoted and toks[-1].value == 'END':
        last -= 1
    for n, (i, name_at) in enumerate(heads):
        j = heads[n + 1][0] if n + 1 < len(heads) else last
        if i >= j:
            continue
        records.append(Record(toks[name_at].value, toks[i:j], toks[i].start, toks[j - 1].end))
    return records


def keyword(*words):
    """Records that open with a keyword followed by the quoted name (ITEM "x", CLIP "x", Addon "x")."""
    low = {w.lower() for w in words}

    def starts(t, i):
        if (not t[i].quoted and t[i].first and t[i].value.lower() in low
                and i + 1 < len(t) and t[i + 1].quoted):
            return i + 1
        return None
    return starts


def named(t, i):
    """Records that open with a quoted name on a new line, followed by a bare word (its class)."""
    if t[i].quoted and t[i].first and i + 1 < len(t) and not t[i + 1].quoted and t[i + 1].value != 'END':
        if re.match(r'[A-Za-z_]', t[i + 1].value):
            return i
    return None


def ammo(t, i):
    """Ammunition: "name" "caliber" followed by numbers."""
    if (t[i].quoted and t[i].first and i + 4 < len(t) and t[i + 1].quoted
            and all(is_number(t[i + k].value) and not t[i + k].quoted for k in (2, 3, 4))):
        return i
    return None


def is_number(s):
    try:
        float(s)
        return True
    except ValueError:
        return False
