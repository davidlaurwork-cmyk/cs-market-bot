"""CS.Deals public API v1 – every CS2 price in one call (lowest listing, cents USD).
Docs: https://cs.deals/docs/reference/market-data/prices-all
Needs a free personal key: cs.deals -> Settings -> API (sent as 'Authorization: Bearer csd_...')."""
from urllib.parse import quote
from . import UA
from .. import fx, db

HOSTS = ["https://api.cs.deals", "https://cs.deals/api", "https://cs.deals"]
PATH = "/public/v1/prices/all"
_host = {"ok": None}


class NeedsKey(RuntimeError):
    pass


async def fetch(client, key):
    if not key:
        raise NeedsKey("No CS.Deals API key in config.yaml (free: cs.deals -> Settings -> API)")
    headers = {**UA, "Authorization": f"Bearer {key}", "Accept": "application/json"}
    last = None
    for host in ([_host["ok"]] if _host["ok"] else HOSTS):
        try:
            r = await client.get(host + PATH, params={"app_id": 730}, headers=headers, timeout=90)
        except Exception as e:  # noqa  DNS / connect problems: try the next host
            last = e
            continue
        if r.status_code in (401, 403):
            raise NeedsKey(f"CS.Deals refused the API key ({r.status_code}) – check csdeals.api_key in config.yaml")
        if r.status_code == 404 or "json" not in r.headers.get("content-type", ""):
            last = RuntimeError(f"{host}{PATH}: HTTP {r.status_code}")
            continue
        r.raise_for_status()
        _host["ok"] = host
        return parse(r.json())
    raise RuntimeError(f"CS.Deals API unreachable: {last}")


def parse(data):
    rows = data.get("prices", []) if isinstance(data, dict) else data
    out, steam = [], []
    for it in rows or []:
        if it.get("app_id") not in (None, 730):
            continue
        name, cents = it.get("market_hash_name"), it.get("lowest_listing_price")
        mp = it.get("market_price")                       # CS.Deals' Steam Market price, cents USD
        if name and mp:
            steam.append((name, fx.usd_to_eur(int(mp) / 100)))
        if not name or not cents:
            continue
        usd = int(cents) / 100
        out.append({"source": "csdeals", "item": name, "price_eur": fx.usd_to_eur(usd),
                    "qty": int(it.get("stock") or it.get("listing_count") or 0),
                    "url": f"https://cs.deals/market/csgo/?name={quote(name)}",
                    "listing_key": f"csdeals:{name}:{cents}", "details": ""})
    if steam:      # Steam prices for every item in one go – Steam itself only allows one item per request
        ts = db.now()
        db.xmany("""INSERT INTO steam_ref(item, price_eur, ts) VALUES(?,?,?)
                    ON CONFLICT(item) DO UPDATE SET price_eur=excluded.price_eur, ts=excluded.ts""",
                 [(n, p, ts) for n, p in steam])
        db.status_ok("steam_ref", len(steam))
    if not out:
        raise RuntimeError("CS.Deals returned no prices")
    return out
