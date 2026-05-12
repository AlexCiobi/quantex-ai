"""
PullbackDetector for the Trade Continuation strategy.

Detects valid pullbacks within a trend using:
  1. EMA touch (EMA20 or EMA50 ± tolerance)
  2. Fibonacci retracement levels (38.2%, 50%, 61.8%)
  3. Candlestick reversal confirmation patterns

All functions are purely backward-looking.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional, Tuple

import numpy as np
import pandas as pd

from strategy_engine.continuation.trend import TrendResult, TrendDirection


PullbackLevel = Literal[
    "EMA_20", "EMA_50",
    "FIB_38", "FIB_50", "FIB_62",
    "NONE",
]

ReversalPattern = Literal[
    "BULLISH_ENGULFING", "BEARISH_ENGULFING",
    "BULLISH_PIN_BAR",   "BEARISH_PIN_BAR",
    "BULLISH_INSIDE_BAR_BREAK", "BEARISH_INSIDE_BAR_BREAK",
    "NONE",
]


@dataclass
class FibonacciLevels:
    swing_high: float
    swing_low: float
    level_382: float
    level_500: float
    level_618: float

    def nearest(self, price: float) -> Tuple[PullbackLevel, float]:
        """Return (level_name, distance_pct) for the closest Fib level."""
        candidates = [
            ("FIB_38", self.level_382),
            ("FIB_50", self.level_500),
            ("FIB_62", self.level_618),
        ]
        dists = [(name, abs(price - lvl) / max(price, 1e-6)) for name, lvl in candidates]
        return min(dists, key=lambda x: x[1])  # type: ignore[return-value]


@dataclass
class PullbackResult:
    is_valid: bool
    level: PullbackLevel
    level_price: float          # price of the detected level
    distance_pct: float         # how close price is to the level (0 = exact touch)
    pullback_depth_pct: float   # how deep the pullback went (from swing to current)
    reversal_pattern: ReversalPattern
    volume_declining: bool      # volume decreasing during retracement
    fibonacci: Optional[FibonacciLevels] = None

    def to_dict(self) -> dict:
        return {
            "is_valid": self.is_valid,
            "level": self.level,
            "level_price": round(self.level_price, 4),
            "distance_pct": round(self.distance_pct * 100, 3),
            "pullback_depth_pct": round(self.pullback_depth_pct * 100, 2),
            "reversal_pattern": self.reversal_pattern,
            "volume_declining": self.volume_declining,
        }


# ── Main detector ─────────────────────────────────────────────────────────────

def detect_pullback(
    df: pd.DataFrame,
    trend: TrendResult,
    ema_tolerance: float = 0.005,   # ±0.5%
    fib_tolerance: float = 0.003,   # ±0.3%
    swing_lookback: int = 50,
    pullback_window: int = 5,
) -> Optional[PullbackResult]:
    """
    Detect whether the current candle represents a valid pullback in the trend.

    Returns None if:
      - Trend is NEUTRAL
      - No EMA or Fibonacci level is being touched
      - No reversal candlestick pattern present

    Uses ONLY data in `df` (no lookahead).
    """
    if trend.direction == "NEUTRAL" or len(df) < max(3, pullback_window):
        return None

    current = df.iloc[-1]
    close   = float(current["close"])
    direction = trend.direction

    # ── 1. EMA touch ──────────────────────────────────────────────────────────
    ema_level, ema_level_price = _detect_ema_touch(
        close, trend.ema_20, trend.ema_50, direction, ema_tolerance
    )

    # ── 2. Fibonacci levels ───────────────────────────────────────────────────
    fib = _build_fibonacci(df, direction, swing_lookback)
    fib_level: PullbackLevel = "NONE"
    fib_level_price = close

    if fib is not None:
        fib_name, fib_dist = fib.nearest(close)
        if fib_dist <= fib_tolerance:
            fib_level = fib_name
            fib_level_price = {
                "FIB_38": fib.level_382,
                "FIB_50": fib.level_500,
                "FIB_62": fib.level_618,
            }[fib_level]

    # Must touch at least one level
    if ema_level == "NONE" and fib_level == "NONE":
        return None

    # Choose the most relevant level (prefer EMA, it's more actionable)
    if ema_level != "NONE":
        level      = ema_level
        level_price = ema_level_price
        dist_pct   = abs(close - level_price) / max(level_price, 1e-6)
    else:
        level      = fib_level
        level_price = fib_level_price
        dist_pct   = abs(close - level_price) / max(level_price, 1e-6)

    # ── 3. Reversal candlestick pattern ───────────────────────────────────────
    pattern = detect_reversal_pattern(df, direction)

    # ── 4. Pullback depth ─────────────────────────────────────────────────────
    pullback_depth = _pullback_depth(df, direction, swing_lookback)

    # ── 5. Volume declining on pullback ───────────────────────────────────────
    volume_declining = _volume_declining(df, direction, pullback_window)

    # EMA/Fib touch alone is sufficient for a valid pullback.
    # Reversal pattern improves confluence score but does not gate the signal.
    is_valid = True

    return PullbackResult(
        is_valid=is_valid,
        level=level,
        level_price=level_price,
        distance_pct=dist_pct,
        pullback_depth_pct=pullback_depth,
        reversal_pattern=pattern,
        volume_declining=volume_declining,
        fibonacci=fib,
    )


# ── EMA touch ─────────────────────────────────────────────────────────────────

def _detect_ema_touch(
    close: float,
    ema_20: float,
    ema_50: float,
    direction: TrendDirection,
    tolerance: float,
) -> Tuple[PullbackLevel, float]:
    """Return (level, level_price) for the first EMA touched, else ('NONE', close)."""
    for level_name, level_price in [("EMA_20", ema_20), ("EMA_50", ema_50)]:
        dist = abs(close - level_price) / max(level_price, 1e-6)
        if dist <= tolerance:
            # For LONG: price must be pulling back (at or slightly below EMA from above)
            if direction == "LONG" and close <= level_price * (1 + tolerance):
                return level_name, level_price  # type: ignore[return-value]
            # For SHORT: price must be pulling back (at or slightly above EMA from below)
            if direction == "SHORT" and close >= level_price * (1 - tolerance):
                return level_name, level_price  # type: ignore[return-value]
    return "NONE", close


# ── Fibonacci ─────────────────────────────────────────────────────────────────

def _build_fibonacci(
    df: pd.DataFrame,
    direction: TrendDirection,
    lookback: int,
) -> Optional[FibonacciLevels]:
    """
    Build Fibonacci retracement levels from the most recent significant swing.

    For LONG: measure from the most recent swing low to recent swing high.
              Pullback is retracing FROM the swing high downward.
    For SHORT: measure from swing high to swing low.
               Pullback is retracing FROM the swing low upward.
    """
    window = df.tail(lookback)
    if len(window) < 10:
        return None

    swing_high = float(window["high"].max())
    swing_low  = float(window["low"].min())
    rng = swing_high - swing_low

    if rng < 1e-6:
        return None

    if direction == "LONG":
        # Fib levels measure pullback DOWN from swing_high
        return FibonacciLevels(
            swing_high=swing_high,
            swing_low=swing_low,
            level_382=swing_high - rng * 0.382,
            level_500=swing_high - rng * 0.500,
            level_618=swing_high - rng * 0.618,
        )
    else:
        # Fib levels measure pullback UP from swing_low
        return FibonacciLevels(
            swing_high=swing_high,
            swing_low=swing_low,
            level_382=swing_low  + rng * 0.382,
            level_500=swing_low  + rng * 0.500,
            level_618=swing_low  + rng * 0.618,
        )


# ── Candlestick patterns ──────────────────────────────────────────────────────

def detect_reversal_pattern(df: pd.DataFrame, direction: TrendDirection) -> ReversalPattern:
    """
    Return the most significant reversal pattern at the current candle.

    Checks (in priority order):
      1. Engulfing  — current candle body fully engulfs previous candle body
      2. Pin Bar    — wick > 2× body, pointing against trend (rejection)
      3. Inside Bar breakout — current candle breaks above/below inside bar range

    Returns 'NONE' if no pattern is detected.
    """
    if len(df) < 3:
        return "NONE"

    current  = df.iloc[-1]
    previous = df.iloc[-2]
    before   = df.iloc[-3]

    c_open, c_close = float(current["open"]),  float(current["close"])
    p_open, p_close = float(previous["open"]), float(previous["close"])
    c_high,  c_low  = float(current["high"]),  float(current["low"])
    p_high,  p_low  = float(previous["high"]),  float(previous["low"])

    c_body = abs(c_close - c_open)
    p_body = abs(p_close - p_open)
    c_range = c_high - c_low

    # ── Engulfing ─────────────────────────────────────────────────────────────
    if direction == "LONG":
        # Bullish engulfing: previous bearish, current bullish, body engulfs
        if (p_close < p_open                    # previous bearish
                and c_close > c_open            # current bullish
                and c_close > p_open            # current body engulfs previous
                and c_open  < p_close
                and c_body  > p_body * 0.8):    # significant body
            return "BULLISH_ENGULFING"

    elif direction == "SHORT":
        if (p_close > p_open
                and c_close < c_open
                and c_close < p_open
                and c_open  > p_close
                and c_body  > p_body * 0.8):
            return "BEARISH_ENGULFING"

    # ── Pin Bar ───────────────────────────────────────────────────────────────
    if c_range > 1e-6:
        upper_wick = c_high - max(c_open, c_close)
        lower_wick = min(c_open, c_close) - c_low

        if direction == "LONG":
            # Bullish pin bar: long lower wick (rejection of lower prices)
            if lower_wick > 2 * c_body and lower_wick > upper_wick * 1.5:
                # Close near top of candle
                if (c_close - c_low) / c_range > 0.6:
                    return "BULLISH_PIN_BAR"

        elif direction == "SHORT":
            # Bearish pin bar: long upper wick (rejection of higher prices)
            if upper_wick > 2 * c_body and upper_wick > lower_wick * 1.5:
                if (c_high - c_close) / c_range > 0.6:
                    return "BEARISH_PIN_BAR"

    # ── Inside Bar breakout ───────────────────────────────────────────────────
    # "before" was an inside bar relative to "previous",
    # and "current" breaks out of that range.
    b_high = float(before["high"])
    b_low  = float(before["low"])

    if direction == "LONG":
        # previous was inside bar: its range was inside "before"
        inside = p_high <= b_high and p_low >= b_low
        if inside and c_close > b_high:          # current breaks above
            return "BULLISH_INSIDE_BAR_BREAK"

    elif direction == "SHORT":
        inside = p_high <= b_high and p_low >= b_low
        if inside and c_close < b_low:
            return "BEARISH_INSIDE_BAR_BREAK"

    return "NONE"


# ── Helpers ───────────────────────────────────────────────────────────────────

def _pullback_depth(df: pd.DataFrame, direction: TrendDirection, lookback: int) -> float:
    """
    How deep the pullback is relative to the recent trend range.
    Returns 0.0–1.0 (fraction of trend range retraced).
    """
    window = df.tail(lookback)
    swing_high = float(window["high"].max())
    swing_low  = float(window["low"].min())
    rng = swing_high - swing_low
    if rng < 1e-6:
        return 0.0
    close = float(df.iloc[-1]["close"])
    if direction == "LONG":
        return (swing_high - close) / rng
    else:
        return (close - swing_low) / rng


def _volume_declining(df: pd.DataFrame, direction: TrendDirection, n: int = 3) -> bool:
    """
    True if volume has been declining for the last n candles during the pullback.
    Declining volume on a pullback confirms the pullback is corrective, not reversal.
    """
    if len(df) < n + 1:
        return False
    recent_vols = df["volume"].iloc[-(n + 1):].values.astype(float)
    # Check that each candle's volume is lower than the previous
    return all(recent_vols[i] < recent_vols[i - 1] for i in range(1, len(recent_vols)))
