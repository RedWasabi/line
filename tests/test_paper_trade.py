import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import paper_trade as P

D = P.DAY_MS
H = P.HOUR_MS
T0 = 1_780_000_000_000 // D * D  # a UTC midnight


def day(t, o, h, l, c, qv=60e6):
    return {"t": t, "o": o, "h": h, "l": l, "c": c, "qv": qv, "close_t": t + D - 1}


class FakeMarket:
    source = "fapi"

    def __init__(self):
        self.tick = {}
        self.daily = {}
        self.hourly = {}
        self.funding = 0.0

    def tickers(self):
        return self.tick

    def klines(self, sym, interval, limit=None, start=None):
        if interval == "1d":
            return self.daily[sym][-limit:] if limit else self.daily[sym]
        bars = self.hourly.get(sym, [])
        return [b for b in bars if start is None or b["t"] >= start]

    def funding_sum(self, sym, a, b):
        return self.funding


def pump_series(now_day, pump_close=13.5, pump_high=14.0):
    """8 quiet days at 10, pump day closing +35% (yesterday), today's open candle."""
    days = [day(now_day - (9 - i) * D, 10, 10.2, 9.8, 10.0, qv=20e6) for i in range(8)]
    days.append(day(now_day - D, 10, pump_high, 9.9, pump_close, qv=300e6))
    days.append(day(now_day, pump_close, pump_close, pump_close, pump_close, qv=1e6))
    return days


class TestPaperTrade(unittest.TestCase):

    def test_detect_pump_requires_liquidity_and_single_day(self):
        d = pump_series(T0)
        ev = P.detect_pump(d, P.FLOORS["fapi"])
        self.assertIsNotNone(ev)
        self.assertAlmostEqual(ev["pre_close"], 10.0)
        self.assertAlmostEqual(ev["sig_high"], 14.0)
        thin = [dict(k, qv=1e6) for k in d]
        self.assertIsNone(P.detect_pump(thin, P.FLOORS["fapi"]))  # thin coin -> ignored

    def test_risk_based_sizing_caps_notional(self):
        book = {"equity": 10_000.0, "open": [], "closed": []}
        pos = P.open_position(book, "XUSDT", "day1", 10.0, 14.0, T0, "fapi")
        self.assertAlmostEqual(pos["stop"], 16.8)
        # stop distance 68% -> 0.5%/0.68 = 0.735% of equity
        self.assertAlmostEqual(pos["notional"], round(10_000 * 0.005 / 0.68, 2), places=2)
        pos2 = P.open_position(book, "YUSDT", "day1", 10.0, 8.4, T0, "fapi")  # tiny stop -> capped 5%
        self.assertLessEqual(pos2["notional"], 500.0)

    def test_full_cycle_day1_open_then_exhausted_open_then_stop_and_time_exit(self):
        mkt = FakeMarket()
        mkt.daily["PUMPUSDT"] = pump_series(T0)
        mkt.tick = {"PUMPUSDT": {"last": 13.5, "chg": 35.0, "qvol": 300e6}}
        state = P.new_state()
        msgs = []
        # Day 0 scan: pump detected -> day1 short opened, symbol watched
        P.run(T0 / 1000 + 300, msgs.append, dry_run=True, market=mkt, state=state)
        self.assertEqual(len(state["books"]["day1"]["open"]), 1)
        self.assertIn("PUMPUSDT", state["watch"])
        self.assertIn("ไม่มีการส่งคำสั่งจริง", msgs[-1])

        # Same day again: no second scan, nothing new
        P.run(T0 / 1000 + 900, msgs.append, dry_run=True, market=mkt, state=state)
        self.assertEqual(len(state["books"]["day1"]["open"]), 1)

        # Day 1: yesterday spiked to a new peak 15.0, then closed at 11.0
        # (-26.7% from peak, retention (11-10)/4 = 0.25) -> exhausted short, stop 15 x 1.2 = 18
        d1 = T0 + D
        mkt.daily["PUMPUSDT"] = mkt.daily["PUMPUSDT"][:-1] + [day(T0, 13.5, 15.0, 10.9, 11.0), day(d1, 11, 11, 11, 11)]
        mkt.tick["PUMPUSDT"] = {"last": 11.0, "chg": -18.0, "qvol": 200e6}
        P.run(d1 / 1000 + 300, msgs.append, dry_run=True, market=mkt, state=state)
        ex = state["books"]["exhausted"]["open"]
        self.assertEqual(len(ex), 1)
        self.assertAlmostEqual(ex[0]["stop"], 18.0)
        self.assertNotIn("PUMPUSDT", state["watch"])

        # Later: a squeeze high of 17.0 hits the day1 stop (14 x 1.2 = 16.8) but not the exhausted stop (18)
        mkt.hourly["PUMPUSDT"] = [{"t": d1 + 5 * H, "o": 12, "h": 17.0, "l": 12, "c": 13, "qv": 1, "close_t": d1 + 6 * H - 1}]
        mkt.tick["PUMPUSDT"]["last"] = 13.0
        mkt.funding = -0.01
        P.run((d1 + 7 * H) / 1000, msgs.append, dry_run=True, market=mkt, state=state)
        closed = state["books"]["day1"]["closed"]
        self.assertEqual(closed[0]["reason"], "stop")
        self.assertAlmostEqual(closed[0]["exit"], 16.8)
        self.assertAlmostEqual(closed[0]["net"], (13.5 - 16.8) / 13.5 - 0.003 - 0.01, places=4)
        self.assertEqual(len(state["books"]["exhausted"]["open"]), 1)

        # 60 days later: exhausted position exits on time
        mkt.hourly["PUMPUSDT"] = []
        mkt.tick["PUMPUSDT"]["last"] = 5.0
        mkt.funding = 0.0
        P.run((d1 + 61 * D) / 1000, msgs.append, dry_run=True, market=mkt, state=state)
        rec = state["books"]["exhausted"]["closed"][0]
        self.assertEqual(rec["reason"], "time")
        self.assertGreater(rec["pnl"], 0)
        self.assertGreater(state["books"]["exhausted"]["equity"], P.START_EQUITY)

    def test_delisted_symbol_is_closed_and_run_never_raises(self):
        mkt = FakeMarket()
        state = P.new_state()
        state["last_scan_day"] = P._day_str(T0)
        P.open_position(state["books"]["day1"], "GONEUSDT", "day1", 2.0, 2.5, T0 - D, "fapi")
        P.run(T0 / 1000 + 60, lambda m: None, dry_run=True, market=mkt, state=state)
        self.assertEqual(state["books"]["day1"]["closed"][0]["reason"], "delisted")

        class Broken(FakeMarket):
            def tickers(self):
                raise RuntimeError("HTTP 451")
        self.assertIsNone(P.run(T0 / 1000, lambda m: None, dry_run=True, market=Broken(), state=P.new_state()))

    def test_spot_fallback_records_unknown_funding(self):
        class Resp:
            status_code = 451

        class Sess:
            def get(self, *a, **k):
                return Resp()
        m = P.Market(session=Sess())
        self.assertEqual(m.source, "spot")
        self.assertIsNone(m.funding_sum("XUSDT", 0, 1))


if __name__ == "__main__":
    unittest.main()
