# Short entry timing and entry-price zones: what the repo already shows, what data exists, and a small pre-registerable grid

Scope: read-only review of `D:\droidCli\lineCon` (research/backtest, research/backtest/filters, reports, research_notes), 2026-12-04. Sources are local repo files and are cited as `path:lines`. Coverage numbers in the data section come from read-only Python counting scripts I ran on the data folders (scratchpad scripts, no repo file touched). Line ranges are approximate to within a line or two where a block was read as a whole.

Conventions used in the repo:
- Periods: IS = before 2024-01-01, OOS = 2024-01-01 to 2026-05-31, HOLD = 2026-06-01 onward (`research/backtest/filters/common.py:28-34`). The older hourly study (`run.py`, `verify.py`) has only IS/OOS with the split at 2024-01-01 (`research/backtest/run.py:16`).
- "Mean" is net per trade after costs and funding, as a fraction of notional.

---

## Q1. What do strategies.py / run.py / verify.py / waves.py / daily_bt.py and their result files show about entering immediately vs waiting vs entering on a bounce?

### Takeaway
None of the timing rules tested on the Binance +30% pump events (immediate, wait 1-5 days, bot breakdown, zip_v2 break-and-retest, wait-then-break, deep_flush) has a positive out-of-sample mean with a CI above zero on the LIQUID tier. Waiting cuts tail risk (MAE, liquidation share) but not the sign of the mean. The IS-best rule always fails OOS. **No rule in the repo enters on a bounce (a sell limit above the signal price).** The closest is zip_v2, which shorts a retest of a broken 1h support level. So bounce entries are untested.

### Cited Findings

**Rule definitions (all hourly Binance bars, entry at the open of the bar after the decision bar, 7-day horizon)**
- Engine: entry at the next bar's OPEN. Stop is checked before target inside a bar. A gap through the stop fills at the bar open. Cost 0.15% per side, plus real funding. — `research/backtest/engine.py:9-14, 26, 175-219`
- `immediate`: short at the first hour after the daily close of the +30% day. — `research/backtest/strategies.py:41-46`
- `wait_days(N)`: enter N×24h after the signal, only if no high above the event-day high has printed in the meantime. — `strategies.py:50-58`
- `bot_breakdown`: drop from the running high > X%, 1h close < EMA20 and RSI < 50 within 72h. Approximates the live bot's fomo_breakdown. — `strategies.py:62-75`
- `zip_v2`: quiet 48/72h with no new high, then a 1h close below the prior 8h low (with a lower high) marks a break level. Short a retest of that level within 12h if the bar is red and below EMA20 and RR ≥ 1.5/2/3 to the pre-pump close. This is the only "sell the retest" rule in the repo. — `strategies.py:79-106`
- `deep_flush`: pullback ≥ 17.5% from the running peak, retention ≤ 0.60 of the pump, 1h close < EMA20 and < EMA50. Stop above the peak (+0.5 ATR) or `swingcapX` (12h swing high + k·ATR, capped X% above the close). — `strategies.py:109-144`
- `wait_then_break`: after quiet_h with no new high, short the first 1h close below the prior N-hour low (and below EMA20). Optional taker-sell filter. — `strategies.py:176-199`
- Grid: about 350 configs per tier, ranked by IS t-stat (n ≥ 30), OOS reported. — `run.py:28-42, 64-73`

**Immediate vs waiting (baselines, no stop, no target, LIQUID tier: pump-day vol ≥ $50M, 7d pre-pump avg ≥ $10M; 1,459 events, IS 441 / OOS 1,018)** — `research/backtest/res_liq.txt:1-2, 83-95`

| Entry | IS mean (n) | OOS mean (n) | OOS median | OOS MAE>33% | OOS funding |
|---|---|---|---|---|---|
| immediate | −3.92% (441) | −1.89% (1018) | +10.93% | 38.0% | −2.60% |
| wait 1d | −2.88% (157) | −0.71% (379) | +6.12% | 31.7% | −1.53% |
| wait 2d | −0.76% (134) | −1.38% (315) | +3.56% | 24.4% | −0.98% |
| wait 3d | −1.41% (122) | −1.87% (295) | +2.43% | 22.7% | −0.61% |
| wait 4d | −0.64% (115) | −1.94% (278) | +2.31% | 17.6% | −0.46% |
| wait 5d | −1.81% (108) | −0.83% (267) | +0.72% | 10.9% | −0.27% |

- Waiting shrinks the median gain (+10.9% → +0.7%), the MAE>33% share (38% → 11%) and the funding drag (−2.6% → −0.3%). Each wait also drops events that made a new high: n falls from 1,018 to 267. — `res_liq.txt:84-95`
- The VLIQ tier (≥ $100M / ≥ $20M; 1,159 events) is similar or worse: immediate OOS −2.80%, wait 2d −4.00%, wait 4d −3.51%. — `research/backtest/res_vliq.txt:1-2, 84-95`
- The ALL tier (vol ≥ $1M): immediate OOS −0.81% (n 1,645), wait 2d −0.45%, wait 5d −0.75%. — `research/backtest/res_all.txt:84-95`

**IS-best configs fail OOS (LIQUID)** — `res_liq.txt:4-48`
- zip_v2 quiet 48h, RR ≥ 1.5: IS +1.99% (n 75, t +1.71) → OOS −0.70% (n 151), CI95 [−2.64%, +1.39%], worst −28.9%.
- wait2d, stop +30%, target pre-pump close: IS +1.73% (n 134) → OOS −3.27% (n 315), CI [−6.06%, −0.62%], worst −256%.
- wait1d, stop at signal high, target pre-close: IS +0.95% → OOS −0.30% (n 379), CI [−2.82%, +1.85%].
- wait3d/wait4d with target pre-close: OOS −4.20% to −5.46%, CI entirely below zero.
- wait_break quiet 24h, lookback 12, sell ≥ 0.55: IS +0.47% → OOS −1.25%, MAE>33% 22.6%.
- Pre-trade filters (BTC 7d ≤ 0, funding ≥ 0, pump ≤ 100%) on the top 5 do not rescue OOS: best OOS +0.41% (zip_v2 + btc_max 0 + pump_max 100, n 68, CI [−2.13%, +2.89%]). — `res_liq.txt:52-81`

**Stress tests (verify.py, LIQUID +30%)** — `research/backtest/verify_30.txt`, `verify_30_v2.txt`
- Immediate: OOS −1.89%. Weekly-clustered t −2.18. **92% of total loss comes from events with ≥ 2 later waves.** MAE would liquidate isolated 2x/3x/5x in 23.5/35.7/51.4% of trades. Max 38 concurrent positions. — `verify_30.txt:3-12`
- wait1d, stop signal high, target pre-close: OOS −0.30%. Losses from multi-wave events 44%. Liquidation 3x 10.3%. — `verify_30.txt:14-23`
- zip_v2 q48 RR1.5: OOS −0.70%. Liquidation 3x 2.2%. Multi-wave share of loss 12%. — `verify_30.txt:25-34`
- zip_v2 defaults (q72, RR2): IS −1.36% → OOS +1.33% (n 107), CI [−0.87%, +3.72%]. Without the top-5 symbols −0.77%. — `verify_30.txt:36-45`
- deep_flush (stop above peak, target pre-close): IS −2.17% (313) → OOS +0.63% (782), CI [−1.59%, +2.85%], worst −549%, liquidation 3x 16.8%. — `verify_30.txt:47-56`
- deep_flush + RR ≥ 1.5: OOS −7.17%, CI [−14.27%, −1.12%]. deep_flush with no target (7d time exit): OOS −1.51%. — `verify_30.txt:58-78`
- deep_flush v2 swingcap15 (stop ≤ 15% above the close): IS −2.42% → OOS +0.21% (782), CI [−0.88%, +1.35%], worst −24.3%, liquidation 3x 1.7%, win 48%, median −3.63%. With RR ≥ 1.5 OOS −0.29%. swingcap10 + RR2 OOS −0.51%. — `verify_30_v2.txt:3-34`
- Pump +50% LIQUID (514 events): deep_flush OOS **+4.76%** (n 318, t +2.81, CI [+1.30%, +8.12%]) but IS −3.83% (n 83), MAE>33% 30.5%, liquidation 2/3/5x 14.0/28.2/45.1%. deep_flush v2 swingcap15 OOS +0.00%. — `research/backtest/verify_50.txt:47-55, 80-88`

**Waves (why waiting/bouncing matters)** — `research/backtest/waves_liq.txt:1-17`, `waves_liq50.txt:1-16`
- In the 7 days after the signal (wave = ≥ 10% pullback, then a new high ≥ 2% above it): 0 waves 41.0%, 1 wave 23.4% (median extension above the signal high +12.4%), 2 waves 14.1% (+28.8%), 3+ waves 21.5% (+74.3%). For +50% pumps, 3+ waves is 27.2% (+75.5%).
- Naive short (first ≥ 10% pullback, then 1h close < EMA20): a new wave above the entry-time peak came within 72h in **36.1% (IS) / 37.2% (OOS)**. Mean −3.36% / −1.08%, median +3.46% / +8.69%. When a wave came: mean −19.44% / −23.30%, median adverse move 30.0% / 39.1%. — `waves_liq.txt:9-17`
- Feature terciles at naive entry (IS → OOS new-wave rate): pullback ≥ 17.5% gives 21% → 28% vs 49% → 50% in the shallow tercile. Retention ≤ 0.6 gives 27% → 31% vs 40% → 46%. Funding, BTC 7d, RSI and vol decay flip sign between IS and OOS. — `waves_liq.txt:19-33`
- hours_since_peak terciles (≤ 7h, 7-12h, > 12h): new-wave rate IS 35/43/31%, OOS 38/38/36%. **Time since the peak does not predict another wave.** — `waves_liq.txt:21`

**Daily horizon (daily_bt.py: enter at the open of day event+wait_d if no higher daily high in between; stop at signal high ×(1+s); funding 0)** — `research/backtest/daily_bt.py:2-7, 45-68`; `daily_results.txt`
- +30%, all ≥ $1M (2,124 events), wait 1d, hold 7d, no stop: OOS +1.43% (n 1,645), CI [−1.99%, +4.32%], liquidation 3x 35.4%. Same with stop at the signal high (+0%): OOS +0.27%, win 24.5%. — `daily_results.txt:3-11`
- wait 1d, hold 30d, stop +20% above the signal high: OOS +1.91%, CI [+0.11%, +3.75%] but IS −0.72% and median −20.6%. Hold 60d: OOS +2.37%, CI [+0.39%, +4.44%], IS −1.18%. — `daily_results.txt:27-29, 36-38`
- wait 3d, hold 7d, no stop: IS −0.49%, OOS −1.36%. wait 7d, hold 7d: IS −2.86%, OOS −1.37%. — `daily_results.txt:39-41, 75-77`
- wait 3d, hold 60d, stop +0%: OOS +4.42%, CI [+0.65%, +7.91%], IS −3.49%. — `daily_results.txt:69-71`

**Long horizon (longbt.py, LIQUID, real funding, entries `day1` vs `exhausted`)** — `research/backtest/longbt.py:7-12, 71-131`; `long_30.txt`; `longv_30.txt`
- `exhausted` entry = the first day within 14d whose close is ≥ 17.5% under the running peak with retention ≤ 0.6. Same rule as the live Fade Watch "exhausted". — `longbt.py:7-9`
- day1, hold 30d, no stop: OOS +2.48% (median +23.85%, worst −1,799%, funding −5.66%). day1, hold 30d, stop peak×1.2: OOS +1.15%, median −20.38%, 735 stop-outs. — `long_30.txt:3-24`
- exhausted, hold 60d, stop peak×1.2: stop distance from entry has median 65% and p90 146%. Risk-sized at 0.5%/trade: ALL 2021-26 ×1.17, CAGR +2.7%, MDD 20%. Costs ×2: OOS +4.70%. — `longv_30.txt` ("entry=exhausted hold=60d stop=pk20" block)
- After `exhausted` (+30%, liquid): **new high within 14d 32% (IS) / 27% (OOS); within 30d 40% / 33%; within 60d 47% / 40%**. Median 30d return −12.9% / −22.0%. — `research/backtest/stale_exhausted.txt:1-9`

### Inferences
- Every tested rule waits for weakness (time, a break, a flush) and then sells at market. Waiting trades fewer squeezes for less downside left to capture. None tests **selling into strength after the signal** at a predefined price, which is what an entry zone does. The bounce-entry hypothesis is therefore genuinely new for this repo, not a re-test.
- The repeated pattern: no stop gives a high win rate, positive median and a negative mean from the squeeze tail. A tight stop gives a low win rate because wicks hit the stop. This implies a zone entry must be judged on the mean with a fixed stop, and on fill rate, not on win rate.
- The time since the peak does not predict waves (`waves_liq.txt:21`). That weakly argues against pure time-based waits and for price-based zones.

### Gaps
- No repo test of limit or bounce entries, Fibonacci or EMA retest zones, or ATR-offset entries on any list.
- The hourly studies use Binance +30% pump events, not the Fade Watch lists. Direct transfer to `exhausted` / `stalled` signals is assumed, not shown.

---

## Q2. What do the reports and research_notes say about timing, bounces, squeezes and new highs?

### Takeaway
The reports agree that the squeeze tail, not direction, decides P&L. Coins on the lists fall more often than the market, but 25-35% make a new high first. Entering at the next open with a stop at +15% fails for `exhausted` because 69% of trades are stopped out in the bounce. Only `stalled` with Binance spot ≤ 2.3× Bitget perp passed a real trade backtest, with market entry, stop +25%, TP −30% and a 30-day hold. The external literature notes found no study of confirmation or bounce entries for pumped alts.

### Cited Findings
- "Falls more often than the market" is not the same as "a short makes money". `exhausted` is worse than the market in 61% of cases, but before falling it often bounces hard enough to hit the stop. — `reports/Backtest short จริง Fade Watch.md:14`
- `exhausted`, best IS cell (stop +15%, hold 30d): OOS −2.86%, win 30%, **69% of trades stopped**. Without a stop the squeeze losses are large (5% worst about −44% per the report). — `reports/Backtest short จริง Fade Watch.md:41`; `research/backtest/filters/trade_bt_results.txt:129-133`
- `stalled` spot ≤ 2.3× (the live list): next-open entry, stop +25%, TP −30%, exit day 30. IS +4.5% (n 55), **OOS +4.54% (n 425, CI [+0.60%, +8.76%])**, HOLD +8.05% (n 149). Stop hit 32%. Random-coin baseline OOS +2.66%, so stock selection adds about +1.9%/trade. 5x leverage is liquidated in 40% of trades, so the report recommends ≤ 3x. — `reports/Backtest short จริง Fade Watch.md:9, 27-36`; `trade_bt_results.txt:331-335`
- Flash Bitget 3/3: about 67% fall within 72h vs 52-56% for random hours, but shorting at the next hour's open with stop +5% sweeps out 71% of trades. OOS +0.26%. "Use as a warning, not an entry." — `reports/Backtest short จริง Fade Watch.md:12, 43-47`
- Squeeze share: "25-35% make a new high before falling in almost every group", and "no filter makes the mean return significantly negative". — `reports/Filter backtest เหรียญหมดแรง.md:24-27, 129`
- Short-alert 0-5 score: new high within 72h is 27-34% at score 0 and **25-29% even at score 5**. The score raises the fall rate (holdout 76% vs 58% random) but not the squeeze rate. — `reports/Filter backtest เหรียญหมดแรง.md:80-88`
- Fade Watch new high in 30d (OOS, Binance): exhausted 34%, exhausted + spot ≤ 17% 27%, stalled unfiltered 21%. Adding "≥ 37% below the high" to stalled gives a new-high rate of only 5-11%. — `reports/Filter backtest เหรียญหมดแรง.md:21, 96-99`
- Bitget data: exhausted new high within 14/30/60d: OOS 31/37/42%, HOLD 34/37/46%. Stalled OOS 16/22/32%. Exhausted with Binance spot ≤ 2.302: OOS fell30 85%, newhigh30 27% (n 164). — `research/backtest/filters/bitget_fade_results.txt:26-43, 48, 82`
- Combined stalled + spot + depth ≤ −37%: new high in 30d 11/5/6% (IS/OOS/HOLD). — as cited in `research_notes/เพิ่ม accuracy สัญญาณ Fade Watch/repo_audit.md:114` (source `filters/combine_results.txt:3-14`)
- The FOMO report recommends turning the bot into a risk filter. It should stop firing alerts in the first hour/day after a pump, because that is where the new-wave rate is 36-38% and worst trades lose hundreds of percent. Alerts should show a structural stop (above the running peak or a 12h swing) and be suppressed or flagged if the stop is > 15% away. — `reports/Short เหรียญหลังปั๊ม FOMO.md:77-86`
- The same report puts the multi-wave share at 59% (≥ 1 new high within 7d of the pump day). Shorting immediately pays about −2.6% funding in 7 days OOS (−4.1% for +50% pumps). — `reports/Short เหรียญหลังปั๊ม FOMO.md:15-22, 53`
- Literature notes: no peer-reviewed study compares confirmed short entries (prior-low break, lower high, failed retest) with next-open entries on pumped altcoins. Adjacent evidence points both ways: cross-sectional reversal vs one-day momentum and the MAX effect. The notes suggest testing next open vs the first hourly close below the prior daily low within N days, with the no-trigger fraction reported. — `research_notes/เพิ่ม accuracy สัญญาณ Fade Watch/timing_confirmation.md:3-8, 30-33`
- No study validates Fibonacci retracement targets in crypto. Retracement-depth data exists only for Telegram pumps, listings and unlocks. — `research_notes/Short เหรียญหลังปั๊ม FOMO/entry_timing_patterns.md:84-85`
- A wide stop (the pump high plus a buffer, or a +25-30% hard stop matching the squeeze definition) with smaller size fits the success definition better than a tight stop. Labelled as inference. — `research_notes/เพิ่ม accuracy สัญญาณ Fade Watch/timing_confirmation.md:98`
- Live forward scorecard (2026-12-03): exhausted 6 flags, stalled 2. Too early for outcomes. — `reports/forward/2026-12-03.md:41-47`

### Inferences
- A 25-37% new-high rate and a 69% stop-out rate at +15% for `exhausted` mean most squeezes are **bounces of more than 15% from the next open**. A sell limit 10-15% above the signal close would therefore fill in a large share of cases, at a better price, and needs its stop placed beyond the typical bounce. This is a hypothesis to test.
- The bounce zone has an adverse-selection risk. Unfilled signals are the ones that fell straight away, which are the best market-entry trades. Filled signals are enriched for squeezes. The grid must report both sides.

### Gaps
- No repo statistic on the **size distribution of the first bounce** after an exhausted or stalled signal (for example, the share of signals with a high ≥ +5/10/15% above the signal close within 3/7 days). This is the first descriptive output the new backtest should print before any rule is judged.

---

## Q3. Which functions in trade_bt.py need a limit-entry variant, and how should missed signals be counted?

### Takeaway
Two simulators, two loops, the de-duplication helper and the reporter need changes. `trade_daily` and `trade_hourly` always enter at the next bar open, and their `None` return currently means "not enough data". A limit variant needs a separate "no fill" outcome, a fill price at the zone, a conservative same-bar stop rule and zone inputs (peak, EMA, ATR) that the saved row files do not contain.

### Cited Findings (current code)
- `trade_daily(d, i, stop, tp, hold, fund)` enters at `d[i+1][1]` (the next day's open). Stop and TP are measured from that entry. A stop on the first day fills at the stop. Returns None when `i + hold >= len(d)`. — `research/backtest/filters/trade_bt.py:103-130`
- `trade_hourly(b, t, stop, hold, fund)` finds the alert bar k with `b[k][0] == t`, enters at `b[k+1][1]` and has a stop only (no TP). — `trade_bt.py:212-232`
- `bars_for` returns the Binance 1h window (−3d..+12d around a +20% day) as tuples (t, o, h, l, c) with no volume. — `trade_bt.py:200-209`
- `part_a` loops over the 4 lists × 24 cells. `skipped` counts None returns. The random-coin baseline is computed with the same `trade_daily`. Then `one_per_coin` is applied. — `trade_bt.py:133-184` (loop at 164-181)
- `part_b` loops over the 2 lists × 9 cells. — `trade_bt.py:235-272` (loop at 252-263)
- `one_per_coin` keeps a trade only if the previous kept trade on that coin exited before `t_in`. — `trade_bt.py:91-99`
- `report_cells` picks, per list, the cell with the highest IS mean among those with IS n ≥ 50 and 3x-liquidation share ≤ 5%. PASS requires OOS mean > 0, weekly-clustered CI lower bound > 0, and beating the baseline. — `trade_bt.py:50, 276-299`
- The saved rows have no peak, pre-pump close or pump-day index. `bitget_fade_rows.json` holds `sym, kind, t, per, ret/ex/nh{14,30,60}, spot_bg, spot_bn, fund7, rs7, rs30, btc_sma50, btc30, dd_peak, failed_rally, age, liq, placebo`. `track1_bitget_rows.json` holds `sym, t, per, ret72, fund3, kind, bg, bg_share, bg_rs7, no_spot`. — data scan; `filters/bitget_fade.py:93-113`; `filters/track1_bitget.py:52-74`
- The peak is available by re-running the signal generators. `stale_bt.exhausted_signals(d)` returns (i, running peak, None). It needs `pre = d[p-1][4]` (the pump-day index p) for retention zones, so a tiny change is needed to also return p. `stale_bt.signals(...)` (stalled) returns (i, 90d peak, retention). — `research/backtest/stale_bt.py:48-74, 87-105`
- EMA and ATR helpers exist: `engine.ema_series`, `engine.atr_series`. — `research/backtest/engine.py:113-136`

### Proposed changes (description only; no repo edits made)
1. **`trade_daily_limit(d, i, zone, K, stop_rule, tp, hold, fund)`**, next to `trade_daily`:
   - For j = i+1 … i+K: if `d[j][2] >= zone`, the order fills at `zone`. If `d[j][1] > zone` (a gap open above the zone), fill at the open. This is better for a short. A conservative option is to always fill at `zone`; pre-register which one is used.
   - Optional queue haircut: require `high >= zone×1.002` for a fill.
   - The stop is defined from the fill (`zone×(1+s)`) or from the structure (`peak×1.05`).
   - **Same-bar rule (daily):** if the fill day's high also reaches the stop, count it as stopped at the stop. The TP is checked only from day j+1, because the intraday order of low and high is unknown.
   - The hold is counted from the fill day j.
   - Return `{"why": "nofill"}` (not None) when unfilled, and keep None only for insufficient data.
2. **`trade_hourly_limit(b, k, zone, K_h, stop_rule, hold, fund)`**: same logic on 1h bars with the same same-bar rule. The hourly EMA20 and ATR14 are computed on the window bars.
3. **`part_a` / `part_b` loops**: add a `nofill` counter next to `skipped`. Compute zone inputs per signal: C = signal close, P = peak from stale_bt, EMA20/ATR14 from the daily or hourly bars. Run the **same limit rule on the random-coin baseline**, with that coin's own C/EMA/ATR, so the baseline also has misses.
4. **`one_per_coin`**: a pending, unfilled order should also block the coin for its K-day window. Otherwise a second signal could double-count the same move. Use `t_in = fill time` for filled trades.
5. **`stats` / `report_cells`**: add these outputs:
   - fill rate
   - mean per **signal** (unfilled = 0 return)
   - mean per **fill**
   - market-entry result on the **unfilled** subset and on the **filled** subset (adverse-selection check)
   - share of fills stopped on the fill bar

   Apply MIN_N to fills. Keep the 3x-liquidation cap. Measure MAE from the fill.

### How to count missed signals
- Primary metric: **mean net per signal**, with unfilled = 0 (no position, no cost). This is what the account experiences per alert, and it can be compared directly with market entry on the same signals.
- Also report: fill rate; mean per fill; the "opportunity cost" = mean market-entry net on the signals that did not fill; and capital-days used. A rule that wins per fill but loses per signal versus market entry has only selected the trades it gets.
- Pending-order windows block the coin (see point 4), and unfilled orders are never converted to market orders at expiry. A "fallback to market at expiry" variant would be a separate rule and count against the grid.

### Inferences
- The daily same-bar rule is the biggest source of optimism or pessimism. For `exhausted`, hourly bars exist for most signals (see Q4), so the daily result can be cross-checked on 1h bars for ~78% of signals. For `stalled`, only daily is possible.

### Gaps
- The Bitget hourly history is not on disk, so the hourly checks use Binance perp bars, a different venue from where the user trades.
- `trade_hourly` is keyed to `b[k][0] == t` (hour-aligned). Alerts are hour-aligned (minute 0 in all sampled rows), so this is fine.

---

## Q4. Data on disk usable for an entry-zone backtest (paths, bar size, coverage, fields)

### Takeaway
Daily Bitget perps cover all three lists. Hourly Binance bars cover the flash alerts and most `exhausted` signals, but almost no `stalled` signals. IS samples are small for everything except all alerts: `exhausted` 72, `stalled` spot ≤ 2.3 55, Bitget 3/3 102. Selecting on IS alone with n ≥ 50 fills is therefore not feasible for `exhausted` and `stalled` zone rules (see the grid notes).

### Cited Findings (from read-only scans of the folders; paths relative to `research/backtest/`)

| Path | Bar | Files | Coverage | Row layout |
|---|---|---|---|---|
| `data_bitget/daily/` | 1d (00:00 UTC) | 464 symbols | 2020-10-28 → 2026-12-01. First-bar quantiles 25/50/75% = 2023-07, 2024-11, 2025-08. Only 134 files start before 2024 | Bitget kline `[t_open, o, h, l, c, base_vol, t_close, quote_vol, 0, '0', '0']`. `common._rows` maps it to (t, o, h, l, c, qv, trades, taker_buy_quote); trades/taker are 0 on Bitget. Gaps are filled with flat zero-volume bars by `bitget_fade.fill_gaps` (`filters/bitget_fade.py:36-44`). Only currently listed contracts (survivorship), per `reports/Backtest Fade Watch บน Bitget.md:41` |
| `data_bitget/spot_daily/` | 1d | 349 | to 2026-12-01 | same as above |
| `data/daily/` (Binance perps) | 1d | 657 (incl. 136 delisted, per the FOMO report) | 2021-01-01 → 2026-11-30 | Binance kline, 12 fields `[t, o, h, l, c, vol, t_close, quote_vol, trades, taker_buy_base, taker_buy_quote, 0]` |
| `data/spot_daily/` (Binance spot) | 1d | 657 | 2021-01 → 2026-11-30 | Binance kline (used for the spot_bn ratio) |
| `data/hourly/` | 1h | 6,127 `SYMBOL_YYYYMMDD.json` | 2021-01 → 2026-11-22. Each file covers −3d..+12d around a Binance +20% close day (about 361 bars) | Binance kline, 12 fields (as daily). `trade_bt.bars_for` uses only (t, o, h, l, c) (`filters/trade_bt.py:200-209`) |
| `data/funding/` | per settlement | 6,127 (paired with hourly) | same windows | dicts `{symbol, fundingTime, fundingRate, markPrice, rateType}` |
| `data/funding_full/` | per settlement (4h/8h) | 626 symbols | 2021-01-02 → 2026-11-30 | `[[t, rate], …]` ascending. Used by trade_bt for funding during the hold (`filters/common.py:62-67`) |
| `filters/bitget_fade_rows.json` | per signal (daily close) | 2,884 rows; info scale 0.0709 (Bitget/Binance volume ratio) | 2020-11-24 → 2026-11-30 | keys listed in Q3 |
| `filters/track1_bitget_rows.json` | per alert (hour) | `[rows, base]`; 23,612 deduplicated alerts (bd/radar) | 2021-01-01 → 2026-11-30 | keys `sym, t, per, ret72, fund3, kind, bg, bg_share, bg_rs7, no_spot`. `base` = random-hour baseline rows with ret/fell/nh at 24/72/168h |
| `filters/track1_rows.json` | per alert | original Binance-side alerts | — | input to track1_bitget |

**Signal counts per list and period**
- `exhausted` (all): IS 72 / OOS 424 / HOLD 122 = 618. With Binance spot ≤ 2.3: IS 20 / OOS 164 / HOLD 46.
- `stalled` (all): IS 384 / OOS 1,516 / HOLD 366. With **spot ≤ 2.3 (the live list): IS 55 / OOS 425 / HOLD 167 = 647**.
- Flash **Bitget 3/3** (cut 2.54×, no-spot does not pass, as in trade_bt): **1,403 alerts, IS 102 / OOS 953 / HOLD 348**; 1,101 breakdown and 302 radar. This matches "Bitget 3/3 (cut 2.54x): 1403 alerts" in `trade_bt_results.txt:482`.

**Hourly coverage for zone tests** (an hourly window must contain the stated span)
- Bitget 3/3 alerts with bars covering alert +24h / +72h / +168h / +240h: 1,378 / 1,334 / 1,199 / 322. All alerts: 22,734 / 21,574 / 18,841 / 4,611. A K = 72h order window plus a 72h hold (144h) is feasible for about 1,200 of 1,403. A 168h hold after a 72h window is not.
- `exhausted` signals with Binance hourly bars covering signal day +1 onward for 72h / 168h / 240h: 544 / 482 / 310 of 618 (same-name symbols only).
- `stalled` spot ≤ 2.3: 145 / 22 / 22 of 647. **Hourly testing of stalled is not possible.** Use daily Bitget only.

### Inferences
- Zone rules for `exhausted` and `stalled` should be run on daily Bitget bars, the venue the user trades, with an hourly cross-check for `exhausted` (K ≤ 7d, hold capped by the window, so descriptive only).
- Flash alerts can be fully tested on hourly bars with K ≤ 72h and hold ≤ 72h.

### Gaps
- No Bitget hourly data. No Bitget funding beyond about 3 months: funding comes from Binance `funding_full`, and coins only on Bitget get zero funding.
- The IS period on Bitget is thin because most contracts were listed after 2023.

---

## Q5. Proposed small, pre-registerable entry-zone grid per list

### Takeaway
The grid has 6 rules plus 1 baseline per list, 21 rules in total. Exits are held fixed at each list's already-chosen or report-standard cell, so only the entry varies. The grid is ranked on one pre-declared metric (mean per signal) and judged on a period not used for ranking. The limit is filled only if price trades up into the zone within K, and cancelled otherwise.

### Shared definitions (fix before running)
- **C** = signal close: the daily close of the signal day, or for flash alerts the close of the alert hour bar.
- **P** = peak:
  - `exhausted`: the running peak from `stale_bt.exhausted_signals`.
  - `stalled`: the 90d peak from `stale_bt.signals`.
  - Flash: the highest 1h high in the 72h up to and including the alert bar.
- **EMA20 / ATR14** = values at the signal bar: daily for Fade Watch, 1h for flash.
- **Fill**:
  - First bar after the signal whose high ≥ zone, within K; fill price = zone.
  - Same-bar stop counts as hit. TP starts the bar after the fill.
  - Hold counted from the fill.
  - Unfilled = 0 return, and the coin is blocked for K.
- **Costs and funding** exactly as in `trade_bt.py` (0.16% per side, Binance funding). Liquidation proxy unchanged.
- **Exits held fixed per list**:
  - Fade Watch lists: TP −30% from fill, time exit at day 30. This is the passed stalled rule (`trade_bt_results.txt:331`) and the IS-chosen hold for exhausted (`:129`).
  - Flash: time exit 72h after the fill. This matches the IS-chosen flash hold (`:519`).
- **Stops**: either "zone + s%", or "above structure" (P × 1.05) with a skip if that stop is > 40% above the zone, so liquidation at 2x is impossible.
- **Every rule is also reported with K = 3d** (flash: K = 24h) as a sensitivity row. These rows are not eligible for selection.

### List A — Fade Watch `exhausted` (daily Bitget; n 72/424/122)
Context:
- Market entry with stop +15% is stopped 69% of the time, OOS −2.86% (`trade_bt_results.txt:129-133`).
- Market entry with no stop gives OOS −3.26% to −4.29% and liquidation 3x 27-43% (`:32-48`).
- New high within 30d: 37% (`bitget_fade_results.txt:30`).

The signal already sits ≥ 17.5% below P with retention ≤ 0.6, so P − C ≥ 0.175·P.

| # | Zone (sell limit) | K | Stop |
|---|---|---|---|
| A0 | baseline: next open (market) | — | entry +25% (an existing trade_bt cell) |
| A1 | C × 1.10 | 7d | zone +25% |
| A2 | C × 1.15 | 7d | zone +25% |
| A3 | C + 0.382 × (P − C) | 7d | P × 1.05 (skip if > 40% above zone) |
| A4 | C + 0.50 × (P − C) | 7d | P × 1.05 (skip if > 40%) |
| A5 | max(daily EMA20, C × 1.05) | 7d | zone +25% |
| A6 | confirmation: next open after the first daily close < signal-day low, within 7d | 7d | entry +25% |

Hourly cross-check (descriptive): A1-A4 on Binance 1h bars for the ~482 signals with 168h coverage, hold capped at the window end.

### List B — Fade Watch `stalled` with Binance spot ≤ 2.3× Bitget perp (daily Bitget; n 55/425/167)
Context:
- Market entry, stop +25%, TP −30%, hold 30d passed: OOS +4.54%, HOLD +8.05%, stop hit 32% (`trade_bt_results.txt:331-335`).
- New high within 30d is lower: 22% OOS for all stalled (`bitget_fade_results.txt:39`).
- P is a ≥ 7-day-old 90d peak, often far above C, so retracement zones of P − C would rarely fill. Use close-relative zones.

| # | Zone (sell limit) | K | Stop |
|---|---|---|---|
| B0 | baseline: next open (the live pass rule) | — | entry +25% |
| B1 | C × 1.05 | 7d | zone +25% |
| B2 | C × 1.10 | 7d | zone +25% |
| B3 | C × 1.15 | 7d | zone +25% |
| B4 | daily EMA20 if EMA20 > C, else no order | 7d | zone +25% |
| B5 | C + 1 × ATR14 (daily) | 7d | zone +25% |
| B6 | confirmation: next open after the first daily close < signal-day low, within 7d | 7d | entry +25% |

The question here is mostly defensive: does waiting for a better price **keep** the +4.5% while cutting stop-outs, or does it miss the best trades?

### List C — Hourly flash alerts with Bitget 3/3 score (Binance 1h bars; n 102/953/348)
Context:
- Market entry is swept by tight stops: stop +5% gives 71% stopped, OOS +0.26%.
- Stop +10%, hold 72h: OOS +0.81%, stop hit 50%.
- Stop +20%, hold 168h: OOS +0.96% (`trade_bt_results.txt:482-523`).
- New high within 72h is 25-31% even at the top scores (`reports/Filter backtest เหรียญหมดแรง.md:80-88`).

| # | Zone (sell limit) | K | Stop |
|---|---|---|---|
| C0 | baseline: next-hour open | — | entry +10% (an existing cell) |
| C1 | C × 1.03 | 24h | zone +10% |
| C2 | C × 1.06 | 24h | zone +10% |
| C3 | C × 1.10 | 72h | zone +10% |
| C4 | max(1h EMA20, C × 1.02) | 24h | zone +10% |
| C5 | C + 1 × ATR14 (1h) | 24h | zone +10% |
| C6 | C + 0.5 × (P72 − C) | 72h | P72 × 1.03 (skip if > 20% above zone) |

Optional 7th rule if a confirmation arm is wanted: the first 1h close below the prior 12h low within 24h (the `wait_then_break` style from `strategies.py:176-199`), stop entry +10%.

### Selection and pass rule (pre-register in the script docstring before running, like `trade_bt.py:1-28`)
- **Ranking metric**: mean net **per signal** (unfilled = 0).
- **Ranking period**:
  - Flash list: IS, with ≥ 50 fills, which is feasible since IS has 102 alerts.
  - Fade Watch lists: IS has only 72 and 55 signals, so per-signal ranking on IS gives fewer than 50 fills. Pre-register **IS + OOS (before 2026-06-01)** as the ranking set and **HOLD (2026-06+) as the sole judging period**. HOLD has n ≈ 122 / 167 signals.
  - HOLD was already viewed descriptively for market entries only, never for zone rules. State this openly.
- **PASS** requires all of:
  - the judging-period mean per signal > 0, with a weekly-clustered bootstrap CI lower bound > 0;
  - beats that list's baseline row (A0/B0/C0) on the same signals;
  - fill rate ≥ 40%, so a "pass" cannot come from 10 lucky fills;
  - 3x liquidation share ≤ 5%.
- **Multiple testing**: 21 rules (18 zone rules plus 3 baselines). Report every rule, not only the chosen one. Also report a Bonferroni or Holm view of the judging test: 6 candidates per list means a 99.2% CI per list, or 18 candidates overall means 99.7%.
- **Diagnostics to print for every rule**:
  - fill rate
  - mean per fill
  - market-entry mean on filled vs unfilled signals
  - stop-on-fill-bar share
  - median bars to fill
  - MAE from the fill
- **Descriptive first (no selection)**, per list: the distribution of the maximum high above C within 3 and 7 days (or 24/72h), and the share reaching +5/10/15/20%. This shows the fill rate each zone can achieve before any P&L is looked at.

### Inferences
- With exits fixed, the grid isolates the entry effect.
- The structure stop (P × 1.05) in A3/A4/C6 tests whether "stop above the peak" beats a fixed-percentage stop when entering on a bounce. This follows the FOMO report's recommendation of structural stops (`reports/Short เหรียญหลังปั๊ม FOMO.md:83`).
- The repo has no bounce-size distribution, so the fill rates cannot be predicted from repo evidence. That is why the descriptive step comes first.

### Gaps
- The ±0.382/0.5 retracement and EMA20 zones have no prior support in the repo or the literature notes (`entry_timing_patterns.md:84-85`). They are included as common practitioner levels, not because there is evidence for them.
- A "prior breakdown level" zone (the level below which price broke before the signal) needs a pre-signal swing low definition that the daily Fade Watch generators do not compute. It is left out of the grid to keep it small. If wanted, it is best tested on flash alerts as a retest zone, reusing `zip_v2`'s break-level logic (`strategies.py:101-105`).
