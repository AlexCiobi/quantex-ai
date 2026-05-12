"""Abstract base class for all trading strategies."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List, Tuple

import pandas as pd

from strategies.models import Signal


class BaseStrategy(ABC):
    """Every strategy inherits from this and implements the three abstract methods."""

    def __init__(self, config: dict) -> None:
        merged = self.default_config()
        merged.update(config)
        self.config = merged

    @classmethod
    @abstractmethod
    def default_config(cls) -> dict:
        """Return default configuration values for this strategy."""
        ...

    @abstractmethod
    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add indicator columns to *df* in-place and return it."""
        ...

    @abstractmethod
    def generate_signals(self, df: pd.DataFrame) -> List[Signal]:
        """Return signals found in *df*. Never raises — returns [] if nothing found."""
        ...

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
        """Average True Range using Wilder's smoothing (EWM)."""
        high = df["high"]
        low = df["low"]
        prev_close = df["close"].shift(1)
        tr = pd.concat(
            [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
            axis=1,
        ).max(axis=1)
        return tr.ewm(span=period, adjust=False).mean()

    @staticmethod
    def _rr_targets(
        entry: float,
        sl: float,
        rr1: float = 1.5,
        rr2: float = 3.0,
        rr3: float = 5.0,
    ) -> Tuple[float, float, float]:
        """Calculate TP levels from entry and SL distance."""
        risk = abs(entry - sl)
        direction = 1.0 if entry > sl else -1.0
        tp1 = entry + direction * risk * rr1
        tp2 = entry + direction * risk * rr2
        tp3 = entry + direction * risk * rr3
        return tp1, tp2, tp3
