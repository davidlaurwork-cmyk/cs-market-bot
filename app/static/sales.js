// ---------------------------------------------------------------- live sales (Skinport sale feed)
// "Since your last check" = sales with an id above the newest one you had seen when you last
// left this tab (kept in this browser). New ones arrive over the websocket and slide in on top.
const S = {seen: +(localStorage.getItem("salesSeen") || 0), latest: 0, oldest: 0, rows: new Map(),
  unseen: 0, inited: false, timer: null};
const salesOpen = () => !$("#tab-sales").classList.contains("hidden");

function saleRow(r, fresh) {
  const n = splitName(r.item), rc = r.rarity_color || "#3a3f4b", isNew = !TV && r.id > S.seen;
  const vs = r.vs_median == null ? `<span class="mute">–</span>`
    : `<span class="${r.vs_median <= -3 ? "up" : r.vs_median >= 3 ? "down" : "mute"}" title="Compared with the 7-day median sale price on Skinport (${money(r.median_7d)})">${r.vs_median > 0 ? "+" : ""}${r.vs_median.toFixed(1)}%</span>`;
  const extra = [r.wear != null ? `Float ${r.wear.toFixed(4)}` : "", r.pattern != null ? `Pattern ${r.pattern}` : "",
    r.stickers?.length ? `${r.stickers.length} sticker${r.stickers.length > 1 ? "s" : ""}` : ""].filter(Boolean).join(", ");
  const big = r.price_eur * RATE >= (CUR === "SEK" ? 10000 : 1000);
  return `<div class="srow${isNew ? " new" : ""}${fresh ? " fresh" : ""}${big ? " big" : ""}" data-id="${r.id}" data-item="${esc(r.item)}">
    <div class="thumb" style="--rc:${rc}">${imgTag(r.image, r.image_fallback)}</div>
    <div class="it"><div class="l1"><b title="${esc(r.item)}">${esc(n.main)}${n.sub ? `<span> ${esc(n.sub)}</span>` : ""}</b>${n.st ? `<span class="tag st">ST</span>` : ""}${n.sv ? `<span class="tag sv">SV</span>` : ""}${isNew ? `<span class="tag nw">New</span>` : ""}</div>
      <div class="l2 mute small" title="${esc((r.stickers || []).join(", "))}">${esc(extra || "Sold on Skinport")}</div></div>
    <div class="sp"><b>${money(r.price_eur)}</b><small>${vs}</small></div>
    <div class="stime mute small" data-ts="${r.ts}">${ago(r.ts)}</div>
    <a class="ghost" href="${esc(r.url)}" target="_blank" rel="noopener" title="Open on Skinport">View</a>
  </div>`;
}

// local midnight on this screen's clock, so "today" means your day, not the server's
const dayStart = () => { const d = new Date(); d.setHours(0, 0, 0, 0); return Math.floor(d / 1000); };
const salesStats = () => api("/api/sales?" + new URLSearchParams({limit: 1, day_start: dayStart()}));

function salesQuery(extra = {}) {
  const p = new URLSearchParams({q: $("#sQ").value.trim(), min_price: $("#sMin").value, limit: 80, day_start: dayStart(), ...extra});
  if ($("#sNewOnly").checked) p.set("after", S.seen);
  return "/api/sales?" + p;
}

function salesKpis(res) {
  const since = Math.max(0, (res.latest_id || 0) - S.seen);
  kpis($("#sKpis"), [
    TV ? ["Sold today", res.today.n] : ["Sold since your last check", S.seen ? since : null, x => fmtNum(Math.round(x), 0)],
    ["Sold in the last hour", res.hour.n],
    ["Value sold, last hour", res.hour.v, money],
    ["Most expensive, last hour", res.hour.top || null, money],
    ["Value sold today", res.today.v, money]]);
  topToday(res.top_today || []);
  if (!S.seen && !TV) $("#sKpis .kpi b").innerHTML = `<small class="mute">First visit</small>`;
  const f = $("#sFeed");
  f.classList.toggle("on", !!res.connected);
  f.querySelector("span:last-child").textContent = res.connected ? "Live" : "Connecting to Skinport";
  f.querySelector(".dot").classList.toggle("on", !!res.connected);
}

// the 3 skins sold most often today (since midnight), ties broken by money traded
function topToday(top) {
  const box = $("#sTop");
  const key = top.map(t => t.item + t.n).join("|");
  if (box.dataset.key === key) return;                        // unchanged: no re-animation
  const prev = box.dataset.key ? Object.fromEntries([...box.querySelectorAll(".tt")].map(e => [e.dataset.item, +e.dataset.n])) : {};
  box.dataset.key = key;
  if (!top.length) { box.innerHTML = `<div class="tthead">Most sold today</div><div class="tt empty-tt mute">No sales yet today</div>`; return; }
  box.innerHTML = `<div class="tthead">Most sold today</div>` + top.map((t, i) => {
    const n = splitName(t.item), bumped = prev[t.item] != null && prev[t.item] !== t.n;
    return `<div class="tt${bumped ? " bump" : ""}" data-item="${esc(t.item)}" data-n="${t.n}" style="--d:${i * 70}ms">
      <span class="rank">${i + 1}</span>
      <div class="thumb" style="--rc:${t.rarity_color || "#3a3f4b"}">${imgTag(t.image, t.image_fallback)}</div>
      <div class="ttx"><b title="${esc(t.item)}">${esc(n.main)}${n.sub ? `<span> ${esc(n.sub)}</span>` : ""}</b>
        <small class="mute">${t.lo === t.hi ? money(t.lo) : `${money(t.lo)} – ${money(t.hi)}`}</small></div>
      <div class="ttn"><b>${fmtNum(t.n, 0)}</b><small class="mute">sold</small></div></div>`;
  }).join("");
  if (!TV) box.onclick = e => { const r = e.target.closest(".tt[data-item]"); if (r) openItem(r.dataset.item); };
}

function divider() {
  $("#sRows .sdiv")?.remove();
  if (TV) return;
  const firstOld = [...$$("#sRows .srow")].find(e => +e.dataset.id <= S.seen);
  if (firstOld && firstOld.previousElementSibling)
    firstOld.insertAdjacentHTML("beforebegin", `<div class="sdiv"><span>Your last check</span></div>`);
}

async function loadSales() {
  const box = $("#sRows");
  if (!box.children.length) box.innerHTML = gskel(6);
  const res = await api(salesQuery());
  S.latest = res.latest_id || 0;
  S.rows.clear(); res.rows.forEach(r => S.rows.set(r.id, r));
  S.oldest = res.rows.length ? res.rows[res.rows.length - 1].id : 0;
  box.innerHTML = res.rows.map((r, i) => saleRow(r).replace('class="srow', `style="--d:${Math.min(i, 16) * 35}ms" class="srow`)).join("")
    || `<div class="empty"><b>${$("#sNewOnly").checked ? "Nothing new since your last check" : "No sales yet"}</b>${res.connected ? "Sales appear here the moment they happen." : "Connecting to Skinport's live feed…"}</div>`;
  divider();
  $("#sMore").classList.toggle("hidden", res.rows.length < 80);
  salesKpis(res);
}

async function moreSales() {
  const res = await api(salesQuery({before: S.oldest}));
  res.rows.forEach(r => S.rows.set(r.id, r));
  if (res.rows.length) S.oldest = res.rows[res.rows.length - 1].id;
  $("#sRows").insertAdjacentHTML("beforeend", res.rows.map((r, i) => saleRow(r).replace('class="srow', `style="--d:${Math.min(i, 16) * 35}ms" class="srow`)).join(""));
  divider();
  $("#sMore").classList.toggle("hidden", res.rows.length < 80);
}

function matchesFilter(r) {
  const q = $("#sQ").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const name = r.item.toLowerCase();
  return r.price_eur >= +$("#sMin").value && q.every(t => name.includes(t));
}

window.onLiveSales = sales => {
  for (const r of sales) if (r.id > S.latest) S.latest = r.id;
  if (!salesOpen()) {                                     // count them on the tab instead
    S.unseen += sales.length; salesBadge(); return;
  }
  const box = $("#sRows"); box.querySelector(".empty")?.remove();
  const fresh = sales.filter(matchesFilter).sort((a, b) => b.id - a.id);
  if (!fresh.length) return;
  box.insertAdjacentHTML("afterbegin", fresh.map(r => saleRow(r, true)).join(""));
  fresh.forEach(r => S.rows.set(r.id, r));
  [...box.querySelectorAll(".srow")].slice(TV ? 60 : 400).forEach(e => e.remove());   // keep the page light
  clearTimeout(S.timer); S.timer = setTimeout(async () => salesKpis(await salesStats()), 1500);
};

function salesBadge() {
  const e = $("#navSaleCount"); e.textContent = S.unseen > 999 ? "999+" : S.unseen || "";
  e.classList.toggle("show", S.unseen > 0);
}
function markSeen() {
  if (!S.latest) return;
  S.seen = S.latest; localStorage.setItem("salesSeen", S.seen);
}

LOADERS.sales = async function () {
  S.unseen = 0; salesBadge();
  if (!S.inited) {
    S.inited = true;
    const steps = CUR === "SEK" ? [0, 100, 500, 2000, 10000] : CUR === "USD" ? [0, 10, 50, 200, 1000] : [0, 10, 50, 200, 1000];
    $("#sMin").innerHTML = steps.map(v => `<option value="${v ? (v / RATE).toFixed(4) : 0}">${v ? "Over " + moneyC(v / RATE) : "Any price"}</option>`).join("");
    let t; $("#sQ").oninput = () => { clearTimeout(t); t = setTimeout(loadSales, 250); };
    $("#sMin").onchange = loadSales; $("#sNewOnly").onchange = loadSales;
    $("#sMore").onclick = moreSales;
    $("#sSeen").onclick = () => { markSeen(); $$("#sRows .srow.new").forEach(e => e.classList.remove("new")); $$("#sRows .tag.nw").forEach(e => e.remove()); loadSales(); };
    $("#sRows").addEventListener("click", e => { if (!e.target.closest("a")) { const r = e.target.closest(".srow"); if (r) openItem(r.dataset.item); } });
    setInterval(() => salesOpen() && $$("#sRows .stime").forEach(e => e.textContent = ago(+e.dataset.ts)), 15000);
    // leaving the tab (or closing the page) counts as "checked"
    $$("#nav button").forEach(b => b.addEventListener("click", () => { if (b.dataset.tab !== "sales" && S.wasOpen) markSeen(); S.wasOpen = b.dataset.tab === "sales"; }));
    addEventListener("pagehide", () => salesOpen() && markSeen());
  }
  S.wasOpen = true;
  await loadSales();
};

// ---------------------------------------------------------------- TV mode
function startTV() {
  showTab("sales");
  const clock = () => $("#tvClock").textContent = new Date().toLocaleTimeString("sv-SE", {hour: "2-digit", minute: "2-digit"});
  clock(); setInterval(clock, 10000);
  setInterval(async () => salesKpis(await salesStats()), 60000);
  // new version pushed? reload within ~2 minutes of it going live, no keyboard needed
  let build = null;
  setInterval(async () => { try { const v = (await api("/api/version")).build; if (build && v !== build) location.reload(); build = v; } catch (e) {} }, 60000);
  api("/api/version").then(v => build = v.build).catch(() => {});
  // a screen that runs for weeks: reload every 6 h, and if the live connection stays down 2 min
  setTimeout(() => location.reload(), 6 * 3600 * 1000);
  let down = 0;
  setInterval(() => { down = $("#liveDot").classList.contains("on") ? 0 : down + 1; if (down >= 4) location.reload(); }, 30000);
}
