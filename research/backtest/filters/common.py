"""
Shared loaders, outcome measurement and statistics for the filter backtests.

Periods (decided before any run):
  IS      : < 2024-01-01            -> thresholds are chosen here only
  OOS     : 2024-01-01 .. 2026-05-31 -> confirmation
  HOLDOUT : >= 2026-06-01           -> touched once, for the final chosen rule only

Primary metric: EXCESS return = coin's forward return minus the median forward return of all
liquid perps (7d avg quote volume >= $10M) over the same window. Negative excess = the coin
fell more than the market (what a "likely to fade" list should deliver).
"""
import json
import math
import os
import random
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
BT = os.path.dirname(HERE)
DATA = os.path.join(BT, "data")
sys.path.insert(0, BT)

DAY = 86_400_000
HOUR = 3_600_000
IS_END = 1704067200000        # 2024-01-01
OOS_END = 1780272000000       # 2026-06-01
LIQ_FLOOR = 10e6


def period(t):
    return "IS" if t < IS_END else ("OOS" if t < OOS_END else "HOLD")


# ----------------------------------------------------------------------------- daily data
def _rows(raw):
    # (t, o, h, l, c, qv, trades, taker_buy_quote)
    return [(int(k[0]), float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[7]),
             int(k[8]), float(k[10])) for k in raw]


def load_daily():
    out = {}
    for f in os.listdir(os.path.join(DATA, "daily")):
        d = json.load(open(os.path.join(DATA, "daily", f)))
        if len(d) > 30:
            out[f[:-5]] = _rows(d)
    return out


def load_spot():
    out = {}
    p = os.path.join(DATA, "spot_daily")
    for f in os.listdir(p):
        d = json.load(open(os.path.join(p, f)))
        out[f[:-5]] = {int(k[0]): float(k[7]) for k in d}
    return out


def load_funding():
    out = {}
    p = os.path.join(DATA, "funding_full")
    for f in os.listdir(p):
        out[f[:-5]] = json.load(open(os.path.join(p, f)))  # [[t, rate], ...] ascending
    return out


def load_sectors():
    raw = json.load(open(os.path.join(DATA, "sectors.json")))
    skip = {"Crypto", "Alpha"}
    return {s: [x for x in v if x not in skip] for s, v in raw.items()}


def avg_qv(d, i, n=7):
    seg = d[max(0, i - n + 1):i + 1]
    return sum(k[5] for k in seg) / len(seg) if seg else 0.0


# ----------------------------------------------------------------------------- outcomes
def fwd_daily(d, i, h):
    """Return from next day's open to close h days after the signal day; None if not available."""
    if i + h >= len(d):
        return None
    return d[i + h][4] / d[i + 1][1] - 1


def new_high(d, i, h, peak):
    return any(d[j][2] > peak for j in range(i + 1, min(i + h + 1, len(d))))


def market_medians(daily, horizons):
    """{h: {day_ts: median forward return of liquid perps}} computed on every day."""
    acc = {h: {} for h in horizons}
    for d in daily.values():
        for i in range(7, len(d) - 1):
            if avg_qv(d, i) < LIQ_FLOOR:
                continue
            for h in horizons:
                r = fwd_daily(d, i, h)
                if r is not None:
                    acc[h].setdefault(d[i][0], []).append(r)
    return {h: {t: statistics.median(v) for t, v in m.items() if len(v) >= 5} for h, m in acc.items()}


# ----------------------------------------------------------------------------- statistics
def week(t):
    return t // (7 * DAY)


def clustered(rows, key):
    """rows: dicts with 't' and key. Returns (n, mean, weekly-clustered t, 95% bootstrap CI of mean)."""
    vals = [(r["t"], r[key]) for r in rows if r.get(key) is not None]
    n = len(vals)
    if n < 2:
        return n, (vals[0][1] if vals else float("nan")), float("nan"), (float("nan"), float("nan"))
    mean = sum(v for _, v in vals) / n
    by_w = {}
    for t, v in vals:
        by_w.setdefault(week(t), []).append(v - mean)
    g = len(by_w)
    se2 = sum(sum(x) ** 2 for x in by_w.values()) / n ** 2 * (g / max(g - 1, 1))
    tstat = mean / math.sqrt(se2) if se2 > 0 else float("nan")
    # cluster bootstrap
    weeks = list({week(t) for t, _ in vals})
    groups = {}
    for t, v in vals:
        groups.setdefault(week(t), []).append(v)
    rnd = random.Random(7)
    means = []
    for _ in range(600):
        s, c = 0.0, 0
        for _ in range(len(weeks)):
            gvals = groups[weeks[rnd.randrange(len(weeks))]]
            s += sum(gvals)
            c += len(gvals)
        means.append(s / c)
    means.sort()
    return n, mean, tstat, (means[15], means[584])


def diff_test(a, b, key):
    """Mean(a) - mean(b) with weekly-cluster bootstrap CI (a, b disjoint subsets)."""
    va = [(r["t"], r[key]) for r in a if r.get(key) is not None]
    vb = [(r["t"], r[key]) for r in b if r.get(key) is not None]
    if len(va) < 2 or len(vb) < 2:
        return float("nan"), (float("nan"), float("nan")), float("nan")
    ga, gb = {}, {}
    for t, v in va:
        ga.setdefault(week(t), []).append(v)
    for t, v in vb:
        gb.setdefault(week(t), []).append(v)
    weeks = sorted(set(ga) | set(gb))
    point = sum(v for _, v in va) / len(va) - sum(v for _, v in vb) / len(vb)
    rnd = random.Random(11)
    diffs = []
    for _ in range(600):
        sa = ca = sb = cb = 0
        for _ in range(len(weeks)):
            w = weeks[rnd.randrange(len(weeks))]
            x, y = ga.get(w, []), gb.get(w, [])
            sa += sum(x); ca += len(x); sb += sum(y); cb += len(y)
        if ca and cb:
            diffs.append(sa / ca - sb / cb)
    diffs.sort()
    k = len(diffs)
    lo, hi = diffs[int(0.025 * k)], diffs[int(0.975 * k) - 1]
    sd = statistics.pstdev(diffs) or float("nan")
    return point, (lo, hi), point / sd


def bh_pass(pvals, q=0.10):
    """Benjamini-Hochberg: returns set of indices that pass at FDR q."""
    order = sorted(range(len(pvals)), key=lambda i: pvals[i])
    m, passed = len(pvals), set()
    cut = 0
    for rank, i in enumerate(order, 1):
        if pvals[i] <= q * rank / m:
            cut = rank
    for rank, i in enumerate(order, 1):
        if rank <= cut:
            passed.add(i)
    return passed


def p_from_z(z):
    if z != z:
        return 1.0
    return math.erfc(abs(z) / math.sqrt(2))


def pct(x):
    return "   n/a" if x is None or x != x else f"{x*100:+6.1f}%"


def spot_symbol(perp):
    return re.sub(r"^(1000000|1000|1M)", "", perp)
