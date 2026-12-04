import json
import os
import sys
import unittest
from unittest.mock import patch

# Ensure project root is importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ["FADE_MONITOR"] = "0"  # main() tests must not hit the network via fade_monitor
os.environ["ALERT_SCORE"] = "0"  # no futures API calls from main() tests
os.environ["FUTURES_API"] = "0"

import binance_bot


def make_kline(open_p, high_p, low_p, close_p, vol_base=1000.0, buy_ratio=0.55):
    """Creates a synthetic Binance 15m kline array.
    Volumes are scaled x100 so the synthetic pair trades well above the RVol dormant-baseline
    floor (RVOL_MIN_BASELINE_QUOTE); ratios between candles are unchanged."""
    vol_base = vol_base * 100
    vol_quote = vol_base * close_p
    taker_buy_base = vol_base * buy_ratio
    taker_buy_quote = vol_quote * buy_ratio
    return [
        0,                  # 0: open time
        str(open_p),        # 1: open
        str(high_p),        # 2: high
        str(low_p),         # 3: low
        str(close_p),       # 4: close
        str(vol_base),      # 5: base volume
        0,                  # 6: close time
        str(vol_quote),     # 7: quote volume
        100,                # 8: num trades
        str(taker_buy_base),# 9: taker buy base
        str(taker_buy_quote)# 10: taker buy quote
    ]


class TestMicrostructureAndScoring(unittest.TestCase):

    def test_dormant_baseline_does_not_explode_rvol(self):
        # QTUM-like: ~$500 per candle for 2 days, then a real $1M burst
        klines = [[0, "0.66", "0.67", "0.65", "0.66", "750", 0, "495", 10, "375", "247"] for _ in range(237)]
        klines += [[0, "0.66", "0.70", "0.65", "0.68", "1719808", 0, "1169469", 999, "900000", "612000"]] * 3
        m = binance_bot.compute_metrics_from_klines(klines)
        self.assertTrue(m["thin_baseline"])
        # measured against the $5k floor, not the $495 median: ~234x -> capped at 99
        self.assertEqual(m["rvol"], binance_bot.RVOL_CAP)
        # same burst on a normal pair ($200k per candle) is a sane ~6x
        normal = [[0, "0.66", "0.67", "0.65", "0.66", "300000", 0, "198000", 10, "150000", "99000"] for _ in range(237)]
        normal += klines[-3:]
        m2 = binance_bot.compute_metrics_from_klines(normal)
        self.assertFalse(m2["thin_baseline"])
        self.assertAlmostEqual(m2["rvol"], 1719808 / 300000, places=2)

    def test_24h_median_rvol_resists_pump_inflation(self):
        # 75 quiet baseline candles (vol=100), followed by 21 elevated pump candles (vol=500),
        # then finalized candle [-3] with vol=500, plus [-2] and [-1].
        klines = [make_kline(10.0, 10.2, 9.9, 10.1, vol_base=100.0) for _ in range(75)]
        klines += [make_kline(10.5, 11.0, 10.4, 10.9, vol_base=500.0) for _ in range(25)]

        metrics = binance_bot.compute_metrics_from_klines(klines)
        self.assertIsNotNone(metrics)
        # 5h mean sees all 19 candles at 500 -> rvol_5h ~ 1.0 (looks stalled)
        self.assertAlmostEqual(metrics["rvol_5h"], 1.0, places=2)
        # 24h median remains anchored at 100 -> rvol_24h = 5.0 (still explosive!)
        self.assertAlmostEqual(metrics["rvol_24h"], 5.0, places=2)
        self.assertAlmostEqual(metrics["rvol"], 5.0, places=2)

    def test_taker_sell_dominance_and_dump_scoring(self):
        klines = [make_kline(10.0, 10.1, 9.9, 10.0, vol_base=100.0, buy_ratio=0.55) for _ in range(95)]
        # Finalized 3 candles [-5], [-4], [-3] show heavy sell dominance & red dump on [-3]
        klines.append(make_kline(10.8, 10.9, 10.5, 10.6, vol_base=200.0, buy_ratio=0.35))
        klines.append(make_kline(10.6, 10.7, 10.2, 10.3, vol_base=250.0, buy_ratio=0.30))
        klines.append(make_kline(10.3, 10.35, 9.7, 9.75, vol_base=400.0, buy_ratio=0.25))  # [-3] finalized
        klines.append(make_kline(9.75, 9.8, 9.6, 9.65, vol_base=150.0, buy_ratio=0.40))   # [-2]
        klines.append(make_kline(9.65, 9.7, 9.6, 9.62, vol_base=50.0, buy_ratio=0.40))    # [-1]

        metrics = binance_bot.compute_metrics_from_klines(klines)
        self.assertGreater(metrics["sell_ratio"], 0.70)
        self.assertLess(metrics["cvd_3c"], 0.0)
        self.assertTrue(metrics["is_red_candle"])

        # Healthy volume ($10M) should trigger Tier 1 (Sell +30, Dump +20 -> >=50, test with wick/RSI)
        score, reasons, _, _ = binance_bot.compute_bearish_exhaustion_score(
            metrics, hp=10.35, curr_price=9.75, vol_usd=10_000_000
        )
        self.assertGreaterEqual(score, 50)
        self.assertTrue(any("Sell" in r for r in reasons))
        self.assertTrue(any("Dump" in r for r in reasons))

    def test_upper_wick_and_rsi_divergence_retail_noise_guard(self):
        # Build uptrend reaching RSI > 70 around index -15, slight pullback, then higher high on weaker RSI
        klines = []
        price = 10.0
        for i in range(70):
            price += 0.02
            klines.append(make_kline(price - 0.01, price + 0.03, price - 0.02, price, vol_base=100.0, buy_ratio=0.55))
        # Strong surge to peak 1 (high RSI)
        for _ in range(12):
            price += 0.50
            klines.append(make_kline(price - 0.45, price + 0.05, price - 0.45, price, vol_base=180.0, buy_ratio=0.65))
        # Mild dip
        for _ in range(6):
            price -= 0.15
            klines.append(make_kline(price + 0.15, price + 0.15, price - 0.05, price, vol_base=120.0, buy_ratio=0.45))
        # Second push slightly above peak 1 with long upper wick rejection & heavy selling
        peak1 = max(float(k[2]) for k in klines[-18:-6])
        klines.append(make_kline(price, peak1 + 0.25, price - 0.1, price + 0.05, vol_base=300.0, buy_ratio=0.35))  # [-5]
        klines.append(make_kline(price + 0.05, peak1 + 0.30, price, price + 0.02, vol_base=300.0, buy_ratio=0.35)) # [-4]
        klines.append(make_kline(price + 0.02, peak1 + 0.40, price - 0.05, price, vol_base=350.0, buy_ratio=0.35)) # [-3] finalized (wick > 0.8)
        klines.append(make_kline(price, price + 0.10, price - 0.05, price - 0.02, vol_base=150.0, buy_ratio=0.40)) # [-2]
        klines.append(make_kline(price - 0.02, price + 0.02, price - 0.04, price - 0.01, vol_base=50.0, buy_ratio=0.45)) # [-1]

        metrics = binance_bot.compute_metrics_from_klines(klines)
        self.assertTrue(metrics["bearish_div"])
        self.assertGreaterEqual(metrics["upper_wick"], 0.70)

        # Score = Sell(30) + Wick(25) + Div(25) = 80 (or 100 if red+2.5x)
        # Healthy ($10M, threshold 60) triggers Tier 1
        score_h, _, trig_h, thresh_h = binance_bot.compute_bearish_exhaustion_score(
            metrics, hp=peak1 + 0.40, curr_price=price, vol_usd=10_000_000
        )
        self.assertEqual(thresh_h, 60)
        self.assertTrue(trig_h)

        # Retail ($2M, threshold 75): test partial signal (e.g. score=55) should NOT trigger
        partial_metrics = dict(metrics, sell_ratio=0.50)  # removes +30 sell dominance -> score=50
        score_r, _, trig_r, thresh_r = binance_bot.compute_bearish_exhaustion_score(
            partial_metrics, hp=peak1 + 0.40, curr_price=price, vol_usd=2_000_000
        )
        self.assertEqual(thresh_r, 75)
        self.assertEqual(score_r, 50)
        self.assertFalse(trig_r)

    def test_atr_dynamic_thresholds(self):
        # High-volatility Healthy FOMO coin (ATR = 5% -> L1->L2 = 15%, Breakdown = 20%)
        l1_l2, bd = binance_bot.get_atr_thresholds(10_000_000, atr_pct=5.0)
        self.assertAlmostEqual(l1_l2, 15.0)
        self.assertAlmostEqual(bd, 20.0)

        # Calm Institutional coin (ATR = 1.5% -> L1->L2 = 4.5%, Breakdown = 6.0%)
        l1_l2_i, bd_i = binance_bot.get_atr_thresholds(50_000_000, atr_pct=1.5)
        self.assertAlmostEqual(l1_l2_i, 4.5)
        self.assertAlmostEqual(bd_i, 6.0)


class TestStateMachineAndLifecycle(unittest.TestCase):

    def _base_coin(self, layer="gainer_l1", hp=100.0, st=80.0, thc=10, now_ts=1_700_000_000):
        return {
            "layer": layer,
            "st": st,
            "hp": hp,
            "lp": None if layer == "gainer_l1" else 85.0,
            "hc": 0,
            "thc": thc,
            "stagnant_ticks": 0,
            "added_at": now_ts - thc * 900,
            "rev": False,
            "rvol": 2.0,
            "last_flash_ts": 0,
            "last_flash_tier": 0,
        }

    def test_fomo_breakdown_transition_and_recovery(self):
        now_ts = 1_700_000_000
        coin = self._base_coin(layer="gainer_l1", hp=100.0, st=60.0, thc=12, now_ts=now_ts)
        # Drop > 14% (Healthy fallback breakdown), below EMA20 (90.0), RSI < 50
        ticker = {"lastPrice": "82.0", "quoteVolume": "10000000", "priceChangePercent": "15.0"}
        metrics = {
            "k_high": 85.0, "k_low": 81.0, "rvol": 3.2,
            "sell_ratio": 0.65, "taker_buy_ratio": 0.35, "cvd_3c": -50000.0,
            "upper_wick": 0.2, "is_red_candle": True,
            "ema20": 90.0, "atr_pct": 3.0, "rsi": 42.0, "prev_rsi": 55.0, "bearish_div": False,
        }
        updated, flash = binance_bot.process_coin_state("FOMOUSDT", coin, ticker, metrics, now_ts)
        self.assertIsNotNone(updated)
        self.assertEqual(updated["layer"], "fomo_breakdown")
        self.assertEqual(updated["bd_price"], 82.0)
        self.assertIsNotNone(flash)
        self.assertEqual(flash["tier"], 2)

        # Next tick: drops lower to 75, then bounces > 20% above lp (75 -> 92) reclaiming EMA20 with buy flow
        ticker_low = {"lastPrice": "75.0", "quoteVolume": "10000000", "priceChangePercent": "5.0"}
        updated, _ = binance_bot.process_coin_state("FOMOUSDT", updated, ticker_low, metrics, now_ts + 900)
        self.assertEqual(updated["lp"], 75.0)

        ticker_rec = {"lastPrice": "92.0", "quoteVolume": "12000000", "priceChangePercent": "25.0"}
        rec_metrics = dict(metrics, taker_buy_ratio=0.60, sell_ratio=0.40, ema20=88.0, rsi=62.0)
        updated, _ = binance_bot.process_coin_state("FOMOUSDT", updated, ticker_rec, rec_metrics, now_ts + 1800)
        self.assertEqual(updated["layer"], "gainer_l1")
        self.assertTrue(updated["rev"])

    def test_flash_alert_cooldown_and_tier_escalation(self):
        now_ts = 1_700_000_000
        coin = self._base_coin(layer="gainer_l1", hp=100.0, st=80.0, thc=10, now_ts=now_ts)
        ticker = {"lastPrice": "97.0", "quoteVolume": "10000000", "priceChangePercent": "20.0"}
        tier1_metrics = {
            "k_high": 99.0, "k_low": 96.0, "rvol": 3.0,
            "sell_ratio": 0.65, "taker_buy_ratio": 0.35, "cvd_3c": -10000.0,
            "upper_wick": 0.70, "is_red_candle": True,
            "ema20": 90.0, "atr_pct": 2.5, "rsi": 74.0, "prev_rsi": 78.0, "bearish_div": True,
        }
        # First Tier 1 trigger -> fires flash
        updated, flash1 = binance_bot.process_coin_state("HOTUSDT", coin, ticker, tier1_metrics, now_ts)
        self.assertIsNotNone(flash1)
        self.assertEqual(flash1["tier"], 1)

        # 15 mins later (inside 90m cooldown), still Tier 1 -> suppressed
        updated, flash_suppressed = binance_bot.process_coin_state("HOTUSDT", updated, ticker, tier1_metrics, now_ts + 900)
        self.assertIsNone(flash_suppressed)

        # 15 mins later, breaks down to Tier 2 -> escalation bypasses cooldown and fires immediately
        bd_ticker = {"lastPrice": "80.0", "quoteVolume": "10000000", "priceChangePercent": "2.0"}
        bd_metrics = dict(tier1_metrics, ema20=90.0, rsi=44.0)
        updated, flash2 = binance_bot.process_coin_state("HOTUSDT", updated, bd_ticker, bd_metrics, now_ts + 1800)
        self.assertEqual(updated["layer"], "fomo_breakdown")
        self.assertIsNotNone(flash2)
        self.assertEqual(flash2["tier"], 2)

    def test_l1_stagnation_auto_expiry_prevents_200d_zombie(self):
        now_ts = 1_700_000_000
        # Simulate a 200-day old zombie coin stuck in gainer_l1 that hasn't made a new high in 72h
        coin = self._base_coin(layer="gainer_l1", hp=100.0, st=80.0, thc=19200, now_ts=now_ts)
        coin["stagnant_ticks"] = binance_bot.L1_STAGNANT_TICKS_LIMIT  # 72h stagnant
        coin["last_hp_ts"] = now_ts - binance_bot.EXPIRY_SECONDS
        ticker = {"lastPrice": "90.0", "quoteVolume": "2000000", "priceChangePercent": "0.5"}  # -10% < 15% Retail thresh
        metrics = {
            "k_high": 91.0, "k_low": 89.0, "rvol": 0.8,
            "sell_ratio": 0.50, "taker_buy_ratio": 0.50, "cvd_3c": 0.0,
            "upper_wick": 0.1, "is_red_candle": False,
            "ema20": 90.5, "atr_pct": 2.0, "rsi": 48.0, "prev_rsi": 49.0, "bearish_div": False,
        }
        updated, _ = binance_bot.process_coin_state("ZOMBIEUSDT", coin, ticker, metrics, now_ts)
        # Exceeded MAX_WATCHLIST_SECONDS and stagnant for 72h -> delisted (None)
        self.assertIsNone(updated)

    def test_legacy_v311_state_backfill_and_rev_preservation(self):
        # Legacy state entry missing added_at, stagnant_ticks, last_flash_ts
        legacy_state = {
            "_metadata": {"state_version": 5, "last_reported_hour": "10", "last_report_time": 1000},
            "OLDUSDT": {
                "layer": "gainer_l1",
                "st": 1.0,
                "hp": 1.2,
                "lp": None,
                "hc": 0,
                "thc": 40,
                "rev": True,
                "rvol": 1.5,
            }
        }
        # Simulate non-reporting tick (same hour '10') -> rev must stay True until hourly report fires
        tickers = [{"symbol": "OLDUSDT", "lastPrice": "1.18", "quoteVolume": "8000000", "bidPrice": "1.17", "priceChangePercent": "18.0"}]
        klines = [make_kline(1.15, 1.19, 1.14, 1.18, vol_base=100.0, buy_ratio=0.55) for _ in range(30)]
        saved_states = []

        with patch.object(binance_bot, "load_state", return_value=json.loads(json.dumps(legacy_state))), \
             patch.object(binance_bot, "get_binance_tickers", return_value=tickers), \
             patch.object(binance_bot, "get_kline_metrics", return_value=binance_bot.compute_metrics_from_klines(klines)), \
             patch.object(binance_bot, "save_state", side_effect=lambda s: saved_states.append(s)), \
             patch.object(binance_bot, "send_telegram_message"), \
             patch("time.gmtime", return_value=binance_bot.time.struct_time((2026, 11, 29, 10, 15, 0, 6, 333, 0))), \
             patch("time.time", return_value=1_700_000_900):
            binance_bot.main()

        self.assertEqual(len(saved_states), 1)
        old_coin = saved_states[0]["OLDUSDT"]
        self.assertIn("added_at", old_coin)
        self.assertTrue(old_coin["rev"])  # Preserved because should_send was False

        # Now simulate hourly boundary ('11' != '10') -> report fires and rev clears to False
        with patch.object(binance_bot, "load_state", return_value=json.loads(json.dumps(saved_states[0]))), \
             patch.object(binance_bot, "get_binance_tickers", return_value=tickers), \
             patch.object(binance_bot, "get_kline_metrics", return_value=binance_bot.compute_metrics_from_klines(klines)), \
             patch.object(binance_bot, "save_state", side_effect=lambda s: saved_states.append(s)), \
             patch.object(binance_bot, "send_telegram_message") as mock_tg, \
             patch("time.gmtime", return_value=binance_bot.time.struct_time((2026, 11, 29, 11, 0, 0, 6, 333, 0))), \
             patch("time.time", return_value=1_700_003_600):
            binance_bot.main()

        self.assertTrue(mock_tg.called)
        self.assertFalse(saved_states[-1]["OLDUSDT"]["rev"])


class TestLegacyLoserAndLowVolume(unittest.TestCase):

    def _metrics(self):
        return {
            "k_high": 10.1, "k_low": 9.9, "rvol": 0.8,
            "sell_ratio": 0.50, "taker_buy_ratio": 0.50, "cvd_3c": 0.0,
            "upper_wick": 0.1, "is_red_candle": False,
            "ema20": 10.0, "atr_pct": 2.0, "rsi": 48.0, "prev_rsi": 49.0, "bearish_div": False,
        }

    def test_loser_l1_expires_after_72h_without_new_low(self):
        now_ts = 1_700_000_000
        coin = {"layer": "loser_l1", "st": 12.0, "hp": None, "lp": 9.0, "hc": 0, "thc": 50,
                "added_at": now_ts - 20 * 86400, "layer_entered_at": now_ts}
        ticker = {"lastPrice": "10.0", "quoteVolume": "3000000", "priceChangePercent": "1.0"}
        updated, _ = binance_bot.process_coin_state("OLDLOSERUSDT", coin, ticker, self._metrics(), now_ts)
        self.assertIsNotNone(updated)
        updated, _ = binance_bot.process_coin_state(
            "OLDLOSERUSDT", updated, ticker, self._metrics(), now_ts + binance_bot.EXPIRY_SECONDS)
        self.assertIsNone(updated)

    def test_loser_l2_timeout_is_wall_clock_not_ticks(self):
        now_ts = 1_700_000_000
        coin = {"layer": "loser_l2", "st": 8.0, "hp": 10.5, "lp": 8.0, "hc": 0, "thc": 50,
                "added_at": now_ts - 86400, "layer_entered_at": now_ts}
        ticker = {"lastPrice": "10.0", "quoteVolume": "3000000", "priceChangePercent": "1.0"}
        # 288 x 5m ticks = 24h: must survive (old tick counter expired here)
        for step in range(1, 289):
            coin, _ = binance_bot.process_coin_state("L2USDT", coin, ticker, self._metrics(), now_ts + step * 300)
            self.assertIsNotNone(coin)
        coin, _ = binance_bot.process_coin_state(
            "L2USDT", coin, ticker, self._metrics(), now_ts + binance_bot.EXPIRY_SECONDS)
        self.assertIsNone(coin)

    def test_tracked_coin_survives_temporary_volume_dip_but_is_not_reported(self):
        state = {
            "_metadata": {"state_version": 5, "last_reported_hour": "10"},
            "DIPUSDT": {"layer": "gainer_l1", "st": 1.0, "hp": 1.3, "lp": None, "hc": 0, "thc": 40,
                        "added_at": 1_699_990_000, "rev": False, "rvol": 1.0},
        }
        tickers = [
            {"symbol": "DIPUSDT", "lastPrice": "1.25", "quoteVolume": "600000", "bidPrice": "1.24", "priceChangePercent": "2.0"},
            {"symbol": "GHOSTUSDT", "lastPrice": "1.0", "quoteVolume": "5000000", "bidPrice": "0", "priceChangePercent": "0.0"},
        ]
        state["GHOSTUSDT"] = dict(state["DIPUSDT"])
        klines = [make_kline(1.24, 1.26, 1.23, 1.25, vol_base=100.0) for _ in range(30)]
        saved, sent = [], []
        with patch.object(binance_bot, "load_state", return_value=json.loads(json.dumps(state))), \
             patch.object(binance_bot, "get_binance_tickers", return_value=tickers), \
             patch.object(binance_bot, "get_kline_metrics", return_value=binance_bot.compute_metrics_from_klines(klines)), \
             patch.object(binance_bot, "save_state", side_effect=saved.append), \
             patch.object(binance_bot, "send_telegram_message", side_effect=sent.append), \
             patch("time.gmtime", return_value=binance_bot.time.struct_time((2026, 11, 29, 11, 0, 0, 6, 333, 0))), \
             patch("time.time", return_value=1_700_003_600):
            binance_bot.main()
        self.assertIn("DIPUSDT", saved[0])
        self.assertEqual(saved[0]["DIPUSDT"]["added_at"], 1_699_990_000)  # history preserved
        self.assertNotIn("GHOSTUSDT", saved[0])  # bidPrice == 0 still purged
        self.assertFalse(any("DIP" in msg for msg in sent))  # below $1M -> hidden from report


class TestMultiWaveAndCompactUX(unittest.TestCase):

    def test_resample_15m_to_1h_with_real_utc_timestamps(self):
        # 25 complete hours (100 candles) + 2 candles in an incomplete 26th hour
        base_ts = 1_700_000_400_000  # aligned nicely
        base_ts = (base_ts // 3_600_000) * 3_600_000
        candles = []
        for idx in range(102):
            price = 10.0 + idx * 0.1
            candles.append({
                "open_time": base_ts + idx * 900_000,
                "open": price,
                "high": price + 0.2,
                "low": price - 0.1,
                "close": price + 0.05,
                "vol_base": 100.0,
            })
        bars_1h = binance_bot.resample_15m_to_1h(candles)
        # Only 25 complete closed hours should be returned (26th partial hour excluded)
        self.assertEqual(len(bars_1h), 25)
        ema_1h = binance_bot.compute_ema([b["close"] for b in bars_1h], period=20)
        self.assertIsNotNone(ema_1h)

    def test_multiwave_squeeze_guard_blocks_above_1h_ema20(self):
        now_ts = 1_700_000_000
        coin = {
            "layer": "gainer_l1", "st": 80.0, "hp": 100.0, "lp": None,
            "hc": 0, "thc": 20, "stagnant_ticks": 0, "added_at": now_ts - 5 * 3600,
            "rev": False, "rvol": 3.0, "last_flash_ts": 0, "last_flash_tier": 0,
        }
        # Price dipped to 84 (-16% from peak, below 15m ema20=88), BUT still ABOVE 1h EMA-20 (82.0)
        ticker = {"lastPrice": "84.0", "quoteVolume": "10000000", "priceChangePercent": "18.0"}
        metrics_above_1h = {
            "k_high": 85.0, "k_low": 83.5, "rvol": 3.0,
            "sell_ratio": 0.65, "taker_buy_ratio": 0.35, "cvd_3c": -20000.0,
            "upper_wick": 0.70, "is_red_candle": True,
            "ema20": 88.0, "ema20_1h": 82.0, "rsi_1h": 58.0,
            "atr_pct": 3.0, "rsi": 44.0, "prev_rsi": 55.0, "bearish_div": True,
        }
        updated, flash_blocked = binance_bot.process_coin_state("WAVEUSDT", coin, ticker, metrics_above_1h, now_ts)
        # Guard must block Tier 2 fomo_breakdown AND block Tier 1 Flash Alert
        self.assertEqual(updated["layer"], "gainer_l2")
        self.assertTrue(updated["bull_flag_risk"])
        self.assertFalse(updated["below_1h_ema20"])
        self.assertIsNone(flash_blocked)

        # Now price breaks BELOW 1h EMA-20 (82.0 -> price 80.0) -> breakdown + Flash Alert allowed
        ticker_break = {"lastPrice": "80.0", "quoteVolume": "10000000", "priceChangePercent": "10.0"}
        updated, flash_ok = binance_bot.process_coin_state("WAVEUSDT", updated, ticker_break, metrics_above_1h, now_ts + 900)
        self.assertEqual(updated["layer"], "fomo_breakdown")
        self.assertTrue(updated["below_1h_ema20"])
        self.assertIsNotNone(flash_ok)
        self.assertEqual(flash_ok["tier"], 2)

    def test_pre_drop_radar_and_compact_ui_caps(self):
        now_ts = 1_700_000_000
        # 1. Mature 10h coin below 1h EMA-20 with Sell 60% -> goes to Pre-Drop Radar (and removed from L1 list)
        mature_coin = {
            "layer": "gainer_l1", "st": 1.0, "hp": 1.35, "lp": None, "hc": 0, "thc": 40,
            "added_at": now_ts - 10 * 3600, "rvol": 2.5, "sell_ratio": 0.60, "rsi": 52.0,
            "prev_rsi": 60.0, "bearish_score": 55, "below_1h_ema20": True, "bull_flag_risk": False,
            "tier1_warn": False, "rev": False,
        }
        report_data = {
            "gainer_l1": [{
                "symbol": "MATUREUSDT", "coin": mature_coin, "curr_price": 1.28,
                "vol_usd": 12_000_000, "ch24": 28.0, "rvol": 2.5,
            }],
            "gainer_l2": [],
            "fomo_breakdown": [],
            "surges": [],
        }
        # Add 10 normal L1 coins (to test Top 8 cap + tail summary) and 7 surges (to test Top 5 cap)
        for i in range(10):
            sym = f"COIN{i}USDT"
            c = {
                "layer": "gainer_l1", "st": 10.0, "hp": 10.5, "lp": None, "hc": 0, "thc": 2,
                "added_at": now_ts - 1800, "rvol": 1.0 + i * 0.4, "sell_ratio": 0.45,
                "rsi": 62.0, "prev_rsi": 60.0, "bearish_score": 0,
                "below_1h_ema20": False, "bull_flag_risk": True, "tier1_warn": False, "rev": False,
            }
            item = {"symbol": sym, "coin": c, "curr_price": 10.4, "vol_usd": 6_000_000, "ch24": 4.0 + i, "rvol": 1.0 + i * 0.4}
            report_data["gainer_l1"].append(item)
            if i < 7:
                report_data["surges"].append(item)

        sections = dict(binance_bot.build_hourly_sections(report_data, now_ts))
        radar_title = "🎯 <b>Pre-Drop Radar (FOMO นาน &lt;1hEMA20)</b>"
        surge_title = "🚀 <b>Volume Surge (Top 5)</b>"
        l1_title = "🔥 <b>Gainer L1 (Top 8)</b>"

        self.assertIn(radar_title, sections)
        self.assertEqual(len(sections[radar_title]), 1)
        self.assertIn("<b>MATURE</b>", sections[radar_title][0])
        self.assertNotIn("MATUREUSDT", sections[radar_title][0])  # stripped USDT
        # Compact 2-line card check
        self.assertEqual(len(sections[radar_title][0].splitlines()), 2)

        # Surges: 5 cards + 1 tail line = 6 entries
        self.assertEqual(len(sections[surge_title]), 6)
        self.assertIn("Surge อื่นๆ (2)", sections[surge_title][-1])

        # Gainer L1 (10 normal after MATURE moved to Radar): 8 cards + 1 tail line = 9 entries
        self.assertEqual(len(sections[l1_title]), 9)
        self.assertIn("อื่นๆ (2)", sections[l1_title][-1])


if __name__ == "__main__":
    unittest.main()


class TestPumpAgeAndDecline(unittest.TestCase):

    def test_decline_mark_set_and_cleared(self):
        import binance_bot as B
        now = 1_780_000_000
        coin = {"layer": "gainer_l1", "hp": 100.0, "added_at": now - 2 * 86400 - 4 * 3600}
        B.update_decline(coin, 99.0, True, now)            # only 1% under the peak
        self.assertNotIn("decline_ts", coin)
        B.update_decline(coin, 96.0, True, now)            # 4% under and below the EMA
        self.assertEqual(coin["decline_ts"], now)
        B.update_decline(coin, 95.0, True, now + 3600)     # keeps the first time
        self.assertEqual(coin["decline_ts"], now)
        self.assertEqual(B.pump_age_text(coin, now + 5 * 3600), "ปั๊มมา 2d09h · 📉เริ่มลง 5h00m")
        B.update_decline(coin, 97.0, False, now + 7200)    # back above the EMA
        self.assertNotIn("decline_ts", coin)
        self.assertEqual(B.pump_age_text(coin, now), "ปั๊มมา 2d04h")
