# Project Status: Crypto Intelligence & Binance Watchlist Bot

**Date:** Monday, November 30, 2026
**Status:** ✅ Dual-Bot Architecture Hardened for Personal Use

## 🟢 Completed Tasks
0.  **Correctness review (Nov 30, 2026)**:
    - Tokenized stocks/ETFs (NVDAB, SOXLB, MUB …) no longer appear in the crypto lists.
    - Fade score now works for coins named differently on futures (PEPE → 1000PEPE, SHIB, BONK, FLOKI …); before they were silently unscored.
    - Fade Watch: 1000SATS / 1000CAT / 1000CHEEMS / 1MBABYDOGE were wrongly treated as "no spot market"; fixed. A futures↔spot source switch no longer archives every flag as delisted.
    - Live follow-ups now measure "worse than market" (Fade Watch) and "worse than BTC" (alert scorecard), matching how the backtest was judged.
    - Scorecard is sent on the first report of each UTC day (not only if the 00 UTC run happened); a coin must be missing 6h before it counts as delisted.
    - Workflow: `concurrency` group + 15 min timeout so overlapping runs cannot overwrite the Gist.
    - Live check (Dec 2): GitHub Actions gets HTTP 451 from the futures API (confirmed in logs). Fade score and
      Spot/Futures filters are off there; tokenized-stock filtering now uses the committed `fapi_fallback.json`
      (refresh with `python alert_score.py` from an unblocked machine), also applied to Fade Watch in Spot mode.
    - One-time coin-list reset on upgrade (`STATE_VERSION = 5`): clears 200+ day zombie L1 coins that the old
      dormant-baseline RVol bug kept alive; report hour and alert log are kept.
0.  **Fade Watch on Bitget (Dec 2, 2026)**:
    - Backtested the Fade lists on Bitget history (`research/backtest/filters/download_bitget.py`, `bitget_fade.py`,
      report `reports/Backtest Fade Watch บน Bitget.md`). Best filter: Binance spot ≤ 2.3× Bitget perp volume.
    - `fade_monitor.py` now uses Bitget futures + Binance spot by default (`FADE_SOURCE`), so the spot-light filter
      works on GitHub Actions again. Binance futures → spot fallback kept.
    - Short-term alerts and the fade score in `binance_bot.py` / `alert_score.py` still use Binance (not switched).
0.  **Short Research & Paper Trading (Nov 30, 2026)**:
    - Deep research + backtest of post-pump shorts on Binance perps 2021–2026 (`research/backtest/`, report in `reports/`). No robust short-term edge; multi-wave pumps cause most losses; long-hold (60–90d) shorts after exhaustion positive 2024–26 but negative 2021–23.
    - Replaced the paper-trade log with `fade_monitor.py`: a daily alert-only Fade Watch (🎯 exhausted after pump, 🕰️ risen for weeks / stalled / not back to base, 🔺 new-wave warnings, 📊 live follow-up). State in Gist `fade_monitor.json`; tests in `tests/test_fade_monitor.py`; backtest in `research/backtest/stale_bt.py`.
0.  **Filter backtest of 15 ideas (Nov 30, 2026)**: `research/backtest/filters/`, report `reports/Filter backtest เหรียญหมดแรง.md`.
    - Winner everywhere: spot volume ≤ 17–18% of futures volume. Unfiltered Breakdown/Radar alerts ≈ random hour; stalled list ≈ market.
    - Added `alert_score.py` (fade score 0–5; flash alerts only at ≥ 3), spot/futures filter + ⭐ in `fade_monitor.py`.
    - RVol dormant-baseline fix (floor $5k/15m candle, cap 99x, 🫥 tag) after QTUM showed 2358x.
    - Check first GitHub Actions run: futures API may be blocked (HTTP 451) → score/filter switch off safely.
0.  **Alert Scorecard & Fade badges (Nov 30, 2026)**:
    - `alert_tracker.py` logs every Tier 1 / Breakdown / Pre-Drop alert and measures 24h / 72h / 7d outcome + new-high rate; daily 📊 scorecard after the 00 UTC report.
    - Hourly cards and flash alerts show 👀EX / 👀ST when the coin is on the Fade Watch lists; Fade state now comes from the same Gist request.
    - Review the scorecard after 1–2 months to decide which alert types to keep.
0.  **Hardening Pass (Nov 30, 2026)**:
    - **News Bot (v2.17)**: Fed RSS URL now follows the current UTC year (was hardcoded `2026all.xml`); Whale Alert key sent via `params` and errors log only the exception type (no key leakage); priority keywords use whole-word regex (`eth` no longer matches "whether", `sec` no longer matches "second").
    - **Binance Bot (v4.2)**: Gist load has a 15s timeout; tracked coins survive temporary dips below $1M volume (hidden from reports/flash alerts, still purged if `bidPrice == 0`); legacy `loser_l1`/`loser_l2` now expire on wall-clock time instead of never / 288 ticks.
    - **Binance Bot (v4.1)**: FOMO Breakdown layer, 15m Flash Bearish Alerts with cooldown/escalation, Bearish Exhaustion Score, ATR-scaled thresholds, Multi-Wave 1h EMA-20 guard, Pre-Drop Radar, compact Telegram cards, wall-clock timers. See `summary.md`.
    - Removed unused `openai` from `requirements.txt`.
1.  **Macro News Bot (`bot.py`)**:
    - **Structural Hardening (v2.12)**:
        - Migrated from `print` to the `logging` module for better process tracking.
        - Externalized news limits and model selection as constants.
    - **Groq Restoration (v2.11)**:
        - Migrated back to Groq API using `llama-3.3-70b-versatile`.
    - **Bulletproof Delivery Fix (v2.10)**:
        - Implemented a "Bulletproof Sanitizer" that strips tag attributes and escapes special characters.
        - Refined splitting logic for HTML tag balance across paginated messages.
    - **High-Impact Sources (v2.1)**: Integrated Glassnode, SEC, and CNBC Finance.
    - **Telegram Migration**: Unlimited messages via `TELEGRAM_BOT_TOKEN`.
    - **Hacker News Integration (v2.13)**: 
        - Integrated high-signal tech news via Algolia HN Search API.
        - Implemented `points` and `num_comments` filters to prioritize community engagement signal.
    - **Macro-Crypto Correlation Engine (v2.14)**:
        - **Intelligent Filtering**: Implemented keyword-based priority tagging (e.g., Fed, Inflation, Liquidity) to surface high-impact macro news.
        - **Causal Analysis**: LLM prompt now mandates "Cross-Source Correlation"—linking macro events (1st-order) to crypto liquidity/adoption shifts (2nd-order).
        - **Priority Sorting**: High-signal news is presented first to ensure analytical focus on market-moving themes.
    - **Institutional Feed Expansion (v2.15)**:
        - **The Block (RSS)**: Added for institutional-grade deep research and crypto policy insights.
        - **ZeroHedge (RSS)**: Integrated for macro-liquidity contrarian analysis and alternative financial signals.
        - **BIS (RSS)**: Added Bank of International Settlements speeches to capture global central bank regulatory signaling.
    - **Quantitative Intelligence Upgrade (v2.16)**:
        - **DefiLlama Integration**: Implemented 24h Stablecoin Net Flow tracking to gauge market liquidity.
        - **Whale Alert Integration**: Added real-time tracking of transactions >$500k to detect institutional conviction.
        - **Quantitative-to-Qualitative Correlation**: Re-engineered the AI prompt to mandate cross-referencing news headlines against actual on-chain money movements.
2.  **Binance Screening Bot (`binance_bot.py`)**:
    - **L1 Delist Exemption (v3.11)**:
        - Removed the 10-day global delisting limit for coins in the L1 (Momentum/Bottoming) layers to allow indefinite tracking of active trends.
    - **Unified Reporting Architecture (v3.10)**:
        - **3-List Structure**: Streamlined reports from 5 sections down to 3 (Surges, Gainer L1/L2). Loser L1/L2 lists have been disabled but preserved in source code.
        - **Inline Sentiment Indicators**: Integrated 🧊 (Lost) and 💤 (Fading) emojis directly next to symbols to preserve vertical space without losing data.
    - **Global Cleanup Algorithm (v3.9)**:
        - **10-Day Timeout (Exempting L1)**: Automatically delists any coin that has been on the watchlist for more than 10 days (960 ticks) if it is in an L2 layer, to prevent bloat while keeping active L1 trends.
    - **Discovery Scope Expansion (v3.7)**:
        - **Top 30 Scan**: Increased surveillance range from Top 20 to Top 30 Gainers/Losers.
        - **Enhanced Breakout Detection**: Allows high-conviction (RVol > 3.5x) coins to be discovered deeper in the leaderboard.
    - **Volume Sentiment Analysis (v3.6)**:
        - **Relative Volume (RVol)**: Implemented 5-hour lookback algorithm for conviction tracking.
        - **Dynamic Tagging**: Added tags for ⚡ Explosive, 🔥 Spiking, 📈 Growing, 💤 Fading, and 🧊 Lost interest.
    - **Dynamic Volatility Thresholds (v3.5)**:
        - **Volume-Weighted Sensitivity**: Institutional (6%), Healthy (10%), Retail (15%).
    - **Enhanced L2 Tracking (v3.5)**: 
        - Reports now display the **Starting Price (ST)** and **Net % Change** from discovery.
    - **Structural Hardening (v3.4)**:
        - **Timestamp-Based Reporting**: Replaced tick-based counters with absolute time checks (`REPORT_INTERVAL_SEC`).
        - **Logging & Constants**: Professional auditing and easy threshold recalibration.
    - **15-Minute Precision (v3.0)**: Upgraded to fetch data every 15 minutes with Intra-tick Spike Detection.
    - **4-Layer State Machine**: L1 Momentum, L2 Recovery, L1 Bottoming, L2 Dead Cat.
    - **Ultimate Reversal (v2.2)**: 🔄 Trend Reversed detection.
3.  **Security & Maintenance**:
    - **Public Repo Readiness**: Completed comprehensive workspace scan for hardcoded secrets. Confirmed 100% environment variable coverage for credentials.
    - **Infrastructure**: GitHub Gist for persistent state. `data-api.binance.vision` for regional bypass.

## 🟢 Deployment Status
- **v3.11 Deployed**: Binance Bot v3.11 changes (L1 exemption from 10-day delisting) have been successfully pushed to GitHub.

## 🟡 Ongoing Monitoring
- **Reporting Intervals**: Verifying that `REPORT_INTERVAL_SEC` correctly gates Telegram notifications while maintaining 15-minute polling.

## 🚀 Future Ideas
- **Volume Surge Detection**: Mark coins with 2x average hourly volume.
- **RSI Overlays**: Include RSI status for L1 momentum coins.
- **Auto-Scale List**: Dynamically adjust the Top 10 limit based on market volatility.
