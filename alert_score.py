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

Needs the USDT-M futures API. If it is blocked (HTTP 451 on US-hosted runners) the score is None
and the flash alert is held back (logged only), because unscored alerts were no better than a random
hour. Set ALERT_SCORE=0 to turn scoring off and send every alert as before.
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
HOUR_MS = 3_600_000
DAY_MS = 86_400_000

SPOT_SHARE_MAX = 0.18
FUNDING_MAX = 5.8e-05
WHALE_MIN = 1.67
TRADES24_MIN = 1_040_000
RS7_MIN = 0.325
STRONG = 3      # >= 3 points: sent as a flash alert; fewer points are logged (scorecard) but not pushed
LABELS = ("Spot≤18%", "funding ต่ำ", "trade ก้อนใหญ่", "trade เยอะ", "ชนะ BTC 7d")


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


def is_tokenized_stock(spot_symbol, tradfi):
    """Binance spot lists tokenized stocks/ETFs as <TICKER>B (NVDAB, SOXLB, MUB). Matched against the
    stock/ETF tickers of the futures TradFi perps; no crypto spot base collides with that rule."""
    base = spot_symbol[:-4] if spot_symbol.endswith("USDT") else spot_symbol
    return len(base) > 1 and base.endswith("B") and base[:-1] in tradfi


class Scorer:
    """Per-run scorer with a small cache; one instance per bot run.
    Called with SPOT symbols (the bot's universe); alias maps them to the perp (PEPEUSDT -> 1000PEPEUSDT)."""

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


def badge(res):
    """Short Telegram badge, e.g. ' ⭐4/5' / ' 2/5' / '' (unscored)."""
    if res is None:
        return ""
    pts = res[0]
    return f" ⭐<b>{pts}/5</b>" if pts >= STRONG else f" {pts}/5"


if __name__ == "__main__":
    # Refresh the committed fallback snapshot (run from a machine where fapi.binance.com is reachable).
    data = fetch_fapi_info()
    if not data:
        raise SystemExit("futures API unreachable from this machine; fallback not updated")
    data["generated"] = time.strftime("%Y-%m-%d", time.gmtime())
    with open(FALLBACK_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, sort_keys=True)
    print(f"wrote {FALLBACK_FILE}: {len(data['tradfi'])} TradFi tickers, {len(data['alias'])} aliases")
