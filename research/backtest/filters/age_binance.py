"""
Step A (+ D): replicate the listing-age effect on the Binance perp universe.

Why Binance: its download covers delisted perps (survivorship-free) and symbols.json gives the true
onboard date, so age is not truncated at the 2021-01-01 data start the way Bitget age is.

Signals: same definitions as the Bitget run (stale_bt.exhausted_signals / stale_bt.signals with the
same parameters), liquidity floor $10M (native Binance volumes, VOL_SCALE = 1).
Metric: ex30 = 30-day return minus the liquid-market median over the same window (negative = fell more).
Controls: pump60 (run-up over days i-60..i-1) and log 7d quote volume, as in control_test.py.

Output: age_binance_results.txt and age_binance_rows.json (rows reused by later steps).
"""
import json
import math
import os
import sys

import numpy as np

import common as C
import stale_bt
import track2_fade as T

H = T.H
AGE_CUT = 378
PERS = ("IS", "OOS", "HOLD")
OUT = os.path.join(C.HERE, "age_binance_results.txt")
ROWS = os.path.join(C.HERE, "age_binance_rows.json")


def load_onboard():
    meta = json.load(open(os.path.join(C.DATA, "symbols.json")))
    return {m["symbol"]: m.get("onboard") or 0 for m in meta}


def build_rows():
    daily = {}
    for f in os.listdir(os.path.join(C.DATA, "daily")):
        d = C._rows(json.load(open(os.path.join(C.DATA, "daily", f))))
        if len(d) > 120:
            daily[f[:-5]] = d
    mkt = C.market_medians(daily, H)
    onboard = load_onboard()
    rows = []
    for sym, d in daily.items():
        if sym == "BTCUSDT":
            continue
        sigs = [("exhausted", i, pk) for i, pk, _ in stale_bt.exhausted_signals(d)]
        sigs += [("stalled", i, pk) for i, pk, _ in stale_bt.signals(d, 1.0, 7, 0.3, 21)]
        ob = onboard.get(sym) or 0
        for kind, i, peak in sigs:
            t = d[i][0]
            r = {"sym": sym, "kind": kind, "t": t, "per": C.period(t)}
            for h in H:
                f = C.fwd_daily(d, i, h)
                m = mkt[h].get(t)
                r[f"ret{h}"] = f
                r[f"ex{h}"] = None if f is None or m is None else f - m
                r[f"nh{h}"] = None if f is None else C.new_high(d, i, h, peak)
            closes = [d[k][4] for k in range(max(0, i - 60), i) if d[k][4] > 0]
            r["pump60"] = (max(closes) / min(closes) - 1) if len(closes) >= 40 else None
            r["liq"] = C.avg_qv(d, i)
            # true age from onboardDate; fall back to first candle if the date is missing
            r["age"] = (t - ob) / C.DAY if ob > 0 else (t - d[0][0]) / C.DAY
            r["age_src"] = "onboard" if ob > 0 else "first_candle"
            # positive = the data starts this many days AFTER the listing (age would be understated)
            r["first_candle_gap_days"] = (d[0][0] - ob) / C.DAY if ob > 0 else None
            r["truncated"] = r["first_candle_gap_days"] is not None and r["first_candle_gap_days"] > 7
            rows.append(r)
    return rows


def mean(v):
    return sum(v) / len(v) if v else None


def raw_table(rows, kind, key, out):
    print(f"\n=== {kind} / {key}: raw mean, age>=378 vs <378 (negative = old coins fall more)", file=out)
    for per in PERS:
        c = [r for r in rows if r["kind"] == kind and r["per"] == per and r.get(key) is not None]
        old = [r[key] for r in c if r["age"] >= AGE_CUT]
        new = [r[key] for r in c if r["age"] < AGE_CUT]
        if old and new:
            print(f"  {per:4s} >=378 {mean(old) * 100:+6.1f}% (n {len(old):4d})  <378 {mean(new) * 100:+6.1f}% (n {len(new):4d})"
                  f"  gap {(mean(old) - mean(new)) * 100:+6.1f} pp", file=out)
        else:
            print(f"  {per:4s} n/a", file=out)


def ols(rows, kind, out, key="ex30"):
    print(f"\n=== {kind}: OLS {key} ~ old + log1p(pump60) + log(size), HC1 SE", file=out)
    for per in PERS:
        s = [r for r in rows if r["kind"] == kind and r["per"] == per and r.get(key) is not None
             and r.get("pump60") is not None and r.get("liq") and r["liq"] > 0]
        if len(s) < 30:
            print(f"  {per}: n={len(s)} too few", file=out)
            continue
        y = np.array([r[key] for r in s])
        X = np.array([[1.0, float(r["age"] >= AGE_CUT), math.log1p(r["pump60"]), math.log(r["liq"])] for r in s])
        XtX = np.linalg.inv(X.T @ X)
        beta = XtX @ X.T @ y
        e = y - X @ beta
        n, k = X.shape
        V = XtX @ ((X * e[:, None] ** 2).T @ X) @ XtX * n / (n - k)
        t = beta[1] / math.sqrt(V[1, 1])
        print(f"  {per:4s} n={n:4d}  old coef {beta[1] * 100:+6.1f} pp  t={t:+5.2f}", file=out)


def main():
    if "--cached" in sys.argv and os.path.exists(ROWS):
        rows = json.load(open(ROWS))
    else:
        rows = build_rows()
        json.dump(rows, open(ROWS, "w"))
    T.add_under(rows)
    src = {}
    for r in rows:
        src[r["age_src"]] = src.get(r["age_src"], 0) + 1
    with open(OUT, "w", encoding="utf-8") as out:
        print(f"Binance signals: {len(rows)}  by age source: {src}", file=out)
        print(f"Signals whose age is truncated (data starts >7d after listing): "
              f"{sum(r['truncated'] for r in rows)} of {len(rows)}; coins: "
              f"{len({r['sym'] for r in rows if r['truncated']})}", file=out)
        for kind in ("stalled", "exhausted"):
            raw_table(rows, kind, "ex30", out)
            raw_table(rows, kind, "under30", out)
            ols(rows, kind, out)
    print(open(OUT, encoding="utf-8").read())


if __name__ == "__main__":
    main()
