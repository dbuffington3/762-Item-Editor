"""Put a project's edited files into the game, and take them out again.

Newer game: a mod of our own, Mods/itemkit, loaded after every other mod. Nothing existing is changed
except Mods/global.config, which lists the mods (the first version is kept).
Older games: loose files in the game folder, which the game prefers to its archives. A loose file that was
already there is moved to itemkit_backup/ and put back on removal.
"""
import json
import os
import shutil
import subprocess

import vfs

GAME_EXES = ('hla.exe', 'e6.exe', 'eb.exe', 'hla_combined.exe')
BACKUP = 'itemkit_backup'


def running_game():
    try:
        out = subprocess.run(['tasklist', '/fo', 'csv', '/nh'], capture_output=True, text=True, errors='replace').stdout
    except OSError:
        return []
    names = {line.split('","')[0].strip('"') for line in out.splitlines()}
    return sorted(n for n in names if n.lower() in GAME_EXES)


def refuse_if_running():
    running = running_game()
    if running:
        raise RuntimeError('Close the game first (%s is running). Nothing was changed.' % ', '.join(running))


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(data)


def _json(path, value):
    _write(path, json.dumps(value, indent=1).encode('utf-8'))


def _mod_dir(game):
    return os.path.join(game.root, 'Mods', vfs.OUTPUT_MOD)


def installed(game):
    """{path: entry} of what is in the game now."""
    base = _mod_dir(game) if game.kind == 'hl' else game.root
    return vfs.read_json(os.path.join(base, vfs.MANIFEST), {}).get('files', {})


def status(project):
    now = installed(project.game)
    pending = sorted(k for k in project.edits if k not in now or now[k]['md5'] != vfs.hashlib.md5(project.read(k)).hexdigest())
    return {'installed': sorted(now), 'pending': pending + sorted(k for k in now if k not in project.edits)}


def install(project):
    game = project.game
    refuse_if_running()
    if project.stale():
        raise RuntimeError('The game has changed under some edits (%s). Undo those files and redo the change.'
                           % ', '.join(project.stale()))
    remove(game)                                            # start clean, so undone edits leave the game too
    if not project.edits:
        return {'installed': [], 'into': ''}
    files = {k: project.read(k) for k in project.edits}
    record = {}
    if game.kind == 'hl':
        base = _mod_dir(game)
        if os.path.isdir(base) and not os.path.isfile(os.path.join(base, vfs.MANIFEST)):
            raise RuntimeError('%s exists but itemkit did not make it. Nothing was changed.' % base)
        for k, data in files.items():
            record[k] = {'md5': vfs.hashlib.md5(data).hexdigest()}
        _json(os.path.join(base, vfs.MANIFEST), {'files': record})
        for k, data in files.items():
            _write(os.path.join(base, 'Data', *k.split('/')), data)
        _json(os.path.join(base, 'modinfo.config'), {'name': 'itemkit changes', 'start_after': game.enabled,
                                                     'steam_id': vfs.OUTPUT_ID, 'require_new_game': False})
        _json(os.path.join(base, 'packinfo.config'), {'order': 100})
        config = os.path.join(game.root, 'Mods', 'global.config')
        listed = vfs.read_json(config, [])
        if os.path.isfile(config) and not os.path.isfile(config + '.before_itemkit'):
            shutil.copyfile(config, config + '.before_itemkit')
        _json(config, [i for i in listed if i != vfs.OUTPUT_ID] + [vfs.OUTPUT_ID])
        return {'installed': sorted(record), 'into': base}
    targets = {}
    for k, data in files.items():
        target = vfs.real_path(game.root, k)
        entry = {'md5': vfs.hashlib.md5(data).hexdigest()}
        if os.path.isfile(target):
            entry['backup'] = BACKUP + '/' + k
            keep = os.path.join(game.root, BACKUP, *k.split('/'))
            if not os.path.isfile(keep):
                os.makedirs(os.path.dirname(keep), exist_ok=True)
                shutil.copy2(target, keep)
        record[k] = entry
        targets[k] = target
    _json(os.path.join(game.root, vfs.MANIFEST), {'files': record})     # first, so a partial copy is known
    for k, target in targets.items():
        _write(target, files[k])
    return {'installed': sorted(record), 'into': game.root}


def remove(game):
    """Take out what install() added. A file changed by someone else since is left and reported."""
    refuse_if_running()
    record = installed(game)
    removed, kept = [], []
    if game.kind == 'hl':
        base = _mod_dir(game)
        config = os.path.join(game.root, 'Mods', 'global.config')
        listed = vfs.read_json(config, None)
        if listed is not None and vfs.OUTPUT_ID in listed:
            _json(config, [i for i in listed if i != vfs.OUTPUT_ID])
        for k, entry in record.items():
            path = os.path.join(base, 'Data', *k.split('/'))
            if os.path.isfile(path):
                if vfs.file_md5(path) != entry['md5']:
                    kept.append(k)
                    continue
                os.remove(path)
                removed.append(k)
        if os.path.isfile(os.path.join(base, vfs.MANIFEST)):
            if not kept:
                shutil.rmtree(base)
        return {'removed': removed, 'left_alone_because_changed': kept}
    for k, entry in record.items():
        path = vfs.real_path(game.root, k)
        if os.path.isfile(path) and vfs.file_md5(path) != entry['md5']:
            kept.append(k)
            continue
        keep = os.path.join(game.root, entry['backup']) if entry.get('backup') else None
        if keep and os.path.isfile(keep):
            shutil.move(keep, path)
        elif os.path.isfile(path):
            os.remove(path)
        removed.append(k)
    manifest = os.path.join(game.root, vfs.MANIFEST)
    if kept:
        _json(manifest, {'files': {k: record[k] for k in kept}})
    elif os.path.isfile(manifest):
        os.remove(manifest)
        backup = os.path.join(game.root, BACKUP)
        if os.path.isdir(backup) and not any(files for _, _, files in os.walk(backup)):
            shutil.rmtree(backup)
    return {'removed': removed, 'left_alone_because_changed': kept}
