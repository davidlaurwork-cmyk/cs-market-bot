"""DMarket Marketplace API v2 – GET /marketplace-api/v2/offers (the old /exchange/v1/market/items
now answers 410 Gone). Requests are signed with your free DMarket API key pair
(dmarket.com -> Settings -> Trading API): Ed25519 over METHOD + path + ?query + timestamp,
exactly like DMarket's reference client github.com/dmarket/dm-trading-tools.
Read-only: this module only lists offers, it never buys."""
import asyncio
import time
from urllib.parse import quote, urlencode
from . import UA
from .. import fx

API = "https://api.dmarket.com"
PATH = "/marketplace-api/v2/offers"


class NeedsKey(RuntimeError):
    pass


def _sign_headers(public_key, secret_key, method, path, query):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    ts = str(int(time.time()))
    seed = bytes.fromhex(secret_key.strip())[:32]           # secret = 32-byte seed + 32-byte public key
    sig = Ed25519PrivateKey.from_private_bytes(seed).sign((method + path + query + ts).encode())
    return {"X-Api-Key": public_key.strip(), "X-Sign-Date": ts, "X-Request-Sign": "dmar ed25519 " + sig.hex()}


def _usd(o):
    """Price of one offer in USD, whatever shape v2 uses (priceCents string, price{amount}, price{USD} cents)."""
    for k in ("priceCents", "price_cents"):
        if o.get(k) not in (None, ""):
            return int(o[k]) / 100
    p = o.get("price")
    if isinstance(p, dict):
        if p.get("USD") not in (None, ""):
            return int(p["USD"]) / 100
        if p.get("amount") not in (None, ""):
            a = str(p["amount"])
            return float(a) if "." in a else int(a) / 100
    if isinstance(p, (int, float, str)) and str(p):
        return float(p)
    return None


async def fetch(client, watchlist, public_key="", secret_key=""):
    out, signed = [], bool(public_key and secret_key)
    for name in watchlist:
        params = {"gameId": "a8db", "title": name, "limit": 50, "orderBy": "price", "orderDir": "asc",
                  "offerType": "all"}
        query = "?" + urlencode(params, quote_via=quote)
        headers = {**UA, **(_sign_headers(public_key, secret_key, "GET", PATH, query) if signed else {})}
        r = await client.get(API + PATH + query, headers=headers, timeout=30)
        if r.status_code in (401, 403):
            raise NeedsKey("DMarket needs a free API key pair in config.yaml (dmarket.com -> Settings -> Trading API)"
                           if not signed else f"DMarket refused the API keys ({r.status_code}) – check dmarket.public_key/secret_key")
        if r.status_code == 429:
            await asyncio.sleep(10)
            continue
        r.raise_for_status()
        data = r.json()
        offers = data.get("offers") or data.get("objects") or data.get("items") or data.get("data") or []
        for o in offers:
            title = o.get("title") or (o.get("item") or {}).get("title") or (o.get("attributes") or {}).get("title")
            if title and title != name:          # title filter is a prefix match – exact only
                continue
            usd = _usd(o)
            if not usd:
                continue
            extra = o.get("extra") or o.get("attributes") or {}
            fl = extra.get("floatValue") or extra.get("float") or o.get("floatValue")
            oid = o.get("offerId") or o.get("id") or o.get("itemId") or extra.get("offerId")
            out.append({
                "source": "dmarket", "item": name,
                "price_eur": fx.usd_to_eur(usd), "qty": 1,
                "url": f"https://dmarket.com/ingame-items/item-list/csgo-skins?title={quote(name)}",
                "listing_key": f"dmarket:{oid or f'{name}:{usd}'}",
                "float": float(fl) if fl not in (None, "") else None,
                "seed": extra.get("paintSeed"),
                "phase": extra.get("phase") or None,
                "stickers": [s.get("name", "") for s in (extra.get("stickers") or []) if isinstance(s, dict)],
                "sticker_value_eur": None, "ref_eur": None, "details": "",
            })
        await asyncio.sleep(1.5)
    return out
