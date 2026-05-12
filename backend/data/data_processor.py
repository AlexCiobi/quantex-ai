"""
OHLCV data processing utilities.
Handles normalization, validation, and multi-timeframe alignment.
"""

import logging
from datetime import datetime
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import pytz

logger = logging.getLogger(__name__)

ET = pytz.timezone("America/New_York")
UTC = pytz.utc


def validate_ohlcv(df: pd.DataFrame) -> pd.DataFrame:
    """
    Validate and clean OHLCV data.
    - Remove rows where high < low or prices are zero/negative
    - Remove duplicate timestamps
    """
    initial_len = len(df)

    # Remove invalid candles
    mask = (
        (df["high"] >= df["low"]) &
        (df["high"] >= df["open"]) &
        (df["high"] >= df["close"]) &
        (df["low"] <= df["open"]) &
        (df["low"] <= df["close"]) &
        (df["close"] > 0)
    )
    df = df[mask].copy()

    # Remove duplicates — keep last
    df = df[~df.index.duplicated(keep="last")]
    df.sort_index(inplace=True)

    removed = initial_len - len(df)
    if removed > 0:
        logger.warning(f"Removed {removed} invalid candles from OHLCV data")

    return df


def add_session_labels(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add session and session_priority columns based on ET time.
    Sessions: ASIA, LONDON, NY_OPEN, LC_CLOSE, NY_PM
    """
    df = df.copy()

    # Convert index to ET
    if df.index.tz is None:
        et_times = df.index.tz_localize("UTC").tz_convert(ET)
    else:
        et_times = df.index.tz_convert(ET)

    def classify_session(dt):
        h = dt.hour + dt.minute / 60
        if 3 <= h < 8:
            return "LONDON", "HIGH"
        elif 9.5 <= h < 12:
            return "NY_OPEN", "HIGH"
        elif 12 <= h < 16:
            return "NY_PM", "MEDIUM"
        elif (h >= 20) or (h < 3):
            return "ASIA", "LOW"
        else:
            return "PRE_MARKET", "LOW"

    sessions = [classify_session(dt) for dt in et_times]
    df["session"] = [s[0] for s in sessions]
    df["session_priority"] = [s[1] for s in sessions]
    return df


def add_candle_metadata(df: pd.DataFrame) -> pd.DataFrame:
    """Add useful derived columns: body_size, wick_up, wick_down, is_bullish."""
    df = df.copy()
    df["body_size"] = abs(df["close"] - df["open"])
    df["wick_up"] = df["high"] - df[["open", "close"]].max(axis=1)
    df["wick_down"] = df[["open", "close"]].min(axis=1) - df["low"]
    df["is_bullish"] = df["close"] >= df["open"]
    df["range"] = df["high"] - df["low"]
    return df


def resample_to_htf(df: pd.DataFrame, rule: str) -> pd.DataFrame:
    """
    Resample a lower timeframe DataFrame to a higher timeframe.
    rule: pandas resample rule, e.g. "1D", "1W", "4h"
    """
    resampled = df.resample(rule).agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum",
    }).dropna()
    return resampled


def align_htf_to_ltf(
    ltf_df: pd.DataFrame,
    htf_df: pd.DataFrame,
    htf_cols: List[str],
    prefix: str = "htf_",
) -> pd.DataFrame:
    """
    For each LTF candle, attach the most recent closed HTF candle's values.
    This ensures zero lookahead bias — only use HTF data available at LTF close time.
    """
    ltf_df = ltf_df.copy()

    # Build a series for each HTF column, forward-filled into LTF index
    for col in htf_cols:
        htf_series = htf_df[col].copy()
        # Shift by 1 so we only use the CLOSED HTF candle (not the open/forming one)
        htf_series_shifted = htf_series.shift(1)
        # Reindex to LTF with forward fill
        aligned = htf_series_shifted.reindex(
            ltf_df.index.union(htf_series_shifted.index)
        ).ffill().reindex(ltf_df.index)
        ltf_df[f"{prefix}{col}"] = aligned

    return ltf_df


def compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Average True Range."""
    high_low = df["high"] - df["low"]
    high_close = (df["high"] - df["close"].shift(1)).abs()
    low_close = (df["low"] - df["close"].shift(1)).abs()
    true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    return true_range.rolling(window=period).mean()


def get_previous_day_levels(df: pd.DataFrame) -> pd.DataFrame:
    """
    Add PDH (Previous Day High) and PDL (Previous Day Low) columns.
    Works on intraday data.
    """
    df = df.copy()

    # Build daily OHLC from intraday
    daily = df["close"].resample("1D").agg(
        daily_high=("high" if "high" in df.columns else "close", "max"),
        daily_low=("low" if "low" in df.columns else "close", "min"),
    )
    daily_high = df["high"].resample("1D").max()
    daily_low = df["low"].resample("1D").min()

    # Shift to get PREVIOUS day
    pdh = daily_high.shift(1, freq="1D")
    pdl = daily_low.shift(1, freq="1D")

    # Forward fill into intraday
    df["pdh"] = pdh.reindex(df.index.union(pdh.index)).ffill().reindex(df.index)
    df["pdl"] = pdl.reindex(df.index.union(pdl.index)).ffill().reindex(df.index)

    return df


def to_serializable(df: pd.DataFrame) -> List[Dict]:
    """Convert DataFrame to list of dicts for JSON serialization (API responses)."""
    records = []
    for ts, row in df.iterrows():
        record = {
            "time": int(ts.timestamp()),
            "open": float(row.get("open", 0)),
            "high": float(row.get("high", 0)),
            "low": float(row.get("low", 0)),
            "close": float(row.get("close", 0)),
            "volume": float(row.get("volume", 0)),
        }
        # Include any extra columns
        for col in row.index:
            if col not in record and not pd.isna(row[col]):
                val = row[col]
                if isinstance(val, (np.integer,)):
                    val = int(val)
                elif isinstance(val, (np.floating,)):
                    val = float(val)
                record[col] = val
        records.append(record)
    return records
