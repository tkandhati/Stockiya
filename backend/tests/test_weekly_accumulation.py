"""Unit tests for the Parallel Weekly Accumulation Engine, 2-Tier E2 Monitor,
and Volume-Weighted Weekly NSE Delivery % (display-only, no veto).

No network. Deterministic in-memory OHLCV frames and temp paths.
Run: python -m unittest backend.tests.test_weekly_accumulation -v
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from backend import delivery as DL
from backend import weekly_accumulation as WA
from backend.pipeline import PipelineResult
from middleware.schemas import PicksResponse


def _make_weekly_breakout_daily_df(
    *,
    end_date: str = "2026-12-18",  # Friday
    breakout_week: bool = True,
    pocket_pivot: bool = True,
    big_breakout_pct: bool = False,
    append_partial_next_week: int = 0,
    append_weak_weeks_below_10w: int = 0,
    crash_below_30w: bool = False,
) -> pd.DataFrame:
    """Build ~1.6 years (~82 weeks) of clean daily NSE-like OHLCV ending on `end_date`.

    Structure:
      * Weeks 0..45 : choppy recovery from 80 -> 110 (wide historical 4w ranges ~12-18%)
      * Weeks 46..65: rising Stage-2 climb 110 -> 125 (10w MA > 30w MA, both rising)
      * Weeks 66..79: tight quiet 4w+ horizontal coil around 124-127 (range ~3-4%,
        well inside tightest 50% of its own 52w history, positive CMF/OBV/U-D)
      * Week 80     : optional breakout week above 13w ceiling on strong weekly volume
    """
    n_weeks = 81 + append_weak_weeks_below_10w + (1 if crash_below_30w else 0)
    # Build business days ending on end_date (plus optional Mon..Wed partial days)
    end_ts = pd.Timestamp(end_date)
    # Find the Friday for week 80 so base end aligns cleanly
    extra_wks = append_weak_weeks_below_10w + (1 if crash_below_30w else 0)
    total_bdays = n_weeks * 5
    dates = pd.bdate_range(end=end_ts, periods=total_bdays)

    opens = np.zeros(total_bdays, dtype=float)
    highs = np.zeros(total_bdays, dtype=float)
    lows = np.zeros(total_bdays, dtype=float)
    closes = np.zeros(total_bdays, dtype=float)
    vols = np.zeros(total_bdays, dtype=float)

    for w in range(n_weeks):
        i0 = w * 5
        i1 = i0 + 5
        if w < 46:
            # Wide noisy earlier swings (~14-18% 4w range) so later coil ranks low pctile
            base = 80.0 + (w / 46.0) * 30.0
            swing = 8.5 * np.sin(w * 0.9)
            wc = base + swing
            w_rng = 9.0
            w_vol = 2_000_000.0
        elif w < 66:
            # Steady Stage-2 uptrend 110 -> 124
            base = 110.0 + ((w - 46) / 20.0) * 14.0
            wc = base + (0.6 if w % 3 != 0 else -0.4)
            w_rng = 5.5
            w_vol = 2_100_000.0 if w % 3 != 0 else 1_500_000.0
        elif w < 80:
            # Tight accumulation coil 124 -> 126.5 (~3.5% weekly range > 2.5% hygiene floor)
            # Insert a controlled red week at w=75 so max_red_vol_10w is well-defined
            if w == 75:
                wc = 124.5
                w_rng = 4.2
                # If pocket_pivot=False, make this red week larger than the breakout week!
                w_vol = 2_400_000.0 if pocket_pivot else 5_500_000.0
            else:
                wc = 124.8 + ((w - 66) / 14.0) * 1.8 + (0.35 if w % 2 == 0 else -0.15)
                w_rng = 4.2
                w_vol = 2_300_000.0 if w % 2 == 0 else 1_200_000.0
        elif w == 80:
            if breakout_week:
                # Clear 13w high (~127.5). For big_breakout_pct=True, jump +13.5% on the week
                # while staying <= +14% vs 10w MA (~125.5 -> 141.5 = +12.7% vs ma10)!
                wc = 141.5 if big_breakout_pct else 132.5
                w_rng = 12.0 if big_breakout_pct else 5.5
                w_vol = 4_200_000.0
            else:
                # Still coiled ABOVE 10w MA (~126.55) and just below 13w ceiling (~127.04)
                wc = 126.85
                w_rng = 4.0
                w_vol = 1_800_000.0
        else:
            # Post-breakout E2 stress weeks
            wk_after = w - 80
            if crash_below_30w and w == n_weeks - 1:
                wc = 105.0  # decisively below 30w MA (~122)
                w_rng = 8.0
                w_vol = 4_500_000.0
            else:
                # Heavy red week closing near lows BELOW 10w MA (~126.5) but ABOVE 30w MA (~122.4)
                wc = 124.6 - wk_after * 0.8
                w_rng = 5.0
                w_vol = 4_000_000.0

        # Distribute weekly OHLCV cleanly across 5 daily sessions
        day_vol = w_vol / 5.0
        for d in range(5):
            idx = i0 + d
            frac = (d + 1) / 5.0
            prev_px = closes[idx - 1] if idx > 0 else wc - 0.5
            dc = prev_px + (wc - prev_px) * frac if d < 4 else wc
            # Keep weekly close location high on up/coil weeks, low on post-breakout weak weeks
            if w > 80:
                dh = dc + w_rng * 0.85 if d == 0 else dc + 0.6
                dl = dc - 0.2
                do = dh - 0.3
            else:
                dl = dc - w_rng * 0.70 if d == 0 else dc - 0.5
                dh = dc + 0.35
                do = dc - 0.4
            opens[idx] = max(1.0, do)
            highs[idx] = max(opens[idx], dc, dh)
            lows[idx] = min(opens[idx], dc, dl)
            closes[idx] = dc
            vols[idx] = day_vol

    df = pd.DataFrame(
        {"Open": opens, "High": highs, "Low": lows, "Close": closes, "Volume": vols},
        index=dates,
    )

    if append_partial_next_week > 0:
        # Append Mon..Wed of the FOLLOWING incomplete week
        next_days = pd.bdate_range(start=end_ts + pd.Timedelta(days=1), periods=append_partial_next_week)
        last_c = float(df["Close"].iloc[-1])
        part = pd.DataFrame(
            {
                "Open": [last_c] * len(next_days),
                "High": [last_c * 1.01] * len(next_days),
                "Low": [last_c * 0.99] * len(next_days),
                "Close": [last_c * 1.005] * len(next_days),
                "Volume": [300_000.0] * len(next_days),
            },
            index=next_days,
        )
        df = pd.concat([df, part])

    return df


def _make_pr(sym: str, df: pd.DataFrame) -> PipelineResult:
    return PipelineResult(
        symbol=sym,
        trace_id=f"test-{sym}",
        passed_gates=True,
        composite_score=0.8,
        selected=False,
        rank=None,
        stage_results={},
        pick_payload=None,
        ohlcv=df,
        snapshot={"company": f"{sym} Ltd", "sector": "Industrials"},
    )


class TestWeeklyAccumulation(unittest.TestCase):

    def test_completed_weeks_drops_midweek_partial_bar(self) -> None:
        # Friday 2026-12-18 + 2 partial sessions (Mon Dec 21, Tue Dec 22)
        df = _make_weekly_breakout_daily_df(end_date="2026-12-18", append_partial_next_week=2)

        # Evaluated on Tuesday 2026-12-22: must drop the partial week ending 2026-12-25!
        w_tue, in_prog_tue = WA.to_completed_weeks(df, "2026-12-22")
        self.assertIsNotNone(w_tue)
        self.assertTrue(in_prog_tue)
        self.assertEqual(w_tue.index[-1].strftime("%Y-%m-%d"), "2026-12-18")

        # Evaluated on Saturday 2026-12-19 (weekend refresh): Friday 2026-12-18 IS completed
        w_sat, in_prog_sat = WA.to_completed_weeks(df, "2026-12-19")
        self.assertIsNotNone(w_sat)
        self.assertFalse(in_prog_sat)
        self.assertEqual(w_sat.index[-1].strftime("%Y-%m-%d"), "2026-12-18")

    def test_self_excluding_benchmarks(self) -> None:
        # Construct 60 weeks where weeks 0..58 have vol=100 and week 59 has vol=1000
        idx = pd.date_range("2025-01-03", periods=60, freq="W-FRI")
        s = pd.Series([100.0] * 59 + [1000.0], index=idx)
        pct = WA._prior_pctile(s, window=52, min_periods=20)
        # Strictly prior 52 values are all 100 <= 1000 -> exactly 100.0%
        self.assertAlmostEqual(float(pct.iloc[-1]), 100.0, places=5)

        # Now test with week 59 strictly BELOW all prior values -> 0.0% (if self-included it would be 1/53 > 0!)
        s2 = pd.Series([100.0] * 59 + [50.0], index=idx)
        pct2 = WA._prior_pctile(s2, window=52, min_periods=20)
        self.assertAlmostEqual(float(pct2.iloc[-1]), 0.0, places=5)

    def test_weekly_buy_pocket_pivot_toggle_and_no_12pct_cap(self) -> None:
        # 1. Clean W-A + Weekly PP breakout
        df_pp = _make_weekly_breakout_daily_df(breakout_week=True, pocket_pivot=True)
        w, _ = WA.to_completed_weeks(df_pp, "2026-12-18")
        wf = WA.compute_weekly_features(w)
        last = wf.iloc[-1]
        self.assertTrue(WA.check_weekly_buy(last, use_pocket_pivot=True))
        self.assertTrue(WA.check_weekly_buy(last, use_pocket_pivot=False))

        # 2. Fast breakout > +12% on the week (no fixed +12% cap should block it!)
        df_fast = _make_weekly_breakout_daily_df(breakout_week=True, pocket_pivot=True, big_breakout_pct=True)
        w_f, _ = WA.to_completed_weeks(df_fast, "2026-12-18")
        wf_f = WA.compute_weekly_features(w_f)
        last_f = wf_f.iloc[-1]
        self.assertGreater(float(last_f["w_ret"]), 12.0)
        self.assertTrue(WA.check_weekly_buy(last_f, use_pocket_pivot=True))

        # 3. Non-pocket-pivot breakout (prior red week vol > breakout week vol)
        df_nopp = _make_weekly_breakout_daily_df(breakout_week=True, pocket_pivot=False)
        w_n, _ = WA.to_completed_weeks(df_nopp, "2026-12-18")
        wf_n = WA.compute_weekly_features(w_n)
        last_n = wf_n.iloc[-1]
        self.assertTrue(WA.check_weekly_buy(last_n, use_pocket_pivot=False))
        self.assertFalse(WA.check_weekly_buy(last_n, use_pocket_pivot=True))

        # 4. Coiled below 13w ceiling -> Weekly Watchlist, NOT BUY
        df_coil = _make_weekly_breakout_daily_df(breakout_week=False)
        w_c, _ = WA.to_completed_weeks(df_coil, "2026-12-18")
        wf_c = WA.compute_weekly_features(w_c)
        self.assertFalse(WA.check_weekly_buy(wf_c.iloc[-1]))
        self.assertTrue(WA.check_weekly_watch(wf_c.iloc[-1]))

    def test_stage4_e3_and_legacy_e2_two_tier_exit_alerts(self) -> None:
        # Tier 0: Intact breakout
        df_ok = _make_weekly_breakout_daily_df(breakout_week=True)
        w0, _ = WA.to_completed_weeks(df_ok, "2026-12-18")
        wf0 = WA.compute_weekly_features(w0)
        a0 = WA.evaluate_weekly_exit_alert(wf0, floor_px=120.0)
        self.assertEqual(a0["tier"], "intact")

        # Default Stage-4 E3 mode: 1-2 weak weeks below 10w MA (still > 30w MA) stay AMBER
        # so multi-month leaders survive routine index pullbacks!
        df_w1 = _make_weekly_breakout_daily_df(breakout_week=True, append_weak_weeks_below_10w=1)
        w1, _ = WA.to_completed_weeks(df_w1)
        wf1 = WA.compute_weekly_features(w1)
        a1 = WA.evaluate_weekly_exit_alert(wf1, floor_px=100.0)
        self.assertEqual(a1["tier"], "weakening")
        self.assertEqual(a1["reason"], "weak_below_10wMA")

        df_w2 = _make_weekly_breakout_daily_df(breakout_week=True, append_weak_weeks_below_10w=2)
        w2, _ = WA.to_completed_weeks(df_w2)
        wf2 = WA.compute_weekly_features(w2)
        a2 = WA.evaluate_weekly_exit_alert(wf2, floor_px=100.0)
        self.assertEqual(a2["tier"], "weakening")
        self.assertIn(a2["reason"], ("weak_below_10wMA", "1w_test_30wMA"))

        # Explicitly verify 2 consecutive weak weeks < 10w MA while strictly ABOVE 30w MA stay AMBER
        wf_b10 = wf2.copy()
        wf_b10.iloc[-2:, wf_b10.columns.get_loc("Close")] = float(wf_b10["ma30"].iloc[-1]) + 1.5
        a_b10 = WA.evaluate_weekly_exit_alert(wf_b10, floor_px=100.0)
        self.assertEqual(a_b10["tier"], "weakening")
        self.assertEqual(a_b10["reason"], "weak_below_10wMA")
        self.assertGreaterEqual(a_b10["weak_below_10w_streak"], 2)

        # Single week crash below 30w MA -> AMBER (1w_test_30wMA), NOT panic red yet
        df_30 = _make_weekly_breakout_daily_df(breakout_week=True, crash_below_30w=True)
        w30, _ = WA.to_completed_weeks(df_30)
        wf30 = WA.compute_weekly_features(w30)
        a30 = WA.evaluate_weekly_exit_alert(wf30, floor_px=90.0)
        self.assertEqual(a30["tier"], "weakening")
        self.assertEqual(a30["reason"], "1w_test_30wMA")

        # 2 weeks below 30w MA with MA30 rolling over -> RED stage4_30w_rollover
        wf_s4 = wf0.copy()
        ma30_val = float(wf_s4["ma30"].iloc[-1])
        wf_s4.iloc[-2:, wf_s4.columns.get_loc("Close")] = ma30_val * 0.96
        wf_s4.iloc[-1, wf_s4.columns.get_loc("ma30_sl")] = -0.4
        a_s4 = WA.evaluate_weekly_exit_alert(wf_s4)
        self.assertEqual(a_s4["tier"], "exit_alert")
        self.assertEqual(a_s4["reason"], "stage4_30w_rollover")

        # 2 weeks deep below 30w MA (< 0.94 * MA30) with negative CMF -> RED 2w_deep_below_30w
        wf_deep = wf0.copy()
        wf_deep.iloc[-2:, wf_deep.columns.get_loc("Close")] = ma30_val * 0.91
        wf_deep.iloc[-1, wf_deep.columns.get_loc("ma30_sl")] = 1.2
        wf_deep.iloc[-1, wf_deep.columns.get_loc("cmf_10w")] = -0.05
        a_deep = WA.evaluate_weekly_exit_alert(wf_deep)
        self.assertEqual(a_deep["tier"], "exit_alert")
        self.assertEqual(a_deep["reason"], "2w_deep_below_30w")

        # Stage-3 distribution: >=3 dist weeks in 6w below 10w MA with CMF<0 & OBV20<0
        wf_d3 = wf0.copy()
        wf_d3.iloc[-1, wf_d3.columns.get_loc("Close")] = float(wf_d3["ma10"].iloc[-1]) * 0.98
        wf_d3.iloc[-1, wf_d3.columns.get_loc("dist_weeks_6w")] = 3
        wf_d3.iloc[-1, wf_d3.columns.get_loc("cmf_10w")] = -0.04
        wf_d3.iloc[-1, wf_d3.columns.get_loc("obv_sl_20w")] = -2.0
        a_d3 = WA.evaluate_weekly_exit_alert(wf_d3)
        self.assertEqual(a_d3["tier"], "exit_alert")
        self.assertEqual(a_d3["reason"], "stage3_dist_dump")

        # Kill switch STOCKYA_STAGE4_POSITIONAL_EXIT=0 restores exact legacy E2 behavior
        with patch.dict(os.environ, {"STOCKYA_STAGE4_POSITIONAL_EXIT": "0"}):
            e2_1 = WA.evaluate_weekly_exit_alert(wf1, floor_px=100.0)
            self.assertEqual(e2_1["tier"], "weakening")
            self.assertEqual(e2_1["reason"], "1w_weak_below_10wMA")

            e2_2 = WA.evaluate_weekly_exit_alert(wf2, floor_px=100.0)
            self.assertEqual(e2_2["tier"], "exit_alert")
            self.assertEqual(e2_2["reason"], "2w_vol_weak_below_10wMA")

            e2_30 = WA.evaluate_weekly_exit_alert(wf30, floor_px=90.0)
            self.assertEqual(e2_30["tier"], "exit_alert")
            self.assertEqual(e2_30["reason"], "lost_30wMA_floor")

            e2_fl = WA.evaluate_weekly_exit_alert(wf0, floor_px=140.0)
            self.assertEqual(e2_fl["tier"], "exit_alert")
            self.assertEqual(e2_fl["reason"], "floor_broken")

    def test_weekly_base_floor_guard_and_read_only_rs_metrics(self) -> None:
        df_pp = _make_weekly_breakout_daily_df(breakout_week=True, pocket_pivot=True)
        w, _ = WA.to_completed_weeks(df_pp, "2026-12-18")
        # Construct synthetic flat index close so stock RS-13w & RS-26w are cleanly positive
        idx_close = pd.Series(100.0, index=df_pp.index)
        wf = WA.compute_weekly_features(w, index_close=idx_close)
        last = wf.iloc[-1].copy()
        self.assertTrue(WA.check_weekly_buy(last, use_pocket_pivot=True))

        m = WA.build_weekly_metrics(last)
        self.assertIsNotNone(m["base12_depth_pct"])
        self.assertIsNotNone(m["wks_above_ma30_8"])
        self.assertIsNotNone(m["rs_13w"])
        self.assertIsNotNone(m["rs_26w"])

        # Ragged base (< 6 of prior 8 weeks >= 30w MA) is blocked by default
        ragged = last.copy()
        ragged["wks_above_ma30_8"] = 4.0
        self.assertFalse(WA.check_weekly_buy(ragged, use_pocket_pivot=True))

        # Kill switch disables base floor guard cleanly
        with patch.dict(os.environ, {"STOCKYA_WEEKLY_BASE_FLOOR_GUARD": "0"}):
            self.assertTrue(WA.check_weekly_buy(ragged, use_pocket_pivot=True))

    def test_volume_weighted_weekly_delivery_display_only_no_veto(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            # Prior week (ending 2026-12-11): 50,000 / 100,000 = 50.0%
            (d / "delivery_2026-12-10.csv").write_text(
                "Record Type,Sr No,Name of Security,Series,Quantity Traded,Deliverable Quantity,Pct\n"
                "20,1,TESTCO,EQ,100000,50000,50.00\n",
                encoding="utf-8",
            )
            # Target week (ending 2026-12-18):
            #   Mon: 10,000 traded, 8,000 deliverable (80%)
            #   Tue: 90,000 traded, 36,000 deliverable (40%)
            # Volume-weighted = 44,000 / 100,000 = 44.0% (NOT unweighted average 60.0%!)
            (d / "delivery_2026-12-14.csv").write_text(
                "Record Type,Sr No,Name of Security,Series,Quantity Traded,Deliverable Quantity,Pct\n"
                "20,1,TESTCO,EQ,10000,8000,80.00\n",
                encoding="utf-8",
            )
            (d / "delivery_2026-12-15.csv").write_text(
                "Record Type,Sr No,Name of Security,Series,Quantity Traded,Deliverable Quantity,Pct\n"
                "20,1,TESTCO,EQ,90000,36000,40.00\n",
                encoding="utf-8",
            )
            with patch.object(DL, "_DELIVERY_DIR", d):
                ratios = DL.all_weekly_delivery_ratios(as_of_week_ending="2026-12-18")

            self.assertIn("TESTCO.NS", ratios)
            rec = ratios["TESTCO.NS"]
            self.assertAlmostEqual(rec["weekly_delivery_pct"], 44.0, places=1)
            self.assertAlmostEqual(rec["prior_median_pct"], 50.0, places=1)
            self.assertEqual(rec["sessions"], 2)
            self.assertEqual(rec["deliverable_qty"], 44000)
            self.assertEqual(rec["traded_qty"], 100000)

            # Confirm even low weekly delivery (18%) is shown in drawer and NEVER vetoes BUY
            df_buy = _make_weekly_breakout_daily_df(end_date="2026-12-18", breakout_week=True)
            state_path = d / "weekly_state.json"
            snap = WA.update_weekly_from_run(
                today_iso="2026-12-18",
                results=[_make_pr("TESTCO.NS", df_buy)],
                weekly_delivery_lookup={
                    "TESTCO.NS": {"weekly_delivery_pct": 18.5, "prior_median_pct": 42.0, "sessions": 5}
                },
                state_path=state_path,
                persist=True,
            )
            self.assertEqual(snap["stats"]["active_buys_total"], 1)
            row = snap["active_buys"][0]
            self.assertEqual(row["metrics"]["weekly_delivery_pct"], 18.5)
            self.assertEqual(row["metrics"]["weekly_delivery_prior_med"], 42.0)

    def test_persistent_state_idempotency_exit_archive_and_dto(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / "weekly_state.json"
            df_buy = _make_weekly_breakout_daily_df(
                end_date="2026-12-18", breakout_week=True, append_partial_next_week=2
            )

            # Run 1: Friday 2026-12-18 -> fires Weekly BUY
            snap1 = WA.update_weekly_from_run(
                today_iso="2026-12-18",
                results=[_make_pr("ALPHA.NS", df_buy)],
                weekly_delivery_lookup={},
                state_path=state_path,
                persist=True,
            )
            self.assertEqual(snap1["completed_week_ending"], "2026-12-18")
            self.assertFalse(snap1["current_week_in_progress"])
            self.assertEqual(snap1["stats"]["active_buys_total"], 1)
            self.assertEqual(snap1["active_buys"][0]["weeks_active"], 0)
            self.assertEqual(snap1["max_hold_weeks"], WA.WEEKLY_MAX_HOLD_WEEKS)
            self.assertEqual(snap1["exit_model"], "stage4_e3")
            self.assertIn("review_zone_25", snap1["active_buys"][0])
            self.assertIn("review_zone_50", snap1["active_buys"][0])

            # Run 2: Mid-week Tuesday 2026-12-22 -> partial week dropped, idempotent!
            snap2 = WA.update_weekly_from_run(
                today_iso="2026-12-22",
                results=[_make_pr("ALPHA.NS", df_buy)],
                weekly_delivery_lookup={},
                state_path=state_path,
                persist=True,
            )
            self.assertTrue(snap2["current_week_in_progress"])
            self.assertEqual(snap2["completed_week_ending"], "2026-12-18")
            self.assertEqual(snap2["active_buys"][0]["weeks_active"], 0)

            # Run 3: Two weak weeks < 10w MA (still > 30w MA) -> Stage-4 E3 keeps it AMBER weakening!
            df_w2 = _make_weekly_breakout_daily_df(
                end_date="2027-01-01", breakout_week=True, append_weak_weeks_below_10w=2
            )
            snap3 = WA.update_weekly_from_run(
                today_iso="2027-01-01",
                results=[_make_pr("ALPHA.NS", df_w2)],
                weekly_delivery_lookup={},
                state_path=state_path,
                persist=True,
            )
            self.assertEqual(snap3["stats"]["weakening_count"], 1)
            self.assertEqual(snap3["stats"]["exit_alert_count"], 0)
            self.assertEqual(snap3["active_buys"][0]["alert"]["tier"], "weakening")

            # Run 4 & 5: Deep Stage-4 breakdown (< 0.94 * 30w MA for 2w with negative CMF) ->
            # RED exit_alert stays visible on the first week it fires, then archives on the next!
            df_s4_1 = df_w2.copy()
            # Append 2 deep Stage-4 crash weeks ending 2027-01-15
            crash_days = pd.bdate_range(start="2027-01-04", periods=10)
            crash_df = pd.DataFrame(
                {
                    "Open": [108.0] * 10,
                    "High": [109.0] * 10,
                    "Low": [100.0] * 10,
                    "Close": [101.0] * 10,
                    "Volume": [1_500_000.0] * 10,
                },
                index=crash_days,
            )
            df_s4_1 = pd.concat([df_s4_1, crash_df])
            snap4 = WA.update_weekly_from_run(
                today_iso="2027-01-15",
                results=[_make_pr("ALPHA.NS", df_s4_1)],
                weekly_delivery_lookup={},
                state_path=state_path,
                persist=True,
            )
            self.assertEqual(snap4["stats"]["exit_alert_count"], 1)
            self.assertEqual(snap4["active_buys"][0]["alert"]["tier"], "exit_alert")
            self.assertEqual(snap4["active_buys"][0]["exit_alert_week"], "2027-01-15")
            # Fix #2: exit_alert row must NOT keep SAFE ENTRY badge!
            self.assertEqual(snap4["active_buys"][0]["entry_status"], "review")
            alert_week_close = snap4["active_buys"][0]["current_price"]

            # Following week still broken at a DIFFERENT close (99.0) -> archives cleanly
            # using Week N's consistent date AND Week N's alert close price (NOT Week N+1's 99.0!)
            more_crash = pd.DataFrame(
                {
                    "Open": [99.0] * 5,
                    "High": [100.0] * 5,
                    "Low": [97.0] * 5,
                    "Close": [99.0] * 5,
                    "Volume": [1_500_000.0] * 5,
                },
                index=pd.bdate_range(start="2027-01-18", periods=5),
            )
            df_s4_2 = pd.concat([df_s4_1, more_crash])
            snap5 = WA.update_weekly_from_run(
                today_iso="2027-01-22",
                results=[_make_pr("ALPHA.NS", df_s4_2)],
                weekly_delivery_lookup={},
                state_path=state_path,
                persist=True,
            )
            self.assertEqual(snap5["stats"]["active_buys_total"], 0)
            self.assertEqual(len(snap5["recent_exits"]), 1)
            self.assertEqual(snap5["recent_exits"][0]["symbol"], "ALPHA.NS")
            self.assertEqual(snap5["recent_exits"][0]["exit_week"], "2027-01-15")
            self.assertEqual(snap5["recent_exits"][0]["exit_price"], alert_week_close)

            # Fix #2: Missing/stale Weekly Active BUY must downgrade from SAFE ENTRY -> STALE
            st_stale = Path(td) / "weekly_stale.json"
            WA.save_weekly_state({
                "schema_version": 1,
                "last_completed_week": "2026-12-18",
                "active_buys": {
                    "MISSING.NS": {
                        "symbol": "MISSING.NS",
                        "promoted_week": "2026-12-11",
                        "trigger_price": 100.0,
                        "current_price": 102.0,
                        "pct_from_trigger": 2.0,
                        "weeks_active": 1,
                        "support_floor": 94.0,
                        "entry_status": "safe_entry",
                        "alert": {"tier": "intact"},
                        "last_week_ending": "2026-12-18",
                    }
                },
                "cooldowns": {},
                "recent_exits": [],
            }, st_stale)
            df_other = _make_weekly_breakout_daily_df(end_date="2026-12-25", breakout_week=False)
            snap_stale = WA.update_weekly_from_run(
                today_iso="2026-12-25",
                results=[_make_pr("OTHER.NS", df_other)],
                weekly_delivery_lookup={},
                state_path=st_stale,
                persist=True,
            )
            self.assertEqual(snap_stale["stats"]["safe_entry_count"], 0)
            self.assertEqual(snap_stale["stats"]["stale_count"], 1)
            stale_row = [b for b in snap_stale["active_buys"] if b["symbol"] == "MISSING.NS"][0]
            self.assertEqual(stale_row["entry_status"], "stale")
            self.assertTrue(stale_row["stale"])

            # Direct classification check for deep drawdown & weakening
            self.assertEqual(WA.classify_weekly_entry_status(2.0, "intact"), "safe_entry")
            self.assertEqual(WA.classify_weekly_entry_status(6.0, "intact"), "missed_early_entry")
            self.assertEqual(WA.classify_weekly_entry_status(-8.0, "intact"), "review")
            self.assertEqual(WA.classify_weekly_entry_status(1.0, "weakening"), "review")
            self.assertEqual(WA.classify_weekly_entry_status(1.0, "intact", is_stale=True), "stale")

            # Fix #2: Running on a Friday (2026-12-18) when daily OHLCV only reaches
            # Thursday (2026-12-17) MUST drop the partial Mon-Thu week and NEVER issue
            # a Friday SAFE ENTRY BUY from Thursday's bar!
            df_fri_full = _make_weekly_breakout_daily_df(end_date="2026-12-18", breakout_week=True)
            df_thu_only = df_fri_full.loc[df_fri_full.index <= pd.Timestamp("2026-12-17")]
            w_fri_missing, in_prog_fri = WA.to_completed_weeks(df_thu_only, as_of_iso="2026-12-18")
            self.assertTrue(in_prog_fri)
            self.assertIsNotNone(w_fri_missing)
            self.assertEqual(w_fri_missing.index[-1].strftime("%Y-%m-%d"), "2026-12-11")

            st_fri = Path(td) / "weekly_fri_partial.json"
            snap_fri_partial = WA.update_weekly_from_run(
                today_iso="2026-12-18",
                results=[_make_pr("PARTIAL.NS", df_thu_only)],
                weekly_delivery_lookup={},
                state_path=st_fri,
                persist=True,
            )
            self.assertTrue(snap_fri_partial["current_week_in_progress"])
            self.assertEqual(snap_fri_partial["completed_week_ending"], "2026-12-11")
            self.assertEqual(snap_fri_partial["stats"]["active_buys_total"], 0)

            # Once calendar moves past Friday (e.g. Monday 2026-12-21 after a Friday
            # NSE holiday), that completed 4-day Mon-Thu holiday week IS retained!
            w_hol, in_prog_hol = WA.to_completed_weeks(df_thu_only, as_of_iso="2026-12-21")
            self.assertFalse(in_prog_hol)
            self.assertEqual(w_hol.index[-1].strftime("%Y-%m-%d"), "2026-12-18")

            # Validate Pydantic PicksResponse DTO accepts weekly_accumulation cleanly
            dto = PicksResponse(
                date="2026-12-22",
                generated_at="2026-12-22T18:00:00+05:30",
                regime={
                    "passed": True,
                    "summary": "Nifty > 50d MA",
                    "nifty_close": 24000.0,
                    "ma50": 23500.0,
                },
                picks=[],
                weekly_accumulation=snap2,
            )
            self.assertIsNotNone(dto.weekly_accumulation)
            self.assertEqual(dto.weekly_accumulation["stats"]["active_buys_total"], 1)

            # Kill switch check
            with patch.dict(os.environ, {"STOCKYA_WEEKLY_ENGINE": "0"}):
                self.assertFalse(WA.enabled())

    def test_monday_scan_blocks_incomplete_friday_missing_bar_when_universe_traded_friday(self) -> None:
        """Regression #1: Friday's scan skips a ticker missing Friday's bar.
        Monday's scan must STILL block that ticker from promoting off Thursday's
        close when another ticker has valid Friday data (and must still accept
        a genuine market-wide Friday holiday week)."""
        with tempfile.TemporaryDirectory() as td:
            # Ticker A (VALID.NS): complete Mon-Fri ending Fri 2026-12-18 (non-breakout) + Mon 2026-12-21
            df_valid = _make_weekly_breakout_daily_df(
                end_date="2026-12-18", breakout_week=False, append_partial_next_week=1
            )
            # Ticker B (MISSFRI.NS): breakout week ending Fri 2026-12-18, but DROP Fri 2026-12-18!
            df_br_full = _make_weekly_breakout_daily_df(end_date="2026-12-18", breakout_week=True)
            df_miss_fri_thu = df_br_full.loc[df_br_full.index != pd.Timestamp("2026-12-18")]
            # Also variant where Monday 2026-12-21 arrived, while Friday 2026-12-18 is STILL missing
            mon_row = df_br_full.iloc[-1:].copy()
            mon_row.index = pd.DatetimeIndex([pd.Timestamp("2026-12-21")])
            df_miss_fri_with_mon = pd.concat([df_miss_fri_thu, mon_row])

            st_path = Path(td) / "wk_mon.json"
            # 1) Friday scan (2026-12-18): VALID has Friday, MISSFRI stops at Thu -> 0 BUYs
            snap_fri = WA.update_weekly_from_run(
                today_iso="2026-12-18",
                results=[_make_pr("VALID.NS", df_valid), _make_pr("MISSFRI.NS", df_miss_fri_thu)],
                weekly_delivery_lookup={},
                state_path=st_path,
                persist=True,
            )
            self.assertEqual(snap_fri["completed_week_ending"], "2026-12-18")
            self.assertEqual(snap_fri["stats"]["active_buys_total"], 0)

            # 2) Monday scan (2026-12-21) with MISSFRI STILL stuck at Thu -> MUST NOT promote!
            snap_mon1 = WA.update_weekly_from_run(
                today_iso="2026-12-21",
                results=[_make_pr("VALID.NS", df_valid), _make_pr("MISSFRI.NS", df_miss_fri_thu)],
                weekly_delivery_lookup={},
                state_path=st_path,
                persist=True,
            )
            self.assertEqual(snap_mon1["stats"]["active_buys_total"], 0)

            # 3) Monday scan (2026-12-21) with MISSFRI having Mon 12-21 bar but still missing Fri 12-18 -> MUST NOT promote!
            snap_mon2 = WA.update_weekly_from_run(
                today_iso="2026-12-21",
                results=[_make_pr("VALID.NS", df_valid), _make_pr("MISSFRI.NS", df_miss_fri_with_mon)],
                weekly_delivery_lookup={},
                state_path=st_path,
                persist=True,
            )
            self.assertEqual(snap_mon2["stats"]["active_buys_total"], 0)

            # 4) Contrast: genuine Friday NSE holiday (NEITHER ticker has Fri 2026-12-18;
            #    both have Mon-Thu 4 sessions) -> Monday scan legitimately promotes!
            df_valid_hol = df_valid.loc[df_valid.index != pd.Timestamp("2026-12-18")]
            st_hol = Path(td) / "wk_hol.json"
            snap_hol = WA.update_weekly_from_run(
                today_iso="2026-12-21",
                results=[_make_pr("VALID.NS", df_valid_hol), _make_pr("HOLBR.NS", df_miss_fri_thu)],
                weekly_delivery_lookup={},
                state_path=st_hol,
                persist=True,
            )
            self.assertEqual(snap_hol["completed_week_ending"], "2026-12-18")
            self.assertEqual(snap_hol["stats"]["active_buys_total"], 1)
            self.assertEqual(snap_hol["active_buys"][0]["symbol"], "HOLBR.NS")


if __name__ == "__main__":
    unittest.main()
