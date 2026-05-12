"""
BinanceAdapter — broker adapter for Binance USDM Perpetual Futures.

Endpoints: https://fapi.binance.com  (live)
           https://testnet.binancefuture.com  (paper / testnet)

Authentication: HMAC-SHA256 signature over query-string parameters.
All requests that touch account data or orders require the signature.

Bracket orders:
  Binance Futures does not support a single atomic bracket order.
  The adapter places three separate orders:
    1. MARKET entry
    2. STOP_MARKET for SL  (closePosition=true, reduceOnly)
    3. TAKE_PROFIT_MARKET for TP (closePosition=true, reduceOnly)
  Both the SL and TP orders use closePosition=true so they automatically
  cancel the other when one fires (they share the position).

WebSocket: not implemented here; use the Binance WebSocket stream library
or aiohttp/websockets directly for real-time price feeds.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from datetime import datetime
from typing import List, Optional
from urllib.parse import urlencode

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
        "httpx not installed — BinanceAdapter unavailable. "
        "Install with: pip install httpx"
    )


class BinanceAdapter(AbstractBroker):
    """
    AbstractBroker implementation for Binance USDM Futures.

    Args:
        api_key:    Binance API key
        api_secret: Binance API secret (used for HMAC signing)
        paper_mode: True → testnet (no real money); False → live
        recv_window: Maximum allowed deviation (ms) between request and server time
    """

    broker_name = "binance"

    _LIVE_URL    = "https://fapi.binance.com"
    _TESTNET_URL = "https://testnet.binancefuture.com"

    def __init__(
        self,
        api_key: str,
        api_secret: str,
        paper_mode: bool = True,
        recv_window: int = 5_000,
    ) -> None:
        self._api_key    = api_key
        self._api_secret = api_secret
        self.paper_mode  = paper_mode
        self._base_url   = self._TESTNET_URL if paper_mode else self._LIVE_URL
        self._recv_window = recv_window
        self._connected  = False
        self._client: Optional["httpx.AsyncClient"] = None

    # ── Connection ─────────────────────────────────────────────────────────────

    async def connect(self) -> bool:
        if not _HTTPX_AVAILABLE:
            logger.error("[Binance] httpx is required. pip install httpx")
            return False
        try:
            if self._client is None:
                self._client = httpx.AsyncClient(
                    timeout=10.0,
                    headers={"X-MBX-APIKEY": self._api_key},
                )
            # Ping
            ping = await self._client.get(f"{self._base_url}/fapi/v1/ping")
            ping.raise_for_status()
            # Verify credentials
            await self._signed_get("/fapi/v2/account", {})
            self._connected = True
            logger.info(
                f"[Binance] Connected — {'TESTNET' if self.paper_mode else 'LIVE'}"
            )
            return True
        except Exception as exc:
            logger.error(f"[Binance] connect() failed: {exc}")
            self._connected = False
            return False

    async def disconnect(self) -> None:
        if self._client:
            await self._client.aclose()
            self._client = None
        self._connected = False
        logger.info("[Binance] Disconnected.")

    @property
    def is_connected(self) -> bool:
        return self._connected and self._client is not None

    # ── HMAC signing ───────────────────────────────────────────────────────────

    def _sign(self, params: dict) -> str:
        """Return HMAC-SHA256 hex digest of the URL-encoded param string."""
        qs = urlencode(params)
        return hmac.new(
            self._api_secret.encode("utf-8"),
            qs.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def _signed_params(self, params: dict) -> dict:
        """Inject timestamp + signature into params dict (in-place copy)."""
        p = dict(params)
        p["timestamp"]   = int(time.time() * 1000)
        p["recvWindow"]  = self._recv_window
        p["signature"]   = self._sign(p)
        return p

    # ── Internal request helpers ───────────────────────────────────────────────

    async def _get(self, path: str, params: Optional[dict] = None) -> dict:
        resp = await self._client.get(
            f"{self._base_url}{path}",
            params=params,
        )
        resp.raise_for_status()
        return resp.json()

    async def _signed_get(self, path: str, params: dict) -> dict:
        return await self._get(path, self._signed_params(params))

    async def _signed_post(self, path: str, params: dict) -> dict:
        signed = self._signed_params(params)
        resp   = await self._client.post(
            f"{self._base_url}{path}",
            params=signed,
        )
        resp.raise_for_status()
        return resp.json()

    async def _signed_delete(self, path: str, params: dict) -> dict:
        signed = self._signed_params(params)
        resp   = await self._client.delete(
            f"{self._base_url}{path}",
            params=signed,
        )
        resp.raise_for_status()
        return resp.json()

    # ── Account ────────────────────────────────────────────────────────────────

    async def get_account_info(self) -> AccountInfo:
        _empty = AccountInfo(balance=0, equity=0, margin=0, free_margin=0, currency="USDT")
        if not self.is_connected:
            return _empty
        try:
            data       = await self._signed_get("/fapi/v2/account", {})
            balance    = float(data.get("totalWalletBalance",    0))
            equity     = float(data.get("totalMarginBalance",    0))
            margin     = float(data.get("totalInitialMargin",    0))
            free       = float(data.get("availableBalance",      0))
            return AccountInfo(
                balance     = balance,
                equity      = equity,
                margin      = margin,
                free_margin = free,
                currency    = "USDT",
            )
        except Exception as exc:
            logger.error(f"[Binance] get_account_info: {exc}")
            return _empty

    # ── Positions ──────────────────────────────────────────────────────────────

    async def get_positions(self) -> List[Position]:
        if not self.is_connected:
            return []
        try:
            raw = await self._signed_get("/fapi/v2/positionRisk", {})
            positions = []
            for p in (raw if isinstance(raw, list) else []):
                amt = float(p.get("positionAmt", 0))
                if amt == 0:
                    continue
                entry = float(p.get("entryPrice", 0))
                mark  = float(p.get("markPrice",  entry))
                pnl   = float(p.get("unRealizedProfit", 0))
                positions.append(Position(
                    id            = p.get("symbol", ""),
                    symbol        = p.get("symbol", ""),
                    direction     = "long" if amt > 0 else "short",
                    quantity      = abs(amt),
                    entry_price   = entry,
                    current_price = mark,
                    pnl           = pnl,
                    stop_loss     = None,
                    take_profit   = None,
                ))
            return positions
        except Exception as exc:
            logger.error(f"[Binance] get_positions: {exc}")
            return []

    # ── Orders ─────────────────────────────────────────────────────────────────

    async def get_orders(self) -> List[OrderRequest]:
        if not self.is_connected:
            return []
        try:
            raw = await self._signed_get("/fapi/v1/openOrders", {})
            orders = []
            for o in (raw if isinstance(raw, list) else []):
                orders.append(OrderRequest(
                    symbol     = o.get("symbol", ""),
                    direction  = "buy" if o.get("side") == "BUY" else "sell",
                    order_type = o.get("type", "MARKET").lower(),
                    quantity   = float(o.get("origQty", 0)),
                    price      = float(o.get("price", 0)) or None,
                ))
            return orders
        except Exception as exc:
            logger.error(f"[Binance] get_orders: {exc}")
            return []

    # ── Place order ────────────────────────────────────────────────────────────

    async def place_order(self, order: OrderRequest) -> OrderResult:
        if not self.is_connected:
            return OrderResult(success=False, order_id=None, error_message="Not connected")

        if self.paper_mode:
            logger.info(
                f"[Binance PAPER] {order.direction.upper()} {order.quantity} "
                f"{order.symbol} @ {order.price or 'MARKET'}"
            )
            return OrderResult(success=True, order_id="PAPER-BN-0001", filled_price=order.price)

        try:
            native = resolve(order.symbol, "binance")
        except ValueError as exc:
            return OrderResult(success=False, order_id=None, error_message=str(exc))

        try:
            side   = "BUY" if order.direction.lower() == "buy" else "SELL"
            o_type = {
                "market": "MARKET",
                "limit":  "LIMIT",
                "stop":   "STOP_MARKET",
            }.get(order.order_type.lower(), "MARKET")

            entry_params: dict = {
                "symbol":   native,
                "side":     side,
                "type":     o_type,
                "quantity": f"{order.quantity:.4f}",
            }
            if order.price and o_type == "LIMIT":
                entry_params["price"]        = f"{order.price:.2f}"
                entry_params["timeInForce"]  = "GTC"
            if order.price and o_type == "STOP_MARKET":
                entry_params["stopPrice"] = f"{order.price:.2f}"

            data     = await self._signed_post("/fapi/v1/order", entry_params)
            order_id = str(data.get("orderId", ""))

            if data.get("code"):              # Binance error response
                return OrderResult(
                    success=False, order_id=None,
                    error_message=data.get("msg", "unknown error"),
                )

            # ── Bracket SL / TP legs ──────────────────────────────────────
            opp = "SELL" if side == "BUY" else "BUY"

            if order.stop_loss is not None:
                await self._signed_post("/fapi/v1/order", {
                    "symbol":        native,
                    "side":          opp,
                    "type":          "STOP_MARKET",
                    "stopPrice":     f"{order.stop_loss:.2f}",
                    "closePosition": "true",
                })

            if order.take_profit is not None:
                await self._signed_post("/fapi/v1/order", {
                    "symbol":        native,
                    "side":          opp,
                    "type":          "TAKE_PROFIT_MARKET",
                    "stopPrice":     f"{order.take_profit:.2f}",
                    "closePosition": "true",
                })

            filled = data.get("avgPrice") or data.get("price")
            return OrderResult(
                success      = True,
                order_id     = order_id,
                filled_price = float(filled) if filled else None,
            )

        except Exception as exc:
            logger.error(f"[Binance] place_order: {exc}")
            return OrderResult(success=False, order_id=None, error_message=str(exc))

    async def cancel_order(self, order_id: str) -> bool:
        if not self.is_connected:
            return False
        try:
            # Need symbol — not available here without lookup.
            # Callers should use cancel_symbol_order when possible.
            logger.warning("[Binance] cancel_order called without symbol — use cancel_symbol_order")
            return False
        except Exception as exc:
            logger.error(f"[Binance] cancel_order: {exc}")
            return False

    async def cancel_symbol_order(self, symbol: str, order_id: str) -> bool:
        """Cancel an order when the symbol is known (required by Binance API)."""
        if not self.is_connected:
            return False
        try:
            native = resolve(symbol, "binance")
        except ValueError:
            return False
        try:
            await self._signed_delete(
                "/fapi/v1/order",
                {"symbol": native, "orderId": int(order_id)},
            )
            return True
        except Exception as exc:
            logger.error(f"[Binance] cancel_symbol_order: {exc}")
            return False

    async def modify_order(
        self,
        order_id: str,
        sl: Optional[float] = None,
        tp: Optional[float] = None,
    ) -> bool:
        """
        Binance Futures does not support order modification.
        Cancel and re-place instead.  Returns False with a log warning.
        """
        logger.warning(
            "[Binance] modify_order is not supported for Binance Futures. "
            "Cancel and re-place the SL/TP orders instead."
        )
        return False

    # ── Market data ────────────────────────────────────────────────────────────

    async def get_symbol_info(self, symbol: str) -> SymbolInfo:
        _fallback = SymbolInfo(symbol=symbol, min_quantity=0.001,
                               tick_size=0.1, contract_size=1.0, margin_required=0.0)
        try:
            native = resolve(symbol, "binance")
        except ValueError:
            return _fallback
        if not self.is_connected:
            return _fallback
        try:
            data    = await self._get("/fapi/v1/exchangeInfo")
            symbols = data.get("symbols", [])
            for s in symbols:
                if s.get("symbol") == native:
                    filters     = {f["filterType"]: f for f in s.get("filters", [])}
                    lot_filter  = filters.get("LOT_SIZE", {})
                    tick_filter = filters.get("PRICE_FILTER", {})
                    return SymbolInfo(
                        symbol          = native,
                        min_quantity    = float(lot_filter.get("minQty", 0.001)),
                        tick_size       = float(tick_filter.get("tickSize", 0.1)),
                        contract_size   = 1.0,
                        margin_required = 0.0,   # varies by leverage; not in exchangeInfo
                    )
            return _fallback
        except Exception as exc:
            logger.error(f"[Binance] get_symbol_info: {exc}")
            return _fallback

    async def get_current_price(self, symbol: str) -> PriceData:
        _fallback = PriceData(symbol=symbol, bid=0.0, ask=0.0, timestamp=datetime.utcnow())
        try:
            native = resolve(symbol, "binance")
        except ValueError:
            return _fallback
        if not self.is_connected:
            return _fallback
        try:
            data = await self._get(
                "/fapi/v1/ticker/bookTicker",
                params={"symbol": native},
            )
            return PriceData(
                symbol    = symbol,
                bid       = float(data.get("bidPrice", 0)),
                ask       = float(data.get("askPrice", 0)),
                timestamp = datetime.utcnow(),
            )
        except Exception as exc:
            logger.error(f"[Binance] get_current_price: {exc}")
            return _fallback
