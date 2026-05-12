"""
Liquidity Sweep Detection.

SSL sweep (bullish trigger): candle wicks BELOW a SSL level and CLOSES BACK ABOVE it
BSL sweep (bearish trigger): candle wicks ABOVE a BSL level and CLOSES BACK BELOW it
"""

from dataclasses import dataclass
from datetime import datetime
from typing import List, Literal, Optional

import pandas as pd

from smc_engine.liquidity import LiquidityLevel, LiquiditySide

SweepType = Literal["SSL_SWEEP", "BSL_SWEEP"]


@dataclass
class LiquiditySweep:
    sweep_type: SweepType
    swept_level: float
    swept_level_type: str
    sweep_candle_time: datetime
    # For SSL sweep: lowest wick point; for BSL sweep: highest wick point
    extreme_price: float
    candle_open: float
    candle_close: float
    candle_high: float
    candle_low: float

    def to_dict(self) -> dict:
        return {
            "sweep_type": self.sweep_type,
            "swept_level": self.swept_level,
            "swept_level_type": self.swept_level_type,
            "sweep_candle_time": self.sweep_candle_time.isoformat(),
            "extreme_price": self.extreme_price,
            "candle_open": self.candle_open,
            "candle_close": self.candle_close,
            "candle_high": self.candle_high,
            "candle_low": self.candle_low,
        }


def detect_sweeps(
    df: pd.DataFrame,
    liquidity_levels: List[LiquidityLevel],
    min_rejection_ratio: float = 0.0,
    min_wick_atr_mult:   float = 0.0,
) -> List[LiquiditySweep]:
    """
    Scan all candles for liquidity sweeps against the given levels.
    Zero lookahead: only confirms sweep when candle CLOSES.

    Quality filters (optional, disabled by default):
      min_rejection_ratio: close must be in top/bottom % of candle range
          e.g. 0.6 = close in top 60% for SSL sweep (strong bullish rejection)
      min_wick_atr_mult:   wick through the level must be ≥ this × ATR(14)
          prevents noise spikes from counting as sweeps
    """
    sweeps: List[LiquiditySweep] = []
    swept_level_prices = set()  # avoid double-counting same level

    # Pre-compute ATR(14) for wick size quality check
    if len(df) >= 15 and "atr" in df.columns:
        atr_series = df["atr"]
    else:
        prev_close = df["close"].shift(1)
        tr = pd.concat(
            [df["high"] - df["low"],
             (df["high"] - prev_close).abs(),
             (df["low"]  - prev_close).abs()],
            axis=1,
        ).max(axis=1)
        atr_series = tr.ewm(com=13, adjust=False).mean()

    for i in range(1, len(df)):
        candle     = df.iloc[i]
        candle_time = df.index[i]
        candle_range = float(candle["high"]) - float(candle["low"])
        current_atr  = float(atr_series.iloc[i]) if candle_range == 0 else candle_range

        for level in liquidity_levels:
            # Only check levels formed before this candle
            if level.formed_at >= candle_time:
                continue
            # Only check intact levels
            if level.status != "INTACT":
                continue
            # Don't sweep same level twice
            if level.price in swept_level_prices:
                continue

            if level.side == "SSL":
                # SSL sweep: wick below level, close CLEARLY above level
                if candle["low"] < level.price and candle["close"] > level.price:
                    # Quality 1: close must be in the upper portion of the candle range
                    if candle_range > 0:
                        rejection = (float(candle["close"]) - float(candle["low"])) / candle_range
                        if rejection < min_rejection_ratio:
                            continue
                    # Quality 2: wick below the level must be substantial
                    wick_size = level.price - float(candle["low"])
                    if current_atr > 0 and wick_size < current_atr * min_wick_atr_mult:
                        continue
                    sweep = LiquiditySweep(
                        sweep_type="SSL_SWEEP",
                        swept_level=level.price,
                        swept_level_type=level.level_type,
                        sweep_candle_time=candle_time,
                        extreme_price=float(candle["low"]),
                        candle_open=float(candle["open"]),
                        candle_close=float(candle["close"]),
                        candle_high=float(candle["high"]),
                        candle_low=float(candle["low"]),
                    )
                    sweeps.append(sweep)
                    level.status = "SWEPT"
                    level.swept_at = candle_time
                    swept_level_prices.add(level.price)

            elif level.side == "BSL":
                # BSL sweep: wick above level, close CLEARLY below level
                if candle["high"] > level.price and candle["close"] < level.price:
                    # Quality 1: close must be in the lower portion of the candle range
                    if candle_range > 0:
                        rejection = (float(candle["high"]) - float(candle["close"])) / candle_range
                        if rejection < min_rejection_ratio:
                            continue
                    # Quality 2: wick above the level must be substantial
                    wick_size = float(candle["high"]) - level.price
                    if current_atr > 0 and wick_size < current_atr * min_wick_atr_mult:
                        continue
                    sweep = LiquiditySweep(
                        sweep_type="BSL_SWEEP",
                        swept_level=level.price,
                        swept_level_type=level.level_type,
                        sweep_candle_time=candle_time,
                        extreme_price=float(candle["high"]),
                        candle_open=float(candle["open"]),
                        candle_close=float(candle["close"]),
                        candle_high=float(candle["high"]),
                        candle_low=float(candle["low"]),
                    )
                    sweeps.append(sweep)
                    level.status = "SWEPT"
                    level.swept_at = candle_time
                    swept_level_prices.add(level.price)

    return sweeps


def get_most_recent_sweep(
    sweeps: List[LiquiditySweep],
    sweep_type: Optional[SweepType] = None,
    after_time: Optional[datetime] = None,
) -> Optional[LiquiditySweep]:
    """Get the most recent sweep, optionally filtered by type and time."""
    filtered = sweeps
    if sweep_type:
        filtered = [s for s in filtered if s.sweep_type == sweep_type]
    if after_time:
        filtered = [s for s in filtered if s.sweep_candle_time > after_time]
    if not filtered:
        return None
    return max(filtered, key=lambda s: s.sweep_candle_time)
