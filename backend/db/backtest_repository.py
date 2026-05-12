"""
BacktestRunRepository — async data access for the backtest_runs table.

All methods accept an AsyncSession injected by the FastAPI dependency or
created manually inside a background task.
"""

from __future__ import annotations

import dataclasses
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backtest.engine import BacktestResult, BacktestTrade
from models.backtest_run import BacktestRunModel


# ── Serialization helpers ─────────────────────────────────────────────────────

def _safe(val: Any) -> Any:
    """Convert a single value to a JSON-safe type."""
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.isoformat()
    if isinstance(val, (int, float, bool, str)):
        return val
    # pandas Timestamp → str
    if hasattr(val, "isoformat"):
        return val.isoformat()
    return str(val)


def _serialize(obj: Any) -> Any:
    """
    Recursively convert dataclasses / lists / dicts to JSON-safe structures.

    Handles:
      - Python dataclasses  → dict of fields
      - datetime / Timestamp → ISO string
      - lists / tuples       → list
      - dicts                → dict
    """
    if obj is None:
        return None
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {
            f.name: _serialize(getattr(obj, f.name))
            for f in dataclasses.fields(obj)
        }
    if isinstance(obj, datetime):
        return obj.isoformat()
    if hasattr(obj, "isoformat"):          # pandas Timestamp
        return obj.isoformat()
    if isinstance(obj, (list, tuple)):
        return [_serialize(v) for v in obj]
    if isinstance(obj, dict):
        return {k: _serialize(v) for k, v in obj.items()}
    if isinstance(obj, (int, float, bool, str)):
        return obj
    return str(obj)                        # fallback


# ── Repository ────────────────────────────────────────────────────────────────

class BacktestRunRepository:
    """
    CRUD operations for backtest_runs.

    Usage (inside an async route or background task):
        async with AsyncSessionLocal() as session:
            repo = BacktestRunRepository(session)
            run  = await repo.save(result, strategy="CONTINUATION")
            await session.commit()
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save(
        self,
        result: BacktestResult,
        strategy: str,
    ) -> BacktestRunModel:
        """
        Persist a BacktestResult to the database.

        Extracts key metrics into dedicated columns; stores the full config,
        metrics dict, equity curve, and trades as JSONB blobs.
        """
        config  = result.config
        metrics = result.metrics or {}

        run = BacktestRunModel(
            id            = str(uuid.uuid4()),
            run_id        = result.run_id,
            strategy      = strategy,
            symbol        = getattr(config, "symbol", "UNKNOWN"),
            ltf           = getattr(config, "ltf",    ""),
            htf           = getattr(config, "htf",    ""),
            total_trades  = int(metrics.get("total_trades", 0)),
            wins          = int(metrics.get("wins",   0)),
            losses        = int(metrics.get("losses", 0)),
            win_rate      = metrics.get("win_rate"),
            profit_factor = metrics.get("profit_factor"),
            max_drawdown_pct = metrics.get("max_drawdown_pct"),
            total_pnl_usd    = metrics.get("total_pnl_usd"),
            sharpe_ratio     = metrics.get("sharpe_ratio"),
            account_blown    = bool(result.account_blown),
            status           = "BLOWN" if result.account_blown else "COMPLETED",
            config_json      = _serialize(config),
            metrics_json     = metrics,
            equity_curve_json= result.equity_curve,
            trades_json      = [_serialize(t) for t in result.trades],
            started_at       = result.started_at,
            completed_at     = result.completed_at,
        )
        self.session.add(run)
        await self.session.flush()
        return run

    async def get_by_run_id(self, run_id: str) -> Optional[BacktestRunModel]:
        """Fetch a run by its run_id. Returns None if not found."""
        stmt   = select(BacktestRunModel).where(BacktestRunModel.run_id == run_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_recent(
        self,
        strategy: Optional[str] = None,
        symbol: Optional[str]   = None,
        limit: int = 20,
    ) -> List[BacktestRunModel]:
        """
        Return the most recently created backtest runs.

        Args:
            strategy: filter by "SMC" | "CONTINUATION" | "BREAKOUT" (optional)
            symbol:   filter by instrument symbol (optional)
            limit:    maximum rows to return (default 20, max 100)
        """
        stmt = (
            select(BacktestRunModel)
            .order_by(BacktestRunModel.created_at.desc())
            .limit(min(limit, 100))
        )
        if strategy:
            stmt = stmt.where(BacktestRunModel.strategy == strategy)
        if symbol:
            stmt = stmt.where(BacktestRunModel.symbol == symbol)

        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def delete(self, run_id: str) -> bool:
        """Delete a run. Returns True if a row was deleted."""
        run = await self.get_by_run_id(run_id)
        if run is None:
            return False
        await self.session.delete(run)
        await self.session.flush()
        return True
