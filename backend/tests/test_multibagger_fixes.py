"""Unit tests for the 2026-12-11 multibagger-capture & OBV integrity upgrades:

  1. Zero-crossing-safe OBV-90d migration across [LT], volume_signals, and [RK]
     + calibrated [LT] margin span.
  2. Healthy Stage-2 continuation reset timing (preserves Stage-3 & distribution
     "late" exclusions; reversible via STOCKYA_STAGE2_CONTINUATION=0).
  3. Half-risk high-volatility lane (3.0% < ATR <= 5.0% at 0.5% account risk,
     confirmed picks only — never lead_watch; reversible via STOCKYA_HIGH_VOL_LANE=0).
  4. Share-count-aware trailing runner leg (25% when shares >= 4, 1 share when
     2 <= shares < 4, 0 when shares == 1; reversible via STOCKYA_TRAILING_RUNNER=0).

No network. Run: python -m unittest backend.tests.test_multibagger_fixes -v
"""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from backend.indicators import obv, obv_norm_slope_pct, obv_slope_pct
from backend.pipeline import (
    COMPOSITE_TAU,
    PipelineContext,
    PipelineResult,
    StageResult,
)
from backend.position_sizer import (
    HIGH_VOL_ACCOUNT_RISK_PCT,
    RUNNER_FRACTION,
    size_position,
)
from backend.positions_view import _action_for
from backend.stages import lt_flow
from backend.stages.hypothesis import build_pick_payload
from backend.stages.rank import rank_lead_fallback, rank_survivors
from backend.universe import VOLUME_UNIVERSE
from backend.volume_signals import _classify_entry_timing, compute as compute_volume_signals


def _zero_crossing_turnaround_df() -> pd.DataFrame:
    """240-bar Stage-1->2 turnaround where OBV starts deeply negative at bar -91
    and climbs strongly positive by the end so legacy obv_slope_pct flips negative
    while zero-safe obv_norm_slope_pct is strongly positive."""
    n = 240
    idx = pd.date_range("2025-01-01", periods=n, freq="B")
    # Bars 0..149: gradual decline on heavy down-days -> OBV deeply negative (~ -50M)
    # Bars 150..239: steady climb on heavy up-days -> OBV crosses 0 to +150M, MA150 rises
    c1 = np.linspace(120.0, 90.0, 150)
    c2 = np.linspace(90.5, 135.0, 90)
    close = np.concatenate([c1, c2])
    # Ensure bar -91 is still negative OBV and final bars clearly positive
    vol = np.full(n, 1_000_000.0)
    vol[150:] = 2_500_000.0
    high = close * 1.01
    low = close * 0.99
    return pd.DataFrame(
        {"Open": close, "High": high, "Low": low, "Close": close, "Volume": vol},
        index=idx,
    )


class TestObvZeroCrossingMigration(unittest.TestCase):
    def test_lt_flow_passes_on_zero_crossing_turnaround(self) -> None:
        df = _zero_crossing_turnaround_df()
        obv_s = obv(df["Close"], df["Volume"])
        legacy = obv_slope_pct(obv_s, 90)
        norm = obv_norm_slope_pct(obv_s, 90)
        # Confirm fixture actually exercises the sign-flip bug
        self.assertIsNotNone(legacy)
        self.assertLess(legacy, 0.0, f"expected negative legacy OBV ratio, got {legacy}")
        self.assertIsNotNone(norm)
        self.assertGreater(norm, 20.0, f"expected strong positive norm OBV, got {norm}")

        ctx = PipelineContext(symbol="TURN.NS", trace_id="t", today_iso="2026-01-01", ohlcv=df)
        res = lt_flow.run(ctx)
        self.assertTrue(res.passed, res.reason)
        self.assertGreater(res.score, 0.0)
        self.assertLess(res.features["obv_90d_slope_pct"], 0.0)
        self.assertGreater(res.features["obv_90d_norm_slope_pct"], 20.0)

    def test_lt_flow_still_rejects_genuinely_falling_obv(self) -> None:
        n = 240
        idx = pd.date_range("2025-01-01", periods=n, freq="B")
        close = np.linspace(200.0, 120.0, n)
        vol = np.full(n, 1_000_000.0)
        df = pd.DataFrame(
            {"Open": close, "High": close + 1, "Low": close - 1, "Close": close, "Volume": vol},
            index=idx,
        )
        ctx = PipelineContext(symbol="FALL.NS", trace_id="t", today_iso="2026-01-01", ohlcv=df)
        res = lt_flow.run(ctx)
        self.assertFalse(res.passed)
        self.assertIn("norm slope", res.reason)

    def test_volume_signals_not_false_distribution_on_zero_crossing(self) -> None:
        df = _zero_crossing_turnaround_df()
        sig = compute_volume_signals(df, "TURN.NS")
        self.assertNotIn("3-month OBV is falling", sig.entry_timing_note)

    def test_ranker_obv_bonus_fires_on_zero_crossing(self) -> None:
        df = _zero_crossing_turnaround_df()
        sym = VOLUME_UNIVERSE[0]
        res = PipelineResult(
            symbol=sym, trace_id="t", passed_gates=True, composite_score=0.40,
            selected=False, rank=None,
            stage_results={
                "CS": StageResult(stage_id="CS", passed=True, score=0.5, features={"atr_pct": 2.0}),
                "AC": StageResult(stage_id="AC", passed=True, score=0.7),
            },
            pick_payload={}, ohlcv=df,
        )
        rank_survivors([res], top_n=1)
        bonuses = (res.confirmation_components or {}).get("bonuses_fired") or []
        self.assertTrue(any(b.startswith("OBV-90d ") for b in bonuses), bonuses)


class TestStage2ContinuationResets(unittest.TestCase):
    def _call(self, **overrides):
        base = dict(
            raw_score=0.45,
            wyckoff_phase="markup",
            weinstein_stage="stage_2_advance",
            price_change_30d=12.0,
            price_change_180d=180.0,
            price_tightness=10.0,
            obv_slope=10.0,
            obv_slope_90d=40.0,
            cmf=0.12,
            cmf_60d=0.10,
            vol_trend=-15.0,
            vol_qoq_pct=20.0,
            pocket_pivots=1,
            vdu=True,
            base_length=25,
            minervini=True,
            close_vs_ma50_pct=11.0,
        )
        base.update(overrides)
        return _classify_entry_timing(**base)

    def test_clean_stage2_continuation_is_mid_not_late(self) -> None:
        timing, note, _ = self._call(price_change_30d=19.5, price_change_180d=250.0, close_vs_ma50_pct=15.0)
        self.assertEqual(timing, "mid", note)
        self.assertIn("continuation", note.lower())

    def test_stage3_top_still_late(self) -> None:
        timing, _, _ = self._call(weinstein_stage="stage_3_top", price_change_30d=5.0)
        self.assertEqual(timing, "late")

    def test_distribution_into_strength_still_late(self) -> None:
        timing, note, _ = self._call(obv_slope_90d=-12.0)
        self.assertEqual(timing, "late")
        self.assertIn("distributing", note.lower())

    def test_overextended_above_ma50_still_late(self) -> None:
        timing, _, _ = self._call(price_change_30d=20.0, close_vs_ma50_pct=24.0)
        self.assertEqual(timing, "late")

    def test_env_flag_disables_continuation_carveout(self) -> None:
        with patch.dict(os.environ, {"STOCKYA_STAGE2_CONTINUATION": "0"}):
            timing, _, _ = self._call(price_change_30d=20.0, price_change_180d=200.0)
            self.assertEqual(timing, "late")


class TestHighVolLaneAndHalfRisk(unittest.TestCase):
    def _candidate(self, symbol: str, *, atr_pct: float, composite: float) -> PipelineResult:
        return PipelineResult(
            symbol=symbol, trace_id="t", passed_gates=(composite >= COMPOSITE_TAU),
            composite_score=composite, selected=False, rank=None,
            stage_results={
                "CS": StageResult(stage_id="CS", passed=True, score=0.5, features={"atr_pct": atr_pct}),
                "AC": StageResult(stage_id="AC", passed=True, score=0.7),
                "LT": StageResult(stage_id="LT", passed=True, score=0.8),
                "VD": StageResult(stage_id="VD", passed=True, score=0.5),
                "BR": StageResult(stage_id="BR", passed=True, score=0.6, features={"close": 100.0}),
            },
            pick_payload={}, snapshot={"current": 100.0}, ohlcv=None,
        )

    def test_confirmed_high_vol_pick_admitted_and_sized_at_half_risk(self) -> None:
        cand = self._candidate(VOLUME_UNIVERSE[0], atr_pct=4.2, composite=0.35)
        selected = rank_survivors([cand], top_n=3)
        self.assertEqual(len(selected), 1)
        self.assertEqual(cand.confirmation_components["volatility_lane"], "high_vol")
        self.assertIn("0.5%", cand.confirmation_components["high_vol_note"])

        payload = build_pick_payload(cand, {"current": 100.0}, account_value=100_000.0)
        self.assertEqual(payload["volatility_lane"], "high_vol")
        # Stop = 2 * 4.2% = 8.4%, budget = 0.5% of 100,000 = 500 -> floor(500/8.4) = 59 shares
        self.assertLessEqual(payload["price_plan"]["risk_pct_of_account"], HIGH_VOL_ACCOUNT_RISK_PCT * 100 + 1e-6)
        self.assertEqual(payload["price_plan"]["shares_total"], 59)

    def test_above_5pct_atr_still_vetoed(self) -> None:
        cand = self._candidate(VOLUME_UNIVERSE[0], atr_pct=5.2, composite=0.35)
        self.assertEqual(rank_survivors([cand], top_n=3), [])

    def test_lead_fallback_never_admits_high_vol(self) -> None:
        cand = self._candidate(VOLUME_UNIVERSE[0], atr_pct=4.0, composite=0.25)
        self.assertIsNone(rank_lead_fallback([cand]))

    def test_env_flag_disables_high_vol_lane(self) -> None:
        cand = self._candidate(VOLUME_UNIVERSE[0], atr_pct=4.2, composite=0.35)
        with patch.dict(os.environ, {"STOCKYA_HIGH_VOL_LANE": "0"}):
            self.assertEqual(rank_survivors([cand], top_n=3), [])


class TestTrailingRunnerSizingAndAction(unittest.TestCase):
    def test_runner_split_preserves_total_across_share_counts(self) -> None:
        # 12 shares (entry Rs 1,040, stop -8% = Rs 83.2 risk/sh, Rs 1,000 budget) -> T1=6, T2=3, runner=3 (25%)
        p12 = size_position(100_000, 1040.0, runner_fraction=RUNNER_FRACTION)
        self.assertEqual(p12.shares_total, 12)
        self.assertEqual(p12.shares_at_t1 + p12.shares_at_t2 + p12.shares_runner, 12)
        self.assertEqual(p12.shares_runner, 3)

        # Small share count (2 shares, e.g. Rs 5,000 stock on Rs 1L account):
        # must NOT round runner to 0 -> 1 at T1, 0 at T2, 1 runner.
        p2 = size_position(100_000, 5000.0, runner_fraction=RUNNER_FRACTION)
        self.assertEqual(p2.shares_total, 2)
        self.assertEqual((p2.shares_at_t1, p2.shares_at_t2, p2.shares_runner), (1, 0, 1))

        # Single share -> cannot split; honest runner=0
        p1 = size_position(100_000, 8000.0, runner_fraction=RUNNER_FRACTION)
        self.assertEqual(p1.shares_total, 1)
        self.assertEqual((p1.shares_at_t1, p1.shares_at_t2, p1.shares_runner), (0, 1, 0))

    def test_default_runner_fraction_zero_is_legacy_identical(self) -> None:
        p = size_position(100_000, 100.0)
        self.assertEqual(p.shares_runner, 0)
        self.assertIsNone(p.runner_trail_rule)

    def test_action_for_t2_with_runner_raises_stop_to_t1(self) -> None:
        action, note, new_stop = _action_for(
            close=120.0, entry=100.0, stop=92.0, t1=108.0, t2=116.0,
            hit_t1=True, days_held=20, shares_at_t1=6, shares_at_t2=3,
            shares_runner=3,
        )
        self.assertEqual(action, "exit_t2")
        self.assertAlmostEqual(new_stop, 108.0)
        self.assertIn("runner", note.lower())

    def test_hypothesis_respects_trailing_runner_env_toggle(self) -> None:
        cand = PipelineResult(
            symbol=VOLUME_UNIVERSE[0], trace_id="t", passed_gates=True, composite_score=0.40,
            selected=True, rank=1,
            stage_results={
                "CS": StageResult(stage_id="CS", passed=True, score=0.5, features={"atr_pct": 2.0}),
                "BR": StageResult(stage_id="BR", passed=True, score=0.6, features={"close": 100.0}),
            },
            pick_payload={}, snapshot={"current": 100.0},
        )
        p_on = build_pick_payload(cand, {"current": 100.0}, account_value=100_000.0)
        self.assertGreater(p_on["price_plan"]["shares_runner"], 0)
        self.assertIn("runner", p_on["exit_schedule"])

        with patch.dict(os.environ, {"STOCKYA_TRAILING_RUNNER": "0"}):
            p_off = build_pick_payload(cand, {"current": 100.0}, account_value=100_000.0)
            self.assertEqual(p_off["price_plan"]["shares_runner"], 0)
            self.assertNotIn("runner", p_off["exit_schedule"])


if __name__ == "__main__":
    unittest.main()
