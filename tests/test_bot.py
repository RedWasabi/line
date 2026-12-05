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

    def test_get_aggregated_news_priority_dedup_and_summary_clean(self):
        rss_xml = b"""<?xml version="1.0" encoding="UTF-8" ?>
        <rss version="2.0"><channel>
            <item><title>Local Bakery Opens</title><description>&lt;p&gt;Bread news&lt;/p&gt;</description></item>
            <item><title>Fed Liquidity Boosts Bitcoin ETF</title><description>&lt;div&gt;Long text &lt;/div&gt;</description></item>
            <item><title>Fed Liquidity Boosts Bitcoin ETF</title><description>Duplicate</description></item>
        </channel></rss>"""
        mock_resp = MagicMock(status_code=200, content=rss_xml)
        with patch("requests.get", return_value=mock_resp):
            items = bot.get_aggregated_news(["https://example.com/rss"], limit=5)

        self.assertEqual(len(items), 2)  # Deduplicated
        self.assertTrue(items[0]["is_priority"])  # Priority sorted first
        self.assertIn("HIGH PRIORITY", items[0]["title"])
        self.assertNotIn("<div>", items[0]["summary"])

    def test_quant_fetchers_graceful_fallback_on_error(self):
        with patch("requests.get", side_effect=RuntimeError("network down")):
            self.assertIsNone(bot.get_stablecoin_flow())
            with patch.object(bot, "WHALE_ALERT_API_KEY", "dummy"):
                self.assertIsNone(bot.get_whale_movements())

    def test_fed_feed_url_follows_year(self):
        self.assertTrue(bot.fed_press_feed_url(2027).endswith("/2027all.xml"))
        self.assertIn(f"/{bot.time.gmtime().tm_year}all.xml", bot.RSS_FEEDS[0])

    def test_priority_keywords_match_whole_words_only(self):
        self.assertTrue(bot.is_priority_title("SEC delays ETH ETF decision"))
        self.assertTrue(bot.is_priority_title("Cryptocurrency market rallies"))
        self.assertTrue(bot.is_priority_title("Fed holds rates"))
        self.assertFalse(bot.is_priority_title("Whether the second method works"))
        self.assertFalse(bot.is_priority_title("Federal security update"))

    def test_whale_alert_error_log_does_not_leak_api_key(self):
        with patch("requests.get", side_effect=RuntimeError("GET https://x?api_key=SECRET123 failed")), \
             patch.object(bot, "WHALE_ALERT_API_KEY", "SECRET123"), \
             self.assertLogs(bot.logger, level="ERROR") as logs:
            self.assertIsNone(bot.get_whale_movements())
        self.assertNotIn("SECRET123", "\n".join(logs.output))

    def test_get_stablecoin_flow_calculation(self):
        payload = {
            "peggedAssets": [
                {"name": "Tether", "circulating": {"peggedUSD": 120_000_000_000}, "circulatingPrevDay": {"peggedUSD": 119_900_000_000}},
                {"name": "USD Coin", "circulating": {"peggedUSD": 40_000_000_000}, "circulatingPrevDay": {"peggedUSD": 40_050_000_000}},
            ]
        }
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = payload
        with patch("requests.get", return_value=mock_resp):
            res = bot.get_stablecoin_flow()
        self.assertIsNotNone(res)
        self.assertEqual(res["total_24h_flow_usd"], 50_000_000)
        self.assertIn("Tether: +$100.0M", res["breakdown"])
        self.assertIn("USD Coin: $-50.0M", res["breakdown"])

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
            self.assertEqual(bot._summarize_with_fallback("sys", "prompt"), "สรุป")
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


if __name__ == "__main__":
    unittest.main()
