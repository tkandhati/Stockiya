# Agent Handoff

Last updated: 2026-12-25 (Strong-Base v2 3m–1y Positional Momentum & Weinstein Stage-4 E3 Exit Monitor)

For proposals that have been analyzed but not shipped, see `WISHLIST.md`.
For ideas parked pending trace evidence, see `ideas.md`.
For durable evidence-graded learnings (`Concrete / Observation / To-be-watched`), see `learnings.md`.

## Latest Change (2026-12-25) — Strong-Base v2 (3m–1y Momentum) & Weinstein Stage-4 `E3` Exit Monitor (all reversible)

Owner ask: diagnose why ~80% of Aug–Sep 2026 `portfolio_weekly.csv` recommendations failed and upgrade Stockiya to catch **real 3-month to 1-year positional momentum from strong multi-month bases**. Full 82-stock autopsy + 4-year (`2022–2026`) 118-stock (`89` Top-350) out-of-time benchmark proof in `CHANGELOG.md → 2026-12-25` and `learnings.md`. Offline-verified: **346/346** backend unittest, **33/33** `scripts/test_pre_breakout_accuracy.py`, `compileall` clean, `frontend` `tsc -b && vite build` clean.

1. **Daily Strong-Base v2 + 1-year (`250d`) positional lifecycle (`backend/accumulation_watchlist.py`):**
   - `MIN_WATCH_DAYS` raised `5 → 10`; promotion now requires a clean 60-day base (`base60_depth_pct <= 28.0%`, `higher_low_60d`) and Stage-2 trend alignment (`MA50 > MA150` & `ma50_slope > 0%`), while preserving `pos52 <= 80%` (lifting it to `95%` failed OOS `2025–2026`). Reversible: `STOCKYA_STRONG_BASE_GUARD=0`.
   - Active BUYs persist up to `250d` (`+25% / +50%` milestones), using `20d` floor invalidation only for days `<= 10` (`failed_breakout`) and structural `60d` base floor (`* 0.97`) + `< MA50` flow filter + `< 0.92 * MA150` thereafter.
   - 4Y 6M proof (`n=76`): Win **`70.3% → 80.3%`**, Mean **`+11.2% → +14.9%`** (`+13.4%` excl top-1), `<=-15%` crashes **cut 72% (`9.3% → 2.6%`)**; untouched OOS `2025–2026` Win **`65.6% → 74.4%`**, Mean **`+6.3% → +8.4%`**.
2. **Weinstein Stage-4 `E3` Exit Monitor & Weekly Base-Floor Guard (`backend/weekly_accumulation.py`, `backend/orchestrator.py`):**
   - Extended Weekly horizon `26w → 52w` (`+25% / +50%` milestones). Demoted `weak_below_10wMA` / `1w_test_30wMA` to **AMBER (`weakening`)**; RED `exit_alert` fires only on `stage4_30w_rollover`, `3w_below_30w_obv_neg`, `2w_deep_below_30w`, or `stage3_dist_dump`. Reversible: `STOCKYA_STAGE4_POSITIONAL_EXIT=0` (restores legacy `E2`).
   - Added Weekly base-floor integrity `wks_above_ma30_8 >= 6` (`STOCKYA_WEEKLY_BASE_FLOOR_GUARD=0` disables) and reused `^CNX100` `index_close` in `orchestrator.py` for read-only `rs_13w` / `rs_26w` + `base12_depth_pct` / `higher_low_12w` / `off_hi52w_pct`.
   - 4Y Exit Proof vs Legacy `E2-26w`: Daily Strong-Base v2 Mean **`+7.3% → +21.5%`** (`+18.4%` excl top-1), 4Y 10-slot Port **`+69.0% → +107.7%`** (`MaxDD -13.1%`), OOS `2025–2026` Port **`+10.7% → +18.3%`**; Weekly `W-A + PP` Mean **`+7.0% → +15.3%`**, 4Y Port **`+64.8% → +83.6%`**.
3. **3m–1y Numeric Frontend Panels (`frontend/src/`):** Updated `types.ts`, `PicksPage.tsx`, `ActiveBuysPanel.tsx`, `AccumulationWatchlistPanel.tsx`, `TechnicalMetricsDrawer.tsx`, and `WeeklyAccumulationPanel.tsx` with `+25% / +50%` milestones, `60d`/`12w` base depth & HL metrics, `RS-120d`/`RS-13w/26w`, `SB:1/0` flag, and Stage-4 exit labels.

## Previous Change (2026-12-21) — Parallel Weekly Pilot (`W-A` + Weekly PP), Persistent Active BUYs, AVWAP-90 Guard & Dead-Code Pruning

See `CHANGELOG.md → 2026-12-21` and `learnings.md` for full detail: shipped Base-Low `AVWAP-90` promotion guard (`STOCKYA_AVWAP_PROMO_GUARD=0`), Persistent Active BUY 4-state lifecycle (`SAFE_ENTRY` / `MISSED_EARLY_ENTRY` / `FAILED`) + any-day EOD causal replay, Parallel Weekly Self-Normalized Engine (`STOCKYA_WEEKLY_ENGINE=1`, `STOCKYA_WEEKLY_POCKET_PIVOT=1`) + true volume-weighted Weekly NSE Delivery % (display-only), clean numeric UI + click-to-inspect drawers, and pruned 24 legacy dead files.

## Previous Change (2026-12-13) — Stateful Early-Accumulation Watchlist (`STOCKYA_ACCUM_WATCHLIST=1`)

Owner ask: catch accumulation *early* (not late-stage profit-booking), okay to wait patiently, qualify into a persistent watchlist, drop failed/distributing bases, and promote only confirmed demand triggers to `Today's Picks`. Full detail & 30-stock non-CUPID multi-regime proof in `CHANGELOG.md → 2026-12-13`. Offline-verified: **344/344** backend unittest, **33/33** `scripts/test_pre_breakout_accuracy.py`, `compileall` clean, `frontend` `tsc -b && vite build` clean.

1. **Stateful engine (`backend/accumulation_watchlist.py` → `data/accumulation_watchlist.json`):** qualifies early bases (`pos52 <= 80%`, `vs_ma150 in [-5%, +18%]`, `ret180 <= 40%`, `rng20 <= 14%`, `ATR <= 5%`, `ma150_slope >= -1.5%`, quiet/coiling + emerging positive 20d/90d flow), tracks up to `50` sessions (`MIN_WATCH_DAYS=5`), drops on structural invalidation (support break, 3d money-flow/delivery hysteresis, flow/MA150 failure, stale base), and promotes to BUY on confirmed non-climax (`1.25–3.5x` vol) breakout or early pocket-pivot near 20d high (`close > MA150`, `ma150_slope >= 0`, `OBV-20d/90d > 0`, `CMF >= 0`). Reversible via `STOCKYA_ACCUM_WATCHLIST=0`.
2. **Pipeline & UI wiring (`orchestrator.py`, `rank.py`, `buy_readiness.py`, `hypothesis.py`, `data_archive.py`, `run_summary.py`, `middleware/schemas.py`, `frontend/src/components/AccumulationWatchlistPanel.tsx`, `PickCard.tsx`, `PicksPage.tsx`, `types.ts`):** `Today's Picks` now shows ONLY promoted BUY picks (zero unconfirmed coils / `lead_watch` clutter), while the live **Early-Accumulation Watchlist** table + collapsible **Dropped** audit strip render directly underneath on `/`.
3. **Multi-regime benchmark (`scripts/benchmark_regimes.py --mode watchlist`):** walks forward the exact live watchlist state machine offline. On 30 non-CUPID real NSE stocks (2025–2026), improved win rate **40% → 71%**, stop-out **60% → 29%**, T2 **17% → 38%**, and `E[R]` **−0.20R → +0.46R** (`+0.44R` runner), with post-drop Med30 **−0.3%**.

## Previous Change (2026-12-11) — Multi-Regime Structural Invariants & Anti-Overfitting Harness (all reversible)

Full detail + 31-stock × 2-year multi-regime walk-forward proof (`n=141` events, `^CNX100` ON 54.5% / OFF 45.5%) in `CHANGELOG.md → 2026-12-11` and `learnings.md`. Offline-verified: **338/338** backend unittest, **33/33** `scripts/test_pre_breakout_accuracy.py`, `compileall` clean, `scripts/benchmark_regimes.py` clean.

1. **Weinstein 150d-MA trend-floor guard** (`backend/stages/rank.py`, `backend/buy_readiness.py`): stashes `ma_30w_slope_pct` on `confirmation_components` and blocks Layer 1 Structure (`avoid`) whenever `ma_30w_slope_pct < lt_flow.MA150_SLOPE_MIN` (`0.0%`) — eliminating Stage-4 bounces above declining 150d MAs (`n=12`, `0%` T2, `-0.64R`). Reversible: `STOCKYA_MA150_FLOOR_GUARD=0`.
2. **Zero-crossing-safe 30d OBV & A/D line + CMF/A-D coherence** (`backend/volume_signals.py`, `backend/smart_money.py`, `backend/buy_readiness.py`): migrated 30d OBV and 30d Chaikin A/D slopes to `obv_norm_slope_pct(..., 30)`, preferred `obv_90d_norm_slope_pct` in `smart_money.distribution_warning`, calibrated `AD_SLOPE_DISTRIBUTION_MAX=-25.0`, and prevented negative 30d A/D from contradicting a non-negative `CMF-21d >= 0` into false `avoid:distribution`.
3. **Confirmed `[BR]` breakout rank priority** (`backend/stages/rank.py`): added `+1` confirmation bonus when `[BR]` passes today so confirmed breakouts outrank unconfirmed coils in Top-N. Reversible: `STOCKYA_BR_RANK_BONUS=0`.
4. **Regime-CAUTION half-risk sizing** (`backend/stages/hypothesis.py`, `backend/orchestrator.py`, `middleware/schemas.py`): threads `regime_passed` into `build_pick_payload` and scales account risk by `0.5×` on Regime-OFF days (`^CNX100 <= 50d MA`) with `regime_caution_note` (honors owner's non-halt policy while enforcing "trade smaller"). Reversible: `STOCKYA_REGIME_HALF_RISK=0`.
5. **Reusable offline benchmark & learnings log** (`scripts/benchmark_regimes.py`, `learnings.md`): zero-network multi-regime walk-forward CLI with automatic top-1 outlier exclusion; durable evidence log separating Concrete invariants from To-be-watched tunables (locked for `scripts/tune_weights.py`).

## Earlier Same-Day Change (2026-12-11) — Multibagger-Capture & OBV Integrity Upgrades (all reversible)

Full detail + empirical walk-forward proof in `CHANGELOG.md → 2026-12-11`. Offline-verified: **329/329** backend unittest, **33/33** `scripts/test_pre_breakout_accuracy.py`, `compileall` clean.

1. **Zero-crossing-safe OBV-90d across all 3 decision sites** (`backend/stages/lt_flow.py`, `backend/volume_signals.py`, `backend/stages/rank.py`): replaced legacy `obv_slope_pct` (which inverted sign across zero on Stage-1→2 turnarounds) with `obv_norm_slope_pct`. Recalibrated `[LT]` to `OBV_90D_SLOPE_MIN=5.0` and `OBV_90D_MARGIN_SPAN=30.0`.
2. **Healthy Stage-2 continuation resets** (`backend/volume_signals.py`): leaders with `pc180 > 35%` in `stage_2_advance` with norm `OBV-90d >= 5%`, `pc30 <= 22%`, `close <= +20%` above MA50, and active base/demand now classify as `"mid"` instead of `"late"` (preserving `stage_3_top`, negative-OBV distribution, and chase exclusions). Reversible: `STOCKYA_STAGE2_CONTINUATION=0`.
3. **Half-risk high-volatility lane** (`backend/stages/rank.py`, `backend/stages/hypothesis.py`, `backend/position_sizer.py`, `middleware/schemas.py`): confirmed picks (`S >= τ`) with `3.0% < ATR <= 5.0%` (`HIGH_VOL_ATR_PCT_MAX=5.0`) enter `volatility_lane="high_vol"` at **`0.5%` account risk** (`HIGH_VOL_ACCOUNT_RISK_PCT=0.005`). `rank_lead_fallback` (`lead_watch`) remains strictly `<= 3.0%` ATR. Reversible: `STOCKYA_HIGH_VOL_LANE=0`.
4. **Share-count-aware trailing runner leg** (`backend/position_sizer.py`, `backend/stages/hypothesis.py`, `backend/positions_view.py`, `middleware/schemas.py`): splits `50%` T1 / `25%` T2 / `25%` runner when `shares >= 4` (keeps `1` runner share when `2 <= shares < 4`; `0` on single share). At T2 hit, raises stop to `T1` and trails runner on volume exit-watch. Reversible: `STOCKYA_TRAILING_RUNNER=0`.

## Previous Change (2026-11-26) — Bounded-Profile Architecture (350 stocks, 1 file/stock, 30-day demand, 3-hour runtime fix)

Owner ask: eliminate the ~3-hour load time, build a daily volume-only profile for 350 stocks with bounded disk usage (1 file per stock + compact dated summaries + auto-archive/purge), digest/trash historical per-day traces, and focus on 30-day forward demand.

1. **Speed & concurrency fixes (3h → seconds/minutes):**
   - `middleware/picks.py`: added `_GEN_LOCK` single-flight lock + 10-minute pre-16:00 reuse cooldown so overlapping `/api/picks` loads never stack duplicate scans.
   - `backend/catchup.py`: capped startup backfill via `STOCKYA_CATCHUP_MAX_DAYS=1` (today only, stopping 30-day startup backfill storms) and wrapped bhavcopy catchup in `bhavcopy_fetch.offline_session`.
   - `backend/bhavcopy_fetch.py`: vectorized `pivot_and_merge` and `_emit_mto` (dropped `iterrows()`), and short-circuited `pivot_and_merge` when 0 new raw files were downloaded.
   - `backend/universe.py`: added `STOCKYA_UNIVERSE_LIMIT=350` (top 350 from `config/universe_custom.txt`; `0` = unlimited).
   - `middleware/main.py`: added bounded `RotatingFileHandler` (`data/logs/middleware.log`, 5 MB × 2 backups).
   - `backend/run_logger.py`: writes one daily refresh log (`data/logs/run_<YYYY-MM-DD>.log`, overwritten on refresh, pruned after 14d) with 7-step completed/remaining progress and per-50-stock scan updates (wired in `middleware/picks.py`, `backend/catchup.py`, `backend/orchestrator.py`).
2. **Per-stock rolling volume profile (`backend/stock_profile.py` → `data/profiles/<SYMBOL>.jsonl`):**
   - One file per stock (~350 files total, flat forever), capped at `STOCKYA_PROFILE_KEEP_DAYS=90` trading days (~12 MB total).
   - Computes multi-day 30-day demand signals (`accum_streak`, `accum_days_15`, `score_trend_5d`, `demand_30d_score` 0–100) from each stock's own rolling history.
   - Legacy per-day-per-ticker `data/traces/run_<date>_<ticker>.jsonl` files are now OFF by default (`STOCKYA_LEGACY_PER_DAY_TRACES=0`).
   - CLI `python -m backend.stock_profile migrate-legacy --trash` digests valid historical `run_*.jsonl` files into `data/profiles/`, skips truncated traces (e.g. `[U]`-only), and deletes the old files.
3. **Date summary + strict archive/purge (`backend/run_summary.py`, `backend/data_archive.py`, `backend/stages/outcome.py`):**
   - `summary_<date>.md` now includes the **30-day high-demand accumulation watch** (top 10 from the 350 rolling profiles).
   - `data_archive.py` enforces bounded retention across all categories (erases `bhavcopy_raw`, prunes `legacy_traces` > 7d, archives `summaries` > 30d & purges > 120d, archives `picks` > 60d & purges > 180d, prunes `MTO_*.DAT` > 45d) and runs at Phase 8 of every `orchestrator.run_universe()`.
   - `stages/outcome.py`: `HORIZONS_DAYS = [30, 90, 180]` to measure 30-day forward demand alongside 90d/180d.

## Previous Change (2026-10-15) — Explicit "NOT ANALYZED" roll-up log + owner-populated ~450-name universe

Owner asks: *"try one time; if the error is not found, log it and continue, and write in the log which stocks are not analyzed — how many, what kind of error, summarized,"* and *"always accurate, no emphasis on speed."* Full detail in `CHANGELOG.md → 2026-10-15`.

1. **Universe populated (`config/universe_custom.txt`, ~450 NSE names).** Now overrides the in-code `NIFTY_300` fallback as the live `VOLUME_UNIVERSE` (450 parsed, 0 duplicates, 0 dead/renamed stripped).
2. **Per-run `NOT ANALYZED` roll-up (`backend/orchestrator.py`).** Right after the Phase 1 data-health line, `run_universe` logs every ticker that failed `[I]` Ingest grouped by reason bucket (`missing_source`, `short_history`, `network`, `empty`, `no_price`, `no_bars_asof`, `crashed`, `other`) with counts and symbol lists (or `NOT ANALYZED: none`). Pure logging — touches nothing in selection/scoring/ranking.
3. **Accuracy over speed retained.** Dead/delisted names already fail once without retrying (negative cache on Yahoo; single miss on bhavcopy). Retries and Phase 1.5 re-sweep remain ON for transient errors on valid stocks; `DATA_SOURCE=bhavcopy` is preferred for full coverage.

## Previous Change (2026-10-08 / 2026-10-09) — Owner-supplied universe + Yahoo persistent delisted negative cache

Full detail in `CHANGELOG.md → 2026-10-08`.

1. **`VOLUME_UNIVERSE` priority order (`backend/universe.py`).** (1) `config/universe_custom.txt` (override via `STOCKYA_VOLUME_UNIVERSE_FILE`), (2) cleaned in-code `NIFTY_300` fallback if file is absent/empty. All curated and file-loaded lists pass through `_clean` + `_DEAD_OR_RENAMED` to strip dead/renamed/wrong-form tickers (`AMARAJABAT`, `L&TFH`, `GET&D`, `CENTURYTEX`, `IBREALEST`, `IIFCL`, `IIFLWAM`, `IBULHSGFIN`, `ISEC`, `CITYUNIONBK`, `UJJIVAN`, `KOTAK`, `RIL`, `PVR`, `LTIM`, `MAHINDCIE`, `COMPUTERAGE`). `config/nifty_total_market.csv` is no longer read for `VOLUME_UNIVERSE`.
2. **Yahoo persistent delisted negative cache (`backend/yf_session.py`).** `_YFDelistWatcher` captures yfinance's per-thread `"delisted"` log marker and raises `_Delisted` (no retry, no backoff — unlike transient 429 empties). Blacklisted symbols persist in `data/yf_cache/_delisted.json` and short-circuit immediately across windows and runs. Reversible via `STOCKYA_YF_SKIP_DELISTED=0`; TTL via `STOCKYA_YF_DELISTED_TTL_DAYS` (default 30).

## Previous Change (2026-10-02) — Turn-key NSE Bhavcopy adapter + Archive Policy + Section 2 Tiled Dashboard + Simple UI Mode

1. **Turn-key offline NSE bhavcopy (`backend/bhavcopy_fetch.py`, wired in `middleware/picks.py`).** `DATA_SOURCE=bhavcopy` is now the recommended default. Each run wraps `run_universe()` in `offline_session(today)`: downloads only missing daily `sec_bhavdata_full_<ddmmyyyy>.csv` files into temp `data/bhavcopy_raw/`, pivots EQ-series rows for `VOLUME_UNIVERSE` into per-symbol rolling CSVs (`data/ohlcv/`) + delivery side-cars + daily `MTO_*.DAT` files (`STOCKYA_BHAVCOPY_EMIT_MTO=1`), optionally fetches NSE bulk/block deals (`STOCKYA_BHAVCOPY_FETCH_DEALS=1`), and **always erases** the bulky raw dumps afterwards (`STOCKYA_BHAVCOPY_WIPE=1` also erases per-symbol CSVs). Zero per-ticker Yahoo calls = zero 429s. Self-test: `python -m backend.bhavcopy_fetch selftest`. Reversible: `STOCKYA_BHAVCOPY_AUTO=0`.
2. **Central data archive & retention policy (`backend/data_archive.py`).** Single policy table for every downloaded/generated data category (`ephemeral`, `overwrite`, `rolling_days`, `rolling_rows`, `archive_days`, `external`), enforced at the end of every offline run. Inspect via `python -m backend.data_archive describe`.
3. **Section 2 Tiled Monitoring Dashboard (`backend/section2_dashboard.py`, `frontend/src/components/Section2Dashboard.tsx`).** Replaces the single pullback table on `/` with a tiled leaderboard grid over the open 45–60d recent-picks cohort (Top 5 by relative volume over 15/30/45/60 sessions, Top 5 by delivery %, accumulation/repeat-recommendation tiles, and qualified past-learning signals). Falls back to `PullbackSetupsTable` for older payloads. Monitoring-only; disabled with `STOCKYA_PULLBACK_SETUPS=0`.
4. **Simple UI Mode (`frontend/src/App.tsx`, `PicksPage.tsx`).** App routing trimmed to `/` (Section 1: Top Picks + Section 2: Tiled Dashboard) and `/stock/:symbol` drill-down; other routes (`PositionsPage`, `PriceTrendPage`, `BacktestPage`, `DataHealthPage`) are commented out on disk and reversible.

## Previous Change (2026-09-26) — Yahoo Phase 1.5 Dropped-Stock Re-Sweep

- **`orchestrator._resweep_dropped_fetches` (`backend/orchestrator.py`, `backend/yahoo.py`).** When `DATA_SOURCE=yahoo` drops symbols at `[I] Ingest` due to 429 rate-limiting, Phase 1.5 cools down (`STOCKYA_YF_RESWEEP_COOLDOWN=30s`) and re-fetches ONLY dropped symbols single-threaded with wider spacing (`STOCKYA_YF_RESWEEP_MIN_INTERVAL=4.0s`) for up to `STOCKYA_YF_RESWEEP_MAX_PASSES=2` passes, stopping early if a pass recovers 0. Disable with `STOCKYA_YF_RESWEEP=0`.

## Previous Change (2026-09-19) — Yahoo 1-call-per-stock + required-interval fetch; report trimmed to 2 sections; new "Pullback Re-Entry Setups"

Owner ask: fix live-Yahoo 429 throttling (most stocks weren't analysed), and show
only two sections. Offline-verified: full backend unittest package **307/307**;
`py_compile` clean; frontend `tsc -b` clean. Full detail + rationale in
`CHANGELOG.md → 2026-09-19`. All reversible via env / commented blocks.

1. **Yahoo ≈ one call per stock** (`backend/yahoo.py`). A per-run in-memory memo
   (`STOCKYA_YF_RUN_MEMO`, remembers empties so a failed fetch isn't re-fired) +
   dropping the per-ticker `fast_info` call (snapshot derived from OHLCV) collapse
   the old `fast_info + 3×history` per stock to one history call. Directly addresses
   the "watch Yahoo rate limits" warning in the 2026-09-02 note below.
2. **Fetch only the required interval, not 2y.** All live call sites share one
   `STOCKYA_FETCH_LOOKBACK_DAYS` window (default 450 cal days ≈ 310 bars, floored
   400 to keep 200d MA / OBV-90d / ADV50 at full lookback). Raise toward 730 for ~2y.
3. **Fewer workers for Yahoo.** `run_universe` → `_default_workers()`: 2 for
   `DATA_SOURCE=yahoo` (was 10), 10 for bhavcopy/demo; `STOCKYA_MAX_WORKERS` override.
4. **Report trimmed to 2 sections** (`orchestrator.py` Phase 4 + `PicksPage.tsx`).
   Everything except Top picks + Pullback Re-Entry Setups is commented out
   (reversible): closest-to-firing, watchlist, coiled accumulators, pick-follow-up,
   not-actionable panel, delivery-weighted, data-health pill, regime/demo banners.
   Payload now carries only `picks` + `pullback_setups`.
5. **New Section 2 — Pullback Re-Entry Setups** (`backend/pullback_setups.py`,
   `frontend/src/components/PullbackSetupsTable.tsx`; schema in `middleware/schemas.py`
   + `frontend/src/types.ts`). The 11-rule impulse→VDU-pullback→breakout strategy on
   previous open picks (portfolio.csv, `STOCKYA_HISTSETUP_LOOKBACK_DAYS`=45), reusing
   the already-fetched OHLCV. Gated on **interest-persisted = accumulation-continuity
   (OBV-90d slope, up/down-vol, above 50d SMA), NOT raw volume** — a low-volume dip is
   a bullish VDU, only a high-volume dip invalidates. Presentation-only. Knobs:
   `STOCKYA_PULLBACK_SETUPS`, `STOCKYA_INTEREST_OBV_SLOPE_MIN`,
   `STOCKYA_INTEREST_UD_RATIO_MIN`, `STOCKYA_PULLBACK_SHOW_FADED`.

## Latest Change (2026-09-02) — Nifty Total Market universe + two distribution-trap guards

Owner asked to (a) stop surfacing distribution traps / already-run "consolidation"
names and (b) replace the fixed Nifty-300 volume universe with the full **Nifty
Total Market** list. Offline-verified: full backend unittest package **275/275**;
`python -m compileall backend middleware` clean. Nothing runs against the network.

1. **Volume universe widened Nifty-300 → Nifty Total Market (~754 names).**
   `VOLUME_UNIVERSE` now loads from the repo-tracked CSV
   `config/nifty_total_market.csv` (NSE's `ind_niftytotalmarket_list.csv`) via
   `universe._load_nifty_total_market()`. The old "exactly 300" import guard is
   replaced by a dedupe + min-size (≥100) sanity guard. `niftytotal` is also the
   new **default** discovery universe (`STOCKYA_UNIVERSE`). Rebalance = drop in a
   new CSV, no code change. ⚠️ Daily fetch load is ~2.5× the old 300 — watch Yahoo
   rate limits / run time on the live box.
2. **`EXCLUDE_LATE_ENTRY` flipped False → True** (`backend/stages/rank.py`). The
   `"late"` entry-timing bucket covers distribution-into-strength (Stage-2 price
   but OBV-90d falling) and Stage-3-top, not just "already run" — so all three are
   now kept out of the top-N. Selection-only veto; zero-pick days still fall
   through to the calm accumulation lead / monitoring content.
3. **Distribution veto [DV] flipped shadow → block** (`config/stage_weights.json`
   `distribution_veto_mode`). `DV` is now a hard gate: weak-close volume spikes,
   gap-up bull traps, and distribution-day clusters short-circuit the ticker.

## Latest Change (2026-08-13) — Fixed Nifty-300 volume universe + final pick-quality guards

Two connected, **selection-affecting** changes (full detail + rationale in
`CHANGELOG.md → 2026-08-13`). Offline-verified: full backend unittest package
**171/171**; `python -m compileall backend middleware` clean. Nothing runs against
the network.

1. **Volume strategy is locked to a fixed Nifty-300 set.** _(SUPERSEDED 2026-09-02 — the volume universe was widened to the Nifty Total Market list; see the top of this file.)_ New `VOLUME_UNIVERSE` /
   `VOLUME_UNIVERSE_SET` / `VOLUME_UNIVERSE_LABEL` in `backend/universe.py`
   (guarded to be exactly 300 unique names — raises at import otherwise). Every
   volume call site (`[U]` gate, `orchestrator`, `backtest`, `check_universe`,
   `data_health`, `explain`, `middleware/main`) migrated off the configurable
   `UNIVERSE`. `STOCKYA_UNIVERSE` now scopes **only** the independent discovery
   tools (`price_trend/`) and can never widen the volume picks. `rank_survivors`
   partitions out any non-Nifty-300 candidate as defence-in-depth for backtest /
   programmatic callers.
2. **Three final pick-quality guards** (see the knob table below): volatility
   ceiling `MAX_PICK_ATR_PCT=3.0`, `REQUIRE_ACCUMULATION_EVIDENCE` (direct `[AC]`
   or durable-slow flow), and `[AC]` `VOLUME_DRY_MULT` 0.95→1.00 (admit
   stable-volume bases only when tight-range + rising-ADI also pass).
3. **Guaranteed daily pre-breakout LEAD** (`rank.rank_lead_fallback`, wired in
   `orchestrator`): on a zero-confirmed-pick day, surface the single best calm,
   accumulation-confirmed base coiling just under τ — **only τ is relaxed**; the
   ATR ceiling, accumulation evidence and day-0 coherence still apply, so the
   guaranteed pick is never a whipsaw/distribution name. Badged
   `selection_tier="lead_watch"` (frontend "⏳ Lead · Watch"); confirmed picks get
   `selection_tier="confirmed"`. Never runs on days with confirmed picks.

   **`lead_watch` now has a second source (2026-09-07):** the distribution-risk tier
   guard (`orchestrator._distribution_tier_guard_enabled`, on by default) demotes a
   `confirmed` pick to `lead_watch` when it trips the shared VPA distribution warning
   (`smart_money.distribution_warning`: ≥3 dist days/15, OBV hemorrhaging, or weak
   delivery). Label-only + downward-only — score/rank/sizing/exits untouched; the pick
   stays visible with a `lead_note` explaining the hold. Reversible via
   `STOCKYA_DISTRIBUTION_TIER_GUARD=0`. So a `lead_watch` badge means *either* "coiling
   just under τ" (fallback) *or* "confirmed but distributing — held to watch."

New tests: `backend/tests/test_volume_universe.py`, `backend/tests/test_pick_quality.py`
(incl. `TestGuaranteedLeadFallback`). Full backend suite **176/176**.

## Previous Change (2026-07-31 → 2026-08-03) — Pre-breakout picks, exit coherence, risk math

A connected series aimed at one goal the user pushed on repeatedly: make the
picks **genuinely pre-breakout**, and make the exit monitor **agree with the
picks**. Per-change detail with rationale, tests, and failure scenarios is in
`CHANGELOG.md` (2026-07-31 and the four 2026-08-03 entries). All offline-verified:
full backend unittest package **115/115**, `scripts/test_pre_breakout_accuracy.py`
**33/33**, frontend `tsc --noEmit` clean. Nothing runs against the network.

**The arc (in order):**
1. **Delivery no longer re-orders the picks (2026-07-31).** `flow_interest.
   assign_presentation_ranks` now sorts by confirmation rank first; delivery/deals
   only break exact ties. Delivery stays a fully visible indicator — it just
   stopped floating mature high-delivery names above earlier picks.
2. **Pre-breakout TAG guard (`backend/pre_breakout_tag.py`).** A presentation-only
   coherence gate on the "⚡ Pre-Breakout" badge: (1) self-veto if any internal
   module flags distribution/extended/exit-zone; (2) coherent multi-timeframe flow
   with a **healing carve-out** (negative-long / positive-short early bases stay
   eligible); (3) **stealth demand** — right-edge up/down volume must prove active
   buying. Also an additive ranker bonus #7 for stealth accumulation, and a
   `PickCard` badge. Does NOT change selection.
3. **Self-veto at SELECTION + day-0 coherence (`backend/stages/rank.py`).** The
   top-N now excludes setups our own lenses would immediately sell: `entry_timing
   == "missed"` (Stage 4 / distribution), and — the day-0 gate — anything that
   would trip the exit monitor today (distribution-day cluster / AVWAP breakdown,
   using the SAME thresholds as the exit layer). Picks and positions now tell the
   same story on day 0. `_partition_selectable` / `_selection_veto_reason`.
4. **Fixed distribution-day over-firing (`indicators.distribution_day_count`).** It
   had counted any down-close on volume > the *prior day* (~25%/bar → tripped ≥3
   on most stocks, so the exit monitor flagged everything). Now: down-close on
   volume > trailing **ADV20**, matching the `[DV]` stage. This was the actual
   cause of "every pick shows 3 distribution days → FLIPPED".
5. **Exit upgrades.** ATR-adaptive stop + R-based T1/T2 ladder (`position_sizer`,
   opt-in via `atr_pct`, PRINCIPLES §3); day-45 tighten → `entry − 0.5R`; two §5
   exit-watch signals wired live (distribution-day cluster + anchored-VWAP
   breakdown); and the B1.5 micro-stop label fixed (a close *below* resistance no
   longer prints "holding above").
6. **Increase pre-breakout picks (BR relief).** `pipeline._reweight_for_trigger`
   now relieves the not-yet-applicable **BR** leg in the `pre_breakout` regime
   (not just VD) → strong quiet accumulation bases clear τ instead of sitting just
   under it; `DEFAULT_TOP_N` 3 → 5 so they surface.

**Tunables & reversal knobs** (every behavior change above is one edit to revert):

| Knob | File | Default | Effect / revert |
|---|---|---|---|
| `TRIGGER_BR_SHRINK_FRAC` | `pipeline.py` | `0.5` | BR-leg relief for pre-breakouts; `0.0` = off |
| `TRIGGER_AC_MIN_SCORE` | `pipeline.py` | `0.6` | Strong-coil floor for the pre_breakout regime (riskier knob) |
| `DEFAULT_TOP_N` | `orchestrator.py` | `5` | Max picks shown (was 3) |
| `EXCLUDE_MISSED_ENTRY` | `stages/rank.py` | `True` | Drop Stage-4/distribution from top-N |
| `EXCLUDE_DAY0_EXIT_WATCH` | `stages/rank.py` | `True` | Drop would-immediately-exit setups |
| `EXCLUDE_LATE_ENTRY` | `stages/rank.py` | `True` | Drop "late" (price already run / distribution-into-strength / Stage-3-top); flipped `False → True` 2026-09-02 |
| `MAX_PICK_ATR_PCT` | `stages/rank.py` | `3.0` | Final pick volatility ceiling; broader CS analysis remains 5.5% |
| `REQUIRE_ACCUMULATION_EVIDENCE` | `stages/rank.py` | `True` | Require direct AC or durable-slow flow before selection |
| `LEAD_FALLBACK_ENABLED` | `stages/rank.py` | `True` | Guarantee 1 watch-grade pre-breakout lead on zero-pick days (τ relaxed; ATR + accumulation + coherence kept). `False` = honest zero |
| `LEAD_FALLBACK_MIN_COMPOSITE` | `stages/rank.py` | `0.0` | Floor on the lead's composite S; raise to refuse a lead too far under τ |
| `VOLUME_DRY_MULT` | `stages/accumulation.py` | `1.00` | Admit stable-volume bases only when tight range + rising ADI also pass |
| `STEALTH_DEMAND_BONUS_MIN` | `stages/rank.py` | `1.5` | Right-edge up/down for the ranker bonus |
| `HEALING_CARVE_OUT_ENABLED` | `pre_breakout_tag.py` | `True` | `False` = literal strict flow unanimity |
| `STEALTH_DEMAND_MIN_RATIO` | `pre_breakout_tag.py` | `1.5` | Right-edge demand floor for the tag |
| `ATR_STOP_MULT` / `T1_R_MULT` / `T2_R_MULT` | `position_sizer.py` | `2.0 / 1.0 / 2.0` | Adaptive stop + R ladder (engaged when `atr_pct` passed) |
| `DIST_DAY_EXIT_COUNT` | `signal_trajectory.py` | `3` | Distribution days that flip a position (and gate entry) |
| `AVWAP_ANCHOR_LOOKBACK` / `AVWAP_CONFIRM_CLOSES` | `signal_trajectory.py` | `90 / 2` | AVWAP-breakdown exit (and entry gate) |
| `FAILED_BR_VOLUME_MULT` | `signal_trajectory.py` | `1.5` | B1.5 micro-stop sensitivity |

**Deferred (needs data, not shipped):** the trajectory's OBV-90d indicator uses
the legacy `obv_slope_pct` while the early-accum badge / `[LTV]` use the normalized
`obv_norm_slope_pct`. Real inconsistency for the badge, but recalibrating
`FLIP_THRESHOLD_OBV_90D_PCT` needs ≥20–30 hand-copied traces — don't blind-change.
Also: the real pre-breakout-count increase (change #6) only shows when the pipeline
is re-run on the laptop with this code and new `picks_*.json` copied back;
`scripts/analyze_prebreakout.py` re-diagnoses them offline.

## Previous Change (2026-07-26) — Accumulation gauge + delivery-% + freshness + archiver (all advisory, additive)

Several **advisory, additive** layers on top of the existing picks/positions —
**none change selection, sizing, or exits.** All offline-verified (stdlib
unittest; `tsc --noEmit`); nothing runs against the network. Full per-feature
detail in `CHANGELOG.md` (2026-07-25 / 2026-07-26 entries).

**User-facing:**
- **5-color accumulation-strength bar** on every position card
  (`backend/accumulation_gauge.py`). Spine = `trajectory.overall`;
  `action_label` / flip / `close≤stop` only escalate. Per-stock **adversity
  buffer** = headroom-to-stop ÷ ATR%, bucketed to the user's 2 checks/day
  (afternoon + night).
- **Date-picker replay** on positions — "if I'd entered on recommendation day D,
  am I safe or risky as of today?" (`backend/position_history.py` +
  `signal_trajectory.trajectory_between_traces`). File-only; offered dates come
  from `data/picks_<date>.json` (recommended days only). Endpoints
  `GET /api/positions/{symbol}/dates` + `/as_of/{date}`.
- **NSE delivery-% advisory** on pick + position cards (`backend/delivery.py`) —
  accumulation-vs-churn. Manual offline drop of NSE MTO files into
  `data/delivery/` (see its README). Advisory only; feeding it into the
  composite score stays parked (`ideas.md` Follow-up A) pending trace evidence.
- Removed the SEBI disclaimer banner (all pages) and the hardcoded
  `ExitScenarios` block + charts on the stock page.

**Ops:**
- **Freshness gate** (`backend/day_freshness.py`, wired in `middleware/picks.py`):
  before 16:00 IST always regenerate; 16:00+ serve the frozen file; holiday →
  previous working day; Refresh = full delete-and-recreate. Picks header shows
  `generated_at` with time.
- **Data-file archiver** (`backend/archive.py`): moves aged dated files to
  `data/archive/<family>/` (delivery / picks / position-traces 260d; scan-traces
  400d). Runs as a guarded step inside `backend.nightly` (the same way the
  `daily_diagnostic.md` insights file does) + standalone `python -m backend.archive`.

**New modules:** `accumulation_gauge.py`, `day_freshness.py`,
`position_history.py`, `delivery.py`, `archive.py`, `datekeys.py` (shared
filename-date parser).

## Previous Change (2026-07-24) — Outcome documentation reliability + signed-pressure shadow emission + KIMI3 verdict

Three shipped changes, all **measurement-only** (no change to selection, sizing,
or exits). Full narrative in `CHANGELOG.md → 2026-07-24`. Summary for the next agent:

- **Outcome tracker was DEAD CODE — `run_outcome_tracker` was called from
  nowhere, so outcomes were recorded *never*.** Now wired into
  `backend/nightly.py` and runnable standalone
  (`python -m backend.stages.outcome`, deterministic, no LLM at runtime). It
  records an outcome for **every pick at every target date it reaches** — the
  pick's own `horizon_days` bucket (30/60/90/…) *and* the standard 90/180 —
  firing **on or after** the target (catch-up: a missed weekend/holiday/app-off
  run no longer loses an outcome forever), idempotent via `_already_logged`, and
  priced **as of the target date** through the shared `_default_asof_close`
  (→ `fetch_ohlcv(end=…)`). New row fields: `horizon_kind`,
  `nominal_target_date`, `snapshot_date`, `snapshot_lag_days`. Populates only
  where a close is fetchable (laptop `DATA_SOURCE=yahoo`); on the firewalled box
  it returns None → counted `no_price`, non-fatal.
- **`[VD]` now emits `signed_pressure_ewm.{hl3,hl10,hl30}` to the trace** —
  SHADOW-only, does NOT touch `passed`/`score`/`margin`. The signed-pressure
  primitives (built 2026-07-17) were pure but never called; this begins
  accumulating the shadow history the *Precision-first refit* gate needs.
- **KIMI3 accumulation review evaluated and parked** (`ideas.md`). Rejected on
  evidence: a 2-week laptop run (traces Jul 2–23) shows the shadow distribution
  veto would fire on **35% of breakout candidates, ~90% from one rule
  (`dist_day_cluster`)** — do NOT flip `distribution_veto_mode` to `block`.
  KIMI's `cmf_21d` / `avwap_20` don't exist; its "50% accuracy" and "enough
  shadow history" premises were fabricated (no matured outcomes).
- **First project unit tests:** `backend/tests/test_outcome_and_indicators.py`
  (`python -m unittest backend.tests.test_outcome_and_indicators` — 5 pass).
  Stdlib `unittest` only (no pytest/PyPI on the firewalled box).

**Still parked (`ideas.md`):** signed pressure → composite weight, veto →
`block`, pressure-divergence exit, `[HR]`-passer outcome widening (prereq C),
and the offline-backtest route to mature outcomes without the 90-day wait.
**Doc debt:** `ARCHITECTURE.md` / `PROCESS_FLOW.md` still describe `[O]` as
T+90/T+180 only — refresh when next editing them.

## Previous Change (2026-07-19) — Weekend / holiday no-fire guard

Small, focused behavior change. On non-trading days the pipeline no
longer writes `data/picks_<date>.json` or touches the portfolio ledger;
the middleware serves the previous active trading day's picks instead.
Trading-day happy path is byte-identical. Full narrative in
`CHANGELOG.md → 2026-07-19`. Summary for the next agent:

- **New module `backend/trading_day.py`** — pure helpers:
  `classify_pre_pipeline` (weekend / Sat-Sun), `classify_post_ingest`
  (holiday from 100% ingest fail), `latest_picks_file_on_or_before`,
  `load_previous_picks` (augments `message` field, on-disk file
  untouched), `log_no_fire`.
- **`backend/orchestrator.py::run_universe`** — two guards:
  entry-weekend before Phase 0; post-ingest-holiday after ingest
  counts. Both return the previous picks file unchanged when they
  fire; existing 90-99% "data misconfigured" branch preserved.
- **`middleware/picks.py`** — `generate_picks` guards the write with
  `response["date"] == today`; `get_or_generate_picks` short-circuits
  weekends without invoking the pipeline.
- **`middleware/main.py::_todays_pick_for`** — falls through to
  previous active day so the stock-detail "Pick Today" pill stays
  consistent with `/api/picks`.
- **New trace file** — `data/traces/no_fire_days.jsonl`. One row
  per skip with `reason ∈ {weekend, holiday_no_data, data_missing_error}`.
  Distinguishes intentional skips from fetch bugs.

**Deferred (still parked in `ideas.md`):**

- Full NSE holiday calendar (pillar G under Balanced-holding block).
  Not needed for this change — "100% ingest fail = holiday" is the
  honest fallback and requires no calendar maintenance.
- `weekly.py` Friday-close guard — Fridays are trading days by
  construction; Friday-holiday edge bundled with pillar G.
- Multi-window volume accumulation-strength label (2026-07-18 parked
  in `ideas.md`) — user explicitly said current picks are good;
  additive-annotation v1 waits until v1's continuous scores can be
  logged to traces without disturbing the still-settling anti-whipsaw
  refit.

**Test the guard by hand:**

```bash
# On any day, verify the helpers directly
python -c "from backend import trading_day as td; \
  print(td.classify_pre_pipeline('2026-07-19'))"       # Sunday → non-trading
python -c "from backend import trading_day as td; \
  print(td.classify_pre_pipeline('2026-07-17'))"       # Friday → trading
```

**Watch for regressions:**

- If a trading-day pipeline run stops writing `picks_<today>.json`,
  check whether ingest is failing on 100% of tickers (upstream data
  problem, guard is doing its job). Watch the `no_fire_days.jsonl`
  tail — if it fills with `holiday_no_data` on real trading days,
  the data source is broken.
- The `catchup.py` module has its own local `is_trading_day(d: date)`
  helper (weekday-only). It agrees with the new module's weekend
  logic today. If you wire the NSE holiday calendar later (pillar G),
  update **both** places or centralize on `trading_day.py`.

---

## Previous Change (2026-07-17, commit `925a49a`) — Balanced-holding foundation

Four small correctness/labeling fixes and one auto-invocation hook. Full
narrative in `CHANGELOG.md → 2026-07-17 (later-3)`. Summary for the next
agent:

- **Action-priority correction** in `positions_view._action_for` — a real
  bug: pre-fix, `stop hit @ days_held ≥ 180` was labeled `exit_final`.
  New order: `close-safety → stop → t2 → t1 → distribution → day_180
  → day_90 → end_date → day_45 → hold`. Regression-tested with 7 cases.
- **Outcome label v2** (`backend/stages/outcome.py`) —
  `LABEL_SCHEMA_VERSION = 2` splits `mtm_return_pct` from
  `realized_return_pct` with `is_open` flag. Legacy `return_pct` kept as
  MTM alias for v1 readers.
- **Split-date advisory labels** on every pick — `next_review`,
  `expected_breakout_window`, `hard_time_stop`. Advisory only.
- **9-state action ladder** — new `backend/action_labels.py`.
  Populated as `action_label` on each position dict. Soft states
  (MONITOR/REVIEW/DRY_UP) currently degrade to MAINTAIN because the
  two-session hysteresis persistence layer is parked (idea D).
- **Sliding-window learning + champion-challenger auto-invocation** —
  `backend/sliding_window_learn.py` fires every 5 T+90 outcomes. Each
  fire computes per-stage IC + invokes `scripts.tune_weights.
  run_programmatic(apply=True)`. Tuner's `MIN_OUTCOMES_TO_TUNE = 20`
  floor + strict-beat ratchet remain the only writes-to-config safety.
  Event log at `data/learning_events/sliding_*.json`, one file per fire,
  contains both IC block and CC decision.

**Parked in `ideas.md` under "Balanced-holding + honest-labels":** items
D–P — persisted warning-count hysteresis, latched EXIT-Confirmed, unified
finalized data source, NSE trading calendar, contextual extension
formula, 270-day bucket + protect-the-runner enforcement, trailing-stop
at T2, continuous hit-detection, multi-horizon snapshots, lifecycle-
accurate realized P&L (v3 labels), frontend action-enum sync,
ATR-adaptive sizing, learned survival model.

**Promotion pathway for the next agent:**

1. Once ≥ 20 T+90 outcomes have accumulated, the sliding-window trigger's
   embedded CC starts actually ratcheting weights. Watch
   `data/learning_events/sliding_*.json:champion_challenger.decision` —
   until then it will always show `refused_min_outcomes`.
2. If the ratchet accepts and `config_written: true` appears, weights
   in `config/stage_weights.json` change. `updated_by` will read
   `tune_weights.py:sliding_window:<ridge|mean-return>` to distinguish
   from a manual `python -m scripts.tune_weights --apply`.
3. To pause auto-CC (e.g. during a research sprint), set
   `CHAMPION_CHALLENGER_MODE = "dry_run"` or `"disabled"` at the top of
   `backend/sliding_window_learn.py`. Reversible in one edit.

---

## Previous Change (2026-07-17, commit `8f94711`) — Precision-first refit (pillars 1–5, dark-launch)

Five additive changes aimed at pre-breakout precision, all shipping at
weight 0 or in shadow mode so today's picks are byte-identical. Full
narrative + fix-points in `CHANGELOG.md`. Summary for the next agent:

- **`backend/indicators.py`** gained `close_location_value`,
  `signed_volume_pressure`, `ewm_signed_pressure`. Pure functions, no
  callers yet — promotion requires editing `_DEFAULT_COMPOSITE_WEIGHTS`
  **and** surviving the champion-challenger ratchet.
- **`backend/stages/ingest.py`** now runs `_clean_malformed_rows` +
  `_drop_partial_session_bar` (IST-aware) before `MIN_BARS`. Trace
  reports `dropped_malformed`, `dropped_partial_session`,
  `has_full_lookback` (≥ 260). `MIN_BARS = 200` did not move.
- **`backend/stages/distribution_veto.py`** — new `[DV]` stage last in
  chain. Three checks: `weak_close_spike`, `gap_up_weak_close`,
  `dist_day_cluster`. Mode controlled by
  `config/stage_weights.json → distribution_veto_mode` (`"shadow"` or
  `"block"`). In block mode, loader auto-adds `"DV"` to `HARD_GATE_IDS`.
- **`backend/block_deals.py`** gained `classify_client()` and six
  classified fields on `DealAggregate` (all default zero). Regex
  deliberately conservative — HUF / PVT LTD / numbered accounts return
  `unknown`, never `institutional`.
- **`backend/stages/render.py`** + **`backend/stages/hypothesis.py`** —
  every pick now carries `accumulation_assessment`:
  `{level, participant_evidence, score_0_100, data_confidence,
  contradictions, would_veto_shadow, as_of_session}`. Advisory only —
  the composite still owns picking. `PICKS_SCHEMA_VERSION` 6 → 7.
  `middleware/schemas.py:Pick` extended so Pydantic doesn't drop it.

**Promotion pathway for the next agent:**

1. After ≥ 4 weeks of shadow-mode traces, use `weekly-learn` to correlate
   `[DV].features.would_veto` against T+90 outcomes. Positive precision
   (veto candidates *are* losers) → flip `distribution_veto_mode` to
   `"block"` in one JSON line. Reversible.
2. Signed-pressure primitives get weight only via the champion-challenger
   tuner (`scripts/tune_weights.py`). Do not hand-tune.
3. Deferred work parked in `ideas.md → Precision-first refit — deferred
   pillars` (delivery loader, excess-move, logistic β re-fit, Theil-Sen
   runway). Each has a "revisit when" checklist.

**Test-data drop-zone.** `test_data/<SYMBOL>.csv` is the manual paste
location for NSE historical CSVs (firewall blocks live fetch). Format
spec in `test_data/README.md`. No synthetic data is generated — if a
ticker CSV is missing, ask the user before proceeding.

---

## Previous Change (2026-07-15) — Picks-vs-portfolio reconciliation + volume-based dynamic horizon

Fixed the "same symbol appears as EXIT and BUY on the same day" trust
bug. Also replaced the fixed 6-month `target_date` with a volume-based
bucketed horizon (30/60/90/120/180 days) that continuously monitors
against the user's actual fill for taken positions.

- **New modules** — `backend/horizon.py` (bucketed estimator +
  revalidation), `backend/picks_reconcile.py` (ownership-aware
  annotation of picks vs. open portfolio positions),
  `backend/picks_diff.py` (consecutive-pick delta for audit trail).
- **Reconciliation rules** — taken (paper/live) row with `exit_*` action
  gets `suppressed_from_ui` on today's pick; taken row with
  hold/tighten/extend gets `already_held` annotation; suggested-only
  rows pass through and are superseded at record time.
- **Portfolio replace/duplicate** — `record_picks` now supersedes an
  open `suggested` row when the same symbol re-fires; keeps a taken
  row and adds a fresh `suggested` alongside (two rows with different
  `entry_date` are legitimate — real capital vs. fresh signal).
- **Dynamic horizon** — `end_date = entry_d + horizon_days`, computed at
  entry from confirmation score + Weinstein stage + entry_timing. At
  `end_date`, healthy trajectory → recommend extend to next bucket;
  flipped or at max → recommend exit. `DAY_180` remains the hard cap.
- **Continuous monitoring** — `positions_view` recomputes the effective
  `end_date` from `user_entry_date + horizon_days`, so the horizon
  clock starts from the user's real fill day for taken positions.
- **Schema** — `PICKS_SCHEMA_VERSION` 5→6; `portfolio.csv` gains five
  columns (`end_date`, `horizon_days`, `horizon_basis`, `horizon_source`,
  `superseded_by`). Tolerant reader; older rows load unchanged.
- **Trust-safety filter** — `positions_view.list_active_positions` now
  reads `data/picks_<today>.json` and skips open-suggested rows whose
  symbol is being picked today (unless it's a same-day fresh row).
  Closes the mid-day window where a stale suggested-row exit signal
  would surface alongside a fresh buy recommendation. Taken rows are
  never hidden.
- **Frontend rendering** — `frontend/src/types.ts` gained the schema-v6
  types (`HoldingHorizon`, `AlreadyHeld`, `ChangeSincePrevPick`,
  `PickDelta<T>`, etc.). `PickCard.tsx` renders three new blocks:
  amber "Already held" banner, sky-blue "Since last pick" diff panel,
  and a "Horizon Nd" pill. `tsc --noEmit` clean.
- **Middleware schema pass-through** — `middleware/schemas.py:Pick` had
  no fields for the schema-v6 additions, so Pydantic was silently
  dropping them during API serialization (that's why the picks JSON on
  disk had the diff but the browser never saw it). Added
  `holding_horizon`, `already_held`, `change_since_prev_pick`,
  `suppressed_from_ui`, `pick_history` as `Optional[dict|list]` — kept
  loose so the API remains tolerant of backend sub-field additions.
- **Multi-day `pick_history` trail** — for symbols picked N days in a
  row, `change_since_prev_pick` (single-day delta) was too thin. New
  `backend/picks_diff.py:compute_pick_history` walks
  `data/picks_<date>.json` backwards over up to 30 days and returns a
  newest-first trail of prior appearances (cap 7). Each entry carries
  `direction` = `positive | negative | neutral | first_appearance`,
  computed vs. the older neighbour. Frontend renders a color-coded
  monospace table with ▲ ▼ · ◇ glyphs.
- **Daily diagnostic file** — `backend/daily_diagnostic.py` writes
  `data/daily_diagnostic.md` at Phase 6 of every pipeline run
  (overwrites in place). Self-contained: environment, code
  fingerprints, pipeline summary, reconcile events, portfolio state
  (with duplicate-open-symbol detection), picks JSON per-pick summary,
  errors. When a user reports "something looks wrong", ask for this
  single file rather than portfolio.csv + picks JSON + traces + logs.
- **Trajectory flip thresholds now mirror admission floors** — fixed
  the BAJAJ-AUTO alternate-day flipped/stable oscillation. Root cause:
  `signal_trajectory._classify_positive` used a hair-trigger flip at
  zero-crossing while pick admission required meaningfully positive
  signals — an asymmetry that let daily noise oscillate borderline
  positions. Added three constants that mirror the LT gate admission
  floors: `FLIP_THRESHOLD_OBV_90D_PCT=-3.0` (mirrors 3.0),
  `FLIP_THRESHOLD_UP_DOWN_RATIO=0.9` (mirrors 1.1), and
  `FLIP_THRESHOLD_MA150_PCT=-0.5` (mirrors 0.0 with a small buffer).
  Backward-compat: classifier defaults reproduce the old behaviour.
- **Portfolio precautions — proposed, not yet shipped** — pre-write
  backup + atomic swap for `portfolio.csv`, integrity validator
  (catches multi-open-row-per-symbol at load time), and mutation
  audit log (`data/portfolio_mutations.jsonl`). Waiting on user
  greenlight. Deferred (need policy decisions): hypothesis
  revalidation, aggregate risk / concentration limits, OHLCV cache
  staleness detector.
- **Not yet done** — auto-persist horizon extensions (belongs in
  `backend/weekly.py`); backfill `end_date` on pre-existing rows (they
  degrade to classic 45/90/180 rules).
- **Invariants preserved** — no scanner scoring changes; τ, gate
  weights, and `classify_trigger` untouched.
- **Validation** — parse-check clean on all 7 modified files;
  end-to-end scratch-portfolio test verified reconcile splits correctly,
  DAY_180 hard cap fires before horizon logic, duplicate row lands
  when taken position has active exit signal.

See `CHANGELOG.md 2026-07-15` for full write-up. See `PROCESS_FLOW.md §5b`
for the updated lifecycle rules.

---

## Prior Change (2026-07-13) — My Positions V1: ownership + user-actual fill

Every pick the scanner emits now starts as `ownership="suggested"` in
`data/portfolio.csv`. On the `My Positions` page the user can accept
(paper / live, with optional custom entry date / price / shares / notes)
or decline. `positions_view` re-anchors P&L, `days_held`, and day-45/90/180
time-stops on whichever entry is populated (user's fill takes precedence
when provided, otherwise falls back to the scanner's numbers). Stop /
T1 / T2 stay at the scanner's absolute price levels — they're targets on
the tape, not offsets from the fill.

- **Schema** — five additive columns on `portfolio.csv`: `ownership`,
  `user_entry_date`, `user_entry_price`, `user_shares`, `user_notes`.
  Tolerant reader; older rows load unchanged.
- **Downstream filters** — `positions_view.list_active_positions`,
  `portfolio.update_open_picks` (weekly Friday), and `stages/outcome.py`
  (T+90 / T+180) all skip `ownership="declined"`.
- **API** — `POST /api/positions/{pick_id}/take` (paper|live with
  optional user_* fields) and `POST /api/positions/{pick_id}/decline`.
- **UI** — `PositionsPage.tsx` renders `Suggested` and `Held` sections;
  `PositionCard.tsx` shows an ownership badge plus a "Your fill" strip
  when user's inputs diverge from scanner's.
- **Invariants preserved** — no scanner change; `pipeline.py`,
  `config/stage_weights.json`, and τ untouched; the pick set is
  byte-identical to yesterday.
- **Validation** — `python -m compileall backend middleware` clean;
  `npm run build` clean (734 kB main bundle, +8 kB for the inline
  take-fill form). Corporate-firewall constraint stands — no live
  pipeline run performed.

See `CHANGELOG.md` for the full write-up + file list. See
`PROCESS_FLOW.md §5b` for the routing table.

---

## Latest Change (2026-07-12) — pre-breakout feedback: 3 bug fixes + advisory volume metrics

Triggered by "Stockiya — Feedback for Claude Code" reviewing an ABB.NS pick.
See CHANGELOG for the full write-up; short version:

- **Bug 1 (UI wording lie).** `hypothesis.py` now emits
  `gate_confirmation_status`; `StockDetailPage.tsx` reads it. No more
  "all four gates passed" when a leg's own row shows failing evidence.
- **Bug 2 (thesis sign-flip).** `_build_headline` branches on
  `sign(break_pct)`. Negative days now say "closed X% below 20d high — no
  confirmed breakout yet."
- **Bug 3 (OBV divergence + instability).** `volume_signals.py` unified onto
  `indicators.obv()` (one source). New `indicators.obv_norm_slope_pct` —
  slope-of-regression normalized by `mean(|OBV|)` — is bounded across zero
  crossings and is the preferred user-facing form. `AccumulationSignals`
  now emits `obv_norm_slope_90d_pct` / `obv_norm_slope_180d_pct` alongside
  the legacy % forms.
- **Additive advisory metrics** in `indicators.py` and surfaced in
  `stages/breakout.py`: `volume_robust_zscore`, `dry_up_streak_days`,
  `anomaly_cluster_count`. Zero threshold changes — existing gates untouched.
- **Test:** `Stockya-tuner/scripts/test_prebreakout_feedback.py` runs against
  `data/ohlcv/ABB.csv` and reproduces the feedback's numbers exactly.

Follow-up items from this feedback (`PB / BR split`, deferred overlays)
have been analyzed and moved to `WISHLIST.md`.

---


## Current Architecture Truth

Stockiya is a deterministic, volume-only swing screener (scan universe = the
**Nifty Total Market** list, ~750 NSE names from `config/nifty_total_market.csv`,
used by the volume strategy and, by default, the independent discovery tools;
discovery remains configurable via `STOCKYA_UNIVERSE`) for a
**swing hold — 3 weeks to 3 months typical, up to 6 months for runners**.
Day-180 is the outer hard cap, not a target; the median winner hits T1
around day 21 and finishes T2 or exits inside 1-3 months from entry.
The **design spec** is the Wyckoff-VPA spine described in
PRINCIPLES.md and ARCHITECTURE.md §0-§0.3. The **code as of this commit** runs
an **intermediate v3 soft-gate composite spine** — Wyckoff-VPA target still
ahead, but the "5-AND-gates blocks every pick" issue is solved.

### Design (source of truth: PRINCIPLES.md)

```
[U] → [I] → [HR] → [WY] scored → [VSA] trigger → [AVWAP] scored → [RK] → [PS] → [H] → [R]
                                                                                      │
                                                                     [EX] Exit-watch runs
                                                                     daily on held picks
```

- Two hard gates: `[HR]` (safety) and `[VSA]` (entry trigger).
- Two scored stages: `[WY]` (Wyckoff phase confidence) and `[AVWAP]` (anchored-VWAP hold).
- One trigger stage `[VSA]` fires on **any** of SOS bar / pocket pivot / no-supply test.
- One new daily stage `[EX]` scans open picks for volume-based early exit.
- All thresholds are ATR20-normalized so the same rule works in calm and volatile regimes.

### Live code (v3 soft-gate composite, as of 2026-07-04 evening)

```
Regime -> Universe -> Ingest -> Hard Rejects -> [ACS] Accum-Screen -> [AC] Accumulation ->
    Long-Term Flow -> Consolidation -> Volume/Divergence -> Breakout -> Rank -> Hypothesis/Position Sizing -> Render
```

Selection is now `hard_gates_passed AND composite_score >= COMPOSITE_TAU`
(config-driven from `config/stage_weights.json`). Only `[U] [I] [HR]` short-
circuit on failure; every other stage always runs and contributes 0 margin
if it fails. Ranking uses the same weighted composite plus bonus signals.

Primary source files:
- `backend/orchestrator.py`
- `backend/pipeline.py`
- `backend/stages/__init__.py`
- `backend/stages/*.py`
- `frontend/src/App.tsx`
- `middleware/main.py`

---

## Latest Change (2026-07-04 evening — code + docs)

**Soft-gate composite spine + tuner ratchet + robustness fixes shipped
in code.** See `CHANGELOG.md` 2026-07-04 evening entry for the full list.
Documentation rewrite from the morning covered:

- `PRINCIPLES.md` — full rewrite (new spine, exit-watch, ATR-adaptive stops)
- `ARCHITECTURE.md` — new §0-§0.3 prepended; §0.4 onward marked archival
- `PROCESS_FLOW.md` — stages table, cadence, pick payload, fix-points updated
- `AGENT_HANDOFF.md` — this file
- `CHANGELOG.md` — new dated block
- `README.md` — top-level intent + pipeline diagram updated

The user's decision reason: the current serial 5-AND-gate chain was rejecting
almost every otherwise-strong setup — a single missed sub-threshold killed the
whole ticker. Wyckoff-VPA folds the three structural checks into one *scored*
[WY] stage so a weak leg is tolerated; only the trigger bar and hard rejects
remain binary.

### Prior in-flight work (still valid, not obsolete)

- `backend/indicators.py:volume_spike_event` — bullish_ignition, early_accumulation, etc.
- `backend/orchestrator.py` — `_collect_near_misses`, `_collect_ready_to_break`, `_collect_early_volume_signals`
- `PicksResponse.early_signals`, `Pick.volume_event`, `Accumulation.volume_event`
- `frontend/src/components/EarlySignalPanel.tsx`

These remain the presentation layer for the near-miss / closer-to-passing /
early-warning surfaces on the picks page. Under the Wyckoff-VPA spine they'll
be repopulated from [WY] score gradations and [EX] exit-watch, rather than
from failed-gate reasons.

### Dead code to reconcile

- `backend/stages/accum_screen.py` — [ACS] tier-1 accumulation screen, fully implemented but **not imported** in `stages/__init__.py` and not in `PER_TICKER_CHAIN`.
- `backend/stages/accumulation.py` — [AC] tier-2 with ADI divergence, same status.
- `scripts/accum_window_sweep.py` — offline W-sweep utility.

**Reuse plan:** the accumulation modules already compute range-tightness,
volume-dryness, and ADI positive divergence — three of the primitives [WY]
needs. Rather than delete them, the next agent should extract the shared
helpers into `backend/indicators.py` and delete the two dead stage files, or
rename `accumulation.py → wyckoff.py` and expand its check-set to cover
Phase C / Phase D.

---

## Notes For Next Agent

- **`PRINCIPLES.md` is the source of truth.** When it disagrees with any other
  doc or with the code, PRINCIPLES.md wins and the other must be updated.
- `ARCHITECTURE.md` §0.4 onward is *legacy content*. Don't cite line numbers
  from it as if they describe live behavior — read the code.
- `data/` files in the repo are stale demo artifacts; do not infer current
  market state from them.
- `DATA_SOURCE=bhavcopy` is still a stub. Live data is Yahoo unless
  `DEMO_MODE=1`.
- Corporate firewall blocks live Yahoo/NSE/PyPI — never propose runs that need
  the internet. Use cached OHLCV or `DEMO_MODE=1`.

## Recommended Next Work (in order)

**Already landed — do NOT redo:**
- ✅ Soft-gate composite pipeline (`pipeline.py`) — 2026-07-04
- ✅ ACS + AC wired into `PER_TICKER_CHAIN` — 2026-07-04
- ✅ Composite filter in orchestrator — 2026-07-04
- ✅ `rank.py` uses live weights from config — 2026-07-04
- ✅ `config/stage_weights.json` + `scripts/tune_weights.py` (champion-challenger) — 2026-07-04
- ✅ Crash-handler / ingest / DEMO_MODE robustness fixes — 2026-07-04
- ✅ Trace `SCHEMA_VERSION` bumped to 3 — 2026-07-04
- ✅ NIFTY 500 universe + `STOCKYA_UNIVERSE=custom` file loader — 2026-07-05
- ✅ Composite threshold τ tuned 0.35 → 0.28 — 2026-07-05
- ✅ Empty-state UI unified into `ClosestToFiringPanel` (killed NearMiss + ReadyToBreak + EarlySignal panels) — 2026-07-05
- ✅ Picks-response `PICKS_SCHEMA_VERSION` bumped to 5 — 2026-07-05
- ✅ `.env.example` default flipped to `DATA_SOURCE=yahoo` (live pull) — 2026-07-05
- ✅ `start.bat` auto-heals missing `backend\.env` — 2026-07-05
- ✅ Adaptive per-ticker scan windows in `[ACS]` and `[AC]` via `indicators.adaptive_windows()` — 2026-07-05 (supersedes the earlier fixed `(10, 20, 40)` sweep)

**Still open (roughly in priority order):**

1. **Write `backend/stages/wyckoff.py`** — Phase A→D classifier from
   PRINCIPLES §2.1. Return `StageResult` with `score` = phase confidence ×
   phase-preference weight. Wiring: add to `PER_TICKER_CHAIN` and to
   `config/stage_weights.json` (currently `"WY": 0.00`).
2. **Write `backend/stages/vsa.py`** — trigger with three sub-rules
   (SOS / pocket-pivot / no-supply). Lift `_check_pocket_pivot_today` from
   `rank.py` into `indicators.py` first.
3. **Write `backend/stages/avwap.py`** — one new indicator
   `anchored_vwap(df, anchor_idx)` + a scored stage.
4. **Write `backend/stages/exit_watch.py`** and add a call site in
   `backend/nightly.py` (17:15 IST slot, after the picks-render step).
5. **Frontend:** repoint `EarlySignalPanel.tsx` to consume `[EX]` output
   in addition to `volume_spike_event`.
6. **Backtest:** run the tuner over 12 months to build a real champion
   metric in `config/stage_weights.json` (currently `champion_metric.value:
   null` — first tuner run will bootstrap).
7. **Local OHLCV cache** — on corporate, `DEMO_MODE=1` works but doesn't
   give real prices. Need a `STOCKYA_OHLCV_DIR` with browser-downloaded
   bhavcopy or a personal-laptop-built cache.

## Validation Already Run (2026-07-04 evening)

- `python -m compileall backend middleware scripts` — clean.
- Import smoke on `pipeline`, `stages`, `orchestrator`, `rank`,
  `tune_weights` — all resolve.
- `DEMO_MODE=1 fetch_ohlcv('HDFCBANK.NS')` → 252 rows synthetic, no network.
- `scripts.tune_weights` dry-run → "refuse: 0 outcomes < 20" (correct).
- **End-to-end pipeline run not performed** — corporate firewall constraint
  in `memory/feedback_no_live_runs.md`.
