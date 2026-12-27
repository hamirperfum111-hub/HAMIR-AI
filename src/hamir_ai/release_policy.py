"""Fail-closed release policy for strategy engines.

A runtime environment variable is necessary but never sufficient to release an
engine. The source-controlled approval stays false until the full statistical
and prospective-paper release criteria have been met and reviewed.
"""
from __future__ import annotations

import os

# Deliberately fail-closed after the 2026-12-27 validation audit.
# Change an entry only in a reviewed commit with an attached passing validation
# report; environment variables alone must never promote a research strategy.
ENGINE_RELEASE_APPROVALS: dict[str, bool] = {
    "crypto": False,
    "gold": False,
    "super_risky": False,
}

_ENV_BY_ENGINE = {
    "crypto": "TELEGRAM_STRATEGY_APPROVED",
    "gold": "TELEGRAM_GOLD_STRATEGY_APPROVED",
    "super_risky": "TELEGRAM_SUPER_RISKY_APPROVED",
}


def engine_release_approved(engine: str) -> bool:
    """Return true only when source approval and the independent runtime gate agree."""
    env_name = _ENV_BY_ENGINE.get(engine)
    if env_name is None:
        return False
    return ENGINE_RELEASE_APPROVALS.get(engine, False) and (
        os.getenv(env_name, "false").strip().lower() == "true"
    )
