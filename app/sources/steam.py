"""Steam Community Market priceoverview – very strict per-IP rate limit, watchlist only."""
import asyncio
import re
from . import UA, steam_url
from .. import db, fx, config

# Steam currency ids (partner.steamgames.com/doc/store/pricing/currencies)
STEAM_CUR = {"USD": 1, "GBP": 2, "EUR": 3, "CHF": 4, "PLN": 6, "NOK": 9, "SEK": 33, "CZK": 44, "DKK": 45}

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
    cur = config.display_currency() if config.display_currency() in STEAM_CUR else "EUR"
    for name in watchlist:
        r = await client.get(URL, params={"appid": 730, "currency": STEAM_CUR[cur], "market_hash_name": name},
                             headers=UA, timeout=30)
        if r.status_code == 429:
            raise RuntimeError("Steam rate limit hit (429) – increase poll_seconds")
        r.raise_for_status()
        d = r.json()
        if d.get("success"):
            low = parse_price(d.get("lowest_price"))
            med = parse_price(d.get("median_price"))
            low = fx.to_eur(low, cur) if low else None
            med = fx.to_eur(med, cur) if med else None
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
