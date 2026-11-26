# Stockiya

> **Don't invent. Follow the institutions. Enter early, exit early — on volume alone.**

Local web app that surfaces up to **3–5 Indian NSE stock picks per day** (top **350** liquid NSE names from `config/universe_custom.txt` via `STOCKYA_UNIVERSE_LIMIT=350`; cleaned in-code `NIFTY_300` fallback) to identify **institutional volume accumulation with high near-term (30-day) demand potential**. Deterministic, volume-only, no LLM, bounded disk footprint, RL-ready.

> **Honest holding-time expectation.** T1 (+8%) is expected around day 21 (~3 weeks) for a working setup. Median full lifecycle is 3-5 weeks to T1, then 1-3 more months to T2 or exit. Day-180 is the outer hard cap (not a target). Losers exit inside 1-15 sessions on stop or trajectory flip.

> Educational use only. **Not financial advice.**

---

## What it does

1. **Screens the configured NSE volume universe** (`config/universe_custom.txt`, ~450 top-by-market-cap names; cleaned in-code `NIFTY_300` fallback) using turn-key India-native **NSE bhavcopy** data (`DATA_SOURCE=bhavcopy`, default — downloads only missing daily files, pivots to a rolling per-symbol cache, emits delivery `MTO_*.DAT`, and erases bulky raw dumps; zero Yahoo 429s). Legacy `DATA_SOURCE=yahoo` and offline `DEMO_MODE=1` are also supported.
2. **Enforces hard distribution & safety gates** — `[HR]` Hard Rejects, `[LTV]` Long-Term Distribution Veto (OBV-90d < 0, with early-coil carve-out), and `[DV]` Distribution Veto (`block` mode — rejects weak-close spikes, gap-up bull traps, and distribution-day clusters).
3. **Scores accumulation + breakout structure** via the v3 soft-gate composite (`[ACS]`, `[AC]`, `[LT]`, `[CS]`, `[VD]`, `[BR]`) and attaches a sequential **5-filter Buy-Readiness verdict** (`buy` / `watch` / `avoid`) so weak flow or missing triggers are never disguised by a high composite average.
4. **Renders a focused Two-Section UI** (`/` + `/stock/:symbol` drill-down):
   - **Section 1 — Top picks (by volume)**: 0–5 setups with entry, ATR-adaptive stop, 1R / 2R target ladder, day-45 / 90 / 180 milestones, readiness badge, and an auditable point-by-point volume checklist.
   - **Section 2 — Recent-picks monitoring dashboard**: tiled leaderboards over the last 45–60 days of open picks (top 5 by relative volume over 15/30/45/60 sessions, top 5 by delivery %, accumulation/repeat tiles, plus pullback re-entry setups).
   *(Additional pages — My Positions, Price Trend, Backtest, Data Health — remain on disk and are reversible in `frontend/src/App.tsx`.)*
5. **Logs explicit coverage & retention** — every run prints a per-reason `NOT ANALYZED` roll-up and enforces a central archive/retention policy (`backend/data_archive.py`).
6. **Every stock maintains a bounded rolling profile** at `data/profiles/<SYMBOL>.jsonl` (1 file per stock, 90 trading days max, ~12 MB total forever) feeding a daily **30-day high-demand watch** in `data/summaries/summary_<date>.md` and `T+30 / T+90 / T+180` outcomes in `data/traces/outcomes.jsonl`.

Read [PRINCIPLES.md](./PRINCIPLES.md) for the investing rule-set.
Read [ARCHITECTURE.md](./ARCHITECTURE.md) §0-§0.3 for the current-spine walkthrough.

---

## Price Trend tab (separate price-only feature)

The **Price Trend** tab is independent from the volume strategy. It ranks
stocks that are approaching a 55-day price pivot using only price structure:
trend alignment, range compression, higher lows, ATR, and distance to
resistance. `backend/price_trend/scanner.py` deliberately selects only
`High`, `Low`, and `Close`; the existing volume pipeline is not called or
modified.

### Check one specific stock

Use **Price Trend → Check one stock** to run a ticker through the same existing
price-trend scanner without requiring it to be in the configured Nifty/custom
universe.

1. Enter a symbol such as `TATAPOWER`, `TATAPOWER.NS`, or `AAPL`.
2. Bare symbols are tried as NSE first (`.NS`), then as the literal/global
   ticker. Symbols that already include an exchange suffix are used as entered.
3. If the stock matches the current setup, the page shows the same detailed
   price-trend card used by the ranked scan.
4. If price history exists but the stock does not match, the page reports that
   it does not currently meet the existing criteria. Scanner thresholds are not
   relaxed for manual lookups.

Data availability follows `backend/fetch.py`: demo fixtures when
`DEMO_MODE=1`, Yahoo when `DATA_SOURCE=yahoo`, or the local bhavcopy cache when
`DATA_SOURCE=bhavcopy`.

---

## Architecture — pipeline of swappable stages

**Live spine: v3 soft-gate composite + hard distribution vetoes (`[LTV]`, `[DV]`).**

```
                       ┌─ rejected ─► trace log ─► RL replay buffer
                       │
[U] Universe ─► [I] Ingest ─► [HR] Hard Rejects ─►     ← hard gates: short-circuit
    ▲                                                    (I has finalized-bar
    │  drops NaN OHLC / zero-vol /                        hygiene; NOT ANALYZED
    │  partial-session bars                               roll-up logged)
[ACS] Accum-Screen ─► [AC] Accumulation ─► [LTV] Long-Term Dist Veto (hard gate, early-coil carve-out) ─►
[LT] Long-Term ─► [CS] Consolidation ─► [VD] Volume/Div ─► [BR] Breakout ─►
[DV] Distribution Veto (block mode — hard gate since 2026-09-02)
                                                          ↓
                            S = Σ wᵢ · mᵢ                composite score
                            ↓
                            filter: S ≥ COMPOSITE_TAU
                            ↓
[RK] Rank ─► quality guards (ATR ≤ 3.0% + confirmed accumulation + exclude late/missed + day-0 exit coherence)
                            │   └─ if 0 confirmed: 1 watch-grade pre-breakout LEAD
                            │        (τ relaxed; ATR + accumulation + coherence kept)
                            ↓
            [PS] Position Size ─► [H] Hypothesis+Exit ─► [R] Render ─► UI (Section 1 + Section 2)
                                    │                     (attaches buy_readiness,
                                    │              accumulation_assessment, section2_dashboard)
                                                                              │
                                                                     └─► [O] Outcome
                                                                           horizon_days + T+90 / T+180
                                                                           feeds tuner
```

Every stage = one file in `backend/stages/` with the same `run(ctx) -> StageResult` signature. **Replace any file to swap that stage's logic; nothing else changes.**

Weights (`wᵢ`) and threshold (`COMPOSITE_TAU`) live in `config/stage_weights.json`. `scripts/tune_weights.py` updates them monthly via a **champion-challenger ratchet** — the file is only overwritten if a candidate strictly beats the current champion's replay metric. Accuracy cannot regress.

**Target spine (next milestone, docs describe this as the design goal):**
`[U] → [I] → [HR] → [WY] Wyckoff Phase → [VSA] Bar Confirmation → [AVWAP] Anchored-VWAP → [RK]`
plus a daily `[EX] Exit-watch` on held picks. See AGENT_HANDOFF.md for the wire-up plan.

Two hard gates ([HR], [VSA]) and two scored stages ([WY], [AVWAP]) feed the ranker:

| Stage | Type | Role |
|---|---|---|
| [HR] Hard Rejects | gate | Parabolic / extended / SEBI / promoter-pledge — never override |
| [WY] Wyckoff Phase | scored 0-1 | Confidence that the ticker is in Phase C (spring) or Phase D (SOS) |
| [VSA] Bar Confirmation | trigger | Today: SOS bar OR pocket-pivot OR no-supply test |
| [AVWAP] VWAP Hold | scored 0-1 | Fraction of last 20 bars closing above the anchored VWAP from the base low |
| [RK] Rank | — | `wy_score + avwap_score + vsa_margin + 0.5 × bonus_count`, sort desc |
| [EX] Exit-watch | daily | OBV divergence / churning / dist-days / AVWAP break / climax reversal |

No weighted composites. No "must clear all five." The scored stages are continuous so a strong setup with one soft leg still qualifies.

---

## The volume vocabulary

All math is pure and lives in `backend/indicators.py` (primitive functions) with legacy engine helpers still in `backend/volume_signals.py`. Stages import — nothing recomputes.

### Five primitives the whole spine is built on
- **OBV slope** (Granville) — normalized regression slope of On-Balance Volume
- **ADI slope** (Chaikin Accumulation/Distribution Line) — money-flow-weighted volume
- **Anchored VWAP** — `Σ(price × vol) / Σ(vol)` from an anchor date; institutional cost-basis line
- **ADV(N) / volume ratio** — today's volume vs 50-day average, ATR-normalized
- **ATR20 %** — 20-bar average true range as % of close; the volatility clock that normalizes every threshold

### Wyckoff-phase inputs ([WY])
- Range % of last N bars (coil detector)
- Volume-dryness ratio (recent vol vs prior vol)
- ADI positive divergence (rising ADI while price flat = quiet buying)
- Position vs 150d MA (Phase C-vs-D discriminator)

### VSA trigger inputs ([VSA])
- Sign-of-Strength bar: close > 20d high, vol ≥ 1.5×–2× ADV50 (regime-adaptive), upper-third close
- Pocket pivot (Kacher/Morales): today up-day, today vol > max down-day vol in prior 10
- No-supply test: down-day inside base low on vol < 60 % of prior 10-day avg

### Ranking bonuses ([RK])
- 50d > 150d > 200d MA stack
- OBV-90d slope ≥ +5 %
- Chaikin Money Flow (60d) ≥ +0.15
- NSE block + bulk deal 30d net-buy ratio
- Sector-relative volume today vs sector median
- Top-30 relative-strength rank vs the scan universe

### Exit-watch inputs ([EX])
- OBV-20d negative divergence at fresh price high
- Churning bar (top-20 % vol × bottom-20 % spread × close near open)
- Distribution-day count over 15 sessions
- Anchored-VWAP breakdown (two consecutive closes below)
- Climax volume + reversal candle

---

## Layout

```
backend/
├── pipeline.py             ← StageResult contract + run_pipeline()
├── orchestrator.py         ← run_universe() — entry point
├── stages/                 ← one file per stage (the swap points)
│   ├── universe.py    [U]      gate — scan-universe membership
│   ├── ingest.py      [I]      gate — 180 bars + as-of slice
│   ├── hard_rejects.py [HR]    gate — parabolic / extended / SEBI / pledge
│   ├── wyckoff.py     [WY]     scored — Phase C / Phase D confidence  *(new, in-progress)*
│   ├── vsa.py         [VSA]    trigger — SOS / pocket-pivot / no-supply *(new, in-progress)*
│   ├── avwap.py       [AVWAP]  scored — anchored-VWAP hold             *(new, in-progress)*
│   ├── lt_distribution_veto.py [LTV] hard gate — OBV-90d < 0 veto (early-coil carve-out)
│   ├── distribution_veto.py [DV] anti-trick hygiene (block mode active since 2026-09-02)
│   ├── rank.py        [RK]     confirmation-strength ranker + bonuses + quality guards
│   ├── hypothesis.py  [H]      entry / ATR-stop / 1R / 2R / exits + accumulation_assessment envelope + entry_stage + date_labels
│   ├── render.py      [R]      writes data/picks_<date>.json (schema v8)
│   ├── exit_watch.py  [EX]     daily volume-based early-exit scan       *(new, in-progress)*
│   └── outcome.py     [O]      pick horizon_days + T+90 / T+180 outcome — label schema v2 (mtm + realized + is_open)
│
├── stock_profile.py            per-stock rolling volume profile (1 file/stock, 90d cap) + 30d demand scorer *(2026-11-26)*
├── run_logger.py               per-day refresh log (data/logs/run_<date>.log) + 7-step progress tracker     *(2026-11-26)*
├── bhavcopy_fetch.py           turn-key NSE EOD download → pivot → erase cycle + MTO_*.DAT emission  *(2026-10-02)*
├── data_archive.py             central retention / archive / purge policy for all data files          *(2026-10-02)*
├── section2_dashboard.py       Section 2 tiled monitoring leaderboards over recent-picks cohort       *(2026-10-02)*
├── pullback_setups.py          11-rule impulse → VDU pullback → breakout setups on prior open picks   *(2026-09-19)*
├── buy_readiness.py            sequential 5-filter BUY-readiness verdict (buy / watch / avoid)        *(2026-09-08)*
├── tuning_log.py               diagnostic tuning-log generator                                        *(2026-09-13)*
├── yf_session.py               throttled Yahoo adapter + curl_cffi + persistent delisted cache        *(hardened 2026-10-08)*
├── action_labels.py            9-state advisory ladder (MAINTAIN / MONITOR / REVIEW / EXTEND / TAKE_PROFIT / EXIT_*)
├── entry_stage_label.py        11-state pre/at/post-breakout ladder
├── sliding_window_learn.py     event-driven CC trigger every 5 T+90 outcomes
├── positions_view.py           list_active_positions + _action_for (priority-corrected)
│
│   Active v3 stages:
│   ├── accum_screen.py, accumulation.py, lt_flow.py, consolidation.py, volume.py, breakout.py
├── signals/                ← facade over volume_signals.py
├── volume_signals.py       ← all indicator math (one engine)
├── block_deals.py          ← NSE block/bulk CSV downloader + 30d aggregator (+ rolling 7d-vs-30d trend)
├── delivery.py             ← NSE MTO delivery-% reader + best-effort fetcher + rolling 5d/20d
├── reasoning_points.py     ← builds the pick "reasoning checklist" steps (incl. always-visible delivery load status)
├── universe.py             ← VOLUME_UNIVERSE from config/universe_custom.txt (~450; NIFTY_300 fallback) + dead-ticker cleanup
├── yahoo.py, fetch.py      ← data source adapters (bhavcopy default, yahoo legacy)
├── demo_data.py            ← DEMO_MODE=1 synthetic OHLCV
├── nightly.py, weekly.py   ← cron entry points
├── catchup.py              ← self-heal on middleware boot
└── portfolio.py            ← pick ledger + weekly close ledger

middleware/
├── main.py                 ← FastAPI app (/api/health, /api/picks, /api/stock/{symbol})
├── picks.py                ← thin: read picks_<date>.json or call run_universe()
├── schemas.py              ← Pydantic DTOs
└── picks_cache.py          ← file-based daily cache

frontend/
└── src/                    ← Vite + React + TypeScript + Tailwind

data/
├── logs/                     ← daily step-by-step refresh logs (run_<date>.log, 14d cap) + rotating middleware.log
├── profiles/                 ← 1 rolling volume profile per stock (<SYMBOL>.jsonl, 90d cap, ~12 MB total)
├── summaries/                ← compact daily funnel + top-10 30-day demand watch (summary_<date>.md, 30d→archive→120d purge)
├── picks_<YYYY-MM-DD>.json   ← today's picks (served to UI; 60d→archive→180d purge)
├── traces/
│   └── outcomes.jsonl        ← T+30 / T+90 / T+180 realized returns (protected)
├── deals/                    ← cached NSE block + bulk deal CSVs
├── delivery/                 ← NSE MTO delivery-% files (generated from bhavcopy; 45d cap)
├── portfolio.csv             ← every pick the engine ever surfaced (protected)
└── portfolio_weekly.csv      ← Friday closes for open picks

test_data/                  ← manual drop-zone for NSE historical CSVs (offline testing)
└── <SYMBOL>.csv            ← raw NSE export (DATE, SERIES, OPEN, HIGH, LOW, …) — see test_data/README.md
```

> **Offline testing:** live Yahoo/NSE fetches are blocked by the corporate firewall,
> so any pipeline test runs against CSVs the user pastes into
> [`test_data/`](./test_data/README.md). No synthetic data is generated — if a
> ticker's CSV is missing, the test asks the user to paste it first.

---

## HTTP API

| Endpoint | Returns |
|---|---|
| `GET /api/health` | `{status, date_ist, demo_mode}` |
| `GET /api/picks` | Today's picks (served from disk; runs pipeline if file missing) |
| `POST /api/picks/refresh` | Force re-run the pipeline |
| `GET /api/stock/{symbol}` | Detail panel (volume signals, sparkline, today's pick if any) |
| `GET /api/price-trends` | Ranked price-only pre-breakout candidates |
| `GET /api/price-trends/lookup?symbol=...` | Run one arbitrary symbol through the existing price-trend scanner |

Interactive docs at <http://localhost:8000/docs> when middleware is running.

---

## Setup & run

See [INSTALL.md](./INSTALL.md) — `setup.bat` then `start.bat`. ~5 minutes.

## Operating cadence

See [WEEKLY_TRACKING.md](./WEEKLY_TRACKING.md) — what to monitor weekly, bi-weekly, and at T+90/T+180 to keep the system honest.

---

## Roadmap

| Status | Item |
|---|---|
| ✅ done | Pipeline of swappable stages |
| ✅ done | Per-ticker JSONL traces (RL dataset) |
| ✅ done | NSE block + bulk deals downloader |
| ✅ done | NSE delivery-% (MTO) best-effort auto-fetch (`fetch_and_cache_delivery`, no-op behind firewall) + load-status logging / Data Health probe + rolling 5d/20d, surfaced as a reasoning-checklist step with always-visible load status (2026-07-26) |
| ✅ done | Outcome tracker — auto-generated, wired into `nightly.py` + standalone `python -m backend.stages.outcome`. Records **every pick's own target date** *and* standard T+90/T+180; catch-up firing, as-of-target pricing, idempotent. (2026-07-24: was dead code — never called — until wired; see CHANGELOG + `backend/tests/`.) |
| ✅ done | Wyckoff-VPA spec documented (PRINCIPLES.md, ARCHITECTURE.md §0-§0.3) |
| ✅ done | v3 soft-gate composite spine (ACS + AC wired, composite `S ≥ τ`) |
| ✅ done | Champion-challenger tuner (`scripts/tune_weights.py`, monotone metric) |
| ✅ done | NIFTY 500 universe + `STOCKYA_UNIVERSE=custom` file loader |
| ✅ done | Empty-state UI collapsed to one tabbed `ClosestToFiringPanel` |
| ✅ done | Precision-first refit & distribution guards: signed-pressure primitives, ingest hygiene, `[LTV]` long-term distribution veto, `[DV]` distribution veto flipped to **`block`** (2026-09-02), `EXCLUDE_LATE_ENTRY=True`, distribution-risk tier guard (`STOCKYA_DISTRIBUTION_TIER_GUARD=1`), and sequential 5-filter `buy_readiness` verdict (`backend/buy_readiness.py`, 2026-09-08). |
| ✅ done | Balanced-holding foundation (2026-07-17): action-priority correction (stop/T2/T1 precede distribution/day_180/end_date), outcome label v2 (mtm/realized split with `is_open`), split-date advisory labels, 9-state action ladder, sliding-window trigger every 5 T+90 outcomes with auto champion-challenger invocation (`MIN_OUTCOMES_TO_TUNE=20` floor + strict-beat ratchet). |
| ✅ done | Turn-key NSE bhavcopy adapter (`backend/bhavcopy_fetch.py`, 2026-10-02): default `DATA_SOURCE=bhavcopy` downloads only missing daily files, pivots `VOLUME_UNIVERSE` to rolling per-symbol CSVs, generates `MTO_*.DAT` delivery files, pulls bulk/block deals, and erases raw dumps; central retention policy in `backend/data_archive.py`. |
| ✅ done | Two-Section Simple UI & Section 2 Tiled Dashboard (`backend/section2_dashboard.py`, `backend/pullback_setups.py`, `frontend/src/components/Section2Dashboard.tsx`, 2026-09-19 → 2026-10-02) + owner-supplied ~450-name `config/universe_custom.txt` + Yahoo persistent delisted negative cache & Phase 1.5 re-sweep + per-run `NOT ANALYZED` roll-up log (2026-10-08 → 2026-10-15). |
| ⏳ next | Wire `stages/wyckoff.py`, `vsa.py`, `avwap.py` into `PER_TICKER_CHAIN` (see AGENT_HANDOFF.md for step-by-step) |
| ⏳ next | `stages/exit_watch.py` daily scan on held picks |
| ⏳ next | ATR20-normalized thresholds + regime vol-clock in `stages/regime.py` |
| ⏳ next | Backtest v3 spine over trailing 12 months to seed champion metric |
| ⏳ next | Contextual-bandit tuner (once ~3 months of outcomes accumulated) |
| ⏳ later | Offline RL (CQL/IQL) for per-stage threshold tuning |

---

## Disclaimer

Educational. Picks are algorithmic and **not financial advice**. The pipeline has **not been backtested** on multi-year Indian data — paper-trade the first 10–15 picks before deploying real capital.
