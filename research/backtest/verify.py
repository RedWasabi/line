"""
Verification / stress tests for candidate rules on the LIQUID universe
(pump >= 30%, pump-day perp volume >= $50M, 7d pre-pump avg >= $10M).

Checks per candidate:
  A. IS vs OOS (2024+) summary + bootstrap CI
  B. Costs doubled (0.3% per side)
  C. Per-year breakdown
  D. Clustering: average trades per calendar week -> t-stat on weekly means (pumps cluster in alt-seasons)
  E. Concentration: drop the 5 best symbols
  F. Where do losses come from? share of losing $ from events with >=2 later waves
  G. Leverage reality: % of trades whose MAE would liquidate isolated 2x / 3x / 5x
  H. Max concurrent open positions
"""
import statistics
import sys

import engine as E
import strategies as S
import waves as W

SPLIT_MS = 1704067200000


def weekly_t(trades):
    wk = {}
    for t in trades:
        wk.setdefault(t["day"] // (7 * E.DAY_MS), []).append(t["net"])
    m = [statistics.mean(v) for v in wk.values()]
    if len(m) < 3:
        return float("nan"), len(m)
    sd = statistics.pstdev(m)
    return (statistics.mean(m) / (sd / len(m) ** 0.5) if sd else 0.0), len(m)


def max_concurrent(trades):
    ev = []
    for t in trades:
        start = t["day"] + E.DAY_MS + t["entry_delay_h"] * E.HOUR_MS
        ev += [(start, 1), (start + t["hold_h"] * E.HOUR_MS, -1)]
    cur = best = 0
    for _, d in sorted(ev):
        cur += d
        best = max(best, cur)
    return best


def check(name, fn, ctxs, waves_by_key):
    trades = [t for t in (fn(c) for c in ctxs) if t]
    is_t = [t for t in trades if t["day"] < SPLIT_MS]
    oos = [t for t in trades if t["day"] >= SPLIT_MS]
    print(f"\n================ {name}")
    print(f"A  IS : {E.fmt(E.summarize(is_t))}")
    lo, hi = E.bootstrap_ci(oos)
    print(f"A  OOS: {E.fmt(E.summarize(oos))} CI95[{lo*100:+.2f}%,{hi*100:+.2f}%]")
    dbl = [dict(t, net=t["net"] - 2 * E.COST_SIDE) for t in trades]
    print(f"B  costs x2 (all): {E.fmt(E.summarize(dbl))}")
    years = sorted({t["year"] for t in trades})
    print("C  per year: " + " | ".join(
        f"{y}: n{len(ys)} {statistics.mean(t['net'] for t in ys)*100:+.1f}%"
        for y in years for ys in [[t for t in trades if t['year'] == y]]))
    wt, nw = weekly_t(trades)
    print(f"D  weekly-clustered t = {wt:+.2f} over {nw} weeks (trade-level t = {E.summarize(trades)['t']:+.2f})")
    by_sym = {}
    for t in trades:
        by_sym[t["symbol"]] = by_sym.get(t["symbol"], 0) + t["net"]
    top5 = sorted(by_sym, key=by_sym.get, reverse=True)[:5]
    rest = [t for t in trades if t["symbol"] not in top5]
    print(f"E  without top-5 symbols {top5}: {E.fmt(E.summarize(rest))}")
    loss = [t for t in trades if t["net"] < 0]
    mw_loss = sum(-t["net"] for t in loss if waves_by_key.get((t["symbol"], t["day"]), 0) >= 2)
    tot_loss = sum(-t["net"] for t in loss) or 1
    print(f"F  losses from events with >=2 later waves: {mw_loss/tot_loss*100:.0f}% of total loss "
          f"({sum(waves_by_key.get((t['symbol'], t['day']), 0) >= 2 for t in loss)}/{len(loss)} losing trades)")
    liq = {lv: sum(t['mae'] >= 1 / lv for t in trades) / len(trades) * 100 for lv in (2, 3, 5)}
    print(f"G  MAE would liquidate isolated 2x: {liq[2]:.1f}%  3x: {liq[3]:.1f}%  5x: {liq[5]:.1f}%")
    print(f"H  max concurrent positions: {max_concurrent(trades)}")
    return trades


def main():
    pump = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    evs = E.load_events(pump_pct=pump, min_qvol=50e6, min_base_qvol=10e6)
    ctxs = [E.Ctx(e) for e in evs]
    ctxs = [c for c in ctxs if c.i_sig and c.i_sig >= 50 and c.i_sig + 168 < len(c.b)]
    waves_by_key = {(c.ev.symbol, c.ev.day_open): W.count_waves(c)[0] for c in ctxs}
    print(f"LIQUID universe pump>={pump}%: {len(ctxs)} events")

    cands = [
        ("Immediate short (no stop) — reference", lambda c: S.immediate(c)),
        ("Naive: wait1d, stop signal_high, target pre_close", lambda c: S.wait_days(c, 1, "signal_high", "pre_close")),
        ("zip_v2 quiet48 RR1.5", lambda c: S.zip_v2(c, quiet_h=48, min_rr=1.5)),
        ("zip_v2 quiet72 RR2.0 (zip defaults)", lambda c: S.zip_v2(c, quiet_h=72, min_rr=2.0)),
        ("deep_flush (a-priori from wave study)", lambda c: S.deep_flush(c)),
        ("deep_flush + RR>=1.5", lambda c: S.deep_flush(c, min_rr=1.5)),
        ("deep_flush no target (7d time exit)", lambda c: S.deep_flush(c, target="none")),
        # Round 2 (after finding the far-stop flaw): local swing stop capped at 15% risk
        ("deep_flush v2: swingcap15", lambda c: S.deep_flush(c, stop="swingcap15")),
        ("deep_flush v2: swingcap15 + RR>=1.5", lambda c: S.deep_flush(c, stop="swingcap15", min_rr=1.5)),
        ("deep_flush v2: swingcap10 + RR>=2", lambda c: S.deep_flush(c, stop="swingcap10", min_rr=2.0)),
    ]
    if len(sys.argv) > 2 and sys.argv[2] == "v2only":
        cands = cands[-3:]
    for name, fn in cands:
        check(name, fn, ctxs, waves_by_key)


if __name__ == "__main__":
    main()
