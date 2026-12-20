"""Push hot deals to ntfy (phone), Discord (webhook) and Telegram."""
import logging

from . import config, db
from .fmt import money

log = logging.getLogger("notify")
telegram = None        # set by main when the Telegram bot is running

KIND = {"underpriced": "Underpriced", "arbitrage": "Arbitrage", "rare_pattern": "💎 Rare pattern"}


def muted():
    return int(db.kv_get("mute_until", 0) or 0) > db.now()


async def push(client, d):
    n = config.notify()
    if muted() or not d.get("hot") or (d.get("score") or 0) < float(n.get("min_score", 0)) \
            and d.get("kind") != "rare_pattern":
        return
    title = f"🔥 {KIND.get(d['kind'], d['kind'])} · score {d.get('score')} · {d['discount_pct']}%"
    body = (f"{d['item']}\n{money(d['price_eur'])} on {d['source']} "
            f"({'sells for' if d['kind'] == 'arbitrage' else 'fair'} {money(d['ref_eur'])}, "
            f"est. profit {money(d['profit_eur'])})")
    if d.get("details"):
        body += f"\n{d['details']}"

    if n.get("ntfy_enabled"):
        try:
            await client.post(n.get("ntfy_server", "https://ntfy.sh").rstrip("/"),
                              json={"topic": n["ntfy_topic"], "title": title, "message": body,
                                    "click": d.get("url") or "", "tags": ["moneybag"], "priority": 4},
                              timeout=15)
        except Exception as e:  # noqa
            log.warning("ntfy failed: %s", e)

    if n.get("discord_webhook"):
        try:
            fields = [{"name": "Price", "value": money(d["price_eur"]), "inline": True},
                      {"name": "Fair / sell", "value": money(d["ref_eur"]), "inline": True},
                      {"name": "Score", "value": str(d.get("score")), "inline": True},
                      {"name": "Market", "value": d["source"], "inline": True},
                      {"name": "Gap", "value": f"{d['discount_pct']}%", "inline": True},
                      {"name": "Est. profit", "value": money(d["profit_eur"]), "inline": True}]
            if d.get("float") is not None:
                fields.append({"name": "Float", "value": f"{d['float']:.5f}", "inline": True})
            if d.get("details"):
                fields.append({"name": "Notes", "value": d["details"][:1000], "inline": False})
            await client.post(n["discord_webhook"], json={"username": "CS2 Market Bot", "embeds": [{
                "title": f"{KIND.get(d['kind'], d['kind'])}: {d['item']}"[:250], "url": d.get("url"),
                "color": 0xF0A830 if d["kind"] != "arbitrage" else 0x58A6FF, "fields": fields}]},
                timeout=15)
        except Exception as e:  # noqa
            log.warning("discord failed: %s", e)

    if telegram:
        await telegram.send_deal(d)
