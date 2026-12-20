"""Skinport public API – no key needed. Rate limit: 8 requests / 5 min, cached 5 min."""
from . import UA
from .. import db, fx, config

# currencies Skinport can price in (docs.skinport.com/items)
SUPPORTED = {"AUD", "BRL", "CAD", "CHF", "CNY", "CZK", "DKK", "EUR", "GBP", "HRK", "NOK", "PLN", "RUB", "SEK", "TRY", "USD"}


def _cur():
    c = config.display_currency()
    return c if c in SUPPORTED else "EUR"

BASE = "https://api.skinport.com/v1"
HEADERS = {**UA, "Accept-Encoding": "br"}


class RateLimited(RuntimeError):
    pass


def _auth():
    """Your own Skinport API key: requests then count against the key's own limit instead of
    your home network's (docs.skinport.com/introduction/rate-limits)."""
    import base64
    c = config.src("skinport")
    cid, sec = str(c.get("client_id") or "").strip(), str(c.get("client_secret") or "").strip()
    if not (cid and sec):
        return {}
    return {"Authorization": "Basic " + base64.b64encode(f"{cid}:{sec}".encode()).decode()}


async def _get(client, path, params, min_gap):
    """GET with Skinport's limits respected across restarts: the API allows 8 requests per 5 min
    and caches for 5 min, so asking sooner than min_gap after the last call (even from before a
    restart/update) only burns the allowance. Returns None when it's too soon to ask again."""
    # /items and /sales/history share 8 requests per fixed 5-minute window, and every request sent
    # while limited extends the block by a whole window – so after a 429 we stay completely quiet.
    import random
    import time
    now = time.time()
    quiet = float(db.kv_get("skinport_quiet_until", 0) or 0)
    if now < quiet:
        raise RateLimited(f"Skinport rate limit – keeping the last prices, staying quiet so the block can end "
                          f"(asking again in ~{max(1, round((quiet - now) / 60))} min)")
    key = f"skinport_last:{path}"
    last = float(db.kv_get(key, 0) or 0)
    if last > now:                                   # an old penalty wait parked in the future
        raise RateLimited(f"Skinport rate limit – keeping the last prices, asking again in ~{max(1, round((last + min_gap - now) / 60))} min")
    if now - last < min_gap + random.uniform(0, 30):
        return None
    db.kv_set(key, str(now))
    r = await client.get(f"{BASE}{path}", params=params, headers={**HEADERS, **_auth()}, timeout=90)
    if r.status_code == 429:
        wait = max(int(r.headers.get("retry-after") or 0), 420)
        db.kv_set("skinport_quiet_until", str(time.time() + wait))
        raise RateLimited(f"Skinport rate limit – keeping the last prices, asking again in ~{round(wait / 60)} min")
    if r.status_code == 401:
        raise RuntimeError("Skinport rejected the API key in config.yaml (skinport.client_id / client_secret)")
    r.raise_for_status()
    return r


async def fetch_items(client):
    cur = _cur()
    r = await _get(client, "/items", {"app_id": 730, "currency": cur, "tradable": 0}, 330)
    if r is None:
        return None
    out = []
    for it in r.json():
        price = it.get("min_price")
        if price is None:
            continue
        name = it["market_hash_name"]
        out.append({
            "source": "skinport", "item": name, "price_eur": fx.to_eur(float(price), cur),
            "qty": int(it.get("quantity") or 0),
            "url": it.get("item_page") or it.get("market_page"),
            "listing_key": f"skinport:{name}:{price}",
            "details": "",
        })
    return out


async def fetch_sales(client):
    """Sales history for every item -> stats table (the 'fair price')."""
    cur = _cur()
    conv = lambda v: fx.to_eur(float(v), cur) if v is not None else None
    r = await _get(client, "/sales/history", {"app_id": 730, "currency": cur}, 1800)
    if r is None:
        return None
    rows, daily = [], []
    ts, day = db.now(), db.today()
    for it in r.json():
        d1 = it.get("last_24_hours") or {}
        d7 = it.get("last_7_days") or {}
        d30 = it.get("last_30_days") or {}
        d90 = it.get("last_90_days") or {}
        name = it["market_hash_name"]
        rows.append((name, conv(d1.get("median")), conv(d7.get("median")), conv(d30.get("median")),
                     conv(d90.get("median")), conv(d30.get("avg")), conv(d7.get("min")), conv(d7.get("max")),
                     d1.get("volume") or 0, d7.get("volume") or 0, d30.get("volume") or 0, ts))
        med = conv(d1.get("median") if (d1.get("volume") or 0) >= 2 else d7.get("median"))
        if med:
            daily.append((day, name, med, d1.get("volume") or 0))
    db.xmany("""INSERT INTO stats(item,median_24h,median_7d,median_30d,median_90d,avg_30d,min_7d,
                max_7d,volume_24h,volume_7d,volume_30d,ts) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(item) DO UPDATE SET median_24h=excluded.median_24h,
                median_7d=excluded.median_7d, median_30d=excluded.median_30d,
                median_90d=excluded.median_90d,
                avg_30d=excluded.avg_30d, min_7d=excluded.min_7d, max_7d=excluded.max_7d,
                volume_24h=excluded.volume_24h, volume_7d=excluded.volume_7d,
                volume_30d=excluded.volume_30d, ts=excluded.ts""", rows)
    # daily snapshot (latest value of the day wins) – feeds forecasts and backtests
    db.xmany("""INSERT INTO daily(day,item,median,volume) VALUES(?,?,?,?)
                ON CONFLICT(day,item) DO UPDATE SET median=excluded.median,
                volume=excluded.volume""", daily)
    return len(rows)
