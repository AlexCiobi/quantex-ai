"""
BaseStrategy — abstract contract that every strategy module must satisfy.

This is intentionally minimal for STEP 2.  STEP 4 (Unified Backtest Engine)
will expand it so all 5 strategies share a single runner.

Invariant: the same generate_signal() implementation runs in both
backtest and live modes.  No strategy may maintain separate logic paths.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Optional

import pandas as pd


@dataclass
class BaseSignal:
    """Minimal fields shared by every strategy's signal."""
    signal_id: str
    strategy: str           # "SMC" | "CONTINUATION" | "BREAKOUT" | "SD" | "NEWS"
    direction: str          # "LONG" | "SHORT"
    entry_price: float
    stop_loss: float
    take_profit_1: float
    take_profit_2: Optional[float]
    rr_ratio: float
    confluence_score: float  # 0–100
    contracts: float
    risk_amount_usd: float


class BaseStrategy(ABC):
    """
    All strategy modules must implement generate_signal().

    The function receives a pre-sliced DataFrame window (candles 0..i inclusive)
    — never candles beyond index i.  This contract guarantees zero lookahead.
    """

    @staticmethod
    @abstractmethod
    def generate_signal(
        ltf_window: pd.DataFrame,
        htf_window: pd.DataFrame,
        config: Any,
        current_price: float,
        session: str,
        session_priority: str,
    ) -> Optional[BaseSignal]:
        """
        Pure function: given data available at candle i close, return a signal
        or None.  Must never read beyond the end of ltf_window / htf_window.
        """
        ...
