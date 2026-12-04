"""
MAX effect test on the Bitget Fade Watch signals (same protocol as bitget_fade.py).

Feature: max30 = largest DAILY return of the coin in the 30 days BEFORE the signal day
(days i-30 .. i-1 only, so nothing from the signal day or later is used).
Listing age is re-tested alongside it for comparison (it was already in bitget_fade.py).

Thresholds come from IS terciles only; pass rule and FDR as in common.py / track2_fade.py.
Uses the cached rows in bitget_fade_rows.json, so the signal set is identical to the Bitget run.
"""
import json
import os

import common as C
import bitget_fade as B
import track2_fade as T

OUT = os.path.join(C.HERE, "bitget_max_results.txt")


def add_max30(rows):
    bg = {s: B.fill_gaps(d) for s, d in B.load(B.BG, "daily").items()}
    idx = {s: {r[0]: j for j, r in enumerate(d)} for s, d in bg.items()}
    missing = 0
    for r in rows:
        d = bg[r["sym"]]
        i = idx[r["sym"]][r["t"]]
        rets = [d[k][4] / d[k - 1][4] - 1 for k in range(max(1, i - 30), i) if d[k - 1][4] > 0]
        if len(rets) >= 20:
            r["max30"] = max(rets)
        else:
            r["max30"] = None
            missing += 1
    return missing


def main():
    rows = json.load(open(B.ROWS))["rows"]
    missing = add_max30(rows)
    T.CONT = ["max30", "age"]
    T.LABEL.update({"max30": "MAX30 (largest daily ret, 30d)"})
    T.add_under(rows)
    with open(OUT, "w", encoding="utf-8") as out:
        print(f"Signals: {len(rows)}; max30 missing (too little history): {missing}", file=out)
        print("Test: IS terciles only; PASS = same direction IS & OOS, OOS CI excludes 0, BH FDR 10%, OOS n>=100, IS n>=30", file=out)
        for kind in ("exhausted", "stalled"):
            sub = [r for r in rows if r["kind"] == kind]
            for key in ("under30", "ex30"):
                T.evaluate(sub, kind, key, out)
    print(open(OUT, encoding="utf-8").read())


if __name__ == "__main__":
    main()
