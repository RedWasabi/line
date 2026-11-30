"""
Point-in-time features for a signal on closed daily candle i of perp `sym`.
Every function reads only d[0..i] (and other series up to the same day) - no look-ahead.
tests: research/backtest/filters/test_features.py
"""
import bisect
import statistics

from common import DAY, avg_qv


def trades7(d, i):
    seg = d[max(0, i - 6):i + 1]
    return sum(k[6] for k in seg) / len(seg)


def whale_ratio(d, i):
    """Largest average trade size of the last 7 days vs the median of days i-37..i-8 (A2)."""
    def size(k):
        return k[5] / k[6] if k[6] > 0 else None
    recent = [s for s in (size(k) for k in d[max(0, i - 6):i + 1]) if s]
    base = [s for s in (size(k) for k in d[max(0, i - 37):max(0, i - 7)]) if s]
    if not recent or len(base) < 10:
        return None
    return max(recent) / statistics.median(base)


def sell_share7(d, i):
    seg = d[max(0, i - 6):i + 1]
    qv = sum(k[5] for k in seg)
    return 1 - sum(k[7] for k in seg) / qv if qv > 0 else None


def spot_share(d, i, spot):
    """Spot quote volume / perp quote volume over the last 7 days (A3/A4). None = no spot market."""
    if not spot:
        return None
    perp = sum(k[5] for k in d[max(0, i - 6):i + 1])
    sv = sum(spot.get(k[0], 0.0) for k in d[max(0, i - 6):i + 1])
    if sv <= 0:
        return None
    return sv / perp if perp > 0 else None


def age_days(d, i):
    return (d[i][0] - d[0][0]) / DAY


def funding_mean(fund, end_ms, days=7):
    """Mean funding rate settled in (end-days, end]. fund: [[t, rate], ...] ascending."""
    if not fund:
        return None
    ts = [f[0] for f in fund]
    a, b = bisect.bisect_right(ts, end_ms - days * DAY), bisect.bisect_right(ts, end_ms)
    seg = [f[1] for f in fund[a:b]]
    return sum(seg) / len(seg) if seg else None


def ret(d, i, n):
    return d[i][4] / d[i - n][4] - 1 if i - n >= 0 and d[i - n][4] > 0 else None


def rel_strength(d, i, btc_by_t, n):
    """Coin n-day return minus BTC n-day return over the same days (B5)."""
    r = ret(d, i, n)
    b0, b1 = btc_by_t.get(d[i][0]), btc_by_t.get(d[i][0] - n * DAY)
    if r is None or not b0 or not b1:
        return None
    return r - (b0 / b1 - 1)


def btc_regime(btc, t):
    """(BTC close / SMA50 - 1, BTC 30d return) at day t (B6). btc: rows list, idx: {t: i}."""
    rows, idx = btc
    j = idx.get(t)
    if j is None or j < 50:
        return None, None
    sma = sum(r[4] for r in rows[j - 49:j + 1]) / 50
    return rows[j][4] / sma - 1, rows[j][4] / rows[j - 30][4] - 1


def drawdown_from_peak(d, i, lookback=90):
    peak = max(k[2] for k in d[max(0, i - lookback):i + 1])
    return d[i][4] / peak - 1


def failed_rally(d, i, lookback=21, bounce=0.10, below=0.10):
    """B3 daily: after the lookback peak, price bounced >= `bounce` off a post-peak low but the
    bounce high stayed >= `below` under the peak (a lower high)."""
    seg = list(range(max(0, i - lookback), i + 1))
    p = max(seg, key=lambda j: d[j][2])
    peak = d[p][2]
    low = None
    for j in range(p + 1, i + 1):
        low = d[j][3] if low is None else min(low, d[j][3])
        if low and d[j][2] >= low * (1 + bounce) and d[j][2] <= peak * (1 - below):
            return True
    return False


def sector_heat(sym, t, sectors, pump_days_by_sector):
    """Number of OTHER coins sharing a sector tag that had a +30% day in the 7 days up to t (B7)."""
    tags = sectors.get(sym) or []
    others = set()
    for tag in tags:
        for (s, pt) in pump_days_by_sector.get(tag, ()):
            if s != sym and t - 7 * DAY < pt <= t:
                others.add(s)
    return len(others) if tags else None


def liq_tier(d, i):
    q = avg_qv(d, i)
    return "lt20M" if q < 20e6 else ("20-100M" if q < 100e6 else "gt100M")
