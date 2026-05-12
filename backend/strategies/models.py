"""Signal dataclass used by all strategies."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass
class Signal:
    strategy_name: str
    direction: str  # 'LONG' or 'SHORT'
    entry: float
    sl: float
    tp1: float
    tp2: float
    tp3: float
    confluence_score: int  # 0-100
    reason: str  # human-readable explanation for Claude
    timestamp: datetime
    timeframe: str
    symbol: str
