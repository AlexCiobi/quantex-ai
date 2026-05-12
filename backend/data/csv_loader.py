"""
CSV data loader for backtesting.

Accepts OHLCV CSV files exported from TradingView, NinjaTrader,
MetaTrader, or any standard format.
"""

import io
import logging
from datetime import timezone

import pandas as pd

logger = logging.getLogger(__name__)

# Column name aliases (lowercase) → canonical name
_COL_ALIASES = {
    # time
    "time": "datetime", "date": "datetime", "timestamp": "datetime",
    "datetime": "datetime",
    # ohlcv
    "open": "open", "o": "open",
    "high": "high", "h": "high",
    "low": "low", "l": "low",
    "close": "close", "c": "close", "last": "close", "price": "close",
    "volume": "volume", "v": "volume", "vol": "volume",
}


def load_csv(content: bytes) -> pd.DataFrame:
    """
    Parse an uploaded OHLCV CSV file into a UTC-indexed DataFrame.

    Supports TradingView export format and most standard OHLCV formats.
    Raises ValueError with a human-readable message on bad input.
    """
    try:
        text = content.decode("utf-8", errors="replace")
    except Exception as e:
        raise ValueError(f"Could not read file: {e}")

    # Try common separators
    df = None
    for sep in [",", ";", "\t"]:
        try:
            df = pd.read_csv(io.StringIO(text), sep=sep)
            if len(df.columns) >= 5:
                break
        except Exception:
            continue

    if df is None or df.empty:
        raise ValueError("Could not parse the CSV file. Make sure it is a valid OHLCV file.")

    # Normalise column names
    df.columns = [_COL_ALIASES.get(c.strip().lower(), c.strip().lower()) for c in df.columns]

    required = {"open", "high", "low", "close"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(
            f"Missing columns: {', '.join(missing)}. "
            f"Found: {', '.join(df.columns)}. "
            "Make sure the file has Open, High, Low, Close columns."
        )

    if "datetime" not in df.columns:
        raise ValueError(
            "No time/date column found. "
            "Expected a column named 'time', 'date', or 'datetime'."
        )

    # Parse datetime index
    try:
        df["datetime"] = pd.to_datetime(df["datetime"], utc=True, infer_datetime_format=True)
    except Exception:
        try:
            df["datetime"] = pd.to_datetime(df["datetime"], infer_datetime_format=True)
            if df["datetime"].dt.tz is None:
                df["datetime"] = df["datetime"].dt.tz_localize("UTC")
            else:
                df["datetime"] = df["datetime"].dt.tz_convert("UTC")
        except Exception as e:
            raise ValueError(f"Could not parse the datetime column: {e}")

    df = df.set_index("datetime").sort_index()

    if "volume" not in df.columns:
        df["volume"] = 0

    cols = ["open", "high", "low", "close", "volume"]
    df = df[[c for c in cols if c in df.columns]].copy()

    # Coerce to numeric
    for col in df.columns:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.dropna(subset=["open", "high", "low", "close"])

    if len(df) < 50:
        raise ValueError(
            f"Only {len(df)} valid rows found — need at least 50 candles. "
            "Check that the file contains enough historical data."
        )

    logger.info(f"CSV loaded: {len(df)} rows from {df.index[0]} to {df.index[-1]}")
    return df
