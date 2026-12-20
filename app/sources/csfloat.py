"""CSFloat API – free key from csfloat.com profile -> Developers.
Listings carry float, pattern seed, Doppler phase, stickers and CSFloat's own
float-aware reference price ("Float Appraiser")."""
import asyncio
from . import UA
from .. import fx

BASE = "https://csfloat.com/api/v1/listings"


def _cents_eur(v):
    try:
        return round(fx.usd_to_eur(float(v) / 100), 2)
    except (TypeError, ValueError):
        return None


def parse(data):
    if isinstance(data, dict):
        data = data.get("data") or data.get("listings") or []
    out = []
    for l in data or []:
        item = l.get("item") or {}
        name = item.get("market_hash_name")
        price = l.get("price")
        if not name or price is None:
            continue
        stickers, sticker_val = [], 0.0
        for s in item.get("stickers") or []:
            stickers.append(s.get("name") or str(s.get("stickerId", "?")))
            ref = (s.get("reference") or {}).get("price")
            if ref:
                sticker_val += _cents_eur(ref) or 0
        ref = l.get("reference") or {}
        predicted = ref.get("predicted_price") or ref.get("base_price")
        out.append({
            "source": "csfloat", "item": name,
            "price_eur": _cents_eur(price), "qty": 1,
            "url": f"https://csfloat.com/item/{l.get('id')}",
            "listing_key": f"csfloat:{l.get('id')}",
            "float": item.get("float_value"),
            "seed": item.get("paint_seed"),
            "phase": item.get("phase"),
            "stickers": stickers,
            "sticker_value_eur": round(sticker_val, 2) if sticker_val else None,
            "ref_eur": _cents_eur(predicted) if predicted else None,
            "details": "",
        })
    return out


async def fetch(client, key, watchlist, scan_global, scan_new, min_price_eur):
    headers = {**UA, "Authorization": key}
    out = []

    async def get(params):
        r = await client.get(BASE, params={"type": "buy_now", "limit": 50, **params},
                             headers=headers, timeout=30)
        if r.status_code == 429:
            raise RuntimeError("CSFloat rate limit (429) – raise poll_seconds")
        r.raise_for_status()
        return parse(r.json())

    for name in watchlist:
        out += await get({"market_hash_name": name, "sort_by": "lowest_price", "limit": 20})
        await asyncio.sleep(1.5)
    min_cents = int(min_price_eur * fx.rates["USD"] * 100)
    if scan_new:
        out += await get({"sort_by": "most_recent", "min_price": min_cents})
        await asyncio.sleep(1.5)
    if scan_global:
        out += await get({"sort_by": "highest_discount", "min_price": min_cents})
    return out
