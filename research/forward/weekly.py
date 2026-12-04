"""
Weekly review of the forward test and the live scorecards.

Reads from the bot's Gist: forward_log.json (this forward test), fade_monitor.json (live Fade Watch flags
and archived results) and watchlist.json (flash-alert tracker in _metadata.alert_track).
Writes the full report to reports/forward/YYYY-MM-DD.md and sends a short Telegram summary with a link.

Usage:  python weekly.py                 (Gist + Telegram; used on Actions)
        python weekly.py --local         (local forward_log.json only, no Telegram; prints the report)
Env: GIST_ID, GH_PAT, BINANCE_TELEGRAM_BOT_TOKEN, BINANCE_TELEGRAM_CHAT_ID,
     GITHUB_SERVER_URL / GITHUB_REPOSITORY (for the link to the committed file).
"""
import datetime as dt
import json
import os
import re
import sys

import requests

FW = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(FW, "..", ".."))
sys.path.insert(0, FW)
sys.path.insert(0, ROOT)

import forward_log as F  # noqa: E402
import gist_io  # noqa: E402

REPORT_DIR = os.path.join(ROOT, "reports", "forward")
WEEK_MS = 7 * F.DAY


def pct(x):
    return "-" if x is None else f"{x * 100:.0f}%"


def table(rows):
    """rows: [(label, stats)] -> markdown table."""
    out = ["| group | n | worse than market | squeeze >+30% | hit (worse, no squeeze) | mean ex30 |",
           "|---|---:|---:|---:|---:|---:|"]
    for label, s in rows:
        if not s["n"]:
            out.append(f"| {label} | 0 | - | - | - | - |")
        else:
            out.append(f"| {label} | {s['n']} | {pct(s['worse'])} | {pct(s['squeeze'])} | {pct(s['hit'])} | "
                       f"{s['mean_ex30'] * 100:+.1f}% |")
    return out


def forward_section(log, now_ms):
    entries = log.get("entries", [])
    new = [e for e in entries if now_ms - e.get("logged_at", 0) < WEEK_MS]
    res_week = [e for e in entries if e.get("resolved") and now_ms - e.get("resolved_at", 0) < WEEK_MS]
    res = [e for e in entries if e.get("resolved")]
    nu = [e for e in res if e.get("dxy_regime") == "not_up"]
    nu_rule = sum(e["age_flag"] is True for e in nu)
    nu_other = len(nu) - nu_rule
    lines = ["## 1. Forward test: stalled signals (Bitget perps)",
             f"- Freeze day: {F.FREEZE_DAY.date()}. Logged signals: **{len(entries)}** "
             f"(new this week: {len(new)}). Resolved after 30 days: **{len(res)}** (this week: {len(res_week)}).",
             f"- Progress to a PREREG decision ('USD not up', need {F.MIN_N} per group): "
             f"rule {nu_rule}/{F.MIN_N}, other {nu_other}/{F.MIN_N}. {pace_line(entries, now_ms)}",
             "- worse = ex30 < 0 (worse than the liquid-perp median); squeeze = ret30 > +30%; "
             "hit = worse and no squeeze. Compare each group with the base rate, not with 50%.", ""]
    for title, rows in F.groups(entries):
        lines.append(f"**{title}**")
        lines += table([(label, F.stats(g)) for label, g in rows])
        lines.append("")
    if new:
        lines.append("**New signals this week**")
        lines.append("| date | coin | age (days) | rule | USD | funding7 | spot/perp |")
        lines.append("|---|---|---:|---|---|---:|---:|")
        for e in sorted(new, key=lambda x: x["signal_t"]):
            f7 = "-" if e.get("funding7") is None else f"{e['funding7'] * 100:.4f}%"
            ss = "-" if e.get("spot_share") is None else f"{e['spot_share']:.2f}x"
            lines.append(f"| {e['signal_date']} | {e['sym']} | {e['age_days']:.0f} | "
                         f"{'yes' if e['age_flag'] else 'no'} | {e.get('dxy_regime') or '-'} | {f7} | {ss} |")
        lines.append("")
    lines += paper_lines(entries)
    lines.append("Decision rules (fixed before the freeze): PREREG_macro.md decides the macro split "
                 "(sign of the mean ex30 gap in 'USD not up', >= 60 per group). Section G covers the age rule "
                 "overall (median gap < 0 and lower squeeze share). The funding rows are a shadow test only.")
    return lines, {"entries": len(entries), "new": len(new), "res": len(res), "res_week": len(res_week),
                   "nu_rule": nu_rule, "nu_other": nu_other, "base": F.stats(entries)}


def pace_line(entries, now_ms):
    """Expected date of the PREREG decision from the logging rate so far (logged, not yet resolved)."""
    days = (now_ms - F.FREEZE_MS) / F.DAY
    nu = [e for e in entries if e.get("dxy_regime") == "not_up"]
    counts = [sum(e["age_flag"] is True for e in nu), sum(e["age_flag"] is not True for e in nu)]
    if days < 7 or min(counts) == 0:
        return "Expected decision date: not enough data yet (needs a week of logging with both groups)."
    need = max((F.MIN_N - c) / (c / days) for c in counts)
    eta = dt.datetime.fromtimestamp((now_ms + (max(need, 0) + 30) * F.DAY) / 1000, dt.timezone.utc)
    return f"Expected decision date at this pace: ~{eta.date()} (60 logged per group + 30 days to resolve)."


def paper_lines(entries):
    """Paper-trade shadow of the one backtest-passed rule (stalled, spot <= 2.3x, stop +25%, TP -30%, 30d)."""
    out = ["**Paper trade shadow (rule that passed the trade backtest; decides nothing)**",
           f"Short at next day's open, stop +{F.PAPER['stop']*100:.0f}%, take profit -{F.PAPER['tp']*100:.0f}%, "
           f"exit day {F.PAPER['hold']}, costs and Bitget funding included. Backtest OOS mean "
           f"{F.PAPER_BT_OOS*100:+.1f}% per trade.",
           "| group | n | win | mean net | median net | stopped |", "|---|---:|---:|---:|---:|---:|"]
    live = lambda e: e.get("spot_share") is not None and 0 < e["spot_share"] <= F.PAPER_SPOT_MAX
    for label, g in (("spot <= 2.3x (the live list, the tested rule)", [e for e in entries if live(e)]),
                     ("other stalled (not traded)", [e for e in entries if not live(e)])):
        v = [e["paper"] for e in g if e.get("paper")]
        if not v:
            out.append(f"| {label} | 0 | - | - | - | - |")
            continue
        nets = sorted(x["net"] for x in v)
        out.append(f"| {label} | {len(v)} | {pct(sum(x > 0 for x in nets) / len(v))} | "
                   f"{sum(nets) / len(v) * 100:+.1f}% | {nets[len(v) // 2] * 100:+.1f}% | "
                   f"{pct(sum(x['why'] == 'stop' for x in v) / len(v))} |")
    out.append("")
    return out


def zone_lines(log):
    """Shadow of the best-ranked sell-limit zone per list vs the market entry, on the same signals."""
    out = ["**Entry-zone shadow (best-ranked zone in entry_bt.py; none passed, decides nothing)**",
           "Sell limit at the signal close x mult, valid 7 days; no fill counts 0. Backtest HOLD per signal: "
           "stalled zone +3.6% vs market +6.4%; exhausted zone -1.9% vs market -2.2%.",
           "| list | zone | n | fill rate | zone per signal | market entry, same signals |", "|---|---|---:|---:|---:|---:|"]
    live = lambda e: e.get("spot_share") is not None and 0 < e["spot_share"] <= F.PAPER_SPOT_MAX
    for kind, g in (("stalled spot <= 2.3x", [e for e in log.get("entries", []) if live(e)]),
                    ("exhausted", log.get("exhausted", []))):
        v = [e for e in g if e.get("zone")]
        mult = F.ZONE["stalled" if kind.startswith("stalled") else "exhausted"]
        if not v:
            out.append(f"| {kind} | x{mult} | 0 | - | - | - |")
            continue
        fill = sum(e["zone"]["why"] != "nofill" for e in v) / len(v)
        zm = sum(e["zone"]["net"] for e in v) / len(v)
        pm = [e["paper"]["net"] for e in v if e.get("paper")]
        out.append(f"| {kind} | x{mult} | {len(v)} | {pct(fill)} | {zm * 100:+.1f}% | "
                   f"{(sum(pm) / len(pm) * 100):+.1f}% |" if pm else f"| {kind} | x{mult} | {len(v)} | {pct(fill)} | "
                   f"{zm * 100:+.1f}% | - |")
    return out + [""]


def exhausted_section(log):
    ex = log.get("exhausted", [])
    res = [e for e in ex if e.get("resolved")]
    lines = ["**Exhausted signals (descriptive group, added 2026-12-04)**",
             f"Logged: {len(ex)}; resolved: {len(res)}. The trade backtest found NO profitable short rule for this "
             "list (it falls more often than the market but squeezes hit the stops), so it is tracked, not traded."]
    lines += table([("all exhausted", F.stats(ex)),
                    ("spot <= 2.3x", F.stats([e for e in ex if e.get("spot_share") and e["spot_share"] <= 2.3]))])
    return lines + [""]


def fade_section(state):
    lines = ["## 2. Live Fade Watch scorecard (fade_monitor.json)"]
    if not state:
        return lines + ["- Fade Watch state not readable.", ""], None
    rows = state.get("results", []) + list(state.get("flags", {}).values())
    # bench "index" = older flags measured with the chained 24h index from the signal-day close (not
    # comparable with the backtest); everything else is measured from the next day's open vs the
    # liquid-perp median over the same window, like the backtest
    old = lambda r: r.get("bench") == "index"
    out = []
    for kind in ("exhausted", "stalled"):
        for star, method in ((None, "new"), (True, "new"), (None, "old")):
            g = [r for r in rows if r.get("kind") == kind and (star is None or r.get("star"))
                 and old(r) == (method == "old")]
            if method == "old" and not g:
                continue
            label = f"{kind}{' ⭐' if star else ''}{' (วิธีเก่า)' if method == 'old' else ''}"
            cells = []
            for h in (14, 30, 60):
                v = [r[f"ex{h}"] for r in g if r.get(f"ex{h}") is not None]
                cells.append(f"{pct(sum(x < 0 for x in v) / len(v))} (n={len(v)})" if v else "-")
            nh = [r for r in g if "newhigh" in r]
            out.append(f"| {label} | {len(g)} | {cells[0]} | {cells[1]} | {cells[2]} | "
                       f"{pct(sum(bool(r['newhigh']) for r in nh) / len(nh)) if nh else '-'} |")
    lines += ["| list | flags | worse than market 14d | 30d | 60d | made a new high |",
              "|---|---:|---:|---:|---:|---:|"] + out
    lines += ["- Rows marked (วิธีเก่า) were measured from the signal-day close with a chained 24h market index; "
              "the other rows are measured like the backtest (next day's open vs the liquid-perp median).", ""]
    return lines, len(rows)


def alert_section(meta):
    lines = ["## 3. Flash alerts (alert tracker)"]
    book = (meta or {}).get("alert_track") or {}
    rows = book.get("results", []) + book.get("open", [])
    if not rows:
        return lines + ["- No alerts tracked yet.", ""], 0
    import alert_tracker  # repo root; pure functions only
    text = alert_tracker.format_summary(meta) or ""
    text = re.sub(r"<[^>]+>", "", text)
    held = sum(1 for r in rows if r.get("pts") is None or r["pts"] < 3)
    lines.append(f"- Alerts tracked: {len(rows)}; without a score or below the cut (not pushed): {held}.")
    lines.append("- Note: the Bitget 3/3 score fell 72h later 67% of the time vs 52-56% for any hour on Bitget data, "
                 "but missed the pre-set n >= 200 in the oldest period (combine_track1_bitget_results.txt), "
                 "so this live scorecard is what confirms or rejects it.")
    lines += [f"- {ln}" for ln in text.splitlines() if ln.strip()]
    lines.append("")
    return lines, len(rows)


def build(log, fade_state, meta, today):
    now_ms = int(dt.datetime.now(dt.timezone.utc).timestamp() * 1000)
    f_lines, k = forward_section(log, now_ms)
    s_lines, _ = fade_section(fade_state)
    a_lines, n_alerts = alert_section(meta)
    md = [f"# Weekly forward review {today}", ""] + f_lines + [""] + exhausted_section(log) + zone_lines(log) + s_lines + a_lines
    b = k["base"]
    base = (f"worse {pct(b['worse'])} · squeeze {pct(b['squeeze'])} · hit {pct(b['hit'])}" if b["n"] else "ยังไม่มีผล")
    short = [f"📒 <b>Weekly forward review {today}</b>",
             f"สัญญาณ stalled ที่บันทึก: {k['entries']} (ใหม่สัปดาห์นี้ {k['new']})",
             f"ครบ 30 วันแล้ว: {k['res']} (สัปดาห์นี้ {k['res_week']})",
             f"ภาพรวมที่ครบแล้ว: {base}",
             f"ความคืบหน้า PREREG (USD not up): rule {k['nu_rule']}/{F.MIN_N} · other {k['nu_other']}/{F.MIN_N}",
             f"Flash alert ที่ติดตาม: {n_alerts}"]
    return "\n".join(md) + "\n", short


def send_telegram(text):
    token = os.environ.get("BINANCE_TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("BINANCE_TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("[weekly] no Telegram credentials; message not sent")
        return
    r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat, "text": text, "parse_mode": "HTML",
                            "disable_web_page_preview": True}, timeout=20)
    print(f"[weekly] Telegram HTTP {r.status_code}")


def main():
    today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    if "--local" in sys.argv:
        md, short = build(F.load_log(), None, None, today)
        print(md)
        print("\n".join(short))
        return
    if not gist_io.available():
        raise SystemExit("weekly.py needs GIST_ID and GH_PAT (or --local)")
    files = gist_io.read([F.GIST_LOG, "fade_monitor.json", "watchlist.json"])
    log = json.loads(files[F.GIST_LOG]) if files[F.GIST_LOG] else {"entries": []}
    fade_state = json.loads(files["fade_monitor.json"]) if files["fade_monitor.json"] else None
    meta = (json.loads(files["watchlist.json"]) or {}).get("_metadata") if files["watchlist.json"] else None
    md, short = build(log, fade_state, meta, today)
    os.makedirs(REPORT_DIR, exist_ok=True)
    path = os.path.join(REPORT_DIR, f"{today}.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write(md)
    print(f"[weekly] wrote {path}")
    server, repo = os.environ.get("GITHUB_SERVER_URL"), os.environ.get("GITHUB_REPOSITORY")
    if server and repo:
        short.append(f'📄 <a href="{server}/{repo}/blob/master/reports/forward/{today}.md">รายงานเต็ม</a>')
    send_telegram("\n".join(short))


if __name__ == "__main__":
    main()
