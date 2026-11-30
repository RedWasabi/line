"""
Pump-exhaustion SHORT backtest engine (Binance USDT-M perpetuals, 1h execution).

Event   : completed daily candle (UTC) closes >= PUMP_PCT above previous daily close,
          previous day NOT a pump, quote volume >= MIN_QVOL, >= COOLDOWN_D days since the
          symbol's previous event. Signal becomes known at the daily close (t_sig).
Anchors : signal_high = event-day high, pre_close = previous day close (pre-pump price).

Every strategy returns at most one short trade per event. Execution rules (conservative):
  * entries at the OPEN of the hour after the decision bar closes (no intrabar look-ahead)
  * stop checked BEFORE target inside a bar; gap through stop fills at bar open
  * costs: COST_SIDE per side (taker fee + slippage) and actual funding from history
    (short RECEIVES positive funding, PAYS negative funding)
"""
import json
import math
import os
import statistics
import time
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
DAY_MS = 86_400_000
HOUR_MS = 3_600_000
COST_SIDE = 0.0015  # 0.05% taker + 0.10% slippage per side (alts)


# --------------------------------------------------------------------------- data
@dataclass
class Event:
    symbol: str
    day_open: int
    pump_pct: float
    signal_high: float
    pre_close: float
    event_close: float
    qvol: float
    listing_age_d: float
    hours: list = field(default_factory=list)    # dicts o,h,l,c,t,qv,tbq
    funding: list = field(default_factory=list)  # (time_ms, rate)
    btc_ret_7d: float = 0.0                      # BTC 7d return before event (regime)
    base_qvol7: float = 0.0                      # avg daily quote volume of the 7 days BEFORE the pump

    @property
    def t_sig(self):
        return self.day_open + DAY_MS

    @property
    def year(self):
        return time.gmtime(self.day_open / 1000).tm_year


def _parse_hours(raw):
    return [{"t": int(k[0]), "o": float(k[1]), "h": float(k[2]), "l": float(k[3]), "c": float(k[4]),
             "qv": float(k[7]), "tbq": float(k[10])} for k in raw]


def load_events(pump_pct=30.0, min_qvol=1_000_000, cooldown_d=7, require_prev_not_pump=True,
                min_base_qvol=0.0):
    """min_qvol: pump-day quote volume floor; min_base_qvol: 7-day pre-pump average daily
    quote volume floor (excludes thin coins whose volume only appeared on the pump day)."""
    cands = json.load(open(os.path.join(DATA, "event_candidates.json")))
    by_sym = {}
    for c in cands:
        by_sym.setdefault(c["symbol"], []).append(c["day_open"])

    btc = json.load(open(os.path.join(DATA, "daily", "BTCUSDT.json")))
    btc_close = {int(k[0]): float(k[4]) for k in btc}

    events = []
    for sym, days in by_sym.items():
        daily = json.load(open(os.path.join(DATA, "daily", f"{sym}.json")))
        idx = {int(k[0]): i for i, k in enumerate(daily)}
        first_open = int(daily[0][0])
        last_ev = None
        for d0 in sorted(days):
            i = idx[d0]
            prev_c, c, h, qv = float(daily[i - 1][4]), float(daily[i][4]), float(daily[i][2]), float(daily[i][7])
            pct = (c / prev_c - 1) * 100
            if pct < pump_pct or qv < min_qvol:
                continue
            pre = [float(daily[j][7]) for j in range(max(0, i - 7), i)]
            base_qv = sum(pre) / len(pre) if pre else 0.0
            if base_qv < min_base_qvol:
                continue
            if require_prev_not_pump and i >= 2:
                pp = (float(daily[i - 1][4]) / float(daily[i - 2][4]) - 1) * 100
                if pp >= pump_pct:
                    continue
            if last_ev is not None and d0 - last_ev < cooldown_d * DAY_MS:
                continue
            tag = time.strftime("%Y%m%d", time.gmtime(d0 / 1000))
            hp = os.path.join(DATA, "hourly", f"{sym}_{tag}.json")
            fp = os.path.join(DATA, "funding", f"{sym}_{tag}.json")
            if not os.path.exists(hp):
                continue
            hours = _parse_hours(json.load(open(hp)))
            if not hours:
                continue
            funding = []
            if os.path.exists(fp):
                funding = [(int(f["fundingTime"]), float(f["fundingRate"])) for f in json.load(open(fp))]
            b0, b7 = btc_close.get(d0 - DAY_MS), btc_close.get(d0 - 8 * DAY_MS)
            events.append(Event(sym, d0, pct, h, prev_c, c, qv, (d0 - first_open) / DAY_MS,
                                hours, funding, (b0 / b7 - 1) * 100 if b0 and b7 else 0.0, base_qv))
            last_ev = d0
    events.sort(key=lambda e: e.day_open)
    return events


# --------------------------------------------------------------------------- indicators
def ema_series(vals, n):
    out, k, e = [], 2 / (n + 1), None
    for i, v in enumerate(vals):
        if i < n - 1:
            out.append(None)
            continue
        e = sum(vals[:n]) / n if e is None else v * k + e * (1 - k)
        out.append(e)
    return out


def atr_series(bars, n=14):
    out, a = [None] * len(bars), None
    trs = [bars[0]["h"] - bars[0]["l"]]
    for i in range(1, len(bars)):
        pc = bars[i - 1]["c"]
        trs.append(max(bars[i]["h"] - bars[i]["l"], abs(bars[i]["h"] - pc), abs(bars[i]["l"] - pc)))
    for i in range(len(bars)):
        if i == n - 1:
            a = sum(trs[:n]) / n
        elif i >= n:
            a = (a * (n - 1) + trs[i]) / n
        out[i] = a
    return out


def rsi_series(closes, n=14):
    out = [None] * len(closes)
    if len(closes) <= n:
        return out
    g = [max(closes[i] - closes[i - 1], 0) for i in range(1, n + 1)]
    l_ = [max(closes[i - 1] - closes[i], 0) for i in range(1, n + 1)]
    ag, al = sum(g) / n, sum(l_) / n
    out[n] = 100 if al == 0 else 100 - 100 / (1 + ag / al)
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (n - 1) + max(d, 0)) / n
        al = (al * (n - 1) + max(-d, 0)) / n
        out[i] = 100 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


class Ctx:
    """Pre-computed per-event series. Index i refers to hourly bar i (closed at t+1h)."""

    def __init__(self, ev: Event):
        self.ev = ev
        b = ev.hours
        self.b = b
        closes = [x["c"] for x in b]
        self.ema20 = ema_series(closes, 20)
        self.ema50 = ema_series(closes, 50)
        self.atr = atr_series(b, 14)
        self.rsi = rsi_series(closes, 14)
        # first bar that opens at/after the signal time (daily close)
        self.i_sig = next((i for i, x in enumerate(b) if x["t"] >= ev.t_sig), None)

    def sell_ratio(self, i):
        qv = self.b[i]["qv"]
        return 1 - self.b[i]["tbq"] / qv if qv > 0 else 0.5


# --------------------------------------------------------------------------- execution
def simulate_short(ctx: Ctx, i_entry, stop=None, target=None, max_hold_h=24 * 7,
                   trail_atr=None, breakeven_r=None):
    """Short at OPEN of bar i_entry. Returns trade dict (net return as fraction of notional)."""
    b = ctx.b
    if i_entry is None or i_entry >= len(b):
        return None
    entry = b[i_entry]["o"]
    t_entry = b[i_entry]["t"]
    risk = (stop - entry) if stop else None
    exit_p, reason, mae, i_exit = None, "time", 0.0, None
    cur_stop = stop
    low_since = entry
    last = min(len(b) - 1, i_entry + max_hold_h - 1)
    for i in range(i_entry, last + 1):
        bar = b[i]
        mae = max(mae, (bar["h"] - entry) / entry)
        if cur_stop and bar["h"] >= cur_stop:
            # gap above the stop at a later bar's open fills at that open (worse)
            exit_p = max(bar["o"], cur_stop) if i > i_entry else max(entry, cur_stop)
            reason, i_exit = "stop", i
            break
        if target and bar["l"] <= target:
            exit_p = min(bar["o"], target) if i > i_entry else target
            reason, i_exit = "target", i
            break
        low_since = min(low_since, bar["l"])
        if trail_atr and ctx.atr[i]:
            ts = low_since + trail_atr * ctx.atr[i]
            cur_stop = min(cur_stop, ts) if cur_stop else ts
        if breakeven_r and risk and entry - bar["l"] >= breakeven_r * risk:
            cur_stop = min(cur_stop, entry) if cur_stop else entry
    if exit_p is None:
        i_exit = last
        exit_p = b[last]["c"]
    t_exit = b[i_exit]["t"] + HOUR_MS
    gross = (entry - exit_p) / entry
    fund = sum(r for (ft, r) in ctx.ev.funding if t_entry < ft <= t_exit)
    net = gross - 2 * COST_SIDE + fund
    return {"symbol": ctx.ev.symbol, "day": ctx.ev.day_open, "year": ctx.ev.year,
            "entry": entry, "exit": exit_p, "reason": reason, "gross": gross, "funding": fund,
            "net": net, "mae": mae, "hold_h": i_exit - i_entry + 1, "i_entry": i_entry,
            "entry_delay_h": i_entry - (ctx.i_sig or 0), "pump_pct": ctx.ev.pump_pct}


# --------------------------------------------------------------------------- stats
def summarize(trades):
    if not trades:
        return {"n": 0}
    r = [t["net"] for t in trades]
    wins = [x for x in r if x > 0]
    losses = [-x for x in r if x <= 0]
    mean = statistics.mean(r)
    sd = statistics.pstdev(r) if len(r) > 1 else 0.0
    return {
        "n": len(r),
        "win": len(wins) / len(r),
        "mean": mean,
        "median": statistics.median(r),
        "t": mean / (sd / math.sqrt(len(r))) if sd > 0 else 0.0,
        "pf": (sum(wins) / sum(losses)) if losses and sum(losses) > 0 else float("inf"),
        "worst": min(r),
        "mae_med": statistics.median(t["mae"] for t in trades),
        "mae_gt33": sum(t["mae"] > 0.33 for t in trades) / len(r),
        "funding_mean": statistics.mean(t["funding"] for t in trades),
    }


def bootstrap_ci(trades, iters=2000, seed=7):
    import random
    rng = random.Random(seed)
    r = [t["net"] for t in trades]
    if len(r) < 5:
        return (float("nan"), float("nan"))
    means = sorted(statistics.mean(rng.choices(r, k=len(r))) for _ in range(iters))
    return means[int(0.025 * iters)], means[int(0.975 * iters)]


def fmt(s):
    if s.get("n", 0) == 0:
        return "n=0"
    return (f"n={s['n']:4d} win={s['win']*100:5.1f}% mean={s['mean']*100:+6.2f}% "
            f"med={s['median']*100:+6.2f}% t={s['t']:+5.2f} PF={s['pf']:4.2f} "
            f"worst={s['worst']*100:+6.1f}% MAEmed={s['mae_med']*100:5.1f}% MAE>33%={s['mae_gt33']*100:4.1f}% "
            f"fund={s['funding_mean']*100:+.2f}%")
