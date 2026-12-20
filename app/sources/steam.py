"""Steam Community Market priceoverview – very strict per-IP rate limit, watchlist only."""
import asyncio
import re
from . import UA, steam_url
from .. import db

URL = "https://steamcommunity.com/market/priceoverview/"


def parse_price(s):
    """'1.234,56€' / '12,34€' / '$12.34' / '12,--€' -> float"""
    if not s:
        return None
    s = re.sub(r"[^\d,.]", "", s.replace("--", "00"))
    if not s:
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


async def fetch(client, watchlist, gap):
    out = []
    for name in watchlist:
        r = await client.get(URL, params={"appid": 730, "currency": 3, "market_hash_name": name},
                             headers=UA, timeout=30)
        if r.status_code == 429:
            raise RuntimeError("Steam rate limit hit (429) – increase poll_seconds")
        r.raise_for_status()
        d = r.json()
        if d.get("success"):
            low = parse_price(d.get("lowest_price"))
            med = parse_price(d.get("median_price"))
            vol = int(str(d.get("volume", "0")).replace(",", "").replace(".", "") or 0)
            db.x("""INSERT INTO stats(item,steam_median,steam_volume,ts) VALUES(?,?,?,?)
                    ON CONFLICT(item) DO UPDATE SET steam_median=excluded.steam_median,
                    steam_volume=excluded.steam_volume""", (name, med, vol, db.now()))
            if low:
                out.append({"source": "steam", "item": name, "price_eur": low, "qty": vol,
                            "url": steam_url(name), "listing_key": f"steam:{name}:{low}",
                            "details": f"24h volume {vol}"})
        await asyncio.sleep(gap)
    return out
