# Stockiya — Install

**3 commands. ~5 minutes. Windows steps shown; macOS/Linux equivalent in parens.**

## Prerequisites
- **Python 3.12** ([download](https://www.python.org/downloads/release/python-3128/)) — tick *"Add Python to PATH"*.
  - 3.13 also works but may hit `pyproject.toml` build errors; 3.12 has pre-built wheels for every dep.
- **Node.js 18+ LTS** ([download](https://nodejs.org/))

## Install

```powershell
git clone https://github.com/tkandhati/Stockiya.git
cd Stockiya
.\setup.bat        # one click; installs venv + npm + creates backend\.env
```

(macOS/Linux: run the equivalent commands in `setup.bat` line-by-line — venv, `pip install -r backend/requirements.txt`, `npm --prefix frontend install`, `cp backend/.env.example backend/.env`.)

## Run

```powershell
.\start.bat        # opens backend:8000, frontend:5173, browser
.\stop.bat         # closes everything
```

Or manually (two terminals):
```powershell
backend\.venv\Scripts\python -m uvicorn middleware.main:app --port 8000
cd frontend ; npm run dev
```

Browser: <http://localhost:5173>

## Configure — first-run data path (REQUIRED)

**This is the #1 gotcha.** With no `backend\.env`, or with the wrong
`DATA_SOURCE`, every ticker fails at `[I] Ingest` and you get zero picks
with a wall of `FileNotFoundError` in the log. Pick exactly ONE of:

| Situation | Set in `backend\.env` |
|---|---|
| **Recommended** — India-native NSE EOD (no Yahoo 429s; turn-key download → pivot → erase) | `DATA_SOURCE=bhavcopy` *(default — auto-downloads missing daily NSE bhavcopy files into `data/ohlcv/` and erases raw dumps)* |
| First-run smoke test (synthetic prices, UI verification only) | `DEMO_MODE=1` |
| Legacy live Yahoo Finance (rate-limited; install `curl_cffi` recommended) | `DATA_SOURCE=yahoo` |
| Air-gapped / pre-populated local CSV cache (disable auto-download) | `DATA_SOURCE=bhavcopy`<br>`STOCKYA_BHAVCOPY_AUTO=0`<br>`STOCKYA_OHLCV_DIR=<abs path to <SYMBOL>.NS.csv files>` |

Diagnose NSE bhavcopy connectivity or inspect the archive policy anytime:
```powershell
backend\.venv\Scripts\python.exe -m backend.bhavcopy_fetch selftest
backend\.venv\Scripts\python.exe -m backend.data_archive describe
```

Full knob list (see `backend/.env.example` for every optional tuning flag):

| Var | Default | What it does |
|---|---|---|
| `DEMO_MODE` | `0` | `1` = synthetic data. Takes precedence over `DATA_SOURCE`. **UI only, do not trade.** |
| `DATA_SOURCE` | `bhavcopy` | `bhavcopy` = turn-key NSE EOD (recommended; zero Yahoo 429s); `yahoo` = legacy live yfinance |
| `STOCKYA_OHLCV_DIR` | `data/ohlcv` | Directory for rolling per-symbol OHLCV CSVs maintained by `bhavcopy_fetch.py` |
| `STOCKYA_BHAVCOPY_AUTO` | `1` | `1` = auto-download missing daily NSE bhavcopy files, pivot `VOLUME_UNIVERSE`, emit `MTO_*.DAT` delivery files, fetch bulk/block deals, and erase raw dumps. `0` = manage cache yourself. |
| `STOCKYA_BHAVCOPY_WIPE` | `0` | `1` = also erase per-symbol CSVs after each run (zero disk footprint; re-downloads full lookback every run) |
| `STOCKYA_UNIVERSE` | `niftytotal` | Controls independent discovery scanners such as Price Trend: `nifty50` / `nifty100` / `nifty200` / `nifty300` / `nifty500` / `niftytotal` / `custom`. Does **not** change the volume strategy, which reads top 350 from `config/universe_custom.txt` (cleaned in-code `NIFTY_300` fallback if empty). |
| `STOCKYA_UNIVERSE_LIMIT` | `350` | Max symbols scanned by the volume strategy from `config/universe_custom.txt` (`0` = all). |
| `STOCKYA_CATCHUP_MAX_DAYS` | `1` | Max missing days backfilled on server startup (`1` = today only, prevents slow startup backfill storms). |
| `STOCKYA_PROFILE_KEEP_DAYS` | `90` | Rolling trading days kept per stock in `data/profiles/<SYMBOL>.jsonl` (~12 MB total forever). |
| `STOCKYA_ARCHIVE_LOGS_DAYS` | `14` | Days to keep daily refresh logs (`data/logs/run_<YYYY-MM-DD>.log`) before auto-pruning. |
| `STOCKYA_ACCOUNT_VALUE` | `100000` | Capital used by `[PS] Position Sizer` for share-count math |
| `STOCKYA_DISTRIBUTION_TIER_GUARD` | `1` | `1` = a `confirmed` pick carrying an honest VPA distribution warning (≥3 distribution days/15, OBV hemorrhaging, or weak/churn delivery) is held to `lead_watch` — visible & ranked, never stamped enter-today. `0` = monitoring-only. |
| `STOCKYA_BUY_READINESS` | `1` | `1` = attach sequential 5-filter BUY-readiness verdict (`buy` / `watch` / `avoid`) from `backend/buy_readiness.py`. `0` = disable. |
| `STOCKYA_PULLBACK_SETUPS` | `1` | `1` = render Section 2 tiled monitoring dashboard & pullback re-entry setups over recent open picks. `0` = disable. |
| `STOCKYA_YF_SKIP_DELISTED` | `1` | *(Yahoo only)* `1` = persistent negative cache (`data/yf_cache/_delisted.json`, TTL 30d) so dead/renamed symbols short-circuit without retrying. |
| `STOCKYA_YF_RESWEEP` | `1` | *(Yahoo only)* `1` = Phase 1.5 single-threaded cooldown re-sweep for symbols dropped by 429 during the main fan-out. |

Composite threshold `τ` and per-stage weights `wᵢ` live in
`config\stage_weights.json`, not `.env`. `scripts/tune_weights.py` updates them.

No LLM key needed. The pipeline is deterministic, volume-only.

## Common failures

| Error | Fix |
|---|---|
| Every ticker logs `FileNotFoundError` / `DATA SOURCE MISCONFIGURED` | Check `backend\.env` — set `DATA_SOURCE=bhavcopy` (recommended) or `DEMO_MODE=1`. Run `backend\.venv\Scripts\python.exe -m backend.bhavcopy_fetch selftest` to verify NSE connectivity. |
| `Building wheel for X (pyproject.toml)` then fails | You're on Python 3.13+. Install Python 3.12, delete `backend\.venv`, re-run `setup.bat`. |
| `port 8000 already in use` | `stop.bat` first (or kill the leftover `python.exe` listening on 8000) |
| `SSL: CERTIFICATE_VERIFY_FAILED` | Corporate proxy — `pip install pip-system-certs` then retry |
| Frontend shows 500 on `/api/picks` | Backend hasn't finished first fetch — check `data/logs/run_<YYYY-MM-DD>.log` or `data/logs/middleware.log` |
| `0 picks` shown, log looks healthy | Legit outcome — nothing cleared composite threshold today. Check the 30-day high-demand watch in `data/summaries/summary_<YYYY-MM-DD>.md`. |

## Where things live

```
backend/pipeline.py        ← shared StageResult contract
backend/orchestrator.py    ← run_universe() — the entry point
backend/stock_profile.py   ← per-stock rolling volume profile (350 files, 90d cap)
backend/run_logger.py      ← per-day refresh log + step progress tracker
backend/bhavcopy_fetch.py  ← turn-key NSE EOD download → pivot → erase
backend/data_archive.py    ← central retention / archive / purge policy
backend/stages/            ← one file per pipeline stage (swap any independently)

data/logs/run_<date>.log   ← daily step-by-step refresh log (14d retention)
data/profiles/<SYM>.jsonl  ← 1 rolling volume profile per stock (90d cap)
data/summaries/summary_<date>.md ← daily funnel + top-10 30-day demand watch
data/picks_<date>.json     ← today's picks (consumed by middleware)
data/portfolio.csv         ← every pick ever surfaced
data/traces/outcomes.jsonl ← T+30 / T+90 / T+180 outcomes
```

## See also
- `README.md` — full project tour, pipeline diagram
- `PRINCIPLES.md` — the volume-investing rules the pipeline enforces
- `WEEKLY_TRACKING.md` — what to monitor on a weekly / bi-weekly cadence

## Disclaimer
Educational use only. Picks are algorithmic, **not financial advice**. Paper-trade the first 10–15 picks before deploying real capital.
