"""
Downloads Binance USDT-M perpetual data for the pump-exhaustion short backtest.

Universe: every USDT-margined PERPETUAL in fapi exchangeInfo (incl. delisted / settling ones
that the API still returns) -> only instruments you could actually short.

Stage 1: daily klines 2021-01-01 .. now for every symbol           -> data/daily/{sym}.json
Stage 2: detect candidate events (daily close >= +20% vs prev close,
         quote volume >= $1M) and fetch 1h klines [-3d, +12d]      -> data/hourly/{sym}_{eventday}.json
Stage 3: funding-rate history for the same window                  -> data/funding/{sym}_{eventday}.json

Resumable: existing files are skipped.
"""
import json
import os
import sys
import time

import requests

BASE = "https://fapi.binance.com"
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
START_MS = 1609459200000  # 2021-01-01 UTC
DAY_MS = 86_400_000
HOUR_MS = 3_600_000
EVENT_MIN_PCT = 20.0
EVENT_MIN_QVOL = 1_000_000

session = requests.Session()
session.headers["User-Agent"] = "backtest-research/1.0"


def get(path, params, tries=5):
    for attempt in range(tries):
        try:
            r = session.get(BASE + path, params=params, timeout=20)
            if r.status_code == 200:
                used = int(r.headers.get("X-MBX-USED-WEIGHT-1M", "0"))
                if used > 1800:
                    time.sleep(20)
                return r.json()
            if r.status_code in (418, 429):
                time.sleep(60)
                continue
            if r.status_code == 400:
                return None
            time.sleep(2 * (attempt + 1))
        except requests.RequestException:
            time.sleep(2 * (attempt + 1))
    return None


def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f)
    os.replace(tmp, path)


def symbols():
    info = get("/fapi/v1/exchangeInfo", {})
    out = []
    for s in info["symbols"]:
        if s.get("contractType") != "PERPETUAL" or s.get("quoteAsset") != "USDT":
            continue
        base = s["baseAsset"]
        if base in ("USDC", "BUSD", "TUSD", "FDUSD", "USDP", "DAI", "BTCDOM"):
            continue
        out.append({"symbol": s["symbol"], "status": s["status"], "onboard": s.get("onboardDate", 0)})
    return out


def fetch_klines(sym, interval, start, end, step_ms, limit=1500):
    # weight: limit<500 -> 2, <=1000 -> 5, >1000 -> 10
    rows, cur = [], start
    while cur < end:
        batch = get("/fapi/v1/klines", {"symbol": sym, "interval": interval,
                                        "startTime": cur, "endTime": end, "limit": limit})
        if not batch:
            break
        rows.extend(batch)
        nxt = batch[-1][0] + step_ms
        if nxt <= cur or len(batch) < limit:
            break
        cur = nxt
    return rows


def main():
    syms = symbols()
    dump(os.path.join(DATA, "symbols.json"), syms)
    print(f"{len(syms)} USDT perpetuals", flush=True)
    now = int(time.time() * 1000)

    events = []
    for i, s in enumerate(syms):
        sym = s["symbol"]
        p = os.path.join(DATA, "daily", f"{sym}.json")
        if os.path.exists(p):
            daily = json.load(open(p))
        else:
            daily = fetch_klines(sym, "1d", max(START_MS, s["onboard"] or START_MS), now, DAY_MS)
            dump(p, daily)
        for j in range(1, len(daily)):
            prev_c, c, qv = float(daily[j - 1][4]), float(daily[j][4]), float(daily[j][7])
            closed = daily[j][6] < now
            if closed and prev_c > 0 and (c / prev_c - 1) * 100 >= EVENT_MIN_PCT and qv >= EVENT_MIN_QVOL:
                events.append({"symbol": sym, "day_open": daily[j][0]})
        if i % 50 == 0:
            print(f"daily {i}/{len(syms)} events so far {len(events)}", flush=True)
    dump(os.path.join(DATA, "event_candidates.json"), events)
    print(f"{len(events)} candidate event-days", flush=True)

    from concurrent.futures import ThreadPoolExecutor

    def fetch_event(k_ev):
        k, ev = k_ev
        sym, d0 = ev["symbol"], ev["day_open"]
        tag = time.strftime("%Y%m%d", time.gmtime(d0 / 1000))
        start, end = d0 - 3 * DAY_MS, min(d0 + 12 * DAY_MS, now)
        hp = os.path.join(DATA, "hourly", f"{sym}_{tag}.json")
        if not os.path.exists(hp):
            dump(hp, fetch_klines(sym, "1h", start, end, HOUR_MS, limit=499))
        fp = os.path.join(DATA, "funding", f"{sym}_{tag}.json")
        if not os.path.exists(fp):
            dump(fp, get("/fapi/v1/fundingRate", {"symbol": sym, "startTime": start,
                                                  "endTime": end, "limit": 1000}) or [])
        if k % 200 == 0:
            print(f"hourly {k}/{len(events)}", flush=True)

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(fetch_event, enumerate(events)))
    print("DONE", flush=True)


if __name__ == "__main__":
    sys.exit(main())
