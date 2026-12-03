import json
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ["FADE_MONITOR"] = "0"
os.environ["ALERT_SCORE"] = "0"  # no futures API calls from main() tests
os.environ["FUTURES_API"] = "0"

import alert_tracker as A
import binance_bot

T = 1_700_000_000


def make_kline(o, h, l, c, vol_base=100.0, buy_ratio=0.55):
    vq = vol_base * c
    return [0, str(o), str(h), str(l), str(c), str(vol_base), 0, str(vq), 100,
            str(vol_base * buy_ratio), str(vq * buy_ratio)]


def tick(sym, last, high=None):
    return {sym: {"symbol": sym, "lastPrice": str(last), "highPrice": str(high or last)}}


class TestAlertTracker(unittest.TestCase):

    def test_dedup_horizons_and_archive(self):
        md = {}
        self.assertTrue(A.log_alert(md, "XUSDT", "t1", 10.0, 12.0, T))
        self.assertFalse(A.log_alert(md, "XUSDT", "t1", 9.8, 12.0, T + 3600))   # same kind within 24h
        self.assertTrue(A.log_alert(md, "XUSDT", "bd", 9.8, 12.0, T + 3600))    # escalation is its own kind

        A.update(md, tick("XUSDT", 9.0), T + 86_400)          # 24h: -10%
        A.update(md, tick("XUSDT", 11.0, 12.5), T + 259_200)  # 72h: +10%, 24h high 12.5 > peak 12
        arch = A.update(md, tick("XUSDT", 8.0), T + 604_800)  # 7d: -20%, archived
        t1 = [r for r in arch if r["kind"] == "t1"][0]
        self.assertAlmostEqual(t1["24h"], -0.1)
        self.assertAlmostEqual(t1["72h"], 0.1)
        self.assertAlmostEqual(t1["7d"], -0.2)
        self.assertTrue(t1["newhigh"])
        self.assertEqual([a for a in md["alert_track"]["open"] if a["kind"] == "t1"], [])

        s = A.format_summary(md)
        self.assertIn("⚠️ Tier1 (n=1)", s)
        self.assertIn("high ใหม่ 100%", s)

    def test_high_before_24h_is_ignored_and_delisted_is_archived(self):
        md = {}
        A.log_alert(md, "YUSDT", "radar", 10.0, 11.0, T)
        A.update(md, tick("YUSDT", 9.5, 11.5), T + 3600)  # 24h high may pre-date the alert -> ignored
        self.assertEqual(md["alert_track"]["open"][0]["max"], 10.0)
        self.assertEqual(A.update(md, {}, T + 7200), [])   # missing once: API hiccup, still open
        self.assertEqual(A.update(md, tick("YUSDT", 9.4), T + 8000), [])
        self.assertNotIn("miss_since", md["alert_track"]["open"][0])
        A.update(md, {}, T + 9000)
        arch = A.update(md, {}, T + 9000 + A.MISSING_GRACE_SEC)  # gone for 6h -> delisted
        self.assertTrue(arch[0]["delisted"])
        self.assertFalse(arch[0]["newhigh"])

    def test_outcome_vs_btc(self):
        md = {}
        A.log_alert(md, "ZUSDT", "bd", 10.0, 12.0, T, btc=100.0)
        tm = {**tick("ZUSDT", 9.5), **tick("BTCUSDT", 90.0)}   # coin -5%, BTC -10% -> beat BTC
        A.update(md, tm, T + 86_400)
        a = md["alert_track"]["open"][0]
        self.assertAlmostEqual(a["24h"], -0.05)
        self.assertAlmostEqual(a["x24h"], 0.0556, places=4)
        self.assertIn("24h ลง 100% (แย่กว่า BTC 0%)", A.format_summary(md))

    def test_fade_subset_line(self):
        md = {}
        A.log_alert(md, "ZUSDT", "t1", 10.0, 12.0, T, fade_kind="exhausted")
        A.update(md, tick("ZUSDT", 9.0), T + 86_400)
        self.assertIn("Fade Watch ด้วย (n=1)", A.format_summary(md))


class TestBotIntegration(unittest.TestCase):

    def test_fade_badge_in_report_and_daily_scorecard_at_utc_midnight(self):
        state = {
            "_metadata": {"state_version": 5, "last_reported_hour": "23", "alert_track": {"open": [], "results": [
                {"sym": "OLDUSDT", "kind": "bd", "ts": 1, "fw": None, "newhigh": False, "delisted": False,
                 "24h": -0.05, "72h": -0.1, "7d": -0.2}]}},
            "FADEUSDT": {"layer": "gainer_l1", "st": 1.0, "hp": 1.3, "lp": None, "hc": 0, "thc": 4,
                         "added_at": 1_700_000_000, "rev": False, "rvol": 1.0},
        }
        fade_json = json.dumps({"flags": {"FADEUSDT": {"kind": "stalled", "ts": 1_700_003_000_000,
                                                       "last_seen": 1_700_003_000_000, "peak": 2.0}}})
        tickers = [{"symbol": "FADEUSDT", "lastPrice": "1.25", "highPrice": "1.3", "quoteVolume": "30000000",
                    "bidPrice": "1.24", "priceChangePercent": "25.0"}]
        klines = [make_kline(1.24, 1.26, 1.23, 1.25, vol_base=100.0) for _ in range(30)]
        saved, sent = [], []
        with patch.object(binance_bot, "load_state", return_value=json.loads(json.dumps(state))), \
             patch.object(binance_bot, "GIST_EXTRA_FILES", {"fade_monitor.json": fade_json}), \
             patch.object(binance_bot, "get_binance_tickers", return_value=tickers), \
             patch.object(binance_bot, "get_kline_metrics", return_value=binance_bot.compute_metrics_from_klines(klines)), \
             patch.object(binance_bot, "save_state", side_effect=saved.append), \
             patch.object(binance_bot, "send_telegram_message", side_effect=sent.append), \
             patch("time.gmtime", return_value=binance_bot.time.struct_time((2026, 11, 30, 0, 5, 0, 0, 334, 0))), \
             patch("time.time", return_value=1_700_003_600):
            binance_bot.main()
        report = "\n".join(sent)
        self.assertIn("<b>FADE</b>", report)
        self.assertIn("👀<b>ST</b>", report)
        self.assertIn("ผลจริงของ Alert", report)
        self.assertIn("🩸 BD (n=1)", report)
        self.assertIn("alert_track", saved[0]["_metadata"])


    def test_tokenized_stocks_are_not_screened(self):
        state = {"_metadata": {"last_reported_hour": "11", "fapi_info": {"tradfi": ["NVDA"], "alias": {},
                                                                         "checked": "2026-11-30"}}}
        tickers = [{"symbol": s, "lastPrice": "1.0", "highPrice": "1.1", "quoteVolume": "30000000",
                    "bidPrice": "0.99", "priceChangePercent": "20.0"} for s in ("NVDABUSDT", "COINXUSDT")]
        saved = []
        with patch.object(binance_bot, "load_state", return_value=json.loads(json.dumps(state))), \
             patch.object(binance_bot, "GIST_EXTRA_FILES", None), \
             patch.object(binance_bot, "get_binance_tickers", return_value=tickers), \
             patch.object(binance_bot, "get_kline_metrics", return_value=None), \
             patch.object(binance_bot, "save_state", side_effect=saved.append), \
             patch.object(binance_bot, "send_telegram_message"), \
             patch("time.gmtime", return_value=binance_bot.time.struct_time((2026, 11, 30, 11, 5, 0, 0, 334, 0))), \
             patch("time.time", return_value=1_700_003_600):
            binance_bot.main()
        self.assertIn("COINXUSDT", saved[0])
        self.assertNotIn("NVDABUSDT", saved[0])


    def test_old_state_is_cleared_once_on_upgrade(self):
        zombie = {"layer": "gainer_l1", "st": 1.0, "hp": 2.0, "lp": None, "hc": 0, "thc": 20000,
                  "added_at": 1_680_000_000, "rev": False, "rvol": 50.0}
        tickers = [{"symbol": "ZOMBIEUSDT", "lastPrice": "1.0", "highPrice": "1.0", "quoteVolume": "3000000",
                    "bidPrice": "0.99", "priceChangePercent": "0.0"}]

        def run(state):
            saved = []
            with patch.object(binance_bot, "load_state", return_value=json.loads(json.dumps(state))), \
                 patch.object(binance_bot, "GIST_EXTRA_FILES", None), \
                 patch.object(binance_bot, "get_binance_tickers", return_value=tickers), \
                 patch.object(binance_bot, "get_kline_metrics", return_value=None), \
                 patch.object(binance_bot, "save_state", side_effect=saved.append), \
                 patch.object(binance_bot, "send_telegram_message"), \
                 patch("time.gmtime", return_value=binance_bot.time.struct_time((2026, 12, 2, 12, 5, 0, 2, 336, 0))), \
                 patch("time.time", return_value=1_700_003_600):
                binance_bot.main()
            return saved[0]

        old = run({"_metadata": {"last_reported_hour": "12", "alert_track": {"open": [], "results": []}},
                   "ZOMBIEUSDT": zombie})
        # cleared on upgrade; the only ticker is rediscovered as a brand-new gainer
        self.assertEqual(old["ZOMBIEUSDT"]["added_at"], 1_700_003_600)
        self.assertEqual(old["_metadata"]["state_version"], binance_bot.STATE_VERSION)
        self.assertIn("alert_track", old["_metadata"])            # metadata kept
        new = run({"_metadata": {"last_reported_hour": "12", "state_version": binance_bot.STATE_VERSION},
                   "ZOMBIEUSDT": zombie})
        self.assertEqual(new["ZOMBIEUSDT"]["added_at"], 1_680_000_000)  # current-version state is kept


class TestFlashScoreGate(unittest.TestCase):

    def _run(self, pts, fapi_ok=True):
        state = {"_metadata": {"state_version": 5, "last_reported_hour": "11"},
                 "XUSDT": {"layer": "gainer_l1", "st": 1.0, "hp": 1.3, "lp": None, "hc": 0, "thc": 4,
                           "added_at": 1_700_000_000, "rev": False, "rvol": 1.0}}
        tickers = [{"symbol": "XUSDT", "lastPrice": "1.1", "highPrice": "1.3", "quoteVolume": "30000000",
                    "bidPrice": "1.09", "priceChangePercent": "10.0"}]
        ev = {"symbol": "XUSDT", "tier": 2, "curr_price": 1.1, "hp": 1.3, "drop_pct": 15.4, "vol_usd": 30e6,
              "ch24": 10.0, "rvol": 2.0, "sell_ratio": 0.6, "rsi": 40.0, "score": 70, "reasons": []}

        class StubScorer:
            strong = 3

            def __init__(self, alias=None):
                pass

            def score(self, sym):
                return (pts, ["Spot≤18%"], 5)

        class StubBitget:
            strong = 3

            def score(self, sym):
                return (pts, ["funding ต่ำ"], 3)

        saved, sent = [], []
        with patch.dict(os.environ, {"ALERT_SCORE": "1", "FUTURES_API": "1"}), \
             patch.object(binance_bot.alert_score, "fetch_fapi_info", return_value=None), \
             patch.object(binance_bot.alert_score, "Scorer", StubScorer), \
             patch.object(binance_bot.alert_score, "BitgetScorer", StubBitget), \
             patch.object(binance_bot.alert_score, "fapi_reachable", return_value=fapi_ok), \
             patch.object(binance_bot, "load_state", return_value=json.loads(json.dumps(state))), \
             patch.object(binance_bot, "GIST_EXTRA_FILES", None), \
             patch.object(binance_bot, "get_binance_tickers", return_value=tickers), \
             patch.object(binance_bot, "get_kline_metrics", return_value=None), \
             patch.object(binance_bot, "process_coin_state",
                          side_effect=lambda s, c, t, m, n: (c, dict(ev))), \
             patch.object(binance_bot, "save_state", side_effect=saved.append), \
             patch.object(binance_bot, "send_telegram_message", side_effect=sent.append), \
             patch("time.sleep"), \
             patch("time.gmtime", return_value=binance_bot.time.struct_time((2026, 11, 30, 11, 5, 0, 0, 334, 0))), \
             patch("time.time", return_value=1_700_003_600):
            binance_bot.main()
        return sent, saved[0]["_metadata"]["alert_track"]["open"]

    def test_high_score_flash_is_sent_with_star(self):
        sent, logged = self._run(4)
        self.assertTrue(any("Flash Bearish" in m and "⭐<b>4/5</b>" in m for m in sent))
        self.assertEqual(logged[0]["pts"], 4)

    def test_blocked_futures_falls_back_to_bitget_score(self):
        sent, logged = self._run(3, fapi_ok=False)
        self.assertTrue(any("Flash Bearish" in m and "⭐<b>3/3</b>" in m for m in sent))
        self.assertEqual(logged[0]["pts"], 3)
        sent, _ = self._run(2, fapi_ok=False)
        self.assertFalse(any("Flash Bearish" in m for m in sent))

    def test_low_score_flash_is_held_back_but_logged(self):
        sent, logged = self._run(1)
        self.assertFalse(any("Flash Bearish" in m for m in sent))
        self.assertEqual((logged[0]["kind"], logged[0]["pts"]), ("bd", 1))


if __name__ == "__main__":
    unittest.main()
