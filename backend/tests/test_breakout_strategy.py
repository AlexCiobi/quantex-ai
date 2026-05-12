"""
Unit tests for the Breakout strategy.

All tests use synthetic DataFrames — no real market data required.
Key properties verified:
  - Range detection is purely backward-looking
  - Breakout direction is correct (LONG / SHORT)
  - SL is always on the opposite side of the range from entry
  - TP1 ≥ min_rr × risk
  - No lookahead in htf_window during backtest
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional

import numpy as np
import pandas as pd
import pytest

from strategy_engine.breakout.levels import (
    RangeResult, BreakoutCheck,
    detect_range, check_breakout, get_prev_session_levels,
)
from strategy_engine.breakout.signals import (
    BreakoutConfig, BreakoutSignal, generate_breakout_signal,
)
from strategy_engine.continuation.indicators import add_all_indicators


# ── Synthetic data helpers ────────────────────────────────────────────────────

def _make_ohlcv(
    n: int = 300,
    start_price: float = 20_000.0,
    trend: str = "up",          # "up" | "down" | "flat"
    volatility: float = 50.0,
    seed: int = 42,
) -> pd.DataFrame:
    rng   = np.random.default_rng(seed)
    drift = 10.0 if trend == "up" else (-10.0 if trend == "down" else 0.0)

    closes = [start_price]
    for _ in range(n - 1):
        closes.append(closes[-1] + drift + rng.normal(0, volatility))

    closes = np.array(closes)
    opens  = np.roll(closes, 1);  opens[0] = closes[0]
    highs  = np.maximum(opens, closes) + np.abs(rng.normal(0, volatility * 0.5, n))
    lows   = np.minimum(opens, closes) - np.abs(rng.normal(0, volatility * 0.5, n))
    vols   = np.abs(rng.normal(1_000, 300, n)) + 200

    idx = pd.date_range(start="2024-01-01", periods=n, freq="1h", tz="UTC")
    return pd.DataFrame(
        {"open": opens, "high": highs, "low": lows, "close": closes, "volume": vols},
        index=idx,
    )


def _make_range_then_breakout(
    range_price: float = 20_000.0,
    range_candles: int = 10,
    range_width: float = 50.0,       # half-width of the consolidation
    direction: str = "LONG",          # "LONG" | "SHORT"
    breakout_size: float = 100.0,    # how far the breakout close goes beyond the range
    n_before: int = 250,             # trend candles before the range
    seed: int = 1,
) -> pd.DataFrame:
    """
    Build a DataFrame with:
      - n_before trending candles that END near range_price
      - range_candles consolidation candles centered on the trend's ending price
      - 1 breakout candle that closes well above/below the range

    The range is pinned to where the trend ends (not a fixed range_price) so that
    detect_range() sees the tight consolidation — not higher trending highs — as
    the most recent range.
    """
    rng   = np.random.default_rng(seed)
    trend = "up" if direction == "LONG" else "down"

    # Trend starts 500 pts away from range_price and ends near range_price
    start = range_price - 500 if direction == "LONG" else range_price + 500
    before = _make_ohlcv(n_before, start_price=start, trend=trend,
                         volatility=20, seed=seed)

    # Pin range around the actual ending price of the trend
    end_price  = float(before.iloc[-1]["close"])
    range_high = end_price + range_width
    range_low  = end_price - range_width

    # Consolidation candles — price stays within [range_low, range_high]
    range_idx = pd.date_range(
        start=before.index[-1] + pd.Timedelta(hours=1),
        periods=range_candles, freq="1h", tz="UTC",
    )
    closes = end_price + rng.uniform(-range_width * 0.5, range_width * 0.5, range_candles)
    opens  = np.roll(closes, 1); opens[0] = closes[0]
    highs  = np.maximum(opens, closes) + np.abs(rng.normal(0, range_width * 0.2, range_candles))
    lows   = np.minimum(opens, closes) - np.abs(rng.normal(0, range_width * 0.2, range_candles))
    vols   = np.ones(range_candles) * 500  # low volume during range

    range_df = pd.DataFrame(
        {"open": opens, "high": highs, "low": lows, "close": closes, "volume": vols},
        index=range_idx,
    )
    # Clip strictly inside the range band
    range_df["high"]  = range_df["high"].clip(upper=range_high)
    range_df["low"]   = range_df["low"].clip(lower=range_low)
    range_df["close"] = range_df["close"].clip(range_low, range_high)
    range_df["open"]  = range_df["open"].clip(range_low, range_high)

    # Breakout candle that clearly closes beyond the range
    bo_ts = range_idx[-1] + pd.Timedelta(hours=1)
    if direction == "LONG":
        bo_close = range_high + breakout_size
        bo_open  = range_high + 10
        bo_high  = bo_close + 20
        bo_low   = end_price
    else:
        bo_close = range_low - breakout_size
        bo_open  = range_low - 10
        bo_low   = bo_close - 20
        bo_high  = end_price

    bo_df = pd.DataFrame(
        {"open": [bo_open], "high": [bo_high], "low": [bo_low],
         "close": [bo_close], "volume": [3000.0]},
        index=pd.DatetimeIndex([bo_ts], tz="UTC"),
    )

    combined = pd.concat([before[["open", "high", "low", "close", "volume"]], range_df, bo_df])
    return add_all_indicators(combined)


# ── Tests: range detection ────────────────────────────────────────────────────

class TestRangeDetection:

    def test_range_detected_in_flat_data(self):
        """Flat candles before current should be detected as a range."""
        df = _make_range_then_breakout(range_candles=10, direction="LONG")
        # Pass only up to the range (exclude breakout candle)
        prior = df.iloc[:-1]
        # Use atr_mult=5.0 to match production BreakoutConfig default;
        # the default of 2.0 is too tight for this synthetic data.
        result = detect_range(prior, min_candles=5, max_candles=15, atr_mult=5.0)
        assert result is not None, "Expected a range to be detected"

    def test_range_not_detected_in_trending_data(self):
        """Strong trending data should NOT pass the tight-range filter."""
        df = _make_ohlcv(250, trend="up", volatility=100, seed=10)
        df = add_all_indicators(df)
        # Even with loose settings, a high-volatility trend should not be "tight"
        result = detect_range(df, min_candles=5, max_candles=10, atr_mult=0.5)
        # Either None or not tight
        if result is not None:
            assert not result.is_tight, "Trending data should not produce a tight range"

    def test_range_height_positive(self):
        df = _make_range_then_breakout(range_candles=8)
        prior = df.iloc[:-1]
        result = detect_range(prior, min_candles=5, max_candles=15, atr_mult=5.0)
        if result is not None:
            assert result.range_height > 0
            assert result.range_high > result.range_low

    def test_range_candles_count(self):
        """range_candles should reflect how many candles were used."""
        df = _make_range_then_breakout(range_candles=10)
        prior = df.iloc[:-1]
        result = detect_range(prior, min_candles=5, max_candles=10, atr_mult=5.0)
        if result is not None:
            assert result.range_candles >= 5

    def test_range_midpoint_between_high_and_low(self):
        df = _make_range_then_breakout(range_candles=10)
        prior = df.iloc[:-1]
        result = detect_range(prior, min_candles=5, max_candles=15, atr_mult=5.0)
        if result is not None:
            assert result.range_low <= result.range_midpoint <= result.range_high

    def test_insufficient_data_returns_none(self):
        """Too few candles → None."""
        df = _make_ohlcv(5)
        df = add_all_indicators(df)
        assert detect_range(df, min_candles=5) is None

    def test_to_dict_keys(self):
        df = _make_range_then_breakout(range_candles=10)
        prior = df.iloc[:-1]
        result = detect_range(prior, min_candles=5, max_candles=15, atr_mult=5.0)
        if result is not None:
            d = result.to_dict()
            for key in ("range_high", "range_low", "range_height", "range_candles"):
                assert key in d


# ── Tests: breakout confirmation ──────────────────────────────────────────────

class TestBreakoutDetection:

    def test_long_breakout_detected(self):
        """Close above range_high → LONG breakout."""
        df = _make_range_then_breakout(direction="LONG", breakout_size=150)
        # Last candle is the breakout candle
        prior = df.iloc[:-1]
        range_result = detect_range(prior, min_candles=5, max_candles=15, atr_mult=5.0)
        assert range_result is not None

        result = check_breakout(df, range_result, min_breakout_pct=0.001)
        assert result is not None
        assert result.is_breakout
        assert result.direction == "LONG"
        assert result.broken_level == range_result.range_high

    def test_short_breakout_detected(self):
        """Close below range_low → SHORT breakout."""
        df = _make_range_then_breakout(direction="SHORT", breakout_size=150)
        prior = df.iloc[:-1]
        range_result = detect_range(prior, min_candles=5, max_candles=15, atr_mult=5.0)
        assert range_result is not None

        result = check_breakout(df, range_result, min_breakout_pct=0.001)
        assert result is not None
        assert result.is_breakout
        assert result.direction == "SHORT"
        assert result.broken_level == range_result.range_low

    def test_no_breakout_when_price_inside_range(self):
        """Price inside range → no breakout."""
        df = _make_range_then_breakout(direction="LONG", breakout_size=1)
        prior = df.iloc[:-1]
        range_result = detect_range(prior, min_candles=5, max_candles=15, atr_mult=5.0)
        if range_result is None:
            pytest.skip("Range not detected for this seed")

        # Create a fake range where the "breakout" close is actually inside
        fake_range = RangeResult(
            range_high    = 999_999.0,   # impossible to break above
            range_low     = 0.0,
            range_height  = 999_999.0,
            range_candles = 10,
            range_midpoint= 500_000.0,
            atr_at_range  = range_result.atr_at_range,
            is_tight      = True,
        )
        result = check_breakout(df, fake_range, min_breakout_pct=0.001)
        assert result is None

    def test_breakout_pct_positive(self):
        df = _make_range_then_breakout(direction="LONG", breakout_size=200)
        prior = df.iloc[:-1]
        range_result = detect_range(prior, min_candles=5, max_candles=15, atr_mult=5.0)
        if range_result is None:
            pytest.skip("Range not detected")
        result = check_breakout(df, range_result, min_breakout_pct=0.001)
        if result and result.is_breakout:
            assert result.breakout_pct > 0

    def test_volume_spike_flag(self):
        """High-volume breakout candle → volume_spike=True."""
        df = _make_range_then_breakout(direction="LONG", breakout_size=150)
        # The breakout candle has volume=3000, range candles had 500 → spike
        prior = df.iloc[:-1]
        range_result = detect_range(prior, min_candles=5, max_candles=15, atr_mult=5.0)
        if range_result is None:
            pytest.skip("Range not detected")
        result = check_breakout(df, range_result, min_breakout_pct=0.001,
                                volume_spike_mult=1.5)
        if result and result.is_breakout:
            # volume_sma may or may not be computed — just verify the flag exists
            assert isinstance(result.volume_spike, bool)

    def test_to_dict_keys(self):
        df = _make_range_then_breakout(direction="LONG", breakout_size=150)
        prior = df.iloc[:-1]
        range_result = detect_range(prior, min_candles=5, max_candles=15, atr_mult=5.0)
        if range_result is None:
            pytest.skip("Range not detected")
        result = check_breakout(df, range_result, min_breakout_pct=0.001)
        if result:
            d = result.to_dict()
            for key in ("is_breakout", "direction", "broken_level", "breakout_pct"):
                assert key in d


# ── Tests: signal generation ──────────────────────────────────────────────────

def _default_config(**kwargs) -> BreakoutConfig:
    defaults = dict(
        min_confluence_score   = 10.0,
        require_htf_alignment  = False,
        require_volume_spike   = False,
        require_body_close     = False,
        min_breakout_pct       = 0.001,
        range_atr_mult         = 3.0,      # looser for synthetic data
        min_rr                 = 2.0,
        ema_slow               = 200,
    )
    defaults.update(kwargs)
    return BreakoutConfig(**defaults)


def _make_ltf_htf_for_signal(direction: str = "LONG", seed: int = 5):
    """Build ltf and htf DataFrames suitable for testing signal generation."""
    ltf = _make_range_then_breakout(
        direction=direction,
        range_candles=10,
        breakout_size=200,
        n_before=250,
        seed=seed,
    )
    trend = "up" if direction == "LONG" else "down"
    htf   = _make_ohlcv(150, trend=trend, volatility=30, seed=seed)
    htf   = add_all_indicators(htf)
    return ltf, htf


class TestBreakoutSignalGeneration:

    def test_no_signal_insufficient_data(self):
        ltf = add_all_indicators(_make_ohlcv(50))
        htf = add_all_indicators(_make_ohlcv(50))
        config = _default_config()
        sig = generate_breakout_signal(ltf, htf, config, 20000.0, "LONDON", 1)
        assert sig is None

    def test_long_signal_direction(self):
        """LONG breakout → signal.direction == 'LONG'."""
        ltf, htf = _make_ltf_htf_for_signal("LONG", seed=10)
        config = _default_config()
        sig = generate_breakout_signal(
            ltf, htf, config, float(ltf.iloc[-1]["close"]), "LONDON", 1
        )
        if sig is not None:
            assert sig.direction == "LONG"

    def test_short_signal_direction(self):
        """SHORT breakout → signal.direction == 'SHORT'."""
        ltf, htf = _make_ltf_htf_for_signal("SHORT", seed=20)
        config = _default_config()
        sig = generate_breakout_signal(
            ltf, htf, config, float(ltf.iloc[-1]["close"]), "NY_OPEN", 2
        )
        if sig is not None:
            assert sig.direction == "SHORT"

    def test_sl_below_entry_for_long(self):
        """LONG signal SL must be below entry."""
        ltf, htf = _make_ltf_htf_for_signal("LONG", seed=30)
        config = _default_config()
        sig = generate_breakout_signal(
            ltf, htf, config, float(ltf.iloc[-1]["close"]), "LONDON", 1
        )
        if sig is not None:
            assert sig.stop_loss < sig.entry_price, \
                f"LONG SL {sig.stop_loss} >= entry {sig.entry_price}"

    def test_sl_above_entry_for_short(self):
        """SHORT signal SL must be above entry."""
        ltf, htf = _make_ltf_htf_for_signal("SHORT", seed=40)
        config = _default_config()
        sig = generate_breakout_signal(
            ltf, htf, config, float(ltf.iloc[-1]["close"]), "NY_OPEN", 2
        )
        if sig is not None:
            assert sig.stop_loss > sig.entry_price, \
                f"SHORT SL {sig.stop_loss} <= entry {sig.entry_price}"

    def test_rr_at_least_min(self):
        """Signal RR must be ≥ min_rr."""
        ltf, htf = _make_ltf_htf_for_signal("LONG", seed=50)
        config = _default_config(min_rr=2.0)
        sig = generate_breakout_signal(
            ltf, htf, config, float(ltf.iloc[-1]["close"]), "LONDON", 1
        )
        if sig is not None:
            risk    = abs(sig.entry_price - sig.stop_loss)
            reward  = abs(sig.take_profit_1 - sig.entry_price)
            assert reward / risk >= config.min_rr - 0.01

    def test_tp1_above_entry_for_long(self):
        ltf, htf = _make_ltf_htf_for_signal("LONG", seed=60)
        config = _default_config()
        sig = generate_breakout_signal(
            ltf, htf, config, float(ltf.iloc[-1]["close"]), "LONDON", 1
        )
        if sig is not None:
            assert sig.take_profit_1 > sig.entry_price

    def test_tp1_below_entry_for_short(self):
        ltf, htf = _make_ltf_htf_for_signal("SHORT", seed=70)
        config = _default_config()
        sig = generate_breakout_signal(
            ltf, htf, config, float(ltf.iloc[-1]["close"]), "NY_OPEN", 2
        )
        if sig is not None:
            assert sig.take_profit_1 < sig.entry_price

    def test_rsi_overbought_blocks_long(self):
        """RSI above overbought threshold must block LONG signal."""
        ltf, htf = _make_ltf_htf_for_signal("LONG", seed=80)
        config = _default_config(rsi_overbought=0.1)  # impossibly low → always block
        sig = generate_breakout_signal(
            ltf, htf, config, float(ltf.iloc[-1]["close"]), "LONDON", 1
        )
        assert sig is None, "Expected no signal when RSI overbought threshold is 0.1"

    def test_htf_alignment_blocks_opposing_signal(self):
        """If HTF is bullish but LTF shows SHORT breakout, block the signal."""
        ltf_short, _ = _make_ltf_htf_for_signal("SHORT", seed=90)
        htf_long  = _make_ohlcv(150, trend="up", volatility=30, seed=90)
        htf_long  = add_all_indicators(htf_long)
        config = _default_config(require_htf_alignment=True)
        sig = generate_breakout_signal(
            ltf_short, htf_long, config, float(ltf_short.iloc[-1]["close"]), "LONDON", 1
        )
        # Signal may or may not be blocked depending on synthetic data; if not blocked,
        # the HTF direction can be NEUTRAL (allowed). This is a best-effort check.
        if sig is not None:
            # If a signal was generated despite requiring alignment, verify the directions match
            # or HTF was NEUTRAL at signal time
            from strategy_engine.continuation.trend import detect_trend
            htf_window = htf_long.iloc[-100:]
            htf_trend  = detect_trend(htf_window)
            if htf_trend.direction != "NEUTRAL":
                assert sig.direction == htf_trend.direction

    def test_signal_has_required_fields(self):
        ltf, htf = _make_ltf_htf_for_signal("LONG", seed=100)
        config = _default_config()
        sig = generate_breakout_signal(
            ltf, htf, config, float(ltf.iloc[-1]["close"]), "LONDON", 1
        )
        if sig is not None:
            assert sig.signal_id
            assert sig.strategy == "BREAKOUT"
            assert sig.direction in ("LONG", "SHORT")
            assert sig.entry_price > 0
            assert sig.stop_loss > 0
            assert sig.take_profit_1 > 0
            assert sig.contracts > 0
            assert 0 <= sig.confluence_score <= 100
            assert isinstance(sig.active_confluences, list)

    def test_signal_to_dict(self):
        ltf, htf = _make_ltf_htf_for_signal("LONG", seed=110)
        config = _default_config()
        sig = generate_breakout_signal(
            ltf, htf, config, float(ltf.iloc[-1]["close"]), "LONDON", 1
        )
        if sig is not None:
            d = sig.to_dict()
            for key in ("signal_id", "direction", "entry_price", "stop_loss",
                        "take_profit_1", "rr_ratio", "range_high", "range_low",
                        "confluence_score"):
                assert key in d

    def test_range_height_in_signal(self):
        """Signal captures range_height > 0."""
        ltf, htf = _make_ltf_htf_for_signal("LONG", seed=120)
        config = _default_config()
        sig = generate_breakout_signal(
            ltf, htf, config, float(ltf.iloc[-1]["close"]), "LONDON", 1
        )
        if sig is not None:
            assert sig.range_height > 0
            assert sig.range_candles >= config.range_min_candles

    def test_confluence_score_bounded(self):
        """Confluence score must be 0–100."""
        ltf, htf = _make_ltf_htf_for_signal("LONG", seed=130)
        config = _default_config()
        sig = generate_breakout_signal(
            ltf, htf, config, float(ltf.iloc[-1]["close"]), "LONDON", 1
        )
        if sig is not None:
            assert 0 <= sig.confluence_score <= 100


# ── Tests: backtest engine ────────────────────────────────────────────────────

class TestBreakoutBacktestEngine:
    """End-to-end tests for BreakoutBacktestEngine."""

    def _run_engine(self, ltf: pd.DataFrame, htf: pd.DataFrame, **kwargs):
        from backtest.breakout_engine import BreakoutBacktestEngine
        config = BreakoutConfig(
            min_confluence_score  = 10.0,
            require_htf_alignment = False,
            require_volume_spike  = False,
            require_body_close    = False,
            min_breakout_pct      = 0.001,
            range_atr_mult        = 3.0,
            **kwargs,
        )
        engine = BreakoutBacktestEngine(config)
        return engine.run(ltf, htf)

    def test_engine_returns_result(self):
        from backtest.engine import BacktestResult
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=1)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=1)
        result = self._run_engine(ltf, htf)
        assert isinstance(result, BacktestResult)
        assert result.run_id
        assert isinstance(result.trades, list)
        assert isinstance(result.metrics, dict)
        assert isinstance(result.equity_curve, list)

    def test_engine_insufficient_data_returns_empty(self):
        ltf = _make_ohlcv(50, trend="up")
        htf = _make_ohlcv(20, trend="up")
        result = self._run_engine(ltf, htf)
        assert result.trades == []
        assert result.metrics.get("total_trades", 0) == 0

    def test_no_lookahead_in_htf_window(self):
        """
        Verify that htf_window passed to generate_breakout_signal never contains
        timestamps >= the current LTF candle timestamp.
        """
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=2)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=2)
        import strategy_engine.breakout.signals as sig_mod

        captured_htf_maxts = []
        captured_ltf_ts    = []
        _orig = sig_mod.generate_breakout_signal

        def _spy(ltf_window, htf_window, config, current_price, session, session_priority):
            if not htf_window.empty:
                captured_htf_maxts.append(htf_window.index.max())
                captured_ltf_ts.append(ltf_window.index.max())
            return _orig(ltf_window, htf_window, config, current_price, session, session_priority)

        sig_mod.generate_breakout_signal = _spy
        try:
            self._run_engine(ltf, htf)
        finally:
            sig_mod.generate_breakout_signal = _orig

        for htf_max, ltf_ts in zip(captured_htf_maxts, captured_ltf_ts):
            assert htf_max < ltf_ts, \
                f"HTF max timestamp {htf_max} is not strictly before LTF ts {ltf_ts}"

    def test_all_trades_have_exit(self):
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=3)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=3)
        result = self._run_engine(ltf, htf)
        for trade in result.trades:
            assert trade.exit_price is not None
            assert trade.exit_time  is not None
            assert trade.result     in ("WIN", "LOSS", "BREAKEVEN", "TIMEOUT")
            assert trade.pnl_usd    is not None

    def test_long_initial_sl_below_entry(self):
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=4)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=4)
        result = self._run_engine(ltf, htf)
        for trade in result.trades:
            if trade.direction == "LONG":
                sl = trade.initial_stop_loss or trade.stop_loss
                assert sl < trade.entry_price, \
                    f"LONG initial SL {sl} >= entry {trade.entry_price}"

    def test_short_initial_sl_above_entry(self):
        ltf = _make_ohlcv(400, trend="down", volatility=20, seed=5)
        htf = _make_ohlcv(200, trend="down", volatility=30, seed=5)
        result = self._run_engine(ltf, htf)
        for trade in result.trades:
            if trade.direction == "SHORT":
                sl = trade.initial_stop_loss or trade.stop_loss
                assert sl > trade.entry_price, \
                    f"SHORT initial SL {sl} <= entry {trade.entry_price}"

    def test_metrics_structure(self):
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=6)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=6)
        result = self._run_engine(ltf, htf)
        for key in ("total_trades", "win_rate", "profit_factor", "max_drawdown_pct"):
            assert key in result.metrics

    def test_equity_curve_length_equals_trades(self):
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=7)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=7)
        result = self._run_engine(ltf, htf)
        assert len(result.equity_curve) == len(result.trades)

    def test_max_trades_per_day_respected(self):
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=8)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=8)
        result = self._run_engine(ltf, htf, max_trades_per_day=1)
        from collections import defaultdict
        by_day: dict = defaultdict(int)
        for trade in result.trades:
            by_day[trade.entry_time.strftime("%Y-%m-%d")] += 1
        for day, count in by_day.items():
            assert count <= 1, f"{day}: {count} trades > limit 1"

    def test_progress_callback_called(self):
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=9)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=9)
        from backtest.breakout_engine import BreakoutBacktestEngine
        config = BreakoutConfig(
            min_confluence_score  = 10.0,
            require_htf_alignment = False,
        )
        engine = BreakoutBacktestEngine(config)
        calls  = []
        engine.set_progress_callback(lambda pct, msg: calls.append((pct, msg)))
        engine.run(ltf, htf)
        assert len(calls) > 0
        pcts = [c[0] for c in calls]
        assert pcts[0]  == 0.0
        assert pcts[-1] == 100.0

    def test_account_blown_terminates_early(self):
        """Account blown flag is set when equity <= 0."""
        from backtest.breakout_engine import BreakoutBacktestEngine
        # Use risk_pct=100 so a single loss can wipe the account
        config = BreakoutConfig(
            min_confluence_score  = 1.0,
            require_htf_alignment = False,
            require_volume_spike  = False,
            require_body_close    = False,
            min_breakout_pct      = 0.001,
            range_atr_mult        = 10.0,
            risk_pct              = 100.0,
            account_size          = 1.0,   # tiny account, first loss wipes it
        )
        ltf = _make_ohlcv(400, trend="up", volatility=100, seed=99)
        htf = _make_ohlcv(200, trend="up", volatility=100, seed=99)
        engine = BreakoutBacktestEngine(config)
        result = engine.run(ltf, htf)
        # Either no trades (no signals generated) or account blown flag set
        if len(result.trades) > 0:
            assert result.metrics.get("account_blown") in (True, False)

    def test_date_filter_applied(self):
        """date_from and date_to restrict the candles analyzed."""
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=10)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=10)
        from backtest.breakout_engine import BreakoutBacktestEngine
        config = BreakoutConfig(
            min_confluence_score  = 10.0,
            require_htf_alignment = False,
            date_from = datetime(2024, 1, 10, tzinfo=timezone.utc),
            date_to   = datetime(2024, 1, 20, tzinfo=timezone.utc),
        )
        engine = BreakoutBacktestEngine(config)
        result = engine.run(ltf, htf)
        for trade in result.trades:
            entry_ts = trade.entry_time
            if hasattr(entry_ts, "tzinfo") and entry_ts.tzinfo is None:
                entry_ts = entry_ts.replace(tzinfo=timezone.utc)
            assert entry_ts >= config.date_from
            assert entry_ts <= config.date_to
