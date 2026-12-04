"""
Trade backtest: does SHORTING the signals make money after costs? (the lists so far only measured
"worse than the market"). Rules below were fixed on 2026-12-04 BEFORE running.

A. Fade Watch lists, daily Bitget candles (data_bitget/daily, gaps filled flat).
   Signals: bitget_fade_rows.json with the live filters:
     exhausted (all), exhausted star (Binance spot <= 2.3x Bitget perp),
     stalled spot <= 2.3x (the live list), stalled star (spot <= 2.3x and >= 37% under the 90d high).
   One open position per coin (a new signal on a coin still held is skipped).
   Entry: open of the day after the signal. Grid (24 cells):
     stop  none / +15% / +25% / +40% above entry, on daily highs (a later day opening above the stop
           fills at that open); take-profit none / -30% (stop is assumed hit first on the same day)
     hold  7 / 14 / 30 days, exit at the close.
B. Flash alerts (Breakdown + Radar, track1_rows.json deduplicated), hourly Binance perp bars
   (data/hourly, the -3d..+12d window around each pump). Lists: all alerts (the baseline), Bitget
   3-check score 3/3 on Bitget data (track1_bitget_rows.json, cut from its RESULT line).
   Entry: next hour's open. Grid (9 cells): stop +5% / +10% / +20%; hold 24 / 72 / 168 h.

Costs: 0.06% Bitget taker + 0.10% slippage per side. Funding: Binance funding_full rates settled
during the hold are ADDED to a short (positive funding is received). Bitget funding history is too short.
Liquidation proxy: share of trades whose max adverse excursion before exit >= 1/L (L = 2, 3, 5).

Choice and pass rule (fixed):
  per list, the cell with the highest IS mean net among cells with IS n >= 50 and 3x-liquidation share
  <= 5%. PASS = that cell's OOS mean net > 0, weekly-clustered bootstrap 95% CI lower bound > 0, and
  OOS mean above the baseline's OOS mean in the same cell. Baseline: A = the same rule on a random
  liquid Bitget perp on the same day (seed 7); B = all alerts. HOLD (2026-06+) is descriptive only.
  Every cell tried is printed (multiple-testing note): A 4 lists x 24 cells, B 2 lists x 9 cells.
"""
import bisect
import json
import os
import random
import statistics
import sys
import time

import bitget_fade as BF
import combine as CB
import common as C

OUT = os.path.join(C.HERE, "trade_bt_results.txt")
CHOSEN = os.path.join(C.HERE, "trade_bt_chosen.json")
COST_SIDE = 0.0016
STOPS_D = (None, 0.15, 0.25, 0.40)
TPS_D = (None, 0.30)
HOLDS_D = (7, 14, 30)
STOPS_H = (0.05, 0.10, 0.20)
HOLDS_H = (24, 72, 168)
MIN_N, MAX_LIQ3 = 50, 0.05


# ----------------------------------------------------------------------------- shared
def funding_sum(fund, t0, t1):
    if not fund:
        return 0.0, False
    ts = [f[0] for f in fund]
    a, b = bisect.bisect_right(ts, t0), bisect.bisect_right(ts, t1)
    return sum(f[1] for f in fund[a:b]), True


def stats(trades):
    if not trades:
        return None
    r = [t["net"] for t in trades]
    n = len(r)
    wins = [x for x in r if x > 0]
    loss = -sum(x for x in r if x <= 0)
    rs = sorted(r)
    _, mean, tst, ci = C.clustered(trades, "net")
    return {"n": n, "win": len(wins) / n, "mean": mean, "med": statistics.median(r),
            "pf": sum(wins) / loss if loss > 0 else float("inf"), "p5": rs[max(0, int(n * 0.05) - 1)],
            "ci": ci, "t": tst, "fund": statistics.mean(t["fund"] for t in trades),
            "liq": {L: sum(t["mae"] >= 1 / L for t in trades) / n for L in (2, 3, 5)},
            "stop": sum(t["why"] == "stop" for t in trades) / n}


def fmt(s):
    if not s:
        return "n=0"
    return (f"n={s['n']:4d} win {s['win']*100:3.0f}% mean {s['mean']*100:+6.2f}% med {s['med']*100:+6.2f}% "
            f"PF {s['pf']:4.2f} p5 {s['p5']*100:+6.1f}% CI[{s['ci'][0]*100:+5.2f},{s['ci'][1]*100:+5.2f}] "
            f"fund {s['fund']*100:+.2f}% stop {s['stop']*100:3.0f}% liq2/3/5x {s['liq'][2]*100:3.0f}/"
            f"{s['liq'][3]*100:3.0f}/{s['liq'][5]*100:3.0f}%")


def by_per(trades):
    return {p: [t for t in trades if C.period(t["t"]) == p] for p in ("IS", "OOS", "HOLD")}


def one_per_coin(trades):
    """Keep a trade only if the previous kept trade on that coin has exited before this entry."""
    out, busy = [], {}
    for t in sorted(trades, key=lambda x: x["t_in"]):
        if busy.get(t["sym"], -1) >= t["t_in"]:
            continue
        busy[t["sym"]] = t["t_out"]
        out.append(t)
    return out


# ----------------------------------------------------------------------------- A: daily
def trade_daily(d, i, stop, tp, hold, fund):
    """Short at open of d[i+1]; returns a trade dict or None when the hold is not fully in the data."""
    if i + hold >= len(d):
        return None
    e = d[i + 1][1]
    if e <= 0:
        return None
    sp = e * (1 + stop) if stop else None
    tg = e * (1 - tp) if tp else None
    mae, px, why, j_out = 0.0, None, "time", i + hold
    for j in range(i + 1, i + hold + 1):
        o, h, lo = d[j][1], d[j][2], d[j][3]
        if sp and h >= sp:
            px = max(o, sp) if j > i + 1 else sp
            mae = max(mae, px / e - 1)
            why, j_out = "stop", j
            break
        mae = max(mae, h / e - 1)
        if tg and lo <= tg:
            px = min(o, tg) if j > i + 1 else tg
            why, j_out = "tp", j
            break
    if px is None:
        px = d[i + hold][4]
    t_in, t_out = d[i + 1][0], d[j_out][0] + C.DAY - 1
    f, _ = funding_sum(fund, t_in, t_out)
    return {"net": (e - px) / e - 2 * COST_SIDE + f, "mae": mae, "fund": f, "why": why,
            "t": d[i][0], "t_in": t_in, "t_out": t_out}


def part_a(out):
    bg = {s: BF.fill_gaps(d) for s, d in BF.load(BF.BG, "daily").items()}
    idx = {s: {r[0]: i for i, r in enumerate(d)} for s, d in bg.items()}
    fund = C.load_funding()
    saved = json.load(open(BF.ROWS))
    rows, scale = saved["rows"], saved["info"]["scale"]
    floor = 10e6 * scale
    liquid = {}
    for s, d in bg.items():
        if s == "BTCUSDT":
            continue
        for i in range(7, len(d) - 1):
            if C.avg_qv(d, i) >= floor:
                liquid.setdefault(d[i][0], []).append(s)
    spot = lambda r: r.get("spot_bn") is not None and 0 < r["spot_bn"] <= 2.3
    lists = {
        "exhausted": lambda r: r["kind"] == "exhausted",
        "exhausted star": lambda r: r["kind"] == "exhausted" and spot(r),
        "stalled spot<=2.3 (live)": lambda r: r["kind"] == "stalled" and spot(r),
        "stalled star": lambda r: r["kind"] == "stalled" and spot(r) and r["dd_peak"] <= -0.37,
    }
    print("=" * 100 + "\nA. Fade Watch lists, daily Bitget candles", file=out)
    chosen = {}
    for name, pred in lists.items():
        sig = sorted((r for r in rows if pred(r) and r["sym"] in idx and r["t"] in idx[r["sym"]]),
                     key=lambda r: r["t"])
        rnd = random.Random(7)
        rand_pick = [(rnd.choice([s for s in liquid.get(r["t"], []) if s != r["sym"]] or [None]), r["t"])
                     for r in sig]
        print(f"\n### {name}: {len(sig)} signals", file=out)
        cells = []
        for stop in STOPS_D:
            for tp in TPS_D:
                for hold in HOLDS_D:
                    tr, base, skipped = [], [], 0
                    for r in sig:
                        t = trade_daily(bg[r["sym"]], idx[r["sym"]][r["t"]], stop, tp, hold, fund.get(r["sym"]))
                        if t:
                            t["sym"] = r["sym"]
                            tr.append(t)
                        else:
                            skipped += 1
                    for s, t0 in rand_pick:
                        if s and t0 in idx[s]:
                            t = trade_daily(bg[s], idx[s][t0], stop, tp, hold, fund.get(s))
                            if t:
                                base.append(t)
                    tr = one_per_coin(tr)
                    cells.append(((stop, tp, hold), by_per(tr), by_per(base), skipped))
        chosen[name] = report_cells(cells, out, lambda k: f"stop {'none' if k[0] is None else f'+{k[0]*100:.0f}%'}"
                                    f" tp {'none' if k[1] is None else f'-{k[1]*100:.0f}%'} hold {k[2]:2d}d")
    return chosen


# ----------------------------------------------------------------------------- B: hourly
def hourly_index():
    files = {}
    for f in os.listdir(os.path.join(C.DATA, "hourly")):
        sym, tag = f[:-5].rsplit("_", 1)
        d0 = int(time.mktime(time.strptime(tag, "%Y%m%d")) - time.timezone) * 1000
        files.setdefault(sym, []).append((d0, f))
    return files


_cache = {}


def bars_for(files, sym, t):
    for d0, f in files.get(sym, []):
        if d0 - 3 * C.DAY <= t < d0 + 12 * C.DAY:
            if f not in _cache:
                if len(_cache) > 400:
                    _cache.clear()
                raw = json.load(open(os.path.join(C.DATA, "hourly", f)))
                _cache[f] = [(int(k[0]), float(k[1]), float(k[2]), float(k[3]), float(k[4])) for k in raw]
            return _cache[f]
    return None


def trade_hourly(b, t, stop, hold, fund):
    k = next((j for j, x in enumerate(b) if x[0] == t), None)
    if k is None or k + hold >= len(b):
        return None
    e = b[k + 1][1]
    sp = e * (1 + stop)
    mae, px, why, j_out = 0.0, None, "time", k + hold
    for j in range(k + 1, k + hold + 1):
        o, h = b[j][1], b[j][2]
        if h >= sp:
            px = max(o, sp) if j > k + 1 else sp
            mae = max(mae, px / e - 1)
            why, j_out = "stop", j
            break
        mae = max(mae, h / e - 1)
    if px is None:
        px = b[k + hold][4]
    t_in, t_out = b[k + 1][0], b[j_out][0] + C.HOUR - 1
    f, _ = funding_sum(fund, t_in, t_out)
    return {"net": (e - px) / e - 2 * COST_SIDE + f, "mae": mae, "fund": f, "why": why,
            "t": t, "t_in": t_in, "t_out": t_out}


def part_b(out):
    import track1_bitget as TB
    rows = json.load(open(TB.ROWS))[0]
    res = open(TB.OUT, encoding="utf-8").read()
    line = [ln for ln in res.splitlines() if ln.startswith("RESULT")][0]
    kv = dict(x.split("=") for x in line.split()[1:])
    cut, nospot = float(kv["cut"]), kv["nospot_pass"] == "True"
    files = hourly_index()
    fund = C.load_funding()
    lists = {"all alerts (baseline)": lambda r: True,
             f"Bitget 3/3 (cut {cut:.2f}x{', no-spot passes' if nospot else ''})":
                 lambda r: r["bg"] and TB.pts(r, cut, nospot) == 3}
    print("\n" + "=" * 100 + "\nB. Flash alerts (Breakdown + Radar), hourly Binance perp bars", file=out)
    results = {}
    for name, pred in lists.items():
        sig = [r for r in rows if pred(r)]
        cells = {}
        for stop in STOPS_H:
            for hold in HOLDS_H:
                tr, skipped = [], 0
                for r in sig:
                    b = bars_for(files, r["sym"], r["t"])
                    t = trade_hourly(b, r["t"], stop, hold, fund.get(r["sym"])) if b else None
                    if t:
                        t["sym"] = r["sym"]
                        tr.append(t)
                    else:
                        skipped += 1
                cells[(stop, hold)] = (by_per(one_per_coin(tr)), skipped)
        results[name] = (len(sig), cells)
    base_name = list(lists)[0]
    chosen = {}
    for name, (n, cells) in results.items():
        print(f"\n### {name}: {n} alerts", file=out)
        cl = [(k, v[0], results[base_name][1][k][0], v[1]) for k, v in cells.items()]
        chosen[name] = report_cells(cl, out, lambda k: f"stop +{k[0]*100:.0f}% hold {k[1]:3d}h",
                                    baseline_label="all alerts")
    return chosen


# ----------------------------------------------------------------------------- choice
def report_cells(cells, out, label, baseline_label="random liquid coin"):
    best = None
    for key, per, base, skipped in cells:
        s_is = stats(per["IS"])
        print(f"  {label(key)}  (skipped, not enough data: {skipped})", file=out)
        for p in ("IS", "OOS", "HOLD"):
            s, b = stats(per[p]), stats(base[p])
            print(f"     {p:4s} {fmt(s)}  | {baseline_label}: {b['mean']*100:+6.2f}%" if b else f"     {p:4s} {fmt(s)}",
                  file=out)
        if s_is and s_is["n"] >= MIN_N and s_is["liq"][3] <= MAX_LIQ3 and (best is None or s_is["mean"] > best[1]):
            best = (key, s_is["mean"], per, base)
    if best is None:
        print("  CHOICE: no cell with IS n >= 50 and 3x-liquidation <= 5%  ->  NO TRADABLE RULE", file=out)
        return None
    key, _, per, base = best
    s, b = stats(per["OOS"]), stats(base["OOS"])
    ok = bool(s and s["mean"] > 0 and s["ci"][0] > 0 and (b is None or s["mean"] > b["mean"]))
    print(f"  CHOICE (IS only): {label(key)}", file=out)
    print(f"     OOS {fmt(s)}", file=out)
    print(f"     baseline OOS mean {b['mean']*100:+.2f}%" if b else "     baseline OOS n=0", file=out)
    print(f"     HOLD (descriptive) {fmt(stats(per['HOLD']))}", file=out)
    print(f"  VERDICT: {'PASS' if ok else 'FAIL'}", file=out)
    return {"key": list(key), "label": label(key), "pass": ok,
            "is": stats(per["IS"]), "oos": s, "hold": stats(per["HOLD"])}


def main():
    with open(OUT, "w", encoding="utf-8") as out:
        print(__doc__.strip() + "\n", file=out)
        chosen = {}
        if "--b-only" not in sys.argv:
            chosen["A"] = part_a(out)
            out.flush()
        if "--a-only" not in sys.argv:
            chosen["B"] = part_b(out)
    json.dump(chosen, open(CHOSEN, "w"), indent=1, default=str)
    print(open(OUT, encoding="utf-8").read())


if __name__ == "__main__":
    main()
