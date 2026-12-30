"""The volume strategy scans exactly its VOLUME_UNIVERSE, and never selects a
symbol outside it — independent of the configurable discovery universe
(STOCKYA_UNIVERSE). VOLUME_UNIVERSE is the in-code NIFTY_300 list; the CSV
loader was removed on 2026-09-06 (see CHANGELOG)."""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from backend.pipeline import PipelineContext
from backend.stages import universe as universe_stage
from backend.stages.rank import _partition_volume_universe, rank_survivors
from backend.universe import (
    LARGE_CAP_MAX_RANK,
    MARKET_CAP_RANK,
    MID_CAP_MAX_RANK,
    NIFTY_TOTAL_MARKET,
    VOLUME_UNIVERSE,
    VOLUME_UNIVERSE_LABEL,
    VOLUME_UNIVERSE_SET,
    _resolve_universe,
    cap_category,
    cap_sort_key,
    market_cap_rank,
)

# A symbol guaranteed not to be an NSE member — robust to index rebalances.
_OUTSIDE = "ZZ_NOT_IN_UNIVERSE.NS"


class TestVolumeUniverseBoundary(unittest.TestCase):
    def test_volume_universe_is_top_400_ordered_by_market_cap(self) -> None:
        self.assertTrue(VOLUME_UNIVERSE_LABEL)
        # No duplicates, all Yahoo-suffixed, default Top 400 ordered by market cap.
        self.assertEqual(len(VOLUME_UNIVERSE), len(VOLUME_UNIVERSE_SET))
        self.assertEqual(len(VOLUME_UNIVERSE), 400)
        self.assertTrue(all(s.endswith(".NS") for s in VOLUME_UNIVERSE))
        self.assertNotIn(_OUTSIDE, VOLUME_UNIVERSE_SET)

        # Market-cap ranks are strictly monotonic 1..400 in VOLUME_UNIVERSE order
        ranks = [market_cap_rank(s) for s in VOLUME_UNIVERSE]
        self.assertEqual(ranks, list(range(1, 401)))

        # SEBI cap boundaries: 1-100 LARGE, 101-250 MID, 251-400 SMALL
        self.assertEqual(cap_category(VOLUME_UNIVERSE[0]), "LARGE")
        self.assertEqual(cap_category(VOLUME_UNIVERSE[LARGE_CAP_MAX_RANK - 1]), "LARGE")
        self.assertEqual(cap_category(VOLUME_UNIVERSE[LARGE_CAP_MAX_RANK]), "MID")
        self.assertEqual(cap_category(VOLUME_UNIVERSE[MID_CAP_MAX_RANK - 1]), "MID")
        self.assertEqual(cap_category(VOLUME_UNIVERSE[MID_CAP_MAX_RANK]), "SMALL")
        self.assertEqual(cap_category(VOLUME_UNIVERSE[399]), "SMALL")

        # Out-of-top-400 holdings still keep their true rank & SMALL category (e.g. SARDAEN #403)
        self.assertGreater(len(MARKET_CAP_RANK), 400)
        self.assertEqual(cap_category("SARDAEN.NS"), "SMALL")
        self.assertGreater(market_cap_rank("SARDAEN.NS"), 400)
        self.assertEqual(cap_category(_OUTSIDE), "OTHER")
        self.assertIsNone(market_cap_rank(_OUTSIDE))

        # cap_sort_key orders strictly LARGE -> MID -> SMALL -> OTHER, then by rank/stock
        sample = [
            _OUTSIDE,
            VOLUME_UNIVERSE[320],
            VOLUME_UNIVERSE[150],
            VOLUME_UNIVERSE[10],
            VOLUME_UNIVERSE[0],
            VOLUME_UNIVERSE[260],
        ]
        ordered = sorted(sample, key=cap_sort_key)
        self.assertEqual(
            ordered,
            [
                VOLUME_UNIVERSE[0],
                VOLUME_UNIVERSE[10],
                VOLUME_UNIVERSE[150],
                VOLUME_UNIVERSE[260],
                VOLUME_UNIVERSE[320],
                _OUTSIDE,
            ],
        )

    def test_daily_and_weekly_snapshots_order_by_category_and_stock(self) -> None:
        import tempfile
        from pathlib import Path
        from backend import accumulation_watchlist as WL
        from backend import weekly_accumulation as WA
        from backend.tests.test_accumulation_watchlist import _make_early_base_df, _pr
        from backend.tests.test_weekly_accumulation import _make_weekly_breakout_daily_df, _make_pr

        small_sym = VOLUME_UNIVERSE[310]
        mid_sym = VOLUME_UNIVERSE[140]
        large_sym = VOLUME_UNIVERSE[5]

        with tempfile.TemporaryDirectory() as td:
            df_d = _make_early_base_df(breakout_last_bar=False)
            # Feed deliberately out-of-order: SMALL, MID, LARGE
            _, wl_snap = WL.update_watchlist_from_run(
                today_iso="2026-12-29",
                results=[_pr(small_sym, df_d), _pr(mid_sym, df_d), _pr(large_sym, df_d)],
                delivery_lookup={},
                state_path=Path(td) / "wl.json",
                persist=True,
            )
            self.assertEqual(
                [r["symbol"] for r in wl_snap["active"]],
                [large_sym, mid_sym, small_sym],
            )
            self.assertEqual(
                [r["cap_category"] for r in wl_snap["active"]],
                ["LARGE", "MID", "SMALL"],
            )
            self.assertEqual(wl_snap["stats"]["by_category"]["LARGE"]["watch"], 1)
            self.assertEqual(wl_snap["stats"]["by_category"]["MID"]["watch"], 1)
            self.assertEqual(wl_snap["stats"]["by_category"]["SMALL"]["watch"], 1)

            df_w = _make_weekly_breakout_daily_df(end_date="2026-12-18", breakout_week=True)
            wk_snap = WA.update_weekly_from_run(
                today_iso="2026-12-18",
                results=[_make_pr(small_sym, df_w), _make_pr(mid_sym, df_w), _make_pr(large_sym, df_w)],
                weekly_delivery_lookup={},
                state_path=Path(td) / "wk.json",
                persist=True,
            )
            self.assertEqual(
                [r["symbol"] for r in wk_snap["active_buys"]],
                [large_sym, mid_sym, small_sym],
            )
            self.assertEqual(
                [r["cap_category"] for r in wk_snap["active_buys"]],
                ["LARGE", "MID", "SMALL"],
            )
            self.assertEqual(wk_snap["stats"]["by_category"]["LARGE"]["active_buys"], 1)
            self.assertEqual(wk_snap["stats"]["by_category"]["MID"]["active_buys"], 1)
            self.assertEqual(wk_snap["stats"]["by_category"]["SMALL"]["active_buys"], 1)

    def test_discovery_universe_does_not_change_volume_boundary(self) -> None:
        # Selecting a smaller discovery universe must not alter the volume set.
        before = VOLUME_UNIVERSE
        small = _resolve_universe("nifty50")
        self.assertLess(len(small), len(VOLUME_UNIVERSE_SET))
        self.assertEqual(VOLUME_UNIVERSE, before)

    def test_universe_gate_rejects_a_symbol_outside_the_volume_universe(self) -> None:
        ctx = PipelineContext(symbol=_OUTSIDE, trace_id="test", today_iso="2026-09-02")

        result = universe_stage.run(ctx)

        self.assertFalse(result.passed)
        self.assertIn(f"not in {VOLUME_UNIVERSE_LABEL}", result.reason)

    def test_ranker_partition_drops_outside_candidate(self) -> None:
        inside = SimpleNamespace(symbol=VOLUME_UNIVERSE[0])
        outside = SimpleNamespace(symbol=_OUTSIDE)

        eligible, excluded = _partition_volume_universe([outside, inside])

        self.assertEqual(eligible, [inside])
        self.assertEqual(excluded, [outside])

    def test_ranker_cannot_select_an_outside_candidate(self) -> None:
        outside = SimpleNamespace(symbol=_OUTSIDE, selected=True, rank=1)

        selected = rank_survivors([outside])

        self.assertEqual(selected, [])
        self.assertFalse(outside.selected)
        self.assertIsNone(outside.rank)


if __name__ == "__main__":
    unittest.main()
