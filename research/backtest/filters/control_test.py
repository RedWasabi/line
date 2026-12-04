"""
Listing age (>= 378 days) vs excess return, CONTROLLING for pump size and size proxy.

Pump size  = run-up over the 60 days BEFORE the signal day: max close / min close - 1 (days i-60 .. i-1 only).
Size proxy = 7-day average quote volume before the signal (cached as `liq`). No historical market-cap
             data is in the repo, so volume is the stand-in for market cap.

Two ways of controlling:
  1. Stratify: split pump and size into IS terciles, then compare age groups inside each of the 9 cells.
  2. OLS: ex30 ~ old + log(pump) + log(size), with HC1 standard errors, run per period.
Metric: ex30 = return minus liquid-market median over 30 days (negative = falls more).
"""
import json
import math
import os

import numpy as np

import common as C
import bitget_fade as B

OUT = os.path.join(C.HERE, "control_results.txt")
AGE_CUT = 378
PERS = ("IS", "OOS", "HOLD")


def add_pump(rows):
    bg = {s: B.fill_gaps(d) for s, d in B.load(B.BG, "daily").items()}
    idx = {s: {r[0]: j for j, r in enumerate(d)} for s, d in bg.items()}
    for r in rows:
        d = bg[r["sym"]]
        i = idx[r["sym"]][r["t"]]
        closes = [d[k][4] for k in range(max(0, i - 60), i) if d[k][4] > 0]
        r["pump60"] = (max(closes) / min(closes) - 1) if len(closes) >= 40 else None


def terciles(vals):
    v = sorted(vals)
    return v[len(v) // 3], v[2 * len(v) // 3]


def mean(v):
    return sum(v) / len(v) if v else None


def stratified(rows, kind, out):
    sub = [r for r in rows if r["kind"] == kind and r.get("ex30") is not None
           and r.get("pump60") is not None and r.get("liq") and r["liq"] > 0]
    isr = [r for r in sub if r["per"] == "IS"]
    p1, p2 = terciles([r["pump60"] for r in isr])
    l1, l2 = terciles([math.log(r["liq"]) for r in isr])
    pb = lambda x: 0 if x <= p1 else (1 if x <= p2 else 2)
    lb = lambda x: 0 if x <= l1 else (1 if x <= l2 else 2)
    print(f"\n=== {kind}: stratified by pump60 x size (IS terciles)  cuts pump {p1:.3f}/{p2:.3f}, "
          f"log-size {l1:.2f}/{l2:.2f}", file=out)
    print(f"{'pump':>4} {'size':>4}  " + "  ".join(f"{p:^26}" for p in PERS) + "   (age>=378 minus age<378, mean ex30 pp, n)", file=out)
    signs = {p: [] for p in PERS}
    for a in range(3):
        for b in range(3):
            cell = [r for r in sub if pb(r["pump60"]) == a and lb(math.log(r["liq"])) == b]
            parts = []
            for per in PERS:
                c = [r for r in cell if r["per"] == per]
                old = [r["ex30"] for r in c if r["age"] >= AGE_CUT]
                new = [r["ex30"] for r in c if r["age"] < AGE_CUT]
                d = mean(old) - mean(new) if old and new else None
                if d is not None:
                    signs[per].append(d < 0)
                ds = "   n/a" if d is None else f"{d * 100:+6.1f}pp"
                parts.append(f"{ds} (n {len(old):3d}/{len(new):3d})")
            print(f"{a:>4} {b:>4}  " + "  ".join(f"{p:^26}" for p in parts), file=out)
    for per in PERS:
        s = signs[per]
        print(f"  {per}: age>=378 lower in {sum(s)} of {len(s)} cells", file=out)


def ols(rows, kind, out):
    print(f"\n=== {kind}: OLS ex30 ~ old + log(pump60) + log(size), HC1 SE", file=out)
    for per in PERS:
        s = [r for r in rows if r["kind"] == kind and r["per"] == per and r.get("ex30") is not None
             and r.get("pump60") is not None and r.get("liq") and r["liq"] > 0]
        if len(s) < 30:
            print(f"  {per}: n={len(s)} too few", file=out)
            continue
        y = np.array([r["ex30"] for r in s])
        X = np.array([[1.0, float(r["age"] >= AGE_CUT), math.log1p(r["pump60"]), math.log(r["liq"])] for r in s])
        XtX_inv = np.linalg.inv(X.T @ X)
        beta = XtX_inv @ X.T @ y
        e = y - X @ beta
        n, k = X.shape
        meat = (X * e[:, None] ** 2).T @ X
        V = XtX_inv @ meat @ XtX_inv * n / (n - k)
        se = np.sqrt(np.diag(V))
        b, t = beta[1], beta[1] / se[1]
        print(f"  {per:4s} n={n:4d}  old coef {b * 100:+6.1f}pp  t={t:+5.2f}   "
              f"(pump coef {beta[2] * 100:+5.1f}pp per log-unit, size coef {beta[3] * 100:+5.1f}pp per log-unit)", file=out)


def main():
    rows = json.load(open(B.ROWS))["rows"]
    add_pump(rows)
    with open(OUT, "w", encoding="utf-8") as out:
        print(f"Rows: {len(rows)}; pump60 missing: {sum(r.get('pump60') is None for r in rows)}", file=out)
        for kind in ("stalled", "exhausted"):
            stratified(rows, kind, out)
            ols(rows, kind, out)
            # raw (uncontrolled) age gap for reference
            print(f"  (raw, no controls) ", file=out)
            for per in PERS:
                c = [r for r in rows if r["kind"] == kind and r["per"] == per and r.get("ex30") is not None]
                old = [r["ex30"] for r in c if r["age"] >= AGE_CUT]
                new = [r["ex30"] for r in c if r["age"] < AGE_CUT]
                if old and new:
                    print(f"    {per:4s} age>=378 {mean(old) * 100:+6.1f}% (n {len(old)}) vs <378 {mean(new) * 100:+6.1f}% (n {len(new)})", file=out)
    print(open(OUT, encoding="utf-8").read())


if __name__ == "__main__":
    main()
