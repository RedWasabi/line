# Perp microstructure signals for shorting altcoins after a FOMO pump (Binance USDT-M)

Research date: 2026-11-30. Scope: funding, open interest, long/short ratios, liquidations and squeezes, Binance mechanics, and data availability, 2021-2026. Many squeeze numbers come from crypto media and are approximate. They are flagged as such below.

## 1. Do extreme positive funding rates predict negative returns? Does deeply negative funding after a pump signal squeeze risk?

### Takeaway
At the macro level (BTC/ETH), the evidence supports a weak to moderate link: high carry predicts crashes (BIS). In a cross-section of Binance perps, trailing funding barely predicts 7-day returns. The sign is negative but not significant. So positive funding is best treated as a condition plus a source of carry income for the short, not as a timing trigger. Deeply negative funding on a small-cap alt after or during a pump is a well-documented squeeze precondition, especially once Binance switches the contract to 1h funding.

### Cited Findings
- BIS WP 1087 "Crypto carry" (Schmeling, Schrimpf, Todorov; Apr 2023, rev. Oct 2025):
  - Carry (futures minus spot) can reach "up to 60% p.a." and averages above 10% p.a.
  - It is driven by demand from trend-chasing smaller leveraged investors and by scarce arbitrage capital.
  - "A high crypto carry predicts future price crashes", and rising carry accompanies a higher price of crash insurance.
  - Cash-and-carry is risky because margins and liquidations spike in drawdowns.
  - The study uses BTC/ETH fixed-maturity futures, not alt perps. The summary page gives no horizons or coefficients. — [BIS WP 1087](https://www.bis.org/publ/work1087.pdf); [BIS page](https://www.bis.org/publications/working-paper-1087-crypto-carry)
- He, Manela, Ross & von Wachter, "Fundamentals of Perpetual Futures" (arXiv 2212.06888):
  - Perp deviations from no-arbitrage prices are much larger than deviations in FX markets.
  - Past returns positively predict the deviation (premium/funding), consistent with extrapolative demand for leverage. In other words, pumps mechanically produce high funding.
  - Deviations compress when arbitrage constraints loosen. — [arXiv 2212.06888](https://arxiv.org/pdf/2212.06888v5)
- Independent (non-peer-reviewed) study, 30 Binance USD-M perps, 112,853 funding events, Jan 2023 to May 2026:
  - Pooled rank IC between trailing 7-day funding and forward 7-day return is -0.005 (t = -0.89, n = 1,240 days). The sign is right ("crowded longs underperform") but the result is insignificant.
  - A cross-sectional factor (short the top funding tercile, long the bottom) has net Sharpe 0.71 in-sample and 0.39 walk-forward OOS. By year: -0.57 (2023), 0.45 (2024), 1.17 (2025).
  - Max drawdown is -35%, and the probability of backtest overfitting is 0.81.
  - Median annualized funding was +7.3% (2023), +13.4% (2024), +2.8% (2025) and +0.6% (2026).
  - The author concludes the edge comes from harvesting funding, not from forecasting price. — [Alpha Research Paper 2](https://bryanvine.github.io/alpha-research/paper2.html)
- CMU working paper on crypto carry reports in-sample annual Sharpe of about 7-10 for the carry trade (search snippet only; in-sample). — [CMU CarryTrade v1.0](https://www.andrew.cmu.edu/user/azj/files/CarryTrade.v1.0.pdf)
- A 2025 paper notes that crypto carry profitability "compressed sharply since 2024". — [arXiv 2510.14435](https://arxiv.org/pdf/2510.14435)
- LPT and BLZ squeezes, Aug 2023: both coins rose about 150%. LPT funding reached an annualized negative rate of more than 2,000% across Binance, OKX and Bybit. — [FXStreet](https://fxstreet.com/cryptocurrencies/news/short-squeezes-for-lpt-blz-send-the-altcoins-almost-150-north-with-funding-rates-hitting-2000-202308142359)
- A Cointelegraph feature (Feb 2026) notes that extended negative BTC funding has not consistently produced an immediate reversal. — [Cointelegraph](https://cointelegraph.com/features/multi-day-negative-bitcoin-funding-signals-overcrowded-short-trade-time-for-a-reversal)

### Inferences
- Do not use high positive funding alone as an entry trigger, because its IC is near zero over 7 days. It may still work as a filter, since it confirms a crowded long side and pays the short. Test it as a conditional filter on pump events, not as a standalone factor.
- Negative funding while price is still elevated after a pump is a red flag for shorts. At ±2% per hour (see section 4), carry alone can cost a short about 48% of notional per day. A sensible backtest rule is "skip or exit the short if funding ≤ about -0.1% per 8h or the contract has switched to 1h funding".
- Because pumps mechanically raise funding (past returns predict premium), funding is partly redundant with the pump size feature. Check for collinearity.

### Gaps
- I found no peer-reviewed study that gives decile thresholds, e.g. "funding > X% per 8h leads to Y% forward return over Z hours", for alt perps.
- I could not access exact horizons or coefficients in BIS WP 1087 beyond the abstract-level claims.
- Kaiko, Glassnode, Velo and Laevitas did not surface systematic altcoin funding-to-return studies in my searches.

## 2. Open interest changes (OI up into a pump vs OI falling) and reversal probability

### Takeaway
No systematic quantitative study was found. The "OI up + price up + funding up = crowded longs" setup appears only in descriptive analyst commentary. That commentary consistently notes that large OI increases in alts are often followed by abrupt deleveraging, while rising OI combined with negative funding signals squeeze risk.

### Cited Findings
- A CryptoSlate report on combined ETH/SOL/XRP/DOGE futures OI says elevated funding plus rising OI signals a crowded trade "that can unwind quickly if prices stall or reverse". It puts altcoin leverage at about $44B. — [CryptoSlate](https://cryptoslate.com/altcoin-leverage-balloons-to-44-billion-setting-up-whipsaw-volatility/?rand=6792)
- A KuCoin flash note says several large altcoin OI increases were followed by abrupt declines, which it reads as deleveraging after crowded positioning. — [KuCoin](https://www.kucoin.com/news/flash/altcoin-open-interest-rises-amid-bitcoin-consolidation)
- A CryptoQuant quicktake (Apr 2026) reads rising OI together with negative funding as a building squeeze risk (ETH/BTC context). — [CryptoQuant](https://cryptoquant.com/quicktake/69f45bf703016460a558c331-Short-Squeeze-builds-on-Ethereum-as-Funding-mirrors-FTX-Era-Extremes)
- ALPACA (Apr 2025): OI on the perpetual reportedly exceeded the token's market cap several times over before and during the squeeze. — [CryptoManiaks](https://cryptomaniaks.com/guides/what-is-alpaca-finance)
- MYX (2025): OI climbed to about $25M while price slid 18%, and commentators flagged it as squeeze-prone. — [AMBCrypto](https://ambcrypto.com/myx-slides-18-while-oi-climbs-to-25m-is-a-squeeze-brewing/)

### Inferences
- Candidate backtest features:
  - OI change over the pump window (e.g. 4h/24h % change)
  - OI / market cap, or OI / spot 24h volume
  - The sign of funding conditional on OI direction
- Hypothesis to test: the short is favourable when price and OI rise together with positive funding (crowded longs, fuel for a long liquidation cascade). The short is dangerous when OI rises while funding turns negative (shorts piling in, so squeeze fuel). OI falling after the peak while price holds suggests longs are de-risking, which is neutral to slightly favourable.
- OI/market-cap > 1 looks like a red-flag marker for manipulable low-float names (ALPACA case).

### Gaps
- No quantitative reversal-probability numbers by OI regime were found for alts. The backtest itself must establish them.

## 3. Short-squeeze dynamics in low-float / low-cap alt perps (2023-2026 episodes)

### Takeaway
Squeezes in low-float or delisting-bound Binance alt perps are violent. Moves are commonly +150% to +600% and sometimes above +2,000%. They last days, liquidate tens of millions of USD in shorts, and coincide with funding pinned at the floor (-2%), often on an hourly interval. Delisting announcements have become a recurring trigger rather than a short signal.

### Cited Findings
- **LPT/BLZ (Aug 2023):**
  - Both coins gained about 150%.
  - LPT funding was annualized below -2,000%. — [FXStreet](https://fxstreet.com/cryptocurrencies/news/short-squeezes-for-lpt-blz-send-the-altcoins-almost-150-north-with-funding-rates-hitting-2000-202308142359)
  - Binance changed LPTUSDT's settlement frequency on 2023-08-13. — [Binance announcement](https://www.binance.com/en/support/announcement/detail/ed3c7b7e35b546aeab635cb4a5b3ee80)
- **ALPACA (Apr-May 2025):**
  - Binance announced the delisting on 2025-04-24, with the perp to close around May 1.
  - Instead of falling, the token rallied: reported gains range from about 600% to over 2,000% depending on source and window.
  - Funding moved to hourly with a ±2% cap (sources disagree on 25 vs 26 April, and one says 2h). The cap was reportedly raised to ±4% on 2025-04-29.
  - One estimate says -2% hourly funding costs a 1x short about 48% of principal per day. These figures are from crypto media and are conflicting. — [coin360](https://coin360.com/news/alpaca-binance-delisting-price-manipulation); [Blockbeats via iTiger](https://www-web.itiger.com/news/2532497320); [TechFlow](https://www.techflowpost.com/en-US/article/25364); [CoinGabbar](https://www.coingabbar.com/en/price-prediction/alpaca-finance-coin-news-binance-delisting-sparks-pump-and-dump); [CryptoRank](https://cryptorank.io/news/feed/d44c8-alpaca-finance-alpaca-skyrockets-by-over-2000-in-a-week-whats-going-on)
  - Binance's May 2025 notice kept ALPACAUSDT and VOXELUSDT on 1h funding and FLMUSDT on 2h. — [Binance 2025-05-02](https://www.binance.com/en/support/announcement/3243c81a35bd4f0c86a37315c3dc96cc)
- **MYX (2025):**
  - Aug 4 episode: about $9.9M-$10.1M in shorts liquidated, with funding near -2%. — [Gate post](https://www.gate.com/post/status/12912484) (exchange blog; caution)
  - Sept episode: price went from $4 to $8 and more than $40M was liquidated. CryptoSlate reports +200% and $48.7M of shorts wiped. — [CryptoSlate](https://cryptoslate.com/myx-rallies-200-wipes-48-7m-from-shorts-liquidating-more-than-btc-eth-as-volumes-surpass-xrp/); [MEXC/CoinDesk syndication](https://www.mexc.com/news/692833)
  - A Binance switch to hourly funding "further exacerbated" the plight of shorts.
  - CoinGlass later showed funding at -1.0858%. — [crypto.news](https://crypto.news/myx-finance-price-surges-again-as-funding-rate-points-to-a-crash/)
- **Oct 10-11, 2025 cascade (contrast case):**
  - About $19.1-19.5B was liquidated in 24h across about 1.6M traders, according to Coinglass.
  - $16.7B of that was longs, and more than 90% of liquidations hit longs on most venues. Binance accounted for about $2.4B and Hyperliquid for more than $10B.
  - Alt wicks were extreme: SOL fell more than 40% intraday, TON briefly dropped about 80%, and WLD about 70%.
  - Binance reportedly used about $188M to cover bad debt. Hyperliquid's ADL force-closed profitable shorts. — [Yahoo Finance](https://finance.yahoo.com/news/heres-investors-know-weekends-massive-170219939.html); [CoinGecko](https://www.coingecko.com/learn/october-10-crypto-crash-explained); [CryptoSlate](https://cryptoslate.com/weekend-crypto-black-friday-liquidation-cascade-what-actually-happened/); [insights4vc](https://insights4vc.substack.com/p/inside-the-19b-flash-crash)

### Inferences
- Delisting announcements on Binance and low-float tokens with OI larger than market cap should be hard exclusions for a post-pump short strategy, or should use tiny size. The negative-funding drain plus the squeeze makes the payoff asymmetric against the short.
- Squeezes cluster when funding sits at the floor and the interval has shortened to 1h. Both are observable in real time via `/fapi/v1/fundingInfo` and the fundingRate history (fundingTime spacing).
- Even a correct short can be ADL-closed in a market-wide crash. This mostly happened on Hyperliquid, and Binance used its insurance fund instead. That caps upside on winning shorts during cascades.

### Gaps
- I found no systematic count of how often post-pump shorts get liquidated, and no distribution of squeeze durations across a population of tokens. Only anecdotal episodes are available.
- Other 2024-2026 low-float squeezes were not individually verified.

## 4. Binance-specific mechanics affecting short-side risk

### Takeaway
Binance funding for alts defaults to a ±2% cap per interval. The cap is ±3% for contracts with max leverage of 25x or below (since Oct 2023), and Binance can widen it in extremes. A settlement at the cap automatically switches the contract to 1h funding (since May 2025). Under a January 2026 rule it can revert to 4h after 16 calm cycles. These rules make the worst-case funding drag on a short very large, up to tens of percent per day.

### Cited Findings
- **Formula:** Funding = Avg Premium Index + clamp(Interest - Premium, ±0.05%), scaled by (8/N) where N is the interval in hours.
  - Interest is 0.01% per 8h (0.03%/day), so funding equals 0.01% whenever the premium index is between about -0.04% and +0.06%.
  - The premium index is sampled every 5s and time-weighted.
  - Funding is paid only by positions held at the settlement timestamp (±15s).
  - Default schedule: 00:00/08:00/16:00 UTC. — [Binance FAQ](https://www.binance.com/en/support/faq/360033525031)
- **Caps:**
  - Major pairs: ±0.75 × the maintenance margin ratio at max leverage. Example: ADAUSDT at 75x has MMR 0.65%, so the cap is ±0.4875%. BTCUSDT's cap is ±0.3%.
  - All other USDⓈ-M perps: ±2%.
  - In extremes Binance can adjust caps up to ±100% (-1/+1). — [Binance FAQ](https://www.binance.com/en/support/faq/360033525031); [Binance 2025-05-02](https://www.binance.com/en/support/announcement/3243c81a35bd4f0c86a37315c3dc96cc)
- **±3% cap:** applies from 2023-10-09 08:30 UTC to all USDⓈ-M perps with max leverage of 25x or below. It applies automatically if a contract's leverage is lowered to 25x or below.
- **4h funding:** from 2023-10-12 08:00 UTC these contracts moved from 8h to 4h: IMX, LPT, API3, HIFI, NMR, TRB, BLZ, DODO, STMX, CYBER, YGG, UNFI, FLM, PERP and AMB. — [Binance announcement](https://www.binance.com/en/support/announcement/98d6b24d3e5c4f84a8ed04087997d8d0)
- **Auto 1h switch (from 2025-05-02 08:00 UTC):**
  - If a settlement prints at the cap or floor, the next settlement becomes hourly. The change is visible within about 15 min.
  - An intraday touch does not trigger it; only the settled print counts.
  - These switches are not announced individually.
  - The notice originally said contracts would not revert. — [Binance 2025-05-02](https://www.binance.com/en/support/announcement/3243c81a35bd4f0c86a37315c3dc96cc)
  - The FAQ now says reversion to 4h happens after 16 consecutive cycles with |rate| ≤ 0.025% (from January 2026). — [Binance FAQ](https://www.binance.com/en/support/faq/360033525031)
  - Binance resumed a shorter or longer cycle for 5 contracts on 2025-07-22. — [Invezz](https://invezz.com/news/2025/07/22/binance-resumes-4-hour-funding-rate-settlement-for-five-usdt-contracts/)
- **Formula and mark-price update:** a Binance notice dated 2025-09-18 changed the funding formula and mark-price calculation. Details were not extracted. — [Binance 2025-09-18](https://www.binance.com/en-AE/support/announcement/detail/c00588a7e8504b3eb28d02a2da00530b)
- **Perp delisting:**
  - Binance blocks new positions (e.g. PORT3USDT from 2025-11-23 06:00 UTC), then force-closes and auto-settles (06:30 UTC).
  - It often first cuts leverage and margin tiers (e.g. SLERFUSDT, Oct 2025). Under the Oct 2023 rule, cutting leverage to 25x or below also lifts the funding cap to ±3%.
  - Other 2025 batches: Dec 5 (SXP, MILK, OBOL, TOKEN) and Dec 10 (SKATE, REI, FIS, VOXEL). — [PORT3 notice](https://www.binance.com/en-AE/support/announcement/detail/aa3cc74779bf456e8b100304905b9cc2); [SLERF notice](https://www.binance.com/en/support/announcement/detail/c045753243994cfcba6a22563389e910); [Dec 2025 notice](https://www.binance.com/en/support/announcement/746056ce732d43dda12c1e5ae1b7a059)
- **Notice periods:** at least 2 weeks for multi-contract changes, but shorter notice is possible in extreme volatility. — [Binance announcement](https://www.binance.com/en/support/announcement/98d6b24d3e5c4f84a8ed04087997d8d0)
- **Insurance fund/ADL:** in the Oct 2025 crash, Binance reportedly covered about $188M of bad debt. ADL descriptions mostly concern Hyperliquid. — [CoinGecko](https://www.coingecko.com/learn/october-10-crypto-crash-explained)

### Inferences
- **Worst-case funding drag on a short:**
  - Default ±2% cap at 8h: -6% per day.
  - ±2% at 1h: -48% per day.
  - ±3% at 1h (leverage-cut or delisting names): -72% per day.
  - The backtest must model the actual interval from the fundingTime spacing in history, not assume 8h.
- Funding is paid only at the settlement timestamp, so entries and exits just around settlement change the cost. The backtest should accrue funding only if the position is open at fundingTime.
- Leverage-tier cuts are an early warning (cap rises to ±3%) and coincide with delisting risk.

### Gaps
- I did not fetch the exact Jan-2026 reversion rule announcement or the Sept-2025 formula change text.
- Binance insurance-fund rules and ADL ranking for USDⓈ-M were not verified from primary docs.

## 5. Historical data availability from the Binance public API, and limits for backtesting

### Takeaway
Full funding-rate history is available. OI, the long/short ratios and the taker buy/sell ratio are only available for the last 30 days via REST. Longer history requires data.binance.vision daily "metrics" files or third-party providers (Coinglass, Amberdata, CoinMetrics). Intraday OI from the archive is limited.

### Cited Findings
- **30-day limit:** `GET /futures/data/openInterestHist` (Open Interest Statistics), the long/short ratio, top trader ratios (accounts/positions) and taker buy/sell volume (`takerlongshortRatio`) all state "only the data of the latest 30 days is available".
  - openInterestHist: default limit 30, max 500. — [OI Statistics](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Open-Interest-Statistics); [Taker Buy/Sell](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Taker-BuySell-Volume); [Long/Short Ratio](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Long-Short-Ratio); [Top Trader L/S (Positions)](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Top-Trader-Long-Short-Ratio)
- **Top-trader definitions:** "top traders" means the accounts with the highest margin balance. The position ratio is long% / short%. Account (count) ratios differ from position ratios. — [Top Trader L/S](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Top-Trader-Long-Short-Ratio)
- **Archive metrics files:** data.binance.vision `data/futures/um/daily/metrics/<SYMBOL>/` provides these columns:
  - create_time, symbol
  - sum_open_interest, sum_open_interest_value
  - count_toptrader_long_short_ratio, sum_toptrader_long_short_ratio
  - count_long_short_ratio
  - sum_taker_long_short_vol_ratio
  - The files are daily. A 2026 comment says only daily OI snapshots exist publicly, and `/fapi/v1/openInterest` gives only the latest value, so intraday OI must be self-collected by polling. — [binance-public-data #211](https://github.com/binance/binance-public-data/issues/211)
- **Funding cap and interval per symbol:** `GET /fapi/v1/fundingInfo`. — [Binance 2025-05-02](https://www.binance.com/en/support/announcement/3243c81a35bd4f0c86a37315c3dc96cc)
- **Third-party history:** available from Coinglass (top trader L/S history, taker buy/sell history) and Amberdata (futures L/S ratio). — [Coinglass docs](https://docs.coinglass.com/reference/top-longshort-account-ratio); [Amberdata](https://docs.amberdata.io/http/market/futures-long-short-ratio)

### Inferences
- A backtest beyond 30 days can reliably use:
  - Klines (price and taker-buy volume from the klines field)
  - fundingRate history (including inferring interval changes from timestamps)
  - Daily-file OI and L/S ratios, but with care: the archive note describes daily files, and the resolution of rows inside them (possibly 5m) was not confirmed.
- Delisted symbols disappear from live endpoints. Use archive files to avoid survivorship bias.
- Liquidation history is not available from Binance REST (the forceOrder stream is live-only). Use Coinglass or self-collected data. This is my inference; I did not verify it in docs this session.

### Gaps
- I did not confirm the start date of the metrics archive or the intra-file sampling interval.
- I did not verify historical liquidation data availability from Binance primary docs.
