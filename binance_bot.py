import os
import json
import time
import statistics
import requests
import logging
from dotenv import load_dotenv

import alert_score
import alert_tracker
import fade_monitor

# Setup Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)

# Load environment variables
load_dotenv()

# Configuration - Constants
GIST_ID = os.environ.get("GIST_ID")
GH_PAT = os.environ.get("GH_PAT")
BINANCE_TELEGRAM_BOT_TOKEN = os.environ.get("BINANCE_TELEGRAM_BOT_TOKEN")
BINANCE_TELEGRAM_CHAT_ID = os.environ.get("BINANCE_TELEGRAM_CHAT_ID")

# Strategy Thresholds
L2_RECOVERY_BOUNCE_PCT = 20.0   # 20% bounce from low moves L2 / Breakdown -> L1
MIN_VOLUME_USD = 1_000_000      # $1M USD minimum daily volume
RETAIL_MAX_VOLUME_USD = 5_000_000
HEALTHY_MAX_VOLUME_USD = 20_000_000
DELIST_TICKS_LIMIT = 288        # Legacy tick fallback reference
L1_STAGNANT_TICKS_LIMIT = 288   # Legacy tick fallback reference
MAX_WATCHLIST_TICKS = 960       # Legacy tick fallback reference
EXPIRY_SECONDS = 72 * 3600      # 72 hours wall-clock expiry (cron-frequency invariant)
MAX_WATCHLIST_SECONDS = 10 * 86400  # 10 days global limit for non-L1 layers
REPORT_INTERVAL_SEC = 3300      # ~55 mins (ensures 1 report per hour even with jitter)
FLASH_ALERT_COOLDOWN_SEC = 5400 # 90 mins per-coin cooldown for 15m Flash Bearish Alerts
RVOL_MIN_BASELINE_QUOTE = 5_000 # RVol baseline floor per 15m candle (~half of a $1M/day pair)
RVOL_CAP = 99.0                 # anything beyond this is shown as 99x
STATE_VERSION = 5               # bump to clear the stored coin list once on the next run
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"
DRY_RUN_OUT_FILE = os.environ.get("DRY_RUN_OUT_FILE", "")

# API Endpoints
BINANCE_BASE_URL = "https://data-api.binance.vision/api/v3"
GIST_API_URL = f"https://api.github.com/gists/{GIST_ID}"

# Other Gist files read in the same request as watchlist.json (e.g. fade_monitor.json).
# None means the Gist could not be read this run.
GIST_EXTRA_FILES = None
FADE_BADGES = {"exhausted": "👀<b>EX</b>", "stalled": "👀<b>ST</b>"}


def _clamp(value, low, high):
    """Clamps a numeric value within [low, high]."""
    return max(low, min(high, value))


def get_dynamic_drop_threshold(vol_usd):
    """
    Returns a baseline drop threshold based on 24h USD volume.
    High liquidity (Institutional) = Lower threshold (6%)
    Medium liquidity (Healthy) = Standard threshold (10%)
    Low liquidity (Retail) = Higher threshold (15%) to filter noise
    """
    if vol_usd >= HEALTHY_MAX_VOLUME_USD:
        return 6.0
    elif vol_usd >= RETAIL_MAX_VOLUME_USD:
        return 10.0
    return 15.0


def get_atr_thresholds(vol_usd, atr_pct=None):
    """
    Computes ATR-scaled (l1_to_l2_threshold, breakdown_threshold) bounded by liquidity zone.
    Falls back to baseline static thresholds if ATR is unavailable.
    """
    if vol_usd >= HEALTHY_MAX_VOLUME_USD:
        if atr_pct is None or atr_pct <= 0:
            return 6.0, 9.0
        return _clamp(atr_pct * 3.0, 4.0, 12.0), _clamp(atr_pct * 4.0, 6.0, 16.0)
    elif vol_usd >= RETAIL_MAX_VOLUME_USD:
        if atr_pct is None or atr_pct <= 0:
            return 10.0, 14.0
        return _clamp(atr_pct * 3.0, 6.0, 18.0), _clamp(atr_pct * 4.0, 9.0, 22.0)
    else:
        if atr_pct is None or atr_pct <= 0:
            return 15.0, 20.0
        return _clamp(atr_pct * 3.5, 10.0, 25.0), _clamp(atr_pct * 4.5, 14.0, 30.0)

def load_state():
    """Loads the watchlist state from a GitHub Gist."""
    if not GIST_ID or not GH_PAT:
        logger.warning("GIST_ID or GH_PAT not set. Starting with empty state.")
        return {}
    
    global GIST_EXTRA_FILES
    GIST_EXTRA_FILES = None
    headers = {"Authorization": f"token {GH_PAT}"}
    try:
        response = requests.get(GIST_API_URL, headers=headers, timeout=15)
        if response.status_code == 200:
            gist_data = response.json()
            # truncated (>1MB) files are marked False so callers fetch them themselves
            GIST_EXTRA_FILES = {
                name: (False if f.get("truncated") else f.get("content"))
                for name, f in gist_data.get('files', {}).items() if name != 'watchlist.json'
            }
            content = gist_data['files']['watchlist.json']['content']
            data = json.loads(content)
            # Basic schema check: ensure coin items have 'layer' key. Ignore metadata.
            coin_values = [v for k, v in data.items() if k != '_metadata' and isinstance(v, dict)]
            if data and coin_values and not all('layer' in v for v in coin_values):
                logger.info("Old schema detected. Resetting state for 4-layer logic.")
                return {}
            return data
        else:
            logger.error(f"Failed to load Gist: {response.status_code} {response.text}")
            return {}
    except Exception as e:
        logger.error(f"Error loading Gist: {e}")
        return {}

def save_state(state):
    """Saves the watchlist state to the GitHub Gist."""
    if DRY_RUN:
        logger.info(f"[DRY_RUN] Skipping Gist save ({len(state)} keys).")
        return
    if not GIST_ID or not GH_PAT:
        return
    
    headers = {
        "Authorization": f"token {GH_PAT}",
        "Accept": "application/vnd.github.v3+json"
    }
    data = {
        "files": {
            "watchlist.json": {
                "content": json.dumps(state, indent=2)
            }
        }
    }
    try:
        response = requests.patch(GIST_API_URL, headers=headers, json=data, timeout=15)
        if response.status_code == 200:
            logger.info("State saved to Gist successfully.")
        else:
            logger.error(f"Failed to save Gist: {response.status_code} {response.text}")
    except Exception as e:
        logger.error(f"Error saving Gist: {e}")

def get_binance_tickers():
    """Fetches all 24h tickers from Binance."""
    url = f"{BINANCE_BASE_URL}/ticker/24hr"
    try:
        response = requests.get(url, timeout=15)
        if response.status_code == 200:
            return response.json()
        else:
            logger.error(f"Failed to fetch Binance data: {response.status_code}")
            return []
    except Exception as e:
        logger.error(f"Error fetching Binance data: {e}")
        return []


def parse_klines(raw_klines):
    """Parses raw Binance kline arrays into normalized float dictionaries."""
    parsed = []
    for k in raw_klines:
        parsed.append({
            "open_time": int(k[0]),
            "open": float(k[1]),
            "high": float(k[2]),
            "low": float(k[3]),
            "close": float(k[4]),
            "vol_base": float(k[5]),
            "vol_quote": float(k[7]) if len(k) > 7 else 0.0,
            "taker_buy_quote": float(k[10]) if len(k) > 10 else 0.0,
        })
    return parsed


def resample_15m_to_1h(candles):
    """
    Aggregates 15m candles into complete closed 1h bars without extra API calls.
    Uses UTC hour bucketing when timestamps vary, or 4-candle chunking on synthetic tests.
    """
    if len(candles) < 8:
        return []
    hour_buckets = {}
    for c in candles:
        hr_key = c["open_time"] // 3_600_000
        hour_buckets.setdefault(hr_key, []).append(c)

    bars_1h = []
    if len(hour_buckets) > 1:
        # Exclude the latest bucket if incomplete (< 4 candles) or if it contains the open candle
        last_open_hr = candles[-1]["open_time"] // 3_600_000
        for hr_key in sorted(hour_buckets.keys()):
            if hr_key == last_open_hr:
                continue
            grp = hour_buckets[hr_key]
            if len(grp) == 4:
                bars_1h.append({
                    "open": grp[0]["open"],
                    "high": max(x["high"] for x in grp),
                    "low": min(x["low"] for x in grp),
                    "close": grp[-1]["close"],
                    "vol_base": sum(x["vol_base"] for x in grp),
                })
    else:
        closed = candles[:-1]
        start = len(closed) % 4
        for idx in range(start, len(closed), 4):
            grp = closed[idx:idx + 4]
            if len(grp) == 4:
                bars_1h.append({
                    "open": grp[0]["open"],
                    "high": max(x["high"] for x in grp),
                    "low": min(x["low"] for x in grp),
                    "close": grp[-1]["close"],
                    "vol_base": sum(x["vol_base"] for x in grp),
                })
    return bars_1h


def compute_ema(closes, period=20):
    """Computes the latest Exponential Moving Average for a close series."""
    if len(closes) < period:
        return None
    k = 2.0 / (period + 1)
    ema = sum(closes[:period]) / period
    for price in closes[period:]:
        ema = price * k + ema * (1.0 - k)
    return ema


def compute_atr_pct(candles, period=14):
    """Computes Wilder's ATR(14) as a percentage of the latest closed price."""
    if len(candles) < period + 1:
        return None
    trs = []
    for i in range(1, len(candles)):
        prev_close = candles[i - 1]["close"]
        high = candles[i]["high"]
        low = candles[i]["low"]
        tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
        trs.append(tr)
    if len(trs) < period:
        return None
    atr = sum(trs[:period]) / period
    for tr in trs[period:]:
        atr = (atr * (period - 1) + tr) / period
    last_close = candles[-1]["close"]
    if last_close <= 0:
        return None
    return (atr / last_close) * 100.0


def compute_rsi_series(closes, period=14):
    """Computes Wilder's RSI series aligned with closes (None for warm-up entries)."""
    n = len(closes)
    if n <= period:
        return [None] * n
    rsi_series = [None] * period
    gains = []
    losses = []
    for i in range(1, period + 1):
        delta = closes[i] - closes[i - 1]
        gains.append(max(delta, 0.0))
        losses.append(max(-delta, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    def _calc_rsi(ag, al):
        if al == 0.0:
            return 100.0 if ag > 0 else 50.0
        rs = ag / al
        return 100.0 - (100.0 / (1.0 + rs))

    rsi_series.append(_calc_rsi(avg_gain, avg_loss))
    for i in range(period + 1, n):
        delta = closes[i] - closes[i - 1]
        gain = max(delta, 0.0)
        loss = max(-delta, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        rsi_series.append(_calc_rsi(avg_gain, avg_loss))
    return rsi_series


def detect_bearish_divergence(highs, rsi_series):
    """
    Detects bearish RSI divergence between prior peak window and recent candles.
    Requires prior peak RSI >= 68, recent high within 1.5% of or above prior high,
    and recent max RSI at least 5.0 points lower than prior peak RSI.
    """
    if len(highs) < 20 or len(rsi_series) != len(highs):
        return False
    prior_highs = highs[-28:-6]
    prior_rsis = [r for r in rsi_series[-28:-6] if r is not None]
    recent_highs = highs[-6:]
    recent_rsis = [r for r in rsi_series[-6:] if r is not None]
    if not prior_highs or not prior_rsis or not recent_highs or not recent_rsis:
        return False
    prior_peak_high = max(prior_highs)
    prior_peak_rsi = max(prior_rsis)
    recent_peak_high = max(recent_highs)
    recent_peak_rsi = max(recent_rsis)
    if prior_peak_high <= 0 or prior_peak_rsi < 68.0:
        return False
    return (recent_peak_high >= prior_peak_high * 0.985) and (recent_peak_rsi <= prior_peak_rsi - 5.0)


def _upper_wick_ratio(candle):
    """Computes upper wick share of total candle range."""
    c_range = candle["high"] - candle["low"]
    if c_range <= 0:
        return 0.0
    body_top = max(candle["open"], candle["close"])
    return max(0.0, (candle["high"] - body_top) / c_range)


def compute_metrics_from_klines(raw_klines):
    """
    Computes Spot microstructure metrics from Binance 15m kline arrays:
    - Intra-tick high/low (klines[-2:])
    - Dual RVol: 5h mean baseline & 24h median baseline (on finalized kline[-3])
    - Taker Sell Ratio & 3-candle Cumulative Volume Delta (CVD)
    - Upper Wick Rejection Ratio, ATR(14)%, EMA(20), RSI(14) & Bearish Divergence
    """
    if not raw_klines or len(raw_klines) < 4:
        return None
    candles = parse_klines(raw_klines)

    recent_highs = [c["high"] for c in candles[-2:]]
    recent_lows = [c["low"] for c in candles[-2:]]
    k_high = max(recent_highs)
    k_low = min(recent_lows)

    # Finalized candle (candles[-3]) avoids Binance ~1m lag after candle close
    final_c = candles[-3]
    final_vol = final_c["vol_base"]

    prev_19_vols = [c["vol_base"] for c in candles[-22:-3]]
    avg_5h = sum(prev_19_vols) / len(prev_19_vols) if prev_19_vols else 0.0
    rvol_5h = final_vol / avg_5h if avg_5h > 0 else 0.0

    baseline_24h_vols = [c["vol_base"] for c in candles[:-3]]
    med_24h = statistics.median(baseline_24h_vols) if baseline_24h_vols else 0.0
    # Dormant-baseline guard: a near-dead pair (e.g. QTUM spot ~$500 per 15m) turns any real
    # trade burst into thousands of x. Measure against at least RVOL_MIN_BASELINE_QUOTE per
    # candle (converted to base units at the finalized close).
    thin_baseline = False
    if final_c["close"] > 0:
        floor_base = RVOL_MIN_BASELINE_QUOTE / final_c["close"]
        if med_24h < floor_base:
            thin_baseline = True
            med_24h = floor_base
            avg_5h = max(avg_5h, floor_base)
            rvol_5h = final_vol / avg_5h
    rvol_24h = final_vol / med_24h if med_24h > 0 else rvol_5h
    rvol_24h = min(rvol_24h, RVOL_CAP)
    rvol_5h = min(rvol_5h, RVOL_CAP)

    # Taker Buy/Sell Ratio & 3-candle CVD on finalized candles (candles[-5:-2])
    if final_c["vol_quote"] > 0:
        taker_buy_ratio = _clamp(final_c["taker_buy_quote"] / final_c["vol_quote"], 0.0, 1.0)
    else:
        taker_buy_ratio = 0.5
    sell_ratio = 1.0 - taker_buy_ratio

    cvd_window = candles[-5:-2] if len(candles) >= 5 else [final_c]
    cvd_3c = sum(2.0 * c["taker_buy_quote"] - c["vol_quote"] for c in cvd_window)

    # Rejection wick across finalized & just-closed candles
    upper_wick = max(_upper_wick_ratio(candles[-3]), _upper_wick_ratio(candles[-2]))
    is_red_candle = final_c["close"] < final_c["open"]

    # Technical indicators on all closed candles up to candles[-2]
    closed_candles = candles[:-1]
    closes = [c["close"] for c in closed_candles]
    highs = [c["high"] for c in closed_candles]

    ema20 = compute_ema(closes, period=20)
    atr_pct = compute_atr_pct(closed_candles, period=14)
    rsi_series = compute_rsi_series(closes, period=14)
    rsi = rsi_series[-1] if rsi_series else None
    prev_rsi = rsi_series[-2] if len(rsi_series) >= 2 else None
    bearish_div = detect_bearish_divergence(highs, rsi_series)

    # Higher-timeframe (1h) indicators resampled in memory for Multi-Wave Squeeze Guard
    bars_1h = resample_15m_to_1h(candles)
    closes_1h = [b["close"] for b in bars_1h]
    ema20_1h = compute_ema(closes_1h, period=20)
    rsi_1h_series = compute_rsi_series(closes_1h, period=14)
    rsi_1h = rsi_1h_series[-1] if rsi_1h_series else None

    return {
        "k_high": k_high,
        "k_low": k_low,
        "rvol_5h": rvol_5h,
        "rvol_24h": rvol_24h,
        "thin_baseline": thin_baseline,
        "rvol": rvol_24h if rvol_24h > 0 else rvol_5h,
        "taker_buy_ratio": taker_buy_ratio,
        "sell_ratio": sell_ratio,
        "cvd_3c": cvd_3c,
        "upper_wick": upper_wick,
        "is_red_candle": is_red_candle,
        "ema20": ema20,
        "ema20_1h": ema20_1h,
        "rsi_1h": rsi_1h,
        "atr_pct": atr_pct,
        "rsi": rsi,
        "prev_rsi": prev_rsi,
        "bearish_div": bearish_div,
    }


def get_kline_metrics(symbol, limit=240):
    """Fetches 15m klines (240 bars = 60h) from Binance Spot API and computes metrics."""
    url = f"{BINANCE_BASE_URL}/klines"
    params = {"symbol": symbol, "interval": "15m", "limit": limit}
    try:
        response = requests.get(url, params=params, timeout=10)
        if response.status_code == 200:
            klines = response.json()
            return compute_metrics_from_klines(klines)
        else:
            logger.error(f"Klines API Error for {symbol}: {response.status_code}")
            return None
    except Exception as e:
        logger.error(f"Error fetching Klines for {symbol}: {e}")
        return None


def get_volume_stats(symbol, limit=22):
    """Legacy wrapper returning (k_high, k_low, rvol) for backward compatibility."""
    metrics = get_kline_metrics(symbol, limit=max(limit, 22))
    if not metrics:
        return None, None, 0.0
    return metrics["k_high"], metrics["k_low"], metrics["rvol"]


def compute_bearish_exhaustion_score(metrics, hp, curr_price, vol_usd):
    """
    Computes Tier 1 Bearish Exhaustion Score (0-100) for FOMO coins.
    Returns (score, reasons_list, is_triggered, threshold).
    Applies stricter thresholds for low-liquidity Retail coins (<$5M) to filter noise.
    """
    if not metrics:
        return 0, [], False, 60

    is_retail = vol_usd < RETAIL_MAX_VOLUME_USD
    tier1_threshold = 75 if is_retail else 60
    sell_trigger = 0.62 if is_retail else 0.58

    score = 0
    reasons = []
    sell_ratio = metrics.get("sell_ratio", 0.5)
    cvd_3c = metrics.get("cvd_3c", 0.0)
    upper_wick = metrics.get("upper_wick", 0.0)
    rvol = metrics.get("rvol", 0.0)
    rsi = metrics.get("rsi")
    prev_rsi = metrics.get("prev_rsi")
    bearish_div = metrics.get("bearish_div", False)
    is_red = metrics.get("is_red_candle", False)

    if sell_ratio >= sell_trigger and cvd_3c < 0:
        score += 30
        reasons.append(f"Sell {sell_ratio * 100:.0f}%")

    near_peak = bool(hp and hp > 0 and ((hp - curr_price) / hp <= 0.08))
    if upper_wick >= 0.55 and rvol >= 1.5 and near_peak:
        score += 25
        reasons.append(f"Wick {upper_wick * 100:.0f}%")

    if bearish_div:
        score += 25
        reasons.append("RSI Div")
    elif rsi is not None and prev_rsi is not None and rsi >= 75.0 and rsi < prev_rsi:
        score += 25
        reasons.append(f"RSI {rsi:.0f}↓")

    if rvol >= 2.5 and is_red and sell_ratio >= 0.55:
        score += 20
        reasons.append(f"Dump {rvol:.1f}x")

    return score, reasons, score >= tier1_threshold, tier1_threshold


def get_volume_sentiment(rvol):
    """Returns a sentiment tag and emoji based on RVol."""
    if rvol >= 5.0:
        return "🚀 <b>Explosive</b>", "⚡"
    elif rvol >= 3.5:
        return "🔥 <b>Spiking</b>", "🔥"
    elif rvol >= 2.0:
        return "📈 <b>Growing</b>", "📈"
    elif rvol <= 0.3:
        return "🧊 <b>Lost</b>", "🧊"
    elif rvol <= 0.5:
        return "💤 <b>Fading</b>", "💤"
    return None, None

def send_telegram_message(text):
    """Sends the report to Telegram."""
    if DRY_RUN:
        logger.info(f"[DRY_RUN] Telegram preview:\n{text}\n{'-' * 40}")
        if DRY_RUN_OUT_FILE:
            try:
                existing = []
                if os.path.exists(DRY_RUN_OUT_FILE):
                    with open(DRY_RUN_OUT_FILE, "r", encoding="utf-8") as f:
                        existing = json.load(f)
                existing.append(text)
                with open(DRY_RUN_OUT_FILE, "w", encoding="utf-8") as f:
                    json.dump(existing, f, ensure_ascii=False, indent=2)
            except Exception as e:
                logger.warning(f"Could not write DRY_RUN_OUT_FILE: {e}")
        return
    if not BINANCE_TELEGRAM_BOT_TOKEN or not BINANCE_TELEGRAM_CHAT_ID:
        logger.error("Telegram credentials not set.")
        return
    url = f"https://api.telegram.org/bot{BINANCE_TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": BINANCE_TELEGRAM_CHAT_ID,
        "text": text,
        "parse_mode": "HTML"
    }
    try:
        response = requests.post(url, json=payload, timeout=15)
        if response.status_code == 200:
            logger.info("Binance report part sent to Telegram.")
        else:
            logger.error(f"Telegram API Error: {response.status_code} {response.text}")
    except Exception as e:
        logger.error(f"Error sending Telegram message: {e}")

def format_usd(value):
    """Formats large USD values into readable strings (e.g., $1.2M, $500K)."""
    if value >= 1_000_000_000:
        return f"${value / 1_000_000_000:.2f}B"
    elif value >= 1_000_000:
        return f"${value / 1_000_000:.2f}M"
    elif value >= 1_000:
        return f"${value / 1_000:.2f}K"
    return f"${value:.2f}"

def format_price(price):
    """Formats prices with dynamic precision based on value."""
    if price == 0:
        return "0.0000"
    if price < 0.0001:
        return f"{price:.8f}"
    if price < 0.01:
        return f"{price:.6f}"
    return f"{price:,.4f}"

def format_time(ticks):
    """Formats 15-min ticks into '0d 00h' or '0h 00m' strings."""
    total_minutes = ticks * 15
    d = total_minutes // (24 * 60)
    h = (total_minutes % (24 * 60)) // 60
    m = total_minutes % 60
    if d > 0:
        return f"{d}d {h:02d}h"
    return f"{h}h {m:02d}m"


def format_duration(seconds):
    """Formats elapsed seconds into '0d 00h' or '0h 00m' strings."""
    total_minutes = max(0, int(seconds // 60))
    d = total_minutes // (24 * 60)
    h = (total_minutes % (24 * 60)) // 60
    m = total_minutes % 60
    if d > 0:
        return f"{d}d {h:02d}h"
    return f"{h}h {m:02d}m"

def get_volume_zone(vol_usd):
    """Classifies volume into three zones with emojis."""
    if vol_usd >= HEALTHY_MAX_VOLUME_USD:
        return "🐳 <b>Institutional</b>"
    elif vol_usd >= RETAIL_MAX_VOLUME_USD:
        return "🐬 <b>Healthy</b>"
    else:
        return "🐟 <b>Retail</b>"


def get_zone_emoji(vol_usd):
    """Returns compact liquidity zone emoji."""
    if vol_usd >= HEALTHY_MAX_VOLUME_USD:
        return "🐳"
    elif vol_usd >= RETAIL_MAX_VOLUME_USD:
        return "🐬"
    return "🐟"


def short_symbol(symbol):
    """Strips trailing USDT suffix for compact mobile display."""
    if len(symbol) > 4 and symbol.endswith("USDT"):
        return symbol[:-4]
    return symbol


def format_duration_compact(seconds):
    """Formats elapsed seconds compactly as '2d04h' or '14h30m'."""
    total_minutes = max(0, int(seconds // 60))
    d = total_minutes // (24 * 60)
    h = (total_minutes % (24 * 60)) // 60
    m = total_minutes % 60
    if d > 0:
        return f"{d}d{h:02d}h"
    return f"{h}h{m:02d}m"


DECLINE_DROP_PCT = 3.0   # same weakness threshold as the Pre-Drop Radar


def update_decline(coin, curr_price, below_ema, now_ts):
    """Marks when a pumped coin starts to decline: below the 1h EMA-20 (15m EMA when 1h is missing)
    and >= DECLINE_DROP_PCT under its peak. A new high or a reclaim of the EMA clears the mark."""
    if not coin.get("layer", "").startswith(("gainer", "fomo")):
        return
    hp = coin.get("hp") or 0
    drop = (hp - curr_price) / hp * 100 if hp > 0 else 0.0
    if below_ema and drop >= DECLINE_DROP_PCT:
        coin.setdefault("decline_ts", now_ts)
    else:
        coin.pop("decline_ts", None)


def pump_age_text(coin, now_ts):
    """'ปั๊มมา 2d04h' plus '· 📉เริ่มลง 5h00m' once the coin is declining."""
    txt = f"ปั๊มมา {format_duration_compact(now_ts - coin.get('added_at', now_ts))}"
    if coin.get("decline_ts"):
        txt += f" · 📉เริ่มลง {format_duration_compact(now_ts - coin['decline_ts'])}"
    return txt


def is_pre_drop_candidate(coin, curr_price, ch24, now_ts):
    """
    Identifies mature FOMO coins (>=4h, or >=9h extended 1h FOMO) that have broken
    below 1h EMA-20 (Multi-Wave Squeeze Guard) and show early bearish weakness.
    """
    if coin.get("layer") not in ("gainer_l1", "gainer_l2"):
        return False
    elapsed_hours = (now_ts - coin.get("added_at", now_ts)) / 3600.0
    if elapsed_hours < 4.0:
        return False

    st = coin.get("st")
    inc_pct = (curr_price - st) / st * 100 if st else 0.0
    is_mature_fomo = (inc_pct >= 15.0) or (ch24 >= 15.0) or (elapsed_hours >= 9.0)
    if not is_mature_fomo:
        return False

    # Multi-Wave Squeeze Guard: must be below 1h EMA-20 (blocks 83.3% of squeezes)
    if not coin.get("below_1h_ema20", False):
        return False

    hp = coin.get("hp") or curr_price
    drop_from_hp = (hp - curr_price) / hp * 100 if hp > 0 else 0.0
    rsi = coin.get("rsi")
    prev_rsi = coin.get("prev_rsi")
    rsi_rollover = (rsi is not None and prev_rsi is not None and rsi >= 68.0 and rsi < prev_rsi)

    return (
        coin.get("bearish_score", 0) >= 30
        or coin.get("sell_ratio", 0.5) >= 0.55
        or drop_from_hp >= 3.0
        or rsi_rollover
    )


def format_compact_card(layer_key, item, now_ts):
    """Formats a coin entry into an ultra-compact 1- or 2-line Telegram HTML card."""
    symbol = item["symbol"]
    coin = item["coin"]
    curr_price = item["curr_price"]
    vol_usd = item["vol_usd"]
    ch24 = item["ch24"]
    rvol = item["rvol"]

    sym_label = short_symbol(symbol)
    zone_emoji = get_zone_emoji(vol_usd)
    p_str = format_price(curr_price)
    vol_s = format_usd(vol_usd)
    sell_pct = coin.get("sell_ratio", 0.5) * 100
    rsi_val = coin.get("rsi")
    rsi_s = f" | RSI <b>{rsi_val:.0f}</b>" if rsi_val is not None else ""

    _, sent_emoji = get_volume_sentiment(rvol)
    status_emoji = f" {sent_emoji}" if sent_emoji in ["🧊", "💤"] else ""
    rvol_icon = sent_emoji if sent_emoji in ["⚡", "🔥", "📈"] else ""

    if layer_key == "surges":
        sell_ratio = coin.get("sell_ratio", 0.5)
        if sell_ratio >= 0.58:
            surge_badge = f"🚨<b>Sell {sell_pct:.0f}%</b>"
        elif sell_ratio > 0.50:
            surge_badge = f"{rvol_icon or '📈'}<b>Sell {sell_pct:.0f}%</b>"
        else:
            surge_badge = f"{rvol_icon or '📈'}<b>Buy {100 - sell_pct:.0f}%</b>"
        rvol_s = f"{rvol:.0f}x+" if rvol >= RVOL_CAP else f"{rvol:.1f}x"
        thin_s = " 🫥ฐานเงียบ" if coin.get("thin_base") else ""
        return (
            f"{zone_emoji} <b>{sym_label}</b>{status_emoji} <code>{p_str}</code> (<b>{ch24:+.1f}%</b>) | "
            f"{surge_badge} (<b>{rvol_s}</b>, {vol_s}){thin_s}"
        )

    hp_val = coin.get("hp") or curr_price
    drop_pk = (hp_val - curr_price) / hp_val * 100 if hp_val > 0 else 0.0
    inc_pct = (curr_price - coin["st"]) / coin["st"] * 100 if coin.get("st") else 0.0

    rev_tag = ""
    if coin.get("rev"):
        rev_tag = " 🟢🔄" if layer_key.startswith("gainer") else " 🔴🔄"

    score = coin.get("bearish_score", 0)
    show_bf = coin.get("bull_flag_risk", False) and (score >= 45 or drop_pk >= 5.0)
    warn_badge = ""
    if layer_key == "pre_drop":
        warn_badge = f" ⚠️<b>{score}</b>" if score >= 30 else ""
    elif layer_key == "fomo_breakdown":
        warn_badge = " 🩸<b>BD</b>"
    elif coin.get("tier1_warn"):
        warn_badge = f" ⚠️<b>{score}</b>"
    elif show_bf:
        warn_badge = " 🛡️<b>BF</b>"
    if item.get("fade") in FADE_BADGES:
        warn_badge += " " + FADE_BADGES[item["fade"]]
    if layer_key in ("pre_drop", "fomo_breakdown"):
        warn_badge += alert_score.badge(item.get("fscore"), item.get("nobg"))

    if layer_key == "fomo_breakdown":
        entered_ts = coin.get("layer_entered_at", now_ts - coin.get("hc", 0) * 900)
        rem_h = max(0, int((EXPIRY_SECONDS - (now_ts - entered_ts)) // 3600))
        return (
            f"{zone_emoji} <b>{sym_label}</b>{status_emoji} <code>{p_str}</code> (<b>{ch24:+.1f}%</b>) | Pk <b>-{drop_pk:.1f}%</b>{warn_badge}\n"
            f"  ⏱{pump_age_text(coin, now_ts)} | Sell <b>{sell_pct:.0f}%</b>{rsi_s} | ⏳{rem_h}h ({vol_s})"
        )

    if layer_key == "gainer_l2":
        lp_val = coin.get("lp") or curr_price
        bp = (curr_price - lp_val) / lp_val * 100 if lp_val > 0 else 0.0
        entered_ts = coin.get("layer_entered_at", now_ts - coin.get("hc", 0) * 900)
        rem_h = max(0, int((EXPIRY_SECONDS - (now_ts - entered_ts)) // 3600))
        return (
            f"{zone_emoji} <b>{sym_label}</b>{status_emoji}{rev_tag} <code>{p_str}</code> (<b>{ch24:+.1f}%</b>) | Bnc <b>{bp:+.1f}%</b>{warn_badge}\n"
            f"  ⏱{pump_age_text(coin, now_ts)} (<b>{inc_pct:+.0f}%</b>) | Sell <b>{sell_pct:.0f}%</b>{rsi_s} | ⏳{rem_h}h ({vol_s})"
        )

    # pre_drop & gainer_l1
    return (
        f"{zone_emoji} <b>{sym_label}</b>{status_emoji}{rev_tag} <code>{p_str}</code> (<b>{ch24:+.1f}%</b>) | Pk <b>-{drop_pk:.1f}%</b>{warn_badge}\n"
        f"  ⏱{pump_age_text(coin, now_ts)} (<b>{inc_pct:+.0f}%</b>) | Sell <b>{sell_pct:.0f}%</b>{rsi_s} | {rvol_icon}<b>{rvol:.1f}x</b> ({vol_s})"
    )


def format_tail_summary(prefix, items, mode="chg"):
    """Summarizes remaining low-priority coins into a single compact tail line."""
    if not items:
        return ""
    tokens = []
    for item in items:
        sym = short_symbol(item["symbol"])
        if mode == "rvol":
            tokens.append(f"{sym} ({item['rvol']:.1f}x)")
        else:
            tokens.append(f"{sym} ({item['ch24']:+.1f}%)")
    return f"📦 <i>{prefix} ({len(items)}): {', '.join(tokens)}</i>"


def process_coin_state(symbol, coin, ticker, metrics, now_ts):
    """
    Processes state transitions, L1 stagnation expiry, 2-tier Bearish scoring,
    Multi-Wave Squeeze Guard (1h EMA-20), and 15m Flash Bearish Alert triggers.
    Returns (updated_coin_or_None, flash_event_or_None).
    """
    coin.setdefault("added_at", now_ts - coin.get("thc", 0) * 900)
    coin.setdefault("stagnant_ticks", 0)
    coin.setdefault("last_hp_ts", now_ts - coin["stagnant_ticks"] * 900 if coin["stagnant_ticks"] > 0 else coin["added_at"])
    coin.setdefault("layer_entered_at", now_ts - coin.get("hc", 0) * 900)
    coin.setdefault("last_flash_ts", 0)
    coin.setdefault("last_flash_tier", 0)

    # Global Timeout: Remove coins in non-L1 layers after 10 days (wall-clock invariant)
    if (now_ts - coin["added_at"]) >= MAX_WATCHLIST_SECONDS and not coin["layer"].endswith("_l1"):
        logger.info(f"Delisted {symbol} due to 10-day global limit (age: {(now_ts - coin['added_at'])/86400:.1f}d)")
        return None, None

    curr_price = float(ticker["lastPrice"])
    vol_usd = float(ticker["quoteVolume"])
    ch24 = float(ticker["priceChangePercent"])

    k_high = metrics["k_high"] if metrics else None
    k_low = metrics["k_low"] if metrics else None
    rvol = metrics["rvol"] if metrics else 0.0
    sell_ratio = metrics["sell_ratio"] if metrics else 0.5
    taker_buy_ratio = metrics["taker_buy_ratio"] if metrics else 0.5
    ema20 = metrics["ema20"] if metrics else None
    ema20_1h = metrics.get("ema20_1h") if metrics else None
    rsi_1h = metrics.get("rsi_1h") if metrics else None
    atr_pct = metrics["atr_pct"] if metrics else None
    rsi = metrics["rsi"] if metrics else None
    prev_rsi = metrics.get("prev_rsi") if metrics else None

    l1_to_l2_thresh, breakdown_thresh = get_atr_thresholds(vol_usd, atr_pct)
    score, reasons, is_tier1, _ = compute_bearish_exhaustion_score(
        metrics, coin.get("hp"), curr_price, vol_usd
    )

    below_1h_ema20 = (ema20_1h is not None) and (curr_price < ema20_1h)
    bull_flag_risk = (ema20_1h is not None) and (curr_price >= ema20_1h)

    coin["rvol"] = rvol
    coin["thin_base"] = bool(metrics.get("thin_baseline")) if metrics else False
    coin["bearish_score"] = score
    coin["bearish_reasons"] = reasons
    coin["sell_ratio"] = round(sell_ratio, 3)
    coin["rsi"] = round(rsi, 1) if rsi is not None else None
    coin["prev_rsi"] = round(prev_rsi, 1) if prev_rsi is not None else None
    coin["rsi_1h"] = round(rsi_1h, 1) if rsi_1h is not None else None
    coin["below_1h_ema20"] = below_1h_ema20
    coin["bull_flag_risk"] = bull_flag_risk
    coin["tier1_warn"] = is_tier1

    prev_layer = coin["layer"]
    below_ema = (ema20 is not None) and (curr_price < ema20)
    # Multi-Wave Squeeze Guard: when 1h EMA-20 is available, require break below it
    htf_confirmed_break = below_1h_ema20 if ema20_1h is not None else below_ema
    bearish_momentum = (rsi is not None and rsi < 50.0) or (sell_ratio >= 0.55 and score >= 45)

    if prev_layer == "gainer_l1":
        prev_hp = coin.get("hp") or curr_price
        obs_high = max(curr_price, k_high) if k_high else curr_price
        coin["hp"] = max(prev_hp, obs_high)
        if coin["hp"] > prev_hp:
            coin["stagnant_ticks"] = 0
            coin["last_hp_ts"] = now_ts
        else:
            coin["stagnant_ticks"] += 1

        drop_from_hp = (coin["hp"] - curr_price) / coin["hp"] * 100 if coin["hp"] > 0 else 0.0
        is_breakdown = (
            coin.get("thc", 0) > 0
            and drop_from_hp > breakdown_thresh
            and below_ema
            and htf_confirmed_break
            and bearish_momentum
        )

        if is_breakdown:
            coin.update({
                "layer": "fomo_breakdown",
                "lp": curr_price,
                "bd_price": curr_price,
                "hc": 0,
                "stagnant_ticks": 0,
                "layer_entered_at": now_ts,
            })
        elif drop_from_hp > l1_to_l2_thresh and coin.get("thc", 0) > 0:
            coin.update({
                "layer": "gainer_l2",
                "lp": curr_price,
                "hc": 0,
                "stagnant_ticks": 0,
                "layer_entered_at": now_ts,
            })
        elif (now_ts - coin["last_hp_ts"]) >= EXPIRY_SECONDS and rvol < 2.0:
            if below_ema and (now_ts - coin["added_at"]) < MAX_WATCHLIST_SECONDS:
                logger.info(f"Demoted stagnant {symbol} from Gainer L1 to L2 (no high in 72h)")
                coin.update({
                    "layer": "gainer_l2",
                    "lp": curr_price,
                    "hc": 0,
                    "stagnant_ticks": 0,
                    "layer_entered_at": now_ts,
                })
            else:
                logger.info(f"Delisted stagnant {symbol} from Gainer L1 (no high in 72h)")
                return None, None

    elif prev_layer == "gainer_l2":
        coin["hc"] += 1
        obs_low = min(curr_price, k_low) if k_low else curr_price
        coin["lp"] = min(coin["lp"] if coin.get("lp") is not None else curr_price, obs_low)
        lp = coin["lp"]

        hp = coin.get("hp") or curr_price
        drop_from_hp = (hp - curr_price) / hp * 100 if hp > 0 else 0.0
        is_breakdown = (
            coin.get("thc", 0) > 0
            and drop_from_hp > breakdown_thresh
            and below_ema
            and htf_confirmed_break
            and bearish_momentum
        )
        bounce_check = (curr_price - lp) / lp * 100 if lp > 0 else 0.0

        if is_breakdown:
            coin.update({
                "layer": "fomo_breakdown",
                "lp": min(lp, curr_price),
                "bd_price": curr_price,
                "hc": 0,
                "stagnant_ticks": 0,
                "layer_entered_at": now_ts,
            })
        elif bounce_check > L2_RECOVERY_BOUNCE_PCT:
            coin.update({
                "layer": "gainer_l1",
                "st": curr_price,
                "hp": curr_price,
                "lp": None,
                "hc": 0,
                "stagnant_ticks": 0,
                "last_hp_ts": now_ts,
                "layer_entered_at": now_ts,
            })
        elif (now_ts - coin["layer_entered_at"]) >= EXPIRY_SECONDS:
            logger.info(f"Delisted {symbol} from Gainer L2 (72h Timeout)")
            return None, None

    elif prev_layer == "fomo_breakdown":
        coin["hc"] += 1
        obs_low = min(curr_price, k_low) if k_low else curr_price
        coin["lp"] = min(coin["lp"] if coin.get("lp") is not None else curr_price, obs_low)
        lp = coin["lp"]
        bounce_check = (curr_price - lp) / lp * 100 if lp > 0 else 0.0
        reclaimed_ema = (ema20 is None) or (curr_price > ema20)

        if bounce_check > L2_RECOVERY_BOUNCE_PCT and reclaimed_ema and taker_buy_ratio > 0.52:
            logger.info(f"🟢 Reversal: Moving {symbol} from FOMO Breakdown back to Gainer L1")
            coin.update({
                "layer": "gainer_l1",
                "st": curr_price,
                "hp": curr_price,
                "lp": None,
                "hc": 0,
                "stagnant_ticks": 0,
                "last_hp_ts": now_ts,
                "layer_entered_at": now_ts,
                "rev": True,
                "last_flash_tier": 0,
            })
        elif (now_ts - coin["layer_entered_at"]) >= EXPIRY_SECONDS:
            logger.info(f"Delisted {symbol} from FOMO Breakdown (72h Timeout)")
            return None, None

    elif prev_layer == "loser_l1":
        # Legacy layer (loser discovery is disabled): mirror Gainer L1 stagnation on wall-clock time
        coin.setdefault("last_lp_ts", coin["layer_entered_at"])
        prev_lp = coin["lp"] if coin.get("lp") is not None else curr_price
        obs_low = min(curr_price, k_low) if k_low else curr_price
        coin["lp"] = min(prev_lp, obs_low)
        if coin["lp"] < prev_lp:
            coin["last_lp_ts"] = now_ts
        bounce_check = (curr_price - coin["lp"]) / coin["lp"] * 100 if coin["lp"] > 0 else 0.0
        if bounce_check > l1_to_l2_thresh and coin.get("thc", 0) > 0:
            coin.update({"layer": "loser_l2", "hp": curr_price, "hc": 0, "layer_entered_at": now_ts})
        elif (now_ts - coin["last_lp_ts"]) >= EXPIRY_SECONDS:
            logger.info(f"Delisted stagnant {symbol} from Loser L1 (no new low in 72h)")
            return None, None

    elif prev_layer == "loser_l2":
        coin["hc"] += 1
        obs_high = max(curr_price, k_high) if k_high else curr_price
        coin["hp"] = max(coin["hp"] if coin.get("hp") is not None else curr_price, obs_high)
        drop_check = (coin["hp"] - curr_price) / coin["hp"] * 100 if coin["hp"] > 0 else 0.0
        if drop_check > L2_RECOVERY_BOUNCE_PCT:
            coin.update({
                "layer": "loser_l1", "st": curr_price, "lp": curr_price, "hp": None, "hc": 0,
                "layer_entered_at": now_ts, "last_lp_ts": now_ts,
            })
        elif (now_ts - coin["layer_entered_at"]) >= EXPIRY_SECONDS:
            logger.info(f"Delisted {symbol} from Loser L2 (72h Timeout)")
            return None, None

    update_decline(coin, curr_price, below_1h_ema20 if ema20_1h is not None else below_ema, now_ts)

    # Evaluate 15-min Flash Bearish Alert trigger (with Multi-Wave 1h EMA-20 Guard)
    final_layer = coin["layer"]
    flash_guard_ok = below_1h_ema20 if ema20_1h is not None else True
    flash_tier = 0
    if final_layer == "fomo_breakdown" and prev_layer != "fomo_breakdown":
        flash_tier = 2
    elif final_layer in ("gainer_l1", "gainer_l2") and is_tier1 and flash_guard_ok:
        flash_tier = 1

    flash_event = None
    if flash_tier > 0:
        elapsed_flash = now_ts - coin.get("last_flash_ts", 0)
        is_escalation = flash_tier > coin.get("last_flash_tier", 0)
        if elapsed_flash >= FLASH_ALERT_COOLDOWN_SEC or is_escalation:
            coin["last_flash_ts"] = now_ts
            coin["last_flash_tier"] = flash_tier
            hp_val = coin.get("hp") or curr_price
            drop_pct = (hp_val - curr_price) / hp_val * 100 if hp_val > 0 else 0.0
            flash_event = {
                "symbol": symbol,
                "tier": flash_tier,
                "pump_info": pump_age_text(coin, now_ts),
                "curr_price": curr_price,
                "hp": hp_val,
                "drop_pct": drop_pct,
                "vol_usd": vol_usd,
                "ch24": ch24,
                "rvol": rvol,
                "sell_ratio": sell_ratio,
                "rsi": rsi,
                "score": score,
                "reasons": reasons,
            }

    return coin, flash_event


def send_flash_bearish_alerts(flash_events):
    """Formats and dispatches compact immediate 15-min Flash Bearish Alerts to Telegram."""
    if not flash_events:
        return
    sorted_events = sorted(flash_events, key=lambda e: (e["tier"], e["score"]), reverse=True)
    header = ("🚨 <b>Flash Bearish Alert (15m | &lt;1hEMA20)</b>\n"
              "<i>ยังไม่มีจุดเข้า short ที่ผ่าน backtest (เข้าทันทีหรือรอเด้งแล้วค่อยขาย ≈ เท่าทุน) · ใช้เป็นสัญญาณเตือน</i>\n")
    blocks = []
    for ev in sorted_events:
        sym = short_symbol(ev["symbol"])
        zone_emoji = get_zone_emoji(ev["vol_usd"])
        tier_badge = "🩸<b>BD</b>" if ev["tier"] == 2 else f"⚠️<b>{ev['score']}</b>"
        if ev.get("fade") in FADE_BADGES:
            tier_badge += " " + FADE_BADGES[ev["fade"]]
        tier_badge += alert_score.badge(ev.get("fscore"), ev.get("nobg"))
        p_str = format_price(ev["curr_price"])
        rsi_str = f" | RSI <b>{ev['rsi']:.0f}</b>" if ev["rsi"] is not None else ""
        reason_str = ", ".join(ev["reasons"]) if ev["reasons"] else "Structure Break"
        blocks.append(
            f"{zone_emoji} <b>{sym}</b> <code>{p_str}</code> (Pk <b>-{ev['drop_pct']:.1f}%</b>) {tier_badge}\n"
            f"  Sell <b>{ev['sell_ratio'] * 100:.0f}%</b>{rsi_str} | <b>{ev['rvol']:.1f}x</b> ({format_usd(ev['vol_usd'])}) • <i>{reason_str}</i>"
            + (f"\n  ⏱{ev['pump_info']}" if ev.get("pump_info") else "")
        )

    current_msg = header
    for block in blocks:
        if len(current_msg) + len(block) + 2 > 4000:
            send_telegram_message(current_msg.strip())
            time.sleep(1)
            current_msg = header + "\n" + block + "\n"
        else:
            current_msg += "\n" + block + "\n"
    if current_msg.strip():
        send_telegram_message(current_msg.strip())
        time.sleep(1)


def build_hourly_sections(report_data, now_ts):
    """
    Builds prioritized, compact hourly report sections:
    1) Pre-Drop Radar (mature FOMO coins <1hEMA20 showing weakness)
    2) FOMO Breakdown (Tier 2 confirmed bearish)
    3) Volume Surge (Top 5 + 1-line tail)
    4) Gainer L1 (Top 8 prioritized + 1-line tail)
    5) Gainer L2 (all compact cards)
    Returns list of (section_title, [formatted_strings]).
    """
    pre_drop_items = [
        item for item in (report_data.get("gainer_l1", []) + report_data.get("gainer_l2", []))
        if is_pre_drop_candidate(item["coin"], item["curr_price"], item["ch24"], now_ts)
    ]
    pre_drop_items.sort(
        key=lambda x: (
            (x.get("fscore") or (-1,))[0],   # backtested fade score first
            (now_ts - x["coin"].get("added_at", now_ts)) >= 9 * 3600,
            x["coin"].get("bearish_score", 0),
            now_ts - x["coin"].get("added_at", now_ts),
        ),
        reverse=True,
    )
    pre_drop_syms = {item["symbol"] for item in pre_drop_items}

    breakdown_items = sorted(
        report_data.get("fomo_breakdown", []),
        key=lambda x: ((x.get("fscore") or (-1,))[0], now_ts - x["coin"].get("added_at", now_ts)),
        reverse=True,
    )

    surge_items = sorted(report_data.get("surges", []), key=lambda x: x["rvol"], reverse=True)
    surge_top, surge_rest = surge_items[:5], surge_items[5:]

    l1_items = [
        item for item in report_data.get("gainer_l1", [])
        if item["symbol"] not in pre_drop_syms
    ]
    l1_items.sort(
        key=lambda x: (
            x["coin"].get("tier1_warn", False),
            x["coin"].get("below_1h_ema20", False),
            (now_ts - x["coin"].get("added_at", now_ts)) >= 4 * 3600,
            x["rvol"],
            now_ts - x["coin"].get("added_at", now_ts),
        ),
        reverse=True,
    )
    l1_top, l1_rest = l1_items[:8], l1_items[8:]

    l2_items = [
        item for item in report_data.get("gainer_l2", [])
        if item["symbol"] not in pre_drop_syms
    ]
    l2_items.sort(
        key=lambda x: now_ts - x["coin"].get("added_at", now_ts),
        reverse=True,
    )

    sections = []
    if pre_drop_items:
        sections.append((
            "🎯 <b>Pre-Drop Radar (FOMO นาน &lt;1hEMA20)</b>",
            [format_compact_card("pre_drop", it, now_ts) for it in pre_drop_items],
        ))
    if breakdown_items:
        sections.append((
            "🩸 <b>FOMO Breakdown (Confirmed Bearish)</b>",
            [format_compact_card("fomo_breakdown", it, now_ts) for it in breakdown_items],
        ))
    if surge_top:
        lines = [format_compact_card("surges", it, now_ts) for it in surge_top]
        if surge_rest:
            lines.append(format_tail_summary("Surge อื่นๆ", surge_rest, mode="rvol"))
        sections.append(("🚀 <b>Volume Surge (Top 5)</b>", lines))
    if l1_top:
        lines = [format_compact_card("gainer_l1", it, now_ts) for it in l1_top]
        if l1_rest:
            lines.append(format_tail_summary("อื่นๆ", l1_rest, mode="chg"))
        sections.append(("🔥 <b>Gainer L1 (Top 8)</b>", lines))
    if l2_items:
        sections.append((
            "🏥 <b>Gainer L2 (Recovery)</b>",
            [format_compact_card("gainer_l2", it, now_ts) for it in l2_items],
        ))
    return sections


def main():
    logger.info("Starting Multi-Layer Binance Screening Bot (v4.2 - Low-Vol Retention & Wall-Clock Loser Expiry)...")
    now_ts = time.time()

    # 1. Load existing state
    state_full = load_state()
    metadata = state_full.pop('_metadata', {"last_report_time": 0})
    state = state_full
    # One-time reset of the coin list on upgrade: pre-v4.3 states hold zombie L1 coins (200+ days)
    # kept alive by the dormant-baseline RVol bug. Metadata (report hour, alert log) is kept.
    if metadata.get("state_version") != STATE_VERSION:
        if state:
            logger.info(f"State upgrade to v{STATE_VERSION}: clearing {len(state)} old watchlist coins.")
        state = {}
        metadata["state_version"] = STATE_VERSION
    now_utc = time.gmtime(now_ts)
    today = time.strftime('%Y-%m-%d', now_utc)
    # Futures metadata (stock-token tickers, 1000PEPE-style aliases), refreshed once per UTC day;
    # the last good copy is kept if the futures API is blocked. FUTURES_API=0 = no futures calls.
    futures_on = os.environ.get("FUTURES_API", "1") == "1"
    fapi_info = (alert_score.refresh_fapi_info(metadata, today) if futures_on
                 else (metadata.get("fapi_info") or alert_score.fallback_info()))
    tradfi = set(fapi_info.get("tradfi") or [])
    # Fade-confidence score for bearish alerts: Binance futures (0-5) when reachable, else Bitget (0-3).
    # None only when ALERT_SCORE=0.
    score_enabled = os.environ.get("ALERT_SCORE", "1") == "1"
    scorer = (alert_score.make_scorer(alias=fapi_info.get("alias"), futures_on=futures_on)
              if score_enabled else None)

    # Fade Watch state comes from the same Gist response (no extra request); None = not readable
    fade_state = None
    fade_content = (GIST_EXTRA_FILES or {}).get(fade_monitor.STATE_FILE)
    if GIST_EXTRA_FILES is not None and fade_content is not False:
        try:
            fade_state = fade_monitor.state_from_content(fade_content)
        except ValueError:
            logger.error("fade_monitor.json is not valid JSON; Fade Watch will load it itself.")
    fade_flags = fade_monitor.active_flags(fade_state, now_ts)

    # Aggressive Hour-Boundary Trigger (v3.15)
    curr_hour_str = time.strftime('%H', now_utc)
    last_hour_str = metadata.get('last_reported_hour', '')

    should_send = curr_hour_str != last_hour_str

    if should_send:
        metadata['last_reported_hour'] = curr_hour_str
        metadata['last_report_time'] = now_ts
        logger.info(f"Report Triggered: Hour transition detected ({last_hour_str} -> {curr_hour_str}).")
    else:
        mins_until_next = 60 - now_utc.tm_min
        logger.info(f"Monitoring: UTC Hour {curr_hour_str} in progress. Next report in ~{mins_until_next}m.")

    # Global Increment: Initialize missing fields and increment 'thc' for existing coins
    for symbol in state:
        if 'thc' not in state[symbol]:
            state[symbol]['thc'] = state[symbol].get('hc', 0)
        state[symbol]['thc'] += 1
        state[symbol].setdefault('added_at', now_ts - state[symbol]['thc'] * 900)

    # 2. Fetch fresh Binance data
    tickers = get_binance_tickers()
    if not tickers:
        return

    # Tradable = active order book (bidPrice > 0). Delisted/suspended "ghost" coins are excluded,
    # and so are tokenized stocks/ETFs (NVDAB, SOXLB, ...) and stablecoin/fiat/gold pairs: this is a crypto screener.
    tradable_tickers = [
        t for t in tickers
        if t['symbol'].endswith('USDT')
        and float(t.get('bidPrice', 0)) > 0
        and not alert_score.is_tokenized_stock(t['symbol'], tradfi)
        and not alert_score.is_stable_or_fiat(t['symbol'])
    ]
    btc_price = alert_tracker._btc({t['symbol']: t for t in tradable_tickers})
    # $1M volume floor gates discovery & reporting only; already-tracked coins keep their
    # history (added_at/hp/lp) through temporary volume dips and expire via normal timers.
    usdt_tickers = [t for t in tradable_tickers if float(t['quoteVolume']) >= MIN_VOLUME_USD]

    sorted_tickers = sorted(usdt_tickers, key=lambda x: float(x['priceChangePercent']), reverse=True)
    top_gainers = sorted_tickers[:30]
    ticker_map = {t['symbol']: t for t in tradable_tickers}
    metrics_cache = {}

    # 3. Add New Coins & Handle Trend Crossovers (Ultimate Reversal & Surge Discovery)
    for i, t in enumerate(top_gainers):
        symbol = t['symbol']
        curr_price = float(t['lastPrice'])

        rvol = 0.0
        is_surge = False
        if symbol not in state:
            metrics = get_kline_metrics(symbol)
            metrics_cache[symbol] = metrics
            rvol = metrics["rvol"] if metrics else 0.0
            is_surge = rvol > 3.5

        if symbol not in state or state[symbol]['layer'].startswith('loser'):
            if i < 10 or is_surge:
                is_rev = symbol in state
                if is_rev:
                    logger.info(f"🔄 Reversal: Moving {symbol} from Loser to Gainer L1")

                state[symbol] = {
                    "layer": "gainer_l1",
                    "st": curr_price,
                    "hp": curr_price,
                    "lp": None,
                    "hc": 0,
                    "thc": 0,
                    "stagnant_ticks": 0,
                    "added_at": now_ts,
                    "last_hp_ts": now_ts,
                    "layer_entered_at": now_ts,
                    "rev": is_rev,
                    "rvol": rvol,
                    "last_flash_ts": 0,
                    "last_flash_tier": 0,
                }
                logger.info(f"Added {symbol} to Gainer L1{' (Surge Discovery)' if is_surge else ''}")

    # 4. Process State Transitions & Collect Data for Reports
    new_state = {}
    flash_events = []
    report_data = {
        "gainer_l1": [],
        "gainer_l2": [],
        "fomo_breakdown": [],
        "loser_l1": [],
        "loser_l2": [],
        "surges": []
    }

    for symbol, coin in state.items():
        if symbol not in ticker_map:
            continue

        ticker = ticker_map[symbol]
        metrics = metrics_cache.get(symbol)
        if metrics is None and symbol not in metrics_cache:
            metrics = get_kline_metrics(symbol)
            metrics_cache[symbol] = metrics

        updated_coin, flash_event = process_coin_state(symbol, coin, ticker, metrics, now_ts)
        if updated_coin is None:
            continue

        if flash_event and flash_event["vol_usd"] >= MIN_VOLUME_USD:
            flash_event["fade"] = fade_flags.get(symbol)
            flash_event["fscore"] = scorer.score(symbol) if scorer else None
            flash_event["nobg"] = alert_score.not_on_bitget(scorer, symbol)
            pts = flash_event["fscore"][0] if flash_event["fscore"] else None
            # Backtest: low-score and unscored alerts were no better than a random hour -> logged, not pushed
            # ALERT_SCORE=0 is an explicit opt-out: send every alert as before
            if not score_enabled or (pts is not None and pts >= scorer.strong):
                flash_events.append(flash_event)
            else:
                fs = flash_event["fscore"]
                why = "not on Bitget" if flash_event["nobg"] else (
                    f"fade score {'n/a' if fs is None else f'{fs[0]}/{fs[2]} {fs[1]}'}")
                logger.info(f"Flash alert for {symbol} held back ({why})")
            alert_tracker.log_alert(metadata, symbol, "bd" if flash_event["tier"] == 2 else "t1",
                                    flash_event["curr_price"], flash_event["hp"], now_ts,
                                    fade_kind=flash_event["fade"], pts=pts, btc=btc_price)

        if should_send and float(ticker['quoteVolume']) >= MIN_VOLUME_USD:
            final_layer = updated_coin['layer']
            curr_price = float(ticker['lastPrice'])
            vol_usd = float(ticker['quoteVolume'])
            ch24 = float(ticker['priceChangePercent'])
            rvol = updated_coin.get('rvol', 0.0)
            item_data = {
                "symbol": symbol,
                "coin": updated_coin.copy(),
                "curr_price": curr_price,
                "vol_usd": vol_usd,
                "ch24": ch24,
                "rvol": rvol,
                "fade": fade_flags.get(symbol),
            }
            if final_layer in report_data:
                report_data[final_layer].append(item_data)

            if rvol > 3.0:
                report_data["surges"].append(item_data)

            # Clear reversal flag only after it has been queued for the hourly report
            if 'rev' in updated_coin:
                updated_coin['rev'] = False

        new_state[symbol] = updated_coin

    # Dispatch real-time 15-min Flash Bearish Alerts
    if flash_events:
        send_flash_bearish_alerts(flash_events)

    # Live scorecard: advance every logged alert with current prices (24h / 72h / 7d outcomes)
    alert_tracker.update(metadata, ticker_map, now_ts)

    # 5. Sort and Format Compact Hourly Reports
    if should_send:
        for item in report_data["gainer_l1"] + report_data["gainer_l2"]:
            if is_pre_drop_candidate(item["coin"], item["curr_price"], item["ch24"], now_ts):
                item["fscore"] = scorer.score(item["symbol"]) if scorer else None
                item["nobg"] = alert_score.not_on_bitget(scorer, item["symbol"])
                alert_tracker.log_alert(metadata, item["symbol"], "radar", item["curr_price"],
                                        item["coin"].get("hp"), now_ts, fade_kind=item.get("fade"),
                                        pts=item["fscore"][0] if item["fscore"] else None, btc=btc_price)
        for item in report_data["fomo_breakdown"]:
            item["fscore"] = scorer.score(item["symbol"]) if scorer else None
            item["nobg"] = alert_score.not_on_bitget(scorer, item["symbol"])
        sections = build_hourly_sections(report_data, now_ts)
        header = "📊 <b>Binance Screening Report (Hourly)</b>"
        current_msg = header + "\n" if sections else ""

        for title, items in sections:
            section_header = f"\n{title}\n"
            if len(current_msg) + len(section_header) + len(items[0]) + 2 > 4000:
                if current_msg.strip():
                    send_telegram_message(current_msg.strip())
                    time.sleep(1)
                current_msg = f"{title}\n"
            else:
                current_msg += section_header

            for item in items:
                if len(current_msg) + len(item) + 2 > 4000:
                    send_telegram_message(current_msg.strip())
                    time.sleep(1)
                    current_msg = f"{title} (ต่อ)\n\n{item}\n"
                else:
                    current_msg += item + "\n"

        if current_msg.strip():
            send_telegram_message(current_msg.strip())

        # Once a day (first report of the UTC day, even if the 00 UTC run was missed): alert outcomes
        if metadata.get("scorecard_day") != today:
            metadata["scorecard_day"] = today
            summary = alert_tracker.format_summary(metadata)
            if summary:
                send_telegram_message(summary)

    # 6. Save State
    new_state['_metadata'] = metadata
    save_state(new_state)

    # 7. Daily Fade Watch list (alert only, once per UTC day; never raises)
    if os.environ.get("FADE_MONITOR", "1") == "1":
        fade_monitor.run(now_ts, send_telegram_message, dry_run=DRY_RUN, state=fade_state, tradfi=tradfi)
    logger.info("Process completed successfully.")

if __name__ == "__main__":
    main()
