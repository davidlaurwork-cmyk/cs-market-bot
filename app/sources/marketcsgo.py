"""market.csgo.com public price list in EUR (lowest ask + volume)."""
from urllib.parse import quote
from . import UA

URL = "https://market.csgo.com/api/v2/prices/EUR.json"


async def fetch(client):
    r = await client.get(URL, headers=UA, timeout=60)
    r.raise_for_status()
    data = r.json()
    if isinstance(data, dict) and data.get("success") is False:
        raise RuntimeError("market.csgo: success=false")
    out = []
    for it in (data.get("items") if isinstance(data, dict) else data) or []:
        name = it.get("market_hash_name")
        try:
            price = float(it.get("price"))
        except (TypeError, ValueError):
            continue
        if not name or price <= 0:
            continue
        out.append({"source": "marketcsgo", "item": name, "price_eur": price,
                    "qty": int(float(it.get("volume") or 0)),
                    "url": f"https://market.csgo.com/en/?search={quote(name)}",
                    "listing_key": f"marketcsgo:{name}:{price}", "details": ""})
    return out
