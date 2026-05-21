"""
HTF Bias Detection — Monthly, Weekly, Daily.

Logic:
- Find swing highs and lows (lookback = 5 candles each side)
- Bullish Bias:  Higher Highs + Higher Lows
- Bearish Bias:  Lower Highs + Lower Lows
- Neutral Bias:  mixed structure

Returns a BiasResult dataclass with all relevant fields.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional, Literal

import numpy as np
import pandas as pd

from config import settings

BiasDirection = Literal["BULLISH", "BEARISH", "NEUTRAL"]
LOOKBACK = settings.SWING_LOOKBACK  # default 5


@dataclass
class SwingPoint:
    price: float
    timestamp: datetime
    kind: Literal["HIGH", "LOW"]
    confirmed: bool = True


@dataclass
class BiasResult:
    direction: BiasDirection
    last_swing_high: Optional[float]
    last_swing_low: Optional[float]
    last_swing_high_time: Optional[datetime]
    last_swing_low_time: Optional[datetime]
    bias_start_date: Optional[datetime]
    swing_highs: List[SwingPoint] = field(default_factory=list)
    swing_lows: List[SwingPoint] = field(default_factory=list)
    structure_sequence: List[str] = field(default_factory=list)  # e.g. ["HH","HL","HH","HL"]


def find_swing_highs(df: pd.DataFrame, lookback: int = LOOKBACK) -> List[SwingPoint]:
    """
    A swing high is a candle whose high is the highest within [i-lookback, i+lookback].
    Only candles where enough history AND future data exist are considered.
    For live/backtesting: at candle close i, we can only look LEFT.
    For full historical analysis (bias detection): we use both sides.
    """
    highs = df["high"].values
    times = df.index.tolist()
    swings = []

    for i in range(lookback, len(df) - lookback):
        window = highs[i - lookback: i + lookback + 1]
        if highs[i] == max(window) and list(window).count(highs[i]) == 1:
            swings.append(SwingPoint(
                price=float(highs[i]),
                timestamp=times[i],
                kind="HIGH",
            ))
    return swings


def find_swing_lows(df: pd.DataFrame, lookback: int = LOOKBACK) -> List[SwingPoint]:
    lows = df["low"].values
    times = df.index.tolist()
    swings = []

    for i in range(lookback, len(df) - lookback):
        window = lows[i - lookback: i + lookback + 1]
        if lows[i] == min(window) and list(window).count(lows[i]) == 1:
            swings.append(SwingPoint(
                price=float(lows[i]),
                timestamp=times[i],
                kind="LOW",
            ))
    return swings


def find_swing_highs_ltf(df: pd.DataFrame, lookback: int = LOOKBACK) -> List[SwingPoint]:
    """
    Swing high detection for live/backtest use: symmetric-window confirmation with lag.
    At candle close i, we confirm that high[i-lookback] is the highest within the
    symmetric window [i-2*lookback ... i], introducing a lag of `lookback` candles.
    This avoids using bars that haven't been seen yet at signal-generation time.
    """
    highs = df["high"].values
    times = df.index.tolist()
    swings = []

    for i in range(2 * lookback, len(df)):
        pivot_idx = i - lookback
        window = highs[pivot_idx - lookback: pivot_idx + lookback + 1]
        if len(window) == 2 * lookback + 1:
            if highs[pivot_idx] == max(window):
                swings.append(SwingPoint(
                    price=float(highs[pivot_idx]),
                    timestamp=times[pivot_idx],
                    kind="HIGH",
                ))
    return swings


def find_swing_lows_ltf(df: pd.DataFrame, lookback: int = LOOKBACK) -> List[SwingPoint]:
    """Same as find_swing_highs_ltf but for lows."""
    lows = df["low"].values
    times = df.index.tolist()
    swings = []

    for i in range(2 * lookback, len(df)):
        pivot_idx = i - lookback
        window = lows[pivot_idx - lookback: pivot_idx + lookback + 1]
        if len(window) == 2 * lookback + 1:
            if lows[pivot_idx] == min(window):
                swings.append(SwingPoint(
                    price=float(lows[pivot_idx]),
                    timestamp=times[pivot_idx],
                    kind="LOW",
                ))
    return swings


def detect_bias(df: pd.DataFrame, lookback: int = LOOKBACK) -> BiasResult:
    """
    Detect HTF market bias from a DataFrame.
    Uses last 2 swing pairs for responsiveness + price vs 20-SMA confirmation.
    """
    swing_highs = find_swing_highs(df, lookback)
    swing_lows = find_swing_lows(df, lookback)

    if len(swing_highs) < 2 or len(swing_lows) < 2:
        # Not enough swing structure — fall back to SMA direction so bias is never NEUTRAL
        sma_period = min(20, len(df))
        sma20 = float(df["close"].iloc[-sma_period:].mean())
        sma_dir: BiasDirection = "BULLISH" if float(df["close"].iloc[-1]) > sma20 else "BEARISH"
        return BiasResult(
            direction=sma_dir,
            last_swing_high=swing_highs[-1].price if swing_highs else None,
            last_swing_low=swing_lows[-1].price if swing_lows else None,
            last_swing_high_time=swing_highs[-1].timestamp if swing_highs else None,
            last_swing_low_time=swing_lows[-1].timestamp if swing_lows else None,
            bias_start_date=None,
            swing_highs=swing_highs,
            swing_lows=swing_lows,
            structure_sequence=[],
        )

    # Use last 2 swing pairs for more responsive structure detection
    recent_highs = [sh.price for sh in swing_highs[-3:]]
    recent_lows = [sl.price for sl in swing_lows[-3:]]

    hh_count = sum(1 for i in range(1, len(recent_highs)) if recent_highs[i] > recent_highs[i-1])
    lh_count = sum(1 for i in range(1, len(recent_highs)) if recent_highs[i] < recent_highs[i-1])
    hl_count = sum(1 for i in range(1, len(recent_lows)) if recent_lows[i] > recent_lows[i-1])
    ll_count = sum(1 for i in range(1, len(recent_lows)) if recent_lows[i] < recent_lows[i-1])

    # Build sequence labels
    seq = []
    for i in range(1, len(recent_highs)):
        seq.append("HH" if recent_highs[i] > recent_highs[i-1] else "LH")
    for i in range(1, len(recent_lows)):
        seq.append("HL" if recent_lows[i] > recent_lows[i-1] else "LL")

    # Price vs 20-period SMA as trend filter
    sma_period = min(20, len(df))
    sma20 = float(df["close"].iloc[-sma_period:].mean())
    current_close = float(df["close"].iloc[-1])
    sma_bullish = current_close > sma20

    # Determine bias: structure must agree with SMA
    bullish_score = hh_count + hl_count
    bearish_score = lh_count + ll_count

    if bullish_score > bearish_score and sma_bullish:
        direction: BiasDirection = "BULLISH"
    elif bearish_score > bullish_score and not sma_bullish:
        direction = "BEARISH"
    elif bullish_score == bearish_score or (bullish_score > bearish_score) != sma_bullish:
        # Structure and SMA disagree — use SMA alone as tiebreaker
        direction = "BULLISH" if sma_bullish else "BEARISH"
    else:
        direction = "NEUTRAL"

    # Find bias start date
    bias_start_date = None
    if direction == "BULLISH" and swing_lows:
        for i in range(len(swing_lows) - 1, 0, -1):
            if swing_lows[i].price > swing_lows[i-1].price:
                bias_start_date = swing_lows[i-1].timestamp
                break
    elif direction == "BEARISH" and swing_highs:
        for i in range(len(swing_highs) - 1, 0, -1):
            if swing_highs[i].price < swing_highs[i-1].price:
                bias_start_date = swing_highs[i-1].timestamp
                break

    return BiasResult(
        direction=direction,
        last_swing_high=swing_highs[-1].price,
        last_swing_low=swing_lows[-1].price,
        last_swing_high_time=swing_highs[-1].timestamp,
        last_swing_low_time=swing_lows[-1].timestamp,
        bias_start_date=bias_start_date,
        swing_highs=swing_highs,
        swing_lows=swing_lows,
        structure_sequence=seq,
    )


def detect_multi_tf_bias(
    daily_df: pd.DataFrame,
    weekly_df: Optional[pd.DataFrame] = None,
    monthly_df: Optional[pd.DataFrame] = None,
) -> dict:
    """
    Detect bias across multiple timeframes.
    Returns dict with daily, weekly, monthly BiasResults.
    Active bias = daily confirmed by weekly.
    """
    from typing import Optional

    daily_bias = detect_bias(daily_df)

    weekly_bias = detect_bias(weekly_df) if weekly_df is not None and len(weekly_df) >= 10 else None
    monthly_bias = detect_bias(monthly_df) if monthly_df is not None and len(monthly_df) >= 6 else None

    # Active trading bias: daily confirmed by weekly
    if weekly_bias and weekly_bias.direction == daily_bias.direction:
        active_direction = daily_bias.direction
    elif weekly_bias:
        # Daily and weekly disagree — be cautious
        active_direction = "NEUTRAL"
    else:
        active_direction = daily_bias.direction

    return {
        "daily": daily_bias,
        "weekly": weekly_bias,
        "monthly": monthly_bias,
        "active_direction": active_direction,
    }
