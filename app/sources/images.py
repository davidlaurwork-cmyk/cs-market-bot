"""Downloads item images (guns, knives, gloves by default) into data/images/ so the
dashboard serves them from the mini PC instead of hot-linking Steam.
Runs after every catalog refresh; files already on disk are skipped."""
import asyncio
import hashlib
import logging
from pathlib import Path

from .. import db, config

log = logging.getLogger("images")
IMG_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "images"
IMG_DIR.mkdir(parents=True, exist_ok=True)
DEFAULT_CATS = ["Knives", "Gloves", "Rifles", "Snipers", "Pistols", "SMGs", "Heavy"]

have = {r["name"] for r in db.q("PRAGMA table_info(catalog)")}
if "local_image" not in have:
    db.x("ALTER TABLE catalog ADD COLUMN local_image TEXT")

progress = {"total": 0, "done": 0, "failed": 0, "running": False}


def settings():
    c = config.src("images")
    cats = c.get("categories", DEFAULT_CATS)
    return {"enabled": c.get("enabled", True), "cats": None if cats == "all" else list(cats),
            "size": int(c.get("size", 128)), "concurrency": int(c.get("concurrency", 6))}


def fname(url):
    return hashlib.sha1(url.encode()).hexdigest()[:20] + ".png"


def local_url(row):
    """Path the browser should use for an item's image: local copy if we have it."""
    if row.get("local_image"):
        return "/img/" + row["local_image"]
    return None


async def fetch_all(client):
    s = settings()
    if not s["enabled"]:
        return 0
    sql = "SELECT item, image, local_image FROM catalog WHERE image IS NOT NULL AND image!=''"
    args = []
    if s["cats"]:
        sql += f" AND category IN ({','.join('?' * len(s['cats']))})"
        args = s["cats"]
    rows = db.q(sql, args)
    by_url = {}
    for r in rows:
        by_url.setdefault(r["image"], []).append(r["item"])

    # link items whose file already exists, queue the rest
    todo, link = [], []
    for url, items in by_url.items():
        f = fname(url)
        if (IMG_DIR / f).exists():
            link += [(f, it) for it in items]
        else:
            todo.append((url, f, items))
    db.xmany("UPDATE catalog SET local_image=? WHERE item=?", link)
    progress.update(total=len(by_url), done=len(by_url) - len(todo), failed=0, running=True)
    db.status_ok("images", progress["done"])
    if not todo:
        progress["running"] = False
        return progress["done"]

    sem = asyncio.Semaphore(s["concurrency"])
    size = f"/{s['size']}fx{s['size']}f"

    async def one(url, f, items):
        async with sem:
            src = url.rstrip("/") + size if "economy/image/" in url else url
            for attempt in range(3):
                try:
                    r = await client.get(src, timeout=30)
                    if r.status_code == 429:
                        await asyncio.sleep(10 * (attempt + 1))
                        continue
                    r.raise_for_status()
                    if not r.headers.get("content-type", "image").startswith("image"):
                        raise ValueError("not an image")
                    tmp = IMG_DIR / (f + ".part")
                    tmp.write_bytes(r.content)
                    tmp.replace(IMG_DIR / f)
                    db.xmany("UPDATE catalog SET local_image=? WHERE item=?", [(f, it) for it in items])
                    progress["done"] += 1
                    if progress["done"] % 100 == 0:
                        db.status_ok("images", progress["done"])
                    return
                except Exception as e:  # noqa
                    if attempt == 2:
                        progress["failed"] += 1
                        log.debug("image failed %s: %s", src, e)
                    await asyncio.sleep(1 + attempt)

    log.info("Downloading %d item images (%d already on disk)", len(todo), progress["done"])
    await asyncio.gather(*(one(*t) for t in todo))
    progress["running"] = False
    db.status_ok("images", progress["done"])
    if progress["failed"] > max(20, progress["total"] * 0.05):
        db.status_err("images", f"{progress['failed']} images failed to download – retried at the next catalog refresh")
    log.info("Images: %d on disk, %d failed", progress["done"], progress["failed"])
    return progress["done"]
