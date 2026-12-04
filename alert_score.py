"""
Fade-confidence score (0-5) for the intraday bearish alerts (Tier1 / Breakdown / Pre-Drop Radar).

Backtest (research/backtest/filters/track1_intraday.py + combine.py, Binance perps 2021-2026):
unfiltered Breakdown/Radar alerts were NO better than any random hour of the same pump
(share that fell 72h later: 52% / 56% / 57% in IS / OOS / holdout vs 52% / 56% / 58% for any hour).
Each point below individually made alerts fall more often in both IS and OOS (BH-corrected):

  1. spot-light : 7d spot quote volume <= 18% of 7d futures quote volume (futures-driven coin)
  2. funding    : mean of the last 3 funding rates <= 0.0058% (longs NOT paying up)
  3. whale size : largest 1h average trade size of the last 24h >= 1.67x its pre-pump median
  4. busy       : >= 1.04M futures trades in the last 24h
  5. outran BTC : coin 7d return minus BTC 7d return >= +32.5%

Share of alerts that fell 72h later, by points (IS / OOS / untouched holdout 2026-06..11):
  0 pts 44/50/48%   1 pt 52/53/50%   2 pts 58/54/55%   3 pts 54/60/60%   4 pts 57/64/67%   5 pts 62/68/76%
  (any hour of the same pumps: 52/56/58%). Roughly 25-30% still make a new high within 72h at every level.

Needs the USDT-M futures API. If it is blocked (HTTP 451 on US-hosted runners, e.g. GitHub Actions)
the bot uses BitgetScorer instead: a 0-3 score from Bitget USDT-M perps + Binance spot, with only the
checks Bitget data can feed (spot-light, funding, outran BTC; Bitget candles carry no trade count, so
whale size and busy are dropped). Backtest of that 3-check score on the same alerts
(combine.py --track1-3, combine_track1_3_results.txt), share that fell 72h later at >= 3 points:
  IS 61% (n=346, any hour 52%)  OOS 68% (n=988, any hour 56%)  holdout 71% (n=397, any hour 58%) -> PASS
If neither scorer can score a coin, the score is None and the flash alert is held back (logged only),
because unscored alerts were no better than a random hour. Set ALERT_SCORE=0 to turn scoring off and
send every alert as before.
"""
import json
import logging
import os
import re
import statistics
import time

import requests

logger = logging.getLogger(__name__)

FAPI = "https://fapi.binance.com/fapi/v1"
SPOT = "https://data-api.binance.vision/api/v3"
BITGET = "https://api.bitget.com/api/v2/mix/market"
BITGET_PRODUCT = "USDT-FUTURES"
HOUR_MS = 3_600_000
DAY_MS = 86_400_000

SPOT_SHARE_MAX = 0.18
FUNDING_MAX = 5.8e-05
WHALE_MIN = 1.67
TRADES24_MIN = 1_040_000
RS7_MIN = 0.325
STRONG = 3      # >= 3 points: sent as a flash alert; fewer points are logged (scorecard) but not pushed
LABELS = ("Spot≤18%", "funding ต่ำ", "trade ก้อนใหญ่", "trade เยอะ", "ชนะ BTC 7d")
# Bitget perp volume is ~7.1% of Binance perp volume (median over 30k coin-days, bitget_fade_results.txt),
# so "spot <= 18% of Binance perp volume" becomes "spot <= 0.18 / 0.071 ~= 2.5x Bitget perp volume".
BITGET_VOL_RATIO = 0.071
BITGET_SPOT_SHARE_MAX = SPOT_SHARE_MAX / BITGET_VOL_RATIO
BITGET_STRONG = 3   # cut picked on IS only in combine.py --track1-3 (PASS in IS and OOS)
BITGET_LABELS = ("Spot≤2.5x Bitget", "funding ต่ำ", "ชนะ BTC 7d")


PREFIX_RE = re.compile(r"^(1000000|1000|1M)")


def spot_candidates(perp_symbol):
    """Spot symbols to try for a perp, most likely first: 1000PEPEUSDT -> PEPEUSDT, but some coins
    keep the prefix on spot too (1000SATSUSDT, 1000CATUSDT, 1MBABYDOGEUSDT)."""
    stripped = PREFIX_RE.sub("", perp_symbol)
    return [stripped, perp_symbol] if stripped != perp_symbol else [perp_symbol]


def fetch_fapi_info(session=None):
    """From the futures exchangeInfo: {'tradfi': [base assets of stock/ETF/commodity perps],
    'alias': {spot symbol: perp symbol}} for perps whose name differs from spot (PEPEUSDT ->
    1000PEPEUSDT). None if the futures API is unreachable (HTTP 451 on US-hosted runners)."""
    s = session or requests.Session()
    try:
        r = s.get(f"{FAPI}/exchangeInfo", timeout=15)
        if r.status_code != 200:
            logger.warning(f"[fapi] exchangeInfo HTTP {r.status_code}")
            return None
        syms = r.json()["symbols"]
    except (requests.RequestException, ValueError, KeyError) as e:
        logger.warning(f"[fapi] exchangeInfo failed: {type(e).__name__}")
        return None
    perps = {x["symbol"] for x in syms if x.get("underlyingType") == "COIN"
             and x.get("contractType") == "PERPETUAL" and x.get("status") == "TRADING"}
    alias = {}
    for p in perps:
        stripped = PREFIX_RE.sub("", p)
        if stripped != p and stripped not in perps:
            alias[stripped] = p
    tradfi = sorted({x["baseAsset"] for x in syms if x.get("underlyingType") not in (None, "COIN", "INDEX")})
    return {"tradfi": tradfi, "alias": alias}


FALLBACK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fapi_fallback.json")


def fallback_info():
    """Committed snapshot of fetch_fapi_info() for hosts where the futures API is blocked
    (GitHub Actions gets HTTP 451). Regenerate from an unblocked machine: python alert_score.py"""
    try:
        with open(FALLBACK_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"tradfi": [], "alias": {}}


def refresh_fapi_info(metadata, today, fetch=None):
    """Keeps metadata['fapi_info'] fresh once per UTC day. The last good copy is kept when the
    futures API is unreachable; with no good copy at all, the committed snapshot is used."""
    info = metadata.get("fapi_info") or {}
    if info.get("checked") != today:
        fresh = (fetch or fetch_fapi_info)()
        if fresh:
            info = dict(fresh, day=today)
        info["checked"] = today
        metadata["fapi_info"] = info
    if not info.get("tradfi"):
        fb = fallback_info()
        return dict(info, tradfi=fb.get("tradfi", []), alias=info.get("alias") or fb.get("alias", {}))
    return info


# Stablecoins, fiat, gold and pegged staking tokens: they show up in the gainer lists on depegs/FX
# moves or with their underlying (ETH/SOL) but are not fade candidates (FDUSD and EUR were alerted on
# 2026-12-03; U, BFUSD, RWUSD, WBETH and BNSOL were in the 2026-12-04 13:00 UTC report).
STABLE_BASES = frozenset({"USDC", "FDUSD", "TUSD", "USDP", "DAI", "BUSD", "USD1", "USDE", "XUSD", "RLUSD",
                          "PYUSD", "U", "BFUSD", "RWUSD", "EUR", "EURI", "AEUR", "TRY", "BRL", "ARS",
                          "PAXG", "XAUT", "WBETH", "BNSOL"})


def is_stable_or_fiat(spot_symbol):
    base = spot_symbol[:-4] if spot_symbol.endswith("USDT") else spot_symbol
    return base in STABLE_BASES


def is_tokenized_stock(spot_symbol, tradfi):
    """Binance spot lists tokenized stocks/ETFs as <TICKER>B (NVDAB, SOXLB, MUB). Matched against the
    stock/ETF tickers of the futures TradFi perps; no crypto spot base collides with that rule."""
    base = spot_symbol[:-4] if spot_symbol.endswith("USDT") else spot_symbol
    return len(base) > 1 and base.endswith("B") and base[:-1] in tradfi


class Scorer:
    """Per-run scorer with a small cache; one instance per bot run.
    Called with SPOT symbols (the bot's universe); alias maps them to the perp (PEPEUSDT -> 1000PEPEUSDT)."""
    strong = STRONG

    def __init__(self, session=None, alias=None):
        self.s = session or requests.Session()
        self.ok = None          # futures API reachable?
        self.cache = {}
        self._btc = None
        self.alias = alias or {}

    def _get(self, base, path, params):
        r = self.s.get(f"{base}{path}", params=params, timeout=10)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        return r.json()

    def available(self):
        if self.ok is None:
            try:
                self.ok = self.s.get(f"{FAPI}/ping", timeout=8).status_code == 200
            except requests.RequestException:
                self.ok = False
            if not self.ok:
                logger.warning("[score] futures API unreachable; unscored flash alerts are held back")
        return self.ok

    def _btc7(self):
        if self._btc is None:
            d = self._get(FAPI, "/klines", {"symbol": "BTCUSDT", "interval": "1d", "limit": 9})
            closed = d[:-1]
            self._btc = float(closed[-1][4]) / float(closed[-8][4]) - 1
        return self._btc

    def score(self, symbol):
        """(points, [labels of passing checks], n_checks_evaluated) or None if unavailable."""
        if symbol in self.cache:
            return self.cache[symbol]
        if not self.available():
            return None
        try:
            res = compute(self._raw(self.alias.get(symbol, symbol), symbol), self._btc7())
        except Exception as e:
            logger.warning(f"[score] {symbol}: {type(e).__name__}")
            res = None
        self.cache[symbol] = res
        return res

    def _raw(self, perp, spot_sym):
        daily = self._get(FAPI, "/klines", {"symbol": perp, "interval": "1d", "limit": 9})
        hourly = self._get(FAPI, "/klines", {"symbol": perp, "interval": "1h", "limit": 168})
        fund = self._get(FAPI, "/fundingRate", {"symbol": perp, "limit": 3})
        try:
            spot = self._get(SPOT, "/klines", {"symbol": spot_sym, "interval": "1d", "limit": 9})
        except RuntimeError:
            spot = []
        return {"daily": daily, "hourly": hourly, "fund": fund, "spot": spot}


def compute(raw, btc7):
    """Pure scoring from raw Binance arrays (oldest first; last daily/hourly bar is still open)."""
    daily = raw["daily"][:-1]
    hourly = raw["hourly"][:-1]
    checks = []
    # 1 spot-light
    perp7 = sum(float(k[7]) for k in daily[-7:])
    spot_by_t = {int(k[0]): float(k[7]) for k in raw["spot"]}
    spot7 = sum(spot_by_t.get(int(k[0]), 0.0) for k in daily[-7:])
    checks.append(spot7 > 0 and perp7 > 0 and spot7 / perp7 <= SPOT_SHARE_MAX)
    # 2 funding
    rates = [float(f["fundingRate"]) for f in raw["fund"]]
    checks.append(bool(rates) and sum(rates) / len(rates) <= FUNDING_MAX)
    # 3 whale-sized trades: last 24h vs hours 48..168 ago (pre-pump proxy)
    def size(k):
        n = int(k[8])
        return float(k[7]) / n if n > 0 else None
    recent = [x for x in (size(k) for k in hourly[-24:]) if x]
    base = [x for x in (size(k) for k in hourly[:-48]) if x]
    checks.append(bool(recent and base) and max(recent) / statistics.median(base) >= WHALE_MIN)
    # 4 busy
    checks.append(sum(int(k[8]) for k in hourly[-24:]) >= TRADES24_MIN)
    # 5 outran BTC over 7 days
    rs = None
    if len(daily) >= 8 and float(daily[-8][4]) > 0:
        rs = float(daily[-1][4]) / float(daily[-8][4]) - 1 - btc7
    checks.append(rs is not None and rs >= RS7_MIN)
    labels = [LABELS[i] for i, ok in enumerate(checks) if ok]
    return sum(checks), labels, len(checks)


def bitget_perp_for(spot_symbol, contracts):
    """Bitget perp for a Binance spot symbol: SYM, then 1000SYM, then the prefix-stripped name
    (BONKUSDT -> 1000BONKUSDT, 1000SATSUSDT -> 1000SATSUSDT), then the base with the other prefixes
    (1000CHEEMSUSDT -> 1MCHEEMSUSDT). None if Bitget lists none of them."""
    base = PREFIX_RE.sub("", spot_symbol)
    for c in (spot_symbol, "1000" + spot_symbol, base, "1000" + base, "1M" + base, "1000000" + base):
        if c in contracts:
            return c
    return None


def compute_bitget(raw, btc7):
    """Pure 3-check scoring. raw: Bitget daily candles [ts, o, h, l, c, baseVol, quoteVol] (oldest
    first, last still open), Bitget funding history [{'fundingRate', ...}] (any order), Binance spot
    daily klines (quote volume at index 7)."""
    daily = raw["daily"][:-1]
    checks = []
    # 1 spot-light, vs Bitget perp volume (rescaled cut)
    perp7 = sum(float(k[6]) for k in daily[-7:])
    spot_by_t = {int(k[0]): float(k[7]) for k in raw["spot"]}
    spot7 = sum(spot_by_t.get(int(k[0]), 0.0) for k in daily[-7:])
    checks.append(spot7 > 0 and perp7 > 0 and spot7 / perp7 <= BITGET_SPOT_SHARE_MAX)
    # 2 funding: mean of the last 3 rates
    rates = [float(f["fundingRate"]) for f in raw["fund"][:3]]
    checks.append(bool(rates) and sum(rates) / len(rates) <= FUNDING_MAX)
    # 3 outran BTC over 7 days
    rs = None
    if len(daily) >= 8 and float(daily[-8][4]) > 0:
        rs = float(daily[-1][4]) / float(daily[-8][4]) - 1 - btc7
    checks.append(rs is not None and rs >= RS7_MIN)
    labels = [BITGET_LABELS[i] for i, ok in enumerate(checks) if ok]
    return sum(checks), labels, len(checks)


class BitgetScorer:
    """Same interface as Scorer, from Bitget USDT-M perps (+ Binance spot volume). Used when the
    Binance futures API is blocked. Called with Binance SPOT symbols."""
    strong = BITGET_STRONG

    def __init__(self, session=None):
        self.s = session or requests.Session()
        self.ok = None
        self.contracts = set()
        self.cache = {}
        self._btc = None
        self.missing = set()    # symbols with no Bitget perp (the user cannot trade them)

    def _get(self, base, path, params):
        r = self.s.get(f"{base}{path}", params=params, timeout=10)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}")
        d = r.json()
        if base == BITGET:
            if str(d.get("code")) != "00000":
                raise RuntimeError(f"Bitget code {d.get('code')}")
            return d["data"]
        return d

    def available(self):
        if self.ok is None:
            try:
                data = self._get(BITGET, "/contracts", {"productType": BITGET_PRODUCT})
                self.contracts = {c["symbol"] for c in data if c.get("symbolStatus", "normal") == "normal"}
                self.ok = bool(self.contracts)
            except Exception as e:
                logger.warning(f"[score] Bitget contracts failed: {type(e).__name__}")
                self.ok = False
            if not self.ok:
                logger.warning("[score] Bitget unreachable; unscored flash alerts are held back")
        return self.ok

    def _daily(self, perp):
        return self._get(BITGET, "/candles", {"symbol": perp, "productType": BITGET_PRODUCT,
                                              "granularity": "1Dutc", "limit": 9})

    def _btc7(self):
        if self._btc is None:
            closed = sorted(self._daily("BTCUSDT"), key=lambda k: int(k[0]))[:-1]
            self._btc = float(closed[-1][4]) / float(closed[-8][4]) - 1
        return self._btc

    def score(self, symbol):
        """(points, [labels], 3) or None (Bitget unreachable, no Bitget perp, or a fetch failed)."""
        if symbol in self.cache:
            return self.cache[symbol]
        if not self.available():
            return None
        perp = bitget_perp_for(symbol, self.contracts)
        res = None
        if perp is None:
            self.missing.add(symbol)
            logger.info(f"[score] {symbol}: no Bitget perp")
        else:
            try:
                res = compute_bitget(self._raw(perp, symbol), self._btc7())
            except Exception as e:
                logger.warning(f"[score] {symbol} (Bitget {perp}): {type(e).__name__}")
        self.cache[symbol] = res
        return res

    def _raw(self, perp, spot_sym):
        daily = sorted(self._daily(perp), key=lambda k: int(k[0]))
        fund = self._get(BITGET, "/history-fund-rate", {"symbol": perp, "productType": BITGET_PRODUCT,
                                                        "pageSize": 3})
        fund = sorted(fund, key=lambda f: -int(f.get("fundingTime", 0)))
        try:
            spot = self._get(SPOT, "/klines", {"symbol": spot_sym, "interval": "1d", "limit": 9})
        except RuntimeError:
            spot = []
        return {"daily": daily, "fund": fund, "spot": spot}


def fapi_reachable(session=None):
    try:
        return (session or requests).get(f"{FAPI}/ping", timeout=8).status_code == 200
    except requests.RequestException:
        return False


def make_scorer(alias=None, futures_on=True, reachable=None):
    """Binance-futures Scorer (0-5) when fapi is reachable, else BitgetScorer (0-3).
    futures_on=False (FUTURES_API=0) skips the Binance futures probe and goes straight to Bitget."""
    if futures_on and (reachable or fapi_reachable)():
        return Scorer(alias=alias)
    logger.info("[score] Binance futures API not used/reachable; scoring from Bitget (0-3)")
    return BitgetScorer()


def not_on_bitget(scorer, symbol):
    """True when the Bitget scorer found no Bitget perp for this symbol."""
    return symbol in getattr(scorer, "missing", ())


def badge(res, missing=False):
    """Short Telegram badge, e.g. ' ⭐4/5' / ' 2/5' / ' ⭐3/3' / '' (unscored) / ' ไม่มีบน Bitget'."""
    if missing:
        return " 🚫ไม่มีบน Bitget"
    if res is None:
        return ""
    pts, n = res[0], res[2]
    strong = BITGET_STRONG if n == 3 else STRONG
    return f" ⭐<b>{pts}/{n}</b>" if pts >= strong else f" {pts}/{n}"


if __name__ == "__main__":
    # Refresh the committed fallback snapshot (run from a machine where fapi.binance.com is reachable).
    data = fetch_fapi_info()
    if not data:
        raise SystemExit("futures API unreachable from this machine; fallback not updated")
    data["generated"] = time.strftime("%Y-%m-%d", time.gmtime())
    with open(FALLBACK_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    print(f"wrote {FALLBACK_FILE}: {len(data['tradfi'])} TradFi tickers, {len(data['alias'])} aliases")
