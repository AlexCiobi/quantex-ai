"""
SQLAlchemy model for the signals table.

Stores generated signals from all three strategies, whether they originated
from a backtest run ("BACKTEST") or the live scanner ("LIVE").
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import Boolean, DateTime, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from database import Base


class SignalModel(Base):
    __tablename__ = "signals"

    # ── Primary key ───────────────────────────────────────────────────────────
    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    signal_id: Mapped[str] = mapped_column(
        String(36), unique=True, nullable=False, index=True
    )

    # ── Strategy / instrument ─────────────────────────────────────────────────
    strategy:  Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    symbol:    Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    # "LONG" | "SHORT"

    # ── Trade levels ──────────────────────────────────────────────────────────
    entry_price:   Mapped[float]         = mapped_column(Numeric(12, 4), nullable=False)
    stop_loss:     Mapped[float]         = mapped_column(Numeric(12, 4), nullable=False)
    take_profit_1: Mapped[float]         = mapped_column(Numeric(12, 4), nullable=False)
    take_profit_2: Mapped[Optional[float]]= mapped_column(Numeric(12, 4), nullable=True)
    rr_ratio:      Mapped[Optional[float]]= mapped_column(Numeric(6, 2),  nullable=True)

    # ── Quality ───────────────────────────────────────────────────────────────
    confluence_score:   Mapped[Optional[float]]= mapped_column(Numeric(5, 1), nullable=True)
    active_confluences: Mapped[Optional[List]] = mapped_column(JSONB, nullable=True)

    # ── Context ───────────────────────────────────────────────────────────────
    session: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    source:  Mapped[str]           = mapped_column(String(20), default="BACKTEST")
    # "BACKTEST" | "LIVE"

    # ── Backtest linkage (nullable for LIVE signals) ──────────────────────────
    backtest_run_id: Mapped[Optional[str]] = mapped_column(
        String(36), nullable=True, index=True
    )

    # ── Full signal data ──────────────────────────────────────────────────────
    signal_data: Mapped[Optional[Dict]] = mapped_column(JSONB, nullable=True)

    # ── Timestamps ────────────────────────────────────────────────────────────
    signal_timestamp: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "signal_id":         self.signal_id,
            "strategy":          self.strategy,
            "symbol":            self.symbol,
            "direction":         self.direction,
            "entry_price":       float(self.entry_price),
            "stop_loss":         float(self.stop_loss),
            "take_profit_1":     float(self.take_profit_1),
            "take_profit_2":     float(self.take_profit_2) if self.take_profit_2 else None,
            "rr_ratio":          float(self.rr_ratio)      if self.rr_ratio       else None,
            "confluence_score":  float(self.confluence_score) if self.confluence_score else None,
            "active_confluences":self.active_confluences,
            "session":           self.session,
            "source":            self.source,
            "backtest_run_id":   self.backtest_run_id,
            "signal_timestamp":  self.signal_timestamp.isoformat() if self.signal_timestamp else None,
            "created_at":        self.created_at.isoformat() if self.created_at else None,
        }
