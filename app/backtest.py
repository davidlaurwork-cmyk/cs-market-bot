"""Backtesting: 'if I had bought every deal matching these rules, and sold N days later
at that day's median sale price (minus the seller fee), what would have happened?'

Uses the candidates table (everything ≥ candidate_log_pct under fair value is logged)
and the daily median table. Needs at least `hold_days` of collected data."""
import statistics
from datetime import date, timedelta

from . import db, config


def _exit_prices(items, start_day, end_day):
    rows = db.q(f"""SELECT item, day, median FROM daily WHERE day>=? AND day<=? AND median>0
                    AND item IN ({','.join('?' * len(items))})""", [start_day, end_day, *items])
    m = {}
    for r in rows:
        m.setdefault(r["item"], {})[r["day"]] = r["median"]
    return m


def _trades(min_disc, min_score, hold_days, source=""):
    last_entry = (date.today() - timedelta(days=hold_days)).isoformat()
    sql = """SELECT item, day, source, MIN(price_eur) AS price, MAX(discount_pct) AS disc,
             MAX(score) AS score FROM candidates WHERE day<=? AND discount_pct>=? AND score>=?"""
    args = [last_entry, min_disc, min_score]
    if source:
        sql += " AND source=?"
        args.append(source)
    sql += " GROUP BY item, day"                # one buy per item per day – no double counting
    return db.q(sql, args)


def evaluate(trades, hold_days, fee):
    if not trades:
        return []
    days = sorted({t["day"] for t in trades})
    end = (date.fromisoformat(days[-1]) + timedelta(days=hold_days + 3)).isoformat()
    prices = {}
    items = sorted({t["item"] for t in trades})
    for i in range(0, len(items), 500):
        prices.update(_exit_prices(items[i:i + 500], days[0], end))
    out = []
    for t in trades:
        series = prices.get(t["item"], {})
        target = date.fromisoformat(t["day"]) + timedelta(days=hold_days)
        exit_p = None
        for k in range(0, 4):                   # tolerate missing days
            exit_p = series.get((target + timedelta(days=k)).isoformat())
            if exit_p:
                break
        if not exit_p:
            continue
        net = exit_p * (1 - fee)
        out.append({**t, "exit_day": (target).isoformat(), "exit_price": round(exit_p, 2),
                    "profit": round(net - t["price"], 2),
                    "roi": round((net - t["price"]) / t["price"] * 100, 2)})
    return out


def summary(res):
    if not res:
        return {"trades": 0}
    rois = [r["roi"] for r in res]
    profit = sum(r["profit"] for r in res)
    invested = sum(r["price"] for r in res)
    return {"trades": len(res), "win_rate": round(sum(1 for r in rois if r > 0) / len(rois) * 100, 1),
            "avg_roi": round(statistics.mean(rois), 2), "median_roi": round(statistics.median(rois), 2),
            "total_profit": round(profit, 2), "invested": round(invested, 2),
            "portfolio_roi": round(profit / invested * 100, 2) if invested else 0}


def run(min_disc=15, min_score=45, hold_days=7, sell_market="skinport", source=""):
    fee = config.fee(sell_market)
    res = evaluate(_trades(min_disc, min_score, hold_days, source), hold_days, fee)
    res.sort(key=lambda r: r["exit_day"])
    eq, cum = [], 0.0
    by_day = {}
    for r in res:
        by_day[r["exit_day"]] = by_day.get(r["exit_day"], 0) + r["profit"]
    for d in sorted(by_day):
        cum += by_day[d]
        eq.append([d, round(cum, 2)])
    srt = sorted(res, key=lambda r: r["roi"])
    data_days = db.q1("SELECT COUNT(DISTINCT day) AS n FROM daily")["n"]
    cand_days = db.q1("SELECT COUNT(DISTINCT day) AS n FROM candidates")["n"]
    return {"summary": summary(res), "equity": eq, "best": srt[-8:][::-1], "worst": srt[:8],
            "data_days": data_days, "candidate_days": cand_days,
            "params": {"min_discount": min_disc, "min_score": min_score, "hold_days": hold_days,
                       "sell_market": sell_market, "fee": fee}}


def grid(hold_days=7, sell_market="skinport"):
    fee = config.fee(sell_market)
    base = evaluate(_trades(0, 0, hold_days), hold_days, fee)
    discs, scores = [5, 10, 15, 20, 25, 30, 40], [0, 30, 45, 60, 75]
    rows = []
    for d in discs:
        row = {"min_discount": d, "cells": []}
        for s in scores:
            sel = [r for r in base if r["disc"] >= d and r["score"] >= s]
            sm = summary(sel)
            row["cells"].append({"min_score": s, "trades": sm["trades"],
                                 "avg_roi": sm.get("avg_roi"), "win_rate": sm.get("win_rate")})
        rows.append(row)
    return {"scores": scores, "rows": rows, "hold_days": hold_days}
