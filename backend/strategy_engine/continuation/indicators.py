"""
Technical indicators for the Trade Continuation strategy.

All functions are pure transformations of a pandas DataFrame.
They add new columns in-place (on a copy) and return the enriched DataFrame.
Precomputing on the full dataset is safe: every indicator here is purely
backward-looking (each value at index t depends only on data ≤ t).

Call `add_all_indicators(df)` once before the backtest loop, then read
column values from row i without recomputation.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


# ── Single indicators ─────────────────────────────────────────────────────────

def add_ema(df: pd.DataFrame, period: int, col: str = "close") -> pd.DataFrame:
    """Add EMA column.  Uses Wilder-style (adjust=False) for consistency with MT4/TV."""
    df = df.copy()
    df[f"ema_{period}"] = df[col].ewm(span=period, adjust=False).mean()
    return df


def add_rsi(df: pd.DataFrame, period: int = 14, col: str = "close") -> pd.DataFrame:
    """Wilder smoothed RSI."""
    df = df.copy()
    delta = df[col].diff()
    gain = delta.clip(lower=0)
    loss = (-delta).clip(lower=0)
    avg_gain = gain.ewm(com=period - 1, adjust=False).mean()
    avg_loss = loss.ewm(com=period - 1, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))
    # When avg_loss == 0 (pure uptrend), RSI = 100 (not 50 via fillna)
    rsi = rsi.where(avg_loss != 0, 100.0)
    df["rsi"] = rsi.fillna(50.0)
    return df


def add_macd(
    df: pd.DataFrame,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
    col: str = "close",
) -> pd.DataFrame:
    """MACD line, signal line, and histogram."""
    df = df.copy()
    ema_fast = df[col].ewm(span=fast, adjust=False).mean()
    ema_slow = df[col].ewm(span=slow, adjust=False).mean()
    df["macd"] = ema_fast - ema_slow
    df["macd_signal"] = df["macd"].ewm(span=signal, adjust=False).mean()
    df["macd_hist"] = df["macd"] - df["macd_signal"]
    return df


def add_stochastic(
    df: pd.DataFrame,
    k_period: int = 14,
    d_period: int = 3,
) -> pd.DataFrame:
    """Fast Stochastic %K and smoothed %D."""
    df = df.copy()
    lowest_low = df["low"].rolling(k_period, min_periods=1).min()
    highest_high = df["high"].rolling(k_period, min_periods=1).max()
    denom = (highest_high - lowest_low).replace(0, np.nan)
    df["stoch_k"] = ((df["close"] - lowest_low) / denom * 100).fillna(50.0)
    df["stoch_d"] = df["stoch_k"].rolling(d_period, min_periods=1).mean()
    return df


def add_obv(df: pd.DataFrame) -> pd.DataFrame:
    """On-Balance Volume."""
    df = df.copy()
    direction = np.sign(df["close"].diff()).fillna(0)
    df["obv"] = (direction * df["volume"]).cumsum()
    return df


def add_atr(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """Average True Range (EMA-smoothed)."""
    df = df.copy()
    prev_close = df["close"].shift(1)
    hl = df["high"] - df["low"]
    hc = (df["high"] - prev_close).abs()
    lc = (df["low"] - prev_close).abs()
    tr = pd.concat([hl, hc, lc], axis=1).max(axis=1)
    df["atr"] = tr.ewm(span=period, adjust=False).mean()
    return df


def add_volume_sma(df: pd.DataFrame, period: int = 20) -> pd.DataFrame:
    """Rolling SMA of volume."""
    df = df.copy()
    df["volume_sma_20"] = df["volume"].rolling(period, min_periods=1).mean()
    return df


def add_adx(df: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    """
    Wilder-smoothed Average Directional Index (ADX) with +DI and -DI.

    ADX measures trend strength (0–100); values above 20–25 indicate a trend.
    Columns added: adx, plus_di, minus_di
    """
    df = df.copy()
    high  = df["high"]
    low   = df["low"]
    close = df["close"]

    # True Range
    prev_close = close.shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()], axis=1
    ).max(axis=1)

    # Directional movement
    up_move   = high.diff()
    down_move = -low.diff()
    plus_dm   = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
    minus_dm  = down_move.where((down_move > up_move) & (down_move > 0), 0.0)

    # Wilder smoothing (equivalent to EWM with com=period-1)
    atr_w       = tr.ewm(com=period - 1,       adjust=False).mean()
    plus_dm_sm  = plus_dm.ewm(com=period - 1,  adjust=False).mean()
    minus_dm_sm = minus_dm.ewm(com=period - 1, adjust=False).mean()

    plus_di  = 100 * plus_dm_sm  / atr_w.replace(0, np.nan)
    minus_di = 100 * minus_dm_sm / atr_w.replace(0, np.nan)

    dx = (100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan))
    adx = dx.ewm(com=period - 1, adjust=False).mean()

    df["adx"]      = adx.fillna(0.0)
    df["plus_di"]  = plus_di.fillna(0.0)
    df["minus_di"] = minus_di.fillna(0.0)
    return df


def add_swing_points(df: pd.DataFrame, lookback: int = 5) -> pd.DataFrame:
    """
    Mark local swing highs and swing lows using only past data.

    A candle at index i is a swing high if its close is the highest in the
    preceding `lookback` candles (including itself).  This definition is
    strictly backward-looking and safe for backtesting.

    Columns added:
        swing_high_price  — close value at swing high candles, NaN elsewhere
        swing_low_price   — close value at swing low candles, NaN elsewhere
    """
    df = df.copy()
    rolling_max = df["high"].rolling(lookback, min_periods=lookback).max()
    rolling_min = df["low"].rolling(lookback, min_periods=lookback).min()
    df["swing_high_price"] = df["high"].where(df["high"] == rolling_max)
    df["swing_low_price"] = df["low"].where(df["low"] == rolling_min)
    return df


# ── Composite ─────────────────────────────────────────────────────────────────

def add_all_indicators(
    df: pd.DataFrame,
    ema_periods: tuple[int, ...] = (20, 50, 200),
    rsi_period: int = 14,
    swing_lookback: int = 10,
) -> pd.DataFrame:
    """
    Add all indicators used by the Continuation strategy in one call.
    Returns a new DataFrame (original is not modified).
    """
    df = df.copy()
    for p in ema_periods:
        df = add_ema(df, p)
    df = add_rsi(df, rsi_period)
    df = add_macd(df)
    df = add_stochastic(df)
    df = add_obv(df)
    df = add_atr(df)
    df = add_volume_sma(df)
    df = add_swing_points(df, swing_lookback)
    df = add_adx(df)
    return df
