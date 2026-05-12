"""
Trading session detection and classification.
All times in Eastern Time (ET).
"""

from datetime import datetime, time
from typing import Tuple
import pytz

ET = pytz.timezone("America/New_York")

# Sessions: (start_hour_decimal, end_hour_decimal, name, priority)
# Asia wraps midnight — handled specially
SESSIONS = [
    (3.0,   8.0,   "LONDON",   "HIGH"),
    (9.5,   12.0,  "NY_OPEN",  "HIGH"),
    (11.0,  12.0,  "LC_CLOSE", "MEDIUM"),
    (12.0,  16.0,  "NY_PM",    "MEDIUM"),
]


def get_session(dt_utc: datetime) -> Tuple[str, str]:
    """
    Given a UTC datetime, return (session_name, priority).
    """
    if dt_utc.tzinfo is None:
        dt_utc = pytz.utc.localize(dt_utc)
    dt_et = dt_utc.astimezone(ET)
    h = dt_et.hour + dt_et.minute / 60

    for start, end, name, priority in SESSIONS:
        if start <= h < end:
            return name, priority

    # Asia: 20:00 - 03:00 ET (wraps midnight)
    if h >= 20.0 or h < 3.0:
        return "ASIA", "LOW"

    return "PRE_MARKET", "LOW"


def is_trading_hours(dt_utc: datetime) -> bool:
    """Return True if within any major session (excludes deep Asia)."""
    session, priority = get_session(dt_utc)
    return priority in ("HIGH", "MEDIUM")


def session_high_low(df, session_name: str):
    """
    Find the high and low of a specific session in a DataFrame.
    df must have session column (from data_processor.add_session_labels).
    Returns (high, low) or (None, None).
    """
    mask = df["session"] == session_name
    if not mask.any():
        return None, None
    subset = df[mask]
    return subset["high"].max(), subset["low"].min()
