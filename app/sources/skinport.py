"""Skinport public API – no key needed. Rate limit: 8 requests / 5 min, cached 5 min."""
from . import UA
from .. import db

BASE = "https://api.skinport.com/v1"
HEADERS = {**UA, "Accept-Encoding": "br"}


async def fetch_items(client):
    r = await client.get(f"{BASE}/items", params={"app_id": 730, "currency": "EUR", "tradable": 0},
                         headers=HEADERS, timeout=60)
    r.raise_for_status()
    out = []
    for it in r.json():
        price = it.get("min_price")
        if price is None:
            continue
        name = it["market_hash_name"]
        out.append({
            "source": "skinport", "item": name, "price_eur": float(price),
            "qty": int(it.get("quantity") or 0),
            "url": it.get("item_page") or it.get("market_page"),
            "listing_key": f"skinport:{name}:{price}",
            "details": "",
        })
    return out


async def fetch_sales(client):
    """Sales history for every item -> stats table (the 'fair price')."""
    r = await client.get(f"{BASE}/sales/history", params={"app_id": 730, "currency": "EUR"},
                         headers=HEADERS, timeout=90)
    r.raise_for_status()
    rows, daily = [], []
    ts, day = db.now(), db.today()
    for it in r.json():
        d1 = it.get("last_24_hours") or {}
        d7 = it.get("last_7_days") or {}
        d30 = it.get("last_30_days") or {}
        d90 = it.get("last_90_days") or {}
        name = it["market_hash_name"]
        rows.append((name, d1.get("median"), d7.get("median"), d30.get("median"), d90.get("median"),
                     d30.get("avg"), d7.get("min"), d7.get("max"),
                     d1.get("volume") or 0, d7.get("volume") or 0, d30.get("volume") or 0, ts))
        med = d1.get("median") if (d1.get("volume") or 0) >= 2 else d7.get("median")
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
