"""Stores offers, values every listing (float/pattern/phase aware), scores and logs deals."""
import json

from . import db, config, pricing, forecast, scoring

db.x("CREATE INDEX IF NOT EXISTS idx_latest_item ON latest(item)")
BULK = {"skinport", "waxpeer", "marketcsgo", "whitemarket", "csdeals", "bitskins"}       # whole-market price lists


def watchlist():
    return [r["item"] for r in db.q("SELECT item FROM watchlist ORDER BY item")]


def store(source, offers, wl):
    ts = db.now()
    lowest = {}
    for o in offers:
        cur = lowest.get(o["item"])
        if o["price_eur"] and (cur is None or o["price_eur"] < cur["price_eur"]):
            lowest[o["item"]] = o
    db.xmany("""INSERT INTO latest(source,item,price_eur,qty,url,ts,listed_eur) VALUES(?,?,?,?,?,?,?)
                ON CONFLICT(source,item) DO UPDATE SET price_eur=excluded.price_eur,
                qty=excluded.qty, url=excluded.url, ts=excluded.ts, listed_eur=excluded.listed_eur""",
             [(source, o["item"], o["price_eur"], o.get("qty"), o["url"], ts, o.get("listed_eur", o["price_eur"]))
              for o in lowest.values()])
    wls = set(wl)
    db.xmany("INSERT INTO history(ts,source,item,price_eur,qty) VALUES(?,?,?,?,?)",
             [(ts, source, o["item"], o["price_eur"], o.get("qty")) for o in lowest.values()
              if o["item"] in wls])
    # individual listings with attributes -> float / phase models
    db.xmany("""INSERT OR REPLACE INTO listings(listing_key,ts,source,item,price_eur,float,seed,
                phase,stickers,sticker_value_eur,ref_eur,url) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
             [(o["listing_key"], ts, source, o["item"], o["price_eur"], o.get("float"),
               o.get("seed"), o.get("phase"), json.dumps(o.get("stickers") or []),
               o.get("sticker_value_eur"), o.get("ref_eur"), o["url"])
              for o in offers if o.get("float") is not None or o.get("phase")])
    if source == "skinport":
        day = db.today()
        db.xmany("""INSERT INTO daily(day,item,min_ask) VALUES(?,?,?)
                    ON CONFLICT(day,item) DO UPDATE SET min_ask=excluded.min_ask""",
                 [(day, o["item"], o["price_eur"]) for o in lowest.values()])


def _recent_dup(d):
    recent = db.q("SELECT price_eur FROM deals WHERE item=? AND source=? AND kind=? AND ts>?",
                  (d["item"], d["source"], d["kind"], db.now() - 3600))
    return any(abs(r["price_eur"] - d["price_eur"]) <= d["price_eur"] * 0.02 for r in recent)


def _insert_deal(d):
    if _recent_dup(d):
        return None
    cols = ["ts", "source", "item", "kind", "price_eur", "ref_eur", "discount_pct", "profit_eur",
            "hot", "url", "details", "listing_key", "score", "float", "seed", "phase", "basis",
            "sticker_value_eur", "forecast_pct", "liquidity", "flags"]
    d["ts"] = db.now()
    cur = db.x(f"INSERT OR IGNORE INTO deals({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
               [d.get(c) for c in cols])
    if not cur.rowcount:
        return None
    d["id"] = cur.lastrowid
    db.x("INSERT INTO history(ts,source,item,price_eur,qty) VALUES(?,?,?,?,1)",
         (d["ts"], d["source"], d["item"], d["price_eur"]))
    return d


def find_deals(source, offers, wl):
    r = config.deals()
    min_disc = float(r.get("min_discount_pct", 12))
    min_score = float(r.get("min_score", 45))
    hot_score = float(r.get("hot_score", 75))
    cand_pct = float(r.get("candidate_log_pct", 5))
    pmin, pmax = float(r.get("min_price_eur", 2)), float(r.get("max_price_eur", 5000))
    min_vol = int(r.get("min_weekly_volume", 5))
    arb_min = float(r.get("arbitrage_min_profit_pct", 8))
    whole = r.get("scan_whole_market", True)
    sell_steam = r.get("arbitrage_sell_to_steam", False)
    resell_fee = config.fee("skinport")
    wls = set(wl)
    new, cands = [], []
    day = db.today()

    for o in offers:
        price = o["price_eur"]
        item = o["item"]
        if not price or not (pmin <= price <= pmax):
            continue
        if source in BULK and not whole and item not in wls:
            continue
        has_attr = o.get("float") is not None or o.get("phase") or o.get("seed") is not None

        # cheap pre-check so we don't value 25k plain items in depth
        skip_value = False
        if not has_attr and not o.get("ref_eur"):
            st = db.q1("SELECT median_7d FROM stats WHERE item=?", (item,))
            if st and st["median_7d"] and price > st["median_7d"] * (1 - cand_pct / 100):
                skip_value = True

        # ---------- 1) underpriced vs its own fair value ----------
        if not skip_value:
            fv = pricing.fair_value(o)
            if fv:
                fair = fv["fair"]
                disc = (fair - price) / fair * 100
                if disc >= cand_pct or fv["pattern"]:
                    fc = forecast.analyze(item)
                    net_pct = (fair * (1 - resell_fee) - price) / price * 100
                    sc, parts = scoring.score(disc, net_pct, fc["liquidity"], fc["forecast_pct"],
                                              fv["confidence"])
                    cands.append((o["listing_key"], db.now(), day, source, item, price, fair,
                                  round(disc, 1), sc, fc["liquidity"]))
                    vol_ok = fv["volume_7d"] >= min_vol or fv["basis"] == "CSFloat appraiser"
                    is_pat = bool(fv["pattern"]) and disc >= 0
                    if is_pat or (disc >= min_disc and sc >= min_score and vol_ok):
                        notes = list(fv["flags"])
                        if disc > 60:
                            notes.append("⚠ huge gap – check wear/phase/stickers")
                        d = _insert_deal(dict(
                            source=source, item=item, kind="rare_pattern" if is_pat else "underpriced",
                            price_eur=price, ref_eur=fair, discount_pct=round(disc, 1),
                            profit_eur=round(fair * (1 - resell_fee) - price, 2),
                            hot=int(sc >= hot_score or is_pat), url=o["url"],
                            details=" · ".join(notes), listing_key=o["listing_key"], score=sc,
                            float=o.get("float"), seed=o.get("seed"), phase=o.get("phase"),
                            basis=fv["basis"], sticker_value_eur=o.get("sticker_value_eur"),
                            forecast_pct=fc["forecast_pct"], liquidity=fc["liquidity"],
                            flags=json.dumps({"flags": fv["flags"], "score_parts": parts})))
                        if d:
                            new.append(d)

        # ---------- 2) arbitrage: buy here, list on another market ----------
        if has_attr and o.get("phase"):
            continue                       # other markets' prices aren't per-phase
        if item in wls or source == "csfloat" or source in BULK:
            sells = db.q("""SELECT source, COALESCE(listed_eur, price_eur) AS price_eur, qty FROM latest
                            WHERE item=? AND source!=? AND ts>?""",
                         (item, source, db.now() - 7200))
            stv = db.q1("SELECT volume_7d FROM stats WHERE item=?", (item,)) or {}
            if (stv.get("volume_7d") or 0) < min_vol:
                continue
            for m in sells:
                if m["source"] == "steam" and not sell_steam:
                    continue
                sell_net = (m["price_eur"] - 0.01) * (1 - config.fee(m["source"]))
                pct = (sell_net - price) / price * 100
                if pct < arb_min:
                    continue
                fc = forecast.analyze(item)
                conf = 0.6 if (m["qty"] or 0) >= 3 else 0.35
                sc, parts = scoring.score(pct, pct, fc["liquidity"], fc["forecast_pct"], conf)
                if sc < min_score:
                    continue
                note = f"sell on {m['source']} (after {config.fee(m['source']) * 100:.0f}% fee)"
                if m["source"] == "steam":
                    note += " · Steam balance can't be withdrawn"
                d = _insert_deal(dict(
                    source=source, item=item, kind="arbitrage", price_eur=price,
                    ref_eur=round(m["price_eur"], 2), discount_pct=round(pct, 1),
                    profit_eur=round(sell_net - price, 2), hot=int(sc >= hot_score), url=o["url"],
                    details=note, listing_key=f"arb:{o['listing_key']}:{m['source']}", score=sc,
                    float=o.get("float"), seed=o.get("seed"), phase=None,
                    basis=f"lowest ask on {m['source']}", sticker_value_eur=None,
                    forecast_pct=fc["forecast_pct"], liquidity=fc["liquidity"],
                    flags=json.dumps({"flags": [], "score_parts": parts})))
                if d:
                    new.append(d)

    if cands:
        db.xmany("""INSERT OR IGNORE INTO candidates(listing_key,ts,day,source,item,price_eur,fair_eur,
                    discount_pct,score,liquidity) VALUES(?,?,?,?,?,?,?,?,?,?)""", cands)
    return new


def prune():
    days = int(config.cfg.get("history_days", 180))
    cutoff = db.now() - days * 86400
    db.x("DELETE FROM history WHERE ts<?", (cutoff,))
    db.x("DELETE FROM listings WHERE ts<?", (db.now() - 45 * 86400,))
    db.x("DELETE FROM sales_feed WHERE ts<?", (db.now() - int(config.cfg.get("live_sales_days", 30)) * 86400,))
    db.x("DELETE FROM deals WHERE ts<? AND hot=0", (cutoff,))
