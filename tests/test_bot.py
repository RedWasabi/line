import os
import re
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bot


class TestNewsBot(unittest.TestCase):

    def test_bulletproof_sanitizer_handles_attributes_unsupported_tags_and_stray_chars(self):
        raw = (
            '<b>Summary</b><br/><p class="x">BTC & ETH < 100k > 50k</p>'
            '<blockquote class="hallucinated"><strong>Important</strong> <em>Note</em></blockquote>'
            '<script>alert(1)</script>'
        )
        cleaned = bot.bulletproof_sanitizer(raw)
        # No <br>, <p>, <script>, <strong>, <em>, or tag attributes remain
        self.assertNotIn("<br", cleaned)
        self.assertNotIn("<p", cleaned)
        self.assertNotIn("<script", cleaned)
        self.assertNotIn('class="', cleaned)
        # Allowed tags preserved, stray chars escaped
        self.assertIn("<b>Summary</b>", cleaned)
        self.assertIn("<blockquote><b>Important</b> <i>Note</i></blockquote>", cleaned)
        self.assertIn("BTC &amp; ETH &lt; 100k &gt; 50k", cleaned)

    def test_split_message_balances_html_tags_and_respects_max_len(self):
        para = "📰 <b>Headline</b>\n<blockquote>" + ("Macro liquidity update & analysis. " * 25) + "</blockquote>"
        long_text = "\n\n".join([para for _ in range(10)])
        parts = bot.split_message(long_text, max_length=1500)
        self.assertGreater(len(parts), 1)
        for part in parts:
            self.assertLessEqual(len(part), 1600)
            # Check balanced tags in every chunk
            stack = []
            for m in re.finditer(r'<(/?)(b|i|code|blockquote)>', part):
                if m.group(1) == "":
                    stack.append(m.group(2))
                else:
                    self.assertTrue(stack and stack[-1] == m.group(2), f"Unbalanced tag in chunk: {part}")
                    stack.pop()
            self.assertEqual(stack, [], f"Unclosed tags in chunk: {stack}")

    NOW = 1_796_400_000  # fixed clock for date-filter tests

    def _rss(self, items):
        body = "".join(
            f"<item><title>{t}</title><link>{l}</link><pubDate>{d}</pubDate>"
            f"<description>{desc}</description></item>"
            for t, l, d, desc in items
        )
        return f'<?xml version="1.0"?><rss version="2.0"><channel>{body}</channel></rss>'.encode()

    def _pub(self, hours_ago):
        import email.utils
        return email.utils.formatdate(self.NOW - hours_ago * 3600, usegmt=True)

    def _src(self, kind="crypto", name="Feed"):
        return {"name": name, "kind": kind, "url": f"https://example.com/{name}"}

    def test_collect_rss_drops_stale_seen_and_cleans_summary(self):
        xml = self._rss([
            ("Bitcoin ETF sees record inflows", "https://n/1", self._pub(2), "&lt;div&gt;Long text&lt;/div&gt;"),
            ("Ethereum upgrade ships", "https://n/2", self._pub(48), "old"),
            ("Solana outage resolved", "https://n/3", self._pub(3), "seen before"),
        ])
        seen = bot.mark_seen({}, [{"title": "Solana outage resolved", "link": "https://n/3"}], self.NOW)
        with patch("requests.get", return_value=MagicMock(status_code=200, content=xml)):
            items = bot.collect_rss_news([self._src()], now=self.NOW, seen=seen)
        self.assertEqual([i["title"] for i in items], ["Bitcoin ETF sees record inflows"])
        self.assertNotIn("<div>", items[0]["summary"])
        self.assertEqual(items[0]["link"], "https://n/1")
        self.assertAlmostEqual(items[0]["age_hours"], 2, places=3)

    def test_regulator_and_general_sources_need_relevant_headlines(self):
        self.assertIsNone(bot.score_news_item("SEC charges adviser with fraud", "", "regulator", 1))
        self.assertIsNotNone(bot.score_news_item("SEC charges crypto lender", "", "regulator", 1))
        self.assertIsNone(bot.score_news_item("Local bakery opens", "", "general", 1))
        self.assertIsNotNone(bot.score_news_item("CPI rises 0.4% in November", "", "general", 1))
        self.assertIsNotNone(bot.score_news_item("Bank merger approved", "", "official", 1))
        # whole-word matching
        self.assertIsNone(bot.score_news_item("Whether the second method works", "", "general", 1))
        # a hack outranks routine crypto news; a routine Fed approval gets no impact boost
        hack = bot.score_news_item("Exchange hacked, $40M drained", "crypto", "crypto", 30)
        routine = bot.score_news_item("Bitcoin conference recap", "", "crypto", 30)
        self.assertGreater(hack, routine)
        self.assertLess(bot.score_news_item("Board announces approval of bank application", "", "official", 30), 3)

    def test_rank_news_merges_same_story_caps_sources_and_numbers_items(self):
        def item(title, source, score, ts):
            return {"title": title, "summary": "", "link": "", "source": source, "kind": "crypto",
                    "ts": ts, "age_hours": 1, "score": score}
        items = [
            item("Trump Media bitcoin loan nears liquidation level", "Decrypt", 7, 5),
            item("Bitcoin plunge raises liquidation risk for Trump Media loan", "CoinDesk", 7, 4),
        ] + [item(t, "The Block", 4, n) for n, t in enumerate([
            "Solana validators upgrade client", "Coinbase lists new memecoin", "Arbitrum DAO vote passes",
            "Polygon cuts staff", "Ripple wins licence in Dubai", "Aave launches v5 market"])]
        ranked = bot.rank_news(items, max_total=10, max_per_source=3)
        self.assertEqual(ranked[0]["sources"], ["Decrypt", "CoinDesk"])
        self.assertEqual(ranked[0]["score"], 8)  # +1 for a second outlet
        self.assertEqual(sum(1 for r in ranked if r["source"] == "The Block"), 3)
        self.assertEqual([r["id"] for r in ranked], list(range(1, len(ranked) + 1)))

    def test_seen_state_roundtrip_and_expiry(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "state", "seen.json")
            seen = bot.mark_seen({}, [{"title": "Old story here", "link": "https://a"}], now=self.NOW - 30 * 86400)
            bot.mark_seen(seen, [{"title": "Fresh story here", "link": "https://b"}], now=self.NOW)
            bot.save_seen(seen, path)
            loaded = bot.load_seen(path, now=self.NOW)
        self.assertTrue(bot.is_seen(loaded, "Fresh story here", ""))
        self.assertTrue(bot.is_seen(loaded, "Different title", "https://b"))
        self.assertFalse(bot.is_seen(loaded, "Old story here", "https://a"))  # expired
        self.assertEqual(bot.load_seen(os.path.join("no", "such", "file.json")), {})

    def test_feeds_use_working_urls(self):
        urls = " ".join(bot.RSS_FEEDS)
        for dead in ("insights.glassnode.com", "zerohedge.com/feed", "bis.org/speeches/index.rss", "/newsevents/press/all/"):
            self.assertNotIn(dead, urls)
        self.assertIn("https://www.federalreserve.gov/feeds/press_all.xml", bot.RSS_FEEDS)
        self.assertIn("partnerId=wrss01", urls)
        self.assertTrue(all(s["kind"] in {"official", "crypto", "general", "regulator"} for s in bot.NEWS_SOURCES))

    def test_hn_queries_each_term_without_or(self):
        resp = MagicMock(status_code=200)
        resp.json.return_value = {"hits": [{"objectID": "1", "title": "Bitcoin ETF approved", "url": "https://x",
                                            "points": 50, "num_comments": 9, "created_at_i": self.NOW - 3600}]}
        with patch("requests.get", return_value=resp) as get:
            items = bot.get_hn_crypto_news(now=self.NOW, seen={})
        queries = [c.kwargs["params"]["query"] for c in get.call_args_list]
        self.assertEqual(queries, bot.HN_QUERY_TERMS)
        self.assertFalse(any(" OR " in q for q in queries))
        self.assertIn(f"created_at_i>{int(self.NOW - bot.NEWS_MAX_AGE_HOURS * 3600)}",
                      get.call_args_list[0].kwargs["params"]["numericFilters"])
        self.assertEqual(len(items), 1)  # same objectID from every term counted once

    def test_quant_fetchers_graceful_fallback_on_error(self):
        with patch("requests.get", side_effect=RuntimeError("network down")), \
             patch("requests.post", side_effect=RuntimeError("network down")):
            self.assertIsNone(bot.get_stablecoin_supply_change())
            self.assertIsNone(bot.get_large_stablecoin_transfers())
            self.assertIsNone(bot.get_large_btc_transactions())
            self.assertIsNone(bot.get_okx_long_short_ratio())

    def test_eth_rpc_errors_do_not_log_rpc_url(self):
        with patch.object(bot, "ETH_RPC_URL", "https://rpc.example/v2/SECRET123"), \
             patch("requests.post", side_effect=RuntimeError("POST https://rpc.example/v2/SECRET123 failed")), \
             self.assertLogs(bot.logger, level="ERROR") as logs:
            self.assertIsNone(bot.get_large_stablecoin_transfers())
        self.assertNotIn("SECRET123", "\n".join(logs.output))

    def test_stablecoin_supply_change_sorts_filters_and_guards(self):
        def asset(sym, circ, prev, week=None, peg="peggedUSD"):
            a = {"symbol": sym, "pegType": peg, "circulating": {"peggedUSD": circ},
                 "circulatingPrevDay": {"peggedUSD": prev}}
            if week is not None:
                a["circulatingPrevWeek"] = {"peggedUSD": week}
            return a
        payload = {"peggedAssets": [
            asset("USDC", 40_000_000_000, 40_050_000_000, 40_100_000_000),
            asset("EURC", 900_000_000_000, 800_000_000_000, peg="peggedEUR"),   # not USD
            asset("USDT", 120_000_000_000, 119_900_000_000, 119_000_000_000),
            asset("BAD", 30_000_000_000, 20_000_000_000),                     # +50%: glitch
            asset("NEW", 10_000_000_000, 0),                                  # no prior day
        ]}
        resp = MagicMock(status_code=200)
        resp.json.return_value = payload
        with patch("requests.get", return_value=resp):
            res = bot.get_stablecoin_supply_change()
        self.assertEqual(res["total_24h_change_usd"], 50_000_000)
        self.assertEqual(res["total_7d_change_usd"], 900_000_000)
        self.assertTrue(res["breakdown"].startswith("USDT +$100.0M"))  # sorted by size
        self.assertIn("USDC -$50.0M", res["breakdown"])
        self.assertEqual(res["excluded"], ["BAD", "NEW"])

    def test_large_stablecoin_transfers_count_each_tx_once(self):
        zero = bot.ZERO_ADDRESS_TOPIC
        a = "0x" + "1" * 64
        b = "0x" + "2" * 64
        def log(tx, usd, frm=a, to=b):
            return {"transactionHash": tx, "topics": [bot.ERC20_TRANSFER_TOPIC, frm, to],
                    "data": hex(int(usd * 1e6))}
        usdt_logs = [log("0xt1", 30e6), log("0xt1", 29e6), log("0xt2", 5e6), log("0xt3", 12e6, frm=zero)]
        def rpc(method, params):
            if method == "eth_blockNumber":
                return hex(1000)
            return usdt_logs if params[0]["address"] == bot.STABLE_TOKEN_CONTRACTS["USDT"] else []
        with patch.object(bot, "_eth_rpc", side_effect=rpc):
            res = bot.get_large_stablecoin_transfers()
        self.assertEqual(res["count"], 2)
        self.assertEqual(res["total_usd"], 42e6)
        self.assertEqual(res["top"][0], {"symbol": "USDT", "usd": 30e6, "kind": "transfer"})
        self.assertEqual(res["top"][1]["kind"], "mint")

    def test_large_btc_transactions_skip_coinbase_and_walk_back(self):
        tip = MagicMock(status_code=200, text="h2\n")
        def block(height, prev, outs):
            r = MagicMock(status_code=200)
            r.json.return_value = {"height": height, "prev_block": prev, "tx": [
                {"out": [{"value": 10_000 * 10**8}]},  # coinbase, ignored
            ] + [{"out": [{"value": int(v * 1e8)}, {"value": 1}]} for v in outs]}
            return r
        responses = {"https://mempool.space/api/blocks/tip/hash": tip,
                     "https://blockchain.info/rawblock/h2": block(2, "h1", [600, 10]),
                     "https://blockchain.info/rawblock/h1": block(1, "h0", [2500])}
        with patch("requests.get", side_effect=lambda url, **kw: responses[url]):
            res = bot.get_large_btc_transactions(blocks=2)
        self.assertEqual(res["blocks"], 2)
        self.assertEqual([m["btc"] for m in res["top"]], [2500, 600])

    def test_okx_ratio_parses_latest_and_previous(self):
        resp = MagicMock(status_code=200)
        resp.json.return_value = {"code": "0", "data": [["2", "2.68"], ["1", "3.62"]]}
        with patch("requests.get", return_value=resp):
            self.assertEqual(bot.get_okx_long_short_ratio(), {"ccy": "BTC", "ratio": 2.68, "prev": 3.62})

    def test_quant_block_labels_data_honestly_and_omits_missing(self):
        text = bot.format_quant_data({
            "stable_supply": {"total_24h_change_usd": -1.2e9, "total_7d_change_usd": 3e8,
                              "breakdown": "USDT -$674.7M (-0.39%)", "excluded": []},
            "eth_transfers": None, "btc_transfers": None,
            "okx_ratio": {"ccy": "BTC", "ratio": 2.68, "prev": None},
        })
        self.assertIn("mint minus burn, NOT exchange flows", text)
        self.assertIn("24h -$1,200.0M", text)
        self.assertIn("all traders", text)
        self.assertNotIn("ETHEREUM", text)
        self.assertNotIn("BTC TRANSACTIONS", text)
        self.assertEqual(bot.format_quant_data(None), "(no market data available today)")

    def _items(self):
        return [
            {"id": 1, "title": "Fidelity files for NEAR ETF", "summary": "s1", "link": "https://a.example/1?x=1&y=2",
             "source": "The Block", "sources": ["The Block", "CoinDesk"], "ts": self.NOW - 7200, "age_hours": 2.0, "score": 8},
            {"id": 2, "title": "<script>bad</script> title", "summary": "", "link": "javascript:alert(1)",
             "source": "Feed", "ts": None, "age_hours": None, "score": 3},
            {"id": 3, "title": "Never cited", "summary": "", "link": "https://c", "source": "X", "ts": None,
             "age_hours": None, "score": 1},
        ]

    def test_prompt_numbers_items_and_forbids_invented_numbers(self):
        prompt = bot.build_prompt(self._items(), {})
        self.assertIn("[1] The Block, CoinDesk | ", prompt)
        self.assertIn("(2h ago) | priority HIGH", prompt)
        self.assertIn("[2] Feed | date unknown", prompt)
        self.assertIn("Never invent prices", prompt)
        self.assertIn("NOT exchange inflow/outflow", prompt)
        self.assertNotIn("Strategic Paradox", prompt)
        self.assertNotIn("https://a.example", prompt)  # links are added by code, not the LLM

    def test_prompt_states_todays_date(self):
        prompt = bot.build_prompt(self._items(), {}, now=1796428800)  # 2026-12-05 UTC
        self.assertIn("Today is 2026-12-05 (UTC)", prompt)

    def test_primary_success_has_no_fallback_note(self):
        gem = MagicMock(return_value="สรุป")
        with patch.object(bot, "_llm_providers", return_value=[("Gemini", gem), ("Groq", MagicMock())]):
            self.assertEqual(bot._summarize_with_fallback("sys", "prompt"), "สรุป")

    def test_sources_footer_lists_only_cited_items_and_escapes(self):
        footer = bot.build_sources_footer("ข่าว [1] และ [2] และ [99]", self._items())
        self.assertIn('[1] <a href="https://a.example/1?x=1&amp;y=2">The Block: Fidelity files for NEAR ETF</a>', footer)
        self.assertIn("[2] Feed: &lt;script&gt;", footer)
        self.assertNotIn("javascript:", footer)
        self.assertNotIn("Never cited", footer)
        self.assertTrue(footer.endswith(bot.DISCLAIMER))
        self.assertEqual(bot.build_sources_footer("no cites", self._items()), bot.DISCLAIMER)

    def test_send_keeps_footer_links_and_disables_previews(self):
        resp = MagicMock(status_code=200)
        with patch.object(bot, "DRY_RUN", False), patch.object(bot, "TELEGRAM_BOT_TOKEN", "t"), \
             patch.object(bot, "TELEGRAM_CHAT_ID", "c"), patch("requests.post", return_value=resp) as post:
            ok = bot.send_telegram_message('<b>x</b> <a href="https://evil">llm link</a>',
                                           footer='<a href="https://ok">src</a>')
        self.assertTrue(ok)
        payload = post.call_args.kwargs["json"]
        self.assertNotIn("https://evil", payload["text"])  # LLM output is sanitized
        self.assertIn('<a href="https://ok">src</a>', payload["text"])
        self.assertEqual(payload["link_preview_options"], {"is_disabled": True})

    def test_main_remembers_only_cited_items_after_successful_send(self):
        items = self._items()
        with patch.object(bot, "DRY_RUN", False), \
             patch.object(bot, "load_seen", return_value={}), \
             patch.object(bot, "collect_rss_news", return_value=[]), \
             patch.object(bot, "get_hn_crypto_news", return_value=[]), \
             patch.object(bot, "rank_news", return_value=items), \
             patch.object(bot, "get_stablecoin_supply_change", return_value=None), \
             patch.object(bot, "get_large_stablecoin_transfers", return_value=None), \
             patch.object(bot, "get_large_btc_transactions", return_value=None), \
             patch.object(bot, "get_okx_long_short_ratio", return_value=None), \
             patch.object(bot, "summarize_market_news", return_value="ข่าว [1]"), \
             patch.object(bot, "send_telegram_message", return_value=True), \
             patch.object(bot, "save_seen") as save:
            bot.main()
        saved = save.call_args[0][0]
        self.assertTrue(bot.is_seen(saved, items[0]["title"], ""))
        self.assertFalse(bot.is_seen(saved, items[2]["title"], ""))

        with patch.object(bot, "DRY_RUN", False), \
             patch.object(bot, "load_seen", return_value={}), \
             patch.object(bot, "collect_rss_news", return_value=[]), \
             patch.object(bot, "get_hn_crypto_news", return_value=[]), \
             patch.object(bot, "rank_news", return_value=items), \
             patch.object(bot, "get_stablecoin_supply_change", return_value=None), \
             patch.object(bot, "get_large_stablecoin_transfers", return_value=None), \
             patch.object(bot, "get_large_btc_transactions", return_value=None), \
             patch.object(bot, "get_okx_long_short_ratio", return_value=None), \
             patch.object(bot, "summarize_market_news", return_value="ข่าว [1]"), \
             patch.object(bot, "send_telegram_message", return_value=False), \
             patch.object(bot, "send_failure_alert") as alert, \
             patch.object(bot, "ping_heartbeat") as beat, \
             patch.object(bot, "save_seen") as save:
            with self.assertRaises(SystemExit) as cm:
                bot.main()
        self.assertEqual(cm.exception.code, 1)  # the Actions run goes red
        save.assert_not_called()  # failed send: nothing is marked as reported
        alert.assert_called_once()
        beat.assert_not_called()

    # --- reliability: alerts, exit codes, plain-text fallback, heartbeat ---

    def _main_patches(self, **overrides):
        values = dict(
            load_seen={}, collect_rss_news=[], get_hn_crypto_news=[], rank_news=self._items(),
            get_stablecoin_supply_change=None, get_large_stablecoin_transfers=None,
            get_large_btc_transactions=None, get_okx_long_short_ratio=None,
            summarize_market_news="ข่าว [1]", send_telegram_message=True,
        )
        values.update(overrides)
        stack = [patch.object(bot, "DRY_RUN", False), patch.object(bot, "save_seen")]
        for name, value in values.items():
            if isinstance(value, Exception):
                stack.append(patch.object(bot, name, side_effect=value))
            else:
                stack.append(patch.object(bot, name, return_value=value))
        return stack

    def _run_main(self, **overrides):
        from contextlib import ExitStack
        with ExitStack() as es:
            for p in self._main_patches(**overrides):
                es.enter_context(p)
            alert = es.enter_context(patch.object(bot, "send_failure_alert", return_value=True))
            beat = es.enter_context(patch.object(bot, "ping_heartbeat"))
            code = 0
            try:
                bot.main()
            except SystemExit as e:
                code = e.code
        return code, alert, beat

    def test_main_success_pings_heartbeat_and_sends_no_alert(self):
        code, alert, beat = self._run_main()
        self.assertEqual(code, 0)
        alert.assert_not_called()
        beat.assert_called_once()

    def test_main_alerts_and_exits_1_when_no_news(self):
        code, alert, beat = self._run_main(rank_news=[])
        self.assertEqual(code, 1)
        self.assertIn("ไม่มีข่าวใหม่", alert.call_args[0][0])
        beat.assert_not_called()

    def test_main_alert_on_llm_failure_hides_provider_error_text(self):
        err = RuntimeError("Gemini HTTP 400: secret-ish body https://x?key=abc")
        code, alert, beat = self._run_main(summarize_market_news=err)
        self.assertEqual(code, 1)
        reason = alert.call_args[0][0]
        self.assertIn("RuntimeError", reason)
        self.assertNotIn("key=abc", reason)
        beat.assert_not_called()

    def test_main_alerts_on_unexpected_exception(self):
        code, alert, _ = self._run_main(collect_rss_news=KeyError("boom"))
        self.assertEqual(code, 1)
        self.assertIn("KeyError", alert.call_args[0][0])

    def test_failure_alert_is_plain_text_with_run_link_and_marks_github_env(self):
        import tempfile
        resp = MagicMock(status_code=200)
        with tempfile.TemporaryDirectory() as tmp:
            env_file = os.path.join(tmp, "env")
            env = {"GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "o/r",
                   "GITHUB_RUN_ID": "42", "GITHUB_ENV": env_file}
            with patch.dict(os.environ, env), patch.object(bot, "DRY_RUN", False), \
                 patch.object(bot, "TELEGRAM_BOT_TOKEN", "t"), patch.object(bot, "TELEGRAM_CHAT_ID", "c"), \
                 patch("requests.post", return_value=resp) as post:
                self.assertTrue(bot.send_failure_alert("ส่งไม่สำเร็จ <x>"))
            payload = post.call_args.kwargs["json"]
            self.assertNotIn("parse_mode", payload)  # plain text: reason can't break HTML parsing
            self.assertIn("ส่งไม่สำเร็จ <x>", payload["text"])
            self.assertIn("https://github.com/o/r/actions/runs/42", payload["text"])
            with open(env_file, encoding="utf-8") as f:
                self.assertIn("NEWS_ALERT_SENT=1", f.read())

    def test_failure_alert_skipped_in_dry_run_and_never_raises(self):
        with patch.object(bot, "DRY_RUN", True), patch("requests.post") as post:
            self.assertFalse(bot.send_failure_alert("x"))
        post.assert_not_called()
        with patch.object(bot, "DRY_RUN", False), patch.object(bot, "TELEGRAM_BOT_TOKEN", "t"), \
             patch.object(bot, "TELEGRAM_CHAT_ID", "c"), \
             patch("requests.post", side_effect=ConnectionError("https://api.telegram.org/bott/x")), \
             self.assertLogs(bot.logger, level="ERROR") as logs:
            self.assertFalse(bot.send_failure_alert("x"))
        self.assertNotIn("api.telegram.org", "\n".join(logs.output))

    def test_send_retries_rejected_html_part_as_plain_text(self):
        bad = MagicMock(status_code=400, text='{"description":"can\'t parse entities"}')
        ok = MagicMock(status_code=200)
        with patch.object(bot, "DRY_RUN", False), patch.object(bot, "TELEGRAM_BOT_TOKEN", "t"), \
             patch.object(bot, "TELEGRAM_CHAT_ID", "c"), patch("requests.post", side_effect=[bad, ok]) as post:
            sent = bot.send_telegram_message("<b>BTC</b> & ETH",
                                             footer='[1] <a href="https://a.example/x?a=1&amp;b=2">The Block</a>')
        self.assertTrue(sent)
        first, second = (c.kwargs["json"] for c in post.call_args_list)
        self.assertEqual(first["parse_mode"], "HTML")
        self.assertNotIn("parse_mode", second)
        self.assertIn("BTC & ETH", second["text"])
        self.assertIn("The Block - https://a.example/x?a=1&b=2", second["text"])
        self.assertNotIn("<b>", second["text"])

    def test_send_reports_failure_when_plain_text_retry_also_fails(self):
        bad = MagicMock(status_code=400, text="bad")
        with patch.object(bot, "DRY_RUN", False), patch.object(bot, "TELEGRAM_BOT_TOKEN", "t"), \
             patch.object(bot, "TELEGRAM_CHAT_ID", "c"), patch("requests.post", side_effect=[bad, bad]):
            self.assertFalse(bot.send_telegram_message("<b>x</b>"))

    def test_html_to_plain(self):
        self.assertEqual(bot.html_to_plain("<b>a</b> &lt;b&gt; <blockquote>q</blockquote>"), "a <b> q")

    def test_heartbeat_pings_only_when_configured_and_not_dry_run(self):
        with patch.object(bot, "HEARTBEAT_URL", ""), patch.object(bot, "DRY_RUN", False), \
             patch("requests.get") as get:
            bot.ping_heartbeat()
        get.assert_not_called()
        with patch.object(bot, "HEARTBEAT_URL", "https://hc-ping.com/uuid"), patch.object(bot, "DRY_RUN", True), \
             patch("requests.get") as get:
            bot.ping_heartbeat()
        get.assert_not_called()
        with patch.object(bot, "HEARTBEAT_URL", "https://hc-ping.com/uuid"), patch.object(bot, "DRY_RUN", False), \
             patch("requests.get", side_effect=ConnectionError("https://hc-ping.com/uuid")) as get, \
             self.assertLogs(bot.logger, level="WARNING") as logs:
            bot.ping_heartbeat()  # must not raise
        get.assert_called_once()
        self.assertNotIn("hc-ping.com/uuid", "\n".join(logs.output))

    def test_news_workflow_uses_pinned_requirements(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, ".github", "workflows", "schedule.yml"), encoding="utf-8") as f:
            wf = f.read()
        self.assertIn("pip install -r requirements-news.txt", wf)
        self.assertIn("timeout-minutes", wf)
        self.assertIn("NEWS_ALERT_SENT", wf)
        with open(os.path.join(root, "requirements-news.txt"), encoding="utf-8") as f:
            reqs = [l.strip() for l in f if l.strip() and not l.startswith("#")]
        self.assertTrue(reqs)
        for line in reqs:
            self.assertRegex(line, r"^[A-Za-z0-9_.-]+==[0-9][0-9A-Za-z.]*$")

    def test_groq_model_defaults_to_supported_model_and_env_overrides(self):
        import importlib
        with patch.dict(os.environ, {"GROQ_MODEL": ""}):
            importlib.reload(bot)
            self.assertEqual(bot.GROQ_MODEL, "openai/gpt-oss-120b")
            self.assertNotIn("llama-3.3-70b-versatile", bot.GROQ_MODEL)
        with patch.dict(os.environ, {"GROQ_MODEL": "  some/other-model  "}):
            importlib.reload(bot)
            self.assertEqual(bot.GROQ_MODEL, "some/other-model")
        importlib.reload(bot)

    def _fake_completion(self, content, finish_reason="stop"):
        choice = MagicMock()
        choice.message.content = content
        choice.finish_reason = finish_reason
        completion = MagicMock()
        completion.choices = [choice]
        return completion

    def test_checked_completion_rejects_truncated_and_empty_replies(self):
        with self.assertRaises(RuntimeError):
            bot._checked_completion_text(self._fake_completion("<b>half", "length"))
        with self.assertRaises(RuntimeError):
            bot._checked_completion_text(self._fake_completion(None))
        with self.assertRaises(RuntimeError):
            bot._checked_completion_text(self._fake_completion("   "))
        self.assertEqual(bot._checked_completion_text(self._fake_completion(" ok ")), "ok")

    def test_reasoning_effort_only_sent_to_gpt_oss_models(self):
        self.assertEqual(
            bot._groq_extra_kwargs("openai/gpt-oss-120b"),
            {"extra_body": {"reasoning_effort": "low"}},
        )
        self.assertEqual(bot._groq_extra_kwargs("qwen/qwen3.8-27b"), {})

    def test_max_tokens_default_leaves_room_under_8k_tpm(self):
        self.assertLessEqual(bot.GROQ_MAX_TOKENS, 4500)

    def test_gemini_is_default_primary_with_groq_fallback(self):
        self.assertEqual(bot.DEFAULT_GEMINI_MODEL, "gemini-3.8-flash")
        with patch.object(bot, "GEMINI_API_KEY", "g"), patch.object(bot, "GROQ_API_KEY", "q"):
            names = [n for n, _ in bot._llm_providers()]
        self.assertTrue(names[0].startswith("Gemini"))
        self.assertTrue(names[1].startswith("Groq"))
        with patch.object(bot, "GEMINI_API_KEY", None), patch.object(bot, "GROQ_API_KEY", "q"):
            names = [n for n, _ in bot._llm_providers()]
        self.assertEqual(len(names), 1)
        self.assertTrue(names[0].startswith("Groq"))

    def test_fallback_used_when_gemini_fails_and_raises_when_all_fail(self):
        gem = MagicMock(side_effect=RuntimeError("Gemini HTTP 429"))
        groq_ok = MagicMock(return_value="สรุป")
        with patch.object(bot, "_llm_providers", return_value=[("Gemini", gem), ("Groq", groq_ok)]):
            text = bot._summarize_with_fallback("sys", "prompt")
        self.assertTrue(text.startswith("สรุป"))
        self.assertIn("<i>ℹ️ รายงานนี้สรุปโดย AI ตัวสำรอง (Groq)", text)  # readers know the backup wrote it
        groq_bad = MagicMock(side_effect=RuntimeError("Groq 413"))
        with patch.object(bot, "_llm_providers", return_value=[("Gemini", gem), ("Groq", groq_bad)]):
            with self.assertRaises(RuntimeError):
                bot._summarize_with_fallback("sys", "prompt")

    def test_checked_gemini_text_handles_ok_truncated_empty_and_blocked(self):
        ok = {"candidates": [{"finishReason": "STOP", "content": {"parts": [
            {"text": "thinking...", "thought": True}, {"text": " <b>ข่าว</b> "}]}}]}
        self.assertEqual(bot._checked_gemini_text(ok), "<b>ข่าว</b>")
        cut = {"candidates": [{"finishReason": "MAX_TOKENS", "content": {"parts": [{"text": "<b>ha"}]}}]}
        with self.assertRaises(RuntimeError):
            bot._checked_gemini_text(cut)
        empty = {"candidates": [{"finishReason": "STOP", "content": {"parts": []}}]}
        with self.assertRaises(RuntimeError):
            bot._checked_gemini_text(empty)
        with self.assertRaises(RuntimeError):
            bot._checked_gemini_text({"promptFeedback": {"blockReason": "SAFETY"}})

    def test_gemini_request_sends_key_in_header_not_url(self):
        resp = MagicMock(status_code=200)
        resp.json.return_value = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "ok"}]}}]}
        with patch.object(bot, "GEMINI_API_KEY", "secret-key"),                 patch.object(bot.requests, "post", return_value=resp) as post:
            self.assertEqual(bot._summarize_with_gemini("sys", "prompt"), "ok")
        url = post.call_args[0][0]
        self.assertNotIn("secret-key", url)
        self.assertIn(bot.GEMINI_MODEL, url)
        self.assertEqual(post.call_args[1]["headers"]["x-goog-api-key"], "secret-key")


    def test_gemini_request_limits_thinking_and_leaves_room_for_reply(self):
        resp = MagicMock(status_code=200)
        resp.json.return_value = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "ok"}]}}]}
        with patch.object(bot, "GEMINI_API_KEY", "k"), patch.object(bot.requests, "post", return_value=resp) as post:
            bot._summarize_with_gemini("sys", "prompt")
        config = post.call_args[1]["json"]["generationConfig"]
        self.assertEqual(config["thinkingConfig"], {"thinkingLevel": "low"})
        self.assertGreaterEqual(config["maxOutputTokens"], 16384)  # 8192 was eaten by thinking
        self.assertNotIn("temperature", config)  # deprecated on Gemini 3.x
        with patch.object(bot, "GEMINI_THINKING_LEVEL", "default"):
            self.assertNotIn("thinkingConfig", bot._gemini_generation_config())

    def test_gemini_env_empty_values_fall_back_to_defaults(self):
        import importlib
        # The workflow passes unset repo variables as empty strings.
        with patch.dict(os.environ, {"GEMINI_THINKING_LEVEL": "", "GEMINI_MAX_OUTPUT_TOKENS": ""}):
            importlib.reload(bot)
            self.assertEqual(bot.GEMINI_THINKING_LEVEL, "low")
            self.assertEqual(bot.GEMINI_MAX_OUTPUT_TOKENS, 24576)
        with patch.dict(os.environ, {"GEMINI_THINKING_LEVEL": " Medium ", "GEMINI_MAX_OUTPUT_TOKENS": "32000"}):
            importlib.reload(bot)
            self.assertEqual(bot.GEMINI_THINKING_LEVEL, "medium")
            self.assertEqual(bot.GEMINI_MAX_OUTPUT_TOKENS, 32000)
        importlib.reload(bot)

    def test_gemini_retries_overload_more_than_fallback(self):
        overloaded = MagicMock(status_code=503, text="overloaded")
        ok = MagicMock(status_code=200)
        ok.json.return_value = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "ok"}]}}]}
        with patch.object(bot, "GEMINI_API_KEY", "k"), \
             patch.object(bot._summarize_with_gemini.retry, "sleep", lambda s: None), \
             patch.object(bot.requests, "post", side_effect=[overloaded] * 4 + [ok]) as post:
            self.assertEqual(bot._summarize_with_gemini("sys", "prompt"), "ok")
        self.assertEqual(post.call_count, 5)


if __name__ == "__main__":
    unittest.main()
