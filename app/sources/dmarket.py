"""DMarket public market endpoint – no key needed for reading listings."""
import asyncio
from urllib.parse import quote
from . import UA
from .. import fx

BASE = "https://api.dmarket.com/exchange/v1/market/items"


async def fetch(client, watchlist):
    out = []
    for name in watchlist:
        r = await client.get(BASE, params={"gameId": "a8db", "title": name, "limit": 30,
                                           "orderBy": "price", "orderDir": "asc",
                                           "currency": "USD"},
                             headers=UA, timeout=30)
        r.raise_for_status()
        for o in r.json().get("objects", []):
            if o.get("title") != name:          # title search is fuzzy – exact matches only
                continue
            try:
                usd = int((o.get("price") or {}).get("USD")) / 100
            except (TypeError, ValueError):
                continue
            extra = o.get("extra") or {}
            fl = extra.get("floatValue")
            out.append({
                "source": "dmarket", "item": name,
                "price_eur": round(fx.usd_to_eur(usd), 2), "qty": 1,
                "url": f"https://dmarket.com/ingame-items/item-list/csgo-skins?title={quote(name)}",
                "listing_key": f"dmarket:{o.get('itemId') or extra.get('offerId')}",
                "float": float(fl) if fl not in (None, "") else None,
                "seed": extra.get("paintSeed"),
                "phase": extra.get("phase") or None,
                "stickers": [s.get("name", "") for s in (extra.get("stickers") or [])],
                "sticker_value_eur": None, "ref_eur": None, "details": "",
            })
        await asyncio.sleep(1.5)
    return out
