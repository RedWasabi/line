# Technical Summary: Binance Screening Bot Intelligence Engine

**Version:** 4.2 (FOMO Bearish Engine, Multi-Wave 1h EMA-20 Guard, Compact UX)
**Last Updated:** Monday, November 30, 2026
**Architecture:** Wall-clock State Machine with Spot Microstructure Scoring

---

## 1. Run Cycle
Triggered by cron-job.org → `repository_dispatch` (`trigger-binance`), typically every 5–15 minutes.
1. Load state from GitHub Gist (`watchlist.json`, plus `_metadata.last_reported_hour`).
2. Fetch all 24h tickers from `data-api.binance.vision`.
   - **Tradable filter:** USDT pairs with `bidPrice > 0` (purges delisted "ghost" coins), excluding
     tokenized stocks/ETFs (`<TICKER>B`, e.g. NVDAB, SOXLB, matched against the futures TradFi tickers).
     Futures metadata (TradFi tickers, 1000PEPE-style aliases) is cached in `_metadata.fapi_info`, refreshed once
     per UTC day; the last good copy is kept if the futures API is blocked. `FUTURES_API=0` disables all futures calls.
   - GitHub Actions `concurrency: binance-bot` — runs never overlap (overlapping runs would overwrite the Gist).
   - **$1M volume floor:** gates *discovery, reports and flash alerts* only. Already-tracked coins keep
     their history through temporary volume dips and expire via normal timers (v4.2).
3. Discovery: Top 30 gainers. Rank 1–10, or RVol > 3.5x anywhere in the Top 30 → `gainer_l1`.
4. Per-coin metrics + state transitions + 15m Flash Bearish Alerts.
5. Hourly report when the UTC hour changes; save state.

## 2. Microstructure Metrics (15m klines, 240 bars ≈ 60h)
| Metric | Definition |
| :--- | :--- |
| `k_high` / `k_low` | Extremes of the last 2 candles (intra-tick spike capture) |
| RVol | Finalized candle `[-3]` vs **median** of the earlier candles (resists pump inflation); 5h mean as fallback. Baseline floored at $5k per candle so dormant pairs don't explode (shown as 🫥ฐานเงียบ); capped at 99x |
| Sell ratio / CVD | Taker sell share of candle `[-3]`; 3-candle cumulative volume delta |
| Upper wick | Max wick share of candles `[-3]`, `[-2]` |
| EMA20, ATR(14)%, RSI(14) | On closed 15m candles; bearish RSI divergence detection |
| EMA20 1h / RSI 1h | 15m candles resampled to closed 1h bars in memory |

## 3. State Machine (wall-clock timers, cron-frequency invariant)
- **`gainer_l1` (Momentum):** tracks session high `hp`.
  - → `fomo_breakdown` when drop from `hp` > breakdown threshold **and** below 15m EMA20 **and** below 1h EMA20 **and** bearish momentum.
  - → `gainer_l2` when drop > L1→L2 threshold.
  - No new high for 72h and RVol < 2 → demote to L2 (if below EMA and < 10 days old) or delist.
- **`gainer_l2` (Recovery):** tracks low `lp`; bounce > 20% → back to L1; 72h in layer → delist.
- **`fomo_breakdown` (Confirmed Bearish):** bounce > 20% + reclaim EMA20 + buy ratio > 52% → L1 with 🔄; 72h → delist.
- **`loser_l1` / `loser_l2` (Legacy):** loser discovery is disabled; existing entries expire on wall-clock time
  (L1: no new low for 72h, L2: 72h in layer) (v4.2).
- **Global:** non-L1 coins are delisted after 10 days on the watchlist. New coins (`thc == 0`) cannot transition on their first run.

### ATR-Scaled Thresholds (L1→L2 / Breakdown)
| Zone | 24h Volume | Fallback (no ATR) | ATR-scaled range |
| :--- | :--- | :--- | :--- |
| 🐳 Institutional | ≥ $20M | 6% / 9% | 3×ATR [4–12] / 4×ATR [6–16] |
| 🐬 Healthy | $5M–$20M | 10% / 14% | 3×ATR [6–18] / 4×ATR [9–22] |
| 🐟 Retail | < $5M | 15% / 20% | 3.5×ATR [10–25] / 4.5×ATR [14–30] |

## 4. Bearish Exhaustion Score (0–100)
| Signal | Points |
| :--- | :--- |
| Sell ratio ≥ 58% (Retail 62%) and CVD < 0 | +30 |
| Upper wick ≥ 55%, RVol ≥ 1.5, within 8% of peak | +25 |
| RSI bearish divergence, or RSI ≥ 75 rolling over | +25 |
| RVol ≥ 2.5 red candle with sell ≥ 55% | +20 |

Tier 1 trigger: ≥ 60 (Retail ≥ 75).

## 5. Flash Bearish Alerts (sent every run)
- **Tier 1 ⚠️:** gainer coin with Tier 1 score **and** price below 1h EMA20 (Multi-Wave Squeeze Guard).
- **Tier 2 🩸 BD:** coin just entered `fomo_breakdown`.
- 90-minute per-coin cooldown; escalation Tier 1 → Tier 2 bypasses it.

## 6. Hourly Report (Compact Cards)
1. 🎯 **Pre-Drop Radar:** mature FOMO (≥4h with +15%, or ≥9h) below 1h EMA20 with early weakness.
2. 🩸 **FOMO Breakdown**
3. 🚀 **Volume Surge (Top 5)** + tail line
4. 🔥 **Gainer L1 (Top 8)** + tail line
5. 🏥 **Gainer L2 (Recovery)**

Badges: 🧊 Lost (RVol ≤ 0.3), 💤 Fading (≤ 0.5), ⚠️ score, 🛡️ BF (bull-flag risk: above 1h EMA20), 🟢🔄 reversal,
👀EX / 👀ST (coin is also on today's Fade Watch "exhausted" / "stalled" list; also shown on flash alerts).
Messages split at 4000 characters with "(ต่อ)" continuation headers.

### Fade Score 0–5 (`alert_score.py`)
Backtest (`reports/Filter backtest เหรียญหมดแรง.md`): unfiltered Breakdown/Radar alerts fell no more often than a
random hour of the same pump. Five checks that each held up IS + OOS: spot volume ≤ 18% of futures, funding ≤ 0.0058%,
largest 1h avg trade size ≥ 1.67× normal, ≥ 1.04M futures trades/24h, coin beat BTC by ≥ 32.5% over 7d.
Share fell 72h later on the untouched 2026-06..11 holdout: 0 pts 48%, 3 pts 60%, 4 pts 67%, 5 pts 76% (random hour 58%).
- Flash alerts are pushed only at ≥ 3 points (lower scores are logged in the scorecard only).
- Radar / Breakdown cards show ⭐n/5 and sort by score.
- Needs the futures API; if blocked (HTTP 451) it scores from Bitget (3 checks: spot ≤ 2.54× Bitget perp, funding,
  outran BTC; sent at 3/3). Coins with no Bitget perp are marked 🚫ไม่มีบน Bitget and never pushed (the user trades
  on Bitget). Unscored alerts are held back (logged only). `ALERT_SCORE=0` turns scoring off and sends every alert.
- Stablecoin / fiat / gold pairs (FDUSD, EUR, PAXG, ...) are excluded from the screener.
- Trade backtest (`reports/Backtest short จริง Fade Watch.md`): 3/3 alerts fall more often, but a short on the alert
  (stop +5..20%, hold 1..7 days) only broke even after costs — treat them as warnings, not entries.

### Alert Scorecard (`alert_tracker.py`)
Every ⚠️ Tier 1, 🩸 Breakdown and 🎯 Pre-Drop Radar alert is logged (same coin + kind at most once per 24h) and
checked afterwards: price change 24h / 72h / 7d after the alert and whether it made a new high above the peak at
alert time within 7 days (another wave), plus the share that did worse than BTC over the same window. The first
hourly report of each UTC day is followed by a 📊 scorecard per alert kind, plus the subset that was also on Fade Watch.
A coin missing from the tickers is archived as delisted only after 6h (one bad API response is not a delisting). Stored in `watchlist.json` `_metadata.alert_track`
(last 600 results). Prices are sampled each run; the ticker's 24h high is used for the new-high check once it only
covers post-alert time.

## 7. Daily Fade Watch (`fade_monitor.py`)
A once-a-day **watch list only** — nothing is bought, sold or simulated. Runs on the first bot run of each
UTC day and sends one 👀 Telegram message with two lists (crypto perps only; stock/ETF "TradFi" perps excluded;
24h volume ≥ $10M, spot fallback $4M):
- 🎯 **Exhausted after pump:** a +30% day in the last 14 days (pump-day vol ≥ $50M, 7d pre-pump avg ≥ $10M),
  and the latest close is ≥ 17.5% under the running peak while keeping ≤ 60% of the pump.
  ⭐ when 7d spot volume ≤ 17% of futures volume (worse than market in 30d: 72% OOS / 81% holdout vs 66% / 73%).
- 🕰️ **Risen for weeks, stalled, not back to base:** ≥ +100% above the 90-day base, elevated (≥ +30%) for ≥ 21 days,
  no new high for ≥ 7 days, no +20% day in that time, still ≥ +30% above the base, **and spot volume ≤ 17% of
  futures** (unfiltered this list was no better than any coin). ⭐ when ≥ 37% under the 90-day high.
- 🔺 coins that were listed and then made a new high (another wave).
- 📊 follow-up: price change 14/30/60 days after each coin was first listed, and the share that did worse than the
  market (a chain-linked index of the median 24h change of liquid coins, advanced each scan day) — the same yardstick
  as the backtest. In Spot-fallback mode the stalled list cannot be filtered and says so.

Trade backtest (`reports/Backtest short จริง Fade Watch.md`): only the filtered stalled list made money as a short
(next-day open, stop +25%, take profit −30%, exit day 30: OOS +4.5%/trade after costs, ≤ 3× leverage); exhausted
lost money with every stop/hold tried, so it is a watch list only.

Backtest: `research/backtest/filters/` and `reports/Filter backtest เหรียญหมดแรง.md` (outcomes measured against the
same-day median of all liquid perps). 25–35% of listed coins still make a new high first — the lists tilt the odds,
they are not a sure thing.

**Data source (Dec 2, 2026):** `FADE_SOURCE=bitget` (default) — Bitget USDT-M perps (reachable from GitHub Actions;
stock/RWA perps dropped via `isRwa`) with Binance spot volume for the spot-light rule. Because Bitget perp volume is
~7.1% of Binance's, the rule becomes **Binance spot ≤ 2.3× Bitget perp** (the 17% rule rescaled) and the volume
floors are $3.5M / $0.7M. Re-tested on Bitget data (`reports/Backtest Fade Watch บน Bitget.md`): exhausted worse than
market 61% OOS / 71% holdout, ⭐ 71% / 86%; filtered stalled 58% / 60%, ⭐ 63% / 66%. If Bitget is unreachable (or
`FADE_SOURCE=binance`) it falls back to Binance futures with the numbers above, then Binance spot on HTTP 451.

State: Gist file `fade_monitor.json`, read from the same Gist request as `watchlist.json`. Disable with `FADE_MONITOR=0`.

## 8. Infrastructure
- **Persistence:** GitHub Gist `watchlist.json` (15s timeouts on load/save).
- **Testing:** `DRY_RUN=1` (optional `DRY_RUN_OUT_FILE`) skips Gist save and Telegram send.
- **Tests:** `.venv\Scripts\python.exe -m unittest discover -s tests`
