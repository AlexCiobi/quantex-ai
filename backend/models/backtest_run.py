"""
SQLAlchemy model for the backtest_runs table.

Stores the result of every backtest run (SMC, Continuation, Breakout).
Key metrics are denormalized into dedicated columns for fast querying;
full trade/equity data is stored as JSONB blobs.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import Boolean, DateTime, Integer, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class BacktestRunModel(Base):
    __tablename__ = "backtest_runs"

    # ── Primary key ───────────────────────────────────────────────────────────
    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    run_id: Mapped[str] = mapped_column(String(36), unique=True, nullable=False, index=True)

    # ── Strategy / instrument ─────────────────────────────────────────────────
    strategy: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    # "SMC" | "CONTINUATION" | "BREAKOUT"
    symbol: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    ltf:    Mapped[str] = mapped_column(String(10), nullable=False)
    htf:    Mapped[str] = mapped_column(String(10), nullable=False)

    # ── Key metrics (denormalized for fast listing queries) ───────────────────
    total_trades:     Mapped[int]            = mapped_column(Integer,        default=0)
    wins:             Mapped[int]            = mapped_column(Integer,        default=0)
    losses:           Mapped[int]            = mapped_column(Integer,        default=0)
    win_rate:         Mapped[Optional[float]]= mapped_column(Numeric(6, 2),  nullable=True)
    profit_factor:    Mapped[Optional[float]]= mapped_column(Numeric(8, 2),  nullable=True)
    max_drawdown_pct: Mapped[Optional[float]]= mapped_column(Numeric(6, 2),  nullable=True)
    total_pnl_usd:    Mapped[Optional[float]]= mapped_column(Numeric(12, 2), nullable=True)
    sharpe_ratio:     Mapped[Optional[float]]= mapped_column(Numeric(6, 2),  nullable=True)

    # ── Status ────────────────────────────────────────────────────────────────
    account_blown: Mapped[bool] = mapped_column(Boolean, default=False)
    status:        Mapped[str]  = mapped_column(String(20), default="COMPLETED")
    # "COMPLETED" | "BLOWN" | "ABORTED"

    # ── Full data blobs ───────────────────────────────────────────────────────
    config_json:      Mapped[Optional[Dict]] = mapped_column(JSONB, nullable=True)
    metrics_json:     Mapped[Optional[Dict]] = mapped_column(JSONB, nullable=True)
    equity_curve_json:Mapped[Optional[List]] = mapped_column(JSONB, nullable=True)
    trades_json:      Mapped[Optional[List]] = mapped_column(JSONB, nullable=True)

    # ── Timestamps ────────────────────────────────────────────────────────────
    started_at:   Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def to_summary_dict(self) -> Dict[str, Any]:
        """Lightweight dict for list endpoints (no large JSONB blobs)."""
        return {
            "run_id":          self.run_id,
            "strategy":        self.strategy,
            "symbol":          self.symbol,
            "ltf":             self.ltf,
            "htf":             self.htf,
            "total_trades":    self.total_trades,
            "win_rate":        float(self.win_rate)         if self.win_rate         is not None else None,
            "profit_factor":   float(self.profit_factor)   if self.profit_factor    is not None else None,
            "max_drawdown_pct":float(self.max_drawdown_pct)if self.max_drawdown_pct is not None else None,
            "total_pnl_usd":   float(self.total_pnl_usd)   if self.total_pnl_usd   is not None else None,
            "account_blown":   self.account_blown,
            "status":          self.status,
            "started_at":      self.started_at.isoformat()  if self.started_at   else None,
            "completed_at":    self.completed_at.isoformat()if self.completed_at else None,
            "created_at":      self.created_at.isoformat()  if self.created_at   else None,
        }

    def to_full_dict(self) -> Dict[str, Any]:
        """Full dict including JSONB blobs for detail endpoints."""
        d = self.to_summary_dict()
        d["config"]      = self.config_json
        d["metrics"]     = self.metrics_json
        d["equity_curve"]= self.equity_curve_json
        d["trades"]      = self.trades_json
        return d
