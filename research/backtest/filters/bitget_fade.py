"""
Fade Watch backtest on BITGET data (the exchange the user trades on), same method as track2_fade.py.

Question: do the Fade Watch lists and their Binance-calibrated filters still work when the
signals, the market benchmark and the spot/futures share all come from Bitget?

Data: data_bitget/ (download_bitget.py). Gaps (exchange maintenance days) are filled with a flat
zero-volume candle so "day i" stays calendar day i. Funding comes from the Binance dataset
(Bitget only serves ~3 months of funding history), sectors too.
Volume floors are scaled by the measured Bitget/Binance perp volume ratio for the same coins.

Spot/futures share variants (7-day sums, futures side always Bitget):
  spot_bg : Bitget spot / Bitget futures   (what the live bot would compute from Bitget alone)
  spot_bn : Binance spot / Bitget futures  (Binance spot is reachable from GitHub Actions too)
Periods and pass rule as in common.py / track2_fade.py (thresholds from IS terciles only;
the Binance-chosen fixed thresholds are reported separately as an out-of-sample transfer test).
"""
import hashlib
import json
import os
import statistics
import sys

import common as C
import features as F
import stale_bt
import track2_fade as T

BG = os.path.join(C.BT, "data_bitget")
BN = C.DATA
H = T.H
OUT = os.path.join(C.HERE, "bitget_fade_results.txt")
ROWS = os.path.join(C.HERE, "bitget_fade_rows.json")


def fill_gaps(rows):
    out = [rows[0]]
    for r in rows[1:]:
        while r[0] - out[-1][0] > C.DAY:
            p = out[-1]
            out.append((p[0] + C.DAY, p[4], p[4], p[4], p[4], 0.0, 0, 0.0))
        if r[0] > out[-1][0]:
            out.append(r)
    return out


def load(dirname, sub, min_len=30):
    out = {}
    p = os.path.join(dirname, sub)
    for f in os.listdir(p):
        d = json.load(open(os.path.join(p, f)))
        if len(d) > min_len:
            out[f[:-5]] = C._rows(d)
    return out


def volume_scale(bg, bn):
    """Median Bitget/Binance perp quote-volume ratio on days both are liquid (Binance >= $10M 7d avg)."""
    ratios = []
    for s, d in bg.items():
        b = bn.get(s)
        if not b:
            continue
        bmap = {r[0]: r[5] for r in b}
        for k in d[::7]:
            v = bmap.get(k[0])
            if v and v >= 10e6 and k[5] > 0:
                ratios.append(k[5] / v)
    return statistics.median(ratios), len(ratios)


def build_rows():
    bg = {s: fill_gaps(d) for s, d in load(BG, "daily").items()}
    bn = load(BN, "daily")
    scale, n_ratio = volume_scale(bg, bn)
    stale_bt.VOL_SCALE = scale
    C.LIQ_FLOOR = 10e6 * scale
    spot_bg = {s: {r[0]: r[5] for r in d} for s, d in load(BG, "spot_daily", 0).items()}
    spot_bn = {s: {r[0]: r[5] for r in d} for s, d in load(BN, "spot_daily", 0).items()}
    C.DATA = BN
    fund = C.load_funding()
    btc_rows = bg["BTCUSDT"]
    btc = (btc_rows, {r[0]: j for j, r in enumerate(btc_rows)})
    btc_by_t = {r[0]: r[4] for r in btc_rows}
    mkt = C.market_medians(bg, H)

    rows = []
    for sym, d in bg.items():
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
                "spot_bg": F.spot_share(d, i, spot_bg.get(sym)),
                "spot_bn": F.spot_share(d, i, spot_bn.get(sym)),
                "fund7": F.funding_mean(fund.get(sym), t + C.DAY - 1),
                "rs7": F.rel_strength(d, i, btc_by_t, 7),
                "rs30": F.rel_strength(d, i, btc_by_t, 30),
                "btc_sma50": sma, "btc30": b30,
                "dd_peak": F.drawdown_from_peak(d, i),
                "failed_rally": F.failed_rally(d, i),
                "age": F.age_days(d, i),
                "liq": C.avg_qv(d, i),
                "placebo": int(hashlib.md5(f"{sym}{t}".encode()).hexdigest(), 16) % 3,
            })
            rows.append(r)
    return rows, {"scale": scale, "n_ratio": n_ratio, "symbols": len(bg)}


T.CONT = ["spot_bg", "spot_bn", "fund7", "rs7", "rs30", "btc_sma50", "btc30", "dd_peak", "age", "liq"]
T.LABEL.update({"spot_bg": "spot/perp (Bitget spot)", "spot_bn": "spot/perp (Binance spot)"})


def _tests_for(rows):
    out = []
    isr = [r for r in rows if r["per"] == "IS"]
    for f in T.CONT:
        vals = sorted(r[f] for r in isr if r[f] is not None)
        if len(vals) < 30:
            continue
        lo, hi = vals[len(vals) // 3], vals[2 * len(vals) // 3]
        out.append((f"{T.LABEL.get(f, f)} low (<= {lo:.4g})", f, lambda r, f=f, lo=lo: r[f] is not None and r[f] <= lo))
        out.append((f"{T.LABEL.get(f, f)} high (>= {hi:.4g})", f, lambda r, f=f, hi=hi: r[f] is not None and r[f] >= hi))
    out.append(("B3 failed rally = yes", "failed_rally", lambda r: r["failed_rally"]))
    out.append(("no Bitget spot market", "spot_bg", lambda r: r["spot_bg"] is None))
    # transfer test: the exact thresholds chosen on Binance, applied unchanged
    for th in (0.17, 0.18):
        out.append((f"FIXED Bitget-spot share <= {th}", "spot_bg", lambda r, th=th: r["spot_bg"] is not None and r["spot_bg"] <= th))
        out.append((f"FIXED Binance-spot share <= {th}", "spot_bn", lambda r, th=th: r["spot_bn"] is not None and r["spot_bn"] <= th))
    out.append(("FIXED drawdown from 90d high <= -37%", "dd_peak", lambda r: r["dd_peak"] <= -0.37))
    out.append(("FIXED funding 7d <= 0.0058%", "fund7", lambda r: r["fund7"] is not None and r["fund7"] <= 5.8e-05))
    out.append(("FIXED beat BTC 7d by >= 32.5%", "rs7", lambda r: r["rs7"] is not None and r["rs7"] >= 0.325))
    for k in range(3):
        out.append((f"PLACEBO third {k}", "placebo", lambda r, k=k: r["placebo"] == k))
    return out


T.tests_for = _tests_for


def worse_rates(rows, pred, key="ex30"):
    """Share worse than market by period for a subset (the headline metric of the live lists)."""
    out = []
    for per in ("IS", "OOS", "HOLD"):
        v = [r[key] for r in rows if r["per"] == per and pred(r) and r.get(key) is not None]
        out.append(f"{per} n={len(v):4d} worse {sum(x < 0 for x in v) / len(v) * 100:3.0f}%" if v else f"{per} n=   0")
    return " | ".join(out)


def main():
    if "--cached" in sys.argv and os.path.exists(ROWS):
        saved = json.load(open(ROWS))
        rows, info = saved["rows"], saved["info"]
    else:
        rows, info = build_rows()
        json.dump({"rows": rows, "info": info}, open(ROWS, "w"))
    T.add_under(rows)
    with open(OUT, "w", encoding="utf-8") as out:
        print(f"Bitget data: {info['symbols']} perps; Bitget/Binance perp volume ratio (median, n={info['n_ratio']}) "
              f"= {info['scale']:.3f} -> floors scaled by this", file=out)
        print("\n=== Headline: share worse than market over 30 days (live-list metric)", file=out)
        sl = lambda f, th: (lambda r: r[f] is not None and 0 < r[f] <= th)
        for kind in ("exhausted", "stalled"):
            k = lambda r, kind=kind: r["kind"] == kind
            print(f"{kind:9s} all                         {worse_rates(rows, k)}", file=out)
            for f, nm in (("spot_bg", "Bitget spot"), ("spot_bn", "Binance spot")):
                for th in (0.17, 0.30, 0.50):
                    print(f"{kind:9s} {nm:12s} share <= {th:4.2f}    "
                          f"{worse_rates(rows, lambda r, k=k, f=f, th=th: k(r) and sl(f, th)(r))}", file=out)
            if kind == "stalled":
                for f in ("spot_bg", "spot_bn"):
                    print(f"{kind:9s} {f} <=0.17 & dd<=-37%      "
                          f"{worse_rates(rows, lambda r, k=k, f=f: k(r) and sl(f, 0.17)(r) and r['dd_peak'] <= -0.37)}", file=out)
        print("\n=== Spot/perp share distribution on IS signals (Bitget vs Binance spot)", file=out)
        for f in ("spot_bg", "spot_bn"):
            v = sorted(r[f] for r in rows if r["per"] == "IS" and r[f] is not None)
            if v:
                q = [v[int(len(v) * p)] for p in (0.1, 0.25, 0.5, 0.75, 0.9)]
                print(f"{f}: n={len(v)} p10/25/50/75/90 = " + " / ".join(f"{x:.3f}" for x in q), file=out)
        print("\n=== Unfiltered lists: mean excess vs Bitget liquid-market median", file=out)
        T.baseline_summary(rows, out)
        for kind in ("exhausted", "stalled"):
            for key in ("under30", "ex30"):
                T.evaluate([r for r in rows if r["kind"] == kind], kind, key, out)
    print(open(OUT, encoding="utf-8").read())


if __name__ == "__main__":
    main()
