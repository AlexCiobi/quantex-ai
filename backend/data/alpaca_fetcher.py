"""
Alpaca Markets historical data fetcher.

Supports NQ futures (continuous contract @NQ) via Alpaca's v1beta3 futures API.
Free paper-trading account provides full historical data access.

API docs: https://docs.alpaca.markets/reference/stockbars
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import pandas as pd
import requests

logger = logging.getLogger(__name__)

ALPACA_DATA_BASE = "https://data.alpaca.markets"

# Alpaca timeframe string mapping
TF_MAP = {
    "1m":  "1Min",
    "5m":  "5Min",
    "15m": "15Min",
    "1h":  "1Hour",
    "4h":  "4Hour",
    "1D":  "1Day",
    "1W":  "1Week",
}

# NQ continuous futures symbols to try in order
NQ_FUTURES_SYMBOLS = ["@NQ", "@NQCON", "NQUSDT"]


def _headers(api_key: str, api_secret: str) -> dict:
    return {
        "APCA-API-KEY-ID": api_key,
        "APCA-API-SECRET-KEY": api_secret,
        "Accept": "application/json",
    }


def _bars_to_df(bars: list) -> pd.DataFrame:
    """Convert Alpaca bar list to OHLCV DataFrame indexed by UTC datetime."""
    if not bars:
        return pd.DataFrame()
    df = pd.DataFrame(bars)
    df["datetime"] = pd.to_datetime(df["t"], utc=True)
    df = df.set_index("datetime").sort_index()
    df = df.rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
    cols = [c for c in ["open", "high", "low", "close", "volume"] if c in df.columns]
    return df[cols].dropna()


def fetch_futures_bars(
    api_key: str,
    api_secret: str,
    symbol: str,
    timeframe: str,
    start: datetime,
    end: datetime,
) -> pd.DataFrame:
    """
    Fetch historical bars from Alpaca futures API with automatic pagination.
    Returns empty DataFrame if symbol/endpoint is unavailable.
    """
    tf = TF_MAP.get(timeframe, "5Min")
    url = f"{ALPACA_DATA_BASE}/v1beta3/futures/bars"
    params = {
        "symbols": symbol,
        "timeframe": tf,
        "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "end": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "limit": 10000,
        "sort": "asc",
    }
    hdrs = _headers(api_key, api_secret)
    all_bars = []

    while True:
        try:
            resp = requests.get(url, headers=hdrs, params=params, timeout=30)
        except requests.RequestException as e:
            logger.error(f"Alpaca request error: {e}")
            break

        if resp.status_code == 404:
            logger.info(f"Alpaca futures symbol {symbol} not found (404)")
            return pd.DataFrame()
        if resp.status_code == 403:
            logger.warning("Alpaca futures API: access denied (403) — subscription may not include futures")
            return pd.DataFrame()
        if resp.status_code != 200:
            logger.warning(f"Alpaca API error {resp.status_code}: {resp.text[:200]}")
            return pd.DataFrame()

        data = resp.json()
        bars = data.get("bars", {}).get(symbol, [])
        all_bars.extend(bars)

        next_token = data.get("next_page_token")
        if not next_token:
            break
        params["page_token"] = next_token
        params.pop("start", None)  # pagination token supersedes start

    logger.info(f"Alpaca fetched {len(all_bars)} bars for {symbol} {timeframe}")
    return _bars_to_df(all_bars)


def fetch_nq_bars(
    api_key: str,
    api_secret: str,
    timeframe: str,
    start: datetime,
    end: datetime,
) -> pd.DataFrame:
    """
    Fetch NQ continuous futures bars from Alpaca.
    Tries multiple symbol formats and falls back gracefully.
    Returns (DataFrame, symbol_used) or (empty_df, None).
    """
    for sym in NQ_FUTURES_SYMBOLS:
        df = fetch_futures_bars(api_key, api_secret, sym, timeframe, start, end)
        if not df.empty:
            logger.info(f"Alpaca NQ data fetched using symbol '{sym}'")
            return df, sym
    return pd.DataFrame(), None


def test_connection(api_key: str, api_secret: str) -> dict:
    """
    Test Alpaca credentials and data access.
    Returns {"ok": bool, "futures": bool, "message": str}
    """
    # First check credentials via the broker API
    try:
        resp = requests.get(
            "https://broker-api.alpaca.markets/v1/accounts",
            headers=_headers(api_key, api_secret),
            timeout=10,
        )
        # 401 = bad keys, anything else = keys work at least partially
        if resp.status_code == 401:
            return {"ok": False, "futures": False, "message": "Invalid API key or secret."}
    except requests.RequestException:
        pass

    # Try to fetch a small sample of NQ futures data
    end = datetime.now(tz=timezone.utc)
    start = end - timedelta(days=5)
    df, sym = fetch_nq_bars(api_key, api_secret, "1h", start, end)

    if not df.empty:
        return {
            "ok": True,
            "futures": True,
            "symbol": sym,
            "message": f"Connected. NQ futures data available ({sym}). {len(df)} bars in last 5 days.",
        }

    # Keys might work but futures access denied — try account endpoint differently
    try:
        resp = requests.get(
            "https://paper-api.alpaca.markets/v2/account",
            headers=_headers(api_key, api_secret),
            timeout=10,
        )
        if resp.status_code == 200:
            return {
                "ok": True,
                "futures": False,
                "message": (
                    "Credentials valid but NQ futures data not available on this plan. "
                    "Enable 'Futures' in your Alpaca account dashboard, or use a live/paper account "
                    "with futures data access."
                ),
            }
    except requests.RequestException:
        pass

    return {
        "ok": False,
        "futures": False,
        "message": "Could not verify credentials. Check your API key and secret.",
    }
