"""
Market Structure Shift (MSS) and Break of Structure (BOS) detection.

MSS must occur AFTER a liquidity sweep.
BOS must occur AFTER MSS in the same direction.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import List, Literal, Optional

import pandas as pd

from smc_engine.bias import find_swing_highs_ltf, find_swing_lows_ltf, SwingPoint
from smc_engine.sweeps import LiquiditySweep

MSSDirection = Literal["BULLISH", "BEARISH"]
BOSDirection = Literal["BULLISH", "BEARISH"]


@dataclass
class MSS:
    direction: MSSDirection
    mss_candle_time: datetime
    mss_level: float          # the broken swing point price
    mss_candle_close: float
    reference_sweep: LiquiditySweep

    def to_dict(self) -> dict:
        return {
            "direction": self.direction,
            "mss_candle_time": self.mss_candle_time.isoformat(),
            "mss_level": self.mss_level,
            "mss_candle_close": self.mss_candle_close,
            "reference_sweep": self.reference_sweep.to_dict(),
        }


@dataclass
class BOS:
    direction: BOSDirection
    bos_candle_time: datetime
    bos_level: float
    bos_candle_close: float
    reference_mss: MSS

    def to_dict(self) -> dict:
        return {
            "direction": self.direction,
            "bos_candle_time": self.bos_candle_time.isoformat(),
            "bos_level": self.bos_level,
            "bos_candle_close": self.bos_candle_close,
            "reference_mss": self.reference_mss.to_dict(),
        }


def detect_mss(
    df: pd.DataFrame,
    sweep: LiquiditySweep,
    local_lookback: int = 30,
) -> Optional[MSS]:
    """
    Detect Market Structure Shift after a given sweep.
    Uses only the last `local_lookback` candles before the sweep to find
    a LOCAL target swing, making MSS achievable much more often.
    """
    sweep_time = sweep.sweep_candle_time

    pre_sweep = df[df.index <= sweep_time]
    post_sweep = df[df.index > sweep_time]

    if pre_sweep.empty or post_sweep.empty:
        return None

    # Use local window only — not the entire history
    pre_local = pre_sweep.iloc[-local_lookback:]

    if sweep.sweep_type == "SSL_SWEEP":
        # Find most recent swing high in the local pre-sweep window
        swing_highs = find_swing_highs_ltf(pre_local)
        if swing_highs:
            target_price = swing_highs[-1].price
        else:
            # No swing in local window — use the sweep candle's high as target
            # (break above sweep high = clear bullish momentum)
            target_price = float(pre_sweep.iloc[-1]["high"])

        for ts, row in post_sweep.iterrows():
            if row["close"] > target_price:
                return MSS(
                    direction="BULLISH",
                    mss_candle_time=ts,
                    mss_level=target_price,
                    mss_candle_close=float(row["close"]),
                    reference_sweep=sweep,
                )

    elif sweep.sweep_type == "BSL_SWEEP":
        # Find most recent swing low in the local pre-sweep window
        swing_lows = find_swing_lows_ltf(pre_local)
        if swing_lows:
            target_price = swing_lows[-1].price
        else:
            # Fallback: use the sweep candle's low
            target_price = float(pre_sweep.iloc[-1]["low"])

        for ts, row in post_sweep.iterrows():
            if row["close"] < target_price:
                return MSS(
                    direction="BEARISH",
                    mss_candle_time=ts,
                    mss_level=target_price,
                    mss_candle_close=float(row["close"]),
                    reference_sweep=sweep,
                )

    return None


def detect_bos(
    df: pd.DataFrame,
    mss: MSS,
) -> Optional[BOS]:
    """
    Detect Break of Structure after a confirmed MSS.

    Bullish BOS (after Bullish MSS):
    - Find the next swing HIGH formed AFTER the MSS candle
    - If price CLOSES ABOVE that swing high → BOS confirmed

    Bearish BOS (after Bearish MSS):
    - Find the next swing LOW formed AFTER the MSS candle
    - If price CLOSES BELOW that swing low → BOS confirmed
    """
    mss_time = mss.mss_candle_time
    post_mss = df[df.index > mss_time]

    if post_mss.empty:
        return None

    if mss.direction == "BULLISH":
        # Find next swing high after MSS
        swing_highs = find_swing_highs_ltf(post_mss)
        if not swing_highs:
            return None

        target_high = swing_highs[0]
        # Look for close above this swing high
        after_target = post_mss[post_mss.index > target_high.timestamp]
        for ts, row in after_target.iterrows():
            if row["close"] > target_high.price:
                return BOS(
                    direction="BULLISH",
                    bos_candle_time=ts,
                    bos_level=target_high.price,
                    bos_candle_close=float(row["close"]),
                    reference_mss=mss,
                )

    elif mss.direction == "BEARISH":
        swing_lows = find_swing_lows_ltf(post_mss)
        if not swing_lows:
            return None

        target_low = swing_lows[0]
        after_target = post_mss[post_mss.index > target_low.timestamp]
        for ts, row in after_target.iterrows():
            if row["close"] < target_low.price:
                return BOS(
                    direction="BEARISH",
                    bos_candle_time=ts,
                    bos_level=target_low.price,
                    bos_candle_close=float(row["close"]),
                    reference_mss=mss,
                )

    return None
