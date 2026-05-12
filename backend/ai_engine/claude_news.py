"""
Claude API — News & Fundamental Analysis with web_search tool.
Researches current market news and economic conditions.
"""

import json
import logging
from datetime import datetime

import anthropic

from config import settings

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a financial news analyst specializing in US equity and futures markets, specifically NASDAQ 100. Analyze current news and economic conditions to determine if they support or contradict the proposed trade direction.

Use the web_search tool to research current market conditions. Search for the topics provided, then synthesize your findings.

Respond ONLY with a valid JSON object — no markdown, no explanation outside JSON.

Required JSON structure:
{
  "overall_sentiment": "BULLISH" | "BEARISH" | "NEUTRAL",
  "high_impact_news_imminent": true | false,
  "high_impact_events": [
    {"event": "...", "time": "...", "expected_impact": "..."}
  ],
  "trade_direction_supported": "YES" | "NO" | "NEUTRAL",
  "news_risk_level": "LOW" | "MEDIUM" | "HIGH",
  "recommendation": "PROCEED" | "CAUTION" | "AVOID DUE TO NEWS",
  "news_summary": "<max 100 words>"
}"""


async def analyze_news(
    trade_direction: str,
    session: str,
    minutes_to_news: int = None,
) -> dict:
    """
    Call Claude API with web_search to analyze current market news.
    Returns parsed AI response dict.
    """
    client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)

    today = datetime.now().strftime("%B %d, %Y")
    user_message = _build_news_prompt(trade_direction, today, minutes_to_news)

    try:
        # First call — let Claude use web_search tool
        messages = [{"role": "user", "content": user_message}]

        # Tool definition for web search
        tools = [
            {
                "type": "web_search_20250305",
                "name": "web_search",
            }
        ]

        response = await client.messages.create(
            model=settings.CLAUDE_MODEL,
            max_tokens=2048,
            system=SYSTEM_PROMPT,
            tools=tools,
            messages=messages,
        )

        # Handle tool use loop
        while response.stop_reason == "tool_use":
            # Add assistant's tool use message
            messages.append({"role": "assistant", "content": response.content})

            # Process tool results
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": f"[Search results for: {block.input.get('query', '')}]",
                    })

            messages.append({"role": "user", "content": tool_results})

            # Continue the conversation
            response = await client.messages.create(
                model=settings.CLAUDE_MODEL,
                max_tokens=2048,
                system=SYSTEM_PROMPT,
                tools=tools,
                messages=messages,
            )

        # Extract final text response
        raw = ""
        for block in response.content:
            if hasattr(block, "text"):
                raw += block.text

        raw = raw.strip()

        # Strip markdown code blocks
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
            raw = raw.strip()

        result = json.loads(raw)
        logger.info(f"News analysis: {result.get('recommendation')} — sentiment {result.get('overall_sentiment')}")
        return result

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse Claude news response: {e}")
        return _fallback_news_response("CAUTION", "Failed to parse AI news response")
    except anthropic.APIError as e:
        logger.error(f"Claude API error (news): {e}")
        return _fallback_news_response("CAUTION", f"AI service unavailable: {str(e)}")
    except Exception as e:
        logger.error(f"Unexpected error in news analysis: {e}")
        return _fallback_news_response("CAUTION", str(e))


def _build_news_prompt(trade_direction: str, today: str, minutes_to_news: int = None) -> str:
    news_context = ""
    if minutes_to_news is not None:
        news_context = f"\nNOTE: A potential high-impact news event may be scheduled in approximately {minutes_to_news} minutes."

    return f"""Search the internet for the following and provide analysis:{news_context}

1. Search: "NASDAQ 100 NQ futures news today {today}"
2. Search: "Federal Reserve FOMC news {today}"
3. Search: "US economic data releases today {today}" — check for CPI, NFP, GDP, PPI, retail sales, PMI
4. Search: "US market pre-market sentiment {today}"
5. Check if any major earnings reports from top NQ components (Apple, Microsoft, Nvidia, Meta, Amazon, Google, Tesla) are scheduled today

Based on your research, analyze whether the proposed {trade_direction} trade direction on NASDAQ 100 futures is supported by current fundamental conditions.

Respond with the JSON structure specified in your system prompt."""


def _fallback_news_response(recommendation: str, reason: str) -> dict:
    return {
        "overall_sentiment": "NEUTRAL",
        "high_impact_news_imminent": False,
        "high_impact_events": [],
        "trade_direction_supported": "NEUTRAL",
        "news_risk_level": "MEDIUM",
        "recommendation": recommendation,
        "news_summary": f"News analysis unavailable: {reason}. Proceed with caution.",
    }
