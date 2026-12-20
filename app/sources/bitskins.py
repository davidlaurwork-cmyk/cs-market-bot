"""BitSkins – lowest price per item. Needs a free API key (bitskins.com → account settings → API).
Prices come in 1/1000 USD. Parsed defensively; problems show on the Status page."""
from urllib.parse import quote
from . import UA
from .. import fx

URL = "https://api.bitskins.com/market/insell/730"


async def fetch(client, key):
    r = await client.post(URL, json={}, headers={**UA, "x-apikey": key, "content-type": "application/json"},
                          timeout=90)
    if r.status_code in (401, 403):
        raise RuntimeError("BitSkins refused the API key – check sources.bitskins.api_key")
    r.raise_for_status()
    data = r.json()
    items = data.get("list") if isinstance(data, dict) else data
    out = []
    for it in items or []:
        name = it.get("name") or it.get("market_hash_name")
        raw = it.get("price_min", it.get("price"))
        try:
            usd = raw / 1000 if isinstance(raw, int) else float(raw)   # v2 API: integer 1/1000 USD
        except (TypeError, ValueError):
            continue
        if not name or usd <= 0:
            continue
        out.append({"source": "bitskins", "item": name, "price_eur": round(fx.usd_to_eur(usd), 2),
                    "qty": int(it.get("quantity") or 0),
                    "url": f"https://bitskins.com/market/cs2?search={quote(name)}",
                    "listing_key": f"bitskins:{name}:{raw}", "details": ""})
    return out
