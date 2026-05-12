"""
Range detection and breakout confirmation for the Breakout strategy.

Identifies:
  1. Consolidation ranges — tight ATR-relative price bands over prior candles
  2. Whether the current candle is cleanly breaking above/below that range

All functions are purely backward-looking: the current candle (df.iloc[-1]) is
the potential breakout candle; the range is built from all prior candles.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional, Tuple

import numpy as np
import pandas as pd


RangeBreakDirection = Literal["LONG", "SHORT"]


# ── Dataclasses ───────────────────────────────────────────────────────────────

@dataclass
class RangeResult:
    """
    A detected consolidation range ending just before the current candle.
    """
    range_high: float           # highest high of the range
    range_low: float            # lowest low of the range
    range_height: float         # = range_high - range_low
    range_candles: int          # number of candles in the detected range
    range_midpoint: float       # = (range_high + range_low) / 2
    atr_at_range: float         # ATR value at current candle (for scaling)
    is_tight: bool              # True if range_height ≤ atr_at_range × atr_mult

    def to_dict(self) -> dict:
        return {
            "range_high":    round(self.range_high,    4),
            "range_low":     round(self.range_low,     4),
            "range_height":  round(self.range_height,  4),
            "range_candles": self.range_candles,
            "range_midpoint":round(self.range_midpoint,4),
            "is_tight":      self.is_tight,
        }


@dataclass
class BreakoutCheck:
    """
    Result of checking whether the current candle is breaking a range level.
    """
    is_breakout: bool
    direction: RangeBreakDirection
    broken_level: float         # range_high (LONG) or range_low (SHORT)
    breakout_pct: float         # (close - broken_level) / broken_level  (always ≥ 0)
    body_close: bool            # True if candle body (not just wick) is beyond level
    volume_spike: bool          # current volume > volume_sma × threshold
    range: Optional[RangeResult] = None

    def to_dict(self) -> dict:
        return {
            "is_breakout":   self.is_breakout,
            "direction":     self.direction,
            "broken_level":  round(self.broken_level, 4),
            "breakout_pct":  round(self.breakout_pct * 100, 3),
            "body_close":    self.body_close,
            "volume_spike":  self.volume_spike,
        }


# ── Main detection functions ──────────────────────────────────────────────────

def detect_range(
    df: pd.DataFrame,
    min_candles: int = 5,
    max_candles: int = 20,
    atr_mult: float = 2.0,
    min_range_atr_mult: float = 0.0,
) -> Optional[RangeResult]:
    """
    Detect the most recent consolidation range ending just before the current candle.

    Searches backwards from min_candles to max_candles to find the LARGEST
    tight sub-window ending just before the current candle.  This ensures we
    detect consolidations even inside longer trending periods.

    Returns the best (widest candle count) range that satisfies atr_mult, or
    None if no window is tight enough.
    """
    if len(df) < min_candles + 1:
        return None

    # ATR from the current candle (already computed by add_all_indicators)
    if "atr" in df.columns:
        atr = float(df.iloc[-1]["atr"])
    else:
        atr = float((df["high"] - df["low"]).mean())
    if atr <= 0:
        atr = 1.0

    # Pool of prior candles (exclude the current/breakout candle)
    prior = df.iloc[-(max_candles + 1):-1]
    if len(prior) < min_candles:
        return None

    # Search from largest to smallest window; return the first tight one found.
    best: Optional[RangeResult] = None
    for n in range(min(len(prior), max_candles), min_candles - 1, -1):
        window = prior.iloc[-n:]
        range_high   = float(window["high"].max())
        range_low    = float(window["low"].min())
        range_height = range_high - range_low

        if range_height <= 1e-6:
            continue

        if range_height <= atr * atr_mult and range_height >= atr * min_range_atr_mult:
            best = RangeResult(
                range_high    = range_high,
                range_low     = range_low,
                range_height  = range_height,
                range_candles = n,
                range_midpoint= (range_high + range_low) / 2,
                atr_at_range  = atr,
                is_tight      = True,
            )
            break  # largest tight window found

    return best


def check_breakout(
    df: pd.DataFrame,
    range_result: RangeResult,
    min_breakout_pct: float = 0.002,
    volume_spike_mult: float = 1.5,
) -> Optional[BreakoutCheck]:
    """
    Check whether the current candle (df.iloc[-1]) is breaking out of `range_result`.

    A valid breakout requires:
      - Close is beyond range_high (LONG) or below range_low (SHORT) by min_breakout_pct
      - Body of the candle (open→close) also closes beyond the level (no false wick break)

    Returns None if neither LONG nor SHORT breakout is detected.
    """
    current   = df.iloc[-1]
    close     = float(current["close"])
    open_     = float(current["open"])
    high      = float(current["high"])
    low       = float(current["low"])

    # Volume spike
    vol       = float(current["volume"])
    vol_sma   = float(current.get("volume_sma_20", vol))
    volume_spike = vol > vol_sma * volume_spike_mult

    # ── LONG breakout: close above range_high ────────────────────────────────
    long_threshold = range_result.range_high * (1 + min_breakout_pct)
    if close > long_threshold:
        body_close = min(open_, close) > range_result.range_high  # full body above
        pct = (close - range_result.range_high) / max(range_result.range_high, 1e-6)
        return BreakoutCheck(
            is_breakout  = True,
            direction    = "LONG",
            broken_level = range_result.range_high,
            breakout_pct = pct,
            body_close   = body_close,
            volume_spike = volume_spike,
            range        = range_result,
        )

    # ── SHORT breakout: close below range_low ────────────────────────────────
    short_threshold = range_result.range_low * (1 - min_breakout_pct)
    if close < short_threshold:
        body_close = max(open_, close) < range_result.range_low
        pct = (range_result.range_low - close) / max(range_result.range_low, 1e-6)
        return BreakoutCheck(
            is_breakout  = True,
            direction    = "SHORT",
            broken_level = range_result.range_low,
            breakout_pct = pct,
            body_close   = body_close,
            volume_spike = volume_spike,
            range        = range_result,
        )

    return None


# ── Key level helpers ─────────────────────────────────────────────────────────

def get_prev_session_levels(df: pd.DataFrame) -> Tuple[Optional[float], Optional[float]]:
    """
    Return (prev_high, prev_low) for the session immediately preceding the current candle.

    Requires a 'session' column (added by add_session_labels).
    Falls back to (None, None) if the column is absent.
    """
    if "session" not in df.columns or len(df) < 2:
        return None, None

    current_session = df.iloc[-1]["session"]
    prior = df.iloc[:-1]
    prev_session_df = prior[prior["session"] != current_session]
    if prev_session_df.empty:
        return None, None

    # Use the most recent complete prior session
    last_session = prev_session_df.iloc[-1]["session"]
    session_rows = prev_session_df[prev_session_df["session"] == last_session]
    return float(session_rows["high"].max()), float(session_rows["low"].min())
