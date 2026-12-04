# Repo audit: where Fade Watch loses accuracy, and what was already tested

Scope: read-only audit of `D:\droidCli\lineCon` (code, saved result files, reports). No code was run and no network calls were made. All "Source" links are local files; line numbers refer to the files as of 2026-12-02 (branch `feat/short-research-paper-trade`, working tree incl. untracked files).

## 1. Signal logic and inputs (fade_monitor.py, alert_score.py, binance_bot.py)

### Takeaway
Fade Watch uses only daily OHLC + quote volume of the perp plus a 7-day Binance-spot-volume share; it ignores funding, OI, basis, trade counts, listing age, BTC regime and liquidity tier, even though funding (stalled list) already passed the repo's own test protocol on both Binance and Bitget. The flash-alert score (alert_score.py) uses funding, trade size/count and BTC-relative strength, but it depends on the Binance futures API, which the repo itself says is blocked (HTTP 451) on GitHub Actions, so in production it most likely falls back to sending alerts unscored.

### Cited Findings
**Exhausted list (🎯)**
- Parameters: pump day close/prev close >= +30%, prev day not itself a +30% day, watch window 14 days, close <= running peak x (1-0.175), retention (c-pre)/(pump-day high - pre) <= 0.60 — [fade_monitor.py:63-66, 317-331](D:/droidCli/lineCon/fade_monitor.py)
- Liquidity: pump-day quote volume >= floor[0] and the 7 days before the pump average >= floor[1]; Bitget floors (3.5e6, 0.7e6), Binance fapi (50e6, 10e6), spot (20e6, 4e6) — [fade_monitor.py:87, 323](D:/droidCli/lineCon/fade_monitor.py)
- Only the latest +30% day in the window is tested: if it fails the pullback/retention test the function returns None instead of checking older pumps — [fade_monitor.py:332](D:/droidCli/lineCon/fade_monitor.py). The backtest generator instead walks every pump and takes the first qualifying close — [stale_bt.py:87-105](D:/droidCli/lineCon/research/backtest/stale_bt.py)
- ⭐ for exhausted = spot-light only (0 < share <= SPOT_SHARE_MAX) — [fade_monitor.py:412, 415](D:/droidCli/lineCon/fade_monitor.py)

**Stalled list (🕰️)**
- base = lowest close in [i-90, i-21]; peak = highest high after base; needs rise >= +100%, no new high for >= 7 days, close >= base x 1.3, no close-to-close day >= +20% in the last 7 days, first close >= base x 1.3 at least 21 days ago; 7-day avg volume >= floor[1] — [fade_monitor.py:67-73, 336-356](D:/droidCli/lineCon/fade_monitor.py)
- Same rule as backtest `stale_bt.signals` (one signal per symbol per 30 days in the backtest) — [stale_bt.py:48-74](D:/droidCli/lineCon/research/backtest/stale_bt.py)
- Stalled hits are dropped unless spot-light; ⭐ = spot-light and close >= 37% below the 90-day peak (DEEP_DRAWDOWN) — [fade_monitor.py:78, 413-415](D:/droidCli/lineCon/fade_monitor.py)

**Spot share**
- SPOT_SHARE_MAX = {"fapi": 0.17, "bitget": 2.3}; on Bitget the ratio is Binance spot 7d quote volume / Bitget perp 7d quote volume — [fade_monitor.py:75-77](D:/droidCli/lineCon/fade_monitor.py)
- spot_share returns None when spot data is unknown, 0.0 when the coin has no Binance spot pair — [fade_monitor.py:359-369](D:/droidCli/lineCon/fade_monitor.py)
- spot_qv returns None on any request exception or any non-200/non-400 status (e.g. 429, 5xx, 451) — [fade_monitor.py:198-206](D:/droidCli/lineCon/fade_monitor.py)

**Other daily_scan gates and follow-up**
- Extra live-only gate: current 24h ticker volume >= floor[1] — [fade_monitor.py:400-402](D:/droidCli/lineCon/fade_monitor.py)
- Flag stored with entry price = signal-day close (`hit["close"]`) — [fade_monitor.py:425-427](D:/droidCli/lineCon/fade_monitor.py); backtest entry = next day's open — [common.py:82-86](D:/droidCli/lineCon/research/backtest/filters/common.py)
- Re-flag only if not seen for 30 days (REFLAG_GAP_DAYS) — [fade_monitor.py:81, 418-428](D:/droidCli/lineCon/fade_monitor.py)
- Follow-up at 14/30/60 days records absolute change and change vs a chain-linked "market index" = product of daily medians of the 24h ticker change of liquid coins, advanced once per scan day; missed days are not chained — [fade_monitor.py:80, 436-447, 458-477](D:/droidCli/lineCon/fade_monitor.py)
- Live "worse than market" stat = share of ex<0 among records that have ex — [fade_monitor.py:480-491](D:/droidCli/lineCon/fade_monitor.py)
- New-high invalidation: any daily high since flag day-1 above stored peak — [fade_monitor.py:397-399](D:/droidCli/lineCon/fade_monitor.py)

**Inputs used vs ignored in fade_monitor.py**
- Used: Bitget daily o/h/l/c/quote-volume, 24h ticker (last, change, quote volume), Binance spot daily quote volume, Bitget `isRwa` flag — [fade_monitor.py:156-236](D:/droidCli/lineCon/fade_monitor.py)
- Not referenced anywhere in fade_monitor.py: funding rate, open interest, basis/premium, trade count, taker buy/sell, BTC regime, listing age, sector (no such calls in the file; the only Market endpoints are /contracts, /tickers, /history-candles, Binance /klines, /ticker/24hr, /exchangeInfo) — [fade_monitor.py:156-236](D:/droidCli/lineCon/fade_monitor.py)

**Flash-alert score (alert_score.py) and its use in binance_bot.py**
- 5 binary points: spot share <= 0.18, mean of last 3 funding rates <= 5.8e-05, max 1h avg trade size of last 24h >= 1.67x median of hours 48-168 ago, >= 1.04M trades in 24h, coin 7d return minus BTC 7d >= +32.5% — [alert_score.py:38-42, 177-205](D:/droidCli/lineCon/alert_score.py)
- Funding is fetched only here (`/fundingRate`, limit 3); no OI — [alert_score.py:166-174](D:/droidCli/lineCon/alert_score.py)
- Backtested hit rates by points (fell after 72h, IS/OOS/holdout): 0 pts 44/50/48%, 3 pts 54/60/60%, 5 pts 62/68/76%, vs any hour of the same pumps 52/56/58% — [alert_score.py:15-17](D:/droidCli/lineCon/alert_score.py)
- Score requires fapi.binance.com ping; if unreachable, score = None — [alert_score.py:135-143](D:/droidCli/lineCon/alert_score.py)
- In the bot, a flash alert is pushed if `pts is None or pts >= 3` — so with the futures API blocked every alert is pushed unscored — [binance_bot.py:1269-1277](D:/droidCli/lineCon/binance_bot.py)
- Futures API is ON by default (`FUTURES_API` default "1") — [binance_bot.py:1144-1150](D:/droidCli/lineCon/binance_bot.py); workflows run on `ubuntu-latest` and set none of FUTURES_API/ALERT_SCORE/FADE_SOURCE — [.github/workflows/binance.yml:19](D:/droidCli/lineCon/.github/workflows/binance.yml), [.github/workflows/schedule.yml:13](D:/droidCli/lineCon/.github/workflows/schedule.yml)
- The repo states GitHub Actions gets HTTP 451 from the Binance futures API — [alert_score.py:19-20, 86-87](D:/droidCli/lineCon/alert_score.py); [reports/Backtest Fade Watch บน Bitget.md:6, 48](D:/droidCli/lineCon/reports/Backtest%20Fade%20Watch%20บน%20Bitget.md)
- The underlying Tier1 exhaustion score (sell ratio+CVD, upper wick, RSI divergence/rollover, red-candle dump) — [binance_bot.py:451-495](D:/droidCli/lineCon/binance_bot.py); Tier1 could not be evaluated on 1h bars (24/49 events) — [reports/Filter backtest เหรียญหมดแรง.md:70](D:/droidCli/lineCon/reports/Filter%20backtest%20เหรียญหมดแรง.md)

### Inferences
- If production runs on GitHub Actions (as the 451 notes imply), the flash-alert fade score is very likely inactive and alerts go out unfiltered — the condition the backtest found to be no better than a random hour (52-57%). This should be confirmed from Actions logs ("[score] futures API unreachable").
- Fade Watch's only cross-sectional discriminator is the spot share; everything else is price-path shape. Funding (already in the data and already passing for stalled) is the cheapest missing input.

### Gaps
- Actual production logs / Gist state (fade_monitor.json, live scorecard) were not readable offline, so the live hit rate is unknown.
- Bitget `/tickers` field semantics (`quoteVolume`, `change24h`) were not verified against Bitget docs (no web access in this task).

## 2. Known bugs/gaps: spot share None, and k[6] vs k[7]

### Takeaway
(a) Confirmed: a stalled coin whose spot share is None (spot request failed) passes onto the list unfiltered, and the report header still claims the list is spot-filtered. (b) Not a bug: `fade_monitor._bitget_daily` reads raw Bitget k[6], and the research downloader writes that same raw k[6] into position 7 of a Binance-layout array, which the backtest reads as k[7]; both are the quote (USDT) volume.

### Cited Findings
**(a) Stalled with share None**
- `spot_light = share is not None and 0 < share <= max`; stalled is skipped only `if kind == "stalled" and share is not None and not spot_light` — so share None → kept — [fade_monitor.py:412-414](D:/droidCli/lineCon/fade_monitor.py)
- share is None whenever spot_qv hits a request exception or non-200/400 status, or perp volume is 0 — [fade_monitor.py:198-206, 362-369](D:/droidCli/lineCon/fade_monitor.py)
- star for such coins is False (needs spot_light) — [fade_monitor.py:415](D:/droidCli/lineCon/fade_monitor.py)
- Report text on Bitget source always says the stalled list is "only coins with Binance spot <= 2.3x Bitget futures ... 58-64%" — [fade_monitor.py:536-538](D:/droidCli/lineCon/fade_monitor.py); the per-coin line just omits the spot text when share is None — [fade_monitor.py:499-503](D:/droidCli/lineCon/fade_monitor.py)
- Unfiltered stalled has no edge: Bitget 51/52/57% worse than market (IS/OOS/HOLD) vs 64/58/60% filtered (as reported) — [bitget_fade_results.txt:11](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt); [reports/Backtest Fade Watch บน Bitget.md:22-24](D:/droidCli/lineCon/reports/Backtest%20Fade%20Watch%20บน%20Bitget.md)
- Spot requests are not rate-limited (plain `self.s.get`, 6 worker threads only for daily fetch; spot calls are sequential inside the scan loop) — [fade_monitor.py:194-207, 380, 410-411](D:/droidCli/lineCon/fade_monitor.py)
- Related: the follow-up stats also mix these unfiltered stalled flags into the 🕰️ track record because flags do not store whether share was known — [fade_monitor.py:425-427, 480-484](D:/droidCli/lineCon/fade_monitor.py)

**(b) Bitget volume index**
- Live: `"qv": float(k[6])` on raw Bitget candles — [fade_monitor.py:235-236](D:/droidCli/lineCon/fade_monitor.py)
- Downloader: writes `[t, k[1], k[2], k[3], k[4], k[5], t+DAY-1, k[6], 0, "0", "0"]`, i.e. raw k[6] → position 7 — [download_bitget.py:5-7, 83](D:/droidCli/lineCon/research/backtest/filters/download_bitget.py)
- Backtest loader reads position 7 as quote volume — [common.py:38-41](D:/droidCli/lineCon/research/backtest/filters/common.py); [stale_bt.py:35](D:/droidCli/lineCon/research/backtest/stale_bt.py)
- Sanity check of the saved file `data_bitget/daily/BTCUSDT.json` last row: base vol 55,093 (pos 5) and quote vol 3.335e9 (pos 7) at close ~59,670 → 55,093 x ~60k ≈ 3.3e9, so position 7 (= raw k[6]) is USDT volume — [research/backtest/data_bitget/daily/BTCUSDT.json](D:/droidCli/lineCon/research/backtest/data_bitget/daily/BTCUSDT.json) (inspected locally)
- forward_log.py reads k[7] from `DB.history()` output, which is the converted layout, so it is also consistent — [forward_log.py:65-68](D:/droidCli/lineCon/research/forward/forward_log.py)

**Other live-vs-backtest mismatches found while checking**
- Backtest fills Bitget maintenance-day gaps with flat zero-volume candles so index i = calendar day; live `_bitget_daily` does not, so "90 days"/"7 days" windows are bar counts, not days, when gaps exist — [bitget_fade.py:36-44](D:/droidCli/lineCon/research/backtest/filters/bitget_fade.py) vs [fade_monitor.py:220-236](D:/droidCli/lineCon/fade_monitor.py)
- Entry price close vs next open, and chain-linked daily-median index vs median of 30-day forward returns (see section 1) — [fade_monitor.py:425, 436-447](D:/droidCli/lineCon/fade_monitor.py); [common.py:82-104](D:/droidCli/lineCon/research/backtest/filters/common.py)

### Inferences
- Impact of (a): any spot-API hiccup silently injects no-edge stalled coins (≈51-57% "worse" vs ≈58-64%) into a list advertised as filtered, and contaminates the live 🕰️ scorecard. Severity depends on how often Binance spot klines fail from Actions; a single 429 burst could affect a whole day's list. Simple fix direction: treat None as "not spot-light" for stalled (drop) or label it.
- Impact of (b): none; the claimed k[6]/k[7] discrepancy is a layout conversion, not an error.
- The chained-median live benchmark is biased relative to the backtest benchmark (product of daily medians ≠ median of 30-day returns), so live "แย่กว่าตลาด %" is not directly comparable to the 58-86% backtest figures shown in the same message.

### Gaps
- How often spot_qv actually returns None in production is unknown without logs.

## 3. What the backtests found (filters that worked / failed, sample sizes)

### Takeaway
Only one family survived out of sample in both exchanges: low spot/futures volume share (strongest for the stalled list). Funding <= 0.0058% passed for stalled on Bitget and partly on Binance but is unused in Fade Watch. Listing age >= ~378 days passed for stalled on mean excess but failed median/share metrics, multiple-testing control and does not beat simply shorting the market. MAX, BTC/macro regime, sector heat, failed rally, RS vs BTC (for Fade Watch) failed. Crucially, every unfiltered list has a positive mean excess return in IS/OOS: the lists win on "share worse than median" while losing on mean because of squeezes.

### Cited Findings
**Protocol**
- IS < 2024-01-01 (thresholds from IS terciles), OOS 2024-01..2026-05, HOLD >= 2026-06; metric = forward return minus same-day median of liquid perps; PASS = same sign IS & OOS, OOS weekly-cluster bootstrap CI excludes 0, BH FDR 10%, OOS n >= 100; placebos included — [common.py:1-11, 28-34](D:/droidCli/lineCon/research/backtest/filters/common.py); [reports/Filter backtest เหรียญหมดแรง.md:31-47](D:/droidCli/lineCon/reports/Filter%20backtest%20เหรียญหมดแรง.md)
- Data: Binance 649 USDT-M perps incl. delisted, 2021-01..2026-11; spot daily 448; full funding — [reports/Filter backtest เหรียญหมดแรง.md:4](D:/droidCli/lineCon/reports/Filter%20backtest%20เหรียญหมดแรง.md)

**Unfiltered baselines (Binance, track2)**
- Exhausted share worse than market at 30d: 59% (n 282) / 66% (525) / 73% (124) IS/OOS/HOLD; stalled 52% (1065) / 53% (1851) / 60% (328) — [track2_results.txt:22-39](D:/droidCli/lineCon/research/backtest/filters/track2_results.txt)
- But mean excess at 30d is positive: exhausted +8.8% IS (CI +1.1..+17.7), +2.1% OOS, −9.8% HOLD; stalled +6.8% IS, +5.4% OOS (CI +3.3..+7.9), +3.4% HOLD — [track2_results.txt:1-19](D:/droidCli/lineCon/research/backtest/filters/track2_results.txt)
- New high within 30d: exhausted 31-40%, stalled 21-33% — [track2_results.txt:2-19](D:/droidCli/lineCon/research/backtest/filters/track2_results.txt)

**Bitget re-test (bitget_fade)**
- 464 Bitget perps; Bitget/Binance perp volume ratio 0.071 (n=30,136 coin-days) used to scale floors — [bitget_fade_results.txt:1](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt)
- Exhausted worse-than-market 56% (n 72) / 61% (424) / 71% (112); stalled 51% (384) / 52% (1516) / 57% (310) — [bitget_fade_results.txt:4, 11](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt)
- Exhausted mean excess 30d: +4.2% IS, +9.8% OOS (CI +2.0..+19.5, i.e. significantly *outperforms* the market on mean), −6.7% HOLD; stalled +7.5% IS, +5.9% OOS (CI +3.8..+8.2), +4.9% HOLD — [bitget_fade_results.txt:26-43](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt)

**Spot/futures share (A3/A4) — the one robust filter**
- Binance stalled spot share <= 0.1775 (IS tercile): PASS on under30, under60, ex30, ex60; e.g. ex30 IS d −8.6% (n 353, z −4.7), OOS −8.6% (n 264, CI −12.3..−5.1) — [track2_results.txt:184, 217, 250, 283](D:/droidCli/lineCon/research/backtest/filters/track2_results.txt)
- Binance exhausted spot share <= 0.1653: PASS only on under60 (OOS d −14.8%, n 135); not PASS on under30 (IS z −1.5, OOS CI −17.5..+0.8) or ex30 (OOS CI −22.9..+4.1) — [track2_results.txt:48, 82, 116, 150](D:/droidCli/lineCon/research/backtest/filters/track2_results.txt)
- Combined list numbers used in the live docstring: stalled + spot 60/62/60% (n 353/264/100), + depth <= −37% 66/65/64% (n 148/132/47), new high 30d 11/5/6% — [combine_results.txt:3-14](D:/droidCli/lineCon/research/backtest/filters/combine_results.txt)
- Bitget exhausted, Binance-spot/Bitget-perp share <= 2.302 (IS tercile): under30 IS d −35.9% (n 21, z −3.1), OOS −17.1% (n 164, CI −25.6..−7.8), fell30 85% — but not marked PASS — [bitget_fade_results.txt:48, 82](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt)
- Bitget stalled: IS tercile for Binance-spot share was 3.639, PASS on ex30 only (OOS d −8.8%, n 611); Bitget-own-spot share <= 0.17/0.18 (FIXED) PASS on under30 and ex30 (OOS n 482-506) — [bitget_fade_results.txt:116, 136-138, 150, 170-172](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt)
- The report's stalled "+ Binance spot <= 2.3x: 64/58/60% (n 55/425/149)" and exhausted "80/71/86% (n 20/164/43)" — [reports/Backtest Fade Watch บน Bitget.md:21, 24](D:/droidCli/lineCon/reports/Backtest%20Fade%20Watch%20บน%20Bitget.md) — the stalled 2.3 row does not appear in the saved results file (its headline only tests Binance-spot <= 0.17/0.30/0.50, which give n 0-31) — [bitget_fade_results.txt:15-17](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt)
- "No spot market at all": stalled squeezes more (Binance ex60 OOS +16.1%, CI +3.5..+32.0) → excluded — [track2_results.txt:304](D:/droidCli/lineCon/research/backtest/filters/track2_results.txt)

**Funding (B2)**
- Bitget stalled FIXED funding 7d <= 0.0058%: PASS on under30 (OOS d −6.4%, n 722) and ex30 (OOS −6.4%, CI −11.2..−2.3); IS effect tiny (−0.3/−1.8) — [bitget_fade_results.txt:141, 175](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt)
- Binance stalled funding low (<= 7.7e-05): PASS on under60 (OOS d −5.9%, n 978); ex30 OOS CI −8.5..−0.4 — [track2_results.txt:221, 254](D:/droidCli/lineCon/research/backtest/filters/track2_results.txt)
- Exhausted funding: OOS-only effects (Bitget FIXED under30 OOS −12.8%, CI −22.7..−3.3, IS −10.1% z −0.9) — not PASS — [bitget_fade_results.txt:73](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt); report: "helps exhausted in OOS/HOLD but not IS" — [reports/Backtest Fade Watch บน Bitget.md:35](D:/droidCli/lineCon/reports/Backtest%20Fade%20Watch%20บน%20Bitget.md)
- Funding is part of the flash-alert score — [alert_score.py:10, 187-189](D:/droidCli/lineCon/alert_score.py)

**Listing age (A5/B4) — age_binance, age_checks, control**
- Bitget stalled age >= 378: PASS ex30 (IS −7.6%, n 128; OOS −7.5%, n 757, CI −12.2..−3.4); not PASS under30 — [bitget_fade_results.txt:131, 165](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt); Binance stalled age >= 538 PASS ex30 (OOS −4.7%, n 851) but under60 flips sign (OOS +8.8%, CI +3.2..+15.0) — [track2_results.txt:187, 220, 253](D:/droidCli/lineCon/research/backtest/filters/track2_results.txt)
- Binance (4,242 signals, true onboard dates): stalled ex30 gap −8.3 / −4.6 / −6.1 pp (n 648/417, 1070/781, 226/102); under30 gap −5.6 / +4.2 / +4.4 pp (sign flips) — [age_binance_results.txt:1-12](D:/droidCli/lineCon/research/backtest/filters/age_binance_results.txt)
- Exhausted age: inconsistent (ex30 gap −10.4 / +2.5 / −12.3 pp; OLS t −0.53/+0.68/−1.08) — [age_binance_results.txt:19-32](D:/droidCli/lineCon/research/backtest/filters/age_binance_results.txt)
- Controls (pump60, size): stalled OLS age coef −7.2 pp (t −2.29) / −6.7 (−3.46) / −13.1 (−1.18) on Bitget; age>=378 lower in 6/9, 8/9, 6/9 strata — [control_results.txt:14-21](D:/droidCli/lineCon/research/backtest/filters/control_results.txt)
- Clustered SE: Binance OOS t −1.66 (week) / −1.72 (sym); HOLD t −0.84/−0.58; Bitget OOS t −3.27/−3.49; HOLD −1.39/−1.14. Within-week permutation p: Binance IS 0.012, OOS 0.014, HOLD 0.446; Bitget 0.003 / 0.002 / 0.143 — [age_checks_results.txt:2-22](D:/droidCli/lineCon/research/backtest/filters/age_checks_results.txt)
- Cutoff sweep: plateau of −5..−8 pp IS from ~270 to 540 days; OOS negative from 240-720 days — [age_checks_results.txt:24-47](D:/droidCli/lineCon/research/backtest/filters/age_checks_results.txt)
- Short PnL (30d, next-open entry, Binance funding, 0.2% fees): age>=378 mean net +7.6% (n 1,942), squeeze>+30% 9.0%; age<378 −0.2% (n 1,300), squeeze 14.4%; both underperform shorting the market on the same day (−3.6 / −9.5 pp) — [age_checks_results.txt:64-72](D:/droidCli/lineCon/research/backtest/filters/age_checks_results.txt)
- Report verdict: do not add to the live list; at most a squeeze-risk flag pending forward test — [reports/ideas เลือกเหรียญ Fade Watch.md:158-162](D:/droidCli/lineCon/reports/ideas%20เลือกเหรียญ%20Fade%20Watch.md)

**MAX / lottery (bitget_max)**
- Stalled MAX30 high (>= 0.2075): under30 IS −11.7% (z −2.4), OOS −2.4% (CI −8.7..+3.6) → fail; ex30 IS +4.7% (opposite sign) — [bitget_max_results.txt:42, 60](D:/droidCli/lineCon/research/backtest/filters/bitget_max_results.txt)
- Stalled MAX30 low (<= 0.1339) is consistently *less* likely to underperform (under30 IS +12.3%, OOS +8.4%, CI +3.1..+13.3) but not PASS — [bitget_max_results.txt:41](D:/droidCli/lineCon/research/backtest/filters/bitget_max_results.txt)
- Exhausted MAX: nothing (CIs span 0) — [bitget_max_results.txt:5-6, 23-24](D:/droidCli/lineCon/research/backtest/filters/bitget_max_results.txt)

**Macro (exploratory only)**
- 2,916 Binance stalled signals IS+OOS; mean ex30 positive in every rate/DXY/VIX/CPI bucket (+0.9% to +6.9%) except a 9-signal HY bucket; age-gap splits change sign between IS and OOS (e.g. DXY up: IS −8.5, OOS +4.5 pp) — [macro_results.txt:1-37](D:/droidCli/lineCon/research/backtest/filters/macro_results.txt)
- Pre-registered forward hypothesis: age gap negative when broad USD (DTWEXBGS) 30d change <= +1%; needs >= 60 resolved signals per group — [PREREG_macro.md:5-28](D:/droidCli/lineCon/research/forward/PREREG_macro.md)

**Other failed/weak filters for Fade Watch**
- BTC regime flips sign IS vs OOS (Bitget stalled BTC 30d low: ex30 IS −7.1%, OOS +5.8%) — [bitget_fade_results.txt:160](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt); report: B6 unstable, B7 sector not helpful, B3 failed rally weak, RS vs BTC not for Fade Watch — [reports/Filter backtest เหรียญหมดแรง.md:57-69](D:/droidCli/lineCon/reports/Filter%20backtest%20เหรียญหมดแรง.md)
- Failed rally on Bitget exhausted: OOS under30 −12.2% (CI −22.8..−3.2) but IS −1.5% → fail — [bitget_fade_results.txt:66](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt)
- Liquidity tier (C3) near-miss: Bitget exhausted bottom tercile (7d avg <= $21.2M) is *less* likely to fade: under30 IS +36.1% (z +3.3, n 25), OOS +11.6% (n 219, CI +3.3..+20.6); stalled bottom tercile (<= $3.1M) under30 OOS +7.2% (CI +1.5..+13.4) — not marked PASS — [bitget_fade_results.txt:64, 132](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt). On Binance the same direction is weaker (exhausted OOS +7.3%, CI −0.3..+15.0) — [track2_results.txt:64](D:/droidCli/lineCon/research/backtest/filters/track2_results.txt)
- Walk-forward logistic regression did not beat a points count (AUC 0.41-0.57 vs 0.52-0.56) — [combine_results.txt:33-38](D:/droidCli/lineCon/research/backtest/filters/combine_results.txt)

### Inferences
- The live list is optimised for "share that fall below the market median", not for mean outcome; the unfiltered lists have *positive* mean excess (right-tail squeezes), and even the best filter mostly shifts probability, not expectancy. Any "accuracy" improvement claim should be stated on both metrics plus squeeze share.
- Highest-value already-tested-but-unused ideas: (1) funding 7d <= 0.0058% for stalled (passed on Bitget; Binance partial); (2) raising the liquidity floor (consistent direction in both lists on Bitget, not formally passed); (3) age >= ~1 year only as a squeeze-risk tag.
- The ⭐ for exhausted is weaker than presented: on Binance it passed only at 60 days, and on Bitget the 2.3 cut is an IS tercile with IS n=21.

### Gaps
- The exact numbers for "stalled + Binance spot <= 2.3" (64/58/60%) are not in any saved results file I found; they cannot be reproduced from the saved output.
- Holdout numbers for individual filters (not just headline lists) are not printed in the result files for most tests.

## 4. Data already downloaded that could support new features

### Takeaway
The repo already holds Binance full funding history for every coin with a +20/30% event, Binance hourly klines + funding around every +20% event, Binance and Bitget spot dailies, Binance trade counts and taker-buy volume, Binance onboard dates, 13 FRED macro series and current sector tags. There is no open-interest, long/short ratio, mark/index/premium or liquidation data anywhere; OI was explicitly untestable (Binance serves 30 days).

### Cited Findings
- `data/daily/` 657 Binance perp daily files incl. delisted, layout includes trades (k[8]) and taker-buy quote volume (k[10]) — [download.py:4-8, 62-72](D:/droidCli/lineCon/research/backtest/download.py); [common.py:38-41](D:/droidCli/lineCon/research/backtest/filters/common.py) (file count from local listing)
- `data/hourly/` and `data/funding/`: 6,127 event windows each, 1h klines and funding from −3d to +12d around every daily close >= +20% with qvol >= $1M — [download.py:7-10, 118-129](D:/droidCli/lineCon/research/backtest/download.py)
- `data/funding_full/`: 626 symbols, full funding history from the first event to now (e.g. 0GUSDT 3,966 rows) — [download_funding.py:1-37](D:/droidCli/lineCon/research/backtest/download_funding.py); [download_funding.log](D:/droidCli/lineCon/research/backtest/download_funding.log)
- `data/spot_daily/` 657 files (Binance spot, [] if none) — [download_spot.py:6](D:/droidCli/lineCon/research/backtest/filters/download_spot.py)
- `data_bitget/daily/` 464 perps and `data_bitget/spot_daily/` 349 Bitget spot; Bitget has no trade count/taker volume (zeros) and only ~3 months of funding — [download_bitget.py:5-13](D:/droidCli/lineCon/research/backtest/filters/download_bitget.py); [download_bitget.log](D:/droidCli/lineCon/research/backtest/download_bitget.log)
- `data/symbols.json` with Binance `onboardDate`; used for true listing age — [download.py:62-72](D:/droidCli/lineCon/research/backtest/download.py); [forward_log.py:77-87](D:/droidCli/lineCon/research/forward/forward_log.py)
- `data/macro/`: 13 FRED CSVs (BAMLH0A0HYM2, CPIAUCSL, DCOILWTICO, DFF, DGS10, DGS2, DTWEXBGS, FEDFUNDS, M2SL, T10Y2Y, UNRATE, VIXCLS, WALCL) — local listing; [macro_test.py:4](D:/droidCli/lineCon/research/backtest/filters/macro_test.py)
- `data/sectors.json`: today's tags only — [reports/Filter backtest เหรียญหมดแรง.md:128](D:/droidCli/lineCon/reports/Filter%20backtest%20เหรียญหมดแรง.md)
- No OI / longShort / premiumIndex references in any .py file (grep for openInterest, longShort, premiumIndex returned nothing) — repo-wide grep; OI untestable: "Binance gives only 30 days back" — [reports/Filter backtest เหรียญหมดแรง.md:64](D:/droidCli/lineCon/reports/Filter%20backtest%20เหรียญหมดแรง.md)

### Inferences
- Testable now without new downloads: funding level/trend/sign-change for both lists (funding_full); funding *change* since the pump; spot-vs-perp close spread as a crude basis proxy (Binance spot daily vs perp daily closes, or Bitget spot vs perp) — note this is close-to-close, not a true premium index; taker sell share and trade-size features on Binance (already in features.py: sell_share7, whale_ratio, trades7) — [features.py:12-31](D:/droidCli/lineCon/research/backtest/filters/features.py); intraday post-pump structure (hourly files) but only for the ±12-day window around +20% days.
- Not possible without new data: OI history, liquidation data, real premium/mark-index basis, historical market cap, token unlocks, historical sector tags.
- Bitget-only coins have no funding history in the dataset (funding taken from Binance) — any funding feature on Bitget coverage is partial — [reports/Backtest Fade Watch บน Bitget.md:41](D:/droidCli/lineCon/reports/Backtest%20Fade%20Watch%20บน%20Bitget.md)

### Gaps
- Exact date coverage of each funding_full file and how many Bitget signals have funding coverage were not counted.

## 5. Research hygiene issues

### Takeaway
The holdout is spent, ~700 hypotheses have been tested with FDR applied only within each batch, the Bitget universe is current-listings only, signals overlap cross-sectionally, and some headline thresholds (2.3) are IS-tercile fits carried across lists. The only clean evidence left is the forward log, which has zero entries (freeze 2026-12-03).

### Cited Findings
- Survivorship: Bitget only serves currently listed contracts — [download_bitget.py:11-13](D:/droidCli/lineCon/research/backtest/filters/download_bitget.py); the Bitget market benchmark also uses only listed coins — [reports/ideas เลือกเหรียญ Fade Watch.md:150](D:/droidCli/lineCon/reports/ideas%20เลือกเหรียญ%20Fade%20Watch.md). The Bitget report argues the bias makes results look worse than reality — [reports/Backtest Fade Watch บน Bitget.md:39](D:/droidCli/lineCon/reports/Backtest%20Fade%20Watch%20บน%20Bitget.md); Binance data includes delisted coins and the age effect shrank slightly there — [reports/ideas เลือกเหรียญ Fade Watch.md:103-106](D:/droidCli/lineCon/reports/ideas%20เลือกเหรียญ%20Fade%20Watch.md)
- HOLD spent: age result was visible in bitget_fade_results before the "holdout" check; "no unused holdout remains; treat all prior results as seen" — [reports/ideas เลือกเหรียญ Fade Watch.md:82, 90, 144, 151](D:/droidCli/lineCon/reports/ideas%20เลือกเหรียญ%20Fade%20Watch.md); combined score built from OOS-passed filters, so only the 6-month holdout was clean — [reports/Filter backtest เหรียญหมดแรง.md:127](D:/droidCli/lineCon/reports/Filter%20backtest%20เหรียญหมดแรง.md)
- Multiple testing: ≈700 hypothesis lines (track1 232 + track2 252 + Bitget 144 + MAX 64 + combine 10); BH applied within each run, not across; Bonferroni would need p < 7e-5 — [reports/ideas เลือกเหรียญ Fade Watch.md:135-138](D:/droidCli/lineCon/reports/ideas%20เลือกเหรียญ%20Fade%20Watch.md)
- Threshold provenance: Bitget exhausted IS tercile for Binance-spot share = 2.302 — [bitget_fade_results.txt:48](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt) — while the report says 2.3 is the 0.17 rule rescaled by 0.071 "not newly fit" — [reports/Backtest Fade Watch บน Bitget.md:33](D:/droidCli/lineCon/reports/Backtest%20Fade%20Watch%20บน%20Bitget.md); for stalled the IS tercile was 3.639 — [bitget_fade_results.txt:116](D:/droidCli/lineCon/research/backtest/filters/bitget_fade_results.txt); live uses 2.3 for both lists — [fade_monitor.py:77](D:/droidCli/lineCon/fade_monitor.py)
- Small IS: exhausted IS n=72 on Bitget (filtered n=20-21) — [reports/Backtest Fade Watch บน Bitget.md:40](D:/droidCli/lineCon/reports/Backtest%20Fade%20Watch%20บน%20Bitget.md)
- Overlap: one signal per symbol per 30 days — [stale_bt.py:51, 94](D:/droidCli/lineCon/research/backtest/stale_bt.py) — but no cross-symbol de-duplication; weekly-cluster bootstrap used for CIs — [common.py:108-170](D:/droidCli/lineCon/research/backtest/filters/common.py); some earlier t-stats were unclustered — [reports/ideas เลือกเหรียญ Fade Watch.md:90](D:/droidCli/lineCon/reports/ideas%20เลือกเหรียญ%20Fade%20Watch.md); HOLD has only 23 weekly clusters — [age_checks_results.txt:7, 13](D:/droidCli/lineCon/research/backtest/filters/age_checks_results.txt)
- Benchmark: median forward return of all liquid perps (7d avg >= $10M, scaled for Bitget), not volatility- or pump-matched — [common.py:93-104](D:/droidCli/lineCon/research/backtest/filters/common.py); [bitget_fade.py:77, 85](D:/droidCli/lineCon/research/backtest/filters/bitget_fade.py)
- Short-intraday simulation uses 1h perp bars, not the bot's 15m spot bars; whale baseline window differs live vs backtest — [reports/Filter backtest เหรียญหมดแรง.md:124-126](D:/droidCli/lineCon/reports/Filter%20backtest%20เหรียญหมดแรง.md)
- Look-ahead checks: feature truncation unit test passes 2/2 — [reports/ideas เลือกเหรียญ Fade Watch.md:147-149](D:/droidCli/lineCon/reports/ideas%20เลือกเหรียญ%20Fade%20Watch.md); [test_features.py](D:/droidCli/lineCon/research/backtest/filters/test_features.py)
- Forward test: freeze 1796256000000 (2026-12-03), entries [] — [forward_log.json](D:/droidCli/lineCon/research/forward/forward_log.json); logs only stalled signals with age flag and DXY regime; pass rule needs >= 60 signals per group — [forward_log.py:1-19, 129-155, 209-210](D:/droidCli/lineCon/research/forward/forward_log.py)
- Squeeze share is material in all groups: 25-35% make a new high before falling — [reports/Filter backtest เหรียญหมดแรง.md:27, 129](D:/droidCli/lineCon/reports/Filter%20backtest%20เหรียญหมดแรง.md)

### Inferences
- A median-based benchmark for high-volatility coins is lenient: high-vol assets have lower median returns than mean returns (skew/volatility drag), so "worse than the market median" > 50% can partly arise mechanically. The near-50% result for unfiltered stalled suggests the effect is small for that list, but a volatility-matched or pump-matched placebo baseline would make exhausted/⭐ figures more trustworthy.
- Survivorship direction is ambiguous: missing dead coins would likely have faded (understating hit rate), but excluding them also raises the market median (which tends to make "worse than market" easier). The report's claim that results are understated is not demonstrated.
- Any new filter now has no untouched historical holdout; the defensible routes are (a) forward logging with pre-registered thresholds (the forward_log pattern), or (b) re-testing on data excluded so far (e.g. Binance-only coins vs Bitget, or post-2026-12 data).
- The live Fade Watch scorecard cannot be compared to backtest numbers until the benchmark (chained daily median, signal-close entry) is aligned with common.fwd_daily/market_medians.

### Gaps
- The precise count of tests across all rounds (including age_checks, control, macro) beyond the ~700 estimate is not recorded.
- No placebo with volatility matching exists in the repo; the size of the median-benchmark bias is unmeasured.
