"""Trend, volatility, liquidity and a 7-day price forecast per item.

Uses the bot's own daily history when it has >= 5 days, otherwise bootstraps
from Skinport's 90d / 30d / 7d / 24h sale medians so it works from day one."""
import math
import statistics
import time
from datetime import date, timedelta

from . import db

_cache = {}
TTL = 600


def _theil_sen(xs, ys):
    slopes = [(ys[j] - ys[i]) / (xs[j] - xs[i])
              for i in range(len(xs)) for j in range(i + 1, len(xs)) if xs[j] != xs[i]]
    return statistics.median(slopes) if slopes else 0.0


def _holt(ys, a=0.5, b=0.3):
    level, trend = ys[0], 0.0
    for y in ys[1:]:
        prev = level
        level = a * y + (1 - a) * (level + trend)
        trend = b * (level - prev) + (1 - b) * trend
    return level, trend


def series(item, days=120):
    since = (date.today() - timedelta(days=days)).isoformat()
    rows = db.q("SELECT day, median FROM daily WHERE item=? AND day>=? AND median>0 ORDER BY day",
                (item, since))
    today = date.today()
    return [((date.fromisoformat(r["day"]) - today).days, r["median"]) for r in rows]


def liquidity(vol7, listings=0):
    s = 25 * math.log10(1 + (vol7 or 0)) + 5 * math.log10(1 + (listings or 0))
    return round(max(0, min(100, s)), 1)


def analyze(item):
    hit = _cache.get(item)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    st = db.q1("SELECT * FROM stats WHERE item=?", (item,)) or {}
    lst = db.q1("SELECT SUM(qty) AS n FROM latest WHERE item=? AND source IN ('skinport','waxpeer')",
                (item,)) or {}
    pts = series(item)
    real = len(pts) >= 5
    if not real:                               # bootstrap from sale medians
        pts = [(d, st.get(k)) for d, k in ((-45, "median_90d"), (-15, "median_30d"),
                                          (-3.5, "median_7d"), (-0.5, "median_24h")) if st.get(k)]
    res = {"item": item, "real_history": real, "points": len(pts),
           "liquidity": liquidity(st.get("volume_7d"), lst.get("n")),
           "trend_pct_week": None, "vol_pct_week": None, "forecast_7d": None,
           "forecast_lo": None, "forecast_hi": None, "forecast_pct": None, "signal": "no data"}
    if len(pts) >= 2:
        xs = [p[0] for p in pts]
        ys = [math.log(p[1]) for p in pts]
        slope = _theil_sen(xs, ys)                         # log-price per day
        if real:
            diffs = [ys[i] - ys[i - 1] for i in range(1, len(ys))]
            vol_day = statistics.pstdev(diffs) if len(diffs) > 1 else 0.02
            level, hs = _holt(ys)
            slope_used = 0.5 * slope + 0.5 * hs
        else:
            med7 = st.get("median_7d") or math.exp(ys[-1])
            rng = ((st.get("max_7d") or med7) - (st.get("min_7d") or med7)) / med7
            vol_day = max(0.005, rng / 3 / math.sqrt(7))
            level, slope_used = ys[-1], slope
        slope_used = max(-0.05, min(0.05, slope_used))     # cap ±5%/day – no fantasy
        cur = math.exp(ys[-1])
        f = math.exp(level + 7 * slope_used)
        band = 1.64 * vol_day * math.sqrt(7)
        res.update({
            "current": round(cur, 2),
            "trend_pct_week": round((math.exp(slope_used * 7) - 1) * 100, 1),
            "trend_long_pct_week": round((math.exp(slope * 7) - 1) * 100, 1),
            "vol_pct_week": round(vol_day * math.sqrt(7) * 100, 1),
            "forecast_7d": round(f, 2),
            "forecast_lo": round(f * math.exp(-band), 2),
            "forecast_hi": round(f * math.exp(band), 2),
            "forecast_pct": round((f / cur - 1) * 100, 1),
        })
        t, v = res["trend_pct_week"], res["vol_pct_week"]
        res["signal"] = ("volatile" if v > 15 else "uptrend" if t > 3 else
                         "downtrend" if t < -3 else "stable")
    _cache[item] = (time.time(), res)
    return res


def history_with_forecast(item):
    pts = series(item, 365)
    f = analyze(item)
    today = date.today()
    hist = [[(today + timedelta(days=d)).isoformat(), round(p, 2)] for d, p in pts]
    fc = None
    if f.get("forecast_7d"):
        d7 = (today + timedelta(days=7)).isoformat()
        start = hist[-1] if hist else [today.isoformat(), f["current"]]
        fc = {"line": [start, [d7, f["forecast_7d"]]],
              "lo": [start, [d7, f["forecast_lo"]]], "hi": [start, [d7, f["forecast_hi"]]]}
    return {"history": hist, "forecast": fc, "analysis": f}
