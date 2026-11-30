# Technical Summary: Binance Screening Bot Intelligence Engine

**Version:** 4.2 (FOMO Bearish Engine, Multi-Wave 1h EMA-20 Guard, Compact UX)
**Last Updated:** Monday, November 30, 2026
**Architecture:** Wall-clock State Machine with Spot Microstructure Scoring

---

## 1. Run Cycle
Triggered by cron-job.org → `repository_dispatch` (`trigger-binance`), typically every 5–15 minutes.
1. Load state from GitHub Gist (`watchlist.json`, plus `_metadata.last_reported_hour`).
2. Fetch all 24h tickers from `data-api.binance.vision`.
   - **Tradable filter:** USDT pairs with `bidPrice > 0` (purges delisted "ghost" coins).
   - **$1M volume floor:** gates *discovery, reports and flash alerts* only. Already-tracked coins keep
     their history through temporary volume dips and expire via normal timers (v4.2).
3. Discovery: Top 30 gainers. Rank 1–10, or RVol > 3.5x anywhere in the Top 30 → `gainer_l1`.
4. Per-coin metrics + state transitions + 15m Flash Bearish Alerts.
5. Hourly report when the UTC hour changes; save state.

## 2. Microstructure Metrics (15m klines, 240 bars ≈ 60h)
| Metric | Definition |
| :--- | :--- |
| `k_high` / `k_low` | Extremes of the last 2 candles (intra-tick spike capture) |
| RVol | Finalized candle `[-3]` vs 24h **median** (resists pump inflation); 5h mean as fallback |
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

Badges: 🧊 Lost (RVol ≤ 0.3), 💤 Fading (≤ 0.5), ⚠️ score, 🛡️ BF (bull-flag risk: above 1h EMA20), 🟢🔄 reversal.
Messages split at 4000 characters with "(ต่อ)" continuation headers.

## 7. Paper-Trade Forward Test (`paper_trade.py`)
Records hypothetical shorts only — **no orders are ever sent**. Based on the long-hold backtest in
`reports/Short เหรียญหลังปั๊ม FOMO.md` (positive 2024–26, negative 2021–23, so it must prove itself forward).
- **Event:** completed UTC daily candle closes ≥ +30% vs previous close, previous day not a pump,
  liquidity floors (perps: pump-day vol ≥ $50M, 7d pre-pump avg ≥ $10M; spot fallback: $20M / $4M), 7-day cooldown.
- **Books (10,000 USDT each):**
  - `exhausted`: within 14 days, first daily close ≥ 17.5% below the running peak that keeps ≤ 60% of the pump → short. Stop = peak × 1.2.
  - `day1`: short right after the pump day closes. Stop = pump-day high × 1.2.
  - Both hold 60 days; sizing risks 0.5% of the book per trade (notional capped at 5%).
- **Exits:** stop on 1h highs, 60-day time exit, delisting. Costs 0.15%/side + actual funding when the futures API is reachable.
- **Schedule:** position checks every run; pump/exhaustion scan on the first run of each UTC day, which also sends a 🧪 summary to Telegram.
- **Data:** USDT-M futures API preferred; if blocked (HTTP 451 on US-hosted runners) falls back to Spot `data-api.binance.vision` and records funding as `null`.
- **State:** Gist file `paper_trades.json` (separate from `watchlist.json`). Disable with `PAPER_TRADE=0`.

## 8. Infrastructure
- **Persistence:** GitHub Gist `watchlist.json` (15s timeouts on load/save).
- **Testing:** `DRY_RUN=1` (optional `DRY_RUN_OUT_FILE`) skips Gist save and Telegram send.
- **Tests:** `.venv\Scripts\python.exe -m unittest discover -s tests`
