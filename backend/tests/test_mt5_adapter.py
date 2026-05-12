"""
Unit tests for MT5Adapter.

MetaTrader5 is not available on macOS / CI — the whole module is mocked
so these tests run everywhere without a real MT5 terminal.
"""

from __future__ import annotations

import sys
import types
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# ── Build a fake MetaTrader5 module so the adapter can be imported ────────────
_fake_mt5 = types.ModuleType("MetaTrader5")

# Constants
_fake_mt5.ORDER_TYPE_BUY        = 0
_fake_mt5.ORDER_TYPE_SELL       = 1
_fake_mt5.ORDER_TYPE_BUY_LIMIT  = 2
_fake_mt5.ORDER_TYPE_SELL_LIMIT = 3
_fake_mt5.ORDER_TYPE_BUY_STOP   = 4
_fake_mt5.ORDER_TYPE_SELL_STOP  = 5
_fake_mt5.TRADE_ACTION_DEAL     = 1
_fake_mt5.TRADE_ACTION_PENDING  = 5
_fake_mt5.TRADE_ACTION_SLTP     = 6
_fake_mt5.ORDER_FILLING_IOC     = 1
_fake_mt5.TRADE_RETCODE_DONE    = 10009

# Functions — defaults that return None (tests override per case)
for _fn in (
    "initialize", "shutdown", "terminal_info", "account_info", "last_error",
    "positions_get", "orders_get", "symbol_info", "symbol_info_tick", "order_send",
):
    setattr(_fake_mt5, _fn, MagicMock(return_value=None))

sys.modules["MetaTrader5"] = _fake_mt5

# Now import the adapter (it will see the fake module)
from broker.adapters.mt5_adapter import MT5Adapter  # noqa: E402
from broker.abstract_broker import OrderRequest      # noqa: E402


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_adapter(paper_mode: bool = True) -> MT5Adapter:
    return MT5Adapter(
        login=12345,
        password="test_pass",
        server="Demo-Broker",
        paper_mode=paper_mode,
    )


def _account_info_mock(**kwargs):
    """Return a MagicMock with account_info attributes."""
    m = MagicMock()
    m.login    = kwargs.get("login", 12345)
    m.server   = kwargs.get("server", "Demo-Broker")
    m.balance  = kwargs.get("balance", 10_000.0)
    m.equity   = kwargs.get("equity",  10_000.0)
    m.margin   = kwargs.get("margin",  0.0)
    m.margin_free = kwargs.get("margin_free", 10_000.0)
    m.currency = kwargs.get("currency", "USD")
    return m


def _tick_mock(bid=24_000.0, ask=24_001.0, time_=1_700_000_000):
    m = MagicMock()
    m.bid  = bid
    m.ask  = ask
    m.time = time_
    return m


def _symbol_info_mock():
    m = MagicMock()
    m.volume_min      = 0.01
    m.volume_step     = 0.01
    m.volume_initial  = 0.0
    m.point           = 0.01
    m.trade_contract_size = 100_000.0
    m.margin_initial  = 1_000.0
    return m


def _order_result_mock(retcode=10009, order=99001, price=24_000.5, comment="done"):
    m = MagicMock()
    m.retcode = retcode
    m.order   = order
    m.price   = price
    m.comment = comment
    return m


def _position_mock(
    ticket=1001, symbol="US100", ptype=0,
    volume=0.1, price_open=24_000.0, price_current=24_050.0,
    profit=500.0, sl=23_900.0, tp=24_200.0,
):
    m = MagicMock()
    m.ticket        = ticket
    m.symbol        = symbol
    m.type          = ptype
    m.volume        = volume
    m.price_open    = price_open
    m.price_current = price_current
    m.profit        = profit
    m.sl            = sl
    m.tp            = tp
    return m


# ── Tests: connect / disconnect ───────────────────────────────────────────────

@pytest.mark.asyncio
async def test_connect_success():
    adapter = _make_adapter()
    _fake_mt5.initialize.return_value = True
    _fake_mt5.account_info.return_value = _account_info_mock()

    ok = await adapter.connect()

    assert ok is True
    assert adapter._connected is True


@pytest.mark.asyncio
async def test_connect_failure_returns_false():
    adapter = _make_adapter()
    _fake_mt5.initialize.return_value = False
    _fake_mt5.last_error.return_value = (1, "connection refused")

    ok = await adapter.connect()

    assert ok is False
    assert adapter._connected is False


@pytest.mark.asyncio
async def test_disconnect_calls_shutdown():
    adapter = _make_adapter()
    adapter._connected = True
    _fake_mt5.shutdown.return_value = None

    await adapter.disconnect()

    _fake_mt5.shutdown.assert_called_once()
    assert adapter._connected is False


# ── Tests: is_connected ───────────────────────────────────────────────────────

def test_is_connected_true_when_terminal_available():
    adapter = _make_adapter()
    adapter._connected = True
    _fake_mt5.terminal_info.return_value = MagicMock()

    assert adapter.is_connected is True


def test_is_connected_false_when_not_initialized():
    adapter = _make_adapter()
    adapter._connected = False

    assert adapter.is_connected is False


# ── Tests: get_account_info ───────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_account_info_connected():
    adapter = _make_adapter()
    adapter._connected = True
    _fake_mt5.terminal_info.return_value = MagicMock()
    _fake_mt5.account_info.return_value = _account_info_mock(
        balance=50_000.0, equity=51_000.0, margin=5_000.0, margin_free=46_000.0
    )

    info = await adapter.get_account_info()

    assert info.balance == 50_000.0
    assert info.equity  == 51_000.0
    assert info.margin  == 5_000.0
    assert info.free_margin == 46_000.0
    assert info.currency == "USD"


@pytest.mark.asyncio
async def test_get_account_info_not_connected_returns_zeros():
    adapter = _make_adapter()
    adapter._connected = False

    info = await adapter.get_account_info()

    assert info.balance == 0
    assert info.equity  == 0


# ── Tests: get_positions ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_positions_returns_list():
    adapter = _make_adapter()
    adapter._connected = True
    _fake_mt5.terminal_info.return_value = MagicMock()
    _fake_mt5.positions_get.return_value = [
        _position_mock(ticket=1001, ptype=0, volume=0.1, profit=250.0),
        _position_mock(ticket=1002, ptype=1, volume=0.2, profit=-100.0),
    ]

    positions = await adapter.get_positions()

    assert len(positions) == 2
    assert positions[0].id        == "1001"
    assert positions[0].direction == "long"
    assert positions[0].quantity  == 0.1
    assert positions[0].pnl       == 250.0
    assert positions[1].direction == "short"


@pytest.mark.asyncio
async def test_get_positions_empty_when_none():
    adapter = _make_adapter()
    adapter._connected = True
    _fake_mt5.terminal_info.return_value = MagicMock()
    _fake_mt5.positions_get.return_value = None

    positions = await adapter.get_positions()

    assert positions == []


@pytest.mark.asyncio
async def test_get_positions_not_connected():
    adapter = _make_adapter()
    adapter._connected = False

    positions = await adapter.get_positions()

    assert positions == []


# ── Tests: place_order (paper mode) ──────────────────────────────────────────

@pytest.mark.asyncio
async def test_place_order_paper_mode_always_succeeds():
    adapter = _make_adapter(paper_mode=True)
    order = OrderRequest(
        symbol="NQ", direction="buy", order_type="market", quantity=1.0,
        price=24_000.0, stop_loss=23_900.0, take_profit=24_200.0,
    )

    result = await adapter.place_order(order)

    assert result.success is True
    assert result.order_id is not None
    # MT5 order_send must NOT be called in paper mode
    _fake_mt5.order_send.assert_not_called()


# ── Tests: place_order (live mode) ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_place_order_live_success():
    adapter = _make_adapter(paper_mode=False)
    adapter._connected = True
    _fake_mt5.terminal_info.return_value = MagicMock()
    _fake_mt5.symbol_info_tick.return_value = _tick_mock(bid=24_000.0, ask=24_001.0)
    _fake_mt5.symbol_info.return_value = _symbol_info_mock()
    _fake_mt5.order_send.return_value = _order_result_mock(
        retcode=10009, order=99001, price=24_001.0
    )

    order = OrderRequest(
        symbol="NQ", direction="buy", order_type="market",
        quantity=0.1, stop_loss=23_900.0, take_profit=24_200.0,
    )

    result = await adapter.place_order(order)

    assert result.success is True
    assert result.order_id == "99001"
    assert result.filled_price == 24_001.0


@pytest.mark.asyncio
async def test_place_order_live_mt5_error():
    adapter = _make_adapter(paper_mode=False)
    adapter._connected = True
    _fake_mt5.terminal_info.return_value = MagicMock()
    _fake_mt5.symbol_info_tick.return_value = _tick_mock()
    _fake_mt5.symbol_info.return_value = _symbol_info_mock()
    _fake_mt5.order_send.return_value = _order_result_mock(
        retcode=10006, comment="requote"
    )

    order = OrderRequest(
        symbol="NQ", direction="buy", order_type="market", quantity=0.1,
    )

    result = await adapter.place_order(order)

    assert result.success is False
    assert "10006" in result.error_message


@pytest.mark.asyncio
async def test_place_order_live_not_connected():
    adapter = _make_adapter(paper_mode=False)
    adapter._connected = False

    order = OrderRequest(symbol="NQ", direction="buy", order_type="market", quantity=1.0)
    result = await adapter.place_order(order)

    assert result.success is False
    assert "not connected" in result.error_message.lower()


# ── Tests: cancel_order ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_cancel_order_success():
    adapter = _make_adapter(paper_mode=False)
    adapter._connected = True
    _fake_mt5.terminal_info.return_value = MagicMock()
    _fake_mt5.order_send.return_value = _order_result_mock(retcode=10009)

    ok = await adapter.cancel_order("12345")

    assert ok is True


@pytest.mark.asyncio
async def test_cancel_order_not_connected():
    adapter = _make_adapter()
    adapter._connected = False

    ok = await adapter.cancel_order("12345")

    assert ok is False


# ── Tests: modify_order ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_modify_order_position():
    adapter = _make_adapter(paper_mode=False)
    adapter._connected = True
    _fake_mt5.terminal_info.return_value = MagicMock()
    pos = _position_mock(ticket=1001, sl=23_900.0, tp=24_200.0)
    _fake_mt5.positions_get.return_value = [pos]
    _fake_mt5.order_send.return_value = _order_result_mock(retcode=10009)

    ok = await adapter.modify_order("1001", sl=23_950.0, tp=24_300.0)

    assert ok is True


@pytest.mark.asyncio
async def test_modify_order_not_connected():
    adapter = _make_adapter()
    adapter._connected = False

    ok = await adapter.modify_order("1001", sl=100.0)

    assert ok is False


# ── Tests: get_symbol_info ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_symbol_info_connected():
    adapter = _make_adapter()
    adapter._connected = True
    _fake_mt5.terminal_info.return_value = MagicMock()
    _fake_mt5.symbol_info.return_value = _symbol_info_mock()

    info = await adapter.get_symbol_info("NQ")

    assert info.symbol == "US100"
    assert info.min_quantity == 0.01
    assert info.contract_size == 100_000.0


@pytest.mark.asyncio
async def test_get_symbol_info_not_connected_returns_defaults():
    adapter = _make_adapter()
    adapter._connected = False

    info = await adapter.get_symbol_info("NQ")

    assert info.symbol == "US100"
    assert info.min_quantity == 0.01


# ── Tests: get_current_price ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_current_price_success():
    adapter = _make_adapter()
    adapter._connected = True
    _fake_mt5.terminal_info.return_value = MagicMock()
    _fake_mt5.symbol_info_tick.return_value = _tick_mock(bid=24_010.0, ask=24_011.0)

    price = await adapter.get_current_price("NQ")

    assert price.bid == 24_010.0
    assert price.ask == 24_011.0
    assert price.mid == 24_010.5
    assert price.symbol == "NQ"


@pytest.mark.asyncio
async def test_get_current_price_not_connected_raises():
    adapter = _make_adapter()
    adapter._connected = False

    with pytest.raises(RuntimeError, match="not connected"):
        await adapter.get_current_price("NQ")


# ── Tests: get_status ─────────────────────────────────────────────────────────

def test_get_status_includes_mt5_available():
    adapter = _make_adapter()
    status = adapter.get_status()

    assert "mt5_available" in status
    assert status["broker"] == "mt5"
    assert status["paper_mode"] is True


# ── Tests: symbol_map integration ─────────────────────────────────────────────

def test_nq_resolves_to_us100_for_mt5():
    from broker.symbol_map import resolve
    assert resolve("NQ", "mt5") == "US100"


def test_btc_resolves_to_btcusdt_for_binance():
    from broker.symbol_map import resolve
    assert resolve("BTC", "binance") == "BTCUSDT"


def test_unknown_symbol_raises():
    from broker.symbol_map import resolve
    with pytest.raises(ValueError, match="Unknown SmartFlow symbol"):
        resolve("XYZABC", "mt5")


def test_unsupported_broker_raises():
    from broker.symbol_map import resolve
    with pytest.raises(ValueError, match="Unknown broker"):
        resolve("NQ", "nonexistent_broker")


def test_nq_not_supported_on_binance():
    from broker.symbol_map import resolve
    with pytest.raises(ValueError, match="not supported"):
        resolve("NQ", "binance")


# ── Tests: BrokerManager ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_broker_manager_paper_mode_bypasses_broker():
    from broker.broker_manager import BrokerManager

    manager = BrokerManager(global_paper_mode=True)
    mock_broker = MagicMock()
    mock_broker.is_connected = True
    manager.register("mock", mock_broker)
    manager.set_strategy_route("SMC", "mock")

    order = OrderRequest(symbol="NQ", direction="buy", order_type="market", quantity=1.0)
    result = await manager.place_order_for_strategy("SMC", order)

    assert result.success is True
    mock_broker.place_order.assert_not_called()


@pytest.mark.asyncio
async def test_broker_manager_failover():
    from broker.broker_manager import BrokerManager

    manager = BrokerManager(global_paper_mode=False)

    primary = MagicMock()
    primary.is_connected = False

    backup = MagicMock()
    backup.is_connected = True
    backup.place_order = AsyncMock(
        return_value=MagicMock(success=True, order_id="BACKUP-001")
    )

    manager.register("primary", primary)
    manager.register("backup",  backup)
    manager.set_strategy_route("SMC", "primary")

    order = OrderRequest(symbol="NQ", direction="buy", order_type="market", quantity=1.0)
    result = await manager.place_order_for_strategy("SMC", order)

    assert result.success is True
    backup.place_order.assert_called_once()


@pytest.mark.asyncio
async def test_broker_manager_no_broker_returns_error():
    from broker.broker_manager import BrokerManager

    manager = BrokerManager(global_paper_mode=False)
    order = OrderRequest(symbol="NQ", direction="buy", order_type="market", quantity=1.0)
    result = await manager.place_order_for_strategy("SMC", order)

    assert result.success is False
    assert "No connected broker" in result.error_message


@pytest.mark.asyncio
async def test_broker_manager_aggregate_positions():
    from broker.broker_manager import BrokerManager
    from broker.abstract_broker import Position

    manager = BrokerManager(global_paper_mode=True)

    broker_a = MagicMock()
    broker_a.is_connected = True
    broker_a.get_positions = AsyncMock(return_value=[
        Position("1", "NQ", "long", 1.0, 24000.0, 24100.0, 2000.0)
    ])

    broker_b = MagicMock()
    broker_b.is_connected = True
    broker_b.get_positions = AsyncMock(return_value=[
        Position("2", "EURUSD", "short", 0.1, 1.1200, 1.1150, 50.0)
    ])

    manager.register("ibkr", broker_a)
    manager.register("mt5",  broker_b)

    all_positions = await manager.get_all_positions()

    assert len(all_positions) == 2
    symbols = {p["symbol"] for p in all_positions}
    assert "NQ" in symbols
    assert "EURUSD" in symbols
