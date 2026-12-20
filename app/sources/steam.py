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
state = {"cursor": 0, "cool_until": 0.0, "backoff": 0, "gap": 0.0, "page": 0, "total": 0}


class RateLimited(RuntimeError):
    pass


async def fetch(client, watchlist, gap):
    import time
    _restore()
    out = []
    if time.time() < state["cool_until"]:
        mins = round((state["cool_until"] - time.time()) / 60)
        raise RateLimited(f"Steam asked us to slow down – paused, resumes automatically in ~{max(mins, 1)} min")
    if not watchlist:
        return out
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
            _hit_limit(gap)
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
    db.kv_set("steam_backoff", "0")
    return out


SEARCH = "https://steamcommunity.com/market/search/render/"


def _hit_limit(gap):
    import time
    prev = int(db.kv_get("steam_backoff", 0) or 0)
    state["backoff"] = min(max(max(state["backoff"], prev) * 2, 600), 3600)
    state["cool_until"] = time.time() + state["backoff"]
    state["gap"] = min(max(gap, 6) * 1.5, 30)
    db.kv_set("steam_backoff", str(state["backoff"]))
    db.kv_set("steam_cool_until", str(state["cool_until"]))
    db.kv_set("steam_gap", str(state["gap"]))


def _restore():
    if not state.get("restored"):
        state["restored"] = True
        state["cool_until"] = float(db.kv_get("steam_cool_until", 0) or 0)
        state["gap"] = float(db.kv_get("steam_gap", 0) or 0)
        state["backoff"] = int(db.kv_get("steam_backoff", 0) or 0)


async def sweep(client, pages, gap):
    """Whole Steam market, 100 items per request (search/render, prices in USD cents).
    A few pages per run, resuming where the last run stopped: ~25k items ≈ 250 requests,
    so a full pass takes a few hours at a polite pace without tripping Steam's limit."""
    import time
    out = []
    if pages <= 0 or state.get("sweep_gone") or time.time() < state["cool_until"]:
        return out
    gap = max(gap, state["gap"] or 0)
    for _ in range(pages):
        start = state["page"] * 100
        r = await client.get(SEARCH, params={"appid": 730, "norender": 1, "count": 100, "start": start,
                                             "sort_column": "name", "sort_dir": "asc", "search_descriptions": 0},
                             headers=UA, timeout=30)
        if r.status_code == 429:
            _hit_limit(gap)
            break
        if r.status_code == 404:              # removed in Valve's Nov 2026 market rebuild
            state["sweep_gone"] = True
            break
        r.raise_for_status()
        d = r.json()
        if not d.get("success"):
            break
        state["total"] = int(d.get("total_count") or 0)
        for it in d.get("results") or []:
            name, cents = it.get("hash_name"), it.get("sell_price")
            if not name or not cents:
                continue
            usd = int(cents) / 100
            out.append({"source": "steam", "item": name, "price_eur": fx.usd_to_eur(usd),
                        "qty": int(it.get("sell_listings") or 0), "url": steam_url(name),
                        "listing_key": f"steam:{name}:{cents}", "details": f"{it.get('sell_listings', 0)} listed"})
        state["page"] += 1
        if start + 100 >= state["total"]:
            state["page"] = 0                  # full pass done, start over
            break
        await asyncio.sleep(gap)
    return out


_one_cache = {}


async def price_one(client, name):
    """Steam's own price for ONE item, asked live when you open or search an item.
    Respects the shared pause (so it never extends a block) and caches for 10 min.
    Returns (price_eur or None, note)."""
    import time
    _restore()
    hit = _one_cache.get(name)
    if hit and time.time() - hit[2] < 600:
        return hit[0], hit[1]
    if time.time() < state["cool_until"]:
        return None, "paused"
    cur = config.display_currency() if config.display_currency() in STEAM_CUR else "EUR"
    try:
        r = await client.get(URL, params={"appid": 730, "currency": STEAM_CUR[cur], "market_hash_name": name},
                             headers=UA, timeout=15)
    except Exception:  # noqa
        return None, "unreachable"
    if r.status_code == 429:
        _hit_limit(max(state["gap"] or 0, 12))
        return None, "paused"
    if r.status_code != 200:
        return None, f"HTTP {r.status_code}"
    d = r.json()
    low = parse_price(d.get("lowest_price")) if d.get("success") else None
    eur = fx.to_eur(low, cur) if low else None
    _one_cache[name] = (eur, "steam" if eur else "none", time.time())
    return eur, "steam" if eur else "none"
