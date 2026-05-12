"""
Order Manager — creates and manages bracket orders on IBKR.
SEMI-AUTOMATIC: all orders require explicit user confirmation before sending.
"""

import logging
import math
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

from ib_insync import (
    Contract, LimitOrder, StopOrder, MarketOrder,
    BracketOrder, Trade, OrderStatus,
)

from broker.ibkr_connector import get_connector
from config import settings
from smc_engine.signals import TradeSignal

logger = logging.getLogger(__name__)


@dataclass
class OrderResult:
    success: bool
    order_id: Optional[int]
    message: str
    trade: Optional[object] = None


async def place_bracket_order(signal: TradeSignal) -> OrderResult:
    """
    Place a bracket order for the given signal.
    Structure:
    - Parent: LIMIT order at entry price
    - Child 1: Stop order at SL (full position)
    - Child 2: Limit order at TP1 (50% of position)
    - Child 3: Limit order at TP2 (remaining 50%) — if TP2 exists
    """
    connector = get_connector()
    if not connector.is_connected:
        return OrderResult(success=False, order_id=None, message="Not connected to IBKR")

    ib = connector.ib

    # Qualify contract
    contract = await connector.qualify_nq_contract()
    if not contract:
        return OrderResult(success=False, order_id=None, message="Failed to qualify NQ contract")

    # Determine order direction
    action = "BUY" if signal.direction == "LONG" else "SELL"
    close_action = "SELL" if signal.direction == "LONG" else "BUY"

    total_qty = max(1, math.floor(signal.contracts))
    half_qty = max(1, math.floor(total_qty / 2))
    remaining_qty = total_qty - half_qty

    # Round prices to NQ tick size (0.25)
    def round_tick(price: float) -> float:
        return round(round(price / settings.NQ_TICK_SIZE) * settings.NQ_TICK_SIZE, 2)

    entry = round_tick(signal.entry_price)
    sl = round_tick(signal.stop_loss)
    tp1 = round_tick(signal.take_profit_1)

    try:
        # Parent limit order
        parent = LimitOrder(
            action=action,
            totalQuantity=total_qty,
            lmtPrice=entry,
            transmit=False,  # Don't transmit until children are attached
            outsideRth=False,
        )
        parent_trade = ib.placeOrder(contract, parent)
        parent_id = parent_trade.order.orderId

        # Stop loss (full position)
        sl_order = StopOrder(
            action=close_action,
            totalQuantity=total_qty,
            stopPrice=sl,
            parentId=parent_id,
            transmit=not bool(signal.take_profit_2),  # transmit if no TP2
            outsideRth=False,
        )
        sl_trade = ib.placeOrder(contract, sl_order)

        # TP1 (50% of position)
        tp1_order = LimitOrder(
            action=close_action,
            totalQuantity=half_qty,
            lmtPrice=tp1,
            parentId=parent_id,
            transmit=not bool(signal.take_profit_2),
            outsideRth=False,
        )
        tp1_trade = ib.placeOrder(contract, tp1_order)

        # TP2 (remaining 50%) if specified
        if signal.take_profit_2 and remaining_qty > 0:
            tp2 = round_tick(signal.take_profit_2)
            tp2_order = LimitOrder(
                action=close_action,
                totalQuantity=remaining_qty,
                lmtPrice=tp2,
                parentId=parent_id,
                transmit=True,  # Final order — transmit everything
                outsideRth=False,
            )
            ib.placeOrder(contract, tp2_order)

        logger.info(
            f"Bracket order placed: {action} {total_qty} NQ @ {entry} "
            f"SL={sl} TP1={tp1} TP2={signal.take_profit_2} "
            f"Parent ID: {parent_id}"
        )

        return OrderResult(
            success=True,
            order_id=parent_id,
            message=f"Bracket order placed. Parent ID: {parent_id}",
            trade=parent_trade,
        )

    except Exception as e:
        logger.error(f"Error placing bracket order: {e}")
        return OrderResult(success=False, order_id=None, message=str(e))


async def close_position_market(symbol: str = "NQ") -> OrderResult:
    """Close all open positions for NQ with a market order."""
    connector = get_connector()
    if not connector.is_connected:
        return OrderResult(success=False, order_id=None, message="Not connected to IBKR")

    ib = connector.ib

    try:
        positions = [p for p in ib.positions() if p.contract.symbol == symbol]
        if not positions:
            return OrderResult(success=False, order_id=None, message="No open NQ positions")

        results = []
        for position in positions:
            qty = abs(position.position)
            action = "SELL" if position.position > 0 else "BUY"

            order = MarketOrder(action=action, totalQuantity=qty)
            trade = ib.placeOrder(position.contract, order)
            results.append(trade.order.orderId)
            logger.info(f"Market close order: {action} {qty} NQ")

        return OrderResult(
            success=True,
            order_id=results[0] if results else None,
            message=f"Market close orders placed for {len(results)} position(s)",
        )

    except Exception as e:
        logger.error(f"Error closing position: {e}")
        return OrderResult(success=False, order_id=None, message=str(e))


async def cancel_all_pending_orders() -> OrderResult:
    """Cancel all pending NQ orders."""
    connector = get_connector()
    if not connector.is_connected:
        return OrderResult(success=False, order_id=None, message="Not connected to IBKR")

    ib = connector.ib
    try:
        open_trades = [t for t in ib.openTrades() if t.contract.symbol == "NQ"]
        for trade in open_trades:
            ib.cancelOrder(trade.order)
        return OrderResult(
            success=True,
            order_id=None,
            message=f"Cancelled {len(open_trades)} pending NQ orders",
        )
    except Exception as e:
        return OrderResult(success=False, order_id=None, message=str(e))


async def get_open_orders() -> list:
    """Get all open orders as serializable dicts."""
    connector = get_connector()
    if not connector.is_connected:
        return []

    ib = connector.ib
    try:
        trades = [t for t in ib.openTrades() if t.contract.symbol == "NQ"]
        result = []
        for t in trades:
            result.append({
                "order_id": t.order.orderId,
                "action": t.order.action,
                "quantity": t.order.totalQuantity,
                "order_type": t.order.orderType,
                "lmt_price": getattr(t.order, "lmtPrice", None),
                "stop_price": getattr(t.order, "auxPrice", None),
                "status": t.orderStatus.status,
                "filled": t.orderStatus.filled,
                "remaining": t.orderStatus.remaining,
            })
        return result
    except Exception as e:
        logger.error(f"Error fetching open orders: {e}")
        return []
