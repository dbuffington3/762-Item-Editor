"""Zip itemkit, with its bundled Python, for people to download: python tools/make_release.py

Expects python/ to hold the official "Windows embeddable package (64-bit)" from python.org, unpacked.
"""
import datetime
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAKE = ('app', 'web', 'docs', 'tests', 'tools', 'python', 'itemkit.bat', 'README.md', 'LICENSE', 'NOTICES.md', 'PUNCHLIST.md')


def files():
    for name in TAKE:
        path = os.path.join(ROOT, name)
        if os.path.isfile(path):
            yield path
        for folder, dirs, names in os.walk(path):
            dirs[:] = [d for d in dirs if d != '__pycache__']
            yield from (os.path.join(folder, n) for n in names if not n.endswith('.pyc'))


def main():
    if not os.path.isfile(os.path.join(ROOT, 'python', 'python.exe')):
        raise SystemExit('python/python.exe is missing; see the note at the top of this file.')
    out = os.path.join(ROOT, 'dist', 'itemkit-%s.zip' % datetime.date.today().isoformat())
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for path in files():
            z.write(path, os.path.join('itemkit', os.path.relpath(path, ROOT)))
    print('%s (%.1f MB)' % (out, os.path.getsize(out) / 1048576))


if __name__ == '__main__':
    main()
