"""Opt-in Strict Distribution & Unusual-Volume Shield (Rules 1-3, default OFF).

Master switch:
    STOCKYA_STRICT_DIST_SHIELD=0   (DEFAULT OFF — preserves frozen 2026-12-25 baseline)
    STOCKYA_STRICT_DIST_SHIELD=1   enables Rules 1, 2, and 3 together

Fine-grained ablation overrides (for offline walk-forward benchmarking; when
unset or empty, each rule inherits STOCKYA_STRICT_DIST_SHIELD):
    STOCKYA_SHIELD_INTRADAY     Rule 1: green intraday trigger (Close >= Open) +
                                        block vol_regime == 'distributing'
                                        (and Weekly 10w Mon->Fri buy share > 45%)
    STOCKYA_SHIELD_DUMP_MEMORY  Rule 2: 5-session acute dump & churning-stall
                                        memory in [DV] + Weekly dist_weeks_6w <= 1
    STOCKYA_SHIELD_UNUSUAL_VOL  Rule 3: Daily self-normalized unusual volume
                                        (vol_ratio_50 >= 1.50x & vol_pctile120 >= 80)

Note: NSE bulk/block-deal vetting is intentionally NOT bundled here. On NSE,
pre-arranged PE/promoter overhang clearances absorbed by sub-0.5% mutual fund
buyers print as net-sell in bulk deals; bulk-deal rules must be benchmarked
separately against NSE deal archives before ever gating BUYs.
"""
from __future__ import annotations

import os


def _parse_flag(raw: str) -> bool:
    return raw.strip().lower() in ("1", "true", "yes", "on")


def shield_enabled() -> bool:
    """Master switch — default OFF until multi-year OOS backtest proves lift."""
    raw = os.environ.get("STOCKYA_STRICT_DIST_SHIELD", "0")
    return _parse_flag(raw)


def _rule_enabled(sub_env: str) -> bool:
    raw = os.environ.get(sub_env)
    if raw is not None and raw.strip() != "":
        return _parse_flag(raw)
    return shield_enabled()


def intraday_guard_enabled() -> bool:
    """Rule 1: require Close >= Open on trigger and block distributing intraday regime."""
    return _rule_enabled("STOCKYA_SHIELD_INTRADAY")


def dump_memory_enabled() -> bool:
    """Rule 2: 5-session acute dump/churn memory in [DV] + Weekly dist_weeks_6w <= 1."""
    return _rule_enabled("STOCKYA_SHIELD_DUMP_MEMORY")


def unusual_vol_enabled() -> bool:
    """Rule 3: Daily BUY requires vol_ratio_50 >= 1.50x & vol_pctile120 >= 80."""
    return _rule_enabled("STOCKYA_SHIELD_UNUSUAL_VOL")
