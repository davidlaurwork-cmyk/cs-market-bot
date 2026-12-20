"""Discover: the whole CS2 market as one sortable table (like a token screener, for skins)."""
import time
from datetime import date, timedelta

from . import db, forecast, analyzer
from .categories import category, ORDER

_cache = {"ts": 0, "rows": None}
TTL = 45
TF_REF = {"24h": (1, "median_7d"), "7d": (7, "median_30d"), "30d": (30, "median_90d")}


def _build():
    stats = db.q("""SELECT s.item, s.median_24h, s.median_7d, s.median_30d, s.median_90d,
                    s.min_7d, s.max_7d, s.volume_24h, s.volume_7d, s.volume_30d,
                    c.image, c.rarity, c.rarity_color, c.category, c.wear, c.stattrak, c.souvenir,
                    c.min_float, c.max_float, c.local_image
                    FROM stats s LEFT JOIN catalog c ON c.item = s.item
                    WHERE s.median_7d IS NOT NULL OR s.median_30d IS NOT NULL""")
    lows, steam = {}, {}
    # Steam prices: Steam's own (watchlist, exact) win; otherwise CS.Deals' Steam price for every item
    for r in db.q("SELECT item, price_eur FROM steam_ref WHERE ts > ?", (db.now() - 3 * 86400,)):
        steam[r["item"]] = r["price_eur"]
    for l in db.q("SELECT item, source, price_eur, qty, url FROM latest"):
        if l["source"] == "steam":
            steam[l["item"]] = l["price_eur"]
            continue
        cur = lows.get(l["item"])
        if cur is None:
            lows[l["item"]] = {"source": l["source"], "price": l["price_eur"], "url": l["url"],
                               "listings": l["qty"] or 0, "markets": 1}
        else:
            cur["listings"] += l["qty"] or 0
            cur["markets"] += 1
            if l["price_eur"] < cur["price"]:
                cur.update(source=l["source"], price=l["price_eur"], url=l["url"])
    t = date.today()
    days = {n: (t - timedelta(days=n)).isoformat() for n in (1, 7, 30)}
    refs = {}
    for r in db.q(f"SELECT item, day, median FROM daily WHERE day IN ({','.join('?' * 3)})",
                  list(days.values())):
        refs.setdefault(r["item"], {})[r["day"]] = r["median"]
    out = []
    for s in stats:
        it = s["item"]
        low = lows.get(it)
        fair = s["median_7d"] or s["median_30d"]
        now = s["median_24h"] if (s["volume_24h"] or 0) >= 2 else fair
        price = low["price"] if low else None
        ch = {}
        for tf, (n, fallback) in TF_REF.items():
            ref = (refs.get(it) or {}).get(days[n]) or s[fallback]
            ch[tf] = round((now / ref - 1) * 100, 2) if now and ref else None
        out.append({
            **s, "category": s["category"] or category(it), "fair": fair, "now": now,
            "price": price, "source": low["source"] if low else None, "url": low["url"] if low else None,
            "listings": low["listings"] if low else 0, "markets": low["markets"] if low else 0,
            "steam": steam.get(it), "change": ch,
            "turnover": round((s["volume_7d"] or 0) * (fair or 0), 2),
            "gap": round((fair - price) / fair * 100, 2) if fair and price else None,
            "steam_premium": round((steam[it] / price - 1) * 100, 1) if price and steam.get(it) else None,
            "below_low": round((s["min_7d"] - price) / s["min_7d"] * 100, 2)
            if price and s["min_7d"] and price < s["min_7d"] else None,
        })
    return out


def base():
    if _cache["rows"] is None or time.time() - _cache["ts"] > TTL:
        _cache["rows"] = _build()
        _cache["ts"] = time.time()
    return _cache["rows"]


SORTS = {"turnover": lambda r: r["turnover"], "price": lambda r: r["price"] or 0,
         "sold": lambda r: r["volume_7d"] or 0, "listings": lambda r: r["listings"],
         "gap": lambda r: r["gap"] if r["gap"] is not None else -999,
         "name": lambda r: r["item"]}


def query(tab="top", tf="24h", cat="", q="", min_price=None, max_price=None, sort="", desc=True,
          offset=0, limit=60, min_volume=0):
    rows = base()
    if cat:
        rows = [r for r in rows if r["category"] == cat]
    if q:
        from .fmt import search_terms
        terms = [t.lower() for t in search_terms(q)]
        rows = [r for r in rows if all(t in r["item"].lower() for t in terms)]
    if min_price is not None:
        rows = [r for r in rows if (r["price"] or r["fair"] or 0) >= min_price]
    if max_price is not None:
        rows = [r for r in rows if (r["price"] or r["fair"] or 0) <= max_price]
    if min_volume:
        rows = [r for r in rows if (r["volume_7d"] or 0) >= min_volume]

    chg = lambda r: r["change"][tf] if r["change"][tf] is not None else -999
    if tab == "trending":
        rows = [r for r in rows if (r["volume_7d"] or 0) >= 10 and r["change"][tf] is not None]
        key = chg
    elif tab == "deals":
        rows = [r for r in rows if r["gap"] and r["gap"] > 0 and (r["volume_7d"] or 0) >= 5]
        key = SORTS["gap"]
    elif tab == "lows":
        rows = [r for r in rows if r["below_low"] and (r["volume_7d"] or 0) >= 5]
        key = lambda r: r["below_low"]
    elif tab == "watch":
        wl = set(analyzer.watchlist())
        rows = [r for r in rows if r["item"] in wl]
        key = SORTS["turnover"]
    else:
        key = SORTS["turnover"]
    if sort == "change":
        key = chg
    elif sort in SORTS:
        key = SORTS[sort]
    rows = sorted(rows, key=key, reverse=desc)
    total = len(rows)
    page = rows[offset:offset + limit]
    return {"total": total, "rows": _enrich(page, tf)}


def _enrich(page, tf):
    if not page:
        return []
    items = [r["item"] for r in page]
    since = (date.today() - timedelta(days=30)).isoformat()
    spark = {}
    for r in db.q(f"""SELECT item, median FROM daily WHERE day>=? AND median>0
                      AND item IN ({','.join('?' * len(items))}) ORDER BY day""", [since, *items]):
        spark.setdefault(r["item"], []).append(round(r["median"], 2))
    deals = {r["item"]: r for r in db.q(
        f"""SELECT item, MAX(score) AS score, COUNT(*) AS n FROM deals WHERE ts>? AND dismissed=0
            AND item IN ({','.join('?' * len(items))}) GROUP BY item""", [db.now() - 86400, *items])}
    wl = set(analyzer.watchlist())
    out = []
    for r in page:
        sp = spark.get(r["item"]) or []
        if len(sp) < 4:      # bootstrap from sale medians until daily history exists
            sp = [v for v in (r["median_90d"], r["median_30d"], r["median_7d"], r["median_24h"]) if v]
        f = forecast.analyze(r["item"])
        img, fb = _img(r, 96)
        d = deals.get(r["item"]) or {}
        out.append({k: r[k] for k in ("item", "rarity", "rarity_color", "category", "wear", "stattrak",
                                      "souvenir", "fair", "price", "source", "url", "listings",
                                      "markets", "steam", "turnover", "gap", "steam_premium",
                                      "below_low", "volume_24h", "volume_7d", "min_float", "max_float")}
                   | {"image": img, "image_fallback": fb, "change": r["change"][tf], "spark": sp,
                      "liquidity": f["liquidity"], "vol_pct": f["vol_pct_week"],
                      "forecast_pct": f["forecast_pct"], "signal": f["signal"],
                      "deal_score": d.get("score"), "deals_24h": d.get("n", 0),
                      "watched": r["item"] in wl})
    return out


def steam_img(url, size):
    if url and "economy/image/" in url and not url.rstrip("/").endswith("f"):
        return url.rstrip("/") + f"/{size}fx{size}f"
    return url or None


def _img(r, size):
    """(image, fallback): the downloaded copy first, Steam's image server as the fallback."""
    remote = steam_img(r.get("image"), size)
    if r.get("local_image"):
        return "/img/" + r["local_image"], remote
    return remote, None


def tickers(n=24):
    rows = [r for r in base() if (r["volume_7d"] or 0) >= 30 and r["change"]["24h"] is not None
            and (r["fair"] or 0) >= 1]
    rows.sort(key=lambda r: abs(r["change"]["24h"]), reverse=True)
    out = []
    for r in rows[:n]:
        img, fb = _img(r, 40)
        out.append({"item": r["item"], "image": img, "image_fallback": fb, "price": r["now"], "change": r["change"]["24h"],
                    "rarity_color": r["rarity_color"]})
    return out


def categories():
    counts = {}
    for r in base():
        counts[r["category"]] = counts.get(r["category"], 0) + 1
    return [{"category": c, "count": counts.get(c, 0)} for c in ORDER if counts.get(c)]


def summary():
    st = db.q("SELECT * FROM source_status")
    live = sum(1 for s in st if s["last_ok"] and db.now() - s["last_ok"] < 7200
               and not (s["last_error_ts"] and s["last_error_ts"] > s["last_ok"]))
    d = db.q1("SELECT COUNT(*) AS n, SUM(hot) AS hot FROM deals WHERE ts>?", (db.now() - 86400,))
    rows = base()
    return {"sources_live": live, "sources": len(st), "items": len(rows),
            "priced": sum(1 for r in rows if r["price"]),
            "listings": sum(r["listings"] for r in rows),
            "turnover_7d": round(sum(r["turnover"] for r in rows), 0),
            "deals_24h": d["n"] or 0, "hot_24h": d["hot"] or 0,
            "watchlist": len(analyzer.watchlist())}
