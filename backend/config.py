from pydantic_settings import BaseSettings
from typing import Literal
import os


class Settings(BaseSettings):
    # App
    APP_NAME: str = "SmartFlow AI"
    DEBUG: bool = False
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://smartflow:smartflow@localhost:5432/smartflow"

    @property
    def ASYNC_DATABASE_URL(self) -> str:
        """Ensure the URL uses the asyncpg driver."""
        url = self.DATABASE_URL
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql+asyncpg://", 1)
        elif url.startswith("postgresql://") and "+asyncpg" not in url:
            url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        return url

    # Anthropic
    ANTHROPIC_API_KEY: str = ""
    CLAUDE_MODEL: str = "claude-sonnet-4-20250514"

    # tvdatafeed (TradingView)
    TV_USERNAME: str = ""
    TV_PASSWORD: str = ""
    TV_AUTH_TOKEN: str = ""

    # Finnhub
    FINNHUB_API_KEY: str = ""

    # NewsAPI
    NEWS_API_KEY: str = ""

    # Supabase (backend JWT verification + profile updates)
    SUPABASE_URL: str = ""
    SUPABASE_ANON_KEY: str = ""

    # Stripe
    STRIPE_SECRET_KEY: str = ""
    STRIPE_WEBHOOK_SECRET: str = ""
    STRIPE_PRICE_STARTER: str = ""
    STRIPE_PRICE_PRO: str = ""
    STRIPE_PRICE_ELITE: str = ""
    STRIPE_PRICE_INSTITUTIONAL: str = ""
    FRONTEND_URL: str = "http://localhost:5173"

    # Alpaca Markets (historical data for backtesting)
    ALPACA_API_KEY: str = ""
    ALPACA_API_SECRET: str = ""

    # IBKR
    IBKR_HOST: str = "127.0.0.1"
    IBKR_PORT: int = 7497          # TWS paper: 7497, TWS live: 7496, Gateway paper: 4002, Gateway live: 4001
    IBKR_CLIENT_ID: int = 1
    IBKR_PAPER_MODE: bool = True

    # Trading defaults
    ACCOUNT_SIZE: float = 100000.0
    RISK_PER_TRADE_PCT: float = 1.0
    MIN_RR_RATIO: float = 2.0
    MIN_CONFLUENCES: int = 2
    ENTRY_TIMEFRAME: str = "5m"
    HTF_TIMEFRAME: str = "1D"
    NEWS_SENSITIVITY: Literal["OFF", "LOW", "HIGH"] = "HIGH"

    # Cache
    CACHE_DIR: str = "./cache"
    CACHE_EXPIRY_HOURS: int = 4

    # NQ contract specs
    NQ_POINT_VALUE: float = 20.0   # USD per point for standard NQ futures
    NQ_TICK_SIZE: float = 0.25     # minimum price increment

    # SMC constants
    SWING_LOOKBACK: int = 3        # candles left/right to confirm swing point (was 5 — too strict for trending/volatile markets)
    EQUAL_LEVEL_THRESHOLD: float = 0.0005  # 0.05% for equal highs/lows
    SL_BUFFER_PCT: float = 0.003   # 0.3% buffer on stop loss (~57 pts on NQ) — widened from 0.08% which was too tight and caused noise stop-outs
    SIGNAL_EXPIRY_PCT: float = 0.010  # 1.0% — signal expires if price moves past zone (~230 pts on NQ)
    MIN_SIGNAL_SCORE: float = 5.0  # Minimum quality score — requires at least FVG + one confluence
    BE_TRIGGER_R: float = 1.0      # Move SL to breakeven after 1R profit — protects more winners from turning into losses

    # Polling intervals (seconds)
    LTF_POLL_INTERVAL: int = 30
    HTF_POLL_INTERVAL: int = 300

    # Rolling window
    ROLLING_CANDLE_WINDOW: int = 500

    class Config:
        env_file = ".env"
        case_sensitive = True


settings = Settings()

# Trading sessions in ET (UTC offset applied at runtime)
SESSIONS = {
    "ASIA":     {"start": "20:00", "end": "03:00", "priority": "LOW"},
    "LONDON":   {"start": "03:00", "end": "08:00", "priority": "HIGH"},
    "NY_OPEN":  {"start": "09:30", "end": "12:00", "priority": "HIGH"},
    "LC_CLOSE": {"start": "11:00", "end": "12:00", "priority": "MEDIUM"},
    "NY_PM":    {"start": "12:00", "end": "16:00", "priority": "MEDIUM"},
}

# Supported timeframes mapped to tvdatafeed Interval enum values
TIMEFRAMES = {
    "1m":  "1",
    "5m":  "5",
    "15m": "15",
    "1h":  "60",
    "4h":  "240",
    "1D":  "1D",
    "1W":  "1W",
}

# Signal states
class SetupState:
    WAITING_FOR_SWEEP = "WAITING_FOR_SWEEP"
    SWEEP_DETECTED    = "SWEEP_DETECTED"
    MSS_CONFIRMED     = "MSS_CONFIRMED"
    BOS_CONFIRMED     = "BOS_CONFIRMED"
    WAITING_FOR_ENTRY = "WAITING_FOR_ENTRY"
    SIGNAL_ACTIVE     = "SIGNAL_ACTIVE"
    TRADE_OPEN        = "TRADE_OPEN"
    TRADE_CLOSED      = "TRADE_CLOSED"
