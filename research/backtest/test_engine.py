"""Sanity tests for the execution simulator (no look-ahead, stop-before-target, costs, funding)."""
import unittest

import engine as E

H = E.HOUR_MS


def bars(ohlc, t0=0):
    return [{"t": t0 + i * H, "o": o, "h": h, "l": l, "c": c, "qv": 1000.0, "tbq": 500.0}
            for i, (o, h, l, c) in enumerate(ohlc)]


def ctx_from(ohlc, funding=()):
    D = E.DAY_MS
    ev = E.Event("XUSDT", 0, 50.0, 200.0, 100.0, 150.0, 1e7, 100, bars(ohlc, t0=D),
                 [(t + D, r) for t, r in funding])
    return E.Ctx(ev)


class TestSimulator(unittest.TestCase):

    def test_time_exit_and_costs(self):
        c = ctx_from([(100, 101, 99, 100), (100, 100, 90, 90)])
        t = E.simulate_short(c, 0, max_hold_h=2)
        self.assertAlmostEqual(t["gross"], 0.10)
        self.assertAlmostEqual(t["net"], 0.10 - 2 * E.COST_SIDE)

    def test_stop_checked_before_target_same_bar(self):
        c = ctx_from([(100, 112, 80, 85)])
        t = E.simulate_short(c, 0, stop=110, target=90, max_hold_h=5)
        self.assertEqual(t["reason"], "stop")
        self.assertAlmostEqual(t["exit"], 110)

    def test_gap_through_stop_fills_at_open(self):
        c = ctx_from([(100, 101, 99, 100), (120, 125, 118, 121)])
        t = E.simulate_short(c, 0, stop=110, max_hold_h=5)
        self.assertAlmostEqual(t["exit"], 120)

    def test_short_receives_positive_funding(self):
        c = ctx_from([(100, 101, 99, 100), (100, 101, 99, 100)], funding=[(H, 0.001), (5 * H, 0.5)])
        t = E.simulate_short(c, 0, max_hold_h=2)
        self.assertAlmostEqual(t["funding"], 0.001)  # only funding inside the holding window

    def test_signal_index_uses_bar_at_or_after_daily_close(self):
        c = ctx_from([(1, 1, 1, 1)] * 3)
        self.assertEqual(c.i_sig, 0)  # t_sig = day_open + 1d = 0


if __name__ == "__main__":
    unittest.main()
