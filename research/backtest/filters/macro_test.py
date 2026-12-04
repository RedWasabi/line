"""
Macro regimes (FRED) vs the listing-age gap on stalled signals.

Series (research/backtest/data/macro/*.csv, from fredgraph.csv, no API key):
  DFF (daily fed funds), DTWEXBGS (broad USD index), VIXCLS, BAMLH0A0HYM2 (US high-yield spread),
  CPIAUCSL (monthly CPI).

Look-ahead control: each value is used only from its publication lag on
  daily series 1 day, WALCL 7 days, CPI 45 days after the observation date.
Regime cut-offs are fixed conventions (not fitted to the data):
  rate  : 90-day change in fed funds, hike > +0.10 pp, cut < -0.10 pp, else hold
  dxy   : 30-day change in USD index, up > +1%, down < -1%, else flat
  vix   : <15 calm, 15-25 normal, >25 stressed
  hy    : HY spread <4 tight, 4-6 normal, >6 wide (percentage points)
  cpi   : CPI year-on-year <2.5%, 2.5-4%, >4%

Metrics: ret30 (raw, the coin's own 30-day return) and ex30 (vs same-day liquid median).
The age gap = mean(age>=378) - mean(age<378) in each regime bucket.
Periods: IS and OOS only. HOLD (>= 2026-06-01) was already used for earlier decisions and is not used here.
Output: macro_results.txt
"""
import bisect
import calendar
import json
import os

import common as C
import age_binance as AB

DAY = C.DAY
MAC = os.path.join(C.DATA, "macro")
OUT = os.path.join(C.HERE, "macro_results.txt")
AGE_CUT = AB.AGE_CUT
PERS = ("IS", "OOS")
LAG = {"DFF": 1, "DTWEXBGS": 1, "VIXCLS": 1, "BAMLH0A0HYM2": 1, "WALCL": 7, "CPIAUCSL": 45}
SER = {}


def series(name):
    if name not in SER:
        ts, vs = [], []
        with open(os.path.join(MAC, name + ".csv"), encoding="utf-8") as f:
            next(f)
            for line in f:
                d, v = line.strip().split(",")
                if v in ("", "."):
                    continue
                y, m, dd = map(int, d.split("-"))
                ts.append(calendar.timegm((y, m, dd, 0, 0, 0)) * 1000 + LAG[name] * DAY)  # available from
                vs.append(float(v))
        SER[name] = (ts, vs)
    return SER[name]


def asof(name, t):
    ts, vs = series(name)
    j = bisect.bisect_right(ts, t) - 1
    return vs[j] if j >= 0 else None


def regimes(t):
    ffr, ffr_b = asof("DFF", t), asof("DFF", t - 90 * DAY)
    dx, dx_b = asof("DTWEXBGS", t), asof("DTWEXBGS", t - 30 * DAY)
    cpi, cpi_b = asof("CPIAUCSL", t), asof("CPIAUCSL", t - 365 * DAY)
    vix, hy = asof("VIXCLS", t), asof("BAMLH0A0HYM2", t)
    out = {}
    if None not in (ffr, ffr_b):
        c = ffr - ffr_b
        out["rate"] = "hike" if c > 0.10 else "cut" if c < -0.10 else "hold"
    if None not in (dx, dx_b):
        c = dx / dx_b - 1
        out["dxy"] = "up" if c > 0.01 else "down" if c < -0.01 else "flat"
    if vix is not None:
        out["vix"] = "<15" if vix < 15 else "15-25" if vix <= 25 else ">25"
    if hy is not None:
        out["hy"] = "<4" if hy < 4 else "4-6" if hy <= 6 else ">6"
    if None not in (cpi, cpi_b):
        c = cpi / cpi_b - 1
        out["cpi"] = "<2.5%" if c < 0.025 else "2.5-4%" if c <= 0.04 else ">4%"
    return out


def mean(v):
    return sum(v) / len(v) if v else None


def gap(rows, key):
    old = [r[key] for r in rows if r["age"] >= AGE_CUT and r.get(key) is not None]
    new = [r[key] for r in rows if r["age"] < AGE_CUT and r.get(key) is not None]
    if len(old) < 5 or len(new) < 5:
        return None, len(old), len(new)
    return mean(old) - mean(new), len(old), len(new)


def main():
    rows = json.load(open(AB.ROWS))
    st = [r for r in rows if r["kind"] == "stalled" and r["per"] in PERS]
    for r in st:
        r["reg"] = regimes(r["t"])
    with open(OUT, "w", encoding="utf-8") as out:
        def p(*a):
            print(*a, file=out)
            print(*a)

        p(f"Stalled Binance signals, IS+OOS: {len(st)}. Regime coverage: "
          + ", ".join(f"{k} {sum(k in r['reg'] for r in st)}" for k in ("rate", "dxy", "vix", "hy", "cpi")))
        for name in ("rate", "dxy", "vix", "hy", "cpi"):
            p(f"\n=== {name}")
            labels = sorted({r["reg"][name] for r in st if name in r["reg"]})
            for lab in labels:
                sub = [r for r in st if r["reg"].get(name) == lab]
                ret = mean([r["ret30"] for r in sub if r.get("ret30") is not None])
                ex = mean([r["ex30"] for r in sub if r.get("ex30") is not None])
                g, no, nn = gap(sub, "ex30")
                gs = "n/a" if g is None else f"{g * 100:+6.1f} pp"
                p(f"  {lab:>7}  n={len(sub):4d}  mean ret30 {ret * 100:+6.1f}%  mean ex30 {ex * 100:+6.1f}%  "
                  f"age gap ex30 {gs} (n {no}/{nn})")
            for per in PERS:
                line = []
                for lab in labels:
                    sub = [r for r in st if r["per"] == per and r["reg"].get(name) == lab]
                    g, no, nn = gap(sub, "ex30")
                    line.append(f"{lab}:{'n/a' if g is None else f'{g * 100:+.1f}'}")
                p(f"    gap by {per}: " + "  ".join(line))
        p("\nNote: ex30 is measured against the same-day liquid median, so a market-wide macro move is mostly "
          "removed from ex30. ret30 shows the raw effect. Small buckets are unreliable; treat any split as a "
          "hypothesis to pre-register, not a finding.")
    print("written", OUT)


if __name__ == "__main__":
    main()
