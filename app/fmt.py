from . import config, fx


def money(eur):
    if eur is None:
        return "–"
    cur = config.cfg.get("display_currency", "SEK").upper()
    v = eur * fx.rates.get(cur, 1.0)
    if cur == "SEK":
        return f"{v:,.0f} kr".replace(",", " ")
    return f"{v:,.2f} {'€' if cur == 'EUR' else '$'}"


def deal_line(d):
    star = "🔥 " if d.get("hot") else ""
    return (f"{star}{d['item']} — {money(d['price_eur'])} on {d['source']} "
            f"({d['discount_pct']}% · score {d.get('score') or '–'})")


ABBR = {"fn": "Factory New", "mw": "Minimal Wear", "ft": "Field-Tested", "ww": "Well-Worn",
        "bs": "Battle-Scarred", "st": "StatTrak", "kara": "Karambit", "bayo": "Bayonet",
        "deagle": "Desert Eagle", "m4": "M4A", "ak": "AK-47", "usp": "USP-S", "glock": "Glock-18"}


def search_terms(q):
    """'ak redline ft' -> ['AK-47', 'redline', 'Field-Tested'] for LIKE matching."""
    return [ABBR.get(t.lower(), t) for t in q.replace("|", " ").split() if t][:6]
