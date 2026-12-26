"""Unit tests for the stateful Early-Accumulation Watchlist lifecycle:
  Qualify (early base) -> Track (patient wait) -> Drop (invalidation) -> Promote (BUY).

No network. Uses deterministic in-memory OHLCV frames and temp state paths.
Run: python -m unittest backend.tests.test_accumulation_watchlist -v
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from backend import accumulation_watchlist as WL
from backend.buy_readiness import assess_buy_readiness
from backend.pipeline import PipelineResult, StageResult
from backend.stages.hypothesis import build_pick_payload
from backend.stages.rank import score_promoted_survivors
from backend.universe import VOLUME_UNIVERSE
from middleware.schemas import Pick, PicksResponse


def _make_early_base_df(n: int = 260, *, climax_last_bar: bool = False, breakout_last_bar: bool = False) -> pd.DataFrame:
    """260-bar tape with an earlier higher peak at bars 15..25 (so 52w pos stays
    ~55% — truly early, NOT a 90% top!), rising 150d MA (slope > +1%), tight
    20d coil, and emerging quiet institutional accumulation."""
    idx = pd.date_range("2025-01-01", periods=n, freq="B")
    # Bars 0..15: start at 95, brief earlier peak to 130 at bars 15..25 (inside 250d 52w high,
    # already outside the 150+50=200-bar MA150 slope lookback so MA150 is cleanly rising!)
    # Bars 25..65: dip to 86 (52w low)
    # Bars 65..225: steady Stage-1->2 recovery from 86 -> 106 (MA150 gently rising > +1%)
    # Bars 225..259: tight horizontal coil around 106-109 (rng ~6%, pos52 ~52%)
    c = np.concatenate([
        np.linspace(95.0, 130.0, 20),
        np.linspace(128.0, 86.0, 40),
        np.linspace(86.5, 106.0, 165),
        106.0 + np.sin(np.linspace(0, 4 * np.pi, n - 225)) * 1.4 + np.linspace(0.0, 1.8, n - 225),
    ])
    # Upper-half closes in the base so CMF-21d > 0 and signed volume pressure > 0
    low = c - 1.6
    high = c + 0.6
    open_ = c - 0.5
    vol = np.full(n, 1_000_000.0)
    up_mask = np.diff(c, prepend=c[0]) > 0
    vol = np.where(up_mask, vol * 1.25, vol * 0.80)
    # Quiet dry-up on last 10 bars before any breakout
    vol[-10:] *= 0.65

    if breakout_last_bar:
        prior_hi = float(high[-21:-1].max())
        c[-1] = prior_hi * 1.02
        low[-1] = prior_hi * 0.995
        high[-1] = c[-1] * 1.004
        open_[-1] = prior_hi
        vol[-1] = float(vol[-50:].mean()) * (4.5 if climax_last_bar else 2.2)

    return pd.DataFrame(
        {"Open": open_, "High": high, "Low": low, "Close": c, "Volume": vol},
        index=idx,
    )


def _make_late_profit_booking_df(n: int = 230) -> pd.DataFrame:
    """Late-stage stock already up +75% over 6 months sitting at 95% of 52w range."""
    idx = pd.date_range("2025-01-01", periods=n, freq="B")
    c = np.concatenate([
        np.linspace(100.0, 178.0, n - 15),
        np.linspace(178.0, 175.0, 15),
    ])
    return pd.DataFrame(
        {
            "Open": c + 0.5,
            "High": c + 2.0,
            "Low": c - 2.0,
            "Close": c,
            "Volume": np.full(n, 1_000_000.0),
        },
        index=idx,
    )


def _pr(symbol: str, df: pd.DataFrame, *, br_passed: bool = False) -> PipelineResult:
    cl = float(df["Close"].iloc[-1])
    return PipelineResult(
        symbol=symbol,
        trace_id="wl-test",
        passed_gates=True,
        composite_score=0.32,
        selected=False,
        rank=None,
        stage_results={
            "HR": StageResult(stage_id="HR", passed=True),
            "DV": StageResult(stage_id="DV", passed=True),
            "LTV": StageResult(stage_id="LTV", passed=True),
            "LT": StageResult(stage_id="LT", passed=True, score=0.6, features={"ma150_slope_pct": 2.5}),
            "CS": StageResult(stage_id="CS", passed=True, score=0.6, features={"atr_pct": 2.1}),
            "AC": StageResult(stage_id="AC", passed=True, score=0.7),
            "VD": StageResult(stage_id="VD", passed=True, score=0.5),
            "BR": StageResult(stage_id="BR", passed=br_passed, score=0.7 if br_passed else 0.0, features={"close": cl}),
        },
        pick_payload={},
        snapshot={"current": cl, "company": f"{symbol} Co", "sector": "Industrials"},
        ohlcv=df,
    )


class TestWatchlistQualificationAndDrops(unittest.TestCase):
    def test_early_base_qualifies_and_late_top_is_rejected(self) -> None:
        early_snap = WL.compute_bar_snapshot(_make_early_base_df())
        self.assertIsNotNone(early_snap)
        self.assertTrue(WL.qualifies_for_watchlist(early_snap), early_snap)

        late_snap = WL.compute_bar_snapshot(_make_late_profit_booking_df())
        self.assertIsNotNone(late_snap)
        self.assertFalse(WL.qualifies_for_watchlist(late_snap))

    def test_support_break_and_3day_mf_hysteresis_drops(self) -> None:
        entry = {
            "support_floor": 100.0,
            "days_watched": 8,
            "mf_bad_streak": 0,
            "delivery_weak_streak": 0,
        }
        clean_snap = {
            "close": 102.0, "ma150": 95.0, "ma150_slope": 2.0,
            "atr_pct": 2.2, "hr_ok": True, "obv90": 15.0, "obv20": 5.0,
        }
        # 2-day money-flow dip does NOT drop (hysteresis protects shakeouts like DIVISLAB)
        entry["mf_bad_streak"] = 2
        self.assertIsNone(WL.check_drop_reason(entry, clean_snap))

        # 3rd consecutive distribution session DOES drop
        entry["mf_bad_streak"] = 3
        self.assertEqual(WL.check_drop_reason(entry, clean_snap), "money_flow_dist")

        # Support break drops immediately regardless of streak
        entry["mf_bad_streak"] = 0
        broken = {**clean_snap, "close": 97.5}
        self.assertEqual(WL.check_drop_reason(entry, broken), "broke_support")

        # Stale base drops at MAX_WATCH_DAYS
        stale_entry = {**entry, "days_watched": WL.MAX_WATCH_DAYS}
        self.assertEqual(WL.check_drop_reason(stale_entry, clean_snap), "stale_base")

    def test_climax_volume_and_short_watch_blocked_from_promotion(self) -> None:
        base_entry = {"days_watched": WL.MIN_WATCH_DAYS, "support_floor": 100.0}
        snap = {
            "close": 112.0, "prev_close": 108.0, "ma20": 106.0, "ma50": 105.0,
            "ma50_slope": 2.0, "ma150": 98.0, "ma150_slope": 3.0, "atr_pct": 2.2,
            "vs_ma50": 5.0, "off_hi20": 2.0, "base60_depth_pct": 14.0,
            "higher_low_60d": True, "obv90": 20.0, "obv20": 12.0, "cmf21": 0.08,
            "ut_ratio": 0.85, "vol_ratio_50": 2.1, "hr_ok": True, "dv_ok": True,
            "ltv_ok": True, "mf_clean": True, "delivery_weak": False,
            "br_pass": True, "is_pocket_pivot": True,
        }
        # Clean armed breakout promotes
        self.assertEqual(WL.check_promotion_trigger(base_entry, snap), "breakout")
        # Not yet watched MIN_WATCH_DAYS (10d) -> stays on watchlist
        self.assertIsNone(WL.check_promotion_trigger({"days_watched": 6}, snap))
        # Climax 5.0x blow-off bar -> rejected (anti-climax)
        self.assertIsNone(WL.check_promotion_trigger(base_entry, {**snap, "vol_ratio_50": 5.0}))
        # Declining MA150 -> rejected
        self.assertIsNone(WL.check_promotion_trigger(base_entry, {**snap, "ma150_slope": -0.5}))
        # Early pocket-pivot within -2.5% of pivot promotes even if BR=False
        pp_snap = {**snap, "br_pass": False, "off_hi20": -1.5, "is_pocket_pivot": True}
        self.assertEqual(WL.check_promotion_trigger(base_entry, pp_snap), "pocket_pivot")

    def test_strong_base_v2_guard_and_kill_switch(self) -> None:
        base_entry = {"days_watched": WL.MIN_WATCH_DAYS, "support_floor": 100.0}
        snap = {
            "close": 112.0, "prev_close": 108.0, "ma20": 106.0, "ma50": 105.0,
            "ma50_slope": 1.8, "ma150": 98.0, "ma150_slope": 3.0, "atr_pct": 2.2,
            "vs_ma50": 5.0, "off_hi20": 2.0, "base60_depth_pct": 18.0,
            "higher_low_60d": True, "obv90": 20.0, "obv20": 12.0, "cmf21": 0.08,
            "ut_ratio": 0.85, "vol_ratio_50": 2.1, "hr_ok": True, "dv_ok": True,
            "ltv_ok": True, "mf_clean": True, "delivery_weak": False,
            "br_pass": True, "is_pocket_pivot": True,
        }
        # Deep choppy 60d base (> 28%) blocked
        deep_snap = {**snap, "base60_depth_pct": 34.0}
        self.assertIsNone(WL.check_promotion_trigger(base_entry, deep_snap))
        # No 60d higher low blocked
        no_hl_snap = {**snap, "higher_low_60d": False}
        self.assertIsNone(WL.check_promotion_trigger(base_entry, no_hl_snap))
        # MA50 <= MA150 or flat/falling MA50 blocked
        self.assertIsNone(WL.check_promotion_trigger(base_entry, {**snap, "ma50": 97.0}))
        self.assertIsNone(WL.check_promotion_trigger(base_entry, {**snap, "ma50_slope": 0.0}))

        # Kill switch STOCKYA_STRONG_BASE_GUARD=0 restores v1 (5d watch, no 60d/MA50 gate)
        with patch.dict(os.environ, {"STOCKYA_STRONG_BASE_GUARD": "0"}):
            self.assertEqual(WL.effective_min_watch_days(), WL.LEGACY_MIN_WATCH_DAYS)
            self.assertEqual(WL.check_promotion_trigger({"days_watched": 6}, deep_snap), "breakout")
            self.assertEqual(WL.check_promotion_trigger({"days_watched": 6}, no_hl_snap), "breakout")
            self.assertEqual(
                WL.check_promotion_trigger({"days_watched": 6}, {**snap, "ma50": 97.0, "ma50_slope": -0.5}),
                "breakout",
            )

    def test_positional_active_buy_exit_uses_10d_early_fail_then_60d_floor(self) -> None:
        # Early phase (<= 10d): break of 20d support_floor evicts immediately
        early_buy = {
            "days_since_promotion": 5,
            "support_floor": 104.0,
            "base60_floor": 96.0,
            "mf_bad_streak": 0,
        }
        dip_below_20d = {
            "close": 101.5, "ma50": 100.0, "ma150": 94.0, "ma150_slope": 2.0,
            "obv90": 10.0, "obv20": 2.0,
        }
        self.assertEqual(WL.check_active_buy_exit(early_buy, dip_below_20d), "failed_breakout")

        # Positional phase (> 10d): shallow dip below 20d floor while ABOVE 60d base floor & MA50 survives!
        mature_buy = {**early_buy, "days_since_promotion": 25}
        self.assertIsNone(WL.check_active_buy_exit(mature_buy, dip_below_20d))

        # Break of 60d structural base floor (< 96 * 0.97 = 93.12) evicts cleanly
        break_60d = {**dip_below_20d, "close": 92.0}
        self.assertEqual(WL.check_active_buy_exit(mature_buy, break_60d), "failed_support")

        # 1-year (250d) completion expires cleanly
        done_1y = {**mature_buy, "days_since_promotion": WL.ACTIVE_BUY_MAX_HOLD_DAYS}
        self.assertEqual(WL.check_active_buy_exit(done_1y, dip_below_20d), "expired_horizon")


class TestStatefulLifecycleAndIntegration(unittest.TestCase):
    def test_qualify_track_idempotent_and_promote_end_to_end(self) -> None:
        sym = VOLUME_UNIVERSE[0]
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "wl.json"
            df_base = _make_early_base_df(breakout_last_bar=False)

            # Seed an existing state with last_updated_date set (skip cold-start
            # so we explicitly test day-by-day transitions)
            WL.save_state(
                {
                    "schema_version": 1,
                    "last_updated_date": "2026-12-01",
                    "active": {},
                    "cooldowns": {},
                    "recent_drops": [],
                    "recent_promotions": [],
                },
                state_file,
            )

            # Day 1: qualifies into watchlist (days_watched = 1), 0 promotions
            promos, snap1 = WL.update_watchlist_from_run(
                today_iso="2026-12-02",
                results=[_pr(sym, df_base)],
                delivery_lookup={},
                state_path=state_file,
            )
            self.assertEqual(promos, [])
            self.assertEqual(snap1["stats"]["active_total"], 1)
            self.assertEqual(snap1["active"][0]["days_watched"], 1)

            # Same-day re-run is idempotent (days_watched stays 1!)
            _, snap1_again = WL.update_watchlist_from_run(
                today_iso="2026-12-02",
                results=[_pr(sym, df_base)],
                delivery_lookup={},
                state_path=state_file,
            )
            self.assertEqual(snap1_again["active"][0]["days_watched"], 1)

            # Advance state to 5 days watched (armed), then fire clean breakout!
            st = WL.load_state(state_file)
            st["active"][sym]["days_watched"] = WL.MIN_WATCH_DAYS
            st["last_updated_date"] = "2026-12-08"
            WL.save_state(st, state_file)

            df_br = _make_early_base_df(breakout_last_bar=True, climax_last_bar=False)
            res_br = _pr(sym, df_br, br_passed=True)
            promos2, snap2 = WL.update_watchlist_from_run(
                today_iso="2026-12-09",
                results=[res_br],
                delivery_lookup={},
                state_path=state_file,
            )
            self.assertEqual(len(promos2), 1)
            promoted_res, origin = promos2[0]
            self.assertEqual(origin["trigger_kind"], "breakout")
            self.assertEqual(origin["days_watched"], WL.MIN_WATCH_DAYS)
            self.assertEqual(snap2["stats"]["promoted_today"], 1)
            self.assertEqual(snap2["stats"]["active_total"], 0)

            # Score + build payload + verify buy_readiness == 'buy' + validate DTOs!
            ranked = score_promoted_survivors([promoted_res], top_n=3)
            self.assertEqual(len(ranked), 1)
            payload = build_pick_payload(
                ranked[0],
                ranked[0].snapshot,
                account_value=100_000.0,
                today_iso="2026-12-09",
                regime_passed=True,
                watchlist_origin=origin,
            )
            verdict = assess_buy_readiness(payload)
            self.assertEqual(verdict["state"], "buy", verdict)

            # Validate Pydantic Pick and PicksResponse DTOs cleanly
            dto_pick = Pick.model_validate(payload)
            self.assertEqual(dto_pick.watchlist_origin["trigger_kind"], "breakout")
            dto_resp = PicksResponse.model_validate({
                "date": "2026-12-09",
                "generated_at": "2026-12-09T16:00:00+05:30",
                "source": "pipeline",
                "demo_mode": False,
                "picks": [payload],
                "accumulation_watchlist": snap2,
            })
            self.assertEqual(dto_resp.accumulation_watchlist["stats"]["promoted_today"], 1)

    def test_pocket_pivot_watchlist_promotion_passes_buy_readiness(self) -> None:
        # Even when classic [BR] didn't clear 20d high, a vetted watchlist
        # pocket-pivot promotion passes Layer 3 trigger cleanly.
        payload = {
            "symbol": "TEST.NS",
            "selection_tier": "confirmed",
            "watchlist_origin": {
                "added_date": "2026-11-20",
                "added_price": 100.0,
                "days_watched": 10,
                "trigger_kind": "pocket_pivot",
                "support_floor": 96.0,
            },
            "confirmation": {
                "entry_timing": "early",
                "weinstein_stage": "stage_1_to_2",
                "ma_30w_slope_pct": 1.2,
                "selection_tier": "confirmed",
                "money_flow": {"cmf_21d": 0.08, "ad_line_slope_pct": 15.0},
            },
            "flow_timeframes": {
                "up_down_vol_ratio_90d": 1.35,
                "obv_90d_norm_slope_pct": 12.0,
                "obv_180d_norm_slope_pct": 4.0,
            },
            "accumulation_assessment": {"contradictions": []},
            "gate_confirmation_status": {"passed": ["CS", "VD"], "failed": ["BR"]},
            "entry_stage_features": {"br_passed_today": False},
            "early_accumulation": {"features": {"durable_slow": False}},
            "price_plan": {"entry": 104.0},
        }
        v = assess_buy_readiness(payload)
        self.assertEqual(v["state"], "buy", v)
        self.assertTrue(v["layers"]["trigger"]["pass"])

    def test_env_kill_switch_disables_watchlist_mode(self) -> None:
        with patch.dict(os.environ, {"STOCKYA_ACCUM_WATCHLIST": "0"}):
            self.assertFalse(WL.enabled())
        with patch.dict(os.environ, {"STOCKYA_ACCUM_WATCHLIST": "1"}):
            self.assertTrue(WL.enabled())

    def test_avwap_90_guard_blocks_underwater_or_falling_cost_basis(self) -> None:
        df_br = _make_early_base_df(breakout_last_bar=True, climax_last_bar=False)
        snap = WL.compute_bar_snapshot(df_br, _pr("AV.NS", df_br, br_passed=True).stage_results)
        self.assertIsNotNone(snap)
        self.assertIsNotNone(snap["avwap_90"])
        entry = {"days_watched": WL.MIN_WATCH_DAYS, "support_floor": snap["lo20"]}
        # Healthy rising base-low AVWAP passes
        self.assertEqual(WL.check_promotion_trigger(entry, snap), "breakout")
        # Close below AVWAP-90 is blocked
        underwater = {**snap, "avwap_90": snap["close"] * 1.05, "avwap_90_slope": 0.5}
        self.assertIsNone(WL.check_promotion_trigger(entry, underwater))
        # Falling AVWAP-90 slope is blocked
        falling = {**snap, "avwap_90": snap["close"] * 0.95, "avwap_90_slope": -0.3}
        self.assertIsNone(WL.check_promotion_trigger(entry, falling))
        # Kill switch disables guard cleanly
        with patch.dict(os.environ, {"STOCKYA_AVWAP_PROMO_GUARD": "0"}):
            self.assertEqual(WL.check_promotion_trigger(entry, falling), "breakout")

    def test_persistent_active_buy_safe_missed_and_failed_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_file = Path(td) / "wl.json"
            sym = "PERSIST.NS"
            df_br = _make_early_base_df(breakout_last_bar=True, climax_last_bar=False)
            # Pre-seed armed watchlist entry
            WL.save_state({
                "schema_version": 2,
                "last_updated_date": "2026-12-08",
                "active": {
                    sym: {
                        "symbol": sym,
                        "added_date": "2026-12-01",
                        "added_price": 108.0,
                        "support_floor": 104.0,
                        "days_watched": WL.MIN_WATCH_DAYS,
                        "mf_bad_streak": 0,
                        "delivery_weak_streak": 0,
                        "last_seen_date": "2026-12-08",
                    }
                },
                "active_buys": {},
                "cooldowns": {},
                "recent_drops": [],
                "recent_promotions": [],
                "recent_failed_buys": [],
            }, state_file)

            # Day 1: Promotes to Persistent Active BUY in SAFE_ENTRY (+0%)
            promos, snap1 = WL.update_watchlist_from_run(
                today_iso="2026-12-09",
                results=[_pr(sym, df_br, br_passed=True)],
                delivery_lookup={},
                state_path=state_file,
            )
            self.assertEqual(len(promos), 1)
            self.assertEqual(snap1["stats"]["active_buys_total"], 1)
            self.assertEqual(snap1["stats"]["safe_entry_count"], 1)
            ab1 = snap1["active_buys"][0]
            self.assertEqual(ab1["entry_status"], "safe_entry")
            self.assertIn("metrics", ab1)
            self.assertIn("review_zone_20", ab1)
            self.assertIn("review_zone_25", ab1)
            self.assertIn("review_zone_50", ab1)
            self.assertEqual(snap1["max_hold_days"], WL.ACTIVE_BUY_MAX_HOLD_DAYS)

            # Day 2: Price rallies +8% above trigger -> stays LIVE, flips to MISSED_EARLY_ENTRY!
            df_run = df_br.copy()
            trig_px = float(df_br["Close"].iloc[-1])
            df_run.iloc[-1, df_run.columns.get_loc("Close")] = trig_px * 1.08
            df_run.iloc[-1, df_run.columns.get_loc("High")] = trig_px * 1.09
            df_run.iloc[-1, df_run.columns.get_loc("Low")] = trig_px * 1.05
            _, snap2 = WL.update_watchlist_from_run(
                today_iso="2026-12-10",
                results=[_pr(sym, df_run)],
                delivery_lookup={},
                state_path=state_file,
            )
            self.assertEqual(snap2["stats"]["active_buys_total"], 1)
            self.assertEqual(snap2["stats"]["missed_entry_count"], 1)
            self.assertEqual(snap2["active_buys"][0]["entry_status"], "missed_early_entry")

            # Day 3: Price crashes below support floor (< 104 * 0.985) -> evicted as failed_breakout!
            df_fail = df_br.copy()
            df_fail.iloc[-1, df_fail.columns.get_loc("Close")] = 99.0
            df_fail.iloc[-1, df_fail.columns.get_loc("Low")] = 98.0
            _, snap3 = WL.update_watchlist_from_run(
                today_iso="2026-12-11",
                results=[_pr(sym, df_fail)],
                delivery_lookup={},
                state_path=state_file,
            )
            self.assertEqual(snap3["stats"]["active_buys_total"], 0)
            self.assertEqual(snap3["stats"]["failed_buys_today"], 1)
            self.assertEqual(snap3["failed_buys_today"][0]["reason"], "failed_breakout")

    def test_any_day_multi_session_replay_recovers_missed_days(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_file = Path(td) / "wl.json"
            sym = "REPLAY.NS"
            df_base = _make_early_base_df(breakout_last_bar=False)
            # Last updated 4 business days prior to final bar
            d_prev = df_base.index[-5].strftime("%Y-%m-%d")
            d_final = df_base.index[-1].strftime("%Y-%m-%d")
            WL.save_state({
                "schema_version": 2,
                "last_updated_date": d_prev,
                "active": {
                    sym: {
                        "symbol": sym,
                        "added_date": d_prev,
                        "added_price": float(df_base["Close"].iloc[-5]),
                        "support_floor": float(df_base["Low"].iloc[-25:-5].min()),
                        "days_watched": 6,
                        "mf_bad_streak": 0,
                        "delivery_weak_streak": 0,
                        "last_seen_date": d_prev,
                    }
                },
                "active_buys": {},
                "cooldowns": {},
                "recent_drops": [],
                "recent_promotions": [],
                "recent_failed_buys": [],
            }, state_file)

            _, snap = WL.update_watchlist_from_run(
                today_iso=d_final,
                results=[_pr(sym, df_base)],
                delivery_lookup={},
                state_path=state_file,
            )
            # 3 intermediate missed sessions replayed + today = 4 increments -> days_watched == 10 (ARMED!)
            self.assertEqual(snap["stats"]["replayed_sessions"], 3)
            self.assertEqual(snap["active"][0]["days_watched"], WL.MIN_WATCH_DAYS)
            self.assertTrue(snap["active"][0]["armed"])

    def test_latest_completed_trading_day_rolls_weekends_to_friday(self) -> None:
        from backend.trading_day import latest_completed_trading_day_iso
        # 2026-12-18 is Friday, 19 is Sat, 20 is Sun, 21 is Mon
        self.assertEqual(latest_completed_trading_day_iso("2026-12-18"), "2026-12-18")
        self.assertEqual(latest_completed_trading_day_iso("2026-12-19"), "2026-12-18")
        self.assertEqual(latest_completed_trading_day_iso("2026-12-20"), "2026-12-18")
        self.assertEqual(latest_completed_trading_day_iso("2026-12-21"), "2026-12-21")

    def test_precomputed_causal_arrays_match_slice_snapshot_exactly(self) -> None:
        df = _make_early_base_df(280, breakout_last_bar=True)
        pre = WL._precompute_causal_arrays(df)
        for end_idx in (225, 245, 279):
            direct = WL.compute_bar_snapshot(df.iloc[: end_idx + 1])
            fast = WL.compute_bar_snapshot(df, _precomputed=pre, _end_idx=end_idx)
            self.assertIsNotNone(direct)
            self.assertIsNotNone(fast)
            self.assertEqual(set(direct.keys()), set(fast.keys()))
            for k in direct:
                v1, v2 = direct[k], fast[k]
                if isinstance(v1, float) and isinstance(v2, float):
                    self.assertAlmostEqual(v1, v2, places=8, msg=f"mismatch on {k}@{end_idx}")
                else:
                    self.assertEqual(v1, v2, msg=f"mismatch on {k}@{end_idx}")

    def test_watchlist_uses_single_batch_delivery_load_and_shared_run_lock(self) -> None:
        from backend import catchup, delivery, orchestrator
        from middleware import picks as mw_picks

        # Shared single-flight lock prevents catchup & /api/picks from overlapping
        self.assertIs(mw_picks._GEN_LOCK, orchestrator.PIPELINE_RUN_LOCK)
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("STOCKYA_CATCHUP_MAX_DAYS", None)
            self.assertEqual(catchup._default_catchup_max_days(), 1)

        # update_watchlist_from_run loads delivery corpus ONCE via all_advisories()
        df_base = _make_early_base_df(260)
        with tempfile.TemporaryDirectory() as td:
            state_file = Path(td) / "wl.json"
            with patch.object(delivery, "all_advisories", return_value={}) as m_batch, \
                 patch.object(delivery, "delivery_advisory", side_effect=AssertionError("per-symbol call!")) as m_single:
                WL.update_watchlist_from_run(
                    today_iso="2026-12-25",
                    results=[_pr("A.NS", df_base), _pr("B.NS", df_base)],
                    state_path=state_file,
                )
            self.assertEqual(m_batch.call_count, 1)
            self.assertEqual(m_single.call_count, 0)


if __name__ == "__main__":
    unittest.main()
