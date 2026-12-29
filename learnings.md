# Learnings log

Durable, evidence-graded learnings for the Stockiya volume-only picker.
Categories follow `.agents/skills/weekly-learn/SKILL.md`:
- **Concrete**: strong multi-regime effect with clear structural/mathematical root cause (safe to codify as an invariant).
- **Observation**: real empirical signal across a substantial sample, descriptive / watch carefully before tuning constants.
- **To-be-watched**: suggestive or small-sample (`n < 20` matured live outcomes) — explicitly **do not hand-tune** until live `data/traces/outcomes.jsonl` ripens and `scripts/tune_weights.py` ratchets it.

---

## Architecture Upgrade 2026-12-13 — Early-Accumulation Watchlist vs. Late-Stage Profit-Booking (30 non-CUPID NSE stocks, 2025-Apr → 2026-Dec)

### Concrete
- **[Watchlist Lifecycle — Qualify Early -> Track -> Drop -> Promote]** Replacing random daily scanning of late-stage indicators with a stateful Early-Accumulation Watchlist (`pos52 <= 80%`, `vs_ma150 in [-5%, +18%]`, `ret180 <= 40%`, `rng20 <= 14%`, `min_watch_days >= 5`, 3-session money-flow drop hysteresis) that promotes ONLY on confirmed non-climax (`1.25–3.5x` vol) breakouts or early pocket-pivots near the 20d pivot dramatically improves non-outlier multi-regime accuracy.
  Why: Legacy daily picks had median `pos52 = 80%`, `+50.1%` off 52w low, `88%` already below 20d high, and `57%` negative 20d CLV (profit-booking tops). Catching bases early, waiting patiently while support holds, dropping real breakdowns/distribution (`n=67`, post-drop Med30 `-0.3%`), and entering on non-climax ignition instead of `4–13x` climax blow-off bars eliminates both unconfirmed coils (`-0.31R`) and late profit-booking traps.
  Stats (30 non-CUPID real NSE stocks, 2025-Apr → 2026-Dec): Win rate **40% → 71%** (`+31 pp`, `n=21` promoted vs `n=139` legacy), stop-out **60% → 29%**, T1 **40% → 71%**, T2 **17% → 38%**, `E[R]` **−0.20R → +0.46R** (`+0.44R` runner), Med30 **−1.4% → +4.1%**, Med60 **−1.7% → +5.9%**, Account **−23.9% → +5.5%**; positive or breakeven across 2025-H2 (`100%` win, `+1.26R`), 2026-H1 (`80%` win, `+0.65R`), and 2026-H2 correction (`50%` win, `+0.3%` acct).
  Edit: `backend/accumulation_watchlist.py`, `backend/orchestrator.py`, `backend/stages/rank.py`, `backend/buy_readiness.py`, `frontend/src/components/AccumulationWatchlistPanel.tsx` (kill switch `STOCKYA_ACCUM_WATCHLIST=0`).

### Observation
- **Early-base focus trades away late-extension chases (like `CUPID` at `+35%` above `MA150` / 90% of 52w range) in exchange for much higher broad precision.**
  Stats: Excluding `pos52 > 80%` and `vs_ma150 > +18%` lifted non-CUPID accuracy from `40% / −0.20R` to `71% / +0.46R`, while deliberately declining to chase already-doubled leaders at 90% of their yearly range (9/10 of which are profit-booking tops).

### To-be-watched
- **Live 350-stock promotion cadence & NSE delivery-churn drop rate (`STOCKYA_ACCUM_WATCHLIST=1`):**
  Stats: Scaled estimate ~1–3 confirmed BUY promotions/week across 350 stocks; live bhavcopy delivery-% (`delivery_churn` 3d drop rule + watch-score boost) was not present in Yahoo-only historical JSONs and will activate on live NSE bhavcopy runs.
  Need: >= 20 matured live watchlist promotions in `data/traces/outcomes.jsonl` before adjusting any `QUAL_*`, `MIN_WATCH_DAYS`, or `PROMO_*` constants.

---

## Multi-Regime Audit 2026-12-11 (31 real NSE stocks × ~380 trading days, `^CNX100` ON 54.5% / OFF 45.5%, n=141 distinct events)

### Concrete
- **[LT / buy_readiness]** Never issue an actionable `BUY` (or pass Layer 1 Structure) while the 150-day (30-week) MA is declining (`ma150_slope_pct < 0.0`).
  Why: `[LT]` checks `ma150_slope >= 0`, but because `[LT]` is a soft gate (0.15 weight) and `_weinstein_stage` mapped `close > MA150 & slope < -1% & pc30 >= 0` to `"undefined"`, bear-market rallies above a falling 150d MA bypassed both `[LT]` and `buy_readiness` (via `durable_slow`). Across all 4 time periods and 7 sectors, every declining-MA150 entry hit heavy overhead supply and **0 of 12** ever reached T2.
  Stats: `ma150_slope < 0` (`n=12`): 25% win, 75% stop-out, 0% T2, `E[R] = -0.64R`, Med30 `-4.2%`, Med60 `-5.5%` vs `ma150_slope >= 0` (`n=129`): 43% win, 19% T2, `E[R] = -0.09R` (+18 pp win rate, +0.55R, consistent across all 4 periods).
  Edit: `backend/stages/rank.py` (stash `ma_30w_slope_pct`), `backend/buy_readiness.py` (`_assess_structure`, reuses `lt_flow.MA150_SLOPE_MIN=0.0`, kill switch `STOCKYA_MA150_FLOOR_GUARD=0`).

- **[volume_signals / smart_money / buy_readiness]** Cumulative signed series (30d/90d/180d OBV and 30d Chaikin A/D line) must use zero-crossing-safe normalized regression slopes, and A/D-line slope must not contradict a non-negative `CMF-21d` into a false `avoid:distribution`.
  Why: Legacy `(end / abs(base) - sign)` inverted sign or exploded whenever the base bar sat near zero (5 live A/D sign flips observed in the 31-stock run, plus OBV-90d sign flips on Stage-1→2 turnarounds). Worse, legacy `ad_slope <= -5%` alone flagged 31 non-CUPID setups that actually outperformed every other bucket (`58%` win, `+0.14R`, Med30 `+2.6%`), while genuine distribution (`CMF-21d <= -0.15`, `n=15`) had `33%` win / `-0.37R`.
  Stats: Pure zero-crossing fix rescued `n=10` sign-flip victims (`60%` win, `+0.11R`, Med30 `+5.0%`); calibrated `CMF <= -0.15 OR (ad_norm <= -25% & CMF < 0)` isolated losers (`n=27`, `-0.23R`, 11% T2) while rescuing `n=19` winners (`58%` win, `37%` T2, `+0.27R`, Med30 `+4.8%`).
  Edit: `backend/volume_signals.py`, `backend/smart_money.py` (`AD_SLOPE_DISTRIBUTION_MAX=-25.0`, norm OBV-90d preference), `backend/buy_readiness.py`.

- **[RG / hypothesis]** Enforce the existing Regime-CAUTION "trade smaller" policy (`^CNX100 <= 50d MA`) by halving position risk (`0.5×`) rather than relying on a text banner alone while keeping the owner's non-halt policy (`STOCKYA_REGIME_HALT=0`).
  Why: When `^CNX100 <= 50d MA`, unconfirmed coils suffered 71% stop-out (`-0.38R`, Med30 `-6.0%`), whereas selective confirmed `BUY` breakouts still worked (`n=3`, 100% win, `+0.75R`). Hard-halting would discard high-RS breakouts; halving risk preserves participation while cutting Regime-OFF equity drag in half.
  Stats: Across all 4 periods (`MA150 >= 0`, `n=88` non-avoid), Regime-OFF half-risk reduced Regime-OFF account drawdown from `-10.11%` to `-5.06%` (saving `+5.06%` equity).
  Edit: `backend/stages/hypothesis.py` (`REGIME_OFF_RISK_MULT=0.5`, kill switch `STOCKYA_REGIME_HALF_RISK=0`), `backend/orchestrator.py`, `middleware/schemas.py`.

- **[RK]** Prioritize confirmed `[BR]` breakouts over unconfirmed pre-breakout coils in Top-N confirmation ranking.
  Why: On a breakout day (`[BR]` pass), volume expansion ends the pre-breakout dry-up (`stealth_demand` and often `[AC]` turn off), while `pre_breakout` coils keep both bonuses and receive `+0.175` redistributed composite weight (`TRIGGER_MT/BR_SHRINK_FRAC`), causing `S >= 0.45` to be 100% `BR=False` coils (`7/7`, 14% win, `-0.74R`) that crowded confirmed breakouts (`+0.58R` with `MA150 >= 0`) down the list.
  Stats: `BUY` (`BR=True`, `MA150 >= 0`, `n=13`): 54% win, 38% T2, `+0.58R`, Med60 `+4.9%` vs `WATCH` (`BR=False`, `n=79`): 34% win, 66% stop-out, 13% T2, `-0.31R`, Med30 `-2.7%`.
  Edit: `backend/stages/rank.py` (`BONUS_BR_CONFIRMED_ENABLED=True`, kill switch `STOCKYA_BR_RANK_BONUS=0`).

- **[AC] (Rejected Hypothesis — Do NOT Ship)** Prior-base (`df.iloc[:-1]`) fallback on up-bars in `[AC]` failed multi-regime testing.
  Why: Theory suggested `[AC]` mirrored `[VD]`'s setup-vs-trigger self-cannibalization, but broad testing across 31 stocks × 2 years proved up-bar prior-base fallback admitted noisy low-quality chases without recovering `DIVISLAB` (which failed `[AC]` on the prior day too).
  Stats: `n=14` new events added: 29% win, 71% stop-out, `E[R] = -0.32R`, Med30 `-3.0%`, `-3.7%` account drag (`n=3` new `BUY`s: 33% win, `-0.17R`).
  Edit: None — explicitly rejected by `scripts/benchmark_regimes.py` evidence.

### Observation
- **Unconfirmed `WATCH` coils (`BR=False`) are the primary negative-expectancy drag if traded blindly at market.**
  Stats: Across 30 non-CUPID stocks (`n=79`), `WATCH` had 34% win, 66% stop-out, `-0.31R`, Med30 `-2.7%` (`core WATCH`, `n=61`: 30% win, 70% stop-out, `-0.45R`, Med30 `-3.6%`). Keep `buy_readiness` strictly labelling `BR=False` as `"watch — wait for trigger, do not buy at market"`.
- **Single-stock outlier risk & cohort selection bias must always be controlled in offline checks.**
  Stats: Including `CUPID.NS`, `BUY` (`n=15`) showed `+0.47R` (`+6.87R` from one runner); excluding `CUPID.NS` (`n=13`), `BUY` was `-0.13R` (`-0.05R` std with `MA150 >= 0`). In addition, `2026-Jul..Oct` had 3× more events (`60` vs `21–30` in prior slices) because 27 of the 31 symbols came from the July–August 2026 live picks cohort right before the Aug–Oct NSE pullback. Future audits must use a stratified random universe sample and always inspect the "excl top-1 winner" slice in `scripts/benchmark_regimes.py`.
- **Raw Pocket Pivots (`VSA + AVWAP` spine swap) remained strongly rejected in earlier non-CUPID screening.**
  Stats: Tripled daily candidates (~10–15/day across 350 stocks) and dropped median T+30 return from `+5.4%` to `+0.9%` (`-0.2%` even with base filter). Defer full `WY/VSA/AVWAP` spine swap until incremental shadow traces prove edge.

### To-be-watched
- **Half-risk `high_vol` lane (`3.0–5.0%` ATR) vs `core` (`<=3.0%` ATR):**
  Stats: On 30 non-CUPID stocks, `high_vol` (`n=23` non-avoid) beat `core` (`n=69`) in 2026 (`+0.60R` Jan–Jun, `-0.06R` Jul–Oct) but lost in 2025 (`n=3`, `-0.83R`). Small sample in 2025.
  Need: >= 20 matured live T+90 `high_vol` outcomes in `data/traces/outcomes.jsonl` across >= 2 regimes before adjusting `MAX_PICK_ATR_PCT` or `HIGH_VOL_ATR_PCT_MAX`.
- **Trailing 25% runner (`STOCKYA_TRAILING_RUNNER=1`) convexity tradeoff:**
  Stats: On ordinary +17–19% swings (`BHEL`, `ABB`, `AUROPHARMA`), runner gave back `0.19–0.25R` vs exiting 100% at T2 (`+1.50R`); on `CUPID`, runner paid `+5.37R` extra (covering ~25 ordinary givebacks).
  Need: >= 20 live T2-hit trades across a broad universe to verify net expectancy lift on non-outlier winners.
- **Pre-breakout composite weight redistribution (`TRIGGER_BR_SHRINK_FRAC=0.5`, `COMPOSITE_TAU=0.28`, `STOP_PCT=0.08`):**
  Stats: `S >= 0.45` (`n=7`, 100% `BR=False`) stopped out 86% (`-0.74R`), suggesting `TRIGGER_BR_SHRINK_FRAC` may over-inflate quiet coils relative to breakouts, while `STOP_PCT=8%` and `COMPOSITE_TAU=0.28` have zero live `outcomes.jsonl` maturity yet.
  Need: Accumulate >= 20 matured T+90 rows in `data/traces/outcomes.jsonl` and let `scripts/tune_weights.py` (champion-challenger ratchet) evaluate any weight/tau change — **do not hand-tune**.


---

## 2026-12-21 — Pure Volume-Accumulation Confirmation Benchmark & Persistent Active BUY Alignment

### Concrete (Verified on 30 non-CUPID real NSE stocks, 2025-Apr → 2026-Dec)
- **Base-Low Anchored VWAP (`AVWAP-90`, `PRINCIPLES §2.3`) rising hold lifts accuracy with zero tuned magic constants:** Requiring `close >= avwap_90` and `avwap_90_slope >= 0%` at Watchlist → BUY promotion improved Win **71% → 74%**, Stop **29% → 26%**, T2 **38% → 42%**, `E[R]` **+0.46R → +0.54R** (`+0.51R` runner), Regime-OFF win **75% → 83%**, and 90d `>= +20%` hit rate **33% → 35%**. Shipped in `backend/accumulation_watchlist.py` (`STOCKYA_AVWAP_PROMO_GUARD=0` kill switch).
- **REJECTED: Hard-gating promotions on `RS-60d >= 0%` vs Nifty 100 HURT early-base accuracy:** Win **dropped 71% → 65%**, Stop rose **29% → 35%**, `E[R]` fell **+0.46R → +0.37R**, and 60d median crashed **+5.9% → +1.9%** because quiet Stage-1 bases often lag a trending index by `-4%..0%` right before breaking out (all 4 dropped trades were winners). Kept `RS-60d` strictly as a **read-only technical metric** in the click-to-inspect drawer, NEVER as a promotion gate.
- **REJECTED: VCP contraction (`r10/r30 <= 0.75`) and `AD-30d > 0` hard gates at BUY:** Both reduced `E[R]` (`+0.46R → +0.40R` and `+0.45R`) without improving win rate.
- **REJECTED: Lagged third-party / quarterly holding feeds (Dataroma / quarterly SHP):** 45–105 day reporting lag cannot confirm live volume accumulation; ignored to avoid adding data for data's sake.

### Observation
- **Persistent 4-state lifecycle (`Watchlist → Active BUY SAFE_ENTRY → MISSED_EARLY_ENTRY → FAILED/DROPPED`) + any-day EOD replay:** Solves single-day pick disappearance for any-day / weekend reviewers without extra network fetches; 0/21 real Watchlist promotions broke support within 5 sessions (`10dFail = 5%`).

---

## 2026-12-21 — Parallel Weekly Self-Normalized Engine (`W-A` + Weekly PP), Pilot `E2` Exit Monitor & Institutional Benchmark (111 real NSE stocks, 2025-01 → 2026-12-18, next-session OPEN fills, 30 bps RT cost)

### Concrete
- **[Weekly `W-A` Entries vs Daily Watchlist v1 — Loser Avoidance & 4-Month Accuracy]** Moving accumulation & breakout confirmation to **completed Friday-ending weeks (`W-FRI`)** with **strictly self-excluding benchmarks** (excluding the breakout week from its own 13w ceiling, 4w range percentile, 10w median vol, 52w vol percentile, and 10w max red-week vol) and **zero fixed raw-% breakout cap** cut loser triggers nearly in half while substantially lifting broad 4-month (18w) returns net of next-session open fills and 30 bps round-trip NSE costs.
  - **Entry Comparison (Identical Fixed 18w Hold, All Trades / Mature >=18w):**
    - `Daily Watchlist v1`: `n=37` (33 mature), Win `59.5%` (`60.6%`), Med `+4.7%` (`+6.8%`), Mean `+4.2%` (`+5.6%`), `<=-15%` `18.9%`, Worst `-34.9%`, 10-slot Port `+9.4%` (`MaxDD -10.5%`). Triggered **13/39** `LOSER40` stocks (Med `-16.9%`, Port `-14.7%`, `PortDD -17.5%`).
    - `Weekly W-A (no PP)`: `n=35` (30 mature), Win `71.4%` (`80.0%`), Med `+5.2%` (`+8.0%`), Mean `+8.4%` (`+10.3%`), `<=-15%` `11.4%`, Worst `-30.3%`, 10-slot Port `+31.9%` (`MaxDD -11.7%`).
    - `Weekly W-A + PP`: `n=34` (29 mature), Win `70.6%` (`79.3%`), Med `+6.2%` (`+9.0%`), Mean `+8.6%` (`+10.5%`), `<=-15%` `11.8%`, Worst `-30.3%`, 10-slot Port `+31.6%` (`MaxDD -11.7%`). Cut `LOSER40` triggers to **7/39** (Med `+2.7%`, Port `+0.8%`, `PortDD -6.8%`) and caught **5/40** `WINNER40` (vs Daily `3/40`) with `100%` 4m win rate (Med `+32.0%`).
  - **Why run IN PARALLEL (do NOT replace Daily yet):** On `BALANCED30` (`32` stocks), `Daily Watchlist v1` outperformed `Weekly W-A` (`n=20`, Win `80.0%`, Med `+8.0%`, Port `+24.0%`, `PortDD -5.2%` vs Weekly `n=22`, Win `68.2%`, Med `+5.2%`, Port `+13.5%`, `PortDD -8.6%`). Running Weekly in parallel (`STOCKYA_WEEKLY_ENGINE=1`) lets live data validate both before retiring either.
- **[2-Tier `E2` Weekly Volume-Weakening Exit Monitor — Tail-Risk Shield & Asymmetric Convexity]** On identical entries (next-session open fills, 30 bps RT cost):
  - **4m Target + E2 Early Exit:** Slashed `<= -15%` crashes from `18.9% → 0.0%` on Daily (`Worst -34.9% → -13.2%`, `PortDD -10.5% → -5.8%`, Port `+9.4% → +15.3%`) and from `11.8% → 2.9%` on `Weekly W-A + PP` (`Worst -30.3% → -17.3%`, `PortDD -11.7% → -7.3%`, `0.0% <= -15%` on `LOSER40` and in `2026`). Tradeoff: exits mid-trend shakeouts early, lowering Weekly median `+6.2% → +3.0%` and Port `+31.6% → +26.0%`.
  - **E2 Trailing (hold intact winners past 4m up to 26w until RED E2):** Lifted `Weekly W-A + PP` Mean `+8.6% → +12.3%` and 10-slot Port `+31.6% → +47.1%` (`WINNER40` Med `+32.0% → +63.2%`, `2026` Port `+26.1% → +41.3%`) while keeping `<= -15%` crashes at `3.0%` (`PortDD -11.1%`). Piloted as 2-tier advisory alerts (`INTACT` / amber `WEAKENING` / red `EXIT ALERT`) on both Weekly and Daily Active BUYs.
- **[REJECTED — Fixed `+12%` Breakout-Week Cap & Hard `40%` Weekly Delivery Veto]** Dropped the fixed `+12%` weekly cap (reintroduces volatility bias against faster-moving stocks). Weekly NSE Delivery % is computed via true volume-weighting `sum(deliverable_qty) / sum(traded_qty) * 100` (`backend/delivery.py:all_weekly_delivery_ratios`, per NSE EOD CM spec) and displayed read-only in the metrics drawer with **zero veto** until live outcomes validate any cutoff.

### To-be-watched
- **Weekly Pocket Pivot (`STOCKYA_WEEKLY_POCKET_PIVOT=1`) incremental edge:** Filtered `1` extra trade out of `35` (`35 → 34`, removing 1 `LOSER40` trade, Med `+5.2% → +6.2%`). Small `n` delta — keep toggleable and monitor across live weeks alongside `data/weekly_accumulation.json`.
- **Out-of-time 2025 vs 2026 dispersion:** In choppy `2025` (`< 2026-01-01`), `Weekly W-A + PP (4m)` had `78.6%` Win (`n=14`, Port `+3.6%`) vs `2026` (`>= 2026-01-01`, `n=20`, Med `+9.1%`, Mean `+12.5%`, Port `+26.1%`, `E2-26w` Port `+41.3%`, `0% <= -15%`). Freeze all thresholds and observe untouched live 2027 sessions before promoting Weekly to replace Daily.

---

## 2026-12-25 — Aug–Sep `portfolio_weekly.csv` Failure Autopsy + 4-Year Strong-Base 3m–1y Momentum & Weinstein Stage-4 `E3` Study (118 real NSE stocks, 89 Top-350, 2022-12 → 2026-12, next-session OPEN fills, 30 bps RT cost)

### Concrete (Aug–Sep `portfolio_weekly.csv` Autopsy — 72 distinct recommendations across 71 stocks)
- **Why ~80% of Aug–Sep 2026 `portfolio_weekly.csv` picks failed (`50/72 = 69.4%` stopped at `-8%`; `50/55 = 90.9%` of resolved trades stopped; `56/72 = 77.8%` negative, median `-8.6%`):** Not bad luck or tight stops — by Dec 24, 2026 (after `^CNX100` rebounded `+16.3%` off its Oct low), `39/50 (78.0%)` of stopped picks were STILL underwater (median `-11.3%`) and unmanaged hold-to-Dec of all 72 was still `69.4%` negative (median `-5.5%`). Five stacked pre-Dec-21 legacy bugs produced those picks:
  1. `64/72 (88.9%)` were unconfirmed coils (`BR=False`, median vol `0.70x` ADV50).
  2. `39/72 (54.2%)` entered late (`pos52 > 80%`, profit-booking tops).
  3. `32/72 (44.4%)` had negative institutional flow (`CMF < 0`) or sat underwater below `AVWAP-90` (Dec median `-7.8%`).
  4. `25/72 (34.7%)` were illiquid/non-Top-350 small-caps (Dec median `-16.3%`, `20%` win).
  5. `41/72 (56.9%)` entered on Regime-OFF days (`^CNX100 <= 50d MA` starting `2026-08-31`, exact day `STOCKYA_REGIME_HALT` was disabled).
  Every single one (`72/72`) failed `>=1` Dec-21 guard + Top-350 (`71/72` even without Top-350). On those exact 71 stocks in Aug–Sep 2026, Dec-21 Daily v1 fired `1` trade (`ZYDUSLIFE +11.4%`, `0/50` legacy stops) and Weekly `W-A + PP` fired `4` (`BOSCHLTD +25.5%`, `PNBHOUSING -0.9%`, `PIDILITIND -1.4%`, `TITAN -8.1%`, Mean `+3.8%`, `0% <= -15%`).
- **Critical defect found in Dec-21 `E2` exit (`2w_vol_weak_below_10wMA` / tight `4w` floor):** Shook out genuine multi-month leaders (`BOSCHLTD -7.2%` vs `+25.5%`, `ENGINERSIN -5.8%` vs `+26.6%`, `ZYDUSLIFE -6.2%` vs `+11.4%`) right at the Oct 2026 index pullback bottom before their Stage-2 runs resumed.

### Concrete (4-Year Strong-Base 3m–1y Momentum Upgrades — Out-of-Time `2022–2024` vs `2025–2026` + `[-top1]` Verified)
- **[Daily Strong-Base v2 — `backend/accumulation_watchlist.py`, kill switch `STOCKYA_STRONG_BASE_GUARD=0`]** Strengthening the Daily Watchlist → BUY promotion gate with:
  1. `MIN_WATCH_DAYS = 10` (up from `5` — requires 2 full trading weeks holding base support),
  2. **60-day multi-month base integrity:** `base60_depth_pct <= 28.0%` AND `higher_low_60d` (`lo20 >= lo60 * 0.995`),
  3. **Confirmed Stage-2 trend alignment:** `MA50 > MA150` AND `ma50_slope > 0%` (while **keeping** `pos52 <= 80%`)
  delivered broad, non-outlier out-of-time improvements across every positional horizon (`89` Top-350 real NSE stocks, 4Y `2022–2026`):
  - **3M (13w, `n=87`):** Win `58.0% → 60.9%`, Med `+3.0% → +4.5%`, Mean `+4.0% → +5.6%`, `>=+25%` `5.1% → 9.2%`.
  - **6M (26w, `n=76`):** Win **`70.3% → 80.3%`** (`80.0%` excl top-1), Med **`+8.0% → +10.5%`**, Mean **`+11.2% → +14.9%`** (`+13.4%` excl top-1), `<=-15%` crashes **cut 72% (`9.3% → 2.6%`)**.
  - **1Y (52w, `n=70`):** Win **`76.2% → 80.0%`** (`79.7%` excl top-1), Med `+17.9% → +18.5%`, Mean **`+26.4% → +28.8%`**, `>=+25%` `41.6% → 42.9%`, `<=-15%` `6.9% → 4.3%`.
  - **Out-of-Time 6M consistency:** In-Sample `2022–2024`: Win `76.3% → 86.5%`, Mean `+16.0% → +21.8%`, `<=-15%` `10.2% → 2.7%`, MaxDD `-14.6% → -10.7%`. Untouched OOS `2025–2026`: Win **`65.6% → 74.4%`**, Mean **`+6.3% → +8.4%`**, `<=-15%` **`8.2% → 2.6%`**.
  - Paired with a **1-year (`250d`) positional Active BUY lifecycle**: `<= 10d` fails immediately on `20d` base break; `> 10d` switches to structural `60d` base floor (`* 0.97`) + `MA50` flow filter + deep `MA150 * 0.92` floor, with `+25% / +50%` milestones (review, not auto-exit).

- **[Weinstein Stage-4 `E3` Positional Exit Monitor — `backend/weekly_accumulation.py`, kill switch `STOCKYA_STAGE4_POSITIONAL_EXIT=0`]** Extending positional tracking to `52` weeks (`1y`) and demoting `weak_below_10wMA` / `1w_test_30wMA` from RED to **AMBER (`weakening`)**, firing **RED (`exit_alert`)** ONLY on structural Stage-4 rollover or confirmed Stage-3 distribution:
  1. `stage4_30w_rollover`: `>=2w < 30w MA` AND `ma30_sl <= 0.0`
  2. `3w_below_30w_obv_neg`: `>=3w < 30w MA` AND `obv_20w < 0.0`
  3. `2w_deep_below_30w`: `>=2w < 0.94 * 30w MA` AND `cmf_10w < 0.0`
  4. `stage3_dist_dump`: `>=3` dist weeks in `6w` AND `< 10w MA` AND `cmf_10w < 0.0` AND `obv_20w < 0.0`
  dramatically transformed 3m–1y compounding without blowing up drawdown:
  - **On Daily Strong-Base v2 (`n=74`, vs legacy `E2-26w`):** 4Y Mean **`+7.3% → +21.5%`** (`+18.4%` excl top-1), Med **`-1.1% → +7.2%`**, Win `48.2% → 58.1%`, `>=+25%` `15.3% → 33.8%`, `>=+50%` **`2.4% → 16.2%`**, Avg Hold **`13.7w → 31.7w`** (~7.5m), **4Y 10-slot Port `+69.0% → +107.7%`** (MaxDD `-13.1%`, Worst `-20.2%`); OOS `2025–2026` Mean **`+2.2% → +7.8%`**, Port **`+10.7% → +18.3%`**.
  - **On Weekly `W-A + PP (+6/8w > 30w MA)` (`n=112`, vs legacy `E2-26w`):** 4Y Mean **`+7.0% → +15.3%`** (`+13.7%` excl top-1), Med **`-0.9% → +3.1%`**, Win `47.8% → 55.4%`, `>=+50%` `6.6% → 17.0%`, Avg Hold **`14.4w → 31.4w`**, **4Y Port `+64.8% → +83.6%`**; OOS `2025–2026` Mean **`+1.8% → +3.8%`**.

- **[Weekly Base-Floor Integrity — `backend/weekly_accumulation.py`, kill switch `STOCKYA_WEEKLY_BASE_FLOOR_GUARD=0`]** Requiring `>= 6` of strictly prior `8` completed weeks `>= 30w MA` cleanly stripped ragged Stage-4 bounces (`3/130` trades) while improving 3m Mean `+4.3% → +4.7%`, 6m Mean `+11.4% → +11.9%` (Worst `-52.2% → -40.2%`), 1y Mean `+22.5% → +23.3%`, and 1y OOS `2025–2026` Port `+25.9% → +29.6%`.

### Concrete (REJECTED Hypotheses — Explicitly Do NOT Ship)
- **Lifting Daily `pos52` cap `80% → 95%`:** Looked strong in `2022–2024` bull (`+22.7%` 6m mean), but **failed OOS `2025–2026`** (Win `65.6% → 58.5%`, Med `+6.0% → +2.0%`, Mean `+6.3% → +4.3%`). Keep `QUAL_MAX_POS_52W_PCT = 80.0`.
- **Daily `>= 45/60` prior days above `MA150`:** Hurt OOS `2025–2026` 6m Mean (`+8.4% → +6.1%`) by cutting early Stage-1→2 turnarounds. Keep `base60_depth <= 28% + higher_low_60d` without a hard day-count gate.
- **Hard Weekly `base12_depth <= 28%`, `26w` ceiling breakout, or `RS > 0` / `RS New High` entry gates:** Every one degraded OOS `2025–2026` Weekly Win% (`61.4% → 53.7–56.9%`). Surfaced `base12_depth_pct`, `higher_low_12w`, `off_hi52w_pct`, `rs_13w`, `rs_26w` **read-only** in `WeeklyMetricsDrawer` instead (and `rs_120d` read-only in `TechnicalMetricsDrawer`).
- **Hard Daily `60d/120d` ceiling breakout or `RS` entry veto:** Lowered 4Y/OOS expectancy compared to `Strong60d(d+HL) + MA50>MA150 + Min10d`.

### Observation & To-be-watched
- **Base strength + patient exits are multiplicative on 3m–1y horizons:** Requiring a clean 3-month higher-low base (`depth <= 28%`) with `10d` watch and `MA50 > MA150` cut `-15%` 6-month failures by 72%, which in turn made holding through routine `10w MA` pullbacks safe under Stage-4 `E3` (`+107.7%` 4Y Port at `-13.1%` MaxDD).
- **Freeze all thresholds:** Do not tune `PROMO_MAX_BASE60_DEPTH_PCT=28.0`, `MIN_WATCH_DAYS=10`, `MIN_WEEKS_ABOVE_MA30_IN_8W=6`, or `DEEP_BELOW_MA30_MULT=0.94` until live 2027 6m–1y outcomes mature across `data/accumulation_watchlist.json` and `data/weekly_accumulation.json`.

---

## 2026-12-29 — Peer-Reviewed Volume Microstructure Guardrails (Large / Mid / Small Mix — No Code or Threshold Changes)

### Concrete (Design Guardrails — What NOT to Build on EOD Data)
- **No universal high-volume rule across Large / Mid / Small caps (*Llorente, Michaely, Saar & Wang 2002, RFS*):** High volume frequently mean-reverts in liquid large-caps (rebalancing/hedging noise) while continuing in higher-asymmetry mid/small-caps (informed flow).
  Why: Running one fixed volume/range constant across Nifty 50 and Smallcap 250 conflates opposite volume regimes. Keep per-stock self-normalized benchmarks (like `backend/weekly_accumulation.py`'s prior-52w percentiles) and always slice future offline audits by Large / Mid / Small cap bucket rather than a single blended average.
  Edit: None — architectural guardrail only (live thresholds stay frozen).
- **Do NOT add naive trade-size proxies (`Volume / NO_OF_TRADES`) or fake EOD order-book metrics (`OFI` / `VPIN`) (*Campbell, Ramadorai & Schwartz 2009, JFE*; *Cont, Kukanov & Stoikov 2014, JFEC*; *Collin-Dufresne & Fos 2015, JF*):**
  Why: Algorithmic order-splitting places institutional flow in *both* very small and very large trades (so simple "large average ticket = institutional" fails); true Order Flow Imbalance (`OFI`) requires L1 bid/ask quote updates absent from daily NSE bhavcopy and applies to short-interval pressure; stealth accumulators intentionally hide on liquid days via passive limit orders. Stockiya's EOD edge lives in multi-week base integrity + self-normalized volume + patient Stage-4 `E3` exits, not complex single-day volume tricks.
  Edit: None — explicit rejection to prevent feature bloat.

### To-be-watched (Future Offline-Only Candidates — Do NOT Touch Frozen 2027 Live Gates)
- **Intraday (`Open → Close`) volume alignment & per-stock Llorente $C_2$ (*Barardehi, Bernhardt, Ruchti & Weidenmier 2021, RAPS*; *Llorente et al. 2002, RFS*):** Close-to-close `OBV` and `up_down_vol_ratio` treat gap-up intraday fades (`Open >> PrevClose` sold down all session) as bullish accumulation, and daily watchlist gates do not yet distinguish continuation ($C_2 > 0$) vs. reversal ($C_2 < 0$) stocks.
  Edit: Wired strictly **read-only** (`STOCKYA_VOLUME_REGIME=1`, zero gate/score impact) in `backend/indicators.py`, `backend/accumulation_watchlist.py`, and `frontend/src/components/TechnicalMetricsDrawer.tsx` (`Vol Regime (RO)` + `Intra Buy %` + `C2`).
  Need: Leave all frozen 2026-12-25 live gates untouched through 2027 maturity; only promote into ranking/gating after offline Large / Mid / Small OOS validation (`2022–2024` vs. `2025–2026`, excl top-1) proves clear lift without entry-veto drag.



