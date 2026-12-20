/* RescueBite AI - JavaScript front (toutes les données viennent de l'API Flask/Redis) */
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const money = n => Number(n).toFixed(2) + ' DT';
const fmtDate = e => new Date(e * 1000).toLocaleString('fr-FR', {day:'2-digit', month:'2-digit', hour:'2-digit', minute:'2-digit'});
const left = s => s <= 0 ? 'expiré' : s < 3600 ? Math.ceil(s / 60) + ' min' : (s / 3600).toFixed(1).replace('.0', '') + ' h';
const STATUS = {available:['Disponible','success'], reserved:['Partiellement réservé','warning'], sold_out:['Épuisé','secondary'], expired:['Expiré','danger'],
  picked_up:['Récupéré','success'], cancelled:['Annulée','secondary'], pending:['En attente','warning']};
const RES_STATUS = {reserved:['À récupérer','warning'], picked_up:['Récupérée','success'], cancelled:['Annulée','secondary']};
const badge = (map, k) => { const [t, c] = map[k] || [k, 'light']; return `<span class="badge text-bg-${c}">${t}</span>`; };

async function api(path, opts = {}) {
  const o = {method: opts.method || 'GET', headers: {}};
  if (opts.body !== undefined) { o.body = JSON.stringify(opts.body); o.headers['Content-Type'] = 'application/json'; }
  const r = await fetch('/api' + path, o); let d = {};
  try { d = await r.json(); } catch (e) {}
  if (!r.ok) throw new Error(d.error || 'Erreur serveur (' + r.status + ')');
  return d;
}
function toast(msg, type = 'success') {
  const el = document.createElement('div');
  el.className = `alert alert-${type} shadow-sm py-2 small`; el.innerHTML = msg;
  $('#toasts').appendChild(el); setTimeout(() => el.remove(), 5000);
}
const fail = e => toast(esc(e.message), 'danger');
const loading = el => el.innerHTML = '<div class="spinner-wrap"><div class="spinner-border text-success"></div></div>';
const charts = {};
function chart(id, type, labels, data, label, color = '#16a34a', horiz = false) {
  const c = document.getElementById(id); if (!c) return; if (charts[id]) charts[id].destroy();
  charts[id] = new Chart(c, {type, data: {labels, datasets: [{label, data, backgroundColor: type === 'doughnut' ? ['#14532d','#16a34a','#86efac','#bbf7d0','#facc15','#fb923c','#94a3b8'] : color, borderColor: color, tension: .3}]},
    options: {indexAxis: horiz ? 'y' : 'x', plugins: {legend: {display: type === 'doughnut'}}, scales: type === 'doughnut' ? {} : horiz ? {x: {beginAtZero: true}} : {y: {beginAtZero: true, ticks: {precision: 0}}}}});
}
function statCards(el, items) {
  el.innerHTML = items.map(([l, v, i]) => `<div class="col-6 col-lg"><div class="stat-card p-3 d-flex gap-3 align-items-center"><div class="ic"><i class="bi bi-${i}"></i></div><div><div class="val">${v}</div><div class="small text-muted">${l}</div></div></div></div>`).join('');
}

/* ---- Position : géolocalisation navigateur, sinon ville ---- */
const getPos = () => { try { return JSON.parse(localStorage.getItem('rb_pos')); } catch (e) { return null; } };
const setPos = p => p ? localStorage.setItem('rb_pos', JSON.stringify(p)) : localStorage.removeItem('rb_pos');
function askLocation(cb) {
  if (!navigator.geolocation) return toast('Géolocalisation indisponible : choisissez une ville.', 'warning');
  navigator.geolocation.getCurrentPosition(p => { setPos({lat: p.coords.latitude, lon: p.coords.longitude, label: 'Votre position'}); cb && cb(); },
    () => toast('Position refusée ou indisponible : utilisez le filtre « Ville / zone ».', 'warning'), {timeout: 8000});
}
function locLabel() { const p = getPos(), el = $('#loc-label'); if (el) el.textContent = p ? '📍 ' + p.label : 'Position non définie'; }
const posQS = () => { const p = getPos(); return p ? `lat=${p.lat}&lon=${p.lon}` : ''; };

/* ---- Cartes produit ---- */
function productCard(p, col = 'col-md-6 col-lg-4') {
  const cls = p.seconds_left < 7200 ? 'danger' : p.seconds_left < 21600 ? 'warning' : 'success';
  return `<div class="${col}"><a href="/product/${p.id}" class="text-decoration-none text-reset"><div class="card pcard h-100"><div class="card-body">
    <div class="d-flex justify-content-between mb-2"><span class="chip">${esc(p.category)}</span>${p.demo ? '<span class="chip demo">démo</span>' : ''}</div>
    <h5 class="mb-1">${esc(p.name)}</h5><div class="small text-muted mb-2"><i class="bi bi-shop"></i> ${esc(p.shop_name)}${p.distance_km != null ? ' · ' + p.distance_km + ' km' : ''}</div>
    <div class="d-flex align-items-baseline gap-2"><span class="price-new">${money(p.price_offer)}</span><span class="price-old">${money(p.price_initial)}</span><span class="badge text-bg-success">-${p.discount_pct}%</span></div>
    <div class="d-flex justify-content-between small mt-2"><span><i class="bi bi-box-seam"></i> ${p.stock} dispo.</span><span class="text-${cls} fw-semibold"><i class="bi bi-clock"></i> ${left(p.seconds_left)}</span></div>
    ${p.reco_reasons && p.reco_reasons.length ? `<div class="small mt-2 text-muted"><span class="chip rule">règles</span> ${esc(p.reco_reasons.join(' · '))} (${p.reco_score}/100)</div>` : ''}
  </div></div></a></div>`;
}
const empty = m => `<div class="col-12"><div class="text-center text-muted py-4">${m}</div></div>`;

/* ---- Notifications temps réel (SSE <- Redis Pub/Sub) ---- */
const NTF = {reservation: ['bag-check', 'Nouvelle réservation', 'success'], reservation_ok: ['check-circle', 'Réservation confirmée', 'success'],
  new_product: ['basket', 'Nouveau surplus', 'success'], sold_out: ['x-octagon', 'Produit épuisé', 'secondary'], expired: ['alarm', 'Produit expiré', 'danger'],
  cancelled: ['x-circle', 'Réservation annulée', 'warning'], pickup: ['heart', 'Remise confirmée', 'success']};
function ntfHtml(n) {
  const [ic, title, c] = NTF[n.type] || ['bell', 'Notification', 'secondary'];
  return `<div class="ntf"><div class="ntf-ic bg-${c}"><i class="bi bi-${ic}"></i></div><div class="ntf-b"><div class="ntf-t">${title}</div><div class="ntf-m">${esc(n.message)}</div><div class="ntf-d">${fmtDate(n.ts)}</div></div></div>`;
}
function toastNotif(n) {
  const el = document.createElement('div'); el.className = 'ntf-toast shadow'; el.innerHTML = ntfHtml(n);
  $('#toasts').appendChild(el); setTimeout(() => el.remove(), 6000);
}
let unread = 0;
function setupNotifications() {
  if (!window.ME) return;
  $('#logout').onclick = async () => { await api('/logout', {method: 'POST'}); location.href = '/'; };
  $('#bell').addEventListener('show.bs.dropdown', async () => {
    unread = 0; $('#bell-n').classList.add('d-none');
    try { const d = await api('/notifications'); $('#notif-list').innerHTML = d.notifications.length ? d.notifications.map(n => `<div class="border-top">${ntfHtml(n)}</div>`).join('') : '<div class="text-muted px-2 py-2">Aucune notification.</div>'; } catch (e) {}
  });
  const es = new EventSource('/api/notifications/stream');
  es.onmessage = ev => {
    const n = JSON.parse(ev.data); toastNotif(n);
    unread++; const b = $('#bell-n'); b.textContent = unread; b.classList.remove('d-none');
    window.dispatchEvent(new CustomEvent('rb:notif', {detail: n}));
  };
}
const onLive = fn => window.addEventListener('rb:notif', () => setTimeout(fn, 150));

/* ================= Pages ================= */
const pages = {};

pages.landing = async () => {
  try {
    const s = await api('/stats');
    statCards($('#landing-stats'), [['Surplus disponibles', s.available, 'basket'], ['Unités sauvées', s.saved_units, 'heart'], ['Réservations', s.reservations, 'bag-check'], ['Commerçants actifs', s.active_merchants, 'shop']]);
  } catch (e) { fail(e); }
};

pages.auth = () => {
  const roleBox = () => { const m = $('#r-m').checked; $('#box-merchant').classList.toggle('d-none', !m); $('#box-client').classList.toggle('d-none', m); };
  $$('[name=role]').forEach(r => r.onchange = roleBox);
  $('#geo-me').onclick = () => navigator.geolocation ? navigator.geolocation.getCurrentPosition(p => { $('[name=lat]').value = p.coords.latitude.toFixed(5); $('[name=lon]').value = p.coords.longitude.toFixed(5); }, () => toast('Position indisponible', 'warning')) : 0;
  $('#f-login').onsubmit = async e => { e.preventDefault(); try { await api('/login', {method: 'POST', body: Object.fromEntries(new FormData(e.target))}); location.href = '/home'; } catch (x) { fail(x); } };
  $('#f-reg').onsubmit = async e => { e.preventDefault(); try { await api('/register', {method: 'POST', body: Object.fromEntries(new FormData(e.target))}); location.href = '/home'; } catch (x) { fail(x); } };
};

pages.dashboard = async () => {
  locLabel(); $('#loc-btn').onclick = () => askLocation(() => { locLabel(); load(); });
  async function load() {
    try {
      const [s, rec, urg] = await Promise.all([api('/stats'), api('/recommendations?' + posQS()), api('/products?sort=priority&limit=6&' + posQS())]);
      statCards($('#stat-cards'), [['Disponibles', s.available, 'basket'], ['Bientôt expirés (< 2 h)', s.near_expiry, 'alarm'], ['Unités réservées', s.reserved_units, 'bag-check'], ['Taux de réservation', s.reservation_rate + ' %', 'percent'], ['Unités sauvées', s.saved_units, 'heart']]);
      $('#reco').innerHTML = rec.products.length ? rec.products.map(p => productCard(p, 'col-md-6')).join('') : empty('Aucun produit disponible pour le moment.');
      $('#urgent').innerHTML = urg.products.length ? urg.products.map(p => productCard(p)).join('') : empty('Rien d\'urgent.');
      const c = s.charts.reserved_by_category, k = Object.keys(c);
      $('#ch-cat').classList.toggle('d-none', !k.length); $('#ch-cat-msg').classList.toggle('d-none', !!k.length);
      if (k.length) chart('ch-cat', 'doughnut', k, k.map(x => c[x]), 'Unités'); else if (charts['ch-cat']) { charts['ch-cat'].destroy(); delete charts['ch-cat']; }
    } catch (e) { fail(e); }
  }
  load(); onLive(load);
};

pages.explore = () => {
  const f = $('#f-filter'); locLabel();
  f.radius.oninput = () => $('#rad-v').textContent = f.radius.value;
  $('#loc-btn').onclick = () => askLocation(() => { locLabel(); load(); });
  $('#loc-clear').onclick = () => { setPos(null); locLabel(); load(); };
  let map, layer;
  if (typeof L !== 'undefined') {
    map = L.map('map').setView([36.0, 10.0], 6);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {maxZoom: 18, attribution: '© OpenStreetMap'}).addTo(map);
    layer = L.layerGroup().addTo(map);
  }
  async function load() {
    const q = new URLSearchParams(new FormData(f)); [...q.keys()].forEach(k => !q.get(k) && q.delete(k));
    const p = getPos(); if (p) { q.set('lat', p.lat); q.set('lon', p.lon); }
    if (q.get('sort') === 'distance' && !p && !q.get('city')) q.delete('sort');
    loading($('#results'));
    try {
      const d = await api('/products?' + q);
      $('#count').textContent = d.count + ' produit(s) disponible(s)';
      $('#results').innerHTML = d.products.length ? d.products.map(x => productCard(x, 'col-md-6')).join('') : empty('Aucun produit ne correspond. Élargissez le rayon ou changez de ville.');
      if (map) {
        layer.clearLayers(); const shops = {};
        d.products.forEach(x => (shops[x.merchant_id] = shops[x.merchant_id] || {...x, n: 0}).n++);
        const pts = Object.values(shops).map(s => { L.circleMarker([s.lat, s.lon], {radius: 9, color: '#14532d', fillColor: '#16a34a', fillOpacity: .85}).addTo(layer).bindPopup(`<b>${esc(s.shop_name)}</b><br>${s.n} produit(s)`); return [s.lat, s.lon]; });
        if (p) { L.circleMarker([p.lat, p.lon], {radius: 7, color: '#1d4ed8', fillColor: '#3b82f6', fillOpacity: 1}).addTo(layer).bindPopup('Vous'); pts.push([p.lat, p.lon]); }
        if (pts.length) map.fitBounds(pts, {maxZoom: 13, padding: [30, 30]});
      }
    } catch (e) { fail(e); $('#results').innerHTML = ''; }
  }
  f.onsubmit = e => { e.preventDefault(); const c = f.city.value; if (c && window.CITIES[c]) setPos(null); load(); };
  load(); onLive(load);
};

pages.product = () => {
  const id = location.pathname.split('/').pop();
  async function load() {
    try {
      const {product: p} = await api('/products/' + id), b = p.priority_breakdown;
      const canRes = ['available', 'reserved'].includes(p.display_status);
      const own = (window.ME && window.ME.role === 'merchant' && window.ME.id === p.merchant_id) ? '' : 'd-none';   // score + ML : réservés au commerçant propriétaire
      const side = own ? `<div class="card flat mb-3"><div class="card-body"><h6 class="section-title"><i class="bi bi-info-circle"></i> À savoir</h6><ul class="small mb-0"><li>À récupérer avant ${fmtDate(p.expires_at)} (reste ${left(p.seconds_left)}).</li><li>${p.stock <= 5 ? 'Stock limité : ' + p.stock + ' unité(s).' : p.stock + ' unités disponibles.'}</li><li>Vous économisez ${money(p.price_initial - p.price_offer)} par unité.</li></ul></div></div>` : '';
      const row = (n, k) => `<div class="mb-2"><div class="d-flex justify-content-between small"><span>${n} <span class="chip ${b[k].source === 'Machine Learning' ? 'ml' : 'rule'}">${b[k].source === 'Machine Learning' ? 'ML' : b[k].source.startsWith('neutre') ? 'neutre' : 'règle'}</span></span><span>${Math.round(b[k].value * 100)}% × poids ${b[k].weight}</span></div><div class="progress-bar-w"><div style="width:${b[k].value * 100}%"></div></div></div>`;
      $('#detail').innerHTML = `<div class="row g-4"><div class="col-lg-7"><div class="card flat"><div class="card-body p-4">
        <div class="d-flex gap-2 mb-2"><span class="chip">${esc(p.category)}</span>${badge(STATUS, p.display_status)}${p.demo ? '<span class="chip demo">démo</span>' : ''}</div>
        <h2>${esc(p.name)}</h2><p class="text-muted">${esc(p.description || 'Pas de description.')}</p>
        <div class="mb-3"><i class="bi bi-shop"></i> <b>${esc(p.shop_name)}</b> · ${esc(p.city)}</div>
        <div class="d-flex align-items-baseline gap-2 mb-3"><span class="price-new fs-3">${money(p.price_offer)}</span><span class="price-old">${money(p.price_initial)}</span><span class="badge text-bg-success">-${p.discount_pct}%</span></div>
        <div class="row small mb-3"><div class="col-4"><i class="bi bi-box-seam"></i> <b>${p.stock}</b> / ${p.initial_stock} unités</div><div class="col-4"><i class="bi bi-clock"></i> reste <b>${left(p.seconds_left)}</b></div><div class="col-4"><i class="bi bi-calendar-event"></i> avant ${fmtDate(p.expires_at)}</div></div>
        <div id="res-box"></div></div></div></div>
        <div class="col-lg-5">${side}<div class="card flat mb-3 ${own}"><div class="card-body"><h6 class="section-title">Score de priorité : ${p.priority.toFixed(1)} / 100</h6>${row('Urgence (délai)', 'urgency')}${row('Quantité restante', 'stock')}${row('Demande non couverte', 'demand')}</div></div>
        <div class="card flat ${own}"><div class="card-body"><h6 class="section-title">Demande estimée <span class="chip ml">ML</span></h6><div class="small">${esc(p.prediction_message || 'Aucune prédiction.')}</div><div class="small text-muted mt-2">Modèle entraîné sur données synthétiques.</div></div></div></div></div>`;
      const box = $('#res-box');
      if (!canRes) box.innerHTML = '<div class="alert alert-secondary mb-0">Ce produit n\'est plus disponible à la réservation.</div>';
      else if (!window.ME) box.innerHTML = '<a class="btn btn-rb" href="/login">Connectez-vous pour réserver</a>';
      else if (window.ME.role !== 'client') box.innerHTML = '<div class="alert alert-info mb-0">Connectez-vous avec un compte client pour réserver.</div>';
      else { box.innerHTML = `<form id="f-res" class="d-flex gap-2"><input type="number" class="form-control" style="max-width:110px" name="qty" min="1" max="${p.stock}" value="1"><button class="btn btn-rb"><i class="bi bi-bag-plus"></i> Réserver</button></form>`;
        $('#f-res').onsubmit = async e => { e.preventDefault(); const btn = e.target.querySelector('button'); btn.disabled = true;
          try { const r = await api('/reserve', {method: 'POST', body: {product_id: p.id, qty: e.target.qty.value}}); toast(`Réservation confirmée. Il reste ${r.reservation.remaining} unité(s).`); } catch (x) { fail(x); }
          btn.disabled = false; load(); }; }
    } catch (e) { $('#detail').innerHTML = `<div class="alert alert-danger">${esc(e.message)}</div>`; }
  }
  load(); onLive(load);
};

pages.merchant = () => {
  async function load() {
    try {
      const [pr, rs] = await Promise.all([api('/my/products'), api('/reservations')]);
      const P = pr.products, R = rs.reservations;
      statCards($('#stat-cards'), [['Produits publiés', P.length, 'box-seam'], ['Disponibles', P.filter(p => p.display_status === 'available' || p.display_status === 'reserved').length, 'basket'], ['Réservations à remettre', R.filter(r => r.status === 'reserved').length, 'hourglass-split'], ['Unités remises', R.filter(r => r.status === 'picked_up').reduce((a, r) => a + r.qty, 0), 'heart']]);
      $('#my-products').innerHTML = P.length ? P.map(p => `<tr><td><a href="/product/${p.id}">${esc(p.name)}</a> ${p.demo ? '<span class="chip demo">démo</span>' : ''}</td>
        <td><div class="input-group input-group-sm" style="width:120px"><input class="form-control stock-in" type="number" min="0" value="${p.stock}" data-id="${p.id}"><button class="btn btn-outline-rb stock-save" data-id="${p.id}" title="Mettre à jour le stock"><i class="bi bi-check2"></i></button></div></td>
        <td>${money(p.price_offer)} <span class="price-old">${money(p.price_initial)}</span></td><td>${fmtDate(p.expires_at)}</td><td>${badge(STATUS, p.display_status)}</td>
        <td class="text-end"><a class="btn btn-sm btn-outline-secondary" href="/merchant/add?id=${p.id}"><i class="bi bi-pencil"></i></a> <button class="btn btn-sm btn-outline-danger del" data-id="${p.id}"><i class="bi bi-trash"></i></button></td></tr>`).join('') : '<tr><td colspan="6" class="text-center text-muted py-4">Aucune publication. Publiez votre premier surplus !</td></tr>';
      $('#my-res').innerHTML = R.length ? R.map(r => `<tr><td>#${r.id}</td><td>${esc(r.client_name)}</td><td>${esc(r.product_name)}</td><td>${r.qty}</td><td>${badge(RES_STATUS, r.status)}</td><td class="text-end">${r.status === 'reserved' ? `<button class="btn btn-sm btn-rb conf" data-id="${r.id}"><i class="bi bi-check2-circle"></i> Remis</button>` : ''}</td></tr>`).join('') : '<tr><td colspan="6" class="text-center text-muted py-4">Aucune réservation.</td></tr>';
    } catch (e) { fail(e); }
  }
  document.addEventListener('click', async e => {
    const b = e.target.closest('button'); if (!b) return; const id = b.dataset.id;
    try {
      if (b.classList.contains('stock-save')) { await api('/products/' + id, {method: 'PUT', body: {stock: $(`.stock-in[data-id="${id}"]`).value}}); toast('Stock mis à jour.'); load(); }
      else if (b.classList.contains('del') && confirm('Supprimer cette publication ?')) { await api('/products/' + id, {method: 'DELETE'}); toast('Publication supprimée.'); load(); }
      else if (b.classList.contains('conf')) { await api(`/reservations/${id}/confirm`, {method: 'POST'}); toast('Remise confirmée.'); load(); }
    } catch (x) { fail(x); }
  });
  load(); onLive(load);
};

pages.add = async () => {
  const f = $('#f-product'), id = new URLSearchParams(location.search).get('id');
  const toLocal = e => { const d = new Date(e * 1000); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); };
  if (id) {
    $('#add-title').textContent = 'Modifier la publication'; $('#btn-save').textContent = 'Enregistrer';
    try { const {product: p} = await api('/products/' + id); ['name', 'category', 'description', 'stock', 'price_initial', 'price_offer'].forEach(k => f[k].value = p[k] ?? ''); f.expires_local.value = toLocal(p.expires_at); } catch (e) { fail(e); }
  } else f.expires_local.value = toLocal(Math.floor(Date.now() / 1000) + 4 * 3600);
  $('#btn-pred').onclick = async () => {
    try { const r = await api('/ai/predict', {method: 'POST', body: {category: f.category.value, quantity: f.stock.value, price_initial: f.price_initial.value, price_offer: f.price_offer.value}});
      $('#pred-out').innerHTML = (r.prediction.reliable ? '<span class="chip ml">ML</span> ' : '<span class="chip demo">non fiable</span> ') + esc(r.prediction.message); } catch (e) { fail(e); }
  };
  f.onsubmit = async e => {
    e.preventDefault(); const d = Object.fromEntries(new FormData(f));
    d.expires_at = Math.floor(new Date(d.expires_local).getTime() / 1000); delete d.expires_local;
    try { id ? await api('/products/' + id, {method: 'PUT', body: d}) : await api('/products', {method: 'POST', body: d}); toast('Enregistré.'); setTimeout(() => location.href = '/merchant', 600); } catch (x) { fail(x); }
  };
};

pages.reservations = () => {
  const merchant = window.ME.role === 'merchant';
  async function load() {
    try {
      const {reservations: R} = await api('/reservations');
      $('#res-body').innerHTML = R.length ? R.map(r => `<tr><td>#${r.id}</td><td><a href="/product/${r.product_id}">${esc(r.product_name)}</a></td><td>${esc(merchant ? r.client_name : r.shop_name)}</td><td>${r.qty}</td><td>${money(r.total)}</td><td>${fmtDate(r.created_at)}</td><td>${badge(RES_STATUS, r.status)}</td>
        <td class="text-end">${r.status === 'reserved' ? `${merchant ? `<button class="btn btn-sm btn-rb act" data-a="confirm" data-id="${r.id}">Remis</button> ` : ''}<button class="btn btn-sm btn-outline-danger act" data-a="cancel" data-id="${r.id}">Annuler</button>` : ''}</td></tr>`).join('') : '<tr><td colspan="8" class="text-center text-muted py-4">Aucune réservation pour le moment. <a href="/explore">Explorer les surplus</a></td></tr>';
    } catch (e) { fail(e); }
  }
  document.addEventListener('click', async e => {
    const b = e.target.closest('.act'); if (!b) return;
    try { await api(`/reservations/${b.dataset.id}/${b.dataset.a}`, {method: 'POST'}); toast(b.dataset.a === 'cancel' ? 'Réservation annulée, stock restitué.' : 'Remise confirmée.'); load(); } catch (x) { fail(x); }
  });
  load(); onLive(load);
};

pages.insights = () => {
  const evLabel = {product_published: ['Publication', 'success'], reservation_created: ['Réservation', 'primary'], reservation_cancelled: ['Annulation', 'warning'], pickup_confirmed: ['Récupération', 'success'], stock_depleted: ['Stock épuisé', 'dark'], product_expired: ['Expiré', 'danger'], product_updated: ['Modification', 'secondary'], product_deleted: ['Suppression', 'secondary']};
  async function load() {
    try {
      const tech = window.ME && window.ME.role === 'merchant';   // journal + Redis : visibles uniquement côté commerçant
      const [ins, st, ev, rv] = await Promise.all([api('/ai/insights'), api('/stats'), tech ? api('/events?count=12') : null, tech ? api('/redis/overview') : null]);
      const m = ins.model;
      $('#model-info').innerHTML = m.available ? `<div><b>${esc(m.algorithm)}</b></div><div>Échantillons d'entraînement : ${m.n_samples} <span class="chip demo">synthétiques</span></div><div>Erreur moyenne (MAE, jeu de test) : ${m.mae} unité(s) · R² = ${m.r2}</div><div class="text-muted mt-1">${esc(m.note)} Les scores de test valent pour ce jeu synthétique, pas pour le monde réel.</div>` : `<div class="alert alert-warning">${esc(m.message)}</div>`;
      if (m.available) chart('ch-imp', 'bar', m.importances.map(i => i.label), m.importances.map(i => i.importance), 'Importance des variables', '#16a34a', true);
      const bar = (v, w) => `<div class="progress-bar-w" style="width:80px"><div style="width:${v * 100}%"></div></div><span class="small text-muted">${Math.round(v * 100)}% × ${w}</span>`;
      $('#rank').innerHTML = ins.top_priority.length ? ins.top_priority.map(p => `<tr><td><a href="/product/${p.id}">${esc(p.name)}</a><div class="small text-muted">${esc(p.shop_name)}</div></td><td><b>${p.priority}</b></td><td>${bar(p.breakdown.urgency.value, p.breakdown.urgency.weight)}</td><td>${bar(p.breakdown.stock.value, p.breakdown.stock.weight)}</td><td>${bar(p.breakdown.demand.value, p.breakdown.demand.weight)} <span class="chip ${p.predicted_demand == null ? 'rule' : 'ml'}">${p.predicted_demand == null ? 'neutre' : 'ML ~' + p.predicted_demand}</span></td><td>${p.hours_left} h</td></tr>`).join('') : '<tr><td colspan="6" class="text-center text-muted py-3">Aucun produit disponible : tous ont expiré ou sont épuisés. Publiez un produit (compte commerçant) pour voir le classement.</td></tr>';
      const d = st.charts.reserved_by_day; chart('ch-day', 'bar', d.labels.map(x => x.slice(5)), d.values, 'Unités réservées');
      const sc = st.charts.stock_by_category; chart('ch-stock', 'bar', Object.keys(sc), Object.values(sc), 'Unités en stock', '#86efac');
      if (tech) $('#events').innerHTML = ev.events.length ? ev.events.map(e => { const [t, c] = evLabel[e.type] || [e.type, 'light']; return `<div class="d-flex gap-2 border-bottom py-1"><span class="badge text-bg-${c}">${t}</span><span class="text-muted">${e.product_id ? 'produit ' + e.product_id : ''} ${e.details.qty ? '· qté ' + e.details.qty : ''}</span><span class="ms-auto text-muted">${fmtDate(e.ts)}</span></div>`; }).join('') : '<div class="text-muted">Aucun événement.</div>';
      if (tech) $('#rv').textContent = `Redis ${rv.info.redis_version} · ${rv.info.keys} clés`;
      if (tech) $('#redis-cmds').innerHTML = rv.commands.map(c => `<div class="mb-2"><span class="chip">${c.structure}</span> <span class="cmd">${esc(c.cmd)}</span><pre class="redis mt-1">${esc(JSON.stringify(c.result, null, 1))}</pre></div>`).join('');
    } catch (e) { fail(e); }
  }
  $('#f-pred').onsubmit = async e => {
    e.preventDefault(); const d = Object.fromEntries(new FormData(e.target)); if (d.weekday === '') delete d.weekday; if (d.hour === '') delete d.hour;
    try { const {prediction: p} = await api('/ai/predict', {method: 'POST', body: d});
      $('#pred-res').innerHTML = p.reliable ? `<div class="alert alert-success mb-0"><span class="chip ml">ML</span> <b>${p.value} unité(s)</b> (${p.low}–${p.high}) · erreur moyenne du modèle ±${p.mae}<div class="small mt-1">${esc(p.message)}</div></div>` : `<div class="alert alert-warning mb-0"><i class="bi bi-exclamation-triangle"></i> ${esc(p.message)}</div>`; } catch (x) { fail(x); }
  };
  load(); onLive(load); $('#f-pred').requestSubmit();   // estimation d'exemple affichée dès l'ouverture
};

document.addEventListener('DOMContentLoaded', () => {
  setupNotifications();
  const link = $$('.navbar .nav-link').find(a => a.getAttribute('href') === location.pathname); link && link.classList.add('active');
  const fn = pages[document.body.dataset.page]; fn && fn();
});