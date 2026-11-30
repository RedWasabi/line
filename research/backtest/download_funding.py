"""Full funding-rate history per symbol for every symbol with a +30% event (long-horizon test).
fundingRate shares a 500 req / 5 min / IP limit -> ~0.7s between calls. Resumable."""
import json
import os
import time

import download as D

OUT = os.path.join(D.DATA, "funding_full")


def main():
    cands = json.load(open(os.path.join(D.DATA, "event_candidates.json")))
    first = {}
    for c in cands:
        first[c["symbol"]] = min(first.get(c["symbol"], 1 << 62), c["day_open"])
    now = int(time.time() * 1000)
    syms = sorted(first)
    print(f"{len(syms)} symbols", flush=True)
    for k, sym in enumerate(syms):
        p = os.path.join(OUT, f"{sym}.json")
        if os.path.exists(p):
            continue
        rows, cur = [], first[sym] - D.DAY_MS
        while cur < now:
            batch = D.get("/fapi/v1/fundingRate", {"symbol": sym, "startTime": cur, "limit": 1000})
            time.sleep(0.7)
            if not batch:
                break
            rows += [[int(x["fundingTime"]), float(x["fundingRate"])] for x in batch]
            if len(batch) < 1000:
                break
            cur = int(batch[-1]["fundingTime"]) + 1
        D.dump(p, rows)
        if k % 25 == 0:
            print(f"{k}/{len(syms)}", flush=True)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
