"""
Shared dataclasses for the SmartFlow backtest system.

Extracted here to break the circular import between base_engine.py and engine.py:
  base_engine.py needs BacktestResult/BacktestTrade
  engine.py      needs BaseBacktestEngine

Both now import from this module instead of from each other.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class BacktestTrade:
    trade_id: str
    direction: str
    entry_price: float
    stop_loss: float
    take_profit_1: float
    take_profit_2: Optional[float]
    planned_rr: float
    contracts: float
    entry_time: datetime
    initial_stop_loss: Optional[float] = None   # SL at signal time (stop_loss mutates on BE/trail)
    exit_time: Optional[datetime] = None
    exit_price: Optional[float] = None
    result: Optional[str] = None   # WIN / LOSS / BREAKEVEN
    achieved_rr: Optional[float] = None
    pnl_points: Optional[float] = None
    pnl_usd: Optional[float] = None
    session: str = ""
    confluences_used: List[str] = field(default_factory=list)
    signal: Optional[Any] = None   # TradeSignal — typed as Any to avoid circular import


@dataclass
class BacktestResult:
    run_id: str
    config: Any                    # BacktestConfig subclass — typed as Any to avoid circular import
    trades: List[BacktestTrade]
    signals: List[Any]             # List[TradeSignal]
    metrics: dict
    equity_curve: List[Dict]
    started_at: datetime
    completed_at: Optional[datetime] = None
    account_blown: bool = False
    account_blown_at: Optional[datetime] = None
