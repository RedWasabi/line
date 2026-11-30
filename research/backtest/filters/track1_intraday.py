"""
Track 1: do the bot's intraday bearish alerts (Tier1 / Breakdown / Pre-Drop Radar) point to coins
that fall, and which filters improve them?

Universe: every +20% day (pump-day quote volume >= $1M) on Binance perps 2021-2026 with 1h data
(data/hourly, window -3d..+12d). The bot's 15m spot logic is re-created on 1h perp bars:
  discovery : first hour from day-1 on with rolling 24h change >= +15% (bot adds top-10 gainers)
  hp        : running high since discovery
  BD        : drop from hp >= ATR-scaled threshold (2x 1h ATR% ~= 4x 15m ATR%, clamped per volume
              tier like get_atr_thresholds) AND close < 1h EMA20 AND red bar
  T1        : bearish exhaustion score (same 4 components as compute_bearish_exhaustion_score on
              1h bars) >= 60 (retail >= 75) AND close < 1h EMA20
  RADAR     : >= 4h since discovery with +15%, or >= 9h; close < EMA20; score >= 30 or drop >= 5%
Each kind fires at most once per 24h per event; scanning runs from discovery for 5 days.
Baseline: every hour in the same 5-day windows (= "any random moment of the same pump").
Outcome: return from next bar open to +24h / +72h / +168h close; new high above hp within horizon.
"""
import bisect
import hashlib
import json
import os
import statistics
import sys
import time

import common as C
import features as F
import engine as E

OUT = os.path.join(C.HERE, "track1_rows.json")
HZ = (24, 72, 168)
SCAN_H = 120


def load_hours(sym, d0):
    tag = time.strftime("%Y%m%d", time.gmtime(d0 / 1000))
    p = os.path.join(C.DATA, "hourly", f"{sym}_{tag}.json")
    if not os.path.exists(p):
        return None
    return [{"t": int(k[0]), "o": float(k[1]), "h": float(k[2]), "l": float(k[3]), "c": float(k[4]),
             "qv": float(k[7]), "n": int(k[8]), "tbq": float(k[10])} for k in json.load(open(p))]


def load_funding_window(sym, d0):
    tag = time.strftime("%Y%m%d", time.gmtime(d0 / 1000))
    p = os.path.join(C.DATA, "funding", f"{sym}_{tag}.json")
    if not os.path.exists(p):
        return []
    return [(int(f["fundingTime"]), float(f["fundingRate"])) for f in json.load(open(p))]


def thresholds(vol24, atr):
    if vol24 >= 20e6:
        return E_clamp(2 * atr, 6, 16) if atr else 9.0, False
    if vol24 >= 5e6:
        return E_clamp(2 * atr, 9, 22) if atr else 14.0, False
    return E_clamp(2.25 * atr, 14, 30) if atr else 20.0, True


def E_clamp(v, lo, hi):
    return max(lo, min(hi, v))


def score_bar(bars, i, hp, rsi, retail):
    b = bars[i]
    qv = b["qv"]
    sell = 1 - b["tbq"] / qv if qv > 0 else 0.5
    cvd = sum(2 * x["tbq"] - x["qv"] for x in bars[max(0, i - 2):i + 1])
    base = [x["qv"] for x in bars[max(0, i - 48):i]]
    med = statistics.median(base) if base else 0
    rvol = qv / med if med > 0 else 0
    rng = b["h"] - b["l"]
    wick = (b["h"] - max(b["o"], b["c"])) / rng if rng > 0 else 0
    s = 0
    if sell >= (0.62 if retail else 0.58) and cvd < 0:
        s += 30
    if wick >= 0.55 and rvol >= 1.5 and b["c"] >= hp * 0.92:
        s += 25
    r, rp = rsi[i], rsi[i - 1] if i > 0 else None
    div = False
    if i >= 28 and r is not None:
        prior = [x for x in rsi[i - 27:i - 5] if x is not None]
        ph = max(x["h"] for x in bars[i - 27:i - 5])
        rh = max(x["h"] for x in bars[i - 5:i + 1])
        rr = [x for x in rsi[i - 5:i + 1] if x is not None]
        if prior and rr and max(prior) >= 68 and rh >= ph * 0.985 and max(rr) <= max(prior) - 5:
            div = True
    if div or (r is not None and rp is not None and rp >= 75 and r < rp):
        s += 25
    if rvol >= 2.5 and b["c"] < b["o"] and sell >= 0.55:
        s += 20
    return s


def simulate(bars, d0):
    """Returns (alerts, baseline_indices, discovery_index)."""
    closes = [b["c"] for b in bars]
    ema = E.ema_series(closes, 20)
    atr = E.atr_series([{"h": b["h"], "l": b["l"], "c": b["c"]} for b in bars], 14)
    rsi = E.rsi_series(closes, 14)
    disc = None
    for i in range(24, len(bars)):
        if bars[i]["t"] >= d0 - C.DAY and bars[i - 24]["c"] > 0 and bars[i]["c"] / bars[i - 24]["c"] - 1 >= 0.15:
            disc = i
            break
    if disc is None:
        return [], [], None
    st, hp = bars[disc]["c"], bars[disc]["h"]
    last = {"bd": -10**9, "t1": -10**9, "radar": -10**9}
    alerts, base = [], []
    end = min(len(bars) - 1, disc + SCAN_H)
    for i in range(disc + 1, end):
        b = bars[i]
        hp = max(hp, b["h"])
        base.append((i, hp))
        vol24 = sum(x["qv"] for x in bars[max(0, i - 23):i + 1])
        atr_pct = atr[i] / b["c"] * 100 if atr[i] and b["c"] > 0 else None
        thr, retail = thresholds(vol24, atr_pct)
        drop = (hp - b["c"]) / hp * 100
        below = ema[i] is not None and b["c"] < ema[i]
        sc = score_bar(bars, i, hp, rsi, retail)
        age = i - disc
        cand = []
        if drop >= thr and below and b["c"] < b["o"]:
            cand.append("bd")
        if sc >= (75 if retail else 60) and below:
            cand.append("t1")
        if below and ((age >= 4 and b["c"] / st - 1 >= 0.15) or age >= 9) and (sc >= 30 or drop >= 5):
            cand.append("radar")
        for k in cand:
            if i - last[k] >= 24:
                last[k] = i
                alerts.append((k, i, hp, sc, drop))
    return alerts, base, disc


def outcome(bars, i, hp):
    r = {}
    if i + 1 >= len(bars):
        return None
    entry = bars[i + 1]["o"]
    for h in HZ:
        j = i + h
        if j >= len(bars):
            r[f"ret{h}"] = None
            r[f"nh{h}"] = None
            r[f"fell{h}"] = None
            continue
        ret = bars[j]["c"] / entry - 1
        r[f"ret{h}"] = ret
        r[f"fell{h}"] = -1.0 if ret < 0 else 0.0   # negated: more negative = more alerts fell
        r[f"nh{h}"] = 1.0 if max(x["h"] for x in bars[i + 1:j + 1]) > hp else 0.0
    return r


def point_features(sym, bars, i, hp, d, didx, spot, sectors, pumps, btc, btc_by_t, fund_win, pre_close):
    t = bars[i]["t"]
    day_t = t // C.DAY * C.DAY - C.DAY                     # last fully closed day
    j = didx.get(day_t)
    f = {"trades24": sum(x["n"] for x in bars[max(0, i - 23):i + 1]),
         "liq24": sum(x["qv"] for x in bars[max(0, i - 23):i + 1])}
    pre = [x["qv"] / x["n"] for x in bars[:72] if x["n"] > 0]
    rec = [x["qv"] / x["n"] for x in bars[max(0, i - 23):i + 1] if x["n"] > 0]
    f["whale"] = max(rec) / statistics.median(pre) if pre and rec else None
    span = hp - pre_close
    f["b1_exhausted"] = bool(span > 0 and bars[i]["c"] <= hp * 0.825 and (bars[i]["c"] - pre_close) / span <= 0.6)
    # B3: lower high after the peak bar
    pk = max(range(max(0, i - 72), i + 1), key=lambda k: bars[k]["h"])
    low, lower_high = None, False
    for k in range(pk + 1, i + 1):
        low = bars[k]["l"] if low is None else min(low, bars[k]["l"])
        if bars[k]["h"] >= low * 1.05 and bars[k]["h"] <= bars[pk]["h"] * 0.97:
            lower_high = True
    f["b3_lower_high"] = lower_high
    ft = [x for x in fund_win if x[0] <= t]
    f["fund3"] = sum(x[1] for x in ft[-3:]) / len(ft[-3:]) if ft else None
    if j is not None:
        f["spot_share"] = F.spot_share(d, j, spot)
        f["age"] = F.age_days(d, j)
        f["rs7"] = F.rel_strength(d, j, btc_by_t, 7)
        f["btc_sma50"], f["btc30"] = F.btc_regime(btc, day_t)
        f["sector_heat"] = F.sector_heat(sym, day_t, sectors, pumps)
    else:
        f.update({"spot_share": None, "age": None, "rs7": None, "btc_sma50": None, "btc30": None, "sector_heat": None})
    return f


def build_rows():
    daily = C.load_daily()
    spot = C.load_spot()
    sectors = C.load_sectors()
    btc_rows = daily["BTCUSDT"]
    btc = (btc_rows, {r[0]: j for j, r in enumerate(btc_rows)})
    btc_by_t = {r[0]: r[4] for r in btc_rows}
    pumps = {}
    for s, d in daily.items():
        for j in range(1, len(d)):
            if d[j - 1][4] > 0 and d[j][4] / d[j - 1][4] - 1 >= 0.30 and C.avg_qv(d, j) >= 5e6:
                for tag in sectors.get(s) or []:
                    pumps.setdefault(tag, []).append((s, d[j][0]))
    cands = json.load(open(os.path.join(C.DATA, "event_candidates.json")))
    alerts_rows, base_rows = [], []
    last_ev = {}
    for c in sorted(cands, key=lambda x: x["day_open"]):
        sym, d0 = c["symbol"], c["day_open"]
        if sym == "BTCUSDT" or d0 - last_ev.get(sym, -10**15) < 7 * C.DAY or sym not in daily:
            continue
        bars = load_hours(sym, d0)
        if not bars or len(bars) < 100:
            continue
        last_ev[sym] = d0
        d = daily[sym]
        didx = {r[0]: k for k, r in enumerate(d)}
        k0 = didx.get(d0)
        if k0 is None or k0 < 1:
            continue
        pre_close = d[k0 - 1][4]
        alerts, base, disc = simulate(bars, d0)
        if disc is None:
            continue
        fund_win = load_funding_window(sym, d0)
        per = C.period(d0)
        for i, hp in base[::6]:  # every 6th hour keeps the baseline light but representative
            o = outcome(bars, i, hp)
            if o:
                base_rows.append(dict(o, t=bars[i]["t"], per=per, sym=sym))
        for kind, i, hp, sc, drop in alerts:
            o = outcome(bars, i, hp)
            if not o:
                continue
            r = dict(o, kind=kind, t=bars[i]["t"], per=per, sym=sym, score=sc, drop=drop)
            r.update(point_features(sym, bars, i, hp, d, didx, spot.get(sym), sectors, pumps, btc, btc_by_t,
                                    fund_win, pre_close))
            r["placebo"] = int(hashlib.md5(f"{sym}{r['t']}".encode()).hexdigest(), 16) % 3
            alerts_rows.append(r)
    return alerts_rows, base_rows


CONT = ["trades24", "whale", "spot_share", "age", "fund3", "rs7", "btc_sma50", "btc30", "liq24", "sector_heat"]
BINS = ["b1_exhausted", "b3_lower_high"]
LABEL = {"trades24": "A1 trades 24h", "whale": "A2 whale trade size", "spot_share": "A3/A4 spot/perp vol",
         "age": "A5 listing age", "fund3": "B2 funding (last 3)", "rs7": "B5 RS vs BTC 7d",
         "btc_sma50": "B6 BTC vs SMA50", "btc30": "B6 BTC 30d", "liq24": "C3 volume 24h",
         "sector_heat": "B7 sector heat", "b1_exhausted": "B1 pullback>=17.5% & keep<=60%",
         "b3_lower_high": "B3 1h lower high"}


def tests_for(rows):
    out = []
    isr = [r for r in rows if r["per"] == "IS"]
    for f in CONT:
        vals = sorted(r[f] for r in isr if r.get(f) is not None)
        if len(vals) < 30:
            continue
        lo, hi = vals[len(vals) // 3], vals[2 * len(vals) // 3]
        if hi <= vals[0]:
            out.append((f"{LABEL[f]} > {vals[0]:.4g}", lambda r, f=f, m=vals[0]: r.get(f) is not None and r[f] > m))
            continue
        out.append((f"{LABEL[f]} low (<= {lo:.4g})", lambda r, f=f, lo=lo: r.get(f) is not None and r[f] <= lo))
        out.append((f"{LABEL[f]} high (>= {hi:.4g})", lambda r, f=f, hi=hi: r.get(f) is not None and r[f] >= hi))
    for f in BINS:
        out.append((f"{LABEL[f]} = yes", lambda r, f=f: bool(r.get(f))))
    out.append(("A3 has spot market", lambda r: r.get("spot_share") is not None))
    for k in range(3):
        out.append((f"PLACEBO third {k}", lambda r, k=k: r["placebo"] == k))
    return out


def summarize(rows, base, out):
    print("=== Alerts vs baseline (any hour of the same pump windows)", file=out)
    for per in ("IS", "OOS", "HOLD"):
        b = [r for r in base if r["per"] == per]
        for kind in ("t1", "bd", "radar"):
            a = [r for r in rows if r["per"] == per and r["kind"] == kind]
            parts = []
            for h in HZ:
                ra = [r[f"ret{h}"] for r in a if r[f"ret{h}"] is not None]
                rb = [r[f"ret{h}"] for r in b if r[f"ret{h}"] is not None]
                if not ra or not rb:
                    continue
                diff, ci, z = C.diff_test(a, b, f"fell{h}")
                parts.append(f"{h}h fell {sum(x < 0 for x in ra)/len(ra)*100:3.0f}% (base {sum(x < 0 for x in rb)/len(rb)*100:3.0f}%, "
                             f"z={-z:+4.1f}) med {statistics.median(ra)*100:+5.1f}% (base {statistics.median(rb)*100:+5.1f}%)")
            nh = [r["nh72"] for r in a if r["nh72"] is not None]
            print(f"{per:4s} {kind:5s} n={len(a):5d} | " + " | ".join(parts) +
                  (f" | newhigh72 {sum(nh)/len(nh)*100:3.0f}%" if nh else ""), file=out)


def evaluate(rows, kind, key, out):
    res = []
    for name, pred in tests_for(rows):
        line = {"name": name}
        for per in ("IS", "OOS"):
            pr = [r for r in rows if r["per"] == per]
            a = [r for r in pr if pred(r)]
            b = [r for r in pr if not pred(r)]
            diff, ci, z = C.diff_test(a, b, key)
            nh = [r["nh72"] for r in a if r["nh72"] is not None]
            line[per] = {"n": len(a), "diff": diff, "ci": ci, "z": z, "nh": sum(nh) / len(nh) if nh else float("nan")}
        res.append(line)
    bh = C.bh_pass([C.p_from_z(l["OOS"]["z"]) for l in res])
    print(f"\n######## {kind}: n IS={sum(r['per']=='IS' for r in rows)} OOS={sum(r['per']=='OOS' for r in rows)} "
          f"metric={key} (subset minus rest; negative = falls more)", file=out)
    for k, l in enumerate(res):
        i_, o_ = l["IS"], l["OOS"]
        ok = i_["diff"] < 0 and o_["diff"] < 0 and o_["ci"][1] < 0 and k in bh and o_["n"] >= 100 and i_["n"] >= 30
        l["pass"] = ok
        print(f"{'PASS' if ok else '    '} {l['name']:<38} IS n={i_['n']:5d} d={C.pct(i_['diff'])} z={i_['z']:+5.1f} | "
              f"OOS n={o_['n']:5d} d={C.pct(o_['diff'])} CI[{C.pct(o_['ci'][0])},{C.pct(o_['ci'][1])}] z={o_['z']:+5.1f} "
              f"newhigh72 {C.pct(o_['nh'])}", file=out)
    return res


def main():
    if "--cached" in sys.argv and os.path.exists(OUT):
        rows, base = json.load(open(OUT))
    else:
        rows, base = build_rows()
        json.dump([rows, base], open(OUT, "w"))
    with open(os.path.join(C.HERE, "track1_results.txt"), "w", encoding="utf-8") as out:
        summarize(rows, base, out)
        for kind in ("t1", "bd", "radar"):
            kr = [r for r in rows if r["kind"] == kind]
            for key in ("fell72", "ret72", "fell24", "ret168"):
                evaluate(kr, kind, key, out)
    print(open(os.path.join(C.HERE, "track1_results.txt"), encoding="utf-8").read()[:6000])


if __name__ == "__main__":
    main()
