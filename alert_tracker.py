"""
Live scorecard for the intraday bearish alerts (⚠️ Tier 1, 🩸 Breakdown, 🎯 Pre-Drop Radar).

The backtest found no short-term bearish rule that held up out-of-sample, so every alert the bot
sends is logged here and checked afterwards: price change 24h / 72h / 7d after the alert, and
whether the coin went on to make a new high above the peak it had at alert time (another wave).
A one-message summary is added to the first hourly report of each UTC day.

Price path is sampled from the 24h ticker each bot run (5-15 min). For the new-high check the
ticker's 24h high is used once it only covers time after the alert (>= 24h later), so spikes
between runs are caught from then on.

State lives in watchlist.json `_metadata` (no extra Gist file or request).
"""
import statistics

HORIZONS = (("24h", 86_400), ("72h", 259_200), ("7d", 604_800))
TRACK_SEC = HORIZONS[-1][1]
DEDUP_SEC = 86_400          # same coin + kind logged at most once per 24h
MISSING_GRACE_SEC = 6 * 3600  # missing from tickers this long -> archived as delisted
MAX_RESULTS = 600
KIND_LABELS = {"t1": "⚠️ Tier1", "bd": "🩸 BD", "radar": "🎯 Radar"}


def _book(metadata):
    book = metadata.setdefault("alert_track", {})
    book.setdefault("open", [])
    book.setdefault("results", [])
    return book


def _btc(ticker_map):
    t = ticker_map.get("BTCUSDT")
    try:
        return float(t["lastPrice"]) if t else None
    except (KeyError, TypeError, ValueError):
        return None


def log_alert(metadata, symbol, kind, price, peak, now_ts, fade_kind=None, pts=None, btc=None):
    """Record one alert. Returns True if logged (False if a duplicate within DEDUP_SEC).
    btc = BTC price at alert time, so the outcome can also be judged against the market."""
    if not price or price <= 0:
        return False
    book = _book(metadata)
    for a in book["open"]:
        if a["sym"] == symbol and a["kind"] == kind and now_ts - a["ts"] < DEDUP_SEC:
            return False
    book["open"].append({"sym": symbol, "kind": kind, "ts": now_ts, "price": price,
                         "peak": max(peak or price, price), "max": price, "fw": fade_kind, "pts": pts,
                         "btc": btc})
    return True


def update(metadata, ticker_map, now_ts):
    """Advance every open alert with current tickers; archive after 7 days. Returns archived list."""
    book = _book(metadata)
    btc_now = _btc(ticker_map)
    archived, still_open = [], []
    for a in book["open"]:
        t = ticker_map.get(a["sym"])
        age = now_ts - a["ts"]
        if t is not None:
            a.pop("miss_since", None)
            last = float(t["lastPrice"])
            a["max"] = max(a["max"], last)
            if age >= 86_400:
                a["max"] = max(a["max"], float(t.get("highPrice", last) or last))
            for name, sec in HORIZONS:
                if age >= sec and a.get(name) is None:
                    a[name] = round(last / a["price"] - 1, 4)
                    if a.get("btc") and btc_now:
                        a["x" + name] = round((last / a["price"]) / (btc_now / a["btc"]) - 1, 4)
        else:
            a.setdefault("miss_since", now_ts)
        # a coin missing from one ticker response (API hiccup, maintenance) is not a delisting
        gone = t is None and now_ts - a["miss_since"] >= MISSING_GRACE_SEC
        if age >= TRACK_SEC or gone:
            rec = {"sym": a["sym"], "kind": a["kind"], "ts": a["ts"], "fw": a.get("fw"), "pts": a.get("pts"),
                   "newhigh": a["max"] > a["peak"], "delisted": t is None}
            for name, _ in HORIZONS:
                rec[name] = a.get(name)
                rec["x" + name] = a.get("x" + name)
            archived.append(rec)
        else:
            still_open.append(a)
    book["open"] = still_open
    book["results"] = (book["results"] + archived)[-MAX_RESULTS:]
    return archived


def _line(rows, label):
    parts = []
    for name, _ in HORIZONS:
        vals = [r[name] for r in rows if r.get(name) is not None]
        if vals:
            xs = [r["x" + name] for r in rows if r.get("x" + name) is not None]
            vs_btc = f" (แย่กว่า BTC {sum(v < 0 for v in xs) / len(xs) * 100:.0f}%)" if xs else ""
            parts.append(f"{name} ลง {sum(v < 0 for v in vals) / len(vals) * 100:.0f}%{vs_btc} "
                         f"med {statistics.median(vals) * 100:+.1f}%")
    if not parts:
        return None
    done = [r for r in rows if "newhigh" in r]
    nh = f" · high ใหม่ {sum(r['newhigh'] for r in done) / len(done) * 100:.0f}%" if done else ""
    return f"{label} (n={len(rows)}): " + " · ".join(parts) + nh


def format_summary(metadata):
    """Thai scorecard of all alerts measured so far (archived + open with partial horizons)."""
    book = _book(metadata)
    rows = book["results"] + book["open"]
    lines = []
    for kind, label in KIND_LABELS.items():
        k_rows = [r for r in rows if r["kind"] == kind]
        line = _line(k_rows, label)
        if line:
            lines.append(line)
    fw_rows = [r for r in rows if r.get("fw")]
    line = _line(fw_rows, "👀 alert ที่อยู่ใน Fade Watch ด้วย")
    if line:
        lines.append(line)
    for label, pred in (("⭐ คะแนน ≥3 (/5 หรือ /3 Bitget)", lambda p: p >= 3), ("คะแนน ≤2 (ไม่ส่ง flash)", lambda p: p <= 2)):
        line = _line([r for r in rows if r.get("pts") is not None and pred(r["pts"])], label)
        if line:
            lines.append(line)
    if not lines:
        return ""
    return ("📊 <b>ผลจริงของ Alert (ราคาหลังเตือน, ลง = ตรงทาง)</b>\n" + "\n".join(lines) +
            "\n<i>high ใหม่ = ภายใน 7 วันขึ้นเกินยอดตอนเตือน (เจอคลื่นใหม่)</i>")
