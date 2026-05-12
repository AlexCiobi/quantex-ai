"""
TrendIdentifier for the Trade Continuation strategy.

Determines trend direction using:
  1. EMA stack alignment (EMA20 / EMA50 / EMA200)
  2. Higher Highs / Higher Lows structure (purely backward-looking)

All inputs must be a pre-computed DataFrame slice (data up to candle i).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

import pandas as pd


TrendDirection = Literal["LONG", "SHORT", "NEUTRAL"]


@dataclass
class TrendResult:
    direction: TrendDirection

    # EMA values at the current candle
    ema_20: float
    ema_50: float
    ema_200: float

    # Whether all three EMAs are in perfect stack order
    is_fully_aligned: bool

    # Price position relative to key EMAs
    price_above_ema_20: bool
    price_above_ema_50: bool
    price_above_ema_200: bool

    # Structure (Higher Highs / Higher Lows or Lower Lows / Lower Highs)
    is_hh_hl: bool   # True → bullish structure
    is_lh_ll: bool   # True → bearish structure

    # Trend strength 0-100
    strength: float

    def to_dict(self) -> dict:
        return {
            "direction": self.direction,
            "ema_20": round(self.ema_20, 4),
            "ema_50": round(self.ema_50, 4),
            "ema_200": round(self.ema_200, 4),
            "is_fully_aligned": self.is_fully_aligned,
            "is_hh_hl": self.is_hh_hl,
            "is_lh_ll": self.is_lh_ll,
            "strength": round(self.strength, 1),
        }


def detect_trend(df: pd.DataFrame) -> TrendResult:
    """
    Detect trend direction from a DataFrame with precomputed indicator columns.

    Requires columns: ema_20, ema_50, ema_200, high, low, close.
    Returns NEUTRAL if EMAs are not stacked in either direction.
    """
    if len(df) < 5:
        return _neutral_result(df)

    row = df.iloc[-1]

    # Guard: require EMA columns
    for col in ("ema_20", "ema_50", "ema_200"):
        if col not in df.columns or pd.isna(row.get(col)):
            return _neutral_result(df)

    ema_20  = float(row["ema_20"])
    ema_50  = float(row["ema_50"])
    ema_200 = float(row["ema_200"])
    close   = float(row["close"])

    bullish_stack = ema_20 > ema_50 > ema_200
    bearish_stack = ema_20 < ema_50 < ema_200

    price_above_20  = close > ema_20
    price_above_50  = close > ema_50
    price_above_200 = close > ema_200

    # Partial alignment counts too (EMA20 > EMA50, price above both)
    partial_bull = ema_20 > ema_50 and close > ema_50
    partial_bear = ema_20 < ema_50 and close < ema_50

    # Structure detection: use swing points from the last 30 candles
    hh_hl = _detect_hh_hl(df.tail(30))
    lh_ll = _detect_lh_ll(df.tail(30))

    # Determine direction
    if bullish_stack:
        direction: TrendDirection = "LONG"
    elif bearish_stack:
        direction = "SHORT"
    elif partial_bull and hh_hl:
        direction = "LONG"
    elif partial_bear and lh_ll:
        direction = "SHORT"
    else:
        direction = "NEUTRAL"

    strength = _calculate_strength(
        direction, ema_20, ema_50, ema_200, close,
        bullish_stack, bearish_stack, hh_hl, lh_ll,
    )

    return TrendResult(
        direction=direction,
        ema_20=ema_20,
        ema_50=ema_50,
        ema_200=ema_200,
        is_fully_aligned=bullish_stack or bearish_stack,
        price_above_ema_20=price_above_20,
        price_above_ema_50=price_above_50,
        price_above_ema_200=price_above_200,
        is_hh_hl=hh_hl,
        is_lh_ll=lh_ll,
        strength=strength,
    )


def _detect_hh_hl(df: pd.DataFrame, min_swings: int = 2) -> bool:
    """
    True if recent price action shows Higher Highs AND Higher Lows.

    Strategy: compare rolling peaks and troughs using the swing_high_price /
    swing_low_price columns added by indicators.add_swing_points().
    Falls back to a simple close-based check if those columns are absent.
    """
    if "swing_high_price" in df.columns:
        highs = df["swing_high_price"].dropna()
        lows  = df["swing_low_price"].dropna()
    else:
        # Fallback: local maxima/minima of close
        highs = df["high"]
        lows  = df["low"]

    highs = highs.tail(min_swings + 1)
    lows  = lows.tail(min_swings + 1)

    if len(highs) < 2 or len(lows) < 2:
        return False

    hh = all(highs.iloc[i] > highs.iloc[i - 1] for i in range(1, len(highs)))
    hl = all(lows.iloc[i]  > lows.iloc[i - 1]  for i in range(1, len(lows)))
    return hh and hl


def _detect_lh_ll(df: pd.DataFrame, min_swings: int = 2) -> bool:
    """True if recent price action shows Lower Highs AND Lower Lows."""
    if "swing_high_price" in df.columns:
        highs = df["swing_high_price"].dropna()
        lows  = df["swing_low_price"].dropna()
    else:
        highs = df["high"]
        lows  = df["low"]

    highs = highs.tail(min_swings + 1)
    lows  = lows.tail(min_swings + 1)

    if len(highs) < 2 or len(lows) < 2:
        return False

    lh = all(highs.iloc[i] < highs.iloc[i - 1] for i in range(1, len(highs)))
    ll = all(lows.iloc[i]  < lows.iloc[i - 1]  for i in range(1, len(lows)))
    return lh and ll


def _calculate_strength(
    direction: TrendDirection,
    ema_20: float, ema_50: float, ema_200: float, close: float,
    bullish_stack: bool, bearish_stack: bool,
    hh_hl: bool, lh_ll: bool,
) -> float:
    """
    Trend strength 0–100.

    Points:
      40 — full EMA stack alignment
      20 — partial EMA alignment (EMA20/50 in order)
      20 — price on correct side of EMA200
      20 — HH/HL (or LH/LL) structure confirmed
    """
    score = 0.0

    if direction == "LONG":
        if bullish_stack:
            score += 40
        elif ema_20 > ema_50:
            score += 20
        if close > ema_200:
            score += 20
        if hh_hl:
            score += 20
        # Bonus: distance of EMA20 above EMA50 (momentum)
        if ema_50 > 0:
            sep = (ema_20 - ema_50) / ema_50 * 100
            score += min(sep * 5, 20)

    elif direction == "SHORT":
        if bearish_stack:
            score += 40
        elif ema_20 < ema_50:
            score += 20
        if close < ema_200:
            score += 20
        if lh_ll:
            score += 20
        if ema_50 > 0:
            sep = (ema_50 - ema_20) / ema_50 * 100
            score += min(sep * 5, 20)

    return min(score, 100.0)


def _neutral_result(df: pd.DataFrame) -> TrendResult:
    close = float(df["close"].iloc[-1]) if len(df) > 0 else 0.0
    return TrendResult(
        direction="NEUTRAL",
        ema_20=close, ema_50=close, ema_200=close,
        is_fully_aligned=False,
        price_above_ema_20=False, price_above_ema_50=False, price_above_ema_200=False,
        is_hh_hl=False, is_lh_ll=False,
        strength=0.0,
    )
