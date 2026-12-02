"""
Downloads Bitget daily history in the same file format as the Binance data so the existing
backtest code can run on it unchanged (set BT_DATA=data_bitget).

  data_bitget/daily/<SYM>.json       USDT-M perp daily klines, Binance array layout:
                                     [t, o, h, l, c, base_vol, close_t, quote_vol, 0, 0, 0]
                                     (Bitget has no trade count / taker-buy volume -> 0)
  data_bitget/spot_daily/<SYM>.json  Bitget spot daily klines for the perp's coin, same layout
  data_bitget/symbols.json           current crypto perps (isRwa != YES) and their spot symbol

Limits (stated in the report): only currently listed contracts (no delisted coins ->
survivorship bias); futures history starts ~late 2021; funding history is ~3 months only,
so funding is taken from the Binance dataset where the coin exists there.
Resumable: existing files are skipped. Usage: python download_bitget.py [--refresh]
"""
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "data_bitget")
API = "https://api.bitget.com"
DAY = 86_400_000
START = 1609459200000  # 2021-01-01

_lock = threading.Lock()
_last = [0.0]
MIN_GAP = 0.08  # ~12 req/s overall, under Bitget's 20 req/s market-data limit


def get(path, **params):
    for attempt in range(5):
        with _lock:
            wait = _last[0] + MIN_GAP - time.time()
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.time()
        try:
            r = requests.get(API + path, params=params, timeout=20)
            if r.status_code == 429:
                time.sleep(2 + attempt * 2)
                continue
            d = r.json()
            if d.get("code") == "00000":
                return d["data"]
            if r.status_code == 400:
                return None  # unknown symbol
        except (requests.RequestException, ValueError):
            pass
        time.sleep(1 + attempt)
    return None


def history(path, step_days, **params):
    """Pages backwards from now to START; returns ascending klines (closed days only)."""
    rows, end = {}, int(time.time() // 86400 * 86400 * 1000)  # today's open -> closed days only
    while end > START:
        d = get(path, endTime=str(end), limit="200", **params)
        if not d:
            break
        for k in d:
            rows[int(k[0])] = k
        first = min(int(k[0]) for k in d)
        if first >= end:
            break
        # Bitget returns candles opening strictly before endTime minus one bar, so ending the next
        # page at `first - 1` skips a day; end at `first + DAY` (overlap, duplicates are dropped)
        nxt = first + DAY
        if nxt >= end:
            break
        end = nxt
    out = []
    for t in sorted(rows):
        k = rows[t]
        if t + DAY > time.time() * 1000:
            continue
        out.append([t, k[1], k[2], k[3], k[4], k[5], t + DAY - 1, k[6], 0, "0", "0"])
    return out


def spot_name(perp, spot_syms):
    stripped = re.sub(r"^(1000000|10000|1000|1M)", "", perp)
    for s in (perp, stripped):
        if s in spot_syms:
            return s
    return None


def main():
    refresh = "--refresh" in sys.argv
    for sub in ("daily", "spot_daily"):
        os.makedirs(os.path.join(OUT, sub), exist_ok=True)
    contracts = get("/api/v2/mix/market/contracts", productType="USDT-FUTURES")
    spot_syms = {s["symbol"] for s in get("/api/v2/spot/public/symbols") or []}
    perps = sorted(c["symbol"] for c in contracts if c.get("isRwa") != "YES" and c["symbol"].endswith("USDT"))
    meta = {p: spot_name(p, spot_syms) for p in perps}
    json.dump(meta, open(os.path.join(OUT, "symbols.json"), "w"), indent=0)
    print(f"{len(perps)} crypto perps, {sum(1 for v in meta.values() if v)} with a Bitget spot market", flush=True)

    done = [0]

    def one(p):
        f = os.path.join(OUT, "daily", p + ".json")
        if refresh or not os.path.exists(f):
            d = history("/api/v2/mix/market/history-candles", 90, symbol=p,
                        productType="USDT-FUTURES", granularity="1Dutc")
            json.dump(d, open(f, "w"))
        s = meta[p]
        fs = os.path.join(OUT, "spot_daily", p + ".json")
        if s and (refresh or not os.path.exists(fs)):
            d = history("/api/v2/spot/market/history-candles", 200, symbol=s, granularity="1Dutc")
            json.dump(d, open(fs, "w"))
        with _lock:
            done[0] += 1
            if done[0] % 25 == 0:
                print(f"{done[0]}/{len(perps)}", flush=True)

    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(one, perps))
    print("done", flush=True)


if __name__ == "__main__":
    main()
