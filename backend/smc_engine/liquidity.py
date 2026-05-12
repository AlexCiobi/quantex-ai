"""
Liquidity Level Detection.

Sell-Side Liquidity (SSL): PDL, Equal Lows, Swing Lows, Session Lows
Buy-Side Liquidity (BSL): PDH, Equal Highs, Swing Highs, Session Highs
"""

from dataclasses import dataclass
from datetime import datetime
from typing import List, Literal, Optional

import pandas as pd

from config import settings
from smc_engine.bias import find_swing_highs_ltf, find_swing_lows_ltf

LiquidityType = Literal["PDL", "PDH", "EQL", "EQH", "SwingLow", "SwingHigh", "SessionLow", "SessionHigh"]
LiquiditySide = Literal["SSL", "BSL"]
LiquidityStatus = Literal["INTACT", "SWEPT"]

EQ_THRESHOLD = settings.EQUAL_LEVEL_THRESHOLD  # 0.05%


@dataclass
class LiquidityLevel:
    price: float
    level_type: LiquidityType
    side: LiquiditySide
    formed_at: datetime
    status: LiquidityStatus = "INTACT"
    swept_at: Optional[datetime] = None

    def to_dict(self) -> dict:
        return {
            "price": self.price,
            "level_type": self.level_type,
            "side": self.side,
            "formed_at": self.formed_at.isoformat() if self.formed_at else None,
            "status": self.status,
            "swept_at": self.swept_at.isoformat() if self.swept_at else None,
        }


def detect_previous_day_levels(df: pd.DataFrame) -> List[LiquidityLevel]:
    """
    Detect PDH and PDL levels.
    df is intraday; groups by date to find previous day high/low.
    """
    levels = []
    df = df.copy()
    df["date"] = df.index.date

    daily_groups = df.groupby("date")
    dates = sorted(daily_groups.groups.keys())

    for i in range(1, len(dates)):
        prev_date = dates[i - 1]
        curr_date = dates[i]
        prev_group = daily_groups.get_group(prev_date)
        curr_group = daily_groups.get_group(curr_date)

        pdh = prev_group["high"].max()
        pdl = prev_group["low"].min()

        # The level is "formed" at the end of the previous day
        formed_at = prev_group.index[-1]
        # It becomes active at the start of the current day
        active_from = curr_group.index[0]

        levels.append(LiquidityLevel(
            price=float(pdh),
            level_type="PDH",
            side="BSL",
            formed_at=formed_at,
        ))
        levels.append(LiquidityLevel(
            price=float(pdl),
            level_type="PDL",
            side="SSL",
            formed_at=formed_at,
        ))

    return levels


def detect_equal_highs_lows(
    df: pd.DataFrame,
    threshold: float = EQ_THRESHOLD,
    lookback: int = 50,
) -> List[LiquidityLevel]:
    """
    Detect Equal Highs (EQH) and Equal Lows (EQL).
    Two or more swing highs/lows within `threshold` % of each other.
    """
    from smc_engine.bias import find_swing_highs_ltf, find_swing_lows_ltf

    levels = []

    swing_highs = find_swing_highs_ltf(df)
    swing_lows = find_swing_lows_ltf(df)

    # Check each pair of swing highs
    for i in range(len(swing_highs)):
        for j in range(i + 1, min(i + 5, len(swing_highs))):
            h1 = swing_highs[i].price
            h2 = swing_highs[j].price
            if abs(h1 - h2) / h1 <= threshold:
                # Equal high cluster — use average
                eq_price = (h1 + h2) / 2
                levels.append(LiquidityLevel(
                    price=float(eq_price),
                    level_type="EQH",
                    side="BSL",
                    formed_at=swing_highs[j].timestamp,
                ))
                break  # one EQH per pivot

    # Check each pair of swing lows
    for i in range(len(swing_lows)):
        for j in range(i + 1, min(i + 5, len(swing_lows))):
            l1 = swing_lows[i].price
            l2 = swing_lows[j].price
            if abs(l1 - l2) / l1 <= threshold:
                eq_price = (l1 + l2) / 2
                levels.append(LiquidityLevel(
                    price=float(eq_price),
                    level_type="EQL",
                    side="SSL",
                    formed_at=swing_lows[j].timestamp,
                ))
                break

    return levels


def detect_swing_liquidity(df: pd.DataFrame) -> List[LiquidityLevel]:
    """Swing Highs = BSL, Swing Lows = SSL."""
    from smc_engine.bias import find_swing_highs_ltf, find_swing_lows_ltf

    levels = []

    for sh in find_swing_highs_ltf(df):
        levels.append(LiquidityLevel(
            price=sh.price,
            level_type="SwingHigh",
            side="BSL",
            formed_at=sh.timestamp,
        ))

    for sl in find_swing_lows_ltf(df):
        levels.append(LiquidityLevel(
            price=sl.price,
            level_type="SwingLow",
            side="SSL",
            formed_at=sl.timestamp,
        ))

    return levels


def detect_session_liquidity(df: pd.DataFrame) -> List[LiquidityLevel]:
    """
    Session Highs and Lows.
    df must have a 'session' column (from data_processor.add_session_labels).
    """
    if "session" not in df.columns:
        return []

    levels = []

    for session in ["LONDON", "NY_OPEN"]:
        session_df = df[df["session"] == session]
        if session_df.empty:
            continue

        # Group by day to get per-session daily highs/lows
        session_df = session_df.copy()
        session_df["date"] = session_df.index.date

        for date, group in session_df.groupby("date"):
            session_high = group["high"].max()
            session_low = group["low"].min()
            last_time = group.index[-1]

            levels.append(LiquidityLevel(
                price=float(session_high),
                level_type="SessionHigh",
                side="BSL",
                formed_at=last_time,
            ))
            levels.append(LiquidityLevel(
                price=float(session_low),
                level_type="SessionLow",
                side="SSL",
                formed_at=last_time,
            ))

    return levels


def detect_all_liquidity(df: pd.DataFrame) -> List[LiquidityLevel]:
    """Run all liquidity detectors and return combined, sorted by price."""
    all_levels: List[LiquidityLevel] = []
    all_levels.extend(detect_previous_day_levels(df))
    all_levels.extend(detect_equal_highs_lows(df))
    all_levels.extend(detect_swing_liquidity(df))
    all_levels.extend(detect_session_liquidity(df))

    # Sort by formed_at, then price
    all_levels.sort(key=lambda l: (l.formed_at, l.price))
    return all_levels


def update_swept_status(
    levels: List[LiquidityLevel],
    df: pd.DataFrame,
) -> List[LiquidityLevel]:
    """
    Mark levels as SWEPT if price has traded through them.
    SSL swept: any candle's low went below level
    BSL swept: any candle's high went above level
    """
    for level in levels:
        if level.status == "SWEPT":
            continue

        # Only check candles AFTER the level was formed
        future_df = df[df.index > level.formed_at]
        if future_df.empty:
            continue

        if level.side == "SSL":
            sweep_mask = future_df["low"] < level.price
        else:
            sweep_mask = future_df["high"] > level.price

        if sweep_mask.any():
            sweep_candles = future_df[sweep_mask]
            level.status = "SWEPT"
            level.swept_at = sweep_candles.index[0]

    return levels


def get_intact_levels(
    levels: List[LiquidityLevel],
    side: Optional[LiquiditySide] = None,
) -> List[LiquidityLevel]:
    """Filter to only INTACT levels, optionally by side."""
    result = [l for l in levels if l.status == "INTACT"]
    if side:
        result = [l for l in result if l.side == side]
    return result


def nearest_bsl_above(levels: List[LiquidityLevel], price: float) -> Optional[LiquidityLevel]:
    """Find the nearest intact BSL level above the given price."""
    bsl = [l for l in levels if l.side == "BSL" and l.status == "INTACT" and l.price > price]
    if not bsl:
        return None
    return min(bsl, key=lambda l: l.price)


def nearest_ssl_below(levels: List[LiquidityLevel], price: float) -> Optional[LiquidityLevel]:
    """Find the nearest intact SSL level below the given price."""
    ssl = [l for l in levels if l.side == "SSL" and l.status == "INTACT" and l.price < price]
    if not ssl:
        return None
    return max(ssl, key=lambda l: l.price)
