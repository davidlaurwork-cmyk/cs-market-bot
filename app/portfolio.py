"""Portfolio: your Steam inventory value over time + your own buy/sell log with P&L."""
from . import db, config
from .sources import inventory


def _prices(item):
    st = db.q1("SELECT median_7d, median_30d FROM stats WHERE item=?", (item,)) or {}
    lows = db.q("SELECT source, price_eur FROM latest WHERE item=? ORDER BY price_eur", (item,))
    cheapest = next((l for l in lows if l["source"] != "steam"), None)
    steam = next((l["price_eur"] for l in lows if l["source"] == "steam"), None)
    fair = st.get("median_7d") or st.get("median_30d") or (cheapest or {}).get("price_eur")
    return fair, cheapest, steam


async def refresh_inventory(client):
    sid = str(config.portfolio().get("steam_id64") or "").strip()
    if not sid:
        raise RuntimeError("Set portfolio.steam_id64 in config.yaml to track your inventory")
    counts = await inventory.fetch(client, sid)
    ts = db.now()
    db.x("DELETE FROM inventory")
    db.xmany("INSERT INTO inventory(item,qty,tradable,ts) VALUES(?,?,?,?)",
             [(k, v[0], v[1], ts) for k, v in counts.items()])
    snapshot()
    return len(counts)


def snapshot():
    s = summary(light=True)
    db.x("""INSERT INTO portfolio_value(day,inventory_eur,holdings_eur,items) VALUES(?,?,?,?)
            ON CONFLICT(day) DO UPDATE SET inventory_eur=excluded.inventory_eur,
            holdings_eur=excluded.holdings_eur, items=excluded.items""",
         (db.today(), s["inventory_total"], s["open_value"], s["inventory_count"]))


def summary(light=False):
    fee = config.fee(config.portfolio().get("sell_fee_market", "skinport"))
    inv = []
    total = 0.0
    count = 0
    for r in db.q("SELECT * FROM inventory"):
        fair, cheapest, steam = _prices(r["item"])
        val = (fair or 0) * r["qty"]
        total += val
        count += r["qty"]
        inv.append({**r, "fair": fair, "value": round(val, 2), "steam": steam,
                    "cheapest": cheapest["price_eur"] if cheapest else None,
                    "cheapest_source": cheapest["source"] if cheapest else None})
    inv.sort(key=lambda x: -x["value"])

    open_, closed = [], []
    open_val = unreal = real = cost_open = 0.0
    for h in db.q("SELECT * FROM holdings ORDER BY buy_ts DESC"):
        cost = h["buy_price_eur"] * h["qty"]
        if h["sell_price_eur"] is not None:
            p = h["sell_price_eur"] * h["qty"] * (1 - config.fee(h["sell_market"] or "skinport")) - cost
            real += p
            closed.append({**h, "profit": round(p, 2), "roi": round(p / cost * 100, 1) if cost else 0})
        else:
            fair, _, _ = _prices(h["item"])
            now_v = (fair or h["buy_price_eur"]) * h["qty"]
            p = now_v * (1 - fee) - cost
            open_val += now_v
            cost_open += cost
            unreal += p
            open_.append({**h, "fair": fair, "value": round(now_v, 2), "profit": round(p, 2),
                          "roi": round(p / cost * 100, 1) if cost else 0})
    out = {"inventory_total": round(total, 2), "inventory_after_fee": round(total * (1 - fee), 2),
           "inventory_count": count, "open_value": round(open_val, 2), "open_cost": round(cost_open, 2),
           "unrealized": round(unreal, 2), "realized": round(real, 2), "fee": fee}
    if light:
        return out
    hist = db.q("SELECT * FROM portfolio_value ORDER BY day")
    last = db.q1("SELECT MAX(ts) AS ts FROM inventory")
    return {**out, "inventory": inv[:300], "open": open_, "closed": closed[:200], "history": hist,
            "inventory_updated": last["ts"] if last else None,
            "steam_id_set": bool(config.portfolio().get("steam_id64"))}


def add(item, price_eur, qty=1, market="", note="", ts=None):
    cur = db.x("""INSERT INTO holdings(item,qty,buy_price_eur,buy_ts,buy_market,note)
                  VALUES(?,?,?,?,?,?)""", (item, qty, price_eur, ts or db.now(), market, note))
    return cur.lastrowid


def sell(hid, price_eur, market="skinport"):
    db.x("UPDATE holdings SET sell_price_eur=?, sell_ts=?, sell_market=? WHERE id=?",
         (price_eur, db.now(), market, hid))


def delete(hid):
    db.x("DELETE FROM holdings WHERE id=?", (hid,))
