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


# Steam's priceoverview limit is per IP and undocumented (roughly 20 calls a minute, less when busy).
# On a 429 we keep what we already got, slow down, pause and resume where we stopped next time,
# instead of failing the whole run.
state = {"cursor": 0, "cool_until": 0.0, "backoff": 0, "gap": 0.0}


class RateLimited(RuntimeError):
    pass


async def fetch(client, watchlist, gap):
    import time
    out = []
    if not watchlist:
        return out
    if time.time() < state["cool_until"]:
        mins = round((state["cool_until"] - time.time()) / 60)
        raise RateLimited(f"Steam asked us to slow down – paused, resumes automatically in ~{max(mins, 1)} min")
    gap = max(gap, state["gap"] or 0)
    cur = config.display_currency() if config.display_currency() in STEAM_CUR else "EUR"
    n = len(watchlist)
    start = state["cursor"] % n
    for k in range(n):
        name = watchlist[(start + k) % n]
        r = await client.get(URL, params={"appid": 730, "currency": STEAM_CUR[cur], "market_hash_name": name},
                             headers=UA, timeout=30)
        if r.status_code == 429:
            state["cursor"] = (start + k) % n
            state["backoff"] = min(max(state["backoff"] * 2, 600), 3600)
            state["cool_until"] = time.time() + state["backoff"]
            state["gap"] = min(max(gap, 6) * 1.5, 30)
            if out:
                return out                       # keep what we got; the pause starts now
            raise RateLimited(f"Steam asked us to slow down – paused {state['backoff'] // 60} min, "
                              f"then continues at {state['gap']:.0f}s between requests")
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
    state["cursor"], state["backoff"] = 0, 0
    return out
