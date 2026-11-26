"""Unit tests for backend/stock_profile.py (per-stock rolling profiles + legacy migration)."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from backend import stock_profile as sp
from backend.run_summary import build_summary_md


class TestStockProfile(unittest.TestCase):
    def test_rolling_cap_and_dedupe(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td)
            start = date(2026, 1, 1)
            rows = [
                {"date": (start + timedelta(days=i)).isoformat(), "symbol": "RELIANCE.NS", "composite": 0.3}
                for i in range(110)
            ]
            # Duplicate the last date with updated score
            rows.append({"date": rows[-1]["date"], "symbol": "RELIANCE.NS", "composite": 0.55})
            sp._write_profile_rows("RELIANCE.NS", rows, profiles_dir=pdir, max_rows=90)

            loaded = sp.read_profile("RELIANCE.NS", profiles_dir=pdir)
            self.assertEqual(len(loaded), 90)
            self.assertEqual(loaded[-1]["composite"], 0.55)
            self.assertEqual(loaded[0]["date"], (start + timedelta(days=20)).isoformat())

    def test_enrich_with_history_computes_streak_and_demand_score(self) -> None:
        prior = [
            {"date": f"2026-11-0{i}", "hard_ok": True, "ac": 0.6, "composite": 0.25 + i * 0.02}
            for i in range(1, 7)
        ]
        today = {
            "date": "2026-11-07",
            "symbol": "TCS.NS",
            "hard_ok": True,
            "ac": 0.75,
            "composite": 0.52,
            "obv_30d": 12.0,
            "obv_90d": 8.0,
            "ud_90d": 1.4,
            "delivery_pct": 64.0,
        }
        enriched = sp.enrich_with_history(today, prior)
        self.assertEqual(enriched["accum_streak"], 7)
        self.assertEqual(enriched["accum_days_15"], 7)
        self.assertIsNotNone(enriched["score_trend_5d"])
        self.assertGreater(enriched["score_trend_5d"], 0)
        self.assertGreaterEqual(enriched["demand_30d_score"], 75.0)

        # Hard-vetoed stock always scores 0 demand
        vetoed = sp.enrich_with_history({"date": "2026-11-07", "hard_ok": False, "composite": 0.6}, prior)
        self.assertEqual(vetoed["demand_30d_score"], 0.0)
        self.assertEqual(vetoed["accum_streak"], 0)

    def test_migrate_legacy_traces_and_trash(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tdir = root / "traces"
            pdir = root / "profiles"
            tdir.mkdir()

            # 1) Truncated trace (only stage U, like RADICO sample) -> skipped & trashed
            (tdir / "run_2026-11-19_RADICO.NS.jsonl").write_text(
                json.dumps({"stage": "U", "passed": True, "score": 0.0}) + "\n",
                encoding="utf-8",
            )
            # 2) Valid trace -> migrated & trashed
            (tdir / "run_2026-11-19_INFY.NS.jsonl").write_text(
                "\n".join([
                    json.dumps({"stage": "U", "passed": True}),
                    json.dumps({"stage": "I", "passed": True, "features": {"close": 1500.0, "volume": 1000000}}),
                    json.dumps({"stage": "AC", "passed": True, "score": 0.7, "features": {"adi_slope": 0.4}}),
                    json.dumps({"stage": "FINAL", "composite": 0.41, "selected": True, "rank": 1}),
                ]) + "\n",
                encoding="utf-8",
            )
            # 3) Protected outcomes.jsonl -> NEVER touched
            outcomes = tdir / "outcomes.jsonl"
            outcomes.write_text('{"trace_id":"keep"}\n', encoding="utf-8")

            res = sp.migrate_legacy_traces(traces_dir=tdir, profiles_dir=pdir, trash=True)
            self.assertEqual(res["scanned"], 2)
            self.assertEqual(res["migrated_rows"], 1)
            self.assertEqual(res["skipped_incomplete"], 1)
            self.assertEqual(res["trashed"], 2)
            self.assertTrue(outcomes.exists())
            self.assertEqual(list(tdir.glob("run_*.jsonl")), [])

            infy = sp.read_profile("INFY.NS", profiles_dir=pdir)
            self.assertEqual(len(infy), 1)
            self.assertEqual(infy[0]["close"], 1500.0)
            self.assertTrue(infy[0]["selected"])
            self.assertEqual(sp.read_profile("RADICO.NS", profiles_dir=pdir), [])

    def test_summary_includes_30d_demand_table(self) -> None:
        md = build_summary_md(
            date="2026-11-26",
            generated_at="2026-11-26T16:10:00+05:30",
            regime={"passed": True, "summary": "Regime ON"},
            funnel={"screened": 350, "hard_gate_survivors": 120, "composite_survivors": 4, "selected": 0, "tau": 0.28},
            picks=[],
            top_demand_30d=[
                {
                    "symbol": "INFY.NS",
                    "demand_30d_score": 82.5,
                    "accum_streak": 6,
                    "accum_days_15": 10,
                    "composite": 0.48,
                    "obv_30d": 14.2,
                    "delivery_pct": 63.0,
                }
            ],
        )
        self.assertIn("30-day high-demand accumulation watch", md)
        self.assertIn("**INFY**", md)
        self.assertIn("82.5", md)

    def test_daily_run_log_and_progress(self) -> None:
        from backend.run_logger import RunProgress, daily_run_log
        import logging

        with tempfile.TemporaryDirectory() as td:
            ldir = Path(td)
            root = logging.getLogger()
            prev_level = root.level
            root.setLevel(logging.INFO)
            try:
                with daily_run_log("2026-11-26", fresh=True, logs_dir=ldir) as log_path:
                    prog = RunProgress(total_steps=2, today_iso="2026-11-26", header_info="test")
                    prog.start(1, "Scan universe", "350 tickers")
                    prog.progress(50, 350, "stocks")
                    prog.done("350/350")
                    prog.start(2, "Write summary")
                    prog.done("ok")
                    prog.finish("1 pick")
            finally:
                root.setLevel(prev_level)

            txt = log_path.read_text(encoding="utf-8")
            self.assertIn("[Step 1/2] STARTING  : Scan universe", txt)
            self.assertIn("50/350 stocks scanned", txt)
            self.assertIn("1 completed, 1 remaining", txt)
            self.assertIn("2 completed, 0 remaining", txt)
            self.assertIn("RUN FINISHED", txt)


if __name__ == "__main__":
    unittest.main()
