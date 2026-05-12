"""
STEP 6 tests — TradovateAdapter + BinanceAdapter.

All network I/O is mocked.  Tests inject a mock httpx.AsyncClient so
no real TCP connections are made.

Coverage:
  TestTradovateAdapter (17 tests)
    - connect / disconnect
    - get_account_info / get_positions / get_orders
    - place_order (market, limit, paper, bracket legs, error paths)
    - cancel_order / modify_order
    - get_symbol_info / get_current_price
    - is_connected property

  TestBinanceAdapter (17 tests)
    - connect / disconnect
    - get_account_info / get_positions / get_orders
    - place_order (market, paper, bracket legs, API error code)
    - cancel_symbol_order / modify_order (not supported)
    - get_symbol_info / get_current_price
    - HMAC signing (_sign)
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from broker.abstract_broker import AbstractBroker, OrderRequest
from broker.adapters.tradovate_adapter import TradovateAdapter
from broker.adapters.binance_adapter import BinanceAdapter


# ── Mock HTTP response factory ────────────────────────────────────────────────

def _mock_resp(data: Any, status: int = 200) -> MagicMock:
    """Create a mock httpx.Response-like object."""
    m = MagicMock()
    m.status_code = status
    m.json.return_value = data
    m.raise_for_status = MagicMock()   # no-op on 200
    return m


def _mock_client(routes: dict) -> MagicMock:
    """
    Build a mock httpx.AsyncClient.

    routes: {"/path": response_data} — GET default; POST mirrors GET unless
    keyed with "POST:/path".
    """
    client = MagicMock()
    client.headers = {}

    async def _get(url, **kw):
        for path, data in routes.items():
            if path.startswith("GET:"):
                if path[4:] in url:
                    return _mock_resp(data)
            elif path in url:
                return _mock_resp(data)
        return _mock_resp({})

    async def _post(url, **kw):
        for path, data in routes.items():
            if path.startswith("POST:"):
                if path[5:] in url:
                    return _mock_resp(data)
        return _mock_resp({})

    async def _delete(url, **kw):
        return _mock_resp({})

    client.get    = AsyncMock(side_effect=_get)
    client.post   = AsyncMock(side_effect=_post)
    client.delete = AsyncMock(side_effect=_delete)
    client.aclose = AsyncMock()
    return client


# ── Tradovate helpers ─────────────────────────────────────────────────────────

def _tv_adapter(paper_mode: bool = True) -> TradovateAdapter:
    a = TradovateAdapter(
        username="trader@test.com",
        password="pass123",
        app_id="TestApp",
        app_secret="secret",
        cid=0,
        paper_mode=paper_mode,
    )
    return a


def _tv_connected(paper_mode: bool = True) -> TradovateAdapter:
    """Return an adapter already in connected state (skips real auth)."""
    a = _tv_adapter(paper_mode)
    a._connected     = True
    a._access_token  = "test-token"
    a._account_id    = 12345
    a._account_spec  = "trader@test.com"
    a._client        = _mock_client({
        "/account/item":       {"netLiq": 50_000, "initialMargin": 5_000},
        "/position/list":      [
            {"id": 1, "contractId": 12, "netPos": 2, "avgPrice": 19_000, "openPL": 400},
            {"id": 2, "contractId": 13, "netPos": 0, "avgPrice": 0, "openPL": 0},
        ],
        "/order/list":         [
            {"ordStatus": "Working", "action": "Buy", "orderType": "Market",
             "ordQty": 1, "contractId": 12},
            {"ordStatus": "Filled",  "action": "Sell", "orderType": "Market",
             "ordQty": 1, "contractId": 12},
        ],
        "POST:/order/placeorder":  {"orderId": 999},
        "POST:/order/cancelorder": {},
        "POST:/order/modifyorder": {},
        "/contract/find":      {"tickSize": 0.25, "contractSize": 1.0,
                               "initialMargin": 12_000, "lastPrice": 19_500},
    })
    return a


# ── Binance helpers ───────────────────────────────────────────────────────────

def _bn_adapter(paper_mode: bool = True) -> BinanceAdapter:
    return BinanceAdapter(api_key="key", api_secret="secret", paper_mode=paper_mode)


def _bn_connected(paper_mode: bool = True) -> BinanceAdapter:
    a = _bn_adapter(paper_mode)
    a._connected = True
    a._client    = _mock_client({
        "/fapi/v2/account":     {
            "totalWalletBalance": "50000",
            "totalMarginBalance": "51000",
            "totalInitialMargin": "5000",
            "availableBalance":   "45000",
        },
        "/fapi/v2/positionRisk": [
            {"symbol": "BTCUSDT", "positionAmt": "0.5", "entryPrice": "60000",
             "markPrice": "62000", "unRealizedProfit": "1000"},
            {"symbol": "ETHUSDT", "positionAmt": "0",   "entryPrice": "0",
             "markPrice": "0",     "unRealizedProfit": "0"},
        ],
        "/fapi/v1/openOrders":  [
            {"symbol": "BTCUSDT", "side": "SELL", "type": "STOP_MARKET",
             "origQty": "0.5", "price": "0", "orderId": 101},
        ],
        "POST:/fapi/v1/order":  {"orderId": 202, "avgPrice": "61000"},
        "/fapi/v1/ticker/bookTicker": {"bidPrice": "61900", "askPrice": "61910"},
        "/fapi/v1/exchangeInfo": {
            "symbols": [{
                "symbol": "BTCUSDT",
                "filters": [
                    {"filterType": "LOT_SIZE",     "minQty": "0.001"},
                    {"filterType": "PRICE_FILTER", "tickSize": "0.10"},
                ],
            }]
        },
    })
    return a


# ════════════════════════════════════════════════════════════════════════════════
# TradovateAdapter tests
# ════════════════════════════════════════════════════════════════════════════════

class TestTradovateAdapter:

    # ── Inheritance ────────────────────────────────────────────────────────────

    def test_is_abstract_broker(self):
        assert issubclass(TradovateAdapter, AbstractBroker)

    def test_broker_name(self):
        assert TradovateAdapter.broker_name == "tradovate"

    # ── connect() ─────────────────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_connect_sets_connected_true(self):
        a = _tv_adapter()
        a._client = _mock_client({
            "POST:/auth/accesstokenrequest": {"accessToken": "tok-123", "userId": 1},
            "/account/list": [{"name": "trader@test.com", "id": 42}],
        })
        result = await a.connect()
        assert result is True
        assert a.is_connected is True
        assert a._access_token == "tok-123"
        assert a._account_spec == "trader@test.com"

    @pytest.mark.asyncio
    async def test_connect_returns_false_on_auth_failure(self):
        a = _tv_adapter()
        a._client = _mock_client({
            "POST:/auth/accesstokenrequest": {"errorText": "Bad credentials"},
        })
        result = await a.connect()
        assert result is False
        assert a.is_connected is False

    @pytest.mark.asyncio
    async def test_disconnect_clears_state(self):
        a = _tv_connected()
        await a.disconnect()
        assert a.is_connected is False
        assert a._access_token is None

    # ── is_connected property ──────────────────────────────────────────────────

    def test_not_connected_initially(self):
        assert _tv_adapter().is_connected is False

    # ── get_account_info() ────────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_get_account_info_returns_values(self):
        a    = _tv_connected()
        info = await a.get_account_info()
        assert info.balance     == 50_000
        assert info.equity      == 50_000
        assert info.margin      == 5_000
        assert info.free_margin == 45_000
        assert info.currency    == "USD"

    @pytest.mark.asyncio
    async def test_get_account_info_returns_zeros_when_disconnected(self):
        info = await _tv_adapter().get_account_info()
        assert info.balance == 0

    # ── get_positions() ───────────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_get_positions_filters_flat(self):
        positions = await _tv_connected().get_positions()
        assert len(positions) == 1
        assert positions[0].direction == "long"
        assert positions[0].quantity  == 2.0

    @pytest.mark.asyncio
    async def test_get_positions_empty_when_disconnected(self):
        assert await _tv_adapter().get_positions() == []

    # ── get_orders() ─────────────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_get_orders_filters_terminal(self):
        orders = await _tv_connected().get_orders()
        assert len(orders) == 1   # Filled order excluded

    # ── place_order() ─────────────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_place_order_paper_mode_always_succeeds(self):
        a   = _tv_connected(paper_mode=True)
        req = OrderRequest(symbol="NQ", direction="buy", order_type="market", quantity=1)
        res = await a.place_order(req)
        assert res.success is True
        assert res.order_id == "PAPER-TV-0001"

    @pytest.mark.asyncio
    async def test_place_order_live_calls_api(self):
        a = _tv_connected(paper_mode=False)
        req = OrderRequest(symbol="NQ", direction="buy", order_type="market", quantity=1)
        res = await a.place_order(req)
        assert res.success is True
        assert res.order_id == "999"

    @pytest.mark.asyncio
    async def test_place_order_bracket_sends_sl_tp(self):
        a = _tv_connected(paper_mode=False)
        req = OrderRequest(
            symbol="NQ", direction="buy", order_type="market", quantity=1,
            stop_loss=18_900.0, take_profit=19_300.0,
        )
        res = await a.place_order(req)
        assert res.success is True
        # 3 POST calls: entry + SL + TP
        post_calls = [
            str(c) for c in a._client.post.call_args_list
            if "placeorder" in str(c).lower()
        ]
        assert a._client.post.call_count >= 3

    @pytest.mark.asyncio
    async def test_place_order_unsupported_symbol_returns_failure(self):
        a = _tv_connected(paper_mode=False)
        req = OrderRequest(symbol="EURUSD", direction="buy", order_type="market", quantity=1)
        res = await a.place_order(req)
        assert res.success is False
        assert res.error_message is not None

    @pytest.mark.asyncio
    async def test_place_order_returns_failure_when_disconnected(self):
        req = OrderRequest(symbol="NQ", direction="buy", order_type="market", quantity=1)
        res = await _tv_adapter().place_order(req)
        assert res.success is False

    # ── cancel_order / modify_order ───────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_cancel_order_returns_true(self):
        assert await _tv_connected().cancel_order("999") is True

    @pytest.mark.asyncio
    async def test_modify_order_returns_true(self):
        assert await _tv_connected().modify_order("999", sl=18_800, tp=19_400) is True

    # ── market data ───────────────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_get_symbol_info_returns_data(self):
        info = await _tv_connected().get_symbol_info("NQ")
        assert info.tick_size       == 0.25
        assert info.margin_required == 12_000
        assert info.min_quantity    == 1.0

    @pytest.mark.asyncio
    async def test_get_current_price_returns_data(self):
        price = await _tv_connected().get_current_price("NQ")
        assert price.bid  == 19_500
        assert price.ask  == pytest.approx(19_500.25)
        assert price.symbol == "NQ"


# ════════════════════════════════════════════════════════════════════════════════
# BinanceAdapter tests
# ════════════════════════════════════════════════════════════════════════════════

class TestBinanceAdapter:

    # ── Inheritance ────────────────────────────────────────────────────────────

    def test_is_abstract_broker(self):
        assert issubclass(BinanceAdapter, AbstractBroker)

    def test_broker_name(self):
        assert BinanceAdapter.broker_name == "binance"

    # ── HMAC signing ──────────────────────────────────────────────────────────

    def test_sign_produces_correct_hmac(self):
        a  = _bn_adapter()
        qs = "symbol=BTCUSDT&timestamp=1234567890"
        expected = hmac.new(
            b"secret", qs.encode(), hashlib.sha256
        ).hexdigest()
        # _sign takes a dict, so build equivalent dict
        params = {"symbol": "BTCUSDT", "timestamp": 1234567890}
        assert a._sign(params) == expected

    # ── connect() ─────────────────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_connect_sets_connected_true(self):
        a = _bn_adapter()
        a._client = _mock_client({
            "/fapi/v1/ping":    {},
            "/fapi/v2/account": {"totalWalletBalance": "10000"},
        })
        result = await a.connect()
        assert result is True
        assert a.is_connected is True

    @pytest.mark.asyncio
    async def test_connect_returns_false_on_network_error(self):
        a = _bn_adapter()

        async def _fail(*args, **kw):
            raise ConnectionError("network down")

        m = MagicMock()
        m.get  = AsyncMock(side_effect=_fail)
        m.post = AsyncMock(side_effect=_fail)
        m.aclose = AsyncMock()
        a._client = m
        result = await a.connect()
        assert result is False
        assert a.is_connected is False

    @pytest.mark.asyncio
    async def test_disconnect_clears_state(self):
        a = _bn_connected()
        await a.disconnect()
        assert a.is_connected is False

    # ── is_connected ──────────────────────────────────────────────────────────

    def test_not_connected_initially(self):
        assert _bn_adapter().is_connected is False

    # ── get_account_info() ────────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_get_account_info_returns_values(self):
        info = await _bn_connected().get_account_info()
        assert info.balance     == 50_000
        assert info.equity      == 51_000
        assert info.margin      == 5_000
        assert info.free_margin == 45_000
        assert info.currency    == "USDT"

    @pytest.mark.asyncio
    async def test_get_account_info_zeros_when_disconnected(self):
        assert (await _bn_adapter().get_account_info()).balance == 0

    # ── get_positions() ───────────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_get_positions_filters_flat(self):
        positions = await _bn_connected().get_positions()
        assert len(positions) == 1
        p = positions[0]
        assert p.symbol    == "BTCUSDT"
        assert p.direction == "long"
        assert p.quantity  == 0.5
        assert p.pnl       == 1000

    @pytest.mark.asyncio
    async def test_get_positions_empty_when_disconnected(self):
        assert await _bn_adapter().get_positions() == []

    # ── get_orders() ─────────────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_get_orders_returns_list(self):
        orders = await _bn_connected().get_orders()
        assert len(orders) == 1
        assert orders[0].direction == "sell"

    # ── place_order() ─────────────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_place_order_paper_mode_succeeds(self):
        a   = _bn_connected(paper_mode=True)
        req = OrderRequest(symbol="BTC", direction="buy", order_type="market", quantity=0.1)
        res = await a.place_order(req)
        assert res.success is True
        assert res.order_id == "PAPER-BN-0001"

    @pytest.mark.asyncio
    async def test_place_order_live_returns_order_id(self):
        a   = _bn_connected(paper_mode=False)
        req = OrderRequest(symbol="BTC", direction="buy", order_type="market", quantity=0.1)
        res = await a.place_order(req)
        assert res.success is True
        assert res.order_id == "202"

    @pytest.mark.asyncio
    async def test_place_order_bracket_sends_three_requests(self):
        a = _bn_connected(paper_mode=False)
        req = OrderRequest(
            symbol="BTC", direction="buy", order_type="market", quantity=0.1,
            stop_loss=58_000.0, take_profit=65_000.0,
        )
        await a.place_order(req)
        assert a._client.post.call_count >= 3   # entry + SL + TP

    @pytest.mark.asyncio
    async def test_place_order_api_error_code_returns_failure(self):
        a = _bn_connected(paper_mode=False)
        # Override POST to return a Binance error
        error_resp = _mock_resp({"code": -2010, "msg": "Account has insufficient balance"})
        a._client.post = AsyncMock(return_value=error_resp)
        req = OrderRequest(symbol="BTC", direction="buy", order_type="market", quantity=10.0)
        res = await a.place_order(req)
        assert res.success is False
        assert "insufficient" in (res.error_message or "").lower()

    @pytest.mark.asyncio
    async def test_place_order_unsupported_symbol_returns_failure(self):
        a   = _bn_connected(paper_mode=False)
        req = OrderRequest(symbol="NQ", direction="buy", order_type="market", quantity=1)
        res = await a.place_order(req)
        assert res.success is False

    # ── cancel / modify ───────────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_cancel_order_returns_false_no_symbol(self):
        # Generic cancel_order without symbol → False (Binance requires symbol)
        assert await _bn_connected().cancel_order("202") is False

    @pytest.mark.asyncio
    async def test_cancel_symbol_order_returns_true(self):
        assert await _bn_connected().cancel_symbol_order("BTC", "202") is True

    @pytest.mark.asyncio
    async def test_modify_order_not_supported_returns_false(self):
        assert await _bn_connected().modify_order("202", sl=59_000) is False

    # ── market data ───────────────────────────────────────────────────────────

    @pytest.mark.asyncio
    async def test_get_symbol_info_returns_data(self):
        info = await _bn_connected().get_symbol_info("BTC")
        assert info.symbol       == "BTCUSDT"
        assert info.min_quantity == 0.001
        assert info.tick_size    == pytest.approx(0.1)

    @pytest.mark.asyncio
    async def test_get_current_price_returns_bid_ask(self):
        price = await _bn_connected().get_current_price("BTC")
        assert price.bid    == 61_900
        assert price.ask    == 61_910
        assert price.symbol == "BTC"
