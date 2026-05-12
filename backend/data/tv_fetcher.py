"""
TradingView data fetcher using tvdatafeed.
Fetches OHLCV data for NQ1! (NASDAQ 100 futures) across multiple timeframes.
Supports caching to avoid redundant API calls.
"""

import os
import json
import logging
import hashlib
import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import pandas as pd
try:
    from tvdatafeed import TvDatafeed, Interval
except ImportError:
    from tvDatafeed import TvDatafeed, Interval

from config import settings, TIMEFRAMES

logger = logging.getLogger(__name__)

# Map our timeframe strings to tvdatafeed Interval enum
TF_MAP = {
    "1m":  Interval.in_1_minute,
    "5m":  Interval.in_5_minute,
    "15m": Interval.in_15_minute,
    "1h":  Interval.in_1_hour,
    "4h":  Interval.in_4_hour,
    "1D":  Interval.in_daily,
    "1W":  Interval.in_weekly,
    "1M":  Interval.in_monthly,
}


class TVFetcher:
    def __init__(self):
        self._tv: Optional[TvDatafeed] = None
        self.cache_dir = Path(settings.CACHE_DIR)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._username_override: str = ""
        self._password_override: str = ""

    def _get_tv(self) -> TvDatafeed:
        if self._tv is None:
            auth_token = settings.TV_AUTH_TOKEN
            username = self._username_override or settings.TV_USERNAME
            password = self._password_override or settings.TV_PASSWORD
            if auth_token:
                # Write token to cache file so tvdatafeed picks it up
                import json as _json
                cache_file = Path("~/.tv_token.json").expanduser()
                cache_file.write_text(_json.dumps({"token": auth_token}))
                self._tv = TvDatafeed()
                logger.info("Connected to TradingView (session token via cache)")
            elif username and password:
                self._tv = TvDatafeed(username=username, password=password)
                logger.info("Connected to TradingView (authenticated)")
            else:
                self._tv = TvDatafeed()
                logger.info("Connected to TradingView (anonymous — limited data)")
        return self._tv

    def _cache_key(self, symbol: str, exchange: str, timeframe: str, n_bars: int) -> str:
        raw = f"{symbol}_{exchange}_{timeframe}_{n_bars}"
        return hashlib.md5(raw.encode()).hexdigest()

    def _cache_path(self, cache_key: str) -> Path:
        return self.cache_dir / f"{cache_key}.parquet"

    def _cache_meta_path(self, cache_key: str) -> Path:
        return self.cache_dir / f"{cache_key}.meta.json"

    def _is_cache_valid(self, cache_key: str) -> bool:
        meta_path = self._cache_meta_path(cache_key)
        data_path = self._cache_path(cache_key)
        if not meta_path.exists() or not data_path.exists():
            return False
        with open(meta_path) as f:
            meta = json.load(f)
        fetched_at = datetime.fromisoformat(meta["fetched_at"])
        expiry = timedelta(hours=settings.CACHE_EXPIRY_HOURS)
        return datetime.utcnow() - fetched_at < expiry

    def load_cached(self, symbol: str = "NQ1!", exchange: str = "CME_MINI", timeframe: str = "5m") -> pd.DataFrame:
        """Load the best available cached data for a timeframe without any network call."""
        best_df = None
        for meta_path in self.cache_dir.glob("*.meta.json"):
            try:
                with open(meta_path) as f:
                    meta = json.load(f)
                # Prefer exact timeframe match; fall back to any data
                if meta.get("timeframe") and meta["timeframe"] != timeframe:
                    continue
                cache_key = meta_path.stem.replace(".meta", "")
                data_path = self._cache_path(cache_key)
                if not data_path.exists():
                    continue
                df = pd.read_parquet(data_path)
                if not df.empty:
                    if best_df is None or len(df) > len(best_df):
                        best_df = df
            except Exception:
                continue
        # Fall back: load any parquet file if no timeframe match
        if best_df is None:
            for meta_path in self.cache_dir.glob("*.meta.json"):
                try:
                    cache_key = meta_path.stem.replace(".meta", "")
                    data_path = self._cache_path(cache_key)
                    if not data_path.exists():
                        continue
                    df = pd.read_parquet(data_path)
                    if not df.empty:
                        best_df = df
                        break
                except Exception:
                    continue
        if best_df is not None:
            logger.info(f"Loaded {len(best_df)} cached bars for backtest ({timeframe})")
            return best_df
        raise ValueError(f"No cached data found for {timeframe}. Load the Live Analysis dashboard first.")

    def _save_cache(self, df: pd.DataFrame, cache_key: str, symbol: str = "", exchange: str = "", timeframe: str = "") -> None:
        df.to_parquet(self._cache_path(cache_key))
        with open(self._cache_meta_path(cache_key), "w") as f:
            json.dump({"fetched_at": datetime.utcnow().isoformat(), "symbol": symbol, "exchange": exchange, "timeframe": timeframe}, f)

    def _load_cache(self, cache_key: str) -> pd.DataFrame:
        return pd.read_parquet(self._cache_path(cache_key))

    def fetch(
        self,
        symbol: str = "NQ1!",
        exchange: str = "CME_MINI",
        timeframe: str = "5m",
        n_bars: int = 5000,
        force_refresh: bool = False,
    ) -> pd.DataFrame:
        """
        Fetch OHLCV data. Returns DataFrame with columns:
        datetime (index), open, high, low, close, volume
        """
        if timeframe not in TF_MAP:
            raise ValueError(f"Unsupported timeframe: {timeframe}. Use one of {list(TF_MAP.keys())}")

        cache_key = self._cache_key(symbol, exchange, timeframe, n_bars)

        if not force_refresh and self._is_cache_valid(cache_key):
            logger.debug(f"Cache hit for {symbol} {timeframe}")
            return self._load_cache(cache_key)

        logger.info(f"Fetching {n_bars} bars of {symbol} {timeframe} from TradingView...")
        try:
            tv = self._get_tv()
            df = tv.get_hist(
                symbol=symbol,
                exchange=exchange,
                interval=TF_MAP[timeframe],
                n_bars=n_bars,
            )
            if df is None or df.empty:
                raise ValueError(f"No data returned for {symbol} {timeframe}")

            df = self._normalize(df)
            self._save_cache(df, cache_key, symbol=symbol, exchange=exchange, timeframe=timeframe)
            logger.info(f"Fetched {len(df)} bars for {symbol} {timeframe}")
            return df

        except Exception as e:
            logger.error(f"Error fetching {symbol} {timeframe}: {e}")
            # Try to return stale cache if available
            if self._cache_path(cache_key).exists():
                logger.warning("Returning stale cache due to fetch error")
                return self._load_cache(cache_key)
            raise

    def fetch_range(
        self,
        symbol: str = "NQ1!",
        exchange: str = "CME_MINI",
        timeframe: str = "5m",
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        username: str = "",
        password: str = "",
    ) -> pd.DataFrame:
        """
        Fetch data for a specific date range (for backtesting).
        Calculates bars needed from the date range, capped at 20,000 (TV Premium limit).
        """
        # Temporarily override credentials if provided
        if username or password:
            self._username_override = username
            self._password_override = password
            self._tv = None  # force reconnect with new credentials

        bars_needed = self._estimate_bars(timeframe, date_from, date_to)
        bars_needed = max(bars_needed, 500)
        bars_needed = min(bars_needed, 20000)  # TV Premium cap
        df = self.fetch(symbol=symbol, exchange=exchange, timeframe=timeframe, n_bars=bars_needed, force_refresh=True)

        if username or password:
            self._username_override = ""
            self._password_override = ""

        if date_from:
            df = df[df.index >= pd.Timestamp(date_from, tz="UTC")]
        if date_to:
            df = df[df.index <= pd.Timestamp(date_to, tz="UTC")]

        return df

    def fetch_latest(
        self,
        symbol: str = "NQ1!",
        exchange: str = "CME_MINI",
        timeframe: str = "5m",
        n_bars: int = 500,
    ) -> pd.DataFrame:
        """
        Fetch the latest N bars with cache bypass for live data.
        Used by the live analysis engine polling loop.
        """
        return self.fetch(
            symbol=symbol,
            exchange=exchange,
            timeframe=timeframe,
            n_bars=n_bars,
            force_refresh=True,
        )

    @staticmethod
    def _normalize(df: pd.DataFrame) -> pd.DataFrame:
        """Normalize tvdatafeed output to our standard format."""
        df = df.copy()
        df.index.name = "datetime"

        # Ensure UTC timezone
        if df.index.tz is None:
            df.index = df.index.tz_localize("UTC")
        else:
            df.index = df.index.tz_convert("UTC")

        # Lowercase columns
        df.columns = [c.lower() for c in df.columns]

        # Keep only OHLCV
        cols = [c for c in ["open", "high", "low", "close", "volume"] if c in df.columns]
        df = df[cols]

        # Cast to float
        for col in cols:
            df[col] = pd.to_numeric(df[col], errors="coerce")

        df.dropna(subset=["open", "high", "low", "close"], inplace=True)
        df.sort_index(inplace=True)
        return df

    @staticmethod
    def _estimate_bars(timeframe: str, date_from: Optional[datetime], date_to: Optional[datetime]) -> int:
        """Estimate how many bars we need to cover the date range."""
        if date_from is None or date_to is None:
            return 5000

        delta = (date_to - date_from).total_seconds()
        bars_per_second = {
            "1m": 1 / 60,
            "5m": 1 / 300,
            "15m": 1 / 900,
            "1h": 1 / 3600,
            "4h": 1 / 14400,
            "1D": 1 / 86400,
            "1W": 1 / 604800,
        }
        rate = bars_per_second.get(timeframe, 1 / 300)
        estimated = int(delta * rate * 1.4)  # 40% buffer
        return max(estimated, 500)


# Module-level singleton
_fetcher: Optional[TVFetcher] = None


def get_fetcher() -> TVFetcher:
    global _fetcher
    if _fetcher is None:
        _fetcher = TVFetcher()
    return _fetcher


async def fetch_async(
    symbol: str = "NQ1!",
    exchange: str = "CME_MINI",
    timeframe: str = "5m",
    n_bars: int = 500,
    force_refresh: bool = False,
) -> pd.DataFrame:
    """Async wrapper — runs the blocking tvdatafeed call in a thread pool.
    Falls back to yfinance if TradingView fails (e.g. CAPTCHA / no credentials)."""
    loop = asyncio.get_event_loop()
    fetcher = get_fetcher()
    try:
        return await loop.run_in_executor(
            None,
            lambda: fetcher.fetch(symbol, exchange, timeframe, n_bars, force_refresh),
        )
    except Exception as tv_err:
        logger.warning(f"TradingView fetch failed ({tv_err}), falling back to yfinance")
        return await loop.run_in_executor(None, lambda: _yfinance_fallback(timeframe, n_bars))


def _yfinance_fallback(timeframe: str, n_bars: int) -> "pd.DataFrame":
    """Fetch recent NQ data from yfinance as a fallback for live analysis."""
    import yfinance as yf
    import pandas as pd

    YF_TF_MAP = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1h", "4h": "1h", "1D": "1d", "1W": "1wk"}
    interval = YF_TF_MAP.get(timeframe, "5m")
    # yfinance limits: 5m = 60 days, 1m = 7 days
    period = "60d" if interval in ("5m", "15m", "1h") else "7d"

    df = yf.download("NQ=F", period=period, interval=interval, progress=False, auto_adjust=True)
    if df.empty:
        raise ValueError("yfinance returned no data for NQ=F")
    df.columns = [c[0].lower() if isinstance(c, tuple) else c.lower() for c in df.columns]
    df.index = pd.to_datetime(df.index, utc=True)
    df.index.name = "datetime"
    df = df[["open", "high", "low", "close", "volume"]].dropna()
    # Return last n_bars rows
    return df.tail(n_bars)
