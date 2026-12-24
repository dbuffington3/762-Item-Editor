'use strict';
const $ = s => document.querySelector(s);

// like replaceChildren, but a part that is not there is left out instead of printing "null"
function fill(node, ...kids) {
  node.replaceChildren(...kids.flat().filter(k => k != null && k !== false && k !== ''));
}

function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) e[k] = v;
    else if (k === 'class') e.className = v;
    else if (k in e && k !== 'list') e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...kids.flat().filter(k => k != null && k !== false && k !== ''));
  return e;
}

let toastTimer;
function toast(msg, ms) {
  const t = $('#toast');
  t.textContent = msg;
  t.style.display = 'block';
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.style.display = 'none', ms || 5000);
}

async function api(url, body) {
  const r = await fetch(url, body && {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || r.statusText);
  return d;
}

// run an action, show what went wrong
async function act(fn) {
  try { return await fn(); } catch (e) { toast(e.message, 9000); }
}

const q = o => new URLSearchParams(o).toString();

function ask(title, body, ok, fn) {
  const d = $('#dialog');
  const close = () => d.close();
  fill(d, el('h3', {}, title), body, el('div', {class: 'bar'},
    ok ? el('button', {class: 'primary', onclick: () => act(async () => { if (await fn() !== false) close(); })}, ok) : null,
    el('button', {onclick: close}, ok ? 'Cancel' : 'Close')));
  d.showModal();
}

const fileAsText = f => f.text();
function fileAsBase64(f) {
  return new Promise((done, fail) => {
    const r = new FileReader();
    r.onload = () => done(String(r.result).split(',')[1]);
    r.onerror = () => fail(r.error);
    r.readAsDataURL(f);
  });
}
