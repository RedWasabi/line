"""
Re-test of the live Bitget 3-check flash-alert score on BITGET data (PR #4 tested it on Binance data).

For each deduplicated Breakdown/Radar alert of track1_rows.json the three checks are recomputed from
the last CLOSED day before the alert, as the live BitgetScorer does:
  spot share = Binance spot 7d quote volume / BITGET perp 7d quote volume
  RS7        = Bitget 7d return minus Bitget BTC 7d return
  funding    = mean of the last 3 funding rates (Binance funding_full; Bitget keeps only ~3 months)
Outcome: share that fell 72h later (ret72 < 0, from the row), compared with any hour of the same pumps.

Rules fixed before running (2026-12-04):
  (a) live cut 2.54 (0.18 / 0.071, rescaled): PASS = 3/3 alerts fall >= 4 pp more often than any hour,
      in IS and OOS, n >= 200 each. HOLD (already used) is descriptive only.
  (b) cut measured on Bitget: the IS lower tercile of the Bitget spot share, then the same PASS rule.
      If (b) passes and (a) fails, or (b) passes with a higher OOS excess, the live cut moves to (b).
  (c) coins with no Binance spot market: they count as passing the spot check only if their fell72
      share is >= that of spot-light alerts (share <= the chosen cut) in BOTH IS and OOS, n >= 100 each.
Writes combine_track1_bitget_results.txt and track1_bitget_rows.json (git-ignored size class).
"""
import json
import os
import sys

import bitget_fade as BF
import combine as CB
import common as C

OUT = os.path.join(C.HERE, "combine_track1_bitget_results.txt")
ROWS = os.path.join(C.HERE, "track1_bitget_rows.json")
LIVE_CUT = 2.54
FUND_MAX = 5.8e-05
RS7_MIN = 0.325
MARGIN, MIN_N, MIN_N_NOSPOT = 0.04, 200, 100


def bitget_name(sym, bg):
    if sym in bg:
        return sym
    base = C.spot_symbol(sym)
    for p in ("", "1000", "1M", "1000000"):
        if p + base in bg:
            return p + base
    return None


def build(t1_path):
    rows, base = json.load(open(t1_path))
    uniq = CB.dedup_alerts(rows)
    bg = {s: BF.fill_gaps(d) for s, d in BF.load(BF.BG, "daily").items()}
    spot = {s: {r[0]: r[5] for r in d} for s, d in BF.load(BF.BN, "spot_daily", 0).items()}
    idx = {s: {r[0]: i for i, r in enumerate(d)} for s, d in bg.items()}
    btc = bg["BTCUSDT"]
    btc_c = {r[0]: r[4] for r in btc}
    out = []
    for r in uniq:
        g = bitget_name(r["sym"], bg)
        rec = {k: r.get(k) for k in ("sym", "t", "per", "ret72", "fund3", "kind")}
        rec.update({"bg": g, "bg_share": None, "bg_rs7": None, "no_spot": None})
        if g:
            d = bg[g]
            day = r["t"] // C.DAY * C.DAY - C.DAY          # last closed day before the alert
            i = idx[g].get(day)
            if i is not None and i >= 7:
                perp7 = sum(k[5] for k in d[i - 6:i + 1])
                sp = spot.get(r["sym"]) or spot.get(g)
                sv = sum(sp.get(k[0], 0.0) for k in d[i - 6:i + 1]) if sp else 0.0
                rec["no_spot"] = sv <= 0
                if sv > 0 and perp7 > 0:
                    rec["bg_share"] = sv / perp7
                b0, b1 = btc_c.get(d[i][0]), btc_c.get(d[i][0] - 7 * C.DAY)
                if d[i - 7][4] > 0 and b0 and b1:
                    rec["bg_rs7"] = d[i][4] / d[i - 7][4] - 1 - (b0 / b1 - 1)
        out.append(rec)
    return out, base


def pts(r, cut, nospot_pass=False):
    s = r["bg_share"]
    spot_ok = (s is not None and s <= cut) or (nospot_pass and r["no_spot"])
    fund_ok = r.get("fund3") is not None and r["fund3"] <= FUND_MAX
    rs_ok = r["bg_rs7"] is not None and r["bg_rs7"] >= RS7_MIN
    return spot_ok + fund_ok + rs_ok


def fell(rows):
    v = [r["ret72"] for r in rows if r.get("ret72") is not None]
    return (sum(x < 0 for x in v) / len(v) if v else float("nan")), len(v)


def verdict(rows, bl, cut, label, out, nospot_pass=False):
    ok, ex_oos = True, None
    print(f"\n-- {label}: 3/3 with spot cut {cut:.3f}x{' (no-spot counts as pass)' if nospot_pass else ''}", file=out)
    for p in range(4):
        parts = []
        for per in ("IS", "OOS", "HOLD"):
            f, n = fell([r for r in rows if r["per"] == per and pts(r, cut, nospot_pass) == p])
            parts.append(f"{per} n={n:5d} fell72 {f*100:4.1f}%")
        print(f"    points={p}: " + " | ".join(parts), file=out)
    for per in ("IS", "OOS", "HOLD"):
        f, n = fell([r for r in rows if r["per"] == per and pts(r, cut, nospot_pass) == 3])
        d = f - bl[per]
        good = n >= MIN_N and d >= MARGIN
        if per != "HOLD":
            ok = ok and good
        if per == "OOS":
            ex_oos = d
        tag = "descriptive" if per == "HOLD" else ("ok" if good else "FAIL")
        print(f"    3/3 {per:4s} n={n:5d} fell72 {f*100:4.1f}% vs any hour {bl[per]*100:4.1f}% -> {d*100:+5.1f} pp [{tag}]",
              file=out)
    print(f"    => {'PASS' if ok else 'FAIL'}", file=out)
    return ok, ex_oos


def main():
    t1 = os.environ.get("TRACK1_ROWS") or os.path.join(C.HERE, "track1_rows.json")
    if "--cached" in sys.argv and os.path.exists(ROWS):
        rows, base = json.load(open(ROWS))
    else:
        rows, base = build(t1)
        json.dump([rows, base], open(ROWS, "w"))
    bl = {per: fell([r for r in base if r["per"] == per])[0] for per in ("IS", "OOS", "HOLD")}
    with open(OUT, "w", encoding="utf-8") as out:
        print(__doc__.strip(), file=out)
        n_bg = sum(1 for r in rows if r["bg"])
        print(f"\nalerts (dedup): {len(rows)}; on Bitget with data: {n_bg}; "
              f"with Binance spot: {sum(1 for r in rows if r['bg_share'] is not None)}; "
              f"no Binance spot: {sum(1 for r in rows if r['no_spot'])}", file=out)
        print("any-hour baseline fell72: " + " | ".join(f"{p} {bl[p]*100:.1f}%" for p in bl), file=out)
        rows = [r for r in rows if r["bg"]]
        ok_a, ex_a = verdict(rows, bl, LIVE_CUT, "(a) live cut", out)
        isv = sorted(r["bg_share"] for r in rows if r["per"] == "IS" and r["bg_share"] is not None)
        cut_b = isv[len(isv) // 3]
        ok_b, ex_b = verdict(rows, bl, cut_b, "(b) IS lower tercile of the Bitget share", out)
        move = ok_b and (not ok_a or (ex_b is not None and ex_a is not None and ex_b > ex_a))
        cut = cut_b if move else LIVE_CUT
        print(f"\nSpot cut decision: {'move to ' + format(cut_b, '.3f') if move else 'keep ' + str(LIVE_CUT)}", file=out)
        print(f"\n-- (c) no Binance spot vs spot-light (share <= {cut:.3f})", file=out)
        nospot_ok = True
        for per in ("IS", "OOS", "HOLD"):
            fn, nn = fell([r for r in rows if r["per"] == per and r["no_spot"]])
            fl, nl = fell([r for r in rows if r["per"] == per and r["bg_share"] is not None and r["bg_share"] <= cut])
            good = nn >= MIN_N_NOSPOT and nl >= MIN_N_NOSPOT and fn >= fl
            if per != "HOLD":
                nospot_ok = nospot_ok and good
            print(f"    {per:4s} no-spot n={nn:5d} fell72 {fn*100:4.1f}% | spot-light n={nl:5d} fell72 {fl*100:4.1f}%"
                  f" [{'descriptive' if per == 'HOLD' else ('ok' if good else 'FAIL')}]", file=out)
        print(f"    => no-spot {'counts as passing the spot check' if nospot_ok else 'keeps failing the spot check'}",
              file=out)
        if nospot_ok:
            verdict(rows, bl, cut, "final live rule incl. no-spot", out, nospot_pass=True)
        print(f"\nRESULT cut={cut:.4f} nospot_pass={nospot_ok} pass_a={ok_a} pass_b={ok_b}", file=out)
    print(open(OUT, encoding="utf-8").read())


if __name__ == "__main__":
    main()
