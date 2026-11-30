"""
Combining filters (Track 2 Fade lists; Track 1 alerts when --track1).

1) Forward selection on IS only: start from the unfiltered list, add the filter that most improves
   the IS share of coins worse than the market (30d), max 3 filters, subset must keep >= 100 IS rows
   (60 for the smaller exhausted list). Then report OOS and HOLDOUT once.
2) Points score from the filters that PASSED individually (track*_results.txt): 0..N points,
   outcome by points tier.
3) Comparator: logistic regression (pure python), walk-forward by year (train on earlier years,
   test on the next), AUC vs the points score. Used only to check the simple score is not leaving
   a lot on the table; never shipped.
"""
import json
import math
import os
import statistics
import sys

import common as C
import track2_fade as T2

KEY = "under30"


def share_worse(rows, h=30):
    v = [r[f"ex{h}"] for r in rows if r.get(f"ex{h}") is not None]
    return (sum(x < 0 for x in v) / len(v), statistics.median(v), len(v)) if v else (float("nan"), float("nan"), 0)


def describe(rows, label, out):
    parts = []
    for per in ("IS", "OOS", "HOLD"):
        pr = [r for r in rows if r["per"] == per]
        w30, m30, n30 = share_worse(pr, 30)
        w60, m60, n60 = share_worse(pr, 60)
        nh = [r["nh30"] for r in pr if r.get("nh30") is not None]
        parts.append(f"{per} n={n30:4d} worse30 {w30*100:3.0f}% med30 {C.pct(m30)} | worse60 {w60*100:3.0f}% "
                     f"med60 {C.pct(m60)} nh30 {sum(nh)/len(nh)*100 if nh else float('nan'):3.0f}%")
    print(f"{label}\n    " + "\n    ".join(parts), file=out)


def forward_select(rows, tests, min_is, out):
    chosen, cur = [], rows
    for step in range(3):
        best = None
        for name, feat, pred in tests:
            if name.startswith("PLACEBO") or name in [c[0] for c in chosen]:
                continue
            sub = [r for r in cur if pred(r)]
            isr = [r for r in sub if r["per"] == "IS"]
            if len(isr) < min_is:
                continue
            w, _, _ = share_worse(isr)
            if best is None or w > best[0]:
                best = (w, name, pred)
        base_w, _, _ = share_worse([r for r in cur if r["per"] == "IS"])
        if not best or best[0] <= base_w + 0.02:   # must add >= 2 points of IS 'worse' share
            break
        chosen.append((best[1], best[2]))
        cur = [r for r in cur if best[2](r)]
        describe(cur, f"  + step {step + 1}: {best[1]}", out)
    return chosen, cur


def auc(scores, labels):
    pairs = sorted(zip(scores, labels))
    pos = sum(labels)
    neg = len(labels) - pos
    if not pos or not neg:
        return float("nan")
    rank_sum, i = 0.0, 0
    while i < len(pairs):
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        avg_rank = (i + j + 1) / 2
        rank_sum += avg_rank * sum(l for _, l in pairs[i:j])
        i = j
    return (rank_sum - pos * (pos + 1) / 2) / (pos * neg)


FEATS = ["trades7", "whale", "sell7", "spot_share", "age", "fund7", "rs7", "rs30", "btc_sma50", "btc30",
         "dd_peak", "liq", "sector_heat"]


def vec(r, stats):
    x = []
    for f in FEATS:
        v = r.get(f)
        if f in ("trades7", "liq", "age") and v is not None:
            v = math.log1p(max(v, 0))
        m, s = stats[f]
        x.append(0.0 if v is None else (v - m) / s)
        x.append(1.0 if v is None else 0.0)
    return x + [1.0]


def fit_logit(X, y, l2=1.0, iters=300, lr=0.1):
    w = [0.0] * len(X[0])
    n = len(X)
    for _ in range(iters):
        g = [0.0] * len(w)
        for xi, yi in zip(X, y):
            z = sum(a * b for a, b in zip(w, xi))
            p = 1 / (1 + math.exp(-max(-30, min(30, z))))
            for k, a in enumerate(xi):
                g[k] += (p - yi) * a
        w = [wk - lr * (gk / n + l2 * wk / n) for wk, gk in zip(w, g)]
    return w


def walk_forward(rows, points_fn, out):
    years = sorted({int(r["t"] // (365.25 * C.DAY)) for r in rows})
    res = []
    for y in years[1:]:
        train = [r for r in rows if int(r["t"] // (365.25 * C.DAY)) < y and r.get("ex30") is not None and r["per"] != "HOLD"]
        test = [r for r in rows if int(r["t"] // (365.25 * C.DAY)) == y and r.get("ex30") is not None]
        if len(train) < 200 or len(test) < 50:
            continue
        stats = {}
        for f in FEATS:
            v = [r[f] for r in train if r.get(f) is not None]
            if f in ("trades7", "liq", "age"):
                v = [math.log1p(max(x, 0)) for x in v]
            m = statistics.mean(v) if v else 0.0
            s = statistics.pstdev(v) if len(v) > 1 else 1.0
            stats[f] = (m, s or 1.0)
        X = [vec(r, stats) for r in train]
        yv = [1 if r["ex30"] < 0 else 0 for r in train]
        w = fit_logit(X, yv)
        tl = [1 if r["ex30"] < 0 else 0 for r in test]
        ml = [sum(a * b for a, b in zip(w, vec(r, stats))) for r in test]
        pl = [points_fn(r) for r in test]
        res.append((1970 + y, len(test), auc(ml, tl), auc(pl, tl)))
        print(f"    test year {1970 + y}: n={len(test):4d} AUC logistic {auc(ml, tl):.3f}  AUC points {auc(pl, tl):.3f}", file=out)
    return res


def t1_describe(rows, base, label, out):
    parts = []
    for per in ("IS", "OOS", "HOLD"):
        pr = [r for r in rows if r["per"] == per]
        bp = [r for r in base if r["per"] == per]
        seg = []
        for h in (24, 72, 168):
            v = [r[f"ret{h}"] for r in pr if r.get(f"ret{h}") is not None]
            b = [r[f"ret{h}"] for r in bp if r.get(f"ret{h}") is not None]
            if v and b:
                seg.append(f"{h}h fell {sum(x < 0 for x in v)/len(v)*100:3.0f}% (any hour {sum(x < 0 for x in b)/len(b)*100:3.0f}%) "
                           f"med {C.pct(statistics.median(v))}")
        nh = [r["nh72"] for r in pr if r.get("nh72") is not None]
        parts.append(f"{per} n={len(pr):5d} " + " | ".join(seg) + (f" | newhigh72 {sum(nh)/len(nh)*100:3.0f}%" if nh else ""))
    print(f"{label}\n    " + "\n    ".join(parts), file=out)


def track1(out):
    import track1_intraday as T1
    rows, base = json.load(open(T1.OUT))
    rows = [r for r in rows if r["kind"] in ("bd", "radar")]
    # one row per (event, hour): bd and radar often fire on the same bar
    seen, uniq = set(), []
    for r in rows:
        k = (r["sym"], r["t"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    print("\n================ Track 1: Breakdown + Radar alerts (deduplicated per hour)", file=out)
    t1_describe(uniq, base, "unfiltered alerts", out)
    tests = [(n, None, p) for n, p in T1.tests_for(uniq)]
    print("-- 1) forward selection on IS (metric: share fell at 72h)", file=out)
    chosen, cur = [], uniq
    for step in range(3):
        best = None
        for name, _, pred in tests:
            if name.startswith("PLACEBO") or name in [c for c in chosen]:
                continue
            sub = [r for r in cur if pred(r) and r["per"] == "IS"]
            v = [r["ret72"] for r in sub if r.get("ret72") is not None]
            if len(v) < 300:
                continue
            fell = sum(x < 0 for x in v) / len(v)
            if best is None or fell > best[0]:
                best = (fell, name, pred)
        cv = [r["ret72"] for r in cur if r["per"] == "IS" and r.get("ret72") is not None]
        if not best or best[0] <= sum(x < 0 for x in cv) / len(cv) + 0.02:
            break
        chosen.append(best[1])
        cur = [r for r in cur if best[2](r)]
        t1_describe(cur, base, f"  + step {step + 1}: {best[1]}", out)
    print("-- 2) points: spot-light (<=0.18), funding<=0.006%/8h, whale size>=1.67x, trades24>=1.04M, RS7>=+32%", file=out)
    fns = [lambda r: r.get("spot_share") is not None and r["spot_share"] <= 0.18,
           lambda r: r.get("fund3") is not None and r["fund3"] <= 5.8e-05,
           lambda r: r.get("whale") is not None and r["whale"] >= 1.67,
           lambda r: r.get("trades24") is not None and r["trades24"] >= 1.04e6,
           lambda r: r.get("rs7") is not None and r["rs7"] >= 0.325]
    pts = lambda r: sum(1 for f in fns if f(r))
    for p in range(6):
        sub = [r for r in uniq if pts(r) == p]
        if sub:
            t1_describe(sub, base, f"  points = {p}", out)
    sub = [r for r in uniq if pts(r) >= 3]
    t1_describe(sub, base, "  points >= 3", out)


def main():
    if "--track1" in sys.argv:
        with open(os.path.join(C.HERE, "combine_track1_results.txt"), "w", encoding="utf-8") as out:
            track1(out)
        print(open(os.path.join(C.HERE, "combine_track1_results.txt"), encoding="utf-8").read())
        return
    rows = T2.add_under(json.load(open(T2.OUT)))
    passed = {
        "stalled": [lambda r: r["spot_share"] is not None and r["spot_share"] <= 0.1775,
                    lambda r: r["fund7"] is not None and r["fund7"] <= 7.7e-05],
        "exhausted": [lambda r: r["spot_share"] is not None and r["spot_share"] <= 0.1653],
    }
    with open(os.path.join(C.HERE, "combine_results.txt"), "w", encoding="utf-8") as out:
        for kind, min_is in (("stalled", 100), ("exhausted", 60)):
            kr = [r for r in rows if r["kind"] == kind]
            print(f"\n================ {kind}", file=out)
            describe(kr, "unfiltered list", out)
            print("-- 1) forward selection on IS (holdout shown for completeness)", file=out)
            forward_select(kr, T2.tests_for(kr), min_is, out)
            print("-- 2) points score from individually passing filters", file=out)
            fns = passed[kind]
            pts = lambda r, fns=fns: sum(1 for f in fns if f(r))
            for p in range(len(fns) + 1):
                describe([r for r in kr if pts(r) == p], f"  points = {p}", out)
            print("-- 3) walk-forward logistic regression vs points (AUC for 'worse than market at 30d')", file=out)
            walk_forward(kr, pts, out)
    print(open(os.path.join(C.HERE, "combine_results.txt"), encoding="utf-8").read())


if __name__ == "__main__":
    main()
