/* Clutch storefront + staff portal (Presentation layer). Talks to the backend only through api(). */
'use strict';
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const view = $('#view');
const esc = x => String(x ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const vnd = n => new Intl.NumberFormat('en-US').format(n) + ' VND';
const KIND = {SHOE: 'BASKETBALL SHOES', ACCESSORY: 'ACCESSORIES'};
const COLOR_HEX = {'White': '#f4f2ee', 'Black': '#151515', 'Red': '#b3261e', 'Navy': '#1f2b44', 'Brown': '#8a5a2b', 'Pastel': '#f2c6d6',
  'Volt': '#c6f03c', 'Olive': '#5f6b3a', 'White / Orange': '#f08a4b', 'Black / White': '#333'};
const HUES = [['black', '#151515'], ['white', '#f4f2ee'], ['red', '#b3261e'], ['pink', '#f2a7c3'], ['blue', '#2f5fd0'],
  ['navy', '#1f2b44'], ['green', '#3d8b4f'], ['yellow', '#f2d43c'], ['orange', '#f08a4b'], ['purple', '#7a4bc2'],
  ['grey', '#8d8d8d'], ['gray', '#8d8d8d'], ['gold', '#c9a43a'], ['brown', '#8a5a2b'], ['cream', '#efe3c8'], ['aqua', '#4fc7c7']];
const colorHex = c => COLOR_HEX[c] || (HUES.find(([k]) => c.toLowerCase().includes(k)) || [0, null])[1];
const state = {user: null, cart: {lines: [], total: 0, count: 0}, products: null};

async function api(path, {method = 'GET', body} = {}) {
  const r = await fetch('/api' + path, {method, headers: body ? {'Content-Type': 'application/json'} : {}, body: body ? JSON.stringify(body) : undefined, credentials: 'same-origin'});
  let data = {};
  try { data = await r.json(); } catch (_) { /* empty */ }
  if (!r.ok) { const e = new Error(data.error || 'Something went wrong.'); e.code = data.code; e.field = data.field; e.status = r.status; throw e; }
  return data;
}
// photo search: the file goes to the server as a base64 data URL
const readAsDataURL = f => new Promise((ok, fail) => { const r = new FileReader(); r.onload = () => ok(r.result); r.onerror = () => fail(r.error); r.readAsDataURL(f); });
// voice search: record the microphone as 16 kHz mono 16-bit WAV (base64), so the server needs no ffmpeg.
// Returns {stop(), done}; done resolves with the WAV when stopped or after maxSec seconds.
async function recordWav(maxSec = 10) {
  const stream = await navigator.mediaDevices.getUserMedia({audio: true});
  const ctx = new (window.AudioContext || window.webkitAudioContext)();
  const src = ctx.createMediaStreamSource(stream), proc = ctx.createScriptProcessor(4096, 1, 1), parts = [];
  proc.onaudioprocess = e => parts.push(new Float32Array(e.inputBuffer.getChannelData(0)));
  src.connect(proc); proc.connect(ctx.destination);
  let finish; const done = new Promise(r => finish = r); let stopped = false;
  const stop = () => {
    if (stopped) return; stopped = true; clearTimeout(timer);
    proc.disconnect(); src.disconnect(); stream.getTracks().forEach(t => t.stop());
    const rate = ctx.sampleRate; ctx.close();
    const all = new Float32Array(parts.reduce((n, p) => n + p.length, 0)); let o = 0; parts.forEach(p => { all.set(p, o); o += p.length; });
    const step = rate / 16000, n = Math.min(Math.floor(all.length / step), maxSec * 16000), pcm = new Int16Array(n);
    for (let i = 0; i < n; i++) { const s = Math.max(-1, Math.min(1, all[Math.floor(i * step)])); pcm[i] = s < 0 ? s * 0x8000 : s * 0x7fff; }
    const buf = new DataView(new ArrayBuffer(44 + pcm.length * 2)), w = (off, s) => [...s].forEach((c, i) => buf.setUint8(off + i, c.charCodeAt(0)));
    w(0, 'RIFF'); buf.setUint32(4, 36 + pcm.length * 2, true); w(8, 'WAVEfmt '); buf.setUint32(16, 16, true); buf.setUint16(20, 1, true); buf.setUint16(22, 1, true);
    buf.setUint32(24, 16000, true); buf.setUint32(28, 32000, true); buf.setUint16(32, 2, true); buf.setUint16(34, 16, true); w(36, 'data'); buf.setUint32(40, pcm.length * 2, true);
    pcm.forEach((v, i) => buf.setInt16(44 + i * 2, v, true));
    let bin = ''; const bytes = new Uint8Array(buf.buffer); for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    finish(btoa(bin));
  };
  const timer = setTimeout(stop, maxSec * 1000);
  return {stop, done};
}
// cut, cushioning and court type are not published by the store: they are estimated from the model line (3.9)
const ESTIMATED = new Set(['Cut', 'Cushioning', 'Court type']);
const specLabel = l => esc(l) + (ESTIMATED.has(l) ? ' *' : '');
const estNote = p => p.kind === 'SHOE' && p.specification.some(r => ESTIMATED.has(r.label))
  ? '<p class="est-note">* Estimated from the model line, not read from the store page.</p>' : '';
function toast(msg) { const t = $('#toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(t.timer); t.timer = setTimeout(() => t.classList.remove('show'), 3800); }
const imgClass = url => url.endsWith('.svg') ? '' : 'photo';
const priceText = p => p.price_from === p.price_to ? vnd(p.price_from) : `${vnd(p.price_from)} – ${vnd(p.price_to)}`;

/* ---------------- history: each Back/Forward entry remembers its scroll position and page state ---------------- */
if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
let routing = false;
function saveEntry(extra) {
  if (routing) return;
  try { history.replaceState(Object.assign({}, history.state, {scrollY: Math.round(window.scrollY)}, extra), '', location.href); } catch (_) {}
}
let saveTimer;
window.addEventListener('scroll', () => { clearTimeout(saveTimer); saveTimer = setTimeout(() => saveEntry(), 120); }, {passive: true});
document.addEventListener('click', () => { clearTimeout(saveTimer); saveEntry(); }, true);   // save before a link changes the page
window.addEventListener('pagehide', () => saveEntry());

/* ---------------- header behaviour ---------------- */
const header = $('#site-header');
function onScroll() { header.classList.toggle('solid', document.body.classList.contains('page') || window.scrollY > 60); }
window.addEventListener('scroll', onScroll, {passive: true});
$('#burger').onclick = () => document.body.classList.toggle('menu-open');
document.addEventListener('click', e => { const g = e.target.closest('[data-go]'); if (g) location.hash = g.dataset.go; });

/* ---------------- cart drawer ---------------- */
function openDrawer(open = true) { $('#drawer').classList.toggle('open', open); $('#drawer').setAttribute('aria-hidden', String(!open)); $('#scrim').hidden = !open; if (open) renderDrawer(); }
$('#cart-btn').onclick = () => openDrawer(true);
$('#drawer-close').onclick = $('#scrim').onclick = () => openDrawer(false);
document.addEventListener('keydown', e => { if (e.key === 'Escape') openDrawer(false); });
async function loadCart() { state.cart = await api('/cart'); $('#cart-count').textContent = state.cart.count; }
function lineHtml(l, editable) {
  return `<div class="line"><img src="${esc(l.image)}" alt=""><div><h4>${esc(l.name)}</h4><small>${esc(l.color)} · ${esc(l.size)} · ${vnd(l.current_price)}</small>
  ${l.available ? '' : '<small class="bad">Insufficient stock or not on sale</small>'}
  ${editable ? `<div class="qty" style="margin-top:8px"><button data-q="${l.sku_id}" data-d="-1" aria-label="Decrease">−</button><input value="${l.quantity}" readonly aria-label="Quantity"><button data-q="${l.sku_id}" data-d="1" aria-label="Increase">+</button></div>` : `<small>× ${l.quantity}</small>`}
  </div><b>${vnd(l.subtotal)}</b></div>`;
}
function renderDrawer() {
  const c = state.cart, body = $('#drawer-body');
  if (!c.lines.length) { body.innerHTML = '<p class="empty">Your cart is empty.</p><a class="btn dark full" href="#/shop" onclick="openDrawer(false)">CONTINUE SHOPPING <span>↗</span></a>'; return; }
  body.innerHTML = `<div class="summary">${c.lines.map(l => lineHtml(l, true)).join('')}</div>
    <div class="total"><span>SUBTOTAL</span><span>${vnd(c.total)}</span></div>
    <p class="status">Items in the cart are not reserved; price and stock are checked again when you order.</p>
    <a class="btn dark full" href="#/checkout">CHECKOUT <span>↗</span></a>`;
  $$('[data-q]', body).forEach(b => b.onclick = async () => {
    const line = c.lines.find(l => l.sku_id === +b.dataset.q);
    try { state.cart = await api('/cart/items', {method: 'PUT', body: {sku_id: line.sku_id, quantity: line.quantity + +b.dataset.d}}); $('#cart-count').textContent = state.cart.count; renderDrawer(); }
    catch (e) { toast(e.message); }
  });
}
window.openDrawer = openDrawer;

/* ---------------- product card (SEESON-like) ---------------- */
// One card per product-colourway (like a shop window): the same model in red and in black shows as
// two cards; both open the same product, with that colour already chosen.
function cards(list, opts = {}) {
  return list.flatMap(p => {
    let ways = p.colourways || [{color: p.colors[0], image: p.images[0], price_from: p.price_from, price_to: p.price_to, in_stock: p.in_stock}];
    if (p.matching_colours) ways = p.matching_colours.map(c => ways.find(w => w.color === c)).filter(Boolean);
    return ways.slice(0, opts.maxPerProduct || 99).map(w => card(p, w, ways.length));
  }).slice(0, opts.limit || 999).join('');
}
function card(p, w, n) {
  const href = `#/product/${p.id}?c=${encodeURIComponent(w.color)}`, data = `${p.id}" data-color="${esc(w.color)}`;
  const price = w.price_from === w.price_to ? vnd(w.price_from) : `${vnd(w.price_from)} – ${vnd(w.price_to)}`;
  const label = /^Colourway/.test(w.color) ? '' : w.color;
  return `<article class="card">
    <div class="card-media"><a href="${href}" tabindex="-1" aria-hidden="true"><img class="${imgClass(w.image || '')}" src="${esc(w.image || '')}" alt="" loading="lazy"></a>
      <span class="badge">${KIND[p.kind]}</span>${w.in_stock ? '' : `<span class="badge out${p.kind === 'SHOE' ? ' low' : ''}">SOLD OUT</span>`}${p.kind === 'SHOE' ? cmpBtn(p.id, 'on-card') : ''}
      <div class="card-actions"><button type="button" class="card-btn" data-quick="${data}" aria-label="Quick view: ${esc(p.name)} ${esc(w.color)}">QUICK VIEW</button>${w.in_stock ? `<button type="button" class="card-btn dark" data-add="${data}" aria-label="Add to cart: ${esc(p.name)} ${esc(w.color)}">ADD TO CART</button>` : `<a class="card-btn dark" href="${href}">VIEW DETAILS</a>`}</div></div>
    <a class="card-body" href="${href}"><div class="swatches">${colorHex(w.color) ? `<span class="dot" title="${esc(w.color)}" style="background:${colorHex(w.color)}"></span>` : ''}</div>
    <h3>${esc(p.name)}${label ? ` <span class="cw">${esc(label)}</span>` : ''}</h3><div class="meta">${esc(p.brand)} · ${esc(p.code)}${n > 1 ? ` · ${n} colours` : ''}</div>
    <div class="price">${w.in_stock ? price : 'Sold out'}</div>${p.why && (p.why.missed.length || p.why.near_size) ? `<div class="why">${p.why.missed.length ? 'Not ' + p.why.missed.join(', ') : ''}${p.why.near_size ? (p.why.missed.length ? ' · ' : '') + 'size ±0.5 in stock' : ''}</div>` : ''}${p.showScore ? `<div class="score">Similarity ${(p.why && p.why.sim != null ? p.why.sim : p.score)}</div>` : ''}</a></article>`;
}

/* ---------------- quick view: blurred backdrop, a few photos and key specs ---------------- */
// images follow the colour order (image i shows colour i); say so when the chosen colour has no photo of its own
const photoNote = (p, color) => p.colors.length > 1 && p.colors.indexOf(color) >= p.images.length
  ? `<p class="photo-note">No photo of the <b>${esc(color)}</b> colourway yet. The photo shows <b>${esc(p.colors[0])}</b>.</p>` : '';
let qvReturnFocus = null;
function closeQuickView() {
  const box = $('#qv');
  if (box.hidden) return;
  box.classList.remove('open'); document.body.classList.remove('qv-lock');
  setTimeout(() => { if (!box.classList.contains('open')) box.hidden = true; }, 250);
  if (qvReturnFocus && document.contains(qvReturnFocus)) qvReturnFocus.focus();
}
async function addSkuToCart(skuId, qty = 1) {
  state.cart = await api('/cart/items', {method: 'POST', body: {sku_id: skuId, quantity: qty}});
  $('#cart-count').textContent = state.cart.count;
}
async function quickView(id, pick = false, startColor = null) {
  const box = $('#qv'), panel = $('#qv-panel');
  qvReturnFocus = document.activeElement;
  panel.innerHTML = '<p class="loading">Loading…</p>';
  box.hidden = false; document.body.classList.add('qv-lock');
  requestAnimationFrame(() => box.classList.add('open'));
  let p;
  try { p = await api('/products/' + id); } catch (e) { panel.innerHTML = `<button class="qv-close" aria-label="Close">✕</button><p class="loading">${esc(e.message)}</p>`; return; }
  const images = p.images.slice(0, 5);
  let color = p.colors.includes(startColor) ? startColor : (p.skus.find(k => k.stock > 0) || p.skus[0] || {}).color || p.colors[0];
  let img = Math.max(0, Math.min(p.colors.indexOf(color), images.length - 1)), size = null, qty = 1;
  function render(focusSel) {
    const skus = p.skus.filter(k => k.color === color), sku = skus.find(k => k.size === size);
    panel.innerHTML = `<button class="qv-close" aria-label="Close quick view">✕</button>
      <div class="qv-gallery"><div class="qv-main"><img class="${imgClass(images[img] || '')}" src="${esc(images[img] || '')}" alt="${esc(p.name)}"></div>${photoNote(p, color)}
        ${images.length > 1 ? `<div class="qv-thumbs">${images.map((u, i) => `<button data-qi="${i}" class="${i === img ? 'on' : ''}" aria-label="Photo ${i + 1}"><img class="${imgClass(u)}" src="${esc(u)}" alt=""></button>`).join('')}</div>` : ''}</div>
      <div class="qv-info"><span class="eyebrow">${KIND[p.kind]} · ${esc(p.brand)}</span>
        <h2 id="qv-title">${esc(p.name)}</h2>
        <div class="qv-price">${sku ? vnd(sku.price) : p.in_stock ? priceText(p) : 'Sold out'}</div>
        <p class="qv-desc">${esc(p.description)}</p>
        <table class="qv-spec">${p.specification.slice(0, 4).map(r => `<tr><td>${specLabel(r.label)}</td><td>${esc(r.value)}</td></tr>`).join('')}</table>${estNote(p)}
        <div class="label"><span>COLOUR · ${esc(color)}</span></div>
        <div class="chips">${p.colors.map(c => `<button class="chip ${c === color ? 'on' : ''}" data-qc="${esc(c)}">${esc(c)}</button>`).join('')}</div>
        <div class="label ${pick && !size ? 'qv-need' : ''}"><span>SIZE</span>${p.kind === 'SHOE' ? '<span>EU</span>' : ''}</div>
        <div class="chips">${skus.map(k => `<button class="chip ${k.size === size ? 'on' : ''}" data-qs="${esc(k.size)}" ${k.stock ? '' : 'disabled'}>${esc(k.size)}</button>`).join('')}</div>
        <div class="stock">${sku ? `${sku.stock} in stock · SKU ${esc(sku.code)}` : 'Choose a size to add it to your cart.'}</div>
        <div class="label"><span>QUANTITY</span></div>
        <div class="qv-buy"><div class="qty"><button id="qv-m" aria-label="Decrease">−</button><input id="qv-q" value="${qty}" inputmode="numeric" aria-label="Quantity"><button id="qv-p" aria-label="Increase">+</button></div>
          <button class="btn dark" id="qv-add" ${sku && sku.stock ? '' : 'disabled'}>ADD TO CART <span>+</span></button></div>
        <a class="qv-more" href="#/product/${p.id}">View full details, sizes and description <span aria-hidden="true">↗</span></a></div>`;
    $('#qv-m', panel).onclick = () => { qty = Math.max(1, qty - 1); $('#qv-q', panel).value = qty; };
    $('#qv-p', panel).onclick = () => { qty += 1; $('#qv-q', panel).value = qty; };
    $('#qv-q', panel).oninput = () => { qty = Math.max(1, parseInt($('#qv-q', panel).value, 10) || 1); };
    $$('[data-qi]', panel).forEach(b => b.onclick = () => { img = +b.dataset.qi; render(`[data-qi="${img}"]`); });
    $$('[data-qc]', panel).forEach(b => b.onclick = () => { color = b.dataset.qc; size = null; const i = p.colors.indexOf(color); if (images[i]) img = i; render(`[data-qc="${CSS.escape(color)}"]`); });
    $$('[data-qs]', panel).forEach(b => b.onclick = () => { size = b.dataset.qs; render('#qv-add'); });
    $('#qv-add', panel).onclick = async () => {
      try { await addSkuToCart(sku.id, qty); closeQuickView(); openDrawer(true); } catch (e) { toast(e.message); }
    };
    const f = focusSel && $(focusSel, panel);
    if (f) f.focus();
  }
  render();
  ((pick && $('[data-qs]:not([disabled])', panel)) || $('.qv-close', panel)).focus();
}
async function quickAdd(id, btn, color) {
  // one sellable SKU (e.g. a free-size bag): add it straight away; otherwise let the customer pick colour and size
  btn.disabled = true;
  try {
    const p = await api('/products/' + id), sellable = p.skus.filter(k => k.stock > 0 && (!color || k.color === color));
    if (sellable.length === 1) { await addSkuToCart(sellable[0].id); openDrawer(true); }
    else quickView(id, true, color);
  } catch (e) { toast(e.message); }
  btn.disabled = false;
}
document.addEventListener('click', e => {
  const q = e.target.closest('[data-quick]');
  if (q) { e.preventDefault(); quickView(+q.dataset.quick, false, q.dataset.color); return; }
  const a = e.target.closest('[data-add]');
  if (a) { e.preventDefault(); quickAdd(+a.dataset.add, a, a.dataset.color); return; }
  if (e.target.closest('.qv-close') || e.target.id === 'qv') closeQuickView();
});
document.addEventListener('keydown', e => {
  const box = $('#qv');
  if (box.hidden) return;
  if (e.key === 'Escape') { closeQuickView(); return; }
  if (e.key === 'Tab') {                                     // keep keyboard focus inside the dialog
    const f = $$('button, a[href]', $('#qv-panel'));
    if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  }
});
function wireSwatches(root) {
  $$('.swatch', root).forEach(s => s.addEventListener('mouseenter', () => {
    const c = s.closest('.card'); $('.card-media img', c).src = s.dataset.img; $$('.swatch', c).forEach(x => x.classList.toggle('on', x === s));
  }));
}
async function products() { if (!state.products) state.products = await api('/products'); return state.products; }

/* ---------------- pages ---------------- */
async function home() {
  document.body.classList.remove('page');
  const all = await products();
  const allShoes = all.filter(p => p.kind === 'SHOE');
  const multi = allShoes.filter(p => p.colors.length > 1), shoes = multi.length >= 4 ? multi : allShoes, acc = all.filter(p => p.kind === 'ACCESSORY');
  view.innerHTML = `
  <section class="hero"><div class="hero-image"></div>
    <div class="hero-content"><span class="eyebrow">THE COURT COLLECTION / 2026</span><h1>OWN THE<br><em>court.</em></h1>
      <a class="btn light" href="#/shop?kind=SHOE">EXPLORE THE COLLECTION <span>↗</span></a></div>
    <div class="hero-bottom"><span>BUILT FOR THE GAME</span><span>01 / 03</span></div></section>
  <div class="ticker" aria-hidden="true"><div>${'<span>BUILT FOR THE GAME</span><span>✳</span><span>MADE FOR YOUR MOMENT</span><span>✳</span>'.repeat(6)}</div></div>
  <section class="section"><div class="section-head"><div><span class="eyebrow">NEW DESIGNS</span><h2 class="big">Basketball <em>shoes</em></h2></div>
    <a class="more" href="#/shop?kind=SHOE"><span>VIEW ALL</span><i aria-hidden="true">↗</i></a></div><div class="grid">${cards(shoes, {limit: 8})}</div></section>
  <section class="section" style="padding-top:0"><div class="section-head"><div><span class="eyebrow">COMPLETE YOUR KIT</span><h2 class="big">Basketball <em>accessories</em></h2></div>
    <p>Socks, insoles, laces, sleeves and shoe bags, in the same cart and order as your shoes.</p><a class="more" href="#/shop?kind=ACCESSORY"><span>VIEW ALL</span><i aria-hidden="true">↗</i></a></div>
    <div class="grid">${cards(acc, {limit: 4, maxPerProduct: 1})}</div></section>
  <section class="split"><div class="photo"></div><div class="copy"><span class="eyebrow">THE CLUTCH MINDSET</span><h2 class="big">Every game<br>has a <em>moment.</em></h2>
    <p>Can't remember the model? Say what you want or upload a photo. Clutch finds the closest designs, while prices and sizes always come from the current catalogue.</p>
    <a class="more" href="#/shop"><span>SEARCH BY VOICE / IMAGE</span><i aria-hidden="true">↗</i></a></div></section>
  <section class="section"><div class="section-head"><div><span class="eyebrow">FLAGSHIP STORES</span><h2 class="big">Flagship <em>stores</em></h2></div></div>
    <div class="stores"><div class="store"><h3>Clutch Hanoi</h3><p>Hue Street, Hai Ba Trung, Hanoi</p><p>9.00 AM – 10.00 PM</p></div>
    <div class="store"><h3>Clutch Saigon</h3><p>Le Loi, District 1, Ho Chi Minh City</p><p>9.00 AM – 10.00 PM</p></div></div>
    <p class="status" style="margin-top:14px">Illustrative addresses for a coursework prototype.</p></section>
  <section class="closing"><span class="eyebrow">YOUR GAME. YOUR WAY.</span><h2 class="big">See you on<br>the <em>court.</em></h2><a href="#/shop" class="btn dark">SHOP NOW <span>↗</span></a></section>`;
  wireSwatches(view);
}

/* --- shop with keyword / voice / image search (UC-05) --- */
async function shop(params, restore) {
  const kind = params.get('kind') || '';
  const tab = (k, t) => `<a href="#/shop${k ? '?kind=' + k : ''}" class="${kind === k ? 'on' : ''}">${t}</a>`;
  const sizes = kind === 'ACCESSORY' ? ['S', 'M', 'L', 'Free size'] : ['39', '40', '41', '42', '43', '44'];
  view.innerHTML = `<section class="wide"><span class="eyebrow">SHOP</span><h1 class="big" style="margin-bottom:26px">${kind === 'SHOE' ? 'Basketball <em>shoes</em>' : kind === 'ACCESSORY' ? 'Basketball <em>accessories</em>' : 'All <em>products</em>'}</h1>
    <div class="tabs">${tab('', 'ALL')}${tab('SHOE', 'BASKETBALL SHOES')}${tab('ACCESSORY', 'ACCESSORIES')}</div>
    <div class="toolbar"><form class="searchbox" id="sf"><span aria-hidden="true">⌕</span><input id="q" placeholder="Search name, brand, colour, cut…" aria-label="Keyword"></form>
      <button class="tool" id="voice" type="button">🎙 VOICE</button>
      <label class="tool" tabindex="0">▧ IMAGE<input type="file" id="img" accept="image/jpeg,image/png,image/webp"></label>
      <select id="size" aria-label="Size"><option value="">ALL SIZES</option>${sizes.map(s => `<option>${s}</option>`).join('')}</select>
      <select id="brand" aria-label="Brand"><option value="">ALL BRANDS</option></select>
      <select id="colour" aria-label="Colour"><option value="">ALL COLOURS</option>${['Black', 'White', 'Red', 'Pink', 'Blue', 'Green', 'Yellow', 'Orange', 'Purple', 'Grey', 'Beige'].map(c => `<option value="${c.toLowerCase()}">${c.toUpperCase()}</option>`).join('')}</select>
      <select id="maxp" aria-label="Price"><option value="">ANY PRICE</option><option value="500000">UNDER 500,000</option><option value="2500000">UNDER 2,500,000</option><option value="3000000">UNDER 3,000,000</option></select>
      <label class="tool"><input type="checkbox" id="stock" style="display:inline"> IN STOCK</label>
      <select id="engine" aria-label="Search engine" title="Text search method"><option value="hybrid">AI · HYBRID</option><option value="semantic">AI · EMBEDDING</option><option value="tfidf">TF-IDF</option><option value="keyword">KEYWORD</option></select></div>
    <div id="voicebox"></div><div id="imgbox"></div><p class="status" id="st"></p><div class="grid" id="res"></div></section>`;
  const filters = () => ({kind: kind || null, brand: $('#brand').value || null, colour: $('#colour').value || null, size: $('#size').value || null, max_price: $('#maxp').value || null, in_stock: $('#stock').checked});
  products().then(all => { const sel = $('#brand'); if (!sel) return;          // brands of the current tab (FR-03)
    [...new Set(all.filter(p => !kind || p.kind === kind).map(p => p.brand))].sort().forEach(b => sel.add(new Option(b, b)));
    if (restore && restore.brand) { sel.value = restore.brand; } });
  const statusText = {OK: '', EMPTY: 'No matching products. Try another keyword or filter.', LOW_RELEVANCE: 'Low relevance: the results below are only similar products.', NEEDS_TEXT: 'Could not process this input, please search by text.'};
  function show(r, label) {
    r.items.forEach(i => { i.showScore = r.mode === 'image'; });
    if (r.mode === 'image' && r.cards) r.cards.forEach(c => { const i = r.items.find(x => x.id === c.id); if (i) c.sim = c.score; });
    if (r.cards) {                         // label search: cards already ranked per product-colourway
      const byId = Object.fromEntries(r.items.map(i => [i.id, i]));
      $('#res').innerHTML = r.cards.map(c => { const p = byId[c.id], w = (p.colourways || []).find(x => x.color === c.color);
        return w ? card({...p, why: c}, w, p.colourways.length) : ''; }).join('');
    } else $('#res').innerHTML = cards(r.items);
    const U = r.understood || {}, money = v => vnd(v);
    const chips = [U.kind && KIND[U.kind], U.acc_type, U.model && 'MODEL ' + U.model, U.brand, U.cut && U.cut + ' CUT', U.court, U.size && 'SIZE ' + U.size,
      U.max_price && 'UNDER ' + money(U.max_price), U.min_price && 'FROM ' + money(U.min_price), ...(U.colours || []).map(c => c.toUpperCase())].filter(Boolean);
    $('#st').innerHTML = `<b>${(r.cards || r.items).length}</b> results · ${label}${r.status !== 'OK' ? ' · ' + esc(r.message || statusText[r.status] || r.status) : ''}`
      + (chips.length ? `<br><span class="understood">Understood: ${chips.map(c => `<i>${esc(c)}</i>`).join('')}${r.free_text ? ` + “${esc(r.free_text)}”` : ''}</span>` : '')
      + (r.labels && r.labels.length > 2 ? `<br><small>${r.labels.length} labels: showing products that match at least ${r.need} (model and price always)</small>` : '')
      + (r.engine ? `<br><small>labels read by ${esc(r.label_reader || 'rules')} · ranking ${esc(r.engine)} · ${r.took_ms} ms</small>` : '');
  }
  let last = {mode: 'keyword', query: ''};
  const remember = vector => saveEntry({shop: {mode: last.mode, query: last.query, vector: vector && vector.length < 400000 ? vector : null,
    size: $('#size').value, maxp: $('#maxp').value, stock: $('#stock').checked, brand: $('#brand').value, colour: $('#colour').value}});
  async function runText(mode = 'keyword', query = $('#q').value) {
    last = {mode, query}; remember(null);
    try { show(await api('/search', {method: 'POST', body: {query, mode, filters: filters(), method: $('#engine').value}}), mode === 'voice' ? `voice “${esc(query)}”` : query ? `keyword “${esc(query)}”` : 'all'); }
    catch (e) { $('#st').textContent = e.message; }
  }
  let lastVector = null;
  async function runImage() {
    remember(lastVector);
    try { show(await api('/search/image', {method: 'POST', body: {image: lastVector, filters: filters()}}), 'image (similar products)'); }
    catch (e) { $('#st').textContent = e.message + ' You can search by text instead.'; }
  }
  $('#sf').onsubmit = e => { e.preventDefault(); $('#imgbox').innerHTML = ''; lastVector = null; runText(); };
  let timer; $('#q').oninput = () => { clearTimeout(timer); timer = setTimeout(() => { lastVector = null; runText(); }, 250); };
  ['#size', '#maxp', '#stock', '#engine', '#brand', '#colour'].forEach(s => $(s).onchange = () => lastVector ? runImage() : runText(last.mode, last.query));
  // voice: record -> server speech model -> editable transcript -> confirmed text search (UC-05.2)
  $('#voice').onclick = async () => {
    const box = $('#voicebox');
    const confirmBox = (text, note = '') => { box.innerHTML = `<form class="transcript" id="vf"><span class="eyebrow">YOU SAID</span><input id="vt" value="${esc(text)}" aria-label="Recognised text"><button class="mini">CONFIRM SEARCH</button>${note ? `<small class="status" style="margin:0">${esc(note)}</small>` : ''}</form>`;
      $('#vf').onsubmit = e => { e.preventDefault(); const t = $('#vt').value.trim(); if (!t) return; box.innerHTML = ''; $('#imgbox').innerHTML = ''; $('#q').value = t; lastVector = null; runText('voice', t); }; $('#vt').focus(); };
    let rec;
    try { rec = await recordWav(10); }
    catch (_) { toast('Microphone not available. Please type your search.'); confirmBox(''); return; }
    box.innerHTML = '<div class="transcript"><span class="eyebrow">LISTENING…</span><span class="status" id="vtime" style="margin:0">Say a model, colour, size or price. 0 s</span><button class="mini" id="vstop" type="button">STOP</button></div>';
    const started = Date.now(), tick = setInterval(() => { const el = $('#vtime'); if (el) el.textContent = `Say a model, colour, size or price. ${Math.round((Date.now() - started) / 1000)} s`; }, 500);
    $('#vstop').onclick = () => rec.stop();
    const wav = await rec.done; clearInterval(tick);
    box.innerHTML = '<div class="transcript"><span class="eyebrow">RECOGNISING…</span></div>';
    try {
      const r = await api('/search/voice', {method: 'POST', body: {audio: wav}});
      if (r.status === 'OK') confirmBox(r.transcript, `${r.model} · ${r.took_ms} ms — check the text, then confirm`);
      else confirmBox('', r.message || 'Please type your search.');
    } catch (e) { confirmBox('', e.message + ' Please type your search.'); }
  };
  // image: quick checks here, then the server validates, encodes with the index's model and searches (UC-05.3)
  $('#img').onchange = async e => {
    const f = e.target.files[0]; e.target.value = '';
    if (!f) return;
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(f.type) || f.size > 5 * 1024 * 1024) { $('#st').textContent = 'Invalid file: JPEG, PNG or WebP up to 5 MB only.'; return; }
    const url = URL.createObjectURL(f);
    try { lastVector = await readAsDataURL(f); } catch (_) { $('#st').textContent = 'Could not read this image. Choose another image or search by text.'; return; }
    $('#imgbox').innerHTML = `<div class="query-image"><img src="${url}" alt="Query image"><span>Your photo is sent to the shop's server only to find similar products; it is not stored.</span></div>`;
    $('#st').textContent = 'Searching similar products…';
    $('#q').value = ''; runImage();
  };
  if (restore) {                                   // coming back: same keyword, filters and results as before
    $('#size').value = restore.size || ''; $('#maxp').value = restore.maxp || ''; $('#stock').checked = !!restore.stock; $('#colour').value = restore.colour || '';
    if (restore.vector) {
      lastVector = restore.vector;
      $('#imgbox').innerHTML = '<div class="query-image"><span>Showing the results of your earlier photo search. Upload a photo again to change it.</span></div>';
      await runImage();
    } else {
      $('#q').value = restore.mode === 'keyword' ? restore.query || '' : '';
      await runText(restore.mode || 'keyword', restore.query || '');
    }
  } else await runText();
}


/* --- product detail (UC-04) and add to cart (UC-06) --- */
async function productPage(id, startColor = null) {
  let p;
  try { p = await api('/products/' + id); } catch (e) { view.innerHTML = `<p class="loading">${esc(e.message)}</p>`; return; }
  let color = p.colors.includes(startColor) ? startColor : p.colors[0], size = null, qty = 1;
  let img = Math.max(0, Math.min(p.colors.indexOf(color), p.images.length - 1));
  function render() {
    const skus = p.skus.filter(s => s.color === color), sku = skus.find(s => s.size === size);
    view.innerHTML = `<section class="pdp"><div class="gallery"><div class="main"><img class="${imgClass(p.images[img])}" src="${esc(p.images[img])}" alt="${esc(p.name)}"></div>${photoNote(p, color)}
      ${p.images.length > 1 ? `<div class="thumbs">${p.images.map((u, i) => `<button data-i="${i}" class="${i === img ? 'on' : ''}" aria-label="Image ${i + 1}"><img src="${esc(u)}" alt=""></button>`).join('')}</div>` : ''}</div>
      <div class="info"><div class="crumb"><a href="#/shop?kind=${p.kind}">${KIND[p.kind]}</a> / ${esc(p.brand)}</div><h1>${esc(p.name)}</h1>
        <div class="price">${sku ? vnd(sku.price) : priceText(p)}</div><p class="desc">${esc(p.description)}</p>
        <div class="label"><span>COLOUR · ${esc(color)}</span></div><div class="chips">${p.colors.map(c => `<button class="chip ${c === color ? 'on' : ''}" data-c="${esc(c)}">${esc(c)}</button>`).join('')}</div>
        <div class="label"><span>SIZE</span>${p.kind === 'SHOE' ? '<span>EU</span>' : ''}</div><div class="chips">${skus.map(s => `<button class="chip ${s.size === size ? 'on' : ''}" data-s="${esc(s.size)}" ${s.stock ? '' : 'disabled'}>${esc(s.size)}</button>`).join('')}</div>
        <div class="stock">${sku ? `${sku.stock} in stock · SKU ${esc(sku.code)}` : 'Choose a size to see the available quantity.'}</div>
        <div class="label"><span>QUANTITY</span></div><div class="qty"><button id="qm" aria-label="Decrease">−</button><input id="qv" value="${qty}" inputmode="numeric" aria-label="Quantity"><button id="qp" aria-label="Increase">+</button></div>
        <div style="margin-top:22px"><button class="btn dark full" id="add" ${sku && sku.stock ? '' : 'disabled'}>ADD TO CART <span>↗</span></button></div>${p.kind === 'SHOE' ? `<div class="pdp-cmp">${cmpBtn(p.id, 'wide')}<a href="#/compare">Not sure? Ask the advisor →</a></div>` : ''}
        <table class="spec">${p.specification.map(s => `<tr><td>${specLabel(s.label)}</td><td>${esc(s.value)}</td></tr>`).join('')}<tr><td>Brand</td><td>${esc(p.brand)}</td></tr><tr><td>Product code</td><td>${esc(p.code)}</td></tr></table>${estNote(p)}</div></section>`;
    $$('[data-i]').forEach(b => b.onclick = () => { img = +b.dataset.i; render(); });
    $$('[data-c]').forEach(b => b.onclick = () => { color = b.dataset.c; size = null; const i = p.colors.indexOf(color); if (p.images[i]) img = i; render(); });
    $$('[data-s]').forEach(b => b.onclick = () => { size = b.dataset.s; render(); });
    $('#qm').onclick = () => { qty = Math.max(1, qty - 1); $('#qv').value = qty; };
    $('#qp').onclick = () => { qty += 1; $('#qv').value = qty; };
    $('#qv').oninput = () => { qty = parseInt($('#qv').value, 10) || 1; };
    $('#add').onclick = async () => {
      if (!sku) return toast('Please choose a colour and a size.');
      try { state.cart = await api('/cart/items', {method: 'POST', body: {sku_id: sku.id, quantity: qty}}); $('#cart-count').textContent = state.cart.count; openDrawer(true); }
      catch (e) { toast(e.message); }
    };
  }
  render();
}

/* --- checkout (UC-08) --- */
async function checkout() {
  await loadCart();
  const c = state.cart, requestId = (crypto.randomUUID ? crypto.randomUUID() : Date.now() + '-' + Math.random()).toString();
  if (!c.lines.length) { view.innerHTML = '<section class="narrow"><h1 class="big">Your cart is <em>empty</em></h1><p class="empty">Choose a product before placing an order.</p><a class="btn dark" href="#/shop">SHOP <span>↗</span></a></section>'; return; }
  let accepted = c.total;
  const units = c.lines.reduce((n, l) => n + l.quantity, 0);
  view.innerHTML = `<section class="twocol checkout"><div class="twocol-main"><span class="eyebrow">CHECKOUT</span><h1 class="big">Confirm your <em>order</em></h1>
    <p class="lead">Enter who receives the order and where to deliver it. You can review every item on the right before placing the order.</p>
    <h4 class="sec-title">DELIVERY DETAILS</h4>
    <form id="cf"><label class="field"><span>RECIPIENT NAME</span><input name="name" required maxlength="100" value="${esc(state.user?.role === 'customer' ? state.user.name : '')}"></label>
    <label class="field"><span>PHONE NUMBER</span><input name="phone" required inputmode="numeric" maxlength="15"></label>
    <label class="field"><span>DELIVERY ADDRESS</span><textarea name="address" rows="3" required maxlength="300"></textarea></label>
    <div id="msg"></div><button class="btn dark full" id="pay">PLACE ORDER <span>↗</span></button>
    <p class="status">The order is recorded, not paid. Price and stock are re-checked before saving.</p></form></div>
    <aside class="twocol-side"><div class="co-summary"><div class="co-head"><span>YOUR ORDER</span><span>${c.lines.length} product${c.lines.length === 1 ? '' : 's'} · ${units} unit${units === 1 ? '' : 's'}</span></div>
      <div class="summary">${c.lines.map(l => lineHtml(l, false)).join('')}</div>
      <div class="total"><span>TOTAL</span><span id="tot">${vnd(c.total)}</span></div>
      <a class="co-edit" href="#/shop" onclick="event.preventDefault(); openDrawer(true)">Edit cart</a></div></aside></section>`;
  $('#cf').onsubmit = async e => {
    e.preventDefault(); $$('.field').forEach(f => f.classList.remove('err'));
    const fd = Object.fromEntries(new FormData(e.target)); $('#pay').disabled = true;
    try {
      const r = await api('/orders', {method: 'POST', body: {request_id: requestId, delivery: fd, accepted_total: accepted}});
      await loadCart();
      view.innerHTML = `<section class="narrow"><span class="eyebrow">ORDER RECORDED</span><h1 class="big">Thank <em>you.</em></h1>
        <div class="note ok">Order code: <b>${esc(r.order_code)}</b><br>Total: <b>${vnd(r.total)}</b><br>Keep the order code and phone number to track your order.</div>
        <a class="btn dark" href="#/track?code=${esc(r.order_code)}">TRACK ORDER <span>↗</span></a></section>`;
    } catch (err) {
      $('#pay').disabled = false;
      if (err.code === 'PRICE_CHANGED') {
        await loadCart(); accepted = state.cart.total; $('#tot').textContent = vnd(accepted);
        $('#msg').innerHTML = `<div class="note warn">The price has changed. The new total is <b>${vnd(accepted)}</b>. Press the button again to order at the new total.</div>`;
      } else {
        if (err.field) { const f = e.target.elements[err.field]; if (f) f.closest('.field').classList.add('err'); }
        $('#msg').innerHTML = `<div class="note warn">${esc(err.message)}</div>`;
      }
    }
  };
}

/* --- track order (UC-09) --- */
async function track(params, restore) {
  view.innerHTML = `<section class="twocol track"><div class="twocol-main"><span class="eyebrow">TRACK ORDER</span><h1 class="big">Your <em>order</em></h1>
    <p class="lead">Enter the order code shown after checkout and the phone number used for the order.</p>
    <form id="tf"><label class="field"><span>ORDER CODE</span><input name="code" required value="${esc(params.get('code') || '')}" placeholder="CL-XXXXXX"></label>
    <label class="field"><span>PHONE USED FOR THE ORDER</span><input name="phone" required inputmode="numeric"></label>
    <button class="btn dark full">LOOK UP <span>↗</span></button></form></div>
    <div class="twocol-side" id="tr"><div class="track-empty"><b>Your order will appear here</b>
      The order code looks like <strong>CL-8F26B3</strong>. You will see what you bought, the price of each item, the total and the delivery details.</div></div></section>`;
  async function lookUp(code, phone) {
    try {
      const o = await api('/orders/track', {method: 'POST', body: {code, phone}});   // never in the URL (UC-09)
      $('#tr').innerHTML = orderHtml(o); saveEntry({track: {code, phone}});
    } catch (err) { $('#tr').innerHTML = `<div class="note warn">${esc(err.message)}</div>`; }
  }
  $('#tf').onsubmit = e => { e.preventDefault(); const fd = new FormData(e.target); lookUp(fd.get('code'), fd.get('phone')); };
  if (restore) { $('#tf').code.value = restore.code; $('#tf').phone.value = restore.phone; await lookUp(restore.code, restore.phone); }
}
const ORDER_STATUS = {
  RECORDED: ['Order recorded', 'Clutch has received your order and reserved the items. Payment and delivery are arranged with you directly by the store; this page shows the status recorded in the system, not live parcel tracking.']
};
const fmtDate = t => { const d = new Date(String(t).replace(' ', 'T')); return isNaN(d) ? esc(t) : d.toLocaleString('en-GB', {day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit'}); };
const maskPhone = ph => { const x = String(ph || ''); return x.length > 4 ? '•'.repeat(x.length - 4) + x.slice(-4) : esc(x); };
const orderHtml = o => {
  const units = o.items.reduce((n, i) => n + i.quantity, 0), st = ORDER_STATUS[o.status] || [o.status, ''];
  return `<article class="order">
  <header class="order-head"><div><span class="order-k">ORDER CODE</span><b class="order-code">${esc(o.order_code)}</b></div>
    <span class="order-badge">${esc(st[0])}</span></header>
  <dl class="order-meta"><div><dt>Placed on</dt><dd>${fmtDate(o.created_at)}</dd></div>
    <div><dt>Items</dt><dd>${o.items.length} product${o.items.length === 1 ? '' : 's'} · ${units} unit${units === 1 ? '' : 's'}</dd></div>
    <div><dt>Order total</dt><dd>${vnd(o.total_amount)}</dd></div></dl>
  ${st[1] ? `<p class="order-note">${esc(st[1])}</p>` : ''}
  <h4 class="order-sec">WHAT YOU ORDERED</h4>
  <div class="order-items">${o.items.map(i => `<div class="order-item">
    <a href="#/product/${i.product_id}" class="order-img">${i.image ? `<img class="${imgClass(i.image)}" src="${esc(i.image)}" alt="">` : ''}</a>
    <div><a href="#/product/${i.product_id}" class="order-name">${esc(i.name)}</a>
      <div class="order-attrs"><span>Colour <b>${esc(i.color)}</b></span><span>Size <b>${esc(i.size)}</b></span><span>Qty <b>${i.quantity}</b></span></div>
      <div class="order-unit">${vnd(i.price)} each</div></div>
    <b class="order-line-total">${vnd(i.price * i.quantity)}</b></div>`).join('')}</div>
  <div class="order-total"><span>TOTAL</span><span>${vnd(o.total_amount)}</span></div>
  <h4 class="order-sec">DELIVERY DETAILS</h4>
  <dl class="order-delivery"><div><dt>Recipient</dt><dd>${esc(o.delivery.recipient_name)}</dd></div>
    <div><dt>Phone</dt><dd>${maskPhone(o.delivery.phone)}</dd></div>
    <div><dt>Address</dt><dd>${esc(o.delivery.address_snapshot)}</dd></div></dl></article>`;
};

/* --- customer account (UC-01, UC-02) --- */
async function account() {
  if (state.user?.role === 'customer') {
    const orders = await api('/orders/mine');
    const spent = orders.reduce((n, o) => n + o.total_amount, 0), units = orders.reduce((n, o) => n + o.items.reduce((m, i) => m + i.quantity, 0), 0);
    view.innerHTML = `<section class="twocol account"><div class="twocol-main"><span class="eyebrow">ACCOUNT</span><h1 class="big">Hello, <em>${esc(state.user.name)}</em></h1>
      <div class="acc-card"><div class="co-head"><span>YOUR PROFILE</span></div>
        <dl class="order-delivery"><div><dt>Full name</dt><dd>${esc(state.user.name)}</dd></div>
          ${state.user.login ? `<div><dt>Username</dt><dd>${esc(state.user.login)}</dd></div>` : ''}
          <div><dt>Account</dt><dd>Customer</dd></div></dl></div>
      <div class="acc-stats"><div><b>${orders.length}</b><span>order${orders.length === 1 ? '' : 's'}</span></div>
        <div><b>${units}</b><span>unit${units === 1 ? '' : 's'} bought</span></div>
        <div><b>${spent ? new Intl.NumberFormat('en-US').format(spent) : '0'}</b><span>VND in total</span></div></div>
      <div class="acc-actions"><a class="btn dark" href="#/shop">CONTINUE SHOPPING <span>↗</span></a><button class="btn" id="lo">LOG OUT <span>→</span></button></div></div>
      <div class="twocol-side"><h4 class="sec-title" style="margin-top:0">YOUR ORDERS</h4>
        ${orders.length ? orders.map(orderHtml).join('') : `<div class="track-empty"><b>No orders yet</b>Orders you place while logged in will appear here with their items, prices and delivery details.</div>`}</div></section>`;
    $('#lo').onclick = logout; return;
  }
  let mode = 'login';
  const render = () => {
    view.innerHTML = `<section class="twocol account"><div class="twocol-main"><span class="eyebrow">CUSTOMER ACCOUNT</span><h1 class="big">${mode === 'login' ? 'Log <em>in</em>' : 'Sign <em>up</em>'}</h1>
      <div class="switch"><button class="${mode === 'login' ? 'on' : ''}" data-m="login">LOG IN</button><button class="${mode === 'register' ? 'on' : ''}" data-m="register">SIGN UP</button></div>
      <form id="af"><label class="field"><span>USERNAME</span><input name="login" required autocomplete="username"></label>
      ${mode === 'register' ? '<label class="field"><span>FULL NAME</span><input name="name" required></label><label class="field"><span>PHONE NUMBER</span><input name="phone" required inputmode="numeric"></label><label class="field"><span>EMAIL (OPTIONAL)</span><input name="email" type="email"></label>' : ''}
      <label class="field"><span>PASSWORD</span><input name="password" type="password" required autocomplete="${mode === 'login' ? 'current-password' : 'new-password'}"></label>
      <div id="msg"></div><button class="btn dark full">${mode === 'login' ? 'LOG IN' : 'CREATE ACCOUNT'} <span>↗</span></button></form>
      <p class="status">Demo account: <b>demo</b> / <b>demo123</b>. You can order without logging in.</p></div>
      <aside class="twocol-side"><div class="acc-card"><div class="co-head"><span>WHY HAVE AN ACCOUNT</span></div>
        <ul class="acc-perks"><li><b>All your orders in one place</b>See every order with its items, prices and delivery details, without typing the order code.</li>
          <li><b>Faster checkout</b>Your name is filled in for you when you place an order.</li>
          <li><b>No account needed to buy</b>You can still order as a guest and look the order up later with its code and phone number.</li></ul>
        <a class="co-edit" href="#/track">Track an order without an account ↗</a></div></aside></section>`;
    $$('[data-m]').forEach(b => b.onclick = () => { mode = b.dataset.m; render(); });
    $('#af').onsubmit = async e => {
      e.preventDefault();
      try { const r = await api(mode === 'login' ? '/auth/login' : '/auth/register', {method: 'POST', body: Object.fromEntries(new FormData(e.target))}); state.user = r.user; await loadCart(); account(); toast('Logged in.'); }
      catch (err) { $('#msg').innerHTML = `<div class="note warn">${esc(err.message)}</div>`; }
    };
  };
  render();
}
async function logout() { await api('/auth/logout', {method: 'POST', body: {}}); state.user = null; await loadCart(); toast('Logged out.'); location.hash = '#/'; }

/* --- staff portal (UC-10 … UC-15) --- */
async function staff() {
  if (state.user?.role !== 'staff') {
    view.innerHTML = `<section class="narrow"><span class="eyebrow">CLUTCH BACK OFFICE</span><h1 class="big">Staff <em>login</em></h1>
      <form id="sl"><label class="field"><span>USERNAME</span><input name="login" required value="staff"></label><label class="field"><span>PASSWORD</span><input name="password" type="password" required></label>
      <div id="msg"></div><button class="btn dark full">STAFF LOG IN <span>↗</span></button></form><p class="status">Demo account: <b>staff</b> / <b>clutch123</b>.</p></section>`;
    $('#sl').onsubmit = async e => {
      e.preventDefault();
      try { state.user = (await api('/auth/staff-login', {method: 'POST', body: Object.fromEntries(new FormData(e.target))})).user; staff(); }
      catch (err) { $('#msg').innerHTML = `<div class="note warn">${esc(err.message)}</div>`; }
    };
    return;
  }
  const [list, hist] = await Promise.all([api('/staff/products'), api('/staff/history')]);
  const idx = await api('/staff/index/images');
  view.innerHTML = `<section class="wide staff-page"><span class="eyebrow">CLUTCH BACK OFFICE · ${esc(state.user.name)}</span><h1 class="big">Manage <em>products</em></h1>
    <div style="display:flex;gap:10px;margin:18px 0 30px;flex-wrap:wrap"><button class="mini" id="reindex">REBUILD IMAGE INDEX · ${esc(idx.model_version)} (${idx.indexed}/${idx.images.length})</button><button class="mini" id="restore">RESTORE PREVIOUS INDEX</button><button class="mini" id="lo">LOG OUT</button></div>
    <div class="staff-grid"><div>${list.map(p => `<details class="note" ${p.id === +sessionStorage.getItem('open') ? 'open' : ''} data-p="${p.id}"><summary><b>${esc(p.code)}</b> · <b>${esc(p.name)}</b> · ${KIND[p.kind]} · ${esc(p.status)}</summary>
      <form class="desc" data-id="${p.id}" data-upd="${esc(p.updated_at || '')}"><label class="field"><span>DESCRIPTION (UC-13)</span><textarea name="d" rows="3">${esc(p.description)}</textarea></label><button class="mini">SAVE DESCRIPTION</button></form>
      <table class="table" style="margin-top:16px"><tr><th>SKU</th><th>COLOUR / SIZE</th><th>PRICE (UC-15)</th><th>QUANTITY (UC-14)</th></tr>
      ${p.skus.map(s => `<tr><td>${esc(s.code)}</td><td>${esc(s.color)} / ${esc(s.size)}</td>
        <td><form class="pr" data-id="${s.id}" data-v="${s.version}"><input name="price" value="${s.price}" inputmode="numeric"><button class="mini" style="margin-top:6px">CHANGE PRICE</button></form></td>
        <td>In stock <b>${s.stock}</b><form class="qt" data-id="${s.id}" data-v="${s.version}"><input name="delta" placeholder="+5 / -2"><input name="reason" placeholder="Reason" style="margin-top:4px"><button class="mini" style="margin-top:6px">ADJUST</button></form></td></tr>`).join('')}</table></details>`).join('')}</div>
      <div><h3 class="label">DESCRIPTION / PRICE HISTORY</h3>${hist.changes.map(h => `<div class="log"><b>${esc(h.changed_field)}</b> · ${esc(h.product)} ${h.sku_code ? '· ' + esc(h.sku_code) : ''}<br>${esc(h.old_value).slice(0, 80)} → ${esc(h.new_value).slice(0, 80)}<br><small>${esc(h.staff)} · ${esc(h.changed_at)}</small></div>`).join('') || '<p class="status">No changes yet.</p>'}
      <h3 class="label" style="margin-top:30px">STOCK MOVEMENTS</h3>${hist.movements.map(m => `<div class="log"><b>${esc(m.source)}</b> · ${esc(m.sku_code)} · ${m.delta > 0 ? '+' : ''}${m.delta}<br>${esc(m.reason)}<br><small>${esc(m.staff || m.order_code || '')} · ${esc(m.occurred_at)}</small></div>`).join('') || '<p class="status">No movements yet.</p>'}</div></div></section>`;
  const done = async (pid, promise) => { try { await promise; toast('Saved and recorded in the history.'); sessionStorage.setItem('open', pid); state.products = null; staff(); } catch (e) { toast(e.message); if (e.code === 'CONFLICT') staff(); } };
  $$('form.desc').forEach(f => f.onsubmit = e => { e.preventDefault(); done(f.dataset.id, api(`/staff/products/${f.dataset.id}/description`, {method: 'PATCH', body: {description: f.d.value, updated_at: f.dataset.upd}})); });
  $$('form.pr').forEach(f => f.onsubmit = e => { e.preventDefault(); done(f.closest('[data-p]').dataset.p, api(`/staff/skus/${f.dataset.id}/price`, {method: 'PATCH', body: {price: f.price.value.replace(/[,.\s]/g, ''), version: +f.dataset.v}})); });
  $$('form.qt').forEach(f => f.onsubmit = e => { e.preventDefault(); done(f.closest('[data-p]').dataset.p, api(`/staff/skus/${f.dataset.id}/quantity`, {method: 'PATCH', body: {delta: f.delta.value.replace('+', '').trim(), reason: f.reason.value, version: +f.dataset.v}})); });
  $('#lo').onclick = logout;
  $('#reindex').onclick = async () => {
    $('#reindex').disabled = true; $('#reindex').textContent = 'BUILDING…';
    try {
      const r = await api('/staff/index', {method: 'POST', body: {}});
      toast(`Built index ${r.index_version} with ${r.model_version}: ${r.indexed} photos in ${r.seconds} s.`); staff();
    } catch (e) { toast(e.message); $('#reindex').disabled = false; }
  };
  $('#restore').onclick = async () => {
    try { const r = await api('/staff/index/restore', {method: 'POST', body: {}}); toast(`Restored index ${r.index_version}: ${r.restored} photos.`); staff(); }
    catch (e) { toast(e.message); }
  };
}

/* ---------------- compare tray + shoe advisor (extra feature, outside the 18 use cases) ---------------- */
// The chosen shoes live in localStorage (they survive a reload); the advisor chat lives in sessionStorage.
const CMP_MAX = 4, CMP_KEY = 'clutch-compare', ADV_KEY = 'clutch-advisor';
const CUT_L = {LOW: 'Low', MID: 'Mid', HIGH: 'High'}, COURT_L = {INDOOR: 'Indoor', OUTDOOR: 'Outdoor', BOTH: 'Indoor + outdoor'};
const NEED_L = {brand: 'brand', price: 'price', size: 'size', cut: 'cut', court: 'court', colour: 'colour', model: 'model'};
const ADV_EXAMPLES = ['Mình chơi hậu vệ, hay đột phá, sân ngoài trời, tầm 2 triệu',
  'Trung phong nặng 85kg, cần giày cổ cao, đệm êm', 'Sinh viên chơi sân xi măng, giá rẻ, bám sân tốt',
  'Nike dưới 3 triệu size 42, cần cảm giác sân'];
const cmpIds = () => { try { return JSON.parse(localStorage.getItem(CMP_KEY) || '[]').filter(Number.isInteger).slice(0, CMP_MAX); } catch (_) { return []; } };
const advLog = () => { try { return JSON.parse(sessionStorage.getItem(ADV_KEY) || '[]'); } catch (_) { return []; } };
const cmpLabel = on => on ? '✓ COMPARING' : '+ COMPARE';
const cmpText = (b, on) => b.classList.contains('on-card') ? (on ? '✓' : '+') : cmpLabel(on);
const cmpBtn = (id, cls = '') => { const on = cmpIds().includes(id), icon = cls.includes('on-card');
  return `<button type="button" class="cmp ${cls} ${on ? 'on' : ''}" data-cmp="${id}" aria-pressed="${on}"${icon ? ` aria-label="Compare" title="${on ? 'Remove from compare' : 'Add to compare'}"` : ''}>${icon ? (on ? '✓' : '+') : cmpLabel(on)}</button>`; };
function setCmp(ids) {
  ids = [...new Set(ids)].slice(0, CMP_MAX);
  localStorage.setItem(CMP_KEY, JSON.stringify(ids));
  $$('[data-cmp]').forEach(b => { const on = ids.includes(+b.dataset.cmp); b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); b.textContent = cmpText(b, on); if (b.title) b.title = on ? 'Remove from compare' : 'Add to compare'; });
  renderTray();
  if ($('#compare')) {
    try { history.replaceState(history.state, '', '#/compare' + (ids.length ? '?ids=' + ids.join(',') : '')); } catch (_) {}
    compareTable();
  }
}
function toggleCmp(id) {
  const ids = cmpIds();
  if (ids.includes(id)) return setCmp(ids.filter(x => x !== id));
  if (ids.length >= CMP_MAX) return toast(`You can compare up to ${CMP_MAX} shoes. Remove one first.`);
  setCmp([...ids, id]);
}
function renderTray() {
  const ids = cmpIds(), t = $('#cmp-tray');
  t.hidden = !ids.length || location.hash.startsWith('#/compare');
  document.body.classList.toggle('has-tray', !t.hidden);
  t.innerHTML = ids.length ? `<span class="cmp-count"><b>${ids.length}</b> / ${CMP_MAX} shoes to compare</span>
    <a class="btn dark" href="#/compare?ids=${ids.join(',')}">COMPARE NOW <span>↗</span></a><button type="button" class="cmp-clear">CLEAR</button>` : '';
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-cmp]');
  if (b) { e.preventDefault(); toggleCmp(+b.dataset.cmp); return; }
  if (e.target.closest('.cmp-clear')) setCmp([]);
});

const pricePair = d => d.price_min === d.price_max ? vnd(d.price_min) : `${vnd(d.price_min)} – ${vnd(d.price_max)}`;
// text shown letter by letter (like ChatGPT / Claude) for the newest answer; older ones render at once
const typed = (tag, cls, text, anim) => anim ? `<${tag} class="${cls}" data-type="${esc(text)}"></${tag}>` : `<${tag} class="${cls}">${esc(text)}</${tag}>`;
const rv = anim => anim ? ' rv' : '';
const modelName = m => { const x = String(m || '').split('/').pop(); return x.replace(/^qwen4/i, 'Qwen4').replace(/^glm/i, 'GLM').replace(/-a3b$/i, '-A3B').replace(/-(\d+)b/i, '-$1B'); };
let typeRun = 0;
async function typeOut(root, box) {
  const run = ++typeRun, still = () => run === typeRun && document.body.contains(root);
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const follow = () => { if (box.scrollHeight - box.scrollTop - box.clientHeight < 160) box.scrollTop = box.scrollHeight; };
  for (const el of $$('[data-type], .rv', root)) {
    if (!still()) return;
    if (!el.dataset.type) { el.classList.add('in'); follow(); await new Promise(r => setTimeout(r, reduce ? 0 : 140)); continue; }
    const text = el.dataset.type; el.removeAttribute('data-type');
    if (reduce) { el.textContent = text; continue; }
    el.classList.add('caret');
    for (let i = 0; i <= text.length && still(); i += 2) {
      el.textContent = text.slice(0, i); follow();
      await new Promise(r => setTimeout(r, 16));
    }
    el.textContent = text; el.classList.remove('caret');
  }
  $$('[data-type]', root).forEach(el => { el.textContent = el.dataset.type; el.removeAttribute('data-type'); });   // stopped early
  $$('.rv', root).forEach(el => el.classList.add('in'));
}
function pickHtml(p, n, c, anim) {
  const cw = c.colourways.find(w => w.color === c.colour) || c.colourways[0] || {};
  const img = cw.image || c.images[0] || '';
  return `<li class="pick${rv(anim)}"><a class="pick-img" href="#/product/${c.id}${cw.color ? '?c=' + encodeURIComponent(cw.color) : ''}"><img class="${imgClass(img)}" src="${esc(img)}" alt=""><span class="pick-n">${n + 1}</span></a>
    <div class="pick-body"><div class="pick-top"><h3><a href="#/product/${c.id}">${esc(c.name)}</a></h3><span class="pick-price">${pricePair(c)}</span></div>
    <div class="pick-meta">${esc(c.brand)} · <span title="Estimated from the model line, not read from the store page">${CUT_L[c.cut]} cut · ${esc(c.cushioning)} · ${COURT_L[c.court_type]} (est.)</span>${c.strict ? '' : ` · <span class="miss">misses ${c.missed.map(m => NEED_L[m] || m).join(', ') || 'a condition'}</span>`}</div>
    ${typed('p', 'reason', p.reason, anim)}<div class="pick-actions"><a class="pick-link" href="#/product/${c.id}">DETAILS →</a>${cmpBtn(c.id)}</div></div></li>`;
}
function turnHtml(t, anim = false) {
  const r = t.r, by = Object.fromEntries(r.candidates.map(c => [c.id, c]));
  const chips = [...Object.entries(r.understood).filter(([k]) => k !== 'kind').map(([k, v]) => `${k.replace('_', ' ')}: ${Array.isArray(v) ? v.join(', ') : (/price/.test(k) ? vnd(v) : v)}`),
    ...(r.target_price ? [`around ${vnd(r.target_price)}`] : []), ...r.needs.map(n => n.name)];
  const picks = r.picks.filter(p => by[p.id]);
  const others = r.candidates.filter(c => !picks.some(p => p.id === c.id));
  const src = r.source === 'llm' ? `AI · ${esc(modelName(r.model))} (NVIDIA NIM)` : `Rule-based${r.llm_note ? ' · ' + esc(r.llm_note) : ''}`;
  return `<div class="msg you"><div class="bubble">${esc(t.need)}</div></div>
    <div class="msg bot${anim ? ' fresh' : ''}"><span class="avatar" aria-hidden="true">C</span><div class="bubble">
      <div class="adv-chips">${chips.length ? `<span>Understood</span>${chips.map(c => `<b>${esc(c)}</b>`).join('')}` : '<span>No condition found, so I looked at the whole range.</span>'}</div>
      ${r.relaxed ? '<p class="adv-warn">No shoe matches every condition, so these are the closest ones.</p>' : ''}
      ${typed('p', 'adv-summary', r.summary, anim)}
      <ol class="picks">${picks.map((p, n) => pickHtml(p, n, by[p.id], anim)).join('')}</ol>
      ${others.length ? `<div class="adv-others${rv(anim)}"><span>Also considered</span>${others.map(c => `<a href="#/product/${c.id}">${esc(c.name)} <i>${vnd(c.price_min)}</i></a>`).join('')}</div>` : ''}
      <div class="adv-foot${rv(anim)}"><button type="button" class="btn dark" data-cmp-set="${picks.map(p => p.id).join(',')}">COMPARE THESE ${picks.length} <span>↓</span></button><span class="took">${src} · ${r.candidates.length} candidates · ${(r.took_ms / 1000).toFixed(1)} s</span></div>
    </div></div>`;
}
const DEFAULT_LLM = 'qwen/qwen4-35b-a3b';
const ADV_HELLO = `<div class="msg bot"><span class="avatar" aria-hidden="true">C</span><div class="bubble"><p class="adv-summary">Hi! Tell me how you play: your position, the court, what matters to you and your budget. I will pick shoes from our range and explain why.</p>
  <p class="hello-sub">Chào bạn! Cứ nói vị trí, sân hay chơi, ngân sách… mình sẽ gợi ý giày phù hợp. Bạn có thể hỏi tiếp, mình nhớ các câu trước.</p></div></div>`;
async function comparePage(params) {
  if (params.get('ids')) setCmp(params.get('ids').split(',').map(Number).filter(Number.isInteger));
  view.innerHTML = `<section class="advisor"><div class="adv-intro"><span class="eyebrow">SHOE ADVISOR · COMPARE</span><h1 class="big">Find your <em>pair</em></h1>
      <p class="lead">Chat with the advisor about how you play. The search model reads your conditions, we pick the closest shoes in our range, and the AI explains which ones fit you, using only our product facts.</p>
      <div class="adv-steps"><span><b>1</b>Your need</span><span><b>2</b>Labels from the search model</span><span><b>3</b>Top shoes</span><span><b>4</b>AI picks + compare</span></div></div>
    <div class="chat"><div class="chat-head"><span class="avatar" aria-hidden="true">C</span><div><b>Clutch Advisor</b><span class="online" id="adv-model">Online</span></div><button type="button" class="chat-new" id="adv-reset">NEW CHAT</button></div>
      <div class="chat-body" id="adv-log" aria-live="polite"></div>
      <div class="chat-quick" id="adv-quick">${ADV_EXAMPLES.map(x => `<button type="button" data-ex="${esc(x)}">${esc(x)}</button>`).join('')}</div>
      <form id="adv-form" class="chat-input"><textarea name="need" rows="1" maxlength="300" required aria-label="Your message" placeholder="Nhập nhu cầu… vd: tôi đánh C, khá cao, chân size 42"></textarea>
        <button class="chat-send" id="adv-ask" aria-label="Send">➤</button></form></div></section>
    <section class="compare" id="compare"></section>`;
  const log = advLog(), box = $('#adv-log'), form = $('#adv-form'), ta = form.need;
  const draw = (animLast = false) => { typeRun++; box.innerHTML = ADV_HELLO + log.map((t, i) => turnHtml(t, animLast && i === log.length - 1)).join(''); $('#adv-quick').hidden = log.length > 0; };
  const showModel = (m, fallback) => { const el = $('#adv-model'); if (el) el.textContent = m ? `Online · AI: ${modelName(m)} on NVIDIA NIM${fallback ? ' (fallback)' : ''}` : 'Online · rule-based answers (no AI key)'; };
  api('/advise/status').then(st => showModel(st.model)).catch(() => {});
  const toBottom = (smooth = true) => box.scrollTo({top: box.scrollHeight, behavior: smooth ? 'smooth' : 'auto'});
  const fit = () => { ta.style.height = 'auto'; ta.style.height = Math.min(ta.scrollHeight, 140) + 'px'; };
  draw(); toBottom(false);
  async function ask(need) {
    $('#adv-ask').disabled = true; $('#adv-quick').hidden = true;
    box.insertAdjacentHTML('beforeend', `<div class="msg you"><div class="bubble">${esc(need)}</div></div><div class="msg bot typing"><span class="avatar" aria-hidden="true">C</span><div class="bubble"><span class="dots"><i></i><i></i><i></i></span> Reading your need and comparing shoes</div></div>`);
    toBottom(); ta.value = ''; fit();
    const context = log.slice(-2).map(t => t.need);
    let added = false;
    try {
      const r = await api('/advise', {method: 'POST', body: {need, context}});
      log.push({need, r}); while (log.length > 8) log.shift(); added = true;
      sessionStorage.setItem(ADV_KEY, JSON.stringify(log));
    } catch (err) { toast(err.message); ta.value = need; fit(); }
    draw(added); $('#adv-ask').disabled = false; ta.focus();
    const msgs = $$('.msg.you', box), last = msgs[msgs.length - 1];
    if (added && last) {
      box.scrollTo({top: last.offsetTop - 12, behavior: 'smooth'});
      const r = log[log.length - 1].r;
      if (r.source === 'llm') showModel(r.model, r.model !== DEFAULT_LLM); else showModel(null);
      typeOut($('.msg.bot.fresh', box), box);
    } else toBottom();
  }
  form.onsubmit = e => { e.preventDefault(); const need = ta.value.trim(); if (need) ask(need); };
  ta.oninput = fit;
  ta.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); form.requestSubmit(); } };
  $$('[data-ex]').forEach(b => b.onclick = () => { ta.value = b.dataset.ex; form.requestSubmit(); });
  $('#adv-reset').onclick = () => { log.length = 0; sessionStorage.removeItem(ADV_KEY); draw(); ta.focus(); };
  box.onclick = e => { const s = e.target.closest('[data-cmp-set]'); if (s) { const ids = s.dataset.cmpSet.split(',').map(Number); cmpSlots = Math.max(2, ids.length); setCmp(ids); $('#compare').scrollIntoView({behavior: 'smooth'}); } };
  await compareTable();
}

// Compare: choose the number of columns (2-4); every column has its own shoe picker, so a shoe can be
// swapped in place. Picking a shoe that is already in another column swaps the two columns.
let cmpOnlyDiff = false;
let cmpSlots = Math.min(CMP_MAX, Math.max(2, +localStorage.getItem('clutch-compare-slots') || 2));
function setSlots(n) {
  cmpSlots = n; localStorage.setItem('clutch-compare-slots', String(n));
  const ids = cmpIds(); if (ids.length > n) return setCmp(ids.slice(0, n));
  compareTable();
}
function chooseIn(col, id) {
  const ids = cmpIds(), at = ids.indexOf(id);
  if (!id) { if (col < ids.length) ids.splice(col, 1); }
  else if (at >= 0) { [ids[at], ids[col]] = [ids[col], ids[at]]; }
  else if (col < ids.length) ids[col] = id;
  else ids.push(id);
  setCmp(ids.filter(Number.isInteger));
}
async function compareTable() {
  const box = $('#compare'); if (!box) return;
  const shoes = (await products()).filter(p => p.kind === 'SHOE');
  const known = new Set(shoes.map(p => p.id));
  let ids = cmpIds();
  if (ids.some(i => !known.has(i))) { ids = ids.filter(i => known.has(i)); localStorage.setItem(CMP_KEY, JSON.stringify(ids)); renderTray(); }   // ids from an older catalogue
  if (ids.length > cmpSlots) cmpSlots = ids.length;
  let items = [], fields = [];
  if (ids.length) {
    try { const r = await api('/compare?ids=' + ids.join(',')); items = r.items; fields = r.fields; }
    catch (e) { box.innerHTML = `<div class="note warn">${esc(e.message)}</div>`; return; }
  }
  const cols = Array.from({length: cmpSlots}, (_, i) => items[i] || null);
  const picker = (d, i) => `<label class="cmp-pick"><span class="sr">Shoe in column ${i + 1}</span><select data-col="${i}">
      <option value="">${d ? '— Remove this shoe —' : 'Choose a shoe…'}</option>${shoes.map(p => `<option value="${p.id}" ${d && d.id === p.id ? 'selected' : ''}>${esc(p.brand)} · ${esc(p.name)}</option>`).join('')}</select></label>`;
  const headCell = (d, i) => d ? `<div class="cmp-col">${picker(d, i)}<a href="#/product/${d.id}" class="cmp-img"><img class="${imgClass(d.images[0] || '')}" src="${esc(d.images[0] || '')}" alt=""></a>
      <a href="#/product/${d.id}" class="cmp-name">${esc(d.name)}</a><div class="cmp-col-actions"><button type="button" class="card-btn dark" data-quick="${d.id}">QUICK VIEW</button><button type="button" class="cmp-x" data-col-x="${i}" aria-label="Remove ${esc(d.name)}">✕</button></div></div>`
    : `<div class="cmp-col empty">${picker(null, i)}<div class="cmp-img cmp-blank"><span>+</span>Choose a shoe for column ${i + 1}</div></div>`;
  const rows = [['Price', pricePair], ['Brand', d => d.brand], ['Cut *', d => CUT_L[d.cut] || '—'], ['Cushioning *', d => d.cushioning || '—'],
    ['Court *', d => COURT_L[d.court_type] || '—'], ['Signature line', d => d.signature || '—'], ['EU sizes in stock', d => d.sizes_in_stock.join(', ') || 'Sold out'],
    ['Colourways', d => `${d.colors.length} · ${d.colors.join(', ')}`]];
  const notes = fields.map(f => [f.label, d => d.store_notes[f.key] || '—']);
  const anyNotes = items.some(d => Object.keys(d.store_notes).length);
  const row = ([label, fn], note) => { const vals = items.map(fn), diff = vals.length > 1 && new Set(vals).size > 1;
    return `<tr class="${diff ? 'diff' : 'same'}${note ? ' note-row' : ''}"><th scope="row">${esc(label)}</th>${cols.map((d, i) => `<td>${d ? esc(vals[i]) : ''}</td>`).join('')}</tr>`; };
  box.innerHTML = `<div class="section-head"><div><span class="eyebrow">COMPARE</span><h2 class="big">Side by <em>side</em></h2></div>
      <div class="cmp-slots" role="group" aria-label="Number of columns"><span>COLUMNS</span>${[2, 3, 4].map(n => `<button type="button" class="${n === cmpSlots ? 'on' : ''}" data-slots="${n}" aria-pressed="${n === cmpSlots}">${n}</button>`).join('')}</div></div>
    <div class="cmp-tools"><label class="cmp-only"><input type="checkbox" id="cmp-diff" ${cmpOnlyDiff ? 'checked' : ''} ${items.length > 1 ? '' : 'disabled'}> Show only the differences</label><span class="cmp-key"><i></i> differs between the shoes</span></div>
    <div class="cmp-scroll"><table class="cmp-table ${cmpOnlyDiff ? 'only-diff' : ''}" style="--n:${cmpSlots}"><thead><tr><th></th>${cols.map((d, i) => `<th scope="col">${headCell(d, i)}</th>`).join('')}</tr></thead>
      ${items.length ? `<tbody>${rows.map(x => row(x)).join('')}${anyNotes ? `<tr class="group"><th colspan="${cmpSlots + 1}">FROM THE STORE REVIEW <span>Short notes taken from each product page (Vietnamese), "—" when the page has no review</span></th></tr>${notes.map(x => row(x, true)).join('')}` : ''}</tbody>` : ''}</table></div>
    ${items.length ? '<p class="cmp-src">* Estimated from the model line, not read from the store page; check the product page before buying.</p>' : ''}
    ${!items.length ? '<p class="cmp-hint">Choose a shoe in each column, ask the advisor and press <b>COMPARE THESE</b>, or press <b>+ COMPARE</b> on any shoe.</p>' : ''}
    ${anyNotes ? `<p class="cmp-src">Sources: ${items.filter(d => d.source).map(d => `<a href="${esc(d.source)}" target="_blank" rel="noopener">${esc(d.name)}</a>`).join(' · ')}</p>` : ''}`;
  $$('select[data-col]', box).forEach(s => s.onchange = () => chooseIn(+s.dataset.col, s.value ? +s.value : null));
  $$('[data-col-x]', box).forEach(b => b.onclick = () => chooseIn(+b.dataset.colX, null));
  $$('[data-slots]', box).forEach(b => b.onclick = () => setSlots(+b.dataset.slots));
  const diff = $('#cmp-diff'); if (diff) diff.onchange = e => { cmpOnlyDiff = e.target.checked; $('.cmp-table').classList.toggle('only-diff', cmpOnlyDiff); };
}

/* ---------------- router ---------------- */
async function route() {
  routing = true;
  const saved = history.state || {};
  try { await renderRoute(saved); } finally { routing = false; }
  if (saved.scrollY) {
    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));   // wait for layout
    window.scrollTo(0, saved.scrollY);
  }
  onScroll();
}
async function renderRoute(saved) {
  document.body.classList.remove('menu-open'); openDrawer(false); closeQuickView();
  const [path, qs] = (location.hash.slice(1) || '/').split('?');
  const params = new URLSearchParams(qs || '');
  document.body.classList.toggle('page', path !== '/');
  header.style.transition = 'none'; header.classList.toggle('solid', path !== '/'); void header.offsetWidth; header.style.transition = '';
  $$('.main-nav a').forEach(a => a.classList.toggle('active', a.getAttribute('href') === location.hash || (path === '/compare' && a.getAttribute('href') === '#/compare')));
  renderTray();
  view.innerHTML = '<p class="loading">Loading…</p>'; window.scrollTo(0, 0); onScroll();
  try {
    if (path === '/') await home();
    else if (path === '/shop') await shop(params, saved.shop);
    else if (path.startsWith('/product/')) await productPage(+path.split('/')[2], params.get('c'));
    else if (path === '/checkout') await checkout();
    else if (path === '/track') await track(params, saved.track);
    else if (path === '/account') await account();
    else if (path === '/staff') await staff();
    else if (path === '/compare') await comparePage(params);
    else view.innerHTML = '<p class="loading">Page not found.</p>';
  } catch (e) { view.innerHTML = `<p class="loading">${esc(e.message)}</p>`; }
  onScroll();
}
window.addEventListener('hashchange', route);
(async () => {
  try { state.user = (await api('/auth/me')).user; } catch (_) { state.user = null; }
  await loadCart().catch(() => {});
  route();
})();
