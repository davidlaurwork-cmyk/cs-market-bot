"""Exchange rates from the European Central Bank via frankfurter (free, no key)."""
import time
import logging

log = logging.getLogger("fx")

# Fallback values if the rate API is unreachable
rates = {"EUR": 1.0, "USD": 1.08, "SEK": 11.2}
_last = 0


async def refresh(client):
    global _last
    if time.time() - _last < 3600:
        return
    for url in ("https://api.frankfurter.dev/v1/latest?base=EUR&symbols=USD,SEK",
                "https://api.frankfurter.app/latest?from=EUR&to=USD,SEK"):
        try:
            r = await client.get(url, timeout=15)
            r.raise_for_status()
            data = r.json()["rates"]
            rates["USD"] = float(data["USD"])
            rates["SEK"] = float(data["SEK"])
            _last = time.time()
            log.info("FX updated: %s", rates)
            return
        except Exception as e:  # noqa
            log.warning("FX fetch failed (%s): %s", url, e)


def usd_to_eur(usd):
    return usd / rates["USD"]


def to_eur(amount, cur):
    """Convert an amount in `cur` to EUR with the same rates used for display, so a price
    fetched in the display currency shows up exactly as the market's own site shows it."""
    cur = (cur or "EUR").upper()
    return amount if cur == "EUR" else amount / rates.get(cur, 1.0)
