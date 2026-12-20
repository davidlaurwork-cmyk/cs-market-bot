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
