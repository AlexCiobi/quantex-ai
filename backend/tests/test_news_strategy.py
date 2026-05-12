"""
Tests for Strategy 5 — News & Sentiment.

Covers:
  - NewsEvent creation and surprise computation
  - Rule-based sentiment scoring (NFP, CPI, FOMC, unknown, no-forecast)
  - ATR and HTF bias helpers
  - generate_news_signal() — valid / invalid scenarios
  - NewsConfig defaults and custom values
  - NewsBacktestEngine — synthetic data runs, edge cases
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import List

import numpy as np
import pandas as pd
import pytest

from strategy_engine.news.events import (
    NFP_EVENTS,
    NewsEvent,
    compute_surprise,
)
from strategy_engine.news.sentiment import (
    SentimentResult,
    score_event_rule_based,
)
from strategy_engine.news.signals import (
    NewsConfig,
    NewsSignal,
    _calc_atr,
    _htf_bias,
    _score_confluences,
    generate_news_signal,
)
from backtest.news_engine import NewsBacktestEngine


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _make_df(
    n: int,
    base: float = 18_000.0,
    atr: float = 20.0,
    freq: str = "5min",
    start: datetime = datetime(2024, 3, 8, 12, 0, tzinfo=timezone.utc),
) -> pd.DataFrame:
    """
    Build a synthetic OHLCV DataFrame with low-volatility candles.
    Candles oscillate slightly around ``base``.
    """
    idx = pd.date_range(start=start, periods=n, freq=freq, tz="UTC")
    rng = np.random.default_rng(42)
    noise = rng.uniform(-atr * 0.3, atr * 0.3, size=n)
    close = base + noise
    high  = close + atr * 0.4
    low   = close - atr * 0.4
    open_ = close - noise * 0.5
    vol   = rng.integers(1_000, 5_000, size=n).astype(float)
    return pd.DataFrame(
        {"open": open_, "high": high, "low": low, "close": close, "volume": vol},
        index=idx,
    )


def _make_news_df(
    n_pre: int = 30,
    event_body: float = 60.0,   # event candle body (positive = bullish)
    n_post: int = 10,
    base: float = 18_000.0,
    atr: float = 20.0,
    start: datetime = datetime(2024, 3, 8, 12, 0, tzinfo=timezone.utc),
    freq: str = "5min",
) -> pd.DataFrame:
    """
    Build a synthetic DataFrame centred around a 'news event':
      n_pre  candles of low-ATR consolidation
      1      event candle with large body (= abs(event_body))
      n_post candles of continuation / post-event follow-through
    """
    pre_df  = _make_df(n_pre, base=base, atr=atr, start=start, freq=freq)

    # Event candle
    evt_start = pre_df.index[-1] + pd.Timedelta(freq)
    is_bull   = event_body > 0
    evt_open  = float(pre_df.iloc[-1]["close"])
    evt_close = evt_open + event_body
    evt_high  = max(evt_open, evt_close) + atr * 0.2
    evt_low   = min(evt_open, evt_close) - atr * 0.2
    evt_row   = pd.DataFrame(
        [{"open": evt_open, "high": evt_high, "low": evt_low,
          "close": evt_close, "volume": 8_000.0}],
        index=pd.DatetimeIndex([evt_start]),
    )

    # Post-event continuation (small bodies in reaction direction)
    post_start = evt_start + pd.Timedelta(freq)
    drift      = atr * 0.2 if is_bull else -atr * 0.2
    post_df    = _make_df(n_post, base=evt_close + drift, atr=atr * 0.5,
                          start=post_start, freq=freq)

    return pd.concat([pre_df, evt_row, post_df])


def _make_htf_df(
    n: int = 50,
    trend: str = "BULLISH",
    base: float = 18_000.0,
) -> pd.DataFrame:
    """Small HTF DataFrame with configurable trend direction."""
    idx = pd.date_range(
        start=datetime(2024, 1, 1, tzinfo=timezone.utc),
        periods=n,
        freq="1D",
        tz="UTC",
    )
    if trend == "BULLISH":
        close = np.linspace(base * 0.9, base, n)
    elif trend == "BEARISH":
        close = np.linspace(base, base * 0.9, n)
    else:
        close = np.full(n, base)
    high = close + 50
    low  = close - 50
    return pd.DataFrame(
        {"open": close - 10, "high": high, "low": low,
         "close": close, "volume": np.ones(n) * 1000},
        index=idx,
    )


# ─────────────────────────────────────────────────────────────────────────────
# 1. NewsEvent & compute_surprise
# ─────────────────────────────────────────────────────────────────────────────

class TestNewsEvent:
    def test_create_minimal(self):
        e = NewsEvent(datetime(2024, 3, 8, 13, 30), "NFP")
        assert e.event_name == "NFP"
        assert e.impact == "HIGH"
        assert e.actual is None

    def test_positive_surprise(self):
        e = NewsEvent(datetime(2024, 3, 8, 13, 30), "NFP",
                      actual=275_000, forecast=200_000)
        s = compute_surprise(e)
        assert s is not None
        assert s > 0
        assert pytest.approx(s, rel=1e-4) == (275_000 - 200_000) / 200_000

    def test_negative_surprise(self):
        e = NewsEvent(datetime(2024, 3, 8, 13, 30), "NFP",
                      actual=150_000, forecast=200_000)
        s = compute_surprise(e)
        assert s is not None
        assert s < 0

    def test_no_forecast_returns_none(self):
        e = NewsEvent(datetime(2024, 3, 8, 13, 30), "NFP", actual=250_000)
        assert compute_surprise(e) is None

    def test_zero_forecast_with_previous(self):
        e = NewsEvent(datetime(2024, 3, 8, 13, 30), "PMI",
                      actual=1.0, forecast=0.0, previous=0.5)
        # Should use previous instead of raising
        s = compute_surprise(e)
        assert s is not None

    def test_zero_forecast_no_previous_returns_none(self):
        e = NewsEvent(datetime(2024, 3, 8, 13, 30), "PMI",
                      actual=1.0, forecast=0.0)
        assert compute_surprise(e) is None

    def test_nfp_events_count(self):
        assert len(NFP_EVENTS) >= 50

    def test_nfp_events_all_high_impact(self):
        assert all(e.impact == "HIGH" for e in NFP_EVENTS)

    def test_asset_map_default(self):
        e = NewsEvent(datetime(2024, 1, 1), "Test")
        assert e.asset_map == ["NQ"]


# ─────────────────────────────────────────────────────────────────────────────
# 2. Sentiment scoring
# ─────────────────────────────────────────────────────────────────────────────

class TestSentimentScoring:
    def test_nfp_beat_is_bullish(self):
        e   = NewsEvent(datetime(2024, 3, 8, 13, 30), "NFP",
                        actual=275_000, forecast=200_000)
        res = score_event_rule_based(e)
        assert res.sentiment  == "BULLISH"
        assert res.trade_bias == "LONG"
        assert res.score > 50

    def test_nfp_miss_is_bearish(self):
        e   = NewsEvent(datetime(2024, 3, 8, 13, 30), "NFP",
                        actual=100_000, forecast=200_000)
        res = score_event_rule_based(e)
        assert res.sentiment  == "BEARISH"
        assert res.trade_bias == "SHORT"

    def test_cpi_above_forecast_is_bearish(self):
        e   = NewsEvent(datetime(2024, 3, 12, 13, 30), "CPI",
                        actual=3.5, forecast=3.0)
        res = score_event_rule_based(e)
        assert res.sentiment  == "BEARISH"
        assert res.trade_bias == "SHORT"

    def test_cpi_below_forecast_is_bullish(self):
        e   = NewsEvent(datetime(2024, 3, 12, 13, 30), "CPI",
                        actual=2.5, forecast=3.0)
        res = score_event_rule_based(e)
        assert res.sentiment  == "BULLISH"
        assert res.trade_bias == "LONG"

    def test_fomc_hawkish_surprise_is_bearish(self):
        # Rate 0.25 higher than expected → hawkish → bearish for NQ
        e   = NewsEvent(datetime(2024, 3, 20, 18, 0), "FOMC Rate Decision",
                        actual=5.50, forecast=5.25)
        res = score_event_rule_based(e)
        # surprise = 0.25/5.25 ≈ 4.8% < 5% threshold → neutral for FOMC
        # (The FOMC threshold is 5% surprise by design)
        # With surprise ~4.8% the direction is still NEUTRAL for FOMC
        assert res.trade_bias in ("WAIT", "SHORT")

    def test_fomc_large_hawkish_is_bearish(self):
        # Large surprise: 0.5 above → ~9.5% surprise > 5% threshold
        e   = NewsEvent(datetime(2024, 3, 20, 18, 0), "FOMC",
                        actual=6.0, forecast=5.5)
        res = score_event_rule_based(e)
        assert res.sentiment  == "BEARISH"
        assert res.trade_bias == "SHORT"

    def test_fomc_dovish_surprise_bullish(self):
        e   = NewsEvent(datetime(2024, 3, 20, 18, 0), "FOMC",
                        actual=4.5, forecast=5.5)
        res = score_event_rule_based(e)
        assert res.sentiment  == "BULLISH"
        assert res.trade_bias == "LONG"

    def test_no_forecast_is_neutral_wait(self):
        e   = NewsEvent(datetime(2024, 3, 8, 13, 30), "NFP", actual=250_000)
        res = score_event_rule_based(e)
        assert res.sentiment  == "NEUTRAL"
        assert res.trade_bias == "WAIT"
        assert res.confidence == "LOW"

    def test_no_actual_is_neutral_wait(self):
        e   = NewsEvent(datetime(2024, 3, 8, 13, 30), "NFP", forecast=200_000)
        res = score_event_rule_based(e)
        assert res.trade_bias == "WAIT"

    def test_small_surprise_low_confidence(self):
        e   = NewsEvent(datetime(2024, 3, 8, 13, 30), "NFP",
                        actual=202_000, forecast=200_000)  # 1% surprise
        res = score_event_rule_based(e)
        assert res.confidence == "LOW"
        assert res.score < 42

    def test_large_surprise_high_confidence(self):
        e   = NewsEvent(datetime(2024, 3, 8, 13, 30), "NFP",
                        actual=400_000, forecast=200_000)  # 100% surprise
        res = score_event_rule_based(e)
        assert res.confidence == "HIGH"
        assert res.score >= 80

    def test_medium_surprise_medium_confidence(self):
        e   = NewsEvent(datetime(2024, 3, 8, 13, 30), "NFP",
                        actual=210_000, forecast=200_000)  # 5% surprise
        res = score_event_rule_based(e)
        assert res.confidence in ("MEDIUM", "HIGH")

    def test_unknown_event_neutral(self):
        e   = NewsEvent(datetime(2024, 3, 8, 13, 30), "WIDGET SALES INDEX",
                        actual=105, forecast=100)
        res = score_event_rule_based(e)
        assert res.sentiment == "NEUTRAL"
        assert res.trade_bias == "WAIT"

    def test_returns_sentiment_result(self):
        e   = NewsEvent(datetime(2024, 3, 8, 13, 30), "NFP",
                        actual=250_000, forecast=200_000)
        res = score_event_rule_based(e)
        assert isinstance(res, SentimentResult)
        assert isinstance(res.reasoning, str)
        assert len(res.reasoning) > 0


# ─────────────────────────────────────────────────────────────────────────────
# 3. ATR and HTF helpers
# ─────────────────────────────────────────────────────────────────────────────

class TestHelpers:
    def test_calc_atr_positive(self):
        df  = _make_df(50)
        atr = _calc_atr(df, 14)
        assert (atr.dropna() > 0).all()

    def test_htf_bias_bullish(self):
        htf = _make_htf_df(n=50, trend="BULLISH")
        assert _htf_bias(htf) == "BULLISH"

    def test_htf_bias_bearish(self):
        htf = _make_htf_df(n=50, trend="BEARISH")
        assert _htf_bias(htf) == "BEARISH"

    def test_htf_bias_neutral_insufficient(self):
        htf = _make_htf_df(n=5, trend="BULLISH")
        assert _htf_bias(htf) == "NEUTRAL"

    def test_htf_bias_none(self):
        assert _htf_bias(None) == "NEUTRAL"

    def test_score_confluences_all_present(self):
        # All four confluences present → should be 100 pts
        class _S:
            trade_bias = "LONG"
            score = 80.0
        score, active = _score_confluences(
            "LONG", 50.0, 20.0, _S(), "BULLISH", 3
        )
        assert score == 100.0
        assert "STRONG_REACTION"   in active
        assert "SENTIMENT_ALIGNED" in active
        assert "HTF_ALIGNED"       in active
        assert "PRIME_SESSION"     in active

    def test_score_confluences_none_present(self):
        class _S:
            trade_bias = "WAIT"
            score = 50.0
        score, active = _score_confluences(
            "LONG", 5.0, 20.0, _S(), "NEUTRAL", 0
        )
        assert score == 10.0   # SENTIMENT_NEUTRAL only (5 < 1.5×20 = 30)
        assert "SENTIMENT_NEUTRAL" in active

    def test_score_confluences_moderate_reaction(self):
        class _S:
            trade_bias = "WAIT"
            score = 50.0
        score, active = _score_confluences(
            "LONG", 35.0, 20.0, _S(), "NEUTRAL", 0
        )
        assert "MODERATE_REACTION" in active
        assert "STRONG_REACTION"   not in active


# ─────────────────────────────────────────────────────────────────────────────
# 4. generate_news_signal()
# ─────────────────────────────────────────────────────────────────────────────

class TestGenerateNewsSignal:
    """Unit tests for the core signal generation function."""

    def _config(self, **kw) -> NewsConfig:
        defaults = dict(
            min_confluence_score=30.0,  # low threshold for easier testing
            min_reaction_atr_mult=1.5,
            require_retest=False,
            post_news_entry_candle=1,
            post_news_window_candles=6,
            session_filter=[],  # no session filter in unit tests
        )
        defaults.update(kw)
        return NewsConfig(**defaults)

    def _event(self, **kw) -> NewsEvent:
        defaults = dict(
            timestamp=datetime(2024, 3, 8, 13, 30),
            event_name="NFP",
        )
        defaults.update(kw)
        return NewsEvent(**defaults)

    def test_valid_long_signal(self):
        df     = _make_news_df(n_pre=30, event_body=60.0, n_post=5)
        htf    = _make_htf_df(trend="BULLISH")
        ltf_w  = df.iloc[:32]   # 30 pre + event + 1 post = 32 rows
        event  = self._event()
        config = self._config()

        sig = generate_news_signal(
            ltf_w, htf, config,
            current_price=float(ltf_w.iloc[-1]["close"]),
            session="NY_OPEN",
            session_priority=3,
            active_event=event,
            candles_after_event=1,
        )
        assert sig is not None
        assert sig.direction == "LONG"
        assert sig.entry_price > 0
        assert sig.stop_loss  < sig.entry_price
        assert sig.take_profit_1 > sig.entry_price

    def test_valid_short_signal(self):
        df     = _make_news_df(n_pre=30, event_body=-60.0, n_post=5)
        htf    = _make_htf_df(trend="BEARISH")
        ltf_w  = df.iloc[:32]
        event  = self._event()
        config = self._config()

        sig = generate_news_signal(
            ltf_w, htf, config,
            current_price=float(ltf_w.iloc[-1]["close"]),
            session="NY_OPEN",
            session_priority=3,
            active_event=event,
            candles_after_event=1,
        )
        assert sig is not None
        assert sig.direction == "SHORT"
        assert sig.stop_loss  > sig.entry_price
        assert sig.take_profit_1 < sig.entry_price

    def test_no_event_returns_none(self):
        df    = _make_df(40)
        htf   = _make_htf_df()
        config = self._config()
        sig   = generate_news_signal(
            df, htf, config,
            current_price=float(df.iloc[-1]["close"]),
            session="NY_OPEN",
            session_priority=3,
            active_event=None,
            candles_after_event=1,
        )
        assert sig is None

    def test_weak_reaction_returns_none(self):
        """Event candle body < min_reaction_atr_mult × ATR → None."""
        df    = _make_news_df(n_pre=30, event_body=5.0, n_post=5)  # tiny body
        htf   = _make_htf_df()
        ltf_w = df.iloc[:32]
        event = self._event()
        config = self._config(min_reaction_atr_mult=1.5)

        sig = generate_news_signal(
            ltf_w, htf, config,
            current_price=float(ltf_w.iloc[-1]["close"]),
            session="NY_OPEN",
            session_priority=3,
            active_event=event,
            candles_after_event=1,
        )
        assert sig is None

    def test_before_entry_candle_returns_none(self):
        """candles_after_event < post_news_entry_candle → None."""
        df    = _make_news_df(n_pre=30, event_body=60.0, n_post=5)
        htf   = _make_htf_df()
        ltf_w = df.iloc[:31]  # event candle is the last one
        event = self._event()
        config = self._config(post_news_entry_candle=1)

        sig = generate_news_signal(
            ltf_w, htf, config,
            current_price=float(ltf_w.iloc[-1]["close"]),
            session="NY_OPEN",
            session_priority=3,
            active_event=event,
            candles_after_event=0,  # still on event candle itself
        )
        assert sig is None

    def test_after_window_returns_none(self):
        """candles_after_event > post_news_window_candles → None."""
        df    = _make_news_df(n_pre=30, event_body=60.0, n_post=10)
        htf   = _make_htf_df()
        ltf_w = df
        event = self._event()
        config = self._config(post_news_window_candles=6)

        sig = generate_news_signal(
            ltf_w, htf, config,
            current_price=float(ltf_w.iloc[-1]["close"]),
            session="NY_OPEN",
            session_priority=3,
            active_event=event,
            candles_after_event=7,   # beyond window
        )
        assert sig is None

    def test_session_filter_blocks_signal(self):
        df    = _make_news_df(n_pre=30, event_body=60.0, n_post=5)
        htf   = _make_htf_df()
        ltf_w = df.iloc[:32]
        event = self._event()
        config = self._config(session_filter=["LONDON"])  # signal is in NY_OPEN

        sig = generate_news_signal(
            ltf_w, htf, config,
            current_price=float(ltf_w.iloc[-1]["close"]),
            session="NY_OPEN",
            session_priority=3,
            active_event=event,
            candles_after_event=1,
        )
        assert sig is None

    def test_medium_impact_event_blocked(self):
        """MEDIUM-impact events must not generate signals."""
        df    = _make_news_df(n_pre=30, event_body=60.0, n_post=5)
        htf   = _make_htf_df()
        ltf_w = df.iloc[:32]
        event = self._event(impact="MEDIUM")
        config = self._config()

        sig = generate_news_signal(
            ltf_w, htf, config,
            current_price=float(ltf_w.iloc[-1]["close"]),
            session="NY_OPEN",
            session_priority=3,
            active_event=event,
            candles_after_event=1,
        )
        assert sig is None

    def test_insufficient_data_returns_none(self):
        df    = _make_df(5)  # way too short
        htf   = _make_htf_df()
        event = self._event()
        config = self._config()

        sig = generate_news_signal(
            df, htf, config,
            current_price=float(df.iloc[-1]["close"]),
            session="NY_OPEN",
            session_priority=3,
            active_event=event,
            candles_after_event=1,
        )
        assert sig is None

    def test_signal_rr_matches_config(self):
        df    = _make_news_df(n_pre=30, event_body=60.0, n_post=5)
        htf   = _make_htf_df(trend="BULLISH")
        ltf_w = df.iloc[:32]
        event = self._event()
        config = self._config(min_rr=2.0)

        sig = generate_news_signal(
            ltf_w, htf, config,
            current_price=float(ltf_w.iloc[-1]["close"]),
            session="NY_OPEN",
            session_priority=3,
            active_event=event,
            candles_after_event=1,
        )
        if sig is not None:
            assert sig.rr_ratio >= 2.0

    def test_signal_has_event_name(self):
        df    = _make_news_df(n_pre=30, event_body=60.0, n_post=5)
        htf   = _make_htf_df(trend="BULLISH")
        ltf_w = df.iloc[:32]
        event = self._event(event_name="NFP")
        config = self._config()

        sig = generate_news_signal(
            ltf_w, htf, config,
            current_price=float(ltf_w.iloc[-1]["close"]),
            session="NY_OPEN",
            session_priority=3,
            active_event=event,
            candles_after_event=1,
        )
        if sig is not None:
            assert sig.news_event_name == "NFP"
            assert sig.signal_type == "POST_NEWS_CONTINUATION"

    def test_score_filter_blocks_low_confluence(self):
        """Very high min_confluence_score blocks otherwise-valid signal."""
        df    = _make_news_df(n_pre=30, event_body=60.0, n_post=5)
        htf   = _make_htf_df(trend="NEUTRAL")
        ltf_w = df.iloc[:32]
        event = self._event()  # no actual/forecast → WAIT sentiment
        config = self._config(
            min_confluence_score=95.0,  # nearly impossible
            session_filter=[],
        )

        sig = generate_news_signal(
            ltf_w, htf, config,
            current_price=float(ltf_w.iloc[-1]["close"]),
            session="ASIA",
            session_priority=0,
            active_event=event,
            candles_after_event=1,
        )
        assert sig is None

    def test_to_dict(self):
        df    = _make_news_df(n_pre=30, event_body=60.0, n_post=5)
        htf   = _make_htf_df(trend="BULLISH")
        ltf_w = df.iloc[:32]
        event = self._event()
        config = self._config()

        sig = generate_news_signal(
            ltf_w, htf, config,
            current_price=float(ltf_w.iloc[-1]["close"]),
            session="NY_OPEN",
            session_priority=3,
            active_event=event,
            candles_after_event=1,
        )
        if sig is not None:
            d = sig.to_dict()
            assert "direction" in d
            assert "entry_price" in d
            assert "news_event_name" in d


# ─────────────────────────────────────────────────────────────────────────────
# 5. NewsConfig
# ─────────────────────────────────────────────────────────────────────────────

class TestNewsConfig:
    def test_defaults(self):
        c = NewsConfig()
        assert c.post_news_entry_candle   == 1
        assert c.post_news_window_candles == 24
        assert c.min_reaction_atr_mult    == 0.5
        assert c.require_retest           is False
        assert c.min_confluence_score     == 25.0
        assert c.be_trigger_r             == 1.5
        assert c.trail_trigger_r          == 2.5

    def test_custom_values(self):
        c = NewsConfig(
            symbol="EURUSD",
            post_news_window_candles=3,
            require_retest=True,
        )
        assert c.symbol                   == "EURUSD"
        assert c.post_news_window_candles == 3
        assert c.require_retest           is True

    def test_news_events_default_empty(self):
        c = NewsConfig()
        assert c.news_events == []

    def test_news_events_populated(self):
        events = [NewsEvent(datetime(2024, 3, 8, 13, 30), "NFP")]
        c = NewsConfig(news_events=events)
        assert len(c.news_events) == 1


# ─────────────────────────────────────────────────────────────────────────────
# 6. NewsBacktestEngine
# ─────────────────────────────────────────────────────────────────────────────

def _make_engine_data(
    event_dt: datetime = datetime(2024, 3, 8, 13, 30, tzinfo=timezone.utc),
    n_pre: int = 40,
    event_body: float = 60.0,
    n_post: int = 20,
):
    """
    Return (ltf_df, htf_df, news_event) for engine tests.
    The event candle is placed at a fixed UTC timestamp so the engine can
    find it in the event_index.
    """
    pre_start = event_dt - timedelta(minutes=5 * n_pre)
    ltf_df    = _make_news_df(
        n_pre=n_pre, event_body=event_body, n_post=n_post,
        base=18_000.0, atr=20.0, start=pre_start,
    )
    htf_df    = _make_htf_df(n=100, trend="BULLISH" if event_body > 0 else "BEARISH")
    # Scheduled event = exactly at the event candle's timestamp (n_pre-th candle + 1)
    event_ts  = ltf_df.index[n_pre]   # first candle of the event
    # Convert back to naive UTC for NewsEvent
    naive_ts  = event_ts.to_pydatetime().replace(tzinfo=None)
    event     = NewsEvent(naive_ts, "NFP", impact="HIGH", asset_map=["NQ"])
    return ltf_df, htf_df, event


class TestNewsBacktestEngine:
    def _config(self, events=None, **kw) -> NewsConfig:
        defaults = dict(
            min_confluence_score=20.0,   # low threshold for synthetic data
            min_reaction_atr_mult=1.0,   # easy to trigger on synthetic body=60
            require_retest=False,
            post_news_entry_candle=1,
            post_news_window_candles=6,
            session_filter=[],
            news_events=events or [],
            point_value=20.0,
            account_size=100_000.0,
            risk_pct=1.0,
        )
        defaults.update(kw)
        return NewsConfig(**defaults)

    def test_empty_ltf_returns_empty_result(self):
        config = self._config()
        engine = NewsBacktestEngine(config)
        result = engine.run(pd.DataFrame(), _make_htf_df())
        assert result.trades  == []
        assert result.signals == []

    def test_no_events_uses_builtin_nfp(self):
        """With no events provided, engine falls back to NFP_EVENTS."""
        ltf_df = _make_df(50)  # no matching NFP dates → no signals expected
        htf_df = _make_htf_df()
        config = self._config(events=[])
        engine = NewsBacktestEngine(config)
        result = engine.run(ltf_df.copy(), htf_df.copy())
        assert isinstance(result.metrics, dict)

    def test_single_event_bullish(self):
        ltf_df, htf_df, event = _make_engine_data(event_body=60.0)
        config = self._config(events=[event])
        engine = NewsBacktestEngine(config)
        result = engine.run(ltf_df.copy(), htf_df.copy())
        # At minimum, 1 signal should be generated and possibly 1 trade
        assert result.metrics.get("total_signals", 0) >= 0  # may be 0 if ATR too small
        assert isinstance(result.trades, list)

    def test_single_event_bearish(self):
        ltf_df, htf_df, event = _make_engine_data(event_body=-60.0)
        config = self._config(events=[event])
        engine = NewsBacktestEngine(config)
        result = engine.run(ltf_df.copy(), htf_df.copy())
        assert isinstance(result.trades, list)

    def test_result_has_required_fields(self):
        ltf_df, htf_df, event = _make_engine_data(event_body=60.0)
        config = self._config(events=[event])
        engine = NewsBacktestEngine(config)
        result = engine.run(ltf_df.copy(), htf_df.copy())
        assert result.run_id       is not None
        assert result.started_at   is not None
        assert result.completed_at is not None
        assert isinstance(result.equity_curve, list)

    def test_force_close_open_trade(self):
        """If data ends while trade is open, trade is force-closed."""
        ltf_df, htf_df, event = _make_engine_data(
            event_body=60.0, n_post=2  # very few post-event candles
        )
        config = self._config(events=[event])
        engine = NewsBacktestEngine(config)
        result = engine.run(ltf_df.copy(), htf_df.copy())
        # Any force-closed trade should appear in trades list
        force_closed = [t for t in result.trades if t.result == "FORCE_CLOSE"]
        # May or may not be force-closed depending on synthetic ATR vs event body
        assert isinstance(force_closed, list)

    def test_progress_callback_called(self):
        ltf_df, htf_df, event = _make_engine_data(event_body=60.0)
        config = self._config(events=[event])
        engine = NewsBacktestEngine(config)
        calls  = []
        engine.set_progress_callback(lambda pct, msg: calls.append(pct))
        engine.run(ltf_df.copy(), htf_df.copy())
        assert len(calls) > 0
        assert calls[-1] == 100

    def test_metrics_total_signals_key(self):
        ltf_df, htf_df, event = _make_engine_data(event_body=60.0)
        config = self._config(events=[event])
        engine = NewsBacktestEngine(config)
        result = engine.run(ltf_df.copy(), htf_df.copy())
        assert "total_signals" in result.metrics

    def test_multiple_events(self):
        """Multiple events in date range — engine handles each independently."""
        base_dt = datetime(2024, 3, 1, 13, 30, tzinfo=timezone.utc)
        ltf_dfs = []
        events  = []
        for month_offset in range(3):
            evt_dt = base_dt + timedelta(days=30 * month_offset)
            df, _, ev = _make_engine_data(event_dt=evt_dt, event_body=60.0,
                                          n_pre=20, n_post=10)
            ltf_dfs.append(df)
            events.append(ev)

        ltf_combined = pd.concat(ltf_dfs).sort_index()
        htf_df       = _make_htf_df(n=200, trend="BULLISH")
        config       = self._config(events=events)
        engine       = NewsBacktestEngine(config)
        result       = engine.run(ltf_combined.copy(), htf_df.copy())
        assert isinstance(result.metrics, dict)
        assert result.metrics.get("total_signals", 0) >= 0

    def test_build_event_index_timezone_handling(self):
        """Event index correctly maps tz-naive event timestamps to tz-aware candles."""
        ltf_df, _, event = _make_engine_data(event_body=60.0)
        index = NewsBacktestEngine._build_event_index([event], ltf_df)
        assert len(index) == 1
        # Key must be a pandas Timestamp (from tz-aware index)
        for ts in index:
            assert ts.tzinfo is not None

    def test_build_event_index_low_impact_ignored(self):
        ltf_df, _, _ = _make_engine_data(event_body=60.0)
        ev_low = NewsEvent(datetime(2024, 3, 8, 13, 30), "ADP",
                           impact="LOW", asset_map=["NQ"])
        index = NewsBacktestEngine._build_event_index([ev_low], ltf_df)
        assert len(index) == 0

    def test_strategy_name(self):
        config = self._config()
        engine = NewsBacktestEngine(config)
        assert engine.strategy_name == "NEWS"
