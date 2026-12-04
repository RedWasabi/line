"""
Fade monitor — a daily WATCH LIST of coins that pumped/ran up and look likely to fade.

ALERT ONLY. Nothing is bought, sold or simulated; it just lists coins and follows up on how
the listed coins moved afterwards so the lists can be judged honestly over time.

Lists (computed once per UTC day from closed daily candles):
  🎯 exhausted : within 14 days after a +30% day, the close is >= 17.5% below the running peak
                 and keeps <= 60% of the pump. Liquidity: pump-day volume and 7-day pre-pump
                 average above floors.
  🕰️ stalled   : has risen >= +100% off its 90-day base, the rise started >= 21 days ago,
                 no new high for >= 7 days, no +20% day in that time, and price is still
                 >= 30% above the base (has not gone back). 7-day average volume above floor.

Filter backtest (research/backtest/filters/, report "reports/Filter backtest เหรียญหมดแรง.md").
Measured against the same-day median of all liquid perps ("worse than market" over 30 days):
  exhausted              : 59% (2021-23) / 66% (2024-26/05) / 73% (holdout 2026-06..11)
  exhausted + ⭐ spot-light: 66% / 72% / 81%     (spot volume <= 17% of futures volume)
  stalled, unfiltered    : 52% / 53% / 60%      -> no better than any coin, so it is now FILTERED:
  stalled + spot-light   : 60% / 62% / 60%      (shown)
  stalled + spot-light + ⭐ >= 37% below the 90d high: 66% / 65% / 64%, new high within 30d only 5-11%
Coins with NO spot market at all did worse as fade candidates (they squeeze), so they are excluded
from the stalled list. 27-34% of exhausted coins still make a new high within 30 days.

Bitget re-test (reports/Backtest Fade Watch บน Bitget.md), Bitget perps + Binance spot, same periods,
"worse than market" over 30 days vs the Bitget liquid-market median:
  exhausted              : 56% / 61% / 71%
  exhausted + ⭐ spot-light: 80% / 71% / 86%     (Binance spot <= 2.3x Bitget perp volume = the 17% rule
                                                rescaled: Bitget perp volume is ~7.1% of Binance perp)
  stalled + spot-light   : 64% / 58% / 60%      (shown); + ⭐ >= 37% below the 90d high: 61% / 63% / 66%
  stalled, spot unknown  : 58% / 46% / 56%      (dropped since the spot request can fail; worse than base)
  All numbers above, plus squeeze share and the combined hit (worse and no >+30% squeeze), are in
  research/backtest/filters/recheck_results.txt (recheck.py). 2.3x was kept over the stalled IS tercile
  3.639x (OOS hit 57% vs 56%).

Data: FADE_SOURCE=bitget (default): Bitget USDT-M perps (reachable from GitHub Actions) + Binance spot
for the spot-light share. FADE_SOURCE=binance or Bitget unreachable: Binance USDT-M futures, falling back
to Spot data-api.binance.vision if futures is blocked (no spot-light filter then).
State: GitHub Gist file `fade_monitor.json` (same Gist as watchlist.json). Disable: FADE_MONITOR=0.
"""
import json
import logging
import math
import os
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from alert_score import PREFIX_RE, fallback_info, is_tokenized_stock, spot_candidates

logger = logging.getLogger(__name__)

GIST_ID = os.environ.get("GIST_ID")
GH_PAT = os.environ.get("GH_PAT")
STATE_FILE = "fade_monitor.json"

FAPI = "https://fapi.binance.com/fapi/v1"
SPOT = "https://data-api.binance.vision/api/v3"
BITGET = "https://api.bitget.com/api/v2/mix/market"
FADE_SOURCE = os.environ.get("FADE_SOURCE", "bitget").lower()
BITGET_GAP = 0.07   # seconds between Bitget requests (~14/s; the market-data limit is 20/s per IP)

DAY_MS = 86_400_000
# exhausted list
PUMP_PCT = 0.30
EXHAUST_PULLBACK = 0.175
EXHAUST_RETENTION = 0.60
WATCH_DAYS = 14
# stalled list
BASE_LOOKBACK = 90
MIN_AGE_DAYS = 21
RISE_MIN = 1.00
STALL_DAYS = 7
KEEP_MIN = 0.30
CALM_DAY_PCT = 0.20
# filters that passed the backtest (IS 2021-23 + OOS 2024-26, see module docstring)
# 7d spot quote volume / 7d futures quote volume ("futures-driven" coin). On Bitget the spot side is
# Binance spot (Bitget's own spot is too thin to separate coins), so the ratio is on another scale.
SPOT_SHARE_MAX = {"fapi": 0.17, "bitget": 2.3}
DEEP_DRAWDOWN = 0.37      # stalled ⭐: close >= 37% below the 90-day high
# follow-up
FOLLOW_DAYS = (14, 30, 60)
REFLAG_GAP_DAYS = 30
MAX_RESULTS = 1000
TOP_N = 12
KLINE_LIMIT = 100
# Liquidity floors (pump-day volume, 7-day average volume). Perp volume is far larger than spot.
# Bitget perp volume is ~7.1% of Binance perp volume (median over 30k coin-days); floors scaled by that.
FLOORS = {"fapi": (50e6, 10e6), "spot": (20e6, 4e6), "bitget": (3.5e6, 0.7e6)}
EXCLUDED_BASES = ("USDC", "FDUSD", "TUSD", "USDP", "DAI", "BUSD", "BTCDOM")


# ----------------------------------------------------------------------------- market data
class Market:
    """Thin market client. source = 'bitget' (Bitget USDT-M perps), 'fapi' (Binance USDT-M perps)
    or 'spot' (Binance spot fallback)."""

    def __init__(self, source=None, session=None):
        self.s = session or requests.Session()
        self._lock, self._last = threading.Lock(), 0.0
        self.source = source or self._detect()
        self.base = {"fapi": FAPI, "spot": SPOT, "bitget": BITGET}[self.source]

    def _detect(self):
        if FADE_SOURCE == "bitget":
            try:
                r = self.s.get(f"{BITGET}/tickers", params={"productType": "USDT-FUTURES", "symbol": "BTCUSDT"},
                               timeout=10)
                if r.status_code == 200:
                    return "bitget"
                logger.warning(f"[fade] Bitget unreachable (HTTP {r.status_code}); trying Binance")
            except requests.RequestException as e:
                logger.warning(f"[fade] Bitget unreachable ({type(e).__name__}); trying Binance")
        try:
            r = self.s.get(f"{FAPI}/ping", timeout=10)
            if r.status_code == 200:
                return "fapi"
            logger.warning(f"[fade] fapi unreachable (HTTP {r.status_code}); using spot fallback")
        except requests.RequestException as e:
            logger.warning(f"[fade] fapi unreachable ({type(e).__name__}); using spot fallback")
        return "spot"

    def _get(self, path, params=None):
        if self.source == "bitget":
            return self._bitget(path, params)
        r = self.s.get(f"{self.base}{path}", params=params or {}, timeout=15)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code} {path}")
        return r.json()

    def _bitget(self, path, params=None):
        params = dict(params or {}, productType="USDT-FUTURES")
        err = "no response"
        for attempt in range(4):
            with self._lock:
                wait = self._last + BITGET_GAP - time.time()
                if wait > 0:
                    time.sleep(wait)
                self._last = time.time()
            try:
                r = self.s.get(f"{BITGET}{path}", params=params, timeout=15)
            except requests.RequestException as e:
                err = type(e).__name__
                time.sleep(1 + attempt)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                err = f"HTTP {r.status_code}"
                time.sleep(1 + 2 * attempt)
                continue
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code} {path}")
            d = r.json()
            if d.get("code") != "00000":
                raise RuntimeError(f"Bitget {d.get('code')} {path}")
            return d["data"]
        raise RuntimeError(f"{err} {path}")

    def crypto_perps(self):
        """Bitget: perps not flagged isRwa (tokenized stocks/ETFs/commodities). Binance: USDT-M perpetuals whose underlying is a crypto coin (drops stock/ETF/commodity 'TradFi'
        perps such as NVDL or UVXY). None if exchangeInfo cannot be read (then no filtering)."""
        try:
            if self.source == "bitget":
                return {c["symbol"] for c in self._get("/contracts") if c.get("isRwa") != "YES"
                        and c.get("symbolStatus") == "normal" and c.get("symbolType", "perpetual") == "perpetual"}
            return {s["symbol"] for s in self._get("/exchangeInfo")["symbols"]
                    if s.get("contractType") == "PERPETUAL" and s.get("underlyingType") == "COIN"
                    and s.get("status") == "TRADING"}
        except Exception as e:
            logger.warning(f"[fade] exchangeInfo failed: {type(e).__name__}")
            return None

    def tickers(self, tradfi=None):
        """{symbol: {'last': float, 'chg': float, 'qvol': float}} for tradable crypto USDT pairs.
        Stock/ETF perps are dropped via exchangeInfo (futures) or the tokenized-stock rule (spot)."""
        out = {}
        allowed = self.crypto_perps() if self.source != "spot" else None
        if self.source == "bitget":
            rows = [{"symbol": t["symbol"], "lastPrice": t["lastPr"], "quoteVolume": t["quoteVolume"],
                     "priceChangePercent": float(t["change24h"]) * 100} for t in self._get("/tickers")]
        else:
            rows = self._get("/ticker/24hr")
        for t in rows:
            sym = t["symbol"]
            if not sym.endswith("USDT") or sym[:-4] in EXCLUDED_BASES:
                continue
            if allowed is not None and sym not in allowed:
                continue
            if tradfi and self.source != "bitget" and is_tokenized_stock(sym, tradfi):   # Bitget: isRwa
                continue
            if self.source == "spot" and float(t.get("bidPrice", 0) or 0) <= 0:
                continue
            out[sym] = {"last": float(t["lastPrice"]), "chg": float(t["priceChangePercent"]),
                        "qvol": float(t["quoteVolume"])}
        return out

    def spot_qv(self, sym, days=7):
        """{day_open_ms: spot quote volume} for the spot pair of a perp (1000PEPEUSDT -> PEPEUSDT).
        {} when the coin has no spot market; None when it cannot be determined."""
        for spot_sym in spot_candidates(sym):   # 1000PEPE -> PEPE, but 1000SATS stays 1000SATS on spot
            try:
                r = self.s.get(f"{SPOT}/klines", params={"symbol": spot_sym, "interval": "1d", "limit": days + 2},
                               timeout=15)
            except requests.RequestException:
                return None
            if r.status_code == 400:
                continue
            if r.status_code != 200:
                return None
            return {int(k[0]): float(k[7]) for k in r.json()}
        return {}

    def klines(self, sym, interval, limit=None):
        if self.source == "bitget":
            return self._bitget_daily(sym, limit or KLINE_LIMIT)
        params = {"symbol": sym, "interval": interval}
        if limit:
            params["limit"] = limit
        return [{"t": int(k[0]), "o": float(k[1]), "h": float(k[2]), "l": float(k[3]),
                 "c": float(k[4]), "qv": float(k[7]), "close_t": int(k[6])}
                for k in self._get("/klines", params)]

    def _bitget_daily(self, sym, limit):
        """Closed UTC daily candles, oldest->newest. Bitget serves at most 90 per request, so this pages
        backwards; the next page ends at first + 1 day (Bitget leaves out the bar just before endTime)."""
        rows, end = {}, int(time.time() // 86400 * 86400 * 1000)
        while len(rows) < limit:
            page = self._get("/history-candles", {"symbol": sym, "granularity": "1Dutc",
                                                  "endTime": str(end), "limit": "200"})
            if not page:
                break
            for k in page:
                rows[int(k[0])] = k
            first = min(int(k[0]) for k in page)
            if first + DAY_MS >= end:
                break
            end = first + DAY_MS
        return [{"t": t, "o": float(k[1]), "h": float(k[2]), "l": float(k[3]), "c": float(k[4]),
                 "qv": float(k[6]), "close_t": t + DAY_MS - 1} for t, k in sorted(rows.items())][-limit:]


# ----------------------------------------------------------------------------- state
def new_state():
    return {"version": 2, "last_scan_day": "", "flags": {}, "results": []}


def state_from_content(content):
    """Builds state from the raw fade_monitor.json text (None/empty -> fresh state)."""
    st = new_state()
    if content:
        st.update(json.loads(content))
    return st


def active_flags(state, now_ts, max_age_days=2):
    """{symbol: 'exhausted'|'stalled'} for coins on the latest daily lists (not invalidated by a new high).
    Keyed by the perp symbol and also its spot name (1000PEPEUSDT -> PEPEUSDT) for the spot-based bot."""
    if not state:
        return {}
    now_ms = int(now_ts * 1000)
    out = {}
    for s, f in state.get("flags", {}).items():
        if not f.get("newhigh") and now_ms - f.get("last_seen", f.get("ts", 0)) <= max_age_days * DAY_MS:
            out[s] = f["kind"]
            out.setdefault(PREFIX_RE.sub("", s), f["kind"])
    return out


def load_state():
    if not GIST_ID or not GH_PAT:
        return new_state()
    try:
        r = requests.get(f"https://api.github.com/gists/{GIST_ID}",
                         headers={"Authorization": f"token {GH_PAT}"}, timeout=15)
        if r.status_code != 200:
            logger.error(f"[fade] Gist load failed: {r.status_code}")
            return None  # do not overwrite a state we could not read
        f = r.json().get("files", {}).get(STATE_FILE) or {}
        return state_from_content(f.get("content"))
    except Exception as e:
        logger.error(f"[fade] Gist load error: {type(e).__name__}")
        return None


def save_state(state, dry_run=False):
    if dry_run or not GIST_ID or not GH_PAT:
        logger.info("[fade] state not saved (DRY_RUN or no Gist credentials)")
        return
    try:
        r = requests.patch(f"https://api.github.com/gists/{GIST_ID}",
                           headers={"Authorization": f"token {GH_PAT}", "Accept": "application/vnd.github.v3+json"},
                           json={"files": {STATE_FILE: {"content": json.dumps(state, indent=1)}}}, timeout=15)
        if r.status_code != 200:
            logger.error(f"[fade] Gist save failed: {r.status_code}")
    except Exception as e:
        logger.error(f"[fade] Gist save error: {type(e).__name__}")


# ----------------------------------------------------------------------------- signals
def _day_str(ms):
    return time.strftime("%Y-%m-%d", time.gmtime(ms / 1000))


def closed_only(daily, now_ms):
    return [k for k in daily if k["close_t"] < now_ms]


def fill_gaps(d):
    """Fills missing daily candles (exchange maintenance days) with a flat zero-volume candle at the
    previous close, so "day i" stays calendar day i (same as the Bitget backtest)."""
    if not d:
        return d
    out = [d[0]]
    for k in d[1:]:
        while k["t"] - out[-1]["t"] > DAY_MS:
            p = out[-1]
            t = p["t"] + DAY_MS
            out.append({"t": t, "o": p["c"], "h": p["c"], "l": p["c"], "c": p["c"], "qv": 0.0,
                        "close_t": t + DAY_MS - 1})
        if k["t"] > out[-1]["t"]:
            out.append(k)
    return out


def _avg_qv(d, a, b):
    seg = d[max(0, a):b]
    return sum(k["qv"] for k in seg) / len(seg) if seg else 0.0


def exhausted_info(d, floors):
    """d: closed daily candles, oldest->newest. Tests the last close against every +30% day in
    the previous WATCH_DAYS days (latest pump first) and returns the first pump it qualifies for,
    or None. Like the backtest (stale_bt.exhausted_signals), an older pump still counts when a
    later +30% day does not qualify."""
    i = len(d) - 1
    if i < 10:
        return None
    min_qv, min_base = floors
    for p in range(i - 1, max(2, i - WATCH_DAYS) - 1, -1):
        pre, prev2 = d[p - 1]["c"], d[p - 2]["c"]
        if pre <= 0 or prev2 <= 0:
            continue
        if d[p]["c"] / pre - 1 < PUMP_PCT or pre / prev2 - 1 >= PUMP_PCT:
            continue
        if d[p]["qv"] < min_qv or _avg_qv(d, p - 7, p) < min_base:
            continue
        sig = d[p]["h"]
        span = sig - pre
        peak = max(k["h"] for k in d[p:i + 1])
        c = d[i]["c"]
        if span > 0 and c <= peak * (1 - EXHAUST_PULLBACK) and (c - pre) / span <= EXHAUST_RETENTION:
            return {"pump_day": _day_str(d[p]["t"]), "pump_pct": d[p]["c"] / pre - 1, "days": i - p,
                    "peak": peak, "from_peak": c / peak - 1, "keep": (c - pre) / span, "close": c}
    return None


def stalled_info(d, floors):
    """Risen >= RISE_MIN off the 90-day base weeks ago, no new high / no pump lately, still elevated."""
    i = len(d) - 1
    if i < BASE_LOOKBACK or _avg_qv(d, i - 6, i + 1) < floors[1]:
        return None
    b = min(range(i - BASE_LOOKBACK, i - MIN_AGE_DAYS + 1), key=lambda j: d[j]["c"])
    base = d[b]["c"]
    if base <= 0:
        return None
    p = max(range(b + 1, i + 1), key=lambda j: d[j]["h"])
    peak = d[p]["h"]
    c = d[i]["c"]
    if peak / base - 1 < RISE_MIN or i - p < STALL_DAYS or c < base * (1 + KEEP_MIN):
        return None
    if any(d[j]["c"] / d[j - 1]["c"] - 1 >= CALM_DAY_PCT for j in range(i - STALL_DAYS + 1, i + 1)):
        return None
    first = next((j for j in range(b + 1, i + 1) if d[j]["c"] >= base * 1.3), None)
    if first is None or i - first < MIN_AGE_DAYS:
        return None
    return {"base": base, "rise": peak / base - 1, "peak": peak, "from_peak": c / peak - 1,
            "still_up": c / base - 1, "days_since_high": i - p, "weeks_up": (i - first) // 7, "close": c}


def spot_share(d, spot):
    """7-day spot quote volume / 7-day futures quote volume over the same closed days.
    None = unknown; 0.0 = no spot market (excluded from the stalled list)."""
    if spot is None:
        return None
    last7 = d[-7:]
    perp = sum(k["qv"] for k in last7)
    if not spot:
        return 0.0
    sv = sum(spot.get(k["t"], 0.0) for k in last7)
    return sv / perp if perp > 0 else None


# ----------------------------------------------------------------------------- scan
def _fetch_daily(mkt, syms):
    def one(sym):
        try:
            return sym, mkt.klines(sym, "1d", limit=KLINE_LIMIT)
        except Exception as e:
            logger.warning(f"[fade] daily klines failed for {sym}: {type(e).__name__}: {e}")
            return sym, None
    with ThreadPoolExecutor(max_workers=6) as ex:
        return {s: d for s, d in ex.map(one, syms) if d}


def daily_scan(state, mkt, tick, now_ms):
    floors = FLOORS[mkt.source]
    flags = state["flags"]
    syms = {s for s, t in tick.items() if t["qvol"] >= floors[1] * 0.5} | {s for s in flags if s in tick}
    raw_daily = _fetch_daily(mkt, sorted(syms))
    # closed candles, gaps filled: the same day grid the backtest measures on
    daily = {s: fill_gaps(closed_only(raw, now_ms)) for s, raw in raw_daily.items()}
    mkt_idx = market_index(state, tick, floors, now_ms)

    exhausted, stalled, new_high, new_syms = [], [], [], set()
    for sym, d in daily.items():
        if len(d) < 3:
            continue
        f = flags.get(sym)
        if f:
            record_entry(f, d)
        if f and not f.get("newhigh") and any(k["h"] > f["peak"] for k in d if k["t"] >= f["ts"] - DAY_MS):
            f["newhigh"] = True
            new_high.append(sym)
        # still needs real liquidity today (not a coin one whale can push around)
        if tick.get(sym, {}).get("qvol", 0) < floors[1]:
            continue
        ex = exhausted_info(d, floors)
        st = None if ex else stalled_info(d, floors)
        hit = ex or st
        if not hit:
            continue
        kind = "exhausted" if ex else "stalled"
        share = None
        spot_filtered = mkt.source in SPOT_SHARE_MAX and hasattr(mkt, "spot_qv")
        if spot_filtered:
            share = spot_share(d, mkt.spot_qv(sym))
        spot_light = share is not None and 0 < share <= SPOT_SHARE_MAX.get(mkt.source, 0)
        if kind == "stalled" and spot_filtered and not spot_light:
            # unfiltered stalled list had no edge over the market; keep futures-driven coins only.
            # An unknown share (spot request failed) is dropped too, so the list is never silently unfiltered.
            if share is None:
                print(f"[fade] {sym} stalled skipped: spot share unknown")
            continue
        star = spot_light if kind == "exhausted" else (spot_light and hit["from_peak"] <= -DEEP_DRAWDOWN)
        (exhausted if ex else stalled).append(dict(hit, sym=sym, qvol=tick[sym]["qvol"] if sym in tick else 0,
                                                   spot_share=share, spot_src=mkt.source, star=star))
        if f and now_ms - f.get("last_seen", f["ts"]) < REFLAG_GAP_DAYS * DAY_MS:
            f["last_seen"] = now_ms
            f["kind"] = kind
            f["peak"] = max(f["peak"], hit["peak"])
            continue
        if f:
            _archive(state, sym, f)
        flags[sym] = {"kind": kind, "day": _day_str(now_ms), "ts": now_ms, "price": hit["close"],
                      "peak": hit["peak"], "last_seen": now_ms, "newhigh": False, "star": star,
                      "mi": mkt_idx, "src": mkt.source, "sig_t": d[-1]["t"]}
        new_syms.add(sym)

    _follow_up(state, tick, now_ms, mkt.source, daily=daily, min_liq=floors[1])
    exhausted.sort(key=lambda x: (not x["star"], x["from_peak"]))
    stalled.sort(key=lambda x: (not x["star"], -x["still_up"]))
    return exhausted, stalled, new_syms, new_high


def market_index(state, tick, floors, now_ms):
    """Chain-linked index of the median 24h change of all liquid coins, advanced once per scan day.
    Lets the live follow-up be judged like the backtest (vs the market, not in absolute terms).
    A missed scan day is simply not chained in (small drift)."""
    m = state.get("mkt") or {"day": "", "idx": 1.0}
    today = _day_str(now_ms)
    if m.get("day") != today:
        chg = [t["chg"] for t in tick.values() if t["qvol"] >= floors[1]]
        if chg:
            m = {"day": today, "idx": round(m["idx"] * (1 + statistics.median(chg) / 100), 6)}
            state["mkt"] = m
    return m["idx"]


def record_entry(f, d):
    """Entry = open of the day after the signal day (the backtest's fwd_daily entry). Recorded on the
    first scan whose closed candles include that day; `price` (signal-day close) stays for display.
    Older flags without sig_t get it from their scan time (marked backfill) and are then measured the same way."""
    if f.get("entry_t") is not None:
        return
    if f.get("sig_t") is None:
        if "ts" not in f:
            return
        # flag from before sig_t was stored: the scan runs on the first bot run of a UTC day on closed
        # candles, so the signal day is the day before the flag's scan day
        f["sig_t"] = f["ts"] // DAY_MS * DAY_MS - DAY_MS
        f["backfill"] = True
    k = next((k for k in d if k["t"] == f["sig_t"] + DAY_MS), None)
    if k and k["o"] > 0:
        f["entry"], f["entry_t"] = k["o"], k["t"]


def market_median(daily, entry_t, end_t, min_liq):
    """Median of close(end_t) / open(entry_t) - 1 over liquid perps (7-day average volume up to the
    signal day >= min_liq), as common.market_medians in the backtest. None with fewer than 5 coins."""
    rets = []
    for d in daily.values():
        pos = {k["t"]: j for j, k in enumerate(d)}
        a, b = pos.get(entry_t), pos.get(end_t)
        if a is None or b is None or a < 1 or d[a]["o"] <= 0:
            continue
        if _avg_qv(d, a - 7, a) < min_liq:
            continue
        rets.append(d[b]["c"] / d[a]["o"] - 1)
    return statistics.median(rets) if len(rets) >= 5 else None


def _archive(state, sym, f):
    state["results"].append({"sym": sym, "kind": f["kind"], "day": f["day"], "newhigh": f.get("newhigh", False),
                             "star": f.get("star", False), "bench": f.get("bench"),
                             **{f"chg{h}": f.get(f"chg{h}") for h in FOLLOW_DAYS},
                             **{f"ex{h}": f.get(f"ex{h}") for h in FOLLOW_DAYS}})
    state["results"] = state["results"][-MAX_RESULTS:]


def _follow_up(state, tick, now_ms, source=None, daily=None, min_liq=0.0):
    """Record price change 14/30/60 days after each first flag; archive after 60 days or when the
    coin is delisted.
    chg{h}: ticker last / signal-day close - 1.
    ex{h} : vs the market, measured like the backtest when the flag has an entry: close(now) / entry - 1
            minus the median of the same-window return over liquid perps (bench "median"). Flags without
            an entry (older state) or without the daily data keep the chained 24h-median index (bench "index")."""
    idx = (state.get("mkt") or {}).get("idx")
    daily = daily or {}
    medians = {}
    for sym, f in list(state["flags"].items()):
        age = (now_ms - f["ts"]) / DAY_MS
        missing = sym not in tick
        if missing and source and f.get("src", source) != source and age < FOLLOW_DAYS[-1]:
            continue  # data source switched (futures <-> spot names differ): not a delisting
        last = tick.get(sym, {}).get("last")
        for h in FOLLOW_DAYS:
            if age >= h and f.get(f"chg{h}") is None:
                f[f"chg{h}"] = None if last is None else round(last / f["price"] - 1, 4)
                ex = _excess_median(f, daily.get(sym), daily, min_liq, medians) if last is not None else None
                if ex is not None:
                    f[f"ex{h}"], f["bench"] = round(ex, 4), "median"
                elif last is not None and idx and f.get("mi"):
                    f[f"ex{h}"] = round((last / f["price"]) / (idx / f["mi"]) - 1, 4)
                    f.setdefault("bench", "index")
        if age >= FOLLOW_DAYS[-1] or missing:
            if missing:
                f["delisted"] = True
            _archive(state, sym, f)
            state["flags"].pop(sym)


def _excess_median(f, d, daily, min_liq, cache):
    """Coin return from entry to its latest closed candle minus the liquid-market median over the same
    window; None when the flag has no entry or the data is missing."""
    if f.get("entry_t") is None or not d or d[-1]["t"] <= f["entry_t"]:
        return None
    end_t = d[-1]["t"]
    key = (f["entry_t"], end_t)
    if key not in cache:
        cache[key] = market_median(daily, f["entry_t"], end_t, min_liq)
    m = cache[key]
    return None if m is None else d[-1]["c"] / f["entry"] - 1 - m


def follow_stats(state, kind, h, star_only=False):
    """(n, share that fell, median change, share worse than the market or None)."""
    recs = [r for r in state["results"] if r["kind"] == kind] + \
           [f for f in state["flags"].values() if f["kind"] == kind]
    recs = [r for r in recs if not star_only or r.get("star")]
    rows = [r.get(f"chg{h}") for r in recs]
    rows = [x for x in rows if x is not None]
    if not rows:
        return None
    ex = [r.get(f"ex{h}") for r in recs if r.get(f"ex{h}") is not None]
    worse = sum(x < 0 for x in ex) / len(ex) if ex else None
    return len(rows), sum(x < 0 for x in rows) / len(rows), statistics.median(rows), worse


# ----------------------------------------------------------------------------- report
def _vol(q):
    return f"${q/1e9:.1f}B" if q >= 1e9 else f"${q/1e6:.0f}M"


def _spot_s(x):
    s = x.get("spot_share")
    if s is None:
        return ""
    if s == 0:
        return " · ไม่มี Spot"
    if x.get("spot_src") == "bitget":
        return f" · Spot(Binance) {s:.1f}x ของ Fut"
    return f" · Spot {s*100:.0f}% ของ Fut"


# Entry guidance (reports/จุดเข้า short สัญญาณ Fade Watch.md, entry_bt.py): only the stalled list has a
# short rule that passed the trade backtest; no limit zone or confirmation entry beat it, and nothing
# was tradable for exhausted. Prices come from the last close (the rule enters at the next open).
STALLED_RULE = {"stop": 0.25, "tp": 0.30, "hold": 30, "max_lev": 3}


def _p(x):
    """Price with ~4 significant digits."""
    if not x:
        return "0"
    return f"{x:.{max(0, min(8, 3 - int(math.floor(math.log10(abs(x))))))}f}"


def entry_hint(x):
    c = x.get("close")
    if not c:
        return ""
    r = STALLED_RULE
    return f"\n   ↳ เข้า ~{_p(c)} · SL {_p(c * (1 + r['stop']))} · TP {_p(c * (1 - r['tp']))}"


def format_report(exhausted, stalled, new_syms, new_high, state, source):
    L = ["👀 <b>Fade Watch — เหรียญที่น่าจะหมดแรง</b>",
         "<i>รายการเฝ้าดูเท่านั้น ไม่ใช่สัญญาณซื้อขาย · 🆕 = เข้ารายการวันนี้ · "
         "⭐ = ผ่านตัวกรองที่ backtest แล้วแม่นกว่า · % ด้านล่าง = โอกาสแย่กว่าตลาดใน 30 วัน (ปกติ 50%)</i>"]
    filtered = source in SPOT_SHARE_MAX
    if source == "bitget":
        L.append("<i>ข้อมูล: Bitget Futures + volume Spot จาก Binance</i>")
    elif source != "fapi":
        L.append("<i>ใช้ข้อมูล Spot (เข้าถึง Futures API ไม่ได้) — ใช้ตัวกรอง Spot/Futures ไม่ได้</i>")

    L.append(f"\n🎯 <b>หมดแรงหลังปั๊ม</b> ({len(exhausted)})")
    if source == "bitget":
        L.append("<i>ปั๊ม +30% ใน 14 วัน แล้วร่วงจากยอด ≥17.5% · ย้อนหลังแย่กว่าตลาด 56–71% · "
                 "⭐ volume Spot (Binance) ≤2.3 เท่าของ Futures (Bitget): 71–86% · ~30% ยังเด้งทำ high ใหม่</i>")
    else:
        L.append("<i>ปั๊ม +30% ใน 14 วัน แล้วร่วงจากยอด ≥17.5% · ย้อนหลังแย่กว่าตลาด 66–73% · "
                 "⭐ volume Spot ≤17% ของ Futures: 72–81% · ~30% ยังเด้งทำ high ใหม่</i>")
    L.append("<i>⚠️ ดูอย่างเดียว: short ทุกแบบที่ทดสอบขาดทุน (มักเด้ง ~+17% ก่อนลง) · ยังไม่มีจุดเข้า</i>")
    for x in exhausted[:TOP_N]:
        tag = ("🆕 " if x["sym"] in new_syms else "") + ("⭐ " if x.get("star") else "")
        keep = "ต่ำกว่าก่อนปั๊มแล้ว" if x["keep"] < 0 else f"เหลือกำไรปั๊ม {x['keep']*100:.0f}%"
        L.append(f"{tag}<b>{x['sym'][:-4]}</b> ปั๊ม +{x['pump_pct']*100:.0f}% ({x['days']}วันก่อน) · "
                 f"จากยอด {x['from_peak']*100:.0f}% · {keep} · vol {_vol(x['qvol'])}{_spot_s(x)}")
    if len(exhausted) > TOP_N:
        L.append(f"… และอีก {len(exhausted) - TOP_N}")

    L.append(f"\n🕰️ <b>ขึ้นมาหลายสัปดาห์ หยุดทำ high แล้ว แต่ยังไม่กลับฐาน</b> ({len(stalled)})")
    if source == "bitget":
        L.append("<i>ขึ้น ≥100% จากฐาน · ไม่มี high ใหม่ ≥7 วัน · ไม่มีวัน +20% · เฉพาะเหรียญที่ Spot (Binance) ≤2.3 เท่าของ "
                 "Futures (Bitget) · ย้อนหลังแย่กว่าตลาด 58–64% · ⭐ ห่าง high ≥37%: 61–66% และทำ high ใหม่แค่ 3–5%</i>")
    elif filtered:
        L.append("<i>ขึ้น ≥100% จากฐาน · ไม่มี high ใหม่ ≥7 วัน · ไม่มีวัน +20% · เฉพาะเหรียญที่ Spot ≤17% ของ Futures "
                 "(ถ้าไม่กรองแทบไม่ต่างจากตลาด) · ย้อนหลังแย่กว่าตลาด 60–62% · ⭐ ห่าง high ≥37%: 64–66% และทำ high ใหม่แค่ 5–11%</i>")
    else:
        L.append("<i>ขึ้น ≥100% จากฐาน · ไม่มี high ใหม่ ≥7 วัน · ไม่มีวัน +20% · ⚠️ วันนี้กรอง Spot/Futures ไม่ได้ "
                 "รายการนี้จึงยังไม่ผ่านตัวกรอง (backtest: แทบไม่ต่างจากตลาด 52–60%) ใช้ดูประกอบเท่านั้น</i>")
    guide = filtered or source == "bitget"   # the rule was tested on the spot-filtered list only
    if stalled and guide:
        r = STALLED_RULE
        L.append(f"<i>📐 กติกาที่ผ่าน backtest: short ที่ราคาตลาดตอนเปิดวันถัดไป · SL +{r['stop']*100:.0f}% · "
                 f"TP −{r['tp']*100:.0f}% · ปิดภายใน {r['hold']} วัน · leverage ≤{r['max_lev']}x · "
                 f"รอเด้งแล้วค่อยขายได้ผลแย่กว่า · ราคาด้านล่างคิดจากราคาปิดล่าสุด</i>")
    for x in stalled[:TOP_N]:
        tag = ("🆕 " if x["sym"] in new_syms else "") + ("⭐ " if x.get("star") else "")
        L.append(f"{tag}<b>{x['sym'][:-4]}</b> ยังสูงกว่าฐาน +{x['still_up']*100:.0f}% (เคย +{x['rise']*100:.0f}%) · "
                 f"จากยอด {x['from_peak']*100:.0f}% · ไม่ทำ high {x['days_since_high']}วัน · "
                 f"ขึ้นมา {x['weeks_up']}สัปดาห์ · vol {_vol(x['qvol'])}{_spot_s(x)}"
                 + (entry_hint(x) if guide else ""))
    if len(stalled) > TOP_N:
        L.append(f"… และอีก {len(stalled) - TOP_N}")

    if new_high:
        L.append("\n🔺 <b>เคยอยู่ในรายการ แต่ทำ high ใหม่แล้ว (ขึ้นอีกรอบ)</b>: " +
                 ", ".join(s[:-4] for s in new_high))

    lines = []
    for kind, name, star in (("exhausted", "🎯", False), ("exhausted", "🎯⭐", True),
                             ("stalled", "🕰️", False), ("stalled", "🕰️⭐", True)):
        parts = []
        for h in FOLLOW_DAYS:
            s = follow_stats(state, kind, h, star_only=star)
            if s:
                worse = f" แย่กว่าตลาด {s[3]*100:.0f}%" if s[3] is not None else ""
                parts.append(f"{h}ว: n={s[0]} ลง {s[1]*100:.0f}%{worse} med {s[2]*100:+.0f}%")
        if parts:
            lines.append(f"{name} " + " · ".join(parts))
    if lines:
        L.append("\n📊 <b>ติดตามผลจริงหลังเตือน</b>")
        L.extend(lines)
    return "\n".join(L)


def run(now_ts, notify, dry_run=False, market=None, state=None, tradfi=None):
    """Entry point called from binance_bot.main(). Scans once per UTC day. Never raises.
    tradfi: stock/ETF tickers (tokenized stocks like SOXSB are dropped in spot-fallback mode)."""
    try:
        now_ms = int(now_ts * 1000)
        today = _day_str(now_ms)
        state = state if state is not None else load_state()
        if state is None:
            logger.error("[fade] skipped: could not read state")
            return None
        if state.get("last_scan_day") == today:
            return state
        tradfi = set(tradfi or fallback_info().get("tradfi", []))
        # flags left over from before the stock filter are dropped, not archived as delisted
        for sym in [s for s in state["flags"] if is_tokenized_stock(s, tradfi)]:
            state["flags"].pop(sym)
        mkt = market or Market()
        tick = mkt.tickers(tradfi)
        exhausted, stalled, new_syms, new_high = daily_scan(state, mkt, tick, now_ms)
        state["last_scan_day"] = today
        state["source"] = mkt.source
        notify(format_report(exhausted, stalled, new_syms, new_high, state, mkt.source))
        save_state(state, dry_run=dry_run)
        return state
    except Exception as e:
        logger.error(f"[fade] run failed: {type(e).__name__}: {e}")
        return None
