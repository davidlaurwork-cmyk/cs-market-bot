"""White.Market – official free price export (lowest ask per item, USD).
Docs: https://api.white.market/docs_partner/rest/prices.html"""
from urllib.parse import quote
from . import UA
from .. import fx

URL = "https://api.white.market/export/v1/prices/730.json"


async def fetch(client):
    r = await client.get(URL, headers=UA, timeout=90)
    r.raise_for_status()
    data = r.json()
    items = data if isinstance(data, list) else (data.get("items") or data.get("data") or [])
    out = []
    for it in items:
        name = it.get("market_hash_name") or it.get("name_hash") or it.get("name")
        try:
            usd = float(it.get("price"))
        except (TypeError, ValueError):
            continue
        if not name or usd <= 0:
            continue
        out.append({"source": "whitemarket", "item": name, "price_eur": round(fx.usd_to_eur(usd), 2),
                    "qty": int(it.get("market_product_count") or 0),
                    "url": it.get("market_product_link") or f"https://white.market/market?name={quote(name)}",
                    "listing_key": f"whitemarket:{name}:{usd}", "details": ""})
    return out
