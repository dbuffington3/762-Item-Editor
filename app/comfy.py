"""Turn a photo into a model using a ComfyUI running on this computer, so nobody has to touch its node graph.

The workflow in workflows/pixal3d.json is derived from ComfyUI's own "Pixal3D & TRELLIS.2: Image to Model"
template (Comfy-Org/workflow_templates, MIT). No model weights are included or downloaded here.
"""
import base64
import json
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from urllib.parse import urlparse

import glb

WORKFLOW = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'workflows', 'pixal3d.json')
DEFAULTS = ('http://127.0.0.1:8188', 'http://127.0.0.1:8000')
# loader node -> the input naming a model file, so missing downloads can be named before queuing
MODEL_INPUTS = {'UNETLoader': 'unet_name', 'VAELoader': 'vae_name', 'CLIPVisionLoader': 'clip_name',
                'LoadBackgroundRemovalModel': 'bg_removal_name', 'LoadMoGeModel': 'model_name'}
_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _base(url):
    u = urlparse(url or DEFAULTS[0])
    if u.scheme != 'http' or u.hostname not in ('127.0.0.1', 'localhost'):
        raise ValueError('itemkit only talks to ComfyUI on this computer, e.g. %s' % DEFAULTS[0])
    return 'http://%s:%d' % (u.hostname, u.port or 8188)


def _call(url, data=None, headers=None, timeout=20):
    try:
        with _NO_PROXY.open(urllib.request.Request(url, data=data, headers=headers or {}), timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:                  # ComfyUI explains itself in the body
        raise ValueError('ComfyUI said %s: %s' % (e.code, e.read().decode('utf-8', 'replace')[:600]))
    except (urllib.error.URLError, OSError):
        raise ValueError('No ComfyUI is answering at %s. Start ComfyUI and leave it open.' % url.rsplit('/', 1)[0])


def _workflow():
    with open(WORKFLOW, encoding='utf-8') as f:
        return json.load(f)


def status(url=None):
    """Is ComfyUI there, and does it have what the workflow needs?"""
    for candidate in ([_base(url)] if url else DEFAULTS):
        try:
            system = json.loads(_call(candidate + '/system_stats', timeout=4))
        except ValueError:
            continue
        nodes = json.loads(_call(candidate + '/object_info', timeout=60))
        missing = set()
        for node in _workflow().values():
            kind = node['class_type']
            if kind not in nodes:
                missing.add('node ' + kind)
                continue
            key = MODEL_INPUTS.get(kind)
            if key and key in node['inputs']:
                spec = nodes[kind]['input'].get('required', {}).get(key)
                choices = spec[0] if spec and isinstance(spec[0], list) else (spec[1].get('options') if spec and len(spec) > 1 else None)
                if choices is not None and node['inputs'][key] not in choices:
                    missing.add('model file ' + node['inputs'][key])
        device = (system.get('devices') or [{}])[0]
        return {'url': candidate, 'ready': not missing, 'missing': sorted(missing), 'device': device.get('name', ''),
                'memory_gb': round(device.get('vram_total', 0) / 2 ** 30, 1)}
    return {'url': url or DEFAULTS[0], 'ready': False, 'missing': None}


def start(url, image_base64, faces=5000, texture=1024, seed=42):
    """Upload the photo and queue the job. Returns its id."""
    base = _base(url)
    image = base64.b64decode(image_base64)
    ext = '.png' if image[:4] == b'\x89PNG' else '.jpg'
    boundary = uuid.uuid4().hex
    name = 'itemkit_%s%s' % (boundary[:10], ext)
    body = (('--%s\r\nContent-Disposition: form-data; name="image"; filename="%s"\r\n'
             'Content-Type: application/octet-stream\r\n\r\n' % (boundary, name)).encode() + image
            + ('\r\n--%s--\r\n' % boundary).encode())
    up = json.loads(_call(base + '/upload/image', body,
                          {'Content-Type': 'multipart/form-data; boundary=' + boundary}, timeout=60))
    wf = _workflow()
    for node in wf.values():
        kind, inputs = node['class_type'], node['inputs']
        if kind == 'LoadImage':
            inputs['image'] = (up['subfolder'] + '/' if up.get('subfolder') else '') + up['name']
        elif kind == 'DecimateMesh':
            inputs['target_face_count'] = max(300, min(int(faces), 30000))
        elif kind == 'PrimitiveInt':
            inputs['value'] = 512 if int(texture) <= 512 else 1024
        elif kind == 'KSampler':
            inputs['seed'] = int(seed)
    reply = json.loads(_call(base + '/prompt', json.dumps({'prompt': wf, 'client_id': uuid.uuid4().hex}).encode(),
                             {'Content-Type': 'application/json'}, timeout=60))
    if reply.get('node_errors'):
        raise ValueError('ComfyUI refused part of the job (its version may differ from this workflow): %s'
                         % json.dumps(reply['node_errors'])[:600])
    return reply['prompt_id']


def poll(url, job):
    """None while working; {obj, texture, mime, triangles} when done."""
    base = _base(url)
    history = json.loads(_call(base + '/history/' + urllib.parse.quote(job)))
    if job not in history:
        return None
    entry = history[job]
    for node in entry.get('outputs', {}).values():
        for items in node.values():
            for item in items if isinstance(items, list) else []:
                if isinstance(item, dict) and str(item.get('filename', '')).lower().endswith('.glb'):
                    query = urllib.parse.urlencode({k: item.get(k, '') for k in ('filename', 'subfolder', 'type')})
                    obj, tex, mime, triangles = glb.to_obj(_call(base + '/view?' + query, timeout=300))
                    return {'obj': obj, 'texture': base64.b64encode(tex).decode() if tex else None,
                            'mime': mime, 'triangles': triangles}
    # ComfyUI can report success and still have produced nothing
    raise ValueError('ComfyUI finished without making a model. Its own window shows why. %s'
                     % json.dumps(entry.get('status', {}))[:500])
