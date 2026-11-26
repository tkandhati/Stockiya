"""Per-day refresh log file + human-readable step progress tracker.

Creates ``data/logs/run_<YYYY-MM-DD>.log`` (one file per day; overwritten on
each daily refresh so the file always reflects the latest clean run for that
date). Automatically pruned after 14 days by ``backend/data_archive.py``.

Every major step logs:
  - which step is running (e.g. ``[Step 3/8]``)
  - what is happening in plain English
  - how many steps are completed and how many remain
  - per-50-stock scan progress during the universe scan
  - total elapsed time on completion
"""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOGS_DIR = _PROJECT_ROOT / "data" / "logs"

log = logging.getLogger("run_progress")


def daily_log_path(today_iso: str, logs_dir: Optional[Path] = None) -> Path:
    root = logs_dir or LOGS_DIR
    root.mkdir(parents=True, exist_ok=True)
    return root / f"run_{today_iso}.log"


class RunProgress:
    """Tracks and logs step-by-step progress (completed vs remaining)."""

    def __init__(self, total_steps: int, today_iso: str, header_info: str = "") -> None:
        self.total = max(1, int(total_steps))
        self.today_iso = today_iso
        self.completed = 0
        self.current_step = 0
        self.current_name = ""
        self._step_t0 = 0.0
        self._run_t0 = time.monotonic()
        self.log_file = daily_log_path(today_iso)

        log.info("=" * 72)
        log.info("STOCKIYA DAILY RUN — %s %s", today_iso, f"({header_info})" if header_info else "")
        log.info("Log file: %s | Total steps: %d", self.log_file, self.total)
        log.info("=" * 72)

    def start(self, step_num: int, name: str, detail: str = "") -> None:
        self.current_step = step_num
        self.current_name = name
        self._step_t0 = time.monotonic()
        remaining = max(0, self.total - self.completed)
        extra = f" — {detail}" if detail else ""
        log.info(
            "[Step %d/%d] STARTING  : %s%s  | %d completed, %d remaining",
            step_num, self.total, name, extra, self.completed, remaining,
        )

    def progress(self, done: int, total: int, label: str = "stocks") -> None:
        elapsed = time.monotonic() - self._step_t0
        rem_items = max(0, total - done)
        pct = (done / total * 100.0) if total else 100.0
        log.info(
            "[Step %d/%d] PROGRESS  : %d/%d %s scanned (%.0f%%) — %d remaining (%.1fs)",
            self.current_step, self.total, done, total, label, pct, rem_items, elapsed,
        )

    def done(self, detail: str = "") -> None:
        elapsed = time.monotonic() - self._step_t0
        self.completed = min(self.total, max(self.completed + 1, self.current_step))
        remaining = max(0, self.total - self.completed)
        extra = f" — {detail}" if detail else ""
        log.info(
            "[Step %d/%d] COMPLETED : %s%s (%.1fs) | %d completed, %d remaining",
            self.current_step, self.total, self.current_name, extra, elapsed,
            self.completed, remaining,
        )

    def finish(self, summary: str = "") -> None:
        total_s = time.monotonic() - self._run_t0
        log.info("=" * 72)
        log.info(
            "RUN FINISHED in %.1fs (%d/%d steps completed) %s",
            total_s, self.completed, self.total, f"— {summary}" if summary else "",
        )
        log.info("Full daily log saved to: %s", self.log_file)
        log.info("=" * 72)


@contextmanager
def daily_run_log(
    today_iso: str,
    *,
    fresh: bool = True,
    logs_dir: Optional[Path] = None,
) -> Iterator[Path]:
    """Attach a per-day FileHandler (data/logs/run_<YYYY-MM-DD>.log) to the root
    logger for the duration of a run, then detach & close it cleanly.

    `fresh=True` overwrites the day's file on refresh so it stays clean and
    concise; `fresh=False` appends.
    """
    path = daily_log_path(today_iso, logs_dir)
    handler: Optional[logging.FileHandler] = None
    root = logging.getLogger()
    try:
        mode = "w" if fresh else "a"
        handler = logging.FileHandler(path, mode=mode, encoding="utf-8")
        handler.setLevel(logging.INFO)
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
        )
        root.addHandler(handler)
    except OSError:
        handler = None
    try:
        yield path
    finally:
        if handler is not None:
            try:
                root.removeHandler(handler)
                handler.flush()
                handler.close()
            except Exception:  # noqa: BLE001
                pass
