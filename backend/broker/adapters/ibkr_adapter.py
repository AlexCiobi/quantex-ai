"""
IBKRAdapter — wraps the existing ibkr_connector / order_manager / position_tracker
into the AbstractBroker interface.

The three legacy modules are NOT modified.  This adapter is a thin translation
layer so the rest of the system only ever talks to AbstractBroker.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import List, Optional

from broker.abstract_broker import (
    AbstractBroker, AccountInfo, OrderRequest, OrderResult,
    Position, PriceData, SymbolInfo,
)
from broker.symbol_map import resolve
# Legacy modules — untouched
from broker.ibkr_connector import get_connector
from broker import order_manager as _om
from broker import position_tracker as _pt
from config import settings

logger = logging.getLogger(__name__)


class IBKRAdapter(AbstractBroker):
    """
    Implements AbstractBroker using the existing ib_insync-based IBKR modules.

    Paper mode is driven by settings.IBKR_PAPER_MODE (can be overridden in __init__).
    """

    broker_name = "ibkr"

    def __init__(self, paper_mode: Optional[bool] = None) -> None:
        self.paper_mode = paper_mode if paper_mode is not None else settings.IBKR_PAPER_MODE
        self._connector = get_connector()

    # ── Connection ─────────────────────────────────────────────────────────────

    async def connect(self) -> bool:
        return await self._connector.connect(paper=self.paper_mode)

    async def disconnect(self) -> None:
        await self._connector.disconnect()

    @property
    def is_connected(self) -> bool:
        return self._connector.is_connected

    # ── Account ────────────────────────────────────────────────────────────────

    async def get_account_info(self) -> AccountInfo:
        if not self.is_connected:
            return AccountInfo(balance=0, equity=0, margin=0, free_margin=0, currency="USD")
        try:
            pnl = await _pt.get_account_pnl()
            equity    = float(pnl.get("NetLiquidation", 0))
            cash      = float(pnl.get("TotalCashValue", 0))
            # IBKR doesn't return margin/free_margin in the same call;
            # use account summary for those values
            summary   = await self._connector.get_account_summary()
            margin     = float(summary.get("MaintMarginReq", 0))
            free_margin = float(summary.get("AvailableFunds", 0))
            return AccountInfo(
                balance=cash,
                equity=equity,
                margin=margin,
                free_margin=free_margin,
                currency="USD",
            )
        except Exception as e:
            logger.error(f"[IBKR] get_account_info error: {e}")
            return AccountInfo(balance=0, equity=0, margin=0, free_margin=0, currency="USD")

    # ── Positions & Orders ─────────────────────────────────────────────────────

    async def get_positions(self) -> List[Position]:
        raw = await _pt.get_positions()
        positions = []
        for p in raw:
            positions.append(Position(
                id=str(p.get("symbol", "")) + "_ibkr",
                symbol=p.get("symbol", ""),
                direction="long" if p.get("direction") == "LONG" else "short",
                quantity=abs(float(p.get("quantity", 0))),
                entry_price=float(p.get("avg_cost", 0)),
                current_price=float(p.get("market_price") or p.get("avg_cost", 0)),
                pnl=float(p.get("unrealized_pnl_usd") or 0),
            ))
        return positions

    async def get_orders(self) -> List[OrderRequest]:
        raw = await _om.get_open_orders()
        orders = []
        for o in raw:
            orders.append(OrderRequest(
                symbol="NQ",   # IBKR adapter only tracks NQ for now
                direction="buy" if o.get("action") == "BUY" else "sell",
                order_type=o.get("order_type", "limit").lower(),
                quantity=float(o.get("quantity", 0)),
                price=o.get("lmt_price"),
                comment=f"order_id={o.get('order_id')}",
            ))
        return orders

    async def place_order(self, order: OrderRequest) -> OrderResult:
        if self.paper_mode:
            logger.info(f"[IBKR PAPER] Simulated order: {order}")
            return OrderResult(success=True, order_id="PAPER-0001", filled_price=order.price)

        # Build a minimal TradeSignal-compatible object that order_manager expects
        class _SignalProxy:
            def __init__(self, o: OrderRequest) -> None:
                self.direction        = o.direction.upper()
                self.entry_price      = o.price or 0.0
                self.stop_loss        = o.stop_loss or 0.0
                self.take_profit_1    = o.take_profit or 0.0
                self.take_profit_2    = o.take_profit_2
                self.contracts        = o.quantity

        result = await _om.place_bracket_order(_SignalProxy(order))
        return OrderResult(
            success=result.success,
            order_id=str(result.order_id) if result.order_id else None,
            error_message=None if result.success else result.message,
            filled_price=order.price,
        )

    async def cancel_order(self, order_id: str) -> bool:
        if not self.is_connected:
            return False
        try:
            ib = self._connector.ib
            for trade in ib.openTrades():
                if str(trade.order.orderId) == order_id:
                    ib.cancelOrder(trade.order)
                    return True
            return False
        except Exception as e:
            logger.error(f"[IBKR] cancel_order error: {e}")
            return False

    async def modify_order(
        self,
        order_id: str,
        sl: Optional[float] = None,
        tp: Optional[float] = None,
    ) -> bool:
        # ib_insync does not have a direct modify; we log a warning.
        # Full implementation would cancel + replace — deferred to v2.
        logger.warning(f"[IBKR] modify_order not fully implemented (order_id={order_id})")
        return False

    # ── Market Data ────────────────────────────────────────────────────────────

    async def get_symbol_info(self, symbol: str) -> SymbolInfo:
        # NQ contract specs are well-known constants; dynamic lookup via TWS
        # is deferred until full multi-symbol support.
        native = resolve(symbol, self.broker_name)
        if symbol == "NQ":
            return SymbolInfo(
                symbol=native,
                min_quantity=1,
                tick_size=settings.NQ_TICK_SIZE,
                contract_size=settings.NQ_POINT_VALUE,
                margin_required=15_000,  # approximate ES/NQ intraday margin
            )
        return SymbolInfo(symbol=native, min_quantity=1, tick_size=0.01,
                          contract_size=1, margin_required=0)

    async def get_current_price(self, symbol: str) -> PriceData:
        if not self.is_connected:
            raise RuntimeError("IBKR not connected")
        try:
            native = resolve(symbol, self.broker_name)
            contract = await self._connector.qualify_nq_contract()
            if not contract:
                raise RuntimeError("Could not qualify contract")
            ticker = self._connector.ib.reqMktData(contract, "", False, False)
            await self._connector.ib.sleep(0.5)
            return PriceData(
                symbol=symbol,
                bid=float(ticker.bid or ticker.last or 0),
                ask=float(ticker.ask or ticker.last or 0),
                timestamp=datetime.now(timezone.utc),
            )
        except Exception as e:
            logger.error(f"[IBKR] get_current_price error: {e}")
            raise

    def get_status(self) -> dict:
        base = super().get_status()
        base.update(self._connector.get_status())
        return base
