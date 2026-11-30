"""Short-entry rule families. Each returns a trade dict or None for one event context."""
from engine import Ctx, simulate_short

HORIZON_H = 24 * 7  # every trade is closed no later than 7 days after the signal (t_sig)


def _max_hold(ctx, i_entry, horizon_h=HORIZON_H):
    return max(1, ctx.i_sig + horizon_h - i_entry)


def _no_new_high(ctx, i_from, i_to):
    hi = ctx.ev.signal_high
    return all(ctx.b[i]["h"] <= hi for i in range(i_from, min(i_to, len(ctx.b))))


def _stop_price(ctx, i_dec, entry_ref, kind, atr_k=0.5, lookback=12):
    if kind == "none":
        return None
    if kind == "signal_high":
        return ctx.ev.signal_high * 1.005
    if kind == "swing":
        lo = max(0, i_dec - lookback + 1)
        sh = max(ctx.b[i]["h"] for i in range(lo, i_dec + 1))
        return sh + atr_k * (ctx.atr[i_dec] or 0)
    if kind.startswith("pct"):
        return entry_ref * (1 + float(kind[3:]) / 100)
    raise ValueError(kind)


def _target(ctx, kind):
    if kind == "none":
        return None
    if kind == "pre_close":
        return ctx.ev.pre_close
    if kind == "half":  # 50% retrace of the pump
        return ctx.ev.pre_close + 0.5 * (ctx.ev.signal_high - ctx.ev.pre_close)
    raise ValueError(kind)


# ---------------------------------------------------------------- S0: immediate fade
def immediate(ctx: Ctx, stop="none", target="none"):
    i = ctx.i_sig
    if i is None or i >= len(ctx.b):
        return None
    st = _stop_price(ctx, max(i - 1, 0), ctx.b[i]["o"], stop)
    return simulate_short(ctx, i, st, _target(ctx, target), _max_hold(ctx, i))


# ---------------------------------------------------------------- S1: time-based wait
def wait_days(ctx: Ctx, days=3, stop="none", target="none"):
    """Enter N days after the signal if no new high above the event-day high meanwhile."""
    if ctx.i_sig is None:
        return None
    i_dec = ctx.i_sig + 24 * days
    if i_dec >= len(ctx.b) or not _no_new_high(ctx, ctx.i_sig, i_dec):
        return None
    st = _stop_price(ctx, i_dec - 1, ctx.b[i_dec]["o"], stop)
    return simulate_short(ctx, i_dec, st, _target(ctx, target), _max_hold(ctx, i_dec))


# ---------------------------------------------------------------- S2: current bot breakdown
def bot_breakdown(ctx: Ctx, drop_pct=14.0, window_h=72, stop="none", target="none"):
    """Approximates binance_bot.py fomo_breakdown: drop from running high > X%,
    close below 1h EMA20 and RSI < 50 -> short next open."""
    if ctx.i_sig is None:
        return None
    run_hi = ctx.ev.signal_high
    for i in range(ctx.i_sig, min(len(ctx.b) - 1, ctx.i_sig + window_h)):
        run_hi = max(run_hi, ctx.b[i]["h"])
        c = ctx.b[i]["c"]
        e, r = ctx.ema20[i], ctx.rsi[i]
        if e and r is not None and (run_hi - c) / run_hi * 100 > drop_pct and c < e and r < 50:
            st = _stop_price(ctx, i, ctx.b[i + 1]["o"], stop)
            return simulate_short(ctx, i + 1, st, _target(ctx, target), _max_hold(ctx, i + 1))
    return None


# ---------------------------------------------------------------- S3: zip V2 (quiet+break+retest+RR)
def zip_v2(ctx: Ctx, quiet_h=72, lookback=8, retest_h=12, tol=0.6, atr_k=0.5, min_rr=2.0,
           target="pre_close", window_h=168):
    if ctx.i_sig is None:
        return None
    b = ctx.b
    end = min(len(b) - 1, ctx.i_sig + window_h)
    if ctx.i_sig + quiet_h >= end or not _no_new_high(ctx, ctx.i_sig, ctx.i_sig + quiet_h):
        return None
    brk_i, brk_lvl = None, None
    for i in range(ctx.i_sig + quiet_h, end):
        if b[i]["h"] > ctx.ev.signal_high:
            return None  # invalidated
        if brk_i is not None and i - brk_i > retest_h:
            brk_i = brk_lvl = None
        if brk_i is not None and i > brk_i:
            if (b[i]["h"] >= brk_lvl * (1 - tol / 100) and b[i]["c"] < brk_lvl
                    and b[i]["c"] < b[i]["o"] and ctx.ema20[i] and b[i]["c"] < ctx.ema20[i]):
                stop = max(x["h"] for x in b[max(0, i - 11):i + 1]) + atk(ctx, i, atr_k)
                tgt = _target(ctx, target)
                risk, reward = stop - b[i]["c"], b[i]["c"] - (tgt or 0)
                if risk > 0 and tgt and reward / risk >= min_rr:
                    return simulate_short(ctx, i + 1, stop, tgt, _max_hold(ctx, i + 1, window_h))
        if brk_i is None and i >= lookback * 2:
            prior_sup = min(x["l"] for x in b[i - lookback:i])
            lh = max(x["h"] for x in b[i - lookback + 1:i + 1]) < max(x["h"] for x in b[i - 2 * lookback + 1:i - lookback + 1])
            if ctx.ema20[i] and b[i]["c"] < ctx.ema20[i] and b[i]["c"] < prior_sup and lh:
                brk_i, brk_lvl = i, prior_sup
    return None


def deep_flush(ctx: Ctx, min_pullback=17.5, max_retention=0.60, window_h=120, stop="peak",
               atr_k=0.5, target="pre_close", min_rr=None, horizon_h=168):
    """Rule built from the wave study (thresholds = IN-SAMPLE tercile cuts, fixed a priori):
    short only after the pump has been flushed — pullback from running peak >= min_pullback %,
    price has given back >= (1-max_retention) of the pump, 1h close < EMA20 and close < EMA50.
    Stop above the running peak (+atr_k*ATR) so a genuine new wave is cut, not ridden."""
    if ctx.i_sig is None:
        return None
    b, ev = ctx.b, ctx.ev
    peak = ev.signal_high
    span = ev.signal_high - ev.pre_close
    if span <= 0:
        return None
    for i in range(ctx.i_sig, min(len(b) - 1, ctx.i_sig + window_h)):
        peak = max(peak, b[i]["h"])
        c = b[i]["c"]
        if (peak - c) / peak * 100 < min_pullback:
            continue
        if (c - ev.pre_close) / span > max_retention:
            continue
        if not (ctx.ema20[i] and ctx.ema50[i] and c < ctx.ema20[i] and c < ctx.ema50[i]):
            continue
        if stop == "peak":
            st = peak + atr_k * (ctx.atr[i] or 0)
        elif stop.startswith("swingcap"):  # e.g. swingcap15: 12h swing high + k*ATR, max 15% above close
            cap = float(stop[8:]) / 100
            st = min(_stop_price(ctx, i, c, "swing", atr_k=atr_k), c * (1 + cap))
        else:
            st = _stop_price(ctx, i, c, stop, atr_k=atr_k)
        tgt = _target(ctx, target) if target != "none" else None
        if tgt is not None and tgt >= c:
            tgt = None
        if min_rr and st and tgt and (c - tgt) / (st - c) < min_rr:
            continue
        return simulate_short(ctx, i + 1, st, tgt, _max_hold(ctx, i + 1, horizon_h))
    return None


def recent_funding(ctx, i, hours=24):
    """Sum of funding settled in the `hours` before bar i closes (known at decision time)."""
    t_end = ctx.b[i]["t"] + 3_600_000
    return sum(r for (ft, r) in ctx.ev.funding if t_end - hours * 3_600_000 < ft <= t_end)


def filtered(base_fn, btc_max=None, fund_min=None, pump_max=None, **kw):
    """Wraps a strategy with pre-trade filters evaluated only on information known at entry:
    btc_max  : skip if BTC 7d return before the event > btc_max (avoid strong BTC bull regime)
    fund_min : skip if 24h funding sum before entry < fund_min (negative = squeeze risk)
    pump_max : skip mega-pumps above this % (often news/listing driven)"""
    def fn(ctx):
        if btc_max is not None and ctx.ev.btc_ret_7d > btc_max:
            return None
        if pump_max is not None and ctx.ev.pump_pct > pump_max:
            return None
        t = base_fn(ctx, **kw)
        if t and fund_min is not None:
            if recent_funding(ctx, max(t["i_entry"] - 1, 0)) < fund_min:
                return None
        return t
    return fn


def atk(ctx, i, k):
    return k * (ctx.atr[i] or 0)


# ---------------------------------------------------------------- S4: wait + 1h structure trigger
def wait_then_break(ctx: Ctx, quiet_h=48, lookback=12, sell_min=0.0, window_h=168,
                    stop="swing", atr_k=1.0, target="none", ema_filter=True):
    """After quiet_h with no new high, short the first 1h close that breaks the prior
    `lookback`-hour low (and is below EMA20 if ema_filter), optional taker-sell filter."""
    if ctx.i_sig is None:
        return None
    b = ctx.b
    start = ctx.i_sig + quiet_h
    end = min(len(b) - 1, ctx.i_sig + window_h)
    if start >= end or not _no_new_high(ctx, ctx.i_sig, start):
        return None
    for i in range(start, end):
        if b[i]["h"] > ctx.ev.signal_high:
            return None
        prior_low = min(x["l"] for x in b[i - lookback:i])
        if b[i]["c"] >= prior_low:
            continue
        if ema_filter and not (ctx.ema20[i] and b[i]["c"] < ctx.ema20[i]):
            continue
        if ctx.sell_ratio(i) < sell_min:
            continue
        st = _stop_price(ctx, i, b[i + 1]["o"], stop, atr_k=atr_k)
        return simulate_short(ctx, i + 1, st, _target(ctx, target), _max_hold(ctx, i + 1, window_h))
    return None
