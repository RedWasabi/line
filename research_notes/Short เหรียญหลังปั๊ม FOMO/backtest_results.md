# Backtest results — pump-exhaustion shorts on Binance USDT-M perpetuals (run 2026-11-30)

Code: `D:\droidCli\lineCon\research\backtest\` (download.py, engine.py, strategies.py, run.py, waves.py, verify.py, daily_bt.py; raw outputs res_*.txt, waves_*.txt, verify_*.txt, daily_results.txt). Sanity tests for the simulator: test_engine.py (5/5 pass).

## Data & method
- Universe: all 657 USDT-M perpetuals returned by fapi exchangeInfo, INCLUDING 136 already delisted (status SETTLING) -> partial survivorship-bias control. Coins never listed as perps are excluded (you could not short them anyway).
- Period: 2021-01-01 to 2026-11-29. In-sample (IS) = events before 2024-01-01; out-of-sample (OOS) = 2024-01-01 onward. Parameters ranked on IS only, then read on OOS.
- Event: completed UTC daily candle closes >= +30% (also +50%) vs previous close; previous day not a pump; 7-day per-symbol cooldown. Signal known only at the daily close.
- Liquidity tiers (user requirement: big movers but NOT thin coins one whale can move): ALL (pump-day vol >= $1M), LIQUID (pump-day perp vol >= $50M AND 7-day pre-pump average >= $10M), VERY LIQUID ($100M / $20M). Event counts at +30%: ALL 2,112; LIQUID 1,459 (IS 441 / OOS 1,018); VERY LIQUID 1,159.
- Execution on 1h candles: enter at the OPEN of the bar after the decision bar; stop checked before target inside a bar; gaps through a stop fill at the bar open; costs 0.15%/side (0.05% taker + 0.10% slippage); ACTUAL historical funding applied (short receives positive, pays negative). Max horizon 7 days after signal.
- Known limits: 1h bars (no intrabar ordering below 1h); OI / long-short ratio history not available (API keeps 30 days); no liquidation engine (MAE used to estimate liquidation); market impact assumed constant.

## Finding 1 — Multi-wave pumps are the core risk (user asked specifically)
Wave = after a >=10% pullback from the running peak, price exceeds that peak by >=2%. Within 7 days after a +30% day (LIQUID tier, 1,459 events):
| Later waves | Share of events | Median max extension above the pump-day high |
|---|---|---|
| 0 | 41.0% | 0% |
| 1 | 23.4% | +12.4% |
| 2 | 14.1% | +28.8% |
| 3+ | 21.5% | +74.3% |
- For +50% pumps (514 events): 3+ waves = 27.2% (median +75.5% extension). ALL tier at +30%: 3+ waves = 17.9%.
- => Higher liquidity does NOT reduce multi-wave risk; it slightly increases it (big-volume pumps are often narrative/real-demand driven).
- "Naive" short most traders take (first >=10% pullback + 1h close < EMA20, within 72h): a new high above the entry-time peak followed within 72h in 36.1% (IS) / 37.2% (OOS) of cases. Mean trade -3.36% IS / -1.08% OOS despite median +3.46% / +8.69%. When a new wave came, mean -19.4% / -23.3%, median adverse move 30.0% / 39.1%.
- Immediate short with no stop: 92% of all losses came from events that later had >=2 waves.
- Features at the naive-entry moment (terciles cut on IS, checked OOS) — only two were STABLE in both periods:
  - Pullback depth: shallow (<13%) new-wave rate 49% IS / 50% OOS vs deep (>17.5%) 21% IS / 28% OOS.
  - Retention of the pump (price position between pre-pump close and pump high): low (<0.6) 27%/31% vs high (>0.79) 40%/46%.
  - Unstable / sign-flipping between IS and OOS: funding, BTC 7d trend, sell ratio, RSI, ATR compression, volume decay, listing age, pump size.

## Finding 2 — No rule had robust positive expectancy (+30%, LIQUID tier)
~350 configurations tested per tier (immediate, wait N days, current-bot-style breakdown, zip V2 quiet+break+retest+RR, wait+structure-break, plus BTC-regime / funding / pump-size filters).
| Rule | IS mean (n) | OOS mean (n) | OOS 95% CI | Worst trade | MAE>33% | Liq. risk 3x |
|---|---|---|---|---|---|---|
| Immediate short, no stop | -3.82% (440) | -1.89% (1,018) | [-7.3, +2.4] | -1,800% | 38% | 35.7% |
| Wait 1d, stop = pump high, target = pre-pump close | +0.95% (157) | -0.30% (379) | [-2.8, +1.9] | -98% | 11.6% | 10.3% |
| zip V2 quiet 48h, RR>=1.5 (best IS) | +1.99% (75) | -0.70% (151) | [-2.6, +1.4] | -29% | 4.0% | 2.2% |
| zip V2 defaults (quiet 72h, RR>=2) | -1.36% (55) | +1.33% (107) | [-0.9, +3.7] | -20% | 2.8% | 1.9% |
| deep_flush v2 (pullback>=17.5%, retention<=0.6, below EMA20&50, 12h swing stop capped 15%) | -2.42% (313) | +0.21% (782) | [-0.9, +1.4] | -24% | 2.2% | 1.7% |
- Pattern everywhere: high win rate / positive median but a fat right tail (squeezes) makes the mean <= 0; adding stops removes the tail but the win rate collapses (stops get hit by wicks, median trade becomes negative).
- Shorts PAY funding on average after pumps: immediate short paid -2.6% over 7 days OOS (-4.1% on +50% pumps) — the crowd is already short.
- Best-IS configs typically flipped sign OOS (selection/overfitting).
- Year-by-year is regime dependent: 2021 (alt bull) strongly negative for all fades; 2022-2025 mildly positive for some; 2026 negative again.
- Verification on top candidates: costs x2 turns every candidate <= ~0; weekly-clustered t-stats all |t| < 2.5 and mostly negative; dropping the top-5 symbols reduces every candidate's mean by 0.4-1.2 pp.

## Finding 3 — The only statistically positive OOS result is fragile (+50% pumps, LIQUID tier)
deep_flush (thresholds fixed a priori from the wave study; stop above the running peak; target pre-pump close):
- OOS: n=318, win 68.6%, mean +4.76%, median +12.9%, t=+2.81, PF 1.48, 95% CI [+1.3%, +8.1%].
- BUT IS: n=83, mean -3.83% (negative). Weekly-clustered t (all years) = +1.65. Costs x2: mean +2.68%, t 1.81.
- Risk: MAE>33% in 30.5% of trades; would liquidate isolated 2x 14%, 3x 28%, 5x 45%; worst trade -99%. Because the stop sits above the running peak, risk per trade is large (one DEGOUSDT case: entry 1.00, stopped at 2.20).
- After ~10 rule families x 3 tiers x 2 thresholds were examined, a single t=2.8 OOS cell is consistent with chance/regime (2024-26 alt-bleed market). Treat as a forward-test hypothesis only.

## Finding 4 — Longer horizons (daily data, ALL tier, funding NOT included)
- Wait 1d, hold 30-60d, stop 20% above pump high: OOS mean +1.9% / +2.4% (CI lower bounds +0.1% / +0.4%), but IS -0.7% / -1.2%; median -20% (most trades stopped). Funding paid by shorts over 30-60 days (often negative after pumps) would likely erase this.
- No-stop long holds: median +15-33% but worst trades -1,000% to -5,600%; MAE would liquidate 3x shorts in 41-55% of events.
- Consistent with the literature: crypto momentum persists 1-4 weeks; reversal shows up after ~1 month, mostly in illiquid coins.

## Implications for binance_bot.py (v4.2)
- Current Flash Bearish Tier 1/2 fire in the first hours-days after a pump = the "immediate / naive" zone with the worst tail (36-38% new-wave rate). They should be labelled as warnings, not entries.
- Multi-wave guard: the 1h EMA-20 guard alone does not prevent the naive-short losses measured here (naive entry already requires close < 1h EMA20). Pullback depth >= ~17% and retention <= ~0.6 are the two features that held up OOS for lowering new-wave risk.
- Any alert should carry a structural stop and R/R; do not alert when the required stop is far (e.g. > 15% away).
- Funding at entry: negative funding means the short pays carry; it did not reliably predict waves (unstable), but it is a direct cost.
