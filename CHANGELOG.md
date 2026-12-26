# Changelog

## 2026-12-25 — Strong-Base v2 (3m–1y Positional Momentum) & Weinstein Stage-4 `E3` Exit Monitor

Motivated by an empirical autopsy of 72 Aug–Sep 2026 `portfolio_weekly.csv` recommendations (`69.4%` stopped / `77.8%` negative) followed by a **4-year (`2022-12 → 2026-12`) 118-stock (`89` Top-350) real-NSE walk-forward benchmark** (next-session OPEN fills, `30 bps` RT cost, strict out-of-time `2022–2024` vs `2025–2026` + `[-top1]` outlier controls). Every behavioral upgrade is behind an env-var kill switch.

### 1. Daily Strong-Base v2 + 1-Year (`250d`) Positional Lifecycle (`backend/accumulation_watchlist.py`)
- **Strong-Base promotion guard (`STOCKYA_STRONG_BASE_GUARD=1`, `=0` restores v1):**
  - Raised `MIN_WATCH_DAYS` from `5 → 10` (`LEGACY_MIN_WATCH_DAYS=5`, `COLD_START_LOOKBACK_BARS=35`).
  - Added multi-month 60-day base structure checks at Watchlist → BUY promotion: `base60_depth_pct <= 28.0%`, `higher_low_60d` (`lo20 >= lo60 * 0.995`), and `MA50 > MA150` with rising `ma50_slope > 0%` (explicitly preserving `pos52 <= 80%`, which proved critical OOS in `2025–2026`).
  - **4Y Top-350 Proof (6M hold, `n=76`):** Win **`70.3% → 80.3%`** (`80.0%` excl top-1), Med **`+8.0% → +10.5%`**, Mean **`+11.2% → +14.9%`** (`+13.4%` excl top-1), `<=-15%` crashes **cut 72% (`9.3% → 2.6%`)**; untouched OOS `2025–2026` Win **`65.6% → 74.4%`**, Mean **`+6.3% → +8.4%`**, `<=-15%` **`8.2% → 2.6%`**.
- **1-Year (`250d`) positional Active BUY lifecycle:** Extended `ACTIVE_BUY_MAX_HOLD_DAYS` `90 → 250` (`+25% / +50%` milestones alongside `+20% / +30%`). First `10` sessions enforce tight `20d` base-floor invalidation (`failed_breakout`); after day `10`, switches to structural `60d` base floor (`base60_floor * 0.97`), requires `close < MA50` for distribution/flow eviction, and widens trend loss to `< 0.92 * MA150` so multi-month leaders survive routine index pullbacks.
- Surfaced read-only `ma50_slope_pct`, `base60_depth_pct`, `lo60`, `higher_low_60d`, `rs_120d`, and `flags.sb` in `build_technical_metrics`.

### 2. Weinstein Stage-4 `E3` Positional Exit Monitor & Weekly Base-Floor Integrity (`backend/weekly_accumulation.py`, `backend/orchestrator.py`)
- **Weinstein Stage-4 `E3` Exit Monitor (`STOCKYA_STAGE4_POSITIONAL_EXIT=1`, `=0` restores legacy `E2`):** Extended `WEEKLY_MAX_HOLD_WEEKS` `26 → 52` (`1y`, `+25% / +50%` milestones). Demoted `weak_below_10wMA` and `1w_test_30wMA` from RED to **AMBER (`weakening`)** (fixing premature Oct-2026 shakeouts on `BOSCHLTD`, `ENGINERSIN`, `ZYDUSLIFE`); RED `exit_alert` now fires only on `stage4_30w_rollover` (`>=2w < 30w MA & ma30_sl <= 0`), `3w_below_30w_obv_neg`, `2w_deep_below_30w` (`< 0.94 * MA30 & CMF < 0`), or `stage3_dist_dump` (`>=3` dist wks in `6w < 10w MA & CMF < 0 & OBV20 < 0`).
  - **4Y Proof vs Legacy `E2-26w`:** Daily Strong-Base v2 Mean **`+7.3% → +21.5%`** (`+18.4%` excl top-1), Med **`-1.1% → +7.2%`**, `>=+50%` **`2.4% → 16.2%`**, Avg Hold `13.7w → 31.7w`, 4Y 10-slot Port **`+69.0% → +107.7%`** (`MaxDD -13.1%`), OOS `2025–2026` Port **`+10.7% → +18.3%`**. Weekly `W-A + PP` Mean **`+7.0% → +15.3%`**, 4Y Port **`+64.8% → +83.6%`**.
- **Weekly Base-Floor Integrity (`STOCKYA_WEEKLY_BASE_FLOOR_GUARD=1`, `=0` disables):** Requires `>= 6` of strictly prior `8` completed weeks `>= 30w MA` (`wks_above_ma30_8 >= 6`), improving 3m/6m/1y Mean and cutting worst 6m drawdown `-52.2% → -40.2%`.
- Reused `^CNX100` `index_close` in `orchestrator.py` (zero extra network calls) to attach read-only `rs_13w`, `rs_26w`, `base12_depth_pct`, `higher_low_12w`, `wks_above_ma30_8`, and `off_hi52w_pct` to `WeeklyMetrics`.

### 3. Clean Numeric 3m–1y Frontend Upgrades (`frontend/src/`)
- Updated `types.ts`, `PicksPage.tsx`, `ActiveBuysPanel.tsx`, `AccumulationWatchlistPanel.tsx`, `TechnicalMetricsDrawer.tsx`, and `WeeklyAccumulationPanel.tsx` for 3m–1y positional framing (`250d` / `52w`, `+25% / +50%` milestones with fallback, `60d` / `12w` base depth & higher-low metrics, `MA50` slope, `RS-120d` / `RS-13w/26w`, `SB:1/0` flag, and Stage-4 exit labels).

### 4. Verification & Learnings
- Recorded full Aug–Sep autopsy, 4-year Strong-Base + Stage-4 proof, and explicitly rejected OOS failures (`pos52 > 80%`, `45/60` day count, hard Weekly `base12_depth`/`26w`/`RS` gates) in `learnings.md`.
- **Verification:** `compileall` clean; **346/346** backend unit tests (`+3` new tests in `test_accumulation_watchlist.py` & `test_weekly_accumulation.py` covering Strong-Base v2, Stage-4 `E3`, Weekly base-floor guard, and all 3 kill switches), **33/33** `scripts/test_pre_breakout_accuracy.py`, frontend `tsc -b && vite build` clean (0 errors).

## 2026-12-21 — Parallel Weekly Self-Normalized Accumulation Pilot (`W-A` + Weekly PP), 2-Tier `E2` Exit Alerts, Volume-Weighted Weekly NSE Delivery & Institutional Benchmark

Shipped in parallel alongside the live Daily Early-Accumulation Watchlist (live Daily BUY rules are **unchanged** until live parallel tracking confirms superiority). Incorporates external engineering review controls: completed weeks only, strictly self-excluding weekly benchmarks, zero fixed `+12%` breakout-week cap, 2-tier advisory `E2` exit alerts, display-only volume-weighted weekly NSE delivery %, and next-session open + 30 bps cost-adjusted apples-to-apples benchmarking.

### 1. Parallel Weekly Self-Normalized Engine + 2-Tier `E2` Exit Monitor (`backend/weekly_accumulation.py`)
- **`to_completed_weeks`**: resamples daily OHLCV to Friday-ending weeks (`W-FRI`) and drops any partial Mon–Thu in-progress week (`current_week_in_progress=True`).
- **Strictly self-excluding benchmarks (`compute_weekly_features`, `_prior_pctile`)**: excludes breakout week `w` from its own 13-week ceiling (`hi13w_prev`), prior 4-week range & 52-week tightness percentile (`rng4w_pctile <= 50` or `<= 2.3x` weekly ATR), 10-week median volume (`vol_med10`), 52-week volume percentile (`>= 70`), and 10-week max red-week volume (`weekly_pp`). Drops any fixed raw-% breakout-week cap. Toggleable via `STOCKYA_WEEKLY_ENGINE=0` and `STOCKYA_WEEKLY_POCKET_PIVOT=0`.
- **2-Tier Pilot `E2` Volume-Weakening Alerts (`evaluate_weekly_exit_alert`, `evaluate_e2_for_ohlcv`)**:
  - `intact` (green), `weakening` (amber: hold & review on 1st weak week `< 10w MA`, `2+` dist weeks in `6w`, or `< AVWAP-26w`), and `exit_alert` (red: review for exit next tradable session on `2w` weak close `< 10w MA`, close `< 30w MA`, `2w` negative CMF+OBV `< AVWAP-26w`, `3+` dist weeks in `6w` `< 10w MA`, or broken 4w base floor).
  - Attached to both **Weekly Pilot Active BUYs** (`data/weekly_accumulation.json`, registered in `backend/data_archive.py`) and existing **Daily Persistent Active BUYs** (`weekly_exit_alert` in `backend/orchestrator.py`).

### 2. True Volume-Weighted Weekly NSE Delivery % (`backend/delivery.py`)
- Added `all_weekly_delivery_ratios(as_of_week_ending=None)` computing exact `sum(deliverable_qty) / sum(traded_qty) * 100` across each Friday-ending week's sessions (per NSE EOD CM spec) + strictly prior 10-week median. Surfaced **display-only** in the click-to-inspect weekly metrics drawer — **never vetoes a BUY**.

### 3. Frontend Parallel Pilot Panel & E2 Badges (`frontend/src/`)
- Added `WeeklyAccumulationPanel.tsx` (Weekly Active BUYs + collapsible Weekly Coils + collapsible E2 Exits + click-to-inspect `WeeklyMetricsDrawer` with display-only Weekly NSE Delivery %), wired into `PicksPage.tsx` and `middleware/schemas.py` (`PicksResponse.weekly_accumulation`).
- Updated `ActiveBuysPanel.tsx` and `types.ts` to surface pilot `E2` `EXIT ALERT` / `WEAKENING` badges on live Daily Active BUYs.

### 4. Institutional Apples-to-Apples Benchmark & Tests (`scripts/benchmark_weekly_vs_daily.py`, `backend/tests/test_weekly_accumulation.py`)
- **Benchmark (111 unique real NSE stocks: 40 Winners + 32 Balanced + 39 Losers, `2025-01 → 2026-12-18`, next-session OPEN fills, 30 bps RT cost, frozen thresholds):**
  - **Entry Comparison (Fixed 18w ~4m Hold):** `Daily v1` (`n=37`, Win `59.5%`, Med `+4.7%`, Mean `+4.2%`, Port `+9.4%`, `13/39` losers) vs `Weekly W-A + PP` (`n=34`, Win **`70.6%`** / **`79.3%`** mature, Med **`+6.2%`** / **`+9.0%`** mature, Mean **`+8.6%`** / **`+10.5%`** mature, Port **`+31.6%`**, `7/39` losers, `5/40` winners at `100%` 4m win). On `BALANCED30` alone, `Daily v1` led (`+24.0%` vs `+13.5%`), confirming parallel pilot deployment.
  - **Exit Comparison (Identical `W-A + PP` Entries):** `4m + E2 Early` slashed `<= -15%` crashes `11.8% → 2.9%` (`18.9% → 0.0%` on Daily) and `PortDD -11.7% → -7.3%`; `E2 Trailing (26w)` lifted Mean `+8.6% → +12.3%` and Port `+31.6% → +47.1%` (`WINNER40` Med `+63.2%`, `2026` Port `+41.3%`, `0.0% <= -15%`).
- **Verification:** `compileall` clean; **343/343** backend unit tests (`+6` in `test_weekly_accumulation.py`), **33/33** `scripts/test_pre_breakout_accuracy.py`, frontend `tsc -b && vite build` clean (0 errors).

## 2026-12-21 — Aligned Volume-Accumulation Engine: AVWAP-90 Guard, Persistent Active BUYs, Any-Day Replay, Clean Numeric UI & Dead-Code Pruning

Owner alignment (`/grill-me`, 2026-12-14 → 2026-12-21): *"pure deterministic mathematical volume-accumulation confirmation — no AI essays, no lagged data for data's sake; open any day of the week (weekday/weekend); real moves must stay live (Safe Entry / Missed Early Entry / Failed); 3–4 month positional framing (+20–30%); simple clean numeric UI with click-to-inspect metrics; permanently remove disabled legacy pages."*

### 1. Verified pure volume-accumulation upgrade (`backend/accumulation_watchlist.py`)
- **Benchmarked 16 pure OHLCV candidates** across 30 non-CUPID real NSE stocks (`2025-Apr → 2026-Dec`, exact `^CNX100` regime).
- **Shipped:** Base-low 90-bar Anchored VWAP institutional cost-basis hold (`close >= avwap_90` and `avwap_90_slope >= 0%`, `PRINCIPLES §2.3`) at BUY promotion — lifted Win **71% → 74%**, Stop **29% → 26%**, T2 **38% → 42%**, `E[R]` **+0.46R → +0.54R**, Regime-OFF win **75% → 83%**. Reversible via `STOCKYA_AVWAP_PROMO_GUARD=0`.
- **Rejected (kept out of gating):** `RS-60d >= 0%` vs Nifty 100 (dropped Win **71% → 65%**, `E[R]` `+0.46R → +0.37R`, 60d median `+5.9% → +1.9%` by killing quiet Stage-1 breakouts), `VCP r10/r30 <= 0.75`, and `AD-30d > 0`. `RS-60d` is surfaced read-only in the click-to-inspect technical metrics drawer (reusing `[RG]`'s `^CNX100` fetch).

### 2. Persistent 4-State Lifecycle & Any-Day Multi-Session EOD Replay (`backend/accumulation_watchlist.py`, `backend/trading_day.py`, `middleware/picks.py`, `backend/catchup.py`, `backend/orchestrator.py`)
- Upgraded `data/accumulation_watchlist.json` to schema v2 (backward-compatible with v1) with persistent **`active_buys`**:
  - Promoted BUYs stay live across days/weeks tagged **`SAFE ENTRY`** (`<= +5%` vs trigger) or **`MISSED EARLY ENTRY`** (`> +5%` vs trigger), with live **`INTACT` / `SELLING WARNING`** flow check, **`support_floor` / `invalidation_floor`**, and **3–4mo `+20% / +30%` review levels**.
  - Automatic failure eviction to `recent_drops` / `recent_failed_buys` on `failed_breakout` (`<=5d`), `failed_support`, `distribution_exit` (3d), `flow_reversal`, `trend_broken`, or `expired_horizon` (`90d`).
- **Any-day causal EOD replay:** `update_watchlist_from_run` automatically replays up to `15` missed completed EOD sessions chronologically in-memory (zero extra network fetches). Added `latest_completed_trading_day_iso` so clicking **Refresh** or opening on Saturday/Sunday runs cleanly through Friday's completed EOD close + best-effort NSE Delivery % & Bulk/Block Deals refresh. Raised default `STOCKYA_CATCHUP_MAX_DAYS` from `1` → `5`.

### 3. Clean Numeric UI with Click-to-Inspect Metrics (`frontend/src/`)
- Added `ActiveBuysPanel.tsx` and shared `TechnicalMetricsDrawer.tsx` (structured numeric grid: Structure & Trend, Volume & Cost Basis, Accumulation Flow, and binary gate flags `HR/DV/LTV/MF/AC/CS/BR/PP` — zero AI prose).
- Restored compact numeric `RegimeBanner.tsx` (`GREEN MARKET` / `RED MARKET · CAUTION`), simplified `AccumulationWatchlistPanel.tsx` & `PicksPage.tsx` (removed Section 2 clutter & short-term `+8%/+16%` flip targets from main flow).

### 4. Legacy Dead-Code Pruning (24 files + 3 directories removed)
- Permanently removed the 4 commented-out legacy pages (`BacktestPage`, `DataHealthPage`, `PositionsPage`, `PriceTrendPage`), 11 dead panels/components (`ClosestToFiringPanel`, `CoiledAccumulatorsPanel`, `DataHealthPill`, `DeliveryWeightedPicks`, `NotActionablePanel`, `PickFollowupTable`, `PositionCard`, `PullbackSetupsTable`, `Section2Dashboard`, `StrategyTabs`, `StrengthBar`), `frontend/src/features/price-trend/*`, `backend/price_trend/*`, `middleware/price_trend.py`, and `backend/tests/test_price_trend.py`.

### Verification
- `compileall` clean; **337/337** backend unit tests (`+4` in `test_accumulation_watchlist.py`), **33/33** `scripts/test_pre_breakout_accuracy.py`, `scripts/benchmark_regimes.py --mode watchlist` (`2/2`, `100%` win, `+1.31R`), and frontend `tsc -b && vite build` clean (0 errors).

## 2026-12-13 — Option 1: Stateful Early-Accumulation Watchlist (`Qualify → Track → Drop → Promote to BUY`)

Owner ask: *"all the stocks recommended mostly were distribution (profit booking) not accumulation ... option one: have a watchlist qualify and drop it and promote to buy; even 1/week is good, make it more accurate; main objective — catch it early, okay to wait."*

### Root-cause diagnosis (139 non-CUPID real NSE events)
- Median legacy pick was already **+50.1% off its 52w low** (80th percentile of 52w range, +21% over 6m, 88% already −4.2% below 20d high, 57% negative 20d CLV) — classic post-rally profit-booking caused by ranking bonuses (`MA 50>150>200`, `Top 90d RS`, `OBV-180d`) combined with surfacing unconfirmed `BR=False` coils (`85%` of picks, `66–70%` stop-out rate).

### 1. Stateful Early-Accumulation Watchlist engine (`backend/accumulation_watchlist.py`)
- Persists atomically to `data/accumulation_watchlist.json` (idempotent on same-day refreshes; `persist=False` in `DEMO_MODE=1`; registered in `backend/data_archive.py`).
- **Qualify early (before the +50% profit-booking zone):** `close` within `[−5%, +18%]` of `MA150`, `MA150` slope `>= −1.5%`, `180d return <= +40%`, `52w range position <= 80%`, tight `20d range <= 14%`, `ATR <= 5.0%`, quiet/coiling tape (`vol_5/50 <= 0.85` or `[AC]`/`[CS]` pass), emerging positive flow (`OBV-20d > 0` or `UD-20d >= 1.10` or `EWM-10 > 0.05`, `OBV-90d >= 0`, `CMF-21d >= −0.05`), clean `[HR]`/money-flow, no weak NSE delivery churn. Anchors `support_floor` to base low (never ratchets down on slow bleeds). Cold-start seeding reads strictly prior bars (zero lookahead).
- **Track patiently (`MIN_WATCH_DAYS=5`, `MAX_WATCH_DAYS=50`):** tracks `days_watched`, `armed` status, distance to 20d pivot, base floor, `OBV-20d`, `CMF-21d`, NSE delivery %, and 0–100 `watch_score`.
- **Drop with explicit reason (`recent_drops` audit log):** `broke_support` (`close < support * 0.985`), `money_flow_dist` (3-session hysteresis so 1–2d shakeouts inside intact bases like `DIVISLAB` aren't dropped prematurely), `delivery_churn` (3-session weak delivery), `flow_turned_negative`, `ma150_falling` (`< −2%`), `below_ma150_floor`, `vol_blowout` (`ATR > 6%`), `ran_away_extended`, or `stale_base` (`>= 50d`).
- **Promote → BUY (sole source of `Today's Picks` when enabled):** watched `>= 5` clean sessions + rising floor (`close > MA150` & `MA150 slope >= 0%`) + clean `[HR]/[DV]/[LTV]`/money-flow + `OBV-90d > 0` + `OBV-20d > 0` + `CMF >= 0` + `close <= +12% vs MA50` + anti-climax ignition candle (`up-day`, upper-40% close `>= 0.60`, `1.25x <= vol/ADV50 <= 3.5x`) firing either `[BR]` breakout or early `pocket_pivot` within `−2.5%` of 20d pivot & `>= MA20`. Reversible via `STOCKYA_ACCUM_WATCHLIST=0`.

### 2. Orchestrator, ranker, buy-readiness, DTOs, summaries & UI
- **`backend/orchestrator.py` & `backend/stages/rank.py`**: wires `update_watchlist_from_run` + `score_promoted_survivors` as Phase 2 when `STOCKYA_ACCUM_WATCHLIST=1`; eliminates unconfirmed coils and `lead_watch` fallbacks from `Today's Picks`; attaches `accumulation_watchlist` snapshot to `picks_<date>.json` and `backend/run_summary.py`.
- **`backend/buy_readiness.py` & `backend/stages/hypothesis.py`**: threads `watchlist_origin` onto promoted picks and recognizes vetted watchlist `pocket_pivot` / `breakout` promotions in Layer 1 & Layer 3 while preserving all integrity, `MA150 >= 0`, and money-flow guards.
- **`middleware/schemas.py` & `frontend/`**: added optional `watchlist_origin` (`Pick`) and `accumulation_watchlist` (`PicksResponse`); built `frontend/src/components/AccumulationWatchlistPanel.tsx` (active watchlist table with Armed/Building stage, Pivot, Support, 52w Pos, Flow, Delivery %, Score + collapsible Dropped audit strip) and updated `PickCard.tsx` and `PicksPage.tsx`.
- **`scripts/benchmark_regimes.py`**: added `--mode watchlist` (default) alongside `--mode daily`.

### Verification (real NSE multi-regime walk-forward + tests)
- **30 non-CUPID real NSE stocks (2025-Apr → 2026-Dec, `^CNX100` regime):** Win rate **40% → 71%** (`+31 pp`), stop-out **60% → 29%**, T2 **17% → 38%**, `E[R]` **−0.20R → +0.46R** (`+0.44R` runner), Med30 **−1.4% → +4.1%**, Med60 **−1.7% → +5.9%**, post-drop Med30 **−0.3%** (`n=67`), catching `DIVISLAB` (`+36%` MFE), `BHARATFORG` (`+49%`), `BHEL` (`+25%`), `AUROPHARMA` (`+24%`), `TITAN` (`+21%`), `ABB` (`+19%`).
- **`test_data/18months` (5 official NSE CSVs, `--mode watchlist`):** `2/2` promoted BUYs (`100%` win, `0%` stop, `+1.31R` std / `+1.26R` runner, Med30 `+13.3%`, Med60 `+16.2%`).
- **Tests & Build:** **344/344** backend unit tests (`+6` in `backend/tests/test_accumulation_watchlist.py`), **33/33** `scripts/test_pre_breakout_accuracy.py`, `compileall` clean, frontend `tsc -b && vite build` clean.

## 2026-12-11 — Broad Multi-Regime Structural Invariants, Anti-Overfitting Benchmark Harness & Durable Learnings

Follow-up to the earlier 2026-12-11 multibagger upgrades, grounded in a **31-stock × ~380-session offline multi-regime walk-forward** (`n=141` real NSE events across 2025-Apr → 2026-Dec, paired with actual `^CNX100` 50d-MA regime history: 54.5% ON / 45.5% OFF) rather than any single stock or quarter. Offline-verified: **338/338** backend unit tests (`+9` in `backend/tests/test_structural_invariants.py`), **33/33** `scripts/test_pre_breakout_accuracy.py`, `compileall` clean, and `scripts/benchmark_regimes.py` smoke-verified on `test_data/18months` with zero warnings. All behavioral changes are reversible via env vars.

### 1. Universal Weinstein 150-day MA floor guard (`backend/stages/rank.py`, `backend/buy_readiness.py`)
- Multi-regime audit showed entries with a declining 150d MA (`ma150_slope < 0`, `n=12` across 7 sectors & all 4 periods) had **25% win rate, 75% stop-out, 0% T2, `E[R] = -0.64R`, Med60 `-5.5%`** (vs `ma150_slope >= 0`: `43%` win, `19%` T2, `+0.55R` better; `BUY` with `MA150 >= 0`: `54%` win, `38%` T2, `+0.58R`). Because `[LT]` is soft and `_weinstein_stage` mapped `close > MA150 & slope < -1% & pc30 >= 0` to `"undefined"`, bear-market bounces above falling 150d MAs bypassed both `[LT]` and `buy_readiness`.
- `rank.py` now stashes `ma_30w_slope_pct` (from `_vs` / `[LT]` fallback, zero recompute) on `confirmation_components`; `buy_readiness._assess_structure` fails Layer 1 Structure when `ma_30w_slope_pct < lt_flow.MA150_SLOPE_MIN` (`0.0%`). Reversible via `STOCKYA_MA150_FLOOR_GUARD=0`.

### 2. Zero-crossing-safe 30d OBV & 30d Chaikin A/D line + CMF/A-D coherence (`backend/volume_signals.py`, `backend/smart_money.py`, `backend/buy_readiness.py`)
- Migrated remaining legacy cumulative ratios in `volume_signals.py` (`obv_slope` 30d and `ad_slope` 30d) to zero-crossing-safe `obv_norm_slope_pct(..., 30)` (fixed 5 live A/D sign flips in the 31-stock audit) and updated `smart_money.distribution_warning` to prefer `obv_90d_norm_slope_pct` over legacy `obv_90d_slope_pct`.
- Calibrated `smart_money.AD_SLOPE_DISTRIBUTION_MAX = -25.0` for the normalized 30d regression scale and added CMF/A-D coherence in both `smart_money.py` and `buy_readiness.py`: when `CMF-21d >= 0` (net buying at the close over the last 21 sessions), A/D-line slope alone does not contradict CMF into a false `avoid:distribution`. Rescued `n=19` non-CUPID false-avoid setups (`58%` win, `37%` T2, `+0.27R`, Med30 `+4.8%`) while keeping true distribution (`n=27`, `-0.23R`, `11%` T2) blocked.

### 3. Confirmed `[BR]` breakout ranking priority (`backend/stages/rank.py`)
- Added Bonus #8 (`"Breakout trigger confirmed today ([BR])"`) in `rank_survivors` so confirmed `[BR]` breakouts aren't systematically outranked for Top-N slots by unconfirmed coils (`BR=False`, which retain `AC` + `stealth_demand` bonuses while breakouts end the dry-up). Reversible via `STOCKYA_BR_RANK_BONUS=0`.

### 4. Regime-CAUTION honest half-risk sizing (`backend/stages/hypothesis.py`, `backend/orchestrator.py`, `middleware/schemas.py`)
- Threads `regime_passed=regime.passed` from `orchestrator.py` into `build_pick_payload`. When `regime_passed is False` (`^CNX100 <= 50d MA`) and `STOCKYA_REGIME_HALT=0`, preserves the owner's 2026-08-31 non-halt policy while enforcing Stockiya's own `"trade smaller"` caution banner by scaling account risk by `REGIME_OFF_RISK_MULT=0.5` (`1.0% → 0.5%` core; `0.5% → 0.25%` high-vol) and emitting `regime_caution_note` (added to `Pick` DTO). Halved Regime-OFF account drag (`-10.11% → -5.06%`) across all 4 periods. Reversible via `STOCKYA_REGIME_HALF_RISK=0`.

### 5. Anti-overfitting governance infrastructure (`scripts/benchmark_regimes.py`, `learnings.md`)
- Added reusable strictly-offline multi-regime walk-forward harness `scripts/benchmark_regimes.py` (reads NSE Quote-Equity CSVs, standard OHLCV CSVs, or Yahoo JSONs; slices by verdict, volatility lane, Regime ON/OFF, half-year period, and automatically runs an anti-outlier check excluding the top-1 winner).
- Created `learnings.md` using `.agents/skills/weekly-learn/SKILL.md`'s `Concrete / Observation / To-be-watched` taxonomy — including explicitly documenting rejected hypotheses (e.g. `[AC]` prior-base fallback, which added `n=14` noisy events at `29%` win / `-0.32R`) and parameters locked against hand-tuning until `data/traces/outcomes.jsonl` ripens for `scripts/tune_weights.py`.

## 2026-12-11 — OBV Zero-Crossing Fix, Stage-2 Continuation Resets, Half-Risk High-Vol Lane & Trailing Runner

Motivated by a 479-session walk-forward autopsy of `CUPID.NS` (2025–2026 42.6× rally where live v3 surfaced `0/479` days) cross-checked against 750 sessions of 5 non-CUPID 18-month NSE stocks (`AUROPHARMA`, `BHARATFORG`, `BHEL`, `TITAN`, `UNITDSPR`). Offline-verified: **329/329** backend unit tests, **33/33** `scripts/test_pre_breakout_accuracy.py`, `compileall` clean, Pydantic `Pick.model_validate` clean. All new behavioral knobs are reversible via env vars.

### 1. Zero-crossing-safe OBV-90d across all decision sites (bug fix)
- **`backend/stages/lt_flow.py`**: migrated Check 1 and margin calculation from legacy `obv_slope_pct` (which inverted sign across zero on Stage-1→2 turnarounds, e.g. reporting `-628.9%` when OBV climbed from `-49.5M` to `+261.7M`) to zero-crossing-safe `obv_norm_slope_pct` (matching `[LTV]` and `early_accumulation`). Recalibrated `OBV_90D_SLOPE_MIN=5.0` and widened full-credit margin span `OBV_90D_MARGIN_SPAN=30.0` (full 1.0 credit at `+35%` norm OBV-90d, since median positive norm OBV across 850 real NSE bars is `+47.3%`). Legacy `obv_90d_slope_pct` stays in `features` for trace back-compat.
- **`backend/volume_signals.py`**: switched StrategySignal OBV-90d card, `long_score_parts`, and `_classify_entry_timing(..., obv_slope_90d=...)` to zero-crossing-safe `obv_norm_slope_90d_pct` / `obv_norm_slope_180d_pct` (stops turnaround stocks from being falsely stamped `"late — institutions distributing"`).
- **`backend/stages/rank.py`**: switched Bonus #2 (`OBV-90d >= +5%`) from `obv_slope_pct` to `obv_norm_slope_pct`.

### 2. Healthy Stage-2 continuation resets (`backend/volume_signals.py`)
- Multi-leg Stage-2 leaders with `pc180 > 35%` are now classified as `"mid"` (Stage-2 continuation base) instead of `"late"` when `weinstein_stage == "stage_2_advance"`, normalized `OBV-90d >= 5.0%`, `pc30 <= 22.0%`, `close_vs_ma50_pct <= 20.0%`, and short-term base/demand evidence is present (`vdu` / `pocket_pivots >= 1` / `price_tightness <= 18%` / `cmf >= 0`).
- Preserves all exclusions for `stage_3_top`, Stage-4 `"missed"`, negative-OBV distribution-into-strength, and extended vertical chases. Keeps `rank.py` (`EXCLUDE_LATE_ENTRY`) and `buy_readiness.py` (`_EXTENDED_TIMINGS`) in lockstep. Reversible via `STOCKYA_STAGE2_CONTINUATION=0`.

### 3. Half-risk high-volatility lane (`backend/stages/rank.py`, `backend/stages/hypothesis.py`, `backend/position_sizer.py`, `middleware/schemas.py`)
- Confirmed composite survivors (`S >= COMPOSITE_TAU`) with `3.0% < ATR <= 5.0%` (`HIGH_VOL_ATR_PCT_MAX=5.0`) are admitted into `volatility_lane="high_vol"` and sized at **`0.5%` account risk** (`HIGH_VOL_ACCOUNT_RISK_PCT=0.005`, half of core `1.0%`) to cushion NSE mid/small-cap overnight gap-through risk.
- `rank_lead_fallback` (`lead_watch`) stays strictly capped at `MAX_PICK_ATR_PCT=3.0%`. Reversible via `STOCKYA_HIGH_VOL_LANE=0`.

### 4. Share-count-aware trailing runner leg (`backend/position_sizer.py`, `backend/stages/hypothesis.py`, `backend/positions_view.py`, `middleware/schemas.py`)
- `size_position(..., runner_fraction=0.25)` splits `50%` T1 / `25%` T2 / `25%` trailing runner when `shares_total >= 4`, keeps `1` trailing runner share (instead of rounding to `0`) when `2 <= shares_total < 4`, and leaves `shares_runner=0` when `shares_total == 1` or `runner_fraction == 0.0` (default).
- `hypothesis.py` engages the runner when `STOCKYA_TRAILING_RUNNER=1` (default ON; `=0` disables) and adds `exit_schedule["runner"]`. `positions_view._action_for(..., shares_runner>0)` raises stop to `T1` at T2 hit and trails the runner on volume exit-watch.

### Walk-forward verification
- **`CUPID.NS` (479 sessions, 2025–2026):** `0` → `3` confirmed picks, capturing both `2025-07-11` (`₹23.70`, `S=0.356`, `BUY`, `0.50%` risk, `T+30 +42.8%`, peak `+1,895.6%`) and `2025-11-07` (`₹52.08`, `S=0.342`, `BUY`, `0.50%` risk, `T+30 +69.6%`, peak `+779.6%`), while `buy_readiness` honestly marked `2026-02-26` (`CMF -0.16`) as `avoid`.
- **5 non-CUPID NSE 18-month stocks (750 sessions):** `13 → 23` confirmed picks (only `4` in `high_vol`, `3` `BUY` verdicts), median T+30 improved `+5.4% → +6.5%`.
- New tests: `backend/tests/test_multibagger_fixes.py` (17 tests).

## 2026-11-26 — v4 Bounded-Profile Architecture (350 stocks, 1 file/stock, 30-day demand, daily run logs, 3-hour runtime fix)

Owner ask: fix the ~3-hour load time, build a daily volume-only profile for 350 stocks with bounded disk usage (1 file per stock + compact dated summary + archive/purge), digest & trash historical per-day traces, focus on 30-day forward demand, and write one clear daily refresh log showing completed vs remaining steps.

### 1. Speed & concurrency fixes (3h → ~15–30s daily incremental on bhavcopy)
- **Single-flight lock + 10-min pre-16:00 cooldown** (`middleware/picks.py`): `_GEN_LOCK` stops overlapping `/api/picks` requests from stacking duplicate scans.
- **Startup catchup capped** (`backend/catchup.py`): `STOCKYA_CATCHUP_MAX_DAYS=1` (today only, stopping 30-day startup backfill storms) and wrapped in `bhavcopy_fetch.offline_session` when `DATA_SOURCE=bhavcopy`.
- **Vectorized bhavcopy pivot** (`backend/bhavcopy_fetch.py`): replaced `df.iterrows()` in `pivot_and_merge` and `_emit_mto`, and short-circuited `pivot_and_merge` when 0 new raw files were downloaded.
- **Top-350 universe cap** (`backend/universe.py`): `STOCKYA_UNIVERSE_LIMIT=350` (top 350 from `config/universe_custom.txt`; `0` = unlimited).

### 2. Per-stock rolling profile (`backend/stock_profile.py` → `data/profiles/<SYMBOL>.jsonl`)
- Replaces the 450-files/day `data/traces/run_<date>_<ticker>.jsonl` explosion (`STOCKYA_LEGACY_PER_DAY_TRACES=0` by default in `backend/pipeline.py`).
- **One file per stock (~350 files total, flat forever)**, capped at `STOCKYA_PROFILE_KEEP_DAYS=90` trading days (~12 MB total).
- Computes pure volume-only 30-day demand signals (`accum_streak`, `accum_days_15`, `score_trend_5d`, `demand_30d_score` 0–100) from each stock's rolling history.
- CLI `python -m backend.stock_profile migrate-legacy --trash` extracts valid historical rows from old `data/traces/run_*.jsonl` files, skips truncated traces, and deletes the old files (never touches `outcomes.jsonl`).

### 3. Daily summary, T+30 outcomes, daily progress log & bounded retention
- **Daily summary** (`backend/run_summary.py`): `data/summaries/summary_<date>.md` now includes a top-10 **30-day high-demand accumulation watch** table from the 350 rolling profiles.
- **T+30 outcome horizon** (`backend/stages/outcome.py`): `HORIZONS_DAYS = [30, 90, 180]`.
- **Daily refresh log** (`backend/run_logger.py`, wired in `middleware/picks.py`, `backend/catchup.py`, `backend/orchestrator.py`): writes `data/logs/run_<YYYY-MM-DD>.log` (one file per day, overwritten cleanly on refresh) with 7-step completed/remaining progress and per-50-stock scan updates; rotating server log at `data/logs/middleware.log` (5 MB × 2).
- **Retention & purge** (`backend/data_archive.py`, runs at Phase 8 of every run): erases `bhavcopy_raw`, prunes `legacy_traces` > 7d, prunes `run_logs` > 14d, prunes `MTO_*.DAT` > 45d, archives `summaries` > 30d (purges > 120d), archives `picks` > 60d (purges > 180d).

## 2026-10-15 — Explicit "NOT ANALYZED" roll-up log + owner-populated 450-name universe

Owner asks: *"try one time; if the error is not found, log it and continue, and
write in the log which stocks are not analyzed — how many, what kind of error,
summarized,"* and *"always accurate, no emphasis on speed."* Also populated the
volume universe file.

### Universe: `config/universe_custom.txt` now filled (≈450 names)
The owner-supplied file (the primary `VOLUME_UNIVERSE` source since 2026-10-08)
was shipped as comments-only, so the picker had been falling back to the in-code
`NIFTY_300`. It is now populated with **~450 NSE symbols** (top-by-market-cap,
incl. recent IPOs). Validated with the loader's own rules: 450 parsed, 0
duplicates, 0 dead/renamed stripped (owner used the correct ticker forms). This
IS the volume universe now — the NIFTY_300 fallback is overridden. Nothing in
code changed; the file just has content. To go live: the run machine must
`git pull` (this file is tracked, unlike `.env`) + restart.

### New: per-run "NOT ANALYZED" roll-up  (`backend/orchestrator.py`)
`summarize_data_health` already computed which tickers failed `[I]` Ingest and
why, but the orchestrator only logged a one-line coverage summary and never named
the dropped symbols (in 2-section mode the response key is suppressed too), so a
skipped stock was invisible. `run_universe` now emits, right after the data-health
line:

```
[Phase 1/4] NOT ANALYZED: N of 450 stock(s) not scored today
            (K genuinely lost, J benign short-history). Breakdown:
    missing_source   8  (not in the data-source file / no cached OHLCV)  ->  GROWW.NS, ...
    short_history    3  (too new — fewer bars than the min lookback)     ->  SWIGGY.NS, ...
    network          1  (fetch error)                                    ->  ABC.NS
```

One warning line per reason bucket (network / empty / missing_source / no_price /
no_bars_asof / short_history / crashed / other) with the count, a plain-English
description, and the symbol list (capped at 40/bucket by `summarize_data_health`).
`NOT ANALYZED: none` when all names scored. Pure logging — reads the same
`data_health` dict, touches nothing in selection/scoring/ranking.

### "Try once" clarified — NOT a retry/re-sweep change
The "try once, log, continue" ask is already satisfied for **genuinely dead /
not-found** names: Yahoo delisted symbols are negative-cached after one hit (no
retry), and bhavcopy names missing from the NSE file fail `[I]` once with no retry
loop. Because the owner also chose **accuracy over speed**, the retries + Phase-1.5
re-sweep that recover **transient** failures on *valid* stocks were deliberately
left ON (turning them off is faster but drops real stocks). The slow page is
by-design: it re-analyses all names live on every pre-16:00 load and retries the
flaky ones — that is what keeps the result complete. For the "analyse all 450"
goal, `DATA_SOURCE=bhavcopy` is preferred (no Yahoo 429 drops → better coverage,
and faster as a side effect).

Reversible: nothing gated behind a new flag; the roll-up is additive logging.

## 2026-10-08 — Yahoo: stop looping forever on delisted/renamed symbols (persistent negative cache)

Owner report: a live `DATA_SOURCE=yahoo` run "keeps looping for hours even when it
is delisted" — the log showed the same ~12 dead/renamed NSE names (`L&TFH`,
`UJJIVAN`, `AMARAJABAT`, `GET&D`, `CENTURYTEX`, `IBREALEST`, `CITYUNIONBK`,
`IIFCL`, `IIFLWAM`, `IBULHSGFIN`, `ISEC`, `GUJGASLTD`) re-fetched dozens of times
each, spanning 15+ minutes.

### Root cause
A delisted symbol returns an **empty** frame, which was indistinguishable from a
transient 429-empty, so it was treated as *retryable*:
  - `yf_session.call` retried it **5×** with backoff on **every** fetch window;
  - two windows per symbol (live ~450d + ~730d) doubled that;
  - `orchestrator._resweep_dropped_fetches` `forget()`s then re-fetches every
    `[I] Ingest`-dropped symbol each pass (dead names always drop), only stopping
    early when a pass recovers *zero* — so one lucky transient recovery kept the
    corpses cycling;
  - **nothing was persisted** (empties are never disk-cached, no dead-list), so
    every run / window / pass repeated the whole 5×-retry burn for the same names.

### Fix  (`backend/yf_session.py`, single network chokepoint)
Yahoo always logs the word **"delisted"** for these (both forms: *"possibly
delisted; no timezone found"* and *"…no price data found … symbol may be
delisted"*), so a PERMANENT miss is now told apart from a transient empty:
  - A read-only handler on yfinance's own logger (`_YFDelistWatcher`) captures the
    "delisted" marker **per worker thread** (10-wide fan-out safe). An empty frame
    carrying that marker raises a new `_Delisted` sentinel; a plain under-load
    empty still raises the retryable `_Empty` — so a rate-limited-but-valid symbol
    is **never** blacklisted.
  - `call()` re-raises `_Delisted` immediately — **no retry, no backoff**.
  - **Persistent negative cache** `data/yf_cache/_delisted.json` (symbol →
    first-seen epoch). `history()` short-circuits a cached dead symbol to an empty
    frame with **zero network, zero retry, zero log spam**, for ALL windows and
    across runs. Re-probed once after a TTL so a re-listing / fixed rename recovers
    on its own; a symbol that returns real data clears itself from the list.
  - The orchestrator re-sweep now benefits automatically: `forget()`→re-fetch of a
    dead name hits the short-circuit (instant empty), not a 5×-retry storm.

Fully reversible: `STOCKYA_YF_SKIP_DELISTED=0` restores the old retry-everything
behaviour; `STOCKYA_YF_DELISTED_TTL_DAYS` (default 30) tunes the re-probe window.
One `INFO` line is logged the first time each symbol is blacklisted. The existing
`backend/check_universe.py` remains the way to prune dead names from
`VOLUME_UNIVERSE` for good.

## 2026-10-08 — Volume universe: owner-supplied "top 500 by market cap" file + dead-ticker cleanup

Owner ask: *"which list it is reading? can you clean them — I just need top 500
with market cap,"* and chose to **supply the list themselves**.

### Where the universe comes from  (`backend/universe.py`)
`VOLUME_UNIVERSE` is now sourced in priority order:
  1. **Owner file `config/universe_custom.txt`** — the top-500-by-market-cap list.
     One symbol per line, `.NS` optional, `#` comments / blank lines ignored;
     override the path with `STOCKYA_VOLUME_UNIVERSE_FILE`. When present and
     non-empty this IS the universe (re-enables file-sourcing that was dropped
     2026-09-06, now at the owner's explicit request).
  2. **Cleaned in-code `NIFTY_300` fallback** when the file is absent/empty, so
     the app is never left blank. A shipped template (comments only) keeps the
     fallback active until the owner pastes their names.
There is no offline market-cap feed (bhavcopy has OHLCV + delivery%, not market
cap), so the ranking is whatever list the owner supplies. On bhavcopy a 500-name
list is still ONE whole-market download/day (only these symbols are pivoted).

### Dead-ticker cleanup  (`_DEAD_OR_RENAMED` + `_clean`)
Every curated list is now run through `_clean` (order-preserving de-dupe **plus**
a dead/renamed/wrong-form strip). Removed: `AMARAJABAT`→ARE&M, `L&TFH`→LTF,
`GET&D`→GETD, `CENTURYTEX`, `IBREALEST`, `IIFCL`, `IIFLWAM`→360ONE,
`IBULHSGFIN`→SAMMAANCAP, `ISEC` (delisted), `CITYUNIONBK`→CUB, `UJJIVAN`→UJJIVANSFB,
`KOTAK`→KOTAKBANK, `RIL`→RELIANCE, `PVR`→PVRINOX, `LTIM`, `MAHINDCIE`→CIEINDIA,
`COMPUTERAGE`→CAMS — the exact names that drove the "possibly delisted" fetch loop.
The correct replacements were already present in the lists. The file loader and
the discovery `custom` universe share one reader (`_read_symbol_file`), so the
same cleaning applies to an owner-supplied list too.

Reversible: delete/empty the file to return to the in-code fallback; drop a symbol
from `_DEAD_OR_RENAMED` to let it back in. The stale, no-longer-read
`config/nifty_total_market.csv` was left in place (harmless).

## 2026-09-19 — Yahoo: 1 call per stock + required-interval fetch; report trimmed to 2 sections; new "Pullback Re-Entry Setups"

Owner ask, after live `DATA_SOURCE=yahoo` runs were 429-throttled so hard most
stocks never got analysed: *"(1) number of stocks should equal number of calls to
Yahoo; (2) pause based on the limits — slower is fine; (3) I need only 2 sections
— top picks, and the pullback setup on previously-picked stocks; comment out the
rest."* Two clarifications during planning: **don't fetch 2 years — fetch only the
required interval**, and Section 2 should run **only where interest persisted, judged
on accumulation-continuity, not raw volume** (a low-volume down-day is a bullish VDU
supply test, not weakness). All changes reversible via env flags / commented blocks.

### 1. Yahoo calls ≈ one per stock  (`backend/yahoo.py`)
Root cause of the "hundreds of 2y ratelimit errors": a `2y` fetch that failed was
NOT written to the on-disk cache (`yf_session._write_cache` never stores empties),
so a throttled stock re-fired the full request from `snapshot()`, then
`history_ohlcv()`, then `history_6m()` — ~3×/stock × 10 worker threads × 5 retries.
Fixes:
  - **Per-run in-memory memo** (`_RUN_MEMO`, `STOCKYA_YF_RUN_MEMO`=1) keyed by
    `symbol|sig` that remembers the frame **including empties**, so each symbol is
    fetched at most once per run. `orchestrator.run_universe` calls
    `yahoo.clear_run_memo()` at the start of every run (within-run dedup, cross-run
    retry — a manual "Refresh picks" re-attempts failed names).
  - **Dropped the per-ticker `fast_info` call.** On the default `STOCKYA_YF_SKIP_INFO=1`
    path `snapshot()` now derives every numeric field from the OHLCV frame via the
    existing `build_snapshot_from_ohlcv` (labels were already None on that path;
    sector still comes from `config/sector_map.json`). `.info` is kept only for the
    opt-in `STOCKYA_YF_SKIP_INFO=0` escape hatch. Net live cost: **one history call
    per stock.**

### 2. Fetch only the required interval, not 2y  (`backend/yahoo.py`)
The three live call sites (`snapshot` / `history_ohlcv` / `history_6m`) no longer
hardcode `period="2y"`; they share one `start`/`end` window of
`STOCKYA_FETCH_LOOKBACK_DAYS` calendar days (**default 450 ≈ 310 trading bars**,
floored at 400) computed once per run — so they hit ONE cache+memo key. 310 bars
keeps the 200d MA / 150d MA / OBV-90d / ADV50 at full lookback
(`stages/ingest.py` `MIN_BARS=200`, `FULL_LOOKBACK_BARS=260`) while cutting ~38% of
the history payload vs 2y. Raise toward 730 to restore ~2 years. Backtest's explicit
`start`/`end` window is unchanged.

### 3. Pause harder — fewer workers  (`backend/orchestrator.py`)
`run_universe(max_workers=None)` now resolves via `_default_workers()`: **2** for
`DATA_SOURCE=yahoo` (was 10), 10 for bhavcopy/demo, overridable with
`STOCKYA_MAX_WORKERS`. Fewer concurrent dispatches is the single biggest 429 defence;
the existing adaptive throttle + fleet-cooldown + 5-retry in `yf_session.py` still
"pauses on the limit" within each fetch. Owner accepts a slower-but-complete run.

Combined per stock: from `fast_info + 3×(2y)` @10 workers → `1×(≈14-month window)` @2.

### 4. Report trimmed to exactly 2 sections  (`orchestrator.py`, `frontend/src/pages/PicksPage.tsx`)
All other panels/banners are **commented out, not deleted** (reversible), in both the
backend Phase-4 build/attach and the frontend render: closest-to-firing, accumulation
watchlist, coiled accumulators, persistent pick-follow-up, not-actionable panel,
delivery-weighted analysis, the data-health pill, and the regime/demo banners (owner
chose "strip to 2 sections only" for the on-screen view). The payload now carries only
`picks` + `pullback_setups`. Section 1 is the top picks by volume, flattened to a
single grid (the Buys/Pre-Breakout/Not-actionable sub-split is dropped from the view).

### 5. New Section 2 — "Pullback Re-Entry Setups"  (new `backend/pullback_setups.py`, `frontend/src/components/PullbackSetupsTable.tsx`)
The owner's 11-rule impulse → volume-dry-up (VDU) pullback → breakout strategy,
evaluated on **previous open picks** (portfolio.csv cohort, `STOCKYA_HISTSETUP_LOOKBACK_DAYS`=45)
using the same required-interval OHLCV already fetched (no new Yahoo bursts; reuses
`fetch.fetch_ohlcv` + the memo). **Interest-persisted gate (the key design rule):** a
name is only evaluated while interest holds, judged on accumulation-continuity — OBV-90d
normalized slope ≥ `STOCKYA_INTEREST_OBV_SLOPE_MIN` (default 0), up/down-vol(90) ≥
`STOCKYA_INTEREST_UD_RATIO_MIN` (default 1.0), and close ≥ 50d SMA — **not** raw volume
size. Down-day volume is read only two ways: LOW (<0.7×ADV50) = VDU/confirming, HIGH
(>1.2×ADV50) = distribution/invalidating. Status ladder: `interest_faded` (dropped by
default; `STOCKYA_PULLBACK_SHOW_FADED=1` shows it) → `insufficient_history` /
`below_50sma` / `no_impulse` / `awaiting_pullback` / `in_pullback_vdu_pending` /
`vdu_confirmed_watch_trigger` / `buy_trigger` (with entry, 0.5%-below-low stop, 2:1 T1)
/ `invalidated`. Presentation/monitoring only — never touches selection/score/rank/
sizing/exits. Reuses `indicators.{sma,adv,obv,obv_norm_slope_pct,up_down_vol_ratio}`.
Schema: `pullback_setups` added to `middleware/schemas.py:PicksResponse` and
`frontend/src/types.ts:PullbackSetupRow`.

### Reversibility
`STOCKYA_YF_RUN_MEMO=0`, `STOCKYA_YF_SKIP_INFO=0`, `STOCKYA_FETCH_LOOKBACK_DAYS=730`,
`STOCKYA_MAX_WORKERS=10`, `STOCKYA_PULLBACK_SETUPS=0` (+ interest thresholds / show-faded);
uncomment the panel blocks in `orchestrator.py` + `PicksPage.tsx` to restore any section.
Documented in `backend/.env.example`.

### Verification
New offline tests `backend/tests/test_pullback_setups.py` (buy-trigger with correct
entry/stop/2:1 target, both invalidation paths, interest-faded, no-impulse,
insufficient-history) — 6/6 pass. **Full backend suite 307/307.** Memo probe: 3 logical
fetches → 1 network call, window 451 days (not 730). Demo end-to-end: response keys =
`picks` + metadata only (no removed sections). Frontend `tsc -b` clean.

## 2026-09-13 — LLM tuning log (outcome→tuner bootstrap; additive, offline)

Owner ask, after an honest re-evaluation of an outside review: *"build logs I can
feed an LLM for future tuning — generate the log information in a specific format,
I'll plug the LLM in later."*

Root context uncovered during the evaluation (both durable findings):
  - **The tuner has never run.** `config/stage_weights.json` still shows
    `champion_metric.value = null`, `n_picks_evaluated = 0`, `history = []`. So
    τ=0.28 and every scored weight are hand-set seed priors — the PRINCIPLES §9
    adaptive layer is dormant, because a clean outcome-paired training record was
    never emitted. This is the deepest reason "success" is low, not a missing signal.
  - **On the 5-name sample, the only thing that separates winners from −8% losers
    is whether the `[BR]` trigger fired** (BR-fired +9%/100% vs coil-entered-at-market
    −5.6%/20%, 8/10 stopped). Accumulated signed-pressure (`sp_hl30`) shows *zero*
    separation (+0.10 win vs +0.11 loss) — so the review's "consistency gate" is
    refuted here; the 2026-09-08 buy-readiness split (coil→watch, breakout→buy) is
    the correct fix and the data validates it.

New, **purely additive** machinery (no live path imports it yet; delete the files to revert):
  - `backend/tuning_log.py` — pure, reusable record builder. One record per decision
    pairing decision-time `as_of` inputs (no lookahead; features read straight from the
    stage results the pipeline decided on) with the graded `outcome` label (app's own
    exit ladder + raw buy&hold at T+21/63/90) and a natural-language `summary`. Schema
    `stockiya-tuning-log/v1`; live `MATURED-OUTCOME HOOK` documented at the bottom
    (reads the pick's stored trace — no pipeline re-run).
  - `scripts/gen_tuning_log.py` — offline generator over `test_data/18months/*.csv`.
    Runs the LIVE chain incl. the `[DV]` distribution veto (block mode) and `[LTV]`,
    and calls the real `buy_readiness.assess_buy_readiness`, so the log is faithful
    to live selection/labelling.
  - `data/tuning/tuning_log.jsonl` — 217 records (205 graded) from the sample.
  - `data/tuning/README_tuning_log.md` — durable schema/field reference + LLM-feeding
    guide + scope limits. `data/tuning/tuning_digest.md` — regenerated summary + sample.

Faithfulness note: DV is in the chain, so DV-vetoed days are correctly excluded
(hence `dv_would_veto` is uniformly false in the log). Tuning the veto *itself* needs
a `veto` `record_type` — flagged as v2. Sample caveat: 5 names is directional only;
the volume of training data must come from the live hook or a full-universe run.

Offline, deterministic, no network. Nothing about live gates/scores/rank/sizing/exits changed.

## 2026-09-09 — Dedicated "Pre-Breakout" section on the picks page

After the 2026-09-08 sequential BUY-readiness verdict, a clean coil is `watch`
(structure + money flow green, breakout not fired) so only breakout-confirmed
("matured") picks earn the buy badge. Owner ask: surface those coils in their own
section rather than mixed into one grid.

**Presentation-only, frontend-only. No re-scan, no gate/score/rank change, and
NO yfinance/Yahoo calls — it reads only the `readiness` badge already stamped on
each persisted pick.** `frontend/src/pages/PicksPage.tsx` now splits the single
grid into three labelled sections, keyed on `readiness`:

  - **Today's Buys** — breakout confirmed / enterable today (`tone === 'enter'`).
  - **Pre-Breakout — watch for the trigger** — clean coils (`category`
    `setup_unconfirmed` / `lead_watch`).
  - **Not actionable today** — late / extended / distribution / unclear.

On a day with no confirmed buy but live coils, an inline note ("No breakout
confirmed today…") replaces the empty gap (never-blank rule). Legacy payloads
with no `readiness` badge fall through as buys, so the look is unchanged there.
Effective only with `STOCKYA_MAIN_SHOW_ALL` on (default); with the split view off
the existing `not_actionable` panel is unchanged. Revert = revert the frontend diff.

## 2026-09-08 — Sequential BUY-readiness verdict (the "5-filter fortress")

Owner ask after two premature "Best Buy" cards (Minda, CG Power): *"most of your
recommendations are distributions — correct this, I'm at risk."* Root cause, correctly
diagnosed by the outside review: the engine **scored its gates in parallel** and combined
them into one composite S, so a strong STRUCTURE leg (tight base, rising long-OBV) could
outvote a bearish TIMING/FLOW leg (no breakout, CMF/A-D distributing). A weighted average
is the wrong detector when the legs are *preconditions*, not interchangeable evidence.

New module `backend/buy_readiness.py` turns the parallel legs into a strict SEQUENCE and
emits one honest verdict per pick. It recomputes nothing — it reads fields the pipeline
already persisted:

  - **Layer 0 Data integrity** — indicator values physically sane (CMF∈[-1,1], no NaN/inf,
    OBV normalized slope not absurd, price>0). CG Power's OBV **+3123%** is a data error, not
    a signal → `avoid`. Pure-technical only; NO fundamentals (PRINCIPLES §8).
  - **Layer 1 Structure** — Weinstein Stage-2 (or durable early accumulation) AND not
    already late / extended / Stage-4.
  - **Layer 2 Money flow** — no active distribution: CMF-21d not ≤ −0.15, A/D-line not
    ≤ −5%/30d, and no distribution contradiction attached upstream (reuses the 2026-09-07
    thresholds — one source of truth).
  - **Layer 3 Entry trigger** — the breakout actually fired today ([BR] passed).

Verdict is **safety-first — BUY requires positive evidence on every layer; absence of
evidence is `watch`, never `buy`**: `avoid` (integrity fail / distributing / late), `watch`
(structure+flow clean but no trigger yet — a coil to monitor and buy ON the trigger, or a
`lead_watch` pick), `buy` (all green AND tier confirmed).

Wired in two places, both reversible via `STOCKYA_BUY_READINESS=0`:
  1. `orchestrator.py` Phase 3 attaches `payload["buy_readiness"]` LAST, so it sees the
     demoted `selection_tier` and every distribution contradiction.
  2. `entry_readiness.py` consults the verdict FIRST — `avoid`/`watch` route the pick out of
     the enter-today list into the awareness bin (and drive the `readiness` badge tone), so a
     distributing coil whose `entry_timing` still reads early/mid is no longer called
     enterable. This closes the parallel-scoring blind spot.

Frontend: `PickCard` and `StockDetailPage` now gate the buy presentation on the verdict — a
non-`buy` pick shows a prominent "Not a buy — avoid / wait for the trigger" banner with the
per-layer ✓/✕ checklist, and the price grid is relabelled reference-only (Entry → Ref./
trigger). Also fixed the hardcoded "+8% / +16%" target labels to reflect the actual
ATR-adaptive R-ladder. `tsc --noEmit` clean.

**Reconciliation with the early-accumulation thesis:** this is a **labelling** change, not a
suppression — a clean coil is still SURFACED and tabled, it is just labelled "watch / wait
for the trigger" instead of "Best Buy". Never-blank-page holds. Nothing changes the composite
score, rank order, sizing, or exits.

Offline-verified: full backend unittest package **301/301** (11 new in `test_buy_readiness.py`,
incl. Minda-distributing→avoid and CG-Power-absurd-OBV→data-integrity-avoid); `compileall`
clean; frontend `tsc --noEmit` clean. No network.

## 2026-09-07 — Money-flow (Chaikin CMF / A/D-line) distribution leg (extends the tier guard)

Follow-up to the distribution-risk tier guard below, closing the specific blind spot an
outside review caught on a live "Best Buy": the card led with OBV accumulation + a tight
base while **CMF −0.49, the A/D-line falling, and price below VWAP** sat in the data dump
with **no effect on the recommendation**. Root cause: the picks spine is OBV-based, and OBV
can rise on range-bound high-volume days whose *closes* are weak — the classic "OBV says
accumulate, CMF says distribute" trap. Chaikin money flow (CMF-21d) and the A/D-line 30d
slope are the close-weighted reads that catch exactly this, and the ranker **already
computes both** on each survivor's frame (`stages/rank.py`, via `volume_signals.compute`)
— it just read `entry_timing`/`weinstein_stage` off the result and threw the money-flow
fields away. Nothing was recomputed to fix this; the discarded read is now stashed and wired.

Offline-verified: full backend unittest package **290/290** (7 new); `python -m compileall
backend middleware` clean. No network.

**1. Two new legs on the single-source-of-truth warning** (`backend/smart_money.py`).
`distribution_warning` now also fires when `cmf_21d <= CMF_DISTRIBUTION_MAX` (−0.15) or
`ad_line_slope_pct <= AD_SLOPE_DISTRIBUTION_MAX` (−5%/30d). Both floors reuse the semantics
volume_signals' own display layer already uses (it labels `cmf <= −0.10` "sustained selling
pressure" and `ad_slope <= −5` "A/D falling — distribution"); CMF is held to a margin beyond
−0.10 so a merely-soft CMF on a genuine healing base does not trip it. Fail-open: a
missing/uncomputable metric contributes no reason, so every existing caller/test is
byte-identical (refactor-equivalence test still green).

**2. Stash, don't recompute** (`backend/stages/rank.py`). The already-computed volume
signature's `cmf_21d`, `cmf_60d`, `ad_line_slope_pct`, `price_vs_vwap_pct` are recorded on
`confirmation_components["money_flow"]`. Advisory — it does not change the confirmation
score or rank.

**3. Two wirings in the orchestrator Phase 3** (`backend/orchestrator.py`), both reversible
via `STOCKYA_MONEYFLOW_DISTRIBUTION=0`:
  - **Tier guard** — the money-flow legs are fed into `_pick_distribution_warning`, so a
    `confirmed` coil distributing at the close is held to `lead_watch` (same demotion path,
    same firewall as the OBV/delivery triggers).
  - **Contradiction** — a distributing money-flow read is appended to the pick's
    `accumulation_assessment.contradictions` for *every* pick (not just confirmed), which
    makes it UI-visible and strips the pre-breakout badge via the `pre_breakout_tag`
    self-veto (Instruction 1). This is the "long-term accumulation, short-term distribution
    active — wait for CMF alignment" state the review asked for.

**Firewall note:** label-only and downward-only, identical to the tier guard it extends —
composite score, rank order, sizing, and exits are all untouched. Reversible at three grains:
`STOCKYA_MONEYFLOW_DISTRIBUTION=0` (money-flow only), `STOCKYA_DISTRIBUTION_TIER_GUARD=0`
(the whole tier demotion), or the two threshold constants in `smart_money.py`.

## 2026-09-07 — Distribution-risk tier guard (consolidation-trap defence, label-only)

Owner ask: *"identify real accumulation, avoid traps entering in consolidation — I'm
only notified in consolidation phases most of the time."* The picker mostly surfaces
coils **inside** consolidation, and the trap is a base that is quietly *distributing*
rather than accumulating. The system already computes that honest signal — the VPA
**distribution warning** (`backend/smart_money.py`: ≥3 distribution days in 15, OBV
hemorrhaging, or weak/churn delivery) — but it was **quarantined in the monitoring
layer**: it forced `smart_money.confirmation=0` and blocked the coil headline, yet had
**zero** effect on whether a name was stamped `selection_tier="confirmed"` (enter-today).
This change promotes the same warning to the one place it changes what the user acts on.

Offline-verified: full backend unittest package **283/283**; `python -m compileall
backend middleware` clean. Nothing runs against the network.

**1. Shared, single-source-of-truth warning** (`backend/smart_money.py`). Extracted the
distribution warning into a pure `distribution_warning(feat, delivery, obv90=)` →
`{"warning", "reasons"}`. `assess_smart_money` now delegates to it (behaviour-identical —
covered by a refactor-equivalence test), so the selection layer consults the **exact same
thresholds** and never re-implements them. Fail-open: absent inputs contribute no reason;
delivery-led reasons require the advisory's `available` flag.

**2. Tier guard** (`backend/orchestrator.py`, Phase 3, after the delivery advisory
attaches). A pick with `selection_tier == "confirmed"` that trips the warning is held to
`"lead_watch"`: it keeps its rank and stays fully visible (never blank), the UI just never
badges it enter-today. A `lead_note` explains why (feeds the existing "⏳ Lead · Watch"
tooltip); `res.confirmation_components` records `tier_downgrade` + `tier_downgrade_reason`
for the trace. Runs here (not in the pure ranker) so the weak/churn-delivery trigger —
which needs the delivery advisory attached in the orchestrator I/O layer — participates.
Load-bearing triggers: `dist_day_count_15 ≥ 3` ([DV] stage), `obv_flow_inflection ==
"hemorrhaging"` ([VD] stage), weak delivery ([DELIV] advisory). OBV-90d<0 is moot here —
already an `[LTV]` hard gate, so it can't reach a survivor.

**Firewall note:** this is **label-only and downward-only** (confirmed → lead_watch, never
the reverse). The composite score, rank order, position sizing, and exits are untouched —
so the monitoring-only firewall still holds for scoring/rank/sizing. This is a deliberate,
owner-sanctioned exception limited to the confidence *label*. Expected effect: on
consolidation-heavy days the confirmed list may shrink as distributing coils drop to watch
— that is the intent, and lead_watch still shows content (see the never-blank principle).

**Reversible:** `STOCKYA_DISTRIBUTION_TIER_GUARD=0` restores the prior behaviour exactly
(warning stays monitoring-only, tier untouched). Kill-switch helper
`orchestrator._distribution_tier_guard_enabled()`.

New tests: `backend/tests/test_smart_money.py::DistributionWarningFunctionTests` (8 cases:
each trigger, below-threshold no-fire, fail-open, delivery-unavailable, and
assess-smart-money equivalence).

## 2026-09-02 — Nifty Total Market volume universe + two distribution-trap guards

Owner ask: *"save me from distribution traps — most of the stocks suggested are in
consolidation phase"* and *"add the Nifty Total Market list and make it the
default … Nifty 300 → market everywhere."* Three connected, selection-affecting
changes. Offline-verified: full backend unittest package **275/275**;
`python -m compileall backend middleware` clean. Nothing runs against the network.

**1. Volume universe: fixed Nifty-300 → full Nifty Total Market (~754 names).**
- `VOLUME_UNIVERSE` (`backend/universe.py`) now loads from the repo-tracked CSV
  `config/nifty_total_market.csv` (NSE's `ind_niftytotalmarket_list.csv`; columns
  Company Name, Industry, Symbol, Series, ISIN Code) via
  `_load_nifty_total_market()` — each `Symbol` gets a `.NS` suffix, order
  preserved, duplicates dropped. Rebalance = drop in a fresh CSV, no code change.
- The old **"exactly 300" import guard** is replaced by a dedupe guard + a
  min-size (`< 100`) sanity guard, so a truncated/corrupt CSV still fails loudly
  at import.
- `VOLUME_UNIVERSE_NAME` `nifty300 → niftytotal`, `VOLUME_UNIVERSE_LABEL`
  `"Nifty 300" → "Nifty Total Market"`. Because the `[U]` gate, `data_health`,
  `explain`, `middleware`, and `backtest` messages all read the label/set, their
  user-facing text updated automatically.
- **`niftytotal` is also the new default discovery universe** (`STOCKYA_UNIVERSE`
  unset → niftytotal; was nifty300). Added to `UNIVERSES` + `_UNIVERSE_LABELS`.
  The Price-Trend scanner (`backend/price_trend/`) reads `UNIVERSE`/`UNIVERSE_LABEL`,
  so it now scans the full Nifty Total Market by default too. `nifty50/100/200/300/500`
  and `custom` remain selectable discovery options; `NIFTY_300` (top-300 slice of
  the curated 500) is retained for the `nifty300` discovery option.
- ⚠️ **Operational note:** daily fetch load is ~2.5× the old 300 — watch Yahoo
  rate limits and run time. `check_universe.py` throttle over ~754 names ≈ 3.8 min.

**2. `EXCLUDE_LATE_ENTRY` flipped `False → True`** (`backend/stages/rank.py`). The
`"late"` entry-timing bucket (`volume_signals._classify_entry_timing`) covers not
just already-run names but **distribution-into-strength** (Stage-2 price structure
while OBV-90d is falling — "institutions distributing into the rally") and
**Stage-3 top forming**. The prior comment mislabeled `"late"` as
"extended-but-not-distribution"; corrected. These are now kept out of the top-N.
Selection-only veto — never widens picks; a resulting zero-pick day still falls
through to the calm accumulation lead / monitoring content.

**3. Distribution veto `[DV]` flipped `shadow → block`** (`config/stage_weights.json`
`distribution_veto_mode`). `DV` is now a **hard gate** (auto-added to
`HARD_GATE_IDS` at config load): weak-close volume spikes, gap-up bull traps, and
distribution-day clusters short-circuit the ticker before the composite. These
are the "stealth distribution disguised as consolidation" footprints
(`backend/stages/distribution_veto.py`). NOTE: the config help previously advised
validating ≥4 weeks of shadow traces first; activated on owner request ahead of
that — revert to `"shadow"` to restore trace-only behavior.

**Tests:** `test_volume_universe.py` rewritten for the Nifty-Total-Market boundary
(synthetic out-of-universe symbol, robust to rebalances); `test_missed_exclusion.py`
updated so the default now drops both `missed` and `late`.

## 2026-09-01 — Coil ranking: volume-led, price scored as variance (not stillness)

Owner ask: *"give importance to volume accumulating but price variance."* The
coil-quality ranker (`backend/pick_followup.py:coil_quality`) is reweighted and
its price axis redefined so it matches the owner's own definition of a coil —
*volume still accumulating while price merely fluctuates in a consolidation.*

- **Volume is now the primary driver.** Axis weights `COIL_W_VOLUME 0.45 → 0.65`,
  price `0.55 → 0.35` (`COIL_W_STILLNESS` renamed `COIL_W_PRICE`). Strong volume
  in a wide base now outscores weak volume in a tight one.
- **Price axis = variance (tightness), not displacement from entry.** New
  `_price_variance_pct()` computes the coefficient of variation (std/mean, %) of
  the tracked closes; `coil_quality` maps it via `COIL_PRICE_VAR_TIGHT_PCT 3.0`
  → full credit, `…_WIDE_PCT 12.0` → none. **Drift-tolerant:** a name that
  drifted up/down but still rings tight keeps full credit; only a wide/whippy
  base is discounted. (Old `1 − |move-from-entry| / 10%` wrongly punished a
  healthy up-drift the same as a drop.)
- Signature change: `coil_quality(obv90, ud90, price_variance_pct, …)` (was
  `price_change_pct`). Return/row key `price_stillness → price_containment`, plus
  new `price_variance_pct`. `frontend/types.ts` + `PickFollowupTable.tsx` updated
  (labels, ★ Best tooltip, column title, footer copy).
- The bounded, reversible smart-money tilt (`SMART_MONEY_MAX_TILT`) is unchanged
  and still rides the volume leg.

Observed calibration (strong volume unless noted): dead-flat tight = 100;
drifted-up-but-tight = 100; wide/whippy base = 73; weak-volume tight = 41.
Tests updated (`test_pick_followup.py`); full suite green (275).

## 2026-08-31 — Regime-off is a warning, no longer a halt

Owner ask: *"Regime halted to be removed — pick the stocks it can, warning only,
function normally."* A market-regime read below trend (NIFTY 100 < its 50d MA)
no longer halts the picker or suppresses the buy list. The full pipeline runs and
Phase 2 selects as usual; the regime read is surfaced only as a caution banner.

**Behaviour change (default):**
- `backend/orchestrator.py` — new `_regime_halt_enabled()` gate. `regime_halted`
  is now `(not regime.passed) and _regime_halt_enabled()`, so by default Phase 2
  selection is **not** skipped on a regime-off day. `diagnostics()` no longer
  early-returns on regime-off.
- `backend/stages/regime.py` — regime-off summary now reads **"Regime CAUTION …
  Picks still generated; trade smaller and tighter"** instead of "Regime HALTED …
  No buy alerts will issue today." (strict wording retained under the opt-in).
- `backend/backtest.py` — Mode B selection and the walk-forward loop mirror live:
  regime-off days are scanned and selected normally by default; only the opt-in
  counts `regime_halt_days` / skips days.
- `frontend/src/components/RegimeBanner.tsx` — the red **"Regime HALTED"** block
  is now an amber **"Regime caution"** warning ("picks still generated; consider
  smaller size / tighter stops").
- `frontend/src/pages/PicksPage.tsx` — the empty-state no longer claims "Buys
  paused — market regime is off"; an empty list means nothing cleared the bar.
- `PRINCIPLES.md` §7 — "Regime index below its 50d MA" removed from the hard
  rejects; replaced by a note that regime is a caution, not a reject.

**Reversible:** set `STOCKYA_REGIME_HALT=1` to restore the old strict master
switch (suppress every BUY, and skip regime-off days in the walk-forward).

## 2026-08-31 — Smart-money (VPA) read in the Coiling follow-up

Additive, reversible, monitoring-only. Brings Anna Coulling's Volume Price
Analysis into the coiling follow-up table (`backend/pick_followup.py`), the one
view that previously ranked on traded volume alone and ignored NSE **delivery %**
— the accumulation-vs-churn discriminator. No `PICKS_SCHEMA_VERSION` bump: the new
`smart_money` row key is optional and readers tolerate its absence.

### The read — `backend/smart_money.py` (new)
`assess_smart_money(feat, delivery_adv, *, price_change_pct, obv90, ud90)` — a
pure, file-free, deterministic function (posture of `pre_breakout_tag.py`) that
recognizes four named footprints from data already on file (traces + delivery):

- **structural_accumulation** — moderate (non-spiking) volume + high/decent
  delivery % while price consolidates → *smart money quietly taking delivery*
  (the Coulling headline).
- **quiet_accumulation** — delivery held above band for N days and/or a rising
  multi-horizon delivery drift (`delivery.accum_streak_days` / `accum_drift`).
- **no_supply** — volume dried up while up-days still dominate (absorption); the
  same dry-up with flat up/down is *apathy*, not absorption — no credit (reuses
  the `pre_breakout_tag` stealth-demand idiom).
- **distribution_warning** — churn delivery, ≥3 distribution days in 15
  (`[DV].dist_day_count_15`), OBV hemorrhaging, or OBV-90d negative. Forces
  `confirmation = 0` so a distributing name can never earn a boost, and is never
  flagged ★ Best.

Returns `{signals[], headline, kind, confirmation(0-1), warning}`.

### The tilt — `backend/pick_followup.py`
`coil_quality(...)` gains an optional `smart_money_confirmation`; it applies a
**bounded** (`SMART_MONEY_MAX_TILT = 0.20`), reversible lift to the *volume-add*
axis only. Delivery % is a **volume-quality** signal, not a fundamental, so
tilting the volume leg honours PRINCIPLES §8 — this is distinct from the strictly
context-only macro layer (`macro_context.py`), which still never ranks. Delivery
advisories are loaded once per build via `delivery.all_advisories()`. **Offline /
no-delivery / `STOCKYA_SMART_MONEY=0` → confirmation 0 → coil scores byte-identical
to before** (verified: churn/no-data both return the pre-change score).

### UI — `PickFollowupTable.tsx` + `types.ts`
New **Smart money** column (emerald accumulation / rose distribution / slate
neutral badge) and a "Smart-money read (VPA)" block in the expanded row listing
each footprint. Types: `SmartMoneySignal`, `SmartMoneyRead`, `PickFollowupRow.smart_money`.

Tests: `backend/tests/test_smart_money.py` (17 cases — each strategy, the
warning-forces-zero rule, the env kill-switch, and the bounded-tilt regression).
Reversible: `STOCKYA_SMART_MONEY=0`.

## 2026-08-25 — Coiled Accumulators, show-all picks + readiness badges, same-day delivery, universe check

Four additive, reversible changes. None bumps `PICKS_SCHEMA_VERSION` — every new
picks-JSON key is optional and readers tolerate its absence (per
`feedback_data_survives_code_changes`). All four are presentation/observability
only; none touches selection, scoring, ranking, sizing, or exits.

### 1. Coiled Accumulators — the "loaded spring" watch cohort
`backend/coiled_accumulators.py` (new), wired in `orchestrator.py` Phase-4 over
`visible_picks + not_actionable` (spans both the main and awareness bins).
Surfaces bases that absorbed volume a while ago, are **still** absorbing at the
right edge, and have **not** broken out yet — a coiling spring that hasn't fired.
The discriminator vs a *dead* base (which `entry_readiness._stale_base_reason`
bins as "goes nowhere") is the same observable with the opposite verdict: **is
flow still rising?** Flat + flow rising = loaded spring (surface it); flat + flow
flat/falling = dead base.

Qualifier (all must hold, read from persisted payload fields only): base/coil
stage; BR gate still failing; `volume_event.base_days >= COIL_MIN_BASE_DAYS` (15);
`obv_90d_norm_slope_pct > 0` and durable (`obv_180d > 0` or `up/down-90d >= 1.0`);
**still absorbing** = `stealth_demand.ratio >= COIL_STEALTH_MIN_RATIO` (1.3 —
looser than the pre-breakout badge's 1.5, a wider watch net); no distribution
self-veto. Pure function, no I/O (tuner-importable). Fix points at top of file.

Each row now also carries a **support point to enter on or before** (owner ask):
`support_point` = the coil floor (`entry_stage_features.base_low_25`, the 25-bar
base low newly persisted in `stages/hypothesis.py` — it was already computed there
as `lo_25`, just never saved; fallback = `price_plan.stop`), `entry_reference` =
the buy-zone top (`price_plan.entry` — don't chase above), and a `volume_gate`
string. The support is **never shown in isolation** — it is live only while
right-edge volume keeps confirming; if volume rolls over the coil is voided.

Attached as optional response key `coiled_accumulators`; persisted into
`picks_<date>.json` so "coiled → breakout" conversion can be replayed offline
later (observation-first — not yet measured; treat as watch-only, do not wire into
trading). UI: `frontend/src/components/CoiledAccumulatorsPanel.tsx` (emerald Radar
panel, renders null when empty). Reversible: `STOCKYA_COILED_WATCH=0`.

### 2. Main list shows ALL selected picks, with a readiness badge (reversible)
Owner ask: "show all picks — currently only early accumulators is shown." The
`entry_readiness` router (2026-08-23) had been hiding non-enterable picks in a
below-the-fold awareness section, so the main grid only showed `early`/`mid`
names. It now renders the **full** selected set as cards, each stamped with a
`readiness` badge — `enter` (green, enterable today) / `watch` (amber, surfaced
for awareness) / `avoid` (rose, distribution). This **overlays** the router, it
does **not** revert it: the router still classifies every pick (the Polycab /
IndusInd judgment is preserved as a visible tag), and non-enterable picks are
still kept out of the portfolio journal — nothing here recommends a buy, it only
makes the names visible with an honest badge.

`entry_readiness.stamp_readiness()` builds the badge; `entry_readiness.main_show_all()`
gates the merge (default on). `orchestrator.py` renders the rank-sorted union and
suppresses the separate `not_actionable` block to avoid double-rendering.
`readiness: Optional[dict]` added to `middleware/schemas.py:Pick` (required for
round-trip — Pydantic v2 drops undeclared keys). Frontend `Readiness` type + badge
on `PickCard.tsx`; legend on `PicksPage.tsx` ("Today's Top 3" → "Today's Picks").
Reversible: `STOCKYA_MAIN_SHOW_ALL=0` restores the enterable-only split view.

### 3. Delivery % — request today's file, label it with the real trade date
`backend/delivery.py`. Two fixes to the NSE MTO loader (delivery % is
deliverable÷traded — an **NSE-only** metric; Yahoo carries traded volume only, so
it can never supply it). `fetch_and_cache_delivery` now starts the per-day scan at
`i=0` so **today's** MTO is requested too (NSE publishes it in the evening; a
post-close run 404s on today and a later run/next day picks it up) — previously
starting at `i=1` guaranteed a permanent one-day lag. The advisory note and the
`DeliveryPill` tooltip now label the figure with the file's actual trade date
instead of the word "today", which was misleading whenever the freshest MTO on
disk was an earlier session.

### 4. Universe health check — paste-ready output
`backend/check_universe.py` now prints a copy-paste-ready block of the exact
symbols to remove from `VOLUME_UNIVERSE` (empty/stale — almost always
delisted/renamed) and a separate `low_bars` review block (usually recent listings
to keep). Addresses the "many NSE-300 symbols fail as delisted" report: run
`python -m backend.check_universe` where Yahoo is reachable, then hand the block
to whoever edits `universe.py`. (No `universe.py` edit here — that needs live data
the firewall blocks.)

## 2026-08-23 — Data-health surfacing, pre-breakout precision guard, monitor stability

Four additive, reversible changes. None bumps `PICKS_SCHEMA_VERSION` (a bump
would make `catchup.py` try to re-run the pipeline for every historical file —
network, which is unavailable). New picks-JSON keys are optional; readers tolerate
their absence.

### 1. Per-run ingest-health block (read-only observability)
`backend/ingest_health.py` (new — named distinctly from the pre-existing
`backend/data_health.py` service-file probe, which it does NOT touch). The
orchestrator already computed an
`ingest_failed` count but used it only for the ">=90% failed = misconfigured"
alarm and then discarded it — so partial yfinance failures (a timeout on, say,
30 of 300 tickers) left no durable trace and nobody was notified. Now every run
persists `data_health` into the picks JSON and the per-day summary:
`attempted / ingested_ok / crashed / failed_by_reason {network,empty,no_price,
missing_source,short_history,crashed} / silent_failures / failed_symbols /
coverage_pct`. `run_summary.py` renders an honest funnel
(`N universe → scanned → ingested → cleared hard gates → composite → picked`)
and a ⚠️/✓ data-health line; the previously **mislabeled** `data_clean`
(it was hard-gate survivors, not data-complete tickers) is corrected to
`hard_gate_survivors`. Never touches selection.

### 2. Entry-readiness router — main list = "enterable today" only (reversible)
`backend/entry_readiness.py` (new), wired in `orchestrator.py`. Owner rule: the
main BUY list must contain only setups a user can act on *today*. Everything else
is routed to a separate `not_actionable` awareness section (still visible, with a
reason; kept out of the portfolio journal, but every ticker's FINAL trace row is
still written so outcome evaluation is unaffected). Pattern-based, NOT a sector
list — it keys on signals the engine already computes:

- **Main (stays):** `entry_timing ∈ {early, mid}` — a base still coiling, or a
  fresh breakout not yet extended = still room to enter.
- **Awareness (moves), with category:** `late` → `late_entry` (chasing);
  `late` + already broke out → `extended_breakout`; `missed` → `distribution`;
  `unknown`/absent → `timing_unclear`.
- **`stale_base`:** a recurring-but-going-nowhere base — appeared
  `>= STALE_MIN_PRIORS` (2) times in the 30-day `pick_history` trail, still
  pre-breakout, and `|net price move| <= STALE_FLAT_PCT` (3%). This is the
  "IndusInd keeps showing up but never works" case; it fires for ANY repeat
  offender (the top recurrer in the data was ABB, not a bank). Checked before the
  timing verdict so a flat recurring `mid` base is still caught.

**Honesty:** timing routing is a clean product rule; `stale_base` is a heuristic
whose thresholds (`STALE_MIN_PRIORS`, `STALE_FLAT_PCT`) are a first cut — the
offline replay is unreliable for it (historical picks carry old-schema entries
without `entry_timing` and embedded `pick_history` trails of mixed provenance),
so it will be validated on clean live data. A weak day can legitimately end with
0 main picks (e.g. 08-17: 3 late + 1 extended + 1 stale) — capital preserved, with
the awareness panel explaining every name. Reversible: `STOCKYA_ENTERABLE_ONLY=0`.
Offline replay: `python -m backend.entry_readiness_report`.

(Supersedes the earlier narrow "pre-breakout late demote" guard, which this
generalizes and replaces.)

### 3. Live-position monitor OBV stability (additive, no regression)
`obv_slope_pct` is zero-crossing-unstable (documented in `indicators.py`). The
trajectory monitor compared entry-vs-current OBV-90d in those unstable units.
Now `lt_flow.py` additively stores `obv_90d_norm_slope_pct` at entry, and
`signal_trajectory._build_report` **prefers the normalized, zero-crossing-safe
metric when both entry and current traces carry it**, falling back to the legacy
pair for older positions (`FLIP_THRESHOLD_OBV_90D_NORM_PCT`, tunable). The LT
gate's admission threshold (`OBV_90D_SLOPE_MIN`) is unchanged.

### 4. DATA_UNAVAILABLE — missing price no longer masquerades as HOLD
`positions_view._action_for` returns a distinct `data_unavailable` action on a
missing close (was `hold`); `action_labels.py` maps it to the existing
`DATA_UNAVAILABLE` label; `types.ts`/`PositionCard.tsx` render it explicitly and
an **unknown** action now falls back to "recheck", never to "Hold"
(`UNKNOWN_META`). No enforcement runs on missing data — the position is neither
exited nor confirmed healthy.

**Frontend:** `NotActionablePanel.tsx` (new) renders the `not_actionable` picks
as their own amber "for awareness — not actionable today" section at the bottom
of the picks page, each with its category (late entry / extended breakout /
distribution / stale base / timing unclear) and reason.

**Not done (deferred, with reason):** the WATCH → EXIT_PENDING → EXIT_CONFIRMED
hysteresis ladder. It requires persisting a per-position warning count in
`portfolio.csv` (parked in `ideas.md`); faking it without persistence is worse
than the honest current behavior.

**Tests:** `backend/tests/test_ingest_health.py`,
`test_entry_readiness.py` (incl. stale-base), `test_monitor_stability.py`
(18 tests). Existing touched suites (83 tests) still pass. Frontend
`tsc --noEmit` clean.

## 2026-08-13 — Guaranteed daily pre-breakout LEAD (never-empty, still calm)

Follow-on to the pick-quality guards below. Those guards (ATR ceiling +
accumulation evidence) are the right precision bar, but they can leave a day with
**zero** picks — and the user's directive is "focus on pre-breakout, quality, but
not zero: at least one good indication a day, without letting volatile names
through that whipsaw the next day." This adds a **guaranteed watch-grade lead**
that threads exactly that needle.

**Mechanism (`backend/stages/rank.py::rank_lead_fallback`).** When
`rank_survivors` returns no confirmed picks, the orchestrator surfaces the single
best pre-breakout candidate from the **hard-gate pool** — which, unlike the strict
`survivors` list, includes names **below the confirmation threshold τ**. It reuses
the exact same confirmation ranking and selection vetoes, so **only τ is relaxed**:
- the **ATR ≤ 3.0% volatility ceiling** still applies → the lead is a *calm,
  coiling* base, never a name that would gap/whipsaw the next day;
- **accumulation evidence** (direct `[AC]` or durable-slow flow) still required →
  never a no-footprint or distribution setup;
- **day-0 exit-coherence** and the **missed-entry** veto still apply → never a name
  we'd immediately sell.

The promoted lead is tagged `selection_tier="lead_watch"` with a `lead_note`
("Approaching confirmation — S=… vs τ=…; watch-grade, wait for the trigger"),
and the response `message` explains it is **not** a confirmed buy. Confirmed picks
carry `selection_tier="confirmed"`. Both flow through
`build_pick_payload` → `middleware/schemas.py:Pick` (new `selection_tier` /
`lead_note`) → the frontend, which renders a sky "⏳ Lead · Watch" badge on the
card (`PickCard.tsx`).

**Integrity floor.** `LEAD_FALLBACK_MIN_COMPOSITE` (default `0.0`) can refuse a lead
whose composite is too far under τ — so a genuinely dead day can still honestly show
zero rather than promote a weak name. At the default it surfaces the best qualifying
lead whenever one exists (essentially always, across 300 names). `LEAD_FALLBACK_ENABLED`
(default `True`) turns the whole behaviour off in one edit.

**Why this is safe / on-strategy:** the lead is only ever a name that already passed
every hard gate and every quality veto *except* clearing τ — i.e. a real
pre-breakout base a hair under the line. Nothing about selection of the confirmed
top-N changes; on days with confirmed picks the fallback never runs.

**Tests:** `backend/tests/test_pick_quality.py::TestGuaranteedLeadFallback` — best
below-τ accumulation-confirmed lead surfaced + tagged; ATR-hot / no-accumulation
leads still vetoed; empty pool → None; composite floor refuses a too-weak lead.
Full backend suite **176/176**; frontend `tsc --noEmit` clean;
`python -m compileall backend middleware` clean.

**Reversal knobs:** `LEAD_FALLBACK_ENABLED`, `LEAD_FALLBACK_MIN_COMPOSITE`
(`backend/stages/rank.py`).

**Honesty:** offline-verified only (firewall + no on-disk OHLCV) — pure
ranking/veto logic exercised by unit tests; which real name becomes the lead on a
given day only shows on a laptop run.

## 2026-08-13 — Volume strategy locked to a fixed Nifty-300 universe + final pick-quality guards

Two connected changes. First, the volume strategy's eligibility boundary is now a
**fixed Nifty-300 set that config can no longer widen**; second, three final
quality guards make the top-N reflect what the strategy actually wants to own.
Both are **selection-affecting** (not scoring-neutral), so both are behind revert
knobs. Offline-verified: full backend unittest package **171/171**;
`python -m compileall backend middleware` clean. Nothing runs against the network.

**1. Fixed volume universe (`backend/universe.py` + call-site migration).** The
volume strategy no longer reads the configurable `STOCKYA_UNIVERSE`. That env var
now scopes *only* the independent discovery tools (the Price Trend scanner in
`backend/price_trend/`); it can widen/narrow discovery but can **never admit a
non-Nifty-300 volume pick**.
- New symbols in `universe.py`: `VOLUME_UNIVERSE` (tuple of `NIFTY_300`),
  `VOLUME_UNIVERSE_SET` (frozenset for O(1) membership), `VOLUME_UNIVERSE_LABEL`
  (`"Nifty 300"`), `VOLUME_UNIVERSE_NAME`. A hard guard **raises at import** if the
  set isn't exactly 300 unique symbols, so a truncated list fails loudly.
- Migrated every volume-strategy call site from `UNIVERSE` → `VOLUME_UNIVERSE` /
  `VOLUME_UNIVERSE_SET`: `[U]` gate (`stages/universe.py`), `orchestrator.py`
  (`run_universe` + `diagnostics`), `backtest.py` (range scans now intersect any
  supplied symbol list with the Nifty-300 set and error if the intersection is
  empty), `check_universe.py`, `data_health.py` (now expects **exactly 300**),
  `explain.py`, and `middleware/main.py` (`/api/stock/{symbol}` 404s for names
  outside the set). `price_trend/service.py` deliberately **stays** on the
  configurable `UNIVERSE` — it's the discovery tool the env var is for.
- **Defence in depth:** `rank_survivors` partitions out any candidate not in
  `VOLUME_UNIVERSE_SET` (de-selects, nulls its rank, logs a warning) so a backtest
  or programmatic caller passing a wider/custom list can't turn an out-of-scope
  result into a volume pick. The `[U]` gate and live orchestrator already restrict
  the input; this closes the ranker path too.

**2. Final pick-quality guards (`backend/stages/rank.py`, `stages/accumulation.py`).**
The composite stays tolerant of one weak soft leg, but the *buy list* should not
contain setups the strategy would not actually own:
- **Volatility ceiling** — `EXCLUDE_HIGH_VOLATILITY=True`, `MAX_PICK_ATR_PCT=3.0`.
  A top-N pick may not have `[CS].atr_pct > 3.0%`. `[CS]` remains a soft stage so
  near-misses stay visible; this only trims the final list. Deliberately below CS's
  broad **5.5%** analysis ceiling.
- **Accumulation evidence required** — `REQUIRE_ACCUMULATION_EVIDENCE=True`. A
  volume-accumulation pick must show accumulation *somewhere*: either a direct
  `[AC]` pass, or the durable-slow multi-horizon profile
  (`early_accumulation.features.durable_slow`, itself requiring a quiet VD/AC
  footprint). Closes the path where unrelated breakout bonuses carried a
  no-accumulation candidate into the top-N. **Fails open** when `[AC]` didn't run
  (legacy/minimal callers) — the live and backtest chains always include it.
- **Stable-volume bases admitted** — `VOLUME_DRY_MULT` **0.95 → 1.00** in `[AC]`.
  `[AC]` already requires a tight range AND rising ADI; allowing *unchanged* (1.00x)
  volume captures quiet accumulation the cheap `[ACS]` pre-screen misses by a few
  basis points, **without** admitting expanding-volume churn (a breakout on volume
  still fails the range check).

**Tests:** `backend/tests/test_volume_universe.py` (boundary is exactly the 300-name
set; a `nifty500` discovery selection can't widen it; the `[U]` gate and the ranker
partition both reject a Nifty-500 name outside the top 300) and
`backend/tests/test_pick_quality.py` (ATR ceiling rejects >3.0%, both
accumulation-evidence paths, stable-volume-with-rising-ADI captured /
without-ADI still rejected) — **11 new tests**, all green inside the 171/171 suite.

**Reversal knobs:** `MAX_PICK_ATR_PCT` / `EXCLUDE_HIGH_VOLATILITY` /
`REQUIRE_ACCUMULATION_EVIDENCE` (`stages/rank.py`), `VOLUME_DRY_MULT`
(`stages/accumulation.py`). The universe lock is **structural by design** (no revert
knob — the whole point is that config cannot widen it); to change the volume set,
edit the tracked lists in `backend/universe.py`.

**Honesty:** offline-verified only (firewall + no on-disk OHLCV) — no live pipeline
run. These are pure membership / threshold-logic changes exercised directly by unit
tests, so their behavior is fully determined offline; the pick-count effect only
shows when the pipeline is re-run on the laptop with real data.

## 2026-08-10 — Delivery accumulation signals + a fresh delivery-led analysis section (scoring-neutral)

Deepened the NSE delivery advisory and added a **new, separate "Delivery-led
analysis" section** on the picks page. Everything here is **SCORING-NEUTRAL and
additive** — the volume composite, selection, confirmation rank, sizing, exits,
and every existing section are untouched. The canonical picks still ignore
delivery entirely (see the "why not in the composite" note below and `ideas.md`).

**1. Delivery accumulation signals (`backend/delivery.py`).** The advisory now
also carries three quiet-accumulation reads, all display-only:
- `accum_streak_days` — consecutive most-recent days delivery held ≥ `STREAK_MIN_PCT`
  (default 55%). Level *persistence* — someone taking shares to delivery day after
  day. A single sub-band day resets it.
- `accum_drift` — the delivery-% rolling-average **stack** (`avg_5d ≥ avg_15d ≥
  avg_30d`, each rung ≥ `DRIFT_MIN_GAP`). Deliberately **spike-proof**: a single
  high-delivery day lifts only the 5-day mean (15d ≈ 30d) and is rejected, so this
  fires only on a broad multi-week buildup — slow accumulation on low, unspiky
  volume, which is exactly the footprint traded-volume can't show.
- `accum_signal` — a normalized `[0,1]` blendable summary = level (dominant) +
  streak + drift; `None` when no delivery data.

**2. Fresh delivery-led analysis (`backend/delivery_weighted.py`, new).** A
presentation overlay — NOT a re-rank of the picks. It scores **every hard-gate
survivor** the pipeline evaluated today with delivery weighted in as a
first-class term:

    fresh = w · delivery_signal + (1 − w) · base_norm      (w = 0.50, DELIVERY_ANALYSIS_WEIGHT)

where `base_norm` is the candidate's composite S scaled to the day's strongest
survivor (so the two legs are comparable and `w` is honest). It returns its own
top-8 (`DELIVERY_ANALYSIS_TOP_N`), so a **strong-delivery near-miss can outrank a
volume pick**, or surface even if it isn't a pick (each row is badged `pick` when
it is). Built in the orchestrator **after selection** (`hard_survivors` +
one batch `all_advisories()` read) and attached as an additive `delivery_analysis`
block; `PicksResponse` gains the field. Deterministic (ties broken by symbol);
**degrades to plain composite order when no delivery is on disk** (firewall-safe).

**3. UI (`frontend`).** New `DeliveryWeightedPicks` section renders the fresh
ranking right after the canonical picks. The full candidate pool
(`ClosestToFiringPanel`) was **moved to the very bottom and is now shown on every
day** (previously gated to zero-pick days, so the near-misses were invisible).
`DeliveryInfo` gains `accum_streak_days` / `accum_drift` / `accum_signal`; new
`DeliveryAnalysisRow` type + `delivery_analysis` on `PicksResponse`.

**Why delivery is NOT in the canonical composite** (decision reaffirmed): (a) the
champion-challenger tuner validates every weight on historical backtests, but
on-disk delivery only spans ~45 days — a delivery weight could never be tuned or
validated the way the others are (hand-set magnitudes are forbidden, PRINCIPLES
§9); (b) a weight renormalizes the sum and perturbs *every* pick; (c) delivery
*level* skews toward mature names — the very pull the 2026-07-31 change removed
from ordering. The fresh section gives delivery a real, weighted role **without**
any of that. See `ideas.md` for the measure-first path if it's ever revisited.

Tests: `backend/tests/test_delivery.py` (streak / drift / signal — spike-proofing
proven) and `backend/tests/test_delivery_weighted.py` (delivery-leads-over-
composite, no-data fallback, top-N, deterministic tie-break) — **25/25**; frontend
`tsc --noEmit` clean.

Honesty: not runnable here (firewall + no on-disk OHLCV/delivery), so verify on the
laptop where `data/delivery/` exists — that's where the signal actually shapes the
ranking; demo/firewalled runs show "no data" and fall back to composite order.

## 2026-08-09 — Price Trend single-symbol lookup (scanner unchanged)

Added **Check one stock** to the Price Trend tab. A user can now enter one
symbol and run it through the existing price-only pre-breakout scanner even
when the ticker is outside the configured Nifty/custom universe.

- New endpoint: `GET /api/price-trends/lookup?symbol=...`.
- Bare symbols are resolved NSE-first (`SYMBOL.NS`) with a literal fallback for
  global Yahoo tickers; exchange-qualified symbols are used as entered.
- Matching symbols reuse the existing `PriceTrendCandidate` payload and detail
  card. Non-matching and unavailable symbols return explicit messages.
- Data loading uses the existing `fetch_ohlcv` abstraction, so demo, Yahoo, and
  bhavcopy behavior stays consistent with the ranked scan.
- Input is normalized and allow-listed before it reaches the filesystem/data
  adapter.
- **Scanner isolation:** `backend/price_trend/scanner.py` was not changed.
  `lookup_price_trend()` calls the existing `scan_symbol()`; no threshold,
  score, filter, or ranking logic was duplicated or relaxed.

Validation: 11/11 focused backend tests, frontend production build, ESLint with
0 errors (one pre-existing `PositionsPage` warning), matching and non-matching
browser flows, and no browser console errors.

## 2026-08-08 — New `[INS]` insights module: 20-day window "bundles" + per-check elimination funnel + per-pick ledger

Shipped `backend/insights.py` — a **separate, read-only, deterministic** module
(same posture as `backend/run_summary.py`): it never touches selection, scoring,
the portfolio, the picks JSON, or the trace files. It only *reads* artifacts other
stages already wrote and emits its own reports under `data/insights/`.

**What it answers (the user's three asks + the 20-day cadence + "bundles"):**
1. **Picks & elimination by each check** — an aggregate funnel over a whole
   20-trading-day window: for every gate (`U → I → HR → LT → AC → CS → VD → BR`)
   how many names were evaluated, passed, and eliminated, plus a de-duplicated
   sample of the names dropped at each check.
2. **Every pick tracked by stock AND date** — a per-pick lifecycle ledger keyed
   by `(symbol, entry_date)`: OPEN / CLOSED, hold length, exit reason, realized
   P&L, pulled from `portfolio.csv`.
3. **Bundles (closed vs open for next window)** — the picks entered in a window
   form an **entry-cohort bundle**. A bundle stays OPEN — carried into the next
   window's report — until *every* non-declined pick in it reaches a terminal
   portfolio exit; only then is it a CLOSED (booked) bundle.

**The window / bundle model.** The trading-day calendar is the sorted set of
`picks_<date>.json` dates (those files ARE the real trading days — no NSE holiday
table needed). It is sliced into **non-overlapping 20-trading-day windows**
(`WINDOW_TRADING_DAYS`). A pick is CLOSED when its portfolio status is terminal
(`stopped / target_hit / timed_out / exit_* / superseded`) **and** `exit_date`
is on-or-before the window's end. Comparing `exit_date ≤ as_of` (the window's last
day) — never a wall clock — is what makes every historical window report
byte-identical on re-run. A `declined` pick is treated as resolved (never holds a
bundle open), mirroring the outcome tracker.

**Design decisions (confirmed with the user):** entry-cohort bundles (not a flat
closed/open split); portfolio-terminal-exit = closed (not outcome-horizon
maturity).

**Outputs (atomic writes):** `data/insights/window_<NN>_<start>_<end>.md`
(human narration) + `.json` (sorted-key, versioned `SCHEMA_VERSION`) +
`open_bundles.json` (the rolling "open for next window" set — a derived
convenience output, always safe to overwrite).

**Perf:** the traces dir holds thousands of files, so funnel discovery is a
single `os.scandir` pass filtered by an in-memory set of the window's days — not
one directory glob per day.

**Cadence:** analysis unit is 20 trading days. Safe to run daily — it re-emits the
latest *complete* window (byte-identical) until a new one forms; catch-up is just
recompute. CLI: `python -m backend.insights [--all | --window N | --dry-run |
--data-dir DIR]`.

Verified on the hand-copied data (read-only, no fetch): **44 trading days → 2
complete windows.** W2 (2026-07-02 → 2026-07-24): 1862 ticker-days screened → 9
distinct picks; funnel shows **AC eliminates 94%, BR 98%** (consistent with
pre-breakout bases where BR is not-yet-applicable). Bundle W2: 22 picks, 16 closed
(mostly `superseded` churn + one stop-out + two `declined`), **6 open → carried
forward**. W1 is empty (the portfolio only starts inside W2) and correctly shows
nothing.

Tests: `backend/tests/test_insights.py` — 15/15 (window slicing, pick
classification incl. future-dated exit + declined + superseded, funnel counts +
sample names, bundle carry-forward across two windows, byte-identical rerun,
graceful under-a-window).

Not yet (deliberately): **indicator attribution** ("which check is helping, which
to penalize/remove") is parked in `WISHLIST.md` — it needs matured `outcomes.jsonl`
and most of the current bundle is still open. The scheduling hook (Task Scheduler
vs a guarded `nightly.py` step) and a UI tab are also unbuilt — the module was
requested as standalone.

## 2026-08-03 — Increase pre-breakout picks: relieve the not-yet-applicable BR leg + top_n 3→5

Diagnosed against the hand-copied `picks_2026-07-31.json` / `picks_2026-08-03.json`
(no traces for these dates — worked from the picks + `closest_to_firing` +
`pulled_down_by`). Findings:
- Both days already deliver **3/3 pre-breakout** picks (all `tier=early`, all
  BR-fail per `gate_confirmation_status`). The recent work holds.
- The strongest quiet accumulation bases (POWERGRID, DLF, DIXON, CESC, ...) sit at
  composite **0.15–0.22 vs τ=0.28**, EVERY one `pulled_down_by = BR`. Example:
  POWERGRID — "close 284.80 not ≥ 20d high 290.95 (no breakout); volume 0.56×
  adv (dry-up); close at 40% of candle." A textbook pre-breakout base.

Root cause: a pre-breakout base has BR *failed* only because the breakout hasn't
fired yet — BR is **not-applicable**, not a real negative — yet its full 0.20
weight is counted against the setup while τ is calibrated for the whole gate set.
The 2026-07-13 pre_breakout reweight relieved VD but not BR.

Fix (structural, same pattern as the VD reweight — NOT a threshold hand-tuned to
these two days):
- `pipeline._reweight_for_trigger` now also relieves the BR leg in the
  `pre_breakout` regime: `TRIGGER_BR_SHRINK_FRAC` (default **0.5** — half, so a
  pre-breakout still "intends" to break out and AC can't dominate) of BR's weight
  is pooled with the VD relief and split to LT + AC. Sum-preserving. Gated by the
  existing `pre_breakout` regime (`AC.score ≥ 0.6`), so only genuinely strong
  coils benefit. Set `TRIGGER_BR_SHRINK_FRAC = 0.0` for exact prior behaviour.
- `orchestrator.DEFAULT_TOP_N` 3 → 5 so the extra bases that now clear τ actually
  surface (a cap, not a floor — thin days still show fewer).
- Only the `pre_breakout` regime changes; `sos_breakout`/`neutral` and the τ / hard
  gates are untouched.

Honesty notes: (1) the magnitudes (0.5 relief, top_n 5) are starting points — per
PRINCIPLES §9 the RL bandit ratifies them on ≥90d of outcomes; both are one-line
reversible. (2) The lift only applies to bases in the `pre_breakout` regime
(AC ≥ 0.6); if even more pre-breakout picks are wanted, `TRIGGER_AC_MIN_SCORE` is
the next (riskier — Bajaj-Auto fragility) knob. (3) The real-world increase will
show when the pipeline is re-run on the laptop with this code and the new picks
copied back — I can't run it offline.

Tests: `scripts/test_pre_breakout_accuracy.py` — `test_pre_breakout_reduces_vd_
and_br_weight` (both legs shrink, freed split to LT+AC, sum preserved),
`test_br_relief_lifts_prebreakout_composite` (strict lift with relief on vs off).
33/33; full backend package 115/115.

## 2026-08-03 — Fix distribution-day over-firing + day-0 coherence gate (picks vs positions)

User report: every "Early Accumulation" pick was simultaneously flagged
"FLIPPED / Distribution flip — exit" on the positions page, all showing **3
distribution days in the last 15**. The scanner was recommending stocks its own
exit monitor would sell immediately. Two root causes, both fixed; a third
theory (an OBV legacy-vs-normalized split) was investigated and deferred — see
below.

**Root cause 1 — `distribution_day_count` was statistically far too loose.** The
2026-08-03 exit-watch shipped it as "down-close on volume > the PRIOR DAY's" —
that's ~1-in-4 bars by chance, so `E[count] ≈ 3.4` over 15 bars and it tripped
`>= 3` on a MAJORITY of stocks, including healthy accumulation bases. The exit
monitor therefore flagged almost everything as distribution.
- Fix (`indicators.distribution_day_count`): a distribution day is now a
  down-close on volume ABOVE the trailing 20d average (ADV), measured on the
  bars before the window so a distribution day can't inflate its own baseline —
  the SAME rule the `[DV]` stage already uses. Genuine quiet bases now score 0–1;
  `>= 3` again means real repeated heavy-volume selling.

**Root cause 2 — the exit-watch signals were never checked at entry.** A stock
could clear the composite and be picked while its recent tape (distribution
cluster / AVWAP breakdown) would trip an immediate exit — the picks page and
positions page told different stories on day 0.
- Fix — **day-0 coherence gate** in `rank.rank_survivors`: each survivor is now
  checked with the SAME distribution-day + AVWAP-breakdown rules and thresholds
  as the exit layer (imported from `signal_trajectory`:
  `DIST_DAY_EXIT_COUNT`, `AVWAP_ANCHOR_LOOKBACK`, `AVWAP_CONFIRM_CLOSES`), and a
  setup that would immediately exit-flip is kept OUT of the top-N. Entry and exit
  are now in lockstep by construction. Recorded on
  `confirmation_components.day0_exit_watch` for the trace; excluded names logged;
  shows FEWER rather than backfilling. Reversible via `EXCLUDE_DAY0_EXIT_WATCH`.
- The 2026-08-03 self-veto (`_partition_missed`) generalised to
  `_partition_selectable` / `_selection_veto_reason`: excludes `entry_timing ==
  "missed"` (default), the day-0 exit-watch (default), and — new, OFF by default
  — `entry_timing == "late"` (`EXCLUDE_LATE_ENTRY`, opt-in; "late" is extended-
  but-not-distribution, and the reported bug doesn't require it).

**Investigated & DEFERRED — the OBV legacy-vs-normalized split.** A second
diagnosis claimed the trajectory reads legacy `obv_slope_pct` while entry uses
normalized `obv_norm_slope_pct`, causing false flips. Verified: the LT gate
(`lt_flow.py`) and the trajectory BOTH use the legacy form (mutually consistent,
symmetric +3/−3), so this is NOT the reported symptom (which is distribution
days). It IS a real inconsistency for the `early_accumulation` badge / `[LTV]`
(which use the normalized form), but correcting the trajectory to normalized
requires recalibrating `FLIP_THRESHOLD_OBV_90D_PCT` on real traces — deferred
until data is hand-copied (no offline calibration; avoids a blind change to exit
sensitivity).

Tests: `test_exit_layers.py::TestDistributionDayCount` rewritten for the ADV rule
(heavy-volume down-closes counted, light-volume ones not); `test_missed_
exclusion.py` → `TestPartitionSelectable` (missed / day-0 exit-watch / late-off /
fail-open / all-vetoed). Full backend package 115/115; accuracy script 32/32.

## 2026-08-03 — Self-Veto Override at selection: "missed" (Stage 4 / distribution) setups can't reach top-N

User report: picks labelled **"MISSED · exit zone, not entry"** were appearing in
the top-3. Root cause: that label is `entry_timing == "missed"` from the
Weinstein/Wyckoff lens (`volume_signals._classify_entry_timing` — fires on
`stage_4_decline`, wyckoff `distribution`/`markdown`, or `raw_score < -0.10`), but
the composite pipeline **never consulted it** (`indicators.py` deliberately didn't
carry the narrative engine forward, and `[LTV]`'s single OBV-90d gate ≠ the
Stage-4/distribution classification). So a distribution name could clear the
composite and rank into the picks while our own volume lens said "exit zone".

Fix — the Self-Veto Override applied at selection (`backend/stages/rank.py`):
- `rank_survivors` now computes `volume_signals.compute(...).entry_timing` for each
  survivor (recorded on `confirmation_components.entry_timing` / `.weinstein_stage`
  for the trace + card), and **excludes `entry_timing == "missed"` from the top-N**
  via the pure, unit-tested `_partition_missed` helper.
- If the veto leaves fewer than `TOP_N` actionable setups, we present **fewer**
  (honest) — never backfill with a distribution name. Excluded symbols are logged.
- Fail-open: a compute error or short history → "unknown" → NOT excluded (never
  over-exclude). Reversible via `EXCLUDE_MISSED_ENTRY` (default True).
- Scope: only `"missed"` is dropped. `early` / `mid` / `late` / `unknown` still
  select normally (the user asked specifically for the "exit zone, not entry"
  case). `late` demotion is available later if wanted.

This is a genuine SELECTION change (changes which stocks land in top-N), made on
explicit user request; it does not touch scoring weights or the composite gate.
Tests: `backend/tests/test_missed_exclusion.py` (4) — partition logic (only
"missed" dropped, fail-open on missing verdict, all-missed → empty pool) and a
real-frame check that a sustained downtrend is classified "missed". Full backend
package 113/113.

## 2026-08-03 — Exit upgrades: ATR-adaptive stop/ladder (§3) + §5 exit-watch signals

Two exit-side improvements the user approved after the exit-layer audit. Both
bring the live code into line with PRINCIPLES; the audit confirmed the rest of
the exit stack (B1 flips, fast-distribution, healing override, time-stops,
`_action_for` priority) was already sound.

**A. Volatility-adaptive stop + R-based ladder (PRINCIPLES §3).** The live sizer
hardcoded an 8% stop with +8/+16% targets; a volatile name could be stopped out
on normal noise. `position_sizer.size_position` now accepts `atr_pct` (a
fraction): `stop = max(STOP_PCT, ATR_STOP_MULT × atr_pct)` and the ladder becomes
R-based (`T1 = entry + T1_R_MULT·R`, `T2 = entry + T2_R_MULT·R`, `R = entry −
stop`). `hypothesis.build_pick_payload` feeds the [CS] stage's ATR20, so picks
now get volatility-scaled stops/targets. **Backward-compatible:** with `atr_pct`
omitted (every existing caller/test, demo, backtest) sizing is byte-identical to
the old fixed-8% model — the 1% account-risk invariant is unchanged.
- Coupled fix: the day-45 tighten (both `positions_view._action_for` and the
  pick's `exit_schedule.day_45`) now tightens to **entry − 0.5R = (entry+stop)/2**
  instead of a flat `entry − 4%`. Identical (96 on a 100/92 position) for an 8%
  stop; scales correctly for wider ATR stops. Without this, a wide-stop pick
  would have tightened too aggressively at day 45.
- Fix points: `ATR_STOP_MULT` (2.0), `T1_R_MULT` (1.0), `T2_R_MULT` (2.0),
  `STOP_PCT` floor (position_sizer.py).

**B. §5 exit-watch signals now wired into the live trajectory.** PRINCIPLES §5
lists distribution-day count and AVWAP breakdown as exit triggers; neither was
live (they were the planned `exit_watch.py`). Added two pure indicators and wired
them into `signal_trajectory._build_report` as "flipped" states (→
`exit_recommendation` → `_action_for` `exit_distribution`):
- `indicators.distribution_day_count` — down-close on heavier-than-prior volume;
  `>= DIST_DAY_EXIT_COUNT` (3) in the last 15 sessions trips an exit.
- `indicators.anchored_vwap_from_low` / `avwap_breakdown` — VWAP anchored at the
  90-session lowest close (§2.3); `AVWAP_CONFIRM_CLOSES` (2) consecutive closes
  below a previously-holding AVWAP trips an exit. A "had held" guard prevents a
  name that was never above its cost basis from reading as a fresh breakdown.
- Both fire only when triggered (like the bearish volume-spike layer), so healthy
  positions stay uncluttered. Degrade to silent in the file-only replay path
  (`trajectory_between_traces`) where a df isn't available.
- Fix points: `DIST_DAY_EXIT_COUNT`, `AVWAP_ANCHOR_LOOKBACK`,
  `AVWAP_CONFIRM_CLOSES` (signal_trajectory.py).

Tests: `backend/tests/test_exit_layers.py` (14) — ATR sizing (fixed unchanged /
high-ATR widens+scales / low-ATR floor), day-45 0.5R (8% and wide-stop),
distribution-day count, AVWAP breakdown (breaks / holds / anchor), and trajectory
integration (both signals flip the report; sub-threshold does not). Full backend
package 109/109; accuracy script 32/32.

## 2026-08-03 — Fix B1.5 micro-stop label + realign stale exit tests (exit-side correctness)

The failed-breakout micro-stop (B1.5) in `backend/signal_trajectory.py` reported
a close that was BELOW the breakout level as *"Breakout holding above 20d high
500.00 (close 490.00)"* — a false, trust-breaking label. Root-caused to two
things, both fixed:

1. **Real bug — misleading description.** `_fmt_failed_breakout` had a single
   non-fired branch that always said "holding above". Now it checks
   `close >= resistance`: only then "holding above"; a close back BELOW the level
   that simply didn't trip the stop (inside the 1% buffer and/or below the 1.5x-
   ADV supply bar) reads honestly as "Close X back below 20d high Y … below the
   B1.5 trigger". Classifier logic (`_classify_failed_breakout`) unchanged — the
   verdict was already correct; only the human label lied.
2. **Stale tests, not a logic regression.** The two failing tests in
   `scripts/test_pre_breakout_accuracy.py` asserted the PRE-refit thresholds
   (`vol >= 1.0x`) and fed 1.4x volume, which correctly no longer fires under the
   documented 2026-07-18 anti-whipsaw refit (`FAILED_BR_VOLUME_MULT` 1.0 → 1.5x +
   1% close buffer). Updated them to the current thresholds (1.6x volume exercises
   the real fire path) and refreshed their docstrings. **Did NOT revert the
   anti-whipsaw refit** — lowering the bar back to 1.0x would reintroduce the
   day-1 whipsaw exits it was built to stop (DIVISLAB).
- Added `test_report_breakout_below_on_light_volume_labels_honestly` locking in
  the label fix (close below on light volume → "back below", never "holding
  above", and no exit). Accuracy script 32/32; backend package 95/95.
- Knob if you want the micro-stop more/less sensitive: `FAILED_BR_VOLUME_MULT`
  (recommend leaving at 1.5 — B2 −8% + the 90d indicators still catch a genuine
  failure; B1.5 is only the early heavy-volume distribution catch).

## 2026-08-03 — Pre-breakout TAG eligibility guard (3 rules; presentation-only, additive)

New module `backend/pre_breakout_tag.py` + pure indicator
`indicators.stealth_demand_ratio`. Answers one question about an ALREADY-SELECTED
pick — "may it wear the PRE-BREAKOUT badge?" — and attaches
`pick.pre_breakout_eligibility`. **Never changes selection, scoring, sizing, or
exits**; a failing pick keeps its place and just loses the pre-breakout tag
(drops out of any pre-breakout list view). Three user rules (2026-08-03):

1. **Self-Veto Override.** Any internal bearish flag disqualifies the tag — our
   own read wins over a tight-looking base. Reads (does not recompute):
   `entry_stage ∈ {POST_BREAKOUT_EXTENDED, LATE_CHASE, FAILED_BREAKOUT_RETEST}`,
   `accumulation_assessment.contradictions` (`[DV]` footprints + OBV-vs-delivery
   divergence), `accumulation_assessment.would_veto_shadow` (shadow `[DV]` counts
   for the label even while it's trace-only for selection), and a bearish
   `volume_event`. ("Stage 4" needs no code — `[LTV]` hard-gates OBV-90d < 0
   upstream, so it never becomes a pick.)
2. **Unanimous Accumulation — with the healing carve-out.** Coherent flow across
   90d/180d OBV, up/down-90d, and the 10d-vs-30d inflection. Disqualifies on an
   impossible/missing metric, on hemorrhaging (10d & 30d both negative), and on
   any negative long-term read — **unless** the tape is healing (negative-long /
   positive-short: the earliest, most valuable pre-breakout footprint, the same
   carve-out `[LTV]` already makes). Literal strict unanimity would amputate
   exactly these; `HEALING_CARVE_OUT_ENABLED` (default True) is the switch —
   set False for the literal reading.
3. **Stealth Demand (Stealth Accumulation Burst).** Proves buyers are *present*,
   not just that sellers left: requires a right-edge Up/Down volume ratio ≥
   `STEALTH_DEMAND_MIN_RATIO` (default 1.5) over the last `window` bars. This
   resolves the VPA dry-up ambiguity — a quiet base with a HIGH ratio is stealth
   absorption; the same dry-up with a LOW ratio is apathy and is disqualified.

- Wiring: `hypothesis.build_pick_payload` attaches `flow_timeframes` +
  `stealth_demand` (computed where OHLCV/VD features live); the orchestrator
  Phase-3 layer calls `assess_pre_breakout_tag(payload)` AFTER every contradiction
  is attached, so the self-veto sees the complete list. Pure function of the
  payload — deterministic, never raises.
- UI: a "Pre-Breakout" list/section should filter on
  `pick.pre_breakout_eligibility.eligible`; `reason` + the three conflict lists
  make every disqualification auditable.
- Tests: `backend/tests/test_pre_breakout_tag.py` (18) — all three rules, the
  healing carve-out on/off, and the stealth-demand indicator. Full backend
  unittest package: 95/95.
- Fix points: `HEALING_CARVE_OUT_ENABLED`, `STEALTH_DEMAND_MIN_RATIO`,
  `UP_DOWN_90D_MIN`, `PRE_BREAKOUT_STAGES`/`LATE_STAGES` (pre_breakout_tag.py);
  `window`/`adv_window`/`dryup_mult` (stealth_demand_ratio).

**Follow-on (same day) — give the pre-breakout pick teeth + visibility:**
- **Ranker bonus #7 "Stealth accumulation burst"** (`backend/stages/rank.py`).
  The stealth-demand signal now also floats genuine quiet-absorption setups UP
  the pick list: +1 confirmation bonus (weight `BONUS_WEIGHT`) when the right
  edge is BOTH in a dry-up AND demand-dominated (up/down >= `STEALTH_DEMAND_
  BONUS_MIN`, default 1.5). Pure price/volume, so it legitimately scores (unlike
  the scoring-neutral deals/delivery layer) — same mechanism as bonuses #5/#6.
  Additive (never excludes) but note it CAN change which picks land in the top-N,
  since selection is top-N by confirmation score. Tunable / removable.
- **Frontend**: `PickCard` now shows a "⚡ Pre-Breakout" badge (violet when the
  guard clears all three rules, rose "blocked" with the reason on hover when our
  own machinery disqualifies it; " · healing" when the carve-out applied).
  `Pick.pre_breakout_eligibility` typed in `types.ts`. A dedicated pre-breakout
  list/section can now filter on `eligible`. tsc --noEmit clean.

## 2026-07-31 — Presentation order follows confirmation rank, not flow strength (scoring-neutral fix)

Corrects a **presentation-layer** misalignment surfaced by the user: after the
delivery-% work the picks *felt* post-breakout / mature rather than pre-breakout.
Audit confirmed selection was never affected — delivery % is fully scoring-neutral
(absent from `config/stage_weights.json` and `stages/rank.py`; every
`delivery`/`flow_interest` call lives in the orchestrator's Phase-3 I/O layer,
the closest-to-firing panel, or the watchlist). The felt shift came from the
**display order**: `assign_presentation_ranks` sorted by *flow interest DESC*
first, and high delivery % is inherently a *maturity* tell, so mature
already-accumulated names floated to the top and buried the genuine-early /
pre-breakout picks the ranker had deliberately put first (rank.py bonus #6 gives
an early setup two bonuses vs a mid setup's one) — fighting the "enter early"
north star (PRINCIPLES.md §1).

- `flow_interest.assign_presentation_ranks` sort key flipped from
  `(-interest, conf_rank)` to `(conf_rank, -interest)`: the confirmation rank now
  LEADS and flow interest only breaks an **exact tie**. Since confirmation ranks
  are unique per selected pick, in practice `presentation_rank == rank`; the
  tiebreak only bites in the degenerate no-`rank` case. One-line, fully reversible.
- **Delivery stays a fully visible indicator** — the `DeliveryPill`,
  `flow_interest`, `vs_normal` percentile, and the 2026-07-29 OBV-vs-delivery
  divergence flag are all unchanged. It simply no longer re-orders which pick you
  see first.
- Scoring, selection, sizing, exits, and offline behaviour are untouched
  (offline still yields `presentation_rank == confirmation rank`).
- Docs synced: `flow_interest.py` (module + function docstrings),
  `orchestrator.py` Phase-3 comment, `INSTITUTIONAL_FLOW.md`.
- Tests: `test_flow_interest.py::TestPresentationRanks` rewritten —
  `test_follows_confirmation_rank_not_flow_interest` (was
  `test_reorders_by_interest_...`) + new `test_flow_interest_only_breaks_exact_ties`.

## 2026-07-29 — OBV-vs-delivery divergence flag + per-day selection summary (both additive, scoring-neutral)

Two additive features from reviewing the 2026-07-28 picks (GLAND #1, ADANIENT #2,
TITAN #3). Neither touches selection, scoring, sizing, or exits — they add
**visibility only**, so working picks are undisturbed.

**1. OBV-vs-delivery divergence — advisory contradiction (scoring-neutral).**
On the 28th, ADANIENT scored rank #2 on strong OBV accumulation (+98% / +84%)
while its NSE delivery was **weak and falling** (26% today vs 37% 30d-avg,
`flow_interest` suppressed). That OBV↑/delivery↓ split is the classic
*distribution-into-strength* footprint the target profile says to reject — but
nothing flagged it, because `contradictions` (in `stages/render.py:
build_accumulation_assessment`) is populated **only** from the acute
distribution-veto `[DV]` (tape-only), and delivery is deliberately walled off
from the pure stages to stay scoring-neutral.
- New pure helper `flow_interest.obv_delivery_divergence(early_accumulation,
  delivery)` → returns an advisory string when BOTH sides are unambiguous:
  tape reads accumulation (`is_match`, tier `early`/`mid`, OBV-90d normalized
  slope ≥ `DIVERGENCE_OBV_90D_MIN_PCT`) **and** delivery band is `weak` **and**
  its trend is `falling` (real deterioration, not a merely-low name sitting
  flat). Pure, None-safe, never raises.
- The orchestrator's Phase-3 I/O layer appends the string to
  `accumulation_assessment.contradictions` (annotation only, wrapped non-fatal).
  It keeps delivery out of every score — the `[DV]`/pure stages are untouched —
  and needs **no schema bump** (reuses the v7 `contradictions` list the UI
  already renders).
- Validated on the real 28th traces: **fires on ADANIENT, silent on GLAND**
  (delivery strong+flat) **and TITAN** (delivery strong+flat).
- Tests: `backend/tests/test_flow_interest.py::TestObvDeliveryDivergence` (+7,
  covering the three real shapes, the weak-but-flat / low-tape non-fires, and
  None-safety). Full flow suite: 22/22.
- Fix-point: `DIVERGENCE_OBV_90D_MIN_PCT` (default 20.0) — the "strong tape" floor.

**2. Per-day selection summary — one ~1 KB file per trading day.** A high-level
narration of how the universe narrowed to the picks. Read-only; never touches
selection, scoring, the portfolio, or `picks_<date>.json`.
- New module `backend/run_summary.py`: pure `build_summary_md()`; atomic
  `write_summary()` (`.md.tmp`→`replace`) to `data/summaries/summary_<date>.md`;
  `summarize_live()` (computes the **rich** per-gate funnel — screened →
  data-clean → composite S≥τ → picked, plus per-screen pass-rates for
  `AC/CS/VD/BR` — from the in-scope `results`); `summarize_from_picks_file()`
  (**coarse** backfill from a persisted picks JSON); CLI
  `python -m backend.run_summary --all|--date <d>`.
- Wired into the orchestrator: **Phase 7** writes the file each run (non-fatal),
  and the regime-OFF early return writes a minimal "regime OFF" summary so every
  trading day gets one.
- Also lists the 3 picks (confirmation, gate status, flow, headline), a
  "just missed" line from `closest_to_firing`, and a ⚠ caution line whenever a
  pick carries a `contradictions` entry (surfaces feature #1 in the summary).
- **Determinism:** embeds the pick file's own `generated_at` (never a wall
  clock), so regenerating a day is byte-identical. Backfilled the 41 existing
  `picks_*.json` days. Per-gate funnel counts were never persisted historically,
  so backfill is coarse (regime + picks + near-misses); every future live run
  gets the rich funnel.
- Fix-points: `SUMMARY_DIR`, `_GATE_LABEL`, `_FUNNEL_GATES`, `NEAR_MISS_MAX`.

Net: the false-accumulation guard now covers the OBV-vs-delivery case the acute
`[DV]` veto structurally can't see (delivery is scoring-neutral, so it can only
*annotate*, never gate), and every trading day leaves a compact, auditable record
of the funnel. Both are reversible and additive — no pick, score, or rank moved.

## 2026-07-28 — [LTV] pre-breakout carve-out + zero-crossing-safe OBV (don't amputate early bases)

Follow-up to the `[LTV]` veto and the early-accumulation preference below, after
the question "are we compromising any pre-breakout data points / strategies?"
Answer: we were, in two ways — both now fixed.

**1. The sign-flip bug (the real one).** The veto and the early-accum detector
used `indicators.obv_slope_pct` = the ratio `(obv[-1]/obv[-91]-1)`. Its own
docstring warns it "blows up or flips sign when the base bar is near zero" —
exactly the pre-breakout case: a base recovering off a decline has OBV that is
**negative-but-rising**, so the ratio returns a spurious NEGATIVE and the veto
read genuine accumulation as distribution. Demonstrated: for one synthetic early
coil, ratio-90d = **−59.7%** (→ would veto) while the correct normalized slope =
**+86%** (→ passes). Switched the `[LTV]` decision and the `early_accumulation`
durability checks to `indicators.obv_norm_slope_pct` (regression slope
normalized by magnitude — correct sign even across zero). The legacy ratio is
retained in the trace (`obv_90d_slope_pct_ratio`) only to cross-reference the
card's "OBV (90d)" number.

**2. Explicit pre-breakout carve-out.** `[AC]` detects a SHORT-window (~20-60
bar) ADI accumulation divergence, so a genuine Stage 1→2 base can pass `[AC]`
while its 90-day OBV is still net-negative (window straddles the prior
downtrend). The veto now EXEMPTS a candidate with negative long-term OBV when
ALL of: `[AC]` passed with score ≥ 0.6 (a real coil, not marginal — mirrors
`pipeline.TRIGGER_AC_MIN_SCORE`), close ≤ +5% vs the 200d MA (NOT extended — so
it cannot be distribution-into-strength), and OBV-30d normalized slope > 0
(recent flow turned up). Marico fails the extension test (+14% vs 200d MA) and
stays vetoed; a real early coil is preserved. `[LTV]` now runs AFTER `[ACS]/[AC]`
in the chain so it can read the coil score (verified: Marico-style distribution
vetoed, early coil passes, extended coil refused the exemption).

**3. Label consistency.** The "distribution-into-strength" demotion in
`_classify_entry_timing` is now gated on `weinstein_stage == "stage_2_advance"`,
so an EARLY base (stage_1_base / stage_1_to_2) with a transiently negative
OBV-90d is no longer mislabeled "distributing"; it flows to the early/mid logic.

Net: the false-breakout guard is intact (Marico still rejected) while genuine
early / slowly-accumulating pre-breakouts are protected — the profile the user
explicitly wants. All tunable: `PREBREAKOUT_EXEMPT_ENABLED`, `AC_STRONG_MIN`,
`EXT_ABOVE_SMA200_MAX`, `OBV_RECENT_WINDOW` in lt_distribution_veto.py.

## 2026-07-28 — "Genuine early breakout, slowly accumulating" preference + label

The positive counterpart to the `[LTV]` veto below: the veto removes stocks
being *distributed*; this **prefers** the profile the user wants to own — still
near the launch pad AND quietly, durably accumulating.

**New detector** `backend/early_accumulation.py` — `assess_early_accumulation
(ohlcv, stage_results)` returns `{is_match, tier: early|mid, score, reasons,
features}`. Deterministic and self-contained (reads OHLCV + already-computed
VD/AC/CS stage results; it does NOT need the `AccumulationSignals` object, which
the pipeline doesn't compute per-ticker). Profile:
- **Durable slow accumulation** — OBV slope positive over BOTH 90d and 180d,
  up/down-vol-90d ≥ 1.05, and a quiet footprint (VD dry-up / bullish OBV
  divergence, or a genuine AC accumulation score ≥ 0.5). A single-day volume
  ignition spike does NOT qualify — a blow-off is fast, not slow.
- **Early / not extended** (for the `early` tier) — within +12% of the 50d MA,
  180d return ≤ +30%, mature base (CS passed).
Tier `early` = durable-slow AND not-extended; `mid` = durable-slow only.

**Ranker preference** (`backend/stages/rank.py`) — two additive bonuses using
the existing `bonuses_fired` mechanism: +1 for durable-slow accumulation
(early/mid), +1 more for a genuine early (not-extended) entry. A genuine early
accumulation therefore floats above an already-extended or spike-driven breakout
by up to `2 × BONUS_WEIGHT`. **Nothing is excluded** — this only reorders the
top-N (honors the "add, don't rebuild selection" principle). Reversible by
removing the two `bonuses_fired.append(...)` lines.

**Label surfaced** — `early_accumulation` attached to the pick payload
(`hypothesis.py`, reusing the ranker's computation), a new "Early accumulation"
step in the reasoning checklist (`reasoning_points.py`), a 🌱 badge on the pick
card (`frontend/.../PickCard.tsx` + `types.ts`).

**Latent bug fixed along the way.** `PickCard.tsx` renders `pick.reasoning` and
`types.ts` declared it, but the `Pick` Pydantic model did NOT — so
`response_model=PicksResponse` (Pydantic v2 drops undeclared fields) was
silently stripping the **entire reasoning checklist** (plus `entry_stage`,
`entry_stage_features`, `date_labels`) from `/api/picks`. Declared them
(schema v8) so the checklist — including the new Early-accumulation step —
finally reaches the picks page.

Verified: all changed files byte-compile; import + wiring smoke test passes;
synthetic unit check confirms an early+slow setup scores tier `early` (both
bonuses) while an extended-but-durable setup scores tier `mid` (one bonus).

## 2026-07-28 — [LTV] Long-Term Distribution Veto: close the false-breakout hole

**Problem.** Under the v3 soft-gate composite spine only `{U, I, HR}` were hard
gates; `LT`, `CS`, `VD`, `BR` were all *soft* — a failing leg contributed 0 to
the composite but could not drop a ticker. A stock with a tight base + strong
short-term accumulation could therefore clear `S ≥ τ` while its **3-month flow
was negative** (institutions net-selling into the rally). Marico (2026-07) is
the canonical case: Stage-2 advance, 60-day base, Minervini YES — but OBV-90d
`-208%`, CMF-60d `-0.03`, BR volume `1.19× < 1.3×` (BR failed) — and it was
still surfaced as a "breakout in progress / Best buy" pick. The pipeline had
already computed the disqualifying signal (`[LT]` fails on OBV-90d ≥ +3%) and
merely zeroed its margin instead of blocking.

**Fix — a new hard gate.** `backend/stages/lt_distribution_veto.py` (`stage_id
"LTV"`): reject any ticker whose **OBV-90d slope < 0**. Narrowest possible cut —
it fires only when flow is genuinely negative, so flat / consolidating names
(OBV-90d ≥ 0) pass through to the composite unchanged. Symmetric with the exit
rule in `hypothesis.py` (which already exits a held position when "OBV-90d rolls
into a downslope") — entry and exit now key on the same institutional-flow
signal. Runs right after `[HR]` so distributing names short-circuit before the
expensive accumulation / consolidation / breakout legs.
- Wired into `PER_TICKER_CHAIN` (`backend/stages/__init__.py`).
- Added `"LTV"` to `config/stage_weights.json:hard_gate_stage_ids` (the live
  control surface) **and** `pipeline._DEFAULT_HARD_GATES` (so the veto survives
  an unreadable config). Remove `"LTV"` from the config list to disable.
- Threshold `OBV_90D_DISTRIBUTION_MAX = 0.0` is the fix point (backtest override
  key `ltv_obv_90d_distribution_max`). Raise toward +3.0 to demand genuinely
  positive flow (≡ promoting `[LT]` to a hard gate); lower toward -2.0 to
  tolerate near-flat noise.
- Complements the existing `[DV]` veto: `LTV` catches SLOW 3-month distribution
  (cumulative OBV); `DV` catches ACUTE distribution (weak-close spikes, gap-up
  traps, dist-day clusters) on the recent tape.

**Fix — honest labelling.** `backend/volume_signals.py:_classify_entry_timing`
gained a distribution-into-strength override: the `long_term_bullish` OR could
green-light a name on Weinstein-Stage-2 / Minervini alone (both price-vs-MA
facts) and mislabel it "early/mid · breakout in progress" even with falling
OBV-90d. Now, if OBV-90d slope < `OBV_90D_DISTRIBUTION_MAX` the label demotes to
`late` — *"Price looks like a Stage-2 advance, but 3-month OBV is falling … not
a confirmed breakout; wait or pass."* Kept in lockstep with the `[LTV]` gate.

**Scoring untouched.** `LTV` is a pure hard gate (no composite weight); it is
not added to `SCORED_STAGE_IDS`, so the tuner ratchet is unaffected. Delivery %
and bulk-deal flow signals remain scoring-neutral (audited clean 2026-07-28).

Also wired `LTV` into the gate-order/label maps in `orchestrator.py`,
`validate.py`, and `backtest.py` (incl. the `_SCAN_CHAIN` diagnostic) for
visibility. Verified: all changed files byte-compile; synthetic unit check
confirms Gland-like (OBV-90d +) → KEEP, Marico-like (OBV-90d −) → VETOED, and
the entry-timing label flips from "mid" to "late/distributing" on sign change.

## 2026-07-27 — Delivery accumulation ladder: today / week / 15 / 30, shown everywhere

`delivery_advisory` now reports the delivery-% rolling mean over **four windows** —
today (`latest_pct`), week (`avg_5d`), **`avg_15d`**, **`avg_30d`** (plus `avg_20d`
kept internally for the trend/flow level). The advisory reads up to **30 files**
(`MAX_WIN`), retention widened to **45 calendar days** and the fetch look-back to
**55 days** so the 30-day mean is always complete. `delivery` is an `Optional[dict]`
in the schema, so the new fields pass through with no schema change.

**Shown wherever delivery is displayed** — today AND the averages, both:
- `DeliveryPill` face: `Delivery 72%↑ · 30d 66% strong`; tooltip lists today / week
  / 15d / 30d. Both pick and position cards use this shared pill.
- Reasoning checklist: `72% strong, rising (today; wk 70%; 15d 68%; 30d 66%; N on record)`.
- `delivery_advisory.note` and the `flow_interest` reason now carry today + the
  30-day average.
- `frontend/src/types.ts` `DeliveryInfo` gained `avg_15d?` / `avg_30d?`.
- **Closest-to-firing panel now shows delivery too.** Each near-miss row carries
  the full `delivery` advisory (fetched once, reused for its flow strength);
  `ClosestRow` schema + TS type gained `delivery` (and `flow_interest`), and
  `ClosestToFiringPanel.tsx` renders a **Delivery** column with the same pill the
  pick cards use (falls back to "no delivery data"). Also defined the
  `FlowInterest` TS type and added `flow_interest?` / `presentation_rank?` to `Pick`.

Verified: 28 offline tests pass (added a multi-window average test: 1..30 → today 30,
week 28, 15d 23, 20d 20.5, 30d 15.5).

## 2026-07-27 — Delivery auto-loads with bulk + rolling one-month retention

**1. Delivery now auto-fetches alongside bulk on startup — `backend/catchup.py`.**
`catchup` (the `start.bat` boot refresh) fetched block/bulk in Step 1 but had **no
delivery step** — while `nightly.py` had both. That asymmetry is why
`data/delivery/` stayed empty on `start.bat` launches even though block/bulk
appeared. Added the delivery (MTO) refresh to Step 1, mirroring the block/bulk
call (DEMO-guarded, best-effort, logs corpus status). Delivery and bulk now load
together, every startup and every nightly.

*Firewall reality (unchanged):* the fetch only pulls files where **NSE is
reachable** (your laptop). Behind the corporate firewall it quietly no-ops — run
`python -m backend.delivery` where NSE is reachable and copy `data/delivery/`
across (same workflow as OHLCV/deals). If files still don't appear there, the NSE
`MTO_DDMMYYYY.DAT` archive URL may have changed (it's marked "subject to change"
in `delivery.py`) — that's the thing to sanity-check.

**2. Rolling one-month retention for both — `block_deals.py` + `delivery.py`.**
`block_deals.prune_all_csv()` trims `data/deals/all.csv` to a rolling
`DEALS_RETENTION_DAYS = 35` window (atomic rewrite; unparseable rows kept).
`delivery.prune_old_files()` deletes MTO files older than `RETENTION_DAYS = 35`.
Both run **automatically at the end of each live fetch** (DEMO no-op). 35 days
(not 30) so the averaging windows stay complete at the boundary.

*The monthly average already existed* — deals: `net_qty` / `avg_daily_net_30d` /
7d-vs-30d `deal_trend` (30-day window); delivery: `avg_20d` (≈1 trading month) +
`avg_5d`. This change bounds the **data** to a month; the averages were already
monthly.

Verified: 27 offline tests pass (added retention tests: `prune_all_csv` and
`prune_old_files` each keep the last month, drop older); all changed files parse.

## 2026-07-27 — Bulk deals + delivery % as a scoring-neutral flow layer

Bulk/block deals and NSE delivery % now feed a dedicated **institutional-flow**
layer that is **scoring-neutral by design** — it never touches composite `S`, the
confirmation ranker, gate survival, or which stocks are picked. It serves two
roles only: (1) **guide** which stocks to analyze (a watchlist), and (2) **explain**
dropped candidates (strength vs the normal + why they were dropped). See
`INSTITUTIONAL_FLOW.md` for the full design. Rationale: these are the
least-fakeable but flakiest-to-obtain signals (firewalled, hand-copied, often
absent); letting them move scores would disturb working picks and could zero out
dataless days.

**1. Removed all deal/delivery weight from scoring — `backend/stages/rank.py`.**
Dropped the legacy binary block-deal bonus (`_block_deal_net_buy`, `+0.5` when 30d
net-buy ratio ≥ 0.30) and its constants. The confirmation score is now **pure
price/volume**. A short-lived weighted "flow leg" explored earlier the same day
was reverted for the same reason. (Delivery % was never in scoring.)

**2. New presentation module — `backend/flow_interest.py` (scoring-neutral).**
Combines the two signals into ONE strength (0–100) while keeping each leg visible:
deal leg = bulk/block rolling 7d-vs-30d net-buy **trend** + disclosed-institution
boost; delivery leg = 20d rolling delivery-% mean through the NSE weak/strong bands
± the 5d-vs-20d trend. Also computes `vs_normal.delivery_percentile` ("strength
against the normal" = percentile vs today's market cross-section), a `suppressed`
flag (no/weak flow), `why_picked()` (the price/volume basis to show beside a
suppressed pick), `build_watchlist()` (Use 1), and `assign_presentation_ranks()`
(orders picks for display without touching the canonical confirmation `rank`).
Nothing here is imported by a scoring stage.

**3. Use 1 — accumulation watchlist.** `build_watchlist()` ranks the names that
carry real flow (deal symbols ∪ delivery symbols), filtered to moderate+ interest,
as guidance for what to analyze. Attached to the picks response as `watchlist`.
Never enters the scan or changes a gate. Empty when no flow data is on disk.

**4. Use 2 — dropped candidates always shown, enriched.** `closest_to_firing` is
now computed on **every** run (was zero-pick days only), and each row carries
`flow_interest` (strength + `vs_normal` percentile) alongside the existing
`pulled_down_by` (the exact gate that dropped it). So a name institutions are
accumulating that the pipeline dropped is visible with both its strength and the
reason. `orchestrator._closest_row` / `_collect_closest_to_firing` enriched;
`render.py` always attaches the panel.

**5. Performance — batch loaders.** `delivery.all_advisories()` (one corpus load →
`{SYM.NS: advisory}`) + `delivery.latest_market_pcts()` (market baseline) +
`block_deals.deal_symbols()` (one all.csv pass). The watchlist pulls a per-symbol
deal aggregate only for the bounded deal-symbol set — no per-universe-name file
re-reads.

**6. Schema — `middleware/schemas.py`.** Added `ClosestRow.flow_interest`
(`Optional[dict]`) and `PicksResponse.watchlist` (`Optional[list[dict]]`) so the
new fields survive validation when the middleware serves the file. Untyped dicts —
inner keys pass through unchanged.

**Frontend follow-up (not done here).** Backend always emits `closest_to_firing`
and `watchlist`; the UI (`PickCard.tsx` is mid-edit) still needs to render the
closest panel in the **non-empty** state, plus a flow-strength badge and the
watchlist section. Fields to read: `pick.presentation_rank`,
`pick.flow_interest.{level,score,vs_normal,picked_reason}`, `closest_to_firing.*[].flow_interest`,
`watchlist[].flow_interest`.

Verified: 25 offline tests pass (`test_flow_interest`, `test_delivery_fetch_and_reasoning`,
`test_delivery`); `PicksResponse` round-trips both new fields; `build_watchlist()`
and `render_picks_response(watchlist=…)` run and degrade to empty with no data;
DEMO scoring is byte-identical (flow is scoring-neutral).

## 2026-07-27 — Default scan universe: Nifty 100 → Nifty 300

Broadened the daily scan universe from ~100 to 300 names, and made all
user-facing "Nifty 100" wording track the selected universe instead of being
hardcoded.

**1. New universe — `backend/universe.py`.** Added `NIFTY_300` = the top-300
slice of the already-curated `NIFTY_500` list (`NIFTY_500[:300]`, exactly 300
names) — deterministic, offline, **no fabricated tickers**. Registered as
`"nifty300"` and made the **default** (`STOCKYA_UNIVERSE` unset → nifty300; was
nifty100). Added `UNIVERSE_LABEL` (pretty name for logs/UI) and a
`_DEFAULT_UNIVERSE` constant so the default lives in one place. Existing presets
(nifty50/100/200/500/custom) unchanged; override anytime via `STOCKYA_UNIVERSE`.

*Honesty note:* **"Nifty 300" is NOT an official NSE index** (the official broad
indices are Nifty 200 and Nifty 500). `NIFTY_300` is a pragmatic top-300 set.
For the *exact* official constituents of any index, paste them into
`config/universe_custom.txt` and set `STOCKYA_UNIVERSE=custom`.

**2. Regime index is unchanged and intentionally decoupled.** `[RG]` still uses
the **`^CNX100` (Nifty 100) index** as the market-direction proxy — it reads the
market's trend off the large-cap benchmark regardless of how many stocks we
scan. All regime-facing "NIFTY 100" text (RegimeBanner, PicksPage regime
message, regime.py) is left as-is because it correctly refers to that index, not
the scan universe.

**3. De-hardcoded the universe label.** `[U]` gate, `explain.py`, `data_health`
(count check is now universe-agnostic: warns only below ~40, the nifty50 floor),
orchestrator/nightly, backtest, and the middleware 404 now derive the label from
`UNIVERSE_LABEL` / the selected universe. Frontend backtest copy updated to
"scan universe"; docs (README, ARCHITECTURE, PRINCIPLES, PROCESS_FLOW, INSTALL,
AGENT_HANDOFF, `.env.example`) updated to Nifty 300 / universe-agnostic wording.

**Implications to watch.** ~3× more tickers scanned per run (more compute; the
per-ticker chain is already thread-parallel). Stage thresholds and the composite
`τ` were tuned on large-caps — the newly-admitted mid/small names are less
liquid, so delivery/deal/volume evidence is sparser there; the champion-
challenger tuner should be allowed to re-settle on the wider set. Nothing about
selection/sizing/exit logic changed — only which stocks are eligible to be
scored.

Verified: default resolves to `nifty300` (300 symbols); `STOCKYA_UNIVERSE=nifty100`
still yields 98; unknown values fall back to nifty300; 53 offline tests pass;
`tsc --noEmit` clean; touched backend modules import clean.

## 2026-07-26 — Delivery auto-fetch + load-status logging + reasoning-checklist activation

Closes the asymmetry between the deal feeds and the delivery feed, and makes the
delivery feed's **load status** visible (it was invisible before — no log line,
and the UI silently hid the pill when no files were on disk). **Advisory only —
no selection, sizing, or exit change.** All offline.

**1. Delivery fetcher — `backend/delivery.py:fetch_and_cache_delivery()`.**
Block + bulk deals were auto-refreshed nightly (`fetch_and_cache_nse_deals`)
while delivery was **file-only** — the module explicitly *never fetched*. Delivery
is now fetched with the **same best-effort pattern** as deals: per-day
`MTO_DDMMYYYY.DAT` from the NSE archive, backfilling ~40 recent weekdays,
idempotent (skips dates already on disk), `DEMO_MODE`-skipped, and guarded so a
404 / holiday / tiny body is a quiet skip, not an error. Each file lands as
`data/delivery/delivery_<ISO>.csv`, which the existing file-only reader parses
with **no parser change**. Standalone entry: `python -m backend.delivery`.
*Firewall reality:* like the deals fetch, this **no-ops behind the corporate
firewall** — run it on a machine where NSE is reachable and hand-copy
`data/delivery/` across (same workflow as OHLCV/deals).

**2. Load-status visibility.** `backend/nightly.py` now logs delivery corpus
status every run — `Delivery: N day(s) on disk (latest <date>, M symbols); K new
file(s)` — or a loud WARNING when the drop-zone is empty. `delivery_days` /
`delivery_latest` are added to `.last_run.json` extras, and a new **Data Health
probe** (`_check_delivery`, advisory → `warn` not `error` when absent) surfaces it
on the health page. New helper `delivery_corpus_status()`.

**3. Rolling accumulation trend.** Delivery already exposed 5d/20d rolling means;
`DealAggregate` now also carries **additive** rolling fields
(`net_qty_recent`, `avg_daily_net_recent`, `avg_daily_net_30d`, `deal_trend`) that
compare the last 7 days' daily net-buy rate against the 30-day rate → `rising` /
`falling` / `flat`. Existing readers untouched (defaults). Deals and delivery are
kept as **separate** rolling signals (different calculations), not blended.

**4. Reasoning checklist activated — `backend/reasoning_points.py` (new).** The
gates spine had stopped emitting the legacy `reasoning` array, so the front-end
`ReasoningChecklist` was dormant (never populated). `build_reasoning(payload)`
now emits ~9 staged steps from fields the payload already carries — CS/VD/BR,
confirmation, **bulk/block deals (with rolling trend)**, **delivery % (load
status — ALWAYS a visible step, even when no files are loaded)**, participant
evidence, entry stage, holding horizon. Wired in `orchestrator.py` Phase 3 *after*
`payload["delivery"]` is attached; None-safe (never raises). Front end: `PickCard`
now renders a compact checklist; `StockDetailPage` already rendered it and now
populates.

Verified: **53 offline tests pass** (5 new in
`backend/tests/test_delivery_fetch_and_reasoning.py` — DEMO no-op fetch, corpus
status, deals rolling trend, delivery step present-when-unavailable /
reflects-loaded-advisory / never-raises); `tsc --noEmit` clean; all touched
modules import clean; DEMO reasoning smoke shows the delivery load-status step
rendering.

## 2026-07-26 — Cleanup: prune dead code + dedup filename-date parsing

Keep-only-what's-used pass over this session's work:

- **Deleted 3 now-unused frontend components** — `Disclaimer.tsx`,
  `ExitScenarios.tsx`, `PriceSparkline.tsx`. All were removed from their pages
  earlier this session and left as dead files "for revert"; confirmed zero
  imports remain, so they're gone.
- **Consolidated the filename-date parser** (ISO / DDMMYYYY / DDMMYY) that was
  duplicated in `delivery.py` and `archive.py` into one helper,
  `backend/datekeys.py` (`date_from_filename` / `iso_from_filename`). Both
  callers now share it.

Verified: 41 offline tests pass; `tsc --noEmit` clean (proves no dangling
imports of the deleted components).

## 2026-07-26 — Data-file archiver (`backend/archive.py`)

Keeps `data/` small and fast without losing history: aged **dated** files are
**moved** (not deleted) into `data/archive/<family>/`. Deterministic, offline,
None-safe.

**Scheduling — mirrors the insights file.** `data/daily_diagnostic.md` has no
schedule of its own; it's written as a guarded step inside the nightly pipeline
run. The archiver is wired the same way — `run_archive()` runs as a guarded,
non-fatal step in `backend.nightly` (cheap, mostly a no-op) — and is also a
standalone entry point for an independent cron / Task Scheduler line:

    python -m backend.archive            # archive per the retention table
    python -m backend.archive --dry-run  # report only, move nothing

It reports health via `data_health.record_run(kind="archive", …)` like the other
jobs.

**Retention table** (calendar days; ~180 trading ≈ 260 calendar):
`data/delivery/` 260d · `picks_<date>.json` 260d · `position_traces/` 260d ·
`traces/run_*` 400d (safety net — weekly-learn is the primary manager of scan
traces). All tunable in `DEFAULT_RULES`.

**Safety.** MOVE, not delete (recoverable). Only files with a parseable date in
the name are touched. A protected-name guard (`outcomes.jsonl`, `portfolio*`,
`daily_diagnostic.md`, `.last_run`, `*.bak.*`, `README`) is a second line of
defense so cumulative/stateful files are never archived. Missing source dirs are
a no-op.

**Verified offline.** 7 new tests (`backend/tests/test_archive.py` — date
parsing, aged-only moves, dry-run moves nothing, protected-never-moves,
missing-dir safe) pass; a `--dry-run` on the real `data/` correctly flagged only
ancient (2024) scan traces and nothing else; `py_compile` + `backend.nightly`
import clean.

## 2026-07-26 — NSE delivery-% advisory on picks + positions

Delivery % (deliverable qty ÷ traded qty) — the accumulation-vs-churn signal
Yahoo can't provide (it carries traded volume only) — is now surfaced on pick
and position cards. A 3× volume spike at 30% delivery is churn; the same spike
at 75% is real accumulation. **File-only** (manual NSE MTO drop into
`data/delivery/`, the same offline pattern as OHLCV); **never fetches**.
**Advisory only — no selection, sizing, or exit change.**

**1. Loader — `backend/delivery.py`.** Parses the NSE "Security-wise Delivery
Position" / MTO file (record-type-20 rows, 7 fields incl. the unlabeled Series
column; keeps `EQ` only), matches `ABB` ↔ our `ABB.NS`, and reads the trade date
from the filename (ISO / DDMMYYYY / DDMMYY / `MTO_*`) with a header-line
fallback. `delivery_advisory(symbol)` returns latest %, 5-day & 20-day averages,
trend (rising/flat/fading), absolute level (**strong ≥60 / moderate / weak
<40**), and a human note. None-safe: no files on disk → `available:false` and the
UI hides the line.

**2. Picks.** Attached in `orchestrator` Phase 3 (the I/O layer — the pure
stages stay I/O-free), so it persists in `picks_<date>.json`.

**3. Positions.** Attached in `positions_view` alongside the gauge.

**4. Frontend.** New `DeliveryPill.tsx` on `PickCard` + `PositionCard`, coloured
by level (emerald/amber/rose), hidden when no data. Also fixed a stale
`PickCard` drill-down hint (the exit schedule + price chart it referenced were
removed earlier).

**5. DTOs.** Optional `delivery` dict on the `Pick` and `Position` models
(tolerant — older payloads still validate).

**Retention (operational).** Keep ~180 trading days of files in `data/delivery/`,
archive older — covers the 90-day pick trend and a position held to the day-180
cap. Minimum 90.

**Still parked** (`ideas.md` Follow-up A): feeding delivery into the composite
**score** stays shadow/advisory until trace evidence shows it earns a weight —
per the repo's "no scoring change without evidence" rule.

**Verified offline.** 5 new tests (`backend/tests/test_delivery.py` — EQ filter +
header-skip, symbol normalization, level bands, rising trend, DDMMYYYY filename,
missing-dir) plus the 29 gauge tests all pass; `py_compile`, middleware import,
and `tsc --noEmit` clean. Not run against real delivery files yet (awaiting your
first `data/delivery/` drop).

## 2026-07-25 — 5-color accumulation-strength gauge + historical date replay

A per-position **"how strong is the accumulation, and how much adversity can it
absorb"** gauge, shown as a low→high 5-segment bar on every position card, plus
a date-picker that replays **how a position opened on a past recommendation day
would stand today — safe or risky**. Deterministic and firewall-safe (reads
persisted files; never fetches). **Purely additive — no selection, sizing, or
exit decision changes.**

**1. Pure gauge — `backend/accumulation_gauge.py` (no I/O).** Maps signals the
system already computes to a 1..5 level (1 red FLIPPED → 5 dark-green STRONG).
The colour SPINE is `trajectory.overall` (strong/stable/unknown/weakening/
flipped — already a 5-rung ladder). `action_label` / `trajectory_flip` /
`close≤stop` only ESCALATE toward red or CONFIRM green — they never set a colour
alone (this avoids the collapse a pure-`action_label` gauge would suffer, since
the soft-weakness labels rarely fire while `soft_signal_count` is unwired).
`gauge_from_position` renders both the live card and the date-replay (via a
hypothetical position); `gauge_from_trace_features` is a pure 0–100 absolute-
strength scorer over validated per-date fields (no shadow pressure, no AVWAP).

**2. Per-stock adversity buffer (dynamic, not a global setting).**
`buffer_sessions ≈ headroom_to_stop_% ÷ atr_pct`, where `atr_pct` is the stock's
own ATR(14)/close from its entry `[CS]` trace. A high-volatility name burns its
buffer faster; the buffer grows as price climbs off the stop. Bucketed into the
user's review cadence — **2 checks/day (afternoon + night)** — with advisory
text (ACT_NOW → SKIP_SEVERAL). The buffer is an advisory, clearly not a market
prediction.

**3. "If I'd entered on D, is it safe today?" replay — `position_history.py`
(file-only, no fetch).** `available_position_dates(symbol)` lists the days the
symbol was **recommended** (scans `data/picks_<date>.json`, **not** every
scanned day). `position_if_entered_on(symbol, D)` treats D as a hypothetical
entry and compares the accumulation trajectory **from D to the latest trace on
file** — reusing the *same* classifier as the live bar via the new pure
`signal_trajectory.trajectory_between_traces` (no live fetch; "current" comes
from the latest trace, not Yahoo). It derives the hypothetical entry (D's close),
a −`STOP_PCT` stop, P&L since D, and a **safe / caution / risky** verdict, then
renders through the same gauge. "Today" = the latest trace on disk (a holiday
just means that's the previous working day). Deliberately does **not** use
`backtest.py`'s `as_of` path (which fetches Yahoo).

**4. Freshness gate — `backend/day_freshness.py`, wired into the picks server.**
One simple 16:00 IST cutoff, applied in `middleware/picks.get_or_generate_picks`:
**before 16:00** the snapshot is always regenerated on load so new intraday data
shows; **16:00 onward** an existing snapshot is FROZEN and served as-is; **no
data for the day** (holiday) falls through to the previous working day. **Refresh**
(`POST /api/picks/refresh` → `generate_picks(force=True)`) does a full
**delete-and-recreate** via `picks_cache.delete_picks`. The picks page header now
shows `generated_at` with time (IST) so it's clear when the snapshot was built.
(Trade-off: before 16:00 every `/api/picks` load re-runs the pipeline — chosen
deliberately over a staleness guard for simplicity.)

**5. Wiring (additive).** `positions_view.list_active_positions` attaches
`accumulation_gauge` per row (reads `atr_pct` via `position_history`);
`position_trace` persists it (`SCHEMA_VERSION 1→2`, tolerant readers unaffected);
`middleware` adds `accumulation_gauge` to the `Position` DTO and two endpoints:
`GET /api/positions/{symbol}/dates` and `/api/positions/{symbol}/as_of/{date}`.

**6. Frontend.** New `StrengthBar.tsx` renders the low→high bar + date-replay
picker at the top of each `PositionCard` (outside the card `<Link>` so controls
don't navigate). `types.ts` / `api.ts` extended. **Removed the SEBI "consult a
SEBI-registered advisor" `Disclaimer` banner from all pages** (Picks, Positions,
Backtest).

**7. Stock detail page decluttered.** Removed the hardcoded `ExitScenarios`
block (the same five A/B1/B2/C/D scenarios with identical prose on every stock,
only prices interpolated — repetitive filler) and both charts. An accumulation
time-series chart was briefly added then removed at the user's request; the
6-month `PriceSparkline` is also gone. The *enforced* exits are unchanged
(position action pill + time-stops); the exit strategy still lives in
`PRINCIPLES.md` §4. `PriceSparkline.tsx` / `ExitScenarios.tsx` remain in the tree,
unused, for easy revert. The "if I'd entered on D" replay (point 3) is where the
per-date safe/risky read now lives.

**Blast radius / risk — annotation only.** No gate, sizing, or exit change; a
gauge failure is caught and yields `None` (bar hides, card renders). Old traces
and payloads still validate (optional field).

**Verified offline.** 29 new stdlib unit tests
(`backend/tests/test_accumulation_gauge.py`, `python -m unittest` — all pass)
cover the level mapping, red overrides, action caps, ATR buffer math, absolute
score bands + renormalization, the single-cutoff freshness gate (before 16:00
regenerates, at/after 16:00 frozen, naive-time assumed IST), the
recommendation-only date filter, and the "if entered on D" replay (weakened →
risky, still-strong → safe, missing-entry → unavailable). `py_compile`
on all touched backend files, FastAPI route registration, a synthetic live-gauge
call, an import check of the wired picks server, and `tsc --noEmit` on the
frontend all pass. Not run against live data / the browser (firewall; no live
smoke tests).

## 2026-07-24 — Outcome documentation made reliable (tracker was never wired)

The reward signal the whole tuner depends on was being recorded **never**.
Three defects, all fixed:

**1. `run_outcome_tracker` was dead code — called from nowhere.** Wired into
the daily driver `backend/nightly.py` (guarded, non-fatal, reuses the same
snapshot-based close as the position-trace block). Now every daily run records
matured outcomes.

**2. Only the hardcoded 90/180 windows were checked — not the pick's own
target.** Portfolio rows carry their own `horizon_days` (30/60/90/...). The
tracker now snapshots at the pick's OWN target horizon *and* the tuner's
standard 90/180, tagged by a new `horizon_kind` field
(`standard` / `pick_target` / `standard+pick_target`). New helper
`outcome._pick_horizon_days`.

**3. Exact-day equality lost outcomes permanently on a missed run.** The old
`if target_d != today: continue` meant a target date landing on a weekend /
holiday / app-off day was never captured — the window closed forever. Now fires
**on or after** the target date (catch-up), with idempotency preserved by
`_already_logged(trace_id, horizon)`. Each row documents `nominal_target_date`,
`snapshot_date`, and `snapshot_lag_days` so a late capture is honest and
auditable.

**4. Late catch-up is now priced AS OF the target date.** The close callable
signature is `fetch_close(symbol, as_of)`; the shared builder
`outcome._default_asof_close` returns the close as of the target date via
`fetch_ohlcv(end=...)`, so mtm/realized are honest at the target even when the
logging run was late. `snapshot_lag_days` now records only run lateness, not
price error. (This was flagged as a parked refinement in the prior draft — now
shipped.)

**5. Automatic, deterministic, no-LLM generation.** `outcome.main()` +
`if __name__ == "__main__"` make it runnable standalone
(`python -m backend.stages.outcome`) on any schedule, and `nightly.py` reuses
the same `_default_asof_close` (single source of truth, no drift). The runtime
never calls an LLM — outcome generation is pure data-layer + arithmetic; any
LLM advice happens offline against the produced `outcomes.jsonl`.

**Blast radius / risk — measurement only.** No change to selection, sizing, or
exits; this is the `[O]` documentation path. Additive fields + additional rows
only (tolerant readers unaffected; `label_schema_version` stays 2). Verified
offline: new stdlib unit tests (`backend/tests/test_outcome_and_indicators.py`,
`python -m unittest` — 5 pass) cover as-of pricing, catch-up, per-pick horizons,
idempotency, `declined` skipping, not-due deferral, and signed-pressure math on
real ABB bars. Earlier dry-run against the real 22-pick `portfolio.csv` wrote 31
rows at correct horizons, idempotent on re-run, with the real `outcomes.jsonl`
untouched.

## 2026-07-24 — Signed-pressure SHADOW instrumentation in `[VD]` (+ KIMI3 review verdict)

Evaluated an external "KIMI3" accumulation review against the live code and a
2-week personal-laptop run (traces Jul 2–23, ~2000 files). **Shipped one
trace-only change; everything else was rejected on evidence and parked in
`ideas.md`.**

**1. `[VD]` now emits `signed_pressure_ewm.{hl3,hl10,hl30}` — trace-only.**

The signed-pressure primitives (`indicators.signed_volume_pressure` /
`ewm_signed_pressure`, built 2026-07-17) were pure but **dead code** — never
called, confirmed by 0 of ~2000 laptop traces containing them. Without emission
the shadow-correlation gate the refit plan requires could never accumulate.
`backend/stages/volume.py` now computes the three-horizon EWM reads (halflife
3/10/30 ≈ week / mid-swing / base-period) and writes them into the `[VD]`
trace features.

**Blast radius / risk — none to selection.** Does NOT touch `passed`, `score`,
or `margin`; composite weight stays 0, distribution veto stays `shadow`. Which
stocks get picked is unchanged. None-safe (nulls under 61 bars). Verified on
real ABB bars (`hl3/10/30 = 0.199 / 0.121 / 0.091`) and on a 10-bar slice (all
null). Deterministic; backtests remain byte-identical for any ticker whose
prior traces lacked the new key.

**2. KIMI3 recommendations — rejected, documented in `ideas.md`.**

- **Flip distribution veto to `block`** — rejected *on evidence*: over Jul 2–23
  the shadow veto would have fired on **35% of breakout candidates (203/582)**,
  ~90% from one rule (`dist_day_cluster`). Blocking would cull a third of the
  funnel on a single trailing-down-day signal. Stays in shadow.
- **Wire signed pressure into live scoring / young-position exit** — no shadow
  history yet (that is what change #1 begins to fix); also re-points at the
  single-bar-sensitivity failure mode that the post-Bajaj-Auto velocity-bonus
  cut and symmetric flip thresholds were built to avoid.
- **Sector-relative CMF bonus** — references a `cmf_21d` indicator that does not
  exist and sector data that is not wired. Duplicate of the parked
  *Precision-first refit → Follow-up B*.
- KIMI's `avwap_20` / `cmf_21d` were hallucinated; its "50% accuracy" and
  "enough shadow history" premises were fabricated (no matured outcomes).

The qualified/parked detail lives in `ideas.md` → *"KIMI3 accumulation
recommendations — evaluated & parked (2026-07-24)"*, which cross-links the
owning pillars (*Precision-first refit*, *Balanced-holding pillar H*,
*Multi-window accumulation label*).

## 2026-07-21 — VSA effort-vs-result gate on the pocket pivot

Tightens the pocket-pivot trigger so a big-volume bar that *didn't move price*
no longer qualifies. Wyckoff/VSA principle: volume is the **effort**, the bar's
spread (High-Low) plus close location are the **result**. A large-volume /
tiny-spread up bar — or a wide bar that closed weak — is churn / absorption
(an HFT-style volume micro-trap), not genuine demand.

**1. New pure helper — `backend/indicators.py::effort_vs_result_ok(df)`**

Confirms the LAST bar produced a result:

- **Spread expansion** — bar `(High - Low)` exceeds the mean spread of the
  prior `lookback` (default 20) bars, the bar itself excluded so it can't
  inflate its own baseline. Parameter-free: the threshold *is* the trailing
  average, no tuned constant. (Fixes the exclude-today flaw in the originally
  proposed `sma(high-low, 20)`.)
- **Close location** — close in at least the upper half of the bar's range
  (the midpoint, the natural neutral cut), rejecting wide-but-weak upthrust /
  churn bars.

Degrades gracefully to whatever prior history exists (down to `min_prior_bars`),
so it also works inside the short (~30-bar) count window. Pure, deterministic.

**2. Wired into both live pocket-pivot sites through the one helper**

- `backend/stages/rank.py::_check_pocket_pivot_today` — the `[RK]` rank bonus.
  Bonus label now reads `Pocket-pivot today (effort-vs-result)`.
- `backend/volume_signals.py::_pocket_pivot_count` — the narrative-engine count
  that feeds the accumulation composite + entry-timing.

Single source of truth so the two can't drift (the same lesson as the OBV
single-implementation fix).

**Blast radius / risk.** Pocket pivot is a bonus/annotation, not a hard gate —
tightening it makes the bonus rarer but cannot cause zero-picks. Selection
gates (`[U] [I] [HR]` … `[BR]`) are unchanged. Deterministic; backtests remain
byte-identical on re-run for any ticker whose pocket-pivot bars were already
wide + strong.

**Parked siblings.** Two related Wyckoff ideas from the same review were
deferred with reasoning captured in `ideas.md` → *"Wyckoff/VSA fine-tune trio"*:
**A** price-tightness `std(close,10)` in `[AC]` (largely redundant with the
existing range+dryness+divergence gate; trace it before gating) and **B**
anchoring `[AVWAP]` to the selling climax (correct instinct but the naive
"highest-volume bar" can anchor to a top — needs a guarded-climax rule, and the
`[AVWAP]` stage isn't built yet).

## 2026-07-21 — Entry-stage label ladder (pre/at/post-breakout)

Adds an advisory ladder that answers a question the UI could not answer
before: **"is this pick pre-breakout, at the pivot, freshly confirmed, or
already extended?"** Motivated by a user comparison of ABB (recommended
2026-07-10, +9.96% by 2026-07-20) vs COLPAL (fresh candidate 2026-07-20).
Both had near-identical 5-week base tightness (9.79% vs 9.13%) but sat on
opposite sides of the breakout cycle. Chart shape was the same; the
timing was opposite. There was no field on the pick payload that made
that distinction machine-readable.

Follows the "additive labels over pick redesigns" preference: selection,
ranking, sizing, and exit rules are byte-identical. Only the payload
grows.

**1. New module — `backend/entry_stage_label.py`**

Pure function `entry_stage_label(**features) -> str`. Zero I/O.
Deterministic. Mirrors the shape of `backend/action_labels.py` but
classifies the *entry moment* rather than the *holding lifecycle*.

Ladder (11 states):

```
DEEP_BASE                  ≥8% under 20d high
BUILDING_BASE              -8..-2% under, tightness 10-12%
COILED_PRE_BREAKOUT        -8..-2% under, tightness <10%
AT_PIVOT                   |break_pct| ≤ 1.5%, vol10/vol50 ≥ 1.0x
AT_PIVOT_NO_DEMAND         |break_pct| ≤ 1.5%, vol10/vol50 < 1.0x
BREAKOUT_CONFIRMED_TODAY   BR gate passed on this bar
POST_BREAKOUT_HEALTHY      0..+5% above SMA20 (or +0..+5% since entry)
POST_BREAKOUT_EXTENDED     +5..+10% above SMA20
LATE_CHASE                 >+10% above SMA20 within 10 bars of trigger
FAILED_BREAKOUT_RETEST     -3% or worse within 10 bars of trigger
DATA_UNAVAILABLE           essential features missing
```

All threshold constants live at the top of the file — the ONLY place
band edges live. Any tuner ratchet works on the constants; callers
never hard-code an edge.

**2. Wired in `backend/stages/hypothesis.py::build_pick_payload`**

Fresh picks now carry two additional keys:

- `entry_stage` — one of the 11 ladder labels.
- `entry_stage_features` — audit dict:
  `{break_pct, close_vs_sma20_pct, vol_ratio_10d_50d,
    tightness_25bar_pct, br_passed_today}`.

Inputs are computed from the pick's own OHLCV (SMA20, 25-bar high/low,
10-bar & 50-bar volume mean) plus BR features (`break_pct` and
`br.passed`). No new fetch; all inputs already in memory.

**3. Wired in `backend/positions_view.py::list_active_positions`**

Held positions now carry `entry_stage` alongside `action_label`.
Inputs are `days_since_scanner_entry` + `pnl_pct`; the classifier
degrades gracefully when SMA20 is unavailable and falls back to the
gain-since-entry proxy for POST_BREAKOUT_* / LATE_CHASE /
FAILED_BREAKOUT_RETEST classification.

**4. Schema bumped — v7 → v8 in `backend/stages/render.py`**

Catchup will now regenerate any picks_<date>.json written before the
label was added. Field is additive; older UI code that doesn't know
about `entry_stage` simply ignores it (tolerant reader convention).

**5. Sanity check on the motivating cases**

| Snapshot | Label produced |
|---|---|
| ABB @ 2026-07-10 (pre-pick, break_pct=-6.41%, vol10/vol50=0.78×) | `COILED_PRE_BREAKOUT` |
| ABB @ 2026-07-20 (held, +9.96% in 8 sessions, close/SMA20=+6.35%) | `POST_BREAKOUT_EXTENDED` |
| COLPAL @ 2026-07-20 (candidate, break_pct=-1.10%, vol10/vol50=0.65×) | `AT_PIVOT_NO_DEMAND` |

Matches the eyeball comparison exactly. The ladder codifies what a
human previously had to read off a chart.

**6. Explicitly out of scope**

- **No changes to selection / sizing / exits.** Composite/BR still owns
  picking; `action_label` still owns holding lifecycle.
- **No frontend surfacing yet.** The field is present on the API
  payload; a UI pill next to the pick headline is a follow-up.
- **No back-population of historical outcomes.** Old traces do not get
  labeled retroactively; only forward picks and today's held positions
  carry the field.

## 2026-07-19 — Weekend / holiday no-fire guard

Ships the behavior parked yesterday in `ideas.md → Weekend / holiday
no-fire behavior`. On non-trading days the pipeline no longer writes
`data/picks_<date>.json` or touches the portfolio ledger; the middleware
serves the previous active trading day's picks instead. Motivated by
the user ask: *"on saturday and sunday it should not create a file and
picks also holidays (when no data found). should show previous active
day."*

**1. New module — `backend/trading_day.py`**

Pure helpers, no I/O beyond filesystem enumeration and the append-only
no-fire log. Safe to import from stages / middleware / scripts.

- `classify_pre_pipeline(date_iso) → TradingDayVerdict` — weekend
  detection (Sat / Sun via `weekday() >= 5`).
- `classify_post_ingest(date_iso, ingest_total, ingest_failed) →
  TradingDayVerdict` — holiday detection from 100% ingest failure
  (no fresh OHLCV for anyone → likely a market holiday / bhavcopy
  not yet published).
- `latest_picks_file_on_or_before(target_date) → Optional[Path]` —
  walks `data/` for the newest `picks_YYYY-MM-DD.json` at or before
  target. Filesystem-only; does not read file contents.
- `load_previous_picks(target_date) → Optional[dict]` — reads that
  file and augments the `message` field with "Showing picks from
  <source_date> — <today> is a non-trading day". On-disk file is
  never modified.
- `log_no_fire(verdict, extra)` — appends one row to
  `data/traces/no_fire_days.jsonl` with `reason ∈ {weekend,
  holiday_no_data, data_missing_error}` so `weekly-learn` can tell
  intentional skips from bugs, and pick-precision stats don't count
  skipped days as misses.

**2. Wired in `backend/orchestrator.py::run_universe`**

Two guards, both leaving the trading-day happy path byte-identical:

- **Entry (weekend):** before Phase 0 regime check. If Sat / Sun →
  log `no_fire_days.jsonl` row with `reason=weekend`, return
  previous picks file unchanged (or an empty response if no prior
  file exists). No pipeline run, no `picks_<today>.json` write, no
  portfolio update, no daily-diagnostic snapshot.
- **Post-ingest (holiday):** immediately after ingest-failure counts
  are computed. If `ingest_failed == ingest_total` (100% failure) →
  log row with `reason=holiday_no_data`, return previous file
  unchanged. The pre-existing **90-99% "data misconfigured"** branch
  is untouched and still writes a diagnostic empty-picks file with
  fix instructions — that path is for env-config errors, not
  holidays, and the operator needs the diagnostic to see the fix.

**3. Wired in `middleware/picks.py`**

- `generate_picks` only calls `write_picks(today, response)` when
  `response["date"] == today`. When orchestrator returns a previous
  day's picks (weekend / holiday), we no longer overwrite today's
  filename slot with stale-date content — the archive stays honest.
- `get_or_generate_picks` short-circuits weekends without invoking
  the pipeline at all: reads the previous file directly. Avoids
  spinning up the fetch layer on Sundays.

**4. Wired in `middleware/main.py::_todays_pick_for`**

Falls through to the previous active trading day when today's picks
file doesn't exist, so the stock-detail page's "Pick Today" pill
stays consistent with what `/api/picks` served.

**5. Behavior matrix**

| Day type | picks_<today>.json | UI shows |
|---|---|---|
| Trading day + fresh data | Written | Today's picks (unchanged behavior) |
| Sat / Sun | **Not written** | Previous file + "Showing picks from <date> — <today> is a non-trading day" |
| Holiday (100% ingest fail) | **Not written** | Same as above |
| 90-99% ingest fail (misconfig) | Written (diagnostic) | Existing misconfig fix-instruction message (unchanged) |

**Not touched (out of scope, deferred)**

- Full NSE holiday calendar (parked as pillar G in `ideas.md`
  → Balanced-holding block). The "100% ingest fail = holiday"
  heuristic honestly covers the user's ask without needing a
  calendar file — the fact that bhavcopy didn't publish IS the
  holiday signal, at zero calendar-maintenance cost.
- `backend/weekly.py` (Friday close snapshot) — Fridays are
  trading days by construction; NSE-Friday holidays are rare.
  Bundled with pillar G when the calendar lands.
- Outcome scoring, sliding-window learn — run on T+90 / T+180
  lag, unaffected by the daily-run gate.

**Verified**

AST-parse on all four modified files (`trading_day.py`, `orchestrator.py`,
`picks.py`, `main.py`). Unit-level checks on the guard helpers:
weekend → `is_trading_day=False, reason=weekend`; weekday with 100%
ingest fail → `holiday_no_data`; weekday with 90% ingest fail →
`is_trading_day=True` (misconfig, not holiday). `latest_picks_file_on_or_before`
against real `data/` correctly returns the newest matching file and
`None` when nothing predates the target.

**Fix-points**

- Weekend definition: `weekday() >= 5` in
  `backend/trading_day.py::classify_pre_pipeline` (Sat=5, Sun=6).
- Holiday threshold: `ingest_failed == ingest_total` in
  `classify_post_ingest`. Deliberately distinct from the pre-existing
  90% misconfigured threshold in `orchestrator.py`.
- No-fire trace: `data/traces/no_fire_days.jsonl` (append-only JSONL).
- Guard order in `run_universe`: weekend check → Phase 0 (regime)
  → Phase 1 (ingest) → holiday check. Rest of the chain is
  unchanged.

---

## 2026-07-18 — Honesty refit: anti-whipsaw + swing-framing language

Three code fixes + a documentation refit. Motivated by the DIVISLAB.NS
day-1 flip case: pick admitted 2026-07-16, flipped to `exit_distribution`
on 2026-07-17 on a 1.19x ADV pullback and a close 1.1% below the 20d
high. That is a whipsaw, not a real distribution signal — and the whole
class of that whipsaw was possible because the exit-side thresholds were
easier to trip than the admission-side thresholds. This refit closes
that gap and renames the "3-6 month hold" language across the codebase
to match what the numbers actually describe (swing, not multi-month
position).

**1. Failed-breakout micro-stop retune** (`backend/signal_trajectory.py`)

Three thresholds tightened, together stopping the day-1 flip pattern:

- `FAILED_BR_MIN_TRADING_DAYS = 1` *(new)* — entry session (day 0) is
  now disarmed. A pick admitted today cannot flip on today's tape.
- `FAILED_BR_VOLUME_MULT = 1.5` *(was 1.0)* — admission required 1.3x
  ADV50; exit on a 1.0x pullback was easier to trip than admission,
  asymmetric in the wrong direction. 1.5x now means genuine supply, not
  average-day noise.
- `FAILED_BR_CLOSE_BUFFER = 0.99` *(new)* — close must be < resistance
  × 0.99 (a full 1% back inside the base), not any tick below. Prevents
  intrabar jitter from flipping a still-holding breakout.

Classifier + human-readable exit message both updated so the reason
string reports the new trip levels honestly.

**2. Sunday-d45 display fix** (`backend/positions_view.py`)

`time_stops.day_45/90/180` displayed dates are now rolled forward to the
next weekday when the raw calendar date lands on Sat/Sun via a new
`_roll_forward_to_weekday` helper. **Display-only** — enforcement in
`_action_for` still uses raw calendar days via `days_held`, so behavior
is identical. The Sunday-d45 case that shipped before this fix (entry
2026-07-16 → d45 shown as 2026-08-30, a Sunday) is now impossible.

NSE holiday-calendar arithmetic (idea G) is still deferred.

**3. DEMO_MODE banner on positions page** (`middleware/schemas.py`,
`middleware/main.py`, `frontend/src/types.ts`,
`frontend/src/pages/PositionsPage.tsx`)

`PositionsResponse` gains `demo_mode: bool = False`, populated from the
env in `get_positions()`. `PositionsPage` now imports and renders
`<DemoBanner />` at the top when `data?.demo_mode` is truthy —
consistent with the banner already shown on `PicksPage` and
`StockDetailPage`. Closes the gap where a synthetic-data position card
looked identical to a real one.

**4. Language refit — "3-6 month hold" → swing framing**

Nine files updated to replace "3-6 month" language with the honest
phrasing: **"Swing hold — 3 weeks to 3 months typical, up to 6 months
for runners; day-180 is the outer hard cap, not a target."**

- `README.md` — top-of-file description + honest expectation callout
- `PRINCIPLES.md` §1 holding period paragraph + §4 time-stop table row
- `ARCHITECTURE.md` — "Group A — Long-term lens" heading refined
  ("admission-evidence window, not hold duration"); price-levels comment
- `PROCESS_FLOW.md` — DAY_180 description + constants block
- `AGENT_HANDOFF.md` — Current Architecture Truth opening paragraph
- `backend/backtest.py:62` — `DEFAULT_HOLD_DAYS` comment
- `backend/stages/__init__.py` — `lt_flow` module doc line
- `frontend/src/pages/PicksPage.tsx` — subtitle
- `frontend/src/pages/BacktestPage.tsx` — two prose blocks
- `frontend/src/components/PositionCard.tsx` — `exit_final` label
  "Day-180 final exit" → "Day-180 hard cap"; d45/d90/d180 spans gain
  `title` tooltips explaining each milestone; short italic subtitle
  under the card: *"Typical swing hold: 3 weeks to 3 months. Day-180
  is the outer hard cap, not a target."*

No constants changed values. No behavior changes tied to language.
Historical outcomes labels remain valid — no schema-version bump needed.

**What is still parked** (from previous conversations): two-session flip
confirmation (idea D), latched EXIT-Confirmed state (idea E),
EOD-freeze the action (idea F), strength-% UI for state indicators,
trading-day unification of DAY_45/90/180 arithmetic (Level 2),
NSE-holiday calendar (idea G), runner-lane build (Option 2).

## 2026-07-17 (later-3) — Balanced-holding foundation: action priority + label separation

Four small changes that make the label pipeline correct + honest without
tightening any existing exit rule. Everything larger (persisted
hysteresis, latched confirmed-exits, protect-the-runner enforcement, ATR
sizing, survival model) is parked in `ideas.md` with revisit signals.

**1. URGENT — Action-priority correction** (`backend/positions_view.py`)

The old order in `_action_for` was:
```
trajectory_flip → day_180 → end_date → day_90 → close-safety →
stop → t2 → t1 → day_45 → hold
```
A stop hit on day ≥ 180 got labeled `exit_final`, poisoning every
downstream tuner label. A T2 hit on a distribution day got labeled
`exit_distribution`. Both wrong.

New order (matches the user's ladder specification exactly):
```
close-safety → stop → t2 → t1 → distribution → day_180 →
day_90 → end_date → day_45 → hold
```

Hardest reason wins. Verified with a 7-case regression test: `stop @
day 200 → exit_stop`, `t2 @ day 200 → exit_t2`, `t1 @ day 200 →
exit_t1`, `stop + distribution together → exit_stop`, and the pure
`day 200 → exit_final` path still works when no price event fires.

**2. Outcome label v2 — separate mark-to-market from realized**
(`backend/stages/outcome.py`)

`LABEL_SCHEMA_VERSION = 2`. Additive fields on every outcome row:

- `mtm_return_pct` — mark-to-market return at snapshot day. Always defined.
- `return_pct` — kept as alias to `mtm_return_pct` for v1 readers.
- `is_open` — position still open at snapshot? False iff portfolio
  row's `status ∈ _CLOSED_STATUSES` (13 exit statuses enumerated).
- `realized_return_pct` — populated only when `is_open=False`, from
  the portfolio row's authoritative `exit_price` (or snapshot close as
  fallback). Lifecycle-accurate ladder P&L is v3 territory, parked.
- `exit_reason_final` — the terminal exit reason if closed; else null.

Tuner still trains on `return_pct` (= `mtm_return_pct` under v2), so
today's `scripts/tune_weights.py` behavior is byte-identical. Once
enough `realized_return_pct` rows accumulate, the tuner can filter to
closed positions only for a cleaner (smaller-sample) training set.

**3. Split-date advisory labels** (`backend/stages/hypothesis.py`)

Every pick payload gains a `date_labels` dict:
- `next_review` — operational checkpoint (5 sessions).
- `expected_breakout_window` — setup clock (10–20 sessions).
- `hard_time_stop` — capital cap from actual fill (DAY_180).

Advisory only — the raw exit_schedule still drives enforcement. This
gives the UI honest labels for the three orthogonal clocks the user
watches, without changing runtime behavior.

**4. 9-state action ladder** (`backend/action_labels.py` — new)

New module maps raw `_action_for` outputs to a human-readable ladder:
```
MAINTAIN_HEALTHY | MAINTAIN_DRY_UP | MONITOR_EARLY_WEAKNESS
REVIEW_WEAKNESS_CONFIRMED | EXTEND_5D | TAKE_PROFIT_T1 | TAKE_PROFIT_T2
EXIT_STOP | EXIT_DISTRIBUTION | DATA_UNAVAILABLE
```
Populated on each position dict as `action_label`. The soft states
(MONITOR / REVIEW / MAINTAIN_DRY_UP) require `soft_signal_count` /
`is_dry_up` context that isn't persisted yet — today they map to
`MAINTAIN_HEALTHY` unless the caller explicitly provides context.
Persistence layer (idea D in ideas.md) is the next natural step.

**Anti-over-tightening properties:**

- Priority reorder can only re-classify events that WERE firing — no
  ticker is newly exited because of this change.
- Label v2 fields are all optional-typed / tolerant-read; every v1 reader
  continues to work.
- Split-date labels are advisory metadata, not enforcement.
- 9-state ladder is advisory metadata, not enforcement.
- Config unchanged. Weights unchanged. `distribution_veto_mode: "shadow"`
  unchanged. `MIN_OUTCOMES_TO_TUNE = 20` unchanged.

**Verified invariants (isolated tests, no live state touched):**

Priority regression (7 cases):
```
stop-hit @ day 200:  exit_stop         (was exit_final)   PASS
t2-hit  @ day 200:  exit_t2           (was exit_final)   PASS
t1-hit  @ day 200:  exit_t1           (was exit_final)   PASS
dist-flip @ day 50: exit_distribution (unchanged)        PASS
stop+dist @ day 50: exit_stop         (stop wins)        PASS
day 200 no events:  exit_final        (hard cap)         PASS
close=None:         hold              (data safety)      PASS
```

Action label mapping (11 cases) — all PASS.

**Parked in `ideas.md` under "Balanced-holding + honest-labels — deferred
pillars":**

D–P — persisted warning count, latched EXIT-Confirmed, unified data
source, NSE calendar, contextual extension, 270-day bucket + protect-
the-runner enforcement, trailing-stop at T2, continuous hit-detection,
multi-horizon snapshots, lifecycle-accurate realized P&L, frontend enum
sync, ATR-adaptive sizing, survival model.

---

## 2026-07-17 (later-2) — Sliding-window ⇒ champion-challenger auto-invocation

Wired the sliding-window trigger to the existing champion-challenger tuner.
Every fire (every 5 newly-matured T+90 outcomes) now:

  1. Computes the per-stage IC diagnostic (as before).
  2. **Invokes `scripts.tune_weights.run_programmatic(apply=True)`.**
  3. Writes the tuner's full decision block into the same event file.

The user's ethos: "learn from every closed pick, don't wait for a monthly
retune." This closes the loop end-to-end while keeping the two safety
floors the tuner already has:

  a. `MIN_OUTCOMES_TO_TUNE = 20` — below this the tuner refuses to fit.
     No matter how many events fire, weights stay untouched until enough
     labels accumulate. Verified: at n=5, `config/stage_weights.json`
     is byte-identical before and after the fire.
  b. **Strict-beat ratchet** with `EPSILON = 0.001` — even above the floor,
     the tuner overwrites weights ONLY if a fresh fit's mean-of-top-3
     replay metric exceeds the incumbent by EPSILON. No beat, no write.
     Verified: at n=25 with random outcomes, the ridge candidate beat the
     bootstrap champion by +0.0248 and the ratchet accepted; had it not
     beaten, `config_written` would be False.

**New in `scripts/tune_weights.py`**

- `run_programmatic(apply=True, updated_by_tag="tune_weights.py")` — pure
  function that returns a decision dict, no stdout side-effects. Callers
  can log the outcome to their own audit trail without needing to parse
  text. The existing `run()`, `main()`, and `python -m scripts.tune_weights
  --apply` CLI behavior are unchanged.
- Decision values: `refused_min_outcomes | reject_ratchet | bootstrap |
  accept | would_accept_dry_run | error`.
- Returns: `{invoked_at, n_outcomes, decision, reason,
  champion_metric_recomputed, best_candidate, best_metric,
  config_written, ...}`.

**New in `backend/sliding_window_learn.py`**

- `CHAMPION_CHALLENGER_MODE` top-of-file constant. Values:
    - `"apply"` (default) — tuner called with `apply=True`; ratchet writes on
      strict beat.
    - `"dry_run"` — tuner called with `apply=False`; decision logged but
      config untouched even on beat. Useful for A/B observing what the
      ratchet would have done.
    - `"disabled"` — CC step skipped entirely; back to diagnostic-only events.
- `_invoke_champion_challenger()` — defensive wrapper. Any tuner import
  failure or crash returns an error-shaped dict; the event file is always
  written even if the CC step fails.
- Event schema bumped to `schema_version: 2` — adds
  `champion_challenger: {invoked, mode, decision, reason,
  champion_metric_recomputed, best_candidate, best_metric,
  config_written, ...}` and sets `action_taken` to
  `champion_challenger_applied` or `champion_challenger_no_op`.

**Ratchet's `updated_by` tag** — when the CC accepts via the sliding-window
path, the config's `updated_by` field becomes
`tune_weights.py:sliding_window:<ridge|mean-return>` so weight changes
driven by this trigger are distinguishable from a manual `python -m
scripts.tune_weights --apply`. Same signal in `history[].updated_by` for
each ratchet event.

**What does NOT change:**

- Tuner's math (`fit_ridge`, `fit_mean_return_weighted`, `replay_metric`,
  `normalize`) — untouched.
- `RIDGE_LAMBDA = 0.1`, `EPSILON = 0.001`, `TOP_N_FOR_METRIC = 3`,
  `MIN_OUTCOMES_TO_TUNE = 20`, `EVAL_HORIZON_DAYS = 90` — untouched.
- `SCORED_STAGE_IDS` — untouched. Weights sum to 1.0 preserved.
- `distribution_veto_mode` — untouched (still `"shadow"`).
- CLI behavior — `python -m scripts.tune_weights [--apply | --force-apply]`
  behaves identically.

**Verification (isolated in-repo tests, real config restored after):**

At **n=5** (below floor):
```
cc.invoked            : True
cc.mode               : apply
cc.decision           : refused_min_outcomes
cc.config_written     : False
config_before == config_after : PASS  (byte-identical)
```

At **n=25** (above floor) with seeded fake trace files:
```
cc.invoked            : True
cc.decision           : accept
cc.reason             : beats champion by +0.0248 (>= EPSILON=0.001)
cc.best_candidate     : ridge
cc.best_metric        : 0.051333
cc.champion_metric_recomputed : 0.026567
cc.config_written     : True
updated_by            : tune_weights.py:sliding_window:ridge
```

**Operator's runbook (updated):**

1. Nothing to do daily — the trigger fires automatically every 5 T+90
   outcomes.
2. Weekly (see WEEKLY_TRACKING.md row 8): inspect
   `data/learning_events/sliding_*.json`. Each file contains both the IC
   block and the champion_challenger block — the audit trail is complete.
3. If `champion_challenger.config_written: true` appears, a weight change
   has landed. Cross-check `config/stage_weights.json:updated_by` and
   `history[].chosen_fit` to see which fitter won and why.
4. To pause auto-CC (e.g. during a research sprint), set
   `CHAMPION_CHALLENGER_MODE = "dry_run"` or `"disabled"` in
   `backend/sliding_window_learn.py`. Reversible in one edit.

---

## 2026-07-17 (later) — Sliding-window learning trigger (diagnostic-only)

Event-driven per-stage IC (information coefficient) diagnostic that fires
every 5 newly-matured T+90 outcomes. Purpose: give visibility into
whether each stage's score is actually predicting T+90 return, **without
touching live weights** until the cumulative matured count clears the
existing `MIN_OUTCOMES_TO_TUNE = 20` ratchet floor.

Motivation: the user's ethos is "learn from every closed pick, don't wait
for a monthly retune." The honest constraint is that logistic-fit weights
at n=5 thrash on noise — one lucky-winner window would push AC up 20 %,
the next unlucky window would reverse it. Solution: separate *seeing*
the signal (cheap, safe at n=5) from *acting* on it (still requires the
20-outcome ratchet floor).

**New module** — `backend/sliding_window_learn.py`

- `maybe_fire_event(new_row)` — called from `stages/outcome.py` after
  every outcome append. Guarded caller-side so a bug here can never break
  outcome logging.
- Trigger: counts total T+90 outcomes; fires when count advances past
  `last_processed_count + TRIGGER_EVERY_N` (default 5). Idempotent —
  re-invoking at the same count does not re-fire.
- Filters to `horizon_days == 90` outcomes. T+180 appends never trigger
  a diagnostic event (would double the event rate).
- Reads the last `WINDOW_SIZE = 5` T+90 rows + their per-stage margins
  from `data/traces/run_*.jsonl` (same loader pattern as
  `scripts/tune_weights.py`, so an IC promoted here lines up 1:1 with
  the tuner's feature vector).
- Computes Pearson r per stage (stdlib math, no numpy dependency; matches
  the tuner's zero-deps posture). Zero-variance series and all-zero
  margins return `None` — no fake-positive ICs.
- Emits `learning_hints` when `|IC| ≥ IC_STRONG_THRESHOLD = 0.5`. Positive
  IC → "candidate to weight up"; strongly negative → "investigate;
  possible over-fit or reversed convention". **Never** writes to
  `config/stage_weights.json` — hints are text guidance for the human
  operator running the manual tuner.

**Event file schema** (`data/learning_events/sliding_<date>_n<count>.json`)

Atomic write via `.tmp` rename. Append-only over time; each event is one
file, never rewritten. Contents: `{ts, schema_version:1, trigger_every_n,
window_size, matured_count_total, matured_count_since_last_event,
samples[], mean_return_pct, ic_by_stage{}, learning_hints[],
action_taken:"diagnose_only", recommendation}`.

Plus a state file `data/learning_events/state.json` tracking
`last_processed_count` and `events_written` for idempotency.

**Wiring in `backend/stages/outcome.py`**

Single addition after `_append_outcome(row)` writes the row: import the
trigger and call it inside a broad try/except. The outcome-logging path
must remain reliable regardless of any bug in the diagnostic layer.

**Verification (deterministic tests, no live data):**

Ran an in-repo smoke test with 5 seeded T+90 rows + 5 more, isolating
`outcomes.jsonl` and `data/learning_events/`:

- First fire at n=5 → one event file written. ✓
- Second call at n=5 (idempotent) → NO re-fire. ✓
- T+180 row appended → NO fire (only T+90 counts). ✓
- 5 more T+90 rows appended → second event at n=10 with
  `matured_count_since_last_event = 5`. ✓
- `state.json` shows `events_written = 2`, `last_processed_count = 10`. ✓
- Pearson math correct on perfect ±1, undefined on zero variance and
  n < 3. ✓

**Promotion pathway (unchanged):**

1. Sliding-window emits an event every 5 closed picks.
2. Operator reads `data/learning_events/sliding_*.json` weekly (see
   WEEKLY_TRACKING.md row 8).
3. When a stage shows consistent IC sign across ≥ 3 consecutive windows
   AND cumulative matured count ≥ `MIN_OUTCOMES_TO_TUNE = 20`, run
   `python -m scripts.tune_weights --apply` manually. The
   champion-challenger ratchet decides whether the fresh outcomes have
   enough signal to actually beat the current weights.

**What did NOT change:**

- `scripts/tune_weights.py` unchanged. Its `MIN_OUTCOMES_TO_TUNE = 20`
  floor, ridge regression, mean-return-weighted candidate, and champion-
  challenger ratchet all intact. Auto-invocation from the sliding-window
  trigger was **deliberately not added** — the operator is the ratchet's
  final gate.
- `config/stage_weights.json` weights + `distribution_veto_mode`
  unchanged. No code path in this commit mutates them.

**Fix points:**

- `backend/sliding_window_learn.py` top-of-file constants:
  `TRIGGER_EVERY_N`, `WINDOW_SIZE`, `IC_STRONG_THRESHOLD`,
  `MIN_SAMPLES_FOR_IC`, `EVAL_HORIZON_DAYS`, `SCORED_STAGE_IDS`.
- Event log location: `data/learning_events/sliding_*.json` (git-ignored
  under `data/*`).

---

## 2026-07-17 — Precision-first refit (pillars 1–5, dark-launch)

Extends the spine with **five additive changes** aimed at pre-breakout
precision without disturbing the live picks logic. Everything ships at
weight 0 or in shadow mode: a fresh `stage_weights.json` clone against
this commit produces byte-identical picks to yesterday. Config toggles
promote each piece independently once shadow traces prove it.

Motivation: the audit (see ideas.md → *Precision-first refit — deferred
pillars*) called out three risks the current spine could not answer
cleanly — engineered volume spikes, gap-up bull traps, and repeated
stealth-distribution days. All three are anti-institution-trick patterns
that unsigned volume metrics (OBV/ADV/CMF cumulatives) cannot
disambiguate. The refit ships the primitives + a shadow-mode veto layer
that *can* — without moving any existing weight or threshold.

**1. Signed-pressure primitives** (`backend/indicators.py`)

Three pure functions, no callers yet, weight 0 in composite:

- `close_location_value(o, h, l, c)` — CLV = `(2C − H − L) / (H − L)`
  clamped to [-1, +1]. Zero-range bars → None.
- `signed_volume_pressure(df, adv_window=60, rv_clip=3.0)` — per-bar
  series of `CLV_t × clip(V_t / median(V, N), 0, rv_clip)`. Uses the
  trailing median (fat-tail reason as `volume_robust_zscore`); RV is
  clipped at 3.0 so a single earnings-day print cannot dominate a 20-bar
  EWM aggregate — this is the anti-"engineered spike" property, not a
  heuristic filter.
- `ewm_signed_pressure(series, halflife)` — latest EWM value. Halflife
  choices map to horizons the plan calls out: 3 → ~5-bar tape, 10 →
  ~20-bar mid-swing flow, 30 → ~60-bar base-period flow.

**2. Finalized-bar hygiene** (`backend/stages/ingest.py`)

`[I]` now runs two cleanups **before** the `MIN_BARS` check:

- `_clean_malformed_rows` drops rows with NaN in any OHLC column or
  non-positive Volume. Suspended-day / holiday-phantom bars used to leak
  through the data-source layer; every downstream indicator assumed
  real numbers.
- `_drop_partial_session_bar` is IST-aware. If the last bar's date equals
  today (IST) and IST time is before 15:35, the bar is dropped as a
  partial-session read. Backtests skip this check because they always
  use finalized as-of slices.
- `FULL_LOOKBACK_BARS = 260` (advisory) — trace records
  `has_full_lookback` so downstream calibration knows when a sample is
  truncated. `MIN_BARS = 200` unchanged; **no ticker is newly rejected**
  compared to yesterday.

**3. Distribution veto stage `[DV]`** (`backend/stages/distribution_veto.py` — new)

Appended last in `PER_TICKER_CHAIN` so it sees the full tape after `[BR]`.
Three deterministic checks:

- `weak_close_spike`: today volume-z ≥ 2.0 AND close ≤ bottom third of
  the day's range — "big volume, sellers won".
- `gap_up_weak_close`: today.Open ≥ 2% above yesterday.Close AND close
  in bottom half of range — classic bull-trap gap-up.
- `dist_day_cluster`: ≥ 3 sessions in the last 15 with down-close AND
  volume > ADV20. ADV20 is computed on the prefix *before* the lookback
  window so a distribution day doesn't reduce its own baseline.

Two modes controlled by `config/stage_weights.json →
distribution_veto_mode`:

| Mode | Effect on picks | Trace records |
|---|---|---|
| `"shadow"` **(default)** | always `passed=True` — zero impact | `would_veto`, `veto_reasons`, `dist_day_count_15` |
| `"block"` | veto → `passed=False` → ticker dropped | same |

The config loader auto-promotes `"DV"` into `HARD_GATE_IDS` in `block`
mode (`backend/pipeline.py:_load_weight_config`), so one JSON toggle
controls both the stage's own pass/fail decision and its selection
impact.

**4. Client classifier + augmented `DealAggregate`** (`backend/block_deals.py`)

- `classify_client(name) -> ClientClass` — case-insensitive regex over a
  16-pattern table. Buckets: `custodian | fii | dii | prop | individual
  | unknown`. Deliberately conservative: HUF / PVT LTD / numbered
  accounts return `unknown`, never `institutional`. False-institutional
  labels would poison the downstream envelope claim.
- `DealAggregate` gains `institutional_buy_qty`, `institutional_sell_qty`,
  `institutional_net_qty`, `institutional_client_count`,
  `has_disclosed_large_client`, `client_class_counts`. Additive — every
  existing reader of `net_qty_ratio` etc. is untouched.

**5. Accumulation-assessment envelope** (`backend/stages/render.py` +
`backend/stages/hypothesis.py`)

Every pick payload now carries an advisory `accumulation_assessment`
dict. Separates three claims the plan said must never be conflated:

| Claim | Field |
|---|---|
| Accumulation pressure inferred from price+volume | `level` ∈ `emerging \| building \| strong \| ready \| distribution` |
| Participant evidence supporting that inference | `participant_evidence` ∈ `inferred \| disclosed_large_client` |
| Probability the setup produces a successful breakout | `score_0_100` (unchanged — the composite still owns picking) |

Level thresholds anchor on the current `COMPOSITE_TAU = 0.28`:
`ready ≥ 0.55` (requires BR trigger too, else demoted to `strong`),
`strong ≥ 0.45`, `building ≥ 0.35`, else `emerging`. **Distribution
overrides any bullish level** — if `would_veto` fires in shadow mode,
`level = distribution` even when the composite says otherwise.

The envelope is **never used to gate selection**. It labels what the
composite already decided.

**Schema bumps + tolerance:**

- `PICKS_SCHEMA_VERSION` 6 → 7 (per-pick `accumulation_assessment`).
- `middleware/schemas.py:Pick` gains `accumulation_assessment:
  Optional[dict]` so Pydantic doesn't silently drop it.
- `DealAggregate` extended fields all default to zero / False; old
  callers unchanged.

**What did NOT change (invariants verified via smoke test):**

- `HARD_GATE_IDS = {U, I, HR}` in shadow mode (unchanged).
- `COMPOSITE_TAU = 0.28` (unchanged).
- All existing `scored_stage_weights` (unchanged).
- `TRIGGER_AC_MIN_SCORE = 0.6` Bajaj-Auto safety floor (unchanged).
- `compute_composite`, `_reweight_for_trigger`, `classify_trigger`
  bodies (unchanged).
- Every existing stage (`universe`, `hard_rejects`, `accum_screen`,
  `accumulation`, `lt_flow`, `consolidation`, `volume`, `breakout`,
  `rank`, `hypothesis`, `render`, `outcome`) — byte-identical logic.

**Anti-over-tightening guardrails:**

- `distribution_veto_mode` defaults to `"shadow"` — no ticker is newly
  rejected until you flip the config.
- New signed-pressure primitives have no consumers; adding them to the
  composite requires (a) editing `_DEFAULT_COMPOSITE_WEIGHTS` **and**
  (b) surviving the champion-challenger ratchet in `tune_weights.py`.
- `[I]` hygiene drops only truly malformed rows; the `MIN_BARS` floor
  did not move.

**Fix points for anyone wanting to promote or tune:**

- `config/stage_weights.json → distribution_veto_mode` — flip
  `"shadow"` → `"block"` after ≥ 4 weeks of shadow traces confirm veto
  precision.
- `backend/stages/distribution_veto.py` top-of-file constants —
  `Z_SPIKE_THRESHOLD`, `BOTTOM_THIRD_MAX_CLV`, `GAP_UP_MIN_PCT`,
  `DIST_CLUSTER_MIN_DAYS`, `DIST_CLUSTER_LOOKBACK`.
- `backend/stages/render.py → _LEVEL_BANDS` — level thresholds; will be
  re-anchored to empirical out-of-sample bands once ≥ 200 matured
  setups exist (see ideas.md).
- `backend/block_deals.py → _CLIENT_PATTERNS` — regex table for
  participant classification.

**Deferred (see ideas.md):**

- Delivery-percent loader from NSE `sec_bhavdata_full_*.csv`.
- Excess-move signed pressure (needs sector-index fetch).
- Full logistic β re-fit + Theil–Sen runway (needs ≥ 200 `[HR]`-passer
  labels + `[EX]` live + 60-session block-mode veto history).
- Prereq for the above: widening `stages/outcome.py` to label every
  `[HR]`-passer, not just picks.

---

## 2026-07-15 — Picks-vs-portfolio reconciliation + volume-based dynamic horizon

Fixed a trust-breaking bug: the picks pipeline and `positions_view` were
two independent code paths with no cross-reference, so the same symbol
could appear in today's buy list AND today's exit list on the same day.
Root cause: `record_picks` deduped only on `(symbol, entry_date)` and no
downstream filter compared today's picks against currently-held positions.

Four coordinated changes, all additive to the CSV/JSON schemas (tolerant
readers preserved):

**1. Picks reconciliation** (`backend/picks_reconcile.py` — new)

Ownership-aware annotation of today's picks:

| Existing row | Existing action | New pick behaviour |
|---|---|---|
| suggested (never taken) | any | pass through (record_picks supersedes old) |
| paper / live | `exit_*` | `suppressed_from_ui` flag; hidden from render, still recorded |
| paper / live | hold / tighten / extend_horizon | `already_held` annotation, kept visible |

`split_visible_from_suppressed` separates the reconciled list. Only visible
picks go into `picks_<date>.json`; `record_picks` gets the full list so
the fresh signal on a taken-position exit day still lands as a new
`suggested` row alongside the taken one (duplicate rows with different
entry_dates are legitimate — one is the user's real capital, the other
is the fresh signal).

**2. Portfolio replace/duplicate/supersede** (`backend/portfolio.py`)

`record_picks` rewritten with three rules:
- Open **suggested** row for same symbol → `status="superseded"`,
  `superseded_by=<new_pick_id>`. Add new row.
- Open **taken** row for same symbol → survives untouched. Add new
  `suggested` row alongside.
- No open row → add new row.

New status value: `superseded`. New CSV columns: `end_date`, `horizon_days`,
`horizon_basis`, `horizon_source`, `superseded_by`.

**3. Volume-based dynamic horizon** (`backend/horizon.py` — new)

The fixed 6-month `target_date` is replaced with a bucketed end_date
derived from confirmation strength + Weinstein stage + entry timing.
Buckets: `(30, 60, 90, 120, 180)` days. Deterministic; no live data.

At `end_date`, `positions_view` calls `revalidated_horizon_days`:
- Trajectory healthy + not at max bucket → recommend `extend_horizon`
- Trajectory flipped or at max bucket → recommend `exit_end_date`

`DAY_180` remains an unconditional hard cap; `_action_for` was reordered
so the 180-day final exit precedes any horizon-extension logic.

**4. Consecutive-pick diff** (`backend/picks_diff.py` — new)

Every pick that re-fires within a 30-day lookback carries a
`change_since_prev_pick` block: confirmation score delta, bonuses
added/removed, entry_timing / weinstein_stage changes, price_plan
deltas, rank movement. Empty if the pick is new to the window.

**Continuous monitoring on user fill** — `positions_view` now recomputes
the effective `end_date` as `entry_d + horizon_days` where `entry_d`
respects `user_entry_date` when set. Taken positions' horizon clocks
start from the user's fill, not the scanner's original scoring day.
Stored end_date is preserved on the row for audit (`stored_end_date`
in the API response).

**Schema bumps:**
- `PICKS_SCHEMA_VERSION` 5 → 6 (adds per-pick `holding_horizon`,
  `already_held`, `suppressed_from_ui`, `change_since_prev_pick`).
- `portfolio.csv` gains 5 columns; old rows load fine (all optional).

**Wiring in `backend/orchestrator.py`:** after `pick_payloads` are built,
the pipeline attaches horizon → reconciles vs. portfolio → attaches diffs
→ splits visible from suppressed → renders visible only → records all.

Fix points:
- `HORIZON_BUCKETS` — allowed horizon bucket set (`backend/horizon.py`).
- `RECONCILE_HARD_FILTER_ACTION_PREFIXES` — which portfolio actions trigger
  UI suppression (`backend/picks_reconcile.py`).
- `PICK_DIFF_LOOKBACK_DAYS` — how far back to search for the previous pick
  (`backend/picks_diff.py`).

### 2026-07-15 (follow-up) — Trust-safety filter + frontend rendering

Two problems surfaced after the initial ship: (1) the contradiction still
appeared on-screen in the transient window BEFORE the daily pipeline had
re-run to supersede the stale suggested row, and (2) the backend was
emitting `change_since_prev_pick` / `already_held` / `holding_horizon`
but the frontend had zero rendering code for them.

**Backend — defensive filter in `positions_view.list_active_positions`**

New helper `_symbols_in_todays_picks(today_iso)` reads
`data/picks_<today>.json`. `list_active_positions` now skips any open
row whose ownership is `suggested` AND whose symbol appears in today's
picks AND whose entry_date is not today. This closes the mid-day window
between pipeline runs where a stale suggested row would still surface
its exit signal even though a fresh pick was already in the buy list.

Taken (paper/live) rows are never hidden by this filter — the user's
real capital always shows, and `picks_reconcile` handles the
contradiction on the picks side via `suppressed_from_ui`.

**Frontend — pick-card rendering for the new schema-v6 fields**

- `frontend/src/types.ts`: added `HoldingHorizon`, `AlreadyHeld`,
  `ChangeSincePrevPick`, `PickDelta<T>`, `BonusDiff`, `RankChange`, and
  four new optional fields on `Pick`.
- `frontend/src/components/PickCard.tsx`: three new blocks —
  amber "Already held" banner (ownership + entry date + days held +
  P&L + current portfolio action), sky-blue "Since last pick" diff
  panel (score delta with color, bonuses added/lost, timing/stage
  changes, rank climb/drop), and a "Horizon Nd" pill badge.

Pure additions; no changes to existing render paths. `tsc --noEmit`
clean on `tsconfig.app.json`.

### 2026-07-15 (follow-up 2) — Middleware schema pass-through, multi-day trail, daily diagnostic

Three tightly-related additions surfaced from a debugging session on the
running app:

**1. Middleware Pydantic schema was stripping schema-v6 fields.**

Symptom: picks_<date>.json on disk had `holding_horizon` /
`change_since_prev_pick` populated, but the browser saw none of them —
so the "Since last pick" panel never appeared even for symbols that had
been picked days in a row. Root cause: `middleware/schemas.py:Pick` had
no field declarations for the schema-v6 additions, so Pydantic
silently dropped them during API serialization.

Fix: five new optional fields on the `Pick` DTO, kept as
`Optional[dict]` / `Optional[list]` rather than strict nested models so
the API remains tolerant of backend sub-field additions:

- `holding_horizon`, `already_held`, `change_since_prev_pick`,
  `suppressed_from_ui`, `pick_history`.

**2. Multi-day `pick_history` trail on every pick.**

`change_since_prev_pick` only shows the delta vs the single most-recent
prior appearance. For a symbol picked N days in a row, that's not
enough — the user wants the full trajectory. New backend function
`compute_pick_history` (`backend/picks_diff.py`) walks
`data/picks_<date>.json` files backwards over
`PICK_HISTORY_LOOKBACK_DAYS` (default 30) and returns up to
`PICK_HISTORY_MAX_ENTRIES` (default 7) prior appearances, newest first.

Each entry carries a `direction` tag comparing its score to the OLDER
entry immediately below it:

| direction | Meaning |
|---|---|
| `positive` | this day's score was higher than the day before |
| `negative` | lower |
| `neutral` | flat |
| `first_appearance` | oldest entry in the trail (nothing to compare) |

Wired into `orchestrator.py` alongside `attach_change_diffs`.

Frontend renders a compact monospace table with color-coded rows
(emerald / rose / slate) and glyphs (▲ ▼ · ◇). Legend inline.

**3. `data/daily_diagnostic.md` — one file, everything.**

New module `backend/daily_diagnostic.py` writes a self-contained
markdown snapshot at the end of every pipeline run (Phase 6 in
orchestrator, after `record_picks`). Overwrites in place. Uploading
this single file gives a diagnostician:

- Environment (Python, git HEAD, executable path)
- Code fingerprints (loaded module paths, `PORTFOLIO_FIELDS` contents,
  `PICKS_SCHEMA_VERSION` in the running process)
- Pipeline run summary (universe, survivors, visible / suppressed
  counts, regime status)
- Reconcile events (from trace JSONLs)
- Portfolio state (by-status breakdown, open positions table,
  duplicate-symbol detection)
- Picks JSON per-pick summary (which schema-v6 fields are present)
- Errors captured during the run

Fail-open — a diagnostic write failure never breaks the pipeline.

Fix points:
- `PICK_HISTORY_LOOKBACK_DAYS`, `PICK_HISTORY_MAX_ENTRIES`
  (`backend/picks_diff.py`)
- `DIAGNOSTIC_PATH` (`backend/daily_diagnostic.py`) — change if you
  want to keep history rather than overwrite.

### 2026-07-15 (follow-up 3) — Trajectory metric-mirror flip thresholds

Symptom: BAJAJ-AUTO trajectory oscillated between `flipped` and
`stable` on alternate days for a stable position — visibly wrong.

Root cause: `signal_trajectory._classify_positive` and
`_classify_ratio` had a hair-trigger flip condition (`current <= 0`
for positive metrics, `current < 1.0` for ratio metrics). For a
setup admitted just above the LT admission floor (e.g. OBV-90d at
+6%), day-to-day OBV noise around zero would trigger "flipped" one
day and un-flip the next. The exit logic was **asymmetric** with
respect to admission: pick logic required meaningfully positive
signals to admit, but exit logic fired on merely non-positive
signals.

Fix: metric-specific mirror. Each classifier now takes a
`flip_threshold` keyword; each call site in `_build_report` passes
a metric-specific constant that mirrors the corresponding LT
admission floor from `backend/stages/lt_flow.py`:

```
Metric              Admission floor    Flip threshold    Constant
─────────────────   ───────────────    ──────────────    ────────────
OBV-90d slope       >= +3.0%           <= -3.0%          FLIP_THRESHOLD_OBV_90D_PCT
Up/down vol ratio   >= 1.1             <= 0.9            FLIP_THRESHOLD_UP_DOWN_RATIO
150d MA slope       >= 0.0%            <= -0.5%          FLIP_THRESHOLD_MA150_PCT
                                       (0.0 + buffer)
```

Backward-compat: default `flip_threshold=0.0` (positive) /
`flip_threshold=1.0` (ratio) reproduce the original behaviour, so
any other caller of the classifiers is unaffected.

Verified with a 7-day BAJAJ-AUTO-shaped simulation: entry OBV +6%,
OBV oscillating between -1.5% and +3.1% never fires "flipped" now;
only a genuine drop below -3.0% (the mirror threshold) triggers the
exit signal.

Entry-value provenance (already correct, called out for clarity):
`_load_stage_features(symbol, entry_date_iso, "LT")` reads
`data/traces/run_<entry_date>_<symbol>.jsonl` for the pick's
specific entry date. `positions_view` passes each row's own
`r["entry_date"]`, so every row's trajectory is anchored to its
own scoring day's OBV / MA / ratio values.

Fix points:
- `FLIP_THRESHOLD_OBV_90D_PCT` — mirror of `LT.OBV_90D_SLOPE_MIN`
- `FLIP_THRESHOLD_UP_DOWN_RATIO` — mirror of `LT.UPDOWN_90D_MIN`
- `FLIP_THRESHOLD_MA150_PCT` — mirror of `LT.MA150_SLOPE_MIN` with
  a small negative buffer (0.5 pp) so a barely-flat MA doesn't trip
  a flip.

## 2026-07-14 — Fragile pre-breakout admission fix (Bajaj-Auto incident)

Bajaj-Auto was recommended on 2026-07-13 as a Pocket-Pivot pre-breakout,
then flagged for exit on 2026-07-14 after a routine −2.1% day flipped the
10d/30d OBV inflection from `healing` to `hemorrhaging`. Diagnosis: the
exit rule was not too aggressive — the entry was too lenient. A pick admitted
on a barely-positive 10d slope has no safety margin against normal ATR
noise, and any exit rule that respects the healing thesis will fire on that
same noise. Fix belongs at entry.

Two minimal edits, no new thresholds added, practical yield preserved.

**1. Weight relief gated on AC strength** (`backend/pipeline.py`)

`classify_trigger` previously returned `pre_breakout` on any `AC.passed`.
A marginal AC scorer (e.g. score 0.30) earned the same VD weight cut as a
strong-base coil (e.g. score 0.80). Now the classifier requires
`AC.score >= TRIGGER_AC_MIN_SCORE` (default 0.6):

```
Before                                           After
──────────────────────────────────────────       ────────────────────────────────────────────
pre_breakout = AC.passed AND BR fail             pre_breakout = AC.score ≥ 0.6 AND BR fail

any AC-passer earns VD weight relief             only strong coils earn VD weight relief
→ fragile picks admitted                         → marginal coils fall back to fixed weights
```

The AC score already captures range tightness, volume dryness, and rising
ADI slope — i.e. accumulated volume across the base. Anchoring the weight
relief on it means the relief is earned by long-window evidence, not by a
short-window inflection flag.

**2. Healing margin bump reduced from 0.10 to 0.05** (`backend/stages/volume.py`)

The `obv_flow_inflection` ±margin tilt in `[VD]` was decision-sized (±10%
of the [0,1] margin range). On a single-bar-sensitive slope, that was
enough to push marginal picks over the composite threshold. Reduced to
advisory-sized (±5%) — enough to tiebreak between strong candidates, too
small to admit a marginal one. The feature is still surfaced in traces for
auditability.

**Practical-yield sanity**: neither edit adds a new hurdle. Edit 1 restricts
a *relaxation*; edit 2 shrinks a *bonus*. Picks that were passing on strong
LT + strong AC keep passing; the ones losing admission are exactly the
fragile-coil cases we want to filter.

**What Bajaj-Auto looks like under the new rules**: if yesterday's AC score
was ≥ 0.6, the pick is still recommended, but with a smaller short-window
tailwind — today's −2.1% doesn't sit near the flip boundary. If AC was
< 0.6, the pick isn't recommended in the first place. Either path is more
coherent than the shipped 07-13 behaviour.

**Tests** — 4 new cases in `scripts/test_pre_breakout_accuracy.py` (31
total, all pass):

```
AC.score = 0.7 + BR fail        →  pre_breakout      (weight relief granted)
AC.score = 0.4 + BR fail        →  neutral           (relief withheld)
AC.score = 0.6 (threshold)      →  pre_breakout      (inclusive boundary)
Composite: marginal-AC pick     →  adjusted == fixed (no relief)
VELOCITY_MARGIN_BONUS <= 0.05                        (regression guard)
```

**Explicitly not changed** (asked at diagnosis time, rejected as
non-root-cause):

- B1' exit rule kept as-is. With fewer fragile entries admitted, it fires
  less often on noise; the frame's twitchiness was a symptom, not the
  disease.
- No shielded-grace exit variant. Would mask the entry problem.
- No stacked tightening (magnitude AND persistence AND corroboration on
  the 10d slope). Would cross the practical-yield line for near-zero
  benefit on top of edit 1.

## 2026-07-13 — Exit-rule accuracy: healing-velocity override (B1') + failed-breakout micro-stop (B1.5)

Two additive exit rules that close accuracy gaps opened by the earlier
pre-breakout entry work — no changes to entry gates, no changes to the
composite scorer.

**1. Healing-velocity override for divergent entries** (`backend/signal_trajectory.py`)

The standard B1 exit rule ("OBV rolls over → exit") is a category error
for picks entered with `obv_flow_inflection == "healing"`: their long-window
OBV was already negative when we bought — that's what defined the setup.
Adopting B1 literally would mark them for exit on day 1. New classifier
`_classify_healing_flip(entry_inflection, current_inflection, days)`:

```
entry            current            days                    state
─────────────    ─────────────      ──────────────────      ─────────────
healing          hemorrhaging       any within grace        flipped (exit)
healing          healing            within grace            strong  (hold)
healing          neutral            within grace            stable  (hold)
healing          healing            grace expired           stable
healing          any non-healing    grace expired           weakening
any other        —                  —                       unknown (no override)
```

`HEALING_GRACE_TRADING_DAYS` defaults to 10 sessions. After the grace
expires we fall back to the standard 90d indicators — the divergent-entry
benefit-of-the-doubt is time-bounded.

**2. Failed-breakout micro-stop (B1.5)** (`backend/signal_trajectory.py`)

New rule for SOS-breakout picks: within the first
`FAILED_BR_WINDOW_TRADING_DAYS` (default 5) sessions, if `close < 20d high`
(the entry-day resistance level captured in the BR stage's features) AND
`today's volume >= FAILED_BR_VOLUME_MULT × ADV50` (default 1.0×), exit at
next open. A breakout that closes back below its own resistance on heavy
volume is institutional distribution — the -8% B2 stop gives back too much.

Both rules integrate into the existing `compute_trajectory(...)` pipeline
as new `IndicatorDelta` entries, so any `flipped` state surfaces through
the same `exit_recommendation` bit that already drives
`positions_view._action_for(..., trajectory_flip=True)`. No new plumbing.

**Wiring** (`backend/positions_view.py`)

`compute_trajectory` now accepts `trading_days_since_entry`, computed from
the scanner entry date via the existing `_trading_days_between` helper.
Both windowed rules receive that value on every daily positions refresh.

**Payload changes** (`backend/stages/hypothesis.py`)

`distribution_flip_note` is now trigger-aware — divergent entries get the
healing-velocity wording, standard entries get the OBV-90d wording.
SOS-breakout picks additionally get an `exit_schedule.day_5_failed_breakout`
milestone with the exact resistance level and volume threshold.

**Tests** — 15 new cases in `scripts/test_pre_breakout_accuracy.py` (27
total, all pass). All in-memory synthetic fixtures — no network calls
(corporate firewall blocks live fetches per project constraints):

```
healing->hemorrhaging inside grace   -> flipped
healing->healing inside grace         -> strong
healing->neutral inside grace         -> stable
grace expired + healing intact        -> stable
grace expired + neutral               -> weakening
non-divergent entry                   -> unknown (no override)
close < resistance + heavy vol in 5d  -> flipped (B1.5)
close > resistance                    -> stable
close < resistance + light vol        -> stable (no B1.5)
outside 5d window                     -> unknown (defer to B2)
non-BR pick (no resistance)           -> unknown
full trajectory: divergent + hemorrhaging -> exit
full trajectory: divergent + healing       -> hold
full trajectory: failed breakout day-3     -> exit
full trajectory: failed conditions day-8   -> no B1.5 fire
```

**Considered and rejected:**

- *CMF < -0.05 exit threshold* — CMF is not wired into the live
  `signal_trajectory` pipeline (legacy `volume_signals.py` only, harvested
  and not carried forward). Rule targets a signal the exit path doesn't
  consume; moot.
- *21d EMA trailing stop post-T1* — improves risk management but doesn't
  fix a bug or contradiction; would add a new indicator and post-T1
  runtime mode. Deferred until we have outcome data to justify the
  additional complexity.

## 2026-07-13 — Pre-breakout accuracy: trigger-contextual weighting + OBV flow velocity

Two targeted changes to raise the hit-rate on Pocket-Pivot / No-Supply-Test
pre-breakout setups without loosening any gate.

**1. Trigger-contextual composite reweighting** (`backend/pipeline.py`)

The composite scorer previously applied a fixed weight vector to every
survivor regardless of setup type. That penalised pre-breakouts for the
property that defines them: quiet mid-term flow. New helper
`classify_trigger(stage_results)` derives the regime from which gates
fired, and `_reweight_for_trigger(...)` rebalances at composite time.

```
regime            trigger conditions             weight change (sum-preserving)
─────────────     ──────────────────────────     ──────────────────────────────
pre_breakout      AC pass AND BR fail            VD × 0.5; freed share → LT + AC
sos_breakout      BR pass                        no change
neutral           neither                         no change
```

Fix points at the top of `pipeline.py`:
`TRIGGER_MT_STAGE_ID`, `TRIGGER_MT_SHRINK_FRAC`, `TRIGGER_MT_REDISTRIBUTE`.

**2. OBV flow-velocity inflection** (`backend/indicators.py`, `backend/stages/volume.py`)

New pure indicator `obv_flow_inflection(close, volume, short=10, long=30)`
compares the short-window OBV slope against the long-window slope and
labels the tape as `healing | hemorrhaging | neutral | unavailable`.
Semantics:

```
healing        long slope < 0  AND  short slope > 0   (multi-week weakness, last 2w up)
hemorrhaging   long slope < 0  AND  short slope < 0   (both windows negative, still bleeding)
neutral        anything else                          (no adjustment)
```

Wired into `[VD]` as a bounded ±10% margin tilt. Not a hard gate — only
tilts the ranker inside a plausible band. Fix points at the top of
`backend/stages/volume.py`: `VELOCITY_SHORT_WIN`, `VELOCITY_LONG_WIN`,
`VELOCITY_MARGIN_BONUS`. The stage also surfaces
`obv_flow_inflection`, `obv_slope_short_pct`, `obv_slope_long_pct` as
features on the StageResult (readable in every trace row).

**Tests** — `scripts/test_pre_breakout_accuracy.py`, 12 cases, all pass:

```
weight-sum invariance across all three regimes
pre_breakout composite gain vs fixed-weight: +11% on the canonical fixture
sos_breakout composite unchanged from fixed weights
classifier: pre_breakout / sos_breakout / neutral triage
synthetic ABB-like fixture → healing         (short +80.4%, long -15.0%)
synthetic bull-trap fixture → hemorrhaging   (short -11.5%, long -29.8%)
synthetic healthy-BR fixture → neutral       (short  +4.2%, long +13.8%)
VD stage surfaces inflection feature on real fixture
```

Deterministic; no live fetches. Fixtures are constructed in-memory with
seeded numpy RNGs so re-runs are byte-identical.

**Considered and rejected:**

- *Full-alignment ranker bonus* — required VD > 0.6 to fire, which by
  definition excludes every pre-breakout. Adopting it alongside (1) would
  give with one hand and take with the other.
- *Signal-adjusted position sizing* — changes P&L not hit-rate. Also
  contradicts the thesis that pre-breakouts are the highest-conviction
  setup. Revisit only after (1)+(2) accumulate outcome data.

## 2026-07-13 — My Positions V1: ownership + user-actual fill capture

The "did I actually take this pick, and at what fill?" story is now
end-to-end. Every pick the scanner emits starts as `ownership=suggested`;
the user can accept it (paper / live, with optional custom fill) or
decline it. Position monitoring re-anchors on the user's fill when
provided, and skips declined rows entirely.

**portfolio.csv — 5 additive columns (tolerant reader; old rows load unchanged)**

| Column | Values | Blank means |
|---|---|---|
| `ownership` | `suggested \| paper \| live \| declined` | (new rows default to `suggested`) |
| `user_entry_date` | ISO date | use scanner's `entry_date` |
| `user_entry_price` | float | use scanner's `entry_price` |
| `user_shares` | int | use scanner's `shares_total` |
| `user_notes` | free-form | (none) |

**Routing** in `backend/positions_view.py`:

```
entry_effective   = user_entry_date  or scanner entry_date
price_effective   = user_entry_price or scanner entry_price
shares_effective  = user_shares      or scanner shares_total
days_held         = today − entry_effective
pnl_pct           = (close_today − price_effective) / price_effective
day-45/90/180     = counted from entry_effective
stop / T1 / T2    = scanner's absolute price levels (unchanged)
```

Stop / T1 / T2 stay at the scanner's absolute prices — they're targets
on the tape, not offsets from the fill. Trajectory anchoring also stays
on the scanner's entry date.

**Downstream filters** — `positions_view.list_active_positions`,
`portfolio.update_open_picks`, and `stages/outcome.py` all skip
`ownership="declined"`; no cycles spent monitoring rejected picks and
no realized-return noise in `outcomes.jsonl` from picks nobody held.

**API**

- `POST /api/positions/{pick_id}/take` — body:
  `{ownership: "paper"|"live", user_entry_date?, user_entry_price?,
  user_shares?, user_notes?}`. Returns the refreshed
  `PositionsResponse`.
- `POST /api/positions/{pick_id}/decline` — no body.

**UI** (`frontend/src/pages/PositionsPage.tsx`)

Two sections: **Suggested** (Take paper / Take live / Decline; Take
opens an inline form) and **Held** (ownership badge + "Your fill" strip
showing user's inputs vs. scanner's whenever they diverge).

**Invariants preserved**

- `pipeline.py:HARD_GATE_IDS = {U, I, HR}` — untouched.
- `config/stage_weights.json`, composite weights, and τ — untouched.
- Scanner unchanged; the pick set is byte-identical to what it emitted
  yesterday.
- Data survives code changes: additive schema, tolerant reader treats
  missing `user_*` fields as blank → fall back to scanner's numbers.
  Older rows created before this ship load without modification.
- Deterministic — user-fill fields are manual inputs; no live data
  fetch, no LLM, no external API.

**Files changed**

```
backend/portfolio.py            (schema, record_picks, update_open_picks, set_ownership)
backend/positions_view.py       (user-fill fallback routing)
backend/stages/outcome.py       (skip declined)
middleware/schemas.py           (Position DTO, TakePositionRequest DTO)
middleware/main.py              (POST /api/positions/{id}/take, /decline)
frontend/src/types.ts           (PositionOwnership, Position fields, TakePositionRequest)
frontend/src/api.ts             (takePosition, declinePosition)
frontend/src/components/PositionCard.tsx   (ownership badge, Suggested/Taken footers)
frontend/src/pages/PositionsPage.tsx       (Suggested / Held sections)
PROCESS_FLOW.md                 (§5b rewritten to reflect shipped state)
```

**Validation**

- `python -m compileall backend middleware` — clean.
- `npm run build` in `frontend` — clean (734 kB main bundle, +8 kB
  for the inline take-fill form).
- No live pipeline run performed (corporate firewall constraint).
- Browser flow not executed by CI; type check + build pass.

## 2026-07-12 (docs) — My Positions lifecycle documented

No code change. `PROCESS_FLOW.md` gains a new §5b that captures the
post-pick lifecycle running in code since 2026-07-04 but never surfaced
in one place. Motivated by user question: "how long does it get
monitored, when will it close, and how does completed monitoring
summarize into learning?"

- **Dedupe rule.** `portfolio.record_picks` guards on
  `(symbol, entry_date)` — same-day duplicates are impossible;
  same-ticker-different-day tranches are by design (add-on-strength).
- **State machine.** `open → partial_t1 → target_hit / stopped /
  timed_out` with day-45 stop tighten (4%), day-90 forced exit if no
  T1, day-180 unconditional final exit. `/api/positions` filters to
  `{open, partial_t1}`; closed rows stay in `portfolio.csv` as history.
- **Cadence.** Daily 17:15 `[EX]` advisory-only exit-watch; Friday 17:30
  `weekly.py` may change status; daily 21:00 `[O]` writes realized
  returns to `outcomes.jsonl` at T+90 / T+180.
- **Learning loop.** `outcomes.jsonl` → `scripts/tune_weights.py`
  champion-challenger ratchet against `config/stage_weights.json`
  (accuracy monotone-non-decreasing).
- **Documented gap (closed 2026-07-13).** At publish time there was no
  `suggested vs held` distinction — every pick entered as `status=open`
  and was monitored equally. The V1 ship on 2026-07-13 (top entry)
  closed this gap with an `ownership` column + user-fill fields.

Validation:
- doc-only; no code, config, or data touched.

## 2026-07-12 — pre-breakout feedback: 3 bug fixes + additive volume metrics

Triggered by the "Stockiya — Feedback for Claude Code" review after cross-
checking two UI surfaces for the same ABB.NS pick. All three reported bugs
were reproduced against `data/ohlcv/ABB.csv` (128 EOD rows) before fixing.

**Bugs fixed**

1. *Gate-pass label overstates confirmation.* Under the v3 soft-gate composite
   spine a pick can clear `S >= τ` while a listed leg (e.g. BR) failed its own
   boolean. The old hardcoded header "Why all four gates passed" therefore
   lied whenever the composite carried a soft-failed leg.
   - `backend/stages/hypothesis.py` now emits `gate_confirmation_status`
     `{status, passed[], failed[], counts}` alongside `gates_evidence`.
   - `frontend/src/pages/StockDetailPage.tsx` branches the heading on
     `status`: "Why all N gates passed" (hard_confirmed) vs "Composite-
     qualified — p/t legs confirmed (soft-fail: …)" (composite_qualified).
   - `frontend/src/types.ts` gains the `GateConfirmationStatus` interface.

2. *Sign-flip in generated thesis text.* `_build_headline` templated
   `"broke {break_pct:+.1f}% above 20d high"` unconditionally, producing the
   self-contradictory `"broke -6.4% above 20d high"` on non-triggering days.
   - Branches on `sign(break_pct)`. Negative path now reads
     `"closed X.X% below 20d high on Yx vol — no confirmed breakout yet"`.
   - Positive path preserved: `"broke +X.X% above 20d high on Yx vol"`.

3. *OBV disagreement across UI + unstable OBV-180d.* Two separate cumsum
   implementations plus `% change vs a base bar` that blows up when the base
   is near zero (OBV is a signed cumulative). Same ABB series produced e.g.
   `-4334 %` at n=120 with the % form.
   - Unified: `backend/volume_signals.py` now imports `indicators.obv()` and
     `indicators.obv_slope_pct()`. Single source of truth.
   - Added `indicators.obv_norm_slope_pct(obv_series, n)` — linear-regression
     slope normalized by `mean(|OBV|)`, scaled to % / window. Bounded across
     zero crossings.
   - `AccumulationSignals` now emits `obv_norm_slope_90d_pct` and
     `obv_norm_slope_180d_pct` alongside the legacy % forms; UI should
     prefer the norm variants for display. Existing threshold call sites in
     `lt_flow.py` and `rank.py` still consume the % form (strategy math
     untouched) but the metric can be swapped once outcomes accumulate.

**Additive pre-breakout metrics (advisory; no thresholds consume them yet)**

These are the "genuine and additive" pieces from suggestions B/C/E of the
feedback. Multi-lookback machinery (`adaptive_windows`, `vol_dryness_ratio`)
was left in place — these are companions, not replacements.

- `indicators.volume_robust_zscore(volume, n=50)` — robust z via median +
  MAD × 0.6745. Treats sleepy large-caps and hyperactive small-caps on
  their own tape.
- `indicators.dry_up_streak_days(volume, n=50, percentile=25)` — count of
  consecutive trailing sessions with volume below the p25 of the last n
  bars. Streak, not a snapshot.
- `indicators.anomaly_cluster_count(volume, n=50, lookback=15, z_threshold=2)`
  — count of |z|≥2 spike sessions in the trailing 15. Catches "the pocket
  pivot fired 12 days ago, not today."

Wired into `backend/stages/breakout.py` features dict as
`vol_robust_z_50d`, `dry_up_streak_days_p25`, `anomaly_cluster_count_15d`.
Purely informational — the existing `vol_ratio_today_50d >= 1.3` check is
still the only volume decision-maker.

**Deferred (roadmap; strategy-touching, need explicit user approval)**

- Split BR into `PB` (pre-breakout: pocket-pivot, no-supply) and `BR`
  (SOS-only). Sketched in PRINCIPLES.md `[VSA]` section, not yet coded.
- NSE delivery-% overlay. Bhavcopy ingest already writes
  `data/delivery/<SYMBOL>.csv`; wiring as a filter/multiplier is a scoring
  change.
- Promote block/bulk-deal net-buy from a +1 bonus to a rank multiplier.
- Sector-relative volume z-score against the sector's same-day median.

**Validation**

- New smoke test `Stockya-tuner/scripts/test_prebreakout_feedback.py`.
  Runs against `data/ohlcv/ABB.csv`. Reproduces the feedback's numbers
  exactly (`break_pct = -6.41 %`, `vol_ratio = 0.28×`, upper-third `0.24`),
  proves the OBV pct-form pathology (`n=120 → -4334.2 %` vs norm-form
  `+149.9 %`), and asserts the headline no longer contains "broke -X% above".
- `python -m compileall backend middleware` clean.

## 2026-07-05 (late-3) — adaptive windows (per-ticker, not per-rule)

User pushback on the previous fix: `(10, 20, 40)` was still a hardcoded rule.
Replaced with a **per-ticker adaptive triplet** anchored by realized ATR:

- New `indicators.adaptive_windows(df, base=20)` — returns `(W/2, W, 2W)`
  where `W = clamp(base × normal_atr / current_atr, base/2, 2×base)`, then
  clamped to `[5, 60]`. Pure function of df; deterministic.
- High-vol stocks (ATR20% > 2%) → shorter windows, e.g. `(8, 16, 32)`.
- Low-vol stocks (ATR20% < 1%) → longer windows, up to `(20, 40, 60)`.
- ACS and AC call `adaptive_windows()` by default; backtest override via
  `acs_windows` / `ac_windows` still forces a specific triplet for tuning.
- `features.windows_scanned` records what each ticker actually scanned,
  so the trace shows the *reach* used per pick.

Rationale: fixed windows encode a hidden assumption that every stock's
accumulation base is the same length. False. Fast tape (ADANIENT-style)
compresses and breaks in weeks; slow tape (HDFCBANK-style) takes months.
The scan now positions itself around each ticker's own volatility clock,
without needing ML — pure deterministic scaling from ATR.

## 2026-07-05 (late-2) — multi-window ACS/AC scan (superseded by late-3)

Initial pass: fixed `ACCUM_WINDOWS = (10, 20, 40)` sweep. Kept for one
release cycle; late-3 replaces the fixed tuple with adaptive_windows().

## 2026-07-05 (late) — first-run resilience + empty-state honesty

Three small follow-ups after the personal-PC first-run kept surfacing the
same "0 picks / bhavcopy missing" trap:

- **`start.bat` auto-heals `backend\.env`.** If the file is missing on
  start, `start.bat` now copies `backend\.env.example` → `backend\.env`
  (which defaults to `DEMO_MODE=1`) instead of silently launching with the
  code-default `DATA_SOURCE=bhavcopy`. Prints a clear line so the user knows.
- **Empty-state message tells the truth on data-misconfig days.** When
  ≥90 % of tickers fail `[I] Ingest`, `orchestrator.py` sets
  `response.message` to the actionable fix ("Data source misconfigured —
  N/M tickers failed at [I] Ingest. Set DEMO_MODE=1 in backend/.env...")
  instead of the misleading "Nothing actionable today". UI shows it in the
  empty state block.
- **`PicksPage.tsx` fallback text de-staled.** Removed the "cleared all
  five gates" language (accurate under the retired 5-AND-gates spine, wrong
  under v3 soft-gate composite). Now points the user at the tabbed
  Closest-to-Firing panel below when nothing clears τ.

Validation:
- `python -m compileall backend middleware` — clean
- `npm run build` — clean

## 2026-07-05 — Nifty 500 universe + trader-UI empty state

Follow-up to the 2026-07-04 evening wire-up. Three tight changes based on user
feedback ("only Nifty 100 → Nifty 500", "still no picks", "empty page has too
many panels, creates confusion"):

- **Universe expanded.** `backend/universe.py` now exports `NIFTY_500`
  (~456 dedup'd tickers curated from prior knowledge — not the official NSE
  snapshot; will drift at each rebalance). New `STOCKYA_UNIVERSE=nifty500`
  option plus a **`custom` escape hatch** that reads one ticker per line from
  `config/universe_custom.txt` (`#` comments and `.NS` suffix optional).
- **Composite threshold τ lowered 0.35 → 0.28** in `config/stage_weights.json`.
  Modest relax to admit more marginal picks; the champion-challenger ratchet
  in `scripts/tune_weights.py` will reject any tuner delta that produces a
  worse metric, so the accuracy floor is unchanged.
- **Empty-state UI collapsed to a single tabbed panel.** Killed three
  overlapping panels (`NearMissPanel`, `ReadyToBreakPanel`, `EarlySignalPanel`)
  and their backend collectors, replaced with **`ClosestToFiringPanel`**:
  three tabs (Accumulation / Breakout / Overall), 4 columns per row
  (`Symbol · S · Gap · Held back by`), max 5 rows per tab. Trader-UI rule:
  every column earns its place or gets cut.
- Backend: `orchestrator._collect_closest_to_firing` groups tickers by
  strategy leader (`_weighted_margin` over `{ACS, AC}` vs `{LT, CS, VD, BR}`)
  and surfaces `_pulled_down_by` = `argmax wᵢ · (1 − mᵢ)` — the one stage
  that would flip the ticker if it fully fired.
- Middleware schema: `PulledDownBy` / `ClosestRow` / `ClosestToFiring`
  replace the removed DTOs. Picks response `schema_version` bumped **4 → 5**.

Files changed:
```
backend/universe.py, orchestrator.py, stages/render.py
config/stage_weights.json
middleware/schemas.py
frontend/src/types.ts, pages/PicksPage.tsx
frontend/src/components/ClosestToFiringPanel.tsx  (new)
  (deleted: NearMissPanel.tsx, ReadyToBreakPanel.tsx, EarlySignalPanel.tsx)
```

Validation:
- `python -m compileall backend middleware scripts` — clean
- `npm run build` in `frontend` — clean (726 kB main bundle, unchanged)
- End-to-end run not performed — corporate-firewall constraint stands

## 2026-07-04 (evening) — v3 soft-gate composite spine actually shipped

Follow-up to the morning documentation pivot. The full Wyckoff-VPA rewrite
(new `wyckoff.py` / `vsa.py` / `avwap.py` stage files) is still ahead; today
we shipped the **intermediate step** that unblocks picks immediately:

- **Soft-gate composite** — `backend/pipeline.py` now short-circuits only on
  `HARD_GATE_IDS = {U, I, HR}`. Every other stage always runs; failure just
  contributes 0 to the composite `S = Σ wᵢ · mᵢ`. Ends the "one missed
  sub-threshold kills the ticker" behavior that was rejecting ~all picks.
- **ACS + AC wired in** — `backend/stages/accum_screen.py` (tier-1 45-bar
  range+vol) and `backend/stages/accumulation.py` (tier-2 180-bar +
  ADI positive divergence) are now live in `PER_TICKER_CHAIN`. Previously
  dead code.
- **Live weight config** — `config/stage_weights.json` is the single control
  surface for `wᵢ` and the composite threshold `τ`. `pipeline.py` loads it
  at import; falls back to seed defaults if unreadable.
- **Champion-challenger tuner** — `scripts/tune_weights.py` reads
  `data/traces/outcomes.jsonl`, fits ridge + mean-return candidates, and
  **only overwrites the config if the candidate strictly beats the current
  champion's replay metric**. Monotone by construction: accuracy cannot
  regress.
- **`rank.py`** now computes confirmation from the same weighted composite,
  not just LT/CS/VD/BR.
- **Robustness fixes uncovered during first-run**:
  - `pipeline.py` crash handler now extracts `stage_id` from the module,
    so hard-gate crashes actually stop the chain.
  - `stages/ingest.py` catches `FileNotFoundError` from the bhavcopy
    resolver and returns a clean `[I]` failure with the .env fix in
    `reason` / `fix_point`.
  - `orchestrator.py` prints a loud diagnostic when ≥90% of the universe
    fails `[I]` (points at `.env` misconfig, not strategy).
  - `fetch.py` — `DEMO_MODE=1` now short-circuits the source dispatch, so
    one env var alone gets synthetic OHLCV. Previously required both
    `DEMO_MODE=1` AND `DATA_SOURCE=yahoo`.
- **`backend/.env.example`** — rewritten with `DEMO_MODE=1` first-run
  default (matches the corporate-firewall constraint in memory) and a
  `STOCKYA_OHLCV_DIR` pointer for user-populated caches.

Trace schema bumped to `SCHEMA_VERSION = 3`. Old v1 / v2 rows remain readable.

Validation:
- `python -m compileall backend middleware scripts` — clean.
- Import smoke: `pipeline.py`, `stages/__init__.py`, `orchestrator.py`,
  `stages/rank.py`, `scripts/tune_weights.py` — all resolve.
- `DEMO_MODE=1` fetch test — 252 bars synthetic OHLCV, no network.
- End-to-end run **not** performed (no live data on this machine).

## 2026-07-04 (morning)

**Strategy pivot to Wyckoff-VPA spine (documentation-only, code follows).**

- Retired the 5-serial-AND-gates chain
  (`LT → CS → VD → BR`). Under the old design, missing any single sub-threshold
  rejected the ticker; in volatile regimes this killed most otherwise-strong
  setups.
- New spine, per PRINCIPLES.md §2:
  - `[HR]` hard rejects  — binary safety gate (kept)
  - `[WY]` Wyckoff phase — **scored** (0-1) confidence in Phase C or Phase D
  - `[VSA]` bar confirmation — binary trigger, fires on ANY of SOS bar /
    pocket-pivot / no-supply test
  - `[AVWAP]` anchored VWAP hold — **scored** structural check
  - `[EX]` exit-watch — new daily scan on open picks (OBV divergence /
    churning / ≥3 distribution days / AVWAP break / climax reversal)
- Every volume-ratio and range threshold is now ATR20-normalized, with a
  per-day regime multiplier from realized vol. Fixed 1.5× / 4 % thresholds are
  gone.
- Position sizer switched to `stop = entry − max(0.08 × entry, 2 × ATR20)`;
  targets are 1R / 2R off that stop instead of fixed 8 % / 16 %.
- Holding period now explicitly documented as 3-6 months (matches T+90 / T+180
  outcome horizons).
- Documentation updated: `PRINCIPLES.md` (full rewrite), `ARCHITECTURE.md`
  (new §0-§0.3 top block; §0.4 onward marked as archival legacy),
  `PROCESS_FLOW.md`, `AGENT_HANDOFF.md`, `README.md`.
- **No stage code touched in this commit.** See AGENT_HANDOFF.md
  "Recommended Next Work" for the 10-step wire-up order.

Validation:
- Doc-only change; no build or compileall run.

## 2026-06-20

- Added contextual volume spike detection to classify latest EOD bars as:
  `bullish_ignition`, `early_accumulation`, `support_absorption`,
  `bearish_distribution`, `climax_warning`, or `neutral`.
- Exposed early volume indications in `/api/picks` as a separate watchlist-style
  list, distinct from official buy alerts.
- Added volume event details to selected pick payloads and stock detail volume
  analysis.
- Fed bearish distribution/climax events into active-position trajectory checks
  so they can trigger exit warnings earlier than slow long-term metrics.
- Added frontend display for early volume indications on the main page, pick
  cards, and stock detail cards.
- Bumped picks response schema to v3 and made `/api/picks` regenerate stale
  same-day cache files.
- Fixed two frontend TypeScript build blockers in `PriceSparkline` and
  `BacktestPage`.

Validation:
- `backend\.venv\Scripts\python.exe -m compileall backend middleware`
- `npm run build` from `frontend`
- Backend smoke checks for `volume_spike_event` and `VolumeEventDTO`
