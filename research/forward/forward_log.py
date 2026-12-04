"""
Forward test of the listing-age rule on 🕰️ stalled signals (Bitget perps). Standalone: does NOT touch
fade_monitor.py or the live bot.

Rule under test (frozen on the FREEZE_DAY below, pre-registered in
reports/ideas เลือกเหรียญ Fade Watch.md, section G):
  stalled signal (same definition as the backtest, stale_bt.signals) with age >= 378 days.
Age: Binance onboardDate (research/forward/onboard.json snapshot, or research/backtest/data/symbols.json
when present) when the coin is there (true date); otherwise the first Bitget candle, flagged as
"bitget_first_candle" (understated for coins listed before the 2021-01-01 history start, which are
flagged "truncated_unknown" and excluded from the test).

Only signals dated on or after FREEZE_DAY are logged, so nothing in the log was seen before the freeze.
Each signal is resolved 30 days later: ret30 = close(i+30)/open(i+1)-1, ex30 = ret30 - median of liquid
perps over the same window, squeeze = ret30 > +30% (a short would lose more than 30%).

Shadow fields (logged only, they decide nothing): dxy_regime (PREREG_macro.md), funding7 (mean Bitget
funding over the 7 days before the signal), spot_share (7d Binance spot / Bitget perp quote volume),
oi_usd, basis and funding_now from the Bitget ticker at logging time (only for signals from the
latest closed day). A daily snapshot of OI / funding / basis for every perp is also kept, because
free open-interest history only goes back 30 days.

Usage:  python forward_log.py            (run once per day; idempotent; local JSON files)
        python forward_log.py --gist     (same, state and snapshots in the bot's Gist; used on Actions)
        python forward_log.py --summary  (no network, print current results from the local log)
Log: research/forward/forward_log.json (or Gist file forward_log.json)
"""
import bisect
import calendar
import datetime as dt
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests

FW = os.path.dirname(os.path.abspath(__file__))
BT = os.path.abspath(os.path.join(FW, "..", "backtest"))
sys.path.insert(0, BT)
sys.path.insert(0, os.path.join(BT, "filters"))
sys.path.insert(0, FW)

import common as C  # noqa: E402
import stale_bt  # noqa: E402
import download_bitget as DB  # noqa: E402
import gist_io  # noqa: E402

LOG = os.path.join(FW, "forward_log.json")
ONBOARD = os.path.join(FW, "onboard.json")
SNAP_DIR = os.path.join(FW, "snapshots")
GIST_LOG = "forward_log.json"
FREEZE_DAY = dt.datetime(2026, 12, 3, tzinfo=dt.timezone.utc)  # first day the rule is applied forward
FREEZE_MS = int(FREEZE_DAY.timestamp() * 1000)
AGE_CUT = 378
VOL_SCALE = 0.071  # same measured Bitget/Binance perp volume ratio as the Bitget backtest (bitget_fade.py)
SQUEEZE = 0.30
FUNDING_CUT = 5.8e-05  # backtest funding filter (stalled, 7d mean); shadow only
MIN_N = 60
# Added 2026-12-04 (after the freeze, additive only; the frozen stalled logic above is unchanged):
EXH_START = int(dt.datetime(2026, 12, 4, tzinfo=dt.timezone.utc).timestamp() * 1000)  # exhausted group
# Paper-trade shadow: the only rule that passed the trade backtest (research/backtest/filters/trade_bt.py,
# stalled list with Binance spot <= 2.3x Bitget perp): short at the next day's open, stop +25%,
# take profit -30%, exit at the close of day 30; 0.16% cost per side; Bitget funding received/paid.
PAPER = {"stop": 0.25, "tp": 0.30, "hold": 30, "cost": 0.0016}
PAPER_SPOT_MAX = 2.3
PAPER_BT_OOS = 0.0454   # backtest OOS mean net of that rule (n 425), for comparison in the weekly report
# Shadow of the best-ranked sell-limit ZONE per list (entry_bt.py, 2026-12-04). None passed; they are
# logged so the forward data can confirm or kill them. Sell limit at close x mult, valid 7 days
# (fill when a day's high >= zone x 1.002, filled at the zone), stop zone +25%, TP -30%, exit 30 days
# after the fill. No fill = 0. Compare per signal with the market-entry paper trade.
ZONE = {"stalled": 1.05, "exhausted": 1.15}
ZONE_K = 7
DAY = C.DAY
START = DB.START
BINANCE_SPOT = "https://data-api.binance.vision/api/v3/klines"
PREFIX_RE = re.compile(r"^(1000000|1000|1M)")


def load_log():
    if os.path.exists(LOG):
        return json.load(open(LOG, encoding="utf-8"))
    return {"freeze": FREEZE_MS, "entries": []}


def save_log(log):
    json.dump(log, open(LOG, "w", encoding="utf-8"), indent=1, ensure_ascii=False)


def fetch_all():
    contracts = DB.get("/api/v2/mix/market/contracts", productType="USDT-FUTURES") or []
    perps = sorted(c["symbol"] for c in contracts if c.get("isRwa") != "YES" and c["symbol"].endswith("USDT"))
    data = {}

    def one(p):
        raw = DB.history("/api/v2/mix/market/history-candles", 90, symbol=p,
                         productType="USDT-FUTURES", granularity="1Dutc")
        # same layout as C._rows: (t, o, h, l, c, quote_vol, trades, taker_buy)
        rows = [(int(k[0]), float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[7]), 0, 0.0) for k in raw]
        if len(rows) > 30:
            data[p] = rows

    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(one, perps))
    return data


def onboard_map():
    """{symbol: Binance onboard ms}. The committed snapshot is used on Actions (no fapi access there)."""
    path = ONBOARD if os.path.exists(ONBOARD) else os.path.join(C.DATA, "symbols.json")
    if not os.path.exists(path):
        return {}
    meta = json.load(open(path, encoding="utf-8"))
    if isinstance(meta, dict):
        return meta
    return {m["symbol"]: m.get("onboard") or 0 for m in meta}


def age_of(sym, t, d, ob):
    if ob.get(sym):
        return (t - ob[sym]) / DAY, "binance_onboard"
    if d[0][0] <= START + 7 * DAY:
        return (t - d[0][0]) / DAY, "truncated_unknown"
    return (t - d[0][0]) / DAY, "bitget_first_candle"


FRED_DXY = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTWEXBGS"
DXY_UP = 0.01  # PREREG_macro.md: 'up' if the 30-day USD change is above +1%


def dxy_series():
    """[(available_ms, value)] for the FRED broad USD index. An observation dated D counts from D + 1 day.
    None if FRED cannot be read (the macro field is then left empty, nothing else changes)."""
    try:
        r = requests.get(FRED_DXY, timeout=30)
        r.raise_for_status()
    except Exception as e:
        print(f"[macro] FRED unreachable ({type(e).__name__}); dxy_regime left empty")
        return None
    out = []
    for line in r.text.splitlines()[1:]:
        d, _, v = line.partition(",")
        if not v or v == ".":
            continue
        y, m, dd = map(int, d.split("-"))
        out.append((calendar.timegm((y, m, dd, 0, 0, 0)) * 1000 + DAY, float(v)))
    return out or None


def dxy_regime(series, t):
    """'up' or 'not_up' from the 30-day change using data published before t; None if unavailable."""
    if not series:
        return None
    ts = [a for a, _ in series]

    def at(x):
        j = bisect.bisect_right(ts, x) - 1
        return series[j][1] if j >= 0 else None

    now, past = at(t), at(t - 30 * DAY)
    if now is None or not past:
        return None
    return "up" if now / past - 1 > DXY_UP else "not_up"


# ----------------------------------------------------------------------------- shadow data (logged only)
def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def bitget_tickers():
    """{symbol: {'oi_usd', 'funding', 'basis'}} from one Bitget tickers call; {} on failure."""
    rows = DB.get("/api/v2/mix/market/tickers", productType="USDT-FUTURES") or []
    out = {}
    for r in rows:
        mark, idx, hold = _f(r.get("markPrice")), _f(r.get("indexPrice")), _f(r.get("holdingAmount"))
        out[r["symbol"]] = {
            "oi_usd": round(hold * mark) if hold is not None and mark else None,
            "funding": _f(r.get("fundingRate")),
            "basis": round(mark / idx - 1, 6) if mark and idx else None,
        }
    return out


def funding7(sym, t):
    """Mean Bitget funding rate over the 7 days before t (signal day open + 1 day); None if unavailable.
    Bitget keeps ~3 months of funding history, so this only works for recent signals."""
    rows = DB.get("/api/v2/mix/market/history-fund-rate", productType="USDT-FUTURES", symbol=sym,
                  pageSize="100") or []
    end = t + DAY
    rates = [_f(r.get("fundingRate")) for r in rows if end - 7 * DAY < int(r.get("fundingTime", 0)) <= end]
    rates = [x for x in rates if x is not None]
    return sum(rates) / len(rates) if rates else None


def spot_share(sym, d, i):
    """7-day Binance spot quote volume / Bitget perp quote volume up to signal day i; None if unknown,
    0.0 if there is no Binance spot market."""
    perp = sum(r[5] for r in d[max(0, i - 6):i + 1])
    days = {r[0] for r in d[max(0, i - 6):i + 1]}
    stripped = PREFIX_RE.sub("", sym)
    for s in ([stripped, sym] if stripped != sym else [sym]):
        try:
            r = requests.get(BINANCE_SPOT, params={"symbol": s, "interval": "1d", "endTime": d[i][0] + DAY - 1,
                                                    "limit": 9}, timeout=15)
        except requests.RequestException:
            return None
        if r.status_code == 400:
            continue  # no such spot symbol, try the next name
        if r.status_code != 200:
            return None
        sv = sum(float(k[7]) for k in r.json() if int(k[0]) in days)
        return sv / perp if perp > 0 else None
    return 0.0


def snapshot_row(tick):
    """Compact daily snapshot: {symbol: [oi_usd, funding, basis]}."""
    return {s: [v["oi_usd"], v["funding"], v["basis"]] for s, v in sorted(tick.items())}


# ----------------------------------------------------------------------------- log + resolve (frozen rule)
def log_new_signals(data, log, tick=None):
    stale_bt.VOL_SCALE = VOL_SCALE
    ob = onboard_map()
    dxy = dxy_series()
    tick = tick or {}
    seen = {(e["sym"], e["signal_t"]) for e in log["entries"]}
    last_closed = max((d[-1][0] for d in data.values()), default=0)
    added = 0
    for sym, d in data.items():
        if sym == "BTCUSDT":
            continue
        for i, pk, _ in stale_bt.signals(d, 1.0, 7, 0.3, 21):
            t = d[i][0]
            if t < FREEZE_MS or (sym, t) in seen:
                continue
            age, src = age_of(sym, t, d, ob)
            closes = [d[k][4] for k in range(max(0, i - 60), i) if d[k][4] > 0]
            live = t == last_closed  # ticker values describe today, so only attach them to today's signals
            tk = tick.get(sym, {}) if live else {}
            log["entries"].append({
                "sym": sym, "signal_t": t,
                "signal_date": dt.datetime.fromtimestamp(t / 1000, dt.timezone.utc).strftime("%Y-%m-%d"),
                "age_days": round(age, 1), "age_src": src,
                "age_flag": (src != "truncated_unknown") and age >= AGE_CUT,
                "dxy_regime": dxy_regime(dxy, t),  # PREREG_macro.md, logged only
                "funding7": funding7(sym, t),  # shadow: backtest funding filter, logged only
                "spot_share": spot_share(sym, d, i),  # shadow: Binance spot / Bitget perp, logged only
                "oi_usd": tk.get("oi_usd"), "basis": tk.get("basis"), "funding_now": tk.get("funding"),
                "pump60": (max(closes) / min(closes) - 1) if len(closes) >= 40 else None,
                "liq": C.avg_qv(d, i),
                "logged_at": int(time.time() * 1000), "resolved": False,
            })
            added += 1
    return added


def resolve(data, log):
    C.LIQ_FLOOR = 10e6 * VOL_SCALE
    mkt = C.market_medians(data, [30])[30]
    index = {s: {r[0]: j for j, r in enumerate(d)} for s, d in data.items()}
    done = 0
    for e in log["entries"] + log.get("exhausted", []):
        if e["resolved"]:
            continue
        d = data.get(e["sym"])
        if not d or e["signal_t"] not in index[e["sym"]]:
            continue
        i = index[e["sym"]][e["signal_t"]]
        if i + 31 >= len(d):  # need close(i+30) and the market median for that day
            continue
        ret30 = d[i + 30][4] / d[i + 1][1] - 1
        m = mkt.get(e["signal_t"])
        if m is None:
            continue
        e.update({"resolved": True, "resolved_at": int(time.time() * 1000), "ret30": ret30, "ex30": ret30 - m,
                  "squeeze": ret30 > SQUEEZE})
        try:
            e["paper"] = paper_trade(d, i, e["sym"])  # shadow only, decides nothing
        except Exception as err:  # never let the shadow break the frozen log
            print(f"[paper] {e['sym']}: {type(err).__name__}")
        done += 1
    for kind, group in (("stalled", log["entries"]), ("exhausted", log.get("exhausted", []))):
        for e in group:
            if not e.get("resolved") or "zone" in e or e["sym"] not in index:
                continue
            i = index[e["sym"]].get(e["signal_t"])
            if i is None:
                continue
            try:
                z = zone_trade(data[e["sym"]], i, ZONE[kind], e["sym"])
                if z is not None:
                    e["zone"] = z
                    if kind == "exhausted" and not e.get("paper"):
                        e["paper"] = paper_trade(data[e["sym"]], i, e["sym"])
            except Exception as err:
                print(f"[zone] {e['sym']}: {type(err).__name__}")
    return done


def bitget_funding(sym):
    rows = DB.get("/api/v2/mix/market/history-fund-rate", productType="USDT-FUTURES", symbol=sym,
                  pageSize="100") or []
    return [(int(r.get("fundingTime", 0)), _f(r.get("fundingRate")) or 0.0) for r in rows]


def zone_trade(d, i, mult, sym=None, funding=None):
    """Sell limit at close(i) x mult valid on days i+1..i+ZONE_K (same rules as entry_bt.limit_trade).
    Returns None until the data covers the window plus the hold."""
    hold = PAPER["hold"]
    if i + ZONE_K + hold >= len(d):
        return None
    zone = d[i][4] * mult
    for j in range(i + 1, i + ZONE_K + 1):
        if d[j][2] >= zone * 1.002:
            break
    else:
        return {"net": 0.0, "why": "nofill", "zone": round(zone, 10)}
    sp, tg = zone * (1 + PAPER["stop"]), zone * (1 - PAPER["tp"])
    px, why, j_out = None, "time", j + hold - 1
    if d[j][2] >= sp:
        px, why, j_out = sp, "stop", j
    else:
        for m in range(j + 1, j + hold):
            o, h, lo = d[m][1], d[m][2], d[m][3]
            if h >= sp:
                px, why, j_out = max(o, sp), "stop", m
                break
            if lo <= tg:
                px, why, j_out = min(o, tg), "tp", m
                break
    if px is None:
        px = d[j_out][4]
    t_in, t_out = d[j][0], d[j_out][0] + DAY - 1
    if funding is None and sym:
        funding = bitget_funding(sym)
    fund = sum(r for t, r in (funding or []) if t_in < t <= t_out)
    return {"net": round((zone - px) / zone - 2 * PAPER["cost"] + fund, 5), "why": why, "zone": round(zone, 10),
            "fill_day": j - i, "days": j_out - i}


def paper_trade(d, i, sym=None, funding=None):
    """The backtest-passed short rule applied to signal day i (same code path as trade_bt.trade_daily).
    funding: [(t_ms, rate)] or None to fetch Bitget history (a short receives positive funding)."""
    hold, e = PAPER["hold"], d[i + 1][1]
    if i + hold >= len(d) or e <= 0:
        return None
    sp, tg = e * (1 + PAPER["stop"]), e * (1 - PAPER["tp"])
    px, why, j_out, mae = None, "time", i + hold, 0.0
    for j in range(i + 1, i + hold + 1):
        o, h, lo = d[j][1], d[j][2], d[j][3]
        if h >= sp:
            px = max(o, sp) if j > i + 1 else sp
            mae, why, j_out = max(mae, px / e - 1), "stop", j
            break
        mae = max(mae, h / e - 1)
        if lo <= tg:
            px, why, j_out = (min(o, tg) if j > i + 1 else tg), "tp", j
            break
    if px is None:
        px = d[i + hold][4]
    t_in, t_out = d[i + 1][0], d[j_out][0] + DAY - 1
    if funding is None and sym:
        funding = bitget_funding(sym)
    fund = sum(r for t, r in (funding or []) if t_in < t <= t_out)
    return {"net": round((e - px) / e - 2 * PAPER["cost"] + fund, 5), "why": why, "mae": round(mae, 4),
            "funding": round(fund, 6), "days": j_out - i}


def log_exhausted(data, log):
    """Descriptive group added 2026-12-04: 🎯 exhausted signals (stale_bt.exhausted_signals, the live
    rule) from EXH_START on, resolved like the stalled ones. Not part of any pre-registered rule."""
    ex = log.setdefault("exhausted", [])
    seen = {(e["sym"], e["signal_t"]) for e in ex}
    added = 0
    for sym, d in data.items():
        if sym == "BTCUSDT":
            continue
        for i, pk, _ in stale_bt.exhausted_signals(d):
            t = d[i][0]
            if t < EXH_START or (sym, t) in seen:
                continue
            ex.append({"sym": sym, "signal_t": t,
                       "signal_date": dt.datetime.fromtimestamp(t / 1000, dt.timezone.utc).strftime("%Y-%m-%d"),
                       "spot_share": spot_share(sym, d, i), "liq": C.avg_qv(d, i),
                       "logged_at": int(time.time() * 1000), "resolved": False})
            added += 1
    return added


# ----------------------------------------------------------------------------- metrics
def stats(group):
    """n, share worse than market, squeeze share, combined hit (worse and no squeeze), mean ex30."""
    g = [e for e in group if e.get("resolved")]
    if not g:
        return {"n": 0}
    n = len(g)
    return {"n": n,
            "worse": sum(e["ex30"] < 0 for e in g) / n,
            "squeeze": sum(e["squeeze"] for e in g) / n,
            "hit": sum(e["ex30"] < 0 and not e["squeeze"] for e in g) / n,
            "mean_ex30": sum(e["ex30"] for e in g) / n}


def fmt_stats(s):
    if not s["n"]:
        return "n=0"
    return (f"n={s['n']:4d}  worse {s['worse'] * 100:4.0f}%  squeeze {s['squeeze'] * 100:4.0f}%  "
            f"hit {s['hit'] * 100:4.0f}%  mean ex30 {s['mean_ex30'] * 100:+6.1f}%")


def groups(entries):
    """Named groups used by --summary and the weekly report: (title, [(label, entries)])."""
    rule = [e for e in entries if e["age_flag"] is True]
    other = [e for e in entries if e["age_flag"] is not True]
    out = [("All stalled signals (base rate)", [("all", entries)]),
           ("Age rule (section G): age >= 378 vs other", [("rule age>=378", rule), ("other stalled", other)])]
    for reg in ("not_up", "up"):
        r = [e for e in entries if e.get("dxy_regime") == reg]
        title = ("PREREG_macro.md primary test: USD not up" if reg == "not_up"
                 else "PREREG_macro.md descriptive only: USD up")
        out.append((title, [("rule age>=378", [e for e in r if e["age_flag"] is True]),
                            ("other stalled", [e for e in r if e["age_flag"] is not True])]))
    out.append(("Shadow: funding7 <= 0.0058% (backtest filter, not part of any rule)",
                [("funding low", [e for e in entries if e.get("funding7") is not None
                                  and e["funding7"] <= FUNDING_CUT]),
                 ("funding high", [e for e in entries if e.get("funding7") is not None
                                   and e["funding7"] > FUNDING_CUT]),
                 ("funding unknown", [e for e in entries if e.get("funding7") is None])]))
    return out


def summary(log):
    entries = log["entries"]
    res = [e for e in entries if e["resolved"]]
    print(f"Freeze {FREEZE_DAY.date()}  logged signals: {len(entries)}  resolved: {len(res)}")
    print("  worse = ex30 < 0 (worse than the liquid median); squeeze = ret30 > +30%; hit = worse and no squeeze")
    for title, rows in groups(entries):
        print(f"  {title}")
        for label, g in rows:
            print(f"    {label:16s} {fmt_stats(stats(g))}")
    print("  Decision rules (fixed before the freeze):")
    print("    PREREG_macro.md: in 'USD not up', with >= 60 resolved per group, the rule group's mean ex30 must be "
          "below the other stalled signals (sign only). This one decides the macro split.")
    print("    Section G (age rule overall): >= 60 per group, median ex30 gap < 0 and a lower squeeze share "
          "for the rule group.")


# ----------------------------------------------------------------------------- main
def run_gist():
    """Actions mode: log and snapshots live in the bot's Gist."""
    month = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m")
    snap_name = f"forward_snap_{month}.json"
    files = gist_io.read([GIST_LOG, snap_name])
    log = json.loads(files[GIST_LOG]) if files[GIST_LOG] else load_log()  # seed from the local file once
    snaps = json.loads(files[snap_name]) if files[snap_name] else {}
    data = fetch_all()
    tick = bitget_tickers()
    added = log_new_signals(data, log, tick)
    added_ex = log_exhausted(data, log)
    resolved = resolve(data, log)
    day = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    if tick:
        snaps[day] = snapshot_row(tick)
    gist_io.write({GIST_LOG: json.dumps(log, indent=1, ensure_ascii=False),
                   snap_name: json.dumps(snaps, separators=(",", ":"))})
    print(f"coins fetched: {len(data)}  tickers: {len(tick)}  new signals logged: {added} (+{added_ex} exhausted)  "
          f"newly resolved: {resolved}  snapshot days this month: {len(snaps)}")
    summary(log)


def main():
    if "--summary" in sys.argv:
        summary(load_log())
        return
    if "--gist" in sys.argv:
        if not gist_io.available():
            raise SystemExit("--gist needs GIST_ID and GH_PAT")
        run_gist()
        return
    log = load_log()
    data = fetch_all()
    tick = bitget_tickers()
    added = log_new_signals(data, log, tick)
    log_exhausted(data, log)
    resolved = resolve(data, log)
    save_log(log)
    if tick:
        os.makedirs(SNAP_DIR, exist_ok=True)
        day = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
        json.dump(snapshot_row(tick), open(os.path.join(SNAP_DIR, f"{day}.json"), "w"), separators=(",", ":"))
    print(f"coins fetched: {len(data)}  new signals logged: {added}  newly resolved: {resolved}")
    summary(log)


if __name__ == "__main__":
    main()
