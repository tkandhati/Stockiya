"""Per-stock rolling volume profile — ONE compact JSONL file per ticker.

Design goals (2026-11-26 architecture redesign)
-----------------------------------------------
1. Bounded disk footprint forever: instead of creating 350-450 new
   ``data/traces/run_<date>_<ticker>.jsonl`` files every single trading day
   (~90,000 files/year), Stockiya maintains **one rolling file per ticker** at
   ``data/profiles/<SYMBOL>.jsonl`` (~350 files total, flat forever).
2. Each trading day appends 1 compact JSON line (~350 bytes) with pure
   volume-only accumulation metrics, deduplicated by ``date`` (idempotent on
   same-day re-runs) and trimmed to ``STOCKYA_PROFILE_KEEP_DAYS`` trading days
   (default 90 -> ~35 KB/stock -> ~12 MB total for 350 stocks).
3. Multi-day persistence for **30-day forward demand**: reading a stock's own
   rolling profile lets us compute ``accum_streak``, ``accum_days_15``,
   ``score_trend_5d``, and ``demand_30d_score`` (0-100) in O(1) without
   scanning dozens of dated files.
4. Legacy migration & cleanup: ``migrate_legacy_traces(trash=True)`` extracts
   any usable historical rows from old ``data/traces/run_<date>_<ticker>.jsonl``
   files into ``data/profiles/<SYMBOL>.jsonl``, skips truncated/broken traces
   (e.g. a file that stopped at [U]), and deletes the trashed legacy files.

CLI:
    python -m backend.stock_profile migrate-legacy          # dry-run
    python -m backend.stock_profile migrate-legacy --trash  # migrate + delete old traces
    python -m backend.stock_profile top30                   # top 15 30-day demand watch
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger("stock_profile")

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_DATA_DIR = _PROJECT_ROOT / "data"
PROFILES_DIR = _DATA_DIR / "profiles"
_LEGACY_TRACES_DIR = _DATA_DIR / "traces"

_LEGACY_RE = re.compile(r"^run_(\d{4}-\d{2}-\d{2})_(.+)\.jsonl$")


def _envi(name: str, default: int) -> int:
    try:
        return int(float(os.environ.get(name, default)))
    except (TypeError, ValueError):
        return default


def keep_days() -> int:
    """Rolling trading-day window kept per stock profile (default 90)."""
    return max(15, _envi("STOCKYA_PROFILE_KEEP_DAYS", 90))


def profile_path(symbol: str, profiles_dir: Optional[Path] = None) -> Path:
    root = profiles_dir or PROFILES_DIR
    safe = symbol.strip().replace("/", "_").replace(":", "_")
    return root / f"{safe}.jsonl"


def _round(v: Any, n: int = 3) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f:  # NaN
        return None
    return round(f, n)


def _int_or_none(v: Any) -> Optional[int]:
    try:
        f = float(v)
        if f != f:
            return None
        return int(round(f))
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- #
# Read / write (atomic, bounded, idempotent by date)
# --------------------------------------------------------------------------- #

def read_profile(symbol: str, profiles_dir: Optional[Path] = None) -> list[dict]:
    """Read all rolling daily rows for `symbol` sorted ascending by date."""
    p = profile_path(symbol, profiles_dir)
    if not p.exists():
        return []
    rows_by_date: dict[str, dict] = {}
    try:
        with p.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                d = rec.get("date")
                if isinstance(d, str) and len(d) == 10:
                    rows_by_date[d] = rec
    except OSError:
        return []
    return [rows_by_date[d] for d in sorted(rows_by_date)]


def _write_profile_rows(
    symbol: str,
    rows: list[dict],
    *,
    profiles_dir: Optional[Path] = None,
    max_rows: Optional[int] = None,
) -> Path:
    root = profiles_dir or PROFILES_DIR
    root.mkdir(parents=True, exist_ok=True)
    cap = max_rows if max_rows is not None else keep_days()

    by_date: dict[str, dict] = {}
    for r in rows:
        d = r.get("date")
        if isinstance(d, str) and len(d) == 10:
            by_date[d] = r
    ordered = [by_date[d] for d in sorted(by_date)[-cap:]]

    p = profile_path(symbol, root)
    tmp = p.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        for r in ordered:
            fh.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    tmp.replace(p)
    return p


# --------------------------------------------------------------------------- #
# 30-day forward-demand scoring (pure volume-only, profile-aware)
# --------------------------------------------------------------------------- #

def _is_accum_day(row: dict) -> bool:
    if not row.get("hard_ok"):
        return False
    ac = float(row.get("ac") or 0.0)
    comp = float(row.get("composite") or 0.0)
    return ac >= 0.40 or comp >= 0.22


def enrich_with_history(row: dict, prior_rows: list[dict]) -> dict:
    """Compute rolling persistence + 30-day demand score from prior profile rows.

    Pure function: reads `prior_rows` strictly before `row["date"]` (no
    lookahead) and attaches:
      - accum_streak     : consecutive accumulating sessions ending today
      - accum_days_15    : count of accumulating sessions in last 15 sessions
      - score_trend_5d   : composite delta vs 5 sessions ago
      - demand_30d_score : 0-100 volume-only near-term (30d) demand score
    """
    today = row.get("date") or ""
    hist = [r for r in prior_rows if (r.get("date") or "") < today]
    window_15 = (hist[-14:] if hist else []) + [row]

    # Streak ending today
    streak = 0
    for r in reversed(window_15):
        if _is_accum_day(r):
            streak += 1
        else:
            break

    accum_15 = sum(1 for r in window_15 if _is_accum_day(r))

    comp_now = float(row.get("composite") or 0.0)
    trend_5d: Optional[float] = None
    if len(hist) >= 5:
        prev_comp = float(hist[-5].get("composite") or 0.0)
        trend_5d = round(comp_now - prev_comp, 4)

    # Pure volume-only 30-day demand score (0-100). Zero if hard-gated/vetoed.
    if not row.get("hard_ok"):
        demand = 0.0
    else:
        ac = float(row.get("ac") or 0.0)
        obv30 = float(row.get("obv_30d") or 0.0)
        obv90 = float(row.get("obv_90d") or 0.0)
        ud90 = float(row.get("ud_90d") or 0.0)
        deliv = row.get("delivery_pct")

        # Weighted components (max 100):
        #   40 pts: composite accumulation/breakout strength (capped at 0.65)
        #   20 pts: multi-day persistence in last 15 sessions (accum_15 / 10)
        #   15 pts: active coil score (AC)
        #   15 pts: OBV-30d + OBV-90d + up/down volume alignment
        #   10 pts: delivery % confirmation (>= 50% -> partial, >= 60% -> full)
        pts_comp = min(40.0, (comp_now / 0.65) * 40.0)
        pts_persist = min(20.0, (accum_15 / 10.0) * 20.0)
        pts_ac = min(15.0, max(0.0, ac) * 15.0)
        pts_flow = 0.0
        if obv30 > 0:
            pts_flow += 5.0
        if obv90 > 0:
            pts_flow += 5.0
        if ud90 >= 1.25:
            pts_flow += 5.0
        elif ud90 >= 1.05:
            pts_flow += 2.5
        pts_deliv = 0.0
        if isinstance(deliv, (int, float)):
            if deliv >= 60.0:
                pts_deliv = 10.0
            elif deliv >= 50.0:
                pts_deliv = 5.0
        demand = round(min(100.0, pts_comp + pts_persist + pts_ac + pts_flow + pts_deliv), 1)

    enriched = dict(row)
    enriched["accum_streak"] = streak
    enriched["accum_days_15"] = accum_15
    enriched["score_trend_5d"] = trend_5d
    enriched["demand_30d_score"] = demand
    return enriched


# --------------------------------------------------------------------------- #
# Live extraction from PipelineResult
# --------------------------------------------------------------------------- #

def build_row_from_result(
    today_iso: str,
    res: Any,
    *,
    pick_payload: Optional[dict] = None,
    delivery: Optional[dict] = None,
) -> dict:
    """Extract one compact volume-only profile row from a live PipelineResult."""
    stages = getattr(res, "stage_results", None) or {}
    snap = getattr(res, "snapshot", None) or {}
    sig = getattr(res, "signals", None)

    def _sr_score(sid: str) -> Optional[float]:
        sr = stages.get(sid)
        if sr is None or not getattr(sr, "passed", False):
            return 0.0
        return _round(getattr(sr, "score", 0.0), 3)

    def _sr_feat(sid: str, key: str) -> Any:
        sr = stages.get(sid)
        if sr is None:
            return None
        feats = getattr(sr, "features", None) or {}
        return feats.get(key)

    # First hard gate that failed (if any)
    from .pipeline import HARD_GATE_IDS, classify_trigger, hard_gates_passed

    hard_ok = hard_gates_passed(stages)
    veto: Optional[str] = None
    if not hard_ok:
        for sid in ("U", "I", "HR", "LTV", "DV"):
            sr = stages.get(sid)
            if sid in HARD_GATE_IDS and sr is not None and not sr.passed:
                veto = sid
                break

    close = snap.get("current") or snap.get("close")
    vol = snap.get("volume")
    vol_ratio = getattr(sig, "volume_ratio", None) if sig is not None else None
    atr_pct = (
        _sr_feat("CS", "atr_pct")
        or (getattr(sig, "atr_pct", None) if sig is not None else None)
    )
    obv_30d = getattr(sig, "obv_norm_slope_30d_pct", None) if sig is not None else None
    if obv_30d is None and sig is not None:
        obv_30d = getattr(sig, "obv_slope_30d_pct", None)
    obv_90d = getattr(sig, "obv_norm_slope_pct", None) if sig is not None else None
    if obv_90d is None and sig is not None:
        obv_90d = getattr(sig, "obv_slope_pct", None)
    adi_slope = _sr_feat("AC", "adi_slope")
    ud_90d = getattr(sig, "up_down_vol_ratio_90d", None) if sig is not None else None
    range_pct = _sr_feat("AC", "range_pct") or _sr_feat("CS", "range_pct")
    vol_dry = _sr_feat("AC", "vol_dry_ratio") or _sr_feat("VD", "dryup_ratio")
    deal_net = _sr_feat("DD", "net_ratio")

    deliv_pct = None
    deliv_ratio = None
    if isinstance(delivery, dict):
        deliv_pct = delivery.get("latest_pct") or delivery.get("delivery_pct")
        avg5 = delivery.get("avg_5d")
        avg20 = delivery.get("avg_20d")
        if isinstance(avg5, (int, float)) and isinstance(avg20, (int, float)) and avg20 > 0:
            deliv_ratio = round(avg5 / avg20, 2)

    entry_stage = None
    buy_verdict = None
    if isinstance(pick_payload, dict):
        entry_stage = pick_payload.get("entry_stage")
        br_obj = pick_payload.get("buy_readiness")
        if isinstance(br_obj, dict):
            buy_verdict = br_obj.get("verdict")

    from .universe import cap_category, market_cap_rank

    sym = getattr(res, "symbol", "")
    return {
        "date": today_iso,
        "symbol": sym,
        "cap_category": cap_category(sym),
        "mcap_rank": market_cap_rank(sym),
        "close": _round(close, 2),
        "vol": _int_or_none(vol),
        "vol_ratio": _round(vol_ratio, 2),
        "atr_pct": _round(atr_pct, 2),
        "obv_30d": _round(obv_30d, 2),
        "obv_90d": _round(obv_90d, 2),
        "adi_slope": _round(adi_slope, 3),
        "ud_90d": _round(ud_90d, 2),
        "range_pct": _round(range_pct, 2),
        "vol_dry": _round(vol_dry, 2),
        "delivery_pct": _round(deliv_pct, 1),
        "delivery_5d_vs_20d": deliv_ratio,
        "deal_net_ratio": _round(deal_net, 2),
        "hard_ok": bool(hard_ok),
        "veto": veto,
        "ac": _sr_score("AC"),
        "cs": _sr_score("CS"),
        "vd": _sr_score("VD"),
        "br": _sr_score("BR"),
        "composite": _round(getattr(res, "composite_score", 0.0), 4),
        "regime": classify_trigger(stages) if hard_ok else None,
        "entry_stage": entry_stage,
        "buy_readiness": buy_verdict,
        "selected": bool(getattr(res, "selected", False)),
        "rank": getattr(res, "rank", None),
    }


def update_profiles_from_run(
    today_iso: str,
    results: list,
    pick_payloads: Optional[list[dict]] = None,
    *,
    profiles_dir: Optional[Path] = None,
) -> list[dict]:
    """Persist today's compact profile row for every scanned ticker.

    Returns the enriched rows sorted by ``demand_30d_score`` descending (for
    the daily summary's 30-day high-demand watchlist). Never raises.
    """
    payload_by_sym = {
        p.get("symbol"): p for p in (pick_payloads or []) if isinstance(p, dict) and p.get("symbol")
    }
    try:
        from .delivery import all_advisories
        deliv_map = all_advisories()
    except Exception:  # noqa: BLE001
        deliv_map = {}

    enriched_all: list[dict] = []
    updated = 0
    for res in results:
        sym = getattr(res, "symbol", None)
        if not sym:
            continue
        try:
            prior = read_profile(sym, profiles_dir)
            base_row = build_row_from_result(
                today_iso,
                res,
                pick_payload=payload_by_sym.get(sym),
                delivery=deliv_map.get(sym),
            )
            enriched = enrich_with_history(base_row, prior)
            _write_profile_rows(sym, prior + [enriched], profiles_dir=profiles_dir)
            enriched_all.append(enriched)
            updated += 1
        except Exception:  # noqa: BLE001
            log.debug("stock_profile: failed updating %s", sym, exc_info=True)

    log.info("stock_profile: updated %d ticker profiles (window=%dd)", updated, keep_days())
    enriched_all.sort(
        key=lambda r: (
            -(r.get("demand_30d_score") or 0.0),
            -(r.get("composite") or 0.0),
            r.get("symbol") or "",
        )
    )
    return enriched_all


def top_demand_30d(
    limit: int = 10,
    profiles_dir: Optional[Path] = None,
) -> list[dict]:
    """Read the latest row of every stock profile and return top-N by 30d demand."""
    root = profiles_dir or PROFILES_DIR
    if not root.exists():
        return []
    latest: list[dict] = []
    for p in root.glob("*.jsonl"):
        rows = read_profile(p.stem, root)
        if rows and (rows[-1].get("demand_30d_score") or 0.0) > 0:
            latest.append(rows[-1])
    latest.sort(
        key=lambda r: (
            -(r.get("demand_30d_score") or 0.0),
            -(r.get("composite") or 0.0),
            r.get("symbol") or "",
        )
    )
    return latest[:limit]


# --------------------------------------------------------------------------- #
# Legacy trace migration & trash (data/traces/run_<date>_<ticker>.jsonl)
# --------------------------------------------------------------------------- #

def _parse_legacy_trace(path: Path, run_date: str, symbol: str) -> Optional[dict]:
    """Convert one legacy ``run_<date>_<ticker>.jsonl`` into a compact profile row.

    Returns None for truncated/incomplete traces (e.g. only stage ``U`` because
    ingest failed or the process was killed).
    """
    stages: dict[str, dict] = {}
    final_row: Optional[dict] = None
    try:
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                st = rec.get("stage") or rec.get("stage_id")
                if st == "FINAL":
                    final_row = rec
                elif isinstance(st, str):
                    stages[st] = rec
    except OSError:
        return None

    # A trace that never even reached [I] Ingest (e.g. only [U]) carries no
    # market signal — drop it cleanly.
    ingest = stages.get("I")
    if ingest is None or not ingest.get("passed"):
        return None

    def _score(sid: str) -> float:
        r = stages.get(sid)
        return float(r.get("score") or 0.0) if (r and r.get("passed")) else 0.0

    def _feat(sid: str, key: str) -> Any:
        r = stages.get(sid)
        return ((r.get("features") or {}).get(key)) if r else None

    veto = None
    hard_ok = True
    for sid in ("U", "I", "HR", "LTV", "DV"):
        r = stages.get(sid)
        if r is not None and not r.get("passed"):
            hard_ok = False
            veto = sid
            break

    comp = float((final_row or {}).get("composite") or 0.0)
    return {
        "date": run_date,
        "symbol": symbol,
        "close": _round(_feat("I", "close") or _feat("I", "current"), 2),
        "vol": _int_or_none(_feat("I", "volume")),
        "vol_ratio": _round(_feat("BR", "vol_ratio") or _feat("VD", "vol_ratio"), 2),
        "atr_pct": _round(_feat("CS", "atr_pct"), 2),
        "obv_30d": _round(_feat("LTV", "obv_30d_slope_pct") or _feat("LT", "obv_30d_slope_pct"), 2),
        "obv_90d": _round(_feat("LTV", "obv_90d_slope_pct") or _feat("LT", "obv_90d_slope_pct"), 2),
        "adi_slope": _round(_feat("AC", "adi_slope"), 3),
        "ud_90d": _round(_feat("LT", "up_down_vol_ratio_90d"), 2),
        "range_pct": _round(_feat("AC", "range_pct") or _feat("CS", "range_pct"), 2),
        "vol_dry": _round(_feat("AC", "vol_dry_ratio") or _feat("VD", "dryup_ratio"), 2),
        "delivery_pct": None,
        "delivery_5d_vs_20d": None,
        "deal_net_ratio": _round(_feat("DD", "net_ratio"), 2),
        "hard_ok": hard_ok,
        "veto": veto,
        "ac": _round(_score("AC"), 3),
        "cs": _round(_score("CS"), 3),
        "vd": _round(_score("VD"), 3),
        "br": _round(_score("BR"), 3),
        "composite": _round(comp, 4),
        "regime": None,
        "entry_stage": None,
        "buy_readiness": None,
        "selected": bool((final_row or {}).get("selected", False)),
        "rank": (final_row or {}).get("rank"),
    }


def migrate_legacy_traces(
    *,
    traces_dir: Optional[Path] = None,
    profiles_dir: Optional[Path] = None,
    trash: bool = False,
) -> dict:
    """Digest legacy ``run_<date>_<ticker>.jsonl`` files into per-stock profiles.

    Truncated/incomplete traces (like a [U]-only file) are skipped and still
    eligible for deletion when ``trash=True``. Never touches ``outcomes.jsonl``
    or ``no_fire_days.jsonl``.
    """
    tdir = traces_dir or _LEGACY_TRACES_DIR
    pdir = profiles_dir or PROFILES_DIR
    summary = {
        "scanned": 0,
        "migrated_rows": 0,
        "skipped_incomplete": 0,
        "profiles_updated": 0,
        "trashed": 0,
        "dry_run": not trash,
    }
    if not tdir.exists():
        return summary

    by_symbol: dict[str, list[dict]] = {}
    matched_files: list[Path] = []
    for p in sorted(tdir.glob("run_*.jsonl")):
        m = _LEGACY_RE.match(p.name)
        if not m:
            continue
        summary["scanned"] += 1
        matched_files.append(p)
        run_date, sym = m.group(1), m.group(2)
        row = _parse_legacy_trace(p, run_date, sym)
        if row is None:
            summary["skipped_incomplete"] += 1
            continue
        by_symbol.setdefault(sym, []).append(row)
        summary["migrated_rows"] += 1

    for sym, new_rows in by_symbol.items():
        existing = read_profile(sym, pdir)
        merged_by_date = {r["date"]: r for r in existing if r.get("date")}
        for r in new_rows:
            merged_by_date.setdefault(r["date"], r)
        ordered = [merged_by_date[d] for d in sorted(merged_by_date)]
        enriched: list[dict] = []
        for r in ordered:
            enriched.append(enrich_with_history(r, enriched))
        _write_profile_rows(sym, enriched, profiles_dir=pdir)
        summary["profiles_updated"] += 1

    if trash:
        for p in matched_files:
            try:
                p.unlink()
                summary["trashed"] += 1
            except OSError:
                pass

    log.info("stock_profile: legacy migration %s", summary)
    return summary


def _main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser(description="Per-stock rolling volume profile manager.")
    sub = ap.add_subparsers(dest="cmd")
    mig = sub.add_parser("migrate-legacy", help="Digest legacy run_<date>_<ticker>.jsonl traces")
    mig.add_argument("--trash", action="store_true", help="Delete legacy trace files after migration")
    t30 = sub.add_parser("top30", help="Show top stocks by 30-day demand score")
    t30.add_argument("--limit", type=int, default=15)
    args = ap.parse_args()

    if args.cmd == "migrate-legacy":
        print(json.dumps(migrate_legacy_traces(trash=args.trash), indent=2))
    elif args.cmd == "top30":
        print(json.dumps(top_demand_30d(limit=args.limit), indent=2))
    else:
        ap.print_help()


if __name__ == "__main__":
    _main()
