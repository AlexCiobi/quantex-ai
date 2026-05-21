"""
BreakoutBacktestEngine — zero-lookahead backtest for the Breakout strategy.

Inherits all shared trade management from BaseBacktestEngine (STEP 4 unification):
  - _check_trade_exit / _close_trade / _empty_result / _apply_date_filter
  - _report / set_progress_callback

Critical invariant: generate_breakout_signal() is the SAME function the live
scanner will call. No separate "backtest-only" signal logic.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Dict, List, Optional

import pandas as pd

from backtest.base_engine import BaseBacktestEngine
from backtest.engine import BacktestTrade, BacktestResult
from backtest.metrics import calculate_metrics
from data.data_processor import add_session_labels, add_candle_metadata
from smc_engine.sessions import get_session
from strategy_engine.continuation.indicators import add_all_indicators
from strategy_engine.breakout.signals import (
    BreakoutConfig,
    BreakoutSignal,
    generate_breakout_signal,
)

logger = logging.getLogger(__name__)


class BreakoutBacktestEngine(BaseBacktestEngine):
    """
    Candle-by-candle backtest engine for the Breakout strategy.

    Usage:
        config = BreakoutConfig(symbol="NQ1!", ltf="1h", htf="1D", ...)
        engine = BreakoutBacktestEngine(config)
        result = engine.run(ltf_df, htf_df)
    """

    strategy_name = "BREAKOUT"

    def __init__(self, config: BreakoutConfig) -> None:
        self.config   = config
        self.run_id   = str(uuid.uuid4())
        self._progress_callback = None

    # ── Main entry point ──────────────────────────────────────────────────────

    def run(
        self,
        ltf_df: pd.DataFrame,
        htf_df: pd.DataFrame,
    ) -> BacktestResult:
        """
        Run the breakout backtest.

        ltf_df  — entry timeframe OHLCV (e.g. 1h)
        htf_df  — trend timeframe OHLCV (e.g. 1D)

        Both DataFrames must have a timezone-aware DatetimeIndex in UTC
        with columns: open, high, low, close, volume.
        """
        started_at = datetime.utcnow()
        self._report(0.0, "Preparing data…")

        # detect_trend() requires ema_20, ema_50, ema_200 — always include 50
        ema_periods = (self.config.ema_fast, 50, self.config.ema_slow)
        ltf_df = add_all_indicators(
            add_session_labels(add_candle_metadata(ltf_df)),
            ema_periods=ema_periods,
            rsi_period=self.config.rsi_period,
        )
        htf_df = add_all_indicators(
            add_candle_metadata(htf_df),
            ema_periods=ema_periods,
            rsi_period=self.config.rsi_period,
        )

        # ── Date range filter ─────────────────────────────────────────────────
        ltf_df = self._apply_date_filter(ltf_df, self.config.date_from, self.config.date_to)

        total_candles = len(ltf_df)
        min_required  = max(self.config.ema_slow, self.config.range_max_candles) + 20
        if total_candles < min_required:
            logger.warning("Not enough candles for indicators to stabilise — aborting.")
            return self._empty_result(started_at)

        # ── State ─────────────────────────────────────────────────────────────
        all_signals:  List[BreakoutSignal]    = []
        all_trades:   List[BacktestTrade]     = []
        equity_curve: List[Dict]              = []
        equity        = self.config.account_size
        active_trade: Optional[BacktestTrade] = None
        active_trade_entry_idx: Optional[int] = None
        last_trade_close_time: Optional[pd.Timestamp] = None

        # Retest state machine
        pending_retest_signal: Optional[BreakoutSignal] = None
        pending_retest_candle_idx: Optional[int]        = None

        dbg_in_session = 0
        dbg_signal_gen = 0
        dbg_triggered  = 0

        self._report(5.0, "Starting candle-by-candle analysis…")

        for i, (ts, candle) in enumerate(ltf_df.iterrows()):
            if i % 100 == 0:
                self._report(5 + (i / total_candles) * 85, f"Candle {i}/{total_candles}…")

            if i < min_required:
                continue

            session, session_priority = get_session(ts)

            # ── Always manage open trades (all sessions) ───────────────────────
            if active_trade is not None:
                # Force-close after max_trade_candles to avoid blocking new signals
                if (
                    self.config.max_trade_candles > 0
                    and active_trade_entry_idx is not None
                    and (i - active_trade_entry_idx) >= self.config.max_trade_candles
                ):
                    result = "TIMEOUT"
                else:
                    result = self._check_trade_exit(active_trade, candle, ts)
                if result:
                    active_trade = self._close_trade(active_trade, result, candle, ts, all_trades)
                    equity += active_trade.pnl_usd or 0.0
                    equity_curve.append({"timestamp": ts.isoformat(), "equity": equity})
                    last_trade_close_time = ts
                    active_trade = None
                    active_trade_entry_idx = None

                    if equity <= 0:
                        logger.warning(f"Account blown at {ts} — equity={equity:.2f}")
                        metrics = calculate_metrics(all_trades, self.config.account_size)
                        metrics["total_signals"]  = len(all_signals)
                        metrics["account_blown"]  = True
                        self._report(100.0, "Account blown.")
                        return BacktestResult(
                            run_id=self.run_id, config=self.config,   # type: ignore[arg-type]
                            trades=all_trades, signals=[],
                            metrics=metrics, equity_curve=equity_curve,
                            started_at=started_at, completed_at=ts,
                            account_blown=True, account_blown_at=ts,
                        )
                continue

            # ── Session filter for new entries ────────────────────────────────
            if session not in self.config.session_filter:
                continue

            dbg_in_session += 1

            # ── Daily trade cap ────────────────────────────────────────────────
            today_str   = ts.strftime("%Y-%m-%d")
            today_count = sum(
                1 for t in all_trades if t.entry_time.strftime("%Y-%m-%d") == today_str
            )
            if today_count >= self.config.max_trades_per_day:
                continue

            # ── Daily loss circuit breaker ──────────────────────────────────────
            _risk = getattr(self.config, "risk_pct", 1.0)
            if self._daily_loss_exceeded(all_trades, ts, self.config.account_size, max_daily_loss_pct=_risk * 2.0):
                continue
            # ── Weekly loss circuit breaker (caps multi-day losing streaks) ─────
            if self._weekly_loss_exceeded(all_trades, ts, self.config.account_size, max_weekly_loss_pct=_risk * 4.0):
                continue

            # ── Build data slices (strictly up to candle i) ───────────────────
            ltf_window = ltf_df.iloc[: i + 1]
            htf_window = htf_df[htf_df.index < ts].iloc[-self.config.htf_lookback:]

            if len(htf_window) < 5:
                continue

            # ── Signal gates ──────────────────────────────────────────────────
            if self.config.use_signal_gates:
                from strategy_engine.gates import apply_pre_signal_gates
                _gates = apply_pre_signal_gates(
                    ltf_window, ts, float(candle["close"]),
                    symbol_type="FUTURES",
                    last_trade_close_time=last_trade_close_time,
                    run_regime=False,    # breakouts happen near range edges where ADX can be low
                    run_session=False,   # session already filtered above
                    run_news_blackout=False,
                    run_cooldown=False,  # rely on max_trades_per_day=2 instead
                )
                if not _gates.all_passed:
                    continue

            # ── Check pending retest ──────────────────────────────────────────
            if pending_retest_signal is not None and pending_retest_candle_idx is not None:
                candles_waiting = i - pending_retest_candle_idx
                signal = pending_retest_signal
                current_close = float(candle["close"])

                # Timeout — cancel pending retest
                if candles_waiting > self.config.retest_candle_timeout:
                    pending_retest_signal     = None
                    pending_retest_candle_idx = None
                else:
                    # Fallback: price has extended far beyond broken level without retesting
                    # — enter directly rather than waiting for a retest that may never come
                    fallback_triggered = False
                    fallback_mult = getattr(self.config, "retest_fallback_mult", 1.5)
                    if fallback_mult > 0 and signal.range_height > 0:
                        if signal.direction == "LONG":
                            moved = current_close - signal.broken_level
                        else:
                            moved = signal.broken_level - current_close
                        if moved > signal.range_height * fallback_mult:
                            fallback_triggered = True

                    # Check if price has returned to the broken level (normal retest)
                    tolerance = signal.atr * 0.5
                    if signal.direction == "LONG":
                        retest_hit = candle["low"] <= signal.broken_level + tolerance
                        retest_confirmed = retest_hit and current_close > signal.broken_level
                    else:
                        retest_hit = candle["high"] >= signal.broken_level - tolerance
                        retest_confirmed = retest_hit and current_close < signal.broken_level

                    if retest_confirmed or fallback_triggered:
                        active_trade = BacktestTrade(
                            trade_id          = str(uuid.uuid4()),
                            direction         = signal.direction,
                            entry_price       = round(current_close, 4),
                            stop_loss         = signal.stop_loss,
                            take_profit_1     = signal.take_profit_1,
                            take_profit_2     = signal.take_profit_2,
                            planned_rr        = signal.rr_ratio,
                            contracts         = signal.contracts,
                            entry_time        = ts,
                            initial_stop_loss = signal.stop_loss,
                            session           = session,
                            confluences_used  = signal.active_confluences,
                            signal            = None,
                        )
                        active_trade_entry_idx    = i
                        pending_retest_signal     = None
                        pending_retest_candle_idx = None
                        dbg_triggered += 1
                continue

            # ── Signal generation ─────────────────────────────────────────────
            signal = generate_breakout_signal(
                ltf_window=ltf_window, htf_window=htf_window, config=self.config,
                current_price=float(candle["close"]),
                session=session, session_priority=session_priority,
            )

            if signal is None:
                continue

            dbg_signal_gen += 1
            all_signals.append(signal)

            if self.config.require_retest:
                # Store the signal and wait for price to retest the broken level
                pending_retest_signal     = signal
                pending_retest_candle_idx = i
            else:
                # Open trade immediately (market entry at close)
                active_trade = BacktestTrade(
                    trade_id          = str(uuid.uuid4()),
                    direction         = signal.direction,
                    entry_price       = signal.entry_price,
                    stop_loss         = signal.stop_loss,
                    take_profit_1     = signal.take_profit_1,
                    take_profit_2     = signal.take_profit_2,
                    planned_rr        = signal.rr_ratio,
                    contracts         = signal.contracts,
                    entry_time        = ts,
                    initial_stop_loss = signal.stop_loss,
                    session           = session,
                    confluences_used  = signal.active_confluences,
                    signal            = None,
                )
                active_trade_entry_idx = i
                dbg_triggered += 1

        # ── Force-close any remaining open trade at end of data ───────────────
        if active_trade is not None:
            last_ts, last_candle = list(ltf_df.iterrows())[-1]
            active_trade = self._close_trade(
                active_trade, "BREAKEVEN", last_candle, last_ts, all_trades
            )
            equity += active_trade.pnl_usd or 0.0
            equity_curve.append({"timestamp": last_ts.isoformat(), "equity": equity})

        logger.info(
            f"[Breakout BT] in_session={dbg_in_session} "
            f"signals={dbg_signal_gen} trades={dbg_triggered}"
        )

        self._report(95.0, "Calculating statistics…")
        metrics = calculate_metrics(all_trades, self.config.account_size)
        metrics["total_signals"] = len(all_signals)
        metrics["account_blown"] = False

        self._report(100.0, "Backtest complete.")

        return BacktestResult(
            run_id=self.run_id, config=self.config,   # type: ignore[arg-type]
            trades=all_trades, signals=[],
            metrics=metrics, equity_curve=equity_curve,
            started_at=started_at, completed_at=datetime.utcnow(),
        )
