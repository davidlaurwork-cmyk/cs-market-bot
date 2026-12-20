"""Skinport live sale feed: every item sold on Skinport, the moment it sells.
Docs: https://docs.skinport.com/websocket/sale-feed (socket.io + msgpack parser, prices in cents).
Runs as one long-lived connection and reconnects by itself."""
import asyncio
import json
import logging
from . import UA
from .. import db, fx, config

log = logging.getLogger("skinport_live")
SUPPORTED = {"AUD", "BRL", "CAD", "CHF", "CNY", "CZK", "DKK", "EUR", "GBP", "HRK", "NOK", "PLN", "RUB", "SEK", "TRY", "USD"}
URL = "https://skinport.com"
stats = {"connected": False, "sold": 0, "since": None, "tries": 0}
# Skinport sits behind Cloudflare, which is stricter with obvious bots on the websocket upgrade
BROWSER = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
           "Origin": "https://skinport.com", "Accept-Language": "en-US,en;q=0.9"}


class Blocked(RuntimeError):
    pass


def _ws_url(url):
    u = url.rstrip("/").replace("https://", "wss://").replace("http://", "ws://")
    return u + "/socket.io/?EIO=4&transport=websocket"


async def _session_feed(cur, on_sales):
    """One connection: Engine.IO v4 over a websocket opened with a real Chrome TLS/HTTP2
    fingerprint (curl_cffi), Socket.IO packets encoded with msgpack like Skinport's
    socket.io-msgpack-parser. Plain Python clients get a Cloudflare 403; this looks like Chrome."""
    import msgpack
    from curl_cffi.requests import AsyncSession
    from curl_cffi.const import CurlWsFlag
    url = config.src("skinport_live").get("url", URL)
    async with AsyncSession(impersonate="chrome") as s:
        try:
            ctx = s.ws_connect(_ws_url(url), headers={"Origin": "https://skinport.com"}, timeout=20)
            ws = await ctx.__aenter__()
        except Exception as e:  # noqa  handshake refused – find out why with one normal request
            try:
                r = await s.get(url.rstrip("/") + "/socket.io/", params={"EIO": 4, "transport": "polling"}, timeout=15)
                code = r.status_code
            except Exception:  # noqa
                code = None
            if code in (403, 503):
                raise Blocked(f"Skinport's Cloudflare refused the connection (HTTP {code})")
            raise RuntimeError(f"{e.__class__.__name__}: {str(e)[:120]}")
        try:
            data, flags = await ws.recv(timeout=20)               # Engine.IO open: 0{"sid":..,"pingInterval":..}
            if not (isinstance(data, (bytes, bytearray)) and data[:1] == b"0"):
                raise RuntimeError(f"unexpected handshake {data[:40]!r}")
            ping_timeout = (json.loads(data[1:]).get("pingInterval", 25000) + json.loads(data[1:]).get("pingTimeout", 20000)) / 1000
            await ws.send(msgpack.dumps({"type": 0, "nsp": "/"}), CurlWsFlag.BINARY)            # Socket.IO CONNECT
            joined = False
            while True:
                data, flags = await ws.recv(timeout=ping_timeout + 10)
                if flags & CurlWsFlag.CLOSE:
                    raise RuntimeError("Skinport closed the connection")
                if flags & CurlWsFlag.TEXT or (data[:1] in (b"2", b"3", b"1", b"6") and not flags & CurlWsFlag.BINARY):
                    if data[:1] == b"2":                                   # ping -> pong
                        await ws.send(b"3", CurlWsFlag.TEXT)
                    elif data[:1] == b"1":
                        raise RuntimeError("Skinport closed the session")
                    continue
                pkt = msgpack.loads(data)
                t = pkt.get("type")
                if t == 0 and not joined:                                  # CONNECT ack -> join the feed
                    await ws.send(msgpack.dumps({"type": 2, "nsp": "/",
                                                 "data": ["saleFeedJoin", {"currency": cur, "locale": "en", "appid": 730}]}),
                                  CurlWsFlag.BINARY)
                    joined = True
                    stats["connected"] = True
                    db.status_ok("skinport_live", stats["sold"])
                elif t == 4:
                    raise RuntimeError(f"Skinport refused the feed: {pkt.get('data')}")
                elif t == 1:
                    raise RuntimeError("Skinport disconnected the feed")
                elif t == 2:
                    ev = pkt.get("data") or []
                    if len(ev) >= 2 and ev[0] == "saleFeed":
                        await on_sales(ev[1])
        finally:
            stats["connected"] = False
            try:
                await ctx.__aexit__(None, None, None)
            except Exception:  # noqa
                pass


async def run(on_sales):
    """Keep the feed open forever. Back off gently on hiccups and hard on a Cloudflare block, so
    retries never make the block (or Skinport's API limit for this IP) worse."""
    delay, blocked = 10, 0
    while True:
        cur = _cur()

        async def feed(data):
            if not isinstance(data, dict) or data.get("eventType") != "sold":
                return
            rows = [r for r in (parse(x, cur) for x in data.get("sales") or []) if r]
            new = await asyncio.to_thread(store, rows)
            if new:
                stats["sold"] += len(new)
                db.status_ok("skinport_live", stats["sold"])
                await on_sales(new)

        try:
            await _session_feed(cur, feed)
            delay, blocked = 10, 0
        except asyncio.CancelledError:
            raise
        except Blocked as e:
            blocked += 1
            delay = min(900 * 2 ** (blocked - 1), 3600)           # 15 min, 30 min, then hourly
            log.warning("skinport live feed: %s", e)
            db.status_err("skinport_live", f"{e} – trying again in {delay // 60} min")
        except Exception as e:  # noqa
            log.warning("skinport live feed: %s", e)
            db.status_err("skinport_live", f"Live sale feed: {e} – reconnecting")
            delay = min(delay * 2, 300)
        await asyncio.sleep(delay)
