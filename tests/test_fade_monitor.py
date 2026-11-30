import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import fade_monitor as F

D = F.DAY_MS
T0 = 1_780_000_000_000 // D * D  # a UTC midnight ("today")


def day(t, o, h, l, c, qv=60e6):
    return {"t": t, "o": o, "h": h, "l": l, "c": c, "qv": qv, "close_t": t + D - 1}


def series(closes, highs=None, qv=60e6, end=T0):
    """Closed daily candles ending yesterday, plus today's open candle."""
    n = len(closes)
    out = []
    for k, c in enumerate(closes):
        t = end - (n - k) * D
        prev = closes[k - 1] if k else c
        out.append(day(t, prev, (highs[k] if highs else max(prev, c)), min(prev, c), c, qv))
    out.append(day(end, closes[-1], closes[-1], closes[-1], closes[-1], 1e6))
    return out


class FakeMarket:
    source = "fapi"

    def __init__(self, daily, tick):
        self.daily, self.tick = daily, tick

    def tickers(self):
        return self.tick

    def klines(self, sym, interval, limit=None):
        return self.daily[sym][-limit:] if limit else self.daily[sym]


def exhausted_closes():
    # 20 quiet days at 10, pump +35% to 13.5 (high 15), then fades to 11.0 over 3 days
    closes = [10.0] * 20 + [13.5, 13.0, 12.0, 11.0]
    highs = [10.1] * 20 + [15.0, 14.0, 13.0, 12.0]
    return closes, highs


def stalled_closes():
    # base 10 for 40 days, climbs to 25 over 30 days (+150%), then drifts at ~20 for 10 days
    closes = [10.0] * 60 + [10 + 15 * (k + 1) / 30 for k in range(30)] + [21, 20.5, 20, 20.3, 20, 19.8, 20.1, 19.9, 20, 19.7]
    return closes


class TestSignals(unittest.TestCase):

    def test_exhausted_detected_and_thin_coin_ignored(self):
        c, h = exhausted_closes()
        d = F.closed_only(series(c, h), T0)
        ex = F.exhausted_info(d, F.FLOORS["fapi"])
        self.assertIsNotNone(ex)
        self.assertEqual(ex["days"], 3)
        self.assertAlmostEqual(ex["from_peak"], 11 / 15 - 1)
        thin = F.closed_only(series(c, h, qv=1e6), T0)
        self.assertIsNone(F.exhausted_info(thin, F.FLOORS["fapi"]))

    def test_not_exhausted_while_still_near_peak(self):
        closes = [10.0] * 20 + [13.5, 14.0]
        d = F.closed_only(series(closes, [10.1] * 20 + [15.0, 14.5]), T0)
        self.assertIsNone(F.exhausted_info(d, F.FLOORS["fapi"]))

    def test_stalled_detected(self):
        d = F.closed_only(series(stalled_closes()), T0)
        st = F.stalled_info(d, F.FLOORS["fapi"])
        self.assertIsNotNone(st)
        self.assertGreaterEqual(st["rise"], 1.0)
        self.assertGreaterEqual(st["days_since_high"], 7)
        self.assertGreaterEqual(st["weeks_up"], 3)

    def test_stalled_rejected_when_pumping_again_or_back_to_base(self):
        c = stalled_closes()
        repump = c[:-1] + [c[-2] * 1.25]  # +25% day today, still below the 25 peak
        self.assertIsNone(F.stalled_info(F.closed_only(series(repump), T0), F.FLOORS["fapi"]))
        back = c[:-1] + [12.0]  # only +20% over base
        self.assertIsNone(F.stalled_info(F.closed_only(series(back), T0), F.FLOORS["fapi"]))
        plateau = [10.0] * 60 + [25.0] * 30 + c[-10:]  # jumped, sat on a plateau for weeks, now drifting
        self.assertIsNotNone(F.stalled_info(F.closed_only(series(plateau), T0), F.FLOORS["fapi"]))


class TestRun(unittest.TestCase):

    def test_daily_report_flags_and_follow_up(self):
        c1, h1 = exhausted_closes()
        daily = {"PUMPUSDT": series(c1, h1), "RUNUSDT": series(stalled_closes()),
                 "FLATUSDT": series([5.0] * 100)}
        tick = {"PUMPUSDT": {"last": 11.0, "chg": -8, "qvol": 200e6},
                "RUNUSDT": {"last": 19.7, "chg": -1, "qvol": 80e6},
                "FLATUSDT": {"last": 5.0, "chg": 0, "qvol": 80e6}}
        mkt = FakeMarket(daily, tick)
        state, msgs = F.new_state(), []
        F.run(T0 / 1000 + 300, msgs.append, dry_run=True, market=mkt, state=state)
        self.assertEqual(len(msgs), 1)
        self.assertIn("ไม่ใช่สัญญาณซื้อขาย", msgs[0])
        self.assertIn("🆕 <b>PUMP</b>", msgs[0])
        self.assertIn("🆕 <b>RUN</b>", msgs[0])
        self.assertNotIn("FLAT", msgs[0])
        self.assertEqual(state["flags"]["PUMPUSDT"]["kind"], "exhausted")
        self.assertEqual(state["flags"]["RUNUSDT"]["kind"], "stalled")

        # same day: no second message
        F.run(T0 / 1000 + 900, msgs.append, dry_run=True, market=mkt, state=state)
        self.assertEqual(len(msgs), 1)

        # 31 days later: PUMP fell to 6, RUN made a new high (another wave) -> follow-up + 🔺
        later = T0 + 31 * D
        daily["PUMPUSDT"] = series([6.0] * 100, end=later)
        daily["RUNUSDT"] = series([20.0] * 95 + [30.0] * 5, end=later)
        tick["PUMPUSDT"]["last"], tick["RUNUSDT"]["last"] = 6.0, 30.0
        F.run(later / 1000 + 300, msgs.append, dry_run=True, market=mkt, state=state)
        self.assertAlmostEqual(state["flags"]["PUMPUSDT"]["chg30"], 6 / 11 - 1, places=3)
        self.assertTrue(state["flags"]["RUNUSDT"]["newhigh"])
        self.assertIn("🔺", msgs[-1])
        self.assertIn("ติดตามผลจริงหลังเตือน", msgs[-1])

        # 61 days: archived into results
        last = T0 + 61 * D
        daily["PUMPUSDT"] = series([5.0] * 100, end=last)
        F.run(last / 1000 + 300, msgs.append, dry_run=True, market=mkt, state=state)
        self.assertNotIn("PUMPUSDT", state["flags"])
        self.assertTrue(any(r["sym"] == "PUMPUSDT" and r["chg60"] < 0 for r in state["results"]))

    def test_spot_share_filter_and_stars(self):
        c1, h1 = exhausted_closes()
        daily = {"PUMPUSDT": series(c1, h1), "RUNUSDT": series(stalled_closes()),
                 "SPOTHEAVYUSDT": series(stalled_closes()), "NOSPOTUSDT": series(stalled_closes())}
        tick = {s: {"last": 10.0, "chg": 0, "qvol": 80e6} for s in daily}

        class SpotMarket(FakeMarket):
            def spot_qv(self, sym, days=7):
                if sym == "NOSPOTUSDT":
                    return {}
                share = 0.5 if sym == "SPOTHEAVYUSDT" else 0.1
                return {k["t"]: k["qv"] * share for k in self.daily[sym]}

        msgs = []
        st = F.run(T0 / 1000 + 300, msgs.append, dry_run=True, market=SpotMarket(daily, tick), state=F.new_state())
        self.assertIn("RUNUSDT", st["flags"])            # futures-driven stalled coin kept
        self.assertNotIn("SPOTHEAVYUSDT", st["flags"])   # spot-heavy stalled coin dropped
        self.assertNotIn("NOSPOTUSDT", st["flags"])      # no spot market -> dropped (squeeze-prone)
        self.assertTrue(st["flags"]["PUMPUSDT"]["star"])  # exhausted + spot-light -> star
        self.assertFalse(st["flags"]["RUNUSDT"]["star"])  # only -21% from peak, star needs -37%
        self.assertIn("⭐ <b>PUMP</b>", msgs[0])
        self.assertIn("Spot 10% ของ Fut", msgs[0])

    def test_spot_share_math(self):
        d = [{"t": k, "qv": 100.0} for k in range(10)]
        self.assertAlmostEqual(F.spot_share(d, {k: 20.0 for k in range(10)}), 0.2)
        self.assertEqual(F.spot_share(d, {}), 0.0)
        self.assertIsNone(F.spot_share(d, None))

    def test_run_never_raises(self):
        class Broken(FakeMarket):
            def tickers(self):
                raise RuntimeError("HTTP 451")
        self.assertIsNone(F.run(T0 / 1000, lambda m: None, dry_run=True, market=Broken({}, {}),
                                state=F.new_state()))

    def test_spot_fallback(self):
        class Resp:
            status_code = 451

        class Sess:
            def get(self, *a, **k):
                return Resp()
        self.assertEqual(F.Market(session=Sess()).source, "spot")


if __name__ == "__main__":
    unittest.main()
