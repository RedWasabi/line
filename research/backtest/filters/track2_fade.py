"""
Track 2: which filters make the daily Fade Watch lists (exhausted / stalled) better?

Signals = stale_bt.exhausted_signals and stale_bt.signals(rise=1.0, stall=7, keep=0.3, age=21)
(the exact live rules). For each signal the point-in-time features in features.py are computed,
then each filter is tested as "keep only this subset" vs "the rest".

Thresholds: terciles of the feature measured on IS signals only (pre-registered procedure).
Primary outcome: 30-day excess return (coin minus liquid-market median). Also 60d, % fell, % new high.
Pass: subset - rest excess is negative in IS and OOS, OOS bootstrap CI below 0, BH (FDR 10%)
over all OOS tests. Placebo filters (random thirds) are included to check the bar is not loose.
Writes rows to track2_rows.json for combine.py.
"""
import hashlib
import json
import os
import sys

import common as C
import features as F
import stale_bt

H = (14, 30, 60)
OUT = os.path.join(C.HERE, "track2_rows.json")


def build_rows():
    daily = C.load_daily()
    spot = C.load_spot()
    fund = C.load_funding()
    sectors = C.load_sectors()
    btc_rows = daily["BTCUSDT"]
    btc = (btc_rows, {r[0]: j for j, r in enumerate(btc_rows)})
    btc_by_t = {r[0]: r[4] for r in btc_rows}
    mkt = C.market_medians(daily, H)

    pumps = {}
    for s, d in daily.items():
        for j in range(1, len(d)):
            if d[j - 1][4] > 0 and d[j][4] / d[j - 1][4] - 1 >= 0.30 and C.avg_qv(d, j) >= 5e6:
                for tag in sectors.get(s) or []:
                    pumps.setdefault(tag, []).append((s, d[j][0]))

    rows = []
    for sym, d in daily.items():
        if sym == "BTCUSDT":
            continue
        sigs = [("exhausted", i, pk) for i, pk, _ in stale_bt.exhausted_signals(d)]
        sigs += [("stalled", i, pk) for i, pk, _ in stale_bt.signals(d, 1.0, 7, 0.3, 21)]
        for kind, i, peak in sigs:
            t = d[i][0]
            r = {"sym": sym, "kind": kind, "t": t, "per": C.period(t)}
            for h in H:
                f = C.fwd_daily(d, i, h)
                m = mkt[h].get(t)
                r[f"ret{h}"] = f
                r[f"ex{h}"] = None if f is None or m is None else f - m
                r[f"nh{h}"] = None if f is None else C.new_high(d, i, h, peak)
            sma, b30 = F.btc_regime(btc, t)
            r.update({
                "trades7": F.trades7(d, i),
                "whale": F.whale_ratio(d, i),
                "sell7": F.sell_share7(d, i),
                "spot_share": F.spot_share(d, i, spot.get(sym)),
                "age": F.age_days(d, i),
                "fund7": F.funding_mean(fund.get(sym), d[i][0] + C.DAY - 1),
                "rs7": F.rel_strength(d, i, btc_by_t, 7),
                "rs30": F.rel_strength(d, i, btc_by_t, 30),
                "btc_sma50": sma, "btc30": b30,
                "dd_peak": F.drawdown_from_peak(d, i),
                "failed_rally": F.failed_rally(d, i),
                "sector_heat": F.sector_heat(sym, t, sectors, pumps),
                "liq": C.avg_qv(d, i),
                "placebo": int(hashlib.md5(f"{sym}{t}".encode()).hexdigest(), 16) % 3,
            })
            rows.append(r)
    return rows


CONT = ["trades7", "whale", "sell7", "spot_share", "age", "fund7", "rs7", "rs30",
        "btc_sma50", "btc30", "dd_peak", "liq", "sector_heat"]
LABEL = {"trades7": "A1 trades/day", "whale": "A2 whale trade size", "sell7": "Tier1 taker sell",
         "spot_share": "A3/A4 spot/perp vol", "age": "A5/B4 listing age", "fund7": "B2 funding 7d",
         "rs7": "B5 RS vs BTC 7d", "rs30": "B5 RS vs BTC 30d", "btc_sma50": "B6 BTC vs SMA50",
         "btc30": "B6 BTC 30d", "dd_peak": "B1 depth from peak", "liq": "C3 volume tier",
         "sector_heat": "B7 sector heat", "failed_rally": "B3 failed rally", "has_spot": "A3 has spot",
         "placebo": "PLACEBO"}


def tests_for(rows):
    """[(name, predicate)] built from IS terciles."""
    out = []
    isr = [r for r in rows if r["per"] == "IS"]
    for f in CONT:
        vals = sorted(r[f] for r in isr if r[f] is not None)
        if len(vals) < 30:
            continue
        lo, hi = vals[len(vals) // 3], vals[2 * len(vals) // 3]
        if hi <= vals[0]:      # heavily tied at the minimum (e.g. sector heat = 0) -> use "> min"
            out.append((f"{LABEL[f]} > {vals[0]:.4g}", f, lambda r, f=f, m=vals[0]: r[f] is not None and r[f] > m))
            continue
        out.append((f"{LABEL[f]} low (<= {lo:.4g})", f, lambda r, f=f, lo=lo: r[f] is not None and r[f] <= lo))
        out.append((f"{LABEL[f]} high (>= {hi:.4g})", f, lambda r, f=f, hi=hi: r[f] is not None and r[f] >= hi))
    out.append(("B3 failed rally = yes", "failed_rally", lambda r: r["failed_rally"]))
    out.append(("A3 has spot market", "has_spot", lambda r: r["spot_share"] is not None))
    out.append(("A3 no spot market", "has_spot", lambda r: r["spot_share"] is None))
    for k in range(3):
        out.append((f"PLACEBO third {k}", "placebo", lambda r, k=k: r["placebo"] == k))
    return out


def evaluate(rows, name_kind, key="ex30", out=sys.stdout):
    res = []
    tests = tests_for(rows)
    for name, feat, pred in tests:
        line = {"name": name, "feat": feat}
        for per in ("IS", "OOS"):
            pr = [r for r in rows if r["per"] == per]
            a = [r for r in pr if pred(r)]
            b = [r for r in pr if not pred(r)]
            diff, ci, z = C.diff_test(a, b, key)
            line[per] = {"n": len(a), "diff": diff, "ci": ci, "z": z,
                         "fell": _fell(a, "ret30"), "nh": _rate(a, "nh30")}
        res.append(line)
    pv = [C.p_from_z(l["OOS"]["z"]) for l in res]
    bh = C.bh_pass(pv)
    print(f"\n######## {name_kind}: n IS={sum(r['per']=='IS' for r in rows)} OOS={sum(r['per']=='OOS' for r in rows)}"
          f" HOLD={sum(r['per']=='HOLD' for r in rows)}   metric={key} (subset minus rest; negative = falls more)", file=out)
    for k, l in enumerate(res):
        i_, o_ = l["IS"], l["OOS"]
        ok = (i_["diff"] < 0 and o_["diff"] < 0 and o_["ci"][1] < 0 and k in bh and o_["n"] >= 100 and i_["n"] >= 30)
        l["pass"] = ok
        print(f"{'PASS' if ok else '    '} {l['name']:<38} IS n={i_['n']:4d} d={C.pct(i_['diff'])} z={i_['z']:+5.1f} | "
              f"OOS n={o_['n']:4d} d={C.pct(o_['diff'])} CI[{C.pct(o_['ci'][0])},{C.pct(o_['ci'][1])}] z={o_['z']:+5.1f} "
              f"fell30 {o_['fell']}  newhigh30 {o_['nh']}", file=out)
    return res


def _fell(rows, key):
    v = [r[key] for r in rows if r.get(key) is not None]
    return f"{sum(x < 0 for x in v) / len(v) * 100:3.0f}%" if v else " n/a"


def _rate(rows, key):
    v = [r[key] for r in rows if r.get(key) is not None]
    return f"{sum(v) / len(v) * 100:3.0f}%" if v else " n/a"


def baseline_summary(rows, out=sys.stdout):
    for kind in ("exhausted", "stalled"):
        for per in ("IS", "OOS", "HOLD"):
            rr = [r for r in rows if r["kind"] == kind and r["per"] == per]
            for h in H:
                n, mean, t, ci = C.clustered(rr, f"ex{h}")
                print(f"{kind:9s} {per:4s} H={h:2d} n={n:4d} excess mean {C.pct(mean)} t={t:+5.1f} "
                      f"CI[{C.pct(ci[0])},{C.pct(ci[1])}] fell {_fell(rr, f'ret{h}')} newhigh {_rate(rr, f'nh{h}')}", file=out)


def add_under(rows):
    """under{h} = 1 if the coin did worse than the liquid-market median (robust to squeeze outliers)."""
    for r in rows:
        for h in H:
            e = r.get(f"ex{h}")
            r[f"under{h}"] = None if e is None else (-1.0 if e < 0 else 0.0)  # negated: more negative diff = more coins worse than market
    return rows


def median_summary(rows, out):
    import statistics as S
    for kind in ("exhausted", "stalled"):
        for per in ("IS", "OOS", "HOLD"):
            for h in H:
                v = [r[f"ex{h}"] for r in rows if r["kind"] == kind and r["per"] == per and r[f"ex{h}"] is not None]
                if v:
                    print(f"{kind:9s} {per:4s} H={h:2d} n={len(v):4d} median excess {C.pct(S.median(v))} "
                          f"worse-than-market {sum(x < 0 for x in v) / len(v) * 100:3.0f}%", file=out)


def main():
    if "--cached" in sys.argv and os.path.exists(OUT):
        rows = json.load(open(OUT))
    else:
        rows = build_rows()
        json.dump(rows, open(OUT, "w"))
    add_under(rows)
    with open(os.path.join(C.HERE, "track2_results.txt"), "w", encoding="utf-8") as out:
        print("=== Unfiltered lists: mean excess return vs liquid-market median", file=out)
        baseline_summary(rows, out)
        print("\n=== Unfiltered lists: median excess / share worse than market", file=out)
        median_summary(rows, out)
        for kind in ("exhausted", "stalled"):
            for key in ("under30", "under60", "ex30", "ex60"):
                evaluate([r for r in rows if r["kind"] == kind], kind, key, out)
    print(open(os.path.join(C.HERE, "track2_results.txt"), encoding="utf-8").read())


if __name__ == "__main__":
    main()
