import os
import sys
import json
import time
import feedparser
import requests
import html
import re
import logging
import hashlib
from calendar import timegm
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
LIMIT_PER_SOURCE = 8      # entries read from each feed before filtering
MAX_PER_SOURCE = 4        # entries kept from one source after ranking
MAX_TOTAL_NEWS = 20
MAX_SUMMARY_CHARS = 350
# Only news published within this window is sent; older entries are stale for a daily brief.
NEWS_MAX_AGE_HOURS = float(os.environ.get("NEWS_MAX_AGE_HOURS", "36"))
# Cross-day dedup: headlines/links already cited in a sent report are skipped for this long.
SEEN_RETENTION_DAYS = 14
SEEN_STATE_FILE = os.environ.get("NEWS_SEEN_FILE", "").strip() or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "state", "news_seen.json"
)
# Primary LLM: Google Gemini Flash (better Thai, generous context). Override with GEMINI_MODEL.
# See https://ai.google.dev/gemini-api/docs/models and /docs/deprecations
DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
# Thinking tokens count toward this cap. On 2026-12-05 a run spent 7,574 of 8,192 on thinking
# and the reply was cut off (finishReason=MAX_TOKENS). gemini-3.8-flash allows up to 64k.
GEMINI_MAX_OUTPUT_TOKENS = int(os.environ.get("GEMINI_MAX_OUTPUT_TOKENS", "").strip() or "24576")
# low / medium / high on gemini-3.8-flash (default there: medium). A news summary needs little
# reasoning; "low" keeps thinking short and leaves the budget for the Thai report.
# Empty -> low; "default" -> send no thinkingConfig (model default).
GEMINI_THINKING_LEVEL = os.environ.get("GEMINI_THINKING_LEVEL", "").strip().lower() or "low"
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
HTTP_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; CryptoIntelBot/2.18)"}
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"
DRY_RUN_OUT_FILE = os.environ.get("DRY_RUN_OUT_FILE", "")

# kind decides which headlines a source may contribute:
#   official  - central bank / statistics agency: always eligible
#   crypto    - crypto-native newsroom: always eligible
#   general   - markets newsroom: only crypto or macro headlines
#   regulator - SEC posts mostly non-crypto actions: only crypto headlines
NEWS_SOURCES = [
    {"name": "Federal Reserve", "kind": "official", "url": "https://www.federalreserve.gov/feeds/press_all.xml"},
    {"name": "Fed speeches", "kind": "official", "url": "https://www.federalreserve.gov/feeds/speeches.xml"},
    {"name": "BLS", "kind": "official", "url": "https://www.bls.gov/feed/bls_latest.rss"},
    {"name": "CoinDesk", "kind": "crypto", "url": "https://www.coindesk.com/arc/outboundfeeds/rss/?outputType=xml"},
    {"name": "Cointelegraph", "kind": "crypto", "url": "https://cointelegraph.com/rss"},
    {"name": "The Block", "kind": "crypto", "url": "https://www.theblock.co/rss.xml"},
    {"name": "Decrypt", "kind": "crypto", "url": "https://decrypt.co/feed"},
    {"name": "SEC", "kind": "regulator", "url": "https://www.sec.gov/news/pressreleases.rss"},
    {"name": "CNBC", "kind": "general", "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664"},
    {"name": "ZeroHedge", "kind": "general", "url": "https://cms.zerohedge.com/fullrss2.xml"},
    {"name": "BIS", "kind": "general", "url": "https://www.bis.org/doclist/cbspeeches.rss"},
]
RSS_FEEDS = [s["url"] for s in NEWS_SOURCES]

# Load environment variables
GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
# Dead-man's switch: pinged after every successful run (e.g. a healthchecks.io check URL).
# The external service alerts when pings stop, which also catches runs that never start.
HEARTBEAT_URL = os.environ.get("HEARTBEAT_URL", "").strip()

# Free on-chain sources (no API key). ETH_RPC_URL may point at any Ethereum JSON-RPC node.
ETH_RPC_URL = os.environ.get("ETH_RPC_URL", "").strip() or "https://ethereum-rpc.publicnode.com"
ERC20_TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
ZERO_ADDRESS_TOPIC = "0x" + "0" * 64
STABLE_TOKEN_CONTRACTS = {  # both use 6 decimals
    "USDT": "0xdAC17F958D2ee523a2206206994597C13D831ec7",
    "USDC": "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
}
WHALE_MIN_USD = 10_000_000
ETH_WHALE_BLOCKS = 300     # ~1 hour at 12 s per block
BTC_WHALE_MIN_BTC = 500
BTC_WHALE_BLOCKS = 3       # ~30 minutes; each block is ~2-8 MB of JSON
STABLECOIN_TOP_N = 5
# A top-5 stablecoin moving more than this in a day is almost always a data glitch.
STABLECOIN_MAX_DAILY_CHANGE = 0.05


def _fmt_musd(value):
    """Formats a USD amount as +$12.3M / -$4.5M."""
    return f"{'+' if value >= 0 else '-'}${abs(value) / 1e6:,.1f}M"


def _pegged_usd(asset, key):
    value = (asset.get(key) or {}).get("peggedUSD")
    return float(value) if isinstance(value, (int, float)) else 0.0


def get_stablecoin_supply_change(top_n=STABLECOIN_TOP_N):
    """24h and 7d supply change (mint minus burn) of the largest USD stablecoins, from DefiLlama.

    This is NOT an exchange flow: it shows issuance and redemption only.
    """
    url = "https://stablecoins.llama.fi/stablecoins"
    try:
        logger.info("Fetching stablecoin supply from DefiLlama...")
        response = requests.get(url, timeout=15, headers=HTTP_HEADERS)
        if response.status_code != 200:
            logger.error(f"DefiLlama HTTP {response.status_code}")
            return None
        assets = [a for a in response.json().get("peggedAssets", []) if a.get("pegType") == "peggedUSD"]
        assets.sort(key=lambda a: _pegged_usd(a, "circulating"), reverse=True)

        total_24h = total_7d = 0.0
        details, excluded = [], []
        for asset in assets[:top_n]:
            symbol = asset.get("symbol") or asset.get("name") or "?"
            circ = _pegged_usd(asset, "circulating")
            prev_day = _pegged_usd(asset, "circulatingPrevDay")
            prev_week = _pegged_usd(asset, "circulatingPrevWeek")
            if circ <= 0 or prev_day <= 0:
                excluded.append(symbol)
                continue
            change = circ - prev_day
            if abs(change) / prev_day > STABLECOIN_MAX_DAILY_CHANGE:
                logger.warning(f"Stablecoin {symbol} changed {change / prev_day:+.1%} in 24h; treating as bad data.")
                excluded.append(symbol)
                continue
            total_24h += change
            if prev_week > 0:
                total_7d += circ - prev_week
            details.append(f"{symbol} {_fmt_musd(change)} ({change / prev_day:+.2%})")
        if not details:
            return None
        return {
            "total_24h_change_usd": total_24h,
            "total_7d_change_usd": total_7d,
            "breakdown": ", ".join(details),
            "excluded": excluded,
        }
    except Exception as e:
        logger.error(f"Error fetching DefiLlama: {type(e).__name__}: {e}")
    return None


def _eth_rpc(method, params):
    resp = requests.post(
        ETH_RPC_URL,
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        headers=HTTP_HEADERS,
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    if data.get("error"):
        raise RuntimeError(f"RPC error {data['error'].get('code')}: {data['error'].get('message')}")
    return data["result"]


def get_large_stablecoin_transfers(min_usd=WHALE_MIN_USD, blocks=ETH_WHALE_BLOCKS):
    """USDT/USDC transfers of at least min_usd on Ethereum in the last `blocks` blocks.

    Uses a public JSON-RPC node (no key). Several hops inside one transaction (DEX routing)
    are counted once, at the largest hop. Addresses are not labeled.
    """
    try:
        logger.info("Fetching large USDT/USDC transfers from Ethereum RPC...")
        tip = int(_eth_rpc("eth_blockNumber", []), 16)
        per_tx = {}
        for symbol, contract in STABLE_TOKEN_CONTRACTS.items():
            logs = _eth_rpc("eth_getLogs", [{
                "fromBlock": hex(tip - blocks + 1),
                "toBlock": hex(tip),
                "address": contract,
                "topics": [ERC20_TRANSFER_TOPIC],
            }])
            for log in logs:
                topics = log.get("topics") or []
                raw = log.get("data") or "0x"
                if len(topics) < 3 or raw == "0x":
                    continue
                usd = int(raw, 16) / 1e6
                if usd < min_usd:
                    continue
                if topics[1] == ZERO_ADDRESS_TOPIC:
                    kind = "mint"
                elif topics[2] == ZERO_ADDRESS_TOPIC:
                    kind = "burn"
                else:
                    kind = "transfer"
                key = (log.get("transactionHash"), symbol)
                if key not in per_tx or usd > per_tx[key]["usd"]:
                    per_tx[key] = {"symbol": symbol, "usd": usd, "kind": kind}
        moves = sorted(per_tx.values(), key=lambda m: m["usd"], reverse=True)
        return {
            "window_minutes": round(blocks * 12 / 60),
            "count": len(moves),
            "total_usd": sum(m["usd"] for m in moves),
            "top": moves[:5],
        }
    except Exception as e:
        # Type only: a custom ETH_RPC_URL can carry an API key inside the URL.
        logger.error(f"Error fetching Ethereum transfers: {type(e).__name__}")
    return None


def get_large_btc_transactions(min_btc=BTC_WHALE_MIN_BTC, blocks=BTC_WHALE_BLOCKS):
    """Bitcoin transactions in the latest blocks whose largest output is at least min_btc.

    Tip from mempool.space, full blocks from blockchain.info (both keyless). Unlabeled:
    exchange wallet reshuffles look the same as whale moves.
    """
    try:
        logger.info("Fetching large BTC transactions from recent blocks...")
        tip = requests.get("https://mempool.space/api/blocks/tip/hash", timeout=15, headers=HTTP_HEADERS)
        tip.raise_for_status()
        block_hash = tip.text.strip()
        found, scanned = [], 0
        for _ in range(blocks):
            resp = requests.get(f"https://blockchain.info/rawblock/{block_hash}", timeout=60, headers=HTTP_HEADERS)
            resp.raise_for_status()
            block = resp.json()
            scanned += 1
            for tx in (block.get("tx") or [])[1:]:  # skip coinbase
                outputs = [o.get("value", 0) for o in tx.get("out") or []]
                if outputs and max(outputs) / 1e8 >= min_btc:
                    found.append({"btc": round(max(outputs) / 1e8, 2), "height": block.get("height")})
            block_hash = block.get("prev_block")
            if not block_hash:
                break
        found.sort(key=lambda m: m["btc"], reverse=True)
        return {"blocks": scanned, "count": len(found), "top": found[:5]}
    except Exception as e:
        logger.error(f"Error fetching BTC blocks: {type(e).__name__}: {e}")
    return None


def get_okx_long_short_ratio(ccy="BTC"):
    """Daily long/short ACCOUNT ratio on OKX (all traders, not only whales). Keyless."""
    try:
        logger.info("Fetching OKX long/short ratio...")
        resp = requests.get(
            "https://www.okx.com/api/v5/rubik/stat/contracts/long-short-account-ratio",
            params={"ccy": ccy, "period": "1D"},
            timeout=15,
            headers=HTTP_HEADERS,
        )
        resp.raise_for_status()
        data = resp.json()
        rows = data.get("data") or []
        if data.get("code") != "0" or not rows:
            logger.error(f"OKX ratio error: code={data.get('code')} msg={data.get('msg')}")
            return None
        return {
            "ccy": ccy,
            "ratio": float(rows[0][1]),
            "prev": float(rows[1][1]) if len(rows) > 1 else None,
        }
    except Exception as e:
        logger.error(f"Error fetching OKX ratio: {type(e).__name__}: {e}")
    return None


def format_quant_data(quant):
    """Renders the market-data block of the prompt. Missing sources are left out entirely."""
    quant = quant or {}
    lines = []
    supply = quant.get("stable_supply")
    if supply:
        lines.append(
            "STABLECOIN SUPPLY CHANGE (mint minus burn, NOT exchange flows): "
            f"24h {_fmt_musd(supply['total_24h_change_usd'])}, 7d {_fmt_musd(supply['total_7d_change_usd'])}. "
            f"By coin (24h): {supply['breakdown']}"
        )
    eth = quant.get("eth_transfers")
    if eth:
        line = (
            f"LARGE USDT/USDC TRANSFERS ON ETHEREUM (>= {_fmt_musd(WHALE_MIN_USD)[1:]}, last ~{eth['window_minutes']} min, "
            f"unlabeled addresses): {eth['count']} transfers, total ${eth['total_usd'] / 1e6:,.1f}M"
        )
        if eth["top"]:
            line += ". Largest: " + ", ".join(
                f"${m['usd'] / 1e6:,.1f}M {m['symbol']}" + (f" ({m['kind']})" if m["kind"] != "transfer" else "")
                for m in eth["top"]
            )
        lines.append(line)
    btc = quant.get("btc_transfers")
    if btc:
        line = (
            f"LARGE BTC TRANSACTIONS (single output >= {BTC_WHALE_MIN_BTC} BTC, last {btc['blocks']} blocks, "
            f"unlabeled): {btc['count']}"
        )
        if btc["top"]:
            line += ". Largest: " + ", ".join(f"{m['btc']:,.0f} BTC" for m in btc["top"])
        lines.append(line)
    okx = quant.get("okx_ratio")
    if okx:
        prev = f" (previous day {okx['prev']:.2f})" if okx.get("prev") is not None else ""
        lines.append(
            f"OKX {okx['ccy']} LONG/SHORT ACCOUNT RATIO (all traders, daily): {okx['ratio']:.2f}{prev}"
        )
    return "\n".join(lines) if lines else "(no market data available today)"


def _clean_summary(raw_html, max_len=MAX_SUMMARY_CHARS):
    """Strips HTML tags and truncates RSS summaries to keep LLM token usage bounded."""
    text = re.sub(r'<[^>]+>', ' ', raw_html or "")
    text = html.unescape(re.sub(r'\s+', ' ', text)).strip()
    if len(text) > max_len:
        return text[:max_len].rstrip() + "..."
    return text


# Whole-word matching, so "eth" does not hit "whether" and "sec" does not hit "second".
_CRYPTO_RE = re.compile(
    r"\b(?:crypto\w*|bitcoin|btc|ethereum|ether|eth|stablecoins?|solana|xrp|defi|blockchain|"
    r"tokeni[sz]\w*|altcoins?|memecoins?|web3|on-?chain|binance|coinbase|tether|usdt|usdc|"
    r"strategy inc|mstr|hyperliquid|digital assets?)\b",
    re.IGNORECASE,
)
_MACRO_RE = re.compile(
    r"\b(?:cpi|inflation|pce|fomc|fed|federal reserve|powell|warsh|interest rates?|"
    r"rate (?:cut|hike|decision)s?|payrolls?|jobs report|unemployment|treasury yields?|"
    r"tariffs?|recession|gdp|liquidity|balance sheet|quantitative (?:easing|tightening))\b",
    re.IGNORECASE,
)
# Event types that moved crypto prices most in 2025-26 (see research report).
_HIGH_IMPACT_RE = re.compile(
    r"\b(?:cpi|inflation|fomc|rate (?:cut|hike|decision)s?|payrolls?|jobs report|tariffs?|"
    r"hack(?:ed|s)?|exploit(?:ed|s)?|drain(?:ed)?|stolen|bankrupt\w*|insolven\w*|liquidat\w*|"
    r"delist\w*|listings?|unlocks?|etfs?|outflows?|inflows?|lawsuit|sues|sued|charged|"
    r"enforcement|approv\w*|ban(?:s|ned)?)\b",
    re.IGNORECASE,
)


def score_news_item(title, summary, kind, age_hours):
    """Importance score for ranking; None when the item is off-topic for its source kind."""
    text = f"{title} {summary}"
    crypto = bool(_CRYPTO_RE.search(text))
    macro = bool(_MACRO_RE.search(text))
    if kind == "regulator" and not crypto:
        return None
    if kind == "general" and not (crypto or macro):
        return None
    score = 1 if kind in ("official", "crypto") else 0
    if crypto:
        score += 2
    if macro:
        score += 1
    if (crypto or macro) and _HIGH_IMPACT_RE.search(title):
        score += 3
    if age_hours is not None and age_hours <= 12:
        score += 1
    return score


_TITLE_STOPWORDS = {
    "the", "and", "for", "with", "from", "into", "after", "amid", "as", "its", "are", "was", "has",
    "have", "will", "could", "can", "may", "says", "said", "new", "first", "time", "what", "why",
    "how", "here", "this", "that", "over", "under", "since", "than", "more", "not", "but",
}


def _title_tokens(title):
    words = re.findall(r"[a-z0-9$]+", (title or "").lower().replace("’", "'").replace("'s", ""))
    return {w for w in words if len(w) > 2 and w not in _TITLE_STOPWORDS}


def _similar_titles(a_tokens, b_tokens, min_shared=3, threshold=0.5):
    """Same story if the titles share >= min_shared content words covering half the shorter title."""
    shared = len(a_tokens & b_tokens)
    if shared < min_shared:
        return False
    return shared / min(len(a_tokens), len(b_tokens)) >= threshold


def _seen_keys(title, link):
    keys = ["t:" + hashlib.sha1(" ".join(sorted(_title_tokens(title))).encode()).hexdigest()[:16]]
    if link:
        keys.append("u:" + hashlib.sha1(link.strip().encode()).hexdigest()[:16])
    return keys


def is_seen(seen, title, link):
    return any(k in (seen or {}) for k in _seen_keys(title, link))


def load_seen(path=None, now=None):
    """Loads {key: unix_time} of items cited in earlier reports, dropping expired keys."""
    path = path or SEEN_STATE_FILE
    now = time.time() if now is None else now
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except Exception as e:
        logger.warning(f"Could not read seen-news state {path}: {type(e).__name__}")
        return {}
    cutoff = now - SEEN_RETENTION_DAYS * 86400
    return {k: v for k, v in data.items() if isinstance(v, (int, float)) and v >= cutoff}


def mark_seen(seen, items, now=None):
    now = time.time() if now is None else now
    for item in items:
        for key in _seen_keys(item.get("title"), item.get("link")):
            seen[key] = now
    return seen


def save_seen(seen, path=None):
    path = path or SEEN_STATE_FILE
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(seen, f)
    os.replace(tmp, path)


def _entry_timestamp(entry):
    for key in ("published_parsed", "updated_parsed"):
        parsed = entry.get(key)
        if parsed:
            return timegm(parsed)
    return None


def _make_item(title, summary, link, source, kind, ts, now):
    age = max(0.0, (now - ts) / 3600) if ts else None
    score = score_news_item(title, summary, kind, age)
    if score is None:
        return None
    return {"title": title, "summary": summary, "link": link, "source": source,
            "kind": kind, "ts": ts, "age_hours": age, "score": score}


def collect_rss_news(sources, limit=LIMIT_PER_SOURCE, now=None, seen=None):
    """Fetches feeds and returns fresh, on-topic, not-yet-reported candidates (unranked)."""
    now = time.time() if now is None else now
    candidates = []
    for src in sources:
        name, url = src["name"], src["url"]
        try:
            logger.info(f"Fetching news from {name}...")
            resp = requests.get(url, timeout=15, headers=HTTP_HEADERS)
            if resp.status_code != 200:
                logger.warning(f"RSS HTTP {resp.status_code} for {name} ({url})")
                continue
            feed = feedparser.parse(resp.content)
            if not feed.entries:
                logger.warning(f"RSS feed {name} returned 0 entries ({url})")
                continue
            stale = repeat = 0
            for entry in feed.entries[:limit]:
                title = html.unescape(entry.get("title", "")).strip()
                if not title:
                    continue
                ts = _entry_timestamp(entry)
                if ts and (now - ts) / 3600 > NEWS_MAX_AGE_HOURS:
                    stale += 1
                    continue
                link = (entry.get("link") or "").strip()
                if is_seen(seen, title, link):
                    repeat += 1
                    continue
                item = _make_item(title, _clean_summary(entry.get("summary", "")), link,
                                  name, src["kind"], ts, now)
                if item:
                    candidates.append(item)
            if stale or repeat:
                logger.info(f"{name}: skipped {stale} stale and {repeat} already-reported entries")
        except Exception as e:
            logger.error(f"Error fetching RSS feed {name}: {type(e).__name__}: {e}")
    return candidates


def rank_news(items, max_total=MAX_TOTAL_NEWS, max_per_source=MAX_PER_SOURCE):
    """Merges the same story across sources, ranks by importance then recency, caps per source.

    A story carried by several outlets gets +1 per extra source. Returned items get an `id` (1..n).
    """
    ordered = sorted(items, key=lambda x: (x["score"], x["ts"] or 0), reverse=True)
    clusters = []
    for item in ordered:
        tokens = _title_tokens(item["title"])
        for cluster in clusters:
            if _similar_titles(tokens, cluster["_tokens"]):
                if item["source"] not in cluster["sources"]:
                    cluster["sources"].append(item["source"])
                    cluster["score"] += 1
                break
        else:
            clusters.append(dict(item, _tokens=tokens, sources=[item["source"]]))

    clusters.sort(key=lambda x: (x["score"], x["ts"] or 0), reverse=True)
    ranked, per_source = [], {}
    for cluster in clusters:
        if per_source.get(cluster["source"], 0) >= max_per_source:
            continue
        per_source[cluster["source"]] = per_source.get(cluster["source"], 0) + 1
        cluster.pop("_tokens", None)
        ranked.append(cluster)
        if len(ranked) >= max_total:
            break
    for i, item in enumerate(ranked, 1):
        item["id"] = i
    return ranked


def get_aggregated_news(sources, limit=LIMIT_PER_SOURCE, now=None, seen=None):
    """Fetch + rank RSS news (see collect_rss_news and rank_news)."""
    return rank_news(collect_rss_news(sources, limit=limit, now=now, seen=seen))


HN_QUERY_TERMS = ["bitcoin", "ethereum", "crypto", "stablecoin"]


def get_hn_crypto_news(limit=LIMIT_PER_SOURCE, now=None, seen=None, min_points=20):
    """Popular recent Hacker News stories about crypto (candidates, unranked).

    Algolia has no OR operator in `query` (the old OR query always returned 0 hits),
    so each term is searched separately.
    """
    now = time.time() if now is None else now
    since = int(now - NEWS_MAX_AGE_HOURS * 3600)
    found = {}
    for term in HN_QUERY_TERMS:
        try:
            resp = requests.get(
                "https://hn.algolia.com/api/v1/search",
                params={
                    "query": term,
                    "tags": "story",
                    "numericFilters": f"points>={min_points},created_at_i>{since}",
                    "hitsPerPage": limit,
                },
                timeout=10,
                headers=HTTP_HEADERS,
            )
            if resp.status_code != 200:
                logger.error(f"Hacker News API HTTP {resp.status_code} for '{term}'")
                continue
            for hit in resp.json().get("hits", []):
                title = (hit.get("title") or "").strip()
                if not title or hit.get("objectID") in found:
                    continue
                link = hit.get("url") or f"https://news.ycombinator.com/item?id={hit['objectID']}"
                if is_seen(seen, title, link):
                    continue
                summary = f"Hacker News discussion: {hit.get('points', 0)} points, {hit.get('num_comments', 0)} comments."
                item = _make_item(title, summary, link, "Hacker News", "general", hit.get("created_at_i"), now)
                if item:
                    found[hit["objectID"]] = item
        except Exception as e:
            logger.error(f"Error fetching Hacker News '{term}': {type(e).__name__}: {e}")
    return list(found.values())


def _log_retry_error(retry_state):
    exc = retry_state.outcome.exception() if retry_state.outcome else None
    logger.warning(
        f"API busy or error ({exc}). Retrying in {retry_state.next_action.sleep}s... "
        f"(Attempt {retry_state.attempt_number})"
    )


def format_news_items(news_items):
    """Numbered news block for the prompt. Links stay out (the bot appends them itself)."""
    blocks = []
    for item in news_items:
        when = (
            time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(item["ts"])) + f" ({item['age_hours']:.0f}h ago)"
            if item.get("ts") else "date unknown"
        )
        sources = ", ".join(item.get("sources") or [item["source"]])
        priority = " | priority HIGH" if item.get("score", 0) >= 6 else ""
        blocks.append(
            f"[{item['id']}] {sources} | {when}{priority}\n"
            f"Title: {item['title']}\n"
            f"Summary: {item['summary'] or '(no summary in feed)'}"
        )
    return "\n\n".join(blocks)


def build_prompt(news_items, quant_data=None, now=None):
    # Without today's date the model falls back on its training year (a Groq run wrote "2024").
    today = time.strftime("%Y-%m-%d", time.gmtime(time.time() if now is None else now))
    return (
        "Write today's crypto market brief in THAI from the NEWS ITEMS and MARKET DATA below.\n"
        f"Today is {today} (UTC). Take years and dates from the items, never from memory.\n\n"
        "### ACCURACY RULES (STRICT)\n"
        "- Use only facts and numbers that appear in the items or data below. Never invent prices, "
        "amounts, dates, names or quotes. If a summary is missing, report only what the title says.\n"
        "- End every news headline with its item number in square brackets, e.g. [3]. Never cite a "
        "number that is not listed below.\n"
        "- Choose the 6-10 items that matter most for crypto prices. Prefer items marked priority HIGH "
        "and items carried by several sources. Leave the rest out.\n"
        "- Items older than 24h may already be priced in; say so if you use one.\n"
        "- Stablecoin supply change is mint minus burn. It is NOT exchange inflow/outflow and does not "
        "show who is buying or selling.\n"
        "- Large on-chain transfers are unlabeled: never claim they moved to or from an exchange, or who "
        "sent them.\n"
        "- Market data describes the present; never present it as a price prediction.\n"
        "- If a data line is missing, do not write about it. Leave out any category with no items.\n\n"
        "### REPORT STRUCTURE\n"
        "1. 📊 <b>สรุปภาวะตลาด</b>: one paragraph, at most 5 sentences, on today's main drivers.\n"
        "2. Categories in this order, only if they have content: <b>[📌 Macro & Fed]</b>, "
        "<b>[⚠️ Hacks & Risks]</b>, <b>[⚖️ Regulation]</b>, <b>[🏢 Institutional & ETF]</b>, "
        "<b>[🐋 On-Chain Data]</b>, <b>[🛠 Tech & Ecosystem]</b>.\n"
        "   Format each news item as:\n"
        "     📰 <b>[Thai headline] [n]</b>\n"
        "     <blockquote>[2-3 Thai sentences: what happened and why it matters for crypto]</blockquote>\n"
        "     <b>นัยต่อตลาด:</b> [Bullish/Bearish/Neutral] - one-line reason. Use Neutral when the effect is unclear.\n"
        "   [🐋 On-Chain Data] summarizes the MARKET DATA lines in 2-4 bullet lines (no item number).\n"
        "   Separate items with a blank line.\n\n"
        "### FORMATTING\n"
        "- Use <code> only for prices, amounts and tickers. No <br>, <p>, <div>, <a> or Markdown.\n"
        "- Do not add a source list or a disclaimer; the bot appends both.\n\n"
        "--- MARKET DATA ---\n"
        f"{format_quant_data(quant_data)}\n\n"
        "--- NEWS ITEMS ---\n"
        f"{format_news_items(news_items)}\n"
    )


def summarize_market_news(news_items, quant_data=None):
    """Summarizes market-moving news (Gemini first, Groq as fallback) as Telegram HTML."""
    if not (GEMINI_API_KEY or GROQ_API_KEY):
        if DRY_RUN:
            logger.warning("[DRY_RUN] No GEMINI_API_KEY/GROQ_API_KEY set. Building deterministic dry-run preview.")
            lines = [
                "📊 <b>สรุปภาวะตลาด (DRY_RUN Preview)</b>",
                f"<blockquote>{html.escape(format_quant_data(quant_data))}</blockquote>",
                "",
                "<b>[📌 Top-ranked items]</b>",
            ]
            for item in news_items[:5]:
                lines.append(
                    f"📰 <b>{html.escape(item['title'])} [{item['id']}]</b>\n"
                    f"<blockquote>{html.escape(item['summary'] or 'No summary provided.')}</blockquote>\n"
                    f"<b>นัยต่อตลาด:</b> Neutral (Dry-Run Validation)"
                )
            return "\n\n".join(lines)
        logger.error("Error: neither GEMINI_API_KEY nor GROQ_API_KEY is set.")
        return None

    system = (
        "You are a senior macro-crypto analyst writing a daily Telegram brief in Thai. "
        "Accuracy beats drama: report only what the provided data says. "
        "Use ONLY the tags <b>, <i>, <code>, <blockquote>, with no attributes. "
        "Escape <, > and & everywhere else."
    )
    return _summarize_with_fallback(system, build_prompt(news_items, quant_data))


def _llm_providers():
    providers = []
    if GEMINI_API_KEY:
        providers.append((f"Gemini {GEMINI_MODEL}", _summarize_with_gemini))
    if GROQ_API_KEY:
        providers.append((f"Groq {GROQ_MODEL}", _summarize_with_groq))
    return providers


FALLBACK_NOTE = "ℹ️ รายงานนี้สรุปโดย AI ตัวสำรอง ({name}) เพราะตัวหลักใช้งานไม่ได้ ความแม่นยำอาจต่ำกว่าปกติ"


def _summarize_with_fallback(system, prompt):
    """Try each configured provider in order; raise if all fail so the run goes red."""
    last_exc = None
    for name, fn in _llm_providers():
        try:
            text = fn(system, prompt)
            if last_exc is not None:
                logger.warning(f"Primary LLM failed; summary produced by fallback {name}.")
                # Tell readers the backup model wrote this report; its quality is lower.
                text = f"{text}\n\n<i>{html.escape(FALLBACK_NOTE.format(name=name))}</i>"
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


# Gemini 503 ("model overloaded") spells usually pass within a minute, so the primary
# provider gets more and longer retries than the fallback.
_gemini_retry = retry(
    stop=stop_after_attempt(5),
    wait=wait_exponential(multiplier=2, min=5, max=60),
    retry=retry_if_exception_type(Exception),
    before_sleep=_log_retry_error,
    reraise=True,
)


def _gemini_generation_config():
    # temperature is deprecated for Gemini 3.x and left out.
    config = {"maxOutputTokens": GEMINI_MAX_OUTPUT_TOKENS}
    if GEMINI_THINKING_LEVEL != "default":
        config["thinkingConfig"] = {"thinkingLevel": GEMINI_THINKING_LEVEL}
    return config


@_gemini_retry
def _summarize_with_gemini(system, prompt):
    resp = requests.post(
        GEMINI_URL.format(model=GEMINI_MODEL),
        headers={"x-goog-api-key": GEMINI_API_KEY, "Content-Type": "application/json"},
        json={
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": _gemini_generation_config(),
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

DISCLAIMER = (
    "<i>⚠️ สรุปอัตโนมัติด้วย AI จากแหล่งข่าวข้างต้น เพื่อประกอบการศึกษาเท่านั้น "
    "ไม่ใช่คำแนะนำการลงทุน ตรวจสอบข่าวต้นทางก่อนตัดสินใจทุกครั้ง</i>"
)


def cited_items(summary_text, news_items):
    """Items whose [n] number appears in the LLM output, in item order."""
    cited = {int(n) for n in re.findall(r"\[(\d{1,3})\]", summary_text or "")}
    return [item for item in news_items if item.get("id") in cited]


def build_sources_footer(summary_text, news_items):
    """Source links for every cited item (built by code, so links cannot be hallucinated) + disclaimer."""
    lines = []
    for item in cited_items(summary_text, news_items):
        link = item.get("link") or ""
        title = item["title"] if len(item["title"]) <= 70 else item["title"][:67].rstrip() + "..."
        label = f"{html.escape(item['source'])}: {html.escape(title)}"
        if link.startswith(("https://", "http://")):
            lines.append(f'[{item["id"]}] <a href="{html.escape(link, quote=True)}">{label}</a>')
        else:
            lines.append(f"[{item['id']}] {label}")
    footer = ""
    if lines:
        footer = "<b>📎 แหล่งข่าว</b>\n" + "\n".join(lines) + "\n\n"
    return footer + DISCLAIMER


def html_to_plain(text):
    """Telegram HTML -> readable plain text, used when Telegram rejects the HTML (HTTP 400)."""
    text = re.sub(
        r'<a\s+href="([^"]*)"\s*>(.*?)</a>',
        lambda m: f"{m.group(2)} - {html.unescape(m.group(1))}",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(r"</?[a-z][a-z0-9]*(?:\s+[^>]*)?>", "", text, flags=re.IGNORECASE)
    return html.unescape(text)


def _post_telegram(url, text, html_mode=True):
    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "link_preview_options": {"is_disabled": True},
    }
    if html_mode:
        payload["parse_mode"] = "HTML"
    return requests.post(url, json=payload, timeout=15)


def send_telegram_message(text, footer=""):
    """Sends the summarized text (+ code-built footer) to Telegram with pagination.

    A part that Telegram rejects as bad HTML (HTTP 400) is re-sent as plain text, so one
    broken tag no longer drops the whole report. Returns True only if every part was delivered.
    """
    clean_text = bulletproof_sanitizer(text)
    if footer:
        # The footer is built by code from escaped values; it must not go through the
        # sanitizer, which strips <a> links.
        clean_text = f"{clean_text}\n\n{footer}"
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
        try:
            response = _post_telegram(url, part + page_indicator)
            if response.status_code == 400:
                logger.warning(
                    f"Telegram rejected part {i+1} as HTML ({response.text[:200]}); retrying as plain text."
                )
                response = _post_telegram(url, html_to_plain(part) + page_indicator, html_mode=False)
            if response.status_code == 200:
                logger.info(f"Telegram part {i+1} sent successfully.")
            else:
                logger.error(f"Telegram API Error (Part {i+1}): {response.status_code} {response.text}")
                success = False
        except Exception as e:
            # Type only: the request URL contains the bot token.
            logger.error(f"Error sending Telegram message part {i+1}: {type(e).__name__}")
            success = False

        if i < total_parts - 1:
            time.sleep(1)

    return success


class RunFailed(Exception):
    """A run that ended without delivering a report. The message is safe to send to Telegram."""


def _run_url():
    server, repo, run_id = (os.environ.get(k) for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"))
    return f"{server}/{repo}/actions/runs/{run_id}" if server and repo and run_id else ""


def send_failure_alert(reason):
    """Short plain-text alert to the same chat. Never raises; returns True if Telegram accepted it."""
    if DRY_RUN or not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return False
    text = f"⚠️ บอทข่าวคริปโตวันนี้ส่งรายงานไม่สำเร็จ\nสาเหตุ: {reason}"
    run_url = _run_url()
    if run_url:
        text += f"\nดู log: {run_url}"
    try:
        resp = _post_telegram(f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage", text, html_mode=False)
        ok = resp.status_code == 200
    except Exception as e:
        logger.error(f"Could not send failure alert: {type(e).__name__}")
        return False
    if ok:
        # Tell the workflow's fallback alert step that the chat already knows.
        env_file = os.environ.get("GITHUB_ENV")
        if env_file:
            try:
                with open(env_file, "a", encoding="utf-8") as f:
                    f.write("NEWS_ALERT_SENT=1\n")
            except OSError:
                pass
    return ok


def ping_heartbeat():
    """Tell the dead-man's switch this run delivered. Never raises."""
    if DRY_RUN or not HEARTBEAT_URL:
        return
    try:
        requests.get(HEARTBEAT_URL, timeout=10)
        logger.info("Heartbeat ping sent.")
    except Exception as e:
        # Type only: the check URL is a secret.
        logger.warning(f"Heartbeat ping failed: {type(e).__name__}")


def run():
    """One full run. Raises RunFailed (or any exception) when no report was delivered."""
    logger.info("Starting Crypto Intelligence Bot (v2.19 - fresh, ranked, cited news + free on-chain data)...")
    now = time.time()
    seen = load_seen(now=now)

    # 1. News: RSS + Hacker News, only fresh, on-topic and not reported before
    candidates = collect_rss_news(NEWS_SOURCES, now=now, seen=seen)
    candidates += get_hn_crypto_news(now=now, seen=seen)
    news_items = rank_news(candidates)
    logger.info(f"{len(candidates)} candidate items -> {len(news_items)} after merge/rank.")

    if not news_items:
        # With ~12 feeds, zero fresh items means the feeds broke, not a quiet news day.
        raise RunFailed(f"ไม่มีข่าวใหม่จากทุกแหล่งในช่วง {NEWS_MAX_AGE_HOURS:.0f} ชม. (feed อาจเสีย)")

    # 2. Market data (all keyless; any source may be missing)
    quant_data = {
        "stable_supply": get_stablecoin_supply_change(),
        "eth_transfers": get_large_stablecoin_transfers(),
        "btc_transfers": get_large_btc_transactions(),
        "okx_ratio": get_okx_long_short_ratio(),
    }

    logger.info(f"Analyzing {len(news_items)} news items with market data...")
    try:
        summary_text = summarize_market_news(news_items, quant_data=quant_data)
    except Exception as e:
        # Details are already logged; keep provider error text (may echo request data) out of the chat.
        raise RunFailed(f"AI สรุปข่าวไม่สำเร็จทั้ง Gemini และ Groq ({type(e).__name__})") from e

    if not summary_text:
        raise RunFailed("AI ไม่ได้สร้างรายงาน (ไม่ได้ตั้ง API key?)")

    used = cited_items(summary_text, news_items)
    logger.info(f"Report cites {len(used)} of {len(news_items)} items.")

    logger.info("Processing and sending report to Telegram...")
    sent = send_telegram_message(summary_text, footer=build_sources_footer(summary_text, news_items))
    if not sent:
        raise RunFailed("ส่งรายงานเข้า Telegram ไม่สำเร็จ (บางส่วนหรือทั้งหมด)")

    if not DRY_RUN:
        save_seen(mark_seen(seen, used, now))
        logger.info(f"Remembered {len(used)} reported items for cross-day dedup.")

    logger.info("Process completed successfully.")


def main():
    """Runs once; on any failure alerts the chat and exits non-zero so the Actions run goes red."""
    try:
        run()
    except RunFailed as e:
        logger.error(f"Run failed: {e}")
        send_failure_alert(str(e))
        sys.exit(1)
    except Exception as e:
        logger.exception("Unexpected error")
        send_failure_alert(f"ข้อผิดพลาดที่ไม่คาดคิด ({type(e).__name__})")
        sys.exit(1)
    ping_heartbeat()


if __name__ == "__main__":
    main()
