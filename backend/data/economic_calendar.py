"""
Economic calendar and news fetcher.
Uses Finnhub API for economic events and news headlines.
"""

import logging
from datetime import datetime, timedelta
from typing import List, Dict, Optional

import httpx
import pytz

from config import settings

logger = logging.getLogger(__name__)

ET = pytz.timezone("America/New_York")

# High-impact event keywords
HIGH_IMPACT_KEYWORDS = [
    "CPI", "NFP", "FOMC", "Fed", "Federal Reserve", "interest rate",
    "GDP", "PPI", "PCE", "retail sales", "PMI", "jobs", "payroll",
    "unemployment", "inflation", "nonfarm",
]

# Major NQ component tickers
NQ_COMPONENTS = ["AAPL", "MSFT", "NVDA", "META", "AMZN", "GOOGL", "GOOG", "TSLA"]


class EconomicCalendar:
    def __init__(self):
        self.finnhub_key = settings.FINNHUB_API_KEY
        self.news_api_key = settings.NEWS_API_KEY
        self._cache: Dict = {}

    async def get_upcoming_events(
        self,
        hours_ahead: int = 4,
    ) -> List[Dict]:
        """
        Fetch upcoming high-impact economic events for the next N hours.
        Returns list of dicts with: event, time, impact, actual, estimate, previous
        """
        now_et = datetime.now(ET)
        events = []

        if self.finnhub_key:
            events = await self._fetch_finnhub_calendar(hours_ahead)
        else:
            logger.warning("No Finnhub API key — economic calendar unavailable")

        return events

    async def get_news_headlines(self, limit: int = 20) -> List[Dict]:
        """
        Fetch recent NQ / US market news headlines.
        """
        if self.finnhub_key:
            return await self._fetch_finnhub_news(limit)
        elif self.news_api_key:
            return await self._fetch_newsapi_headlines(limit)
        else:
            logger.warning("No news API key configured")
            return []

    async def get_earnings_today(self) -> List[Dict]:
        """
        Check if any major NQ components have earnings today.
        """
        if not self.finnhub_key:
            return []

        today = datetime.now(ET).strftime("%Y-%m-%d")
        earnings = []

        async with httpx.AsyncClient(timeout=10) as client:
            for symbol in NQ_COMPONENTS:
                try:
                    resp = await client.get(
                        "https://finnhub.io/api/v1/calendar/earnings",
                        params={
                            "from": today,
                            "to": today,
                            "symbol": symbol,
                            "token": self.finnhub_key,
                        },
                    )
                    data = resp.json()
                    if data.get("earningsCalendar"):
                        for e in data["earningsCalendar"]:
                            earnings.append({
                                "symbol": symbol,
                                "date": e.get("date"),
                                "hour": e.get("hour", "bmo"),  # bmo = before market open
                                "eps_estimate": e.get("epsEstimate"),
                            })
                except Exception as ex:
                    logger.debug(f"Error fetching earnings for {symbol}: {ex}")

        return earnings

    async def minutes_to_next_high_impact(self) -> Optional[int]:
        """
        Returns the number of minutes until the next high-impact news event.
        Returns None if no events found.
        """
        events = await self.get_upcoming_events(hours_ahead=4)
        now_et = datetime.now(ET)

        for event in sorted(events, key=lambda e: e.get("time", "")):
            if event.get("impact") in ("high", "HIGH", "3"):
                try:
                    event_time = datetime.fromisoformat(event["time"])
                    if event_time.tzinfo is None:
                        event_time = ET.localize(event_time)
                    delta = (event_time - now_et).total_seconds() / 60
                    if 0 <= delta <= 240:  # within 4 hours
                        return int(delta)
                except Exception:
                    continue
        return None

    def is_high_impact_headline(self, headline: str) -> bool:
        headline_lower = headline.lower()
        return any(kw.lower() in headline_lower for kw in HIGH_IMPACT_KEYWORDS)

    async def _fetch_finnhub_calendar(self, hours_ahead: int) -> List[Dict]:
        now_et = datetime.now(ET)
        date_from = now_et.strftime("%Y-%m-%d")
        date_to = (now_et + timedelta(days=1)).strftime("%Y-%m-%d")

        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    "https://finnhub.io/api/v1/calendar/economic",
                    params={"token": self.finnhub_key},
                )
                data = resp.json()
                events = []
                for item in data.get("economicCalendar", []):
                    events.append({
                        "event": item.get("event", ""),
                        "time": item.get("time", ""),
                        "country": item.get("country", ""),
                        "impact": item.get("impact", ""),
                        "actual": item.get("actual"),
                        "estimate": item.get("estimate"),
                        "previous": item.get("previous"),
                    })
                return events
        except Exception as e:
            logger.error(f"Finnhub calendar error: {e}")
            return []

    async def _fetch_finnhub_news(self, limit: int) -> List[Dict]:
        category = "general"
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    "https://finnhub.io/api/v1/news",
                    params={"category": category, "token": self.finnhub_key},
                )
                items = resp.json()
                headlines = []
                for item in items[:limit]:
                    headlines.append({
                        "headline": item.get("headline", ""),
                        "summary": item.get("summary", ""),
                        "source": item.get("source", ""),
                        "url": item.get("url", ""),
                        "datetime": item.get("datetime"),
                        "is_high_impact": self.is_high_impact_headline(item.get("headline", "")),
                    })
                return headlines
        except Exception as e:
            logger.error(f"Finnhub news error: {e}")
            return []

    async def _fetch_newsapi_headlines(self, limit: int) -> List[Dict]:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.get(
                    "https://newsapi.org/v2/everything",
                    params={
                        "q": "NASDAQ futures NQ trading",
                        "sortBy": "publishedAt",
                        "pageSize": limit,
                        "language": "en",
                        "apiKey": self.news_api_key,
                    },
                )
                data = resp.json()
                headlines = []
                for article in data.get("articles", []):
                    title = article.get("title", "")
                    headlines.append({
                        "headline": title,
                        "summary": article.get("description", ""),
                        "source": article.get("source", {}).get("name", ""),
                        "url": article.get("url", ""),
                        "datetime": article.get("publishedAt"),
                        "is_high_impact": self.is_high_impact_headline(title),
                    })
                return headlines
        except Exception as e:
            logger.error(f"NewsAPI error: {e}")
            return []


_calendar: Optional[EconomicCalendar] = None


def get_calendar() -> EconomicCalendar:
    global _calendar
    if _calendar is None:
        _calendar = EconomicCalendar()
    return _calendar
