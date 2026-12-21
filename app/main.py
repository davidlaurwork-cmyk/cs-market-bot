import asyncio
import time
import csv
import io
import json
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db, config, fx, analyzer, notify, forecast, portfolio, backtest
from .sources import skinport, csfloat, dmarket, steam, waxpeer, marketcsgo, catalog, images
from .sources import whitemarket, csdeals, bitskins, skinport_live
from . import discover
from .categories import category
from .telegram_bot import TelegramBot
from .fmt import search_terms

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("bot")
STATIC = Path(__file__).parent / "static"


# ---------------------------------------------------------------- live updates (WebSocket)
class Hub:
    def __init__(self):
        self.clients = set()

    async def send(self, msg):
        data = json.dumps(msg, default=str)
        for ws in list(self.clients):
            try:
                await ws.send_text(data)
            except Exception:  # noqa
                self.clients.discard(ws)


hub = Hub()


# ---------------------------------------------------------------- collectors
async def handle(client, source, offers):
    # every price we show is what you pay at checkout: listed price + that market's buyer fee
    fee = config.buyer_fee(source)
    for o in offers:
        o["listed_eur"] = o["price_eur"]
        if fee and o["price_eur"]:
            o["price_eur"] = round(o["price_eur"] * (1 + fee), 4)
    wl = analyzer.watchlist()
    await asyncio.to_thread(analyzer.store, source, offers, wl)
    new = await asyncio.to_thread(analyzer.find_deals, source, offers, wl)
    for d in new:
        log.info("DEAL %s %s score=%s %.1f%% %s %.2f€", d["kind"], d["source"], d.get("score"),
                 d["discount_pct"], d["item"], d["price_eur"])
        await hub.send({"type": "deal", "deal": d})
        await notify.push(client, d)
    db.status_ok(source, len(offers))
    await hub.send({"type": "status", "source": source, "items": len(offers), "new_deals": len(new)})


async def loop(name, interval, job):
    await asyncio.sleep(2)
    while True:
        try:
            await job()
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa
            log.warning("%s failed: %s", name, e)
            db.status_err(name, e)
            await hub.send({"type": "status", "source": name, "error": str(e)[:200]})
        await asyncio.sleep(interval)


def make_jobs(client):
    async def j_sales():
        await fx.refresh(client)              # convert with the same rate the dashboard shows
        n = await skinport.fetch_sales(client)
        if n is not None:
            db.status_ok("skinport_sales", n)

    async def j_skinport():
        await fx.refresh(client)
        offers = await skinport.fetch_items(client)
        if offers is not None:                 # None = asked too recently (e.g. right after an update)
            await handle(client, "skinport", offers)

    async def j_csfloat():
        c = config.src("csfloat")
        if not c.get("api_key"):
            raise RuntimeError("No CSFloat API key in config.yaml (free at csfloat.com)")
        await handle(client, "csfloat", await csfloat.fetch(
            client, c["api_key"], analyzer.watchlist(), c.get("scan_global_deals", True),
            c.get("scan_new_listings", True), float(config.deals().get("min_price_eur", 2))))

    async def j_dmarket():
        c = config.src("dmarket")
        await handle(client, "dmarket", await dmarket.fetch(
            client, analyzer.watchlist(), c.get("public_key", ""), c.get("secret_key", "")))

    async def j_waxpeer():
        await handle(client, "waxpeer", await waxpeer.fetch(client))

    async def j_marketcsgo():
        await handle(client, "marketcsgo", await marketcsgo.fetch(client))

    async def j_whitemarket():
        await handle(client, "whitemarket", await whitemarket.fetch(client))

    async def j_csdeals():
        await handle(client, "csdeals", await csdeals.fetch(client, config.src("csdeals").get("api_key", "")))

    async def j_bitskins():
        key = config.src("bitskins").get("api_key")
        if not key:
            raise RuntimeError("No BitSkins API key in config.yaml (free in your BitSkins account settings)")
        await handle(client, "bitskins", await bitskins.fetch(client, key))

    async def j_steam():
        await fx.refresh(client)
        c = config.src("steam")
        gap = float(c.get("seconds_between_requests", 12))
        # whole market (USD, 100 per request) first, then the watchlist in your own currency,
        # so watched items end up with Steam's exact kronor price
        got = {o["item"]: o for o in await steam.sweep(client, int(c.get("market_pages_per_run", 0)), gap)}
        try:
            got.update({o["item"]: o for o in await steam.fetch(client, analyzer.watchlist(), gap)})
        except steam.RateLimited as e:
            if not got:
                ref = db.q1("SELECT COUNT(*) n FROM steam_ref WHERE ts > ?", (db.now() - 7200,))["n"]
                if ref:
                    n = f"{ref:,}".replace(",", " ")
                    raise steam.RateLimited(f"Steam is limiting this connection right now – Steam prices for "
                                            f"{n} items still come in via CS.Deals. {e}")
                raise
        if not got and steam.state["cool_until"] > time.time():
            raise steam.RateLimited("Steam asked us to slow down – paused, resumes automatically")
        await handle(client, "steam", list(got.values()))

    async def j_inventory():
        n = await portfolio.refresh_inventory(client)
        db.status_ok("inventory", n)

    async def j_catalog():
        n = await catalog.fetch(client)
        db.status_ok("catalog", n)
        discover._cache["rows"] = None
        if not images.progress["running"]:            # import images in the background
            asyncio.create_task(images.fetch_all(client))

    async def j_daily():
        analyzer.prune()
        portfolio.snapshot()

    jobs = {"skinport_sales": j_sales, "skinport": j_skinport, "csfloat": j_csfloat,
            "dmarket": j_dmarket, "waxpeer": j_waxpeer, "marketcsgo": j_marketcsgo, "steam": j_steam,
            "whitemarket": j_whitemarket, "csdeals": j_csdeals, "bitskins": j_bitskins}
    defaults_off = {"bitskins"}             # needs a key, so only runs when switched on
    intervals = {k: int(config.src(k).get("poll_seconds", 600 if k in ("whitemarket", "csdeals", "bitskins") else 300))
                 for k in jobs if config.src(k).get("enabled", k not in defaults_off)}
    for k, keys in KEYED.items():          # optional markets without a key are simply off, not "failing"
        if k in intervals and not all(config.src(k).get(x) for x in keys):
            intervals.pop(k)
    jobs = {k: v for k, v in jobs.items() if k in intervals}
    for k in KEYED:
        if k not in jobs:
            db.x("DELETE FROM source_status WHERE source=?", (k,))
    if config.portfolio().get("steam_id64"):
        jobs["inventory"] = j_inventory
        intervals["inventory"] = int(float(config.portfolio().get("inventory_poll_hours", 6)) * 3600)
    if config.src("catalog").get("enabled", True):
        jobs["catalog"] = j_catalog
        intervals["catalog"] = 86400
    jobs["_daily"] = j_daily
    intervals["_daily"] = 6 * 3600
    return jobs, intervals


@asynccontextmanager
async def lifespan(app):
    # The config watchlist is only a starter list for a brand-new install. After that the
    # dashboard/Telegram watchlist is yours: nothing is ever re-added on restart or update.
    if db.kv_get("watchlist_seeded") is None:
        if not db.q1("SELECT 1 FROM latest LIMIT 1"):          # fresh database
            for item in config.cfg.get("watchlist") or []:
                db.x("INSERT OR IGNORE INTO watchlist(item,added) VALUES(?,?)", (item, db.now()))
        db.kv_set("watchlist_seeded", "1")
    client = httpx.AsyncClient(follow_redirects=True, limits=httpx.Limits(max_connections=20))
    _client_ref["c"] = client
    jobs, intervals = make_jobs(client)
    tasks = [asyncio.create_task(loop(n, intervals[n], j)) for n, j in jobs.items()]
    if config.src("skinport_live").get("enabled", True):
        async def on_sales(rows):
            await hub.send({"type": "sales", "sales": sales_enrich(rows)})
        tasks.append(asyncio.create_task(skinport_live.run(on_sales)))
    tg = config.notify().get("telegram") or {}
    if tg.get("enabled") and tg.get("bot_token"):
        notify.telegram = TelegramBot(client)
        tasks.append(asyncio.create_task(notify.telegram.run()))
    yield
    for t in tasks:
        t.cancel()
    await client.aclose()


app = FastAPI(title="CS2 Market Bot", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class CachedImages(StaticFiles):
    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        if resp.status_code == 200:
            resp.headers["Cache-Control"] = "public, max-age=2592000, immutable"
        return resp


app.mount("/img", CachedImages(directory=images.IMG_DIR), name="img")
_client_ref = {}


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return FileResponse(STATIC / "favicon.ico", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


def _build_id():
    import hashlib
    h = hashlib.sha1()
    for f in sorted(STATIC.rglob("*")):
        if f.is_file() and f.suffix in (".js", ".css", ".html"):
            h.update(f.read_bytes())
    return h.hexdigest()[:12]


BUILD_ID = _build_id()


@app.get("/api/version")
def api_version():
    """Changes whenever the dashboard's code changes – open screens reload themselves when it does."""
    return {"build": BUILD_ID}


@app.get("/tv")
def tv():
    """Full-screen Live sales only – what the mini PC's own monitor shows."""
    return FileResponse(STATIC / "index.html")


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    await websocket.accept()
    hub.clients.add(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        hub.clients.discard(websocket)


# ---------------------------------------------------------------- deals
MARKETS = ["skinport", "csfloat", "dmarket", "waxpeer", "marketcsgo", "whitemarket", "csdeals", "bitskins", "steam"]


# markets that only run once their (optional) key is in config.yaml
KEYED = {"csfloat": ("api_key",), "bitskins": ("api_key",)}


def ENABLED_MARKETS():
    on = {m for m in MARKETS if config.src(m).get("enabled", m != "bitskins")}
    return {m for m in on if all(config.src(m).get(k) for k in KEYED.get(m, ()))}


@app.get("/api/config")
def api_config():
    cur = config.cfg.get("display_currency", "SEK").upper()
    return {"currency": cur, "rate": fx.rates.get(cur, 1.0), "deals": config.deals(),
            "buyer_fees": {m: config.buyer_fee(m) for m in MARKETS},
            "fees": config.cfg.get("fees"), "weights": config.weights(),
            "markets": [k for k in MARKETS if k in ENABLED_MARKETS()]}


def _deal_out(d):
    try:
        extra = json.loads(d.get("flags") or "{}")
    except ValueError:
        extra = {}
    d["score_parts"] = extra.get("score_parts")
    return d


@app.get("/api/deals")
def api_deals(limit: int = 200, kind: str = "", hot: int = 0, hours: int = 168, source: str = "",
              min_score: float = 0, sort: str = "ts"):
    sql = "SELECT * FROM deals WHERE dismissed=0 AND ts>? AND COALESCE(score,0)>=?"
    args = [db.now() - hours * 3600, min_score]
    if kind:
        sql += " AND kind=?"; args.append(kind)
    if source:
        sql += " AND source=?"; args.append(source)
    if hot:
        sql += " AND hot=1"
    sql += " ORDER BY score DESC, ts DESC" if sort == "score" else " ORDER BY ts DESC, score DESC"
    sql += " LIMIT ?"
    args.append(min(limit, 2000))
    return [_deal_out(d) for d in db.q(sql, args)]


@app.post("/api/deals/{deal_id}/dismiss")
def api_dismiss(deal_id: int):
    db.x("UPDATE deals SET dismissed=1 WHERE id=?", (deal_id,))
    return {"ok": True}


@app.post("/api/deals/{deal_id}/bought")
def api_bought(deal_id: int):
    d = db.q1("SELECT * FROM deals WHERE id=?", (deal_id,))
    if not d:
        raise HTTPException(404)
    hid = portfolio.add(d["item"], d["price_eur"], 1, d["source"], "from deal alert")
    return {"ok": True, "holding_id": hid}


@app.get("/api/deals.csv")
def api_deals_csv():
    rows = db.q("SELECT datetime(ts,'unixepoch','localtime') AS time, source, kind, item, score, "
                "price_eur, ref_eur, discount_pct, profit_eur, float, seed, phase, basis, "
                "liquidity, forecast_pct, hot, url, details FROM deals ORDER BY ts DESC")
    buf = io.StringIO()
    if rows:
        w = csv.DictWriter(buf, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=deals.csv"})


# ---------------------------------------------------------------- prices & items
def _compare(items):
    out = []
    for it in items:
        prices = db.q("SELECT source, price_eur, qty, url, ts FROM latest WHERE item=? "
                      "ORDER BY price_eur", (it,))
        st = db.q1("SELECT * FROM stats WHERE item=?", (it,))
        out.append({"item": it, "prices": prices, "cheapest": prices[0] if prices else None,
                    "stats": st})
    return out


def _search(q, limit):
    terms = search_terms(q)
    sql = "SELECT DISTINCT item FROM latest WHERE " + " AND ".join(["item LIKE ?"] * len(terms))
    return [r["item"] for r in db.q(sql + " ORDER BY item LIMIT ?",
                                    [f"%{t}%" for t in terms] + [min(limit, 200)])]


@app.get("/api/cheapest")
def api_cheapest(q: str = "", limit: int = 60):
    items = _search(q, limit) if q.strip() else analyzer.watchlist()
    rows = _compare(items)
    for r in rows:
        f = forecast.analyze(r["item"])
        r["signal"], r["forecast_pct"], r["liquidity"] = f["signal"], f["forecast_pct"], f["liquidity"]
    return rows


@app.get("/api/item")
def api_item(name: str, days: int = 30):
    hist = db.q("SELECT ts, source, price_eur FROM history WHERE item=? AND ts>? ORDER BY ts",
                (name, db.now() - days * 86400))
    series = {}
    for h in hist:
        series.setdefault(h["source"], []).append([h["ts"] * 1000, h["price_eur"]])
    comp = _compare([name])[0]
    lst = db.q("""SELECT source, price_eur, float, seed, phase, url FROM listings
                  WHERE item=? AND ts>? ORDER BY ts DESC LIMIT 400""", (name, db.now() - 21 * 86400))
    phases = db.q("""SELECT phase, COUNT(*) AS n, MIN(price_eur) AS min, AVG(price_eur) AS avg
                     FROM listings WHERE item=? AND phase IS NOT NULL AND phase!='' AND ts>?
                     GROUP BY phase ORDER BY avg DESC""", (name, db.now() - 21 * 86400))
    deals = db.q("SELECT * FROM deals WHERE item=? ORDER BY ts DESC LIMIT 50", (name,))
    cat = db.q1("SELECT * FROM catalog WHERE item=?", (name,)) or {}
    remote = discover.steam_img(cat.get("image"), 256)
    cat["image"], cat["image_fallback"] = ("/img/" + cat["local_image"], remote) if cat.get("local_image") else (remote, None)
    return {**comp, "catalog": cat, "series": series, "daily": forecast.history_with_forecast(name),
            "scatter": [l for l in lst if l["float"] is not None], "phases": phases,
            "deals": deals, "watched": name in analyzer.watchlist()}


@app.get("/api/steam_price")
async def api_steam_price(name: str):
    """Steam Market price + link for one item: Steam's own lowest listing (exact, in your currency)
    when Steam answers, otherwise CS.Deals' Steam price as a fallback."""
    from .sources import steam_url
    eur, why = await steam.price_one(_client_ref["c"], name)
    if eur:
        return {"price_eur": eur, "via": "steam", "url": steam_url(name), "ts": db.now()}
    ref = db.q1("SELECT price_eur, ts FROM steam_ref WHERE item=?", (name,))
    if ref:
        return {"price_eur": ref["price_eur"], "via": "csdeals", "url": steam_url(name), "ts": ref["ts"], "why": why}
    return {"price_eur": None, "via": None, "url": steam_url(name), "why": why}


# ---------------------------------------------------------------- analytics
@app.get("/api/analytics")
def api_analytics(min_price: float = 2.0, min_volume: int = 20):
    base = ("FROM stats WHERE median_7d>=? AND volume_7d>=? AND median_24h IS NOT NULL "
            "AND volume_24h>=3")
    a = (min_price, min_volume)
    move = "ROUND((median_24h-median_7d)*100.0/median_7d,1)"
    cols = f"item, median_24h, median_7d, median_30d, volume_24h, volume_7d, {move} AS change_pct"
    return {
        "risers": db.q(f"SELECT {cols} {base} ORDER BY change_pct DESC LIMIT 15", a),
        "fallers": db.q(f"SELECT {cols} {base} ORDER BY change_pct ASC LIMIT 15", a),
        "most_traded": db.q(f"SELECT {cols}, volume_7d*median_7d AS turnover {base} "
                            f"ORDER BY turnover DESC LIMIT 15", a),
        "totals": db.q1("SELECT (SELECT COUNT(*) FROM stats) AS items_tracked, "
                        "(SELECT COUNT(*) FROM deals) AS deals_logged, "
                        "(SELECT COUNT(*) FROM deals WHERE hot=1) AS hot_deals, "
                        "(SELECT COUNT(*) FROM deals WHERE ts>strftime('%s','now')-86400) AS deals_24h, "
                        "(SELECT COUNT(*) FROM candidates) AS candidates, "
                        "(SELECT COUNT(DISTINCT day) FROM daily) AS days_of_data, "
                        "(SELECT COUNT(*) FROM listings) AS listings"),
        "deals_by_source": db.q("SELECT source, COUNT(*) AS n, ROUND(AVG(discount_pct),1) AS avg_disc, "
                                "ROUND(AVG(score),1) AS avg_score FROM deals GROUP BY source ORDER BY n DESC"),
        "deals_by_kind": db.q("SELECT kind, COUNT(*) AS n FROM deals GROUP BY kind"),
    }


@app.get("/api/heatmap")
def api_heatmap(min_price: float = 1.0, min_volume: int = 10, per_cat: int = 24):
    rows = db.q("""SELECT item, median_7d, volume_7d, median_24h,
                   ROUND((median_24h-median_7d)*100.0/median_7d,1) AS change_pct
                   FROM stats WHERE median_7d>=? AND volume_7d>=? AND median_24h>0""",
                (min_price, min_volume))
    cats = {}
    for r in rows:
        r["turnover"] = round(r["volume_7d"] * r["median_7d"], 2)
        cats.setdefault(category(r["item"]), []).append(r)
    out = []
    for c, items in cats.items():
        items.sort(key=lambda x: -x["turnover"])
        top = items[:per_cat]
        tot = sum(i["turnover"] for i in items)
        wavg = sum(i["change_pct"] * i["turnover"] for i in items) / tot if tot else 0
        out.append({"category": c, "turnover": round(tot, 2), "change_pct": round(wavg, 2),
                    "items": top, "count": len(items)})
    out.sort(key=lambda x: -x["turnover"])
    return out


@app.get("/api/discover")
def api_discover(tab: str = "top", tf: str = "24h", cat: str = "", q: str = "", sort: str = "",
                 desc: int = 1, offset: int = 0, limit: int = 60, min_price: float = None,
                 max_price: float = None, min_volume: int = 0):
    cur = config.cfg.get("display_currency", "SEK").upper()
    r = fx.rates.get(cur, 1.0)      # price filters arrive in display currency
    return discover.query(tab, tf if tf in ("24h", "7d", "30d") else "24h", cat, q,
                          min_price / r if min_price is not None else None,
                          max_price / r if max_price is not None else None,
                          sort, bool(desc), max(0, offset), min(limit, 200), min_volume)


@app.get("/api/tickers")
def api_tickers():
    return discover.tickers()


@app.get("/api/categories")
def api_categories():
    return discover.categories()


@app.get("/api/summary")
def api_summary():
    cur = config.cfg.get("display_currency", "SEK").upper()
    return {**discover.summary(), "currency": cur, "rate": fx.rates.get(cur, 1.0),
            "muted": notify.muted(), "images": images.progress}


@app.get("/api/images")
def api_images():
    on_disk = db.q1("SELECT COUNT(DISTINCT local_image) AS n FROM catalog WHERE local_image IS NOT NULL")["n"]
    size = sum(f.stat().st_size for f in images.IMG_DIR.glob("*.png"))
    return {**images.progress, "files": on_disk, "mb": round(size / 1e6, 1), **images.settings()}


@app.post("/api/images/refresh")
async def api_images_refresh():
    if images.progress["running"]:
        return {"ok": False, "msg": "Already importing"}
    asyncio.create_task(images.fetch_all(_client_ref["c"]))
    return {"ok": True}


@app.get("/api/forecast")
def api_forecast(name: str):
    return forecast.history_with_forecast(name)


# ---------------------------------------------------------------- watchlist
class WatchItem(BaseModel):
    item: str


@app.get("/api/watchlist")
def api_watchlist():
    return analyzer.watchlist()


@app.post("/api/watchlist")
def api_watch_add(w: WatchItem):
    name = w.item.strip()
    if not name:
        raise HTTPException(400, "empty name")
    db.x("INSERT OR IGNORE INTO watchlist(item,added) VALUES(?,?)", (name, db.now()))
    return {"ok": True}


@app.delete("/api/watchlist")
def api_watch_del(name: str):
    db.x("DELETE FROM watchlist WHERE item=?", (name,))
    return {"ok": True}


@app.get("/api/suggest")
def api_suggest(q: str):
    terms = search_terms(q)
    if not terms:
        return []
    sql = "SELECT item FROM stats WHERE " + " AND ".join(["item LIKE ?"] * len(terms))
    return [r["item"] for r in db.q(sql + " ORDER BY volume_30d DESC LIMIT 15",
                                    [f"%{t}%" for t in terms])]


# ---------------------------------------------------------------- live sales
def sales_enrich(rows):
    """Add image, rarity colour and how the sale compares with the 7-day median sale price."""
    if not rows:
        return []
    names = list({r["item"] for r in rows})
    meta = {}
    for i in range(0, len(names), 400):
        chunk = names[i:i + 400]
        for m in db.q(f"""SELECT c.item, c.image, c.local_image, c.rarity_color, c.category,
                                 s.median_7d, s.volume_7d
                          FROM catalog c LEFT JOIN stats s ON s.item=c.item
                          WHERE c.item IN ({",".join("?" * len(chunk))})""", tuple(chunk)):
            meta[m["item"]] = m
        for m in db.q(f"SELECT item, median_7d, volume_7d FROM stats WHERE item IN ({','.join('?' * len(chunk))})", tuple(chunk)):
            meta.setdefault(m["item"], m)
    out = []
    for r in rows:
        r = dict(r)
        m = meta.get(r["item"]) or {}
        r["image"], r["image_fallback"] = discover._img(m, 128) if m.get("image") or m.get("local_image") else (None, None)
        r["rarity_color"] = m.get("rarity_color")
        med = m.get("median_7d")
        r["median_7d"] = med
        r["vs_median"] = round((r["price_eur"] / med - 1) * 100, 1) if med else None
        r["stickers"] = json.loads(r["stickers"]) if isinstance(r.get("stickers"), str) else (r.get("stickers") or [])
        out.append(r)
    return out


@app.get("/api/sales")
def api_sales(after: int = 0, before: int = 0, q: str = "", min_price: float = 0, max_price: float = 0,
              limit: int = 80, day_start: int = 0):
    """Live sales, newest first. after=<id> → only sales newer than that id (since your last check)."""
    where, args = ["1=1"], []
    if after:
        where.append("id>?"); args.append(after)
    if before:
        where.append("id<?"); args.append(before)
    for t in search_terms(q):
        where.append("item LIKE ?"); args.append(f"%{t}%")
    if min_price:
        where.append("price_eur>=?"); args.append(min_price)
    if max_price:
        where.append("price_eur<=?"); args.append(max_price)
    w = " AND ".join(where)
    rows = db.q(f"SELECT * FROM sales_feed WHERE {w} ORDER BY id DESC LIMIT ?", (*args, min(max(limit, 1), 500)))
    now = db.now()
    agg = db.q1("""SELECT COUNT(*) n, COALESCE(SUM(price_eur),0) v, COALESCE(MAX(price_eur),0) top
                   FROM sales_feed WHERE ts>?""", (now - 3600,))
    agg24 = db.q1("SELECT COUNT(*) n, COALESCE(SUM(price_eur),0) v FROM sales_feed WHERE ts>?", (now - 86400,))
    # "today" = since midnight on the viewer's own clock (the browser sends its local midnight)
    day_start = day_start if now - 86400 <= day_start <= now else now - (now % 86400)
    today = db.q1("SELECT COUNT(*) n, COALESCE(SUM(price_eur),0) v FROM sales_feed WHERE ts>=?", (day_start,))
    top = db.q("""SELECT item, COUNT(*) n, SUM(price_eur) v, MIN(price_eur) lo, MAX(price_eur) hi,
                         MAX(ts) last FROM sales_feed WHERE ts>=?
                  GROUP BY item ORDER BY n DESC, v DESC LIMIT 3""", (day_start,))
    newest = db.q1("SELECT MAX(id) m FROM sales_feed")
    return {"rows": sales_enrich(rows), "latest_id": newest["m"] or 0,
            "hour": dict(agg), "day": dict(agg24), "today": dict(today),
            "top_today": [{**t, **{k: e[k] for k in ("image", "image_fallback", "rarity_color")}}
                          for t, e in zip(top, sales_enrich([{"item": t["item"], "price_eur": t["lo"], "stickers": None} for t in top]))],
            "connected": skinport_live.stats["connected"],
            "count_after": db.q1(f"SELECT COUNT(*) n FROM sales_feed WHERE {w}", tuple(args))["n"] if after else None}


@app.get("/api/status")
def api_status():
    return db.q("SELECT * FROM source_status ORDER BY source")


# ---------------------------------------------------------------- portfolio
class Holding(BaseModel):
    item: str
    price: float          # in display currency
    qty: int = 1
    market: str = ""
    note: str = ""


class Sell(BaseModel):
    price: float          # in display currency
    market: str = "skinport"


def _to_eur(v):
    cur = config.cfg.get("display_currency", "SEK").upper()
    return v / fx.rates.get(cur, 1.0)


@app.get("/api/portfolio")
def api_portfolio():
    return portfolio.summary()


@app.post("/api/portfolio/holdings")
def api_hold_add(h: Holding):
    return {"id": portfolio.add(h.item.strip(), round(_to_eur(h.price), 2), h.qty, h.market, h.note)}


@app.post("/api/portfolio/holdings/{hid}/sell")
def api_hold_sell(hid: int, s: Sell):
    portfolio.sell(hid, round(_to_eur(s.price), 2), s.market)
    return {"ok": True}


@app.delete("/api/portfolio/holdings/{hid}")
def api_hold_del(hid: int):
    portfolio.delete(hid)
    return {"ok": True}


# ---------------------------------------------------------------- backtesting
@app.get("/api/backtest")
def api_backtest(min_discount: float = 15, min_score: float = 45, hold_days: int = 7,
                 sell_market: str = "skinport", source: str = ""):
    return backtest.run(min_discount, min_score, hold_days, sell_market, source)


@app.get("/api/backtest/grid")
def api_backtest_grid(hold_days: int = 7, sell_market: str = "skinport"):
    return backtest.grid(hold_days, sell_market)
