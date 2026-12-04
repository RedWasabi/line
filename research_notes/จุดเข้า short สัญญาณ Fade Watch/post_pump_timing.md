# Post-pump price path, entry timing and squeeze risk for shorting pumped altcoins

Scope note: this is about when and at what price a short works best after a crypto pump. The research covered about 17 tool calls (searches plus full-text reads of 3 primary papers). **Main finding: no published study measures dead-cat-bounce frequency or bounce size after altcoin pumps, and none compares entering on a bounce with entering right away.** Those numbers have to come from our own backtest. What does exist: (a) the pump-and-dump literature, mostly 2018-era spot Telegram/Discord pumps, which documents the collapse timing; (b) cross-sectional reversal and momentum studies, which give the horizons; (c) listing-pump studies; (d) mostly anecdotal or industry material on funding, OI and liquidations.

## Q1. After a pump peak, what share of coins bounce 10/20/30% before falling further, and how large is the bounce relative to the first drop?

### Takeaway
No peer-reviewed study or credible data-provider report gives the share of pumped coins that bounce 10/20/30%, or the bounce/drop ratio. The available evidence shows that post-peak giveback is large and fast, so the typical path is a near-full giveback rather than a big bounce. The "bounces retrace less than 38.2-50%" rules are trader folklore, not measured results.

### Cited Findings
- **Measured (Telegram/Discord pumps, Jan-Jun 2018, mostly Binance/Bittrex/Yobit, spot):** median change from the pre-pump price to the minimum price within 48 h after the pump was **-41% (Discord) and -38% (Telegram)**. **More than 60% of coins ended with a lower post-pump price than pre-pump price**, meaning the whole pump was given back and more. The authors note the market was falling overall in that period. — [Hamrick et al. 2021, Information Processing & Management 58:102506](https://par.nsf.gov/servlets/purl/10251729)
- **Measured:** the same pumps were small at the peak. The median max price increase was 3.5% (Discord) and 5.1% (Telegram). It was 2.4-2.6% for top-75 coins and 5.8-7.1% for coins ranked 500-1000. Mean max 7.4%/9.8%, max 222-342%. — [Hamrick et al. 2021](https://par.nsf.gov/servlets/purl/10251729) *(Caveat: these are much smaller than a +30% day. Do not assume they transfer directly.)*
- **Measured (JFQA, Li, Shin & Wang):** pumps produce "flash" bubbles that crash within minutes, and most value gains disappear within an hour. — [UNC Kenan Institute summary](https://kenaninstitute.unc.edu/wp-content/uploads/2020/12/KenanInsights-Cryptocurrency-12172020r.pdf); [JFQA paper](https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/cryptocurrency-pumpanddump-schemes/97149DCD519BAF838F269F98DC76D682)
- **Measured (Poloniex, Aug 2024-Feb 2025, 485 candidate events):** High and Low prices re-converged immediately after the pump and returned to pre-event levels. No bounce above pre-event levels is reported. The paper's profit model *assumes* pumpers sell at 50-80% of peak price, which is an assumption, not a measurement. — [Karbalaii 2025, arXiv 2504.15790](https://arxiv.org/html/2504.15790v1)
- **Measured (Bristol):** the typical organized pump peaks for about 2 minutes and then falls rapidly. The long-run effect is about **-30% relative price a year after the pump**. — [Clough & Edwards, arXiv 2309.06608](https://arxiv.org/pdf/2309.06608.pdf)
- **Opinion/folklore:** a dead-cat bounce is "a brief recovery that regains less than 50% of the initial drop," and shallow retracements under 38.2% are said to indicate one. Neither source cites data. — [Spark glossary](https://www.spark.money/glossary/dead-cat-bounce); [OKX Learn](https://www.okx.com/learn/crypto-dead-cat-bounce)
- **Anecdotal (BTC, not altcoins):** BTC bear markets have historically had several 20-45% rallies inside 75-85% declines, for example the 2017-18 drawdown of about 84%. — [Spark glossary](https://www.spark.money/glossary/dead-cat-bounce)

### Inferences
- For organized/manipulative pumps, the giveback is close to 100% or more within 48 h, which leaves little room for a big tradable bounce. Shorting late (hours after the peak) still captures the "hangover" leg, because the median coin ends 38-41% below its *pre-pump* price inside 48 h. This comes from 2018 data in a bear market, so it is probably overstated for 2024-26 perps.
- For organic multi-day run-ups (not Telegram pumps), the bounce size is unknown. Measure it ourselves: for each +30% day or 2-4-week run-up, compute max adverse excursion (MAE) after the first X% drop, and the bounce as a fraction of the drop.

### Gaps
- No source gives the share of coins that bounce 10/20/30% from the post-peak low, or the ratio of bounce to first drop, for USDT-perp altcoins 2018-2026.
- No source gives bounce statistics conditioned on pump type (organic news, listing, low-float, manipulation).

## Q2. How many hours or days after the peak does the fade begin, and how long does it last? Momentum vs reversal horizons.

### Takeaway
The timing depends on the type of pump. Organized pumps reverse within minutes to an hour. Listing pumps run for "up to several days" and then fade back to about zero return over roughly 30 days, with large losses by 6 months. In the cross-section, daily reversal is strong only in **low-volume** pairs. High abnormal-volume names show no reversal (value-weighted), so a +30% day on huge volume is *not* a clean next-day reversal candidate. Event studies on BTC/ETH/LTC after one-day abnormal returns mostly find **same-day/next-day momentum**, with some contrarian exceptions.

### Cited Findings
- **Measured (daily cross-section, many crypto pairs):** an equal-weighted short-term (1-day) reversal strategy earns 2.2%/day gross (Sharpe 0.37 daily). Value-weighted it earns 0.6%/day. Conditioned on **low de-trended volume** it earns 1.22-1.26%/day EW and 0.6-0.65%/day VW. Conditioned on **high de-trended volume** it earns 0.54%/day EW and **-0.18% to -0.19%/day VW (not significant)**, so the reversal disappears in high-abnormal-volume large names. Reversal is stronger in smaller, less liquid, more volatile assets. EW performance flattened after early 2021. — [Bianchi, Babiak & Dickerson 2022, Riksbank WP 413](https://www.riksbank.se/globalassets/media/rapporter/working-papers/2022/no.-413-trading-volume-and-liquidity-provision-in-cryptocurreny-markets.pdf)
- **Measured (hourly data, BTC/ETH/LTC):** there is a strong momentum effect on days with abnormal returns, meaning price keeps moving in the direction of the abnormal move during the day. The exceptions are contrarian effects for BTCUSD positive abnormal returns and ETHUSD negative ones. The authors note there is no consensus in the literature. — [Caporale & Plastun 2020, Financial Markets and Portfolio Management](https://link.springer.com/10.1007/s11408-020-00357-1); [CESifo WP](https://cesifo.org/en/publications/2019/working-paper/momentum-effects-cryptocurrency-market-after-one-day-abnormal)
- **Measured (BTC, LTC, XRP, DASH, 2013-2017):** next-day price changes after overreaction days are larger than normal in both directions. Overreactions are usually detectable before the day closes. — [Caporale & Plastun, Price overreactions in the cryptocurrency market](https://www.brunel.ac.uk/economics-finance-and-accounting/research/pdf/1801-Jan-GMC-Price-Overreactions-In-The-Cryptocurrency-Market.pdf) *(older, majors only, pre-perp era)*
- **Measured:** an earlier study (Kosc et al. 2019) found the short-term contrarian effect dominates momentum. — cited in [Caporale & Plastun 2020](https://link.springer.com/10.1007/s11408-020-00357-1)
- **Measured (BTC intraday):** the first half-hour return (in volume-defined trading time) positively predicts the last half-hour, which is intraday momentum, strongest in high-volume or high-volatility sessions. — [Shen, Urquhart & Wang 2022, Financial Review](https://centaur.reading.ac.uk/100181)
- **Measured (hourly Kraken 2016-2025):** BTC shows conditional reversal across 12-h sessions. ETH shows overnight drift plus daytime reversal. The model search makes this result less reliable. — [JRFM/MDPI](https://www.mdpi.com/1911-8074/19/9/692)
- **Measured (daily close-to-close):** the leading factor is prior-day momentum, and the subsequent open-to-close return is on average negatively correlated with it. — [Kakushadze & Yu, arXiv 1903.06033](https://www.arxiv.org/pdf/1903.06033)
- **Measured (monthly horizon):** coins with the largest extreme daily returns in the prior month *outperform*, which is MAX momentum and the opposite of the equity lottery effect. — [Reading, MAX Momentum](https://centaur.reading.ac.uk/99101/1/MAX%20Momentum.R1.pdf)
- **Listing pumps, measured:** 32 Binance listings in 2024 had median returns of +1.0% at 1 day (53.1% positive), +2.9% at 30 days (50% positive), and **-60% at 6 months (only 9.5% positive)**. — [Four Pillars](https://research.4pillars.io/en/research/binance-listing-flash-or-fade)
- **Listing pumps, measured (event study):** Binance listings show a small pre-listing rise, a pump for "up to several days post listing," and then a gradual sell-off back to about zero ROI over 30 days. — [RockawayX](https://rockawayx.com/insights/bullish-or-bearish-what-really-happens-when-tokens-list-on-a-cex)
- **Listing pumps, measured:** the average *maximum* price within 30 days of a Binance listing was 73% above first-day price, so the peak often comes days after listing rather than at the open. — [CoinDesk via Yahoo](https://malaysia.news.yahoo.com/binance-effect-means-41-price-173526978.html)
- **Listing pumps, measured:** BTC-adjusted, the listing move largely dissipates once trading starts on the new venue. — [The Tie](https://www.thetie.io/insights/what-does-an-exchange-listing-actually-deliver-in-2026)

### Inferences
- The horizon depends on the regime. Fading a +30% day at the next daily open is supported mainly for **low-volume, small, illiquid** names. On strong-volume pumps, the published evidence leans toward intraday or next-day continuation. This argues for waiting for confirmation, such as a lower high, volume decay, or failure to make new highs, rather than shorting into strength on day 0.
- Listing-style or narrative pumps seem to fade over weeks to months (30d about flat, 6m around -60% median), which fits a slower swing-short holding period rather than an intraday scalp.

### Gaps
- No study gives the median hours from peak to fade start for *organic* +30% altcoin days on USDT perps from 2020 to 2026.
- The Riksbank study is spot, ends around 2022, and uses daily data, so it says nothing about intraday entry timing.

## Q3. Short-squeeze dynamics: funding spikes, OI build-up, liquidation cascades. Which thresholds say "do not enter yet" or "enter on the squeeze"?

### Takeaway
No peer-reviewed thresholds exist. Academic work on cascades finds that **no metric warned consistently before all 7 BTC liquidation cascades**. Funding-level contrarian signals look weak in the few transparent tests: funding mean-reverts but price does not reliably follow. Rising OI with negative funding is the standard industry "squeeze fuel" read, but it has no tested timing record. Treat any funding or OI threshold as a hypothesis for our own backtest.

### Cited Findings
- **Measured (Binance BTCUSDT perp, 7 cascades):** no tested price, leverage or order-flow metric gave a warning before all seven cascades. Price showed the warning signature in 5 of 7, missing the Feb and Oct 2025 tariff-news events. — [arXiv 2607.27070](https://arxiv.org/pdf/2607.27070); [CryptoSlate write-up](https://cryptoslate.com/new-bitcoin-study-shows-the-strongest-recurring-liquidation-warning-signs-cannot-warn-of-an-individual-crash/)
- **Measured:** during cascades, Kyle-style price impact spiked in all 7 Binance episodes, with only a modest build before onset. On Hyperliquid, impact-spread rose 3.2-9.1x on average across 6 instruments. — [arXiv 2608.03616](https://arxiv.org/pdf/2608.03616)
- **Measured (Hyperliquid, 10 Oct 2025 cascade):** liquidity recovers in two regimes, and spread-only metrics understate how impaired depth remains afterward. — reported in search results for [Lim 2026 / related arXiv work](https://arxiv.org/pdf/2603.09164) *(the exact paper URL was not verified; treat as low confidence)*
- **Measured (perp pricing):** perp-vs-spot deviations (basis/funding) are much larger than in traditional FX, comove across coins, and have shrunk over time. — [He, Manela, Ross & von Wachter, arXiv 2212.06888](https://arxiv.org/html/2212.06888v5)
- **Informal backtest (blog, small n):** after extreme funding, the funding rate mean-reverts but price does not reliably reverse. For SOL, after extreme *negative* funding, price fell further 62% of the time, so negative funding was not a squeeze trigger there. The sample was 197 BTC observations plus 3 alts. — [askrubyai blog, Feb 2026](https://askrubyai.github.io/blog/posts/2026-02-14-funding-rate-contrarian) *(unverified, low quality)*
- **Informal (blog):** pooled cross-sectional rank-IC of trailing funding vs. forward 7-day return was -0.005 (t = -0.89, n = 1,240 days), which is not significant. — [bryanvine Alpha Research](https://bryanvine.github.io/alpha-research/paper2.html) *(unverified)*
- **Industry, aggregate:** Talos put altcoin OI/market cap at a record **5.6%** (Oct 2025), and 10 tokens held 62% of altcoin futures exposure. — [CryptoSlate](https://cryptoslate.com/ten-tokens-held-62-of-altcoin-futures-exposure-but-shared-collateral-can-put-other-positions-at-risk/). Altcoin OI ex-BTC/ETH fell from about $38B (Oct 2025 peak) to about $14B, and the most-shorted illiquid tokens were described as squeeze targets. — [Cryptorank](https://cryptorank.io/news/feed/d0e65-altcoins-are-splitting-with-extreme-short-and-long-positioning)
- **Opinion (exchange education):** high positive funding signals crowded longs that historically precede mean reversion, deeply negative funding has often preceded sharp rebounds, and both work better combined with OI and price action. No methodology is given. — [Kraken Learn](https://www.kraken.com/ca/learn/futures-trading-funding-rate-strategy)
- **Opinion (analyst):** rising OI alongside substantially negative funding means "shorts are the key aggressor," which is a squeeze setup. — [CoinDesk 2022 (Arcane Research)](https://hotfix.coindesk.com/markets/2022/04/27/bitcoins-derivative-data-suggests-potential-for-short-squeeze)
- **Counterexample:** negative funding can coincide with short-dominated liquidations because funding is a lagging average, so it is a poor intraday timing tool. — [CryptoSlate](https://cryptoslate.com/?p=471353)
- **Opinion:** cascades usually end in a sharp snapback once leverage clears. No data is given. — [Mudrex](https://mudrex.com/learn/what-is-liquidation-cascade-in-crypto-futures/)

### Inferences
- For a pumped alt, **negative or falling funding while price holds near the highs and OI rises** means shorts are crowding in, which fits the classic squeeze precondition. That argues for "do not enter yet." **Positive, elevated funding with OI rolling over after a lower high** means longs are crowded and starting to exit, which fits a better short entry. This is the industry consensus logic and has not been validated.
- Funding *level* alone looks weak as a price predictor. Funding *change* and OI *change* around the peak are the more promising, still untested, features for our own backtest.

### Gaps
- There are no published numeric thresholds (for example funding > X%/8h, OI/mcap > Y%, or 24h OI change > Z%) with measured squeeze probabilities for altcoin perps.
- Kaiko, Glassnode, Coinglass and Amberdata research pages with altcoin-specific squeeze statistics were not found in this pass.
- There is no evidence on spot-vs-perp volume share as a fade predictor. The common hypothesis is that perp-led pumps fade more than spot-led ones, but no source was found.

## Q4. Does entering on a bounce into resistance beat entering immediately, in published crypto studies or credible backtests?

### Takeaway
**No published study or credible reproducible backtest answers this.** The searches found only workflow descriptions with no performance numbers. Indirect evidence: organized pumps give back most gains within an hour, so waiting costs edge. Listing and organic pumps peak days later, so early shorts face drawdown. High-volume pumps show continuation, so immediate shorts on strength are not supported.

### Cited Findings
- **No results:** a bot screening Binance USDT perps for >10% 24h gainers (top 20) and shorting "overextended" ones describes a workflow only, with no performance figures. — [DEV Community](https://dev.to/quant001/dont-panic-when-coins-pump-workflow-powered-shorting-to-catch-the-pullback-31g2)
- **Overfitting warning (measured):** a grid search of 100 RSI configurations on 23,610 daily bars across 8 crypto assets gave 78 "profitable" results, mostly chance. — [CoinGecko backtesting guide](https://www.coingecko.com/learn/popular-crypto-trading-strategies-backtesting)
- **Indirect:** high-abnormal-volume pairs show no value-weighted next-day reversal (-0.18%/day, n.s.). — [Riksbank WP 413](https://www.riksbank.se/globalassets/media/rapporter/working-papers/2022/no.-413-trading-volume-and-liquidity-provision-in-cryptocurreny-markets.pdf)
- **Indirect:** the max price within 30 days of a listing averages 73% above day 1, so immediate shorts on a listing pump face large adverse excursions. — [CoinDesk via Yahoo](https://malaysia.news.yahoo.com/binance-effect-means-41-price-173526978.html)

### Inferences
- The evidence supports a **confirmation-based entry** (enter after the first lower high or a failed retest, as volume decays) over shorting into the impulse. It does not settle whether a 38.2%/50% retracement entry beats a breakdown entry. Test both in our own backtest. Measure MAE, hit rate and expectancy after fees and funding.

### Gaps
- No numbers anywhere compare "short at peak signal" with "short on bounce into resistance" for altcoin perps.

## Q5. Pump-and-dump literature (Telegram pumps, listing pumps): post-peak decline profiles

### Takeaway
The profiles are consistent: organized pumps peak within minutes, give back most of the gain within an hour, and reach a median low 38-41% *below pre-pump* within 48 h (2018). Effects persist, with about -30% relative price a year later. Listing pumps run for days, end roughly flat at 30 days, and the median is about -60% at 6 months (2024 cohort).

### Cited Findings
- **2018 Telegram/Discord pumps:** median 48-h low was -38%/-41% vs. pre-pump, and over 60% of coins ended below pre-pump. — [Hamrick et al. 2021](https://par.nsf.gov/servlets/purl/10251729)
- **Pumps (JFQA):** flash bubbles crash within minutes, and most gains vanish within an hour. — [Kenan Institute](https://kenaninstitute.unc.edu/wp-content/uploads/2020/12/KenanInsights-Cryptocurrency-12172020r.pdf)
- **Pumps:** about 2-minute peak, then a rapid fall, and about -30% relative price after 1 year. — [Clough & Edwards, arXiv 2309.06608](https://arxiv.org/pdf/2309.06608.pdf)
- **Poloniex 2024-25:** prices return to pre-event levels immediately after the pump. — [Karbalaii 2025](https://arxiv.org/html/2504.15790v1)
- **Secondary summary (not verified against the original):** after the peak, prices fall *slowly* back to the pre-scheme price. This conflicts with the "minutes" findings above and may reflect a different sample or definition. — [Alpha Architect](https://alphaarchitect.com/a-new-wolf-in-town-pump-and-dump-manipulation-in-cryptocurrency-markets/)
- **Binance listings 2024:** median +1.0% at 1d, +2.9% at 30d, -60% at 6m (9.5% positive). — [Four Pillars](https://research.4pillars.io/en/research/binance-listing-flash-or-fade)

### Inferences
- Manipulative pumps on low-cap spot pairs are mostly too fast for a perp short decided on daily data. The edge for a "fade watch" signal is likely the slower multi-day or multi-week leg of listing and narrative pumps, where the evidence shows heavy losses at 1-6 months.

### Gaps
- No pump-and-dump study uses USDT-margined perps. All the literature is spot, and mostly 2017-2019.
- No source gives profiles for organic +30% days or 2-4-week run-ups in liquid perps from 2022 to 2026. This is the most important gap, and only an in-house event study can fill it.
