import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "research", "forward"))
sys.path.insert(0, os.path.join(ROOT, "research", "backtest", "filters"))

import forward_log as F  # noqa: E402
import weekly as W  # noqa: E402

D = F.DAY
T0 = 1_780_000_000_000 // D * D


def candles(path):
    """path: [(o, h, l, c)] -> backtest rows (t, o, h, l, c, qv, trades, tbq)."""
    return [(T0 + k * D, o, h, lo, c, 1e6, 0, 0.0) for k, (o, h, lo, c) in enumerate(path)]


class TestPaperTrade(unittest.TestCase):

    def test_time_exit_with_costs_and_funding(self):
        d = candles([(10, 10, 10, 10)] + [(10, 10.5, 9.5, 9)] * 31)
        r = F.paper_trade(d, 0, funding=[(T0 + 2 * D, 0.001), (T0 - D, 0.5)])
        self.assertEqual(r["why"], "time")
        self.assertAlmostEqual(r["net"], 0.1 - 2 * F.PAPER["cost"] + 0.001, places=6)

    def test_stop_and_gap_fill(self):
        d = candles([(10, 10, 10, 10), (10, 11, 9.8, 10.5), (13, 14, 12.8, 13.5)] + [(13, 13, 13, 13)] * 30)
        r = F.paper_trade(d, 0, funding=[])
        self.assertEqual(r["why"], "stop")
        self.assertAlmostEqual(r["net"], (10 - 13) / 10 - 2 * F.PAPER["cost"], places=6)   # gap above the stop
        self.assertEqual(r["days"], 2)

    def test_take_profit(self):
        d = candles([(10, 10, 10, 10), (10, 10.2, 9.5, 9.6), (9, 9.1, 6.5, 7)] + [(7, 7, 7, 7)] * 30)
        r = F.paper_trade(d, 0, funding=[])
        self.assertEqual(r["why"], "tp")
        self.assertAlmostEqual(r["net"], 0.30 - 2 * F.PAPER["cost"], places=6)

    def test_matches_backtest_simulator(self):
        try:
            import trade_bt as T
        except Exception:
            self.skipTest("backtest modules unavailable")
        d = candles([(10, 10, 10, 10), (10, 11, 9.8, 10.5), (10.4, 12.3, 10, 12)] + [(12, 12.4, 11, 11.5)] * 30)
        a = F.paper_trade(d, 0, funding=[])
        b = T.trade_daily(d, 0, F.PAPER["stop"], F.PAPER["tp"], F.PAPER["hold"], [])
        self.assertAlmostEqual(a["net"], b["net"], places=5)
        self.assertEqual(a["why"], b["why"])

    def test_not_enough_days(self):
        self.assertIsNone(F.paper_trade(candles([(10, 10, 10, 10)] * 5), 0, funding=[]))


class TestZoneShadow(unittest.TestCase):

    def test_matches_entry_backtest(self):
        try:
            import entry_bt as E
        except Exception:
            self.skipTest("backtest modules unavailable")
        d = candles([(10, 10, 10, 10), (10, 10.3, 9.8, 10.1), (10.2, 10.6, 10, 10.4)] + [(10, 10.2, 6.5, 7)] * 40)
        a = F.zone_trade(d, 0, 1.05, funding=[])
        b = E.limit_trade(d, 0, 10 * 1.05, F.ZONE_K, 10 * 1.05 * 1.25, 0.30, 30, [], D)
        self.assertEqual(a["why"], "tp")
        self.assertAlmostEqual(a["net"], b["net"], places=5)
        self.assertEqual(a["fill_day"], 2)

    def test_no_fill_and_not_enough_days(self):
        d = candles([(10, 10, 10, 10)] + [(10, 10.2, 9, 9.5)] * 40)
        self.assertEqual(F.zone_trade(d, 0, 1.05, funding=[])["why"], "nofill")
        self.assertIsNone(F.zone_trade(d[:30], 0, 1.05, funding=[]))

    def test_weekly_zone_section(self):
        log = {"entries": [{"spot_share": 1.0, "zone": {"net": 0.1, "why": "tp"}, "paper": {"net": 0.2}},
                           {"spot_share": 1.0, "zone": {"net": 0.0, "why": "nofill"}, "paper": {"net": 0.3}}],
               "exhausted": []}
        text = "\n".join(W.zone_lines(log))
        self.assertIn("| stalled spot <= 2.3x | x1.05 | 2 | 50% | +5.0% | +25.0% |", text)
        self.assertIn("| exhausted | x1.15 | 0 |", text)


class TestWeekly(unittest.TestCase):

    def test_pace_line(self):
        now = F.FREEZE_MS + 30 * D
        e = [{"dxy_regime": "not_up", "age_flag": k % 2 == 0} for k in range(30)]   # 15 per group in 30 days
        line = W.pace_line(e, now)
        self.assertIn("~", line)            # 45 more per group at 0.5/day = 90 days + 30 to resolve
        self.assertIn(str((F.dt.datetime.fromtimestamp((now + 120 * D) / 1000, F.dt.timezone.utc)).date()), line)
        self.assertIn("not enough", W.pace_line([], now))

    def test_paper_and_exhausted_sections(self):
        entries = [{"spot_share": 1.0, "paper": {"net": 0.1, "why": "tp"}},
                   {"spot_share": 5.0, "paper": {"net": -0.2, "why": "stop"}},
                   {"spot_share": 1.5}]
        text = "\n".join(W.paper_lines(entries))
        self.assertIn("| spot <= 2.3x (the live list, the tested rule) | 1 | 100% | +10.0%", text)
        self.assertIn("| other stalled (not traded) | 1 | 0% | -20.0%", text)
        log = {"exhausted": [{"resolved": True, "ex30": -0.1, "ret30": -0.05, "squeeze": False, "spot_share": 1.0}]}
        self.assertIn("| all exhausted | 1 |", "\n".join(W.exhausted_section(log)))

    def test_fade_section_separates_old_method(self):
        st = {"results": [{"kind": "stalled", "bench": "index", "ex30": -0.1, "newhigh": False},
                          {"kind": "stalled", "bench": "median", "ex30": 0.1, "newhigh": True}], "flags": {}}
        text = "\n".join(W.fade_section(st)[0])
        self.assertIn("| stalled (วิธีเก่า) | 1 |", text)
        self.assertIn("| stalled | 1 |", text)


if __name__ == "__main__":
    unittest.main()
