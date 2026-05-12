"""
Symbol mapping: SmartFlow internal symbol → broker-native symbol.

SmartFlow uses short canonical names everywhere (NQ, ES, BTC, ETH, …).
Each broker adapter calls `resolve(symbol, broker)` before sending orders
or requesting quotes so broker-specific naming is never scattered in business logic.
"""

from typing import Dict

# fmt: off
_MAP: Dict[str, Dict[str, str]] = {
    # ── Futures ───────────────────────────────────────────────────────────────
    "NQ": {
        "ibkr":      "NQ1!",        # front-month via TWS symbol
        "mt5":       "US100",        # most MT5 brokers use US100 or NQ100
        "tradovate": "NQM5",         # front-month, auto-roll not handled here
        "binance":   "",             # not available
        "alpaca":    "",             # futures not supported
    },
    "ES": {
        "ibkr":      "ES1!",
        "mt5":       "US500",
        "tradovate": "ESM5",
        "binance":   "",
        "alpaca":    "",
    },
    # ── Forex ─────────────────────────────────────────────────────────────────
    "EURUSD": {
        "ibkr":      "EURUSD",
        "mt5":       "EURUSD",
        "tradovate": "",
        "binance":   "",
        "alpaca":    "EUR/USD",
    },
    "GBPUSD": {
        "ibkr":      "GBPUSD",
        "mt5":       "GBPUSD",
        "tradovate": "",
        "binance":   "",
        "alpaca":    "GBP/USD",
    },
    "USDJPY": {
        "ibkr":      "USDJPY",
        "mt5":       "USDJPY",
        "tradovate": "",
        "binance":   "",
        "alpaca":    "USD/JPY",
    },
    "AUDUSD": {
        "ibkr":      "AUDUSD",
        "mt5":       "AUDUSD",
        "tradovate": "",
        "binance":   "",
        "alpaca":    "AUD/USD",
    },
    "USDCAD": {
        "ibkr":      "USDCAD",
        "mt5":       "USDCAD",
        "tradovate": "",
        "binance":   "",
        "alpaca":    "USD/CAD",
    },
    # ── Crypto ────────────────────────────────────────────────────────────────
    "BTC": {
        "ibkr":      "BTC",
        "mt5":       "BTCUSD",
        "tradovate": "",
        "binance":   "BTCUSDT",
        "alpaca":    "BTC/USD",
    },
    "ETH": {
        "ibkr":      "ETH",
        "mt5":       "ETHUSD",
        "tradovate": "",
        "binance":   "ETHUSDT",
        "alpaca":    "ETH/USD",
    },
    "SOL": {
        "ibkr":      "",
        "mt5":       "SOLUSD",
        "tradovate": "",
        "binance":   "SOLUSDT",
        "alpaca":    "SOL/USD",
    },
}
# fmt: on


def resolve(symbol: str, broker: str) -> str:
    """
    Return the broker-native symbol for a SmartFlow canonical symbol.

    Raises ValueError if the symbol is unknown or not supported by the broker.
    """
    symbol = symbol.upper()
    broker = broker.lower()

    if symbol not in _MAP:
        raise ValueError(f"Unknown SmartFlow symbol: '{symbol}'")

    broker_map = _MAP[symbol]
    if broker not in broker_map:
        raise ValueError(f"Unknown broker: '{broker}'")

    native = broker_map[broker]
    if not native:
        raise ValueError(f"Symbol '{symbol}' is not supported on broker '{broker}'")

    return native


def reverse(native_symbol: str, broker: str) -> str:
    """
    Return the SmartFlow canonical symbol given a broker-native symbol.
    Returns the native symbol unchanged if no mapping found (graceful fallback).
    """
    broker = broker.lower()
    for canonical, broker_map in _MAP.items():
        if broker_map.get(broker, "").upper() == native_symbol.upper():
            return canonical
    return native_symbol


def supported_symbols(broker: str) -> list:
    """Return all SmartFlow canonical symbols supported by the given broker."""
    broker = broker.lower()
    return [sym for sym, bmap in _MAP.items() if bmap.get(broker)]
