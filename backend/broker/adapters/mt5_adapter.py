"""
MT5Adapter — broker adapter for MetaTrader 5.

Requires: pip install MetaTrader5>=5.0.45
MT5 must be installed on the same Windows machine (or via Wine on macOS/Linux).
On macOS the MT5 package raises ImportError — the adapter handles this gracefully
so the rest of the application still starts.

Symbol mapping: SmartFlow "NQ" → MT5 broker-configurable (default "US100").
The broker may use a different symbol name (NQ100, USTEC, …); set
MT5_SYMBOL_NQ in the environment to override.
"""

from __future__ import annotations

import asyncio
import logging
import os
from datetime import datetime, timezone
from functools import partial
from typing import List, Optional

from broker.abstract_broker import (
    AbstractBroker, AccountInfo, OrderRequest, OrderResult,
    Position, PriceData, SymbolInfo,
)
from broker.symbol_map import resolve

logger = logging.getLogger(__name__)

# ── Try to import MetaTrader5 ─────────────────────────────────────────────────
try:
    import MetaTrader5 as _mt5
    _MT5_AVAILABLE = True
except ImportError:
    _mt5 = None  # type: ignore[assignment]
    _MT5_AVAILABLE = False
    logger.warning(
        "MetaTrader5 package not installed or not available on this platform. "
        "MT5Adapter will not function. Install with: pip install MetaTrader5"
    )

# MT5 order type constants (mirrored here so code is readable without the package)
_ORDER_TYPE_BUY        = 0
_ORDER_TYPE_SELL       = 1
_ORDER_TYPE_BUY_LIMIT  = 2
_ORDER_TYPE_SELL_LIMIT = 3
_ORDER_TYPE_BUY_STOP   = 4
_ORDER_TYPE_SELL_STOP  = 5

_TRADE_ACTION_DEAL     = 1   # market order
_TRADE_ACTION_PENDING  = 5   # pending order
_TRADE_ACTION_SLTP     = 6   # modify SL/TP

_ORDER_FILLING_IOC     = 1

_TRADE_RETCODE_DONE    = 10009


def _mt5_order_type(direction: str, order_type: str) -> int:
    """Map (direction, order_type) to MT5 ORDER_TYPE constant."""
    matrix = {
        ("buy",  "market"): _ORDER_TYPE_BUY,
        ("sell", "market"): _ORDER_TYPE_SELL,
        ("buy",  "limit"):  _ORDER_TYPE_BUY_LIMIT,
        ("sell", "limit"):  _ORDER_TYPE_SELL_LIMIT,
        ("buy",  "stop"):   _ORDER_TYPE_BUY_STOP,
        ("sell", "stop"):   _ORDER_TYPE_SELL_STOP,
    }
    key = (direction.lower(), order_type.lower())
    if key not in matrix:
        raise ValueError(f"Unsupported MT5 order combination: {key}")
    return matrix[key]


class MT5Adapter(AbstractBroker):
    """
    Implements AbstractBroker for MetaTrader 5.

    All blocking MT5 calls are run in a thread-pool executor so they
    do not block the FastAPI event loop.

    Args:
        login:      MT5 account number (int)
        password:   MT5 account password
        server:     Broker server name (e.g. "ICMarkets-Demo01")
        path:       Path to MetaEditor terminal64.exe (optional, auto-detected)
        paper_mode: If True, log orders but do not send to MT5.
    """

    broker_name = "mt5"

    def __init__(
        self,
        login: int,
        password: str,
        server: str,
        path: Optional[str] = None,
        paper_mode: bool = True,
    ) -> None:
        self.login      = login
        self.password   = password
        self.server     = server
        self.path       = path
        self.paper_mode = paper_mode
        self._connected = False
        self._loop      = asyncio.get_event_loop()

    # ── Async helper ───────────────────────────────────────────────────────────

    async def _run(self, func, *args, **kwargs):
        """Run a blocking MT5 call in the default thread-pool executor."""
        return await self._loop.run_in_executor(None, partial(func, *args, **kwargs))

    # ── Connection ─────────────────────────────────────────────────────────────

    async def connect(self) -> bool:
        if not _MT5_AVAILABLE:
            logger.error("[MT5] MetaTrader5 package not available.")
            return False
        try:
            kwargs: dict = {"login": self.login, "password": self.password, "server": self.server}
            if self.path:
                kwargs["path"] = self.path

            initialized = await self._run(_mt5.initialize, **kwargs)
            if not initialized:
                err = await self._run(_mt5.last_error)
                logger.error(f"[MT5] initialize() failed: {err}")
                return False

            self._connected = True
            info = await self._run(_mt5.account_info)
            logger.info(
                f"[MT5] Connected — account: {info.login if info else self.login} "
                f"server: {self.server} "
                f"{'PAPER' if self.paper_mode else 'LIVE'}"
            )
            return True

        except Exception as e:
            logger.error(f"[MT5] connect() exception: {e}")
            self._connected = False
            return False

    async def disconnect(self) -> None:
        if not _MT5_AVAILABLE:
            return
        try:
            await self._run(_mt5.shutdown)
        except Exception as e:
            logger.warning(f"[MT5] disconnect() error: {e}")
        finally:
            self._connected = False
            logger.info("[MT5] Disconnected.")

    @property
    def is_connected(self) -> bool:
        if not _MT5_AVAILABLE or not self._connected:
            return False
        try:
            return _mt5.terminal_info() is not None
        except Exception:
            return False

    # ── Account ────────────────────────────────────────────────────────────────

    async def get_account_info(self) -> AccountInfo:
        if not self.is_connected:
            return AccountInfo(balance=0, equity=0, margin=0, free_margin=0, currency="USD")
        try:
            info = await self._run(_mt5.account_info)
            if info is None:
                raise RuntimeError(await self._run(_mt5.last_error))
            return AccountInfo(
                balance=float(info.balance),
                equity=float(info.equity),
                margin=float(info.margin),
                free_margin=float(info.margin_free),
                currency=info.currency,
            )
        except Exception as e:
            logger.error(f"[MT5] get_account_info error: {e}")
            return AccountInfo(balance=0, equity=0, margin=0, free_margin=0, currency="USD")

    # ── Positions ──────────────────────────────────────────────────────────────

    async def get_positions(self) -> List[Position]:
        if not self.is_connected:
            return []
        try:
            raw = await self._run(_mt5.positions_get)
            if raw is None:
                return []
            positions = []
            for p in raw:
                positions.append(Position(
                    id=str(p.ticket),
                    symbol=p.symbol,
                    direction="long" if p.type == _ORDER_TYPE_BUY else "short",
                    quantity=float(p.volume),
                    entry_price=float(p.price_open),
                    current_price=float(p.price_current),
                    pnl=float(p.profit),
                    stop_loss=float(p.sl) if p.sl else None,
                    take_profit=float(p.tp) if p.tp else None,
                ))
            return positions
        except Exception as e:
            logger.error(f"[MT5] get_positions error: {e}")
            return []

    # ── Orders ─────────────────────────────────────────────────────────────────

    async def get_orders(self) -> List[OrderRequest]:
        if not self.is_connected:
            return []
        try:
            raw = await self._run(_mt5.orders_get)
            if raw is None:
                return []
            orders = []
            for o in raw:
                direction = "buy" if o.type in (_ORDER_TYPE_BUY, _ORDER_TYPE_BUY_LIMIT, _ORDER_TYPE_BUY_STOP) else "sell"
                otype = "market" if o.type in (_ORDER_TYPE_BUY, _ORDER_TYPE_SELL) else (
                    "limit" if o.type in (_ORDER_TYPE_BUY_LIMIT, _ORDER_TYPE_SELL_LIMIT) else "stop"
                )
                orders.append(OrderRequest(
                    symbol=o.symbol,
                    direction=direction,
                    order_type=otype,
                    quantity=float(o.volume_initial),
                    price=float(o.price_open),
                    stop_loss=float(o.sl) if o.sl else None,
                    take_profit=float(o.tp) if o.tp else None,
                    comment=f"ticket={o.ticket}",
                ))
            return orders
        except Exception as e:
            logger.error(f"[MT5] get_orders error: {e}")
            return []

    # ── Place order ────────────────────────────────────────────────────────────

    async def place_order(self, order: OrderRequest) -> OrderResult:
        """
        Place a market or pending order on MT5.

        In paper_mode=True: logs the order and returns a simulated success.
        In paper_mode=False: sends to MT5 terminal via order_send().

        Bracket orders (SL + TP1 + TP2):
        - SL and TP are attached to the main order.
        - TP2 requires a separate pending order placed after the first fill;
          that logic is handled by the caller (BrokerManager) if needed.
        """
        if self.paper_mode:
            logger.info(f"[MT5 PAPER] Simulated: {order}")
            return OrderResult(success=True, order_id="MT5-PAPER-001", filled_price=order.price)

        if not self.is_connected:
            return OrderResult(success=False, order_id=None, error_message="MT5 not connected")

        try:
            native_symbol = resolve(order.symbol, self.broker_name)

            # Get current price for market orders
            tick = await self._run(_mt5.symbol_info_tick, native_symbol)
            if tick is None:
                return OrderResult(
                    success=False, order_id=None,
                    error_message=f"No tick data for {native_symbol}",
                )

            is_buy = order.direction.lower() == "buy"
            price  = tick.ask if is_buy else tick.bid

            mt5_order_type = _mt5_order_type(order.direction, order.order_type)
            action = _TRADE_ACTION_DEAL if order.order_type == "market" else _TRADE_ACTION_PENDING
            if order.order_type != "market":
                price = order.price or price

            # Retrieve symbol info for volume step / digits
            sym_info = await self._run(_mt5.symbol_info, native_symbol)
            if sym_info is None:
                return OrderResult(
                    success=False, order_id=None,
                    error_message=f"Symbol info unavailable for {native_symbol}",
                )

            # Round volume to broker step
            volume_step = sym_info.volume_step
            volume = round(round(order.quantity / volume_step) * volume_step, 8)
            volume = max(volume, sym_info.volume_min)

            request = {
                "action":        action,
                "symbol":        native_symbol,
                "volume":        volume,
                "type":          mt5_order_type,
                "price":         price,
                "sl":            order.stop_loss or 0.0,
                "tp":            order.take_profit or 0.0,
                "deviation":     20,          # max price deviation in points
                "magic":         20250001,    # SmartFlow magic number
                "comment":       order.comment or "SmartFlow AI",
                "type_time":     0,           # ORDER_TIME_GTC
                "type_filling":  _ORDER_FILLING_IOC,
            }

            result = await self._run(_mt5.order_send, request)

            if result is None:
                err = await self._run(_mt5.last_error)
                return OrderResult(success=False, order_id=None, error_message=str(err))

            if result.retcode != _TRADE_RETCODE_DONE:
                return OrderResult(
                    success=False,
                    order_id=None,
                    error_message=f"MT5 retcode {result.retcode}: {result.comment}",
                )

            logger.info(
                f"[MT5] Order placed — ticket={result.order} "
                f"{order.direction.upper()} {volume} {native_symbol} @ {result.price}"
            )
            return OrderResult(
                success=True,
                order_id=str(result.order),
                filled_price=float(result.price),
            )

        except Exception as e:
            logger.error(f"[MT5] place_order exception: {e}")
            return OrderResult(success=False, order_id=None, error_message=str(e))

    # ── Cancel order ───────────────────────────────────────────────────────────

    async def cancel_order(self, order_id: str) -> bool:
        if not self.is_connected:
            return False
        try:
            request = {
                "action": 8,           # TRADE_ACTION_REMOVE
                "order":  int(order_id),
            }
            result = await self._run(_mt5.order_send, request)
            if result and result.retcode == _TRADE_RETCODE_DONE:
                logger.info(f"[MT5] Cancelled order {order_id}")
                return True
            logger.warning(f"[MT5] cancel_order failed: {result}")
            return False
        except Exception as e:
            logger.error(f"[MT5] cancel_order exception: {e}")
            return False

    # ── Modify SL/TP ──────────────────────────────────────────────────────────

    async def modify_order(
        self,
        order_id: str,
        sl: Optional[float] = None,
        tp: Optional[float] = None,
    ) -> bool:
        """
        Modify SL and/or TP on an open position identified by ticket.
        MT5 uses TRADE_ACTION_SLTP for positions and TRADE_ACTION_MODIFY for pending orders.
        """
        if not self.is_connected:
            return False
        try:
            ticket = int(order_id)

            # Check if it is an open position first
            positions = await self._run(_mt5.positions_get, ticket=ticket)
            if positions:
                pos = positions[0]
                request = {
                    "action":   _TRADE_ACTION_SLTP,
                    "symbol":   pos.symbol,
                    "position": ticket,
                    "sl":       sl if sl is not None else pos.sl,
                    "tp":       tp if tp is not None else pos.tp,
                }
            else:
                # Pending order
                orders = await self._run(_mt5.orders_get, ticket=ticket)
                if not orders:
                    logger.warning(f"[MT5] modify_order: ticket {ticket} not found")
                    return False
                o = orders[0]
                request = {
                    "action": 6,     # TRADE_ACTION_MODIFY
                    "order":  ticket,
                    "price":  o.price_open,
                    "sl":     sl if sl is not None else o.sl,
                    "tp":     tp if tp is not None else o.tp,
                }

            result = await self._run(_mt5.order_send, request)
            if result and result.retcode == _TRADE_RETCODE_DONE:
                logger.info(f"[MT5] Modified ticket {ticket} — SL={sl} TP={tp}")
                return True
            logger.warning(f"[MT5] modify_order failed: {result}")
            return False

        except Exception as e:
            logger.error(f"[MT5] modify_order exception: {e}")
            return False

    # ── Symbol info ────────────────────────────────────────────────────────────

    async def get_symbol_info(self, symbol: str) -> SymbolInfo:
        try:
            native = resolve(symbol, self.broker_name)
        except ValueError:
            native = symbol

        if not self.is_connected:
            return SymbolInfo(symbol=native, min_quantity=0.01, tick_size=0.01,
                              contract_size=1, margin_required=0)
        try:
            info = await self._run(_mt5.symbol_info, native)
            if info is None:
                raise RuntimeError(f"Symbol {native} not found in MT5")
            return SymbolInfo(
                symbol=native,
                min_quantity=float(info.volume_min),
                tick_size=float(info.point),
                contract_size=float(info.trade_contract_size),
                margin_required=float(info.margin_initial),
            )
        except Exception as e:
            logger.error(f"[MT5] get_symbol_info error: {e}")
            return SymbolInfo(symbol=native, min_quantity=0.01, tick_size=0.01,
                              contract_size=1, margin_required=0)

    # ── Current price ──────────────────────────────────────────────────────────

    async def get_current_price(self, symbol: str) -> PriceData:
        try:
            native = resolve(symbol, self.broker_name)
        except ValueError:
            native = symbol

        if not self.is_connected:
            raise RuntimeError("MT5 not connected")
        try:
            tick = await self._run(_mt5.symbol_info_tick, native)
            if tick is None:
                raise RuntimeError(f"No tick data for {native}")
            return PriceData(
                symbol=symbol,
                bid=float(tick.bid),
                ask=float(tick.ask),
                timestamp=datetime.fromtimestamp(tick.time, tz=timezone.utc),
            )
        except Exception as e:
            logger.error(f"[MT5] get_current_price error: {e}")
            raise

    # ── Status ─────────────────────────────────────────────────────────────────

    def get_status(self) -> dict:
        base = super().get_status()
        if _MT5_AVAILABLE and self._connected:
            try:
                info = _mt5.account_info()
                if info:
                    base["account"]  = info.login
                    base["server"]   = info.server
                    base["balance"]  = info.balance
                    base["equity"]   = info.equity
                    base["currency"] = info.currency
            except Exception:
                pass
        base["mt5_available"] = _MT5_AVAILABLE
        return base
