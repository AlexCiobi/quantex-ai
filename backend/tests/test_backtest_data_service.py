"""Unit tests for BacktestDataService."""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest

from services.backtest_data_service import BacktestDataService


def _make_sample_df(n: int = 5) -> pd.DataFrame:
    """Create a small OHLCV DataFrame for testing."""
    base = datetime(2026, 1, 1)
    return pd.DataFrame({
        "timestamp": [base + timedelta(minutes=5 * i) for i in range(n)],
        "open": [100.0 + i for i in range(n)],
        "high": [101.0 + i for i in range(n)],
        "low": [99.0 + i for i in range(n)],
        "close": [100.5 + i for i in range(n)],
        "volume": [1000 + i for i in range(n)],
    })


@pytest.mark.asyncio
async def test_cache_hit():
    """When cache has fresh data, tvdatafeed should NOT be called."""
    session = AsyncMock()

    # Mock count query returning >0 (cache hit)
    count_result = MagicMock()
    count_result.scalar_one.return_value = 10

    # Mock read query returning rows
    sample = _make_sample_df()
    rows = [tuple(row) for row in sample.values]
    read_result = MagicMock()
    read_result.all.return_value = rows

    session.execute = AsyncMock(side_effect=[count_result, read_result])

    svc = BacktestDataService(session)

    with patch.object(svc, "_fetch_from_tvdatafeed", new_callable=AsyncMock) as mock_fetch:
        df = await svc.get_ohlcv(
            symbol="NQ1!",
            timeframe="5m",
            start_date=datetime(2026, 1, 1),
            end_date=datetime(2026, 1, 2),
        )
        mock_fetch.assert_not_called()

    assert not df.empty
    assert list(df.columns) == ["timestamp", "open", "high", "low", "close", "volume"]


@pytest.mark.asyncio
async def test_cache_miss():
    """When cache is empty, tvdatafeed IS called and data is upserted."""
    session = AsyncMock()

    # Mock count query returning 0 (cache miss)
    count_result = MagicMock()
    count_result.scalar_one.return_value = 0
    session.execute = AsyncMock(return_value=count_result)
    session.commit = AsyncMock()

    sample = _make_sample_df()

    svc = BacktestDataService(session)

    with patch.object(
        svc, "_fetch_from_tvdatafeed", new_callable=AsyncMock, return_value=sample
    ) as mock_fetch:
        df = await svc.get_ohlcv(
            symbol="NQ1!",
            timeframe="5m",
            start_date=datetime(2026, 1, 1),
            end_date=datetime(2026, 1, 2),
        )
        mock_fetch.assert_called_once_with(
            "NQ1!", "5m", datetime(2026, 1, 1), datetime(2026, 1, 2)
        )

    assert len(df) == len(sample)
    # Upsert should have triggered an execute + commit
    assert session.execute.call_count >= 2  # count query + upsert
    session.commit.assert_called()


@pytest.mark.asyncio
async def test_range_too_large():
    """ValueError raised when 5m date range exceeds 45 days."""
    session = AsyncMock()

    # Mock count returning 0 so it attempts to fetch
    count_result = MagicMock()
    count_result.scalar_one.return_value = 0
    session.execute = AsyncMock(return_value=count_result)

    svc = BacktestDataService(session)

    with pytest.raises(ValueError, match="Date range too large for 5m"):
        await svc.get_ohlcv(
            symbol="NQ1!",
            timeframe="5m",
            start_date=datetime(2026, 1, 1),
            end_date=datetime(2026, 4, 1),  # 90 days — exceeds 45-day limit
        )
