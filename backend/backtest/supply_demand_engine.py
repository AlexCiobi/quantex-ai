"""
Supply & Demand Zones backtest engine.

Inherits BaseBacktestEngine for zero-duplication trade management.
strategy_name = "SUPPLY_DEMAND"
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
from strategy_engine.supply_demand.signals import (
    SupplyDemandConfig,
    SupplyDemandSignal,
    generate_supply_demand_signal,
)


class SupplyDemandBacktestEngine(BaseBacktestEngine):
    """Supply & Demand zone strategy backtest engine."""

    strategy_name = "SUPPLY_DEMAND"

    def __init__(self, config: SupplyDemandConfig) -> None:
        self.config   = config
        self.run_id   = str(uuid.uuid4())
        self._progress_callback: Optional[Callable[[float, str], None]] = None

    def run(
        self,
        ltf_df: pd.DataFrame,
        htf_df: pd.DataFrame,
    ) -> BacktestResult:
        """
        Candle-by-candle backtest.  Zero-lookahead: at candle i only
        ltf_df.iloc[:i+1] and htf_df[index < ts] are used.
        """
        started_at = datetime.utcnow()
        self._report(0, "Preparing data...")

        ltf_df = self._apply_date_filter(
            ltf_df, self.config.date_from, self.config.date_to
        )
        if ltf_df.empty:
            return self._empty_result(started_at)

        total_candles = len(ltf_df)
        all_signals: List[SupplyDemandSignal] = []
        all_trades: List[BacktestTrade] = []
        equity_curve: List[Dict] = []
        equity      = self.config.account_size
        active_trade: Optional[BacktestTrade] = None
        active_trade_entry_idx: Optional[int] = None
        last_trade_close_time: Optional[pd.Timestamp] = None

        zone_lookback = getattr(self.config, "zone_lookback", 200)
        htf_lookback  = getattr(self.config, "htf_lookback",  60)
        pv            = getattr(self.config, "point_value", settings.NQ_POINT_VALUE)

        self._report(5, "Starting candle-by-candle analysis...")

        for i, (ts, candle) in enumerate(ltf_df.iterrows()):
            if i % 100 == 0:
                pct = 5 + (i / total_candles) * 85
                self._report(pct, f"Processing candle {i}/{total_candles}...")

            # ── Trade management first ─────────────────────────────────────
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
                continue   # one trade at a time; skip signal logic this candle

            # ── Session filter ─────────────────────────────────────────────
            _session, _ = get_session(ts)
            if _session not in self.config.session_filter:
                continue

            # ── Daily trade cap (max 2 per day) ───────────────────────────
            max_trades_per_day = getattr(self.config, "max_trades_per_day", 2)
            today_str   = ts.strftime("%Y-%m-%d")
            today_count = sum(1 for t in all_trades if t.entry_time.strftime("%Y-%m-%d") == today_str)
            if today_count >= max_trades_per_day:
                continue

            # ── Daily loss circuit breaker ─────────────────────────────────────
            _risk = getattr(self.config, "risk_pct", 1.0)
            if self._daily_loss_exceeded(all_trades, ts, self.config.account_size, max_daily_loss_pct=_risk * 2.0):
                continue
            if self._weekly_loss_exceeded(all_trades, ts, self.config.account_size, max_weekly_loss_pct=_risk * 4.0):
                continue

            # ── Zero-lookahead windows ─────────────────────────────────────
            ltf_window = ltf_df.iloc[max(0, i - zone_lookback): i + 1]
            htf_window = htf_df[htf_df.index < ts].iloc[-htf_lookback:]

            if len(ltf_window) < 20:
                continue

            current_price          = float(candle["close"])
            session, session_pri   = get_session(ts)

            # ── Signal gates ──────────────────────────────────────────────
            if getattr(self.config, "use_signal_gates", False):
                from strategy_engine.gates import apply_pre_signal_gates
                _gates = apply_pre_signal_gates(
                    ltf_window, ts, current_price,
                    symbol_type="FUTURES",
                    last_trade_close_time=last_trade_close_time,
                    run_regime=False,      # zone entries occur in low-ADX pullback environments
                    run_session=False,     # session already checked in generate_supply_demand_signal
                    run_news_blackout=False,
                    run_cooldown=False,    # one trade at a time is sufficient throttle
                )
                if not _gates.all_passed:
                    continue

            # ── Signal generation ──────────────────────────────────────────
            signal = generate_supply_demand_signal(
                ltf_window,
                htf_window,
                self.config,
                current_price,
                session,
                session_pri,
            )
            if signal is None:
                continue

            all_signals.append(signal)

            # ── Open trade ─────────────────────────────────────────────────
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

        # ── Force-close any open trade at end of data ─────────────────────
        if active_trade is not None and not ltf_df.empty:
            last_ts      = ltf_df.index[-1]
            last_candle  = ltf_df.iloc[-1]
            exit_price   = float(last_candle["close"])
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
