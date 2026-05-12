"""
NewsEvent dataclass, keyword classification sets, and built-in high-impact
event registry (NFP 2020-2025) for offline backtesting.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional


# ── Keyword classification ─────────────────────────────────────────────────────

# Events where actual > forecast is bullish for equities / USD
BULLISH_ABOVE_FORECAST: frozenset = frozenset({
    "NFP", "NON FARM", "NONFARM", "PAYROLL", "NONFARM PAYROLL",
    "GDP", "GROSS DOMESTIC",
    "RETAIL SALES", "RETAIL",
    "PMI", "ISM", "MANUFACTURING PMI", "SERVICES PMI",
    "CONSUMER CONFIDENCE", "CONSUMER SENTIMENT",
    "ADP", "JOLTS", "HOUSING STARTS", "HOUSING",
    "DURABLE GOODS", "FACTORY ORDERS",
})

# Events where actual > forecast is bearish for equities (inflation pressure)
BEARISH_ABOVE_FORECAST: frozenset = frozenset({
    "CPI", "CONSUMER PRICE INDEX", "CONSUMER PRICE",
    "PPI", "PRODUCER PRICE INDEX", "PRODUCER PRICE",
    "UNEMPLOYMENT", "JOBLESS CLAIMS", "INITIAL CLAIMS",
    "CONTINUING CLAIMS",
    "INFLATION", "CORE PCE", "PCE PRICE",
})

# FOMC / Fed: rate hike surprise is bearish for equities
FOMC_KEYWORDS: frozenset = frozenset({
    "FOMC", "FEDERAL RESERVE", "FED FUNDS",
    "INTEREST RATE DECISION", "INTEREST RATE",
    "POWELL", "FED MEETING", "MONETARY POLICY",
    "ECB", "BANK OF ENGLAND", "BOE", "BOJ",
})


# ── Data model ────────────────────────────────────────────────────────────────

@dataclass
class NewsEvent:
    """A single scheduled economic event used by the News & Sentiment strategy."""

    timestamp: datetime          # scheduled release time (UTC, tz-naive assumed UTC)
    event_name: str
    actual: Optional[float] = None      # released figure
    forecast: Optional[float] = None    # market consensus estimate
    previous: Optional[float] = None    # prior period value
    impact: str = "HIGH"               # "HIGH" | "MEDIUM" | "LOW"
    asset_map: List[str] = field(default_factory=lambda: ["NQ"])


def compute_surprise(event: NewsEvent) -> Optional[float]:
    """
    Normalised surprise: (actual - forecast) / |forecast|.

    Returns None when actual or forecast is unavailable, or forecast == 0.
    A positive value means actual beat expectations; negative means miss.
    """
    if event.actual is None or event.forecast is None:
        return None
    if event.forecast == 0:
        # Use absolute difference instead of division-by-zero
        if event.previous and event.previous != 0:
            return (event.actual - event.forecast) / abs(event.previous)
        return None
    return (event.actual - event.forecast) / abs(event.forecast)


# ── Built-in NFP release dates (2020 – 2025) ─────────────────────────────────
# 60 events = sufficient for "last 50 NFP releases" backtest criterion.
# Timestamps are UTC (NFP releases at 08:30 ET = 13:30 UTC in winter, 12:30 in summer).
# Actual/forecast values are absent by default; callers may enrich from CSV.

NFP_EVENTS: List[NewsEvent] = [
    # ── 2020 ──
    NewsEvent(datetime(2020,  1, 10, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2020,  2,  7, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2020,  3,  6, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2020,  4,  3, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2020,  5,  8, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2020,  6,  5, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2020,  7,  2, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2020,  8,  7, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2020,  9,  4, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2020, 10,  2, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2020, 11,  6, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2020, 12,  4, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    # ── 2021 ──
    NewsEvent(datetime(2021,  1,  8, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2021,  2,  5, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2021,  3,  5, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2021,  4,  2, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2021,  5,  7, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2021,  6,  4, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2021,  7,  2, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2021,  8,  6, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2021,  9,  3, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2021, 10,  8, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2021, 11,  5, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2021, 12,  3, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    # ── 2022 ──
    NewsEvent(datetime(2022,  1,  7, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2022,  2,  4, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2022,  3,  4, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2022,  4,  1, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2022,  5,  6, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2022,  6,  3, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2022,  7,  8, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2022,  8,  5, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2022,  9,  2, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2022, 10,  7, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2022, 11,  4, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2022, 12,  2, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    # ── 2023 ──
    NewsEvent(datetime(2023,  1,  6, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2023,  2,  3, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2023,  3, 10, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2023,  4,  7, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2023,  5,  5, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2023,  6,  2, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2023,  7,  7, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2023,  8,  4, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2023,  9,  1, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2023, 10,  6, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2023, 11,  3, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2023, 12,  8, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    # ── 2024 ──
    NewsEvent(datetime(2024,  1,  5, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2024,  2,  2, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2024,  3,  8, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2024,  4,  5, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2024,  5,  3, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2024,  6,  7, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2024,  7,  5, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2024,  8,  2, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2024,  9,  6, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2024, 10,  4, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2024, 11,  1, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2024, 12,  6, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    # ── 2025 ──
    NewsEvent(datetime(2025,  1, 10, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2025,  2,  7, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2025,  3,  7, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2025,  4,  4, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2025,  5,  2, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2025,  6,  6, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2025,  7,  3, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2025,  8,  1, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2025,  9,  5, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2025, 10,  3, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2025, 11,  7, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2025, 12,  5, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    # ── 2026 ──
    NewsEvent(datetime(2026,  1,  9, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2026,  2,  6, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2026,  3,  6, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2026,  4,  3, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2026,  5,  8, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2026,  6,  5, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2026,  7,  2, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2026,  8,  7, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2026,  9,  4, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2026, 10,  2, 12, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2026, 11,  6, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
    NewsEvent(datetime(2026, 12,  4, 13, 30), "NFP", impact="HIGH", asset_map=["NQ", "EURUSD"]),
]

# ── FOMC rate decision dates (2024 – 2026) ───────────────────────────────────
# Fed announces at 14:00 ET (19:00 UTC winter / 18:00 UTC summer).
FOMC_EVENTS: List[NewsEvent] = [
    # 2024
    NewsEvent(datetime(2024,  1, 31, 19,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024,  3, 20, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024,  5,  1, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024,  6, 12, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024,  7, 31, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024,  9, 18, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024, 11,  7, 19,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024, 12, 18, 19,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    # 2025
    NewsEvent(datetime(2025,  1, 29, 19,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  3, 19, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  5,  7, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  6, 18, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  7, 30, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  9, 17, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 11,  5, 19,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 12, 10, 19,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    # 2026
    NewsEvent(datetime(2026,  1, 28, 19,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  3, 18, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  4, 29, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  6, 17, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  7, 29, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  9, 16, 18,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 11,  4, 19,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 12,  9, 19,  0), "FOMC", impact="HIGH", asset_map=["NQ"]),
]

# ── CPI release dates (2024 – 2026) ──────────────────────────────────────────
# BLS releases at 08:30 ET (13:30 UTC winter / 12:30 UTC summer).
CPI_EVENTS: List[NewsEvent] = [
    # 2024
    NewsEvent(datetime(2024,  1, 11, 13, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024,  2, 13, 13, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024,  3, 12, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024,  4, 10, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024,  5, 15, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024,  6, 12, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024,  7, 11, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024,  8, 14, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024,  9, 11, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024, 10, 10, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024, 11, 13, 13, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2024, 12, 11, 13, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    # 2025
    NewsEvent(datetime(2025,  1, 15, 13, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  2, 12, 13, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  3, 12, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  4, 10, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  5, 13, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  6, 11, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  7, 15, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  8, 12, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  9, 10, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 10, 15, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 11, 13, 13, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 12, 10, 13, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    # 2026
    NewsEvent(datetime(2026,  1, 14, 13, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  2, 11, 13, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  3, 11, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  4, 10, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  5, 13, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  6, 10, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  7, 14, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  8, 12, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  9,  9, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 10, 14, 12, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 11, 12, 13, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 12,  9, 13, 30), "CPI", impact="HIGH", asset_map=["NQ"]),
]

# ── Initial Jobless Claims (weekly, Thursdays 08:30 ET) 2025 – 2026 ──────────
# Winter (Nov–Mar, EST = UTC-5): 13:30 UTC; Summer (Mar–Nov, EDT = UTC-4): 12:30 UTC
# DST 2025: springs Mar 9, falls Nov 2.  DST 2026: springs Mar 8, falls Nov 1.
JOBLESS_CLAIMS_EVENTS: List[NewsEvent] = [
    # 2025 – winter (EST)
    NewsEvent(datetime(2025,  1,  2, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  1,  9, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  1, 16, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  1, 23, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  1, 30, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  2,  6, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  2, 13, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  2, 20, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  2, 27, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  3,  6, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    # 2025 – summer (EDT, after Mar 9)
    NewsEvent(datetime(2025,  3, 13, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  3, 20, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  3, 27, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  4,  3, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  4, 10, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  4, 17, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  4, 24, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  5,  1, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  5,  8, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  5, 15, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  5, 22, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  5, 29, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  6,  5, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  6, 12, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  6, 19, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  6, 26, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  7,  3, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  7, 10, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  7, 17, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  7, 24, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  7, 31, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  8,  7, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  8, 14, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  8, 21, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  8, 28, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  9,  4, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  9, 11, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  9, 18, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025,  9, 25, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 10,  2, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 10,  9, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 10, 16, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 10, 23, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 10, 30, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    # 2025 – winter (EST, after Nov 2)
    NewsEvent(datetime(2025, 11,  6, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 11, 13, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 11, 20, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 11, 25, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 12,  4, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 12, 11, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2025, 12, 18, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    # 2026 – winter (EST)
    NewsEvent(datetime(2026,  1,  8, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  1, 15, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  1, 22, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  1, 29, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  2,  5, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  2, 12, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  2, 19, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  2, 26, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  3,  5, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    # 2026 – summer (EDT, after Mar 8)
    NewsEvent(datetime(2026,  3, 12, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  3, 19, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  3, 26, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  4,  2, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  4,  9, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  4, 16, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  4, 23, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  4, 30, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  5,  7, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  5, 14, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  5, 21, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  5, 28, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  6,  4, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  6, 11, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  6, 18, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  6, 25, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  7,  2, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  7,  9, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  7, 16, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  7, 23, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  7, 30, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  8,  6, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  8, 13, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  8, 20, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  8, 27, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  9,  3, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  9, 10, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  9, 17, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026,  9, 24, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 10,  1, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 10,  8, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 10, 15, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 10, 22, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 10, 29, 12, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    # 2026 – winter (EST, after Nov 1)
    NewsEvent(datetime(2026, 11,  5, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 11, 12, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 11, 19, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 11, 24, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 12,  3, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 12, 10, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
    NewsEvent(datetime(2026, 12, 17, 13, 30), "INITIAL JOBLESS CLAIMS", impact="HIGH", asset_map=["NQ"]),
]

# ── Combined high-impact event catalog ───────────────────────────────────────
ALL_HIGH_IMPACT_EVENTS: List[NewsEvent] = sorted(
    NFP_EVENTS + FOMC_EVENTS + CPI_EVENTS + JOBLESS_CLAIMS_EVENTS,
    key=lambda e: e.timestamp,
)
