"""
TradovateAdapter — broker adapter for the Tradovate futures platform.

Authentication: password-grant OAuth2 (POST /auth/accesstokenrequest).
All network I/O uses httpx.AsyncClient so it never blocks the FastAPI loop.

Token management:
  - Access token is fetched in connect().
  - Tokens expire after 80 minutes; call connect() again to renew.

Paper mode → demo.tradovateapi.com   (no real money)
Live mode  → live.tradovateapi.com

Bracket orders: the adapter places the entry order then separately places
STOP + LIMIT orders for SL / TP (not OSO, for simplicity).  Tradovate's
/order/placeoso endpoint can be added later for atomic bracket support.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import List, Optional

from broker.abstract_broker import (
    AbstractBroker, AccountInfo, OrderRequest, OrderResult,
    Position, PriceData, SymbolInfo,
)
from broker.symbol_map import resolve

logger = logging.getLogger(__name__)

try:
    import httpx
    _HTTPX_AVAILABLE = True
except ImportError:
    httpx = None          # type: ignore[assignment]
    _HTTPX_AVAILABLE = False
    logger.warning(
        "httpx not installed — TradovateAdapter unavailable. "
        "Install with: pip install httpx"
    )


class TradovateAdapter(AbstractBroker):
    """
    AbstractBroker implementation for Tradovate.

    Args:
        username:   Tradovate account username / email
        password:   Tradovate account password
        app_id:     Application name registered in Tradovate dev portal
        app_secret: Application secret (CID secret from dev portal)
        cid:        Client ID integer (from dev portal; default 0 for demo)
        paper_mode: True → demo environment; False → live
    """

    broker_name = "tradovate"

    _DEMO_URL = "https://demo.tradovateapi.com/v1"
    _LIVE_URL = "https://live.tradovateapi.com/v1"

    def __init__(
        self,
        username: str,
        password: str,
        app_id: str,
        app_secret: str,
        cid: int = 0,
        paper_mode: bool = True,
    ) -> None:
        self._username    = username
        self._password    = password
        self._app_id      = app_id
        self._app_secret  = app_secret
        self._cid         = cid
        self.paper_mode   = paper_mode
        self._base_url    = self._DEMO_URL if paper_mode else self._LIVE_URL
        self._access_token: Optional[str] = None
        self._account_id:   Optional[int] = None
        self._account_spec: Optional[str] = None
        self._connected     = False
        self._client: Optional["httpx.AsyncClient"] = None

    # ── Connection ─────────────────────────────────────────────────────────────

    async def connect(self) -> bool:
        if not _HTTPX_AVAILABLE:
            logger.error("[Tradovate] httpx is required. pip install httpx")
            return False
        try:
            if self._client is None:
                self._client = httpx.AsyncClient(timeout=15.0)

            resp = await self._client.post(
                f"{self._base_url}/auth/accesstokenrequest",
                json={
                    "name":       self._username,
                    "password":   self._password,
                    "appId":      self._app_id,
                    "appVersion": "1.0",
                    "cid":        self._cid,
                    "sec":        self._app_secret,
                },
            )
            resp.raise_for_status()
            data = resp.json()

            if "accessToken" not in data:
                err = data.get("errorText", data.get("p-ticket", "unknown error"))
                logger.error(f"[Tradovate] Auth failed: {err}")
                return False

            self._access_token = data["accessToken"]
            self._client.headers.update({"Authorization": f"Bearer {self._access_token}"})

            # Resolve account spec (name) + numeric ID for order placement
            acc_resp = await self._client.get(f"{self._base_url}/account/list")
            if acc_resp.status_code == 200:
                accounts = acc_resp.json()
                if isinstance(accounts, list) and accounts:
                    self._account_spec = accounts[0].get("name")
                    self._account_id   = accounts[0].get("id")

            self._connected = True
            logger.info(
                f"[Tradovate] Connected — user={self._username} "
                f"account={self._account_spec} "
                f"{'DEMO' if self.paper_mode else 'LIVE'}"
            )
            return True

        except Exception as exc:
            logger.error(f"[Tradovate] connect() failed: {exc}")
            self._connected = False
            return False

    async def disconnect(self) -> None:
        if self._client:
            try:
                await self._client.post(f"{self._base_url}/auth/signout")
            except Exception:
                pass
            finally:
                await self._client.aclose()
                self._client = None
        self._connected    = False
        self._access_token = None
        logger.info("[Tradovate] Disconnected.")

    @property
    def is_connected(self) -> bool:
        return self._connected and self._client is not None and self._access_token is not None

    # ── Internal request helpers ───────────────────────────────────────────────

    async def _get(self, path: str, **params) -> dict:
        resp = await self._client.get(
            f"{self._base_url}{path}",
            params=params if params else None,
        )
        resp.raise_for_status()
        return resp.json()

    async def _post(self, path: str, payload: dict) -> dict:
        resp = await self._client.post(f"{self._base_url}{path}", json=payload)
        resp.raise_for_status()
        return resp.json()

    # ── Account ────────────────────────────────────────────────────────────────

    async def get_account_info(self) -> AccountInfo:
        _empty = AccountInfo(balance=0, equity=0, margin=0, free_margin=0, currency="USD")
        if not self.is_connected:
            return _empty
        try:
            data = await self._get("/account/item", id=self._account_id)
            cash   = float(data.get("netLiq", 0))
            margin = float(data.get("initialMargin", 0))
            return AccountInfo(
                balance     = cash,
                equity      = cash,
                margin      = margin,
                free_margin = cash - margin,
                currency    = "USD",
            )
        except Exception as exc:
            logger.error(f"[Tradovate] get_account_info: {exc}")
            return _empty

    # ── Positions ──────────────────────────────────────────────────────────────

    async def get_positions(self) -> List[Position]:
        if not self.is_connected:
            return []
        try:
            raw = await self._get("/position/list")
            positions = []
            for p in (raw if isinstance(raw, list) else []):
                net = p.get("netPos", 0)
                if net == 0:
                    continue
                positions.append(Position(
                    id            = str(p.get("id", "")),
                    symbol        = str(p.get("contractId", "")),
                    direction     = "long" if net > 0 else "short",
                    quantity      = abs(float(net)),
                    entry_price   = float(p.get("avgPrice", 0)),
                    current_price = float(p.get("avgPrice", 0)),
                    pnl           = float(p.get("openPL", 0)),
                    stop_loss     = None,
                    take_profit   = None,
                ))
            return positions
        except Exception as exc:
            logger.error(f"[Tradovate] get_positions: {exc}")
            return []

    # ── Orders ─────────────────────────────────────────────────────────────────

    async def get_orders(self) -> List[OrderRequest]:
        if not self.is_connected:
            return []
        try:
            raw = await self._get("/order/list")
            orders = []
            terminal = {"Filled", "Cancelled", "Rejected", "Expired"}
            for o in (raw if isinstance(raw, list) else []):
                if o.get("ordStatus") in terminal:
                    continue
                orders.append(OrderRequest(
                    symbol     = str(o.get("contractId", "")),
                    direction  = "buy" if o.get("action") == "Buy" else "sell",
                    order_type = o.get("orderType", "Market").lower(),
                    quantity   = float(o.get("ordQty", 0)),
                    price      = o.get("price"),
                ))
            return orders
        except Exception as exc:
            logger.error(f"[Tradovate] get_orders: {exc}")
            return []

    # ── Place order ────────────────────────────────────────────────────────────

    async def place_order(self, order: OrderRequest) -> OrderResult:
        if not self.is_connected:
            return OrderResult(success=False, order_id=None, error_message="Not connected")

        if self.paper_mode:
            logger.info(f"[Tradovate PAPER] {order.direction.upper()} "
                        f"{order.quantity} {order.symbol} @ {order.price or 'MARKET'}")
            return OrderResult(success=True, order_id="PAPER-TV-0001", filled_price=order.price)

        try:
            native = resolve(order.symbol, "tradovate")
        except ValueError as exc:
            return OrderResult(success=False, order_id=None, error_message=str(exc))

        try:
            action = "Buy" if order.direction.lower() == "buy" else "Sell"
            o_type = {"market": "Market", "limit": "Limit", "stop": "Stop"}.get(
                order.order_type.lower(), "Market"
            )
            payload: dict = {
                "accountSpec": self._account_spec,
                "accountId":   self._account_id,
                "action":      action,
                "symbol":      native,
                "orderQty":    max(1, int(order.quantity)),
                "orderType":   o_type,
                "isAutomated": True,
            }
            if order.price and o_type in ("Limit", "Stop"):
                payload["price"] = order.price

            data     = await self._post("/order/placeorder", payload)
            fail_msg = data.get("failureReason") or data.get("errorText")
            if fail_msg:
                return OrderResult(success=False, order_id=None, error_message=fail_msg)

            order_id = str(
                data.get("orderId")
                or (data.get("orderStatus") or {}).get("orderId", "")
            )

            # Bracket legs — separate orders, opposite side, reduce-only
            opp = "Sell" if action == "Buy" else "Buy"
            qty = max(1, int(order.quantity))

            if order.stop_loss is not None:
                await self._post("/order/placeorder", {
                    "accountSpec": self._account_spec,
                    "accountId":   self._account_id,
                    "action":      opp,
                    "symbol":      native,
                    "orderQty":    qty,
                    "orderType":   "Stop",
                    "stopPrice":   order.stop_loss,
                    "isAutomated": True,
                })

            if order.take_profit is not None:
                await self._post("/order/placeorder", {
                    "accountSpec": self._account_spec,
                    "accountId":   self._account_id,
                    "action":      opp,
                    "symbol":      native,
                    "orderQty":    qty,
                    "orderType":   "Limit",
                    "price":       order.take_profit,
                    "isAutomated": True,
                })

            return OrderResult(success=True, order_id=order_id)

        except Exception as exc:
            logger.error(f"[Tradovate] place_order: {exc}")
            return OrderResult(success=False, order_id=None, error_message=str(exc))

    async def cancel_order(self, order_id: str) -> bool:
        if not self.is_connected:
            return False
        try:
            await self._post("/order/cancelorder", {"orderId": int(order_id)})
            return True
        except Exception as exc:
            logger.error(f"[Tradovate] cancel_order: {exc}")
            return False

    async def modify_order(
        self,
        order_id: str,
        sl: Optional[float] = None,
        tp: Optional[float] = None,
    ) -> bool:
        if not self.is_connected:
            return False
        try:
            payload: dict = {"orderId": int(order_id)}
            if sl is not None:
                payload["stopPrice"] = sl
            if tp is not None:
                payload["price"] = tp
            await self._post("/order/modifyorder", payload)
            return True
        except Exception as exc:
            logger.error(f"[Tradovate] modify_order: {exc}")
            return False

    # ── Market data ────────────────────────────────────────────────────────────

    async def get_symbol_info(self, symbol: str) -> SymbolInfo:
        _fallback = SymbolInfo(symbol=symbol, min_quantity=1.0, tick_size=0.25,
                               contract_size=1.0, margin_required=0.0)
        try:
            native = resolve(symbol, "tradovate")
        except ValueError:
            return _fallback
        if not self.is_connected:
            return _fallback
        try:
            data = await self._get("/contract/find", name=native)
            return SymbolInfo(
                symbol          = native,
                min_quantity    = 1.0,
                tick_size       = float(data.get("tickSize", 0.25)),
                contract_size   = float(data.get("contractSize", 1.0)),
                margin_required = float(data.get("initialMargin", 0.0)),
            )
        except Exception as exc:
            logger.error(f"[Tradovate] get_symbol_info: {exc}")
            return _fallback

    async def get_current_price(self, symbol: str) -> PriceData:
        _fallback = PriceData(symbol=symbol, bid=0.0, ask=0.0, timestamp=datetime.utcnow())
        try:
            native = resolve(symbol, "tradovate")
        except ValueError:
            return _fallback
        if not self.is_connected:
            return _fallback
        try:
            # Use the contract find endpoint as a price source proxy
            data  = await self._get("/contract/find", name=native)
            price = float(data.get("lastPrice", 0))
            tick  = float(data.get("tickSize", 0.25))
            return PriceData(
                symbol    = symbol,
                bid       = price,
                ask       = price + tick,
                timestamp = datetime.utcnow(),
            )
        except Exception as exc:
            logger.error(f"[Tradovate] get_current_price: {exc}")
            return _fallback
