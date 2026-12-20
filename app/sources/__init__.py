"""Each source returns a list of offers:
{source, item, price_eur, qty, url, listing_key, details}
"""
from urllib.parse import quote

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) cs-market-bot/1.0 (personal use)"}


def steam_url(item):
    return f"https://steamcommunity.com/market/listings/730/{quote(item)}"
