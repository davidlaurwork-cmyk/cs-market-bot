"""White.Market – official free exports (no key).
Prices (lowest ask per item, USD): https://api.white.market/docs_partner/rest/prices.html
Products (every listing):          https://api.white.market/docs_partner/5-skins-buy/products.html
The hosts have moved between api.white.market/export/... and export.white.market, so both are tried."""
from urllib.parse import quote
from . import UA
from .. import fx

PRICE_URLS = ["https://export.white.market/v1/prices/730.json",
              "https://api.white.market/export/v1/prices/730.json"]
PRODUCT_URLS = ["https://export.white.market/v1/products/730.json",
                "https://api.white.market/export/v1/products/730.json"]
_ok = {"url": None}


async def _get(client, url):
    r = await client.get(url, headers={**UA, "Accept": "application/json"}, timeout=120)
    r.raise_for_status()
    return r.json()


async def fetch(client):
    errors = []
    urls = [_ok["url"]] if _ok["url"] else PRICE_URLS + PRODUCT_URLS
    for url in urls:
        try:
            data = await _get(client, url)
        except Exception as e:  # noqa
            errors.append(f"{url.split('/')[2]}: {e.__class__.__name__}")
            continue
        out = parse(data, "products" in url)
        if out:
            _ok["url"] = url
            return out
        errors.append(f"{url.split('/')[2]}: empty")
    _ok["url"] = None
    raise RuntimeError("White.Market export unreachable (" + "; ".join(errors) + ")")


def parse(data, products=False):
    items = data if isinstance(data, list) else (data.get("items") or data.get("data") or data.get("products") or [])
    best = {}
    for it in items:
        name = it.get("market_hash_name") or it.get("name_hash") or it.get("name")
        try:
            usd = float(it.get("price"))
        except (TypeError, ValueError):
            continue
        cur = (it.get("currency") or "USD").upper()
        if not name or usd <= 0:
            continue
        eur = fx.usd_to_eur(usd) if cur == "USD" else fx.to_eur(usd, cur)
        b = best.get(name)
        if b is None:
            best[name] = b = {"source": "whitemarket", "item": name, "price_eur": eur, "qty": 0,
                              "url": it.get("market_product_link") or f"https://white.market/market?name={quote(name)}",
                              "listing_key": f"whitemarket:{name}:{usd}", "details": ""}
        elif eur < b["price_eur"]:
            b["price_eur"], b["listing_key"] = eur, f"whitemarket:{name}:{usd}"
        b["qty"] += 1 if products else int(it.get("market_product_count") or 0)
    return list(best.values())
