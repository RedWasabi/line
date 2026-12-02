"""
"Risen for weeks, stalled, still elevated" monitor filter — does it predict a decline?

Signal on closed day i (only data up to i is used):
  base  = lowest close in [i-90, i-MIN_AGE]          (the level the rise started from)
  peak  = highest high after base up to i           (rise = peak/base - 1 >= RISE)
  stall = days since peak >= STALL                   (no new high)
  calm  = no daily close-to-close >= +20% in the last STALL days (no more pumping)
  keep  = close still >= base * (1 + KEEP)           (has not gone back to where it started)
  aged  = first close >= base*1.3 happened >= MIN_AGE days ago (elevated for weeks)
  liquid: 7-day average quote volume >= $10M (perps)
One signal per symbol per 30 days.

Measured: price change from next open to close after H days (negative = fell), share that fell,
share that made a new high above the peak within H (another wave), versus a liquidity-matched
baseline of all symbols sampled weekly over the same period (alts drift down on their own).
"""
import json
import os
import statistics
import sys

DATA = os.path.join(os.path.dirname(__file__), "data", "daily")
SPLIT = 1704067200000  # 2024-01-01
DAY = 86_400_000
HORIZONS = (14, 30, 60)
VOL_SCALE = 1.0  # multiply all USD volume floors (Bitget volumes are smaller than Binance)


def load_all():
    out = {}
    for f in os.listdir(DATA):
        d = json.load(open(os.path.join(DATA, f)))
        if len(d) > 120:
            out[f[:-5]] = [(int(k[0]), float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[7])) for k in d]
    return out


def fwd(d, i, h, peak):
    if i + h >= len(d):
        return None
    entry = d[i + 1][1]
    chg = d[i + h][4] / entry - 1
    newhigh = any(d[j][2] > peak for j in range(i + 1, i + h + 1)) if peak else False
    return chg, newhigh


def signals(d, rise, stall, keep, min_age):
    out, last = [], -10**9
    for i in range(95, len(d) - 1):
        if d[i][0] - last < 30 * DAY:
            continue
        if sum(k[5] for k in d[i - 6:i + 1]) / 7 < 10e6 * VOL_SCALE:
            continue
        win = range(i - 90, i - min_age + 1)
        b = min(win, key=lambda j: d[j][4])
        base = d[b][4]
        if base <= 0:
            continue
        p = max(range(b + 1, i + 1), key=lambda j: d[j][2])
        peak = d[p][2]
        if peak / base - 1 < rise or i - p < stall:
            continue
        c = d[i][4]
        if c < base * (1 + keep):
            continue
        if any(d[j][4] / d[j - 1][4] - 1 >= 0.20 for j in range(i - stall + 1, i + 1)):
            continue
        first = next((j for j in range(b + 1, i + 1) if d[j][4] >= base * 1.3), None)
        if first is None or i - first < min_age:
            continue
        out.append((i, peak, (c - base) / (peak - base)))
        last = d[i][0]
    return out


def stats(rows):
    if not rows:
        return "n=0"
    ch = [r[0] for r in rows]
    nh = sum(r[1] for r in rows) / len(rows)
    return (f"n={len(ch):4d} median {statistics.median(ch)*100:+6.1f}% mean {statistics.mean(ch)*100:+6.1f}% "
            f"fell {sum(c < 0 for c in ch)/len(ch)*100:4.0f}% fell>20% {sum(c < -0.2 for c in ch)/len(ch)*100:4.0f}% "
            f"newhigh {nh*100:4.0f}%")


def exhausted_signals(d, pump=0.30, pullback=0.175, retention=0.60, watch=14):
    """First close within `watch` days of a +30% day that is >=17.5% under the running peak and
    keeps <=60% of the pump (same rule as the live monitor). One per symbol per 30 days."""
    out, last = [], -10**9
    for p in range(10, len(d) - 2):
        if d[p][4] / d[p - 1][4] - 1 < pump or d[p - 1][4] / d[p - 2][4] - 1 >= pump:
            continue
        if sum(k[5] for k in d[p - 7:p]) / 7 < 10e6 * VOL_SCALE or d[p][5] < 50e6 * VOL_SCALE or d[p][0] - last < 30 * DAY:
            continue
        pre, sig = d[p - 1][4], d[p][2]
        peak = sig
        for i in range(p + 1, min(p + watch + 1, len(d) - 1)):
            peak = max(peak, d[i][2])
            c = d[i][4]
            if c <= peak * (1 - pullback) and (c - pre) / (sig - pre) <= retention:
                out.append((i, peak, None))
                last = d[i][0]
                break
    return out


def main():
    data = load_all()
    print(f"symbols={len(data)}")
    if "--exhausted" in sys.argv:
        res = {h: {"is": [], "oos": []} for h in HORIZONS}
        for d in data.values():
            for i, peak, _ in exhausted_signals(d):
                for h in HORIZONS:
                    r = fwd(d, i, h, peak)
                    if r:
                        res[h]["is" if d[i][0] < SPLIT else "oos"].append(r)
        print("\n=== EXHAUSTED after +30% pump (liquid tier)")
        for h in HORIZONS:
            print(f"H={h:2d}d IS  {stats(res[h]['is'])}")
            print(f"H={h:2d}d OOS {stats(res[h]['oos'])}")
        return
    # baseline: every liquid symbol, sampled every 7 days
    base = {h: {"is": [], "oos": []} for h in HORIZONS}
    for d in data.values():
        for i in range(95, len(d) - 1, 7):
            if sum(k[5] for k in d[i - 6:i + 1]) / 7 < 10e6:
                continue
            for h in HORIZONS:
                r = fwd(d, i, h, None)
                if r:
                    base[h]["is" if d[i][0] < SPLIT else "oos"].append(r)
    print("\n=== BASELINE (all liquid perps, weekly samples)")
    for h in HORIZONS:
        print(f"H={h:2d}d IS  {stats(base[h]['is'])}")
        print(f"H={h:2d}d OOS {stats(base[h]['oos'])}")

    grid = [(rise, stall, keep, age) for rise in (0.5, 1.0) for stall in (7, 14) for keep in (0.3, 0.5)
            for age in (21, 28)]
    for rise, stall, keep, age in grid:
        res = {h: {"is": [], "oos": []} for h in HORIZONS}
        for d in data.values():
            for i, peak, ret in signals(d, rise, stall, keep, age):
                for h in HORIZONS:
                    r = fwd(d, i, h, peak)
                    if r:
                        res[h]["is" if d[i][0] < SPLIT else "oos"].append(r)
        print(f"\n=== rise>={rise*100:.0f}% stall>={stall}d keep>={keep*100:.0f}% aged>={age}d")
        for h in HORIZONS:
            print(f"H={h:2d}d IS  {stats(res[h]['is'])}")
            print(f"H={h:2d}d OOS {stats(res[h]['oos'])}")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
