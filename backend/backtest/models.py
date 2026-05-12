"""Dataclasses for the new BacktestExecutor results."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List

from strategies.models import Signal


@dataclass
class TradeResult:
    signal: Signal
    entry_time: datetime
    exit_time: datetime
    exit_type: str  # 'TP1', 'TP2', 'TP3', 'SL', 'TIMEOUT'
    entry_price: float
    exit_price: float
    pnl_points: float
    pnl_usd: float
    position_size: float
    mae: float  # max adverse excursion in points
    mfe: float  # max favorable excursion in points
    equity_before: float
    equity_after: float


@dataclass
class BacktestResult:
    strategy_name: str
    symbol: str
    timeframe: str
    start_date: datetime
    end_date: datetime
    initial_capital: float
    final_capital: float
    total_pnl_usd: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate: float
    profit_factor: float
    sharpe_ratio: float
    max_drawdown_pct: float
    max_drawdown_usd: float
    avg_rr: float
    expectancy: float
    avg_winning_trade: float
    avg_losing_trade: float
    largest_win: float
    largest_loss: float
    consecutive_wins_max: int
    consecutive_losses_max: int
    equity_curve: List[float] = field(default_factory=list)
    equity_curve_times: List[datetime] = field(default_factory=list)
    monthly_returns: Dict[str, float] = field(default_factory=dict)
    trades: List[TradeResult] = field(default_factory=list)
    circuit_breaker_triggered: bool = False
    circuit_breaker_at_trade: int = 0
