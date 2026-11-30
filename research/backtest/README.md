# Pump-exhaustion short backtest (Binance USDT-M perpetuals, 2021–2026)

Research code behind `reports/Short เหรียญหลังปั๊ม FOMO.md`. Not trading advice; no orders are placed.

## Run
```
cd research/backtest
..\..\.venv\Scripts\python.exe download.py                 # ~30 min, resumable, writes data/ (git-ignored)
..\..\.venv\Scripts\python.exe -m unittest test_engine     # simulator sanity tests
..\..\.venv\Scripts\python.exe run.py 30 50e6 10e6         # grid: pump%, pump-day vol floor, 7d pre-pump avg floor
..\..\.venv\Scripts\python.exe waves.py 30 50e6 10e6       # multi-wave study + feature terciles
set PYTHONIOENCODING=utf-8 & ..\..\.venv\Scripts\python.exe verify.py 30   # stress tests on candidates
..\..\.venv\Scripts\python.exe daily_bt.py                 # long-horizon (daily) check
```

## Files
| File | Purpose |
|---|---|
| `download.py` | All USDT perps incl. delisted; daily klines; 1h klines + funding for every +20% event day (−3d…+12d) |
| `engine.py` | Event loader (liquidity filters), indicators, conservative short simulator (next-bar-open entry, stop-before-target, gap fills, fees+slippage, real funding), stats, bootstrap |
| `strategies.py` | Rule families: immediate, wait N days, bot_breakdown, zip_v2, wait_then_break, deep_flush (+ filters) |
| `run.py` | Grid; ranks on in-sample (<2024), reports out-of-sample (2024+) |
| `waves.py` | Counts pump waves; naive-short outcome; which features predict another wave |
| `verify.py` | Costs ×2, per-year, weekly clustering, top-5 symbol removal, loss attribution to multi-wave events, liquidation risk, concurrency |
| `*_results*.txt`, `res_*.txt`, `waves_*.txt`, `verify_*.txt` | Outputs from the 2026-11-30 run |
