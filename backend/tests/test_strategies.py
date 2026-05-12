"""Unit tests for the 5 strategy implementations.

Each strategy gets two tests:
  a) _generates_long_signal — synthetic data that satisfies LONG conditions
  b) _no_signal_flat_market — flat/random data that should NOT trigger
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from strategies.smc import SMCStrategy
from strategies.continuation import ContinuationStrategy
from strategies.breakout import BreakoutStrategy
from strategies.supply_demand import SupplyDemandStrategy
from strategies.news_sentiment import NewsSentimentStrategy


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ts(n: int, base: datetime = datetime(2026, 1, 1)) -> list:
    return [base + timedelta(minutes=5 * i) for i in range(n)]


def _flat_df(n: int = 300, price: float = 100.0) -> pd.DataFrame:
    """Truly constant market — no strategy should trigger on perfectly flat data."""
    close = np.full(n, price)
    return pd.DataFrame({
        "timestamp": _ts(n),
        "open": close.copy(),
        "high": close + 0.001,
        "low": close - 0.001,
        "close": close,
        "volume": np.full(n, 1000),
    })


# ===================================================================
# 1. SMCStrategy
# ===================================================================

def test_smc_generates_long_signal():
    """Clean SMC setup: swing range → sweep below → MSS → BOS → OB confluence."""
    n = 40
    close = np.full(n, 100.0)
    open_ = np.full(n, 100.0)
    high = np.full(n, 101.0)
    low = np.full(n, 99.0)
    vol = np.full(n, 5000)

    # Candles 15-24 (lookback window for i=25): establish swing range
    # swing_low = 95, swing_high = 105
    for j in range(15, 25):
        close[j] = 100.0
        open_[j] = 100.0
        high[j] = 105.0
        low[j] = 95.0

    # Candle 24 (i-1 for MSS): close above swing_high=105
    close[24] = 106.0
    open_[24] = 107.0  # bearish candle → serves as Order Block
    high[24] = 108.0
    low[24] = 105.5

    # Candle 25 (target candle):
    #   - Sweep: low < swing_low(95), close > swing_low(95) ✓
    #   - BOS: close > swing_high(105) ✓
    #   - OB: candle 24 is bearish, price enters OB range [105.5, 108]
    close[25] = 106.0
    open_[25] = 105.0
    high[25] = 107.0
    low[25] = 93.0  # sweeps below swing_low=95

    df = pd.DataFrame({
        "timestamp": _ts(n),
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": vol,
    })

    strat = SMCStrategy({"swing_lookback": 10, "min_confluence": 1})
    sigs = strat.generate_signals(df)
    long_sigs = [s for s in sigs if s.direction == "LONG"]

    assert len(long_sigs) >= 1, f"Expected LONG signal, got {len(long_sigs)} signals"
    s = long_sigs[0]
    assert s.confluence_score > 0
    assert s.tp1 > s.entry > s.sl


def test_smc_no_signal_flat_market():
    strat = SMCStrategy({})
    sigs = strat.generate_signals(_flat_df())
    assert sigs == []


# ===================================================================
# 2. ContinuationStrategy
# ===================================================================

def test_continuation_generates_long_signal():
    """Strong uptrend with pullback to EMA20."""
    n = 300
    # Start with strong uptrend so EMA200 is established and rising
    t = np.arange(n, dtype=float)
    close = 100 + t * 0.5 + np.sin(t / 10) * 2  # uptrend with oscillation
    open_ = close - 0.2
    high = close + 1.5
    low = close - 1.5
    vol = np.full(n, 5000)

    # Near the end, create a pullback toward EMA20 with RSI cooling
    # The EMAs will be rising and aligned naturally from the uptrend
    # Pull price down toward EMA20 for the last few candles
    for i in range(280, 295):
        close[i] = close[279] - (i - 279) * 0.3  # gentle pullback
        open_[i] = close[i] + 0.2
        high[i] = close[i] + 0.5
        low[i] = close[i] - 0.5

    # Resume — this candle should trigger
    close[295] = close[294] + 0.3
    open_[295] = close[294]
    high[295] = close[295] + 0.5
    low[295] = close[295] - 0.5

    df = pd.DataFrame({
        "timestamp": _ts(n),
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": vol,
    })

    strat = ContinuationStrategy({
        "rsi_pullback_min": 30,
        "rsi_pullback_max": 60,
    })
    sigs = strat.generate_signals(df)
    long_sigs = [s for s in sigs if s.direction == "LONG"]

    assert len(long_sigs) >= 1, f"Expected LONG signal, got {len(long_sigs)}"
    s = long_sigs[0]
    assert s.confluence_score > 0
    assert s.tp1 > s.entry > s.sl


def test_continuation_no_signal_flat_market():
    strat = ContinuationStrategy({})
    sigs = strat.generate_signals(_flat_df())
    assert sigs == []


# ===================================================================
# 3. BreakoutStrategy
# ===================================================================

def test_breakout_generates_long_signal():
    """Tight consolidation followed by a breakout above range high (volume not required)."""
    n = 50
    price = 100.0
    close = np.full(n, price)
    open_ = np.full(n, price)
    high = np.full(n, price + 1.0)
    low = np.full(n, price - 1.0)
    vol = np.full(n, 1000)

    # Small body candles inside consolidation for quality check (body < 0.5*ATR)
    rng = np.random.RandomState(7)
    for i in range(n):
        noise = rng.uniform(-0.3, 0.3)
        close[i] = price + noise
        open_[i] = price + noise + 0.1  # small body
        high[i] = price + 1.0 + abs(noise) * 0.2
        low[i] = price - 1.0 - abs(noise) * 0.2

    # Ensure last 3 candles before breakout close below range high
    for i in range(n - 4, n - 1):
        close[i] = price + 0.5
        open_[i] = price + 0.4

    # Breakout candle: close above range high
    range_high_approx = price + 1.0 + 0.1
    close[-1] = range_high_approx + 3.0
    high[-1] = range_high_approx + 4.0
    low[-1] = price + 0.5
    open_[-1] = price + 0.8
    vol[-1] = 1000  # no volume surge needed

    df = pd.DataFrame({
        "timestamp": _ts(n),
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": vol,
    })

    # require_volume_surge=False by default
    strat = BreakoutStrategy({"consolidation_candles": 15})
    sigs = strat.generate_signals(df)
    long_sigs = [s for s in sigs if s.direction == "LONG"]

    assert len(long_sigs) >= 1, f"Expected LONG signal, got {len(long_sigs)}"
    s = long_sigs[0]
    assert s.confluence_score > 0
    assert s.tp1 > s.entry > s.sl
    # Entry should be limit order at range_high + 0.25, not candle close
    assert s.entry < s.tp1


def test_breakout_no_signal_flat_market():
    strat = BreakoutStrategy({})
    sigs = strat.generate_signals(_flat_df())
    assert sigs == []


# ===================================================================
# 4. SupplyDemandStrategy
# ===================================================================

def test_supply_demand_generates_long_signal():
    """Create a demand zone (small candle + big impulse up), then price returns."""
    n = 80
    close = np.linspace(100, 105, n).copy()
    open_ = close - 0.3
    high = close + 1.0
    low = close - 1.0
    vol = np.full(n, 3000)

    # Consolidation candle at index 30 — tiny body
    close[30] = 102.0
    open_[30] = 102.01  # body = 0.01 (tiny)
    high[30] = 102.5
    low[30] = 101.5

    # Impulse candle at index 31 — big move up
    close[31] = 115.0  # massive impulse
    open_[31] = 102.5
    high[31] = 116.0
    low[31] = 102.3

    # Continue higher so zone is untouched
    for i in range(32, 70):
        close[i] = 115 + (i - 32) * 0.1
        open_[i] = close[i] - 0.3
        high[i] = close[i] + 0.5
        low[i] = close[i] - 0.5

    # Price returns to demand zone at index 70
    close[70] = 102.3  # inside zone (101.5 - 102.5)
    open_[70] = 105
    high[70] = 105
    low[70] = 101.8  # enters zone

    # Continue for a few more candles
    for i in range(71, n):
        close[i] = 103 + (i - 71) * 0.2
        open_[i] = close[i] - 0.2
        high[i] = close[i] + 0.5
        low[i] = close[i] - 0.5

    df = pd.DataFrame({
        "timestamp": _ts(n),
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": vol,
    })

    strat = SupplyDemandStrategy({"zone_lookback": 50, "min_impulse_atr_mult": 1.5})
    sigs = strat.generate_signals(df)
    long_sigs = [s for s in sigs if s.direction == "LONG"]

    assert len(long_sigs) >= 1, f"Expected LONG signal, got {len(long_sigs)}"
    s = long_sigs[0]
    assert s.confluence_score > 0
    assert s.tp1 > s.entry > s.sl


def test_supply_demand_no_signal_flat_market():
    strat = SupplyDemandStrategy({})
    sigs = strat.generate_signals(_flat_df())
    assert sigs == []


# ===================================================================
# 5. NewsSentimentStrategy
# ===================================================================

def test_news_sentiment_generates_long_signal():
    """Uptrend with oscillation so RSI stays in valid range, not saturated."""
    n = 120
    t = np.arange(n, dtype=float)
    # Uptrend with small oscillation to keep RSI between 55-75
    close = 100 + t * 0.2 + np.sin(t / 3) * 0.5
    open_ = close - 0.2
    high = close + 1.0
    low = close - 1.0
    vol = np.full(n, 2000)

    df = pd.DataFrame({
        "timestamp": _ts(n),
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": vol,
    })

    strat = NewsSentimentStrategy({"rsi_bullish_min": 40})
    sigs = strat.generate_signals(df)
    long_sigs = [s for s in sigs if s.direction == "LONG"]

    assert len(long_sigs) >= 1, f"Expected LONG signal, got {len(long_sigs)}"
    s = long_sigs[0]
    assert s.confluence_score > 0
    assert s.tp1 > s.entry > s.sl


def test_news_sentiment_no_signal_flat_market():
    strat = NewsSentimentStrategy({})
    sigs = strat.generate_signals(_flat_df())
    assert sigs == []
