"""Waxpeer public price list (lowest ask per item). Prices come in USD * 1000."""
from urllib.parse import quote
from . import UA
from .. import fx

URL = "https://api.waxpeer.com/v1/prices"


async def fetch(client):
    r = await client.get(URL, params={"game": "csgo", "minified": 0}, headers=UA, timeout=60)
    r.raise_for_status()
    data = r.json()
    if isinstance(data, dict) and data.get("success") is False:
        raise RuntimeError(data.get("msg") or "waxpeer: success=false")
    items = data.get("items") if isinstance(data, dict) else data
    out = []
    for it in items or []:
        name = it.get("name") or it.get("market_hash_name")
        raw = it.get("min") if it.get("min") is not None else it.get("price")
        if not name or not raw:
            continue
        # classic API: integer in 1/1000 USD; newer responses: decimal USD
        usd = raw / 1000 if isinstance(raw, int) else float(raw)
        out.append({"source": "waxpeer", "item": name,
                    "price_eur": round(fx.usd_to_eur(usd), 2),
                    "qty": int(it.get("count") or 0),
                    "url": f"https://waxpeer.com/?game=csgo&search={quote(name)}",
                    "listing_key": f"waxpeer:{name}:{raw}", "details": ""})
    return out
