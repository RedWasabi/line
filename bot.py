import os
import json
import time
import feedparser
import requests
import html
import re
import logging
from groq import Groq
from dotenv import load_dotenv
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

# Setup Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

# Load environment variables from .env file
load_dotenv()

# Configuration - Constants
LIMIT_PER_SOURCE = 5
MAX_TOTAL_NEWS = 20
MAX_SUMMARY_CHARS = 350
# Primary LLM: Google Gemini Flash (better Thai, generous context). Override with GEMINI_MODEL.
# See https://ai.google.dev/gemini-api/docs/models and /docs/deprecations
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
GEMINI_MAX_OUTPUT_TOKENS = int(os.environ.get("GEMINI_MAX_OUTPUT_TOKENS", "8192"))
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
# Fallback LLM: Groq. Groq retires models regularly (llama-3.3-70b-versatile was shut down 2026-08-16).
# Override with the GROQ_MODEL env var / repo variable; see https://console.groq.com/docs/deprecations
DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"
GROQ_MODEL = os.environ.get("GROQ_MODEL", "").strip() or DEFAULT_GROQ_MODEL
# gpt-oss is a reasoning model: its hidden reasoning counts against max_tokens.
# Keep prompt (~3k) + max_tokens under the 8K tokens/minute limit, and keep
# reasoning short with reasoning_effort=low (gpt-oss models only).
GROQ_MAX_TOKENS = int(os.environ.get("GROQ_MAX_TOKENS", "4000"))
GROQ_REASONING_EFFORT = os.environ.get("GROQ_REASONING_EFFORT", "low").strip()
HTTP_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; CryptoIntelBot/2.16)"}
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"
DRY_RUN_OUT_FILE = os.environ.get("DRY_RUN_OUT_FILE", "")

def fed_press_feed_url(year=None):
    """Returns the Fed press-release RSS URL for the given (default: current UTC) year."""
    if year is None:
        year = time.gmtime().tm_year
    return f"https://www.federalreserve.gov/newsevents/press/all/{year}all.xml"


RSS_FEEDS = [
    fed_press_feed_url(),
    "https://www.bls.gov/feed/bls_latest.rss",                        
    "https://www.coindesk.com/arc/outboundfeeds/rss/",                
    "https://cointelegraph.com/rss",                                  
    "https://insights.glassnode.com/rss",                            
    "https://www.sec.gov/news/pressreleases.rss",                     
    "https://search.cnbc.com/rs/search/combinedcms/view.xml?id=10000664",
    "https://www.theblock.co/rss.xml",                                
    "https://zerohedge.com/feed",                                     
    "https://www.bis.org/speeches/index.rss"                         
]

# Load environment variables
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
WHALE_ALERT_API_KEY = os.environ.get("WHALE_ALERT_API_KEY")

def get_stablecoin_flow():
    """Fetches 24h net flow of major stablecoins from DefiLlama (v2.16)."""
    url = "https://stablecoins.llama.fi/stablecoins"
    try:
        logger.info("Fetching stablecoin flow from DefiLlama...")
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            data = response.json()
            pegged_assets = data.get("peggedAssets", [])
            total_flow = 0
            details = []
            
            # Track top 5 stables for context
            for asset in pegged_assets[:5]:
                name = asset.get("name")
                circ = asset.get("circulating", {}).get("peggedUSD", 0)
                prev = asset.get("circulatingPrevDay", {}).get("peggedUSD", 0)
                flow = circ - prev
                total_flow += flow
                details.append(f"{name}: {'+' if flow >= 0 else ''}${flow/1e6:.1f}M")
            
            return {
                "total_24h_flow_usd": total_flow,
                "breakdown": ", ".join(details)
            }
    except Exception as e:
        logger.error(f"Error fetching DefiLlama: {e}")
    return None

def get_whale_movements(limit=5):
    """Fetches large whale transactions from Whale Alert API (Free Tier, v2.16)."""
    if not WHALE_ALERT_API_KEY:
        logger.warning("WHALE_ALERT_API_KEY not set. Skipping whale data.")
        return None
        
    # Free tier: last 1 hour, min $500k
    start_time = int(time.time()) - 3600
    url = "https://api.whale-alert.io/v1/transactions"
    params = {"api_key": WHALE_ALERT_API_KEY, "min_value": 500000, "start": start_time}

    try:
        logger.info("Fetching whale movements from Whale Alert...")
        response = requests.get(url, params=params, timeout=10)
        if response.status_code == 200:
            transactions = response.json().get("transactions", [])
            moves = []
            for tx in transactions[:limit]:
                amount_usd = tx.get("amount_usd", 0)
                blockchain = tx.get("blockchain", "N/A")
                symbol = tx.get("symbol", "N/A").upper()
                from_addr = tx.get("from", {}).get("owner_type", "unknown")
                to_addr = tx.get("to", {}).get("owner_type", "unknown")
                
                # Format: $1.2M BTC (exchange -> wallet)
                moves.append(f"${amount_usd/1e6:.1f}M {symbol} ({from_addr} -> {to_addr})")
            return moves
        logger.error(f"Whale Alert API Error: {response.status_code}")
    except Exception as e:
        # Log only the exception type: request exceptions embed the full URL (incl. api_key)
        logger.error(f"Error fetching Whale Alert: {type(e).__name__}")
    return None

def _clean_summary(raw_html, max_len=MAX_SUMMARY_CHARS):
    """Strips HTML tags and truncates RSS summaries to keep LLM token usage bounded."""
    text = re.sub(r'<[^>]+>', ' ', raw_html or "")
    text = html.unescape(re.sub(r'\s+', ' ', text)).strip()
    if len(text) > max_len:
        return text[:max_len].rstrip() + "..."
    return text


PRIORITY_KEYWORDS = ["crypto", "bitcoin", "btc", "ethereum", "eth", "stablecoin", "etf", "sec", "fed", "inflation", "liquidity"]
# Whole-word match (prefix allowed for "crypto*", "stablecoin*") so "eth" no longer hits "whether"
# and "sec" no longer hits "second"/"security".
_PRIORITY_RE = re.compile(
    r"\b(?:crypto\w*|stablecoins?|bitcoin|btc|ethereum|eth|etfs?|sec|fed|inflation|liquidity)\b",
    re.IGNORECASE,
)


def is_priority_title(title):
    """Returns True if the headline contains a high-signal macro/crypto keyword as a whole word."""
    return bool(_PRIORITY_RE.search(title or ""))


def get_aggregated_news(urls, limit=LIMIT_PER_SOURCE):
    """Scrapes news from multiple RSS URLs with timeout protection and priority tagging."""
    all_news = []

    for url in urls:
        try:
            logger.info(f"Fetching news from {url}...")
            resp = requests.get(url, timeout=15, headers=HTTP_HEADERS)
            if resp.status_code != 200:
                logger.warning(f"RSS HTTP {resp.status_code} for {url}")
                continue
            feed = feedparser.parse(resp.content)
            if not feed.entries:
                continue
            for entry in feed.entries[:limit]:
                title = entry.get("title", "").strip()
                summary = _clean_summary(entry.get("summary", ""))

                # Check for high-signal keywords to boost analytical depth
                is_priority = is_priority_title(title)
                priority_tag = "[🔥 HIGH PRIORITY]" if is_priority else ""

                if title and not any(n['raw_title'] == title for n in all_news):
                    all_news.append({
                        "raw_title": title,
                        "title": f"{priority_tag} {title}".strip(),
                        "summary": summary,
                        "source": url,
                        "is_priority": is_priority
                    })
        except Exception as e:
            logger.error(f"Error fetching RSS feed {url}: {e}")

    # Sort priority news to the top so LLM sees them first
    all_news.sort(key=lambda x: x['is_priority'], reverse=True)
    return all_news

def get_hn_crypto_news(limit=LIMIT_PER_SOURCE):
    """Fetches high-signal crypto/tech news from Hacker News via Algolia API (v2.13)."""
    all_news = []
    # Broad but relevant crypto/blockchain keywords
    query = "crypto OR bitcoin OR ethereum OR blockchain OR stablecoin OR web3"
    # Filter for stories with at least 5 points to ensure some level of community interest/impact
    url = f"https://hn.algolia.com/api/v1/search_by_date?query={query}&tags=story&numericFilters=points>=5&hitsPerPage={limit}"
    
    try:
        logger.info("Fetching news from Hacker News...")
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            hits = response.json().get("hits", [])
            for hit in hits:
                title = hit.get("title", "")
                link = hit.get("url") or f"https://news.ycombinator.com/item?id={hit['objectID']}"
                # Points and Comments serve as an 'Impact' proxy for tech community interest
                points = hit.get("points", 0)
                num_comments = hit.get("num_comments", 0)
                summary = f"Tech Signal: {points} points, {num_comments} comments. URL: {link}"
                
                if not any(n['title'] == title for n in all_news):
                    all_news.append({"title": title, "summary": summary, "source": "Hacker News"})
        else:
            logger.error(f"Hacker News API Error: {response.status_code}")
    except Exception as e:
        logger.error(f"Error fetching Hacker News: {e}")
    
    return all_news

def _log_retry_error(retry_state):
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    logger.warning(
        f"API busy or error ({exc}). Retrying in {retry_state.next_action.sleep}s... "
        f"(Attempt {retry_state.attempt_number})"
    )


def summarize_market_news(news_items, quant_data=None):
    """Summarizes market-moving news (Gemini first, Groq as fallback) as Telegram HTML."""
    if not (GEMINI_API_KEY or GROQ_API_KEY):
        if DRY_RUN:
            logger.warning("[DRY_RUN] No GEMINI_API_KEY/GROQ_API_KEY set. Building deterministic dry-run preview.")
            flow = (quant_data or {}).get("stable_flow")
            flow_str = (
                f"{'+' if flow['total_24h_flow_usd'] >= 0 else ''}${flow['total_24h_flow_usd']/1e6:.1f}M"
                if flow else "N/A"
            )
            lines = [
                "📊 <b>สรุปภาวะตลาด (DRY_RUN Preview)</b>",
                f"<blockquote>Stablecoin 24h Net Flow: <code>{flow_str}</code> • Retrieved <code>{len(news_items)}</code> news items.</blockquote>",
                "",
                "<b>[📌 Macro & Tech Highlights]</b>",
            ]
            for item in news_items[:5]:
                lines.append(
                    f"📰 <b>{item['title']}</b>\n"
                    f"<blockquote>{item['summary'] or 'No summary provided.'}</blockquote>\n"
                    f"<b>Impact:</b> Neutral (Dry-Run Validation)"
                )
            return "\n\n".join(lines)
        logger.error("Error: neither GEMINI_API_KEY nor GROQ_API_KEY is set.")
        return None
    
    prompt = (
        "You are an Elite Macro-Crypto Market Strategist. Analyze the following news items and produce a deep-insight report in THAI. "
        "Your goal is to connect news events to 'Liquidity & Money Flow' and interest rate expectations. "
        "### CORE MISSION: QUANTITATIVE CORRELATION\n"
        "- Use the provided ON-CHAIN QUANT DATA to validate headlines.\n"
        "- If news is Bullish but Stablecoin Flow is Negative, highlight this 'Strategic Paradox'.\n"
        "- Explain how 1st-order events (e.g., Fed Rates) lead to 2nd-order Crypto effects (e.g., Stablecoin minting, Whale behavior).\n\n"
        "### REPORT STRUCTURE (MANDATORY):\n"
        "1. 📊 <b>สรุปภาวะตลาด (Executive Summary):</b>\n"
        "   - One powerful paragraph synthesizing the overall market mood. You MUST correlate macro trends with the provided QUANT DATA.\n\n"
        "2. <b>[Category Name]</b>\n"
        "   - Use these categories: [📌 Macro & Fed], [🐋 On-Chain & Whales], [🏢 Institutional Activity], [⚖️ Regulation & Tech].\n"
        "   - Integrate Quant Data directly into the [🐋 On-Chain & Whales] section.\n"
        "   - Format each news item as:\n"
        "     📰 <b>[Headline]</b>\n"
        "     <blockquote>[Deep analytical summary in Thai focusing on Macro-to-Crypto liquidity correlation]</blockquote>\n"
        "     <b>Impact:</b> [Bullish/Bearish/Neutral] + brief 2nd-order rationale.\n"
        "   - Separate individual news items with a blank line.\n\n"
        "### FORMATTING RULES (STRICT):\n"
        "- Use <b>...</b> for bold headers and important entities.\n"
        "- Use <code>...</code> tags ONLY for price values or short tickers.\n"
        "- Use <blockquote>...</blockquote> for the analytical summary text.\n"
        "- Use ONLY Telegram-compatible HTML tags: <b>, <i>, <code>, <blockquote>.\n"
        "- NEVER use <br>, <p>, or <div> tags.\n"
        "--- ON-CHAIN QUANT DATA ---\n"
    )
    
    if quant_data:
        if quant_data.get("stable_flow"):
            flow = quant_data["stable_flow"]
            prompt += f"STABLECOIN NET FLOW (24H): {'+' if flow['total_24h_flow_usd'] >= 0 else ''}${flow['total_24h_flow_usd']/1e6:.1f}M USD\n"
            prompt += f"Breakdown: {flow['breakdown']}\n"
        
        if quant_data.get("whale_moves"):
            prompt += "WHALE TRANSACTIONS (1H): " + ", ".join(quant_data["whale_moves"]) + "\n"
    
    prompt += "\n--- NEWS DATA ---\n"
    
    for item in news_items:
        prompt += f"Source: {item['source']}\nTitle: {item['title']}\nSummary: {item['summary']}\n\n"
        
    system = (
        "You are a senior macro-financial analyst providing high-signal intelligence for Telegram. "
        "CRITICAL: Use ONLY <b>, <i>, <code>, <blockquote>. Strip all attributes. Escape all special "
        "characters like <, >, & except for these tags. NOTE: Hacker News data represents technological "
        "sentiment and institutional tech shifts."
    )
    return _summarize_with_fallback(system, prompt)


def _llm_providers():
    providers = []
    if GEMINI_API_KEY:
        providers.append((f"Gemini {GEMINI_MODEL}", _summarize_with_gemini))
    if GROQ_API_KEY:
        providers.append((f"Groq {GROQ_MODEL}", _summarize_with_groq))
    return providers


def _summarize_with_fallback(system, prompt):
    """Try each configured provider in order; raise if all fail so the run goes red."""
    last_exc = None
    for name, fn in _llm_providers():
        try:
            text = fn(system, prompt)
            if last_exc is not None:
                logger.warning(f"Primary LLM failed; summary produced by fallback {name}.")
            return text
        except Exception as exc:
            logger.error(f"LLM provider {name} failed: {exc}")
            last_exc = exc
    raise RuntimeError(f"All LLM providers failed; last error: {last_exc}")


_provider_retry = retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=4, max=30),
    retry=retry_if_exception_type(Exception),
    before_sleep=_log_retry_error,
    reraise=True,
)


@_provider_retry
def _summarize_with_gemini(system, prompt):
    resp = requests.post(
        GEMINI_URL.format(model=GEMINI_MODEL),
        headers={"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"},
        json={
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": GEMINI_MAX_OUTPUT_TOKENS},
        },
        timeout=120,
    )
    if resp.status_code != 200:
        # Never include the request (it carries the key header); the body is Google's error JSON.
        raise RuntimeError(f"Gemini HTTP {resp.status_code}: {resp.text[:300]}")
    return _checked_gemini_text(resp.json())


def _checked_gemini_text(data):
    """Fail loudly on a blocked, empty or truncated Gemini reply."""
    usage = data.get("usageMetadata") or {}
    candidates = data.get("candidates") or []
    if not candidates:
        reason = (data.get("promptFeedback") or {}).get("blockReason", "no candidates")
        raise RuntimeError(f"Gemini returned no candidates ({reason})")
    cand = candidates[0]
    finish = cand.get("finishReason")
    logger.info(
        f"Gemini usage: prompt={usage.get('promptTokenCount', '?')} "
        f"output={usage.get('candidatesTokenCount', '?')} "
        f"thinking={usage.get('thoughtsTokenCount', 0)} finish={finish}"
    )
    parts = (cand.get("content") or {}).get("parts") or []
    content = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    if finish == "MAX_TOKENS":
        raise RuntimeError(
            f"Gemini reply truncated at maxOutputTokens={GEMINI_MAX_OUTPUT_TOKENS} (finishReason=MAX_TOKENS)"
        )
    if not content:
        raise RuntimeError(f"Gemini returned an empty reply (finishReason={finish})")
    return content


@_provider_retry
def _summarize_with_groq(system, prompt):
    client = Groq(api_key=GROQ_API_KEY)
    completion = client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": prompt}
        ],
        temperature=0.4,
        max_tokens=GROQ_MAX_TOKENS,
        **_groq_extra_kwargs(GROQ_MODEL),
    )
    return _checked_completion_text(completion)


def _groq_extra_kwargs(model):
    """reasoning_effort is only accepted by gpt-oss models on Groq."""
    if "gpt-oss" in model and GROQ_REASONING_EFFORT:
        return {"extra_body": {"reasoning_effort": GROQ_REASONING_EFFORT}}
    return {}


def _checked_completion_text(completion):
    """Fail loudly on an empty or truncated reply instead of sending a broken message."""
    choice = completion.choices[0]
    content = (choice.message.content or "").strip()
    usage = getattr(completion, "usage", None)
    if usage is not None:
        logger.info(
            f"Groq usage: prompt={getattr(usage, 'prompt_tokens', '?')} "
            f"completion={getattr(usage, 'completion_tokens', '?')} finish={choice.finish_reason}"
        )
    if choice.finish_reason == "length":
        raise RuntimeError(
            f"Groq reply truncated at max_tokens={GROQ_MAX_TOKENS} (finish_reason=length)"
        )
    if not content:
        raise RuntimeError(f"Groq returned an empty reply (finish_reason={choice.finish_reason})")
    return content

def bulletproof_sanitizer(text):
    """Deeply sanitizes LLM output to ensure perfect Telegram HTML compatibility (v2.17)."""
    # 1. Normalize common line-break / block tags and strip attributes from whitelisted tags first
    text = re.sub(r'<br\s*/?>', '\n', text, flags=re.IGNORECASE)
    text = re.sub(r'</?(p|div)(?:\s+[^>]*)?>', '\n', text, flags=re.IGNORECASE)
    text = re.sub(r'<(b|i|code|blockquote)\s+[^>]*>', r'<\1>', text, flags=re.IGNORECASE)
    text = re.sub(r'<(/?)strong(?:\s+[^>]*)?>', r'<\1b>', text, flags=re.IGNORECASE)
    text = re.sub(r'<(/?)em(?:\s+[^>]*)?>', r'<\1i>', text, flags=re.IGNORECASE)

    # 2. Remove remaining unsupported HTML tags before escaping stray characters
    text = re.sub(r'</?(?!b|i|code|blockquote)[a-z][a-z0-9]*(?:\s+[^>]*)?>', '', text, flags=re.IGNORECASE)

    # 3. Protect whitelisted tags, then escape stray <, >, &
    protected_tags = ["<b>", "</b>", "<i>", "</i>", "<code>", "</code>", "<blockquote>", "</blockquote>"]
    for i, tag in enumerate(protected_tags):
        text = text.replace(tag, f"__TAG_{i}__")

    text = html.escape(text, quote=False)

    for i, tag in enumerate(protected_tags):
        text = text.replace(f"__TAG_{i}__", tag)

    # Collapse excessive newlines introduced by tag stripping
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()

def split_message(text, max_length=4000):
    """Splits long reports into chunks while preserving HTML tag balance (v2.10)."""
    if len(text) <= max_length:
        return [text]
    
    parts = []
    while text:
        if len(text) <= max_length:
            parts.append(text)
            break
            
        split_at = text.rfind('\n\n', 0, max_length)
        if split_at == -1:
            split_at = text.rfind('\n', 0, max_length)
        if split_at == -1:
            split_at = max_length
            
        part = text[:split_at]
        
        open_tags = []
        for match in re.finditer(r'<(/?)(b|i|code|blockquote)>', part):
            if match.group(1) == "": # Opening tag
                open_tags.append(match.group(2))
            else: # Closing tag
                if open_tags and open_tags[-1] == match.group(2):
                    open_tags.pop()
        
        for tag in reversed(open_tags):
            part += f"</{tag}>"
            
        parts.append(part)
        
        text = text[split_at:].lstrip()
        reopen_prefix = "".join([f"<{tag}>" for tag in open_tags])
        text = reopen_prefix + text
        
        if split_at == 0:
            parts.append(text)
            break
            
    return parts

def send_telegram_message(text):
    """Sends the summarized text to Telegram with support for pagination (v2.17)."""
    clean_text = bulletproof_sanitizer(text)
    parts = split_message(clean_text)
    total_parts = len(parts)

    if DRY_RUN:
        for i, part in enumerate(parts):
            page_indicator = f" (หน้า {i+1}/{total_parts})" if total_parts > 1 else ""
            msg = part + page_indicator
            logger.info(f"[DRY_RUN] News Telegram preview (Part {i+1}/{total_parts}):\n{msg}\n{'-' * 40}")
            if DRY_RUN_OUT_FILE:
                try:
                    existing = []
                    if os.path.exists(DRY_RUN_OUT_FILE):
                        with open(DRY_RUN_OUT_FILE, "r", encoding="utf-8") as f:
                            existing = json.load(f)
                    existing.append(msg)
                    with open(DRY_RUN_OUT_FILE, "w", encoding="utf-8") as f:
                        json.dump(existing, f, ensure_ascii=False, indent=2)
                except Exception as e:
                    logger.warning(f"Could not write DRY_RUN_OUT_FILE: {e}")
        return True

    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logger.error("Error: Telegram credentials not set.")
        return False

    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"

    success = True
    for i, part in enumerate(parts):
        page_indicator = f" (หน้า {i+1}/{total_parts})" if total_parts > 1 else ""
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": part + page_indicator,
            "parse_mode": "HTML"
        }

        try:
            response = requests.post(url, json=payload, timeout=15)
            if response.status_code == 200:
                logger.info(f"Telegram part {i+1} sent successfully.")
            else:
                logger.error(f"Telegram API Error (Part {i+1}): {response.status_code} {response.text}")
                success = False
        except Exception as e:
            logger.error(f"Error sending Telegram message part {i+1}: {e}")
            success = False
        
        if i < total_parts - 1:
            time.sleep(1) 
            
    return success

def main():
    logger.info("Starting Crypto Intelligence Bot (v2.17 - Year-Aware Fed Feed & Safe Logging)...")
    
    # 1. Fetch RSS feeds
    news_items = get_aggregated_news(RSS_FEEDS, limit=LIMIT_PER_SOURCE)
    
    # 2. Fetch Hacker News (Silicon Valley Tech Perspective)
    hn_news = get_hn_crypto_news(limit=LIMIT_PER_SOURCE)
    if hn_news:
        news_items.extend(hn_news)
        
    # 3. Fetch Quantitative Data (v2.16)
    quant_data = {
        "stable_flow": get_stablecoin_flow(),
        "whale_moves": get_whale_movements()
    }
        
    if not news_items:
        logger.warning("No news items retrieved. Exiting.")
        return
    
    if len(news_items) > MAX_TOTAL_NEWS:
        logger.info(f"Clipping news items from {len(news_items)} to {MAX_TOTAL_NEWS}")
        news_items = news_items[:MAX_TOTAL_NEWS]
        
    logger.info(f"Analyzing {len(news_items)} news items with quant data...")
    summary_text = summarize_market_news(news_items, quant_data=quant_data)
    
    if not summary_text:
        logger.error("Failed to generate report. Exiting.")
        return

    logger.info("Processing and sending report to Telegram...")
    send_telegram_message(summary_text)
    
    logger.info("Process completed successfully.")

if __name__ == "__main__":
    main()

