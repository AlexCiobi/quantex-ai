"""Data layer for the backtesting engine — cached OHLCV fetching via tvdatafeed + PostgreSQL."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

import pandas as pd
from sqlalchemy import select, func, and_, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from tvDatafeed import TvDatafeed, Interval

from config import settings
from models.ohlcv_cache import OhlcvCacheModel

logger = logging.getLogger(__name__)

INTERVAL_MAP: dict[str, Interval] = {
    "5m": Interval.in_5_minute,
    "15m": Interval.in_15_minute,
    "1H": Interval.in_1_hour,
    "4H": Interval.in_4_hour,
    "D": Interval.in_daily,
}

# Minutes per candle for n_bars calculation
_MINUTES_PER_CANDLE: dict[str, int] = {
    "5m": 5,
    "15m": 15,
    "1H": 60,
    "4H": 240,
    "D": 1440,
}

# Staleness thresholds
_STALENESS: dict[str, timedelta] = {
    "5m": timedelta(hours=1),
    "15m": timedelta(hours=1),
    "1H": timedelta(hours=24),
    "4H": timedelta(hours=24),
    "D": timedelta(hours=24),
}

# Max days per timeframe given 5000-bar hard limit
MAX_DAYS: dict[str, int] = {
    "5m": 45,
    "15m": 90,
    "1H": 365,
    "4H": 730,
    "D": 3650,
}

MAX_BARS = 5000


class BacktestDataService:
    """Async service that fetches OHLCV data with a PostgreSQL cache layer."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        start_date: datetime,
        end_date: datetime,
    ) -> pd.DataFrame:
        """Return OHLCV data, serving from cache when fresh enough."""
        staleness = _STALENESS[timeframe]
        freshness_cutoff = datetime.utcnow() - staleness

        # Check cache: count rows in range that are still fresh
        count_q = select(func.count()).where(
            and_(
                OhlcvCacheModel.symbol == symbol,
                OhlcvCacheModel.timeframe == timeframe,
                OhlcvCacheModel.timestamp >= start_date,
                OhlcvCacheModel.timestamp <= end_date,
                OhlcvCacheModel.fetched_at >= freshness_cutoff,
            )
        )
        result = await self._session.execute(count_q)
        cached_count = result.scalar_one()

        if cached_count > 0:
            logger.info(
                "Cache hit for %s/%s (%s–%s): %d fresh rows",
                symbol, timeframe, start_date, end_date, cached_count,
            )
            return await self._read_cache(symbol, timeframe, start_date, end_date)

        # Cache miss or stale — fetch from tvdatafeed
        logger.info(
            "Cache miss/stale for %s/%s (%s–%s), fetching from tvdatafeed",
            symbol, timeframe, start_date, end_date,
        )
        df = await self._fetch_from_tvdatafeed(symbol, timeframe, start_date, end_date)
        await self._upsert_cache(symbol, timeframe, df)
        return df

    async def _read_cache(
        self,
        symbol: str,
        timeframe: str,
        start_date: datetime,
        end_date: datetime,
    ) -> pd.DataFrame:
        """Read cached rows and return as DataFrame."""
        q = (
            select(
                OhlcvCacheModel.timestamp,
                OhlcvCacheModel.open,
                OhlcvCacheModel.high,
                OhlcvCacheModel.low,
                OhlcvCacheModel.close,
                OhlcvCacheModel.volume,
            )
            .where(
                and_(
                    OhlcvCacheModel.symbol == symbol,
                    OhlcvCacheModel.timeframe == timeframe,
                    OhlcvCacheModel.timestamp >= start_date,
                    OhlcvCacheModel.timestamp <= end_date,
                )
            )
            .order_by(OhlcvCacheModel.timestamp.asc())
        )
        result = await self._session.execute(q)
        rows = result.all()
        df = pd.DataFrame(rows, columns=["timestamp", "open", "high", "low", "close", "volume"])
        for col in ("open", "high", "low", "close"):
            df[col] = df[col].astype(float)
        return df

    async def _fetch_from_tvdatafeed(
        self,
        symbol: str,
        timeframe: str,
        start_date: datetime,
        end_date: datetime,
    ) -> pd.DataFrame:
        """Fetch OHLCV from tvdatafeed. Runs the sync tvdatafeed call in a thread."""
        if timeframe not in INTERVAL_MAP:
            raise ValueError(f"Unsupported timeframe: {timeframe}")

        minutes_per_candle = _MINUTES_PER_CANDLE[timeframe]
        total_minutes = (end_date - start_date).total_seconds() / 60
        n_bars = int((total_minutes / minutes_per_candle) * 1.1)  # 10% buffer

        if n_bars > MAX_BARS:
            max_days = MAX_DAYS[timeframe]
            raise ValueError(
                f"Date range too large for {timeframe}. "
                f"Max range for this timeframe is {max_days} days."
            )

        interval = INTERVAL_MAP[timeframe]

        logger.info(
            "Fetching %d bars of %s/%s from tvdatafeed",
            n_bars, symbol, timeframe,
        )

        import asyncio
        loop = asyncio.get_event_loop()
        df = await loop.run_in_executor(
            None,
            self._sync_fetch_tv,
            symbol, interval, n_bars,
        )

        # Normalize column names and filter to requested range
        df = df.reset_index()
        df.columns = [c.lower() for c in df.columns]

        rename_map = {"datetime": "timestamp"}
        if "datetime" in df.columns:
            df = df.rename(columns=rename_map)

        df = df[["timestamp", "open", "high", "low", "close", "volume"]]
        df["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
        df = df[(df["timestamp"] >= pd.Timestamp(start_date, tz="UTC"))
                & (df["timestamp"] <= pd.Timestamp(end_date, tz="UTC"))]
        df = df.sort_values("timestamp").reset_index(drop=True)
        return df

    @staticmethod
    def _sync_fetch_tv(symbol: str, interval: Interval, n_bars: int) -> pd.DataFrame:
        """Synchronous tvdatafeed call (run in executor)."""
        tv = TvDatafeed(
            username=settings.TV_USERNAME or None,
            password=settings.TV_PASSWORD or None,
        )
        df = tv.get_hist(
            symbol=symbol,
            exchange="CME",
            interval=interval,
            n_bars=n_bars,
        )
        if df is None or df.empty:
            raise RuntimeError(f"tvdatafeed returned no data for {symbol}")
        return df

    async def _upsert_cache(
        self, symbol: str, timeframe: str, df: pd.DataFrame
    ) -> None:
        """Upsert fetched rows into ohlcv_cache using ON CONFLICT."""
        if df.empty:
            return

        rows = [
            {
                "symbol": symbol,
                "timeframe": timeframe,
                "timestamp": row.timestamp,
                "open": float(row.open),
                "high": float(row.high),
                "low": float(row.low),
                "close": float(row.close),
                "volume": int(row.volume) if pd.notna(row.volume) else None,
            }
            for row in df.itertuples(index=False)
        ]

        stmt = pg_insert(OhlcvCacheModel).values(rows)
        stmt = stmt.on_conflict_do_update(
            constraint="uq_ohlcv_symbol_tf_ts",
            set_={
                "open": stmt.excluded.open,
                "high": stmt.excluded.high,
                "low": stmt.excluded.low,
                "close": stmt.excluded.close,
                "volume": stmt.excluded.volume,
                "fetched_at": func.now(),
            },
        )
        await self._session.execute(stmt)
        await self._session.commit()
        logger.info("Upserted %d rows into ohlcv_cache for %s/%s", len(rows), symbol, timeframe)

    async def get_available_range(self, symbol: str, timeframe: str) -> dict[str, Any]:
        """Return earliest/latest timestamps and total candle count in cache."""
        q = select(
            func.min(OhlcvCacheModel.timestamp),
            func.max(OhlcvCacheModel.timestamp),
            func.count(),
        ).where(
            and_(
                OhlcvCacheModel.symbol == symbol,
                OhlcvCacheModel.timeframe == timeframe,
            )
        )
        result = await self._session.execute(q)
        row = result.one()
        return {
            "earliest": row[0],
            "latest": row[1],
            "total_candles": row[2],
        }
