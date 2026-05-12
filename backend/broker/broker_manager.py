"""
BrokerManager — orchestrates multiple broker adapters simultaneously.

Responsibilities:
  - Register / deregister broker adapters at runtime.
  - Route orders for a given strategy to the configured broker.
  - Failover: if the primary broker for a strategy is disconnected,
    fall back to the next available connected broker.
  - Aggregate positions and account info from all connected brokers.
  - Enforce paper_mode globally (overrides per-adapter setting).
"""

from __future__ import annotations

import logging
from typing import Dict, List, Optional

from broker.abstract_broker import (
    AbstractBroker, AccountInfo, OrderRequest, OrderResult, Position,
)

logger = logging.getLogger(__name__)

# Strategy name constants — must match TradingSignal.strategy values
STRATEGY_SMC          = "SMC"
STRATEGY_CONTINUATION = "CONTINUATION"
STRATEGY_BREAKOUT     = "BREAKOUT"
STRATEGY_SD           = "SD"
STRATEGY_NEWS         = "NEWS"

ALL_STRATEGIES = [
    STRATEGY_SMC,
    STRATEGY_CONTINUATION,
    STRATEGY_BREAKOUT,
    STRATEGY_SD,
    STRATEGY_NEWS,
]


class BrokerManager:
    """
    Central hub for all broker adapters.

    Usage:
        manager = BrokerManager(global_paper_mode=True)
        manager.register("ibkr", ibkr_adapter)
        manager.register("mt5",  mt5_adapter)
        manager.set_strategy_route(STRATEGY_SMC, "ibkr")
        manager.set_strategy_route(STRATEGY_BREAKOUT, "mt5")

        result = await manager.place_order_for_strategy(STRATEGY_SMC, order)
    """

    def __init__(self, global_paper_mode: bool = True) -> None:
        self.global_paper_mode = global_paper_mode
        # name → adapter
        self._brokers: Dict[str, AbstractBroker] = {}
        # strategy → preferred broker name
        self._routing: Dict[str, str] = {}

    # ── Registration ───────────────────────────────────────────────────────────

    def register(self, name: str, adapter: AbstractBroker) -> None:
        """Register a broker adapter under a unique name (e.g. 'ibkr', 'mt5')."""
        self._brokers[name] = adapter
        logger.info(f"[BrokerManager] Registered broker: {name}")

    def unregister(self, name: str) -> None:
        self._brokers.pop(name, None)
        # Remove any routing that pointed to this broker
        self._routing = {s: b for s, b in self._routing.items() if b != name}
        logger.info(f"[BrokerManager] Unregistered broker: {name}")

    def get_broker(self, name: str) -> Optional[AbstractBroker]:
        return self._brokers.get(name)

    @property
    def registered_brokers(self) -> List[str]:
        return list(self._brokers.keys())

    @property
    def connected_brokers(self) -> List[str]:
        return [n for n, b in self._brokers.items() if b.is_connected]

    # ── Routing ────────────────────────────────────────────────────────────────

    def set_strategy_route(self, strategy: str, broker_name: str) -> None:
        """Assign which broker to use for a given strategy's orders."""
        if broker_name not in self._brokers:
            raise ValueError(f"Broker '{broker_name}' is not registered.")
        self._routing[strategy] = broker_name
        logger.info(f"[BrokerManager] Route: {strategy} → {broker_name}")

    def get_route(self, strategy: str) -> Optional[str]:
        return self._routing.get(strategy)

    def _resolve_broker(self, strategy: str) -> Optional[AbstractBroker]:
        """
        Return the broker for a strategy, with failover to any connected broker.
        Returns None if no connected broker is available.
        """
        preferred = self._routing.get(strategy)
        if preferred and preferred in self._brokers:
            broker = self._brokers[preferred]
            if broker.is_connected:
                return broker
            logger.warning(
                f"[BrokerManager] Primary broker '{preferred}' for {strategy} "
                "is disconnected — attempting failover."
            )

        # Failover: use any connected broker
        for name, broker in self._brokers.items():
            if broker.is_connected:
                logger.info(f"[BrokerManager] Failover: using '{name}' for {strategy}")
                return broker

        logger.error(f"[BrokerManager] No connected broker available for {strategy}")
        return None

    # ── Order operations ───────────────────────────────────────────────────────

    async def place_order_for_strategy(
        self, strategy: str, order: OrderRequest
    ) -> OrderResult:
        """Place an order through the broker assigned to this strategy."""
        if self.global_paper_mode:
            logger.info(f"[BrokerManager PAPER] {strategy} → {order}")
            return OrderResult(success=True, order_id="GLOBAL-PAPER-001", filled_price=order.price)

        broker = self._resolve_broker(strategy)
        if broker is None:
            return OrderResult(
                success=False,
                order_id=None,
                error_message="No connected broker available",
            )
        return await broker.place_order(order)

    async def cancel_order(self, broker_name: str, order_id: str) -> bool:
        broker = self._brokers.get(broker_name)
        if not broker:
            logger.error(f"[BrokerManager] cancel_order: unknown broker '{broker_name}'")
            return False
        return await broker.cancel_order(order_id)

    async def modify_order(
        self,
        broker_name: str,
        order_id: str,
        sl: Optional[float] = None,
        tp: Optional[float] = None,
    ) -> bool:
        broker = self._brokers.get(broker_name)
        if not broker:
            return False
        return await broker.modify_order(order_id, sl=sl, tp=tp)

    # ── Aggregate data ─────────────────────────────────────────────────────────

    async def get_all_positions(self) -> List[dict]:
        """Return positions from every connected broker, tagged with broker name."""
        result = []
        for name, broker in self._brokers.items():
            if not broker.is_connected:
                continue
            try:
                positions = await broker.get_positions()
                for pos in positions:
                    result.append({
                        "broker": name,
                        "id": pos.id,
                        "symbol": pos.symbol,
                        "direction": pos.direction,
                        "quantity": pos.quantity,
                        "entry_price": pos.entry_price,
                        "current_price": pos.current_price,
                        "pnl": pos.pnl,
                        "stop_loss": pos.stop_loss,
                        "take_profit": pos.take_profit,
                    })
            except Exception as e:
                logger.error(f"[BrokerManager] get_positions failed for {name}: {e}")
        return result

    async def get_all_account_info(self) -> List[dict]:
        """Return account info from every connected broker."""
        result = []
        for name, broker in self._brokers.items():
            if not broker.is_connected:
                continue
            try:
                info = await broker.get_account_info()
                result.append({
                    "broker": name,
                    "balance": info.balance,
                    "equity": info.equity,
                    "margin": info.margin,
                    "free_margin": info.free_margin,
                    "currency": info.currency,
                })
            except Exception as e:
                logger.error(f"[BrokerManager] get_account_info failed for {name}: {e}")
        return result

    async def total_equity(self) -> float:
        """Sum of equity across all connected brokers (single-currency assumption)."""
        accounts = await self.get_all_account_info()
        return sum(a["equity"] for a in accounts)

    # ── Status ─────────────────────────────────────────────────────────────────

    def get_status(self) -> dict:
        return {
            "global_paper_mode": self.global_paper_mode,
            "brokers": {
                name: broker.get_status()
                for name, broker in self._brokers.items()
            },
            "routing": self._routing,
            "connected_brokers": self.connected_brokers,
        }


# ── Module-level singleton ────────────────────────────────────────────────────
_manager: Optional[BrokerManager] = None


def get_broker_manager() -> BrokerManager:
    global _manager
    if _manager is None:
        from config import settings
        _manager = BrokerManager(global_paper_mode=getattr(settings, "PAPER_TRADING_MODE", True))
    return _manager
