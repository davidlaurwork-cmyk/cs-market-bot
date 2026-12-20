# CS2 Market Bot v2

A self-hosted CS2 skin market tracker and deal finder. It runs 24/7 on your mini PC, and you open the dashboard from any device on your Wi-Fi. Everything it uses is free.

## What it does

| | |
|---|---|
| **Discover screener** | Every CS2 item (skins, knives, gloves, stickers, cases, charms, agents…) in one live table with real images and rarity colours. Shows a 30-day sparkline, cheapest price, fair value, 7-day turnover, sold count, signal badges and a Buy button that opens the cheapest listing. Tabs: Top, Trending, Deals, New lows, Watchlist. Filter by category, price range and search. Press `/` anywhere to search. |
| **9 markets** | Skinport, Waxpeer, Market.CSGO, White.Market, CS.Deals and BitSkins (whole market, ~25k items each), CSFloat (fresh listings + your watchlist), DMarket and Steam (watchlist). BitSkins needs a free API key and is off until you add one. |
| **Float, pattern and phase aware** | Each listing is valued on its own: CSFloat's Float Appraiser, a float-vs-price curve learned from real listings, Doppler/Gamma Doppler phase prices, rare pattern seeds (`patterns.yaml`) and sticker value |
| **Deal score 0–100** | Combines discount, profit after fees, liquidity, price forecast and confidence. Hover the score to see the breakdown. |
| **Price prediction** | Trend, volatility, liquidity, and a 7-day forecast with a range for every item |
| **Live dashboard** | New deals appear instantly (WebSocket), with toasts, sound, a heatmap, charts and a price-vs-float scatter |
| **Portfolio** | Your Steam inventory value over time, plus a buy/sell log with realized and unrealized P&L. Press ✅ on any deal to log a buy. |
| **Backtesting** | Tests your rules on collected data, with an equity curve and a "which rules work" grid |
| **Telegram bot** | Alerts with buttons (Open, Watch, I bought it, Hide) and commands like `/price ak redline ft` |
| **Discord + ntfy** | Hot deals pushed to a Discord channel and/or your phone |

> It **never buys anything by itself**. Every deal has an **Open ↗** link and you decide.

---

## Automatic updates from GitHub (recommended)

Once this is set up, any change pushed to this repository installs itself on the server within about 2 minutes. If a new version doesn't start, it's rolled back automatically. Your `config.yaml`, `patterns.yaml` and `data/` are never touched.

**1. Create a token** at github.com/settings/personal-access-tokens/new:
- Name: `cs-market-bot server`. Expiration: 1 year (set a reminder to renew it).
- Repository access: **Only select repositories** → `cs-market-bot`.
- Permissions → Repository permissions → **Contents: Read and write**. This lets the server read updates and post its health report.
- Generate it and copy the token.

**2. On the Ubuntu server** (after steps 1–2 below: Ubuntu installed and logged in over SSH), run:
```bash
read -s -p "GitHub token: " GH_TOKEN; export GH_TOKEN; echo
bash <(curl -fsSL -H "Authorization: token $GH_TOKEN" https://raw.githubusercontent.com/davidlaurwork-cmyk/cs-market-bot/main/deploy/install.sh)
```
Paste the token when asked. It's hidden, and it's stored only on the server (`~/.config/cs-market-bot`, readable only by you). The script installs Docker if needed, carries over an existing install's data and settings, starts the bot and turns on the auto-updater.

**Checking on it:** `systemctl list-timers cs-market-bot-update` shows the next check, and `cat ~/cs-market-bot/deploy/.state/update.log` shows what was updated or rolled back. The server also posts a health report to the `health` branch of this repository every 15 minutes, with secrets removed.

## 1. Install Ubuntu Server on the mini PC (about 20 min)

> ⚠ This wipes Windows. Back up anything you want to keep first.

1. On another PC, download **Ubuntu Server 24.04 LTS** (ubuntu.com/download/server).
2. Write it to a USB stick (8 GB or more) with **Rufus** (rufus.ie).
3. Boot the mini PC from the USB (press F7, F11 or F12 at startup for the boot menu) and install with the defaults.
   - Say **YES** to "Install OpenSSH server".
4. After rebooting, log in and run `hostname -I` to get its IP address (e.g. `192.168.1.50`).
5. In your router, give the mini PC a **DHCP reservation** so the IP never changes.

From your Windows PC you can now run `ssh yourname@192.168.1.50`.

## 2. Install Docker

```bash
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER
exit
```
Log in again afterwards.

## 3. Copy the bot over and start it

On Windows, in the folder where you unzipped the bot:
```
scp -r cs-market-bot yourname@192.168.1.50:~/
```
On the mini PC:
```bash
cd ~/cs-market-bot
cp config.example.yaml config.yaml; cp patterns.example.yaml patterns.yaml
nano config.yaml            # add your keys (see below). Save: Ctrl+O, Enter, Ctrl+X
docker compose up -d --build
```
Open **http://192.168.1.50:8080** on your phone or PC (use your own IP). 🎉

It restarts by itself after reboots and power cuts.

**Upgrading from v1?** Copy the new files over the old folder but **keep your `data/` folder**. The database upgrades itself. Then run `docker compose up -d --build`.

---

## 4. Setup checklist (`config.yaml`)

| What | How (all free) |
|---|---|
| **CSFloat key** (strongly recommended) | csfloat.com → sign in with Steam → Profile → **Developers** → New key → `sources.csfloat.api_key`. This is where float, pattern, phase and sticker data comes from. |
| **Portfolio** | Find your SteamID64 at steamid.io, set your Steam inventory to **Public**, then set `portfolio.steam_id64`. |
| **Telegram** | 1) Message **@BotFather** → `/newbot` → copy the token into `notify.telegram.bot_token` and set `enabled: true`. 2) Restart, then send `/start` to your bot. It replies with your chat id. 3) Put that id in `allowed_chat_ids: [123456789]` and restart again. |
| **Discord** | Server Settings → Integrations → Webhooks → New → Copy URL → `notify.discord_webhook` |
| **Phone push (ntfy)** | Install the **ntfy** app, subscribe to a long random topic name, and set `ntfy_enabled: true` with the same `ntfy_topic` |
| **Fees** | Check each site's current seller fee and update the `fees:` block |

After any change, run `docker compose restart`.

### Telegram commands
```
/price ak redline ft     prices on every market, fair value, trend, 7-day forecast
/deals 10                best deals from the last 24 h
/hot                     hot deals only
/top                     biggest risers / fallers today
/watch kara doppler fn   add to watchlist  (/unwatch, /watchlist)
/portfolio               inventory value and P&L
/status                  are all markets working?
/mute 3  /unmute         pause alerts for 3 hours
```
Search understands short forms: `ft fn mw ww bs st ak m4 usp deagle kara bayo`.

---

## 5. How it values a listing

For each listing, the bot picks the best fair-value source it has:

1. **Doppler / Gamma Doppler:** the median price of that exact phase (Ruby, Sapphire, Phase 2…).
2. **CSFloat Float Appraiser:** CSFloat's own price for that exact float and phase.
3. **Skinport 7-day median sale price**, multiplied by a **float curve** the bot learns from recent listings of that item (low floats are worth more).
4. **Cross-market median** as a last resort, with low confidence.

On top of that:
- 💎 **Rare pattern seeds** from `patterns.yaml` multiply the value and are always alerted. The included seeds are community examples, so verify and edit them.
- **Stickers** add a small, conservative share of their value. Expensive crafts get a flag.
- **Top floats** (bottom 2% of their wear range) get a flag.

### Deal score (0–100)
| Part | Default weight | Meaning |
|---|---|---|
| discount | 35 | how far under fair value (maxes out at 40%) |
| profit | 15 | profit after reselling on Skinport, fee included (maxes out at 30%) |
| liquidity | 20 | how many sell per week, and how many are listed |
| trend | 10 | 7-day forecast: −10% gives 0, +10% gives full points |
| confidence | 20 | how reliable the fair value is. Halved when the gap is over 60%, which is usually bad data or the wrong variant. |

You can change the weights in `score_weights:`. A deal shows when **gap ≥ `min_discount_pct`** and **score ≥ `min_score`**. It's 🔥 hot at **score ≥ `hot_score`**.

### Forecast
The bot fits a robust trend line plus Holt smoothing to its own daily median history. Until it has 5 days of data, it bootstraps from Skinport's 90/30/7-day and 24h medians. The shaded range is roughly 90% likely. **It's a statistical estimate, not a guarantee.**

### Backtesting
Every listing that's 5% or more under fair value is logged. The Backtest tab simulates "buy at the listed price, sell N days later at that day's median sale price minus the fee". Use the grid to find the gap and score thresholds that actually made money, then put them in `config.yaml`. You need at least *hold days + 1* days of data before results appear.

Limits: it assumes you got every listing, it ignores trade holds, and the median sale price is not a guaranteed sale.

---

## 6. Everyday commands

```bash
docker compose logs -f --tail 50      # watch it work (Ctrl+C to stop watching)
docker compose restart                # after editing config.yaml / patterns.yaml
docker compose up -d --build          # after updating the code
cp data/market.db ~/market-backup.db  # back up all your data
```

## Notes and limits
- **Item images:** after the catalog downloads, the bot imports every gun, knife and glove image (~5,400 files, roughly 70–100 MB at 128 px) into `data/images/` and serves them itself, so the table loads fast and doesn't depend on Steam's image servers. The first import takes a few minutes, and progress shows on the **Status** page. Only new skins are downloaded after that. Change `sources.images.categories` to `all` to also import stickers, cases, charms and agents (about 15,000 more files). Other items load straight from Steam.
- **Item images and rarities** come from the free, open [ByMykel CSGO-API](https://github.com/ByMykel/CSGO-API) on GitHub. It's downloaded once a day (about 60 MB) and the images load from Steam's own servers. You can turn it off with `sources: catalog: enabled: false`.
- **Waxpeer and Market.CSGO** endpoints are public price lists that can change without notice. If one breaks, the **Status** tab shows the error and the rest keeps working. You can set `enabled: false` for it.
- **Steam** blocks IPs that poll too much. Keep `poll_seconds ≥ 900` and the watchlist at about 30 items or fewer.
- **Trade holds:** items bought on third-party sites are often locked for 7 days.
- **Steam balance** can't be cashed out, so arbitrage *to* Steam is off by default.
- The dashboard loads its chart library from the internet (jsDelivr). The bot itself only needs the market APIs.
