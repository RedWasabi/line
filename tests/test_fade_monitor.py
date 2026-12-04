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

    def tickers(self, tradfi=None):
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


    def test_older_pump_found_when_latest_pump_fails(self):
        # pump 1: 10 -> 13.5 (high 15), sinks to 8; pump 2: 8 -> 10.8 (+35%) keeps 83% of its pump (fails)
        closes = [10.0] * 20 + [13.5, 11.0, 8.0, 10.8, 10.5]
        highs = [10.1] * 20 + [15.0, 13.5, 11.0, 11.0, 10.9]
        ex = F.exhausted_info(F.closed_only(series(closes, highs), T0), F.FLOORS["fapi"])
        self.assertIsNotNone(ex)                     # the older pump still qualifies
        self.assertEqual(ex["days"], 4)
        self.assertEqual(ex["pump_day"], F._day_str(T0 - 5 * D))
        self.assertAlmostEqual(ex["keep"], (10.5 - 10) / 5)

    def test_fill_gaps(self):
        d = [day(T0, 1, 2, 0.5, 1.5), day(T0 + D, 1.5, 2, 1, 1.8), day(T0 + 3 * D, 1.9, 2.5, 1.7, 2.2)]
        f = F.fill_gaps(d)
        self.assertEqual([k["t"] for k in f], [T0 + j * D for j in range(4)])
        gap = f[2]
        self.assertEqual((gap["o"], gap["h"], gap["l"], gap["c"], gap["qv"]), (1.8, 1.8, 1.8, 1.8, 0.0))
        self.assertEqual(gap["close_t"], T0 + 3 * D - 1)
        self.assertIs(f[3], d[2])
        self.assertEqual(F.fill_gaps([]), [])
        self.assertEqual(F.fill_gaps(d[:2] + [d[1]]), d[:2])      # duplicate day dropped


class TestRun(unittest.TestCase):

    def test_old_flag_without_sig_t_is_backfilled(self):
        d = [{"t": T0 - D, "o": 9.0}, {"t": T0, "o": 10.0}, {"t": T0 + D, "o": 11.0}]
        old = {"ts": T0 + 300_000, "price": 9.5}            # scanned on day T0 -> signal day T0 - D
        F.record_entry(old, d)
        self.assertEqual((old["sig_t"], old["entry"], old["entry_t"], old["backfill"]), (T0 - D, 10.0, T0, True))
        too_old = {"ts": T0 - 30 * D}                       # signal day outside the fetched candles
        F.record_entry(too_old, d)
        self.assertNotIn("entry_t", too_old)
        F.record_entry({"price": 1.0}, d)                   # no ts at all: left alone

    def test_entry_recorded_at_next_days_open_on_next_scan(self):
        c1, h1 = exhausted_closes()
        daily = {"PUMPUSDT": series(c1, h1)}
        tick = {"PUMPUSDT": {"last": 11.0, "chg": -8, "qvol": 200e6}}
        mkt, state = FakeMarket(daily, tick), F.new_state()
        F.run(T0 / 1000 + 300, lambda m: None, dry_run=True, market=mkt, state=state)
        f = state["flags"]["PUMPUSDT"]
        self.assertEqual(f["sig_t"], T0 - D)
        self.assertEqual(f["price"], 11.0)               # signal-day close, kept for display
        self.assertNotIn("entry", f)                     # the next day has not opened/closed yet

        nxt = series(c1 + [10.6], h1 + [11.4], end=T0 + D)
        nxt[-2]["o"] = 10.9                              # the day after the signal opens at 10.9
        daily["PUMPUSDT"] = nxt
        F.run(T0 / 1000 + D / 1000 + 300, lambda m: None, dry_run=True, market=mkt, state=state)
        f = state["flags"]["PUMPUSDT"]
        self.assertEqual((f["entry"], f["entry_t"]), (10.9, T0))
        self.assertEqual(f["price"], 11.0)

    def test_follow_up_benchmark_is_liquid_market_median(self):
        now = T0 + 30 * D + 300

        def coin(ret, qv=60e6):   # opens at 1.0 on T0, closes at 1 + ret on T0 + 29d
            return F.closed_only(series([1.0] * 10 + [1.0 + ret] * 30, qv=qv, end=T0 + 30 * D), now)
        daily = {"FADEUSDT": coin(-0.2), "ILLIQUSDT": coin(5.0, qv=1e6)}
        for k, r in enumerate((-0.1, 0.0, 0.1, 0.2, 0.3)):
            daily[f"M{k}USDT"] = coin(r)
        st = F.new_state()
        st["mkt"] = {"day": "x", "idx": 0.9}
        base = {"kind": "exhausted", "day": "x", "ts": T0, "price": 1.0, "peak": 2.0, "last_seen": T0,
                "newhigh": False, "mi": 1.0, "src": "fapi"}
        st["flags"]["FADEUSDT"] = dict(base, sig_t=T0 - D, entry=1.0, entry_t=T0)
        st["flags"]["OLDUSDT"] = dict(base)               # state from before entries: index method
        tick = {s: {"last": 0.8, "qvol": 60e6} for s in ("FADEUSDT", "OLDUSDT")}
        F._follow_up(st, tick, now, "fapi", daily=daily, min_liq=10e6)
        f = st["flags"]["FADEUSDT"]
        # median of {-0.2, -0.1, 0, 0.1, 0.2, 0.3} = 0.05 (the illiquid +500% coin is left out)
        self.assertAlmostEqual(f["ex30"], -0.2 - 0.05, places=4)
        self.assertAlmostEqual(f["ex14"], -0.2 - 0.05, places=4)
        self.assertEqual(f["bench"], "median")
        self.assertAlmostEqual(f["chg30"], -0.2, places=4)
        old = st["flags"]["OLDUSDT"]
        self.assertAlmostEqual(old["ex30"], 0.8 / 0.9 - 1, places=4)
        self.assertEqual(old["bench"], "index")
        self.assertAlmostEqual(F.market_median(daily, T0, T0 + 29 * D, 10e6), 0.05)
        self.assertIsNone(F.market_median({"A": daily["FADEUSDT"]}, T0, T0 + 29 * D, 10e6))  # < 5 coins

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
        # market index: median 24h change -1% on both scan days -> idx ratio 0.99
        self.assertAlmostEqual(state["flags"]["PUMPUSDT"]["ex30"], (6 / 11) / 0.99 - 1, places=3)
        self.assertIn("แย่กว่าตลาด 100%", msgs[-1])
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
            def tickers(self, tradfi=None):
                raise RuntimeError("HTTP 451")
        self.assertIsNone(F.run(T0 / 1000, lambda m: None, dry_run=True, market=Broken({}, {}),
                                state=F.new_state()))

    def test_spot_qv_keeps_prefix_when_spot_does(self):
        asked = []

        class R:
            def __init__(self, code):
                self.status_code = code

            def json(self):
                return [[1, "0", "0", "0", "0", "0", 2, "5.0"]]

        class Sess:
            def get(self, url, params=None, timeout=None):
                asked.append(params["symbol"])
                return R(200 if params["symbol"] == "1000SATSUSDT" else 400)
        m = F.Market(source="fapi", session=Sess())
        self.assertEqual(m.spot_qv("1000SATSUSDT"), {1: 5.0})     # spot keeps the 1000 prefix
        self.assertEqual(asked, ["SATSUSDT", "1000SATSUSDT"])
        self.assertEqual(m.spot_qv("NOPEUSDT"), {})                # really no spot market

    def test_source_switch_is_not_a_delisting_and_flags_have_spot_alias(self):
        st = F.new_state()
        st["flags"]["1000PEPEUSDT"] = {"kind": "exhausted", "day": "x", "ts": T0, "price": 1.0, "peak": 2.0,
                                       "last_seen": T0, "newhigh": False, "src": "fapi"}
        F._follow_up(st, {"PEPEUSDT": {"last": 0.9}}, T0 + 3 * D, "spot")
        self.assertIn("1000PEPEUSDT", st["flags"])                 # kept: names differ on spot
        F._follow_up(st, {}, T0 + 4 * D, "fapi")
        self.assertNotIn("1000PEPEUSDT", st["flags"])              # gone from futures -> archived
        self.assertTrue(st["results"][-1]["sym"] == "1000PEPEUSDT")
        st["flags"]["1000PEPEUSDT"] = {"kind": "stalled", "ts": T0, "last_seen": T0}
        self.assertEqual(F.active_flags(st, T0 / 1000)["PEPEUSDT"], "stalled")

    def test_spot_mode_drops_tokenized_stocks(self):
        class R:
            status_code = 200

            def json(self):
                return [{"symbol": s, "lastPrice": "1", "priceChangePercent": "0", "quoteVolume": "9e7",
                         "bidPrice": "0.9"} for s in ("SOXSBUSDT", "QNTUSDT")]

        class Sess:
            def get(self, *a, **kw):
                return R()
        tick = F.Market(source="spot", session=Sess()).tickers({"SOXS"})
        self.assertEqual(set(tick), {"QNTUSDT"})

        st = F.new_state()
        st["flags"]["SOXSBUSDT"] = {"kind": "stalled", "day": "x", "ts": T0, "price": 1.0, "peak": 2.0,
                                    "last_seen": T0, "newhigh": False, "src": "spot"}
        F.run(T0 / 1000 + 300, lambda m: None, dry_run=True, market=FakeMarket({}, {}), state=st,
              tradfi={"SOXS"})
        self.assertNotIn("SOXSBUSDT", st["flags"])
        self.assertEqual(st["results"], [])        # dropped, not counted as a delisted fade

    def test_spot_mode_says_stalled_list_is_unfiltered(self):
        rep = F.format_report([], [], set(), [], F.new_state(), "spot")
        self.assertIn("ยังไม่ผ่านตัวกรอง", rep)

    def test_entry_guidance_only_for_tested_stalled_list(self):
        x = {"sym": "RUNUSDT", "still_up": 1.2, "rise": 2.0, "from_peak": -0.3, "days_since_high": 9,
             "weeks_up": 5, "qvol": 6e6, "close": 0.012345, "spot_share": 1.0, "spot_src": "bitget"}
        rep = F.format_report([], [x], set(), [], F.new_state(), "bitget")
        self.assertIn("กติกาที่ผ่าน backtest", rep)
        self.assertIn("เข้า ~0.01235 · SL 0.01543 · TP 0.008641", rep)
        self.assertNotIn("↳", F.format_report([], [x], set(), [], F.new_state(), "spot"))   # unfiltered: no rule
        self.assertIn("ยังไม่มีจุดเข้า", rep)                                             # exhausted header

    def test_price_format(self):
        self.assertEqual(F._p(64250.7), "64251")
        self.assertEqual(F._p(1.23456), "1.235")
        self.assertEqual(F._p(0.00001234), "0.00001234")

    def test_bitget_mode_uses_binance_spot_ratio(self):
        daily = {"RUNUSDT": series(stalled_closes(), qv=5e6), "HEAVYUSDT": series(stalled_closes(), qv=5e6)}
        tick = {s: {"last": 10.0, "chg": 0, "qvol": 6e6} for s in daily}

        class BitgetMarket(FakeMarket):
            source = "bitget"

            def spot_qv(self, sym, days=7):
                ratio = 1.5 if sym == "RUNUSDT" else 4.0     # Binance spot / Bitget perp
                return {k["t"]: k["qv"] * ratio for k in self.daily[sym]}
        msgs = []
        st = F.run(T0 / 1000 + 300, msgs.append, dry_run=True, market=BitgetMarket(daily, tick), state=F.new_state())
        self.assertIn("RUNUSDT", st["flags"])           # 1.5x <= 2.3x -> kept
        self.assertNotIn("HEAVYUSDT", st["flags"])      # 4x -> spot-heavy, dropped
        self.assertEqual(st["source"], "bitget")
        self.assertIn("Spot(Binance) 1.5x ของ Fut", msgs[0])
        self.assertIn("Bitget Futures", msgs[0])

    def test_stalled_with_unknown_spot_share_is_dropped(self):
        daily = {"RUNUSDT": series(stalled_closes(), qv=5e6)}
        tick = {"RUNUSDT": {"last": 10.0, "chg": 0, "qvol": 6e6}}

        class FailingSpot(FakeMarket):
            source = "bitget"

            def spot_qv(self, sym, days=7):
                return None                              # spot request failed (429 / 5xx)
        st = F.run(T0 / 1000 + 300, lambda m: None, dry_run=True, market=FailingSpot(daily, tick),
                   state=F.new_state())
        self.assertNotIn("RUNUSDT", st["flags"])         # never listed unfiltered

    def test_bitget_client_tickers_and_paged_daily(self):
        today = int(F.time.time() // 86400 * 86400 * 1000)
        calls = []

        class R:
            status_code = 200

            def __init__(self, data):
                self.data = data

            def json(self):
                return {"code": "00000", "data": self.data}

        class Sess:
            def get(self, url, params=None, timeout=None):
                calls.append((url.rsplit("/", 1)[1], dict(params or {})))
                if url.endswith("/contracts"):
                    return R([{"symbol": "BTCUSDT", "isRwa": "NO", "symbolStatus": "normal"},
                              {"symbol": "NVDAUSDT", "isRwa": "YES", "symbolStatus": "normal"}])
                if url.endswith("/tickers"):
                    return R([{"symbol": s, "lastPr": "2", "change24h": "-0.05", "quoteVolume": "9e6"}
                              for s in ("BTCUSDT", "NVDAUSDT", "USDCUSDT")])
                end = int(params["endTime"])     # 90 bars max, ending the bar before endTime
                return R([[str(end - k * D), "1", "2", "0.5", "1.5", "10", "15"] for k in range(90, 0, -1)])
        m = F.Market(source="bitget", session=Sess())
        self.assertEqual(m.tickers(), {"BTCUSDT": {"last": 2.0, "chg": -5.0, "qvol": 9e6}})
        d = m.klines("BTCUSDT", "1d", limit=100)
        self.assertEqual(len(d), 100)
        self.assertEqual(d[-1]["t"], today - D)                       # last closed day only
        self.assertTrue(all(b["t"] - a["t"] == D for a, b in zip(d, d[1:])))   # no gaps from paging
        self.assertEqual(d[-1]["qv"], 15.0)
        self.assertTrue(all(p.get("productType") == "USDT-FUTURES" for _, p in calls))

    def test_bitget_preferred_then_binance(self):
        class Resp:
            def __init__(self, code):
                self.status_code = code

        class Sess:
            def get(self, url, *a, **k):
                return Resp(200 if "bitget" in url else 451)
        self.assertEqual(F.Market(session=Sess()).source, "bitget")

    def test_spot_fallback(self):
        class Resp:
            status_code = 451

        class Sess:
            def get(self, *a, **k):
                return Resp()
        self.assertEqual(F.Market(session=Sess()).source, "spot")


if __name__ == "__main__":
    unittest.main()
