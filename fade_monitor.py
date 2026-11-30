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

Backtest (Binance perps incl. delisted, 2021-2026, research/backtest/stale_bt.py), next 60 days:
  exhausted : fell 80% of the time in 2024-26 (median -30%), 65% in 2021-23; 40-47% made a new high first
  stalled   : fell 74% in 2024-26 (median -25%), 66-68% in 2021-23; 31-40% made a new high first
  all liquid perps (baseline): fell 68% / 60% (median -17% / -9%)
So the lists tilt the odds but most alts fall anyway, and a new wave up is common.

Data: Binance USDT-M futures; falls back to Spot data-api.binance.vision if futures is blocked.
State: GitHub Gist file `fade_monitor.json` (same Gist as watchlist.json). Disable: FADE_MONITOR=0.
"""
import json
import logging
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

import requests

logger = logging.getLogger(__name__)

GIST_ID = os.environ.get("GIST_ID")
GH_PAT = os.environ.get("GH_PAT")
STATE_FILE = "fade_monitor.json"

FAPI = "https://fapi.binance.com/fapi/v1"
SPOT = "https://data-api.binance.vision/api/v3"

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
# follow-up
FOLLOW_DAYS = (14, 30, 60)
REFLAG_GAP_DAYS = 30
MAX_RESULTS = 1000
TOP_N = 12
KLINE_LIMIT = 100
# Liquidity floors (pump-day volume, 7-day average volume). Perp volume is far larger than spot.
FLOORS = {"fapi": (50e6, 10e6), "spot": (20e6, 4e6)}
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
            logger.warning(f"[fade] fapi unreachable (HTTP {r.status_code}); using spot fallback")
        except requests.RequestException as e:
            logger.warning(f"[fade] fapi unreachable ({type(e).__name__}); using spot fallback")
        return "spot"

    def _get(self, path, params=None):
        r = self.s.get(f"{self.base}{path}", params=params or {}, timeout=15)
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code} {path}")
        return r.json()

    def crypto_perps(self):
        """USDT-M perpetuals whose underlying is a crypto coin (drops stock/ETF/commodity 'TradFi'
        perps such as NVDL or UVXY). None if exchangeInfo cannot be read (then no filtering)."""
        try:
            return {s["symbol"] for s in self._get("/exchangeInfo")["symbols"]
                    if s.get("contractType") == "PERPETUAL" and s.get("underlyingType") == "COIN"
                    and s.get("status") == "TRADING"}
        except Exception as e:
            logger.warning(f"[fade] exchangeInfo failed: {type(e).__name__}")
            return None

    def tickers(self):
        """{symbol: {'last': float, 'chg': float, 'qvol': float}} for tradable crypto USDT pairs."""
        out = {}
        allowed = self.crypto_perps() if self.source == "fapi" else None
        for t in self._get("/ticker/24hr"):
            sym = t["symbol"]
            if not sym.endswith("USDT") or sym[:-4] in EXCLUDED_BASES:
                continue
            if allowed is not None and sym not in allowed:
                continue
            if self.source == "spot" and float(t.get("bidPrice", 0) or 0) <= 0:
                continue
            out[sym] = {"last": float(t["lastPrice"]), "chg": float(t["priceChangePercent"]),
                        "qvol": float(t["quoteVolume"])}
        return out

    def klines(self, sym, interval, limit=None):
        params = {"symbol": sym, "interval": interval}
        if limit:
            params["limit"] = limit
        return [{"t": int(k[0]), "o": float(k[1]), "h": float(k[2]), "l": float(k[3]),
                 "c": float(k[4]), "qv": float(k[7]), "close_t": int(k[6])}
                for k in self._get("/klines", params)]


# ----------------------------------------------------------------------------- state
def new_state():
    return {"version": 2, "last_scan_day": "", "flags": {}, "results": []}


def load_state():
    if not GIST_ID or not GH_PAT:
        return new_state()
    try:
        r = requests.get(f"https://api.github.com/gists/{GIST_ID}",
                         headers={"Authorization": f"token {GH_PAT}"}, timeout=15)
        if r.status_code != 200:
            logger.error(f"[fade] Gist load failed: {r.status_code}")
            return None  # do not overwrite a state we could not read
        f = r.json().get("files", {}).get(STATE_FILE)
        st = new_state()
        if f and f.get("content"):
            st.update(json.loads(f["content"]))
        return st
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


def _avg_qv(d, a, b):
    seg = d[max(0, a):b]
    return sum(k["qv"] for k in seg) / len(seg) if seg else 0.0


def exhausted_info(d, floors):
    """d: closed daily candles, oldest->newest. Tests the last close against every +30% day in
    the previous WATCH_DAYS days (latest pump first). Returns dict or None."""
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
        return None  # only the latest pump in the window counts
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


# ----------------------------------------------------------------------------- scan
def _fetch_daily(mkt, syms):
    def one(sym):
        try:
            return sym, mkt.klines(sym, "1d", limit=KLINE_LIMIT)
        except Exception as e:
            logger.warning(f"[fade] daily klines failed for {sym}: {type(e).__name__}")
            return sym, None
    with ThreadPoolExecutor(max_workers=6) as ex:
        return {s: d for s, d in ex.map(one, syms) if d}


def daily_scan(state, mkt, tick, now_ms):
    floors = FLOORS[mkt.source]
    flags = state["flags"]
    syms = {s for s, t in tick.items() if t["qvol"] >= floors[1] * 0.5} | {s for s in flags if s in tick}
    daily = _fetch_daily(mkt, sorted(syms))

    exhausted, stalled, new_high, new_syms = [], [], [], set()
    for sym, raw in daily.items():
        d = closed_only(raw, now_ms)
        if len(d) < 3:
            continue
        f = flags.get(sym)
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
        (exhausted if ex else stalled).append(dict(hit, sym=sym, qvol=tick[sym]["qvol"] if sym in tick else 0))
        if f and now_ms - f.get("last_seen", f["ts"]) < REFLAG_GAP_DAYS * DAY_MS:
            f["last_seen"] = now_ms
            f["kind"] = kind
            f["peak"] = max(f["peak"], hit["peak"])
            continue
        if f:
            _archive(state, sym, f)
        flags[sym] = {"kind": kind, "day": _day_str(now_ms), "ts": now_ms, "price": hit["close"],
                      "peak": hit["peak"], "last_seen": now_ms, "newhigh": False}
        new_syms.add(sym)

    _follow_up(state, tick, now_ms)
    exhausted.sort(key=lambda x: x["from_peak"])
    stalled.sort(key=lambda x: -x["still_up"])
    return exhausted, stalled, new_syms, new_high


def _archive(state, sym, f):
    state["results"].append({"sym": sym, "kind": f["kind"], "day": f["day"], "newhigh": f.get("newhigh", False),
                             **{f"chg{h}": f.get(f"chg{h}") for h in FOLLOW_DAYS}})
    state["results"] = state["results"][-MAX_RESULTS:]


def _follow_up(state, tick, now_ms):
    """Record price change 14/30/60 days after each first flag; archive after 60 days."""
    for sym, f in list(state["flags"].items()):
        age = (now_ms - f["ts"]) / DAY_MS
        last = tick.get(sym, {}).get("last")
        for h in FOLLOW_DAYS:
            if age >= h and f.get(f"chg{h}") is None:
                f[f"chg{h}"] = None if last is None else round(last / f["price"] - 1, 4)
        if age >= FOLLOW_DAYS[-1] or sym not in tick:
            if sym not in tick:
                f["delisted"] = True
            _archive(state, sym, f)
            state["flags"].pop(sym)


def follow_stats(state, kind, h):
    rows = [r.get(f"chg{h}") for r in state["results"] if r["kind"] == kind]
    rows += [f.get(f"chg{h}") for f in state["flags"].values() if f["kind"] == kind]
    rows = [x for x in rows if x is not None]
    if not rows:
        return None
    return len(rows), sum(x < 0 for x in rows) / len(rows), statistics.median(rows)


# ----------------------------------------------------------------------------- report
def _vol(q):
    return f"${q/1e9:.1f}B" if q >= 1e9 else f"${q/1e6:.0f}M"


def format_report(exhausted, stalled, new_syms, new_high, state, source):
    L = ["👀 <b>Fade Watch — เหรียญที่น่าจะหมดแรง</b>",
         "<i>รายการเฝ้าดูเท่านั้น ไม่ใช่สัญญาณซื้อขาย · 🆕 = เข้ารายการวันนี้</i>"]
    if source != "fapi":
        L.append("<i>ใช้ข้อมูล Spot (เข้าถึง Futures API ไม่ได้)</i>")

    L.append(f"\n🎯 <b>หมดแรงหลังปั๊ม</b> ({len(exhausted)})")
    L.append("<i>ปั๊ม +30% ใน 14 วัน แล้วร่วงจากยอด ≥17.5% · ย้อนหลัง 60 วันถัดมาลง 65–80% ของครั้ง แต่ ~40% เด้งทำ high ใหม่ก่อน</i>")
    for x in exhausted[:TOP_N]:
        tag = "🆕 " if x["sym"] in new_syms else ""
        keep = "ต่ำกว่าก่อนปั๊มแล้ว" if x["keep"] < 0 else f"เหลือกำไรปั๊ม {x['keep']*100:.0f}%"
        L.append(f"{tag}<b>{x['sym'][:-4]}</b> ปั๊ม +{x['pump_pct']*100:.0f}% ({x['days']}วันก่อน) · "
                 f"จากยอด {x['from_peak']*100:.0f}% · {keep} · vol {_vol(x['qvol'])}")
    if len(exhausted) > TOP_N:
        L.append(f"… และอีก {len(exhausted) - TOP_N}")

    L.append(f"\n🕰️ <b>ขึ้นมาหลายสัปดาห์ หยุดทำ high แล้ว แต่ยังไม่กลับฐาน</b> ({len(stalled)})")
    L.append("<i>ขึ้น ≥100% จากฐาน 90 วัน · ไม่มี high ใหม่ ≥7 วัน · ไม่มีวันไหน +20% · ย้อนหลัง 60 วันถัดมาลง 66–74% (เหรียญทั่วไป 60–68%)</i>")
    for x in stalled[:TOP_N]:
        tag = "🆕 " if x["sym"] in new_syms else ""
        L.append(f"{tag}<b>{x['sym'][:-4]}</b> ยังสูงกว่าฐาน +{x['still_up']*100:.0f}% (เคย +{x['rise']*100:.0f}%) · "
                 f"จากยอด {x['from_peak']*100:.0f}% · ไม่ทำ high {x['days_since_high']}วัน · "
                 f"ขึ้นมา {x['weeks_up']}สัปดาห์ · vol {_vol(x['qvol'])}")
    if len(stalled) > TOP_N:
        L.append(f"… และอีก {len(stalled) - TOP_N}")

    if new_high:
        L.append("\n🔺 <b>เคยอยู่ในรายการ แต่ทำ high ใหม่แล้ว (ขึ้นอีกรอบ)</b>: " +
                 ", ".join(s[:-4] for s in new_high))

    lines = []
    for kind, name in (("exhausted", "🎯"), ("stalled", "🕰️")):
        parts = []
        for h in FOLLOW_DAYS:
            s = follow_stats(state, kind, h)
            if s:
                parts.append(f"{h}ว: n={s[0]} ลง {s[1]*100:.0f}% med {s[2]*100:+.0f}%")
        if parts:
            lines.append(f"{name} " + " · ".join(parts))
    if lines:
        L.append("\n📊 <b>ติดตามผลจริงหลังเตือน</b>")
        L.extend(lines)
    return "\n".join(L)


def run(now_ts, notify, dry_run=False, market=None, state=None):
    """Entry point called from binance_bot.main(). Scans once per UTC day. Never raises."""
    try:
        now_ms = int(now_ts * 1000)
        today = _day_str(now_ms)
        state = state if state is not None else load_state()
        if state is None:
            logger.error("[fade] skipped: could not read state")
            return None
        if state.get("last_scan_day") == today:
            return state
        mkt = market or Market()
        tick = mkt.tickers()
        exhausted, stalled, new_syms, new_high = daily_scan(state, mkt, tick, now_ms)
        state["last_scan_day"] = today
        state["source"] = mkt.source
        notify(format_report(exhausted, stalled, new_syms, new_high, state, mkt.source))
        save_state(state, dry_run=dry_run)
        return state
    except Exception as e:
        logger.error(f"[fade] run failed: {type(e).__name__}: {e}")
        return None
