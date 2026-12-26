"""Stockiya middleware — HTTP API.

Run from the project root:
    uvicorn middleware.main:app --reload --port 8000

This service serves the day's precomputed picks (from `data/picks_<date>.json`)
and the volume-strategy detail panel for any in-universe ticker. The pipeline
itself lives in `backend/orchestrator.py` and `backend/stages/*`.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_PROJECT_ROOT / "backend" / ".env")

from backend.cache import detail_cache  # noqa: E402
from backend.signals import compute as compute_accumulation  # noqa: E402
from backend.universe import (  # noqa: E402
    VOLUME_UNIVERSE_LABEL,
    VOLUME_UNIVERSE_SET,
)
from backend.yahoo import history_6m, history_ohlcv, snapshot  # noqa: E402

from backend.positions_view import list_active_positions  # noqa: E402

from .picks import generate_picks, get_or_generate_picks  # noqa: E402
from .picks_cache import ist_today_iso, read_picks, write_picks  # noqa: E402
from .schemas import (  # noqa: E402
    AccumulationDTO,
    HoldingAddRequest,
    Pick,
    PicksResponse,
    Position,
    PositionAsOf,
    PositionDatesResponse,
    PositionsResponse,
    StockDetail,
    StrategySignalDTO,
    TakePositionRequest,
)

from logging.handlers import RotatingFileHandler

_LOG_DIR = _PROJECT_ROOT / "data" / "logs"
_LOG_DIR.mkdir(parents=True, exist_ok=True)
_log_handlers: list[logging.Handler] = [logging.StreamHandler()]
try:
    _log_handlers.append(
        RotatingFileHandler(
            _LOG_DIR / "middleware.log",
            maxBytes=5 * 1024 * 1024,  # 5 MB per file, 2 backups = <=15 MB total
            backupCount=2,
            encoding="utf-8",
        )
    )
except OSError:
    pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=_log_handlers,
)

app = FastAPI(title="Stockiya", version="0.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup_self_heal() -> None:
    """On boot, check what data is current and trigger backfill in background.

    Skipped if SKIP_CATCHUP=1 (handy in tests / dev) or if DEMO_MODE=1.
    """
    if os.environ.get("SKIP_CATCHUP", "0") == "1":
        logging.getLogger("startup").info("SKIP_CATCHUP=1 — catchup disabled")
        return
    if os.environ.get("DEMO_MODE", "0") == "1":
        logging.getLogger("startup").info("DEMO_MODE=1 — catchup not needed")
        return
    import threading

    def _bg() -> None:
        try:
            from backend.catchup import run_catchup
            run_catchup()
        except Exception:
            logging.getLogger("startup").exception("catchup failed")

    t = threading.Thread(target=_bg, daemon=True, name="stockiya-catchup")
    t.start()
    logging.getLogger("startup").info("Catchup launched in background")


class BacktestRequest(BaseModel):
    as_of: str = Field(..., description="YYYY-MM-DD past trading date (or scan start)")
    end: Optional[str] = Field(
        default=None,
        description=(
            "Optional YYYY-MM-DD. If set and exactly one symbol is given, "
            "switches to Mode C — gate timeline scan from as_of to end."
        ),
    )
    symbols: Optional[list[str]] = Field(
        default=None,
        description="Optional. 1-2 symbols → Mode A (explain). Blank → Mode B (universe).",
    )
    hold_days: int = Field(
        default=180, ge=1, le=180,
        description=(
            "Forward-walk window in trading days. Defaults to 180 — the "
            "strategy's day-180 final-exit milestone. Not user-tunable in "
            "the UI; the strategy's own T1/T2/stop/day-45/day-90 milestones "
            "govern actual exits."
        ),
    )
    top_n: int = Field(default=3, ge=1, le=10)
    capital: float = Field(default=100000.0, gt=0)
    overrides: Optional[dict[str, float]] = Field(
        default=None,
        description=(
            "Backtest-only threshold overrides for the 5 high-control gates. "
            "Keys: hr_parabolic_30d_max_pct, hr_extended_vs_ma50_max, "
            "lt_obv_90d_slope_min, cs_atr_pct_max, vd_dryup_ratio, br_volume_mult."
        ),
    )


@app.post("/api/backtest")
def post_backtest(req: BacktestRequest) -> dict:
    """Run the live picker against a historical date and walk results forward.

    Mode auto-selected: 1-2 symbols → Mode A (deep explanation per symbol);
    blank or >2 symbols → Mode B (universe funnel + outcomes).
    """
    from backend.backtest import run_backtest
    try:
        return run_backtest(
            as_of=req.as_of,
            end=req.end,
            symbols=req.symbols,
            hold_days=req.hold_days,
            top_n=req.top_n,
            capital=req.capital,
            overrides=req.overrides,
        )
    except Exception as e:
        logging.getLogger("backtest").exception("backtest crashed")
        raise HTTPException(status_code=500, detail=f"backtest failed: {e}")


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "date_ist": ist_today_iso(),
        "demo_mode": os.environ.get("DEMO_MODE", "0") == "1",
    }


@app.get("/api/health/data")
def health_data() -> dict:
    """Per-file data-health probe. See backend/data_health.py for what is
    checked. Returned shape is consumed by frontend/src/pages/DataHealthPage."""
    from backend.data_health import probe
    return probe().to_dict()


@app.get("/api/picks", response_model=PicksResponse)
def get_picks() -> PicksResponse:
    return get_or_generate_picks()


@app.post("/api/picks/refresh", response_model=PicksResponse)
def refresh_picks() -> PicksResponse:
    """Full delete-and-recreate of today's picks, regardless of the clock."""
    return generate_picks(force=True)


@app.get("/api/positions", response_model=PositionsResponse)
def get_positions() -> PositionsResponse:
    """Active open holdings — each with today's recommended action."""
    def _close(sym: str):
        snap = snapshot(sym)
        return snap.get("current")
    items = list_active_positions(_close)
    return PositionsResponse(
        date_ist=ist_today_iso(),
        count=len(items),
        positions=[Position(**p) for p in items],
        demo_mode=os.environ.get("DEMO_MODE", "0") == "1",
    )


@app.get(
    "/api/positions/{symbol}/dates",
    response_model=PositionDatesResponse,
)
def position_dates(symbol: str) -> PositionDatesResponse:
    """Dates this symbol has an on-disk trace for (newest first) — the
    date-picker options. File-only, no fetch."""
    from backend.position_history import available_position_dates
    symbol = symbol.upper()
    return PositionDatesResponse(
        symbol=symbol, dates=available_position_dates(symbol),
    )


@app.get(
    "/api/positions/{symbol}/as_of/{date}",
    response_model=PositionAsOf,
)
def position_as_of_endpoint(symbol: str, date: str) -> PositionAsOf:
    """"If I'd entered on `date`, is it safe or risky as of today?" — computed
    from persisted traces only (deterministic, firewall-safe — never fetches)."""
    from backend.position_history import position_if_entered_on
    symbol = symbol.upper()
    return PositionAsOf(**position_if_entered_on(symbol, date))


@app.post("/api/positions/{pick_id}/take", response_model=PositionsResponse)
def take_position(pick_id: str, req: TakePositionRequest) -> PositionsResponse:
    """Mark a suggested pick as taken (paper or live), with optional
    user-actual fill. Blank user_* fields fall back to the scanner's
    numbers; positions_view re-anchors monitoring off whichever entry is
    populated.
    """
    from backend.portfolio import set_ownership
    updated = set_ownership(
        pick_id,
        req.ownership,
        user_entry_date=req.user_entry_date or "",
        user_entry_price=float(req.user_entry_price or 0),
        user_shares=int(req.user_shares or 0),
        user_notes=req.user_notes or "",
    )
    if updated is None:
        raise HTTPException(status_code=404, detail=f"pick_id {pick_id} not found")
    return get_positions()


@app.post("/api/positions/{pick_id}/decline", response_model=PositionsResponse)
def decline_position(pick_id: str) -> PositionsResponse:
    """Mark a suggested pick as declined. Monitoring/outcome trackers skip
    declined rows going forward; the row stays in portfolio.csv for audit.
    """
    from backend.portfolio import set_ownership
    updated = set_ownership(pick_id, "declined")
    if updated is None:
        raise HTTPException(status_code=404, detail=f"pick_id {pick_id} not found")
    return get_positions()


def _todays_pick_for(symbol: str) -> Pick | None:
    """Look up the current pick row for `symbol`.

    On non-trading days (weekend / no-data holiday) today's picks file
    doesn't exist; fall through to the previous active trading day so
    the detail panel stays consistent with /api/picks, which serves the
    same previous file. Keeps the "Pick Today" pill honest instead of
    disappearing on Sundays.
    """
    today = ist_today_iso()
    cached = read_picks(today)
    if cached is None:
        from backend.trading_day import load_previous_picks
        cached = load_previous_picks(today)
    if not cached:
        return None
    for p in cached.get("picks", []):
        if p.get("symbol") == symbol:
            return Pick(**p)
    return None


def _load_active_cached_picks() -> tuple[str, Optional[dict]]:
    """Return ``(effective_day, cached_picks_dict_or_none)`` without triggering a run."""
    from backend.trading_day import latest_completed_trading_day_iso, load_previous_picks

    raw_today = ist_today_iso()
    effective_day = latest_completed_trading_day_iso(raw_today)
    cached = read_picks(effective_day)
    if cached is None:
        cached = load_previous_picks(raw_today)
    target_day = str((cached or {}).get("date") or effective_day)
    return target_day, cached


@app.get("/api/holdings")
def list_holdings() -> dict:
    """Return the user's configured invested holdings list and config path."""
    from backend.my_holdings import holdings_file, load_my_holdings

    return {
        "symbols": load_my_holdings(),
        "config_path": str(holdings_file()),
    }


@app.post("/api/holdings")
def post_holding(req: HoldingAddRequest) -> dict:
    """Add one ticker to ``config/my_holdings.txt`` and evaluate ONLY that
    symbol in-place on the cached picks file (zero full-universe re-run)."""
    from backend.my_holdings import add_holding, evaluate_single_holding

    try:
        norm, symbols = add_holding(req.symbol)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    target_day, cached = _load_active_cached_picks()
    row = evaluate_single_holding(norm, target_day, picks_payload=cached)

    updated_rows: list[dict] = []
    if cached is not None:
        existing_map = {
            r["symbol"]: r
            for r in (cached.get("my_holdings") or [])
            if isinstance(r, dict) and r.get("symbol")
        }
        existing_map[norm] = row
        for sym in symbols:
            if sym in existing_map:
                updated_rows.append(existing_map[sym])
            else:
                updated_rows.append(
                    evaluate_single_holding(sym, target_day, picks_payload=cached)
                )
        cached = dict(cached)
        cached["my_holdings"] = updated_rows
        write_picks(target_day, cached)
    else:
        updated_rows = [row]

    return {
        "symbol": norm,
        "symbols": symbols,
        "row": row,
        "my_holdings": updated_rows,
    }


@app.delete("/api/holdings/{symbol}")
def delete_holding(symbol: str) -> dict:
    """Remove one ticker from ``config/my_holdings.txt`` and drop its row from
    the cached picks file in-place (zero full-universe re-run)."""
    from backend.my_holdings import remove_holding

    try:
        norm, removed, symbols = remove_holding(symbol)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    target_day, cached = _load_active_cached_picks()
    updated_rows: list[dict] = []
    if cached is not None:
        updated_rows = [
            r
            for r in (cached.get("my_holdings") or [])
            if isinstance(r, dict) and r.get("symbol") != norm
        ]
        cached = dict(cached)
        cached["my_holdings"] = updated_rows
        write_picks(target_day, cached)

    return {
        "symbol": norm,
        "removed": removed,
        "symbols": symbols,
        "my_holdings": updated_rows,
    }


@app.get("/api/stock/{symbol}", response_model=StockDetail)
def stock_detail(symbol: str) -> StockDetail:
    from backend.my_holdings import load_my_holdings

    symbol = symbol.upper()
    if symbol not in VOLUME_UNIVERSE_SET and symbol not in set(load_my_holdings()):
        raise HTTPException(
            status_code=404,
            detail=f"{symbol} not in {VOLUME_UNIVERSE_LABEL} universe or My Holdings",
        )

    cached = detail_cache.get(symbol)
    if cached is not None:
        return cached

    snap = snapshot(symbol)
    if snap.get("current") is None:
        raise HTTPException(status_code=502, detail=f"Could not fetch data for {symbol}")

    history = history_6m(symbol)
    ohlcv = history_ohlcv(symbol)
    accum = compute_accumulation(ohlcv, symbol=symbol)

    accumulation = AccumulationDTO(
        days_used=accum.days_used,
        verdict=accum.verdict,
        wyckoff_phase=accum.wyckoff_phase,
        entry_timing=accum.entry_timing,
        entry_timing_note=accum.entry_timing_note,
        accum_score=accum.accum_score,
        one_liner=accum.one_liner,
        vol_recent_10d=accum.vol_recent_10d,
        vol_avg_30d=accum.vol_avg_30d,
        vol_avg_90d=accum.vol_avg_90d,
        vol_trend_pct=accum.vol_trend_pct,
        up_down_vol_ratio=accum.up_down_vol_ratio,
        obv_slope_pct=accum.obv_slope_pct,
        ad_line_slope_pct=accum.ad_line_slope_pct,
        cmf_21d=accum.cmf_21d,
        mfi_14d=accum.mfi_14d,
        price_tightness_pct=accum.price_tightness_pct,
        price_change_30d_pct=accum.price_change_30d_pct,
        vwap_60d=accum.vwap_60d,
        price_vs_vwap_pct=accum.price_vs_vwap_pct,
        weinstein_stage=accum.weinstein_stage,
        weinstein_note=accum.weinstein_note,
        ma_30w=accum.ma_30w,
        ma_30w_slope_pct=accum.ma_30w_slope_pct,
        ma_50d=accum.ma_50d,
        ma_150d=accum.ma_150d,
        ma_200d=accum.ma_200d,
        minervini_template=accum.minervini_template,
        obv_slope_90d_pct=accum.obv_slope_90d_pct,
        obv_slope_180d_pct=accum.obv_slope_180d_pct,
        cmf_60d=accum.cmf_60d,
        up_down_vol_ratio_90d=accum.up_down_vol_ratio_90d,
        base_length_days=accum.base_length_days,
        vol_qoq_growth_pct=accum.vol_qoq_growth_pct,
        price_change_180d_pct=accum.price_change_180d_pct,
        pocket_pivot_count_30d=accum.pocket_pivot_count_30d,
        volume_dry_up=accum.volume_dry_up,
        canslim_breakout=accum.canslim_breakout,
        volume_event=accum.volume_event.as_dict() if accum.volume_event else None,
        block_deal_buy_count_30d=accum.block_deal_buy_count_30d,
        block_deal_sell_count_30d=accum.block_deal_sell_count_30d,
        block_deal_net_qty_ratio=accum.block_deal_net_qty_ratio,
        signals=[
            StrategySignalDTO(
                name=s.name, state=s.state, value=s.value,
                label=s.label, description=s.description,
            )
            for s in accum.signals
        ],
    )

    detail = StockDetail(
        symbol=symbol,
        company=snap.get("company") or symbol,
        sector=snap.get("sector"),
        industry=snap.get("industry"),
        current=snap.get("current"),
        day_change_pct=snap.get("day_change_pct"),
        fifty_two_w_high=snap.get("fifty_two_w_high"),
        fifty_two_w_low=snap.get("fifty_two_w_low"),
        ma200=snap.get("ma200"),
        return_3m_pct=snap.get("return_3m_pct"),
        return_1y_pct=snap.get("return_1y_pct"),
        accumulation=accumulation,
        history_6m=history,
        pick_today=_todays_pick_for(symbol),
        demo_mode=os.environ.get("DEMO_MODE", "0") == "1",
    )
    detail_cache.set(symbol, detail)
    return detail
