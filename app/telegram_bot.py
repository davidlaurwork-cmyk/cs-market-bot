"""Telegram bot: deal alerts with buttons + commands. Uses long polling, so no open
ports or public IP are needed."""
import asyncio
import html
import logging

from . import db, config, forecast, portfolio, analyzer
from .fmt import money, search_terms

log = logging.getLogger("telegram")
HELP = """<b>CS2 Market Bot</b>
/price &lt;item&gt; – prices on every market, fair value, trend, forecast
/deals [n] – best deals from the last 24 h
/hot – hot deals only
/top – biggest risers and fallers today
/watch &lt;item&gt; · /unwatch &lt;item&gt; · /watchlist
/portfolio – inventory value and your P&amp;L
/status – are all markets working?
/mute &lt;hours&gt; · /unmute – pause alerts"""


def e(s):
    return html.escape(str(s if s is not None else ""))


def find_item(query):
    terms = search_terms(query)
    if not terms:
        return []
    sql = "SELECT item FROM stats WHERE " + " AND ".join(["item LIKE ?"] * len(terms))
    return [r["item"] for r in db.q(sql + " ORDER BY volume_30d DESC LIMIT 5",
                                    [f"%{t}%" for t in terms])]


class TelegramBot:
    def __init__(self, client):
        t = config.notify().get("telegram") or {}
        self.client = client
        self.token = t.get("bot_token", "")
        self.allowed = {int(x) for x in t.get("allowed_chat_ids") or []}
        self.base = f"https://api.telegram.org/bot{self.token}"

    async def api(self, method, **params):
        r = await self.client.post(f"{self.base}/{method}", json=params, timeout=70)
        data = r.json()
        if not data.get("ok"):
            raise RuntimeError(f"telegram {method}: {data.get('description')}")
        return data["result"]

    async def say(self, chat, text, buttons=None):
        p = {"chat_id": chat, "text": text[:4000], "parse_mode": "HTML",
             "disable_web_page_preview": True}
        if buttons:
            p["reply_markup"] = {"inline_keyboard": buttons}
        try:
            await self.api("sendMessage", **p)
        except Exception as ex:  # noqa
            log.warning("send failed: %s", ex)

    # ------------------------------------------------------------------ alerts
    async def send_deal(self, d):
        kind = {"underpriced": "Underpriced", "arbitrage": "Arbitrage",
                "rare_pattern": "💎 RARE PATTERN"}.get(d["kind"], d["kind"])
        lines = [f"🔥 <b>{e(kind)}</b> · score <b>{d.get('score')}</b>",
                 f"<b>{e(d['item'])}</b>",
                 f"{money(d['price_eur'])} on {e(d['source'])} · "
                 f"{'sells for' if d['kind'] == 'arbitrage' else 'fair'} {money(d['ref_eur'])} "
                 f"(<b>{d['discount_pct']}%</b>)",
                 f"Est. profit after fee: {money(d['profit_eur'])}"]
        if d.get("float") is not None:
            lines.append(f"Float {d['float']:.5f}" + (f" · seed {d['seed']}" if d.get("seed") else ""))
        if d.get("details"):
            lines.append(f"<i>{e(d['details'])}</i>")
        btn = [[{"text": "🔗 Open listing", "url": d["url"]}]] if d.get("url") else []
        if d.get("id"):
            btn.append([{"text": "➕ Watch", "callback_data": f"w:{d['id']}"},
                        {"text": "✅ I bought it", "callback_data": f"b:{d['id']}"},
                        {"text": "🙈 Hide", "callback_data": f"d:{d['id']}"}])
        for chat in self.allowed:
            await self.say(chat, "\n".join(lines), btn)

    # ------------------------------------------------------------------ commands
    async def cmd(self, chat, text):
        parts = text.strip().split(maxsplit=1)
        c = parts[0].split("@")[0].lower()
        arg = parts[1] if len(parts) > 1 else ""

        if c in ("/start", "/help"):
            return await self.say(chat, HELP)

        if c == "/price":
            hits = find_item(arg)
            if not hits:
                return await self.say(chat, "No item found. Try e.g. <code>/price redline ft</code>")
            item = hits[0]
            st = db.q1("SELECT * FROM stats WHERE item=?", (item,)) or {}
            fc = forecast.analyze(item)
            rows = db.q("SELECT source, price_eur, url FROM latest WHERE item=? ORDER BY price_eur", (item,))
            msg = [f"<b>{e(item)}</b>"]
            for i, r in enumerate(rows):
                msg.append(f"{'🟢' if i == 0 else '▫️'} {e(r['source'])}: {money(r['price_eur'])}")
            msg += [f"\nFair (7d median): {money(st.get('median_7d'))}",
                    f"Sold 24h/7d: {st.get('volume_24h', '–')}/{st.get('volume_7d', '–')} · "
                    f"liquidity {fc['liquidity']}/100",
                    f"Trend: {fc['signal']} ({fc['trend_pct_week']}%/week)",
                    f"7-day forecast: {money(fc['forecast_7d'])} "
                    f"({money(fc['forecast_lo'])}–{money(fc['forecast_hi'])})"]
            if len(hits) > 1:
                msg.append("\nAlso: " + ", ".join(e(h) for h in hits[1:4]))
            btn = [[{"text": f"Cheapest: {rows[0]['source']} ↗", "url": rows[0]["url"]}]] if rows else None
            return await self.say(chat, "\n".join(msg), btn)

        if c in ("/deals", "/hot"):
            n = int(arg) if arg.isdigit() else 5
            sql = "SELECT * FROM deals WHERE dismissed=0 AND ts>?" + (" AND hot=1" if c == "/hot" else "")
            ds = db.q(sql + " ORDER BY score DESC LIMIT ?", (db.now() - 86400, min(n, 20)))
            if not ds:
                return await self.say(chat, "No deals in the last 24 h.")
            out = []
            for d in ds:
                out.append(f"{'🔥' if d['hot'] else '•'} <b>{e(d['item'])}</b>\n"
                           f"   {money(d['price_eur'])} on {e(d['source'])} · {d['discount_pct']}% · "
                           f"score {d['score']} · <a href=\"{e(d['url'])}\">open</a>")
            return await self.say(chat, "\n".join(out))

        if c == "/top":
            q = """SELECT item, median_24h, ROUND((median_24h-median_7d)*100.0/median_7d,1) AS ch
                   FROM stats WHERE median_7d>=2 AND volume_7d>=20 AND volume_24h>=3 AND median_24h>0"""
            up = db.q(q + " ORDER BY ch DESC LIMIT 5")
            dn = db.q(q + " ORDER BY ch ASC LIMIT 5")
            f = lambda r: f"{e(r['item'])} {money(r['median_24h'])} ({'+' if r['ch'] > 0 else ''}{r['ch']}%)"
            return await self.say(chat, "<b>📈 Rising</b>\n" + "\n".join(map(f, up)) +
                                  "\n\n<b>📉 Falling</b>\n" + "\n".join(map(f, dn)))

        if c in ("/watch", "/unwatch"):
            hits = find_item(arg)
            if not hits:
                return await self.say(chat, "Item not found.")
            if c == "/watch":
                db.x("INSERT OR IGNORE INTO watchlist(item,added) VALUES(?,?)", (hits[0], db.now()))
                return await self.say(chat, f"➕ Watching <b>{e(hits[0])}</b>")
            db.x("DELETE FROM watchlist WHERE item=?", (hits[0],))
            return await self.say(chat, f"Removed <b>{e(hits[0])}</b>")

        if c == "/watchlist":
            wl = analyzer.watchlist()
            return await self.say(chat, "<b>Watchlist</b>\n" + ("\n".join(f"• {e(i)}" for i in wl)
                                                               or "Empty."))

        if c == "/portfolio":
            s = portfolio.summary(light=True)
            return await self.say(chat, f"<b>Portfolio</b>\nInventory: {money(s['inventory_total'])} "
                                        f"({s['inventory_count']} items)\n"
                                        f"After selling fees: {money(s['inventory_after_fee'])}\n"
                                        f"Open trades: {money(s['open_value'])} · unrealized "
                                        f"{money(s['unrealized'])}\nRealized P&amp;L: {money(s['realized'])}")

        if c == "/status":
            rows = db.q("SELECT * FROM source_status ORDER BY source")
            out = []
            for r in rows:
                ok = r["last_ok"] and db.now() - r["last_ok"] < 3600
                out.append(f"{'✅' if ok else '❌'} {e(r['source'])}"
                           + ("" if ok else f" – {e((r['last_error'] or '')[:80])}"))
            return await self.say(chat, "\n".join(out) or "Starting…")

        if c == "/mute":
            h = float(arg) if arg.replace(".", "", 1).isdigit() else 2
            db.kv_set("mute_until", db.now() + int(h * 3600))
            return await self.say(chat, f"🔕 Alerts muted for {h:g} h. /unmute to resume.")
        if c == "/unmute":
            db.kv_set("mute_until", 0)
            return await self.say(chat, "🔔 Alerts on.")

        return await self.say(chat, "Unknown command. /help")

    async def callback(self, cq):
        chat = cq["message"]["chat"]["id"]
        if chat not in self.allowed:
            return
        kind, _, did = (cq.get("data") or "").partition(":")
        d = db.q1("SELECT * FROM deals WHERE id=?", (int(did),)) if did.isdigit() else None
        text = "?"
        if d and kind == "w":
            db.x("INSERT OR IGNORE INTO watchlist(item,added) VALUES(?,?)", (d["item"], db.now()))
            text = "Added to watchlist"
        elif d and kind == "b":
            portfolio.add(d["item"], d["price_eur"], 1, d["source"], "from Telegram alert")
            text = "Added to your portfolio ✅"
        elif d and kind == "d":
            db.x("UPDATE deals SET dismissed=1 WHERE id=?", (d["id"],))
            text = "Hidden"
        try:
            await self.api("answerCallbackQuery", callback_query_id=cq["id"], text=text)
        except Exception:  # noqa
            pass

    async def run(self):
        offset = int(db.kv_get("tg_offset", 0) or 0)
        while True:
            try:
                ups = await self.api("getUpdates", offset=offset, timeout=50,
                                     allowed_updates=["message", "callback_query"])
                db.status_ok("telegram", len(self.allowed))
                for u in ups:
                    offset = u["update_id"] + 1
                    db.kv_set("tg_offset", offset)
                    if "callback_query" in u:
                        await self.callback(u["callback_query"])
                        continue
                    m = u.get("message") or {}
                    chat = (m.get("chat") or {}).get("id")
                    text = m.get("text") or ""
                    if not chat or not text.startswith("/"):
                        continue
                    if chat not in self.allowed:
                        if text.startswith("/start"):
                            await self.say(chat, f"Your chat id is <code>{chat}</code>.\nAdd it to "
                                                 "<code>allowed_chat_ids</code> in config.yaml and restart.")
                        continue
                    try:
                        await self.cmd(chat, text)
                    except Exception as ex:  # noqa
                        log.exception("command failed")
                        await self.say(chat, f"Error: {e(ex)}")
            except asyncio.CancelledError:
                raise
            except Exception as ex:  # noqa
                db.status_err("telegram", ex)
                await asyncio.sleep(10)
