"""Tests for My Invested Holdings (config/my_holdings.txt + single-pass evaluation)."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

from backend import bhavcopy_fetch, my_holdings
from backend.universe import VOLUME_UNIVERSE_SET
from middleware.schemas import PicksResponse


def _make_ohlcv(n_bars: int = 260, end_date: str = "2026-12-25", start_px: float = 100.0, drift: float = 0.001) -> pd.DataFrame:
    dates = pd.bdate_range(end=end_date, periods=n_bars)
    close = np.empty(n_bars, dtype=float)
    close[0] = start_px
    for i in range(1, n_bars):
        close[i] = close[i - 1] * (1.0 + drift + (0.002 if i % 3 else -0.001))
    high = close * 1.012
    low = close * 0.988
    open_ = close * 0.998
    vol = np.full(n_bars, 250_000, dtype=np.int64)
    return pd.DataFrame(
        {"Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol},
        index=dates,
    )


class TestMyHoldingsConfig(unittest.TestCase):
    def test_repo_default_config_has_user_holdings(self) -> None:
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("STOCKYA_MY_HOLDINGS", None)
            os.environ.pop("STOCKYA_MY_HOLDINGS_FILE", None)
            syms = my_holdings.load_my_holdings()
        self.assertEqual(syms, ["SARDAEN.NS", "POLYCAB.NS", "UNITDSPR.NS", "GRASIM.NS"])
        # Confirm SARDAEN is genuinely out-of-universe (rank > 350) while the others are in-universe
        self.assertNotIn("SARDAEN.NS", VOLUME_UNIVERSE_SET)
        self.assertIn("POLYCAB.NS", VOLUME_UNIVERSE_SET)
        self.assertIn("UNITDSPR.NS", VOLUME_UNIVERSE_SET)
        self.assertIn("GRASIM.NS", VOLUME_UNIVERSE_SET)

    def test_normalize_symbol_validation(self) -> None:
        self.assertEqual(my_holdings.normalize_symbol(" sardaen "), "SARDAEN.NS")
        self.assertEqual(my_holdings.normalize_symbol("POLYCAB.NS"), "POLYCAB.NS")
        self.assertEqual(my_holdings.normalize_symbol("M&M"), "M&M.NS")
        self.assertEqual(my_holdings.normalize_symbol("BAJAJ-AUTO"), "BAJAJ-AUTO.NS")
        for bad in ("", "   ", "../etc", "BAD TICKER", "SYM/1"):
            with self.assertRaises(ValueError):
                my_holdings.normalize_symbol(bad)

    def test_add_and_remove_preserve_comments_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "my_holdings.txt"
            cfg.write_text("# Header comment\nSARDAEN\nPOLYCAB # core\n", encoding="utf-8")

            norm, syms = my_holdings.add_holding("unitdspr", path=cfg)
            self.assertEqual(norm, "UNITDSPR.NS")
            self.assertEqual(syms, ["SARDAEN.NS", "POLYCAB.NS", "UNITDSPR.NS"])

            # Idempotent duplicate add
            _, syms2 = my_holdings.add_holding("UNITDSPR.NS", path=cfg)
            self.assertEqual(syms2, ["SARDAEN.NS", "POLYCAB.NS", "UNITDSPR.NS"])

            # Remove preserves comments and remaining symbols
            r_norm, removed, syms3 = my_holdings.remove_holding("polycab", path=cfg)
            self.assertEqual(r_norm, "POLYCAB.NS")
            self.assertTrue(removed)
            self.assertEqual(syms3, ["SARDAEN.NS", "UNITDSPR.NS"])
            text = cfg.read_text(encoding="utf-8")
            self.assertIn("# Header comment", text)

            # Removing absent symbol returns removed=False
            _, removed2, syms4 = my_holdings.remove_holding("GRASIM", path=cfg)
            self.assertFalse(removed2)
            self.assertEqual(syms4, ["SARDAEN.NS", "UNITDSPR.NS"])

    def test_merge_universe_includes_out_of_universe_holdings(self) -> None:
        merged = my_holdings.merge_universe_with_holdings(
            ["POLYCAB.NS", "GRASIM.NS"],
            ["SARDAEN.NS", "POLYCAB.NS", "UNITDSPR.NS"],
        )
        self.assertEqual(merged, ["POLYCAB.NS", "GRASIM.NS", "SARDAEN.NS", "UNITDSPR.NS"])


class TestMyHoldingsSinglePassEvaluation(unittest.TestCase):
    def test_single_pass_reuses_universe_and_evaluates_extra_holding(self) -> None:
        df_poly = _make_ohlcv(260, end_date="2026-12-25", start_px=5000.0, drift=0.0012)
        df_sarda = _make_ohlcv(260, end_date="2026-12-25", start_px=400.0, drift=0.0015)
        df_stale = _make_ohlcv(260, end_date="2026-12-23", start_px=1200.0, drift=0.0005)
        df_short = _make_ohlcv(50, end_date="2026-12-25", start_px=300.0, drift=0.001)

        # Simulated Phase 1 PipelineResult list (ONLY in-universe tickers)
        results = [
            SimpleNamespace(
                symbol="POLYCAB.NS",
                ohlcv=df_poly,
                snapshot={"company": "Polycab India", "sector": "Industrials"},
                stage_results={},
            ),
            SimpleNamespace(
                symbol="UNITDSPR.NS",
                ohlcv=df_stale,
                snapshot={"company": "United Spirits", "sector": "FMCG"},
                stage_results={},
            ),
            SimpleNamespace(
                symbol="GRASIM.NS",
                ohlcv=df_short,
                snapshot={"company": "Grasim Industries", "sector": "Materials"},
                stage_results={},
            ),
        ]
        # Out-of-universe holding fetched once in same Phase 1 pool
        extra = {
            "SARDAEN.NS": {
                "symbol": "SARDAEN.NS",
                "ohlcv": df_sarda,
                "snapshot": {"company": "Sarda Energy", "sector": "Metals"},
                "error": None,
                "error_detail": None,
            },
            "NEWADD.NS": {
                "symbol": "NEWADD.NS",
                "ohlcv": None,
                "snapshot": None,
                "error": "pending_refresh",
                "error_detail": "CSV missing",
            },
        }
        daily_snap = {
            "active_buys": [{"symbol": "POLYCAB.NS", "entry_status": "safe_entry"}],
            "active": [{"symbol": "UNITDSPR.NS", "armed": True}],
        }
        weekly_snap = {
            "completed_week_ending": "2026-12-25",
            "active_buys": [{"symbol": "POLYCAB.NS", "entry_status": "safe_entry"}],
            "watch": [],
        }

        rows = my_holdings.evaluate_my_holdings(
            today_iso="2026-12-25",
            results=results,
            extra_holdings_data=extra,
            daily_snapshot=daily_snap,
            weekly_snapshot=weekly_snap,
            index_close=None,
            delivery_lookup={},
            weekly_delivery_lookup={},
            holdings_symbols=[
                "SARDAEN.NS", "POLYCAB.NS", "UNITDSPR.NS", "GRASIM.NS", "NEWADD.NS",
            ],
        )
        by_sym = {r["symbol"]: r for r in rows}

        # Order matches config order
        self.assertEqual(
            [r["symbol"] for r in rows],
            ["SARDAEN.NS", "POLYCAB.NS", "UNITDSPR.NS", "GRASIM.NS", "NEWADD.NS"],
        )

        # SARDAEN: out-of-universe, fully evaluated with daily metrics + weekly Stage-4 alert
        sarda = by_sym["SARDAEN.NS"]
        self.assertFalse(sarda["in_universe"])
        self.assertEqual(sarda["data_status"], "ok")
        self.assertFalse(sarda["stale"])
        self.assertIsNotNone(sarda["metrics"])
        self.assertIsNotNone(sarda["weekly_alert"])
        self.assertIn(sarda["weekly_alert"]["tier"], ("intact", "weakening", "exit_alert"))
        self.assertEqual(sarda["board_status"], "none")

        # POLYCAB: in-universe + on both BUY boards
        poly = by_sym["POLYCAB.NS"]
        self.assertTrue(poly["in_universe"])
        self.assertEqual(poly["data_status"], "ok")
        self.assertEqual(poly["board_status"], "both_buys")
        self.assertEqual(poly["daily_entry_status"], "safe_entry")
        self.assertEqual(poly["weekly_entry_status"], "safe_entry")

        # UNITDSPR: lagging bar (12-23 < universe 12-25) -> flagged stale
        unit = by_sym["UNITDSPR.NS"]
        self.assertTrue(unit["stale"])
        self.assertEqual(unit["data_status"], "stale")
        self.assertEqual(unit["board_status"], "watchlist_armed")

        # GRASIM: < 200 bars -> short_history (no crash, price still shown)
        grasim = by_sym["GRASIM.NS"]
        self.assertEqual(grasim["data_status"], "short_history")
        self.assertIsNotNone(grasim["current_price"])

        # NEWADD: missing CSV -> pending_refresh
        newadd = by_sym["NEWADD.NS"]
        self.assertEqual(newadd["data_status"], "pending_refresh")
        self.assertIn("config/my_holdings.txt", newadd["status_note"])

        # PicksResponse DTO accepts my_holdings cleanly
        dto = PicksResponse(
            date="2026-12-25",
            generated_at="2026-12-26T14:00:00+05:30",
            picks=[],
            my_holdings=rows,
        )
        self.assertEqual(len(dto.my_holdings or []), 5)


class TestBhavcopyAndCacheSync(unittest.TestCase):
    def test_bhavcopy_default_symbols_include_out_of_universe_holding(self) -> None:
        with patch.dict(os.environ, {"STOCKYA_MY_HOLDINGS": "SARDAEN,POLYCAB"}):
            syms = bhavcopy_fetch._default_symbols()
        self.assertIn("SARDAEN.NS", syms)
        self.assertIn("POLYCAB.NS", syms)
        self.assertEqual(len(syms), len(set(syms)))

    def test_missing_unseeded_holdings_backfill_once_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ohlcv_root = Path(tmp) / "ohlcv"
            ohlcv_root.mkdir()
            (ohlcv_root / "POLYCAB.NS.csv").write_text("Date,Open,High,Low,Close,Volume\n", encoding="utf-8")
            with (
                patch.dict(os.environ, {"STOCKYA_MY_HOLDINGS": "SARDAEN,POLYCAB"}),
                patch.object(bhavcopy_fetch, "ohlcv_dir", return_value=ohlcv_root),
            ):
                missing = bhavcopy_fetch._missing_unseeded_holdings(["POLYCAB.NS", "SARDAEN.NS"])
                self.assertEqual(missing, ["SARDAEN.NS"])
                # After marking seeded, does not keep triggering full backfills
                bhavcopy_fetch._save_seeded_holdings({"SARDAEN.NS"})
                missing_after = bhavcopy_fetch._missing_unseeded_holdings(["POLYCAB.NS", "SARDAEN.NS"])
                self.assertEqual(missing_after, [])

    def test_sync_cached_my_holdings_skips_full_run_and_reuses_existing(self) -> None:
        from middleware import picks as mw_picks

        existing_poly = {"symbol": "POLYCAB.NS", "data_status": "ok", "current_price": 5123.0}
        cached = {
            "date": "2026-12-25",
            "generated_at": "2026-12-26T14:00:00+05:30",
            "schema_version": 8,
            "picks": [],
            "my_holdings": [existing_poly, {"symbol": "OLDREMOVED.NS", "data_status": "ok"}],
        }
        eval_calls: list[str] = []

        def fake_eval(sym: str, day: str, *, picks_payload=None):
            eval_calls.append(sym)
            return {"symbol": sym, "data_status": "ok", "current_price": 450.0}

        with (
            patch.dict(os.environ, {"STOCKYA_MY_HOLDINGS": "SARDAEN,POLYCAB"}),
            patch.object(my_holdings, "evaluate_single_holding", side_effect=fake_eval),
            patch.object(mw_picks, "write_picks") as mock_write,
        ):
            synced = mw_picks._sync_cached_my_holdings(cached, "2026-12-25")

        # Only SARDAEN was evaluated; POLYCAB was reused; OLDREMOVED was dropped
        self.assertEqual(eval_calls, ["SARDAEN.NS"])
        self.assertEqual([r["symbol"] for r in synced["my_holdings"]], ["SARDAEN.NS", "POLYCAB.NS"])
        self.assertEqual(synced["my_holdings"][1]["current_price"], 5123.0)
        mock_write.assert_called_once()

    def test_middleware_holdings_endpoints_update_config_and_cache_in_place(self) -> None:
        from middleware import main as mw_main
        from middleware.schemas import HoldingAddRequest

        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "my_holdings.txt"
            cfg.write_text("# My stocks\nPOLYCAB\n", encoding="utf-8")
            cached_store = {
                "date": "2026-12-25",
                "generated_at": "2026-12-26T14:00:00+05:30",
                "schema_version": 8,
                "picks": [],
                "my_holdings": [
                    {"symbol": "POLYCAB.NS", "data_status": "ok", "current_price": 5100.0},
                ],
            }

            def fake_write(day: str, payload: dict) -> None:
                cached_store.clear()
                cached_store.update(payload)

            def fake_eval(sym: str, day: str, *, picks_payload=None):
                return {"symbol": sym, "data_status": "ok", "current_price": 460.0}

            with (
                patch.dict(os.environ, {"STOCKYA_MY_HOLDINGS_FILE": str(cfg)}, clear=False),
                patch.object(mw_main, "_load_active_cached_picks", side_effect=lambda: ("2026-12-25", dict(cached_store))),
                patch.object(mw_main, "write_picks", side_effect=fake_write),
                patch.object(my_holdings, "evaluate_single_holding", side_effect=fake_eval),
            ):
                os.environ.pop("STOCKYA_MY_HOLDINGS", None)

                listed = mw_main.list_holdings()
                self.assertEqual(listed["symbols"], ["POLYCAB.NS"])

                added = mw_main.post_holding(HoldingAddRequest(symbol="SARDAEN"))
                self.assertEqual(added["symbol"], "SARDAEN.NS")
                self.assertEqual(added["symbols"], ["POLYCAB.NS", "SARDAEN.NS"])
                self.assertEqual(
                    [r["symbol"] for r in cached_store["my_holdings"]],
                    ["POLYCAB.NS", "SARDAEN.NS"],
                )

                deleted = mw_main.delete_holding("POLYCAB")
                self.assertTrue(deleted["removed"])
                self.assertEqual(deleted["symbols"], ["SARDAEN.NS"])
                self.assertEqual(
                    [r["symbol"] for r in cached_store["my_holdings"]],
                    ["SARDAEN.NS"],
                )


if __name__ == "__main__":
    unittest.main()
