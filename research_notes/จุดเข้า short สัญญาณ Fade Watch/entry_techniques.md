# Entry price zone and timing for shorting crypto perps after a stalled or fading pump

Scope note: this covers liquid altcoin USDT-margined perps (Bitget/Binance) on daily and hourly bars, for a bot that only sends alerts. In short: there is **almost no published, crypto-specific, out-of-sample evidence** that any named entry-zone method (Fibonacci, EMA, anchored VWAP, ATR band) beats entering at the next bar's open. The evidence that does exist covers related mechanisms: S/R bounce frequency in FX, round-number clustering in BTC, adverse selection of limit fills (including a Binance USDT-M perp experiment), the stop-loss value conditional on momentum, and crypto overreaction/continuation. Most method-specific claims are **folklore** and should be validated on the project's own Bitget OHLCV before they ship.

## Pullback / bounce entries (Fib 38.2/50/61.8, broken-support retest, EMA20/50, anchored VWAP from pump peak, ATR band)

### Takeaway
Published support and resistance levels do interrupt intraday trends more often than random levels, but only modestly (60.8% vs 56.2% in FX). Fibonacci ratios specifically have no backing: large stock backtests found 38/50/62% retracements no more common than other values. I found no rigorous test of EMA or anchored-VWAP "resistance" entries in crypto. Moving-average *ratios* carry some predictive information for crypto returns, but it weakens out of sample. Treat all pullback-entry formulas as hypotheses to backtest, not as proven edges.

### Cited Findings
- **S/R bounce evidence (the strongest available, FX only).** Osler tested S/R levels that six firms published daily (Jan 1996–Mar 1998) against 1-minute FX quotes. Rates bounced off published levels **60.8%** of the time vs **56.2%** for 10,000 sets of arbitrary levels, and published levels beat the random ones in all 16 firm-currency pairs. A "bounce" meant the trend was interrupted within a 15-minute window (30 minutes was tested as a robustness check). — [Osler 2000, FRBNY EPR "Support for Resistance"](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf)
- Predictive power of the levels lasted **at least five business days** after publication for most firms. — [Osler 2000](https://www.newyorkfed.org/research/epr/00v06n2/0007osle.html)
- The firms' own ratings of how "strong" each level was had no value. Differences were mostly negative and the significant ones were all negative. — [Osler 2000](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf)
- Osler did not test whether the bounces were large enough to trade profitably. She leaves that, and the claim that trends continue after a "decisive" break, to future research. — [Osler 2000](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf)
- More than 70% of published S/R levels ended in 0 and 96% ended in 0 or 5, vs 10% and 20% if levels were random. Practitioners anchor on round numbers. — [Osler 2000](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf)
- An algorithmic S/R detector on intraday series found levels that reverse trends at a statistically significant rate. A level that has bounced more times before is more likely to bounce again, and bounce probability **decays over time**. — [Chung & Bellotti 2021, arXiv:2101.07410](https://arxiv.org/abs/2101.07410v1)
- Counter-evidence from an unverified source: a TradingView-hosted paper reports a 28.4% average bounce rate at daily support levels over 14 years. Authorship and venue could not be verified. — [TradingView post](https://www.tradingview.com/chart/NQ1!/E9llteXp-Support-and-Resistance-in-Financial-Markets/)
- **Round numbers in BTC:** BTC prices cluster at whole numbers, and price and volume relate positively to that clustering. This is evidence of clustering, not a test of S/R. — [Urquhart 2017, Economics Letters 159:145-148](https://econpapers.repec.org/RePEc:eee:ecolet:v:159:y:2017:i:c:p:145-148)
- A Bitcoin study of psychological barriers found robust support-line effects but less clear resistance effects (2,191 observations). — [CEEOL article](https://www.ceeol.com/search/article-detail?id=1043301) (snippet-level; full text not checked)
- **Fibonacci:** Backtests over thousands of stocks found the 38%, 50% and 62% retracement levels no more likely to occur than any other retracement value. — [Wikipedia: Fibonacci retracement](https://Www.Wikipedia.org/wiki/Fibonacci_retracement) (secondary; the underlying study is not named there)
- A comparison of Fibonacci retracements across energy and crypto markets found they capture energy stock moves *better than* crypto moves. — [PMC8752186](https://pmc.ncbi.nlm.nih.gov/articles/PMC8752186)
- An HKUST student project on Vanguard ETFs found Fibonacci-retracement trading unprofitable and well below buy-and-hold. — [HKUST project PDF](https://cse.hkust.edu.hk/~rossiter/independent_studies_projects/fibonacci_trading/fibonacci_trading.pdf)
- The only BTC-specific Fibonacci backtest found was on a promotional vendor page: 2-year hourly, 41.4% win rate, net PnL negative. Treat it as anecdotal. — [Vemtrac page](https://vemtrac-trading.pages.dev/fibonacci-retracement-strategy-for-bitcoin-trading/)
- **Moving averages in crypto:** Ratios of price to its moving average forecast daily Bitcoin returns in and out of sample. — [Detzel et al. 2021, Financial Management 50(1)](https://econpapers.repec.org/RePEc:bla:finmgt:v:50:y:2021:i:1:p:107-137)
- A later test of about 15,000 rules found predictability in each cryptocurrency tested, but **none for Bitcoin out of sample**, while other cryptos kept some. — [Annals of Operations Research s10479-019-03357-1](https://link.springer.com/article/10.1007/s10479-019-03357-1)
- After controlling for data snooping, only a short-term log moving-average ratio (and a hashrate index) showed genuine in- and out-of-sample profitability. — [Glasgow eprint 302711](https://eprints.gla.ac.uk/302711/1/302711.pdf) (snippet-level)
- **Folklore baseline:** the "50% rule" and the 38.2/61.8% Fibonacci retracements are technical-analysis lore (Pring), cited in Osler as practitioner convention, not as evidence. — [Osler 2000](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf)

### Inferences
- **Computable zone recipes.** These are my constructions for the bot, not sourced rules. Let P = pump peak high, L = lowest low since the peak (the latest drop), and D = P − L.
  - Fib zone: [L + 0.382·D, L + 0.618·D]. The evidence says the specific ratios are arbitrary, so any "retracement band" is equally (un)justified. A 38–62% band is a reasonable *width* convention, not a magic level.
  - Broken-support retest: S = the level of the most recent swing low or consolidation floor that price closed below. Zone = [S − 0.25·ATR, S + 0.25·ATR]. This is the closest analogue to Osler's tested S/R levels. Per Chung & Bellotti, weight it by prior touches and decay it with age.
  - EMA/AVWAP zone: [min(EMA20, AVWAP_peak), max(EMA20, AVWAP_peak)], where AVWAP_peak = Σ(typical price·volume)/Σvolume from the peak bar onward. No evidence specific to the entry was found. The MA-ratio literature only supports using distance-from-MA as a *signal feature*.
  - ATR band: zone = [C + 0.25·ATR14, C + 1.0·ATR14] above the signal close C. It is purely mechanical. Its benefit depends entirely on how often price retraces k·ATR before continuing down, which can be measured directly from the project's OHLCV.
- Round numbers matter for clustering (BTC evidence; FX S/R levels). A practical tweak is to snap the top of the zone to *just below* a round number rather than above it, because take-profit buy orders and resistance sellers cluster *at* the round number.
- The S/R effect size is small (+4.6 percentage points in bounce frequency). A pullback entry is mainly a **price-improvement** tool, not a signal booster. Its value hinges on the fill-rate trade-off covered in the limit-vs-market section below.

### Gaps
- I found no peer-reviewed study that tests Fibonacci, EMA20/50 or anchored-VWAP entries for *shorts* in crypto perps, or that compares them with entering at the next open.
- I found no crypto test of "retest of broken support" as a short entry.
- I could not access the full text of Chung & Bellotti (assets, frequency, effect sizes) or of the Detzel et al. out-of-sample details.

## Confirmation entries (lower high, break of last swing low, close below level, failed retest)

### Takeaway
I found no direct evidence on fill rates or outcomes for confirmation-style short entries. The indirect evidence points both ways. Crypto overreactions are followed by bigger next-day moves in *both* directions, and inertia (continuation) is more common than reversal, which argues for waiting for confirmation before fading a pump. Osler's order-flow work explains why breaking a level can accelerate the move: stop-loss orders cluster just beyond it. The cost of confirmation is a worse entry price.

### Cited Findings
- After overreaction days in BTC, LTC, XRP and DASH, next-day moves in both directions were larger than after normal days. A **counter-movement (fade) strategy was not profitable**. An inertia strategy looked profitable but was not statistically different from random. — [Caporale & Plastun, "Price overreactions in the cryptocurrency market", J. Economic Studies](https://emerald.com/insight/content/doi/10.1108/JES-09-2018-0310); [CESifo WP 6861](https://cesifo.org/DocDL/cesifo1_wp6861.pdf)
- Across about 50 cryptocurrencies (2015–2020), there is a **magnitude effect**: larger initial abnormal returns go with larger subsequent inefficiencies. — [Kellner & Maltritz, J. Economic Studies JES-09-2021-0488](https://emerald.com/insight/content/doi/10.1108/JES-09-2021-0488/full/pdf)
- There is a momentum effect in crypto after one-day abnormal returns. — [Brunel WP 1917, "Momentum effect in the cryptocurrency market after one-day abnormal returns"](https://www.brunel.ac.uk/economics-finance-and-accounting/research/pdf/1917-Oct-GMC-Momentum-effect-in-the-Cryptocurrency-Market-after-One-day-Abnormal-Returns.pdf) (title only; magnitudes not extracted)
- Take-profit orders cluster at round numbers, which helps explain why trends reverse at S/R. Stop-loss orders cluster just *beyond* round numbers, which helps explain why trends speed up once a level is crossed. — [Osler 2003, Journal of Finance 58(5):1791-1819](https://ideas.repec.org/a/bla/jfinan/v58y2003i5p1791-1819.html); [FRBNY Staff Report 125](https://www.newyorkfed.org/medialibrary/media/research/staff_reports/sr125.pdf)
- Direction detail: executed stop-loss *sell* orders cluster just below round numbers, and stop-loss *buy* orders just above. — [Osler, "Stop-loss orders and price cascades" WP](https://icmaif.soc.uoc.gr/Year/8conf/docs/Osler-Price%20Cascades-03-03.doc)
- Earlier literature on whether trends persist once a signal is breached is mixed. Curcio et al. find it false on average for FX but possibly true in strong trends. Brock et al. find it true for the daily S&P 500, but profits may not cover costs. — cited in [Osler 2000](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf)
- Organized pump-and-dump targets fall about 30% in relative price on average one year after the pump. That is a long horizon and says nothing about intraday timing. — [arXiv:2309.06608](https://arxiv.org/pdf/2309.06608.pdf)

### Inferences
- **Computable confirmation triggers** (my constructions):
  - (a) Lower high: after peak P, a swing high H2 < P confirmed by k bars on each side (k = 2 on 1h). The trigger fires on the close below the swing low between P and H2.
  - (b) Close below level: the hourly or daily close is below the last swing low or the breakout base.
  - (c) Failed retest: price trades back into the broken-support zone, then closes back below it.
- Confirmation entries fill by construction (stop/market order), so they carry **no adverse-selection or missed-fill problem**. They pay in entry price: the gap between the trigger level and the pump peak becomes the stop distance.
- Given the inertia finding (fades unprofitable after crypto overreactions) and the magnitude effect, the bot should **wait for a structural break**, not short into a still-rising pump. This fits the "stalled or fading" framing.
- Osler's stop-cascade mechanism implies the swing-low break of a pumped alt (where longs' stops sit) can speed up the decline. That supports a "break-of-swing-low" trigger. Expect some false breaks, though: on daily data the cited studies found breakout continuation was not reliable.

### Gaps
- I found no study that measures win rate or expectancy for "lower high then break" short entries in crypto or elsewhere.
- I found no data on false-break frequency at swing lows in altcoin perps.

## Limit vs market orders: adverse selection and missed-trade cost

### Takeaway
There is strong and consistent evidence that limit orders fill disproportionately when price is moving against them, and that the unfilled ones are disproportionately the trades that would have won. For a short-entry limit placed *above* the market: fills cluster in cases where the pump resumes, and misses cluster in cases where price dumps immediately. That is exactly the wrong selection for a fade bot. Backtests that assume "fill if high ≥ limit" overstate results.

### Cited Findings
- Handa & Schwartz (JF 1996) name the two risks of limit orders: (1) adverse information triggers an undesirable execution (winner's curse), and (2) favorable moves leave the order unexecuted. Using 1988 Dow stocks, they find returns conditional on *non-execution* are worse for the limit trader. Limit orders suit traders willing to bear non-execution risk. — [Handa & Schwartz 1996, JF 51(5):1835-61](https://ideas.repec.org/a/bla/jfinan/v51y1996i5p1835-61.html)
- **Binance USDT-M BTC perp live experiment** (Feb 12–19, 2024): 232,897 minimum-size maker orders, 127,051 filled. Orders with negative subsequent 5-second returns were highly likely to fill, and orders with positive returns much less likely. Filled orders averaged about **−0.8 bp** markout (−0.3 bp after rebate). A repeat in August 2024 gave essentially identical results. — [Albers, Cucuringu, Howison, Shestopaloff, "The Market Maker's Dilemma", arXiv:2502.18625](https://arxiv.org/html/2502.18625v2)
- Same study: fill probability ranges from about 30% to over 90% depending on queue sizes. Back-of-queue fills were much worse than front-of-queue: −0.775 vs −0.058 bp, and −1.157 vs −0.296 bp. Naive top-of-book market making lost almost 60% in about 3.3 days. — [arXiv:2502.18625](https://arxiv.org/html/2502.18625v2)
- A live experiment on crypto exchanges (Bybit; Binance per some descriptions) found profitable taker orders get worse-than-expected fills and marketable limit orders often fail to fill immediately. Exchange coverage is reported inconsistently. — [Oxford Maths summary](https://www.maths.ox.ac.uk/node/72052); [ORA record](https://ora.ox.ac.uk/objects/uuid:cdab1de2-7576-42e2-abae-ab12371eba76/files/rs4655j600)
- Limit-order fills are followed by negative drift (a fill is bad news for the filled side). — [arXiv:2407.16527, "The Negative Drift of a Limit Order Fill"](https://arxiv.org/pdf/2407.16527)
- Fill-probability estimates from real orders carry selection bias, and ignoring adverse fills inflates backtests. — [arXiv:2409.12721, "Market Simulation under Adverse Selection"](https://arxiv.org/pdf/2409.12721)
- Naive cost comparisons between marketable limit orders and market orders are distorted by selection bias. — [Peterson & Sirri, JFQA 2002](https://faculty.babson.edu/wp-content/uploads/2024/01/limit-orders-JFQA-june-2002.pdf)
- **Backtest fill conventions:** Market orders are usually filled at the next bar's open. Limit orders fill if the bar trades through the limit. If the bar *opens* beyond the limit, it fills at the open (Wealth-Lab), though some engines fill at the limit and flatter results. Limit trades at zero slippage "may not occur in live trading". — [Wealth-Lab discussion](https://wealth-lab.com/Discussion/KnowHow-Limit-Order-Strategies-10871); [NinjaTrader forum](https://forum.ninjatrader.com/forum/ninjatrader-7/platform-technical-support/15173-execution-of-a-limit-order?p=219321)
- Live win rate and profit can come in below backtests because some limit trades never execute. — [Edgeful help article](https://intercom.help/edgeful/en/articles/12996756)

### Inferences
- The microstructure numbers are in basis points over seconds, but the *selection logic* scales up. A short limit placed k·ATR above the signal close fills only on paths that rally at least k·ATR first. Those paths are more likely to be "pump resumes" paths. The paths that dump straight away, the best trades, are the ones missed.
- **How the bot should evaluate any pullback zone:** compare three things on the same signals.
  - (i) Next-open market entry, expectancy E0.
  - (ii) The zone entry's expectancy *over filled trades only* (E_fill) and its fill rate f.
  - (iii) The blended expectancy f·E_fill + (1−f)·0, against E0. Only recommend a zone if (iii) ≥ (i). Also report E0 restricted to the *unfilled* subset to show what is lost.
- Conservative fill rule for hourly OHLCV: count a short limit at X as filled only if a later bar's high > X + one tick (strict inequality). Use the open if the bar opens above X. Add a fee of about 0.02% maker / 0.05–0.06% taker, the typical Binance/Bitget USDT-M base tiers; check the exchange fee pages. Fee figures are general knowledge, not from the sources above.
- Pumped alts have thin books, so slippage on market entries can be large. That is the main argument *for* a limit zone over a next-open market order.

### Gaps
- I found no empirical study at the daily or hourly horizon that measures how much the missed-trade opportunity cost of pullback limit entries offsets their price improvement in crypto. This must be measured on the project's own data.
- I found no published fill-rate statistics for Fib or ATR-band entries after crypto pumps.

## Scaling in across a zone, and stop placement relative to the entry zone

### Takeaway
I found no rigorous evidence on scaling into short entries. Scaling (for example 1/3 at the zone bottom, 1/3 mid, 1/3 at the top) is a hedge between the missed-fill and adverse-fill risks above. Its main side effect: the full position is reached only on paths that rally through the whole zone, which are the adverse paths. On stops, the evidence says stop-losses add value only when returns have momentum. Stops placed just beyond round numbers or obvious swing highs sit where stop orders cluster and may be run.

### Cited Findings
- Under a random walk, simple stop-loss rules always *reduce* expected return. With momentum (serial correlation), they can add value. Applied to US equities (1950–2004), certain rules added 50–100 bp per month during stop-out periods. — [Kaminski & Lo 2014, J. Financial Markets 18:234-254](https://dspace.mit.edu/bitstream/handle/1721.1/114876/Lo_When%20Do%20Stop-Loss.pdf)
- A stop-loss can beat buy-and-hold given enough serial correlation, but high trading costs can overturn the result. — [Lo & Remorov 2017 (via MIT DSpace)](https://dspace.mit.edu/handle/1721.1/114876)
- A 10% stop on individual positions in momentum portfolios cut the worst monthly loss from −49.79% to −11.36% (equal-weighted) and from −64.97% to −23.28% (value-weighted), 1926–2013. Sharpe rose from 0.165 to 0.369. Results are gross of costs, and reviewers warn of data snooping. — [Alpha Architect review](https://alphaarchitect.com/2016/08/taming-the-momentum-roller-coaster-fact-or-fiction/); [CXO Advisory](https://www.cxoadvisory.com/technical-trading/stop-losses-to-avoid-stock-momentum-crashes/)
- Stop-loss buy orders (shorts' stops) cluster just *above* round numbers, and crossing them propagates the move (price cascades). — [Osler, Stop-loss orders and price cascades](https://icmaif.soc.uoc.gr/Year/8conf/docs/Osler-Price%20Cascades-03-03.doc); [Osler 2003 JF](https://ideas.repec.org/a/bla/jfinan/v58y2003i5p1791-1819.html)
- A crypto trend-following ensemble (Zarattini, Pagani, Barbon 2025) uses a trailing stop at the *Donchian midpoint* of the lookback (higher of the prior stop and the mid of the max/min closes), not an ATR multiple. A secondary summary reports about 18% net CAGR over 2015–Mar 2025 with 0.10% costs. — [SFI RP 25-80 (IDEAS)](https://ideas.repec.org/p/chf/rpseri/rp2580.html); [Concretum page](https://concretumgroup.com/catching-crypto-trends-a-tactical-approach-for-bitcoin-and-altcoins/); [CXO summary](https://www.cxoadvisory.com/technical-trading/crypto-asset-trend-following-strategies/)
- An ATR-based adaptive trailing stop was used in a 6-hour-bar crypto momentum system over 150+ pairs (2022–2024, out of sample). — [arXiv:2602.11708](https://arxiv.org/html/2602.11708v1)

### Inferences
- **Stop options** (my constructions), for a short entered in zone [Z_lo, Z_hi]:
  - (a) Above the pump peak: SL = P + 0.1–0.5·ATR. This invalidates the "fade" thesis cleanly but is often far away.
  - (b) Above the lower high: SL = H2 + buffer. Tighter, and only available with confirmation entries.
  - (c) ATR multiple: SL = Z_hi + m·ATR14, with m around 1–2.
  Per Osler, avoid placing the stop *exactly* just above a round number or the visible peak, where shorts' stops cluster. Add a buffer beyond it, or accept that the level may be run.
- **Interaction with scaling:** if the stop is fixed (for example above P), the average entry rises as fills climb the zone. Risk per unit falls, but the full size is taken only on adverse paths. Size by risk to the *stop from the volume-weighted average entry*, not from the first fill.
- **Take-profit conventions:** I found no evidence-backed TP rule for crypto shorts. Common practice is R-multiples (1R/2R), the prior breakout base or pre-pump price, or a Donchian/MA trailing exit. The trend-following papers support *trailing* exits over fixed targets for capturing trends, but they are long/short trend systems, not pump fades.
- Kaminski–Lo applied here: a stop helps the short only if post-pump returns keep momentum (continued decline). The overreaction literature suggests inertia is common in crypto, which weakly supports stops plus trailing.

### Gaps
- I found no study of scaled entries vs single entries for crypto shorts.
- I found no evidence comparing stops "above swing high" vs "above pump peak" vs "ATR multiple" for altcoin fades.
- I found no peer-reviewed crypto-specific stop-loss study in the Kaminski–Lo framework.

## How long an entry order should stay valid before cancelling

### Takeaway
I found no direct evidence for crypto daily or hourly entry orders. The indirect evidence says S/R levels stay informative for days but decay. Fill probability and post-fill quality are inversely related, so a longer validity window raises the fill rate while worsening the selection.

### Cited Findings
- Predictive power of published S/R levels lasted at least 5 business days (FX). — [Osler 2000](https://www.newyorkfed.org/medialibrary/media/research/epr/00v06n2/0007osle.pdf)
- The probability that a level bounces price decreases over time. — [Chung & Bellotti 2021](https://arxiv.org/abs/2101.07410v1)
- Fill probability and post-fill return are negatively correlated, and imbalance-based cancellation rules only modestly reduced losses (−0.47 bp without cancellation vs −0.49 bp with, net). — [arXiv:2502.18625](https://arxiv.org/html/2502.18625v2)

### Inferences
- A practical bot rule (my construction): make the zone valid for N bars. For example N = 6–24 hourly bars, or 1–3 daily bars, matched to how fast the signal's edge decays. Measure that decay from the signal's forward-return curve: once most of the average post-signal decline has happened, an unfilled pullback order is mostly catching adverse paths.
- Cancel early on invalidation events: a close above the zone top or above P, or a new high above P. Cancel and *switch to market* if price breaks the confirmation level downward without touching the zone, so the trade is not missed. This addresses the missed-fill cost directly.
- Report fill rate as a function of N in the bot's backtest so the trade-off is visible.

### Gaps
- I found no published optimal time-in-force for swing-horizon limit entries in any market.
- The signal-specific edge-decay curve has to be measured on the project's own data.
