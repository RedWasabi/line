# Entry timing and confirmation for short/fade signals on pumped crypto altcoins (daily candidates + hourly triggers)

Scope note: about 17 searches and fetches. Several full texts were paywalled or returned 404 (Springer FMPM, JFQA pump-and-dump PDF, Cambridge JFQA trend-factor PDF), so some findings come only from abstracts or search snippets. Those are marked "(abstract/snippet only)". **Overall: I found no peer-reviewed study that directly compares "confirmed" short entries (break of prior low, lower high, failed retest) with next-open entries on pumped altcoins.** Most of the timing guidance below is inference from adjacent evidence.

## 1. Does waiting for confirmation (prior-low break, lower high, failed retest, volume dry-up, funding flip) beat entering at the next daily open?

### Takeaway
No direct quantitative study was found. The adjacent evidence points both ways. Crypto shows short-term reversal in the cross-section, and pumps revert on average, which argues against waiting. But there is also documented momentum after one-day abnormal returns and a positive "MAX momentum" effect, which argues for waiting until a pump has stopped going up. Confirmation should be treated as a hypothesis to test on the bot's own data, not as established evidence.

### Cited Findings
- Short-term reversal is the dominant characteristic in the cross-section of expected crypto returns (more than 1,200 coins, 2014-2020) — [Günther, Fieberg & Poddig, Vierteljahrshefte zur Wirtschaftsforschung 2020](https://elibrary.duncker-humblot.com/article/60791/download) (snippet only)
- A study of 200 coins (2015-2019) reports loser-minus-winner reversal spreads of 6.78% (daily rebalancing, t=37.70), 8.69% (weekly, t=9.60) and 15.72% (monthly, t=3.54). The journal and year were not verified, so cite with caution — [Financial Innovation / jfin-swufe tables](https://jfin-swufe.springeropen.com/articles/10.1186/s40854-021-00291-9/tables/11) (snippet only)
- Short-term reversal returns behave like payment for providing liquidity. They are concentrated in pairs with low de-trended trading volume (multi-exchange USD pairs, 2017-2022) — [Riksbank WP 413, Bianchi, Babiak & Dickerson 2022](https://www.riksbank.se/globalassets/media/rapporter/working-papers/2022/no.-413-trading-volume-and-liquidity-provision-in-cryptocurreny-markets.pdf) (snippet only)
- Reversal appears in the crypto cross-section across 1- to 4-week momentum lookbacks — [Peng & Shams, CAFR 2024](https://research.usq.edu.au/download/448ba51f55d384fe690327821d236d1e3d144b4eaaf32ac1a59aa49b54567ddd/979923/cafr-06-2024-0077en.pdf) (snippet only)
- This contrasts with Liu, Tsyvinski & Wu, where the market, size and momentum factors capture most of the cross-section of crypto returns (weekly momentum, not reversal) — [NBER WP 25882](https://www.nber.org/papers/w25882.pdf)
- "MAX momentum": coins with higher maximum daily returns tend to earn higher future returns. This is the opposite of the equity lottery (MAX) effect. The finding is robust to controls for size, momentum, short-term reversal, liquidity and volatility — [Lottery-like preferences and the MAX effect in crypto, Financial Innovation 2021](https://ideas.repec.org/a/spr/fininn/v7y2021i1d10.1186_s40854-021-00291-9.html); [Reading "MAX Momentum" paper](https://centaur.reading.ac.uk/99101/1/MAX%20Momentum.R1.pdf) (abstract only)
- In Caporale & Plastun's study of BTC, LTC, XRP and DASH, a counter-movement (fade) strategy after overreactions was **not profitable**. An inertia (momentum) strategy looked profitable but was not statistically different from random — [Caporale & Plastun, J. Economic Studies 2019](https://emerald.com/insight/content/doi/10.1108/JES-09-2018-0310) (abstract only)
- In a broader sample (50 coins, 2015-2020), larger initial abnormal returns go with larger inefficiencies (a "magnitude effect"), which could support trading strategies — [JES 2021 follow-up](https://emerald.com/insight/content/doi/10.1108/JES-09-2021-0488/full/pdf) (abstract only)
- There is a separate study testing for momentum after one-day abnormal returns. It frames reversal (overreaction) and momentum as the competing hypotheses. I could not access the full text — [Financial Markets and Portfolio Management](https://link.springer.com/doi/10.1007/s11408-020-00357-1)
- Coins hit by large idiosyncratic shocks show -14.5% excess abnormal returns in the event week, while their peers move +4.5% the other way — [Schwenkler & Zheng, "crypto peers"](https://cdar.berkeley.edu/sites/default/files/cryptopeers_latestversion.pdf) (snippet only)
- Pump-and-dump events: in 355 pump cases on Binance, prices revert to pre-pump levels shortly after the pump. A separate study finds an average 30% relative price drop one year after a pump event — summarized via [search results citing Review of Finance / Li-Shin-Wang](https://jfqa.org/wp-content/uploads/2025/01/24639_Cryptocurrency-Pump-and-Dump.pdf) (PDF returned 404, so these numbers are not verified against the full text)
- Weak/journalistic: an industry study of 389 tokens listed in 2024 found an average +87% pump at listing and that 89-98% of tokens later dump, with an average decline of about 52% (the figures conflict across write-ups) — [Cointelegraph](https://cointelegraph.com/news/crypto-exchange-listing-conundrum-continues-why-newly-listed-tokens-crash); [BitPinas](https://bitpinas.com/cryptocurrency/binance-token-listing-dump/)
- Funding rate as a crowding signal: funding is paid every 8h and approximately equals the average perp-spot spread over the preceding 8h — [He, Manela, Ross & von Wachter, "Fundamentals of Perpetual Futures"](https://arxiv.org/pdf/2212.06888). The link from funding to next-period return was found to be "loose" and mixed (practitioner test, weak) — [Brave New Coin](https://bravenewcoin.com/insights/testing-theory-is-perpetual-swap-funding-rate-predictive); funding is useful mainly as a sentiment gauge (blog, weak) — [Levolytics](https://levolytics.substack.com/p/crypto-funding-rates-study)

### Inferences
- Pumped altcoins carry two opposing forces: a cross-sectional reversal effect (which favors fading early) and MAX or post-abnormal-return momentum (which says a fresh pump can keep running, the squeeze risk). Confirmation filters are effectively a bet that waiting avoids the momentum leg at the cost of giving up part of the reversal. The net effect depends on the data and has to be measured.
- The bot's "stalled/exhausted" daily definition is itself a confirmation filter. Adding hourly confirmation stacks a second filter. Each one cuts sample size and raises multiple-testing risk (see section 5).
- Because reversal profits concentrate in low-volume pairs (Riksbank), "volume drying up" is consistent with the liquidity-provision story. That supports testing it as a confirmation condition, but this is an inference, not a tested result.
- Funding-rate flips are poorly supported as a timing trigger in the evidence found. They are better used as context (crowding or squeeze risk) than as an entry trigger.
- Concrete test design for the bot: for each daily candidate, compare (a) entry at the next 00:00 UTC open with (b) entry at the first hourly close below the prior daily low within N days (otherwise no trade), plus (c) entry on a lower-high/failed retest. Measure 30-day relative return versus the liquid median, squeeze share (>+30%), the fraction of candidates that never trigger, and the return of the skipped candidates. If skipped candidates do as well as the triggered ones, the filter adds nothing.

### Gaps
- No quantitative study was found on confirmation entries (breakdown below prior low, lower high, failed retest) for crypto shorts. Practitioner claims exist but none with clear methodology turned up.
- I could not access the full texts for post-pump decay timing (hours vs days). That timing determines how much edge confirmation costs.
- No study separates bull and bear results for fading pumped altcoins. Sadaqat & Butt (below) say stop-loss momentum works "in all market states," but this concerns momentum, not fades.

## 2. Intraday seasonality (hour of day, weekday, sessions, funding at 00/08/16 UTC)

### Takeaway
Hour-of-day and day-of-week effects in crypto are well documented for **volatility, volume and spreads**, and they are tied to US equity hours and funding timestamps. Evidence for **signed return** seasonality is weak and inconsistent. Hourly timing is therefore more useful for execution quality (avoiding funding-time spikes and thin weekend books) than as a source of directional edge.

### Cited Findings
- BTC and ETH on Binance, Coinbase Pro and Uniswap V2 show systematic volatility and volume patterns by day of week, hour of day and within the hour, and these patterns "have grown stronger over the years." The authors attribute them to algorithmic trading and futures funding times — [Hansen, Kim & Kimbrough, arXiv 2109.12142](https://arxiv.org/abs/2109.12142v1)
- The minute-of-hour volatility effect is strongest every fourth hour (00h to 20h, excluding 08h), which the authors link to perp funding times (Binance 00/08/16 UTC, BitMEX 04/12/20 UTC) — [arXiv 2109.12142 PDF](https://arxiv.org/pdf/2109.12142) (from search snippet)
- Across 26 exchanges and 812 symbols (about 9.1M hourly observations, Nov 2025-Jan 2026), funding-rate spreads show significant intraday patterns and peak about 2h after standard settlement times. This is a single, short-sample study — [MDPI IJFS 2026](https://www.mdpi.com/2227-7072/14/5/103)
- Bitcoin shows time-of-day, day-of-week and month-of-year effects in returns and volume — [Baur, Cahill, Godfrey & Liu, Finance Research Letters 2019](https://ideas.repec.org/a/eee/finlet/v31y2019icp78-92.html) (abstract only)
- No classical day-of-week return effect was found in Bitcoin, but risk is significantly lower over weekends — [UCD working paper](https://researchrepository.ucd.ie/server/api/core/bitstreams/3fe12e0f-f1c4-4226-937e-b7fc034dfcd9/content) (snippet only)
- NYSE trading sessions lead Bitcoin trading activity, and the effect weakens at weekends — [Jahanshahloo et al., FRL 2022](https://orca.cardiff.ac.uk/151082/1/1-s2.0-S1544612322003269-main.pdf) (snippet only)
- Bitcoin intraday time-series momentum: the first half-hour return (with the "session" defined by volume) positively predicts the last half-hour return, in and out of sample. The authors attribute this to liquidity provision rather than late-informed trading — [Bitcoin intraday time-series momentum, Reading/Birmingham](https://centaur.reading.ac.uk/100181)
- For context, the original equity finding (SPY 1993-2013) had a predictive R² of 1.6% — [Gao, Han, Li & Zhou](https://www3.nd.edu/~zda/intramom.pdf). A practitioner replication found weaker returns in later years — [QuantConnect](https://www.quantconnect.com/research/15348/intraday-etf-momentum/p1)

### Inferences
- Funding hours (00/08/16 UTC on Bitget/Binance-style venues) bring volatility and spread spikes. Short entries placed just before or at these timestamps get worse fills and are more likely to be wicked out by stops. Entering a few hours away from settlement is a cheap, low-risk execution tweak, though this is not tested for returns.
- The bot's daily candle closes at 00:00 UTC, which coincides with a funding timestamp and the Asia session open. Acting at the next daily open is mechanically the noisiest moment of the day. A fixed, deterministic delay (for example 01:00-03:00 UTC, or around the US open at 13:30-14:30 UTC) is a testable alternative that adds no parameter search across many hours.
- Weekend risk is lower and NYSE hours lead activity, so the follow-through of a breakdown may differ by session. If hourly triggers are used, results should be stratified by UTC session (Asia/EU/US) and weekday vs weekend to check robustness, not to pick the best hour (which would overfit).
- The intraday momentum evidence suggests that an hourly breakdown during the high-volume US session may continue more reliably than one in thin hours. This is untested for altcoins.

### Gaps
- No study was found on hour-of-day **return** direction for altcoin perps, or on returns around funding settlement specifically.
- No altcoin-specific (rather than BTC/ETH) intraday seasonality study was found.

## 3. Volatility filters (ATR, realized-vol regime) and BTC trend filters

### Takeaway
Volatility management is supported for reducing crypto momentum crashes, but it carries a known look-ahead and real-time-performance critique. In crypto, MAX rather than IVOL drives returns. I found **no rigorous study** of a BTC moving-average filter applied to altcoin shorts. The BTC trend-filter evidence that exists is BTC-only or practitioner-grade.

### Cited Findings
- Volatility management helps mitigate crypto momentum crashes. Those crashes are tied to extreme price moves rather than market reversals, unlike in equities. The paper also cites critiques that volatility scaling can embed look-ahead bias and that volatility management often hurt real-time performance across 103 equity portfolios — [Financial Markets and Portfolio Management 2025, crypto momentum tails](https://link.springer.com/article/10.1007/s11408-025-00474-9) (snippet only)
- When sorted on IVOL after controlling for MAX, the IVOL return and alpha spreads are insignificant. MAX is the operative variable, and it predicts **higher** future crypto returns — [Financial Innovation 2021](https://ideas.repec.org/a/spr/fininn/v7y2021i1d10.1186_s40854-021-00291-9.html)
- A 6-hour-candle trend strategy uses an ATR-adaptive trailing stop (tighter stops in low vol, wider in high vol). This is a 2026 arXiv working paper — [arXiv 2602.11708](https://arxiv.org/html/2602.11708v1)
- Grayscale (2023): BTC moving-average strategies (50-day; 20/100 crossover) cut returns but raised risk-adjusted returns in the last cycle, with best results at short MAs of about 10-30 days. This is BTC only and industry research — [Grayscale Research](https://research.grayscale.com/reports/the-trend-is-your-friend-managing-bitcoins-volatility-with-momentum-signals)
- Practitioner/journalistic: a 20- or 200-day EMA BTC backtest beat SMA versions — [Cointelegraph](https://cointelegraph.com/news/bitcoin-trading-momentum-strategies-with-different-moving-averages). Altcoin breadth (95-98% of alts below their 200DMA) historically marked capitulation (commentary, no backtest) — [CryptoQuant](https://cryptoquant.com/insights/quicktake/69a5b169312550148f4ed2e8-A-Rare-Altcoin-Signal-Is-Flashing-Again-95-of-Altcoins-Trade-Below-the-200DMA)
- There is a crypto cross-sectional trend factor (CTREND) — [Fieberg, Gliedtke, Poddig, Walker & Zaremba, JFQA](https://www.cambridge.org/core/services/aop-cambridge-core/content/view/S0022109024000747) (full text not readable; findings not extracted)
- Base-rate context (industry): of 187 tokens that beat BTC in 2020-21, 86.1% later fell at least 90% — [Blockworks Research](https://app.blockworksresearch.com/unlocked/one-in-twenty-four). 84% of new coins were underwater versus BTC after one year — [Fortune / Jump Crypto 2022](https://fortune.com/2022/04/29/bitcoin-alt-coins-underwater-zero-returns-jump-crypto-report/)

### Inferences
- The success metric is underperformance versus the liquid-market median, so it already removes most of BTC beta. A BTC trend filter will mainly change **squeeze frequency** (alt-season beta spikes) rather than relative hit rate. The repo's own `research/backtest/filters/macro_test.py` / `macro_results.txt` is the right place to test this, splitting by BTC above or below a 50/100/200-day MA. Report bull and bear results separately.
- The industry base rates (most alts decay against BTC over months) suggest a high unconditional hit rate for "underperforms the median over 30 days." Any filter must beat that base rate, not 50%.
- Given the MAX-momentum finding, extremely high recent daily maxima or realized vol may predict **continuation** (squeeze), not fade. A vol filter is more likely to help by excluding the hottest, highest-vol names or sizing them down than by selecting them.

### Gaps
- No academic test was found of BTC-trend-filtered altcoin shorting or pump fading.
- No ATR-regime study specific to short entries on pumped alts was found.

## 4. Stop-loss and squeeze control (stops, sizing) and effects on squeeze share and expectancy

### Takeaway
Academic evidence on crypto momentum (long-short) says stop-loss rules and volatility management improve Sharpe and reduce downside. No study tests stops on short-only fades of pumped coins, and the general claim that stops reduce volatility has been questioned. Under fat-tailed squeezes, sizing (vol-scaled, capped) is the more robust lever. This is an inference.

### Cited Findings
- Stop-loss rules on crypto momentum (147 coins, Jan 2015-Jun 2022) give "exceedingly higher returns, Sharpe ratio, and alphas" than benchmark momentum and outperform in all market states. Stop levels and numbers are not given in the abstract — [Sadaqat & Butt, J. Behavioral and Experimental Finance 2023](https://ideas.repec.org/a/eee/beexfi/v39y2023ics2214635023000473.html)
- A simple stop-loss rule markedly reduced downside risk and significantly improved Sharpe ratios for a volatility-selected crypto portfolio — [Finance Research Letters 2022](https://ideas.repec.org/a/eee/finlet/v46y2022ipbs1544612321004116.html) (snippet only)
- Volatility management mitigates crypto momentum crashes, with the look-ahead and real-time critiques noted above — [FMPM 2025](https://link.springer.com/article/10.1007/s11408-025-00474-9)
- In a simulation study, stop-loss performance showed no strong relation to autocorrelation, and the belief that stops reduce return volatility "has not been checked empirically" — referenced via [Vilnius journal article](https://www.journals.vu.lt/BATP/lt/article/download/44540/42590/138419) (snippet only)
- Weak (blog, no peer review): an "optimal stop-loss for crypto" analysis — [Medium QFX Research](https://medium.com/qfx-research/optimal-stop-loss-for-crypto-trading-6180343f10f5)

### Inferences
- For fades, a tight stop converts many eventual winners into losses, because pumped coins often wick or retest before decaying. A wide stop (for example the pump high plus a buffer, or a +25-30% hard stop that matches the bot's squeeze definition) with smaller size is more consistent with the success definition (avoid >+30% squeeze over 30 days).
- Path-dependent evaluation is needed. The current metric (30-day relative return, plus whether the coin ever squeezed >+30%) should be recomputed under each stop rule using hourly or daily highs. Report expectancy, squeeze share, and the share of stopped trades that later went on to "win."
- Inverse-vol sizing or a per-coin cap reduces the effect of a single squeeze on aggregate results more reliably than stop tuning, which is prone to overfitting.

### Gaps
- No crypto study of stop rules on short-only reversal or fade strategies was found.
- No published squeeze frequency for shorted pumped altcoins on perps (including funding costs and liquidations) was found.

## 5. Evaluating alert accuracy correctly (precision/recall, base rates, multiple testing, overlap, walk-forward)

### Takeaway
Use the base rate as the benchmark, correct for how many filters and thresholds were tried, deduplicate overlapping alerts, and validate walk-forward. Multiple-testing haircuts are nonlinear and can be large.

### Cited Findings
- The Deflated Sharpe Ratio corrects for selection bias under multiple testing and for non-normal returns, adjusting the significance threshold by the number of trials, skewness and kurtosis — [Bailey & López de Prado, SSRN 2460551](https://papers.ssrn.com/abstract=2460551); [Wikipedia summary](https://en.wikipedia.org/wiki/Deflated_Sharpe_ratio)
- Harvey & Liu convert Sharpe ratios to t-stats and adjust for the number of tests. The haircut is nonlinear, and a blanket 50% haircut is "a serious mistake" — [Harvey & Liu, "Backtesting"](https://people.duke.edu/~charvey/Research/Published_Papers/P120_Backtesting.PDF)
- The probability of selecting an overfit strategy rises rapidly with the number of trials (probability of backtest overfitting) — [Bailey et al., via CME education PDF](https://www.cmegroup.com/content/dam/cmegroup/education/files/backtesting.pdf)
- Implementation risk is separate from overfitting: strategies that pass multiple-testing corrections can still show different Sharpe ratios across backtest engines — [arXiv 2603.20319](https://arxiv.org/pdf/2603.20319)

### Inferences (methodology, not sourced to crypto-specific studies)
- **Base rate first:** compute the share of *all* liquid pumped coins (or all coins) that underperform the median over 30 days. Report each filter's precision as a lift over that rate, with confidence intervals. A 65% hit rate is meaningless if the base rate is 60%.
- **Precision vs coverage:** for hourly triggers, report precision (hit rate of triggered candidates), the trigger rate (share of daily candidates that ever trigger), and the hit rate of non-triggered candidates. A good trigger separates the two groups. If it only delays entry, it adds noise.
- **Overlap:** hourly reports and flash alerts on the same coin within the 30-day window are not independent. Count one event per coin per episode (for example the first alert, then a cooldown until the episode resets), or cluster standard errors by coin and by date. Thirty-day windows that overlap across days inflate the effective N heavily.
- **Multiple testing:** keep a log of every filter or threshold tried (the repo's `research/backtest/filters/*` experiments) and apply a DSR or Harvey-Liu-style haircut, or at least a Bonferroni/Holm correction across tested filters.
- **Walk-forward:** fix the rules on 2019-2022 and evaluate on 2023-2026 (or rolling expanding windows), with bull and bear regimes reported separately. Then run a forward paper log (`research/forward/`) as the final out-of-sample check.
- **Survivorship and data:** include delisted perps. Pumped alts are disproportionately delisted, which flatters fade results if they are missing, and squeezes may be under-recorded where data gaps exist.

### Gaps
- No crypto-specific paper on evaluating alert systems (precision/recall with overlapping event windows) was found. The guidance above is standard methodology rather than sourced crypto evidence.
