"""Round 2 for the long-hold candidates: risk-based sizing, BTC regime split, costs x2,
top-5 symbol removal, and stability by year. Candidates were chosen from longbt.py output."""
import statistics
import sys

import engine as E
import longbt as L

SPLIT = L.SPLIT_MS
CANDS = [("exhausted", 60, "pk20"), ("exhausted", 60, "pk50"),
         ("exhausted", 90, "pk20"), ("exhausted", 90, "pk50"), ("day1", 60, "pk20")]


def m(ts, key="net"):
    if not ts:
        return "n=0"
    r = [t[key] for t in ts]
    return f"n={len(r):4d} mean={statistics.mean(r)*100:+6.2f}% med={statistics.median(r)*100:+6.2f}% win={sum(x>0 for x in r)/len(r)*100:4.1f}%"


def main():
    pump = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
    evs = L.events(pump)
    print(f"pump>={pump}% LIQUID events {len(evs)}")
    for rule, hold, stop in CANDS:
        ts = [t for t in (L.trade(e, rule, hold, stop) for e in evs) if t]
        is_t = [t for t in ts if t["day"] < SPLIT]
        oos = [t for t in ts if t["day"] >= SPLIT]
        print(f"\n===== entry={rule} hold={hold}d stop={stop}")
        sd = sorted(t["stop_dist"] for t in ts if t["stop_dist"])
        print(f"  stop distance from entry: median {statistics.median(sd)*100:.0f}%  p90 {sd[int(.9*len(sd))]*100:.0f}%  max {sd[-1]*100:.0f}%")
        for risk in (0.005, 0.01):
            pi, po = L.portfolio(is_t, 0, risk=risk), L.portfolio(oos, 0, risk=risk)
            pa = L.portfolio(ts, 0, risk=risk)
            print(f"  risk-sized {risk:.1%}/trade (cap 5% notional): IS x{pi['final']:.2f} MDD {pi['mdd']*100:.1f}% | "
                  f"OOS x{po['final']:.2f} MDD {po['mdd']*100:.1f}% | ALL 2021-26 x{pa['final']:.2f} MDD {pa['mdd']*100:.1f}% "
                  f"CAGR {pa['cagr']*100:+.1f}% worst-trade {pa['worst_trade_eq']*100:+.1f}%")
        up = [t for t in ts if t["btc_up"] is True]
        dn = [t for t in ts if t["btc_up"] is False]
        print(f"  BTC above 50d SMA at entry: IS {m([t for t in up if t['day']<SPLIT])} | OOS {m([t for t in up if t['day']>=SPLIT])}")
        print(f"  BTC below 50d SMA at entry: IS {m([t for t in dn if t['day']<SPLIT])} | OOS {m([t for t in dn if t['day']>=SPLIT])}")
        dbl = [dict(t, net=t["net"] - 2 * E.COST_SIDE) for t in ts]
        print(f"  costs x2: IS {m([t for t in dbl if t['day']<SPLIT])} | OOS {m([t for t in dbl if t['day']>=SPLIT])}")
        by = {}
        for t in ts:
            by[t["sym"]] = by.get(t["sym"], 0) + t["net"]
        top5 = sorted(by, key=by.get, reverse=True)[:5]
        print(f"  without top-5 symbols: OOS {m([t for t in oos if t['sym'] not in top5])}")
        print("  by half-year: " + " ".join(
            f"{y}H{h}:{statistics.mean(x['net'] for x in g)*100:+.0f}%"
            for y in range(2021, 2027) for h in (1, 2)
            for g in [[t for t in ts if t['year'] == y and (L.time.gmtime(t['day']/1000).tm_mon <= 6) == (h == 1)]] if g))


if __name__ == "__main__":
    main()
