"""
News & Sentiment strategy backtest engine.

Inherits ``BaseBacktestEngine`` for zero-duplication trade management.
``strategy_name = "NEWS"``

Event-matching logic
─────────────────────
1. Pre-process: build an ``event_index`` mapping each news event to the
   first candle whose timestamp is ≥ the event's scheduled time.  That
   candle is the *reaction candle*.
2. Candle loop: at each bar ``i`` check whether any reaction candle is
   between 1 and ``post_news_window_candles`` bars in the past.
3. If so, call ``generate_news_signal()`` — same function the live scanner
   calls, guaranteeing live-vs-backtest consistency.

Zero-lookahead guarantee
─────────────────────────
At candle ``i``:
  - ``ltf_window`` = ``ltf_df.iloc[max(0, i - ltf_lookback) : i + 1]``
  - ``htf_window`` = ``htf_df[htf_df.index < ts].iloc[-htf_lookback:]``
  - The reaction candle is always *inside* the ltf_window at
    ``ltf_window.iloc[-(candles_after + 1)]``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Callable, Dict, List, Optional

import pandas as pd

from backtest.base_engine import BaseBacktestEngine
from backtest.metrics import calculate_metrics
from backtest.types import BacktestResult, BacktestTrade
from config import settings
from smc_engine.sessions import get_session
from strategy_engine.news.events import NewsEvent, NFP_EVENTS, ALL_HIGH_IMPACT_EVENTS
from strategy_engine.news.signals import (
    NewsConfig,
    NewsSignal,
    generate_news_signal,
)


class NewsBacktestEngine(BaseBacktestEngine):
    """News & Sentiment strategy backtest engine."""

    strategy_name = "NEWS"

    def __init__(self, config: NewsConfig) -> None:
        self.config   = config
        self.run_id   = str(uuid.uuid4())
        self._progress_callback: Optional[Callable[[float, str], None]] = None

    # ── Event index ────────────────────────────────────────────────────────────

    @staticmethod
    def _build_event_index(
        events: List[NewsEvent],
        ltf_df: pd.DataFrame,
    ) -> Dict:
        """
        Map each event to the Timestamp of its reaction candle
        (first candle whose index ≥ event.timestamp).

        Only HIGH-impact events are indexed.
        """
        index: Dict = {}
        for event in events:
            if event.impact.upper() not in ("HIGH", "3"):
                continue
            # Normalise event timestamp to UTC
            evt_ts = pd.Timestamp(event.timestamp)
            if evt_ts.tzinfo is None:
                evt_ts = evt_ts.tz_localize("UTC")
            else:
                evt_ts = evt_ts.tz_convert("UTC")

            mask = ltf_df.index >= evt_ts
            if mask.any():
                reaction_ts       = ltf_df.index[mask][0]
                index[reaction_ts] = event

        return index

    # ── Main run ───────────────────────────────────────────────────────────────

    def run(
        self,
        ltf_df: pd.DataFrame,
        htf_df: pd.DataFrame,
    ) -> BacktestResult:
        """
        Candle-by-candle backtest.  Zero-lookahead: at candle ``i`` only
        ``ltf_df.iloc[:i+1]`` and ``htf_df[index < ts]`` are used.
        """
        started_at = datetime.utcnow()
        self._report(0, "Preparing data...")

        # ── Events ────────────────────────────────────────────────────────────
        events = self.config.news_events or []
        if not events:
            # Fallback to full high-impact event catalog (NFP + FOMC + CPI + Jobless Claims)
            events = ALL_HIGH_IMPACT_EVENTS

        ltf_df = self._apply_date_filter(
            ltf_df, self.config.date_from, self.config.date_to
        )
        if ltf_df.empty or not events:
            return self._empty_result(started_at)

        event_index   = self._build_event_index(events, ltf_df)
        total_candles = len(ltf_df)

        all_signals:  List[NewsSignal]     = []
        all_trades:   List[BacktestTrade]  = []
        equity_curve: List[Dict]           = []
        equity        = self.config.account_size
        active_trade: Optional[BacktestTrade] = None
        active_trade_entry_idx: Optional[int] = None
        last_trade_close_time: Optional[pd.Timestamp] = None

        ltf_lookback = getattr(self.config, "ltf_lookback", 200)
        htf_lookback = getattr(self.config, "htf_lookback", 60)
        pv           = getattr(self.config, "point_value", settings.NQ_POINT_VALUE)

        self._report(5, "Starting candle-by-candle analysis...")

        for i, (ts, candle) in enumerate(ltf_df.iterrows()):
            if i % 100 == 0:
                pct = 5 + (i / total_candles) * 85
                self._report(pct, f"Processing candle {i}/{total_candles}...")

            # ── Trade management first ────────────────────────────────────────
            if active_trade is not None:
                max_tc = getattr(self.config, "max_trade_candles", 0)
                if (
                    max_tc > 0
                    and active_trade_entry_idx is not None
                    and (i - active_trade_entry_idx) >= max_tc
                ):
                    result = "TIMEOUT"
                else:
                    result = self._check_trade_exit(active_trade, candle, ts)
                if result:
                    self._close_trade(active_trade, result, candle, ts, all_trades)
                    equity += active_trade.pnl_usd or 0.0
                    equity_curve.append({
                        "timestamp": ts.isoformat(),
                        "equity":    round(equity, 2),
                    })
                    last_trade_close_time = ts
                    active_trade = None
                    active_trade_entry_idx = None
                continue  # one trade at a time; skip signal scan this candle

            # ── Find active news event ────────────────────────────────────────
            active_event:    Optional[NewsEvent] = None
            candles_after:   int = 0

            for n in range(1, self.config.post_news_window_candles + 1):
                if i < n:
                    break
                past_ts = ltf_df.index[i - n]
                if past_ts in event_index:
                    active_event  = event_index[past_ts]
                    candles_after = n
                    break

            if active_event is None:
                continue

            # ── Daily loss circuit breaker ────────────────────────────────────
            _risk = getattr(self.config, "risk_pct", 1.0)
            if self._daily_loss_exceeded(all_trades, ts, self.config.account_size, max_daily_loss_pct=_risk * 2.0):
                continue
            if self._weekly_loss_exceeded(all_trades, ts, self.config.account_size, max_weekly_loss_pct=_risk * 4.0):
                continue

            # ── Zero-lookahead windows ────────────────────────────────────────
            ltf_window = ltf_df.iloc[max(0, i - ltf_lookback) : i + 1]
            htf_window = htf_df[htf_df.index < ts].iloc[-htf_lookback:]

            if len(ltf_window) < self.config.atr_period + candles_after + 2:
                continue

            current_price        = float(candle["close"])
            session, session_pri = get_session(ts)

            # ── Signal gates (news strategy: regime + cooldown disabled) ─────
            if getattr(self.config, "use_signal_gates", False):
                from strategy_engine.gates import apply_pre_signal_gates
                _gates = apply_pre_signal_gates(
                    ltf_window, ts, current_price,
                    symbol_type="FUTURES",
                    last_trade_close_time=last_trade_close_time,
                    run_regime=False,      # news events spike ATR/ADX — don't block on regime
                    run_session=False,     # session already checked in NewsConfig.session_filter
                    run_news_blackout=False,
                    run_cooldown=False,    # one trade per event; post_news_window handles timing
                )
                if not _gates.all_passed:
                    continue

            # ── Signal generation ─────────────────────────────────────────────
            signal = generate_news_signal(
                ltf_window,
                htf_window,
                self.config,
                current_price,
                session,
                session_pri,
                active_event,
                candles_after,
            )
            if signal is None:
                continue

            all_signals.append(signal)

            # ── Open trade ────────────────────────────────────────────────────
            risk_points = abs(signal.entry_price - signal.stop_loss)
            if risk_points == 0 or pv == 0:
                continue

            risk_amount = equity * (self.config.risk_pct / 100)
            contracts   = risk_amount / (risk_points * pv)
            contracts   = max(0.01, round(contracts, 2))

            active_trade = BacktestTrade(
                trade_id          = str(uuid.uuid4()),
                direction         = signal.direction,
                entry_price       = signal.entry_price,
                stop_loss         = signal.stop_loss,
                take_profit_1     = signal.take_profit_1,
                take_profit_2     = signal.take_profit_2,
                planned_rr        = signal.rr_ratio,
                contracts         = contracts,
                entry_time        = ts,
                initial_stop_loss = signal.stop_loss,
                session           = session,
                confluences_used  = list(signal.active_confluences),
            )
            active_trade_entry_idx = i

        # ── Force-close open trade at end of data ─────────────────────────────
        if active_trade is not None and not ltf_df.empty:
            last_ts     = ltf_df.index[-1]
            last_candle = ltf_df.iloc[-1]
            exit_price  = float(last_candle["close"])

            active_trade.exit_time  = last_ts
            active_trade.exit_price = exit_price
            active_trade.result     = "FORCE_CLOSE"

            if active_trade.direction == "LONG":
                pnl_pts = exit_price - active_trade.entry_price
            else:
                pnl_pts = active_trade.entry_price - exit_price

            active_trade.pnl_points = round(pnl_pts, 4)
            active_trade.pnl_usd    = round(pnl_pts * active_trade.contracts * pv, 2)
            all_trades.append(active_trade)
            equity += active_trade.pnl_usd or 0.0
            equity_curve.append({
                "timestamp": last_ts.isoformat(),
                "equity":    round(equity, 2),
            })

        self._report(95, "Calculating metrics...")
        metrics = calculate_metrics(all_trades, self.config.account_size)
        metrics["total_signals"] = len(all_signals)
        self._report(100, "Complete.")

        return BacktestResult(
            run_id       = self.run_id,
            config       = self.config,
            trades       = all_trades,
            signals      = all_signals,
            metrics      = metrics,
            equity_curve = equity_curve,
            started_at   = started_at,
            completed_at = datetime.utcnow(),
        )
