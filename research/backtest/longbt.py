"""
Long-horizon "they all die eventually" test: short pumped perps, hold 30/60/90 days, small size,
many coins, REAL funding over the whole hold, delistings handled, optional BTC hedge.

Universe : pump day close >= PUMP% vs prev close, pump-day perp vol >= $50M, 7d pre-pump avg >= $10M.
Entries  : day1      -> open of the day after the pump day (signal known at its close)
           exhausted -> first day (within 14d) whose CLOSE is >= 17.5% below the running peak AND
                        retains <= 60% of the pump (pre-close..pump-high); enter next day's open
Stops    : none | pk20/pk50/pk100 = running peak at entry * 1.2/1.5/2.0 (checked on daily highs,
           gap fills at open). Delisted contract -> closed at its last daily close.
Hedge    : optional long BTC of equal notional over the same dates.
Portfolio: each trade = fixed fraction f of equity at entry (no leverage); daily mark-to-market.
IS = events before 2024-01-01, OOS = 2024-01-01 onward (each simulated from equity 1.0).
"""
import bisect
import itertools
import json
import os
import statistics
import sys
import time

import engine as E

SPLIT_MS = 1704067200000
FUND_DIR = os.path.join(E.DATA, "funding_full")
NOW_MS = int(time.time() * 1000)


def load_daily(sym, cache={}):
    if sym not in cache:
        cache[sym] = json.load(open(os.path.join(E.DATA, "daily", f"{sym}.json")))
    return cache[sym]


def load_funding(sym, cache={}):
    if sym not in cache:
        p = os.path.join(FUND_DIR, f"{sym}.json")
        rows = json.load(open(p)) if os.path.exists(p) else None
        cache[sym] = (rows, [r[0] for r in rows] if rows else None)
    return cache[sym]


def events(pump, min_qvol=50e6, min_base=10e6):
    cands = json.load(open(os.path.join(E.DATA, "event_candidates.json")))
    by = {}
    for c in cands:
        by.setdefault(c["symbol"], []).append(c["day_open"])
    out = []
    for sym, days in by.items():
        d = load_daily(sym)
        idx = {int(k[0]): i for i, k in enumerate(d)}
        last = None
        for d0 in sorted(days):
            i = idx[d0]
            pc, c = float(d[i - 1][4]), float(d[i][4])
            if (c / pc - 1) * 100 < pump or float(d[i][7]) < min_qvol:
                continue
            pre = [float(d[j][7]) for j in range(max(0, i - 7), i)]
            if not pre or sum(pre) / len(pre) < min_base:
                continue
            if i >= 2 and (pc / float(d[i - 2][4]) - 1) * 100 >= pump:
                continue
            if last is not None and d0 - last < 7 * E.DAY_MS:
                continue
            last = d0
            out.append({"sym": sym, "d0": d0, "i": i, "pre_close": pc, "sig_high": float(d[i][2])})
    return out


def entry_index(ev, rule):
    d, i = load_daily(ev["sym"]), ev["i"]
    if rule == "day1":
        return (i + 1, ev["sig_high"]) if i + 1 < len(d) else (None, None)
    span = ev["sig_high"] - ev["pre_close"]
    peak = ev["sig_high"]
    for j in range(i + 1, min(len(d) - 1, i + 15)):
        peak = max(peak, float(d[j][2]))
        c = float(d[j][4])
        if c <= peak * (1 - 0.175) and span > 0 and (c - ev["pre_close"]) / span <= 0.60:
            return j + 1, peak
    return None, None


def trade(ev, rule, hold, stop):
    d = load_daily(ev["sym"])
    ie, peak = entry_index(ev, rule)
    if ie is None or d[ie][0] > NOW_MS:
        return None
    ix_planned = ie + hold - 1
    if ix_planned < len(d) and d[ix_planned][6] > NOW_MS:
        return None  # horizon not finished yet
    entry = float(d[ie][1])
    st = {"none": None, "pk20": peak * 1.2, "pk50": peak * 1.5, "pk100": peak * 2.0}[stop]
    if st is not None and st <= entry:
        st = entry * 1.2
    path, exit_p, reason, ix = [], None, "time", None
    for j in range(ie, min(len(d), ix_planned + 1)):
        o, h, c = float(d[j][1]), float(d[j][2]), float(d[j][4])
        if st and h >= st:
            exit_p, reason, ix = (max(o, st) if j > ie else st), "stop", j
            path.append((int(d[j][0]), exit_p))
            break
        path.append((int(d[j][0]), c))
    if exit_p is None:
        ix = min(len(d) - 1, ix_planned)
        exit_p = float(d[ix][4])
        if ix < ix_planned:
            reason = "delisted"
    t_in, t_out = int(d[ie][0]), int(d[ix][6])
    rows, times = load_funding(ev["sym"])
    if rows is None:
        return None
    a, b = bisect.bisect_right(times, t_in), bisect.bisect_right(times, t_out)
    fund = sum(r[1] for r in rows[a:b])
    btc = load_daily("BTCUSDT")
    bidx = {int(k[0]): n for n, k in enumerate(btc)}
    bi, bx = bidx.get(t_in), bidx.get(int(d[ix][0]))
    btc_ret = (float(btc[bx][4]) / float(btc[bi][1]) - 1) if bi is not None and bx is not None else 0.0
    gross = (entry - exit_p) / entry
    net = gross - 2 * E.COST_SIDE + fund
    # BTC regime known at entry: previous day's close vs its 50-day SMA
    btc_regime_up = None
    if bi is not None and bi >= 51:
        closes = [float(btc[n][4]) for n in range(bi - 50, bi)]
        btc_regime_up = closes[-1] > sum(closes) / 50
    return {"stop_dist": (st / entry - 1) if st else None, "btc_up": btc_regime_up,
            "sym": ev["sym"], "day": ev["d0"], "year": time.gmtime(ev["d0"] / 1000).tm_year,
            "entry": entry, "net": net, "gross": gross, "funding": fund, "reason": reason,
            "net_hedged": net + btc_ret - 2 * 0.0005, "path": path,
            "mae": max(p for _, p in path) / entry - 1 if path else 0.0, "funding_mean": fund}


def portfolio(trades, f, hedged=False, risk=None, f_max=0.05):
    """Daily mark-to-market equity; each trade's notional = f * equity at its entry, or, when
    `risk` is set, notional = min(f_max, risk / stop_distance) * equity (risk-based sizing)."""
    if not trades:
        return None
    events_by_day = {}
    for t in trades:
        events_by_day.setdefault(t["path"][0][0], []).append(t)
    days = sorted({ts for t in trades for ts, _ in t["path"]})
    equity, peak_eq, mdd = 1.0, 1.0, 0.0
    open_pos = []  # [trade, notional, last_mark_price, idx]
    worst_hit = 0.0
    for day in days:
        for t in events_by_day.get(day, []):
            frac = min(f_max, risk / t["stop_dist"]) if risk and t.get("stop_dist") else f
            open_pos.append([t, frac * equity, t["entry"], 0])
        still = []
        for pos in open_pos:
            t, notional, last_p, k = pos
            # advance to this day's mark
            while k < len(t["path"]) and t["path"][k][0] <= day:
                p = t["path"][k][1]
                equity += -notional * (p - last_p) / t["entry"]
                last_p = p
                k += 1
            pos[2], pos[3] = last_p, k
            if k >= len(t["path"]):
                # realise costs + funding (+ hedge) at close
                extra = (t["net"] - t["gross"]) + ((t["net_hedged"] - t["net"]) if hedged else 0.0)
                equity += notional * extra
                worst_hit = min(worst_hit, notional * t["net"] / max(equity, 1e-9))
            else:
                still.append(pos)
        open_pos = still
        peak_eq = max(peak_eq, equity)
        mdd = max(mdd, (peak_eq - equity) / peak_eq if peak_eq > 0 else 1.0)
        if equity <= 0:
            return {"final": 0.0, "mdd": 1.0, "years": 0, "cagr": -1.0, "worst_trade_eq": worst_hit}
    yrs = (days[-1] - days[0]) / (365 * E.DAY_MS)
    return {"final": equity, "mdd": mdd, "years": yrs,
            "cagr": equity ** (1 / yrs) - 1 if yrs > 0.2 and equity > 0 else float("nan"),
            "worst_trade_eq": worst_hit}


def line(ts, key="net"):
    if not ts:
        return "n=0"
    r = [t[key] for t in ts]
    lo, hi = E.bootstrap_ci([{"net": x} for x in r])
    return (f"n={len(r):4d} win={sum(x > 0 for x in r)/len(r)*100:5.1f}% mean={statistics.mean(r)*100:+6.2f}% "
            f"med={statistics.median(r)*100:+6.2f}% worst={min(r)*100:+7.1f}% "
            f"fund={statistics.mean(t['funding'] for t in ts)*100:+6.2f}% CI95[{lo*100:+.1f},{hi*100:+.1f}]")


def main():
    pump = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    evs = events(pump)
    print(f"pump>={pump}% LIQUID events: {len(evs)}  (funding files: {len(os.listdir(FUND_DIR))})")
    results = []
    for rule, hold, stop in itertools.product(["day1", "exhausted"], [30, 60, 90], ["none", "pk20", "pk50", "pk100"]):
        ts = [t for t in (trade(e, rule, hold, stop) for e in evs) if t]
        is_t = [t for t in ts if t["day"] < SPLIT_MS]
        oos = [t for t in ts if t["day"] >= SPLIT_MS]
        print(f"\n--- entry={rule} hold={hold}d stop={stop}  (delisted exits: {sum(t['reason']=='delisted' for t in ts)}, stops: {sum(t['reason']=='stop' for t in ts)})")
        print(f"  IS  short : {line(is_t)}")
        print(f"  OOS short : {line(oos)}")
        print(f"  IS  hedged: {line(is_t, 'net_hedged')}")
        print(f"  OOS hedged: {line(oos, 'net_hedged')}")
        print("  per year  : " + " | ".join(
            f"{y}: {statistics.mean(t['net'] for t in ts if t['year']==y)*100:+.1f}%(n{sum(t['year']==y for t in ts)})"
            for y in sorted({t['year'] for t in ts})))
        for f in (0.01, 0.02):
            for hedged in (False, True):
                pi, po = portfolio(is_t, f, hedged), portfolio(oos, f, hedged)
                if pi and po:
                    print(f"  portfolio f={f:.0%}{' hedged' if hedged else ''}: "
                          f"IS x{pi['final']:.2f} MDD {pi['mdd']*100:4.1f}% | OOS x{po['final']:.2f} MDD {po['mdd']*100:4.1f}% "
                          f"CAGR {po['cagr']*100:+.1f}% worst-trade {po['worst_trade_eq']*100:+.1f}% of equity")
        results.append({"rule": rule, "hold": hold, "stop": stop,
                        "is": [t["net"] for t in is_t], "oos": [t["net"] for t in oos]})
    json.dump(results, open(os.path.join(E.HERE, f"long_results_pump{int(pump)}.json"), "w"))


if __name__ == "__main__":
    main()
