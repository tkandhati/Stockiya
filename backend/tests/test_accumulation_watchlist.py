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

    def test_daily_replay_matches_live_on_dv_veto_and_point_in_time_delivery(self) -> None:
        """Fix #1: Opening after a missed session must enforce [DV] distribution
        veto and point-in-time weak delivery identically to a live scan."""
        from backend import delivery as D
        from backend.pipeline import PipelineContext
        from backend.stages import distribution_veto as DV

        # 1) Distribution-day cluster blocks BOTH live and replay on signal date
        df_dv = _make_early_base_df(262, breakout_last_bar=False)
        # Plant 3 heavy-volume down-close days inside trailing 15 bars before
        # a clean breakout on bar -2 (signal date), followed by a quiet bar -1 (today)
        prior_adv20 = float(df_dv["Volume"].iloc[-37:-17].mean())
        for off in (-8, -6, -4):
            df_dv.iloc[off, df_dv.columns.get_loc("Close")] = float(df_dv["Close"].iloc[off - 1]) * 0.99
            df_dv.iloc[off, df_dv.columns.get_loc("Low")] = float(df_dv["Close"].iloc[off]) * 0.995
            df_dv.iloc[off, df_dv.columns.get_loc("Volume")] = prior_adv20 * 1.4
        # Make bar -2 (signal_date) a clean breakout bar
        prior_hi = float(df_dv["High"].iloc[-22:-2].max())
        df_dv.iloc[-2, df_dv.columns.get_loc("Close")] = prior_hi * 1.02
        df_dv.iloc[-2, df_dv.columns.get_loc("Low")] = prior_hi * 0.995
        df_dv.iloc[-2, df_dv.columns.get_loc("High")] = prior_hi * 1.024
        df_dv.iloc[-2, df_dv.columns.get_loc("Open")] = prior_hi
        df_dv.iloc[-2, df_dv.columns.get_loc("Volume")] = float(df_dv["Volume"].iloc[-52:-2].mean()) * 2.0
        # Bar -1 (today) holds quietly
        df_dv.iloc[-1, df_dv.columns.get_loc("Close")] = prior_hi * 1.02
        df_dv.iloc[-1, df_dv.columns.get_loc("High")] = prior_hi * 1.025
        df_dv.iloc[-1, df_dv.columns.get_loc("Low")] = prior_hi * 1.01
        df_dv.iloc[-1, df_dv.columns.get_loc("Volume")] = prior_adv20 * 0.7

        d_prev = df_dv.index[-3].strftime("%Y-%m-%d")
        d_sig = df_dv.index[-2].strftime("%Y-%m-%d")
        d_today = df_dv.index[-1].strftime("%Y-%m-%d")

        # Confirm live [DV] blocks on d_sig
        ctx = PipelineContext(symbol="DVTEST.NS", trace_id="dv-test", today_iso=d_sig, ohlcv=df_dv.iloc[:-1])
        dv_res = DV.run(ctx)
        self.assertFalse(dv_res.passed, "fixture must trip live [DV] dist_day_cluster")

        with tempfile.TemporaryDirectory() as td:
            st_path = Path(td) / "wl.json"
            WL.save_state({
                "schema_version": 2,
                "last_updated_date": d_prev,
                "active": {
                    "DVTEST.NS": {
                        "symbol": "DVTEST.NS",
                        "added_date": "2025-11-01",
                        "added_price": 106.0,
                        "support_floor": 100.0,
                        "days_watched": WL.MIN_WATCH_DAYS,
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
            }, st_path)
            _, snap = WL.update_watchlist_from_run(
                today_iso=d_today,
                results=[_pr("DVTEST.NS", df_dv)],
                delivery_lookup={},
                state_path=st_path,
            )
            self.assertEqual(snap["stats"]["replayed_sessions"], 1)
            self.assertEqual(snap["stats"]["active_buys_total"], 0)

        # 2) Point-in-time weak delivery on d_sig blocks replay even if d_today has strong delivery!
        df_clean = _make_early_base_df(261, breakout_last_bar=True)
        # Append one quiet follow-up day so the breakout day is replayed!
        next_dt = df_clean.index[-1] + pd.offsets.BDay(1)
        last_cl = float(df_clean["Close"].iloc[-1])
        extra = pd.DataFrame(
            {"Open": [last_cl], "High": [last_cl * 1.005], "Low": [last_cl * 0.995],
             "Close": [last_cl], "Volume": [800_000.0]},
            index=[next_dt],
        )
        df_2 = pd.concat([df_clean, extra])
        d_prev2 = df_2.index[-3].strftime("%Y-%m-%d")
        d_sig2 = df_2.index[-2].strftime("%Y-%m-%d")
        d_today2 = df_2.index[-1].strftime("%Y-%m-%d")

        with tempfile.TemporaryDirectory() as td:
            deliv_dir = Path(td) / "delivery"
            deliv_dir.mkdir()
            (deliv_dir / f"delivery_{d_sig2}.csv").write_text(
                "20,1,DELIVBLK,EQ,100000,25000,25.00\n", encoding="utf-8"
            )
            (deliv_dir / f"delivery_{d_today2}.csv").write_text(
                "20,1,DELIVBLK,EQ,100000,72000,72.00\n", encoding="utf-8"
            )
            st_path = Path(td) / "wl2.json"
            WL.save_state({
                "schema_version": 2,
                "last_updated_date": d_prev2,
                "active": {
                    "DELIVBLK.NS": {
                        "symbol": "DELIVBLK.NS",
                        "added_date": "2025-11-01",
                        "added_price": 106.0,
                        "support_floor": 100.0,
                        "days_watched": WL.MIN_WATCH_DAYS,
                        "mf_bad_streak": 0,
                        "delivery_weak_streak": 0,
                        "last_seen_date": d_prev2,
                    }
                },
                "active_buys": {},
                "cooldowns": {},
                "recent_drops": [],
                "recent_promotions": [],
                "recent_failed_buys": [],
            }, st_path)
            with patch.object(D, "_DELIVERY_DIR", deliv_dir):
                _, snap_deliv = WL.update_watchlist_from_run(
                    today_iso=d_today2,
                    results=[_pr("DELIVBLK.NS", df_2)],
                    state_path=st_path,
                )
            self.assertEqual(snap_deliv["stats"]["replayed_sessions"], 1)
            self.assertEqual(snap_deliv["stats"]["active_buys_total"], 0)

    def test_daily_actionable_badges_downgrade_drawdown_warning_and_stale(self) -> None:
        """Fix #2: Never stamp green SAFE_ENTRY on deep drawdown (-12%),
        selling_warning, weekly alert, or missing/stale EOD data."""
        self.assertEqual(WL.classify_daily_entry_status(2.0, "intact"), "safe_entry")
        self.assertEqual(WL.classify_daily_entry_status(6.5, "intact"), "missed_early_entry")
        self.assertEqual(WL.classify_daily_entry_status(-12.0, "intact"), "review")
        self.assertEqual(WL.classify_daily_entry_status(-12.0, "selling_warning"), "review")
        self.assertEqual(WL.classify_daily_entry_status(1.0, "selling_warning"), "review")
        self.assertEqual(WL.classify_daily_entry_status(1.0, "intact", "weakening"), "review")
        self.assertEqual(WL.classify_daily_entry_status(1.0, "intact", "exit_alert"), "review")
        self.assertEqual(WL.classify_daily_entry_status(1.0, "intact", is_stale=True), "stale")

        # Stale symbol missing from today's run flips from safe_entry -> stale
        with tempfile.TemporaryDirectory() as td:
            st_path = Path(td) / "wl.json"
            df_fresh = _make_early_base_df(260)
            WL.save_state({
                "schema_version": 2,
                "last_updated_date": "2026-12-23",
                "active": {},
                "active_buys": {
                    "MISSING.NS": {
                        "symbol": "MISSING.NS",
                        "promoted_date": "2026-12-10",
                        "trigger_price": 100.0,
                        "current_price": 102.0,
                        "pct_from_trigger": 2.0,
                        "entry_status": "safe_entry",
                        "flow_status": "intact",
                        "support_floor": 95.0,
                        "days_since_promotion": 8,
                        "last_seen_date": "2026-12-23",
                    }
                },
                "cooldowns": {},
                "recent_drops": [],
                "recent_promotions": [],
                "recent_failed_buys": [],
            }, st_path)
            _, snap = WL.update_watchlist_from_run(
                today_iso="2026-12-24",
                results=[_pr("OTHER.NS", df_fresh)],
                delivery_lookup={},
                state_path=st_path,
            )
            self.assertEqual(snap["stats"]["safe_entry_count"], 0)
            self.assertEqual(snap["stats"]["stale_count"], 1)
            self.assertEqual(snap["active_buys"][0]["entry_status"], "stale")
            self.assertTrue(snap["active_buys"][0]["stale"])

        # Reconcile helper downgrades safe_entry -> review when weekly alert attaches
        snap_demo = {
            "active_buys": [{
                "symbol": "WARN.NS",
                "pct_from_trigger": 1.5,
                "flow_status": "intact",
                "entry_status": "safe_entry",
                "stale": False,
                "weekly_exit_alert": {"tier": "weakening"},
            }],
            "stats": {},
        }
        WL.refresh_daily_active_buys_summary(snap_demo)
        self.assertEqual(snap_demo["active_buys"][0]["entry_status"], "review")
        self.assertEqual(snap_demo["stats"]["safe_entry_count"], 0)
        self.assertEqual(snap_demo["stats"]["review_count"], 1)

    def test_board_journal_records_daily_weekly_overlap_idempotently(self) -> None:
        """Fix #4: Durable append-only journal captures Daily-only, Weekly-only,
        and Overlap promotions + exits without duplicating on refresh."""
        from backend import board_journal as BJ

        daily_snap = {
            "active_buys": [
                {"symbol": "DAILYONLY.NS", "promoted_date": "2026-12-20", "trigger_price": 100.0, "support_floor": 92.0, "trigger_kind": "breakout", "watch_score": 78},
                {"symbol": "BOTH.NS", "promoted_date": "2026-12-19", "trigger_price": 200.0, "support_floor": 185.0, "trigger_kind": "pocket_pivot", "watch_score": 82},
            ],
            "promoted_today": [],
            "recent_promotions": [],
            "failed_buys_today": [],
            "recent_failed_buys": [
                {"symbol": "DAILYONLY.NS", "promoted_date": "2026-11-01", "dropped_date": "2026-12-15", "added_price": 100.0, "drop_price": 115.0, "change_pct": 15.0, "days_watched": 30, "reason": "trend_broken", "reason_label": "Lost 150d MA"},
            ],
        }
        weekly_snap = {
            "pocket_pivot_enabled": True,
            "active_buys": [
                {"symbol": "WEEKLYONLY.NS", "promoted_week": "2026-12-18", "trigger_price": 500.0, "support_floor": 460.0, "score": 75},
                {"symbol": "BOTH.NS", "promoted_week": "2026-12-18", "trigger_price": 202.0, "support_floor": 184.0, "score": 80},
            ],
            "recent_exits": [
                {"symbol": "WEEKLYONLY.NS", "promoted_week": "2026-09-04", "exit_week": "2026-12-11", "weeks_held": 14, "trigger_price": 400.0, "exit_price": 380.0, "return_pct": -5.0, "reason": "stage4_30w_rollover", "reason_label": "Stage-4"},
            ],
        }

        with tempfile.TemporaryDirectory() as td:
            jpath = Path(td) / "board_journal.jsonl"
            n1 = BJ.record_boards_from_run(
                today_iso="2026-12-25",
                daily_snapshot=daily_snap,
                weekly_snapshot=weekly_snap,
                path=jpath,
            )
            self.assertEqual(n1, 6)  # 4 promotes + 2 exits
            # Idempotent on same-day refresh!
            n2 = BJ.record_boards_from_run(
                today_iso="2026-12-25",
                daily_snapshot=daily_snap,
                weekly_snapshot=weekly_snap,
                path=jpath,
            )
            self.assertEqual(n2, 0)

            summary = BJ.summarize_journal(jpath)
            self.assertEqual(summary["total_events"], 6)
            self.assertEqual(summary["cohorts"]["daily_only"]["promotions"], 1)
            self.assertEqual(summary["cohorts"]["daily_only"]["exits"], 1)
            self.assertEqual(summary["cohorts"]["daily_only"]["mean_return_pct"], 15.0)
            self.assertEqual(summary["cohorts"]["weekly_only"]["promotions"], 1)
            self.assertEqual(summary["cohorts"]["weekly_only"]["exits"], 1)
            self.assertEqual(summary["cohorts"]["weekly_only"]["mean_return_pct"], -5.0)
            self.assertEqual(summary["cohorts"]["overlap"]["promotions"], 2)  # BOTH on daily + weekly

    def test_daily_stale_bar_blocked_from_promoting_before_stale_marking(self) -> None:
        """Fix #2: A lagging ticker (last bar yesterday while universe is at today,
        or single ticker whose last bar == prior_updated_date) must NEVER promote
        yesterday's breakout bar as today's BUY."""
        df_br = _make_early_base_df(260, breakout_last_bar=True)
        d_yest = df_br.index[-1].strftime("%Y-%m-%d")
        d_today_ts = df_br.index[-1] + pd.offsets.BDay(1)
        d_today = d_today_ts.strftime("%Y-%m-%d")

        # Fresh stock has today's bar; STALE.NS stops at yesterday's breakout bar!
        df_fresh = pd.concat([
            df_br,
            pd.DataFrame(
                {"Open": [110.0], "High": [111.0], "Low": [109.0], "Close": [110.5], "Volume": [900_000.0]},
                index=[d_today_ts],
            ),
        ])

        with tempfile.TemporaryDirectory() as td:
            st_path = Path(td) / "wl_multi.json"
            WL.save_state({
                "schema_version": 2,
                "last_updated_date": df_br.index[-2].strftime("%Y-%m-%d"),
                "active": {
                    "STALE.NS": {
                        "symbol": "STALE.NS",
                        "added_date": "2025-11-01",
                        "added_price": 106.0,
                        "support_floor": 100.0,
                        "days_watched": WL.MIN_WATCH_DAYS,
                        "mf_bad_streak": 0,
                        "delivery_weak_streak": 0,
                        "last_seen_date": df_br.index[-2].strftime("%Y-%m-%d"),
                    }
                },
                "active_buys": {},
                "cooldowns": {},
                "recent_drops": [],
                "recent_promotions": [],
                "recent_failed_buys": [],
            }, st_path)
            # Note: d_yest would replay if last_updated < d_yest; set last_updated == d_yest
            # so ONLY today's live step runs, with STALE.NS stuck at d_yest!
            st = WL.load_state(st_path)
            st["last_updated_date"] = d_yest
            st["active"]["STALE.NS"]["last_seen_date"] = d_yest
            WL.save_state(st, st_path)

            promos, snap = WL.update_watchlist_from_run(
                today_iso=d_today,
                results=[_pr("STALE.NS", df_br, br_passed=True), _pr("FRESH.NS", df_fresh)],
                delivery_lookup={},
                state_path=st_path,
            )
            self.assertEqual(promos, [])
            self.assertEqual(snap["stats"]["active_buys_total"], 0)
            self.assertEqual(snap["stats"]["promoted_today"], 0)
            # STALE.NS stays on watchlist at unchanged days_watched (not incremented!)
            stale_w = [e for e in snap["active"] if e["symbol"] == "STALE.NS"][0]
            self.assertEqual(stale_w["days_watched"], WL.MIN_WATCH_DAYS)

            # Same-day refresh with ONLY STALE.NS still must NOT promote d_yest!
            promos_r, snap_r = WL.update_watchlist_from_run(
                today_iso=d_today,
                results=[_pr("STALE.NS", df_br, br_passed=True)],
                delivery_lookup={},
                state_path=st_path,
            )
            self.assertEqual(promos_r, [])
            self.assertEqual(snap_r["stats"]["active_buys_total"], 0)

            # Clean single-ticker stale run (ONLY STALE.NS, stuck at d_yest == last_updated):
            # still must NOT promote AND must preserve last_updated_date == d_yest!
            st_single = Path(td) / "wl_single.json"
            WL.save_state({
                "schema_version": 2,
                "last_updated_date": d_yest,
                "active": {
                    "STALE.NS": {
                        "symbol": "STALE.NS",
                        "added_date": "2025-11-01",
                        "added_price": 106.0,
                        "support_floor": 100.0,
                        "days_watched": WL.MIN_WATCH_DAYS,
                        "mf_bad_streak": 0,
                        "delivery_weak_streak": 0,
                        "last_seen_date": d_yest,
                    }
                },
                "active_buys": {},
                "cooldowns": {},
                "recent_drops": [],
                "recent_promotions": [],
                "recent_failed_buys": [],
            }, st_single)
            promos_s, snap_s = WL.update_watchlist_from_run(
                today_iso=d_today,
                results=[_pr("STALE.NS", df_br, br_passed=True)],
                delivery_lookup={},
                state_path=st_single,
            )
            self.assertEqual(promos_s, [])
            self.assertEqual(snap_s["stats"]["active_buys_total"], 0)
            self.assertEqual(WL.load_state(st_single)["last_updated_date"], d_yest)

    def test_journal_locks_exit_to_entry_cohort_and_records_simulated_fills(self) -> None:
        """Fix #4: A BUY opened as daily_only whose symbol later appears on Weekly
        must still log its loss under daily_only (never Overlap), with simulated
        next-session OPEN fills and 30 bps net returns."""
        from backend import board_journal as BJ

        idx = pd.to_datetime(["2026-12-10", "2026-12-11", "2026-12-18", "2026-12-23", "2026-12-24"])
        df_drift = pd.DataFrame(
            {
                "Open": [99.0, 102.0, 104.0, 96.0, 95.0],
                "High": [101.0, 104.0, 106.0, 97.0, 96.0],
                "Low": [98.0, 101.0, 102.0, 93.0, 94.0],
                "Close": [100.0, 103.0, 105.0, 94.0, 95.5],
                "Volume": [1_000_000.0] * 5,
            },
            index=idx,
        )

        with tempfile.TemporaryDirectory() as td:
            jpath = Path(td) / "journal.jsonl"
            # Step 1 (2026-12-10): DRIFT promotes on Daily ONLY (not on Weekly)
            BJ.record_boards_from_run(
                today_iso="2026-12-10",
                daily_snapshot={
                    "active_buys": [{
                        "symbol": "DRIFT.NS", "promoted_date": "2026-12-10",
                        "trigger_price": 100.0, "support_floor": 95.0, "trigger_kind": "breakout",
                    }],
                },
                weekly_snapshot={"active_buys": [], "recent_exits": []},
                results=[_pr("DRIFT.NS", df_drift.iloc[:1])],
                path=jpath,
            )
            # Step 2 (2026-12-18): Next-open bar (102.0 on 12-11) landed AND Weekly now also triggers DRIFT
            BJ.record_boards_from_run(
                today_iso="2026-12-18",
                daily_snapshot={
                    "active_buys": [{
                        "symbol": "DRIFT.NS", "promoted_date": "2026-12-10",
                        "trigger_price": 100.0, "support_floor": 95.0, "trigger_kind": "breakout",
                    }],
                },
                weekly_snapshot={
                    "active_buys": [{
                        "symbol": "DRIFT.NS", "promoted_week": "2026-12-18",
                        "trigger_price": 105.0, "support_floor": 99.0, "score": 78,
                    }],
                    "recent_exits": [],
                },
                results=[_pr("DRIFT.NS", df_drift.iloc[:3])],
                path=jpath,
            )
            # Step 3 (2026-12-24): Daily exits DRIFT on 2026-12-23 at 94.0 (-6.0%) while Weekly is STILL open!
            # Next-session Open after 2026-12-23 is 95.0 on 2026-12-24.
            BJ.record_boards_from_run(
                today_iso="2026-12-24",
                daily_snapshot={
                    "active_buys": [],
                    "failed_buys_today": [{
                        "symbol": "DRIFT.NS", "promoted_date": "2026-12-10",
                        "dropped_date": "2026-12-23", "added_price": 100.0,
                        "drop_price": 94.0, "change_pct": -6.0, "days_watched": 9,
                        "reason": "failed_breakout", "reason_label": "Failed breakout",
                    }],
                },
                weekly_snapshot={
                    "active_buys": [{
                        "symbol": "DRIFT.NS", "promoted_week": "2026-12-18",
                        "trigger_price": 105.0, "support_floor": 99.0, "score": 78,
                    }],
                    "recent_exits": [],
                },
                results=[_pr("DRIFT.NS", df_drift)],
                path=jpath,
            )

            s = BJ.summarize_journal(jpath)
            # Daily entry & exit MUST both stay in daily_only (NEVER leaked into overlap!)
            self.assertEqual(s["cohorts"]["daily_only"]["promotions"], 1)
            self.assertEqual(s["cohorts"]["daily_only"]["filled"], 1)
            self.assertEqual(s["cohorts"]["daily_only"]["exits"], 1)
            self.assertEqual(s["cohorts"]["daily_only"]["mean_return_pct"], -6.0)
            expected_net = round((95.0 / 102.0 - 1.0) * 100.0 - 0.30, 2)
            self.assertAlmostEqual(s["cohorts"]["daily_only"]["sim_mean_net_return_pct"], expected_net, places=2)
            # Overlap has ONLY the Weekly entry (0 exits — Daily's loss NOT attributed here!)
            self.assertEqual(s["cohorts"]["overlap"]["promotions"], 1)
            self.assertEqual(s["cohorts"]["overlap"]["exits"], 0)

    def test_bhavcopy_2_for_1_split_adjusts_ohlcv_and_state_preventing_false_exit(self) -> None:
        """Fix #3: On an NSE 2-for-1 split (PREV_CLOSE halved vs prior Close),
        bhavcopy pivot scales historical OHLCV + saved Daily/Weekly levels so
        the Active BUY stays intact (NO false failed_breakout), while a genuine
        -50% crash (PREV_CLOSE unchanged) is NOT adjusted and still exits."""
        from datetime import date
        from backend import bhavcopy_fetch as BF, corporate_actions as CA, weekly_accumulation as WA

        df_pre = _make_early_base_df(260, breakout_last_bar=True)
        # Re-index cleanly to end on 2026-12-14 (Monday), split ex-date = 2026-12-15 (Tuesday)
        df_pre.index = pd.bdate_range(end="2026-12-14", periods=len(df_pre))
        pre_close = float(df_pre["Close"].iloc[-1])
        pre_vol = int(round(float(df_pre["Volume"].iloc[-1])))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ohlcv_d = root / "ohlcv"
            deliv_d = root / "delivery"
            raw_d = root / "raw"
            ohlcv_d.mkdir()
            deliv_d.mkdir()
            raw_d.mkdir()
            d_state_p = root / "wl.json"
            w_state_p = root / "wk.json"
            ca_p = root / "applied_ca.json"

            # Write pre-split OHLCV for SPLITCO.NS and CRASHCO.NS
            for sym in ("SPLITCO.NS", "CRASHCO.NS"):
                out_df = df_pre.copy()
                out_df.insert(0, "Date", out_df.index.strftime("%Y-%m-%d"))
                out_df["Volume"] = out_df["Volume"].round().astype("int64")
                out_df.to_csv(ohlcv_d / f"{sym}.csv", index=False)

            # Seed pre-split Active BUYs on BOTH Daily and Weekly boards
            WL.save_state({
                "schema_version": 2,
                "last_updated_date": "2026-12-14",
                "active": {},
                "active_buys": {
                    "SPLITCO.NS": {
                        "symbol": "SPLITCO.NS", "promoted_date": "2026-12-14",
                        "trigger_price": round(pre_close, 2), "current_price": round(pre_close, 2),
                        "support_floor": round(pre_close * 0.94, 2),
                        "base60_floor": round(pre_close * 0.90, 2),
                        "days_since_promotion": 0, "mf_bad_streak": 0, "last_seen_date": "2026-12-14",
                    },
                    "CRASHCO.NS": {
                        "symbol": "CRASHCO.NS", "promoted_date": "2026-12-14",
                        "trigger_price": round(pre_close, 2), "current_price": round(pre_close, 2),
                        "support_floor": round(pre_close * 0.94, 2),
                        "base60_floor": round(pre_close * 0.90, 2),
                        "days_since_promotion": 0, "mf_bad_streak": 0, "last_seen_date": "2026-12-14",
                    },
                },
                "cooldowns": {}, "recent_drops": [], "recent_promotions": [], "recent_failed_buys": [],
            }, d_state_p)
            WA.save_weekly_state({
                "schema_version": 1,
                "last_completed_week": "2026-12-11",
                "active_buys": {
                    "SPLITCO.NS": {
                        "symbol": "SPLITCO.NS", "promoted_week": "2026-12-11",
                        "trigger_price": round(pre_close, 2), "current_price": round(pre_close, 2),
                        "support_floor": round(pre_close * 0.93, 2),
                        "weeks_active": 1, "last_week_ending": "2026-12-11",
                    }
                },
                "cooldowns": {}, "recent_exits": [],
            }, w_state_p)

            # NSE bhavcopy on 2026-12-15:
            # - SPLITCO: 2-for-1 split -> NSE adjusts PREV_CLOSE = pre_close/2; trades up +1% at 0.505*pre_close
            # - CRASHCO: real -50% crash -> NSE keeps PREV_CLOSE = pre_close; crashes to 0.50*pre_close
            half = pre_close / 2.0
            raw_csv = (
                "SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, CLOSE_PRICE, TTL_TRD_QNTY, DELIV_QTY, DELIV_PER\n"
                f"SPLITCO, EQ, 15-Dec-2026, {half:.4f}, {half*1.005:.4f}, {half*1.02:.4f}, {half*1.00:.4f}, {half*1.01:.4f}, {pre_vol*2}, {pre_vol}, 50.0\n"
                f"CRASHCO, EQ, 15-Dec-2026, {pre_close:.4f}, {half*1.02:.4f}, {half*1.03:.4f}, {half*0.98:.4f}, {half:.4f}, {pre_vol*2}, {pre_vol}, 50.0\n"
            )
            (raw_d / "sec_bhavdata_full_15122026.csv").write_text(raw_csv, encoding="utf-8")

            with patch.object(BF, "ohlcv_dir", return_value=ohlcv_d), \
                 patch.object(BF, "delivery_dir", return_value=deliv_d), \
                 patch.object(BF, "_raw_dir", return_value=raw_d), \
                 patch.object(CA, "APPLIED_ACTIONS_PATH", ca_p), \
                 patch.object(WL, "WATCHLIST_PATH", d_state_p), \
                 patch.object(WA, "WEEKLY_STATE_PATH", w_state_p):
                piv = BF.pivot_and_merge(["SPLITCO.NS", "CRASHCO.NS"], date(2025, 9, 1), date(2026, 12, 15))
                self.assertEqual(piv["splits_adjusted"], 1)
                # Idempotent on re-run: zero double scaling!
                piv2 = BF.pivot_and_merge(["SPLITCO.NS", "CRASHCO.NS"], date(2025, 9, 1), date(2026, 12, 15))
                self.assertEqual(piv2["splits_adjusted"], 0)

            # Verify SPLITCO saved floors halved on BOTH Daily & Weekly boards; CRASHCO untouched!
            d_st = WL.load_state(d_state_p)
            self.assertAlmostEqual(d_st["active_buys"]["SPLITCO.NS"]["trigger_price"], round(half, 2), places=1)
            self.assertAlmostEqual(d_st["active_buys"]["SPLITCO.NS"]["support_floor"], round(pre_close * 0.94 * 0.5, 2), places=1)
            self.assertAlmostEqual(d_st["active_buys"]["CRASHCO.NS"]["trigger_price"], round(pre_close, 2), places=1)
            w_st = WA.load_weekly_state(w_state_p)
            self.assertAlmostEqual(w_st["active_buys"]["SPLITCO.NS"]["trigger_price"], round(half, 2), places=1)

            # Run Daily engine on 2026-12-15 using the adjusted CSVs:
            # SPLITCO stays ALIVE (SAFE ENTRY, +1.0%!) while CRASHCO properly exits as failed_breakout!
            df_split_adj = pd.read_csv(ohlcv_d / "SPLITCO.NS.csv", parse_dates=["Date"], index_col="Date")
            df_crash_adj = pd.read_csv(ohlcv_d / "CRASHCO.NS.csv", parse_dates=["Date"], index_col="Date")
            _, snap_post = WL.update_watchlist_from_run(
                today_iso="2026-12-15",
                results=[_pr("SPLITCO.NS", df_split_adj), _pr("CRASHCO.NS", df_crash_adj)],
                delivery_lookup={},
                state_path=d_state_p,
            )
            live_syms = [b["symbol"] for b in snap_post["active_buys"]]
            self.assertIn("SPLITCO.NS", live_syms)
            self.assertNotIn("CRASHCO.NS", live_syms)
            split_row = [b for b in snap_post["active_buys"] if b["symbol"] == "SPLITCO.NS"][0]
            self.assertEqual(split_row["entry_status"], "safe_entry")
            self.assertEqual(snap_post["failed_buys_today"][0]["symbol"], "CRASHCO.NS")
            self.assertEqual(snap_post["failed_buys_today"][0]["reason"], "failed_breakout")

    def test_missing_sessions_data_gap_never_triggers_false_split_adjustment(self) -> None:
        """Regression #2: A 2-session data gap (Mon Close=100 -> Tue/Wed missing ->
        Thu PrevClose=81) must NOT rewrite historical Close 100 -> 81 as a fake
        split. Genuine splits after consecutive sessions or verified NSE holidays
        still adjust cleanly."""
        from datetime import date
        from backend import bhavcopy_fetch as BF, corporate_actions as CA

        # Monday 2026-12-07 close = 100.0; Tue 12-08 & Wed 12-09 missing (2-session gap);
        # Thu 2026-12-10 arrives with NSE PrevClose = 81.0 (from missing Wed close).
        existing = pd.DataFrame({
            "Date": ["2026-12-04", "2026-12-07"],
            "Open": [99.0, 100.0],
            "High": [101.0, 101.0],
            "Low": [98.0, 99.0],
            "Close": [100.0, 100.0],
            "Volume": [100_000, 100_000],
        })
        fresh_gap = pd.DataFrame({
            "Date": ["2026-12-10"],
            "PrevClose": [81.0],
            "Open": [80.5],
            "High": [82.0],
            "Low": [79.5],
            "Close": [80.5],
            "Volume": [120_000],
        })
        applied: dict = {}
        combined, detected = CA.detect_and_adjust_merged_df(
            "GAPCO.NS", existing, fresh_gap, applied,
        )
        self.assertEqual(detected, [])
        self.assertEqual(applied, {})
        # Historical Monday close MUST remain untouched at 100.0 (NOT rewritten to 81.0!)
        mon_row = combined[combined["Date"] == pd.Timestamp("2026-12-07")].iloc[0]
        self.assertAlmostEqual(float(mon_row["Close"]), 100.0, places=4)

        # Also verify end-to-end through bhavcopy_fetch.pivot_and_merge
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ohlcv_d, deliv_d, raw_d = root / "ohlcv", root / "delivery", root / "raw"
            ohlcv_d.mkdir(); deliv_d.mkdir(); raw_d.mkdir()
            ca_p = root / "ca.json"
            existing.to_csv(ohlcv_d / "GAPCO.NS.csv", index=False)
            (raw_d / "sec_bhavdata_full_10122026.csv").write_text(
                "SYMBOL, SERIES, DATE1, PREV_CLOSE, OPEN_PRICE, HIGH_PRICE, LOW_PRICE, CLOSE_PRICE, TTL_TRD_QNTY, DELIV_QTY, DELIV_PER\n"
                "GAPCO, EQ, 10-Dec-2026, 81.0, 80.5, 82.0, 79.5, 80.5, 120000, 60000, 50.0\n",
                encoding="utf-8",
            )
            with patch.object(BF, "ohlcv_dir", return_value=ohlcv_d), \
                 patch.object(BF, "delivery_dir", return_value=deliv_d), \
                 patch.object(BF, "_raw_dir", return_value=raw_d), \
                 patch.object(CA, "APPLIED_ACTIONS_PATH", ca_p):
                piv = BF.pivot_and_merge(["GAPCO.NS"], date(2026, 1, 1), date(2026, 12, 10))
                self.assertEqual(piv["splits_adjusted"], 0)
            after_df = pd.read_csv(ohlcv_d / "GAPCO.NS.csv")
            mon_after = after_df[after_df["Date"] == "2026-12-07"].iloc[0]
            self.assertAlmostEqual(float(mon_after["Close"]), 100.0, places=4)

        # Contrast: genuine 2-for-1 split right after a VERIFIED 1-day NSE holiday
        # (Tue 12-08 Close=100, Wed 12-09 in verified_holidays, Thu 12-10 PrevClose=50)
        ex_hol = pd.DataFrame({
            "Date": ["2026-12-08"],
            "Open": [99.0], "High": [101.0], "Low": [98.0], "Close": [100.0], "Volume": [100_000],
        })
        fr_split = pd.DataFrame({
            "Date": ["2026-12-10"],
            "PrevClose": [50.0], "Open": [50.5], "High": [51.0], "Low": [49.5], "Close": [50.5], "Volume": [200_000],
        })
        applied_hol: dict = {}
        comb_hol, det_hol = CA.detect_and_adjust_merged_df(
            "HOLSPLIT.NS", ex_hol, fr_split, applied_hol,
            verified_holidays={"2026-12-09"},
        )
        self.assertEqual(len(det_hol), 1)
        self.assertAlmostEqual(det_hol[0]["price_factor"], 0.5, places=4)
        tue_adj = comb_hol[comb_hol["Date"] == pd.Timestamp("2026-12-08")].iloc[0]
        self.assertAlmostEqual(float(tue_adj["Close"]), 50.0, places=4)

    def test_journal_normalizes_split_basis_and_leaves_exit_fill_pending_until_next_open(self) -> None:
        """Regression #3:
        1) Across a 2-for-1 split, journal entry and exit prices must be on the
           same basis (NOT -50.8% from mixing pre-split entry with post-split exit).
        2) When an exit fires at EOD before next session's OPEN exists, the exit
           fill must remain `pending` (NOT locked onto signal_close) and settle
           cleanly via an `exit_fill` event once the next session opens."""
        from backend import board_journal as BJ, corporate_actions as CA

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            jpath = root / "journal.jsonl"
            ca_p = root / "applied_ca.json"

            # Step 1 (2026-12-01): SPLITJ promotes at pre-split 1000.0
            df_d1 = pd.DataFrame(
                {"Open": [990.0], "High": [1010.0], "Low": [985.0], "Close": [1000.0], "Volume": [100_000.0]},
                index=pd.to_datetime(["2026-12-01"]),
            )
            BJ.record_boards_from_run(
                today_iso="2026-12-01",
                daily_snapshot={"active_buys": [{
                    "symbol": "SPLITJ.NS", "promoted_date": "2026-12-01",
                    "trigger_price": 1000.0, "support_floor": 950.0, "trigger_kind": "breakout",
                }]},
                weekly_snapshot={"active_buys": [], "recent_exits": []},
                results=[_pr("SPLITJ.NS", df_d1)],
                path=jpath,
                applied_actions_path=ca_p,
            )

            # Step 2 (2026-12-02): Entry fill arrives at pre-split Open = 1000.0
            df_d2 = pd.DataFrame(
                {"Open": [990.0, 1000.0], "High": [1010.0, 1020.0], "Low": [985.0, 995.0],
                 "Close": [1000.0, 1015.0], "Volume": [100_000.0, 110_000.0]},
                index=pd.to_datetime(["2026-12-01", "2026-12-02"]),
            )
            BJ.record_boards_from_run(
                today_iso="2026-12-02",
                daily_snapshot={"active_buys": [{
                    "symbol": "SPLITJ.NS", "promoted_date": "2026-12-01",
                    "trigger_price": 1000.0, "support_floor": 950.0, "trigger_kind": "breakout",
                }]},
                weekly_snapshot={"active_buys": [], "recent_exits": []},
                results=[_pr("SPLITJ.NS", df_d2)],
                path=jpath,
                applied_actions_path=ca_p,
            )

            # Step 3 (2026-12-10): 2-for-1 split recorded; OHLCV is now on post-split basis!
            CA.save_applied_actions({
                "SPLITJ.NS|2026-12-10": {
                    "symbol": "SPLITJ.NS", "ex_date": "2026-12-10", "price_factor": 0.5,
                    "source": "nse_bhavcopy_prev_close",
                }
            }, ca_p)

            # Step 4 (2026-12-15 EOD): Exit fires at post-split Close = 495.0; next open NOT here yet!
            # (Simulate post-split OHLCV ending on 2026-12-15, even without pre-split 12-02 row
            #  to also exercise the applied_corporate_actions fallback normalization!)
            df_d15_post = pd.DataFrame(
                {"Open": [502.0, 498.0], "High": [505.0, 500.0], "Low": [498.0, 493.0],
                 "Close": [500.0, 495.0], "Volume": [200_000.0, 210_000.0]},
                index=pd.to_datetime(["2026-12-14", "2026-12-15"]),
            )
            BJ.record_boards_from_run(
                today_iso="2026-12-15",
                daily_snapshot={
                    "active_buys": [],
                    "failed_buys_today": [{
                        "symbol": "SPLITJ.NS", "promoted_date": "2026-12-01",
                        "dropped_date": "2026-12-15", "added_price": 500.0,
                        "drop_price": 495.0, "change_pct": -1.0, "days_watched": 10,
                        "reason": "trend_broken", "reason_label": "Lost 150d MA",
                    }],
                },
                weekly_snapshot={"active_buys": [], "recent_exits": []},
                results=[_pr("SPLITJ.NS", df_d15_post)],
                path=jpath,
                applied_actions_path=ca_p,
            )

            # Verify exit fill is PENDING (not locked onto signal_close 495.0!)
            rows_d15 = BJ.read_journal(jpath)
            ex_row = [r for r in rows_d15 if r["event_type"] == "exit"][0]
            self.assertEqual(ex_row["sim_exit_basis"], "pending")
            self.assertIsNone(ex_row["sim_exit_price"])
            self.assertIsNone(ex_row["sim_net_return_pct"])
            self.assertAlmostEqual(ex_row["sim_entry_price"], 500.0, places=2)  # normalized 1000 * 0.5!
            sum_d15 = BJ.summarize_journal(jpath)
            self.assertEqual(sum_d15["cohorts"]["daily_only"]["exits"], 1)
            self.assertEqual(sum_d15["cohorts"]["daily_only"]["sim_exits_pending"], 1)
            self.assertEqual(sum_d15["cohorts"]["daily_only"]["sim_exits_filled"], 0)
            self.assertIsNone(sum_d15["cohorts"]["daily_only"]["sim_mean_net_return_pct"])

            # Step 5 (2026-12-16): Next-session Open arrives at post-split 505.0!
            df_d16_post = pd.DataFrame(
                {"Open": [502.0, 498.0, 505.0], "High": [505.0, 500.0, 510.0],
                 "Low": [498.0, 493.0, 500.0], "Close": [500.0, 495.0, 508.0],
                 "Volume": [200_000.0, 210_000.0, 220_000.0]},
                index=pd.to_datetime(["2026-12-14", "2026-12-15", "2026-12-16"]),
            )
            n_added = BJ.record_boards_from_run(
                today_iso="2026-12-16",
                daily_snapshot={"active_buys": [], "failed_buys_today": []},
                weekly_snapshot={"active_buys": [], "recent_exits": []},
                results=[_pr("SPLITJ.NS", df_d16_post)],
                path=jpath,
                applied_actions_path=ca_p,
            )
            self.assertEqual(n_added, 1)  # exactly 1 `exit_fill` event!
            rows_d16 = BJ.read_journal(jpath)
            ef = [r for r in rows_d16 if r["event_type"] == "exit_fill"][0]
            self.assertEqual(ef["sim_exit_basis"], "next_open")
            self.assertEqual(ef["sim_exit_date"], "2026-12-16")
            self.assertAlmostEqual(ef["sim_entry_price"], 500.0, places=2)
            self.assertAlmostEqual(ef["sim_exit_price"], 505.0, places=2)
            # (+1.00% gross - 0.30% cost = +0.70% net — NEVER -50.8%!)
            self.assertAlmostEqual(ef["sim_net_return_pct"], 0.70, places=2)

            sum_d16 = BJ.summarize_journal(jpath)
            self.assertEqual(sum_d16["cohorts"]["daily_only"]["sim_exits_filled"], 1)
            self.assertEqual(sum_d16["cohorts"]["daily_only"]["sim_exits_pending"], 0)
            self.assertAlmostEqual(sum_d16["cohorts"]["daily_only"]["sim_mean_net_return_pct"], 0.70, places=2)

            # Re-running 2026-12-16 is strictly idempotent (0 new rows)
            n_again = BJ.record_boards_from_run(
                today_iso="2026-12-16",
                daily_snapshot={"active_buys": [], "failed_buys_today": []},
                weekly_snapshot={"active_buys": [], "recent_exits": []},
                results=[_pr("SPLITJ.NS", df_d16_post)],
                path=jpath,
                applied_actions_path=ca_p,
            )
            self.assertEqual(n_again, 0)

    def test_active_buy_dv_distribution_downgrades_safe_entry_to_review(self) -> None:
        """Coherence bug fix: if [DV] flags active distribution (`dv_ok=False`),
        an Active BUY must report `selling_warning` and downgrade `safe_entry`
        to `review` instead of showing a green SAFE ENTRY badge."""
        clean_snap = {
            "close": 648.70,
            "mf_clean": True,
            "delivery_weak": False,
            "obv20": 8.5,
            "cmf21": 0.24,
            "avwap_90": 591.2,
            "dv_ok": True,
        }
        self.assertEqual(WL.assess_active_buy_flow(clean_snap), "intact")
        self.assertEqual(WL.classify_daily_entry_status(1.9, "intact"), "safe_entry")

        dv_bad_snap = {**clean_snap, "dv_ok": False}
        flow = WL.assess_active_buy_flow(dv_bad_snap)
        self.assertEqual(flow, "selling_warning")
        self.assertEqual(WL.classify_daily_entry_status(1.9, flow), "review")


if __name__ == "__main__":
    unittest.main()
