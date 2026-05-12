"""
Claude API — Technical Chart Analysis.
Validates SMC setups and provides trading recommendations.
"""

import json
import logging
from datetime import datetime
from typing import Optional

import anthropic

from config import settings
from smc_engine.signals import TradeSignal

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an expert Smart Money Concepts (SMC) trading analyst specializing in NASDAQ 100 futures. Your job is to analyze the provided market structure data and validate whether a trade setup meets the criteria for a high-probability entry. Be precise, critical, and do not validate weak setups.

Respond ONLY with a valid JSON object — no markdown, no explanation outside JSON.

Required JSON structure:
{
  "validation": "VALID" | "INVALID" | "WEAK",
  "confluence_strength_score": <integer 1-10>,
  "key_strengths": ["...", "..."],
  "key_risks": ["...", "..."],
  "recommendation": "ENTER" | "WAIT" | "AVOID",
  "reasoning": "<max 150 words>"
}"""


async def analyze_technical(signal: TradeSignal) -> dict:
    """
    Call Claude API with the signal's technical data.
    Returns parsed AI response dict.
    """
    client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)

    payload = _build_payload(signal)

    try:
        message = await client.messages.create(
            model=settings.CLAUDE_MODEL,
            max_tokens=1024,
            system=SYSTEM_PROMPT,
            messages=[
                {
                    "role": "user",
                    "content": f"Analyze this SMC trade setup and provide your assessment:\n\n{json.dumps(payload, indent=2)}",
                }
            ],
        )

        raw = message.content[0].text.strip()

        # Strip markdown code block if present
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()

        result = json.loads(raw)
        logger.info(f"Technical analysis: {result.get('recommendation')} — score {result.get('confluence_strength_score')}")
        return result

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse Claude technical response: {e}")
        return _fallback_response("WAIT", "Failed to parse AI response")
    except anthropic.APIError as e:
        logger.error(f"Claude API error (technical): {e}")
        return _fallback_response("WAIT", f"AI service unavailable: {str(e)}")
    except Exception as e:
        logger.error(f"Unexpected error in technical analysis: {e}")
        return _fallback_response("WAIT", str(e))


def _build_payload(signal: TradeSignal) -> dict:
    """Build the structured JSON payload for Claude."""
    htf = signal.htf_bias

    def bias_dir(tf):
        b = htf.get(tf)
        if b is None:
            return "N/A"
        if isinstance(b, dict):
            return b.get("direction", "N/A")
        return getattr(b, "direction", "N/A")

    payload = {
        "instrument": "NQ1! NASDAQ 100 Futures",
        "current_price": signal.entry_price,
        "htf_bias": {
            "monthly": bias_dir("monthly"),
            "weekly": bias_dir("weekly"),
            "daily": bias_dir("daily"),
            "active": htf.get("active_direction", "N/A"),
        },
        "liquidity_sweep": {
            "type": signal.sweep.sweep_type,
            "swept_level": signal.sweep.swept_level,
            "sweep_candle_time": signal.sweep.sweep_candle_time.isoformat(),
            "extreme_price": signal.sweep.extreme_price,
        },
        "mss": {
            "confirmed": True,
            "direction": signal.mss.direction,
            "level": signal.mss.mss_level,
            "time": signal.mss.mss_candle_time.isoformat(),
        },
        "bos": {
            "confirmed": True,
            "direction": signal.bos.direction,
            "level": signal.bos.bos_level,
            "time": signal.bos.bos_candle_time.isoformat(),
        },
        "confluences": {
            "fvg": signal.fvg.to_dict() if signal.fvg else {"active": False},
            "order_block": signal.order_block.to_dict() if signal.order_block else {"active": False},
            "discount_premium": signal.premium_discount.to_dict() if signal.premium_discount else {"active": False},
            "htf_poi": signal.htf_poi.to_dict() if signal.htf_poi else {"active": False},
        },
        "active_confluences": signal.active_confluences,
        "confluence_count": signal.confluence_count,
        "proposed_trade": {
            "direction": signal.direction,
            "entry": signal.entry_price,
            "stop_loss": signal.stop_loss,
            "take_profit_1": signal.take_profit_1,
            "take_profit_2": signal.take_profit_2,
            "rr_ratio": signal.rr_ratio,
            "contracts": signal.contracts,
        },
        "session": signal.session,
        "session_priority": signal.session_priority,
    }
    return payload


def _fallback_response(recommendation: str, reason: str) -> dict:
    return {
        "validation": "WEAK",
        "confluence_strength_score": 0,
        "key_strengths": [],
        "key_risks": [reason],
        "recommendation": recommendation,
        "reasoning": f"AI analysis unavailable: {reason}",
    }
