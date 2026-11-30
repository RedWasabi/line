"""
Paper-trade log for the long-hold "post-pump exhaustion" short (research: reports/Short เหรียญหลังปั๊ม FOMO.md).

NO ORDERS ARE EVER SENT. This only records hypothetical trades so the rule can be forward-tested.

Event   : completed UTC daily candle closes >= +30% vs previous close, previous day not a pump,
          pump-day quote volume and 7-day pre-pump average volume above liquidity floors,
          7-day per-symbol cooldown.
Variants (each its own paper book, 10,000 USDT start):
  exhausted : wait (max 14 days) for a daily close >= 17.5% below the running peak that keeps
              <= 60% of the pump; short at the next run (~next daily open). Hold 60d, stop = peak x 1.2.
  day1      : short right after the pump day closes. Hold 60d, stop = pump-day high x 1.2.
Sizing  : risk 0.5% of book equity per trade -> notional = min(5%, 0.5% / stop distance) x equity.
Costs   : 0.15% per side + actual funding (USDT-M perps) when the futures API is reachable.

Data    : prefers Binance USDT-M futures (fapi). If fapi is unreachable (e.g. HTTP 451 on US-hosted
          CI runners) it falls back to Spot via data-api.binance.vision with spot liquidity floors;
          funding is then recorded as unknown (null).
State   : GitHub Gist file `paper_trades.json` (same Gist as watchlist.json).
"""
import json
import logging
import os
import time

import requests

logger = logging.getLogger(__name__)

GIST_ID = os.environ.get("GIST_ID")
GH_PAT = os.environ.get("GH_PAT")
PAPER_FILE = "paper_trades.json"

FAPI = "https://fapi.binance.com/fapi/v1"
SPOT = "https://data-api.binance.vision/api/v3"

DAY_MS = 86_400_000
HOUR_MS = 3_600_000
PUMP_PCT = 30.0
EXHAUST_PULLBACK = 0.175
EXHAUST_RETENTION = 0.60
WATCH_DAYS = 14
HOLD_DAYS = 60
STOP_MULT = 1.2
COOLDOWN_DAYS = 7
RISK_PER_TRADE = 0.005
MAX_NOTIONAL = 0.05
COST_SIDE = 0.0015
START_EQUITY = 10_000.0
# Liquidity floors (pump-day volume, 7d pre-pump average). Perp volume is far larger than spot.
FLOORS = {"fapi": (50e6, 10e6), "spot": (20e6, 4e6)}
VARIANTS = ("exhausted", "day1")
EXCLUDED_BASES = ("USDC", "FDUSD", "TUSD", "USDP", "DAI", "BUSD", "BTCDOM")


# ----------------------------------------------------------------------------- market data
class Market:
    """Thin Binance client. source = 'fapi' (USDT-M perps) or 'spot' (fallback)."""

    def __init__(self, source=None, session=None):
        self.s = session or requests.Session()
        self.source = source or self._detect()
        self.base = FAPI if self.source == "fapi" else SPOT

    def _detect(self):
        try:
            r = self.s.get(f"{FAPI}/ping", timeout=10)
            if r.status_code == 200:
                return "fapi"
            logger.warning(f"[paper] fapi unreachable (HTTP {r.status_code}); using spot fallback")
        except requests.RequestException as e:
            logger.warning(f"[paper] fapi unreachable ({type(e).__name__}); using spot fallback")
        return "spot"

    def _get(self, path, params=None):
        r = self.s.get(f"{self.base}{path}", params=params or {}, timeout=15)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code} {path}")
        return r.json()

    def tickers(self):
        """{symbol: {'last': float, 'chg': float, 'qvol': float}} for tradable USDT pairs."""
        out = {}
        for t in self._get("/ticker/24hr"):
            sym = t["symbol"]
            if not sym.endswith("USDT") or sym[:-4] in EXCLUDED_BASES:
                continue
            if self.source == "spot" and float(t.get("bidPrice", 0) or 0) <= 0:
                continue
            out[sym] = {"last": float(t["lastPrice"]), "chg": float(t["priceChangePercent"]),
                        "qvol": float(t["quoteVolume"])}
        return out

    def klines(self, sym, interval, limit=None, start=None):
        params = {"symbol": sym, "interval": interval}
        if limit:
            params["limit"] = limit
        if start:
            params["startTime"] = int(start)
        return [{"t": int(k[0]), "o": float(k[1]), "h": float(k[2]), "l": float(k[3]),
                 "c": float(k[4]), "qv": float(k[7]), "close_t": int(k[6])}
                for k in self._get("/klines", params)]

    def funding_sum(self, sym, start_ms, end_ms):
        """Sum of funding rates settled in (start, end]; None when not on futures data."""
        if self.source != "fapi":
            return None
        total, cur = 0.0, start_ms + 1
        try:
            while cur <= end_ms:
                rows = self._get("/fundingRate", {"symbol": sym, "startTime": cur, "endTime": end_ms, "limit": 1000})
                if not rows:
                    break
                total += sum(float(r["fundingRate"]) for r in rows)
                if len(rows) < 1000:
                    break
                cur = int(rows[-1]["fundingTime"]) + 1
        except Exception as e:
            logger.warning(f"[paper] funding fetch failed for {sym}: {type(e).__name__}")
            return None
        return total


# ----------------------------------------------------------------------------- state
def new_state():
    return {"version": 1, "last_scan_day": "", "watch": {}, "last_event": {},
            "books": {v: {"equity": START_EQUITY, "open": [], "closed": []} for v in VARIANTS}}


def load_paper_state():
    if not GIST_ID or not GH_PAT:
        return new_state()
    try:
        r = requests.get(f"https://api.github.com/gists/{GIST_ID}",
                         headers={"Authorization": f"token {GH_PAT}"}, timeout=15)
        if r.status_code == 200:
            f = r.json().get("files", {}).get(PAPER_FILE)
            if f and f.get("content"):
                st = json.loads(f["content"])
                base = new_state()
                base.update(st)
                for v in VARIANTS:
                    base["books"].setdefault(v, {"equity": START_EQUITY, "open": [], "closed": []})
                return base
        else:
            logger.error(f"[paper] Gist load failed: {r.status_code}")
            return None  # do not overwrite a state we could not read
    except Exception as e:
        logger.error(f"[paper] Gist load error: {type(e).__name__}")
        return None
    return new_state()


def save_paper_state(state, dry_run=False):
    if dry_run or not GIST_ID or not GH_PAT:
        logger.info("[paper] state not saved (DRY_RUN or no Gist credentials)")
        return
    try:
        r = requests.patch(f"https://api.github.com/gists/{GIST_ID}",
                           headers={"Authorization": f"token {GH_PAT}", "Accept": "application/vnd.github.v3+json"},
                           json={"files": {PAPER_FILE: {"content": json.dumps(state, indent=1)}}}, timeout=15)
        if r.status_code != 200:
            logger.error(f"[paper] Gist save failed: {r.status_code}")
    except Exception as e:
        logger.error(f"[paper] Gist save error: {type(e).__name__}")


# ----------------------------------------------------------------------------- logic
def _day_str(ms):
    return time.strftime("%Y-%m-%d", time.gmtime(ms / 1000))


def detect_pump(daily, floors):
    """daily: klines oldest->newest where daily[-1] is the still-open day and daily[-2] the
    just-closed candidate pump day. Returns event dict or None."""
    if len(daily) < 5:
        return None
    pump, prev, prev2 = daily[-2], daily[-3], daily[-4]
    if prev["c"] <= 0 or prev2["c"] <= 0:
        return None
    pct = (pump["c"] / prev["c"] - 1) * 100
    if pct < PUMP_PCT or (prev["c"] / prev2["c"] - 1) * 100 >= PUMP_PCT:
        return None
    min_qv, min_base = floors
    pre = [k["qv"] for k in daily[max(0, len(daily) - 9):-2]]
    if pump["qv"] < min_qv or not pre or sum(pre) / len(pre) < min_base:
        return None
    return {"pump_ts": pump["t"], "pump_day": _day_str(pump["t"]), "pct": round(pct, 1),
            "pre_close": prev["c"], "sig_high": pump["h"], "peak": pump["h"], "qvol": pump["qv"]}


def is_exhausted(watch, closed_day):
    """Updates running peak with the closed daily candle and tests the exhaustion condition."""
    watch["peak"] = max(watch["peak"], closed_day["h"])
    span = watch["sig_high"] - watch["pre_close"]
    if span <= 0:
        return False
    c = closed_day["c"]
    return c <= watch["peak"] * (1 - EXHAUST_PULLBACK) and (c - watch["pre_close"]) / span <= EXHAUST_RETENTION


def open_position(book, sym, variant, price, ref_high, now_ms, source):
    stop = ref_high * STOP_MULT
    if stop <= price:
        stop = price * STOP_MULT
    stop_dist = stop / price - 1
    frac = min(MAX_NOTIONAL, RISK_PER_TRADE / stop_dist)
    pos = {"sym": sym, "variant": variant, "entry_ts": now_ms, "entry": price, "stop": stop,
           "stop_dist": round(stop_dist, 4), "notional": round(frac * book["equity"], 2),
           "exit_due_ts": now_ms + HOLD_DAYS * DAY_MS, "last_check_ts": now_ms, "src": source}
    book["open"].append(pos)
    return pos


def close_position(book, pos, exit_price, now_ms, reason, funding):
    gross = (pos["entry"] - exit_price) / pos["entry"]
    net = gross - 2 * COST_SIDE + (funding or 0.0)
    pnl = pos["notional"] * net
    book["equity"] = round(book["equity"] + pnl, 2)
    rec = dict(pos, exit_ts=now_ms, exit=exit_price, reason=reason, gross=round(gross, 5),
               funding=None if funding is None else round(funding, 5), net=round(net, 5), pnl=round(pnl, 2))
    book["open"] = [p for p in book["open"] if p is not pos]
    book["closed"].append(rec)
    return rec


def update_positions(state, mkt, tick, now_ms):
    """Stop / time / delisting exits for every open paper position. Returns closed records."""
    closed = []
    for v in VARIANTS:
        book = state["books"][v]
        for pos in list(book["open"]):
            sym = pos["sym"]
            if sym not in tick:
                rec = close_position(book, pos, pos.get("last_price", pos["entry"]), now_ms, "delisted",
                                     mkt.funding_sum(sym, pos["entry_ts"], now_ms))
                closed.append(rec)
                continue
            last = tick[sym]["last"]
            pos["last_price"] = last
            high = last
            try:
                bars = mkt.klines(sym, "1h", start=pos["last_check_ts"] - HOUR_MS, limit=1000)
                # only bars that closed after the last check, excluding the entry-hour bar
                # (its high may pre-date the entry)
                entry_hour_end = (pos["entry_ts"] // HOUR_MS + 1) * HOUR_MS
                bars = [b for b in bars if b["close_t"] >= pos["last_check_ts"] and b["t"] >= entry_hour_end]
                if bars:
                    high = max(high, max(b["h"] for b in bars))
            except Exception as e:
                logger.warning(f"[paper] klines failed for {sym}: {type(e).__name__}")
            pos["last_check_ts"] = now_ms
            pos["mae"] = round(max(pos.get("mae", 0.0), high / pos["entry"] - 1), 4)
            if high >= pos["stop"]:
                closed.append(close_position(book, pos, pos["stop"], now_ms, "stop",
                                             mkt.funding_sum(sym, pos["entry_ts"], now_ms)))
            elif now_ms >= pos["exit_due_ts"]:
                closed.append(close_position(book, pos, last, now_ms, "time",
                                             mkt.funding_sum(sym, pos["entry_ts"], now_ms)))
    return closed


def daily_scan(state, mkt, tick, now_ms):
    """Once per UTC day: advance watch list (exhausted entries) and detect new pump days."""
    opened = []
    floors = FLOORS[mkt.source]
    open_syms = {v: {p["sym"] for p in state["books"][v]["open"]} for v in VARIANTS}

    # 1) exhausted variant: test yesterday's closed daily candle for every watched pump
    for sym, w in list(state["watch"].items()):
        if sym not in tick or now_ms > w["pump_ts"] + (WATCH_DAYS + 1) * DAY_MS:
            state["watch"].pop(sym, None)
            continue
        try:
            daily = mkt.klines(sym, "1d", limit=3)
        except Exception as e:
            logger.warning(f"[paper] daily klines failed for {sym}: {type(e).__name__}")
            continue
        closed_day = daily[-2] if len(daily) >= 2 else None
        if not closed_day or closed_day["t"] <= w["pump_ts"]:
            continue
        if is_exhausted(w, closed_day):
            if sym not in open_syms["exhausted"]:
                opened.append(open_position(state["books"]["exhausted"], sym, "exhausted",
                                            tick[sym]["last"], w["peak"], now_ms, mkt.source))
            state["watch"].pop(sym, None)

    # 2) new pump days (prefilter by rolling 24h change, confirm on the closed daily candle)
    cands = [s for s, t in tick.items() if t["chg"] >= PUMP_PCT * 0.8 and t["qvol"] >= floors[0] * 0.5]
    for sym in cands:
        last_ev = state["last_event"].get(sym, 0)
        if now_ms - last_ev < COOLDOWN_DAYS * DAY_MS:
            continue
        try:
            daily = mkt.klines(sym, "1d", limit=10)
        except Exception as e:
            logger.warning(f"[paper] daily klines failed for {sym}: {type(e).__name__}")
            continue
        ev = detect_pump(daily, floors)
        if not ev or now_ms - ev["pump_ts"] > 2 * DAY_MS:
            continue
        state["last_event"][sym] = ev["pump_ts"]
        state["watch"][sym] = ev
        if sym not in open_syms["day1"]:
            opened.append(open_position(state["books"]["day1"], sym, "day1",
                                        tick[sym]["last"], ev["sig_high"], now_ms, mkt.source))
    # keep last_event small
    state["last_event"] = {s: t for s, t in state["last_event"].items() if now_ms - t < 30 * DAY_MS}
    return opened


def book_stats(book):
    c = book["closed"]
    if not c:
        return f"equity {book['equity']:,.0f} | open {len(book['open'])} | closed 0"
    wins = sum(x["net"] > 0 for x in c)
    return (f"equity {book['equity']:,.0f} ({(book['equity']/START_EQUITY-1)*100:+.1f}%) | open {len(book['open'])} | "
            f"closed {len(c)} win {wins/len(c)*100:.0f}% avg {sum(x['net'] for x in c)/len(c)*100:+.1f}%")


def format_report(opened, closed, state, source):
    lines = ["🧪 <b>Paper Short (forward test — ไม่มีการส่งคำสั่งจริง)</b>"]
    if source != "fapi":
        lines.append("<i>ใช้ราคา Spot (เข้าถึง Futures API ไม่ได้) — ไม่ได้คิด funding</i>")
    for p in opened:
        lines.append(f"➕ {p['variant']}: <b>{p['sym'][:-4]}</b> short @ <code>{p['entry']:.6g}</code> "
                     f"stop <code>{p['stop']:.6g}</code> (+{p['stop_dist']*100:.0f}%) size {p['notional']:,.0f}")
    for r in closed:
        f = "n/a" if r["funding"] is None else f"{r['funding']*100:+.2f}%"
        lines.append(f"✖️ {r['variant']}: <b>{r['sym'][:-4]}</b> {r['reason']} @ <code>{r['exit']:.6g}</code> "
                     f"net <b>{r['net']*100:+.1f}%</b> (funding {f}) pnl {r['pnl']:+,.0f}")
    for v in VARIANTS:
        lines.append(f"📒 {v}: {book_stats(state['books'][v])}")
    return "\n".join(lines)


def run(now_ts, notify, dry_run=False, market=None, state=None):
    """Entry point called from binance_bot.main(). Never raises."""
    try:
        state = state if state is not None else load_paper_state()
        if state is None:
            logger.error("[paper] skipped: could not read paper state")
            return None
        mkt = market or Market()
        now_ms = int(now_ts * 1000)
        tick = mkt.tickers()
        closed = update_positions(state, mkt, tick, now_ms)
        opened = []
        today = _day_str(now_ms)
        scanned = False
        if state.get("last_scan_day") != today:
            opened = daily_scan(state, mkt, tick, now_ms)
            state["last_scan_day"] = today
            scanned = True
        state["source"] = mkt.source
        if opened or closed or scanned:
            notify(format_report(opened, closed, state, mkt.source))
        save_paper_state(state, dry_run=dry_run)
        return state
    except Exception as e:
        logger.error(f"[paper] run failed: {type(e).__name__}: {e}")
        return None
