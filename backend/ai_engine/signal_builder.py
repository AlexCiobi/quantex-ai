"""
Signal Builder — merges technical and news AI responses into a final signal decision.
"""

import asyncio
import logging
from typing import Optional

from smc_engine.signals import TradeSignal
from ai_engine.claude_technical import analyze_technical
from ai_engine.claude_news import analyze_news
from data.economic_calendar import get_calendar

logger = logging.getLogger(__name__)

# Final decision matrix
DECISION_MATRIX = {
    ("ENTER", "PROCEED"):           ("ENTER", "✅ High probability setup — proceed"),
    ("ENTER", "CAUTION"):           ("ENTER WITH CAUTION", "⚠️ Setup valid but news risk present"),
    ("ENTER", "AVOID DUE TO NEWS"): ("HOLD — NEWS RISK", "🚫 Technical valid but avoid due to news"),
    ("WAIT", "PROCEED"):            ("WAIT", "⏳ Technical setup not yet ready"),
    ("WAIT", "CAUTION"):            ("WAIT", "⏳ Technical setup not ready, news uncertain"),
    ("WAIT", "AVOID DUE TO NEWS"):  ("WAIT", "⏳ Wait for both technical and news to clear"),
    ("AVOID", "PROCEED"):           ("INVALID", "❌ Technical setup invalid"),
    ("AVOID", "CAUTION"):           ("INVALID", "❌ Technical setup invalid"),
    ("AVOID", "AVOID DUE TO NEWS"): ("INVALID", "❌ Setup invalid and news unfavorable"),
}


async def build_final_signal(
    signal: TradeSignal,
    minutes_to_news: Optional[int] = None,
) -> TradeSignal:
    """
    Run both Claude API calls in parallel and merge into the final signal.
    This modifies the signal object in place and returns it.
    """
    if not signal:
        return signal

    logger.info(f"Running AI analysis for signal {signal.signal_id} — {signal.direction}")

    # Check for imminent high-impact news
    if minutes_to_news is None:
        try:
            calendar = get_calendar()
            minutes_to_news = await calendar.minutes_to_next_high_impact()
        except Exception:
            minutes_to_news = None

    # Override: if high-impact news within 30 minutes, block immediately
    if minutes_to_news is not None and minutes_to_news <= 30:
        signal.technical_score = None
        signal.technical_validation = "WEAK"
        signal.technical_recommendation = "AVOID"
        signal.news_risk_level = "HIGH"
        signal.news_recommendation = "AVOID DUE TO NEWS"
        signal.final_decision = "DO NOT ENTER — NEWS IMMINENT 🔴"
        signal.high_impact_news = [{"minutes_away": minutes_to_news}]
        return signal

    # Run both API calls in parallel
    tech_task = asyncio.create_task(analyze_technical(signal))
    news_task = asyncio.create_task(analyze_news(
        trade_direction=signal.direction,
        session=signal.session,
        minutes_to_news=minutes_to_news,
    ))

    try:
        tech_result, news_result = await asyncio.gather(tech_task, news_task)
    except Exception as e:
        logger.error(f"Error in parallel AI calls: {e}")
        # Use individual results if available
        tech_result = tech_task.result() if not tech_task.cancelled() else {}
        news_result = news_task.result() if not news_task.cancelled() else {}

    # Populate technical fields
    signal.technical_score = float(tech_result.get("confluence_strength_score", 0))
    signal.technical_validation = tech_result.get("validation", "WEAK")
    signal.technical_recommendation = tech_result.get("recommendation", "WAIT")
    signal.technical_reasoning = tech_result.get("reasoning", "")

    # Populate news fields
    signal.news_sentiment = news_result.get("overall_sentiment", "NEUTRAL")
    signal.news_risk_level = news_result.get("news_risk_level", "MEDIUM")
    signal.news_recommendation = news_result.get("recommendation", "CAUTION")
    signal.news_summary = news_result.get("news_summary", "")
    signal.high_impact_news = news_result.get("high_impact_events", [])

    # Check for imminent news from AI response
    if news_result.get("high_impact_news_imminent", False):
        for event in signal.high_impact_news:
            mins = event.get("minutes_away")
            if mins is not None and int(mins) <= 30:
                signal.final_decision = "DO NOT ENTER — NEWS IMMINENT 🔴"
                return signal

    # Final decision matrix
    tech_rec = signal.technical_recommendation or "WAIT"
    news_rec = signal.news_recommendation or "CAUTION"

    # Normalize news recommendation key
    if "AVOID" in news_rec.upper() and "NEWS" in news_rec.upper():
        news_rec = "AVOID DUE TO NEWS"

    decision_key = (tech_rec.upper(), news_rec.upper())
    decision, description = DECISION_MATRIX.get(
        decision_key,
        ("WAIT", "⏳ Conditions unclear — wait for better setup"),
    )

    signal.final_decision = decision
    logger.info(f"Final decision for {signal.signal_id}: {decision}")

    return signal
