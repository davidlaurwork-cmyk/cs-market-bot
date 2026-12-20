// ---------------------------------------------------------------- Discover (whole-market screener)
const D = {tab: "top", tf: "24h", cat: "", q: "", pmin: null, pmax: null, sort: "", desc: 1, offset: 0, total: 0, limit: 60, loading: false, seq: 0, offsetBase: 0};
const ICO = {
  list: '<path d="M4 6h16M4 12h16M4 18h10"/>',
  sold: '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
  float: '<path d="M4 18h16M7 18V9M12 18V5M17 18v-6"/>',
  steam: '<circle cx="12" cy="12" r="9"/><circle cx="15" cy="9" r="2.5"/><path d="M3.5 14.5l6 2.5"/><circle cx="9.5" cy="16" r="1.8"/>',
  cart: '<path d="M3 4h2l2.5 11h11L21 7H6.5"/><circle cx="9" cy="19" r="1.4"/><circle cx="17" cy="19" r="1.4"/>',
  float2: '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
  down: '<path d="M12 5v14M6 13l6 6 6-6"/>', up: '<path d="M12 19V5M6 11l6-6 6 6"/>',
  trend: '<path d="M3 17l6-6 4 4 8-8M15 7h6v6"/>', wave: '<path d="M2 12c3-6 5-6 8 0s5 6 8 0 3-4 4-4"/>',
  drop: '<path d="M12 3s6 7 6 11a6 6 0 0 1-12 0c0-4 6-11 6-11z"/>', fire: '<path d="M12 3c1 4 5 5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 0 2 1 3 2 3 0-3-1-6 1-9z"/>',
  low: '<path d="M4 4v16h16M8 10l4 4 3-3 5 5"/>', star: '<path d="M12 3l2.8 5.8 6.2.9-4.5 4.4 1 6.2L12 17.3 6.5 20.3l1-6.2L3 9.7l6.2-.9z"/>',
};
const ic = (k, extra = "") => `<svg viewBox="0 0 24 24" ${extra}>${ICO[k]}</svg>`;
const WEAR_RE = / \((Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)\)$/;

function splitName(item) {
  let n = item.replace(WEAR_RE, ""), st = false, sv = false;
  if (n.includes("StatTrak™ ")) { st = true; n = n.replace("StatTrak™ ", ""); }
  if (n.startsWith("Souvenir ")) { sv = true; n = n.replace("Souvenir ", ""); }
  const parts = n.split(" | ");
  return parts.length >= 2 ? {main: parts.slice(1).join(" | "), sub: parts[0], st, sv} : {main: n, sub: "", st, sv};
}
function spark(vals) {
  if (!vals || vals.length < 2) return `<svg class="spark"></svg>`;
  const W = 112, H = 44, mn = Math.min(...vals), mx = Math.max(...vals), rg = mx - mn || mx * .05 || 1;
  const pts = vals.map((v, i) => [i / (vals.length - 1) * W, H - 4 - (v - mn) / rg * (H - 8)]);
  let len = 0; for (let i = 1; i < pts.length; i++) len += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
  const line = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join("");
  const c = vals[vals.length - 1] >= vals[0] ? "var(--up)" : "var(--down)";
  return `<svg class="spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><path class="a" d="${line}L${W} ${H}L0 ${H}Z" fill="${c}"/><path class="l" d="${line}" stroke="${c}" style="--len:${Math.ceil(len)}"/></svg>`;
}
const sg = (cls, icon, text, title) => `<span class="sg ${cls}" title="${esc(title)}">${ic(icon)}${text}</span>`;
const sgn = v => (v > 0 ? "+" : "") + v;

function drow(r, i) {
  const n = splitName(r.item), rc = r.rarity_color || "#3a3f4b", g = r.deal_score != null ? grade(r.deal_score) : null;
  const sig = [];
  if (r.gap != null) sig.push(r.gap >= 0 ? sg("g", "down", r.gap.toFixed(1) + "%", "Cheapest listing is this much under the fair value") : sg("r", "up", Math.abs(r.gap).toFixed(1) + "%", "Cheapest listing is this much over the fair value"));
  else sig.push(sg("", "down", "–", "No fair value yet"));
  sig.push(r.forecast_pct != null ? sg(r.forecast_pct >= 0 ? "g" : "r", "trend", sgn(r.forecast_pct) + "%", "7-day price forecast") : sg("", "trend", "–", "No forecast yet"));
  sig.push(g ? `<span class="sg" style="color:${g.c};border-color:${g.c}55" title="Best deal in the last 24 h, ${g.name} grade">${ic("fire")}${Math.round(r.deal_score)}</span>`
    : r.below_low ? sg("a", "low", "Low", `Cheapest is ${r.below_low}% under the lowest sale of the last 7 days`) : sg("", "fire", "–", "No deal in the last 24 h"));
  sig.push(r.steam_premium != null ? sg("b", "steam", sgn(r.steam_premium) + "%", "Steam Market price compared to the cheapest listing (how much cheaper it is off Steam)") : sg("", "steam", "–", "No Steam price yet"));
  sig.push(sg(r.liquidity >= 60 ? "g" : r.liquidity < 25 ? "r" : "", "drop", Math.round(r.liquidity || 0), "Liquidity score out of 100: how fast it sells"));
  sig.push(r.vol_pct != null ? sg(r.vol_pct > 15 ? "a" : "", "wave", "±" + r.vol_pct + "%", "Typical weekly price swing") : sg("", "wave", "–", "Volatility"));
  return `<div class="drow" data-item="${esc(r.item)}" style="--d:${Math.min(i, 16) * 40}ms">
    <div class="ic">
      <div class="thumb" style="--rc:${rc}"><span class="rk">${D.offsetBase + i + 1}</span>
        ${imgTag(r.image, r.image_fallback)}
        ${r.markets ? `<span class="mk" title="Listed on ${r.markets} markets">${r.markets}</span>` : ""}</div>
      <div class="it">
        <div class="l1"><b title="${esc(r.item)}">${esc(n.main)}${n.sub ? `<span> ${esc(n.sub)}</span>` : ""}</b>
          ${r.wear ? `<span class="tag">${r.wear}</span>` : ""}${n.st ? `<span class="tag st">ST</span>` : ""}${n.sv ? `<span class="tag sv">SV</span>` : ""}</div>
        <div class="l2" style="--rc:${rc}"><span class="rar">${esc(r.rarity || r.category)}</span>
          <a class="stm" href="https://steamcommunity.com/market/listings/730/${encodeURIComponent(r.item)}" target="_blank" rel="noopener" title="Open on the Steam Market">${ic("steam")}${r.steam ? `<span>${money(r.steam)}</span>` : ""}</a>
          ${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener" title="Cheapest listing on ${esc(nm(r.source))}">${ic("cart")}</a>` : ""}
          <a href="https://csfloat.com/search?market_hash_name=${encodeURIComponent(r.item)}" target="_blank" rel="noopener" title="Float listings on CSFloat">${ic("float2")}</a>
          <span class="lk" title="Details">${ic("search")}</span></div>
        <div class="l3"><span title="Listings across markets">${ic("list")}${fmtNum(r.listings || 0, 0)}</span><span title="Sold in the last 24 h">${ic("sold")}${r.volume_24h ?? 0}</span>
          ${r.min_float != null ? `<span title="Possible float range">${ic("float")}${(+r.min_float).toFixed(2)}–${(+r.max_float).toFixed(2)}</span>` : ""}</div>
      </div>
    </div>
    <div>${spark(r.spark)}</div>
    <div class="cell" title="Final price you pay on ${esc(nm(r.source || ""))}: ${feeNote(r.source)}"><div class="v1" data-p="${r.price ?? ""}">${money(r.price)}</div><div class="v2">${r.change != null ? pct(r.change) : "–"}</div></div>
    <div class="cell"><div class="v1">${money(r.fair)}</div><div class="v2">7-day median</div></div>
    <div class="cell"><div class="v1">${moneyC(r.turnover)}</div><div class="v2">${r.category}</div></div>
    <div class="cell"><div class="v1">${fmtNum(r.volume_7d || 0, 0)}</div><div class="v2"><span class="up">${r.volume_24h ?? 0}</span> today</div></div>
    <div class="sig">${sig.join("")}</div>
    <div class="act"><button class="star ${r.watched ? "on" : ""}" title="${r.watched ? "Remove from" : "Add to"} watchlist" aria-label="Watchlist">${ic("star")}</button>
      ${r.url ? `<a class="buy" href="${esc(r.url)}" target="_blank" rel="noopener" title="What you pay on ${esc(nm(r.source))} (${feeNote(r.source)})">Buy ${money(r.price)}<small>on ${esc(nm(r.source))}</small></a>` : `<span class="buy off">Not listed</span>`}</div>
  </div>`;
}
const gskel = n => Array.from({length: n}, () => `<div class="gsk"><div style="display:flex;gap:12px;align-items:center"><i class="t"></i><div style="flex:1;display:grid;gap:8px"><i style="width:70%"></i><i style="width:45%"></i><i style="width:55%"></i></div></div><i></i><i></i><i></i><i></i><i></i><i></i><i style="height:36px;border-radius:18px"></i></div>`).join("");

function dParams(extra = {}) {
  const p = {tab: D.tab, tf: D.tf, cat: D.cat, q: D.q, sort: D.sort, desc: D.desc, offset: D.offset, limit: D.limit, ...extra};
  if (D.pmin != null) p.min_price = D.pmin;
  if (D.pmax != null) p.max_price = D.pmax;
  return new URLSearchParams(p);
}
async function loadDiscover(reset = true) {
  const body = $("#gBody"), seq = ++D.seq;
  if (reset) { D.offset = 0; body.innerHTML = gskel(8); body.scrollTop = 0; }
  D.loading = true;
  const res = await api("/api/discover?" + dParams());
  if (seq !== D.seq) return;                       // a newer request replaced this one
  D.loading = false; D.total = res.total;
  D.offsetBase = D.offset;
  const html = res.rows.map(drow).join("");
  if (reset) body.innerHTML = html || `<div class="empty"><b>${D.tab === "watch" ? "Your watchlist is empty" : "Nothing matches"}</b>${D.tab === "watch" ? "Press the star on any item to watch it." : "Try another category, price range or search."}</div>`;
  else { body.querySelector(".gload")?.remove(); body.insertAdjacentHTML("beforeend", html); }
  if (D.offset + D.limit < D.total) body.insertAdjacentHTML("beforeend", `<div class="gload">Loading more…</div>`);
  $("#dCount").textContent = `${fmtNum(D.total, 0)} items`;
}
async function refreshDiscover() {        // quiet live update of visible prices with flashes
  if ($("#tab-discover").classList.contains("hidden") || document.hidden || D.loading) return;
  const shown = $$("#gBody .drow").length; if (!shown) return;
  const res = await api("/api/discover?" + dParams({offset: 0, limit: Math.min(200, shown)}));
  const byItem = new Map(res.rows.map(r => [r.item, r]));
  $$("#gBody .drow").forEach(el => {
    const r = byItem.get(el.dataset.item); if (!r) return;
    const v = el.querySelector(".v1[data-p]"), old = parseFloat(v.dataset.p);
    if (r.price != null && !isNaN(old) && Math.abs(r.price - old) > 0.005) {
      v.dataset.p = r.price; v.textContent = money(r.price);
      v.classList.remove("flash-up", "flash-down"); v.offsetWidth; v.classList.add(r.price > old ? "flash-up" : "flash-down");
      const b = el.querySelector(".buy"); if (b) b.firstChild.textContent = "Buy " + money(r.price);
    }
  });
}
function initDiscover() {
  const P = CUR === "SEK" ? [["Any", null, null], ["<100", null, 100], ["100–1k", 100, 1000], ["1k–10k", 1000, 10000], ["10k+", 10000, null]]
    : [["Any", null, null], ["<10", null, 10], ["10–100", 10, 100], ["100–1k", 100, 1000], ["1k+", 1000, null]];
  $("#dPrice").innerHTML = P.map(([l, a, b], i) => `<button data-a="${a ?? ""}" data-b="${b ?? ""}" class="${i ? "" : "on"}">${l}</button>`).join("");
  $$("#dPrice button").forEach(b => b.onclick = () => { $$("#dPrice button").forEach(x => x.classList.toggle("on", x === b));
    D.pmin = b.dataset.a === "" ? null : +b.dataset.a; D.pmax = b.dataset.b === "" ? null : +b.dataset.b; loadDiscover(); });
  $$("#dTabs button").forEach(b => b.onclick = () => { $$("#dTabs button").forEach(x => x.classList.toggle("on", x === b)); D.tab = b.dataset.v; D.sort = ""; D.desc = 1; markSort(); loadDiscover(); });
  $$("#dTf button").forEach(b => b.onclick = () => { $$("#dTf button").forEach(x => x.classList.toggle("on", x === b)); D.tf = b.dataset.v; loadDiscover(); });
  $$("#rail button").forEach(b => b.onclick = () => { $$("#rail button").forEach(x => x.classList.toggle("on", x === b)); D.cat = b.dataset.cat; loadDiscover(); });
  let qt; $("#dQ").oninput = () => { clearTimeout(qt); qt = setTimeout(() => { D.q = $("#dQ").value.trim(); loadDiscover(); }, 250); };
  $$("#gHead [data-s]").forEach(h => h.onclick = () => { if (D.sort === h.dataset.s) D.desc = D.desc ? 0 : 1; else { D.sort = h.dataset.s; D.desc = h.dataset.s === "name" ? 0 : 1; } markSort(); loadDiscover(); });
  $("#gBody").addEventListener("scroll", () => { const b = $("#gBody");
    if (!D.loading && b.scrollTop + b.clientHeight > b.scrollHeight - 600 && D.offset + D.limit < D.total) { D.offset += D.limit; loadDiscover(false); } });
  $("#gBody").addEventListener("click", async e => {
    const row = e.target.closest(".drow"); if (!row) return;
    const star = e.target.closest(".star");
    if (star) { const on = !star.classList.contains("on"), item = row.dataset.item;
      star.classList.toggle("on", on); star.classList.remove("pop"); star.offsetWidth; star.classList.add("pop");
      if (on) await post("/api/watchlist", {item}); else await api("/api/watchlist?name=" + encodeURIComponent(item), {method: "DELETE"});
      toast({title: on ? "Added to watchlist" : "Removed from watchlist", text: esc(item), color: on ? "var(--amber)" : "var(--dim)", ms: 2500});
      if (!on && D.tab === "watch") { row.classList.add("gone"); setTimeout(() => row.remove(), 350); }
      return; }
    if (e.target.closest("a")) return;
    openItem(row.dataset.item);
  });
  api("/api/categories").then(cs => { const m = Object.fromEntries(cs.map(c => [c.category, c.count]));
    $$("#rail button").forEach(b => { if (b.dataset.cat) b.title = `${b.dataset.cat}: ${fmtNum(m[b.dataset.cat] || 0, 0)} items`; }); });
  loadDiscover();
  setInterval(refreshDiscover, 30000);
}
function markSort() { $$("#gHead [data-s]").forEach(h => { h.classList.toggle("sorted", h.dataset.s === D.sort); h.classList.toggle("asc", h.dataset.s === D.sort && !D.desc); }); }
LOADERS.discover = () => { if ($("#gBody").children.length) refreshDiscover(); };

// ---------------------------------------------------------------- ticker + status bar
async function loadTicker() {
  const t = await api("/api/tickers"); if (!t.length) { $("#ticker").innerHTML = `<span class="tk mute">Waiting for sales data</span>`; return; }
  const one = t.map(x => `<span class="tk" data-item="${esc(x.item)}" style="--rc:${x.rarity_color || "#555"}">${imgTag(x.image, x.image_fallback)}${esc(shortName(x.item))}<span class="p">${money(x.price)}</span><span class="c ${x.change >= 0 ? "up" : "down"}">${sgn(x.change)}%</span></span>`).join("");
  $("#ticker").innerHTML = one + one;
  $("#ticker").style.setProperty("--dur", Math.max(40, t.length * 5) + "s");
}
$("#ticker").addEventListener("click", e => { const t = e.target.closest(".tk"); if (t && t.dataset.item) openItem(t.dataset.item); });
let lastHot = null;
async function loadSummary() {
  const s = await api("/api/summary");
  RATE = s.rate || RATE;
  $("#sbLive").textContent = `${s.sources_live}/${s.sources}`;
  $("#sbDot").classList.toggle("on", s.sources_live > 0 && s.sources_live >= s.sources - 1);
  $("#sbItems").innerHTML = `<b>${fmtNum(s.priced, 0)}</b> items priced`;
  $("#sbListings").innerHTML = `<b>${fmtNum(s.listings, 0)}</b> listings`;
  $("#sbTurnover").innerHTML = `<b>${moneyC(s.turnover_7d)}</b> traded this week`;
  $("#sbDeals").innerHTML = `<b>${fmtNum(s.deals_24h, 0)}</b> deals today${s.muted ? " (alerts muted)" : ""}`;
  $("#sbFx").innerHTML = s.currency === "EUR" ? "" : `1 € = <b>${fmtNum(s.rate, 2)}</b> ${s.currency === "SEK" ? "kr" : "$"}`;
  $("#hotTxt").textContent = fmtNum(s.hot_24h, 0);
  if (s.images && s.images.running) $("#sbFeed").innerHTML = `Importing images <b>${fmtNum(s.images.done, 0)}</b>/${fmtNum(s.images.total, 0)}`;
  if (lastHot != null && s.hot_24h > lastHot) { const b = $("#hotBtn"); b.classList.remove("bump"); b.offsetWidth; b.classList.add("bump"); }
  lastHot = s.hot_24h;
}
$("#hotBtn").onclick = () => { $("#fHot").checked = true; showTab("deals"); };

// ---------------------------------------------------------------- global search (press /)
function openSearch() { $("#gsearch").classList.remove("hidden"); $("#gsInput").value = ""; $("#gsList").innerHTML = ""; setTimeout(() => $("#gsInput").focus(), 30); }
function closeSearch() { $("#gsearch").classList.add("hidden"); }
$("#gSearchBtn").onclick = openSearch;
$("#gsearch").onclick = e => { if (e.target.id === "gsearch") closeSearch(); };
document.addEventListener("keydown", e => {
  if (e.key === "/" && !["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) { e.preventDefault(); openSearch(); }
  if (e.key === "Escape") closeSearch();
});
let gsT, gsSel = 0;
$("#gsInput").oninput = () => { clearTimeout(gsT); gsT = setTimeout(async () => {
  const v = $("#gsInput").value.trim(); if (v.length < 2) { $("#gsList").innerHTML = ""; return; }
  const r = await api("/api/discover?" + new URLSearchParams({q: v, limit: 12}));
  gsSel = 0;
  $("#gsList").innerHTML = r.rows.map((x, i) => `<div class="gs-row ${i ? "" : "on"}" data-item="${esc(x.item)}" style="--rc:${x.rarity_color || "#555"}"><span class="gsi">${imgTag(x.image, x.image_fallback)}</span><b>${esc(x.item)}</b><span title="Cheapest listing${x.source ? " on " + esc(nm(x.source)) : ""}">${money(x.price)}</span><a class="gs-steam" href="https://steamcommunity.com/market/listings/730/${encodeURIComponent(x.item)}" target="_blank" rel="noopener" title="Open on the Steam Market">${ic("steam")}${x.steam ? money(x.steam) : "Steam"}</a></div>`).join("")
    || `<div class="empty">No items match “${esc(v)}”</div>`;
}, 180); };
$("#gsInput").onkeydown = e => {
  const rows = $$("#gsList .gs-row"); if (!rows.length) return;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); gsSel = (gsSel + (e.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length; rows.forEach((r, i) => r.classList.toggle("on", i === gsSel)); rows[gsSel].scrollIntoView({block: "nearest"}); }
  if (e.key === "Enter") { closeSearch(); openItem(rows[gsSel].dataset.item); }
};
$("#gsList").onclick = e => { if (e.target.closest("a")) return; const r = e.target.closest(".gs-row"); if (r) { closeSearch(); openItem(r.dataset.item); } };
