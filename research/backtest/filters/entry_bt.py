"""
Entry-zone backtest: should a short be entered at a sell-limit ZONE above the signal close, or on a
confirmation, instead of at the next bar's open? Only the entry changes; exits are fixed per list.
Rules below were fixed on 2026-12-04 BEFORE running (from reports/จุดเข้า short สัญญาณ Fade Watch.md).

C = close of the signal bar, P = running peak (exhausted: stale_bt.exhausted_signals; flash: highest
high of the 72 h up to and including the alert bar), EMA20 / ATR14 at the signal bar, K = order life.

  A exhausted (all), daily Bitget          exit: TP -30% of entry, close of the 30th day from the fill
    A0 baseline: market at next open, stop entry +25%
    A1 C x 1.10 (7d, stop zone +25%)        A2 C x 1.15 (7d, stop zone +25%)
    A3 C + 0.382 (P - C) (7d, stop P x 1.05; no order if that stop is > 40% above the zone)
    A4 C + 0.50 (P - C)  (7d, same stop rule)
    A5 max(EMA20, C x 1.05) (7d, stop zone +25%)
    A6 confirmation: open after the first daily close below the signal-day low (within 7d), stop +25%
  B stalled spot <= 2.3x, daily Bitget     same exits; B0 = the rule that passed (next open, +25%)
    B1 C x 1.05   B2 C x 1.10   B3 C x 1.15   (7d, stop zone +25%)
    B4 EMA20 if EMA20 > C, else no order     B5 C + 1 ATR14     B6 confirmation as A6
  C flash Bitget 3/3 (cut from combine_track1_bitget_results.txt), hourly Binance bars
    exit: close 72 h after the fill, no TP. C0 baseline: next-hour open, stop +10%
    C1 C x 1.03 (24h)  C2 C x 1.06 (24h)  C3 C x 1.10 (72h)  C4 max(EMA20, C x 1.02) (24h)
    C5 C + 1 ATR14 (24h)  C6 C + 0.5 (P72 - C) (72h, stop P72 x 1.03; no order if > 20% above zone)
    zone rules: stop zone +10% unless noted.

Fill: first bar in i+1..i+K whose high >= zone x 1.002; fill price = zone even on a gap (conservative).
If that bar's high also reaches the stop -> stopped at the stop. TP checked from the next bar. Later bars
opening above the stop fill at the open. No fill -> result 0, no cost, never converted to a market order.
Costs 0.16% per side both legs, no maker rebate; Binance funding_full from fill to exit.
One position per coin: a pending order blocks the coin for K bars, a filled trade until exit.
Every rule uses the same signal set: signals need data for 7 + 30 days (flash 72 + 72 h) after them.
Random baseline (Fade Watch): the same rule on a random liquid Bitget perp on the same day (seed 7),
zone from that coin's own C / EMA / ATR, P = its 14-day high. Flash: all alerts (no random hourly data).
Main metric: mean net PER SIGNAL (no fill = 0).

Ranking / decision:
  Fade Watch: rank on IS+OOS (< 2026-06-01), decide on HOLD only (HOLD was viewed once before, for the
  market entry). Flash: rank on IS, decide on OOS; if no rule is eligible in IS, use the Fade Watch scheme.
  Eligible: >= 50 fills in the ranking period, fill rate >= 40%, 3x-liquidation share of fills <= 5%.
  PASS (decision period, all of): mean per signal > 0; weekly-clustered bootstrap 99.2% CI lower bound
  > 0 (Bonferroni over 6 rules); above the list baseline (A0/B0/C0); above the random / all-alerts
  baseline; fill rate >= 40%; 3x liquidation <= 5%.
  Sensitivity rows (K = 3 days; flash 72 h rules with K = 24 h) are printed but can't be chosen.
Descriptive bounce sizes are printed BEFORE any P&L. All rows are printed.
"""
import json
import os
import random
import statistics
import sys

import bitget_fade as BF
import common as C
import trade_bt as T

sys.path.insert(0, os.path.join(C.HERE, ".."))
import stale_bt  # noqa: E402

OUT = os.path.join(C.HERE, "entry_bt_results.txt")
CHOSEN = os.path.join(C.HERE, "entry_bt_chosen.json")
COST = T.COST_SIDE
FILL_BUF = 1.002
MIN_FILLS, MIN_FILL_RATE, MAX_LIQ3 = 50, 0.40, 0.05
D_NEED, H_NEED = 7 + 30, 72 + 72


# ----------------------------------------------------------------------------- indicators
def ema(vals, n=20):
    out, k, e = [None] * len(vals), 2 / (n + 1), None
    for i, v in enumerate(vals):
        if i == n - 1:
            e = sum(vals[:n]) / n
        elif i >= n:
            e = v * k + e * (1 - k)
        out[i] = e
    return out


def atr(d, n=14):
    out, a = [None] * len(d), None
    tr = [d[0][2] - d[0][3]] + [max(d[i][2] - d[i][3], abs(d[i][2] - d[i - 1][4]), abs(d[i][3] - d[i - 1][4]))
                                for i in range(1, len(d))]
    for i in range(len(d)):
        if i == n - 1:
            a = sum(tr[:n]) / n
        elif i >= n:
            a = (a * (n - 1) + tr[i]) / n
        out[i] = a
    return out


# ----------------------------------------------------------------------------- simulators
def limit_trade(d, i, zone, K, stop_px, tp, hold, fund, bar):
    """Sell limit at `zone` valid on bars i+1..i+K. Returns a dict; why == 'nofill' when it never fills."""
    for j in range(i + 1, i + K + 1):
        if d[j][2] >= zone * FILL_BUF:
            break
    else:
        return {"why": "nofill", "net": 0.0, "t": d[i][0], "t_in": d[i + 1][0], "t_out": d[i + K][0] + bar - 1}
    e, sp = zone, stop_px
    tg = e * (1 - tp) if tp else None
    px, why, j_out, fillstop = None, "time", j + hold - 1, False
    if d[j][2] >= sp:
        px, why, j_out, fillstop = sp, "stop", j, True
        mae = sp / e - 1
    else:
        mae = d[j][2] / e - 1
        for m in range(j + 1, j + hold):
            o, h, lo = d[m][1], d[m][2], d[m][3]
            if h >= sp:
                px = max(o, sp)
                mae = max(mae, px / e - 1)
                why, j_out = "stop", m
                break
            mae = max(mae, h / e - 1)
            if tg and lo <= tg:
                px, why, j_out = min(o, tg), "tp", m
                break
    if px is None:
        px = d[j_out][4]
    t_in, t_out = d[j][0], d[j_out][0] + bar - 1
    f, _ = T.funding_sum(fund, t_in, t_out)
    return {"net": (e - px) / e - 2 * COST + f, "mae": mae, "fund": f, "why": why, "fillstop": fillstop,
            "wait": j - i, "t": d[i][0], "t_in": t_in, "t_out": t_out}


def confirm_trade(d, i, K, stop, tp, hold, fund):
    lo0 = d[i][3]
    for m in range(i + 1, i + K + 1):
        if d[m][4] < lo0:
            t = T.trade_daily(d, m, stop, tp, hold, fund)
            if t:
                t.update(t=d[i][0], fillstop=False, wait=m + 1 - i)
            return t
    return {"why": "nofill", "net": 0.0, "t": d[i][0], "t_in": d[i + 1][0], "t_out": d[i + K][0] + C.DAY - 1}


def hourly_market(b, k, stop, hold, fund):
    e = b[k + 1][1]
    sp = e * (1 + stop)
    mae, px, why, j_out = 0.0, None, "time", k + hold
    for j in range(k + 1, k + hold + 1):
        o, h = b[j][1], b[j][2]
        if h >= sp:
            px = max(o, sp) if j > k + 1 else sp
            mae, why, j_out = max(mae, px / e - 1), "stop", j
            break
        mae = max(mae, h / e - 1)
    if px is None:
        px = b[k + hold][4]
    f, _ = T.funding_sum(fund, b[k + 1][0], b[j_out][0] + C.HOUR - 1)
    return {"net": (e - px) / e - 2 * COST + f, "mae": mae, "fund": f, "why": why, "fillstop": False, "wait": 1,
            "t": b[k][0], "t_in": b[k + 1][0], "t_out": b[j_out][0] + C.HOUR - 1}


# ----------------------------------------------------------------------------- rules
def daily_rules(kind):
    """name -> fn(ctx) returning a trade dict (or None if no data). ctx has d, i, c, p, ema, atr, fund."""
    TP, HOLD = 0.30, 30

    def mkt(x):
        t = T.trade_daily(x["d"], x["i"], 0.25, TP, HOLD, x["fund"])
        if t:
            t.update(fillstop=False, wait=1)
        return t

    def zone(fz, K=7, stop=None):
        def f(x):
            z = fz(x)
            if z is None:
                return {"why": "noorder", "net": 0.0, "t": x["d"][x["i"]][0], "t_in": x["d"][x["i"] + 1][0],
                        "t_out": x["d"][x["i"]][0]}
            sp = stop(x, z) if stop else z * 1.25
            if sp is None:
                return {"why": "noorder", "net": 0.0, "t": x["d"][x["i"]][0], "t_in": x["d"][x["i"] + 1][0],
                        "t_out": x["d"][x["i"]][0]}
            return limit_trade(x["d"], x["i"], z, K, sp, TP, HOLD, x["fund"], C.DAY)
        return f

    def fib(r):
        return lambda x: x["c"] + r * (x["p"] - x["c"]) if x["p"] and x["p"] > x["c"] else None

    def peak_stop(x, z):
        sp = x["p"] * 1.05
        return sp if sp <= z * 1.40 else None

    conf = lambda K: (lambda x: confirm_trade(x["d"], x["i"], K, 0.25, TP, HOLD, x["fund"]))
    pct = lambda m: (lambda x: x["c"] * m)
    if kind == "A":
        rules = {"A0 market next open": mkt,
                 "A1 C x1.10": zone(pct(1.10)), "A2 C x1.15": zone(pct(1.15)),
                 "A3 fib 0.382 of P-C": zone(fib(0.382), stop=peak_stop),
                 "A4 fib 0.50 of P-C": zone(fib(0.50), stop=peak_stop),
                 "A5 max(EMA20, C x1.05)": zone(lambda x: max(x["ema"], x["c"] * 1.05) if x["ema"] else None),
                 "A6 confirm close < signal low": conf(7)}
        sens = {"A1 K=3d": zone(pct(1.10), 3), "A2 K=3d": zone(pct(1.15), 3),
                "A3 K=3d": zone(fib(0.382), 3, peak_stop), "A4 K=3d": zone(fib(0.50), 3, peak_stop),
                "A5 K=3d": zone(lambda x: max(x["ema"], x["c"] * 1.05) if x["ema"] else None, 3),
                "A6 K=3d": conf(3)}
    else:
        e4 = lambda x: x["ema"] if x["ema"] and x["ema"] > x["c"] else None
        a5 = lambda x: x["c"] + x["atr"] if x["atr"] else None
        rules = {"B0 market next open (passed rule)": mkt,
                 "B1 C x1.05": zone(pct(1.05)), "B2 C x1.10": zone(pct(1.10)), "B3 C x1.15": zone(pct(1.15)),
                 "B4 EMA20 if above C": zone(e4), "B5 C + 1 ATR14": zone(a5),
                 "B6 confirm close < signal low": conf(7)}
        sens = {"B1 K=3d": zone(pct(1.05), 3), "B2 K=3d": zone(pct(1.10), 3), "B3 K=3d": zone(pct(1.15), 3),
                "B4 K=3d": zone(e4, 3), "B5 K=3d": zone(a5, 3), "B6 K=3d": conf(3)}
    return rules, sens


def hourly_rules():
    HOLD = 72

    def mkt(x):
        return hourly_market(x["d"], x["i"], 0.10, HOLD, x["fund"])

    def zone(fz, K, stop=None):
        def f(x):
            z = fz(x)
            sp = None if z is None else (stop(x, z) if stop else z * 1.10)
            if z is None or sp is None:
                return {"why": "noorder", "net": 0.0, "t": x["d"][x["i"]][0], "t_in": x["d"][x["i"] + 1][0],
                        "t_out": x["d"][x["i"]][0]}
            return limit_trade(x["d"], x["i"], z, K, sp, None, HOLD, x["fund"], C.HOUR)
        return f

    def p_stop(x, z):
        sp = x["p"] * 1.03
        return sp if sp <= z * 1.20 else None

    half = lambda x: x["c"] + 0.5 * (x["p"] - x["c"]) if x["p"] > x["c"] else None
    pct = lambda m: (lambda x: x["c"] * m)
    e4 = lambda x: max(x["ema"], x["c"] * 1.02) if x["ema"] else None
    a5 = lambda x: x["c"] + x["atr"] if x["atr"] else None
    rules = {"C0 market next hour": mkt,
             "C1 C x1.03 (24h)": zone(pct(1.03), 24), "C2 C x1.06 (24h)": zone(pct(1.06), 24),
             "C3 C x1.10 (72h)": zone(pct(1.10), 72), "C4 max(EMA20, C x1.02) (24h)": zone(e4, 24),
             "C5 C + 1 ATR14 (24h)": zone(a5, 24), "C6 0.5 of P72-C (72h)": zone(half, 72, p_stop)}
    sens = {"C3 K=24h": zone(pct(1.10), 24), "C6 K=24h": zone(half, 24, p_stop)}
    return rules, sens


# ----------------------------------------------------------------------------- stats
def ci_level(rows, lo_q, hi_q, reps=2000):
    groups = {}
    for r in rows:
        groups.setdefault(C.week(r["t"]), []).append(r["net"])
    weeks = list(groups)
    if len(weeks) < 2:
        return float("nan"), float("nan")
    rnd = random.Random(7)
    means = []
    for _ in range(reps):
        s = c = 0
        for _ in range(len(weeks)):
            g = groups[weeks[rnd.randrange(len(weeks))]]
            s += sum(g)
            c += len(g)
        means.append(s / c)
    means.sort()
    return means[int(reps * lo_q)], means[min(reps - 1, int(reps * hi_q))]


def summ(res, ci=False):
    if not res:
        return None
    fills = [r for r in res if r["why"] not in ("nofill", "noorder")]
    n, nf = len(res), len(fills)
    s = {"n": n, "fills": nf, "fill_rate": nf / n, "mean_sig": statistics.mean(r["net"] for r in res),
         "noorder": sum(r["why"] == "noorder" for r in res)}
    if fills:
        nets = [r["net"] for r in fills]
        s.update(mean_fill=statistics.mean(nets), win=sum(x > 0 for x in nets) / nf,
                 stop=sum(r["why"] == "stop" for r in fills) / nf,
                 fillstop=sum(r.get("fillstop", False) for r in fills) / nf,
                 wait=statistics.median(r["wait"] for r in fills),
                 liq={L: sum(r["mae"] >= 1 / L for r in fills) / nf for L in (2, 3, 5)},
                 p5=sorted(nets)[max(0, int(nf * 0.05) - 1)])
    if ci:
        s["ci95"] = C.clustered(res, "net")[3]
        s["ci992"] = ci_level(res, 0.004, 0.996)
    return s


def fmt(s):
    if not s:
        return "n=0"
    txt = f"sig {s['n']:4d} fill {s['fills']:4d} ({s['fill_rate']*100:3.0f}%) per-signal {s['mean_sig']*100:+6.2f}%"
    if s.get("noorder"):
        txt += f" [no order {s['noorder']}]"
    if s["fills"]:
        txt += (f" | per-fill {s['mean_fill']*100:+6.2f}% win {s['win']*100:3.0f}% stop {s['stop']*100:3.0f}%"
                f" (on fill bar {s['fillstop']*100:3.0f}%) wait {s['wait']:.0f} p5 {s['p5']*100:+5.1f}%"
                f" liq2/3/5x {s['liq'][2]*100:3.0f}/{s['liq'][3]*100:3.0f}/{s['liq'][5]*100:3.0f}%")
    if "ci992" in s:
        txt += (f" | CI95 [{s['ci95'][0]*100:+.2f},{s['ci95'][1]*100:+.2f}]"
                f" CI99.2 [{s['ci992'][0]*100:+.2f},{s['ci992'][1]*100:+.2f}]")
    return txt


def one_per_coin(res):
    out, busy = [], {}
    for r in sorted(res, key=lambda x: (x["t"], x["sym"])):
        if busy.get(r["sym"], -1) >= r["t_in"]:
            continue
        busy[r["sym"]] = max(r["t_out"], r["t_in"])
        out.append(r)
    return out


def split(res, rank_pers):
    rank = [r for r in res if C.period(r["t"]) in rank_pers]
    return rank


# ----------------------------------------------------------------------------- run one list
def run_list(name, ctxs, rand_ctxs, rules, sens, out, rank_pers, decide_per, base_label):
    """ctxs: list of signal contexts. rand_ctxs: parallel list of baseline contexts (or None)."""
    print(f"\n### {name}: {len(ctxs)} signals with enough data", file=out)
    results = {}
    for rn, fn in list(rules.items()) + list(sens.items()):
        res = []
        for x in ctxs:
            t = fn(x)
            if t:
                t["sym"] = x["sym"]
                res.append(t)
        results[rn] = one_per_coin(res)
    base_rand = {}
    for rn, fn in rules.items():
        res = []
        for x in rand_ctxs:
            if x is None:
                continue
            t = fn(x)
            if t:
                res.append(t)
        base_rand[rn] = res
    names = list(rules)
    base_name = names[0]
    pers = ("IS", "OOS", "HOLD")
    for rn in names + list(sens):
        print(f"  {rn}{'   (sensitivity, not eligible)' if rn in sens else ''}", file=out)
        for p in pers:
            sub = [r for r in results[rn] if C.period(r["t"]) == p]
            b = summ([r for r in base_rand.get(rn, []) if C.period(r["t"]) == p])
            print(f"     {p:4s} {fmt(summ(sub, ci=(p == decide_per)))}"
                  + (f" | {base_label} per-signal {b['mean_sig']*100:+.2f}%" if b else ""), file=out)
    # market-entry result split by whether the zone filled (selection diagnostic)
    print("  diagnostic: market-entry (baseline) result on signals the zone FILLED vs NOT (all periods)", file=out)
    mk = {(r["sym"], r["t"]): r["net"] for r in results[base_name] if r["why"] not in ("nofill", "noorder")}
    for rn in names[1:]:
        fl = [mk[(r["sym"], r["t"])] for r in results[rn] if r["why"] not in ("nofill", "noorder") and (r["sym"], r["t"]) in mk]
        nf = [mk[(r["sym"], r["t"])] for r in results[rn] if r["why"] in ("nofill", "noorder") and (r["sym"], r["t"]) in mk]
        f = lambda v: f"n={len(v):4d} mean {statistics.mean(v)*100:+6.2f}%" if v else "n=0"
        print(f"     {rn:32s} filled: {f(fl)} | not filled: {f(nf)}", file=out)
    # choice
    best = None
    for rn in names[1:]:
        s = summ([r for r in results[rn] if C.period(r["t"]) in rank_pers])
        if not s or s["fills"] < MIN_FILLS or s["fill_rate"] < MIN_FILL_RATE or s["liq"][3] > MAX_LIQ3:
            continue
        if best is None or s["mean_sig"] > best[1]:
            best = (rn, s["mean_sig"])
    if best is None:
        print(f"  CHOICE ({'+'.join(rank_pers)}): no eligible zone rule"
              f" (>= {MIN_FILLS} fills, fill rate >= 40%, 3x liq <= 5%)  ->  KEEP THE BASELINE ENTRY", file=out)
        return {"choice": None, "pass": False}
    rn = best[0]
    d = summ([r for r in results[rn] if C.period(r["t"]) == decide_per], ci=True)
    b0 = summ([r for r in results[base_name] if C.period(r["t"]) == decide_per])
    br = summ([r for r in base_rand.get(rn, []) if C.period(r["t"]) == decide_per])
    checks = {
        "mean > 0": bool(d and d["mean_sig"] > 0),
        "CI99.2 low > 0": bool(d and d["ci992"][0] > 0),
        f"beats {base_name.split()[0]}": bool(d and b0 and d["mean_sig"] > b0["mean_sig"]),
        f"beats {base_label}": bool(d and (br is None or d["mean_sig"] > br["mean_sig"])),
        "fill rate >= 40%": bool(d and d["fill_rate"] >= MIN_FILL_RATE),
        "3x liq <= 5%": bool(d and d["fills"] and d["liq"][3] <= MAX_LIQ3),
    }
    ok = all(checks.values())
    print(f"  CHOICE (ranked on {'+'.join(rank_pers)}): {rn}", file=out)
    print(f"     {decide_per} {fmt(d)}", file=out)
    print(f"     {base_name}: {fmt(b0)}", file=out)
    print(f"     {base_label}: {fmt(br)}", file=out)
    print("     checks: " + ", ".join(f"{k} {'ok' if v else 'NO'}" for k, v in checks.items()), file=out)
    print(f"  VERDICT: {'PASS' if ok else 'FAIL / NOT PROVEN'}", file=out)
    return {"choice": rn, "pass": ok, "decide": decide_per, "checks": checks, "stats": d,
            "baseline": b0, "rank": summ([r for r in results[rn] if C.period(r["t"]) in rank_pers])}


def bounce(ctxs, horizons, out, label):
    print(f"  bounce above C ({label}): max high over the next N bars / C - 1", file=out)
    for h in horizons:
        v = sorted(max(x["d"][j][2] for j in range(x["i"] + 1, x["i"] + h + 1)) / x["c"] - 1 for x in ctxs)
        if not v:
            continue
        q = lambda p: v[min(len(v) - 1, int(len(v) * p))]
        reach = " ".join(f">=+{k}%: {sum(x >= k / 100 for x in v) / len(v) * 100:3.0f}%" for k in (3, 5, 10, 15, 20))
        print(f"     next {h:3d} bars: n={len(v)} median {q(.5)*100:+5.1f}% p25 {q(.25)*100:+5.1f}%"
              f" p75 {q(.75)*100:+5.1f}% | {reach}", file=out)


# ----------------------------------------------------------------------------- A / B
def daily_ctx(sym, d, i, peak, emas, atrs, fund):
    return {"sym": sym, "d": d, "i": i, "c": d[i][4], "p": peak, "ema": emas[i], "atr": atrs[i], "fund": fund}


def part_fade(out):
    bg = {s: BF.fill_gaps(d) for s, d in BF.load(BF.BG, "daily").items()}
    idx = {s: {r[0]: i for i, r in enumerate(d)} for s, d in bg.items()}
    saved = json.load(open(BF.ROWS))
    rows, scale = saved["rows"], saved["info"]["scale"]
    stale_bt.VOL_SCALE = scale
    floor = 10e6 * scale
    fund = C.load_funding()
    emas = {s: ema([r[4] for r in d]) for s, d in bg.items()}
    atrs = {s: atr(d) for s, d in bg.items()}
    peaks = {}
    for s, d in bg.items():
        for i, pk, _ in stale_bt.exhausted_signals(d):
            peaks[(s, d[i][0])] = pk
    liquid = {}
    for s, d in bg.items():
        if s == "BTCUSDT":
            continue
        for i in range(14, len(d) - 1):
            if C.avg_qv(d, i) >= floor:
                liquid.setdefault(d[i][0], []).append(s)
    spot = lambda r: r.get("spot_bn") is not None and 0 < r["spot_bn"] <= 2.3
    lists = {"A": ("A. exhausted (all), daily Bitget", lambda r: r["kind"] == "exhausted"),
             "B": ("B. stalled spot <= 2.3x (live list), daily Bitget", lambda r: r["kind"] == "stalled" and spot(r))}
    chosen = {}
    for key, (name, pred) in lists.items():
        ctxs, rctx = [], []
        rnd = random.Random(7)
        for r in sorted((r for r in rows if pred(r)), key=lambda r: r["t"]):
            s = r["sym"]
            i = idx.get(s, {}).get(r["t"])
            if i is None or i + D_NEED >= len(bg[s]):
                continue
            pk = peaks.get((s, r["t"]))
            if key == "A" and pk is None:
                print(f"  warning: no peak for {s} {r['t']}", file=out)
            ctxs.append(daily_ctx(s, bg[s], i, pk, emas[s], atrs[s], fund.get(s)))
            cand = [x for x in liquid.get(r["t"], []) if x != s]
            rs = rnd.choice(cand) if cand else None
            ri = idx[rs].get(r["t"]) if rs else None
            if rs and ri is not None and ri >= 14 and ri + D_NEED < len(bg[rs]):
                rp = max(k[2] for k in bg[rs][ri - 13:ri + 1])
                rctx.append(daily_ctx(rs, bg[rs], ri, rp, emas[rs], atrs[rs], fund.get(rs)))
            else:
                rctx.append(None)
        print("\n" + "=" * 110 + f"\n{name}", file=out)
        for p in ("IS", "OOS", "HOLD"):
            print(f"  -- {p}", file=out)
            bounce([x for x in ctxs if C.period(x["d"][x["i"]][0]) == p], (3, 7), out, p)
        rules, sens = daily_rules(key)
        chosen[key] = run_list(name, ctxs, rctx, rules, sens, out, ("IS", "OOS"), "HOLD", "random coin")
        out.flush()
    return chosen


# ----------------------------------------------------------------------------- C
def part_flash(out):
    import track1_bitget as TB
    rows = json.load(open(TB.ROWS))[0]
    line = [ln for ln in open(TB.OUT, encoding="utf-8").read().splitlines() if ln.startswith("RESULT")][0]
    kv = dict(x.split("=") for x in line.split()[1:])
    cut, nospot = float(kv["cut"]), kv["nospot_pass"] == "True"
    files = T.hourly_index()
    fund = C.load_funding()

    def ctx(r):
        b = T.bars_for(files, r["sym"], r["t"])
        if not b:
            return None
        k = next((j for j, x in enumerate(b) if x[0] == r["t"]), None)
        if k is None or k < 72 or k + H_NEED >= len(b):
            return None
        closes = [x[4] for x in b[:k + 1]]
        e = ema(closes)[k]
        a = atr(b[:k + 1])[k]
        return {"sym": r["sym"], "d": list(b), "i": k, "c": b[k][4], "p": max(x[2] for x in b[k - 71:k + 1]),
                "ema": e, "atr": a, "fund": fund.get(r["sym"])}

    pairs = [(ctx(r), r) for r in rows]
    allc = [c for c, _ in pairs if c]
    three = [c for c, r in pairs if c and r["bg"] and TB.pts(r, cut, nospot) == 3]
    name = f"C. flash Bitget 3/3 (cut {cut:.2f}x), hourly Binance"
    print("\n" + "=" * 110 + f"\n{name}  (all alerts with data: {len(allc)})", file=out)
    for p in ("IS", "OOS", "HOLD"):
        print(f"  -- {p}", file=out)
        bounce([x for x in three if C.period(x["d"][x["i"]][0]) == p], (24, 72), out, p)
    rules, sens = hourly_rules()
    is_ok = False
    for rn, fn in list(rules.items())[1:]:          # same eligibility as run_list, after one-per-coin
        res = []
        for x in three:
            t = fn(x)
            if t:
                t["sym"] = x["sym"]
                res.append(t)
        s = summ([t for t in one_per_coin(res) if C.period(t["t"]) == "IS"])
        if s and s["fills"] >= MIN_FILLS and s["fill_rate"] >= MIN_FILL_RATE and s["liq"][3] <= MAX_LIQ3:
            is_ok = True
    rank, decide = (("IS",), "OOS") if is_ok else (("IS", "OOS"), "HOLD")
    # all-alerts baseline uses the same rule on every alert (parallel list, not matched per signal)
    return {"C": run_list(name, three, allc, rules, sens, out, rank, decide, "all alerts")}


def main():
    with open(OUT, "w", encoding="utf-8") as out:
        print(__doc__.strip() + "\n", file=out)
        chosen = {}
        if "--c-only" not in sys.argv:
            chosen.update(part_fade(out))
        if "--ab-only" not in sys.argv:
            chosen.update(part_flash(out))
    json.dump(chosen, open(CHOSEN, "w"), indent=1, default=str)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
