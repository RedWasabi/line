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
        self.assertIsNone(S.fetch_fapi_info(session=Sess()))


class Resp:
    def __init__(self, code, data=None):
        self.status_code, self.data = code, data

    def json(self):
        return self.data


class TestSymbolsAndFapiInfo(unittest.TestCase):

    def test_spot_candidates(self):
        self.assertEqual(S.spot_candidates("1000PEPEUSDT"), ["PEPEUSDT", "1000PEPEUSDT"])
        self.assertEqual(S.spot_candidates("1MBABYDOGEUSDT"), ["BABYDOGEUSDT", "1MBABYDOGEUSDT"])
        self.assertEqual(S.spot_candidates("1INCHUSDT"), ["1INCHUSDT"])

    def test_fetch_alias_and_tradfi(self):
        info = {"symbols": [
            {"symbol": "1000PEPEUSDT", "baseAsset": "1000PEPE", "underlyingType": "COIN",
             "contractType": "PERPETUAL", "status": "TRADING"},
            {"symbol": "1000SATSUSDT", "baseAsset": "1000SATS", "underlyingType": "COIN",
             "contractType": "PERPETUAL", "status": "TRADING"},
            {"symbol": "BTCUSDT", "baseAsset": "BTC", "underlyingType": "COIN",
             "contractType": "PERPETUAL", "status": "TRADING"},
            {"symbol": "NVDAUSDT", "baseAsset": "NVDA", "underlyingType": "EQUITY",
             "contractType": "TRADIFI_PERPETUAL", "status": "TRADING"},
            {"symbol": "BTCDOMUSDT", "baseAsset": "BTCDOM", "underlyingType": "INDEX",
             "contractType": "PERPETUAL", "status": "TRADING"},
        ]}

        class Sess:
            def get(self, *a, **kw):
                return Resp(200, info)
        got = S.fetch_fapi_info(session=Sess())
        self.assertEqual(got["tradfi"], ["NVDA"])
        self.assertEqual(got["alias"], {"PEPEUSDT": "1000PEPEUSDT", "SATSUSDT": "1000SATSUSDT"})

    def test_refresh_once_a_day_and_keep_last_good(self):
        md, calls = {}, []
        good = {"tradfi": ["NVDA"], "alias": {}}
        S.refresh_fapi_info(md, "2026-11-30", fetch=lambda: calls.append(1) or good)
        S.refresh_fapi_info(md, "2026-11-30", fetch=lambda: calls.append(1) or good)
        self.assertEqual(len(calls), 1)
        info = S.refresh_fapi_info(md, "2026-12-01", fetch=lambda: None)   # blocked today
        self.assertEqual(info["tradfi"], ["NVDA"])
        self.assertEqual(info["checked"], "2026-12-01")

    def test_blocked_futures_uses_committed_snapshot(self):
        md = {}
        info = S.refresh_fapi_info(md, "2026-12-02", fetch=lambda: None)   # GitHub Actions: HTTP 451
        for tok in ("SOXSBUSDT", "AMZNBUSDT", "AMDBUSDT", "BEBUSDT"):
            self.assertTrue(S.is_tokenized_stock(tok, set(info["tradfi"])), tok)
        for coin in ("QNTUSDT", "NEARUSDT", "TRBUSDT", "ARBUSDT", "BNBUSDT", "SHIBUSDT"):
            self.assertFalse(S.is_tokenized_stock(coin, set(info["tradfi"])), coin)
        self.assertEqual(info["alias"]["PEPEUSDT"], "1000PEPEUSDT")
        self.assertNotIn("tradfi", md["fapi_info"])   # snapshot is not written into the Gist state

    def test_tokenized_stock_rule(self):
        tradfi = {"NVDA", "MU", "SOXL", "AR"}
        self.assertTrue(S.is_tokenized_stock("NVDABUSDT", tradfi))
        self.assertTrue(S.is_tokenized_stock("MUBUSDT", tradfi))
        self.assertFalse(S.is_tokenized_stock("NVDAUSDT", tradfi))
        self.assertFalse(S.is_tokenized_stock("BNBUSDT", tradfi))
        self.assertFalse(S.is_tokenized_stock("SHIBUSDT", set()))

    def test_scorer_uses_perp_alias_for_futures_and_spot_name_for_spot(self):
        seen = []
        r = raw()

        class Sess:
            def get(self, url, params=None, timeout=None):
                seen.append((url.split("/")[2], (params or {}).get("symbol")))
                if url.endswith("/ping"):
                    return Resp(200)
                if url.endswith("/fundingRate"):
                    return Resp(200, r["fund"])
                if "binance.vision" in url:
                    return Resp(200, r["spot"])
                return Resp(200, r["hourly"] if params.get("interval") == "1h" else r["daily"])
        sc = S.Scorer(session=Sess(), alias={"PEPEUSDT": "1000PEPEUSDT"})
        self.assertEqual(sc.score("PEPEUSDT")[2], 5)
        fut = {s for host, s in seen if host == "fapi.binance.com" and s and s != "BTCUSDT"}
        spot = {s for host, s in seen if host == "data-api.binance.vision"}
        self.assertEqual((fut, spot), ({"1000PEPEUSDT"}, {"PEPEUSDT"}))


def bg_raw(spot_mult=1.0, funding=0.00001, coin_7d=0.6, newest_fund_first=True):
    """Bitget layout (checked against a live response): candles [ts, o, h, l, c, baseVol, quoteVol]
    as strings; funding [{'symbol', 'fundingRate', 'fundingTime'}] newest first; Binance spot klines."""
    t0 = 1_780_000_000_000 // D * D
    daily = [[str(t0 + i * D)] + [str(10 * (1 + coin_7d * max(0, i - 1) / 6))] * 4 + ["1000", str(10e6)]
             for i in range(9)]
    spot = [k(t0 + i * D, 1, 10e6 * spot_mult, 10) for i in range(9)]
    fund = [{"symbol": "X", "fundingRate": str(funding), "fundingTime": str(t0 - i * 8 * H)} for i in range(3)]
    return {"daily": daily, "fund": fund if newest_fund_first else fund[::-1], "spot": spot}


class TestBitgetScore(unittest.TestCase):

    def test_all_three_points_and_badge(self):
        pts, labels, n = S.compute_bitget(bg_raw(), btc7=0.05)
        self.assertEqual((pts, n), (3, 3), labels)
        self.assertEqual(S.badge((pts, labels, n)), " ⭐<b>3/3</b>")
        self.assertEqual(S.badge((2, [], 3)), " 2/3")

    def test_each_check_can_fail(self):
        # spot cut is rescaled for Bitget volume: 0.18 / 0.071 ~= 2.54x Bitget perp volume
        self.assertEqual(S.compute_bitget(bg_raw(spot_mult=2.4), 0.05)[0], 3)
        self.assertNotIn("Spot≤2.5x Bitget", S.compute_bitget(bg_raw(spot_mult=2.7), 0.05)[1])
        self.assertNotIn("funding ต่ำ", S.compute_bitget(bg_raw(funding=0.0003), 0.05)[1])
        self.assertNotIn("ชนะ BTC 7d", S.compute_bitget(bg_raw(coin_7d=0.1), 0.05)[1])
        self.assertEqual(S.compute_bitget(bg_raw(spot_mult=5, funding=0.0003, coin_7d=0.1), 0.05)[0], 0)
        r = bg_raw()
        r["spot"] = []
        self.assertEqual(S.compute_bitget(r, 0.05)[0], 2)

    def test_symbol_mapping(self):
        contracts = {"BTCUSDT", "1000BONKUSDT", "1000SATSUSDT", "1MBABYDOGEUSDT", "CHEEMSUSDT"}
        self.assertEqual(S.bitget_perp_for("BTCUSDT", contracts), "BTCUSDT")
        self.assertEqual(S.bitget_perp_for("BONKUSDT", contracts), "1000BONKUSDT")
        self.assertEqual(S.bitget_perp_for("1000SATSUSDT", contracts), "1000SATSUSDT")
        self.assertEqual(S.bitget_perp_for("1MBABYDOGEUSDT", contracts), "1MBABYDOGEUSDT")
        self.assertEqual(S.bitget_perp_for("1000CHEEMSUSDT", contracts), "CHEEMSUSDT")
        self.assertIsNone(S.bitget_perp_for("NOPEUSDT", contracts))
        # Bitget lists CHEEMS as 1MCHEEMSUSDT (seen live 2026-12-04)
        self.assertEqual(S.bitget_perp_for("1000CHEEMSUSDT", {"1MCHEEMSUSDT"}), "1MCHEEMSUSDT")
        self.assertEqual(S.bitget_perp_for("1MBABYDOGEUSDT", {"1000BABYDOGEUSDT"}), "1000BABYDOGEUSDT")

    def test_stable_and_fiat_pairs(self):
        for sym in ("FDUSDUSDT", "EURUSDT", "USDCUSDT", "PAXGUSDT", "TRYUSDT",
                    "UUSDT", "BFUSDUSDT", "RWUSDUSDT", "WBETHUSDT", "BNSOLUSDT"):
            self.assertTrue(S.is_stable_or_fiat(sym), sym)
        for sym in ("BTCUSDT", "EURCUSDT_X", "DAIXUSDT", "USUALUSDT", "UNIUSDT", "ETHUSDT", "SOLUSDT"):
            self.assertFalse(S.is_stable_or_fiat(sym), sym)

    def test_scorer_end_to_end_with_stub_session(self):
        r = bg_raw(newest_fund_first=False)
        seen = []

        class Sess:
            def get(self, url, params=None, timeout=None):
                seen.append((url.split("/")[2], (params or {}).get("symbol")))
                if url.endswith("/contracts"):
                    return Resp(200, {"code": "00000", "data": [{"symbol": "BTCUSDT", "symbolStatus": "normal"},
                                                                 {"symbol": "1000BONKUSDT", "symbolStatus": "normal"}]})
                if url.endswith("/history-fund-rate"):
                    return Resp(200, {"code": "00000", "data": r["fund"]})
                if url.endswith("/candles"):
                    d = r["daily"] if params["symbol"] != "BTCUSDT" else bg_raw(coin_7d=0.0)["daily"]
                    return Resp(200, {"code": "00000", "data": d[::-1]})   # order must not matter
                return Resp(200, r["spot"])
        sc = S.BitgetScorer(session=Sess())
        self.assertEqual(sc.score("BONKUSDT"), (3, list(S.BITGET_LABELS), 3))
        self.assertIsNone(sc.score("NOPEUSDT"))
        self.assertTrue(S.not_on_bitget(sc, "NOPEUSDT"))
        self.assertFalse(S.not_on_bitget(sc, "BONKUSDT"))
        self.assertFalse(S.not_on_bitget(None, "NOPEUSDT"))
        self.assertIn("Bitget", S.badge(None, missing=True))
        bg = {s for host, s in seen if host == "api.bitget.com" and s}
        spot = {s for host, s in seen if host == "data-api.binance.vision"}
        self.assertEqual((bg, spot), ({"1000BONKUSDT", "BTCUSDT"}, {"BONKUSDT"}))

    def test_bitget_unreachable_gives_unscored(self):
        class Sess:
            def get(self, *a, **kw):
                return Resp(403, {})
        self.assertIsNone(S.BitgetScorer(session=Sess()).score("BTCUSDT"))

    def test_fallback_choice(self):
        self.assertIsInstance(S.make_scorer(futures_on=True, reachable=lambda: True), S.Scorer)
        self.assertIsInstance(S.make_scorer(futures_on=True, reachable=lambda: False), S.BitgetScorer)
        probes = []
        sc = S.make_scorer(futures_on=False, reachable=lambda: probes.append(1) or True)
        self.assertIsInstance(sc, S.BitgetScorer)
        self.assertEqual(probes, [])          # FUTURES_API=0: no Binance futures call at all
        self.assertEqual((S.Scorer.strong, S.BitgetScorer.strong), (3, 3))


if __name__ == "__main__":
    unittest.main()
