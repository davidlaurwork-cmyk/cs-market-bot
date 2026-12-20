"""Skinport live sale feed: every item sold on Skinport, the moment it sells.
Docs: https://docs.skinport.com/websocket/sale-feed (socket.io + msgpack parser, prices in cents).
Runs as one long-lived connection and reconnects by itself."""
import asyncio
import json
import logging
import socketio
from . import UA
from .. import db, fx, config

log = logging.getLogger("skinport_live")
SUPPORTED = {"AUD", "BRL", "CAD", "CHF", "CNY", "CZK", "DKK", "EUR", "GBP", "HRK", "NOK", "PLN", "RUB", "SEK", "TRY", "USD"}
URL = "https://skinport.com"
stats = {"connected": False, "sold": 0, "since": None, "tries": 0}
# Skinport sits behind Cloudflare, which is stricter with obvious bots on the websocket upgrade
BROWSER = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
           "Origin": "https://skinport.com", "Accept-Language": "en-US,en;q=0.9"}


async def _probe(url):
    """Why did the connection fail? Ask the socket.io handshake directly and report the HTTP status."""
    import httpx
    try:
        async with httpx.AsyncClient(timeout=15, headers=BROWSER) as c:
            r = await c.get(url.rstrip("/") + "/socket.io/", params={"EIO": 4, "transport": "polling"})
        if r.status_code == 200:
            return "handshake OK, websocket upgrade refused"
        return f"Skinport answered HTTP {r.status_code}" + (" (Cloudflare block)" if "cloudflare" in r.text.lower() or r.status_code in (403, 503) else "")
    except Exception as e:  # noqa
        return f"{e.__class__.__name__}: {e}"


def _cur():
    c = config.display_currency()
    return c if c in SUPPORTED else "EUR"


def parse(sale, cur):
    """One 'sold' entry -> row dict (prices converted to EUR like everything else in the bot)."""
    name = sale.get("marketHashName") or sale.get("marketName")
    cents = sale.get("salePrice")
    if not name or cents in (None, ""):
        return None
    c = (sale.get("currency") or cur).upper()
    price = fx.to_eur(int(cents) / 100, c)
    sug = sale.get("suggestedPrice")
    url = sale.get("url")
    link = (f"https://skinport.com/item/{url}/{sale.get('saleId')}" if url and sale.get("saleId")
            else sale.get("link") or f"https://skinport.com/market?search={name}")
    stickers = [s.get("name") for s in (sale.get("stickers") or []) if isinstance(s, dict) and s.get("name")]
    wear = sale.get("wear")
    return {"source": "skinport", "sale_id": f"skinport:{sale.get('saleId') or sale.get('id') or f'{name}:{cents}'}",
            "item": name, "price_eur": round(price, 4),
            "suggested_eur": round(fx.to_eur(int(sug) / 100, c), 4) if sug else None,
            "wear": float(wear) if wear not in (None, "") else None,
            "pattern": sale.get("pattern"), "stickers": json.dumps(stickers) if stickers else None, "url": link}


def store(rows):
    ts = db.now()
    new = []
    for r in rows:
        cur = db.x("""INSERT OR IGNORE INTO sales_feed(source,sale_id,item,price_eur,suggested_eur,wear,pattern,stickers,url,ts)
                      VALUES(?,?,?,?,?,?,?,?,?,?)""",
                   (r["source"], r["sale_id"], r["item"], r["price_eur"], r["suggested_eur"], r["wear"],
                    r["pattern"], r["stickers"], r["url"], ts))
        if getattr(cur, "rowcount", 1):
            r["ts"] = ts
            r["id"] = getattr(cur, "lastrowid", None)
            new.append(r)
    return new


async def run(on_sales):
    """Keep a connection open forever; on_sales(list_of_rows) is called for each batch of sales."""
    delay = 5
    while True:
        cur = _cur()
        sio = socketio.AsyncClient(serializer="msgpack", reconnection=False, logger=False, engineio_logger=False)
        done = asyncio.Event()

        @sio.on("saleFeed")
        async def _feed(data):
            if not isinstance(data, dict) or data.get("eventType") != "sold":
                return
            rows = [r for r in (parse(s, cur) for s in data.get("sales") or []) if r]
            new = await asyncio.to_thread(store, rows)
            if new:
                stats["sold"] += len(new)
                db.status_ok("skinport_live", stats["sold"])
                await on_sales(new)

        @sio.event
        async def connect():
            stats["connected"] = True
            await sio.emit("saleFeedJoin", {"currency": cur, "locale": "en", "appid": 730})
            db.status_ok("skinport_live", stats["sold"])

        @sio.event
        async def disconnect(*_):
            stats["connected"] = False
            done.set()

        try:
            url = config.src("skinport_live").get("url", URL)
            stats["tries"] += 1
            # alternate: plain websocket (what Skinport's docs use), then polling-then-upgrade
            transports = ["websocket"] if stats["tries"] % 2 else ["polling", "websocket"]
            await sio.connect(url, transports=transports, wait_timeout=20, headers=BROWSER)
            delay = 5
            await done.wait()
        except asyncio.CancelledError:
            await sio.disconnect()
            raise
        except Exception as e:  # noqa
            stats["connected"] = False
            why = await _probe(config.src("skinport_live").get("url", URL))
            log.warning("skinport live feed: %s (%s)", e, why)
            db.status_err("skinport_live", f"Live sale feed: {e} ({why}) – reconnecting")
        finally:
            try:
                await sio.disconnect()
            except Exception:  # noqa
                pass
        await asyncio.sleep(delay)
        delay = min(delay * 2, 300)
