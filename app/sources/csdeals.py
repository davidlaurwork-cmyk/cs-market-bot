"""CS.Deals public pricing endpoint (lowest marketplace price per item, USD). No key needed.
Unverified format – parsed defensively; problems show on the Status page."""
from urllib.parse import quote
from . import UA
from .. import fx

URL = "https://cs.deals/API/IPricing/GetLowestPrices/v1"


async def fetch(client):
    r = await client.get(URL, params={"appid": 730}, headers=UA, timeout=90)
    r.raise_for_status()
    data = r.json()
    if isinstance(data, dict) and data.get("success") is False:
        raise RuntimeError(f"cs.deals: {data.get('error') or 'success=false'}")
    resp = data.get("response", data) if isinstance(data, dict) else data
    items = resp.get("items") if isinstance(resp, dict) else resp
    if isinstance(items, dict):                       # {name: price} form
        items = [{"marketname": k, "lowest_price": v} for k, v in items.items()]
    out = []
    for it in items or []:
        name = it.get("marketname") or it.get("market_hash_name") or it.get("name")
        raw = it.get("lowest_price", it.get("price"))
        try:
            usd = float(raw)
        except (TypeError, ValueError):
            continue
        if not name or usd <= 0:
            continue
        out.append({"source": "csdeals", "item": name, "price_eur": round(fx.usd_to_eur(usd), 2),
                    "qty": int(it.get("count") or it.get("quantity") or 0),
                    "url": f"https://cs.deals/market/csgo/?name={quote(name)}",
                    "listing_key": f"csdeals:{name}:{usd}", "details": ""})
    if not out:
        raise RuntimeError("cs.deals returned no prices (format may have changed)")
    return out
