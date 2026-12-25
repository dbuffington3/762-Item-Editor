'use strict';
let S = null;                 // server state
let tab = 'items', cat = 'weapon', rows = [], current = null, picked = [];

async function start() {
  $('#gamebtn').onclick = () => gameDialog();
  $('#cat').onchange = () => { cat = $('#cat').value; current = null; act(loadList); };
  $('#search').oninput = () => drawList();
  $('#install').onclick = () => act(doInstall);
  for (const b of document.querySelectorAll('#tabs button')) b.onclick = () => show(b.dataset.tab);
  window.onbeforeunload = () => dirty() ? true : undefined;
  await act(refresh);
  if (!S.open) return gameDialog();
  await show('items');
  await act(followLink);
}

// a bookmarkable address: #item/weapon/<id>, #person/<file>, #map/<file>, #photo/weapon/<id>, #changes, #game
async function followLink() {
  const [what, ...rest] = decodeURIComponent(location.hash.slice(1)).split('/');
  if (what === 'item') await openItem(rest[0], rest.slice(1).join('/'), true);
  if (what === 'photo') { await openItem(rest[0], rest.slice(1).join('/'), true); $('#main button.photo')?.click(); }
  if (what === 'person') { await show('people'); await openPerson(rest.join('/'), true); }
  if (what === 'map') {
    await show('maps');
    const pick = $('#main select');
    pick.value = rest.join('/');
    pick.onchange();
  }
  if (what === 'changes') await show('changes');
  if (what === 'game') await gameDialog();
}

async function refresh() {
  S = await api('/api/state');
  const o = S.open;
  $('#gamename').textContent = o ? o.path.split('\\').pop() + (o.mods.filter(m => m.on).length ? ' · ' + o.mods.filter(m => m.on).map(m => String(m.name).replace(/\.azp$/, '')).join(', ') : '') : '';
  $('#install').disabled = !o || !o.pending.length;
  $('#pending').textContent = !o ? '' : o.pending.length ? o.pending.length + ' file(s) not in the game yet'
    : o.installed.length ? 'your changes are in the game' : '';
  if (o) {
    if (!o.categories.some(c => c.key === cat)) cat = o.categories[0]?.key;
    fill($('#cat'), ...o.categories.map(c => el('option', {value: c.key, selected: c.key === cat}, c.label + ' (' + c.count + ')')));
  }
}

const dirty = () => !!document.querySelector('main input.changed, main textarea.changed');

// ---------------------------------------------------------------- going back
let trail = [], here = null;          // pages left behind, and the one on screen

const leaving = () => here && {...here, top: $('#main').scrollTop};

function arrived(from, now) {
  if (from && (from.tab !== now.tab || from.id !== now.id)) trail = [...trail, from].slice(-50);
  here = now;
  const last = trail.at(-1);
  if (last) $('#main').prepend(el('div', {class: 'back'}, el('button', {onclick: () => act(goBack)}, '← Back to ' + last.name)));
}

async function goBack() {
  if (dirty() && !confirm('Leave without saving what you typed?')) return;
  document.querySelectorAll('.changed').forEach(e => e.classList.remove('changed'));
  const to = trail.pop();
  if (!to) return;
  here = null;                          // going back is not a new step
  if (to.tab === 'people') {
    if (tab !== 'people') await show('people');
    await openPerson(to.id, true);
  } else await openItem(to.cat, to.id, true);
  $('#main').scrollTop = to.top;
}

async function show(name) {
  if (dirty() && !confirm('Leave without saving what you typed?')) return;
  tab = name; current = null;
  for (const b of document.querySelectorAll('#tabs button')) b.classList.toggle('on', b.dataset.tab === name);
  const side = name === 'items' || name === 'people';
  $('aside').style.display = side ? '' : 'none';
  $('#cat').style.display = name === 'items' ? '' : 'none';
  fill($('#main'), );
  fill($('#filters'), );
  $('#search').value = '';
  if (!S.open && name !== 'help') return gameDialog();
  await act({items: loadList, people: loadPeople, maps: mapsPage, changes: changesPage, help: helpPage}[name]);
}

async function loadList() {
  rows = await api('/api/list?' + q({cat}));
  const groups = [...new Set(rows.map(r => r.info).filter(Boolean))].sort();
  fill($('#filters'), groups.length > 1 ? el('select', {'aria-label': 'Filter', onchange: drawList},
    el('option', {value: ''}, 'All kinds'), ...groups.map(g => el('option', {value: g}, g))) : '');
  drawList();
  if (!current) fill($('#main'), el('h2', {}, 'Pick something on the left'),
    el('p', {class: 'dim'}, 'Nothing changes in the game until you press "Put my changes into the game".'));
}

function drawList() {
  if (tab === 'people') return drawPeople();
  const text = $('#search').value.toLowerCase(), group = $('#filters select')?.value;
  const shown = rows.filter(r => (!group || r.info === group) && (!text || (r.name + ' ' + r.id + ' ' + r.info).toLowerCase().includes(text)));
  $('#count').textContent = shown.length + ' of ' + rows.length + (shown.length > 300 ? ' (first 300 shown, search to narrow)' : '');
  fill($('#list'), ...shown.slice(0, 300).map(r => el('div', {class: 'row' + (current === r.id ? ' on' : ''), onclick: () => act(() => openItem(cat, r.id))},
    el('img', {src: '/icon?' + q({cat, id: r.id}), loading: 'lazy', alt: '', onerror: e => e.target.style.visibility = 'hidden'}),
    el('div', {}, el('b', {}, r.name), el('small', {}, r.info)))));
}

async function openItem(kind, id, force) {
  if (!force && dirty() && !confirm('Leave without saving what you typed?')) return;
  const from = leaving();
  if (tab !== 'items' || kind !== cat) {
    tab = 'items'; cat = kind;
    for (const b of document.querySelectorAll('#tabs button')) b.classList.toggle('on', b.dataset.tab === 'items');
    $('aside').style.display = ''; $('#cat').style.display = ''; $('#cat').value = kind; $('#search').value = '';
    await loadList();
  }
  current = id;
  const top = force ? $('#main').scrollTop : 0;
  const it = await api('/api/item?' + q({cat: kind, id}));
  if (current !== id) return;
  drawList();
  renderItem(it);
  arrived(from, {tab: 'items', cat: kind, id, name: it.name});
  $('#main').scrollTop = top;
}

function input(value, onchange, attrs) {
  const i = el('input', {value, ...attrs});
  i.oninput = () => { i.classList.toggle('changed', i.value !== value); onchange?.(); };
  return i;
}

async function after(msg, it) {
  toast(msg);
  await refresh();
  if (it) { rows = await api('/api/list?' + q({cat})); await openItem(it.cat, it.id, true); }
}

function renderItem(it) {
  const edits = {};
  const save = el('button', {class: 'primary', disabled: true}, 'Save changes');
  const touched = () => save.disabled = !dirty();
  const title = input(it.name, touched, {style: 'font-size:18px;width:min(560px,100%)'});
  const desc = el('textarea', {value: it.description});
  desc.oninput = () => { desc.classList.toggle('changed', desc.value !== it.description); touched(); };
  const price = it.price != null || S.open.kind ? input(it.price ?? '', touched, {style: 'width:110px', inputMode: 'decimal'}) : null;
  const fields = it.fields.map(f => {
    const i = input(f.value, touched, {disabled: f.locked, title: f.locked ? 'The ID links this item to other files' : ''});
    edits[f.i] = [f, i];
    return el('label', {class: f.value.length > 18 ? 'wide' : ''}, el('span', {}, f.label), i);
  });
  save.onclick = () => act(async () => {
    const changes = {};
    for (const [index, [f, i]] of Object.entries(edits)) if (i.value !== f.value) changes[index] = i.value;
    if (Object.keys(changes).length) await api('/api/edit', {cat: it.cat, id: it.id, changes});
    if (title.value !== it.name || desc.value !== it.description) await api('/api/text', {id: it.id, name: title.value, description: desc.value});
    if (price && price.value !== String(it.price ?? '') && price.value !== '') await api('/api/price', {id: it.id, price: price.value});
    document.querySelectorAll('.changed').forEach(e => e.classList.remove('changed'));
    await after('Saved here. Use "Put my changes into the game" when you are ready.', it);
  });

  const pictures = el('div', {class: 'hero'},
    it.has_icon ? el('div', {class: 'pic'}, el('img', {src: '/icon?' + q({cat: it.cat, id: it.id}) + '&t=' + Date.now(), alt: 'icon', onload: e => e.target.style.width = e.target.naturalWidth * 3 + 'px'}), el('div', {class: 'dim'}, 'inventory icon')) : null,
    it.model ? el('div', {id: 'model'}, el('div', {class: 'dim'}, 'Loading the model…')) : null);

  fill($('#main'), 
    el('div', {}, title, el('div', {class: 'dim'}, 'ID: ' + it.id)),
    el('div', {class: 'bar'}, save,
      el('button', {onclick: () => cloneDialog(it)}, 'Copy as new item…'),
      el('button', {onclick: () => shopDialog(it)}, 'Put in a shop…'),
      el('button', {onclick: () => compareDialog(it)}, picked.length && picked[0].cat === it.cat && picked[0].id !== it.id ? 'Compare with ' + picked[0].name : 'Mark to compare'),
      it.files.some(f => f.edited) ? el('button', {onclick: () => act(async () => { await api('/api/undo', {cat: it.cat, id: it.id}); await after('This item is back to the game\'s values. (Name, price and copies are undone under "My changes".)', it); })}, 'Undo my stat changes') : null),
    pictures,
    it.model ? el('div', {class: 'bar'},
      el('a', {href: '/export?' + q({cat: it.cat, id: it.id}), download: ''}, 'Download model (OBJ, for Blender)'),
      el('button', {onclick: () => modelDialog(it)}, 'Replace the model…'),
      el('button', {class: 'photo', onclick: () => pictureDialog(it)}, 'Make a model from a photo…')) : null,
    el('div', {class: 'bar'}, el('button', {onclick: () => iconDialog(it)}, 'Replace the icon…'),
      ...it.sounds.map(s => el('button', {title: s, onclick: () => new Audio('/sound?' + q({name: s})).play().catch(() => toast('That sound file is not there.'))}, '▶ ' + s.split('\\').pop()))),
    el('h3', {}, 'Stats'), el('div', {class: 'fields'}, ...fields,
      price ? el('label', {}, el('span', {}, 'Price (economy)'), price) : null),
    el('h3', {}, 'Description'), desc,
    ...it.related.flatMap(r => [el('h3', {}, r.heading + ' (' + r.items.length + ')'),
      el('div', {class: 'chips'}, ...r.items.map(x => el('button', {onclick: () => act(() => openItem(r.cat, x.id))}, x.name)))]),
    el('h3', {}, 'Sold or found in'),
    it.shops.length ? el('div', {class: 'chips'}, ...it.shops.map(s => el('button', {title: s.path, disabled: true}, s.name + (s.type === 0 ? ' (trader)' : '')))) : el('div', {class: 'dim'}, 'No shop or crate lists it.'),
    it.carried.length ? el('div', {class: 'dim'}, 'Carried by ' + it.carried.length + ' inventory file(s): ' + it.carried.slice(0, 6).map(p => p.split('/').pop().replace('.inv', '')).join(', ') + (it.carried.length > 6 ? '…' : '')) : null,
    el('h3', {}, 'Files behind this item'),
    el('table', {}, el('tr', {}, el('th', {}, 'File'), el('th', {}, 'Comes from (last one wins)'), el('th', {}, '')),
      ...it.files.map(f => el('tr', {}, el('td', {}, f.path), el('td', {}, f.from.join(' → ') || 'new'), el('td', {}, f.edited ? 'changed by you' : '')))),
    el('h3', {}, 'Raw record'), el('pre', {}, it.raw));

  if (it.model) api('/api/model?' + q({cat: it.cat, id: it.id}))
    .then(m => { if (current === it.id) $('#model')?.replaceChildren(modelViewer(m)); })
    .catch(e => $('#model')?.replaceChildren(el('div', {class: 'card'}, 'The model could not be shown: ' + e.message)));
}

function cloneDialog(it) {
  const id = input(it.id + ' custom', null, {style: 'width:100%'});
  const name = input(it.name + ' (custom)', null, {style: 'width:100%'});
  ask('Copy as a new item', el('div', {}, el('p', {}, 'Internal ID (must be unique; other files refer to it):'), id,
    el('p', {}, 'Name shown in the game:'), name,
    el('p', {class: 'dim'}, 'The copy starts with the same stats, model, icon and attachments. It is not sold anywhere until you put it in a shop.')),
    'Create', async () => {
      await api('/api/clone', {cat: it.cat, source: it.id, id: id.value, name: name.value});
      document.querySelectorAll('.changed').forEach(e => e.classList.remove('changed'));
      await after('Created. Now put it in a shop so you can buy it.', {cat: it.cat, id: id.value.trim()});
    });
}

async function shopDialog(it) {
  const shops = await act(() => api('/api/shops'));
  if (!shops) return;
  const kind = {0: 'trader', 1: 'crate or container', 2: 'free box'};
  const sel = el('select', {style: 'width:100%', size: 12}, ...shops.sort((a, b) => a.type - b.type || a.name.localeCompare(b.name))
    .map(s => el('option', {value: s.path}, s.name + ' — ' + (kind[s.type] || '') + ' — ' + s.path.split('/').pop())));
  sel.selectedIndex = 0;
  const level = input('1', null, {style: 'width:80px'}), price = input(it.price ?? '100', null, {style: 'width:100px'});
  ask('Put "' + it.name + '" in a shop', el('div', {}, sel, el('div', {class: 'bar'}, 'Traders only: level', level, 'price', price)),
    'Add', async () => {
      await api('/api/shop-add', {shop: sel.value, id: it.id, level: level.value, price: price.value});
      await after('Added. A save you already have may keep that shop\'s old stock.', it);
    });
}

async function compareDialog(it) {
  if (!picked.length || picked[0].cat !== it.cat || picked[0].id === it.id) {
    picked = [{cat: it.cat, id: it.id, name: it.name}];
    return toast('Marked. Open another item of the same kind and press "Compare with…".');
  }
  const data = await act(() => api('/api/compare?' + q({cat: it.cat, ids: picked[0].id + '\n' + it.id})));
  if (!data) return;
  const labels = [...new Set(data.flatMap(d => Object.keys(d.fields)))];
  ask('Compare', el('table', {}, el('tr', {}, el('th', {}), ...data.map(d => el('th', {}, d.name))),
    ...['price', ...labels].map(l => {
      const v = data.map(d => l === 'price' ? d.price ?? '' : d.fields[l] ?? '');
      return el('tr', {}, el('td', {}, l), ...v.map(x => el('td', {class: v[0] !== v[1] ? 'diff' : ''}, x)));
    })));
  picked = [];
}

function iconDialog(it) {
  const file = el('input', {type: 'file', accept: 'image/png'});
  ask('Replace the icon', el('div', {}, el('p', {}, 'A PNG with a transparent background, at most 256 pixels each way. The game\'s own icons are about 58×29 for rifles, 29×29 for small items.'), file),
    'Use it', async () => {
      if (!file.files[0]) { toast('Choose a PNG first.'); return false; }
      await api('/api/import-icon', {cat: it.cat, id: it.id, png: await fileAsBase64(file.files[0])});
      await after('New icon saved.', it);
    });
}

function modelDialog(it, objText, texture, start) {
  const obj = el('input', {type: 'file', accept: '.obj'}), tex = el('input', {type: 'file', accept: 'image/png'});
  const num = v => input(v, null, {style: 'width:70px'});
  const turn = [num('0'), num(String(start?.turn ?? 0)), num('0')], scale = num('1'), move = [num('0'), num('0'), num('0')];
  const fit = el('input', {type: 'checkbox', checked: true});
  const out = el('div', {});
  const body = async preview => {
    const text = objText ?? (obj.files[0] && await fileAsText(obj.files[0]));
    if (!text) throw new Error('Choose an OBJ file first.');
    const png = texture ?? (tex.files[0] ? await fileAsBase64(tex.files[0]) : null);
    return {cat: it.cat, id: it.id, obj: text, texture: png, turn: turn.map(i => +i.value), scale: +scale.value,
      offset: move.map(i => +i.value), fit: fit.checked, preview};
  };
  const preview = () => act(async () => {
    const b = await body(true);
    const r = await api('/api/import-model', b);
    if (b.texture) for (const p of r.parts) p.texture = 'data:image/png;base64,' + b.texture;
    fill(out, el('div', {class: 'dim'}, r.triangles + ' triangles · size ' + r.size.join(' × ') + ' (old model ' + r.old_size.join(' × ') + ')'), modelViewer(r, 520, 280));
  });
  ask('Replace the model of "' + it.name + '"', el('div', {},
    objText ? el('p', {}, 'Model from your photo, ready to line up.') : el('div', {}, el('p', {}, 'Model (.obj, Y up; Blender\'s default export) '), obj, el('p', {}, 'Texture (.png, optional) '), tex),
    el('div', {class: 'bar'}, el('label', {}, fit, ' size it like the old model'), 'then scale', scale),
    el('div', {class: 'bar'}, 'turn° X', turn[0], 'Y', turn[1], 'Z', turn[2]),
    el('div', {class: 'bar'}, 'move X', move[0], 'Y', move[1], 'Z', move[2]),
    el('div', {class: 'bar'}, el('button', {onclick: preview}, 'Preview'), el('span', {class: 'dim'}, 'The barrel should point the same way as the old one. Try turn Y 90, -90 or 180.')),
    out), 'Use this model', async () => {
      await api('/api/import-model', await body(false));
      await after('New model saved. Attach points were copied from the old model; check them in game.', it);
    });
  if (objText) preview();
}

// ---------------------------------------------------------------- photo to model
let comfyUrl = localStorage.getItem('comfyUrl') || '';
const PHOTO_RULES = ['Exact side view, camera level with the middle of the gun', 'Muzzle pointing RIGHT', 'Whole gun in frame, nothing cropped',
  'Stand 2–3 m back and zoom in', 'Plain background that contrasts with the gun', 'Soft even light, no flash or hard shadows', 'No hands, slings or anything stuck in the muzzle; at least 1024 pixels wide'];

// any picture the browser can read -> PNG no larger than max, as base64
async function asPng(src, max) {
  const img = new Image();
  img.src = src;
  await img.decode();
  const s = Math.min(1, max / Math.max(img.width, img.height));
  const c = el('canvas', {width: Math.round(img.width * s), height: Math.round(img.height * s)});
  c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
  return c.toDataURL('image/png').split(',')[1];
}

async function pictureDialog(it) {
  const state = el('div', {class: 'card'}, 'Looking for ComfyUI…');
  const url = el('input', {value: comfyUrl, placeholder: 'http://127.0.0.1:8188', style: 'width:220px'});
  const photo = el('input', {type: 'file', accept: 'image/png,image/jpeg'});
  const faces = el('input', {value: '5000', style: 'width:80px'});
  const made = el('input', {type: 'file', accept: '.glb'});
  const out = el('div', {class: 'dim'});
  let found = null, busy = false;
  const check = () => act(async () => {
    found = await api('/api/comfy?' + q({url: url.value}));
    comfyUrl = url.value = found.url; localStorage.setItem('comfyUrl', comfyUrl);
    state.className = 'card' + (found.ready ? '' : ' warn');
    fill(state, found.ready ? 'ComfyUI is ready (' + found.device + ', ' + found.memory_gb + ' GB).'
      : found.missing ? el('div', {}, 'ComfyUI is running but is missing: ' + found.missing.join(', '), el('div', {}, 'In ComfyUI open Templates, search "Pixal3D", open "Image to Model" and let it download the models.'))
      : el('div', {}, 'ComfyUI is not running. One-time setup:', el('ol', {},
        el('li', {}, 'Install ComfyUI Desktop from comfy.org (needs an NVIDIA graphics card, about 12 GB or more).'),
        el('li', {}, 'In it, open Templates, search "Pixal3D", open "Image to Model", and let it download the models (about 15 GB).'),
        el('li', {}, 'Leave ComfyUI open and press "Check again". You never need to touch its boxes and wires.'))));
  });
  const hand = (r) => act(async () => {
    const texture = r.texture ? await asPng('data:' + r.mime + ';base64,' + r.texture, 1024) : null;
    $('#dialog').close();
    modelDialog(it, r.obj, texture, {turn: -90});
  });
  const generate = () => act(async () => {
    if (busy) return;
    if (!photo.files[0]) return toast('Choose a photo first.');
    if (!found?.ready) return toast('ComfyUI is not ready yet.');
    busy = true;
    try {
      const image = await asPng(URL.createObjectURL(photo.files[0]), 2048);
      const {job} = await api('/api/comfy-start', {url: comfyUrl, image, faces: +faces.value || 5000});
      const started = Date.now();
      for (;;) {
        await new Promise(r => setTimeout(r, 3000));
        if (!$('#dialog').open) return;
        out.textContent = 'ComfyUI is working… ' + Math.round((Date.now() - started) / 1000) + ' s (a few minutes is normal)';
        const {result} = await api('/api/comfy-job?' + q({url: comfyUrl, job}));
        if (result) return hand(result);
      }
    } finally { busy = false; }
  });
  made.onchange = () => act(async () => hand(await api('/api/glb', {glb: await fileAsBase64(made.files[0])})));
  ask('Make a model from a photo — ' + it.name, el('div', {},
    el('p', {}, 'The photo matters most:'), el('ul', {}, ...PHOTO_RULES.map(r => el('li', {}, r))),
    state, el('div', {class: 'bar'}, 'ComfyUI address', url, el('button', {onclick: check}, 'Check again')),
    el('div', {class: 'bar'}, 'Photo', photo, 'triangles', faces, el('button', {class: 'primary', onclick: generate}, 'Generate')), out,
    el('h3', {}, 'No suitable graphics card?'),
    el('p', {}, 'Use any image-to-3D website, download the result as .glb, and load it here:'), made,
    el('p', {class: 'dim'}, 'Check the licence of the service and of its models before sharing what you make. ComfyUI\'s template uses Meta\'s DINOv3, whose licence restricts some uses, weapons among them; read it if you plan to publish. Use your own photos.')), null);
  check();
}
