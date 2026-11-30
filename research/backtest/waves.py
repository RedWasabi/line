"""
Multi-wave analysis: pump -> pause/pullback -> new high (2-3 waves) — the pattern that burns shorts.

1) Count waves per event in the 7 days after the signal: a wave = after a pullback >= PB% from the
   running peak, price exceeds that peak by >= EXT%.
2) "Naive short" = what most traders do: first 1h close below 1h EMA20 after a >= PB% pullback
   from the running peak (within 72h of the signal). Measure: does a NEW wave (high > peak at entry)
   follow within 72h? What is the trade result (7d horizon, no stop)?
3) Features known at that entry moment, bucketed into terciles (cut points from IN-SAMPLE only),
   with the new-wave rate and mean trade return per bucket, IS vs OOS -> which features predict
   continuation and are stable out of sample.
"""
import statistics
import sys

import engine as E
import strategies as S

PB = 10.0   # pullback % that defines a pause
EXT = 2.0   # new-high extension % that defines a new wave
SPLIT_MS = 1704067200000


def count_waves(ctx, horizon=168):
    b = ctx.b
    peak = ctx.ev.signal_high
    trough = peak
    in_pullback = False
    waves = 0
    max_ext = 0.0
    for i in range(ctx.i_sig, min(len(b), ctx.i_sig + horizon)):
        h, l = b[i]["h"], b[i]["l"]
        max_ext = max(max_ext, (h / ctx.ev.signal_high - 1) * 100)
        if in_pullback and h >= peak * (1 + EXT / 100):
            waves += 1
            in_pullback = False
            peak, trough = h, h
            continue
        if h > peak:
            peak = h
            trough = h
        trough = min(trough, l)
        if (peak - trough) / peak * 100 >= PB:
            in_pullback = True
    return waves, max_ext


def naive_entry(ctx, window=72):
    b = ctx.b
    peak = ctx.ev.signal_high
    for i in range(ctx.i_sig, min(len(b) - 1, ctx.i_sig + window)):
        peak = max(peak, b[i]["h"])
        c = b[i]["c"]
        if (peak - c) / peak * 100 >= PB and ctx.ema20[i] and c < ctx.ema20[i]:
            return i, peak
    return None, None


def features(ctx, i, peak):
    b, ev = ctx.b, ctx.ev
    c = b[i]["c"]
    pump_hours = [x for x in b if ev.day_open <= x["t"] < ev.t_sig]
    pump_vol_h = statistics.mean(x["qv"] for x in pump_hours) if pump_hours else 0
    vol6 = statistics.mean(x["qv"] for x in b[i - 5:i + 1])
    sells = [1 - x["tbq"] / x["qv"] for x in b[i - 5:i + 1] if x["qv"] > 0]
    i_peak = max(range(ctx.i_sig - 24, i + 1), key=lambda k: b[k]["h"])
    atr_pump = ctx.atr[ctx.i_sig - 1] or 0
    return {
        "pullback_pct": (peak - c) / peak * 100,
        "hours_since_peak": i - i_peak,
        "retention": (c - ev.pre_close) / (ev.signal_high - ev.pre_close) if ev.signal_high > ev.pre_close else 0,
        "vol_decay": vol6 / pump_vol_h if pump_vol_h else 1,
        "sell6": statistics.mean(sells) if sells else 0.5,
        "funding24": S.recent_funding(ctx, i),
        "higher_lows": float(min(x["l"] for x in b[i - 5:i + 1]) > min(x["l"] for x in b[i - 11:i - 5])),
        "ema20_gt_ema50": float(bool(ctx.ema50[i]) and ctx.ema20[i] > ctx.ema50[i]),
        "atr_compress": (ctx.atr[i] / atr_pump) if atr_pump else 1,
        "btc7d": ev.btc_ret_7d,
        "pump_pct": ev.pump_pct,
        "rsi": ctx.rsi[i] if ctx.rsi[i] is not None else 50,
        "listing_age_d": ev.listing_age_d,
    }


def main():
    pump = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    min_qvol = float(sys.argv[2]) if len(sys.argv) > 2 else 1e6
    min_base = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
    evs = E.load_events(pump_pct=pump, min_qvol=min_qvol, min_base_qvol=min_base)
    ctxs = [E.Ctx(e) for e in evs]
    ctxs = [c for c in ctxs if c.i_sig and c.i_sig + 168 < len(c.b) and c.i_sig >= 30]
    print(f"pump>={pump}%, pump-day vol>=${min_qvol/1e6:.0f}M, pre-pump 7d avg>=${min_base/1e6:.0f}M: "
          f"{len(ctxs)} events with full 7d hourly window")

    # 1) wave distribution
    dist = {}
    for c in ctxs:
        w, ext = count_waves(c)
        dist.setdefault(min(w, 3), []).append(ext)
    print(f"\n[1] Waves within 7d after signal (pullback>={PB}% then new high +{EXT}%)")
    for k in sorted(dist):
        lab = f"{k}{'+' if k == 3 else ''} wave(s)"
        exts = dist[k]
        print(f"  {lab:12s}: {len(exts):4d} events ({len(exts)/len(ctxs)*100:4.1f}%)  "
              f"median max-extension above signal high {statistics.median(exts):6.1f}%")

    # 2) naive short + 3) features
    rows = []
    for c in ctxs:
        i, peak = naive_entry(c)
        if i is None:
            continue
        nb = c.b[i + 1:i + 1 + 72]
        new_wave = any(x["h"] > peak for x in nb)
        max_up = max((x["h"] for x in nb), default=c.b[i]["c"]) / c.b[i + 1]["o"] - 1
        t = E.simulate_short(c, i + 1, None, None, max(1, c.i_sig + 168 - (i + 1)))
        rows.append({"oos": c.ev.day_open >= SPLIT_MS, "new_wave": new_wave, "max_up": max_up,
                     "net": t["net"], "mae": t["mae"], **features(c, i, peak)})

    for split in (False, True):
        rs = [r for r in rows if r["oos"] == split]
        if not rs:
            continue
        nw = [r for r in rs if r["new_wave"]]
        print(f"\n[2] Naive short after first {PB}% pullback + close<1hEMA20 ({'OOS' if split else 'IS'}): n={len(rs)}")
        print(f"  new wave above entry-peak within 72h: {len(nw)/len(rs)*100:.1f}%")
        print(f"  trade mean {statistics.mean(r['net'] for r in rs)*100:+.2f}%  median {statistics.median(r['net'] for r in rs)*100:+.2f}%")
        if nw:
            print(f"  when a new wave came: mean {statistics.mean(r['net'] for r in nw)*100:+.2f}%, "
                  f"median adverse move {statistics.median(r['max_up'] for r in nw)*100:.1f}%")

    is_rows = [r for r in rows if not r["oos"]]
    oos_rows = [r for r in rows if r["oos"]]
    print("\n[3] Feature terciles (cuts from IS): new-wave rate / mean net  |  IS  ->  OOS")
    fkeys = [k for k in rows[0] if k not in ("oos", "new_wave", "max_up", "net", "mae")]
    for k in fkeys:
        vals = sorted(r[k] for r in is_rows)
        if len(vals) < 30:
            continue
        q1, q2 = vals[len(vals) // 3], vals[2 * len(vals) // 3]
        line = f"  {k:16s} cuts[{q1:8.3f},{q2:8.3f}] "
        for rs, tag in ((is_rows, "IS"), (oos_rows, "OOS")):
            parts = []
            for lo, hi in ((-1e18, q1), (q1, q2), (q2, 1e18)):
                bucket = [r for r in rs if lo <= r[k] < hi] if hi != 1e18 else [r for r in rs if r[k] >= lo]
                if bucket:
                    parts.append(f"{sum(r['new_wave'] for r in bucket)/len(bucket)*100:3.0f}%/{statistics.mean(r['net'] for r in bucket)*100:+5.1f}%(n{len(bucket)})")
                else:
                    parts.append("-")
            line += f"{tag}: " + " ".join(parts) + "  "
        print(line)


if __name__ == "__main__":
    main()
