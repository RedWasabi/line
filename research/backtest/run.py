"""
Runs every strategy family over a parameter grid.
Selection discipline: parameters are RANKED on in-sample events (signal before 2024-01-01)
and the chosen configs are then reported on out-of-sample events (2024-01-01 onward).
Usage: python run.py [pump_pct]
"""
import itertools
import json
import os
import sys
import time

import engine as E
import strategies as S

SPLIT_MS = 1704067200000  # 2024-01-01 UTC


def run(events_ctx, fn, **kw):
    out = []
    for c in events_ctx:
        t = fn(c, **kw)
        if t:
            out.append(t)
    return out


def grid():
    g = []
    for stop, tgt in itertools.product(["none", "pct30", "signal_high"], ["none", "half", "pre_close"]):
        g.append(("immediate", S.immediate, dict(stop=stop, target=tgt)))
    for d, stop, tgt in itertools.product([1, 2, 3, 4, 5], ["none", "pct30", "signal_high"], ["none", "half", "pre_close"]):
        g.append((f"wait{d}d", S.wait_days, dict(days=d, stop=stop, target=tgt)))
    for dp, stop in itertools.product([10.0, 14.0, 20.0], ["none", "swing", "signal_high"]):
        g.append(("bot_breakdown", S.bot_breakdown, dict(drop_pct=dp, stop=stop)))
    for q, rr in itertools.product([48, 72], [1.5, 2.0, 3.0]):
        g.append(("zip_v2", S.zip_v2, dict(quiet_h=q, min_rr=rr)))
    for q, lb, sm, st, tgt in itertools.product([24, 48, 72], [8, 12, 24], [0.0, 0.55],
                                                ["swing", "signal_high", "none"], ["none", "half"]):
        g.append(("wait_break", S.wait_then_break,
                  dict(quiet_h=q, lookback=lb, sell_min=sm, stop=st, target=tgt)))
    return g


def main():
    pump = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    min_qvol = float(sys.argv[2]) if len(sys.argv) > 2 else 1e6
    min_base = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
    t0 = time.time()
    evs = E.load_events(pump_pct=pump, min_qvol=min_qvol, min_base_qvol=min_base)
    print(f"liquidity: pump-day vol >= ${min_qvol/1e6:.0f}M, 7d pre-pump avg vol >= ${min_base/1e6:.0f}M")
    ctx = [E.Ctx(e) for e in evs if e.hours]
    ctx = [c for c in ctx if c.i_sig is not None and c.i_sig + 24 * 7 < len(c.b)]
    is_ctx = [c for c in ctx if c.ev.day_open < SPLIT_MS]
    oos_ctx = [c for c in ctx if c.ev.day_open >= SPLIT_MS]
    print(f"pump>={pump}%: {len(ctx)} events (IS {len(is_ctx)}, OOS {len(oos_ctx)}), load {time.time()-t0:.0f}s")

    rows = []
    for name, fn, kw in grid():
        tis, toos = run(is_ctx, fn, **kw), run(oos_ctx, fn, **kw)
        rows.append({"name": name, "kw": kw, "is": E.summarize(tis), "oos": E.summarize(toos),
                     "ci_oos": E.bootstrap_ci(toos) if len(toos) >= 5 else None})

    # Rank by in-sample t-stat with a minimum sample, then show OOS of the same configs
    ok = [r for r in rows if r["is"].get("n", 0) >= 30]
    ok.sort(key=lambda r: r["is"]["t"], reverse=True)
    print("\n=== Top 15 configs by IN-SAMPLE t-stat (n>=30) -> their OUT-OF-SAMPLE result ===")
    for r in ok[:15]:
        print(f"{r['name']:13s} {json.dumps(r['kw'])}")
        print(f"   IS : {E.fmt(r['is'])}")
        ci = r["ci_oos"]
        cis = f" CI95[{ci[0]*100:+.2f}%,{ci[1]*100:+.2f}%]" if ci else ""
        print(f"   OOS: {E.fmt(r['oos'])}{cis}")

    # Stage 2: pre-trade filters on the top-5 in-sample base configs
    fns = {n: f for n, f, _ in grid()}
    print("\n=== Filters on top-5 base configs (ranked IS, shown OOS) ===")
    frows = []
    for r in ok[:5]:
        base = fns[r["name"]]
        for btc_max, fund_min, pump_max in itertools.product([None, 5.0, 0.0], [None, -0.0005, 0.0], [None, 100.0]):
            if btc_max is None and fund_min is None and pump_max is None:
                continue
            f = S.filtered(base, btc_max=btc_max, fund_min=fund_min, pump_max=pump_max, **r["kw"])
            tis, toos = run(is_ctx, f), run(oos_ctx, f)
            frows.append({"name": r["name"], "kw": r["kw"],
                          "filters": {"btc_max": btc_max, "fund_min": fund_min, "pump_max": pump_max},
                          "is": E.summarize(tis), "oos": E.summarize(toos),
                          "ci_oos": E.bootstrap_ci(toos) if len(toos) >= 5 else None})
    fok = [x for x in frows if x["is"].get("n", 0) >= 30]
    fok.sort(key=lambda x: x["is"]["t"], reverse=True)
    for x in fok[:10]:
        print(f"{x['name']:13s} {json.dumps(x['kw'])} {json.dumps(x['filters'])}")
        print(f"   IS : {E.fmt(x['is'])}")
        ci = x["ci_oos"]
        cis = f" CI95[{ci[0]*100:+.2f}%,{ci[1]*100:+.2f}%]" if ci else ""
        print(f"   OOS: {E.fmt(x['oos'])}{cis}")
    rows.extend(frows)

    print("\n=== Baselines (no stop, no target) ===")
    for r in rows:
        if r["kw"].get("stop") == "none" and r["kw"].get("target") in ("none", None) and r["name"] in (
                "immediate", "wait1d", "wait2d", "wait3d", "wait4d", "wait5d"):
            print(f"{r['name']:13s} IS : {E.fmt(r['is'])}")
            print(f"{'':13s} OOS: {E.fmt(r['oos'])}")

    out = os.path.join(E.HERE, f"results_pump{int(pump)}_v{int(min_qvol/1e6)}_b{int(min_base/1e6)}.json")
    json.dump(rows, open(out, "w"), default=str, indent=1)
    print(f"\nsaved {out} ({time.time()-t0:.0f}s)")


if __name__ == "__main__":
    main()
