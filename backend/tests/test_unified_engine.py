"""
Tests for STEP 4: Unified Backtest Engine + DB persistence.

Coverage:
  1. BaseBacktestEngine — _check_trade_exit, _close_trade, _apply_date_filter
  2. Inheritance — all 3 engines extend BaseBacktestEngine
  3. BacktestRunRepository — save(), get_by_run_id(), list_recent()
  4. SignalRepository       — save(), save_many(), list_recent()
  5. Serialization          — _serialize handles datetimes, nested dataclasses
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from unittest.mock import AsyncMock, MagicMock, patch

import pandas as pd
import pytest

from backtest.base_engine import BaseBacktestEngine
from backtest.engine import BacktestEngine, BacktestTrade, BacktestResult, BacktestConfig
from backtest.continuation_engine import ContinuationBacktestEngine
from backtest.breakout_engine import BreakoutBacktestEngine
from db.backtest_repository import BacktestRunRepository, _serialize
from db.signal_repository import SignalRepository
from strategy_engine.continuation.signals import ContinuationConfig
from strategy_engine.breakout.signals import BreakoutConfig


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_trade(
    direction: str = "LONG",
    entry_price: float = 20_000.0,
    stop_loss: float = 19_800.0,
    take_profit_1: float = 20_400.0,
) -> BacktestTrade:
    return BacktestTrade(
        trade_id      = str(uuid.uuid4()),
        direction     = direction,
        entry_price   = entry_price,
        stop_loss     = stop_loss,
        take_profit_1 = take_profit_1,
        take_profit_2 = take_profit_1 + 200,
        planned_rr    = 2.0,
        contracts     = 1.0,
        entry_time    = datetime(2024, 1, 10, 9, 0, tzinfo=timezone.utc),
        initial_stop_loss = stop_loss,
    )


def _make_candle(high: float, low: float, close: float = None) -> dict:
    close = close or (high + low) / 2
    return {"open": close, "high": high, "low": low, "close": close, "volume": 1000}


def _make_result(strategy: str = "CONTINUATION") -> BacktestResult:
    """Build a minimal BacktestResult for repo tests."""
    trade = _make_trade()
    trade.exit_time  = datetime(2024, 1, 11, tzinfo=timezone.utc)
    trade.exit_price = 20_400.0
    trade.result     = "WIN"
    trade.pnl_points = 400.0
    trade.pnl_usd    = 8_000.0
    trade.achieved_rr = 2.0

    config = ContinuationConfig() if strategy == "CONTINUATION" else BreakoutConfig()

    return BacktestResult(
        run_id       = str(uuid.uuid4()),
        config       = config,              # type: ignore[arg-type]
        trades       = [trade],
        signals      = [],
        metrics      = {
            "total_trades": 1, "wins": 1, "losses": 0,
            "win_rate": 100.0, "profit_factor": 999.0,
            "max_drawdown_pct": 0.0, "total_pnl_usd": 8_000.0,
            "sharpe_ratio": 1.5,
        },
        equity_curve = [{"timestamp": "2024-01-11T00:00:00", "equity": 108_000.0}],
        started_at   = datetime(2024, 1, 10, tzinfo=timezone.utc),
        completed_at = datetime(2024, 1, 11, tzinfo=timezone.utc),
    )


# ── A minimal concrete engine for testing BaseBacktestEngine ──────────────────

class _ConcreteEngine(BaseBacktestEngine):
    """Minimal concrete engine to test base class methods."""
    strategy_name = "TEST"

    def __init__(self, be_trigger_r: float = 1.5, trail_trigger_r: float = 2.5,
                 point_value: float = 20.0):
        import types as _types
        self.config = _types.SimpleNamespace(
            be_trigger_r=be_trigger_r,
            trail_trigger_r=trail_trigger_r,
            point_value=point_value,
            symbol="NQ1!",
            ltf="1h",
            htf="1D",
        )
        self.run_id   = str(uuid.uuid4())
        self._progress_callback = None

    def run(self, ltf_df, htf_df):
        return self._empty_result(datetime.utcnow())


# ── Tests: BaseBacktestEngine._check_trade_exit ───────────────────────────────

class TestCheckTradeExit:
    def setup_method(self):
        self.engine = _ConcreteEngine(be_trigger_r=1.5, trail_trigger_r=2.5)

    def test_long_returns_none_when_price_stays_in_range(self):
        trade  = _make_trade("LONG", 20_000, 19_800, 20_400)
        candle = _make_candle(high=20_100, low=19_900)   # inside TP/SL
        assert self.engine._check_trade_exit(trade, candle, datetime.utcnow()) is None

    def test_long_sl_hit_returns_loss(self):
        trade  = _make_trade("LONG", 20_000, 19_800, 20_400)
        candle = _make_candle(high=19_900, low=19_700)   # low below SL
        result = self.engine._check_trade_exit(trade, candle, datetime.utcnow())
        assert result == "LOSS"

    def test_long_tp1_hit_returns_win(self):
        trade  = _make_trade("LONG", 20_000, 19_800, 20_400)
        candle = _make_candle(high=20_500, low=20_100)   # high above TP1
        result = self.engine._check_trade_exit(trade, candle, datetime.utcnow())
        assert result == "WIN"

    def test_long_be_move_at_1_5r(self):
        """SL should move to entry when price reaches 1.5R."""
        trade  = _make_trade("LONG", 20_000, 19_800, 20_400)
        # 1.5R target = 20_000 + 200 * 1.5 = 20_300
        candle = _make_candle(high=20_310, low=20_050)
        self.engine._check_trade_exit(trade, candle, datetime.utcnow())
        assert trade.stop_loss == 20_000  # moved to BE

    def test_long_trail_at_2_5r(self):
        """SL should lock +1R when price reaches 2.5R."""
        trade  = _make_trade("LONG", 20_000, 19_800, 20_400)
        # 2.5R target = 20_000 + 200 * 2.5 = 20_500
        candle = _make_candle(high=20_510, low=20_100)
        self.engine._check_trade_exit(trade, candle, datetime.utcnow())
        assert trade.stop_loss == 20_200  # locked at +1R (entry + risk)

    def test_long_trailed_sl_hit_returns_win(self):
        """After trailing, if SL is above entry and gets hit → WIN."""
        trade  = _make_trade("LONG", 20_000, 19_800, 20_400)
        # First candle trails
        self.engine._check_trade_exit(trade, _make_candle(20_510, 20_100), datetime.utcnow())
        assert trade.stop_loss == 20_200
        # Second candle hits trailing SL
        result = self.engine._check_trade_exit(trade, _make_candle(20_250, 20_150), datetime.utcnow())
        assert result == "WIN"

    def test_short_sl_hit_returns_loss(self):
        trade  = _make_trade("SHORT", 20_000, 20_200, 19_600)
        candle = _make_candle(high=20_300, low=20_100)
        result = self.engine._check_trade_exit(trade, candle, datetime.utcnow())
        assert result == "LOSS"

    def test_short_tp1_hit_returns_win(self):
        trade  = _make_trade("SHORT", 20_000, 20_200, 19_600)
        candle = _make_candle(high=19_700, low=19_500)
        result = self.engine._check_trade_exit(trade, candle, datetime.utcnow())
        assert result == "WIN"

    def test_short_be_move(self):
        trade  = _make_trade("SHORT", 20_000, 20_200, 19_600)
        # risk = 200, be at -1.5R → 20_000 - 300 = 19_700
        candle = _make_candle(high=19_800, low=19_680)
        self.engine._check_trade_exit(trade, candle, datetime.utcnow())
        assert trade.stop_loss == 20_000

    def test_zero_risk_returns_none(self):
        """Edge case: SL == entry → no exit logic."""
        trade       = _make_trade("LONG", 20_000, 20_000, 20_400)
        candle      = _make_candle(20_100, 19_900)
        assert self.engine._check_trade_exit(trade, candle, datetime.utcnow()) is None

    def test_breakeven_result_when_sl_equals_entry_and_hit(self):
        trade       = _make_trade("LONG", 20_000, 19_800, 20_400)
        # Move to BE first
        self.engine._check_trade_exit(trade, _make_candle(20_310, 20_050), datetime.utcnow())
        assert trade.stop_loss == 20_000
        # Now SL is at entry; price hits SL from below
        result = self.engine._check_trade_exit(trade, _make_candle(20_050, 19_980), datetime.utcnow())
        assert result == "BREAKEVEN"


# ── Tests: BaseBacktestEngine._close_trade ────────────────────────────────────

class TestCloseTrade:
    def setup_method(self):
        self.engine = _ConcreteEngine(point_value=20.0)

    def _close(self, trade, result):
        all_trades = []
        ts = datetime(2024, 1, 11, tzinfo=timezone.utc)
        return self.engine._close_trade(
            trade, result, _make_candle(20_500, 20_100), ts, all_trades
        ), all_trades

    def test_win_exit_at_tp1(self):
        trade = _make_trade("LONG", 20_000, 19_800, 20_400)
        t, trades = self._close(trade, "WIN")
        assert t.exit_price == 20_400
        assert t.result == "WIN"
        assert t.pnl_points == pytest.approx(400.0, abs=0.01)
        assert t.pnl_usd    == pytest.approx(400 * 1.0 * 20.0, abs=0.1)

    def test_loss_exit_at_sl(self):
        trade = _make_trade("LONG", 20_000, 19_800, 20_400)
        t, _ = self._close(trade, "LOSS")
        assert t.exit_price == 19_800
        assert t.pnl_points == pytest.approx(-200.0, abs=0.01)

    def test_breakeven_exit_at_entry(self):
        trade = _make_trade("LONG", 20_000, 19_800, 20_400)
        t, _ = self._close(trade, "BREAKEVEN")
        assert t.exit_price == 20_000
        assert t.pnl_points == pytest.approx(0.0, abs=0.01)

    def test_short_win_pnl_positive(self):
        trade = _make_trade("SHORT", 20_000, 20_200, 19_600)
        t, _ = self._close(trade, "WIN")
        assert t.pnl_points == pytest.approx(400.0, abs=0.01)
        assert t.pnl_usd    > 0

    def test_trade_appended_to_all_trades(self):
        trade = _make_trade()
        _, trades = self._close(trade, "WIN")
        assert len(trades) == 1
        assert trades[0] is trade

    def test_achieved_rr_calculated(self):
        trade = _make_trade("LONG", 20_000, 19_800, 20_400)
        t, _ = self._close(trade, "WIN")
        assert t.achieved_rr == pytest.approx(2.0, abs=0.01)


# ── Tests: _apply_date_filter ─────────────────────────────────────────────────

class TestApplyDateFilter:
    def _make_df(self) -> pd.DataFrame:
        idx = pd.date_range("2024-01-01", periods=10, freq="D", tz="UTC")
        return pd.DataFrame({"close": range(10)}, index=idx)

    def test_filter_from(self):
        df      = self._make_df()
        date_from = datetime(2024, 1, 5, tzinfo=timezone.utc)
        result  = BaseBacktestEngine._apply_date_filter(df, date_from, None)
        assert result.index.min() >= pd.Timestamp(date_from)

    def test_filter_to(self):
        df    = self._make_df()
        date_to = datetime(2024, 1, 5, tzinfo=timezone.utc)
        result = BaseBacktestEngine._apply_date_filter(df, None, date_to)
        assert result.index.max() <= pd.Timestamp(date_to)

    def test_tz_aware_datetime_does_not_raise(self):
        df = self._make_df()
        # Should not raise ValueError even though datetime already has tzinfo
        result = BaseBacktestEngine._apply_date_filter(
            df,
            datetime(2024, 1, 3, tzinfo=timezone.utc),
            datetime(2024, 1, 8, tzinfo=timezone.utc),
        )
        assert len(result) == 6

    def test_no_filter_returns_full_df(self):
        df     = self._make_df()
        result = BaseBacktestEngine._apply_date_filter(df, None, None)
        assert len(result) == len(df)


# ── Tests: all 3 engines inherit from BaseBacktestEngine ─────────────────────

class TestInheritance:
    def test_smc_engine_is_base(self):
        assert issubclass(BacktestEngine, BaseBacktestEngine)

    def test_continuation_engine_is_base(self):
        assert issubclass(ContinuationBacktestEngine, BaseBacktestEngine)

    def test_breakout_engine_is_base(self):
        assert issubclass(BreakoutBacktestEngine, BaseBacktestEngine)

    def test_strategy_name_smc(self):
        assert BacktestEngine.strategy_name == "SMC"

    def test_strategy_name_continuation(self):
        assert ContinuationBacktestEngine.strategy_name == "CONTINUATION"

    def test_strategy_name_breakout(self):
        assert BreakoutBacktestEngine.strategy_name == "BREAKOUT"

    def test_progress_callback_works_on_continuation(self):
        engine = ContinuationBacktestEngine(ContinuationConfig())
        calls  = []
        engine.set_progress_callback(lambda pct, msg: calls.append(pct))
        engine._report(42.0, "test")
        assert calls == [42.0]

    def test_progress_callback_works_on_breakout(self):
        engine = BreakoutBacktestEngine(BreakoutConfig())
        calls  = []
        engine.set_progress_callback(lambda pct, msg: calls.append(pct))
        engine._report(77.0, "test")
        assert calls == [77.0]


# ── Tests: serialization helper ──────────────────────────────────────────────

class TestSerialize:
    def test_datetime_becomes_iso_string(self):
        dt     = datetime(2024, 1, 10, 9, 0, tzinfo=timezone.utc)
        result = _serialize(dt)
        assert isinstance(result, str)
        assert "2024-01-10" in result

    def test_dataclass_becomes_dict(self):
        config = ContinuationConfig()
        result = _serialize(config)
        assert isinstance(result, dict)
        assert "symbol" in result
        assert "ema_fast" in result

    def test_list_recursed(self):
        result = _serialize([datetime(2024, 1, 1), 1, "x"])
        assert isinstance(result, list)
        assert isinstance(result[0], str)

    def test_nested_dataclass(self):
        from backtest.engine import BacktestTrade
        trade = _make_trade()
        result = _serialize(trade)
        assert isinstance(result, dict)
        assert result["direction"] == "LONG"
        assert isinstance(result["entry_time"], str)

    def test_none_passes_through(self):
        assert _serialize(None) is None

    def test_primitives_pass_through(self):
        assert _serialize(42)     == 42
        assert _serialize(3.14)   == 3.14
        assert _serialize("hello")== "hello"
        assert _serialize(True)   == True


# ── Tests: BacktestRunRepository (mocked AsyncSession) ───────────────────────

class TestBacktestRunRepository:
    def _mock_session(self):
        session = MagicMock()
        session.add         = MagicMock()
        session.flush       = AsyncMock()
        session.delete      = MagicMock()
        session.execute     = AsyncMock()
        return session

    @pytest.mark.asyncio
    async def test_save_creates_model_with_correct_fields(self):
        session = self._mock_session()
        repo    = BacktestRunRepository(session)
        result  = _make_result("CONTINUATION")

        run = await repo.save(result, strategy="CONTINUATION")

        assert run.run_id   == result.run_id
        assert run.strategy == "CONTINUATION"
        assert run.symbol   == result.config.symbol
        assert run.total_trades == 1
        assert run.account_blown is False
        assert run.status == "COMPLETED"
        session.add.assert_called_once_with(run)
        session.flush.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_save_blown_account_sets_status(self):
        session        = self._mock_session()
        repo           = BacktestRunRepository(session)
        result         = _make_result()
        result.account_blown = True

        run = await repo.save(result, strategy="CONTINUATION")

        assert run.account_blown is True
        assert run.status == "BLOWN"

    @pytest.mark.asyncio
    async def test_get_by_run_id_calls_execute(self):
        session = self._mock_session()
        mock_scalar = MagicMock()
        mock_scalar.scalar_one_or_none = MagicMock(return_value=None)
        session.execute = AsyncMock(return_value=mock_scalar)

        repo   = BacktestRunRepository(session)
        result = await repo.get_by_run_id("test-run-id")

        assert result is None
        session.execute.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_list_recent_calls_execute(self):
        session = self._mock_session()
        mock_scalar = MagicMock()
        mock_scalar.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
        session.execute = AsyncMock(return_value=mock_scalar)

        repo   = BacktestRunRepository(session)
        result = await repo.list_recent(strategy="CONTINUATION", limit=10)

        assert result == []
        session.execute.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_save_trades_json_is_list(self):
        session = self._mock_session()
        repo    = BacktestRunRepository(session)
        result  = _make_result()

        run = await repo.save(result, strategy="CONTINUATION")

        assert isinstance(run.trades_json, list)
        assert len(run.trades_json) == 1
        assert run.trades_json[0]["direction"] == "LONG"

    @pytest.mark.asyncio
    async def test_save_equity_curve_preserved(self):
        session = self._mock_session()
        repo    = BacktestRunRepository(session)
        result  = _make_result()

        run = await repo.save(result, strategy="CONTINUATION")

        assert run.equity_curve_json == result.equity_curve


# ── Tests: SignalRepository (mocked AsyncSession) ─────────────────────────────

class TestSignalRepository:
    def _mock_session(self):
        session         = MagicMock()
        session.add     = MagicMock()
        session.flush   = AsyncMock()
        session.execute = AsyncMock()
        return session

    def _sample_signal(self) -> Dict[str, Any]:
        return {
            "signal_id":         str(uuid.uuid4()),
            "strategy":          "CONTINUATION",
            "direction":         "LONG",
            "entry_price":       20_000.0,
            "stop_loss":         19_800.0,
            "take_profit_1":     20_400.0,
            "take_profit_2":     20_600.0,
            "rr_ratio":          2.0,
            "confluence_score":  65.0,
            "active_confluences":["EMA_STACK", "VOLUME_SPIKE"],
            "session":           "LONDON",
            "timestamp":         "2024-01-10T09:00:00",
        }

    @pytest.mark.asyncio
    async def test_save_creates_row(self):
        session = self._mock_session()
        repo    = SignalRepository(session)
        sig     = self._sample_signal()

        row = await repo.save(sig, strategy="CONTINUATION", symbol="NQ1!")

        assert row.signal_id   == sig["signal_id"]
        assert row.strategy    == "CONTINUATION"
        assert row.symbol      == "NQ1!"
        assert row.direction   == "LONG"
        assert float(row.entry_price) == 20_000.0
        assert row.source      == "LIVE"
        session.add.assert_called_once_with(row)

    @pytest.mark.asyncio
    async def test_save_many_adds_all(self):
        session = self._mock_session()
        repo    = SignalRepository(session)
        signals = [self._sample_signal() for _ in range(3)]

        rows = await repo.save_many(signals, strategy="CONTINUATION", symbol="NQ1!")

        assert len(rows) == 3
        assert session.add.call_count == 3
        session.flush.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_save_many_sets_backtest_run_id(self):
        session = self._mock_session()
        repo    = SignalRepository(session)
        run_id  = str(uuid.uuid4())
        signals = [self._sample_signal()]

        rows = await repo.save_many(
            signals, strategy="CONTINUATION", symbol="NQ1!",
            backtest_run_id=run_id, source="BACKTEST",
        )

        assert rows[0].backtest_run_id == run_id
        assert rows[0].source == "BACKTEST"

    @pytest.mark.asyncio
    async def test_list_recent_calls_execute(self):
        session = self._mock_session()
        mock_result = MagicMock()
        mock_result.scalars = MagicMock(
            return_value=MagicMock(all=MagicMock(return_value=[]))
        )
        session.execute = AsyncMock(return_value=mock_result)

        repo   = SignalRepository(session)
        result = await repo.list_recent(strategy="BREAKOUT", limit=10)

        assert result == []
        session.execute.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_save_with_null_tp2(self):
        session = self._mock_session()
        repo    = SignalRepository(session)
        sig     = self._sample_signal()
        sig["take_profit_2"] = None

        row = await repo.save(sig, strategy="CONTINUATION", symbol="NQ1!")
        assert row.take_profit_2 is None
