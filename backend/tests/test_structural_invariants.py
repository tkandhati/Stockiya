"""Unit tests for the 2026-12-11 broad structural-invariant upgrades:

  1. Zero-crossing-safe 30d OBV & 30d A/D-line slopes in volume_signals.py,
     norm-OBV preference + CMF/A-D coherence in smart_money.py & buy_readiness.py.
  2. Universal Weinstein 150d-MA trend-floor guard in buy_readiness.py
     (reusing lt_flow.MA150_SLOPE_MIN; reversible via STOCKYA_MA150_FLOOR_GUARD=0).
  3. [BR] breakout-trigger confirmation bonus in rank.py so confirmed breakouts
     rank ahead of unconfirmed coils (reversible via STOCKYA_BR_RANK_BONUS=0).
  4. Regime-OFF honest half-risk sizing in hypothesis.py (honoring PRINCIPLES §7
     caution banner without halting; reversible via STOCKYA_REGIME_HALF_RISK=0).

No network. Run: python -m unittest backend.tests.test_structural_invariants -v
"""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from backend import buy_readiness as BR
from backend import smart_money as SM
from backend.pipeline import PipelineResult, StageResult
from backend.stages.hypothesis import build_pick_payload
from backend.stages.rank import rank_survivors
from backend.universe import VOLUME_UNIVERSE
from backend.volume_signals import compute as compute_volume_signals
from middleware.schemas import Pick


def _base_payload(**over) -> dict:
    p = {
        "symbol": "TEST.NS",
        "selection_tier": "confirmed",
        "confirmation": {
            "entry_timing": "mid",
            "weinstein_stage": "stage_2_advance",
            "ma_30w_slope_pct": 4.0,
            "selection_tier": "confirmed",
            "money_flow": {"cmf_21d": 0.10, "cmf_60d": 0.08, "ad_line_slope_pct": 12.0},
        },
        "flow_timeframes": {
            "up_down_vol_ratio_90d": 1.4,
            "obv_90d_norm_slope_pct": 12.0,
            "obv_180d_norm_slope_pct": 10.0,
        },
        "accumulation_assessment": {"contradictions": []},
        "gate_confirmation_status": {"passed": ["CS", "VD", "BR"], "failed": []},
        "entry_stage_features": {"br_passed_today": True},
        "early_accumulation": {"features": {"durable_slow": True}},
        "price_plan": {"entry": 500.0},
    }
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(p.get(k), dict):
            p[k] = {**p[k], **v}
        else:
            p[k] = v
    return p


class TestMa150FloorInvariant(unittest.TestCase):
    def test_declining_ma150_blocks_buy_even_with_durable_slow_and_br(self) -> None:
        # Mirrors the CONCOR / IDFCFIRSTB Stage-4 bounce trap: BR fired &
        # durable_slow=True, but 150d MA is actively declining (-2.84%).
        v = BR.assess_buy_readiness(
            _base_payload(
                confirmation={
                    "entry_timing": "mid",
                    "weinstein_stage": "undefined",
                    "ma_30w_slope_pct": -2.84,
                    "selection_tier": "confirmed",
                    "money_flow": {"cmf_21d": 0.08, "ad_line_slope_pct": 10.0},
                }
            )
        )
        self.assertEqual(v["state"], "avoid")
        self.assertFalse(v["layers"]["structure"]["pass"])
        self.assertTrue(any("150d MA declining" in n for n in v["layers"]["structure"]["notes"]))

    def test_rising_ma150_allows_buy(self) -> None:
        v = BR.assess_buy_readiness(_base_payload())
        self.assertEqual(v["state"], "buy")
        self.assertTrue(v["layers"]["structure"]["pass"])

    def test_ma150_floor_env_kill_switch(self) -> None:
        p = _base_payload(
            confirmation={
                "entry_timing": "mid",
                "weinstein_stage": "stage_2_advance",
                "ma_30w_slope_pct": -1.5,
                "selection_tier": "confirmed",
                "money_flow": {"cmf_21d": 0.08, "ad_line_slope_pct": 10.0},
            }
        )
        with patch.dict(os.environ, {"STOCKYA_MA150_FLOOR_GUARD": "0"}):
            v = BR.assess_buy_readiness(p)
            self.assertEqual(v["state"], "buy")


class TestZeroCrossingAndMoneyFlowCoherence(unittest.TestCase):
    def test_positive_cmf_prevents_false_ad_distribution_warning(self) -> None:
        # When CMF-21d >= 0 (net buying at the close over last 21 sessions),
        # a negative 30d A/D slope alone does not contradict CMF into AVOID.
        dw = SM.distribution_warning({"cmf_21d": 0.02, "ad_line_slope_pct": -30.0}, None)
        self.assertFalse(dw["warning"])
        v = BR.assess_buy_readiness(
            _base_payload(
                confirmation={
                    "entry_timing": "mid",
                    "weinstein_stage": "stage_2_advance",
                    "ma_30w_slope_pct": 3.0,
                    "selection_tier": "confirmed",
                    "money_flow": {"cmf_21d": 0.02, "ad_line_slope_pct": -30.0},
                }
            )
        )
        self.assertEqual(v["state"], "buy")

    def test_negative_cmf_plus_steep_ad_decline_triggers_distribution(self) -> None:
        dw = SM.distribution_warning({"cmf_21d": -0.05, "ad_line_slope_pct": -40.0}, None)
        self.assertTrue(dw["warning"])
        v = BR.assess_buy_readiness(
            _base_payload(
                confirmation={
                    "entry_timing": "mid",
                    "weinstein_stage": "stage_2_advance",
                    "ma_30w_slope_pct": 3.0,
                    "selection_tier": "confirmed",
                    "money_flow": {"cmf_21d": -0.05, "ad_line_slope_pct": -40.0},
                }
            )
        )
        self.assertEqual(v["state"], "avoid")
        self.assertEqual(v["category"], "distribution")

    def test_smart_money_prefers_norm_obv_90d_over_legacy_ratio(self) -> None:
        # Legacy ratio flipped to -200% across zero while norm OBV-90d is +45%.
        dw = SM.distribution_warning(
            {"obv_90d_slope_pct": -200.0, "obv_90d_norm_slope_pct": 45.0}, None
        )
        self.assertFalse(dw["warning"])

    def test_volume_signals_30d_obv_and_ad_stay_positive_across_zero_crossing(self) -> None:
        n = 120
        idx = pd.date_range("2025-01-01", periods=n, freq="B")
        # First 85 bars gently falling -> cumulative OBV & A/D negative at bar -31.
        # Last 35 bars strongly rising with closes near highs -> crosses zero cleanly.
        c1 = np.linspace(120.0, 95.0, 85)
        c2 = np.linspace(96.0, 125.0, 35)
        close = np.concatenate([c1, c2])
        low = close - 1.5
        high = close + 1.5
        # Make closes near lows in leg 1 and near highs in leg 2
        close[:85] = low[:85] + 0.3
        close[85:] = high[85:] - 0.1
        vol = np.full(n, 1_000_000.0)
        vol[85:] = 2_500_000.0
        df = pd.DataFrame(
            {"Open": close, "High": high, "Low": low, "Close": close, "Volume": vol},
            index=idx,
        )
        sig = compute_volume_signals(df, "CROSS.NS")
        self.assertIsNotNone(sig.obv_slope_pct)
        self.assertGreater(sig.obv_slope_pct, 0.0)
        self.assertIsNotNone(sig.ad_line_slope_pct)
        self.assertGreater(sig.ad_line_slope_pct, 0.0)


class TestBreakoutRankPriorityAndRegimeSizing(unittest.TestCase):
    def _cand(self, sym: str, *, br_passed: bool) -> PipelineResult:
        return PipelineResult(
            symbol=sym,
            trace_id="t",
            passed_gates=True,
            composite_score=0.35,
            selected=False,
            rank=None,
            stage_results={
                "CS": StageResult(stage_id="CS", passed=True, score=0.5, features={"atr_pct": 2.0}),
                "AC": StageResult(stage_id="AC", passed=True, score=0.7),
                "LT": StageResult(stage_id="LT", passed=True, score=0.6, features={"ma150_slope_pct": 3.5}),
                "VD": StageResult(stage_id="VD", passed=True, score=0.5),
                "BR": StageResult(
                    stage_id="BR",
                    passed=br_passed,
                    score=0.6 if br_passed else 0.0,
                    features={"close": 100.0},
                ),
            },
            pick_payload={},
            snapshot={"current": 100.0},
            ohlcv=None,
        )

    def test_br_confirmed_candidate_outranks_unconfirmed_coil(self) -> None:
        coil = self._cand(VOLUME_UNIVERSE[0], br_passed=False)
        breakout = self._cand(VOLUME_UNIVERSE[1], br_passed=True)
        ranked = rank_survivors([coil, breakout], top_n=2)
        self.assertEqual(ranked[0].symbol, breakout.symbol)
        self.assertIn(
            "Breakout trigger confirmed today ([BR])",
            ranked[0].confirmation_components["bonuses_fired"],
        )
        # Also verifies LT ma150_slope_pct fallback was stashed cleanly
        self.assertAlmostEqual(ranked[0].confirmation_components["ma_30w_slope_pct"], 3.5)

    def test_regime_off_halves_position_risk_and_validates_dto(self) -> None:
        cand = self._cand(VOLUME_UNIVERSE[0], br_passed=True)
        ranked = rank_survivors([cand], top_n=1)
        p_on = build_pick_payload(ranked[0], {"current": 100.0}, account_value=100_000.0, regime_passed=True)
        p_off = build_pick_payload(ranked[0], {"current": 100.0}, account_value=100_000.0, regime_passed=False)

        self.assertIsNone(p_on["regime_caution_note"])
        self.assertIsNotNone(p_off["regime_caution_note"])
        # Core ON = 1.0% risk (~125 shares at Rs 8 risk); Core OFF = 0.5% risk (~62 shares)
        self.assertEqual(p_on["price_plan"]["shares_total"], 125)
        self.assertEqual(p_off["price_plan"]["shares_total"], 62)
        self.assertLessEqual(p_off["price_plan"]["risk_pct_of_account"], 0.51)

        # Pick DTO accepts regime_caution_note cleanly
        dto = Pick.model_validate(p_off)
        self.assertEqual(dto.regime_caution_note, p_off["regime_caution_note"])

        # Env kill switch restores full risk
        with patch.dict(os.environ, {"STOCKYA_REGIME_HALF_RISK": "0"}):
            p_disabled = build_pick_payload(ranked[0], {"current": 100.0}, account_value=100_000.0, regime_passed=False)
            self.assertEqual(p_disabled["price_plan"]["shares_total"], 125)
            self.assertIsNone(p_disabled["regime_caution_note"])


if __name__ == "__main__":
    unittest.main()
