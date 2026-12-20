// CS2 Market Bot – dashboard
let CUR = "SEK", RATE = 1, MARKETS = [], unseenHot = 0;
const charts = {};
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const api = (u, o) => fetch(u, o).then(r => r.json());
const post = (u, body) => api(u, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body || {})});
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const fmtNum = (v, dec) => v.toLocaleString("sv-SE", {maximumFractionDigits: dec, minimumFractionDigits: dec});
const moneyC = e => { if (e == null) return "–"; const v = e * RATE, a = Math.abs(v), sfx = CUR === "EUR" ? " €" : CUR === "USD" ? " $" : " kr";
  return (a >= 1e9 ? fmtNum(v / 1e9, 2) + "B" : a >= 1e6 ? fmtNum(v / 1e6, 1) + "M" : a >= 1e4 ? fmtNum(v / 1e3, 0) + "K" : fmtNum(v, CUR === "SEK" ? 0 : 2)) + sfx; };
// Prices show öre/cents like the markets do (e.g. 332,24 kr); whole numbers from 10 000 up to save space
const money = e => { if (e == null) return "–"; const v = e * RATE, d = Math.abs(v) < 10000 ? 2 : 0;
  return fmtNum(v, d) + (CUR === "EUR" ? " €" : CUR === "USD" ? " $" : " kr"); };
let BUYER_FEES = {};
const feeNote = src => BUYER_FEES[src] ? `incl. ${fmtNum(BUYER_FEES[src] * 100, 1)}% fee` : "final price";
const ago = ts => { const s = Date.now() / 1000 - ts; return s < 60 ? "just now" : s < 3600 ? Math.floor(s / 60) + " min ago" : s < 86400 ? Math.floor(s / 3600) + " h ago" : Math.floor(s / 86400) + " d ago"; };
const pct = v => v == null ? "–" : `<span class="${v >= 0 ? "up" : "down"}">${v > 0 ? "+" : ""}${v}%</span>`;
// Item pictures: the bot's downloaded copy first, Steam's image server second, else an error note.
const IMG_ERR = "Error: couldn't load image";
function imgTag(src, fb) {
  if (!src) return `<span class="imgerr">${IMG_ERR}</span>`;
  return `<img src="${esc(src)}"${fb ? ` data-fb="${esc(fb)}"` : ""} alt="" loading="lazy" onload="imgOk(this)" onerror="imgFail(this)">`;
}
function imgOk(el) { el.classList.add("ld"); el.parentElement?.classList.add("ok"); }
function imgFail(el) {
  const fb = el.dataset.fb;
  if (fb) { el.removeAttribute("data-fb"); el.src = fb; return; }
  const s = document.createElement("span"); s.className = "imgerr"; s.textContent = IMG_ERR; el.replaceWith(s);
}
const itemLink = n => `<span class="item" data-item="${esc(n)}" tabindex="0">${esc(n)}</span>`;
const SIGNAL = {uptrend: "Rising", downtrend: "Falling", stable: "Stable", volatile: "Volatile"};
const NAMES = {skinport: "Skinport", skinport_sales: "Skinport sales history", csfloat: "CSFloat", dmarket: "DMarket", steam: "Steam",
  waxpeer: "Waxpeer", marketcsgo: "Market.CSGO", whitemarket: "White.Market", csdeals: "CS.Deals", bitskins: "BitSkins", inventory: "Steam inventory", skinport_live: "Skinport live sales", steam_ref: "Steam prices (via CS.Deals)", telegram: "Telegram bot", catalog: "Item catalog", images: "Item images"};
const nm = s => NAMES[s] || s;
const COLORS = {skinport: "#e4ae39", csfloat: "#4b69ff", dmarket: "#5bbd72", steam: "#c4cbd6", waxpeer: "#8847ff", marketcsgo: "#eb4b4b", whitemarket: "#e8eaf0", csdeals: "#2fc4b2", bitskins: "#f2894b"};

// ---------------------------------------------------------------- CS2 rarity grades
const GRADES = [
  {min: 90, key: "gold", name: "Contraband", c: "#e4ae39"},
  {min: 75, key: "covert", name: "Covert", c: "#eb4b4b"},
  {min: 60, key: "classified", name: "Classified", c: "#d32ce6"},
  {min: 40, key: "restricted", name: "Restricted", c: "#8847ff"},
  {min: 0, key: "milspec", name: "Mil-Spec", c: "#4b69ff"},
];
const grade = s => GRADES.find(g => (s || 0) >= g.min);
function ring(score, parts, label = true) {
  if (score == null) return "–";
  const g = grade(score), off = 94.25 * (1 - Math.min(100, score) / 100);
  const tip = parts ? Object.entries(parts).map(([k, v]) => `${k}: ${v}`).join("\n") : "";
  return `<div class="grade" style="--c:${g.c}" title="${esc(g.name + " grade\n" + tip)}">
    <div class="ring"><svg viewBox="0 0 38 38"><circle class="bg" cx="19" cy="19" r="15"/><circle class="v" cx="19" cy="19" r="15" style="--off:${off}"/></svg><b>${Math.round(score)}</b></div>
    ${label ? `<small>${g.name}</small>` : ""}</div>`;
}
const wear = f => f == null ? "" : `<div class="wearline"><div class="wear"><i></i><i></i><i></i><i></i><i></i><em style="--f:${Math.min(100, f * 100)}%"></em></div>${(+f).toFixed(5)}</div>`;
const meter = v => `<div class="meter" title="${v}/100"><i style="--w:${Math.max(2, v || 0)}%"></i></div>`;

// ---------------------------------------------------------------- small UI helpers
function countUp(el, to, fmt) {
  const from = +el.dataset.v || 0; el.dataset.v = to;
  if (REDUCED || from === to) { el.innerHTML = fmt(to); return; }
  const t0 = performance.now(), d = 700;
  const step = t => { const k = Math.min(1, (t - t0) / d), e = 1 - Math.pow(1 - k, 3);
    el.innerHTML = fmt(from + (to - from) * e); if (k < 1) requestAnimationFrame(step); else el.innerHTML = fmt(to); };
  requestAnimationFrame(step);
}
function kpis(box, list) {      // list: [label, number|null, formatter]
  if (box.children.length !== list.length)
    box.innerHTML = list.map(([k]) => `<div class="kpi"><span>${k}</span><b>–</b></div>`).join("");
  list.forEach(([k, v, fmt], i) => {
    const b = box.children[i].querySelector("b"); box.children[i].querySelector("span").textContent = k;
    if (typeof v === "number") countUp(b, v, fmt || (x => fmtNum(Math.round(x), 0))); else b.innerHTML = v ?? "–";
  });
}
const skeleton = (tb, cols, rows = 6) => tb.innerHTML = Array.from({length: rows}, () =>
  `<tr class="sk">${Array.from({length: cols}, (_, i) => `<td><span style="width:${[40, 85, 60, 50, 55, 45, 50, 70, 30][i % 9]}%"></span></td>`).join("")}</tr>`).join("");
const empty = (cols, title, text) => `<tr><td colspan="${cols}" class="empty"><b>${title}</b>${text}</td></tr>`;

function toast({title, text = "", color, ms = 7000, onclick}) {
  const t = document.createElement("div");
  t.className = "toast"; t.style.setProperty("--c", color || "var(--blue)"); t.style.setProperty("--t", ms + "ms");
  t.innerHTML = `<b>${title}</b><span>${text}</span><i class="tbar"></i>`;
  const close = () => { t.classList.add("out"); setTimeout(() => t.remove(), 300); };
  t.close = close;
  t.onclick = () => { onclick && onclick(); close(); };
  $("#toasts").prepend(t); t.timer = setTimeout(close, ms);
  while ($("#toasts").children.length > 3) $("#toasts").lastChild.remove();
  return t;
}
// hot deals arriving together are grouped into one toast instead of a pile
let tq = [], tqTimer, liveT = null;
function queueToast(d) {
  tq.push(d); clearTimeout(tqTimer);
  tqTimer = setTimeout(() => {
    const batch = tq; tq = [];
    const best = batch.reduce((a, b) => (b.score > a.score ? b : a)), g = grade(best.score);
    if (liveT && liveT.isConnected && !liveT.classList.contains("out")) {     // grow the existing toast
      liveT.n += batch.length; if (best.score > liveT.best.score) liveT.best = best;
      const bg = grade(liveT.best.score);
      liveT.style.setProperty("--c", bg.c);
      liveT.querySelector("b").textContent = `${liveT.n} hot deals`;
      liveT.querySelector("span").textContent = `Best: ${liveT.best.item}, ${liveT.best.discount_pct}% under (${bg.name}).`;
      const bar = liveT.querySelector(".tbar"); bar.style.animation = "none"; bar.offsetWidth; bar.style.animation = "";
      clearTimeout(liveT.timer); liveT.timer = setTimeout(() => liveT.close(), 15000);
      liveT.onclick = () => { showTab("deals"); liveT.close(); };
      liveT.classList.remove("bumped"); liveT.offsetWidth; liveT.classList.add("bumped");
      return;
    }
    if (batch.length === 1)
      liveT = toast({title: esc(best.item), text: `${money(best.price_eur)} on ${esc(nm(best.source))}, ${best.discount_pct}% under. ${g.name} grade.`, color: g.c, ms: 15000, onclick: () => openItem(best.item)});
    else
      liveT = toast({title: `${batch.length} hot deals`, text: `Best: ${esc(best.item)}, ${best.discount_pct}% under (${g.name}).`, color: g.c, ms: 15000, onclick: () => showTab("deals")});
    liveT.n = batch.length; liveT.best = best;
  }, 1200);
}
function feed(html) {
  const f = $("#sbFeed"); f.innerHTML = html; f.classList.remove("tick"); f.offsetWidth; f.classList.add("tick");
}
function beep(gold) { try { const a = new AudioContext(), o = a.createOscillator(), g = a.createGain(); o.connect(g); g.connect(a.destination);
  o.type = "triangle"; g.gain.value = .12; o.frequency.value = 660; o.start();
  setTimeout(() => o.frequency.value = 990, 110); if (gold) setTimeout(() => o.frequency.value = 1320, 220);
  g.gain.setTargetAtTime(0, a.currentTime + (gold ? .32 : .22), .05); setTimeout(() => o.stop(), 600); } catch (e) {} }

const chartBase = () => ({maintainAspectRatio: false, animation: REDUCED ? false : {duration: 700, easing: "easeOutCubic"},
  interaction: {mode: "nearest", intersect: false},
  scales: {x: {type: "time", ticks: {color: "#8b94a5", font: {family: "Geist"}}, grid: {color: "#222a36"}},
           y: {ticks: {color: "#8b94a5", font: {family: "Geist"}}, grid: {color: "#222a36"}}},
  plugins: {legend: {labels: {color: "#e7eaf0", boxWidth: 10, boxHeight: 10, useBorderRadius: true, borderRadius: 2, font: {family: "Geist", size: 13}}},
            tooltip: {backgroundColor: "#1e2530", borderColor: "#333d4e", borderWidth: 1, titleFont: {family: "Geist"}, bodyFont: {family: "Geist"}}}});
function mkChart(id, cfg) { if (charts[id]) charts[id].destroy(); if (!window.Chart || !document.getElementById(id)) return; charts[id] = new Chart(document.getElementById(id), cfg); }

// ---------------------------------------------------------------- navigation
const LOADERS = {};
// TV mode (/tv): the mini PC's own screen shows only Live sales, big and hands-free
const TV = location.pathname.replace(/\/$/, "") === "/tv" || new URLSearchParams(location.search).has("tv");
if (TV) document.body.classList.add("tv");
$$("#nav button").forEach(b => b.onclick = () => showTab(b.dataset.tab));
function moveInd() { const on = $("#nav button.on"), ind = $("#navInd"); if (!on) { ind.style.width = 0; return; } ind.style.left = on.offsetLeft + 8 + "px"; ind.style.width = on.offsetWidth - 16 + "px"; }
function showTab(t) {
  $$("#nav button").forEach(x => x.classList.toggle("on", x.dataset.tab === t));
  moveInd();
  $$("main>section").forEach(s => s.classList.add("hidden"));
  const v = $("#tab-" + t); v.classList.remove("hidden");
  v.style.animation = "none"; v.offsetHeight; v.style.animation = "";
  history.replaceState(null, "", "#" + t);
  if (t === "deals") { unseenHot = 0; badge(); }
  $("#main").scrollTop = 0;
  LOADERS[t] && LOADERS[t]();
}
function badge() { const e = $("#navDealCount"); e.textContent = unseenHot || ""; e.classList.toggle("show", unseenHot > 0); }
function seg(box, onchange) {
  const ind = document.createElement("span"); ind.className = "pill-ind"; box.prepend(ind);
  const place = () => { const on = box.querySelector("button.on"); ind.style.left = on.offsetLeft + "px"; ind.style.width = on.offsetWidth + "px"; };
  box.querySelectorAll("button").forEach(b => b.onclick = () => { box.querySelectorAll("button").forEach(x => x.classList.toggle("on", x === b)); place(); onchange(b.dataset.v); });
  requestAnimationFrame(place); window.addEventListener("resize", place);
}
document.addEventListener("click", e => { const t = e.target.closest(".item"); if (t) openItem(t.dataset.item); });
document.addEventListener("keydown", e => { if (e.key === "Enter" && e.target.classList.contains("item")) openItem(e.target.dataset.item); if (e.key === "Escape") closeModal(); });
$("#modal").onclick = e => { if (e.target.id === "modal") closeModal(); };
function closeModal() { $("#modal").classList.remove("open"); }

// ---------------------------------------------------------------- live websocket
let wsDelay = 1000;
function connectWS() {
  const ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/ws");
  ws.onopen = () => { $("#liveDot").classList.add("on"); $("#liveTxt").textContent = "Live"; wsDelay = 1000; };
  ws.onclose = () => { $("#liveDot").classList.remove("on"); $("#liveTxt").textContent = "Reconnecting"; setTimeout(connectWS, wsDelay = Math.min(wsDelay * 2, 30000)); };
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.type === "deal") onLiveDeal(m.deal);
    if (m.type === "sales" && window.onLiveSales) window.onLiveSales(m.sales);
    if (m.type === "status") feed(m.error ? `<b>${esc(nm(m.source))}</b> failed: ${esc(m.error.slice(0, 70))}` :
      `<b>${esc(nm(m.source))}</b> updated, ${fmtNum(m.items ?? 0, 0)} offers${m.new_deals ? `, ${m.new_deals} new deals` : ""}`);
  };
}
function onLiveDeal(d) {
  const g = grade(d.score);
  if (d.hot) {
    if ($("#fSound").checked) beep(g.key === "gold");
    if (document.hidden) document.title = "Hot deal: " + d.item;
    if ($("#tab-deals").classList.contains("hidden")) { unseenHot++; badge(); }
  }
  if (d.hot) queueToast(d);
  if (!$("#tab-deals").classList.contains("hidden") && dealMatches(d)) {
    const tb = $("#dealRows");
    if (tb.querySelector(".empty")) tb.innerHTML = "";
    tb.insertAdjacentHTML("afterbegin", dealRow(d, true));
    const row = tb.firstElementChild; setTimeout(() => row && row.classList.remove("reveal"), 3000);
    while (tb.children.length > 400) tb.lastChild.remove();
  }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) document.title = "CS2 Market Bot"; });

// ---------------------------------------------------------------- deals
function dealMatches(d) {
  return (!$("#fKind").value || d.kind === $("#fKind").value) && (!$("#fSource").value || d.source === $("#fSource").value)
    && (!$("#fHot").checked || d.hot) && (d.score || 0) >= +$("#fScore").value;
}
const KIND = {underpriced: "Underpriced", arbitrage: "Arbitrage", rare_pattern: "Rare pattern"};
function dealRow(d, isNew) {
  const g = grade(d.score), chips = [];
  if (d.seed != null) chips.push(`<span class="chip ${d.kind === "rare_pattern" ? "pat" : ""}">Pattern ${d.seed}</span>`);
  if (d.phase) chips.push(`<span class="chip">${esc(d.phase)}</span>`);
  if (d.forecast_pct != null) chips.push(`<span class="chip">7-day ${d.forecast_pct > 0 ? "+" : ""}${d.forecast_pct}%</span>`);
  const cls = ["deal", g.key === "gold" || g.key === "covert" ? g.key : "", isNew ? "reveal" : ""].join(" ");
  return `<tr class="${cls}" id="deal-${d.id}">
    <td>${ring(d.score, d.score_parts)}</td>
    <td>${itemLink(d.item)}<span class="sub"><span class="kind ${d.kind}">${KIND[d.kind] || d.kind}</span>, ${ago(d.ts)}</span>${wear(d.float)}<div>${chips.join("")}</div></td>
    <td>${esc(nm(d.source))}</td>
    <td class="n"><span class="price cheap">${money(d.price_eur)}</span></td>
    <td class="n">${money(d.ref_eur)}</td>
    <td class="n"><span class="price">${d.discount_pct}%</span></td>
    <td class="n ${d.profit_eur >= 0 ? "up" : "down"}">${money(d.profit_eur)}</td>
    <td class="why hide-m">${esc(d.basis || "")}${d.details ? "<br>" + esc(d.details) : ""}</td>
    <td class="acts">${d.url ? `<a href="${esc(d.url)}" target="_blank" rel="noopener">Open listing</a>` : ""}<button class="ghost" title="Log this as a buy in your portfolio" onclick="bought(${d.id},this)">I bought it</button>
      <button class="ghost" title="Hide this deal" aria-label="Hide" onclick="dismiss(${d.id})">✕</button></td></tr>`;
}
LOADERS.deals = async function () {
  const tb = $("#dealRows");
  if (!tb.children.length) skeleton(tb, 9);
  const p = new URLSearchParams({kind: $("#fKind").value, source: $("#fSource").value, hours: $("#fHours").value,
    hot: $("#fHot").checked ? 1 : 0, min_score: $("#fScore").value, sort: $("#fSort").value});
  const [rows, an] = await Promise.all([api("/api/deals?" + p), api("/api/analytics")]);
  const t = an.totals;
  kpis($("#dealStats"), [["Deals in the last 24 h", t.deals_24h], ["Hot deals", t.hot_deals], ["Deals logged", t.deals_logged],
    ["Items priced", t.items_tracked], ["Listings with float", t.listings], ["Days of history", t.days_of_data]]);
  tb.innerHTML = rows.map(d => dealRow(d)).join("") ||
    empty(9, "No deals match yet", "The first scan needs a few minutes of sales data before prices can be judged.");
};
async function dismiss(id) { const r = $("#deal-" + id); if (r) { r.classList.add("gone"); setTimeout(() => r.remove(), 350); } post(`/api/deals/${id}/dismiss`); }
async function bought(id, btn) { await post(`/api/deals/${id}/bought`); btn.textContent = "Logged ✓"; btn.classList.add("done"); btn.disabled = true; toast({title: "Logged in your portfolio", color: "var(--up)", ms: 3500}); }
seg($("#segKind"), v => { $("#fKind").value = v; LOADERS.deals(); });
["#fSource", "#fHours", "#fHot", "#fSort"].forEach(s => $(s).onchange = LOADERS.deals);
$("#fScore").oninput = () => $("#fScoreV").textContent = $("#fScore").value;
$("#fScore").onchange = LOADERS.deals;
$("#grades").innerHTML = [...GRADES].reverse().map(g => `<span style="--c:${g.c}"><i></i>${g.name} ${g.min}+</span>`).join("");

// ---------------------------------------------------------------- heatmap
function squarify(vals, x, y, w, h) {
  const total = vals.reduce((a, b) => a + b, 0) || 1, area = vals.map(v => v * w * h / total), out = [];
  let row = [], i = 0;
  const worst = (r, len) => { const s = r.reduce((a, b) => a + b, 0), mx = Math.max(...r), mn = Math.min(...r); return Math.max(len * len * mx / (s * s), s * s / (len * len * mn)); };
  const layout = r => { const s = r.reduce((a, b) => a + b, 0);
    if (w >= h) { const cw = s / h; let cy = y; r.forEach(a => { out.push({x, y: cy, w: cw, h: a / cw}); cy += a / cw; }); x += cw; w -= cw; }
    else { const ch = s / w; let cx = x; r.forEach(a => { out.push({x: cx, y, w: a / ch, h: ch}); cx += a / ch; }); y += ch; h -= ch; } };
  while (i < area.length) { const len = Math.min(w, h);
    if (!row.length || worst([...row, area[i]], len) <= worst(row, len)) row.push(area[i++]); else { layout(row); row = []; } }
  if (row.length) layout(row);
  return out;
}
const WEAR_ABBR = {"Factory New": "FN", "Minimal Wear": "MW", "Field-Tested": "FT", "Well-Worn": "WW", "Battle-Scarred": "BS"};
const shortName = n => n.replace(/^★ /, "").replace(/ \((Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)\)/, (m, w) => " " + WEAR_ABBR[w]);
function heatColor(c) {
  const t = Math.max(-1, Math.min(1, (c || 0) / 10)), base = [42, 49, 60], g = [47, 138, 78], r = [155, 44, 44];
  const to = t >= 0 ? g : r, k = Math.abs(t);
  return `rgb(${base.map((v, i) => Math.round(v + (to[i] - v) * k)).join(",")})`;
}
LOADERS.heatmap = async function () {
  const cats = (await api("/api/heatmap")).filter(c => c.turnover > 0);
  const box = $("#heat"), W = box.clientWidth, H = box.clientHeight;
  if (!cats.length) { box.innerHTML = `<div class="empty"><b>No sales data yet</b>The heatmap fills in after the first Skinport sales download.</div>`; return; }
  const rects = squarify(cats.map(c => c.turnover), 0, 0, W, H);
  let n = 0;
  box.innerHTML = cats.map((c, ci) => {
    const R = rects[ci], pad = 20;
    const inner = squarify(c.items.map(i => i.turnover), 0, pad, R.w, Math.max(1, R.h - pad));
    return `<div class="hcat" style="left:${R.x}px;top:${R.y}px;width:${R.w}px;height:${R.h}px;background:${heatColor(c.change_pct)}">
      <div class="lbl">${esc(c.category)} ${c.change_pct > 0 ? "+" : ""}${c.change_pct}%</div>
      ${c.items.map((it, k) => { const r = inner[k]; if (!r) return ""; const big = r.w > 74 && r.h > 34;
        return `<div class="hit item" data-item="${esc(it.item)}" title="${esc(it.item)}\n${money(it.median_24h)}, ${it.change_pct}% today, ${it.volume_7d} sold this week"
          style="left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px;background:${heatColor(it.change_pct)};--d:${Math.min(900, (n++) * 6)}ms">
          ${big ? `${esc(shortName(it.item))}<br><b>${it.change_pct > 0 ? "+" : ""}${it.change_pct}%</b>` : ""}</div>`; }).join("")}
    </div>`;
  }).join("");
};
let rsz; window.addEventListener("resize", () => { clearTimeout(rsz); rsz = setTimeout(() => { moveInd(); if (!$("#tab-heatmap").classList.contains("hidden")) LOADERS.heatmap(); }, 200); });

// ---------------------------------------------------------------- analytics
LOADERS.analytics = async function () {
  const a = await api("/api/analytics"), t = a.totals;
  kpis($("#anTotals"), [["Items priced", t.items_tracked], ["Deals logged", t.deals_logged], ["Hot deals", t.hot_deals], ["Logged for backtests", t.candidates], ["Days of history", t.days_of_data]]);
  const tr = r => `<tr><td>${itemLink(r.item)}</td><td class="n">${money(r.median_24h)}</td><td class="n">${pct(r.change_pct)}</td><td class="n mute small">${r.volume_7d} sold</td></tr>`;
  const w = `<tr><td class="empty">Waiting for sales data</td></tr>`;
  $("#anUp").innerHTML = a.risers.map(tr).join("") || w; $("#anDown").innerHTML = a.fallers.map(tr).join("") || w; $("#anVol").innerHTML = a.most_traded.map(tr).join("") || w;
  $("#anSrc").innerHTML = a.deals_by_source.map(s => `<tr><td>${nm(s.source)}</td><td class="n">${s.n}</td><td class="n">${s.avg_disc}%</td><td class="n">${s.avg_score ?? "–"}</td></tr>`).join("") || `<tr><td class="empty" colspan="4">No deals yet</td></tr>`;
  const base = chartBase();
  mkChart("anKind", {type: "bar", data: {labels: a.deals_by_kind.map(k => KIND[k.kind] || k.kind), datasets: [{data: a.deals_by_kind.map(k => k.n), backgroundColor: ["#5bbd72", "#4b69ff", "#d32ce6"], borderRadius: 4}]},
    options: {...base, indexAxis: "y", plugins: {legend: {display: false}, tooltip: base.plugins.tooltip}, scales: {x: {ticks: base.scales.x.ticks, grid: base.scales.x.grid}, y: {ticks: {color: "#e7eaf0", font: {family: "Geist", size: 14}}, grid: {display: false}}}}});
};

// ---------------------------------------------------------------- portfolio
const signedMoney = v => `<span class="${v >= 0 ? "up" : "down"}">${v > 0 ? "+" : ""}${money(v)}</span>`;
LOADERS.portfolio = async function () {
  skeleton($("#hOpen"), 8, 2);
  const p = await api("/api/portfolio");
  kpis($("#pfStats"), [["Inventory value", p.inventory_total, money], ["After selling fees", p.inventory_after_fee, money], ["Items", p.inventory_count],
    ["Open trades", p.open_value, money], ["Unrealized P&L", p.unrealized, signedMoney], ["Realized P&L", p.realized, signedMoney]]);
  mkChart("pfChart", {type: "line", data: {datasets: [
    {label: "Steam inventory", data: p.history.map(h => ({x: h.day, y: h.inventory_eur * RATE})), borderColor: "#e4ae39", backgroundColor: "rgba(228,174,57,.12)", fill: true, tension: .25, pointRadius: 0, borderWidth: 2},
    {label: "Open trades", data: p.history.map(h => ({x: h.day, y: h.holdings_eur * RATE})), borderColor: "#4b69ff", tension: .25, pointRadius: 0, borderWidth: 2}]}, options: chartBase()});
  $("#hOpen").innerHTML = p.open.map(h => `<tr><td>${itemLink(h.item)}<span class="sub">${new Date(h.buy_ts * 1000).toLocaleDateString("sv-SE")}${h.note ? ", " + esc(h.note) : ""}</span></td>
    <td class="n">${h.qty}</td><td class="n">${money(h.buy_price_eur)}</td><td class="n">${money(h.fair)}</td>
    <td class="n">${signedMoney(h.profit)}</td><td class="n">${pct(h.roi)}</td><td>${esc(h.buy_market || "")}</td>
    <td class="acts"><button class="ghost" onclick="sellHolding(${h.id})">Mark sold</button> <button class="ghost" aria-label="Delete" onclick="delHolding(${h.id})">✕</button></td></tr>`).join("")
    || empty(8, "No open trades", "Log a buy above, or press “I bought it” on any deal.");
  $("#hClosed").innerHTML = p.closed.map(h => `<tr><td>${itemLink(h.item)}</td><td class="n">${money(h.buy_price_eur)}</td><td class="n">${money(h.sell_price_eur)}</td>
    <td class="n">${signedMoney(h.profit)}</td><td class="n">${pct(h.roi)}</td><td class="acts"><button class="ghost" aria-label="Delete" onclick="delHolding(${h.id})">✕</button></td></tr>`).join("")
    || empty(6, "No closed trades", "Mark an open trade as sold to see its profit here.");
  $("#invInfo").textContent = !p.steam_id_set ? "Add portfolio.steam_id64 in config.yaml to track it" : p.inventory_updated ? "updated " + ago(p.inventory_updated) : "loading";
  $("#invRows").innerHTML = p.inventory.map(r => `<tr><td>${itemLink(r.item)}${r.tradable < r.qty ? ` <span class="chip">${r.qty - r.tradable} trade-locked</span>` : ""}</td>
    <td class="n">${r.qty}</td><td class="n">${money(r.fair)}</td><td class="n">${money(r.cheapest)}<span class="sub">${r.cheapest_source || ""}</span></td>
    <td class="n">${money(r.steam)}</td><td class="n"><span class="price">${money(r.value)}</span></td></tr>`).join("") || empty(6, "Inventory is empty", "Or it's private. Set it to public in Steam's privacy settings.");
};
$("#hAdd").onclick = async () => {
  const item = $("#hItem").value.trim(), price = parseFloat($("#hPrice").value);
  if (!item || !(price > 0)) return toast({title: "Add an item name and a price", color: "var(--down)", ms: 3500});
  await post("/api/portfolio/holdings", {item, price, qty: +$("#hQty").value || 1, market: $("#hMarket").value});
  $("#hItem").value = ""; $("#hPrice").value = ""; toast({title: "Buy logged", text: esc(item), color: "var(--up)", ms: 3500}); LOADERS.portfolio();
};
async function sellHolding(id) {
  const v = prompt(`Sold for how much each (${CUR})?`); if (!v) return;
  const m = prompt("Sold on which market?", "skinport") || "skinport";
  await post(`/api/portfolio/holdings/${id}/sell`, {price: parseFloat(v.replace(",", ".")), market: m}); toast({title: "Marked as sold", color: "var(--up)", ms: 3500}); LOADERS.portfolio();
}
async function delHolding(id) { if (!confirm("Delete this trade from your log?")) return; await api(`/api/portfolio/holdings/${id}`, {method: "DELETE"}); LOADERS.portfolio(); }

// ---------------------------------------------------------------- backtest
async function runBacktest() {
  const p = new URLSearchParams({min_discount: $("#bDisc").value, min_score: $("#bScore").value, hold_days: $("#bHold").value, sell_market: $("#bSell").value, source: $("#bSrc").value});
  const [r, g] = await Promise.all([api("/api/backtest?" + p), api(`/api/backtest/grid?hold_days=${$("#bHold").value}&sell_market=${$("#bSell").value}`)]);
  const s = r.summary;
  $("#bInfo").innerHTML = `Buys every logged listing that matched your rules and sells it ${r.params.hold_days} days later at that day's median sale price, minus the ${Math.round(r.params.fee * 100)}% fee. Based on ${r.data_days} days of prices.` +
    (s.trades ? "" : ` <span class="down">Not enough data yet: a ${r.params.hold_days}-day test needs ${r.params.hold_days + 1} days of running.</span>`);
  const pctFmt = x => pct(Math.round(x * 100) / 100);
  kpis($("#bStats"), [["Trades", s.trades || 0], ["Win rate", s.win_rate ?? null, x => fmtNum(x, 1) + "%"], ["Average ROI", s.avg_roi ?? null, pctFmt],
    ["Median ROI", s.median_roi ?? null, pctFmt], ["Total profit", s.total_profit ?? null, signedMoney], ["Capital used", s.invested ?? null, money]]);
  mkChart("bChart", {type: "line", data: {datasets: [{label: "Cumulative profit", data: r.equity.map(([d, v]) => ({x: d, y: v * RATE})), borderColor: "#5bbd72", backgroundColor: "rgba(91,189,114,.12)", fill: true, tension: .2, pointRadius: 0, borderWidth: 2}]}, options: chartBase()});
  let n = 0;
  const cell = c => { if (!c.trades) return `<td class="mute">–</td>`; const v = c.avg_roi, k = Math.max(-1, Math.min(1, v / 15));
    return `<td style="--d:${(n++) * 18}ms;background:${k >= 0 ? `rgba(47,138,78,${.15 + k * .65})` : `rgba(155,44,44,${.15 - k * .65})`}" title="${c.trades} trades, ${c.win_rate}% won">${v > 0 ? "+" : ""}${v}%<small>${c.trades} trades</small></td>`; };
  $("#bGrid").innerHTML = `<table class="gridtbl"><thead><tr><th>Gap at least</th>${g.scores.map(x => `<th>Score ${x}+</th>`).join("")}</tr></thead>
    <tbody>${g.rows.map(row => `<tr><th>${row.min_discount}%</th>${row.cells.map(cell).join("")}</tr>`).join("")}</tbody></table>
    <p class="small mute">Pick a cell with good ROI and plenty of trades, then use those numbers in config.yaml.</p>`;
  const tr = t => `<tr><td>${itemLink(t.item)}<span class="sub">${t.day}, bought on ${esc(t.source)}</span></td><td class="n">${money(t.price)} to ${money(t.exit_price)}</td><td class="n">${pct(t.roi)}</td></tr>`;
  $("#bBest").innerHTML = r.best.map(tr).join("") || `<tr><td class="empty">No trades yet</td></tr>`;
  $("#bWorst").innerHTML = r.worst.map(tr).join("") || `<tr><td class="empty">No trades yet</td></tr>`;
}
LOADERS.backtest = runBacktest; $("#bRun").onclick = runBacktest;

// ---------------------------------------------------------------- watchlist
LOADERS.watch = async function () {
  const tb = $("#wRows"); skeleton(tb, 7, 4);
  const rows = await api("/api/cheapest");
  const fcs = await Promise.all(rows.map(r => api("/api/forecast?name=" + encodeURIComponent(r.item))));
  tb.innerHTML = rows.map((r, i) => { const f = fcs[i].analysis;
    return `<tr><td>${itemLink(r.item)}</td><td>${r.cheapest ? nm(r.cheapest.source) : "–"}</td><td class="n cheap">${r.cheapest ? money(r.cheapest.price_eur) : "–"}</td>
    <td>${SIGNAL[f.signal] || "–"}<span class="sub">${f.trend_pct_week != null ? (f.trend_pct_week > 0 ? "+" : "") + f.trend_pct_week + "% a week" : ""}</span></td>
    <td class="n">${money(f.forecast_7d)}<span class="sub">${f.forecast_pct != null ? pct(f.forecast_pct) : ""}</span></td>
    <td>${meter(f.liquidity)}</td>
    <td class="acts"><button class="ghost" data-del="${esc(r.item)}">Remove</button></td></tr>`; }).join("") || empty(7, "Your watchlist is empty", "Add items above to track them on every market.");
  $$("[data-del]").forEach(b => b.onclick = async () => { const tr = b.closest("tr"); tr.classList.add("gone");
    await api("/api/watchlist?name=" + encodeURIComponent(b.dataset.del), {method: "DELETE"}); setTimeout(() => tr.remove(), 350); });
};
$("#wBtn").onclick = async () => { const v = $("#wAdd").value.trim(); if (!v) return; await post("/api/watchlist", {item: v}); $("#wAdd").value = ""; toast({title: "Added to watchlist", text: esc(v), color: "var(--blue)", ms: 3500}); LOADERS.watch(); };
let sugT;
const suggest = el => () => { clearTimeout(sugT); sugT = setTimeout(async () => { const v = el.value; if (v.length < 3) return;
  const s = await api("/api/suggest?q=" + encodeURIComponent(v)); $("#wSug").innerHTML = s.map(x => `<option value="${esc(x)}">`).join(""); }, 250); };
$("#wAdd").oninput = suggest($("#wAdd")); $("#hItem").oninput = suggest($("#hItem"));

// ---------------------------------------------------------------- status
async function loadImages() {
  const m = await api("/api/images");
  const total = m.total || m.files, pctDone = total ? Math.round(m.files / total * 100) : 0;
  $("#imgBar").style.width = (total ? Math.max(2, pctDone) : 0) + "%";
  $("#imgBar").parentElement.classList.toggle("run", !!m.running);
  $("#imgTxt").textContent = !m.enabled ? "Image import is turned off in config.yaml (sources.images)." :
    m.running ? `Importing: ${fmtNum(m.files, 0)} of ${fmtNum(total, 0)} images (${m.mb} MB)${m.failed ? `, ${m.failed} failed so far` : ""}` :
    total ? `${fmtNum(m.files, 0)} of ${fmtNum(total, 0)} images stored on this PC (${m.mb} MB, ${m.size} px). New skins are fetched after each daily catalog update.`
          : "Waiting for the item catalog to download (about a minute after start).";
  $("#imgBtn").disabled = !!m.running;
  $("#imgBtn").textContent = m.running ? "Importing…" : "Check for new images";
  return m;
}
$("#imgBtn").onclick = async () => { const r = await post("/api/images/refresh"); toast({title: r.ok ? "Image import started" : r.msg, color: "var(--blue)", ms: 3000}); loadImages(); };
LOADERS.status = async function () {
  loadImages();
  const s = await api("/api/status");
  $("#stRows").innerHTML = s.map((r, i) => { const ok = r.last_ok && Date.now() / 1000 - r.last_ok < 7200, failing = r.last_error_ts > (r.last_ok || 0);
    const waiting = failing && /API key|key pair|slow down|rate limit|limiting|reconnecting|Connecting|trying again/i.test(r.last_error || "");
    return `<div class="src" style="--d:${i * 40}ms"><header>${esc(nm(r.source))}<span class="dot ${ok && !failing ? "on" : waiting ? "wait" : ""}" title="${waiting ? "Waiting – fixes itself" : ""}"></span></header>
      <p>${r.last_ok ? "Last update " + ago(r.last_ok) : "No successful update yet"}${r.items != null ? `, ${fmtNum(r.items, 0)} items` : ""}</p>
      ${r.last_error ? (() => { const setup = failing && /API key|key pair|slow down|rate limit|reconnecting/i.test(r.last_error);
        return `<p class="${failing ? (setup ? "warn" : "err") : ""}">${failing ? "" : "Earlier: "}${esc(r.last_error)}</p>`; })() : ""}</div>`; }).join("")
    || `<div class="empty"><b>Starting up</b>Markets report in within a minute.</div>`;
};

// ---------------------------------------------------------------- item detail
async function openItem(name) {
  const d = await api("/api/item?days=30&name=" + encodeURIComponent(name));
  const st = d.stats || {}, f = d.daily.analysis;
  const cg = d.catalog || {};
  $("#mBody").innerHTML = `<div class="top"><div class="thumb" style="--rc:${cg.rarity_color || "#3a3f4b"}">${imgTag(cg.image, cg.image_fallback)}</div><h2 style="--rc:${cg.rarity_color || "var(--mute)"}">${esc(name)}${cg.rarity ? `<small>${esc(cg.rarity)}${cg.category ? ", " + esc(cg.category) : ""}${cg.min_float != null ? `, float ${cg.min_float}–${cg.max_float}` : ""}</small>` : ""}</h2>
      ${d.watched ? `<span class="chip">On your watchlist</span>` : `<button class="btn" id="mWatch">Add to watchlist</button>`}<button class="ghost" onclick="closeModal()">Close</button></div>
    <div class="kpis" id="mK"></div>
    <div class="mgrid">
      <div><h3>Price history and 7-day forecast</h3><div class="chartbox"><canvas id="mDaily"></canvas></div>${f.real_history ? "" : `<p class="small mute">Estimated from 90, 30 and 7-day medians until the bot has 5 days of its own data.</p>`}</div>
      <div><h3>Lowest price per market, last 30 days</h3><div class="chartbox"><canvas id="mIntra"></canvas></div></div>
      <div><h3>Price against float</h3><div class="chartbox"><canvas id="mScatter"></canvas></div></div>
      <div><h3>Every market right now</h3><table class="compact"><tr class="steamrow" id="mSteam"><td>Steam Market</td><td class="n">…</td><td class="small mute">Checking Steam…</td><td class="acts"><a href="https://steamcommunity.com/market/listings/730/${encodeURIComponent(name)}" target="_blank" rel="noopener">Open on Steam</a></td></tr>${d.prices.filter(p => p.source !== "steam").map(p => `<tr><td>${nm(p.source)}</td><td class="n cheap">${money(p.price_eur)}</td><td class="small mute">${p.qty ?? 0} listed, ${ago(p.ts)}, ${feeNote(p.source)}</td><td class="acts"><a href="${esc(p.url)}" target="_blank" rel="noopener">Open</a></td></tr>`).join("")}</table>
        ${d.phases.length ? `<h3 style="margin-top:18px">Doppler phases</h3><table class="compact"><thead><tr><th>Phase</th><th class="n">Listings</th><th class="n">Lowest</th><th class="n">Average</th></tr></thead>${d.phases.map(p => `<tr><td>${esc(p.phase)}</td><td class="n">${p.n}</td><td class="n">${money(p.min)}</td><td class="n">${money(p.avg)}</td></tr>`).join("")}</table>` : ""}
      </div>
    </div>
    <h3>Deals found for this item</h3><table class="compact">${d.deals.map(x => `<tr><td>${ring(x.score, null, false)}</td><td>${KIND[x.kind] || x.kind}<span class="sub">${ago(x.ts)} on ${x.source}</span></td><td class="n">${money(x.price_eur)}</td><td class="n">${x.discount_pct}% under</td><td>${wear(x.float)}</td></tr>`).join("") || `<tr><td class="empty">None yet</td></tr>`}</table>`;
  $("#modal").classList.add("open"); $("#modal").scrollTop = 0;
  kpis($("#mK"), [["Cheapest now", d.cheapest ? d.cheapest.price_eur : null, money], ["Fair (7-day median)", st.median_7d ?? null, money],
    ["7-day forecast", f.forecast_7d ?? null, v => money(v) + (f.forecast_pct != null ? ` <small>${pct(f.forecast_pct)}</small>` : "")],
    ["Trend", (SIGNAL[f.signal] || "–") + (f.trend_pct_week != null ? ` <small class="mute">${f.trend_pct_week > 0 ? "+" : ""}${f.trend_pct_week}%/wk</small>` : "")],
    ["Liquidity", f.liquidity, x => Math.round(x) + "<small class='mute'>/100</small>"], ["Sold this week", st.volume_7d ?? null]]);
  if ($("#mWatch")) $("#mWatch").onclick = async () => { await post("/api/watchlist", {item: name}); $("#mWatch").outerHTML = `<span class="chip">On your watchlist</span>`; };
  const fc = d.daily.forecast, dsD = [{label: "Daily median sale", data: d.daily.history.map(([x, y]) => ({x, y: y * RATE})), borderColor: "#e4ae39", backgroundColor: "rgba(228,174,57,.10)", fill: true, pointRadius: 0, borderWidth: 2, tension: .25}];
  if (fc) dsD.push({label: "Forecast", data: fc.line.map(([x, y]) => ({x, y: y * RATE})), borderColor: "#8ea2ff", borderDash: [6, 4], pointRadius: 3, borderWidth: 2},
    {label: "Range hi", data: fc.hi.map(([x, y]) => ({x, y: y * RATE})), borderColor: "transparent", backgroundColor: "rgba(75,105,255,.16)", fill: "+1", pointRadius: 0},
    {label: "Range lo", data: fc.lo.map(([x, y]) => ({x, y: y * RATE})), borderColor: "transparent", pointRadius: 0});
  const b1 = chartBase(); b1.plugins.legend.labels.filter = i => !i.text.startsWith("Range");
  mkChart("mDaily", {type: "line", data: {datasets: dsD}, options: b1});
  mkChart("mIntra", {type: "line", data: {datasets: Object.entries(d.series).map(([s, pts]) => ({label: nm(s), data: pts.map(([x, y]) => ({x, y: y * RATE})), borderColor: COLORS[s] || "#888", backgroundColor: COLORS[s] || "#888", pointRadius: 0, borderWidth: 2, stepped: true}))}, options: chartBase()});
  const bySrc = {}; d.scatter.forEach(l => (bySrc[l.source] = bySrc[l.source] || []).push({x: l.float, y: l.price_eur * RATE, phase: l.phase, seed: l.seed}));
  const b3 = chartBase(); b3.scales.x = {type: "linear", title: {display: true, text: "Float", color: "#8b94a5"}, ticks: b3.scales.x.ticks, grid: b3.scales.x.grid};
  b3.plugins.tooltip.callbacks = {label: c => `Float ${c.raw.x.toFixed(5)}, ${money(c.raw.y / RATE)}${c.raw.seed != null ? ", pattern " + c.raw.seed : ""}${c.raw.phase ? ", " + c.raw.phase : ""}`};
  mkChart("mScatter", {type: "scatter", data: {datasets: Object.entries(bySrc).map(([s, pts]) => ({label: nm(s), data: pts, backgroundColor: (COLORS[s] || "#888") + "cc", pointRadius: 3.5, pointHoverRadius: 6}))}, options: b3});
  if (!d.scatter.length) $("#mScatter").parentElement.innerHTML = `<div class="empty"><b>No float data yet</b>Add this item to your watchlist. CSFloat and DMarket listings include floats.</div>`;
  loadSteamRow(name);
}

// ---------------------------------------------------------------- boot
(async () => {
  const c = await api("/api/config");
  CUR = c.currency; RATE = c.rate; MARKETS = c.markets; BUYER_FEES = c.buyer_fees || {};
  const opt = m => `<option value="${m}" ${m === "skinport" ? "selected" : ""}>${nm(m)}</option>`;
  $("#fSource").innerHTML += MARKETS.map(m => `<option value="${m}">${nm(m)}</option>`).join("");
  $("#bSrc").innerHTML += MARKETS.map(m => `<option value="${m}">${nm(m)}</option>`).join("");
  $("#bSell").innerHTML = Object.keys(c.fees || {}).map(opt).join("");
  $("#hMarket").innerHTML = MARKETS.map(opt).join("");
  $("#hPrice").placeholder = `Buy price (${CUR})`;
  connectWS();
  const start = location.hash.slice(1);
  if (TV) (window.startTV ? startTV() : addEventListener("load", () => startTV())); else showTab(LOADERS[start] ? start : "discover");
  $("#curTxt").textContent = CUR;
  initDiscover();
  loadTicker(); loadSummary();
  setInterval(loadTicker, 120000); setInterval(loadSummary, 20000);
  if (document.fonts) document.fonts.ready.then(moveInd);
  setInterval(() => { if (!$("#tab-status").classList.contains("hidden")) LOADERS.status(); }, 30000);
  setInterval(() => { if (!$("#tab-status").classList.contains("hidden") && $("#imgBar").parentElement.classList.contains("run")) loadImages(); }, 3000);
})();

async function loadSteamRow(name) {
  const row = $("#mSteam"); if (!row) return;
  const r = await api("/api/steam_price?" + new URLSearchParams({name}));
  if ($("#mSteam") !== row) return;                          // another item was opened meanwhile
  const [, price, note] = row.children;
  if (r.price_eur == null) { price.textContent = "–"; note.textContent = r.why === "paused" ? "Steam is limiting requests right now – open it on Steam" : "No listings on Steam"; return; }
  price.textContent = money(r.price_eur);
  note.textContent = r.via === "steam" ? "Lowest listing on Steam, just now" : `Steam price via CS.Deals (converted from USD), ${ago(r.ts)}`;
}
