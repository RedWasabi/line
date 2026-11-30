# Entry-Timing Patterns for Shorting Crypto After Parabolic/FOMO Pumps: Practitioner Rules and the Evidence Behind Them

Scope: 2020-2026 crypto, aimed at a backtest on Binance USDT-M perpetuals with 1h/1d candles. Evidence grades used below:
**[ACADEMIC]** peer-reviewed or working paper with stated method; **[PRACTITIONER-DATA]** blog/backtest with numbers but no significance testing or out-of-sample; **[DESCRIBED]** rules described with no results; **[ANECDOTE]** single events or opinion.

Overall picture: the evidence that a simple "fade the pump" rule works is thin and contradictory. Academic work on daily overreactions is mixed: some finds reversal, some finds momentum continuing into the next day. Almost none of the popular discretionary entry triggers (lower-high/BOS, failed retest, VWAP loss, "first red day", Fibonacci targets) has a published crypto backtest that I could find.

---

## 1. Entry patterns: which have published backtests or statistics?

### Takeaway
Only a few triggers have any quantitative evidence: "short after an X% 1h pump plus an RSI-overbought filter", "short after a 1-day abnormal return", and high-funding shorts. The evidence is weak and conflicts across sources. Daily-frequency academic work often finds **momentum (continuation)**, not reversal, on and after abnormal-return days. The structural triggers practitioners talk about most (lower high, BOS, VWAP loss, first red day, wait N days) have no published statistics that I found.

### Cited Findings
- **Next-day momentum, not reversal (daily/hourly, BTC/ETH/LTC, 2015-2019) [ACADEMIC]:** On positive abnormal-return days, hourly returns stay elevated and price keeps moving in the direction of the abnormal move until the end of the day. Momentum also continues the next day, with exploitable profit, except for BTC after positive abnormal returns, which reverses (contrarian). — [Caporale & Plastun 2020, Financial Markets and Portfolio Management](https://ideas.repec.org/a/kap/fmktpm/v34y2020i3d10.1007_s11408-020-00357-1.html); [working-paper PDF](https://www.brunel.ac.uk/economics-finance-and-accounting/research/pdf/1917-Oct-GMC-Momentum-effect-in-the-Cryptocurrency-Market-after-One-day-Abnormal-Returns.pdf)
- **Overreactions exist but were not profitable after costs (BTC, LTC, XRP, DASH, 2013-2017) [ACADEMIC]:** The detected overreactions do not give rise to exploitable profit opportunities, possibly because of transaction costs. — [Caporale & Plastun 2018, CESifo WP 6861](https://cesifo.org/DocDL/cesifo1_wp6861.pdf)
- **Overreaction plus a magnitude effect (50 coins, 2015-2020, small caps included) [ACADEMIC]:** Abnormal moves are followed by returns that differ significantly from normal days (t-test and Mann-Whitney U, using both close-to-close and high-low returns). Larger initial abnormal returns go with larger subsequent inefficiencies, and a size effect appears when small caps are included. The authors claim an implementable strategy with positive excess returns, but the abstract gives no return figures, and I could not verify the reversal direction for positive shocks (paywalled). — [Kellner & Maltritz 2022, Journal of Economic Studies](https://ideas.repec.Org/a/eme/jespps/jes-09-2021-0488.html)
- **The literature is split:** Caporale & Plastun cite Qing et al. (2019), who found momentum in BTC/ETH, against Kosc et al. (2019), who found short-term contrarian effects dominating. — [Caporale & Plastun 2020 summary](https://bura.brunel.ac.uk/handle/2438/20686)
- **"Short every +5% 1h pump" backtest (OKX perps, close-based test on 49 coins × 180 days, 1h candles) [PRACTITIONER-DATA]:**
  - v1, fixed TP 5% / SL 2%: 306 trades, win rate 44.8%, PF 1.85 on close-based fills. Re-run with **intrabar high/low fills**, the win rate fell to 27.5% and **PF to 0.76**. In other words, close-only backtests flatter pump shorts badly, because the intrabar wick hits stops.
  - Filter tests (PF): volume ≥3× average 0.93 (192 trades); ≥2 consecutive green candles 0.94 (166); **RSI ≥75: 1.07 (114 trades, 36.0% WR)**; **RSI <65: 0.42 (115 trades, 17.4% WR)**.
  - Session: Europe/US (08-24 UTC) PF 1.99, WR 52.1%; Asia (00-08 UTC) PF 0.68.
  - Later versions claim PF ~2.0, but only after iterative curve-fitting (coin blacklist, RSI>90 excluded, session filter, partial TP and progressive trailing).
  - The first live day was 3 trades with a net loss (-$35). No fees, slippage or MAE are reported.
  - Source: [baksuls "Can't We Just Short Pumps?"](https://baksuls.pages.dev/blog/owl-pump-scanner-en)
- **Contrarian 24h-gainer short bot (Binance USDT perps) [DESCRIBED]:**
  - Screen: 24h gain >10%, top 20, every 15 min.
  - Skip if: funding < -0.20%; OI < $30M; price >5% below the weekly high or >5% below the intraday high (i.e., only short near the high); long upper wick at a new high scores extra.
  - Trailing TP: arms at 35% unrealized profit, closes after a 5% pullback from the peak. Martingale-style adds as price rises (50 → +150 → +300 USDT).
  - **No backtest or live results.** The author warns of sustained losses in one-sided bull markets.
  - Source: [FMZ/quant001 on DEV](https://dev.to/quant001/dont-panic-when-coins-pump-workflow-powered-shorting-to-catch-the-pullback-31g2)
- **Jump mean reversion on BTC [PRACTITIONER-DATA]:** The author's own write-up notes that shorting after upward jumps during a bull run loses money, as price continues higher. — [DEV, intraday volatility-jump mean reversion](https://dev.to/ayratmurtazin/intraday-volatility-jump-mean-reversion-strategy-for-btc-usd-in-python-d39)
- **Telegram pump-and-dumps (minute scale, 2018-2019 data) [ACADEMIC]:**
  - Li, Shin & Wang: reversal starts about 70 seconds after the pump begins, and most of the price effect is gone within an hour. — [Li, Shin & Wang (UCL discovery PDF)](https://discovery.ucl.ac.uk/10133232/1/SSRN-id3303365%20%281%29.pdf)
  - Another study describes the price peaking for about 2 minutes, then falling fast. Dips can be re-bought by a "second wave", but price often returns to or below the pre-pump level. — [arXiv 1811.10109](https://arxiv.org/pdf/1811.10109)
  - Xu & Livshits studied 220 Telegram pumps (Jul-Nov 2018). — [arXiv 1811.10109v1](https://arxiv.org/pdf/1811.10109v1)
- **Broad technical-rule evidence (daily BTC/LTC/ETH/XRP, ~15,000 rules) [ACADEMIC]:** All five rule classes (filters, MAs, S/R, channel breakouts, OBV) show significant predictability. Many survive multiple-testing correction, and breakeven costs exceed typical crypto costs. This covers majors and is mostly long/trend-following, not pump-fading. — [Hudson & Urquhart 2021, Annals of Operations Research](https://link.springer.com/article/10.1007/s10479-019-03357-1)

### Inferences
- Since momentum often persists on the abnormal day and into the next, entering the short at the first strong candle is the worst-supported variant. A confirmation-based trigger fits the evidence better: a lower high, a 1h close below a prior swing low, or N bars without a new high. But that is inference, not tested evidence.
- The RSI ≥75 versus RSI <65 split in the practitioner test suggests exhaustion or extension filters matter more than volume filters. With n≈115 per bucket and no out-of-sample test, treat this as a hypothesis to test.
- Telegram-style manipulation pumps revert within minutes to an hour, so hourly candles are too coarse to time them. On 1h/1d data the target universe is really slower multi-day FOMO or narrative pumps, whose dynamics differ.
- For the backtest: use intrabar high/low (or 1m data) to check stop and TP hits. The close-based PF of 1.85 collapsing to 0.76 is the clearest quantitative lesson found.

### Gaps
- I found **no published statistics** for these triggers on crypto pumps: lower-high/break of structure, failed retest of broken support, VWAP/anchored-VWAP loss, EMA crossovers (e.g., 1h EMA20 cross-down), "first red day", blow-off volume climax, upper-wick rejection candles, RSI bearish divergence, or "wait N days with no new high". Practitioner content describes them, but no source reported win rates, PFs or sample sizes for crypto shorts.
- I could not get Kellner & Maltritz's full text to confirm the direction (reversal vs. continuation) after positive shocks, or the cost treatment.

---

## 2. Stop placement, risk management, max adverse excursion, and stop hunting

### Takeaway
No systematic study of MAE for pump shorts was found. The best quantitative hint is indirect: tight percentage stops (2%) on +5% 1h pumps produce a much lower win rate once intrabar wicks are modelled. Documented 2025 squeezes (e.g., MYX) show pumped alts can double after shorts pile in, with tens of millions of dollars in short liquidations and funding against shorts reaching -2% per 4h.

### Cited Findings
- **Tight stops and intrabar wicks [PRACTITIONER-DATA]:** With SL 2% / TP 5% after a +5% 1h pump, win rate fell from 44.8% (close-based) to 27.5% (high/low-based), and PF from 1.85 to 0.76. Later versions replaced the fixed TP with a trailing stop: arm at +3%, trail 1.5%, then 0.5% above +6%. The author says a trailing stop is mandatory for pump shorts. — [baksuls](https://baksuls.pages.dev/blog/owl-pump-scanner-en)
- **Averaging up instead of stopping [DESCRIBED]:**
  - One public bot adds to the short at +50% and +70% adverse moves, with a 500 USDT cap.
  - The design implies adverse excursions of 50-70%+ are expected on pumped coins, and the author warns the scaling amplifies losses.
  - Source: [FMZ/quant001](https://dev.to/quant001/dont-panic-when-coins-pump-workflow-powered-shorting-to-catch-the-pullback-31g2)
- **MYX short squeeze 2025 [ANECDOTE, multi-source]:**
  - Price went from about $4 to $8 in a "targeted short squeeze". One report counted $64.23M of liquidations, 82.38% of them shorts. — [MEXC news](https://www.mexc.com/news/91613); [CryptoSlate: $48.7M short liquidations](https://cryptoslate.com/myx-rallies-200-wipes-48-7m-from-shorts-liquidating-more-than-btc-eth-as-volumes-surpass-xrp/)
  - Coinglass data cited by a Substack analysis: about $11M of $14.63M liquidated on Sep 8 were shorts. — [Wublock Substack](https://wublock.substack.com/p/the-myx-affair-a-deliberately-orchestrated)
  - Short funding on "crime coins" in the squeeze phase reportedly reached **-2% per 4h**. — [TechFlow](https://www.techflowpost.com/en-US/article/31262)
  - Claims of manipulation by float-controlling holders are allegations, not confirmed. — [Cointelegraph](https://cointelegraph.com/markets/what-is-myx-finance-why-is-it-up-1-400-percent)
- **Market-maker liquidation theory [ANECDOTE]:** A TradingView author speculates that memecoin market makers profit from liquidating shorts, explicitly calling it "just my theory", with no data. — [TradingView, BONK report](https://in.tradingview.com/chart/1000BONKUSDT.P/vMMBAmwu-Memecoins-are-great-for-Catching-Knives-Honest-Report)

### Inferences
- In the backtest, measure the MAE distribution directly: % adverse move from entry to the post-entry high before the TP or the time exit. Then set stops from that distribution, e.g., ATR multiples or above the pump's swing high, instead of fixed 2%.
- Sizing should assume tail adverse moves of 100%+ on low-float coins. Small fixed-fraction risk with isolated margin is more defensible than martingale adds.
- A stop above the blow-off swing high plus a buffer fits the "lower high" entry logic, because the stop then sits where the setup is invalidated.

### Gaps
- No published MAE statistics for crypto pump shorts were found.
- No crypto-specific study compared ATR stops with swing-high stops on pumped alts.
- "Stop hunting" evidence is anecdotal: liquidation totals and squeeze narratives, not controlled studies.

---

## 3. Exit/target rules: how much of the pump is retraced, and how fast

### Takeaway
There is little systematic data on retracement depth for organic FOMO pumps. Evidence exists for (a) Telegram pumps, which revert to near or below the pre-pump price within about an hour, (b) new listings, which tend to decline over weeks to months, and (c) token unlocks, where declines are front-loaded before the event. No study validates Fibonacci retracement targets in crypto.

### Cited Findings
- **Telegram pumps:** Most of the price effect disappears within one hour; the price often returns to or below its pre-pump level. — [Li, Shin & Wang](https://discovery.ucl.ac.uk/10133232/1/SSRN-id3303365%20%281%29.pdf); [arXiv 1811.10109](https://arxiv.org/pdf/1811.10109)
- **Fixed TP vs. trailing [PRACTITIONER-DATA]:** In the pump-short test, a fixed 5% TP underperformed trailing exits. — [baksuls](https://baksuls.pages.dev/blog/owl-pump-scanner-en)
- **Post-listing drift:**
  - **[PRACTITIONER-DATA]** FMZ analysis of 2023 Binance perp listings (4h candles): newly listed contracts tended to decline, and the longer they traded the deeper the decline. — [FMZ forum](https://www.fmz.com/bbs-topic/10292); [StockSharp mirror](https://stocksharp.com/posts/m/79763)
  - 20 Binance spot listings (2022-23) averaged -11.3% in the first 7 days. — [TechFlow](https://techflowpost.com/en-US/article/12078)
  - A study of 6 months of spot listings found >80% of tokens trading below their listing price. — [Forklog](https://forklog.com/en/study-reveals-binance-token-listings-as-investor-traps/)
  - Contrary, earlier era: Ren & Heinrich found the average 30-day maximum was 73% above the Binance listing-day price. — [Yahoo/Binance-effect coverage](https://malaysia.news.yahoo.com/binance-effect-means-41-price-173526978.html)
  - BitMEX Q1 2025: for listed tokens that rose, Binance's time to peak averaged 5.0 days (median 0.5 days). I could not open the full report (404). — [BitMEX blog listing (search snippet)](https://blog.bitmex.com/2025q1-derivatives-report)
  - **[ANECDOTE]** AI16Z -84% and VVV -67% since their Binance perp listings. — [The Block](https://www.theblock.co/amp/post/339220/ai16z-and-vvv-see-double-digit-price-drops-since-death-trap-perps-listings-analyst-says)
- **Funding-conditioned 24h forward returns (Binance perps, >100 coins, 180 days) [PRACTITIONER-DATA]:**
  - After 8h-normalized funding ≥ +0.10%: average 24h return -1.66% unweighted (-0.99% weighted). After ≥ +0.20%: only -0.30% (-0.13%).
  - So the price edge is small. Much of the short's return would come from funding received. Many coins had n=1-2.
  - Source: [4lex Substack](https://4lex.substack.com/p/are-significantly-positive-perp-funding)

### Inferences
- For hourly/daily backtests, test exit families side by side: (a) trailing stop, (b) time exit (24h, 3d, 7d), (c) target = X% retrace of the pump range (e.g., 50% and 100% back to the pre-pump base). Then report how quickly each target is reached. No external benchmark exists to compare against.
- Very high funding gives a weaker price edge than moderately high funding (-0.30% vs -1.66%). That fits the idea that extreme funding marks strong, still-trending demand.

### Gaps
- No source quantified the typical % of an organic (non-Telegram) altcoin pump retraced after N days.
- No evidence was found for Fibonacci (38.2/50/61.8%) targets in crypto.
- The full BitMEX perp-listing report was unavailable.

---

## 4. Filters to avoid squeezes

### Takeaway
The best-evidenced filter is the **token unlock calendar**: Keyrock's large sample shows that about 90% of unlocks are followed by price declines, with pressure starting about 30 days before. Session/time-of-day and RSI-extension filters have practitioner data. BTC regime, float/market cap, OI and funding filters are widely recommended, but evidence is weak or anecdotal. Bull regimes repeatedly show up as where pump shorts fail.

### Cited Findings
- **Token unlocks [PRACTITIONER-DATA, large sample]:**
  - 16,000+ unlocks, daily prices ±30 days: about 90% of unlocks produce price declines.
  - Pressure starts about 30 days before and accelerates in the final week. Prices stabilize about 14 days after.
  - Team unlocks are the most damaging (up to about -25% on average). Larger unlocks cause up to 2.4× sharper drops (secondary coverage).
  - Sources: [Keyrock report](https://keyrock.com/from-locked-to-liquidity-what-16000-token-unlocks-teach-us/); [CryptoSlate](https://cryptoslate.com/90-of-token-unlocks-drive-prices-down-declines-begin-a-month-ahead/); [BeInCrypto](https://beincrypto.com/keyrock-research-token-unlocks/)
- **Session filter [PRACTITIONER-DATA]:** Pumps during Asia hours (00-08 UTC) faded with PF 0.68, against 1.99 for 08-24 UTC. — [baksuls](https://baksuls.pages.dev/blog/owl-pump-scanner-en)
- **Liquidity/OI and funding filters [DESCRIBED]:** Require OI ≥ $30M and skip if funding < -0.20%, since crowded shorts mean squeeze risk. — [FMZ/quant001](https://dev.to/quant001/dont-panic-when-coins-pump-workflow-powered-shorting-to-catch-the-pullback-31g2)
- **Funding as a signal is mixed:**
  - Funding generally moves with price trend, and the funding-to-next-period-return link is mixed. — [Brave New Coin](https://bravenewcoin.com/insights/testing-theory-is-perpetual-swap-funding-rate-predictive)
  - A dollar-neutral long-low-funding / short-high-funding test had a walk-forward OOS Sharpe of 0.39, with probability of backtest overfitting 0.81. — [Alpha Research Paper 2](https://bryanvine.github.io/alpha-research/paper2.html)
  - BTC: the highest funding bucket was followed by continued upside 71.4% of the time (n=197). — [askrubyai blog](https://askrubyai.github.io/blog/posts/2026-02-14-funding-rate-contrarian)
- **Bull-regime risk [PRACTITIONER-DATA/DESCRIBED]:** Shorting upward jumps loses in bull runs ([DEV](https://dev.to/ayratmurtazin/intraday-volatility-jump-mean-reversion-strategy-for-btc-usd-in-python-d39)). The FMZ author also warns of one-sided bull-market losses ([FMZ/quant001](https://dev.to/quant001/dont-panic-when-coins-pump-workflow-powered-shorting-to-catch-the-pullback-31g2)). The pump-short test instead sized up when BTC was bullish, which is the opposite approach, without separate stats ([baksuls](https://baksuls.pages.dev/blog/owl-pump-scanner-en)).
- **Low float / manipulation-driven pumps:** MYX-type squeezes involve concentrated float and unlock dynamics. These are allegations only. — [Wublock Substack](https://wublock.substack.com/p/the-myx-affair-a-deliberately-orchestrated)
- **Listing age:** New perps tend to drift down ([FMZ](https://www.fmz.com/bbs-topic/10292)). For Binance listings that rose, the median time to peak was 0.5 days ([BitMEX snippet](https://blog.bitmex.com/2025q1-derivatives-report)).
- **Size effect:** Including small coins changes overreaction results. — [Kellner & Maltritz](https://ideas.repec.Org/a/eme/jespps/jes-09-2021-0488.html)

### Inferences
- Candidate backtest filters ranked by evidence: (1) an upcoming unlock within 30 days, which supports the short; (2) RSI/extension threshold; (3) session; (4) listing age; (5) BTC trend regime; (6) OI/float and funding sign. Filters 4-6 need to be validated in-sample and out-of-sample by the backtest itself.
- Negative funding during a pump (crowded shorts) is a squeeze-risk flag, both in the bot rules and in the MYX episode.

### Gaps
- No study separated news-driven from manipulation-driven pumps and compared their fade profitability.
- No quantitative study tested market-cap/float thresholds for squeeze risk on perps.
- No altcoin-specific study tested BTC-regime filters for pump shorts.

---

## 5. Cost realities: fees, slippage, funding

### Takeaway
On Binance USDT-M at the base tier, round-trip taker cost is about 0.10% before slippage. Funding usually **pays** shorts during pumps (positive funding), but it can flip hard against shorts in squeezes: -2% per 4h was reported. Binance can also switch the funding interval to 1h when the cap is hit. Academic work notes that costs can erase overreaction profits.

### Cited Findings
- **Fees:** Binance USDT-M futures regular tier is 0.02% maker / 0.05% taker, lower with VIP tier or BNB. — [Binance fee FAQ](https://www.binance.com/support/faq/360033544231); [Finder](https://www.finder.com/cryptocurrency/trading/binance-futures-fees)
- **Funding interval:**
  - Some USDT-M perps settle every 4h.
  - Since 2025, hitting the funding cap or floor can switch settlement to **every 1h**. The worked example is BTCUSDT with a ±0.3% cap; altcoin caps vary and are shown on Binance's real-time funding page.
  - Sources: [Binance 2025-05-02 announcement](https://www.binance.com/en/support/announcement/3243c81a35bd4f0c86a37315c3dc96cc); [Binance funding update](https://www.binance.com/en/support/announcement/98d6b24d3e5c4f84a8ed04087997d8d0)
- **Funding received in positive-funding regimes:** At +0.10% per 8h, shorts collect about 109% APY-equivalent. — [4lex Substack](https://4lex.substack.com/p/are-significantly-positive-perp-funding)
- **Squeeze-phase funding against shorts:** Up to -2% per 4h reported. — [TechFlow](https://www.techflowpost.com/en-US/article/31262)
- **Costs kill overreaction profits [ACADEMIC]:** Overreactions were not exploitable, possibly because of transaction costs. — [Caporale & Plastun 2018](https://cesifo.org/DocDL/cesifo1_wp6861.pdf)
- **Costs omitted in practitioner tests:** The pump-short test reports no fees, slippage or MAE. — [baksuls](https://baksuls.pages.dev/blog/owl-pump-scanner-en)

### Inferences
- Backtest cost model:
  - Fees of 0.05% per side (taker), plus slippage scaled to liquidity. For example, 0.05-0.3% per side on illiquid alts. That range is an assumption, not a sourced figure.
  - Settle funding at the actual historical rates and intervals, including the 1h switches.
- With PFs near 1.0-1.2 in the practitioner tests, an extra 0.2-0.4% round-trip cost could plausibly flip the result negative.

### Gaps
- No published measurement of realized slippage on Binance USDT-M altcoin perps during pump conditions was found.
- Altcoin-specific funding caps were not found in one consolidated source.
