'use strict';
let folk = [];

// ---------------------------------------------------------------- people
async function loadPeople() {
  folk = await api('/api/people');
  const folders = [...new Set(folk.map(p => p.folder))].sort();
  fill($('#filters'), el('select', {'aria-label': 'Folder', onchange: drawPeople},
    el('option', {value: '*'}, 'All folders'), ...folders.map(f => el('option', {value: f}, f || '(main characters)'))));
  drawPeople();
  fill($('#main'), el('h2', {}, 'People'), el('p', {class: 'dim'},
    'Change the stats and gear of existing characters. Hiring, prices and dialogue are compiled quest scripts, not these files, so a brand-new recruitable merc is not possible here.'));
}

function drawPeople() {
  const text = $('#search').value.toLowerCase(), folder = $('#filters select')?.value ?? '*';
  const shown = folk.filter(p => (folder === '*' || p.folder === folder) && (!text || (p.name + ' ' + p.path + ' ' + p.actor).toLowerCase().includes(text)));
  $('#count').textContent = shown.length + ' of ' + folk.length + (shown.length > 300 ? ' (first 300 shown)' : '');
  fill($('#list'), ...shown.slice(0, 300).map(p => el('div', {class: 'row' + (current === p.path ? ' on' : ''), onclick: () => act(() => openPerson(p.path))},
    el('img', {src: '/portrait?' + q({actor: p.actor}), loading: 'lazy', alt: '', style: 'width:30px;height:40px', onerror: e => e.target.style.visibility = 'hidden'}),
    el('div', {}, el('b', {}, p.name), el('small', {}, p.path.split('/').pop())))));
}

// [{stages: [n…], loadouts: [{rows, same: every block of rows identical to it}]}], stages that offer the same merged
function gearStages(gear) {
  const stages = new Map();
  for (const g of gear) {
    if (!stages.has(g.stage)) stages.set(g.stage, new Map());
    const s = stages.get(g.stage);
    if (!s.has(g.variant)) s.set(g.variant, []);
    s.get(g.variant).push(g);
  }
  const groups = new Map();
  for (const [stage, variants] of stages) {
    const loadouts = new Map();
    for (const rows of variants.values()) {
      const key = JSON.stringify(rows.map(g => g.id));
      if (!loadouts.has(key)) loadouts.set(key, []);
      loadouts.get(key).push(rows);
    }
    const key = [...loadouts.keys()].sort().join('\n');
    if (!groups.has(key)) groups.set(key, {stages: [], loadouts: new Map()});
    const group = groups.get(key);
    group.stages.push(+stage);
    for (const [k, blocks] of loadouts) {
      if (!group.loadouts.has(k)) group.loadouts.set(k, {rows: blocks[0], same: []});
      group.loadouts.get(k).same.push(...blocks);
    }
  }
  return [...groups.values()].map(g => ({stages: g.stages.sort((a, b) => a - b), loadouts: [...g.loadouts.values()]}));
}

function stageLabel(stages) {
  const runs = [];
  for (const n of stages) if (runs.length && n === runs.at(-1)[1] + 1) runs.at(-1)[1] = n; else runs.push([n, n]);
  return (stages.length > 1 ? 'Stages ' : 'Stage ') + runs.map(([a, b]) => a === b ? a : a + '–' + b).join(', ');
}

const gearKinds = [['weapon', 'Weapons'], ['clip', 'Magazines'], ['ammo', 'Ammunition'], ['box', 'Ammunition boxes'],
  ['grenade', 'Grenades'], ['mine', 'Mines'], ['armour', 'Armour and clothing'], ['addon', 'Weapon attachments'],
  ['gear', 'Equipment'], ['key', 'Keys'], [undefined, 'Other']];

// what a character carries in one group of stages: every item once, however many loadouts it is in
function gearPanel(stage, touched, gear) {
  const total = stage.loadouts.length, items = new Map();
  for (const loadout of stage.loadouts) {
    const here = new Map();
    loadout.rows.forEach((g, at) => {
      const key = g.id.toLowerCase();
      if (!here.has(key)) here.set(key, {g, at: []});
      here.get(key).at.push(at);
    });
    for (const [key, {g, at}] of here) {
      if (!items.has(key)) items.set(key, {g, entries: [], loadouts: 0, count: at.length});
      const item = items.get(key);
      item.loadouts++;
      for (const rows of loadout.same) for (const n of at) item.entries.push(rows[n].i);
    }
  }
  const kind = g => gearKinds.some(k => k[0] === g.cat) ? g.cat : undefined;
  const sections = gearKinds.map(([cat, title]) => {
    const mine = [...items.values()].filter(x => kind(x.g) === cat).sort((a, b) => a.g.name.localeCompare(b.g.name));
    if (!mine.length) return null;
    const box = el('details', {}, el('summary', {}, title + ' (' + mine.length + ')'));
    const build = () => {                            // only built when looked at: a bandit pool has hundreds of items
      if (box.querySelector('table')) return;
      box.append(el('table', {}, ...mine.map(({g, entries, loadouts, count}) => {
        const i = input(g.id, touched, {style: 'width:320px', list: 'allitems'});
        gear.push([g, i, entries]);
        return el('tr', {},
          el('td', {}, g.cat ? el('button', {onclick: () => act(() => openItem(g.cat, g.id))}, g.name) : el('span', {class: 'dim'}, g.name)),
          el('td', {class: 'nowrap'}, total > 1 ? 'in ' + loadouts + ' of ' + total : count > 1 ? '×' + count : ''),
          el('td', {}, i));
      })));
    };
    box.ontoggle = () => box.open && build();
    if (items.size <= 30) { build(); box.open = true; }          // a big pool starts folded away
    return box;
  });

  let each = null;
  if (total > 1) {
    each = el('details', {}, el('summary', {}, 'See the ' + total + ' loadouts one by one'));
    each.ontoggle = () => {
      if (!each.open || each.querySelector('ol')) return;
      each.append(el('ol', {}, ...stage.loadouts.map(loadout => {
        const n = new Map();
        for (const g of loadout.rows) n.set(g.name, (n.get(g.name) || 0) + 1);
        return el('li', {}, [...n].map(([name, c]) => c > 1 ? name + ' ×' + c : name).join(', '));
      })));
    };
  }
  return el('div', {},
    total > 1 ? el('div', {class: 'dim'}, 'The game hands out one of ' + total + ' different loadouts. Below is everything they can contain, each item once.') : null,
    ...sections, each);
}

function gearSection(p, touched, gear) {
  const head = el('h3', {}, p.inventory ? 'Carries (' + p.inventory + ')' : 'Carries');
  if (!p.gear.length) return el('div', {}, head, el('div', {class: 'dim'}, 'No inventory file.'));
  if (p.gear[0].stage === undefined) return el('div', {}, head, el('div', {class: 'card warn'}, 'The editor was updated while it was open. Close it and start it again to see the gear.'));
  const stages = gearStages(p.gear), panels = stages.map(() => el('div', {hidden: true})), tabs = [];
  const show = s => {
    if (!panels[s].childElementCount) panels[s].append(gearPanel(stages[s], touched, gear));
    panels.forEach((d, i) => d.hidden = i !== s);
    tabs.forEach((b, i) => b.classList.toggle('on', i === s));
  };
  if (stages.length > 1) stages.forEach((g, s) => tabs.push(el('button', {onclick: () => show(s)}, stageLabel(g.stages))));
  show(0);
  const who = p.sharers || [];
  return el('div', {}, head,
    who.length ? el('div', {class: 'card warn'}, 'Shared gear: ' + who.length + ' other character(s) use this same list (' + [...new Set(who)].slice(0, 5).join(', ') + (new Set(who).size > 5 ? '…' : '') + '). A swap changes it for all of them.') : null,
    el('div', {class: 'dim'}, 'To swap an item, type another item ID in its box. Swap like for like: a rifle for a rifle, its magazine for a magazine that fits.'),
    stages.length > 1 ? el('div', {class: 'bar stages'}, ...tabs)
      : el('div', {class: 'bar'}, stages[0].stages[0] ? 'The same gear at every stage of the game.' : ''),
    ...panels);
}

async function openPerson(path, force) {
  if (!force && dirty() && !confirm('Leave without saving what you typed?')) return;
  const from = leaving();
  current = path;
  const p = await api('/api/person?' + q({path}));
  if (current !== path) return;
  drawPeople();
  const save = el('button', {class: 'primary', disabled: true}, 'Save changes');
  const touched = () => save.disabled = !dirty();
  const inputs = [], gear = [];
  const block = group => el('div', {class: 'fields'}, ...p.fields.filter(f => f.group === group).map(f => {
    const i = input(f.value, touched);
    inputs.push([f, i]);
    return el('label', {class: f.value.length > 18 ? 'wide' : ''}, el('span', {}, f.label), i);
  }));
  const about = block('About'), skills = block('Skills');
  const carries = gearSection(p, touched, gear);
  save.onclick = () => act(async () => {
    const changes = {}, items = {};
    for (const [f, i] of inputs) if (i.value !== f.value) changes[f.i] = i.value;
    for (const [g, i, all] of gear) if (i.value !== g.id) for (const n of all) items[n] = i.value;
    await api('/api/person-save', {path, changes, gear: items});
    document.querySelectorAll('.changed').forEach(e => e.classList.remove('changed'));
    toast('Saved here. Games already under way usually keep the old character; start a new game to see it.');
    await refresh(); await openPerson(path, true);
  });
  fill($('#main'), 
    el('div', {class: 'hero'}, el('img', {src: '/portrait?' + q({actor: p.actor}), alt: '', onerror: e => e.target.remove()}),
      el('div', {}, el('h2', {}, p.name), el('div', {class: 'dim'}, path), el('div', {class: 'bar'}, save,
        p.files.some(f => f.edited) ? el('button', {onclick: () => act(async () => { await api('/api/revert-file', {paths: p.files.map(f => f.path)}); await refresh(); await openPerson(path, true); })}, 'Undo my changes') : null))),
    el('h3', {}, 'About'), about, el('h3', {}, 'Skills'), skills,
    carries,
    el('h3', {}, 'Files'), el('table', {}, ...p.files.map(f => el('tr', {}, el('td', {}, f.path), el('td', {}, f.from.join(' → ')), el('td', {}, f.edited ? 'changed by you' : '')))));
  arrived(from, {tab: 'people', id: path, name: p.name});
}

// ---------------------------------------------------------------- maps
async function mapsPage() {
  const sectors = await api('/api/sectors');
  const box = el('div', {});
  const pick = el('select', {'aria-label': 'Place on the world map', onchange: () => act(() => openSector(sectors.find(s => s.path === pick.value), box))},
    el('option', {value: ''}, sectors.length ? 'Choose a location…' : 'No maps found'), ...sectors.sort((a, b) => a.name.localeCompare(b.name)).map(s => el('option', {value: s.path}, s.name + '  (' + s.level + ')')));
  fill($('#main'), el('h2', {}, 'Maps'), el('p', {class: 'dim'},
    'View any level from above, with its named places and the walking points the game uses to find paths. Places can be moved; buildings and terrain cannot be changed yet.'),
    pick, box);
}

async function openSector(s, box) {
  if (!s) return fill(box, );
  fill(box, el('p', {class: 'dim'}, 'Drawing the level. The first time takes up to a minute…'));
  const data = await api('/api/sector?' + q({path: s.path}));
  const m = data.map, moved = {};
  const img = new Image();
  img.src = '/mapview?' + q({path: s.path});
  await img.decode();
  const canvas = el('canvas', {width: m.width, height: m.height, style: 'cursor:crosshair'});
  const ctx = canvas.getContext('2d');
  let chosen = null;
  const showNav = el('input', {type: 'checkbox', onchange: () => draw()});
  const save = el('button', {class: 'primary', disabled: true}, 'Save moved places');
  const to = (x, z) => [(x - m.x0) * m.scale, (m.z1 - z) * m.scale];
  const colour = {ExitPlace: '#fff', SniperPlace: '#f44', CarPlace: '#4ee', Place: '#fa3'};
  function draw() {
    ctx.drawImage(img, 0, 0);
    if (showNav.checked) { ctx.fillStyle = '#ff0'; for (const [x, z] of m.points) { const [a, b] = to(x, z); ctx.fillRect(a - 1, b - 1, 2, 2); } }
    for (const p of data.places) {
      const [a, b] = to(p.x, p.z);
      ctx.fillStyle = colour[p.kind] || '#c6f'; ctx.strokeStyle = p.i === chosen ? '#fff' : '#000'; ctx.lineWidth = p.i === chosen ? 3 : 1;
      ctx.beginPath(); ctx.arc(a, b, p.i === chosen ? 8 : 5, 0, 7); ctx.fill(); ctx.stroke();
      if (p.i === chosen) { ctx.font = '14px system-ui'; ctx.fillStyle = '#fff'; ctx.fillText(p.name || p.kind, a + 11, b + 4); }
    }
  }
  const info = el('div', {class: 'dim'}, 'Click a dot or pick a place, then click the map to move it. Height is kept, so move it on level ground.');
  const list = el('select', {size: 8, style: 'min-width:320px', onchange: () => { chosen = +list.value; draw(); }},
    ...data.places.map(p => el('option', {value: p.i}, p.kind + (p.name ? ' “' + p.name + '”' : '') + '  (' + p.x.toFixed(1) + ', ' + p.z.toFixed(1) + ')')));
  canvas.onclick = e => {
    const r = canvas.getBoundingClientRect(), px = (e.clientX - r.left) * canvas.width / r.width, py = (e.clientY - r.top) * canvas.height / r.height;
    const hit = data.places.find(p => { const [a, b] = to(p.x, p.z); return Math.hypot(a - px, b - py) < 8; });
    if (hit && hit.i !== chosen) { chosen = hit.i; list.value = chosen; return draw(); }
    if (chosen == null) return;
    const p = data.places[chosen];
    p.x = m.x0 + px / m.scale; p.z = m.z1 - py / m.scale;
    moved[chosen] = [p.x, p.y, p.z]; save.disabled = false; draw();
  };
  save.onclick = () => act(async () => { await api('/api/places', {path: s.path, moves: moved}); toast('Saved here. Put your changes into the game to try it.'); await refresh(); await openSector(s, box); });
  fill(box, el('div', {class: 'bar'}, el('label', {}, showNav, ' walking points (' + m.points.length + ')'), save,
    data.edited ? el('button', {onclick: () => act(async () => { await api('/api/revert-file', {path: s.path + '.places'}); await refresh(); await openSector(s, box); })}, 'Undo moves') : null),
    info, canvas, data.places.length ? list : el('p', {class: 'dim'}, 'This location has no places file.'));
  draw();
}

// ---------------------------------------------------------------- changes and install
async function doInstall() {
  if (dirty()) return toast('Save what you typed first.');
  const r = await api('/api/install', {});
  toast(r.result.installed.length ? r.result.installed.length + ' file(s) put into the game.' : 'Your changes were removed from the game.');
  await refresh();
  if (tab === 'changes') await changesPage();
}

async function changesPage() {
  await refresh();
  const o = S.open;
  fill($('#main'), el('h2', {}, 'My changes'),
    el('p', {class: 'dim'}, o.kind === 'hl' ? 'Installed as a mod called "itemkit changes" in Mods\\itemkit, loaded after your other mods. Nothing else is overwritten.'
      : 'Installed as loose files in the game folder. A loose file that was already there is kept in itemkit_backup and put back on removal.'),
    o.kind === 'hl' ? el('p', {class: 'dim'}, 'When you load an older save, Hard Life says its mod list does not match and asks to continue. That is expected: answer Yes.') : null,
    o.stale.length ? el('div', {class: 'card warn'}, 'The game or a mod changed these files since you edited them. Undo them and redo the change: ' + o.stale.join(', ')) : null,
    o.running.length ? el('div', {class: 'card warn'}, 'The game is running. Close it before installing or removing.') : null,
    o.edits.length ? el('table', {}, ...o.edits.map(p => el('tr', {}, el('td', {}, p),
      el('td', {}, o.pending.includes(p) ? 'not in the game yet' : 'in the game'),
      el('td', {}, el('button', {onclick: () => act(async () => { if (!confirm('Throw away your changes to ' + p + '?')) return; await api('/api/revert-file', {path: p}); await changesPage(); })}, 'Undo')))))
      : el('p', {}, 'You have not changed anything.'),
    el('div', {class: 'bar'},
      o.edits.length ? el('button', {class: 'primary', onclick: () => act(doInstall)}, 'Put my changes into the game') : null,
      o.installed.length ? el('button', {onclick: () => act(async () => { const r = await api('/api/uninstall', {}); toast(r.result.removed.length + ' file(s) removed from the game. Your changes are still listed here.'); await changesPage(); })}, 'Remove from the game') : null,
      o.edits.length ? el('button', {onclick: () => act(async () => { if (!confirm('Throw away ALL your changes?')) return; await api('/api/revert-file', {paths: o.edits}); await changesPage(); })}, 'Undo everything') : null));
}

// ---------------------------------------------------------------- choosing the game
async function gameDialog() {
  const state = await act(() => api('/api/state'));
  if (!state) return;
  S = state;
  const path = el('input', {style: 'width:100%', value: S.open?.path || '', placeholder: 'Folder of the game'});
  const mods = el('div', {});
  if (S.open) fill(mods, el('p', {}, S.open.kind === 'hl' ? 'Mods to load:' : 'Archives to load:'),
    ...(S.open.mods.length ? S.open.mods.map(m => el('label', {style: 'display:block'}, el('input', {type: 'checkbox', checked: m.on, value: m.id}), ' ' + m.name)) : [el('span', {class: 'dim'}, 'none')]));
  const dirs = el('div', {class: 'dirs', style: 'display:none'});
  const walk = p => act(async () => {
    const r = await api('/api/dirs?' + q({path: p}));
    dirs.style.display = '';
    if (r.path) path.value = r.path;
    fill(dirs, r.up != null ? el('div', {onclick: () => walk(r.up)}, '⬑ up') : '',
      r.game ? el('div', {class: 'dim'}, 'This is a game folder.') : '',
      ...r.dirs.map(d => el('div', {onclick: () => walk(d.path)}, '📁 ' + d.name)));
  });
  ask('Which game?', el('div', {},
    S.error ? el('div', {class: 'card warn'}, S.error) : null,
    ...S.games.map(g => el('div', {class: 'bar'}, el('button', {onclick: () => { path.value = g.path; fill(mods, ); }}, g.name), el('span', {class: 'dim'}, g.path))),
    path, el('div', {class: 'bar'}, el('button', {onclick: () => walk(path.value)}, 'Browse…')), dirs, mods),
    'Open', async () => {
      const boxes = [...mods.querySelectorAll('input')];
      const chosen = boxes.length && path.value === S.open?.path ? boxes.filter(b => b.checked).map(b => S.open.kind === 'hl' ? +b.value : b.value) : null;
      toast('Reading the game…', 20000);
      await api('/api/open', {path: path.value, mods: chosen});
      current = null;
      trail = []; here = null;
      await refresh();
      toast('Ready.');
      setTimeout(() => show('items'), 0);
    });
}

// ---------------------------------------------------------------- help
function helpPage() {
  fill($('#main'), el('h2', {}, 'Getting started'),
    el('ol', {},
      el('li', {}, 'Press "Game…" and pick your install. The list of mods decides whose files you see and edit.'),
      el('li', {}, 'Find a weapon on the left. Change a number and press "Save changes". Nothing in the game has changed yet.'),
      el('li', {}, 'To try a new gun without touching the original: "Copy as new item", then "Put in a shop".'),
      el('li', {}, '"Put my changes into the game" (close the game first). "My changes" takes them out again.'),
      el('li', {}, 'Hard Life then warns that your save\'s mod list does not match: answer Yes. The game autosaves when you enter a location, so copy your Saves folder first if that matters.'),
      el('li', {}, 'Keep a save from before. Some changes, shop stock and characters especially, only show in a new game.')),
    el('h3', {}, 'New 3D models'),
    el('p', {}, 'Download a model as OBJ, edit it in Blender, and bring it back with "Replace the model". Or use "Make a model from a photo" if you have ComfyUI.'));
}
