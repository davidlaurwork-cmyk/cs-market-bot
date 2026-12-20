"""Every CS2 item with its image, rarity colour and float range – from the free, open
ByMykel CSGO-API (GitHub). Downloaded once a day; ~60 MB in total."""
import gc

from .. import db
from ..categories import category, WEAR_ABBR

BASE = "https://raw.githubusercontent.com/ByMykel/CSGO-API/main/public/api/en/"
FILES = {"skins_not_grouped.json": None, "stickers.json": "Stickers", "crates.json": "Cases",
         "keychains.json": "Charms", "agents.json": "Agents", "patches.json": "Patches",
         "music_kits.json": "Music kits", "graffiti.json": "Graffiti"}

db.x("""CREATE TABLE IF NOT EXISTS catalog (
    item TEXT PRIMARY KEY, image TEXT, rarity TEXT, rarity_color TEXT, category TEXT,
    weapon TEXT, wear TEXT, stattrak INTEGER, souvenir INTEGER, min_float REAL, max_float REAL)""")


def _rows(data, forced_cat):
    for x in data:
        name = x.get("market_hash_name")
        if not name:
            continue
        rar = x.get("rarity") or {}
        wear = (x.get("wear") or {}).get("name")
        yield (name, x.get("image"), rar.get("name"), rar.get("color"),
               forced_cat or category(name), (x.get("weapon") or {}).get("name"),
               WEAR_ABBR.get(wear), int(bool(x.get("stattrak"))), int(bool(x.get("souvenir"))),
               x.get("min_float"), x.get("max_float"))


async def fetch(client):
    total = 0
    for f, cat in FILES.items():
        r = await client.get(BASE + f, timeout=180)
        r.raise_for_status()
        rows = list(_rows(r.json(), cat))
        del r
        db.xmany("""INSERT INTO catalog(item,image,rarity,rarity_color,category,weapon,wear,stattrak,
                    souvenir,min_float,max_float) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(item) DO UPDATE SET image=excluded.image, rarity=excluded.rarity,
                    rarity_color=excluded.rarity_color, category=excluded.category,
                    weapon=excluded.weapon, wear=excluded.wear, stattrak=excluded.stattrak,
                    souvenir=excluded.souvenir, min_float=excluded.min_float,
                    max_float=excluded.max_float""", rows)
        total += len(rows)
        del rows
        gc.collect()
    return total
