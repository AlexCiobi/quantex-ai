"""
AbstractBroker — base class for all broker adapters.

Every broker adapter (IBKR, MT5, Tradovate, Binance, …) must subclass
AbstractBroker and implement every abstract method.  No method may raise —
all errors must be surfaced via OrderResult.success=False or empty lists.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional

logger = logging.getLogger(__name__)


# ── Shared dataclasses ────────────────────────────────────────────────────────

@dataclass
class OrderRequest:
    """Broker-agnostic order specification."""
    symbol: str                          # SmartFlow internal symbol (e.g. "NQ", "BTC")
    direction: str                       # "buy" | "sell"
    order_type: str                      # "market" | "limit" | "stop"
    quantity: float
    price: Optional[float] = None        # required for limit / stop orders
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    take_profit_2: Optional[float] = None
    comment: Optional[str] = None


@dataclass
class OrderResult:
    """Returned by every order operation — never raises."""
    success: bool
    order_id: Optional[str]
    error_message: Optional[str] = None
    filled_price: Optional[float] = None


@dataclass
class Position:
    id: str
    symbol: str                          # broker-native symbol
    direction: str                       # "long" | "short"
    quantity: float
    entry_price: float
    current_price: float
    pnl: float
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None


@dataclass
class AccountInfo:
    balance: float
    equity: float
    margin: float
    free_margin: float
    currency: str


@dataclass
class SymbolInfo:
    symbol: str
    min_quantity: float
    tick_size: float
    contract_size: float
    margin_required: float


@dataclass
class PriceData:
    symbol: str
    bid: float
    ask: float
    timestamp: datetime

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2


# ── Abstract base ─────────────────────────────────────────────────────────────

class AbstractBroker(ABC):
    """
    Base class for all broker adapters.

    Subclasses must:
    - Implement all abstract methods.
    - Never raise from any public method — return OrderResult(success=False, …) instead.
    - Translate SmartFlow internal symbols to broker-native symbols via symbol_map.
    """

    # Subclasses should set these in __init__
    broker_name: str = "unknown"
    paper_mode: bool = True

    # ── Connection ─────────────────────────────────────────────────────────────

    @abstractmethod
    async def connect(self) -> bool:
        """Establish connection to the broker. Returns True on success."""
        ...

    @abstractmethod
    async def disconnect(self) -> None:
        """Cleanly close the connection."""
        ...

    @property
    @abstractmethod
    def is_connected(self) -> bool:
        """True if the broker is currently connected and usable."""
        ...

    # ── Account ────────────────────────────────────────────────────────────────

    @abstractmethod
    async def get_account_info(self) -> AccountInfo:
        """Return current account balance, equity, margin."""
        ...

    # ── Positions & Orders ─────────────────────────────────────────────────────

    @abstractmethod
    async def get_positions(self) -> List[Position]:
        """Return all currently open positions."""
        ...

    @abstractmethod
    async def get_orders(self) -> List[OrderRequest]:
        """Return all pending (unfilled) orders."""
        ...

    @abstractmethod
    async def place_order(self, order: OrderRequest) -> OrderResult:
        """
        Place an order.  In paper_mode, simulate without sending to the broker.
        Returns OrderResult with filled_price if immediately filled.
        """
        ...

    @abstractmethod
    async def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending order. Returns True if successfully cancelled."""
        ...

    @abstractmethod
    async def modify_order(
        self,
        order_id: str,
        sl: Optional[float] = None,
        tp: Optional[float] = None,
    ) -> bool:
        """Modify SL / TP of an existing order or position."""
        ...

    # ── Market Data ────────────────────────────────────────────────────────────

    @abstractmethod
    async def get_symbol_info(self, symbol: str) -> SymbolInfo:
        """Return contract / symbol specification (lot size, tick, margin)."""
        ...

    @abstractmethod
    async def get_current_price(self, symbol: str) -> PriceData:
        """Return current bid/ask for a symbol."""
        ...

    # ── Status helper (concrete, not abstract) ─────────────────────────────────

    def get_status(self) -> dict:
        """Return a serialisable status dict for the API."""
        return {
            "broker": self.broker_name,
            "connected": self.is_connected,
            "paper_mode": self.paper_mode,
        }
