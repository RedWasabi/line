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
and alerts are sent unscored, exactly as before.
"""
import logging
import re
import statistics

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


class Scorer:
    """Per-run scorer with a small cache; one instance per bot run."""

    def __init__(self, session=None):
        self.s = session or requests.Session()
        self.ok = None          # futures API reachable?
        self.cache = {}
        self._btc = None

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
                logger.warning("[score] futures API unreachable; alerts are sent unscored")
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
            res = compute(self._raw(symbol), self._btc7())
        except Exception as e:
            logger.warning(f"[score] {symbol}: {type(e).__name__}")
            res = None
        self.cache[symbol] = res
        return res

    def _raw(self, symbol):
        daily = self._get(FAPI, "/klines", {"symbol": symbol, "interval": "1d", "limit": 9})
        hourly = self._get(FAPI, "/klines", {"symbol": symbol, "interval": "1h", "limit": 168})
        fund = self._get(FAPI, "/fundingRate", {"symbol": symbol, "limit": 3})
        spot_sym = re.sub(r"^(1000000|1000|1M)", "", symbol)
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
