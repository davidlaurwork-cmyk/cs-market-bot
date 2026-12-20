"""Your public Steam CS2 inventory -> {market_hash_name: (qty, tradable_qty)}"""
from collections import defaultdict
from . import UA

URL = "https://steamcommunity.com/inventory/{sid}/730/2"


async def fetch(client, steam_id64):
    counts = defaultdict(lambda: [0, 0])
    start = None
    for _ in range(10):                       # pages of 1000 (max 10k items)
        params = {"l": "english", "count": 1000}
        if start:
            params["start_assetid"] = start
        r = await client.get(URL.format(sid=steam_id64), params=params, headers=UA, timeout=30)
        if r.status_code == 403:
            raise RuntimeError("Inventory is private – set it to Public in Steam privacy settings")
        if r.status_code == 429:
            raise RuntimeError("Steam rate limit (429) on inventory – try later")
        r.raise_for_status()
        d = r.json() or {}
        desc = {(x["classid"], x.get("instanceid", "0")): x for x in d.get("descriptions") or []}
        for a in d.get("assets") or []:
            de = desc.get((a["classid"], a.get("instanceid", "0")))
            if not de or not de.get("marketable"):
                continue
            n = int(a.get("amount", 1))
            c = counts[de["market_hash_name"]]
            c[0] += n
            if de.get("tradable"):
                c[1] += n
        if not d.get("more_items"):
            break
        start = d.get("last_assetid")
    return dict(counts)
