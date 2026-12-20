import sqlite3
import threading
import time
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "market.db"
_lock = threading.RLock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS latest (           -- current lowest ask per market+item
    source TEXT, item TEXT, price_eur REAL, qty INTEGER, url TEXT, ts INTEGER,
    PRIMARY KEY (source, item)
);
CREATE TABLE IF NOT EXISTS history (          -- intraday history (watchlist + deal items)
    ts INTEGER, source TEXT, item TEXT, price_eur REAL, qty INTEGER
);
CREATE INDEX IF NOT EXISTS idx_hist_item ON history(item, ts);
CREATE TABLE IF NOT EXISTS stats (            -- Skinport sales stats + Steam
    item TEXT PRIMARY KEY,
    median_24h REAL, median_7d REAL, median_30d REAL, median_90d REAL, avg_30d REAL,
    min_7d REAL, max_7d REAL, volume_24h INTEGER, volume_7d INTEGER, volume_30d INTEGER,
    steam_median REAL, steam_volume INTEGER, ts INTEGER
);
CREATE TABLE IF NOT EXISTS daily (            -- one row per item per day: forecasting + backtests
    day TEXT, item TEXT, median REAL, volume INTEGER, min_ask REAL,
    PRIMARY KEY (day, item)
);
CREATE INDEX IF NOT EXISTS idx_daily_item ON daily(item, day);
CREATE TABLE IF NOT EXISTS listings (         -- individual listings with float/pattern/phase
    listing_key TEXT PRIMARY KEY, ts INTEGER, source TEXT, item TEXT, price_eur REAL,
    float REAL, seed INTEGER, phase TEXT, stickers TEXT, sticker_value_eur REAL,
    ref_eur REAL, url TEXT
);
CREATE INDEX IF NOT EXISTS idx_listings_item ON listings(item, ts);
CREATE TABLE IF NOT EXISTS deals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts INTEGER, source TEXT, item TEXT, kind TEXT,
    price_eur REAL, ref_eur REAL, discount_pct REAL, profit_eur REAL,
    hot INTEGER, url TEXT, details TEXT, listing_key TEXT UNIQUE,
    dismissed INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_deals_ts ON deals(ts);
CREATE TABLE IF NOT EXISTS candidates (       -- everything ≥ candidate_log_pct under fair (backtests)
    listing_key TEXT PRIMARY KEY, ts INTEGER, day TEXT, source TEXT, item TEXT,
    price_eur REAL, fair_eur REAL, discount_pct REAL, score REAL, liquidity REAL
);
CREATE INDEX IF NOT EXISTS idx_cand_day ON candidates(day);
CREATE TABLE IF NOT EXISTS watchlist (item TEXT PRIMARY KEY, added INTEGER);
CREATE TABLE IF NOT EXISTS sales_feed (       -- live "sold" events (Skinport sale feed)
  id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, sale_id TEXT UNIQUE, item TEXT,
  price_eur REAL, suggested_eur REAL, wear REAL, pattern INTEGER, stickers TEXT, url TEXT, ts INTEGER);
CREATE INDEX IF NOT EXISTS sales_feed_ts ON sales_feed(ts);
CREATE INDEX IF NOT EXISTS sales_feed_item ON sales_feed(item);
CREATE TABLE IF NOT EXISTS steam_ref (        -- Steam Market price for every item, via CS.Deals (reference only)
  item TEXT PRIMARY KEY, price_eur REAL, ts INTEGER);
CREATE TABLE IF NOT EXISTS source_status (
    source TEXT PRIMARY KEY, last_ok INTEGER, last_error TEXT, last_error_ts INTEGER, items INTEGER
);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS holdings (         -- your own trades (manual / "I bought this")
    id INTEGER PRIMARY KEY AUTOINCREMENT, item TEXT, qty INTEGER DEFAULT 1,
    buy_price_eur REAL, buy_ts INTEGER, buy_market TEXT, note TEXT,
    sell_price_eur REAL, sell_ts INTEGER, sell_market TEXT
);
CREATE TABLE IF NOT EXISTS inventory (        -- latest Steam inventory contents
    item TEXT PRIMARY KEY, qty INTEGER, tradable INTEGER, ts INTEGER
);
CREATE TABLE IF NOT EXISTS portfolio_value (  -- daily value snapshots
    day TEXT PRIMARY KEY, inventory_eur REAL, holdings_eur REAL, items INTEGER
);
"""

# columns added in v2 to tables that existed in v1
MIGRATIONS = {
    "deals": {"score": "REAL", "float": "REAL", "seed": "INTEGER", "phase": "TEXT",
              "basis": "TEXT", "sticker_value_eur": "REAL", "forecast_pct": "REAL",
              "liquidity": "REAL", "flags": "TEXT"},
    "stats": {"median_90d": "REAL"},
    "latest": {"listed_eur": "REAL"},
}


def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA synchronous=NORMAL")
    return c


con = connect()
con.executescript(SCHEMA)
for table, cols in MIGRATIONS.items():
    have = {r["name"] for r in con.execute(f"PRAGMA table_info({table})")}
    for col, typ in cols.items():
        if col not in have:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
con.commit()


def q(sql, args=()):
    with _lock:
        return [dict(r) for r in con.execute(sql, args).fetchall()]


def q1(sql, args=()):
    r = q(sql, args)
    return r[0] if r else None


def x(sql, args=()):
    with _lock:
        cur = con.execute(sql, args)
        con.commit()
        return cur


def xmany(sql, rows):
    with _lock:
        con.executemany(sql, rows)
        con.commit()


def now():
    return int(time.time())


def today():
    return time.strftime("%Y-%m-%d")


def status_ok(source, items):
    x("""INSERT INTO source_status(source,last_ok,items) VALUES(?,?,?)
         ON CONFLICT(source) DO UPDATE SET last_ok=excluded.last_ok, items=excluded.items""",
      (source, now(), items))


def status_err(source, err):
    x("""INSERT INTO source_status(source,last_error,last_error_ts) VALUES(?,?,?)
         ON CONFLICT(source) DO UPDATE SET last_error=excluded.last_error,
         last_error_ts=excluded.last_error_ts""", (source, str(err)[:300], now()))


def kv_get(k, default=None):
    r = q1("SELECT v FROM kv WHERE k=?", (k,))
    return r["v"] if r else default


def kv_set(k, v):
    x("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))
