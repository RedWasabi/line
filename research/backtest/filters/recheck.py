"""
Recheck of the live Fade Watch filters on the cached Bitget backtest rows (no download).

Reads bitget_fade_rows.json (written by bitget_fade.py). Writes recheck_results.txt.

Metrics per group and period (IS < 2024-01-01 <= OOS < 2026-06-01 <= HOLD; HOLD was already used, so it
is descriptive only):
  worse   = share with ex30 < 0 (worse than the liquid Bitget median over 30 days)
  squeeze = share with ret30 > +30% (a short would lose more than 30%)
  hit     = worse AND no squeeze  (the combined accuracy measure)
  mean    = mean ex30
  lift    = hit minus the unfiltered list's hit in the same period (compare with the base rate, not 50%)

Decision rule for the stalled spot cut (fixed before running): keep 2.3 unless 3.639 has an OOS hit at
least 3 pp higher with n >= 100. Both cuts come from data already used, so this is a weak decision.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROWS = os.path.join(HERE, "bitget_fade_rows.json")
OUT = os.path.join(HERE, "recheck_results.txt")
PERS = ("IS", "OOS", "HOLD")
SQUEEZE = 0.30
FUND = 5.8e-05
AGE = 378
DD = -0.37


def stats(g):
    g = [r for r in g if r.get("ex30") is not None and r.get("ret30") is not None]
    if not g:
        return None
    n = len(g)
    return {"n": n,
            "worse": sum(r["ex30"] < 0 for r in g) / n,
            "squeeze": sum(r["ret30"] > SQUEEZE for r in g) / n,
            "hit": sum(r["ex30"] < 0 and r["ret30"] <= SQUEEZE for r in g) / n,
            "mean": sum(r["ex30"] for r in g) / n}


def spot_ok(cut):
    return lambda r: r.get("spot_bn") is not None and 0 < r["spot_bn"] <= cut


def main():
    rows = json.load(open(ROWS))["rows"]
    liq_is = sorted(r["liq"] for r in rows if r["per"] == "IS" and r.get("liq"))
    liq_lo = liq_is[len(liq_is) // 3]
    groups = {
        "stalled": [
            ("unfiltered (base)", lambda r: True),
            ("spot <= 2.3x (live rule)", spot_ok(2.3)),
            ("spot <= 3.639x (stalled IS tercile)", spot_ok(3.639)),
            ("spot unknown (None)", lambda r: r.get("spot_bn") is None),
            ("star: spot <= 2.3x and >= 37% below high", lambda r: spot_ok(2.3)(r) and r["dd_peak"] <= DD),
            ("age >= 378 (first-candle age, truncated)", lambda r: r.get("age") is not None and r["age"] >= AGE),
            ("funding 7d <= 0.0058%", lambda r: r.get("fund7") is not None and r["fund7"] <= FUND),
            ("spot <= 2.3x and funding low", lambda r: spot_ok(2.3)(r) and r.get("fund7") is not None
             and r["fund7"] <= FUND),
            (f"liquidity above IS bottom third (> {liq_lo / 1e6:.1f}M)", lambda r: (r.get("liq") or 0) > liq_lo),
        ],
        "exhausted": [
            ("unfiltered (base)", lambda r: True),
            ("star: spot <= 2.3x", spot_ok(2.3)),
            ("age >= 378 (first-candle age, truncated)", lambda r: r.get("age") is not None and r["age"] >= AGE),
            ("funding 7d <= 0.0058%", lambda r: r.get("fund7") is not None and r["fund7"] <= FUND),
            (f"liquidity above IS bottom third (> {liq_lo / 1e6:.1f}M)", lambda r: (r.get("liq") or 0) > liq_lo),
        ],
    }
    lines = [__doc__.strip(), ""]
    verdict = {}
    for kind, tests in groups.items():
        lines.append(f"=== {kind}")
        base = {p: stats([r for r in rows if r["kind"] == kind and r["per"] == p]) for p in PERS}
        for name, pred in tests:
            lines.append(f"  {name}")
            for p in PERS:
                s = stats([r for r in rows if r["kind"] == kind and r["per"] == p and pred(r)])
                if not s:
                    lines.append(f"    {p:4s} n=0")
                    continue
                lift = (s["hit"] - base[p]["hit"]) * 100
                lines.append(f"    {p:4s} n={s['n']:5d}  worse {s['worse'] * 100:4.0f}%  squeeze {s['squeeze'] * 100:4.0f}%"
                             f"  hit {s['hit'] * 100:4.0f}%  lift {lift:+5.1f} pp  mean ex30 {s['mean'] * 100:+6.1f}%")
                if kind == "stalled" and p == "OOS":
                    verdict[name] = s
        lines.append("")
    a, b = verdict.get("spot <= 2.3x (live rule)"), verdict.get("spot <= 3.639x (stalled IS tercile)")
    if a and b:
        switch = b["n"] >= 100 and b["hit"] - a["hit"] >= 0.03
        lines.append(f"Stalled spot cut decision: OOS hit 2.3x {a['hit'] * 100:.1f}% (n {a['n']}) vs 3.639x "
                     f"{b['hit'] * 100:.1f}% (n {b['n']}) -> {'switch to 3.639' if switch else 'keep 2.3'}")
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
