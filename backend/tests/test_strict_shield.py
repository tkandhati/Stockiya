"""Unit tests for the Opt-in Strict Distribution & Unusual-Volume Shield (Rules 1-3).

Covers:
  - Default-OFF invariance (frozen 2026-12-25 baseline untouched when unset or 0)
  - Master switch (STOCKYA_STRICT_DIST_SHIELD) + per-rule ablation overrides
  - Rule 1: green intraday trigger (Close >= Open) & blocking vol_regime=='distributing'
            (Daily QUALIFY/PROMOTE + Weekly Friday Close >= Monday Open & 10w buy share)
  - Rule 2: 5-session acute dump & churning-stall memory in [DV] (live + replay sync)
            + Weekly dist_weeks_6w <= 1 at BUY entry
  - Rule 3: Daily self-normalized unusual volume (vol_ratio_50 >= 1.50x & vol_pctile120 >= 80)

No network. Pure deterministic tests.
Run: backend\\.venv\\Scripts\\python.exe -m unittest backend.tests.test_strict_shield -v
"""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from backend import accumulation_watchlist as WL
from backend import strict_shield as SS
from backend import weekly_accumulation as WA
from backend.indicators import prior_value_percentile_arrays
from backend.pipeline import PipelineContext
from backend.stages import distribution_veto as DV
from backend.tests.test_accumulation_watchlist import _make_early_base_df
from backend.tests.test_weekly_accumulation import _make_weekly_breakout_daily_df


_CLEAR_SHIELD_ENV = {
    "STOCKYA_STRICT_DIST_SHIELD": "",
    "STOCKYA_SHIELD_INTRADAY": "",
    "STOCKYA_SHIELD_DUMP_MEMORY": "",
    "STOCKYA_SHIELD_UNUSUAL_VOL": "",
}


class TestStrictShieldEnvSwitches(unittest.TestCase):
    def test_defaults_off_and_ablation_overrides(self) -> None:
        with patch.dict(os.environ, _CLEAR_SHIELD_ENV, clear=False):
            self.assertFalse(SS.shield_enabled())
            self.assertFalse(SS.intraday_guard_enabled())
            self.assertFalse(SS.dump_memory_enabled())
            self.assertFalse(SS.unusual_vol_enabled())

        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_STRICT_DIST_SHIELD": "1"}):
            self.assertTrue(SS.shield_enabled())
            self.assertTrue(SS.intraday_guard_enabled())
            self.assertTrue(SS.dump_memory_enabled())
            self.assertTrue(SS.unusual_vol_enabled())

        # Individual override takes precedence over master switch
        with patch.dict(
            os.environ,
            {
                **_CLEAR_SHIELD_ENV,
                "STOCKYA_STRICT_DIST_SHIELD": "1",
                "STOCKYA_SHIELD_UNUSUAL_VOL": "0",
            },
        ):
            self.assertTrue(SS.intraday_guard_enabled())
            self.assertTrue(SS.dump_memory_enabled())
            self.assertFalse(SS.unusual_vol_enabled())

        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_SHIELD_INTRADAY": "1"}):
            self.assertFalse(SS.shield_enabled())
            self.assertTrue(SS.intraday_guard_enabled())
            self.assertFalse(SS.dump_memory_enabled())
            self.assertFalse(SS.unusual_vol_enabled())


class TestPriorPercentileHelper(unittest.TestCase):
    def test_strictly_self_excluding_and_scale_invariant(self) -> None:
        arr_high = np.array([100.0] * 120 + [500.0])
        arr_low = np.array([100.0] * 120 + [50.0])
        self.assertAlmostEqual(prior_value_percentile_arrays(arr_high, window=120), 100.0, places=5)
        self.assertAlmostEqual(prior_value_percentile_arrays(arr_low, window=120), 0.0, places=5)
        self.assertAlmostEqual(
            prior_value_percentile_arrays(arr_high * 1000.0, window=120), 100.0, places=5
        )


class TestRule1IntradayGuard(unittest.TestCase):
    def test_daily_blocks_gap_up_red_intraday_fade_trigger(self) -> None:
        """Breakout bar closes > PrevClose and in upper 40% (ut_ratio >= 0.60),
        yet Open gapped above Close (red intraday fade) -> blocked by Rule 1."""
        df = _make_early_base_df(breakout_last_bar=True)
        # Craft a red intraday gap-up candle with ut_ratio >= 0.67:
        # prior_hi ~ 109.5, Close = 111.7, Low = 109.0, High = 113.0, Open = 112.5 (> Close!)
        c_last = float(df["Close"].iloc[-1])
        df.iloc[-1, df.columns.get_loc("Low")] = c_last - 2.5
        df.iloc[-1, df.columns.get_loc("High")] = c_last + 1.0
        df.iloc[-1, df.columns.get_loc("Open")] = c_last + 0.6

        entry = {
            "days_watched": 12,
            "support_floor": float(df["Low"].iloc[-21:-1].min()),
            "mf_bad_streak": 0,
            "delivery_weak_streak": 0,
        }

        with patch.dict(os.environ, _CLEAR_SHIELD_ENV):
            snap_off = WL.compute_bar_snapshot(df)
            self.assertEqual(WL.check_promotion_trigger(entry, snap_off), "breakout")

        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_SHIELD_INTRADAY": "1"}):
            snap_on = WL.compute_bar_snapshot(df)
            self.assertIsNone(WL.check_promotion_trigger(entry, snap_on))

    def test_daily_blocks_distributing_20d_vol_regime_at_qualify_and_promote(self) -> None:
        """20d Open->Close gap-up fades read 'distributing' even with green OBV."""
        df = _make_early_base_df(breakout_last_bar=True)
        # Shift trailing 20 opens above closes while keeping high/low/close intact
        # (so Close-to-Close OBV & CMF stay identical, only Open->Close flips bearish)
        df = df.copy()
        tail_idx = df.index[-20:]
        df.loc[tail_idx, "Open"] = df.loc[tail_idx, "Close"] * 1.005
        df.loc[tail_idx, "High"] = np.maximum(df.loc[tail_idx, "High"], df.loc[tail_idx, "Open"])
        # Make trigger bar itself green intraday so only vol_regime=='distributing' is tested
        df.iloc[-1, df.columns.get_loc("Open")] = float(df["Close"].iloc[-1]) * 0.998

        base_df = df.iloc[:-1]
        entry = {
            "days_watched": 12,
            "support_floor": float(df["Low"].iloc[-21:-1].min()),
            "mf_bad_streak": 0,
            "delivery_weak_streak": 0,
        }

        with patch.dict(os.environ, _CLEAR_SHIELD_ENV):
            base_snap_off = WL.compute_bar_snapshot(base_df)
            self.assertEqual(base_snap_off["vol_regime"], "distributing")
            self.assertTrue(WL.qualifies_for_watchlist(base_snap_off))
            brk_snap_off = WL.compute_bar_snapshot(df)
            self.assertEqual(brk_snap_off["vol_regime"], "distributing")
            self.assertEqual(WL.check_promotion_trigger(entry, brk_snap_off), "breakout")

        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_SHIELD_INTRADAY": "1"}):
            base_snap_on = WL.compute_bar_snapshot(base_df)
            self.assertFalse(WL.qualifies_for_watchlist(base_snap_on))
            brk_snap_on = WL.compute_bar_snapshot(df)
            self.assertIsNone(WL.check_promotion_trigger(entry, brk_snap_on))

    def test_weekly_rule1_blocks_monday_gap_up_fade_and_weak_10w_buy_share(self) -> None:
        df = _make_weekly_breakout_daily_df(breakout_week=True, pocket_pivot=True)
        w, _ = WA.to_completed_weeks(df, "2026-12-18")
        wf = WA.compute_weekly_features(w)
        clean_row = wf.iloc[-1].copy()

        # Clean green breakout week passes both OFF and ON
        with patch.dict(os.environ, _CLEAR_SHIELD_ENV):
            self.assertTrue(WA.check_weekly_buy(clean_row, use_pocket_pivot=True))
        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_SHIELD_INTRADAY": "1"}):
            self.assertTrue(WA.check_weekly_buy(clean_row, use_pocket_pivot=True))

        # Monday gapped above Friday's close (Open > Close) -> blocked by Rule 1
        fade_row = clean_row.copy()
        fade_row["Open"] = float(fade_row["Close"]) + 1.0
        with patch.dict(os.environ, _CLEAR_SHIELD_ENV):
            self.assertTrue(WA.check_weekly_buy(fade_row, use_pocket_pivot=True))
        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_SHIELD_INTRADAY": "1"}):
            self.assertFalse(WA.check_weekly_buy(fade_row, use_pocket_pivot=True))

        # 10w Mon->Fri buy volume share <= 45% -> blocked by Rule 1
        weak_share_row = clean_row.copy()
        weak_share_row["w_buy_share_10w"] = 42.0
        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_SHIELD_INTRADAY": "1"}):
            self.assertFalse(WA.check_weekly_buy(weak_share_row, use_pocket_pivot=True))


class TestRule2DumpMemoryAndChurn(unittest.TestCase):
    def _clean_ohlcv(self, n: int = 80) -> pd.DataFrame:
        idx = pd.date_range("2025-01-01", periods=n, freq="B")
        c = np.linspace(100.0, 110.0, n)
        o = c - 0.3
        h = c + 0.5
        l = c - 0.6
        # Slight alternating volume so MAD > 0 cleanly
        v = np.where(np.arange(n) % 2 == 0, 1_000_000.0, 1_100_000.0)
        return pd.DataFrame({"Open": o, "High": h, "Low": l, "Close": c, "Volume": v}, index=idx)

    def test_dv_remembers_recent_weak_close_spike_within_5_sessions(self) -> None:
        df = self._clean_ohlcv(90)
        # Inject an acute institutional dump spike 2 sessions ago (t-2)
        k = len(df) - 3
        df.iloc[k, df.columns.get_loc("Open")] = 112.0
        df.iloc[k, df.columns.get_loc("High")] = 112.5
        df.iloc[k, df.columns.get_loc("Low")] = 107.0
        df.iloc[k, df.columns.get_loc("Close")] = 107.3  # bottom third, red bar
        df.iloc[k, df.columns.get_loc("Volume")] = 3_500_000.0  # z >> 2.0

        ctx = PipelineContext(symbol="DUMP.NS", trace_id="t1", today_iso="2026-12-29", ohlcv=df)

        with patch.dict(os.environ, _CLEAR_SHIELD_ENV):
            res_off = DV.run(ctx)
            self.assertTrue(res_off.passed)
            self.assertTrue(WL._causal_dv_ok(df))

        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_SHIELD_DUMP_MEMORY": "1"}):
            res_on = DV.run(ctx)
            self.assertFalse(res_on.passed)
            self.assertIn("recent_weak_close_spike", res_on.features["veto_reasons"])
            self.assertFalse(WL._causal_dv_ok(df))

    def test_dv_old_dump_spike_outside_5_session_window_does_not_fire(self) -> None:
        df = self._clean_ohlcv(90)
        k = len(df) - 10  # 9 sessions ago -> outside 5-session memory window
        df.iloc[k, df.columns.get_loc("Open")] = 112.0
        df.iloc[k, df.columns.get_loc("High")] = 112.5
        df.iloc[k, df.columns.get_loc("Low")] = 107.0
        df.iloc[k, df.columns.get_loc("Close")] = 107.3
        df.iloc[k, df.columns.get_loc("Volume")] = 3_500_000.0

        ctx = PipelineContext(symbol="OLD.NS", trace_id="t2", today_iso="2026-12-29", ohlcv=df)
        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_SHIELD_DUMP_MEMORY": "1"}):
            res_on = DV.run(ctx)
            self.assertTrue(res_on.passed, res_on.features)

    def test_dv_blocks_high_volume_churning_stall_bar(self) -> None:
        df = self._clean_ohlcv(90)
        # Massive volume stall bar yesterday: tiny body (+0.1%), bottom-half close (CLV ~ -0.15)
        k = len(df) - 2
        df.iloc[k, df.columns.get_loc("Open")] = 110.0
        df.iloc[k, df.columns.get_loc("High")] = 112.2
        df.iloc[k, df.columns.get_loc("Low")] = 108.5
        df.iloc[k, df.columns.get_loc("Close")] = 110.1  # body +0.09%, CLV = -0.135 (not bottom-third!)
        df.iloc[k, df.columns.get_loc("Volume")] = 4_000_000.0  # z >> 2.5

        ctx = PipelineContext(symbol="CHURN.NS", trace_id="t3", today_iso="2026-12-29", ohlcv=df)

        with patch.dict(os.environ, _CLEAR_SHIELD_ENV):
            self.assertTrue(DV.run(ctx).passed)

        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_SHIELD_DUMP_MEMORY": "1"}):
            res_on = DV.run(ctx)
            self.assertFalse(res_on.passed)
            self.assertIn("churning_stall", res_on.features["veto_reasons"])

    def test_weekly_rule2_blocks_multiple_dist_weeks_in_6w(self) -> None:
        df = _make_weekly_breakout_daily_df(breakout_week=True, pocket_pivot=True)
        w, _ = WA.to_completed_weeks(df, "2026-12-18")
        wf = WA.compute_weekly_features(w)
        row = wf.iloc[-1].copy()
        row["dist_weeks_6w"] = 2

        with patch.dict(os.environ, _CLEAR_SHIELD_ENV):
            self.assertTrue(WA.check_weekly_buy(row, use_pocket_pivot=True))

        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_SHIELD_DUMP_MEMORY": "1"}):
            self.assertFalse(WA.check_weekly_buy(row, use_pocket_pivot=True))

        row["dist_weeks_6w"] = 1
        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_SHIELD_DUMP_MEMORY": "1"}):
            self.assertTrue(WA.check_weekly_buy(row, use_pocket_pivot=True))


class TestRule3UnusualVolume(unittest.TestCase):
    def test_daily_blocks_routine_1_35x_breakout_and_low_pctile_breakout(self) -> None:
        df = _make_early_base_df(breakout_last_bar=True)
        entry = {
            "days_watched": 12,
            "support_floor": float(df["Low"].iloc[-21:-1].min()),
            "mf_bad_streak": 0,
            "delivery_weak_streak": 0,
        }

        # Case A: Clean unusual 2.2x breakout at P100 passes both OFF and ON
        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_STRICT_DIST_SHIELD": "1"}):
            snap_clean = WL.compute_bar_snapshot(df)
            self.assertGreaterEqual(snap_clean["vol_pctile120"], 80.0)
            self.assertEqual(WL.check_promotion_trigger(entry, snap_clean), "breakout")
            # Also exposed in metrics drawer
            m = WL.build_technical_metrics(snap_clean)
            self.assertGreaterEqual(m["vol_pctile_120"], 80.0)

        # Case B: Routine 1.35x breakout -> passes OFF, blocked by Rule 3
        df_weak = df.copy()
        adv50_prior = float(df_weak["Volume"].iloc[-51:-1].mean())
        df_weak.iloc[-1, df_weak.columns.get_loc("Volume")] = adv50_prior * 1.35
        with patch.dict(os.environ, _CLEAR_SHIELD_ENV):
            snap_w_off = WL.compute_bar_snapshot(df_weak)
            self.assertEqual(WL.check_promotion_trigger(entry, snap_w_off), "breakout")
        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_SHIELD_UNUSUAL_VOL": "1"}):
            snap_w_on = WL.compute_bar_snapshot(df_weak)
            self.assertIsNone(WL.check_promotion_trigger(entry, snap_w_on))

        # Case C: vol_ratio >= 1.50x (vs quiet recent 50d) yet vol_pctile120 < 80%
        # (synthetic snapshot check — proves percentile check works independently)
        with patch.dict(os.environ, {**_CLEAR_SHIELD_ENV, "STOCKYA_SHIELD_UNUSUAL_VOL": "1"}):
            snap_low_p = dict(snap_clean)
            snap_low_p["vol_ratio_50"] = 1.75
            snap_low_p["vol_pctile120"] = 65.0
            self.assertIsNone(WL.check_promotion_trigger(entry, snap_low_p))
            snap_low_p["vol_pctile120"] = 82.0
            self.assertEqual(WL.check_promotion_trigger(entry, snap_low_p), "breakout")


if __name__ == "__main__":
    unittest.main()
