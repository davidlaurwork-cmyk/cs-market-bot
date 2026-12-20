from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
# config.yaml is your own copy (never in git – it holds your keys); the example is the fallback
CONFIG_PATH = ROOT / "config.yaml" if (ROOT / "config.yaml").is_file() else ROOT / "config.example.yaml"


def load():
    with open(CONFIG_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


cfg = load()


def src(name):
    return (cfg.get("sources") or {}).get(name) or {}


def deals():
    return cfg.get("deals") or {}


def fee(source):
    return float((cfg.get("fees") or {}).get(source, 0.10))


def weights():
    w = cfg.get("score_weights") or {}
    d = {"discount": 35, "profit": 15, "liquidity": 20, "trend": 10, "confidence": 20}
    d.update({k: float(v) for k, v in w.items()})
    tot = sum(d.values()) or 1
    return {k: v * 100 / tot for k, v in d.items()}


def notify():
    return cfg.get("notify") or {}


def portfolio():
    return cfg.get("portfolio") or {}


# What you pay on top of the listed price at checkout (fraction). Verify on each site –
# defaults: CSFloat ~2.8% card processing, DMarket ~2.5% buyer fee; the rest list final prices.
DEFAULT_BUYER_FEES = {"csfloat": 0.028, "dmarket": 0.025}


def buyer_fee(source):
    fees = cfg.get("buyer_fees") or {}
    base = float(fees.get(source, DEFAULT_BUYER_FEES.get(source, 0.0)))
    return base + float(cfg.get("payment_fee_pct", 0) or 0) / 100


def display_currency():
    return str(cfg.get("display_currency", "SEK")).upper()
