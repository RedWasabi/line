"""No-look-ahead checks: every feature at day i must be identical when all data after i is removed.
Run: ..\\..\\..\\.venv\\Scripts\\python.exe -m unittest test_features   (from this folder)"""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import common as C
import features as F


def synth(n=200, seed=1, t0=1609459200000):
    rnd = random.Random(seed)
    rows, p = [], 10.0
    for k in range(n):
        o = p
        p = max(0.1, p * (1 + rnd.uniform(-0.15, 0.2)))
        qv = rnd.uniform(5e6, 80e6)
        rows.append((t0 + k * C.DAY, o, max(o, p) * 1.05, min(o, p) * 0.95, p, qv, rnd.randint(1000, 90000),
                     qv * rnd.uniform(0.4, 0.6)))
    return rows


class TestNoLookAhead(unittest.TestCase):

    def test_features_ignore_future_rows(self):
        d = synth()
        btc = synth(seed=2)
        btc_t = {r[0]: r[4] for r in btc}
        btc_pack = (btc, {r[0]: j for j, r in enumerate(btc)})
        spot = {r[0]: r[5] * 0.2 for r in d}
        fund = [[r[0] + h * 8 * 3_600_000, 0.0001 * ((h % 3) - 1)] for r in d for h in range(3)]
        sectors = {"X": ["AI"], "Y": ["AI"]}
        pumps = {"AI": [("Y", d[150][0]), ("Y", d[190][0])]}
        i = 150
        full = self._feats(d, i, btc_t, btc_pack, spot, fund, sectors, pumps)
        cut = d[:i + 1]
        part = self._feats(cut, i, btc_t, btc_pack, spot, fund, sectors, pumps)
        self.assertEqual(full, part)
        # the future pump on day 190 must not count for day 150
        self.assertEqual(full["heat"], 1)

    def _feats(self, d, i, btc_t, btc_pack, spot, fund, sectors, pumps):
        return {
            "trades": F.trades7(d, i), "whale": F.whale_ratio(d, i), "sell": F.sell_share7(d, i),
            "spot": F.spot_share(d, i, spot), "age": F.age_days(d, i),
            "fund": F.funding_mean(fund, d[i][0] + C.DAY - 1), "rs": F.rel_strength(d, i, btc_t, 7),
            "btc": F.btc_regime(btc_pack, d[i][0]), "dd": F.drawdown_from_peak(d, i),
            "fr": F.failed_rally(d, i), "heat": F.sector_heat("X", d[i][0], sectors, pumps),
        }

    def test_funding_window_excludes_later_settlements(self):
        fund = [[1000, 0.01], [2000, 0.02], [5000, 0.5]]
        self.assertAlmostEqual(F.funding_mean(fund, 2500, days=1), 0.015)


if __name__ == "__main__":
    unittest.main()
