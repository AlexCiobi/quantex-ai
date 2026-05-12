"""Unit tests for BacktestExecutor."""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime, timedelta
from typing import List

import numpy as np
import pandas as pd
import pytest

from strategies.base import BaseStrategy
from strategies.models import Signal
from backtest.executor import BacktestExecutor
from backtest.models import BacktestResult


# ---------------------------------------------------------------------------
# Minimal concrete strategy for testing
# ---------------------------------------------------------------------------

class _StubStrategy(BaseStrategy):
    """Strategy that returns pre-configured signals."""

    def __init__(self, signals: List[Signal]):
        super().__init__({})
        self._signals = signals

    @classmethod
    def default_config(cls) -> dict:
        return {}

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        return df

    def generate_signals(self, df: pd.DataFrame) -> List[Signal]:
        return self._signals


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_df(n: int, base_price: float = 20000.0, spread: float = 10.0) -> pd.DataFrame:
    """Flat OHLCV DataFrame with given number of candles."""
    ts = [datetime(2026, 1, 1) + timedelta(minutes=5 * i) for i in range(n)]
    return pd.DataFrame({
        "timestamp": ts,
        "open": np.full(n, base_price),
        "high": np.full(n, base_price + spread),
        "low": np.full(n, base_price - spread),
        "close": np.full(n, base_price),
        "volume": np.full(n, 1000),
    })


def _make_signal(
    ts: datetime,
    direction: str = "LONG",
    entry: float = 20000.0,
    sl: float = 19950.0,
    tp1: float = 20075.0,
    tp2: float = 20150.0,
    tp3: float = 20250.0,
) -> Signal:
    return Signal(
        strategy_name="test",
        direction=direction,
        entry=entry,
        sl=sl,
        tp1=tp1,
        tp2=tp2,
        tp3=tp3,
        confluence_score=80,
        reason="test signal",
        timestamp=ts,
        timeframe="5m",
        symbol="NQ1!",
    )


# ===================================================================
# Tests
# ===================================================================

def test_basic_long_win():
    """TP1 is hit on the first candle after signal -> winning trade."""
    df = _make_df(20)
    sig_ts = df["timestamp"].iloc[5]

    # TP1 = 20075 — set the high of candle after signal above TP1
    sig = _make_signal(sig_ts, direction="LONG", entry=20000, sl=19950, tp1=20075)
    df.loc[df.index[6], "high"] = 20100  # TP1 will be hit
    df.loc[df.index[6], "low"] = 19960   # SL NOT hit (above 19950)

    strat = _StubStrategy([sig])
    executor = BacktestExecutor(strat, commission_per_trade=0.0)
    result = executor.run(df, "NQ1!", "5m", initial_capital=10000)

    assert result.total_trades == 1
    assert result.trades[0].exit_type == "TP1"
    assert result.trades[0].pnl_usd > 0
    assert result.final_capital > result.initial_capital


def test_basic_long_loss():
    """SL is hit -> losing trade."""
    df = _make_df(20)
    sig_ts = df["timestamp"].iloc[5]

    sig = _make_signal(sig_ts, direction="LONG", entry=20000, sl=19950, tp1=20075)
    # Candle after signal: low drops to SL, high stays below TP1
    df.loc[df.index[6], "low"] = 19940   # SL hit
    df.loc[df.index[6], "high"] = 20050  # TP1 NOT hit

    strat = _StubStrategy([sig])
    executor = BacktestExecutor(strat, commission_per_trade=0.0)
    result = executor.run(df, "NQ1!", "5m", initial_capital=10000)

    assert result.total_trades == 1
    assert result.trades[0].exit_type == "SL"
    assert result.trades[0].pnl_usd < 0


def test_circuit_breaker():
    """Multiple losing trades trigger circuit breaker at 15% drawdown."""
    n = 200
    df = _make_df(n, base_price=20000, spread=5)

    # Create 20 signals spaced far enough apart, each will hit SL
    signals = []
    for i in range(20):
        idx = i * 8 + 2
        if idx + 2 >= n:
            break
        sig_ts = df["timestamp"].iloc[idx]
        # SL = 50 pts below entry -> loss = 50 * 20 * 1 = $1000 per trade
        sig = _make_signal(
            sig_ts, direction="LONG",
            entry=20000, sl=19950,
            tp1=20200, tp2=20300, tp3=20400,
        )
        signals.append(sig)
        # Make the candle after signal hit SL
        df.loc[df.index[idx + 1], "low"] = 19940
        df.loc[df.index[idx + 1], "high"] = 20010  # nowhere near TP

    strat = _StubStrategy(signals)
    executor = BacktestExecutor(strat, commission_per_trade=0.0)
    result = executor.run(df, "NQ1!", "5m", initial_capital=10000, circuit_breaker_pct=0.15)

    assert result.circuit_breaker_triggered is True
    # Should have stopped before processing all 20 signals
    assert result.total_trades < len(signals)
    assert result.circuit_breaker_at_trade > 0


def test_position_sizing():
    """Verify position sizing: equity=10000, risk=1%, sl_distance=50pts, point_val=20."""
    df = _make_df(20)
    sig_ts = df["timestamp"].iloc[5]

    # SL distance = 50 points
    sig = _make_signal(sig_ts, direction="LONG", entry=20000, sl=19950, tp1=20075)
    df.loc[df.index[6], "high"] = 20100
    df.loc[df.index[6], "low"] = 19960

    strat = _StubStrategy([sig])
    executor = BacktestExecutor(strat, commission_per_trade=0.0, nq_point_value=20.0)
    result = executor.run(df, "NQ1!", "5m", initial_capital=10000, risk_per_trade=0.01)

    # risk_usd = 10000 * 0.01 = 100
    # size = floor(100 / (50 * 20)) = floor(0.1) = 0 -> max(1, 0) = 1
    assert result.trades[0].position_size == 1


def test_timeout_exit():
    """Price never hits SL or TP for 50 candles -> TIMEOUT exit."""
    df = _make_df(80, base_price=20000, spread=2)  # very tight spread
    sig_ts = df["timestamp"].iloc[5]

    # TP1=20075 and SL=19950 are far beyond the ±2 spread
    sig = _make_signal(sig_ts, direction="LONG", entry=20000, sl=19950, tp1=20075)

    strat = _StubStrategy([sig])
    executor = BacktestExecutor(strat, commission_per_trade=0.0)
    result = executor.run(df, "NQ1!", "5m", initial_capital=10000)

    assert result.total_trades == 1
    assert result.trades[0].exit_type == "TIMEOUT"
