import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import binance_bot


class TestEndToEnd5MinSimulation(unittest.TestCase):
    """Replays 5-minute cron ticks (matching GitHub Actions actual cadence)."""

    def _init_coin(self, price, now_ts):
        return {
            "layer": "gainer_l1",
            "st": price,
            "hp": price,
            "lp": None,
            "hc": 0,
            "thc": 0,
            "stagnant_ticks": 0,
            "added_at": now_ts,
            "last_hp_ts": now_ts,
            "layer_entered_at": now_ts,
            "rev": False,
            "rvol": 3.0,
            "last_flash_ts": 0,
            "last_flash_tier": 0,
        }

    def test_scenario_a_fomo_peak_breakdown_and_recovery_over_5m_ticks(self):
        t0 = 1_700_000_000
        coin = self._init_coin(1.00, t0)
        # 1. Pump for 5 hours (60 x 5m ticks) up to Peak 1.50
        for step in range(1, 61):
            ts = t0 + step * 300
            coin["thc"] += 1
            p = 1.00 + (step / 60.0) * 0.50
            ticker = {"lastPrice": str(p), "quoteVolume": "12000000", "priceChangePercent": "35.0"}
            metrics = {
                "k_high": p, "k_low": p * 0.99, "rvol": 3.5,
                "sell_ratio": 0.42, "taker_buy_ratio": 0.58, "cvd_3c": 20000.0,
                "upper_wick": 0.15, "is_red_candle": False,
                "ema20": p * 0.94, "ema20_1h": p * 0.90, "rsi_1h": 70.0,
                "atr_pct": 2.5, "rsi": 76.0, "prev_rsi": 72.0, "bearish_div": False,
            }
            coin, flash = binance_bot.process_coin_state("RUNUSDT", coin, ticker, metrics, ts)
            self.assertEqual(coin["layer"], "gainer_l1")
            self.assertIsNone(flash)

        # 2. Break below 1h EMA-20 (1.35) & 15m EMA-20 (1.38) down to 1.25 (-16.7% from 1.50)
        ts_bd = t0 + 61 * 300
        coin["thc"] += 1
        bd_ticker = {"lastPrice": "1.25", "quoteVolume": "15000000", "priceChangePercent": "18.0"}
        bd_metrics = {
            "k_high": 1.32, "k_low": 1.24, "rvol": 4.2,
            "sell_ratio": 0.68, "taker_buy_ratio": 0.32, "cvd_3c": -50000.0,
            "upper_wick": 0.30, "is_red_candle": True,
            "ema20": 1.38, "ema20_1h": 1.35, "rsi_1h": 48.0,
            "atr_pct": 2.5, "rsi": 41.0, "prev_rsi": 60.0, "bearish_div": True,
        }
        coin, flash_bd = binance_bot.process_coin_state("RUNUSDT", coin, bd_ticker, bd_metrics, ts_bd)
        self.assertEqual(coin["layer"], "fomo_breakdown")
        self.assertIsNotNone(flash_bd)
        self.assertEqual(flash_bd["tier"], 2)

        # 3. Bounce > 20% from 1.24 -> 1.52 reclaiming EMA-20 with buy flow
        ts_rec = ts_bd + 300
        coin["thc"] += 1
        rec_ticker = {"lastPrice": "1.52", "quoteVolume": "18000000", "priceChangePercent": "40.0"}
        rec_metrics = dict(bd_metrics, taker_buy_ratio=0.62, sell_ratio=0.38, ema20=1.35, rsi=64.0)
        coin, _ = binance_bot.process_coin_state("RUNUSDT", coin, rec_ticker, rec_metrics, ts_rec)
        self.assertEqual(coin["layer"], "gainer_l1")
        self.assertTrue(coin["rev"])

    def test_scenario_b_multiwave_bull_flag_blocked_under_5m_ticks(self):
        t0 = 1_700_000_000
        coin = self._init_coin(10.0, t0)
        coin["hp"] = 14.0
        coin["thc"] = 60
        # Dips -14% to 12.04 while holding ABOVE 1h EMA-20 (11.80) for 6 ticks
        for step in range(1, 7):
            ts = t0 + step * 300
            coin["thc"] += 1
            ticker = {"lastPrice": "12.04", "quoteVolume": "12000000", "priceChangePercent": "20.0"}
            metrics = {
                "k_high": 12.30, "k_low": 12.00, "rvol": 2.8,
                "sell_ratio": 0.62, "taker_buy_ratio": 0.38, "cvd_3c": -15000.0,
                "upper_wick": 0.65, "is_red_candle": True,
                "ema20": 12.60, "ema20_1h": 11.80, "rsi_1h": 58.0,
                "atr_pct": 2.5, "rsi": 46.0, "prev_rsi": 55.0, "bearish_div": True,
            }
            coin, flash = binance_bot.process_coin_state("WAVEUSDT", coin, ticker, metrics, ts)
            self.assertNotEqual(coin["layer"], "fomo_breakdown")
            self.assertTrue(coin["bull_flag_risk"])
            self.assertIsNone(flash)

    def test_scenario_c_5min_cron_72h_stagnation_invariance(self):
        t0 = 1_700_000_000
        coin = self._init_coin(10.0, t0)
        coin["hp"] = 11.0
        ticker = {"lastPrice": "10.2", "quoteVolume": "2000000", "priceChangePercent": "2.0"}
        metrics = {
            "k_high": 10.3, "k_low": 10.1, "rvol": 0.8,
            "sell_ratio": 0.50, "taker_buy_ratio": 0.50, "cvd_3c": 0.0,
            "upper_wick": 0.1, "is_red_candle": False,
            "ema20": 10.4, "ema20_1h": 10.5, "rsi_1h": 47.0,
            "atr_pct": 2.0, "rsi": 48.0, "prev_rsi": 49.0, "bearish_div": False,
        }
        # Replay 288 x 5m ticks = 24 hours: MUST NOT expire yet!
        for step in range(1, 289):
            ts = t0 + step * 300
            coin["thc"] += 1
            coin, _ = binance_bot.process_coin_state("STAGUSDT", coin, ticker, metrics, ts)
            self.assertIsNotNone(coin, f"Prematurely expired at 5m tick {step} ({step * 5 / 60:.1f}h)")

        # Continue up to 864 x 5m ticks = 72 hours: MUST expire/demote at 72h mark
        expired_or_demoted = False
        for step in range(289, 865):
            ts = t0 + step * 300
            coin["thc"] += 1
            coin, _ = binance_bot.process_coin_state("STAGUSDT", coin, ticker, metrics, ts)
            if coin is None or coin["layer"] != "gainer_l1":
                expired_or_demoted = True
                self.assertGreaterEqual(ts - t0, binance_bot.EXPIRY_SECONDS)
                break
        self.assertTrue(expired_or_demoted)


if __name__ == "__main__":
    unittest.main()
