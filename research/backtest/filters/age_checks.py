"""
Steps B-E of the listing-age verification (see the approved plan).

B  clustered standard errors (by calendar week and by symbol) + within-week permutation test
C  age-cutoff sweep (90..730 days) to check threshold snooping
D  Bitget age corrected with the Binance onboard date where the symbol exists on Binance
E  short-side PnL: short at next open, 30 days, Binance funding received, 0.2% round-trip fee,
   share of squeezes (>+30%)

Reads the cached rows from age_binance_rows.json (Binance) and bitget_fade_rows.json (Bitget).
Writes age_checks_results.txt.
"""
import bisect
import json
import math
import os
import random

import numpy as np

import common as C
import age_binance as AB
import bitget_fade as B
import control_test as CT

AGE_CUT = AB.AGE_CUT
PERS = ("IS", "OOS", "HOLD")
OUT = os.path.join(C.HERE, "age_checks_results.txt")
DAY = C.DAY
ROUND_TRIP_FEE = 0.002
SQUEEZE = 0.30


def mean(v):
    return sum(v) / len(v) if v else None


def week(t):
    return int(t // (7 * DAY))


def ols_cluster(rows, key="ex30", cluster="week"):
    """OLS ex30 ~ old + log1p(pump60) + log(size); cluster-robust SE. Returns (coef, se, t, n, clusters)."""
    s = [r for r in rows if r.get(key) is not None and r.get("pump60") is not None
         and r.get("liq") and r["liq"] > 0]
    if len(s) < 30:
        return None
    y = np.array([r[key] for r in s])
    X = np.array([[1.0, float(r["age"] >= AGE_CUT), math.log1p(r["pump60"]), math.log(r["liq"])] for r in s])
    g = [week(r["t"]) if cluster == "week" else r["sym"] for r in s]
    XtX = np.linalg.inv(X.T @ X)
    beta = XtX @ X.T @ y
    e = y - X @ beta
    meat = np.zeros((4, 4))
    groups = {}
    for idx, k in enumerate(g):
        groups.setdefault(k, []).append(idx)
    for idxs in groups.values():
        sg = X[idxs].T @ e[idxs]
        meat += np.outer(sg, sg)
    G, n, k = len(groups), X.shape[0], X.shape[1]
    V = XtX @ meat @ XtX * (G / (G - 1)) * ((n - 1) / (n - k))
    se = math.sqrt(V[1, 1])
    return beta[1], se, beta[1] / se, n, G


def perm_gap(rows, reps=1000, seed=7):
    """Within-week permutation of the old/new labels; returns observed raw gap and one-sided p."""
    s = [r for r in rows if r.get("ex30") is not None]
    if len({r["age"] >= AGE_CUT for r in s}) < 2:
        return None
    obs = mean([r["ex30"] for r in s if r["age"] >= AGE_CUT]) - mean([r["ex30"] for r in s if r["age"] < AGE_CUT])
    by_week = {}
    for r in s:
        by_week.setdefault(week(r["t"]), []).append(r)
    rng = random.Random(seed)
    hits = 0
    for _ in range(reps):
        gaps_old, gaps_new = [], []
        for members in by_week.values():
            flags = [m["age"] >= AGE_CUT for m in members]
            rng.shuffle(flags)
            for m, f in zip(members, flags):
                (gaps_old if f else gaps_new).append(m["ex30"])
        if gaps_old and gaps_new and mean(gaps_old) - mean(gaps_new) <= obs:
            hits += 1
    return obs, (hits + 1) / (reps + 1)


def raw_gap(rows, key="ex30"):
    out = {}
    for per in PERS:
        c = [r for r in rows if r["per"] == per and r.get(key) is not None]
        old = [r[key] for r in c if r["age"] >= AGE_CUT]
        new = [r[key] for r in c if r["age"] < AGE_CUT]
        out[per] = (mean(old) - mean(new), len(old), len(new)) if old and new else None
    return out


def fmt_gap(g):
    if g is None:
        return "n/a"
    return f"{g[0] * 100:+6.1f} pp (n {g[1]}/{g[2]})"


def section_B(bn_rows, bg_rows, out):
    print("\n## B. Clustered inference (stalled, ex30, controls: pump60, size)", file=out)
    for name, rows in (("Binance", bn_rows), ("Bitget", bg_rows)):
        for per in PERS:
            s = [r for r in rows if r["kind"] == "stalled" and r["per"] == per]
            for cl in ("week", "sym"):
                res = ols_cluster(s, cluster=cl)
                if res is None:
                    print(f"  {name} {per}: too few", file=out)
                    continue
                coef, se, t, n, G = res
                print(f"  {name:7s} {per:4s} cluster={cl:4s} coef {coef * 100:+6.1f} pp  SE {se * 100:5.1f}  "
                      f"t {t:+5.2f}  n={n} clusters={G}", file=out)
    print("\n  Permutation (age labels shuffled within each calendar week, raw gap, 1000 reps):", file=out)
    for name, rows in (("Binance", bn_rows), ("Bitget", bg_rows)):
        for per in PERS:
            s = [r for r in rows if r["kind"] == "stalled" and r["per"] == per]
            pg = perm_gap(s)
            if pg:
                print(f"  {name:7s} {per:4s} observed gap {pg[0] * 100:+6.1f} pp  one-sided p = {pg[1]:.3f}", file=out)


def section_C(bn_rows, out):
    print("\n## C. Cutoff sweep (Binance, stalled, raw gap ex30 IS / OOS / HOLD, age>=c minus age<c)", file=out)
    print(f"  {'cutoff':>6} " + " | ".join(f"{p:^22}" for p in PERS), file=out)
    for c in range(90, 731, 30):
        cells = []
        for per in PERS:
            s = [r for r in bn_rows if r["kind"] == "stalled" and r["per"] == per and r.get("ex30") is not None]
            old = [r["ex30"] for r in s if r["age"] >= c]
            new = [r["ex30"] for r in s if r["age"] < c]
            cells.append(f"{(mean(old) - mean(new)) * 100:+6.1f} (n {len(old):4d})" if old and new else "n/a")
        print(f"  {c:>6} " + " | ".join(f"{x:^22}" for x in cells), file=out)


def section_D(bn_rows, bg_rows, onboard, out):
    print("\n## D. Bitget age: first-candle age vs Binance onboard date (coins on both exchanges)", file=out)
    overlap = []
    for r in bg_rows:
        ob = onboard.get(r["sym"]) or 0
        if ob > 0:
            r2 = dict(r)
            r2["age"] = (r["t"] - ob) / DAY
            overlap.append(r2)
    print(f"  Bitget signals with a Binance onboard date: {len(overlap)} of {len(bg_rows)}", file=out)
    for label, rows in (("Bitget first-candle age (as before)", bg_rows),
                        ("Bitget age from onboard date (overlap only)", overlap),
                        ("Binance age from onboard date (same overlap coins)",
                         [r for r in bn_rows if r["sym"] in {x["sym"] for x in overlap}])):
        print(f"  -- {label}", file=out)
        for per in PERS:
            s = [r for r in rows if r["kind"] == "stalled" and r["per"] == per]
            print(f"     {per:4s} gap {fmt_gap(raw_gap(s)[per])}", file=out)


def section_E(bn_rows, out):
    print("\n## E. Short-side PnL (Binance stalled): short at next open, 30d, funding received, fee 0.2% round trip", file=out)
    daily = {}
    for f in os.listdir(os.path.join(C.DATA, "daily")):
        daily[f[:-5]] = C._rows(json.load(open(os.path.join(C.DATA, "daily", f))))
    fund = C.load_funding()
    tidx = {s: {r[0]: j for j, r in enumerate(d)} for s, d in daily.items()}
    for per in PERS + ("ALL",):
        for grp, pred in (("age>=378", lambda r: r["age"] >= AGE_CUT), ("age<378", lambda r: r["age"] < AGE_CUT)):
            pnl, sq, base = [], 0, []
            for r in bn_rows:
                if r["kind"] != "stalled" or (per != "ALL" and r["per"] != per) or not pred(r):
                    continue
                if r.get("ret30") is not None and r.get("ex30") is not None:
                    base.append(-(r["ret30"] - r["ex30"]))  # short the market median on the same signal dates (gross)
                d = daily.get(r["sym"])
                if not d:
                    continue
                i = tidx[r["sym"]].get(r["t"])
                if i is None or i + 31 >= len(d):
                    continue
                gross = -(d[i + 30][4] / d[i + 1][1] - 1)
                fs = fund.get(r["sym"]) or []
                ts = [f[0] for f in fs]
                a, b = bisect.bisect_right(ts, r["t"] + DAY), bisect.bisect_right(ts, d[i + 30][0])
                funding = sum(f[1] for f in fs[a:b])
                net = gross + funding - ROUND_TRIP_FEE
                pnl.append(net)
                if -gross > SQUEEZE:
                    sq += 1
            if pnl:
                pnl.sort()
                med = pnl[len(pnl) // 2]
                print(f"  {per:4s} {grp:9s} n={len(pnl):4d}  mean net {mean(pnl) * 100:+6.1f}%  median {med * 100:+6.1f}%  "
                      f"share profitable {sum(p > 0 for p in pnl) / len(pnl) * 100:4.0f}%  "
                      f"squeezes(>+30%) {sq / len(pnl) * 100:4.1f}%  | market-short gross baseline {mean(base) * 100:+6.1f}%"
                      f"  | excess vs baseline {(mean(pnl) - mean(base)) * 100:+6.1f} pp", file=out)


def main():
    bn_rows = json.load(open(AB.ROWS))
    bg_rows = json.load(open(B.ROWS))["rows"]
    CT.add_pump(bg_rows)
    onboard = AB.load_onboard()
    with open(OUT, "w", encoding="utf-8") as out:
        section_B(bn_rows, bg_rows, out)
        section_C(bn_rows, out)
        section_D(bn_rows, bg_rows, onboard, out)
        section_E(bn_rows, out)
    print(open(OUT, encoding="utf-8").read())


if __name__ == "__main__":
    main()
