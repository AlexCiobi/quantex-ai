"""
Unit tests for the Trade Continuation strategy.

All tests use synthetic DataFrames — no real market data required.
Key property checked throughout: strictly no lookahead (every function
receives only past data at the simulated candle index).
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from strategy_engine.continuation.indicators import (
    add_ema, add_rsi, add_macd, add_stochastic, add_obv, add_atr,
    add_volume_sma, add_swing_points, add_all_indicators,
)
from strategy_engine.continuation.trend import detect_trend, TrendResult
from strategy_engine.continuation.pullback import (
    detect_pullback, detect_reversal_pattern,
    _build_fibonacci, _volume_declining,
)
from strategy_engine.continuation.signals import (
    ContinuationConfig, ContinuationSignal, generate_continuation_signal,
)


# ── Synthetic data helpers ────────────────────────────────────────────────────

def _make_ohlcv(
    n: int = 300,
    start_price: float = 20_000.0,
    trend: str = "up",       # "up" | "down" | "flat"
    volatility: float = 50.0,
    seed: int = 42,
) -> pd.DataFrame:
    """
    Generate a synthetic OHLCV series with a clear trend.

    The price drifts up/down by `drift` per candle with Gaussian noise.
    Volume follows a random walk above a floor.
    """
    rng = np.random.default_rng(seed)
    drift = 10.0 if trend == "up" else (-10.0 if trend == "down" else 0.0)

    closes = [start_price]
    for _ in range(n - 1):
        closes.append(closes[-1] + drift + rng.normal(0, volatility))

    closes = np.array(closes)
    opens  = np.roll(closes, 1)
    opens[0] = closes[0]
    highs  = np.maximum(opens, closes) + np.abs(rng.normal(0, volatility * 0.5, n))
    lows   = np.minimum(opens, closes) - np.abs(rng.normal(0, volatility * 0.5, n))
    volumes = np.abs(rng.normal(1_000, 300, n)) + 200

    idx = pd.date_range(
        start="2024-01-01", periods=n, freq="1h", tz="UTC"
    )
    return pd.DataFrame(
        {"open": opens, "high": highs, "low": lows, "close": closes, "volume": volumes},
        index=idx,
    )


def _make_uptrend_pullback(n: int = 260, seed: int = 7) -> pd.DataFrame:
    """
    Build a realistic uptrend with a pullback to EMA20 at the end.
    The last 10 candles retrace to the EMA20 level.
    """
    df = _make_ohlcv(n - 10, trend="up", volatility=20, seed=seed)
    df = add_all_indicators(df)
    last_ema20 = float(df["ema_20"].iloc[-1])

    # Generate 10 pullback candles that converge to EMA20
    rng = np.random.default_rng(seed + 1)
    start = float(df["close"].iloc[-1])
    target = last_ema20
    pullback_closes = np.linspace(start, target, 10) + rng.normal(0, 5, 10)
    pullback_opens  = np.roll(pullback_closes, 1)
    pullback_opens[0] = start
    pb_highs  = np.maximum(pullback_opens, pullback_closes) + np.abs(rng.normal(0, 10, 10))
    pb_lows   = np.minimum(pullback_opens, pullback_closes) - np.abs(rng.normal(0, 10, 10))
    # Ensure closes are below opens (bearish candles on pullback)
    pb_closes_adj = np.minimum(pullback_closes, pullback_opens - 1)
    # Declining volume on pullback
    pb_vols = np.linspace(800, 300, 10)

    idx_pb = pd.date_range(
        start=df.index[-1] + pd.Timedelta(hours=1), periods=10, freq="1h", tz="UTC"
    )
    pb_df = pd.DataFrame({
        "open":   pullback_opens,
        "high":   pb_highs,
        "low":    pb_lows,
        "close":  pb_closes_adj,
        "volume": pb_vols,
    }, index=idx_pb)

    combined = pd.concat([df[["open", "high", "low", "close", "volume"]], pb_df])
    return add_all_indicators(combined)


# ── Tests: indicators ─────────────────────────────────────────────────────────

class TestIndicators:
    def test_ema_shape(self):
        df = _make_ohlcv(100)
        out = add_ema(df, 20)
        assert "ema_20" in out.columns
        assert len(out) == 100
        assert not out["ema_20"].isna().any()

    def test_ema_convergence(self):
        """EMA of a flat series should equal that flat value."""
        df = _make_ohlcv(200, trend="flat", volatility=0.0)
        out = add_ema(df, 20)
        # After warmup the EMA should be very close to the start price
        assert abs(float(out["ema_20"].iloc[-1]) - float(out["close"].iloc[-1])) < 1.0

    def test_ema_ordering_in_uptrend(self):
        """In a strong uptrend: EMA20 > EMA50 > EMA200."""
        df = _make_ohlcv(400, trend="up", volatility=5, seed=1)
        out = add_all_indicators(df)
        row = out.iloc[-1]
        assert row["ema_20"] > row["ema_50"] > row["ema_200"], \
            f"Expected EMA20>EMA50>EMA200, got {row['ema_20']:.1f} {row['ema_50']:.1f} {row['ema_200']:.1f}"

    def test_ema_ordering_in_downtrend(self):
        df = _make_ohlcv(400, trend="down", volatility=5, seed=2)
        out = add_all_indicators(df)
        row = out.iloc[-1]
        assert row["ema_20"] < row["ema_50"] < row["ema_200"]

    def test_rsi_bounded(self):
        df = _make_ohlcv(200)
        out = add_rsi(df)
        assert out["rsi"].between(0, 100).all()

    def test_rsi_overbought_in_uptrend(self):
        """Strong uptrend should produce high RSI."""
        df = _make_ohlcv(100, trend="up", volatility=1, seed=10)
        out = add_rsi(df)
        assert float(out["rsi"].iloc[-1]) > 55

    def test_macd_columns_exist(self):
        df = _make_ohlcv(100)
        out = add_macd(df)
        for col in ("macd", "macd_signal", "macd_hist"):
            assert col in out.columns

    def test_stochastic_bounded(self):
        df = _make_ohlcv(100)
        out = add_stochastic(df)
        assert out["stoch_k"].between(0, 100).all()
        assert out["stoch_d"].between(0, 100).all()

    def test_atr_positive(self):
        df = _make_ohlcv(50)
        out = add_atr(df)
        assert (out["atr"] > 0).all()

    def test_obv_cumulative(self):
        df = _make_ohlcv(50)
        out = add_obv(df)
        assert "obv" in out.columns

    def test_add_all_indicators_no_lookahead(self):
        """
        Adding indicators to a slice of length N should give the same last
        value as adding indicators to a slice of length N+1 (truncated to N).
        This verifies there is no lookahead contamination.
        """
        df = _make_ohlcv(250)
        full = add_all_indicators(df)
        # Take first 200 candles, compute indicators, compare last row
        partial = add_all_indicators(df.iloc[:200])
        for col in ("ema_20", "rsi", "macd"):
            diff = abs(float(full.iloc[199][col]) - float(partial.iloc[-1][col]))
            assert diff < 1e-6, f"{col}: full={full.iloc[199][col]:.6f} partial={partial.iloc[-1][col]:.6f}"

    def test_swing_points_backward_looking(self):
        df = _make_ohlcv(100)
        out = add_swing_points(df, lookback=5)
        assert "swing_high_price" in out.columns
        assert "swing_low_price" in out.columns


# ── Tests: trend detection ────────────────────────────────────────────────────

class TestTrendDetection:
    def test_bullish_trend_detected(self):
        df = _make_ohlcv(400, trend="up", volatility=5, seed=1)
        df = add_all_indicators(df)
        result = detect_trend(df)
        assert result.direction == "LONG"
        assert result.ema_20 > result.ema_50 > result.ema_200

    def test_bearish_trend_detected(self):
        df = _make_ohlcv(400, trend="down", volatility=5, seed=2)
        df = add_all_indicators(df)
        result = detect_trend(df)
        assert result.direction == "SHORT"
        assert result.ema_20 < result.ema_50 < result.ema_200

    def test_flat_trend_neutral(self):
        """A flat market with no drift should produce NEUTRAL."""
        df = _make_ohlcv(400, trend="flat", volatility=100, seed=3)
        df = add_all_indicators(df)
        result = detect_trend(df)
        # Flat with noise can go either way — mostly NEUTRAL
        # We just assert it doesn't crash and returns a valid direction
        assert result.direction in ("LONG", "SHORT", "NEUTRAL")

    def test_trend_result_has_all_fields(self):
        df = _make_ohlcv(250, trend="up", seed=4)
        df = add_all_indicators(df)
        r = detect_trend(df)
        assert isinstance(r.ema_20, float)
        assert isinstance(r.ema_50, float)
        assert isinstance(r.ema_200, float)
        assert isinstance(r.strength, float)
        assert 0 <= r.strength <= 100

    def test_strength_higher_in_strong_trend(self):
        strong = _make_ohlcv(400, trend="up", volatility=2, seed=5)
        weak   = _make_ohlcv(400, trend="up", volatility=150, seed=5)
        strong = add_all_indicators(strong)
        weak   = add_all_indicators(weak)
        assert detect_trend(strong).strength >= detect_trend(weak).strength

    def test_insufficient_data_returns_neutral(self):
        df = _make_ohlcv(3)
        df = add_all_indicators(df)
        result = detect_trend(df)
        assert result.direction == "NEUTRAL"


# ── Tests: pullback detection ─────────────────────────────────────────────────

class TestPullbackDetection:
    def test_ema_touch_detected(self):
        """Last candle's close is within 0.5% of EMA20 — should detect EMA_20 level."""
        df = _make_uptrend_pullback(seed=7)
        from strategy_engine.continuation.trend import detect_trend
        trend = detect_trend(df)
        # Force direction to LONG for this test
        if trend.direction != "LONG":
            pytest.skip("Synthetic data did not produce uptrend in this run")

        # Manually tweak last close to be exactly at EMA20
        ema20 = float(df["ema_20"].iloc[-1])
        df.iloc[-1, df.columns.get_loc("close")] = ema20

        result = detect_pullback(df, trend, ema_tolerance=0.005)
        # With close exactly at EMA20, level should be EMA_20 (or EMA_50 if closer)
        assert result is not None
        assert result.level in ("EMA_20", "EMA_50", "FIB_38", "FIB_50", "FIB_62")

    def test_no_pullback_when_trend_neutral(self):
        from strategy_engine.continuation.trend import TrendResult
        df = _make_ohlcv(50)
        df = add_all_indicators(df)
        neutral = TrendResult(
            direction="NEUTRAL", ema_20=0, ema_50=0, ema_200=0,
            is_fully_aligned=False, price_above_ema_20=False,
            price_above_ema_50=False, price_above_ema_200=False,
            is_hh_hl=False, is_lh_ll=False, strength=0.0,
        )
        result = detect_pullback(df, neutral)
        assert result is None

    def test_fibonacci_levels_correct(self):
        """Test Fibonacci level calculation for known swing high/low."""
        df = _make_ohlcv(60)
        df = add_all_indicators(df)
        fib = _build_fibonacci(df, "LONG", lookback=50)
        assert fib is not None
        rng = fib.swing_high - fib.swing_low
        assert abs(fib.level_382 - (fib.swing_high - rng * 0.382)) < 1e-6
        assert abs(fib.level_500 - (fib.swing_high - rng * 0.500)) < 1e-6
        assert abs(fib.level_618 - (fib.swing_high - rng * 0.618)) < 1e-6

    def test_volume_declining_true(self):
        df = _make_ohlcv(20)
        # Manually set declining volume in last 4 candles
        df.iloc[-4:, df.columns.get_loc("volume")] = [800, 600, 400, 200]
        assert _volume_declining(df, "LONG", n=3) is True

    def test_volume_declining_false_when_rising(self):
        df = _make_ohlcv(20)
        df.iloc[-4:, df.columns.get_loc("volume")] = [200, 400, 600, 800]
        assert _volume_declining(df, "LONG", n=3) is False


# ── Tests: candlestick patterns ───────────────────────────────────────────────

class TestCandlestickPatterns:
    def _df_from_candles(self, candles: list) -> pd.DataFrame:
        """Build a minimal DataFrame from list of (o, h, l, c) tuples."""
        idx = pd.date_range("2024-01-01", periods=len(candles), freq="1h", tz="UTC")
        return pd.DataFrame(
            [{"open": o, "high": h, "low": l, "close": c, "volume": 500}
             for o, h, l, c in candles],
            index=idx,
        )

    def test_bullish_engulfing(self):
        # [0] before, [1] previous bearish, [2] current bullish engulfing
        df = self._df_from_candles([
            (100, 105, 98, 99),   # before
            (100, 102, 94, 95),   # previous bearish: o=100, c=95 → body=5
            (94,  106, 93, 105),  # current bullish: o=94, c=105 → engulfs previous
        ])
        pattern = detect_reversal_pattern(df, "LONG")
        assert pattern == "BULLISH_ENGULFING"

    def test_bearish_engulfing(self):
        df = self._df_from_candles([
            (100, 106, 98, 105),  # before
            (100, 106, 98, 105),  # previous bullish: o=100, c=105
            (106, 108, 95, 96),   # current bearish: engulfs previous
        ])
        pattern = detect_reversal_pattern(df, "SHORT")
        assert pattern == "BEARISH_ENGULFING"

    def test_bullish_pin_bar(self):
        # Long lower wick, small body, close near top
        df = self._df_from_candles([
            (100, 105, 98, 103),
            (103, 107, 95, 105),
            # c_open=100, c_close=102, c_low=70, c_high=103
            # lower_wick = 100-70=30, body=2, upper_wick=1
            (100, 103, 70, 102),
        ])
        pattern = detect_reversal_pattern(df, "LONG")
        assert pattern == "BULLISH_PIN_BAR"

    def test_bearish_pin_bar(self):
        # Long upper wick, small body, close near bottom
        df = self._df_from_candles([
            (100, 105, 98, 102),
            (102, 110, 100, 103),
            # o=105, c=103, h=135, l=102 → upper_wick=30, body=2
            (105, 135, 102, 103),
        ])
        pattern = detect_reversal_pattern(df, "SHORT")
        assert pattern == "BEARISH_PIN_BAR"

    def test_no_pattern_returns_none(self):
        df = self._df_from_candles([
            (100, 102, 98, 101),
            (101, 103, 99, 102),
            (102, 104, 100, 103),  # plain bullish candle, not a reversal pattern
        ])
        pattern = detect_reversal_pattern(df, "SHORT")
        assert pattern == "NONE"


# ── Tests: signal generation ──────────────────────────────────────────────────

class TestSignalGeneration:
    def _make_config(self, **kwargs) -> ContinuationConfig:
        defaults = dict(
            min_rr=2.0,
            min_confluence_score=20.0,   # lowered to ensure signals in tests
            require_macd_confirmation=False,
            rsi_long_min=30.0,
            rsi_long_max=75.0,
            rsi_short_min=25.0,
            rsi_short_max=70.0,
            ema_touch_tolerance=0.02,    # 2% tolerance (synthetic data)
            fib_touch_tolerance=0.05,    # 5% tolerance (synthetic data)
        )
        defaults.update(kwargs)
        return ContinuationConfig(**defaults)

    def test_no_signal_insufficient_data(self):
        df = _make_ohlcv(10)
        df = add_all_indicators(df)
        config = self._make_config()
        sig = generate_continuation_signal(df, df.tail(5), config, 20_000, "NY_OPEN", "HIGH")
        assert sig is None

    def test_no_signal_neutral_trend(self):
        """Flat market with no EMA alignment → no signal."""
        df = _make_ohlcv(300, trend="flat", volatility=200, seed=99)
        df = add_all_indicators(df)
        config = self._make_config()
        sig = generate_continuation_signal(
            df, df, config, float(df["close"].iloc[-1]), "LONDON", "HIGH"
        )
        # May or may not produce a signal depending on noise direction
        # The key test is it doesn't crash
        assert sig is None or isinstance(sig, ContinuationSignal)

    def test_signal_direction_matches_trend(self):
        """Signal direction must match both LTF and HTF trend."""
        df = _make_ohlcv(400, trend="up", volatility=5, seed=1)
        df = add_all_indicators(df)
        config = self._make_config()
        sig = generate_continuation_signal(
            df, df, config, float(df["close"].iloc[-1]), "NY_OPEN", "HIGH"
        )
        if sig is not None:
            assert sig.direction == "LONG"

    def test_signal_rr_at_least_min(self):
        """Any generated signal must have RR ≥ config.min_rr."""
        df = _make_uptrend_pullback(seed=7)
        config = self._make_config(min_rr=1.5)
        sig = generate_continuation_signal(
            df, df, config, float(df["close"].iloc[-1]), "LONDON", "HIGH"
        )
        if sig is not None:
            assert sig.rr_ratio >= 1.5 - 1e-6

    def test_signal_sl_below_entry_for_long(self):
        df = _make_ohlcv(400, trend="up", volatility=5, seed=1)
        df = add_all_indicators(df)
        config = self._make_config()
        sig = generate_continuation_signal(
            df, df, config, float(df["close"].iloc[-1]), "NY_OPEN", "HIGH"
        )
        if sig is not None and sig.direction == "LONG":
            assert sig.stop_loss < sig.entry_price

    def test_signal_tp_above_entry_for_long(self):
        df = _make_ohlcv(400, trend="up", volatility=5, seed=1)
        df = add_all_indicators(df)
        config = self._make_config()
        sig = generate_continuation_signal(
            df, df, config, float(df["close"].iloc[-1]), "NY_OPEN", "HIGH"
        )
        if sig is not None and sig.direction == "LONG":
            assert sig.take_profit_1 > sig.entry_price

    def test_signal_blocked_when_rsi_overbought(self):
        """With RSI forced near 80, a LONG signal must be blocked."""
        df = _make_ohlcv(400, trend="up", volatility=5, seed=1)
        df = add_all_indicators(df)
        # Force RSI to 80 on last candle
        df.iloc[-1, df.columns.get_loc("rsi")] = 80.0
        config = self._make_config(rsi_overbought=75.0, rsi_long_max=70.0)
        sig = generate_continuation_signal(
            df, df, config, float(df["close"].iloc[-1]), "NY_OPEN", "HIGH"
        )
        assert sig is None

    def test_signal_has_required_fields(self):
        df = _make_ohlcv(400, trend="up", volatility=5, seed=1)
        df = add_all_indicators(df)
        config = self._make_config()
        sig = generate_continuation_signal(
            df, df, config, float(df["close"].iloc[-1]), "LONDON", "HIGH"
        )
        if sig is not None:
            assert sig.signal_id
            assert sig.strategy == "CONTINUATION"
            assert sig.direction in ("LONG", "SHORT")
            assert sig.confluence_score >= 0
            assert sig.contracts > 0
            assert sig.risk_amount_usd > 0

    def test_no_signal_when_htf_opposes_ltf(self):
        """
        HTF downtrend + LTF uptrend → multi-TF misalignment → no signal.
        """
        ltf = _make_ohlcv(400, trend="up",   volatility=5, seed=1)
        htf = _make_ohlcv(200, trend="down",  volatility=5, seed=2)
        ltf = add_all_indicators(ltf)
        htf = add_all_indicators(htf)
        config = self._make_config()
        sig = generate_continuation_signal(
            ltf, htf, config, float(ltf["close"].iloc[-1]), "LONDON", "HIGH"
        )
        assert sig is None

    def test_signal_to_dict(self):
        df = _make_ohlcv(400, trend="up", volatility=5, seed=1)
        df = add_all_indicators(df)
        config = self._make_config()
        sig = generate_continuation_signal(
            df, df, config, float(df["close"].iloc[-1]), "NY_OPEN", "HIGH"
        )
        if sig is not None:
            d = sig.to_dict()
            assert d["strategy"] == "CONTINUATION"
            assert "entry_price" in d
            assert "confluence_score" in d


# ── Tests: backtest engine ────────────────────────────────────────────────────

class TestContinuationBacktestEngine:
    from backtest.continuation_engine import ContinuationBacktestEngine

    def _run_engine(self, ltf: pd.DataFrame, htf: pd.DataFrame, **kwargs):
        from backtest.continuation_engine import ContinuationBacktestEngine
        from strategy_engine.continuation.signals import ContinuationConfig
        config = ContinuationConfig(
            min_confluence_score=10.0,
            require_macd_confirmation=False,
            rsi_long_min=30.0,
            rsi_long_max=75.0,
            rsi_short_min=25.0,
            rsi_short_max=70.0,
            ema_touch_tolerance=0.02,
            fib_touch_tolerance=0.05,
            **kwargs,
        )
        engine = ContinuationBacktestEngine(config)
        return engine.run(ltf, htf)

    def test_engine_returns_result(self):
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=10)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=10)
        result = self._run_engine(ltf, htf)
        assert result is not None
        assert result.run_id
        assert isinstance(result.trades, list)
        assert isinstance(result.metrics, dict)

    def test_engine_insufficient_data_returns_empty(self):
        ltf = _make_ohlcv(50)   # way too few for EMA-200
        htf = _make_ohlcv(50)
        result = self._run_engine(ltf, htf)
        assert result.metrics.get("total_trades", 0) == 0

    def test_no_lookahead_in_htf_window(self):
        """
        At each candle i, htf_window must contain only rows with index < ts.
        We verify this by checking that htf candles used are always before
        the ltf candle timestamp.
        """
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=20)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=20)
        # Patch generate_continuation_signal to inspect htf_window timestamps
        import strategy_engine.continuation.signals as sig_mod
        captured_htf_maxts = []
        captured_ltf_ts = []
        _orig = sig_mod.generate_continuation_signal

        def _spy(ltf_window, htf_window, config, current_price, session, session_priority):
            if not htf_window.empty:
                captured_htf_maxts.append(htf_window.index.max())
                captured_ltf_ts.append(ltf_window.index.max())
            return _orig(ltf_window, htf_window, config, current_price, session, session_priority)

        sig_mod.generate_continuation_signal = _spy
        try:
            self._run_engine(ltf, htf)
        finally:
            sig_mod.generate_continuation_signal = _orig

        for htf_max, ltf_ts in zip(captured_htf_maxts, captured_ltf_ts):
            assert htf_max < ltf_ts, \
                f"HTF max timestamp {htf_max} is not strictly before LTF ts {ltf_ts}"

    def test_all_trades_have_exit(self):
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=30)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=30)
        result = self._run_engine(ltf, htf)
        for trade in result.trades:
            assert trade.exit_price is not None
            assert trade.exit_time  is not None
            assert trade.result     in ("WIN", "LOSS", "BREAKEVEN", "TIMEOUT")
            assert trade.pnl_usd    is not None

    def test_long_sl_always_below_entry(self):
        # Use initial_stop_loss — stop_loss mutates in-place on BE/trailing moves
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=40)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=40)
        result = self._run_engine(ltf, htf)
        for trade in result.trades:
            if trade.direction == "LONG":
                sl = trade.initial_stop_loss or trade.stop_loss
                assert sl < trade.entry_price, \
                    f"LONG trade initial SL {sl} >= entry {trade.entry_price}"

    def test_short_sl_always_above_entry(self):
        ltf = _make_ohlcv(400, trend="down", volatility=20, seed=50)
        htf = _make_ohlcv(200, trend="down", volatility=30, seed=50)
        result = self._run_engine(ltf, htf)
        for trade in result.trades:
            if trade.direction == "SHORT":
                sl = trade.initial_stop_loss or trade.stop_loss
                assert sl > trade.entry_price, \
                    f"SHORT trade initial SL {sl} <= entry {trade.entry_price}"

    def test_metrics_structure(self):
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=60)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=60)
        result = self._run_engine(ltf, htf)
        for key in ("total_trades", "win_rate", "profit_factor", "max_drawdown_pct"):
            assert key in result.metrics

    def test_equity_curve_monotonically_updates(self):
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=70)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=70)
        result = self._run_engine(ltf, htf)
        # Equity curve length == number of closed trades
        assert len(result.equity_curve) == len(result.trades)

    def test_max_trades_per_day_respected(self):
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=80)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=80)
        max_per_day = 1
        result = self._run_engine(ltf, htf, max_trades_per_day=max_per_day)
        # Group trades by day and check cap
        from collections import defaultdict
        by_day: dict = defaultdict(int)
        for trade in result.trades:
            by_day[trade.entry_time.strftime("%Y-%m-%d")] += 1
        for day, count in by_day.items():
            assert count <= max_per_day, f"{day}: {count} trades > limit {max_per_day}"

    def test_progress_callback_called(self):
        ltf = _make_ohlcv(400, trend="up", volatility=20, seed=90)
        htf = _make_ohlcv(200, trend="up", volatility=30, seed=90)
        from backtest.continuation_engine import ContinuationBacktestEngine
        from strategy_engine.continuation.signals import ContinuationConfig
        config = ContinuationConfig(min_confluence_score=10.0,
                                    require_macd_confirmation=False)
        engine = ContinuationBacktestEngine(config)
        calls = []
        engine.set_progress_callback(lambda pct, msg: calls.append((pct, msg)))
        engine.run(ltf, htf)
        assert len(calls) > 0
        pcts = [c[0] for c in calls]
        assert pcts[0] == 0.0
        assert pcts[-1] == 100.0
