"""Deal score 0–100: one number that combines discount, profit, liquidity, trend and confidence."""
from . import config


def clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def score(discount_pct, net_profit_pct, liquidity, forecast_pct, confidence):
    w = config.weights()
    conf = confidence
    if discount_pct > 60:          # too good to be true → usually wrong data / wrong variant
        conf *= 0.5
    parts = {
        "discount": clamp(discount_pct / 40),
        "profit": clamp(net_profit_pct / 30),
        "liquidity": clamp((liquidity or 0) / 100),
        "trend": clamp(((forecast_pct or 0) + 10) / 20),
        "confidence": clamp(conf),
    }
    total = sum(w[k] * v for k, v in parts.items())
    breakdown = {k: round(w[k] * v, 1) for k, v in parts.items()}
    return round(total, 1), breakdown
