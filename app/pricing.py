"""Fair value for ONE listing – aware of float, pattern seed, Doppler phase and stickers."""
import statistics
from pathlib import Path

import yaml

from . import db

_ROOT = Path(__file__).resolve().parent.parent
PATTERNS_PATH = _ROOT / "patterns.yaml" if (_ROOT / "patterns.yaml").is_file() else _ROOT / "patterns.example.yaml"
try:
    _P = yaml.safe_load(open(PATTERNS_PATH, encoding="utf-8")) or {}
except FileNotFoundError:
    _P = {}
PATTERNS = _P.get("patterns") or []
TOP_FLOAT = float(_P.get("top_float_fraction", 0.02))

WEAR = {"Factory New": (0.0, 0.07), "Minimal Wear": (0.07, 0.15), "Field-Tested": (0.15, 0.38),
        "Well-Worn": (0.38, 0.45), "Battle-Scarred": (0.45, 1.0)}
PHASED = ("Doppler", "Gamma Doppler")


def wear_of(item):
    for w in WEAR:
        if f"({w})" in item:
            return w
    return None


def pattern_match(item, seed):
    if seed is None:
        return None
    for p in PATTERNS:
        if p.get("match", "") in item and int(seed) in [int(s) for s in p.get("seeds", [])]:
            return p
    return None


def _float_multiplier(item, fl):
    """Learn price-vs-float from recent listings of this exact item (robust Theil–Sen line)."""
    rows = db.q("""SELECT float, price_eur FROM listings WHERE item=? AND float IS NOT NULL
                   AND ts>? AND (phase IS NULL OR phase='')""", (item, db.now() - 21 * 86400))
    if len(rows) < 8:
        return None
    xs = [r["float"] for r in rows]
    ys = [r["price_eur"] for r in rows]
    ys_med = statistics.median(ys)
    pairs = [(x, y) for x, y in zip(xs, ys) if 0.4 * ys_med < y < 2.5 * ys_med]  # drop outliers
    if len(pairs) < 8:
        return None
    pairs.sort()
    step = max(1, len(pairs) // 40)                       # keep it O(n²)-cheap
    sample = pairs[::step]
    slopes = [(sample[j][1] - sample[i][1]) / (sample[j][0] - sample[i][0])
              for i in range(len(sample)) for j in range(i + 1, len(sample))
              if sample[j][0] - sample[i][0] > 1e-6]
    if not slopes:
        return None
    b = statistics.median(slopes)
    xm = statistics.median([p[0] for p in pairs])
    a = statistics.median([p[1] for p in pairs]) - b * xm
    at_med, at_this = a + b * xm, a + b * fl
    if at_med <= 0 or at_this <= 0:
        return None
    return max(0.8, min(2.5, at_this / at_med))


def fair_value(o):
    item = o["item"]
    st = db.q1("SELECT median_7d, median_30d, volume_7d FROM stats WHERE item=?", (item,)) or {}
    base = st.get("median_7d") or st.get("median_30d")
    vol7 = st.get("volume_7d") or 0
    flags, basis, conf = [], None, 0.0
    fair = None
    phase = o.get("phase")
    is_phased = any(f"| {p} (" in item for p in PHASED)

    # 1) Doppler / Gamma Doppler: price by phase
    if is_phased and phase:
        rows = db.q("""SELECT price_eur FROM listings WHERE item=? AND phase=? AND ts>?""",
                    (item, phase, db.now() - 14 * 86400))
        if len(rows) >= 4:
            fair = statistics.median([r["price_eur"] for r in rows]) * 0.95   # asks -> sales
            basis, conf = f"{phase} listings median", 0.7
        flags.append(phase)

    # 2) CSFloat Float Appraiser (already float + phase aware)
    if fair is None and o.get("ref_eur"):
        fair, basis, conf = o["ref_eur"], "CSFloat appraiser", 0.85
        if base and not is_phased and abs(fair - base) / base > 0.5:
            flags.append("appraiser ≠ sales median")
            conf -= 0.2

    # 3) Sales median, adjusted by the learned float curve
    if fair is None and base:
        if is_phased:
            if phase:
                fair, basis, conf = base, f"sales median (no {phase} price data yet)", 0.3
            else:
                fair, basis, conf = base, "sales median (phase unknown!)", 0.3
                flags.append("Doppler phase unknown")
        else:
            fair, basis, conf = base, "Skinport 7d sales median", 0.9 if vol7 >= 20 else 0.7
            if o.get("float") is not None:
                m = _float_multiplier(item, o["float"])
                if m and abs(m - 1) > 0.02:
                    fair *= m
                    basis = f"sales median × float model ({m:.2f}×)"
                    conf -= 0.1

    # 4) Last resort: median of other markets' lowest asks
    if fair is None:
        others = [r["price_eur"] for r in db.q("SELECT price_eur FROM latest WHERE item=? AND source!=?",
                                               (item, o["source"]))]
        if len(others) >= 2:
            fair, basis, conf = statistics.median(others) * 0.95, "cross-market median", 0.45
    if fair is None:
        return None

    if vol7 < 5:
        conf -= 0.2
        flags.append("illiquid")

    # Pattern
    pat = pattern_match(item, o.get("seed"))
    if pat:
        fair *= float(pat.get("multiplier", 1.5))
        flags.append(f"💎 {pat['label']} (seed {o['seed']})")
        basis += " × rare pattern"

    # Float position inside its wear tier
    w = wear_of(item)
    fl = o.get("float")
    if w and fl is not None:
        lo, hi = WEAR[w]
        if lo <= fl <= hi and (fl - lo) / (hi - lo) <= TOP_FLOAT:
            flags.append(f"top float {fl:.4f}")

    # Stickers: count a small, conservative share of their value
    sv = o.get("sticker_value_eur")
    if sv:
        fair += 0.03 * sv
        if sv >= o["price_eur"] * 0.5:
            flags.append(f"stickers worth ~{sv:.0f} €")

    return {"fair": round(fair, 2), "basis": basis, "confidence": max(0.05, min(1.0, conf)),
            "flags": flags, "pattern": pat["label"] if pat else None, "volume_7d": vol7}
