"""
Long-horizon check on DAILY perp candles (academic evidence: momentum 1-4 weeks, reversal ~1 month+).
Entry: OPEN of day (event + wait_d) if no daily high above the event-day high in between.
Hold: hold_d days, exit at close; optional stop at signal_high * (1+stop_pct) checked on daily highs
(conservative: a daily high touching the stop exits at the stop; gap opens above fill at open).
Costs: COST_SIDE per side + approximate funding 0 (funding is analysed on the hourly set).
Also reports % of trades whose max adverse excursion would liquidate 2x/3x/5x isolated shorts.
"""
import itertools
import json
import os
import statistics
import time

import engine as E

SPLIT_MS = 1704067200000


def load(pump_pct):
    cands = json.load(open(os.path.join(E.DATA, "event_candidates.json")))
    by_sym = {}
    for c in cands:
        by_sym.setdefault(c["symbol"], []).append(c["day_open"])
    out = []
    for sym, days in by_sym.items():
        d = json.load(open(os.path.join(E.DATA, "daily", f"{sym}.json")))
        idx = {int(k[0]): i for i, k in enumerate(d)}
        last = None
        for d0 in sorted(days):
            i = idx[d0]
            pc, c = float(d[i - 1][4]), float(d[i][4])
            pct = (c / pc - 1) * 100
            if pct < pump_pct or float(d[i][7]) < 1e6:
                continue
            if i >= 2 and (float(d[i - 1][4]) / float(d[i - 2][4]) - 1) * 100 >= pump_pct:
                continue
            if last is not None and d0 - last < 7 * E.DAY_MS:
                continue
            last = d0
            out.append((sym, d0, i, d, pct))
    return out


def trade(ev, wait_d, hold_d, stop_pct):
    sym, d0, i, d, pct = ev
    sig_high = float(d[i][2])
    ie = i + wait_d
    ix = ie + hold_d - 1
    if ix >= len(d) or d[ix][6] > time.time() * 1000:
        return None
    if any(float(d[j][2]) > sig_high for j in range(i + 1, ie)):
        return None
    entry = float(d[ie][1])
    stop = sig_high * (1 + stop_pct / 100) if stop_pct is not None else None
    if stop is not None and stop <= entry:
        stop = entry * 1.05
    mae, exit_p = 0.0, None
    for j in range(ie, ix + 1):
        o, h = float(d[j][1]), float(d[j][2])
        mae = max(mae, (h - entry) / entry)
        if stop and h >= stop:
            exit_p = max(o, stop) if j > ie else stop
            break
    if exit_p is None:
        exit_p = float(d[ix][4])
    net = (entry - exit_p) / entry - 2 * E.COST_SIDE
    return {"net": net, "mae": mae, "funding": 0.0, "day": d0, "symbol": sym}


def main():
    for pump in (30.0, 50.0):
        evs = load(pump)
        print(f"\n##### pump>={pump}%  events={len(evs)}")
        for wait_d, hold_d, stop_pct in itertools.product([1, 3, 7], [7, 14, 30, 60], [None, 0.0, 20.0]):
            ts = [t for t in (trade(e, wait_d, hold_d, stop_pct) for e in evs) if t]
            isr = [t for t in ts if t["day"] < SPLIT_MS]
            oos = [t for t in ts if t["day"] >= SPLIT_MS]
            liq = {lv: sum(t["mae"] >= 1 / lv for t in ts) / len(ts) if ts else 0 for lv in (2, 3, 5)}
            print(f"wait={wait_d}d hold={hold_d:2d}d stop={stop_pct}  liq2x={liq[2]*100:4.1f}% liq3x={liq[3]*100:4.1f}% liq5x={liq[5]*100:4.1f}%")
            print(f"   IS : {E.fmt(E.summarize(isr))}")
            ci = E.bootstrap_ci(oos)
            print(f"   OOS: {E.fmt(E.summarize(oos))} CI95[{ci[0]*100:+.2f}%,{ci[1]*100:+.2f}%]")


if __name__ == "__main__":
    main()
