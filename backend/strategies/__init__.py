"""Strategy registry — import and instantiate any strategy by name."""

from strategies.smc import SMCStrategy
from strategies.continuation import ContinuationStrategy
from strategies.breakout import BreakoutStrategy
from strategies.supply_demand import SupplyDemandStrategy
from strategies.news_sentiment import NewsSentimentStrategy
from strategies.base import BaseStrategy

STRATEGY_REGISTRY = {
    "smc": SMCStrategy,
    "continuation": ContinuationStrategy,
    "breakout": BreakoutStrategy,
    "supply_demand": SupplyDemandStrategy,
    "news_sentiment": NewsSentimentStrategy,
}


def get_strategy(name: str, config: dict = {}) -> BaseStrategy:
    """Instantiate a strategy by name with optional config overrides."""
    if name not in STRATEGY_REGISTRY:
        raise ValueError(
            f"Unknown strategy: {name}. Valid: {list(STRATEGY_REGISTRY.keys())}"
        )
    return STRATEGY_REGISTRY[name](config)
