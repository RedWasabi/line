import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import alert_score as S

D = 86_400_000
H = 3_600_000


def k(t, c, qv, n):
    return [t, str(c), str(c), str(c), str(c), "0", t + 1, str(qv), n, "0", "0", "0"]


def raw(spot_share=0.1, funding=0.00001, whale=True, trades=60_000, coin_7d=0.6):
    t0 = 1_780_000_000_000 // D * D
    # 8 closed days + open day; price rises coin_7d over 7 days
    daily = [k(t0 + i * D, 10 * (1 + coin_7d * max(0, i - 1) / 6), 100e6, 1000) for i in range(9)]
    spot = [k(t0 + i * D, 1, 100e6 * spot_share, 10) for i in range(9)]
    hourly = []
    for i in range(169):
        n = trades
        qv = 1e6
        if whale and i >= 168 - 24 and i == 160:
            qv = 5e6           # one hour with 5x the usual average trade size
        hourly.append(k(t0 + i * H, 1, qv, n))
    fund = [{"fundingRate": str(funding)}] * 3
    return {"daily": daily, "hourly": hourly, "fund": fund, "spot": spot}


class TestAlertScore(unittest.TestCase):

    def test_all_five_points(self):
        pts, labels, n = S.compute(raw(), btc7=0.05)
        self.assertEqual((pts, n), (5, 5), labels)
        self.assertEqual(S.badge((pts, labels, n)), " ⭐<b>5/5</b>")

    def test_each_check_can_fail(self):
        self.assertNotIn("Spot≤18%", S.compute(raw(spot_share=0.5), 0.05)[1])
        self.assertNotIn("funding ต่ำ", S.compute(raw(funding=0.0003), 0.05)[1])
        self.assertNotIn("trade ก้อนใหญ่", S.compute(raw(whale=False), 0.05)[1])
        self.assertNotIn("trade เยอะ", S.compute(raw(trades=10_000), 0.05)[1])
        self.assertNotIn("ชนะ BTC 7d", S.compute(raw(coin_7d=0.1), 0.05)[1])
        pts, _, _ = S.compute(raw(spot_share=0.5, funding=0.0003, whale=False, trades=10_000, coin_7d=0.1), 0.05)
        self.assertEqual(pts, 0)
        self.assertEqual(S.badge((1, [], 5)), " 1/5")

    def test_no_spot_market_is_not_spot_light(self):
        r = raw()
        r["spot"] = []
        self.assertNotIn("Spot≤18%", S.compute(r, 0.05)[1])

    def test_unreachable_futures_gives_unscored(self):
        class Resp:
            status_code = 451

        class Sess:
            def get(self, *a, **kw):
                return Resp()
        sc = S.Scorer(session=Sess())
        self.assertIsNone(sc.score("XUSDT"))
        self.assertEqual(S.badge(None), "")


if __name__ == "__main__":
    unittest.main()
