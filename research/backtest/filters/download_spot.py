"""
Downloads Binance SPOT daily klines (2021 ->) for every perp in data/daily, plus perp sector tags.

Perp -> spot symbol: strips 1000/1000000/1M multiplier prefixes (1000PEPEUSDT -> PEPEUSDT).
Quote volume is unaffected by the multiplier, which is all the filters use.
Output: data/spot_daily/{PERP_SYMBOL}.json  (raw kline arrays; [] if no spot market)
        data/sectors.json                    ({perp_symbol: [subtypes]} - TODAY's tags only)
Resumable: existing files are skipped.
"""
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(os.path.dirname(HERE), "data")
OUT = os.path.join(DATA, "spot_daily")
SPOT = "https://data-api.binance.vision/api/v3/klines"
START = 1609459200000
DAY = 86_400_000

s = requests.Session()
s.headers["User-Agent"] = "backtest-research/1.0"


def spot_symbol(perp):
    return re.sub(r"^(1000000|1000|1M)", "", perp)


def fetch(perp):
    path = os.path.join(OUT, f"{perp}.json")
    if os.path.exists(path):
        return
    sym, rows, cur = spot_symbol(perp), [], START
    while True:
        for attempt in range(5):
            try:
                r = s.get(SPOT, params={"symbol": sym, "interval": "1d", "startTime": cur, "limit": 1000}, timeout=20)
                break
            except requests.RequestException:
                time.sleep(2 * (attempt + 1))
        else:
            return
        if r.status_code == 400:  # no such spot market
            break
        if r.status_code != 200:
            time.sleep(5)
            continue
        batch = r.json()
        rows += batch
        if len(batch) < 1000:
            break
        cur = batch[-1][0] + DAY
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(rows, f)
    os.replace(tmp, path)


def main():
    os.makedirs(OUT, exist_ok=True)
    perps = sorted(f[:-5] for f in os.listdir(os.path.join(DATA, "daily")))
    sec_path = os.path.join(DATA, "sectors.json")
    if not os.path.exists(sec_path):
        info = s.get("https://fapi.binance.com/fapi/v1/exchangeInfo", timeout=30).json()
        json.dump({x["symbol"]: x.get("underlyingSubType") or [] for x in info["symbols"]}, open(sec_path, "w"))
    done = 0
    with ThreadPoolExecutor(6) as ex:
        for _ in ex.map(fetch, perps):
            done += 1
            if done % 50 == 0:
                print(f"{done}/{len(perps)}", flush=True)
    print("done", len(os.listdir(OUT)))


if __name__ == "__main__":
    sys.exit(main())
