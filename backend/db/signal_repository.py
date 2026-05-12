"""
SignalRepository — async data access for the signals table.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.signal import SignalModel


class SignalRepository:
    """
    CRUD operations for signals.

    Handles both backtest-sourced signals (batch save) and live signals
    (single save).

    Usage:
        async with AsyncSessionLocal() as session:
            repo = SignalRepository(session)
            await repo.save_many(signals_list, run_id="...", strategy="CONTINUATION")
            await session.commit()
    """

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save(
        self,
        signal_dict: Dict[str, Any],
        strategy: str,
        symbol: str,
        source: str = "LIVE",
        backtest_run_id: Optional[str] = None,
        signal_timestamp: Optional[datetime] = None,
    ) -> SignalModel:
        """
        Persist a single signal dict (from signal.to_dict()) to the database.
        """
        row = SignalModel(
            id              = str(uuid.uuid4()),
            signal_id       = signal_dict.get("signal_id", str(uuid.uuid4())),
            strategy        = strategy,
            symbol          = symbol,
            direction       = signal_dict.get("direction", "LONG"),
            entry_price     = float(signal_dict.get("entry_price", 0.0)),
            stop_loss       = float(signal_dict.get("stop_loss",   0.0)),
            take_profit_1   = float(signal_dict.get("take_profit_1", 0.0)),
            take_profit_2   = (
                float(signal_dict["take_profit_2"])
                if signal_dict.get("take_profit_2") is not None
                else None
            ),
            rr_ratio        = signal_dict.get("rr_ratio"),
            confluence_score   = signal_dict.get("confluence_score"),
            active_confluences = signal_dict.get("active_confluences"),
            session            = signal_dict.get("session"),
            source             = source,
            backtest_run_id    = backtest_run_id,
            signal_data        = signal_dict,
            signal_timestamp   = signal_timestamp,
        )
        self.session.add(row)
        await self.session.flush()
        return row

    async def save_many(
        self,
        signals: List[Dict[str, Any]],
        strategy: str,
        symbol: str,
        backtest_run_id: Optional[str] = None,
        source: str = "BACKTEST",
    ) -> List[SignalModel]:
        """
        Batch-insert multiple signals (e.g. after a backtest run).
        Returns the list of persisted rows.
        """
        rows = []
        for sig in signals:
            ts = sig.get("timestamp")
            if isinstance(ts, str):
                try:
                    ts = datetime.fromisoformat(ts)
                except ValueError:
                    ts = None

            row = SignalModel(
                id              = str(uuid.uuid4()),
                signal_id       = sig.get("signal_id", str(uuid.uuid4())),
                strategy        = strategy,
                symbol          = symbol,
                direction       = sig.get("direction", "LONG"),
                entry_price     = float(sig.get("entry_price", 0.0)),
                stop_loss       = float(sig.get("stop_loss",   0.0)),
                take_profit_1   = float(sig.get("take_profit_1", 0.0)),
                take_profit_2   = (
                    float(sig["take_profit_2"])
                    if sig.get("take_profit_2") is not None
                    else None
                ),
                rr_ratio        = sig.get("rr_ratio"),
                confluence_score   = sig.get("confluence_score"),
                active_confluences = sig.get("active_confluences"),
                session            = sig.get("session"),
                source             = source,
                backtest_run_id    = backtest_run_id,
                signal_data        = sig,
                signal_timestamp   = ts,
            )
            self.session.add(row)
            rows.append(row)

        await self.session.flush()
        return rows

    async def get_by_signal_id(self, signal_id: str) -> Optional[SignalModel]:
        stmt   = select(SignalModel).where(SignalModel.signal_id == signal_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_recent(
        self,
        strategy: Optional[str] = None,
        symbol: Optional[str]   = None,
        source: Optional[str]   = None,
        backtest_run_id: Optional[str] = None,
        limit: int = 50,
    ) -> List[SignalModel]:
        """Return recent signals with optional filters."""
        stmt = (
            select(SignalModel)
            .order_by(SignalModel.created_at.desc())
            .limit(min(limit, 200))
        )
        if strategy:
            stmt = stmt.where(SignalModel.strategy == strategy)
        if symbol:
            stmt = stmt.where(SignalModel.symbol == symbol)
        if source:
            stmt = stmt.where(SignalModel.source == source)
        if backtest_run_id:
            stmt = stmt.where(SignalModel.backtest_run_id == backtest_run_id)

        result = await self.session.execute(stmt)
        return list(result.scalars().all())
