"""Unit tests for peer-reviewed read-only EOD Volume Regime diagnostics:
  - Intraday (Open -> Close) Buy Volume Share (Barardehi et al. 2021; Easley et al. 2016)
  - Per-stock Llorente C2 volume-return persistence (Llorente et al. 2002)
  - Detrended turnover ratio DTURN (Chen, Hong & Stein 2001)
  - Zero-impact invariance on frozen Watchlist BUY / DROP / EXIT / score rules

No network. Pure deterministic NumPy / Pandas tests.
Run: python -m unittest backend.tests.test_volume_regime -v
"""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd

from backend import accumulation_watchlist as WL
from backend.indicators import (
    classify_volume_regime,
    dturn_ratio_arrays,
    intraday_buy_vol_share_arrays,
    llorente_c2_arrays,
)
from backend.tests.test_accumulation_watchlist import _make_early_base_df


def _make_df(opens: np.ndarray, closes: np.ndarray, vols: np.ndarray) -> pd.DataFrame:
    n = len(closes)
    idx = pd.date_range("2025-01-01", periods=n, freq="B")
    highs = np.maximum(opens, closes) * 1.005
    lows = np.minimum(opens, closes) * 0.995
    return pd.DataFrame(
        {"Open": opens, "High": highs, "Low": lows, "Close": closes, "Volume": vols},
        index=idx,
    )


class TestVolumeRegimePrimitives(unittest.TestCase):
    def test_gap_up_fade_classified_as_distributing_despite_green_close_to_close(self) -> None:
        """Close > PrevClose every day (so naive OBV rises), yet Open gaps +3%
        and sells off intraday every session -> must read 'distributing'."""
        n = 140
        closes = np.linspace(100.0, 118.0, n)
        opens = closes * 1.025  # gapped up above close, sold down intraday
        vols = np.full(n, 1_000_000.0)
        df = _make_df(opens, closes, vols)

        res = classify_volume_regime(df)
        self.assertIsNotNone(res["intraday_buy_pct"])
        self.assertLess(res["intraday_buy_pct"], 30.0)
        self.assertEqual(res["vol_regime"], "distributing")

    def test_steady_intraday_accumulation_with_continuation_reads_accumulating(self) -> None:
        """Daytime buyers consistently lift Close > Open with positive high-vol
        continuation -> 'accumulating'."""
        rng = np.random.default_rng(7)
        n = 160
        vols = rng.choice([250_000.0, 1_200_000.0], size=n) * rng.uniform(0.95, 1.05, size=n)
        lv = np.log(vols)
        v_det = lv - lv.mean()
        rets = np.zeros(n)
        for t in range(0, n - 1, 2):
            rets[t] = rng.choice([-0.02, 0.02])
            rets[t + 1] = 0.001 + 0.35 * rets[t] * v_det[t] + rng.normal(0.0, 0.002)
        closes = 100.0 * np.exp(np.cumsum(rets))
        opens = closes * 0.992  # consistent intraday buying (Close > Open)
        df = _make_df(opens, closes, vols)

        res = classify_volume_regime(df)
        self.assertIsNotNone(res["intraday_buy_pct"])
        self.assertGreater(res["intraday_buy_pct"], 65.0)
        self.assertIsNotNone(res["llorente_c2"])
        self.assertGreater(res["llorente_c2"], 0.10)
        self.assertEqual(res["vol_regime"], "accumulating")

    def test_large_cap_mean_reverting_tape_has_negative_c2_and_blocks_false_accum(self) -> None:
        """High-volume moves immediately reverse next day (Llorente C2 < 0) ->
        even with mildly bullish intraday closes, regime stays 'stable'."""
        rng = np.random.default_rng(19)
        n = 160
        vols = rng.choice([4_000_000.0, 20_000_000.0], size=n) * rng.uniform(0.95, 1.05, size=n)
        lv = np.log(vols)
        v_det = lv - lv.mean()
        rets = np.zeros(n)
        for t in range(0, n - 1, 2):
            rets[t] = rng.choice([-0.02, 0.02])
            rets[t + 1] = -0.35 * rets[t] * v_det[t] + rng.normal(0.0, 0.002)
        closes = 1500.0 * np.exp(np.cumsum(rets))
        opens = closes * 0.994
        df = _make_df(opens, closes, vols)

        res = classify_volume_regime(df)
        self.assertIsNotNone(res["llorente_c2"])
        self.assertLess(res["llorente_c2"], -0.10)
        self.assertEqual(res["vol_regime"], "stable")

    def test_balanced_quiet_coil_reads_stable(self) -> None:
        n = 140
        closes = 100.0 + np.sin(np.arange(n) * 0.8) * 1.0
        # Alternating equal up/down intraday candles
        opens = closes + np.where(np.arange(n) % 2 == 0, -0.4, 0.4)
        vols = np.full(n, 250_000.0)
        df = _make_df(opens, closes, vols)

        res = classify_volume_regime(df)
        self.assertAlmostEqual(res["intraday_buy_pct"], 50.0, delta=2.0)
        self.assertEqual(res["vol_regime"], "stable")

    def test_dturn_surge_with_weak_intraday_reads_distributing(self) -> None:
        """20d volume surging >= 1.5x vs 120d baseline while intraday buy share
        dips below 50% (Chen-Hong-Stein churn) -> 'distributing'."""
        n = 140
        closes = np.linspace(100.0, 140.0, n)
        opens = closes.copy()
        # Mild intraday selling on trailing 20 bars (~48% or slightly <50%)
        opens[-20:] = closes[-20:] * np.where(np.arange(20) % 2 == 0, 1.003, 0.9985)
        vols = np.full(n, 1_000_000.0)
        vols[-20:] = 2_200_000.0  # DTURN ~ 1.83x
        df = _make_df(opens, closes, vols)

        res = classify_volume_regime(df)
        self.assertGreaterEqual(res["dturn_ratio"], 1.5)
        self.assertLess(res["intraday_buy_pct"], 50.0)
        self.assertEqual(res["vol_regime"], "distributing")

    def test_scale_and_cap_invariance(self) -> None:
        """Multiplying volume by 1000x and price by 50x leaves every metric
        identical — proves Small / Mid / Large cap neutrality."""
        rng = np.random.default_rng(42)
        n = 140
        rets = rng.normal(0.001, 0.015, size=n)
        c_small = 25.0 * np.exp(np.cumsum(rets))
        o_small = c_small * (1.0 - rng.normal(0.002, 0.008, size=n))
        v_small = np.exp(rng.normal(np.log(50_000.0), 0.5, size=n))

        df_small = _make_df(o_small, c_small, v_small)
        df_large = _make_df(o_small * 50.0, c_small * 50.0, v_small * 1000.0)

        r_small = classify_volume_regime(df_small)
        r_large = classify_volume_regime(df_large)
        self.assertEqual(r_small["vol_regime"], r_large["vol_regime"])
        self.assertAlmostEqual(r_small["intraday_buy_pct"], r_large["intraday_buy_pct"], places=6)
        self.assertAlmostEqual(r_small["llorente_c2"], r_large["llorente_c2"], places=6)
        self.assertAlmostEqual(r_small["dturn_ratio"], r_large["dturn_ratio"], places=6)

    def test_degenerate_inputs_fail_open_safely(self) -> None:
        empty = pd.DataFrame()
        self.assertEqual(classify_volume_regime(empty)["vol_regime"], "unknown")
        self.assertIsNone(intraday_buy_vol_share_arrays(np.array([10.0]), np.array([10.0]), np.array([100.0])))
        self.assertIsNone(llorente_c2_arrays(np.ones(140), np.ones(140), n=120))
        self.assertIsNone(dturn_ratio_arrays(np.zeros(120)))


class TestWatchlistReadOnlyIntegration(unittest.TestCase):
    def test_watchlist_gates_and_score_are_100pct_invariant_to_kill_switch(self) -> None:
        """STOCKYA_VOLUME_REGIME=1 vs 0 must produce identical QUALIFY, PROMOTE,
        DROP, and watch_score decisions (strictly read-only)."""
        df_base = _make_early_base_df(breakout_last_bar=False)
        df_brk = _make_early_base_df(breakout_last_bar=True)

        with patch.dict(os.environ, {"STOCKYA_VOLUME_REGIME": "1"}):
            snap_on = WL.compute_bar_snapshot(df_base)
            brk_on = WL.compute_bar_snapshot(df_brk)
            q_on = WL.qualifies_for_watchlist(snap_on)
            s_on = WL.compute_watch_score(snap_on, 10)
            entry = {"days_watched": 12, "support_floor": snap_on["lo20"], "mf_bad_streak": 0, "delivery_weak_streak": 0}
            p_on = WL.check_promotion_trigger(entry, brk_on)
            d_on = WL.check_drop_reason(entry, snap_on)
            metrics_on = WL.build_technical_metrics(snap_on)

        with patch.dict(os.environ, {"STOCKYA_VOLUME_REGIME": "0"}):
            snap_off = WL.compute_bar_snapshot(df_base)
            brk_off = WL.compute_bar_snapshot(df_brk)
            q_off = WL.qualifies_for_watchlist(snap_off)
            s_off = WL.compute_watch_score(snap_off, 10)
            p_off = WL.check_promotion_trigger(entry, brk_off)
            d_off = WL.check_drop_reason(entry, snap_off)
            metrics_off = WL.build_technical_metrics(snap_off)

        self.assertEqual(q_on, q_off)
        self.assertEqual(s_on, s_off)
        self.assertEqual(p_on, p_off)
        self.assertEqual(d_on, d_off)

        # Populated when ON, cleanly omitted (None) when OFF
        self.assertIn(metrics_on["vol_regime"], ("accumulating", "stable", "distributing"))
        self.assertIsNotNone(metrics_on["intraday_buy_pct"])
        self.assertIsNone(metrics_off["vol_regime"])
        self.assertIsNone(metrics_off["intraday_buy_pct"])
        self.assertIsNone(metrics_off["llorente_c2"])


if __name__ == "__main__":
    unittest.main()
