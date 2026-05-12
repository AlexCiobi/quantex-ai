"""
News sentiment scoring for SmartFlow AI — News & Sentiment strategy.

Two modes:
  - Rule-based  : deterministic, used in backtesting (no API calls).
  - Claude API  : async, reserved for live trading (not called from backtest engine).

The backtest engine always calls ``score_event_rule_based()``, which maps
actual-vs-forecast surprise into a directional score.  Positive events
(NFP, GDP, PMI…) use "higher = bullish"; inflation events (CPI, PPI…) use
"higher = bearish".  FOMC decisions use "rate-hike surprise = bearish for
equities" logic.
"""

from __future__ import annotations

from dataclasses import dataclass

from strategy_engine.news.events import (
    BEARISH_ABOVE_FORECAST,
    BULLISH_ABOVE_FORECAST,
    FOMC_KEYWORDS,
    NewsEvent,
    compute_surprise,
)


@dataclass
class SentimentResult:
    """Output of sentiment scoring for a single news event."""

    sentiment: str      # "BULLISH" | "BEARISH" | "NEUTRAL"
    score: float        # 0–100
    trade_bias: str     # "LONG" | "SHORT" | "WAIT"
    confidence: str     # "HIGH" | "MEDIUM" | "LOW"
    reasoning: str


def score_event_rule_based(event: NewsEvent) -> SentimentResult:
    """
    Deterministic, zero-latency sentiment scoring for backtesting.

    Decision logic
    ──────────────
    1. If actual or forecast is missing → NEUTRAL / WAIT.
    2. Classify event type by keyword matching.
    3. Compute normalised surprise = (actual − forecast) / |forecast|.
    4. Map surprise to direction and convert magnitude to 0–100 score.

    Score thresholds
    ────────────────
    |surprise| < 2%  → score 30–40  confidence LOW
    |surprise| 2–5%  → score 50–80  confidence MEDIUM
    |surprise| > 5%  → score 80–95  confidence HIGH
    """
    # ── No data → wait ──────────────────────────────────────────────────────
    if event.actual is None or event.forecast is None:
        return SentimentResult(
            sentiment="NEUTRAL",
            score=50.0,
            trade_bias="WAIT",
            confidence="LOW",
            reasoning="No forecast data available — cannot determine direction",
        )

    surprise = compute_surprise(event)
    if surprise is None:
        return SentimentResult(
            sentiment="NEUTRAL",
            score=50.0,
            trade_bias="WAIT",
            confidence="LOW",
            reasoning="Forecast is zero — cannot compute surprise ratio",
        )

    event_upper = event.event_name.upper()
    surprise_abs = abs(surprise)

    # ── Classify event ───────────────────────────────────────────────────────
    is_fomc        = any(kw in event_upper for kw in FOMC_KEYWORDS)
    is_bull_above  = any(kw in event_upper for kw in BULLISH_ABOVE_FORECAST)
    is_bear_above  = any(kw in event_upper for kw in BEARISH_ABOVE_FORECAST)

    # ── Raw direction ─────────────────────────────────────────────────────────
    if is_fomc:
        # Rate-hike surprise (actual > forecast) = hawkish = bearish for equities
        if surprise > 0.05:
            raw = "BEARISH"
        elif surprise < -0.05:
            raw = "BULLISH"
        else:
            raw = "NEUTRAL"
    elif is_bull_above:
        if surprise > 0:
            raw = "BULLISH"
        elif surprise < 0:
            raw = "BEARISH"
        else:
            raw = "NEUTRAL"
    elif is_bear_above:
        # Higher inflation = bearish for equities
        if surprise > 0:
            raw = "BEARISH"
        elif surprise < 0:
            raw = "BULLISH"
        else:
            raw = "NEUTRAL"
    else:
        # Unknown event — treat magnitude as signal, direction unknown → NEUTRAL
        raw = "NEUTRAL"

    # ── Score magnitude ───────────────────────────────────────────────────────
    if surprise_abs < 0.02:
        # Very small surprise → low-conviction score
        score      = 30.0 + surprise_abs * 500.0  # 30–40
        confidence = "LOW"
    elif surprise_abs < 0.05:
        score      = 50.0 + (surprise_abs - 0.02) * 1_000.0  # 50–80
        confidence = "MEDIUM"
    else:
        score      = min(95.0, 80.0 + (surprise_abs - 0.05) * 300.0)  # 80–95
        confidence = "HIGH"

    # ── Build result ──────────────────────────────────────────────────────────
    if raw == "NEUTRAL":
        return SentimentResult(
            sentiment="NEUTRAL",
            score=round(score, 1),
            trade_bias="WAIT",
            confidence=confidence,
            reasoning=(
                f"{event.event_name}: surprise {surprise:+.1%} — "
                f"direction unclear for this event type"
            ),
        )

    trade_bias = "LONG" if raw == "BULLISH" else "SHORT"

    return SentimentResult(
        sentiment=raw,
        score=round(score, 1),
        trade_bias=trade_bias,
        confidence=confidence,
        reasoning=(
            f"{event.event_name}: actual={event.actual} vs forecast={event.forecast} "
            f"(surprise {surprise:+.1%}) → {raw}"
        ),
    )
