# Predictive features for SHORT/fade signals on post-pump crypto altcoin perps

Context: Fade Watch flags Bitget USDT-M perps as "exhausted" (+30% pump within 14d, pullback >=17.5%, retention <=60%) or "stalled" (>=+100% over a 90d base, no new high >=7d, still >=+30% above base). Current filters are a liquidity floor, Binance spot/perp volume ratio <=2.3x, and listing age >=378d. A hit means the coin underperforms the liquid-market median over 30 days with no >+30% squeeze.

Overall: the academic evidence on derivatives positioning (funding, OI, long/short ratio, taker flow) as a predictor of altcoin reversal is **thin and mostly not significant**. The strongest evidence that can be used is: (1) short-term cross-sectional reversal, which depends on volume, liquidity and how smooth the price path was; (2) token unlocks, especially team unlocks; (3) overreaction magnitude effects. Most practitioner "signals" (whale inflows, L/S ratio extremes, negative funding + rising OI) are either unbacktested or were tested and showed tiny R². See the feature table at the end of section 5.

## 1. Do funding rate, OI change, long/short ratio, taker imbalance and basis predict post-pump reversal in perps? Effect sizes?

### Takeaway
No source shows that funding level/trend, OI change, L/S ratio or taker imbalance reliably predict reversal for altcoins. The best test available (30 Binance perps, 2023–2026) finds the funding → forward 7-day return rank-IC is about zero (-0.005, not significant). Treat these as **risk/conditioning features (crowding, squeeze risk)**, not standalone alpha. All of them are free on Binance (30-day history cap for OI, L/S and taker stats) and partly free on Bitget.

### Cited Findings
- **Funding → forward returns is not significant.** 30 liquid Binance USD-M perps, Jan 2023–May 2026, 112,853 funding events. Pooled rank-IC between trailing funding and forward 7-day return = -0.005 (t = -0.89, n = 1,240 days). The sign matches "crowded longs reverse", but the author calls it "at best a faint tailwind". Non-peer-reviewed working paper. — [Bryan Vine, Crypto Carry (Alpha Research Paper 2)](https://bryanvine.github.io/alpha-research/paper2.html)
- **Same study, cross-sectional funding factor:** long the low-funding tercile, short the high-funding tercile, weekly rebalance on trailing 7-day funding. Net Sharpe 0.71 in-sample and 0.39 out-of-sample. By year: -0.57 (2023), 0.45 (2024), 1.17 (2025). PBO = 0.81, so the configurations are indistinguishable. Max drawdown about -35%. The edge comes from collecting the funding spread, not from price prediction. Median annualized funding was +7.3% (2023), +13.4% (2024, bull), +2.8% (2025), +0.6% (2026). — [Bryan Vine](https://bryanvine.github.io/alpha-research/paper2.html)
- **OI and funding predict BTC (not altcoin) returns "in every regime"**, alongside macro predictors. BTC only. — [Palazzi, Junior, Klotzle, SSRN 6725492](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6725492)
- **Net short positioning of speculative retail traders** is "an economically strong and statistically significant determinant" of crypto returns. This is CFTC-type futures positioning, not exchange L/S ratios. — [Predictability of crypto returns: The impact of trading behavior, J. Behav. Exp. Finance 2023](https://www.sciencedirect.com/science/article/abs/pii/S2214635023000266)
- **Perp return predictors:** sorting perpetual futures by predictors produced 48 statistically significant return spreads. The snippet does not say which predictors. — [Anatomy of cryptocurrency perpetual futures returns, Univ. of Edinburgh](https://www.research.ed.ac.uk/en/publications/anatomy-of-cryptocurrency-perpetual-futures-returns/)
- **Basis / perp-spot gap:** deviations of crypto perps from no-arbitrage prices are "considerably larger" than in FX, and the futures-spot gap comoves strongly across coins. This is a structural finding, not a reversal predictor. — [He, Manela, Ross, von Wachter, Fundamentals of Perpetual Futures (arXiv 2212.06888)](https://arxiv.org/html/2212.06888v5)
- **Long/short ratio:** the only numbers found are unsourced blog claims: "Binance top trader L/S > 2.8 → BTC dropped within 48h 71% of the time". No methodology or sample is given. The same post says the meaning differs by venue (Bybit vs OKX). — [Decentralised News blog](https://sites.google.com/view/decentralised-news/home/longshort-ratio-analysis). Coinglass notes that longs equal shorts in notional, so the ratio measures how *accounts* are distributed by bias, not net flow. — [Coinglass L/S page](https://www.coinglass.com/LongShortRatio/BITCOIN)
- **Negative predicted funding + rising OI** = "a large number of shorts piling in", which may precede large liquidation moves. Practitioner claim, not backtested. — [Coinalyze blog](https://coinalyze.net/blog/aggregated-predicted-funding-rate/)
- **Binance free data limits:**
  - `/futures/data/topLongShortAccountRatio`: only the latest 30 days are available; limit default 30, max 500; IP limit 1000 req/5min. — [Binance docs: Top Trader L/S (Accounts)](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Top-Long-Short-Account-Ratio)
  - Open Interest Statistics (`/futures/data/openInterestHist`): latest 30 days only. That limit is documented on the COIN-M page. — [Binance OI Statistics](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Open-Interest-Statistics); [COIN-M OI stats](https://developers.binance.com/docs/derivatives/coin-margined-futures/market-data/Open-Interest-Statistics)
  - Taker buy/sell volume endpoint exists. — [Binance Taker Buy/Sell Volume](https://developers.binance.com/docs/derivatives/usds-margined-futures/market-data/rest-api/Taker-BuySell-Volume)
  - A user reported issue about history availability: [binance-public-data issue #211](https://github.com/binance/binance-public-data/issues/211)
- **Bitget free endpoints:**
  - Public funding history: `GET /api/v2/mix/market/history-fund-rate`
  - Current OI: `/api/v2/mix/market/open-interest`
  - Long/short: `/api/v2/mix/market/long-short-ratio` (community SDK listing). The official catalog now shows v3 paths: `/api/v3/market/futures-long-short`, `/api/v3/market/open-interest`.
  - Sources: [ccxt bitget implicit API](https://docs.ccxt.com/docs/exchanges/bitget/implicit-api); [Bitget trading-stats docs](https://www.bitget.com/docs/catalog/market/trading-stats); [Bitget derivatives market docs](https://www.bitget.com/docs/catalog/market/derivatives); [sieblyio bitget-api endpoint list](https://ithub.global.ssl.fastly.net/sieblyio/bitget-api/blob/master/docs/endpointFunctionList.md)
  - How much history these keep was not confirmed.
- **Paid alternative:** Coinglass offers longer OI and L/S history across exchanges through its paid API. — [Coinglass top L/S account ratio history](https://docs.coinglass.com/reference/top-longshort-account-ratio)

### Inferences
- **Funding.** Because funding level alone has an IC of about 0, use it as a **gate** rather than a score: (a) skip fades when funding is deeply negative and OI is rising, because that is crowded-short squeeze fuel; (b) prefer fades where funding is still positive or elevated after the pullback (longs paying to stay) and OI is *falling*. A falling OI means deleveraging has started, so fewer shorts are there to be squeezed. Both are hypotheses to backtest. Bitget funding history makes (a) and (b) backtestable for free.
- **History limits.** OI, L/S and taker stats on Binance only go back 30 days. These features therefore **cannot be backtested historically from free APIs**. The bot needs to start snapshotting them daily now, as a forward-test dataset, or pay for Coinglass history.
- **Basis.** Perp-spot basis can be computed for free from Binance spot plus Bitget perp klines (mark/index price). A large positive basis after a pump marks long crowding. No altcoin-reversal evidence was found for it.

### Gaps
- No peer-reviewed study tests OI change, L/S ratio or taker imbalance as predictors of *altcoin* post-pump reversal. The Edinburgh perp paper's predictor list was not accessible.
- Exact Bitget history depth for OI and L/S endpoints is unverified.
- Binance `/fapi/v1/fundingRate` full-history depth was not verified in this session. My own knowledge, unverified here, is that it returns history back to each symbol's listing.

## 2. Token unlocks, supply inflation, insider/VC allocation, low float / high FDV

### Takeaway
This is the **strongest non-price evidence** for underperformance, though it comes from a market maker and is not peer-reviewed. About 90% of unlocks are followed by negative price pressure. Team unlocks are worst (about -25% drawdown), and the pressure starts about 30 days *before* the unlock. That fits a 30-day fade window well. Unlock calendars are mostly **paid or scrape-only** (Tokenomist/TokenUnlocks, CryptoRank). Circulating vs max supply (the MC/FDV ratio) is free from CoinGecko or CoinMarketCap.

### Cited Findings
- **Keyrock: 16,000+ unlock events across 40 tokens**, ETH-normalized, ±30-day window.
  - About 90% of unlocks create negative price pressure regardless of size or type.
  - Team unlocks are worst: about -25% drawdown, with the decline starting more than 30 days before.
  - Investor unlocks show "controlled", slow declines (106 events).
  - Ecosystem unlocks average +1.18% after the unlock.
  - Larger unlocks produce sharper drops (2.4x). "Huge" unlocks (>10% of supply) did as well as or better than "Large" unlocks (5–10%).
  - Prices usually stabilize within about 14 days after a large unlock. Weighted volume peaks 14 or 28 days before.
  - Example: APE team unlock of 0.7%/month → -77% over 7 months, vs ETH -9%.
  - Sources: [Keyrock, From Locked to Liquidity](https://keyrock.com/from-locked-to-liquidity-what-16000-token-unlocks-teach-us/); [CryptoSlate coverage](https://cryptoslate.com/90-of-token-unlocks-drive-prices-down-declines-begin-a-month-ahead/)
- **CryptoRank (50 altcoins):** some tokens rallied despite large supply increases. Others fell sharply when demand did not keep up (2Z -82%). — [CryptoRank](https://cryptorank.io/insights/analytics/how-have-token-unlocks-affected-crypto-prices)
- **Binance Research (May 2024), "Low Float & High FDV":**
  - Low initial float drives early pumps; steady unlocks then weigh on long-term performance.
  - About $155B of unlocks expected 2024–2030.
  - MC/FDV of 2024-issued tokens is the lowest in 3 years.
  - Critics say the high FDVs are partly a by-product of the 2024 bull run.
  - Sources: [Cointelegraph](https://cointelegraph.com/news/binance-urges-small-medium-projects-high-fdv-trend); [Coinlive summary](https://www.coinlive.com/news/binance-research-how-we-got-to-low-circulation-high-fdv-tokens); [Cryptobriefing](https://cryptobriefing.com/binance-research-token-unlocks-2030); [DL News](https://www.dlnews.com/articles/defi/why-crypto-cant-stop-talking-about-fdv)
- **Headline (unverified figure):** "less than 20% [of] tokens are profitable six months after [Binance] listing". — [FXStreet](https://fxstreet.com/amp/cryptocurrencies/news/binance-effect-fades-less-than-20-tokens-are-profitable-six-months-after-listing-202405201006). Also: [CoinMarketCap 2024 new listing analysis](https://coinmarketcap.com/academy/article/2024-new-token-listing-analysis-trends-challenges-and-the-altcoin-season-index)

### Inferences
- **Candidate features:**
  - (a) `unlock_within_next_30d_pct_supply`
  - (b) `unlock_recipient_is_team`
  - (c) `mc_fdv_ratio` (low means more overhang)
  - (d) `circ_supply_growth_90d` (free: from CoinGecko market_cap/price history, or CMC circulating supply)
- **Fit with the existing age filter.** The age filter (>=378d) already removes the youngest low-float tokens. That means the remaining unlock effect sits in older tokens that still have vesting cliffs. This should be tested inside the age-passing set.
- **Data cost.** Unlock schedules (Tokenomist/TokenUnlocks, CryptoRank, Messari) are paid or require scraping. **Mark as paid.** A free proxy is supply growth inferred from CoinGecko circulating supply history.

### Gaps
- No peer-reviewed replication of the Keyrock unlock effect. The study period and the method behind the -25% team figure are not disclosed.
- No study isolates the unlock effect *conditional on a prior pump*.
- No quantitative evidence found that VC/insider allocation share predicts returns, beyond its role as unlock recipients.

## 3. Exchange inflows, whale transfers, on-chain holder concentration

### Takeaway
The only controlled test found (Presto Research, 2025) shows **large exchange deposits have near-zero predictive power** (R² 0.0017–0.054) for BTC, ETH and SOL, 2021–2024. Altcoin on-chain flow data is mostly paid (CryptoQuant, Glassnode, Nansen, Arkham). Low priority for Fade Watch.

### Cited Findings
- **Presto Research:** large Binance deposits vs subsequent price for BTC, ETH and SOL, 2021–2024. R² ranged 0.0017–0.0537, and none of the 12 scenarios was meaningful. VC/market-maker deposits were "slightly better", possibly noise. The authors say practical utility as a trade signal is limited. — [OKX/Presto Research data focus](https://www.okx.com/en-us/learn/prestoresearch-datafocus01092025)
- **CryptoQuant head of research:** rising whale inflows into exchanges "may indicate an inflection". This is commentary, not a test. — [Yahoo/CryptoQuant XRP](https://finance.yahoo.com/news/xrp-whale-flows-point-potential-225957013.html)
- **Spoofed transfers:** wallet watchers can be misled by transfers made to look like sales. — [Cointelegraph](https://cointelegraph.com/markets/can-bitcoin-whale-deposits-to-exchanges-actually-predict-btc-price)

### Inferences
- Exchange flows and whale transfers are not worth paying for on current evidence. If tested, start from free sources: Etherscan/BscScan top-holder pages (rate-limited, ToS-limited) or Dune queries (free tier).
- **Holder concentration:** no evidence was found either way.

### Gaps
- No study found on top-10 holder concentration vs altcoin returns.
- No altcoin-specific exchange-inflow study found.
- Free APIs for altcoin exchange netflow were not identified (CryptoQuant and Glassnode altcoin coverage is paid).

## 4. Momentum vs reversal literature (short-term reversal, 1-week/1-month, MAX/lottery, attention)

### Takeaway
- **Momentum vs reversal.** Crypto shows *time-series momentum* at 1–4 week horizons (Liu & Tsyvinski; Dobrynskaya). Cross-sectional *short-term reversal* also exists, but it is concentrated in low-volume, small coins and weakens when the prior run-up followed a smooth path. A fade signal on liquid perps therefore fights momentum unless the pump was jumpy or extreme and on abnormal volume.
- **MAX/lottery effect.** The sign is disputed. Daily and weekly studies find *MAX momentum*: high-MAX coins keep outperforming. An hourly top-100 study finds the opposite.
- **Attention.** Attention spikes predict *higher* next-week returns (Liu & Tsyvinski). This argues against fading the early part of attention-driven pumps.

### Cited Findings
- **Liu & Tsyvinski, Risks and Returns of Cryptocurrency (RFS 2021):**
  - Only crypto-specific factors, momentum and investor attention, consistently explain returns.
  - A 1 SD increase in Google searches → +1.84% next-week BTC return (2.50% in the WP version).
  - A higher "Bitcoin hack"/"Bitcoin" search ratio predicts lower returns.
  - Sources: [NBER w24877](https://www.nber.org/papers/w24877); [VoxEU column](https://cepr.org/voxeu/columns/risks-and-returns-cryptocurrencies)
- **Liu, Tsyvinski & Wu, Common Risk Factors in Cryptocurrency (JF 2022):**
  - A 3-factor model (market, size, momentum) explains the cross-section.
  - R² of long-short strategies ranges from about 0% (1-week momentum) to 6.8% (max-day-price strategies).
  - The authors note that shorting is limited for most coins.
  - Sources: [NBER w25882](https://www.nber.org/papers/w25882); [Alpha Architect summary](https://alphaarchitect.com/factors-investing-in-cryptocurrency/)
- **Kim (SSRN 2026), Jan 2020–Apr 2026:** short-term past returns (prior 14 days) *reverse* on average in weekly Fama-MacBeth regressions. The reversal weakens, and turns into continuation, when the return built up along a *smooth* price path. — [Kim, Price Path Continuity, SSRN 6889877](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=6889877)
- **Weekly reversal factor:** 2.77% per week (t = 2.74), long low-momentum and short high-momentum coins. — [Emerald CAFR four-factor model](https://www.emerald.com/cafr/article/27/4/493/1271913/Unravelling-cross-sectional-patterns-in)
- **Volume and size:** short-term reversal is concentrated in very-low-volume coins. Higher-volume, higher-cap coins show no significant weekly reversal. — [Quantitative.cz, Impact of size and volume on crypto momentum and reversal (2023)](https://quantitative.cz/wp-content/uploads/2023/09/impact_of_size_and_volume_on_cryptocurrency_momentum_and_reversal.pdf)
- **Riksbank working paper:** a reversal strategy conditional on *low* volume earns 1.26% per day (p = 0.001), vs 0.54% per day (p = 0.002) conditional on high volume. — [Riksbank WP 413](https://www.riksbank.se/globalassets/media/rapporter/working-papers/2022/no.-413-trading-volume-and-liquidity-provision-in-cryptocurreny-markets.pdf)
- **Dobrynskaya (2014–2020 sample):** momentum lasts up to about 2–4 weeks, with reversal at longer horizons. — [Dobrynskaya, Cryptocurrency Momentum and Reversal](https://www.semanticscholar.org/paper/Cryptocurrency-Momentum-and-Reversal-Dobrynskaya/951c9d236c9cc32afd1d5bdadc2ec29952587048)
- **Fairfield paper:** reversal at daily, weekly and monthly holding periods; 200 coins, 2015–2019, with Fama-MacBeth controls. — [Fairfield, Cryptocurrency return reversals](https://digitalcommons.fairfield.edu/cgi/viewcontent.cgi?article=1249&context=business-facultypubs)
- **Binance USDT pairs, 2021–2026:** cross-sectional reversal over 8–10-week formation windows. Secondary source. — [Paperswithbacktest](https://paperswithbacktest.com/strategies/reversal-in-cryptocurrency-returns)
- **Overreaction magnitude effect:** higher initial abnormal returns go with larger inefficiencies or overreactions. — [J. Economic Studies, JES-09-2021-0488](https://econpapers.repec.org/RePEc:eme:jespps:jes-09-2021-0488)
- **Shock reversal:** shocked cryptos earn -14.5% excess abnormal return in event weeks, peers +4.5%, and the subsequent reversal is tradable. — [Berkeley CDAR, crypto peers](https://cdar.berkeley.edu/sites/default/files/cryptopeers_latestversion.pdf)
- **Abnormal volume as disagreement:** high abnormal volume → lower future returns *when short-sale constraints bind*. — [Univ. of Iowa, crypto divergence of opinion](https://biz.uiowa.edu/faculty/jgarfinkel/pubs/crypto_divop.pdf)
- **MAX effect, sign disputed:**
  - Zhang (2021, IRFA): high-MAX coins earn *higher* future returns ("MAX momentum"). The effect varies with market conditions and sentiment. — [MAX momentum in cryptocurrency markets](https://research.birmingham.ac.uk/en/publications/max-momentum-in-cryptocurrency-markets/)
  - Financial Innovation (2021): positive MAX → return relation, partly a volatility proxy. — [Lottery-like preferences and the MAX effect](https://ideas.repec.org/a/spr/fininn/v7y2021i1d10.1186_s40854-021-00291-9.html)
  - Yadav (2025, SEF), hourly top-100: 1 SD higher MAX → -0.043% subsequent return (overvaluation). — [Yadav 2025](https://ideas.repec.org/a/eme/sefpps/sef-07-2024-0461.html)
  - Grobys & Junttila (2021): weekly MAX horizon, because crypto returns are short-memory. — [Speculation and lottery-like demand](https://jyx.jyu.fi/jyx/Record/jyx_123456789_74624)
- **Social media:** altcoin fluctuations are predictable from social media, 181 altcoins. Pre-2019 sample. — [PLOS ONE, Predicting altcoin returns using social media](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC6279012/)
- **Regime context:** in 2025 the average altcoin uptrend lasted about 20 days, vs 40–60 days in earlier years, and altcoin futures OI was down 55% since October (Wintermute). This is a bear or chop regime that favours fades. — [FinQura/Wintermute](https://www.finqura.com/2026/01/altcoin-rallies-shrink-wintermute-data.html)

### Inferences
- **High-value free features**, all computable from Bitget or Binance klines:
  - (a) **Path smoothness / jumpiness of the pump** (Kim 2026). Fade pumps that came from a few big jump days; avoid smooth grinding uptrends, which tend to continue. Example metric: share of the 14-day return from the top 1–2 days, or the information-discreteness sign ratio.
  - (b) **Pump magnitude** (magnitude effect: bigger overreaction → bigger reversal).
  - (c) **Abnormal volume during the pump vs 30-day baseline.** The literature is mixed: low-volume coins reverse more, but high-disagreement volume plus short constraints → lower returns.
  - (d) **MAX (largest single-day return in the last 7–30 days).** The sign is uncertain; test it within the alert set rather than assuming a direction.
- **The "stalled" signal fights 1–4 week time-series momentum.** The >=7-day no-new-high condition partly addresses this. Kim's results suggest stalls after *smooth* runs may continue anyway.
- **Bull/bear regime dependence.** Funding-factor Sharpe was negative in 2023 and positive in 2025. MAX momentum depends on sentiment. Rallies were shorter in 2025. A market-regime feature (BTC above or below its 50/200-day MA, altcoin OI trend) is a sensible gate. It is free.
- **Attention.** Google Trends (free via pytrends, unofficial) spikes predict positive next-week returns for BTC. For fades, wait until attention is *declining* from its peak. Social volume (LunarCrush, Santiment) is **paid**.

### Gaps
- Most reversal papers use spot data and pre-2021 samples. Few condition on a pump event or use perps.
- No study of Google Trends or social volume for *altcoin post-pump* reversal after 2019 was found.

## 5. Which features signal short-squeeze risk?

### Takeaway
The squeeze-risk setup that shows up most often is **negative funding + rising OI (+ rising price)**. It is widely cited by K33, CryptoQuant and Coinalyze, but all of the evidence is anecdotal or for BTC. Persistent negative funding can also reflect structural hedging rather than capitulating bears. Use it as a veto or warning flag, not a proven predictor.

### Cited Findings
- **K33:** periods of rising notional OI, rising BTC price and negative daily/7-day/30-day funding have "persistently appeared near consolidation bottoms" (BTC, 2026). — [The Block / K33](https://www.theblock.co/news/markets/2026-04-15-bitcoin-breakout-odds-rise-negative-funding-streak-mirrors-bottoming-regimes-k33-397531)
- **Cointelegraph / CryptoQuant (April 2026):** BTC OI at $24.2B alongside negative funding, interpreted as leveraged shorts accumulating. — [Cointelegraph](https://cointelegraph.com/markets/bitcoin-price-analysis-sees-new-short-squeeze-as-open-interest-nears-25b)
- **Counterpoints:** negative funding can persist when hedging demand is real ([CryptoSlate](https://cryptoslate.com/?p=519529)). Caladan reads persistent negative funding as structural short supply, not capitulating bears ([Decrypt](https://decrypt.co/366768/bitcoins-81k-rally-comes-amid-66-day-negative-funding-streak-heres-why?rand=52368)).
- **Liquidity and data:** perp pairs with more OI see larger funding spikes ([Levolytics](https://levolytics.substack.com/p/crypto-funding-rates-study)). Negative predicted funding with rising OI means shorts are piling in, which can precede liquidation moves ([Coinalyze](https://coinalyze.net/blog/aggregated-predicted-funding-rate/)).
- **Oct 2025 liquidation cascade:** +1.7% for the cross-sectional funding factor (short high-funding coins). Shorting crowded longs held up in that cascade. — [Bryan Vine](https://bryanvine.github.io/alpha-research/paper2.html)

### Inferences
**Squeeze-risk veto features (free unless noted):**
- (1) Funding < 0, or in the bottom decile vs the coin's own 30-day history, with OI up >X% over 3–7 days.
- (2) OI / market cap or OI / 24h spot volume high. This means crowded leverage on a thin float. Market cap is free from CoinGecko.
- (3) Low float (low MC/FDV): small tradable supply → easier squeezes.
- (4) Spot volume > perp volume. The bot already caps spot/perp at 2.3x; spot-led pumps are harder to fade.
- (5) Recent Binance spot listing or announcements. Event risk; announcements are free.
- (6) Liquidation heatmaps and clusters: **paid** (Coinglass), and Binance's public liquidation stream is real-time only.

**Prefer-to-fade conditions:** funding still positive after the pullback, OI falling from its peak, jumpy pump path, a team unlock within 30 days, and a bear/chop BTC regime.

**Candidate feature table**

| Feature | Evidence strength | Direction for fade | Free? |
|---|---|---|---|
| Funding level/trend | weak (IC about 0) | positive = mild tailwind; deeply negative + rising OI = squeeze veto | Free (Bitget/Binance funding history) |
| OI change | anecdotal | falling OI after the peak = good; rising OI + negative funding = veto | Free current; history 30d only on Binance; Coinglass paid |
| L/S account ratio | unsourced blog | high longs = fade tailwind (unverified) | Free 30d only |
| Taker buy/sell imbalance | none found | — | Free 30d (Binance) |
| Basis (perp–spot) | structural only | high + after pump = crowded longs | Free (klines) |
| Pump path jumpiness | SSRN 2026, 2020–2026 sample | jumpy → reversal; smooth → continuation | Free (klines) |
| Pump magnitude | JES 2021 | larger → more reversal | Free |
| Abnormal volume | mixed | test | Free |
| MAX (lottery) | sign disputed | test | Free |
| Google Trends attention | BTC, RFS 2021 | rising attention = don't fade yet | Free (unofficial) |
| Social volume | PLOS 2018 | — | Paid (LunarCrush, Santiment) |
| Unlock within 30d (team) | Keyrock 16k events | strong fade tailwind | Paid / scrape (Tokenomist, CryptoRank) |
| MC/FDV, supply growth | Binance Research 2024 | low MC/FDV = overhang but squeeze-prone | Free (CoinGecko) |
| Exchange inflows / whales | Presto: R² < 0.054 | ignore | Paid |
| Holder concentration | none found | — | Free-ish (explorers) |
| BTC / market regime | Wintermute 2025, factor Sharpe by year | bear/chop favours fades | Free |

### Gaps
- No rigorous altcoin study of squeeze frequency conditional on funding/OI was found. The Kaiko and Glassnode searches returned BTC-only commentary.
- No free historical liquidation dataset was identified.
