"""BacktestExecutor — walks OHLCV candles, simulates trades from strategy signals."""

from __future__ import annotations

import logging
import math
from collections import defaultdict
from datetime import datetime
from typing import List

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from strategies.models import Signal
from backtest.models import BacktestResult, TradeResult

logger = logging.getLogger(__name__)

TIMEOUT_CANDLES = 50


class BacktestExecutor:
    """Simulate a strategy against OHLCV data, producing a full BacktestResult."""

    def __init__(
        self,
        strategy: BaseStrategy,
        commission_per_trade: float = 2.50,
        nq_point_value: float = 20.0,
    ) -> None:
        self.strategy = strategy
        self.commission = commission_per_trade
        self.point_value = nq_point_value

    # ------------------------------------------------------------------
    # Public
    # ------------------------------------------------------------------

    def run(
        self,
        df: pd.DataFrame,
        symbol: str,
        timeframe: str,
        initial_capital: float = 10_000.0,
        risk_per_trade: float = 0.01,
        circuit_breaker_pct: float = 0.15,
    ) -> BacktestResult:
        """Run the full simulation and return metrics."""
        signals = self.strategy.generate_signals(df)
        signals.sort(key=lambda s: s.timestamp)
        logger.info("BacktestExecutor: %d signals from %s", len(signals), self.strategy.__class__.__name__)

        equity = initial_capital
        peak_equity = initial_capital
        trades: List[TradeResult] = []
        equity_curve: List[float] = [initial_capital]
        equity_curve_times: List[datetime] = []
        cb_triggered = False
        cb_at_trade = 0
        in_trade = False

        # Build a timestamp→index lookup for fast candle walking
        if "timestamp" in df.columns:
            ts_series = pd.to_datetime(df["timestamp"])
        else:
            ts_series = pd.to_datetime(df.index)

        for sig in signals:
            if cb_triggered:
                break
            if in_trade:
                continue

            # --- Position sizing ---
            risk_usd = equity * risk_per_trade
            sl_points = abs(sig.entry - sig.sl)
            if sl_points <= 0:
                continue
            size = max(1, math.floor(risk_usd / (sl_points * self.point_value)))

            # Find the first candle AFTER the signal timestamp
            start_mask = ts_series > pd.Timestamp(sig.timestamp)
            start_indices = df.index[start_mask]
            if len(start_indices) == 0:
                continue

            start_iloc = df.index.get_loc(start_indices[0])
            end_iloc = min(start_iloc + TIMEOUT_CANDLES, len(df))

            # --- Simulate ---
            trade = self._simulate_trade(df, sig, start_iloc, end_iloc, size, equity)
            if trade is None:
                continue

            in_trade = False  # trade is complete
            equity = trade.equity_after
            trades.append(trade)

            equity_curve.append(equity)
            equity_curve_times.append(trade.exit_time)

            # --- Circuit breaker ---
            if equity > peak_equity:
                peak_equity = equity
            drawdown = (peak_equity - equity) / peak_equity if peak_equity > 0 else 0
            if drawdown >= circuit_breaker_pct:
                cb_triggered = True
                cb_at_trade = len(trades)
                logger.info("Circuit breaker triggered at trade #%d (%.1f%% drawdown)", cb_at_trade, drawdown * 100)

        # --- Compute metrics ---
        start_date = ts_series.iloc[0].to_pydatetime() if len(ts_series) > 0 else datetime.utcnow()
        end_date = ts_series.iloc[-1].to_pydatetime() if len(ts_series) > 0 else datetime.utcnow()

        return self._build_result(
            trades=trades,
            equity_curve=equity_curve,
            equity_curve_times=equity_curve_times,
            initial_capital=initial_capital,
            symbol=symbol,
            timeframe=timeframe,
            start_date=start_date,
            end_date=end_date,
            cb_triggered=cb_triggered,
            cb_at_trade=cb_at_trade,
        )

    # ------------------------------------------------------------------
    # Trade simulation
    # ------------------------------------------------------------------

    def _simulate_trade(
        self,
        df: pd.DataFrame,
        sig: Signal,
        start_iloc: int,
        end_iloc: int,
        size: int,
        equity: float,
    ) -> TradeResult | None:
        is_long = sig.direction == "LONG"
        entry = sig.entry
        sl = sig.sl
        tp1 = sig.tp1
        tp2 = sig.tp2
        tp3 = sig.tp3

        mae = 0.0  # worst adverse excursion
        mfe = 0.0  # best favorable excursion
        exit_price = None
        exit_type = None
        exit_time = None

        for iloc in range(start_iloc, end_iloc):
            h = float(df["high"].iloc[iloc])
            l = float(df["low"].iloc[iloc])
            c = float(df["close"].iloc[iloc])

            if "timestamp" in df.columns:
                candle_ts = pd.Timestamp(df["timestamp"].iloc[iloc]).to_pydatetime()
            else:
                candle_ts = pd.Timestamp(df.index[iloc]).to_pydatetime()

            # Track MAE / MFE
            if is_long:
                adverse = entry - l
                favorable = h - entry
            else:
                adverse = h - entry
                favorable = entry - l

            mae = max(mae, adverse)
            mfe = max(mfe, favorable)

            # Check exits — worst-case first: if SL and TP both possible, exit at SL
            if is_long:
                sl_hit = l <= sl
                tp3_hit = h >= tp3
                tp2_hit = h >= tp2
                tp1_hit = h >= tp1
            else:
                sl_hit = h >= sl
                tp3_hit = l <= tp3
                tp2_hit = l <= tp2
                tp1_hit = l <= tp1

            if sl_hit:
                exit_price = sl
                exit_type = "SL"
                exit_time = candle_ts
                break
            if tp3_hit:
                exit_price = tp3
                exit_type = "TP3"
                exit_time = candle_ts
                break
            if tp2_hit:
                exit_price = tp2
                exit_type = "TP2"
                exit_time = candle_ts
                break
            if tp1_hit:
                exit_price = tp1
                exit_type = "TP1"
                exit_time = candle_ts
                break

        # Timeout — no exit found
        if exit_price is None:
            last_iloc = end_iloc - 1
            if last_iloc < len(df):
                exit_price = float(df["close"].iloc[last_iloc])
                exit_type = "TIMEOUT"
                if "timestamp" in df.columns:
                    exit_time = pd.Timestamp(df["timestamp"].iloc[last_iloc]).to_pydatetime()
                else:
                    exit_time = pd.Timestamp(df.index[last_iloc]).to_pydatetime()
            else:
                return None

        # PnL
        if is_long:
            gross_points = exit_price - entry
        else:
            gross_points = entry - exit_price

        pnl_usd = gross_points * self.point_value * size - (self.commission * 2)

        entry_time = sig.timestamp
        if not isinstance(entry_time, datetime):
            entry_time = pd.Timestamp(entry_time).to_pydatetime()

        return TradeResult(
            signal=sig,
            entry_time=entry_time,
            exit_time=exit_time,
            exit_type=exit_type,
            entry_price=entry,
            exit_price=exit_price,
            pnl_points=gross_points,
            pnl_usd=pnl_usd,
            position_size=size,
            mae=mae,
            mfe=mfe,
            equity_before=equity,
            equity_after=equity + pnl_usd,
        )

    # ------------------------------------------------------------------
    # Metrics
    # ------------------------------------------------------------------

    def _build_result(
        self,
        trades: List[TradeResult],
        equity_curve: List[float],
        equity_curve_times: List[datetime],
        initial_capital: float,
        symbol: str,
        timeframe: str,
        start_date: datetime,
        end_date: datetime,
        cb_triggered: bool,
        cb_at_trade: int,
    ) -> BacktestResult:
        total = len(trades)
        winners = [t for t in trades if t.pnl_usd > 0]
        losers = [t for t in trades if t.pnl_usd <= 0]

        win_pnls = [t.pnl_usd for t in winners]
        loss_pnls = [t.pnl_usd for t in losers]
        all_pnls = [t.pnl_usd for t in trades]

        gross_profit = sum(win_pnls) if win_pnls else 0.0
        gross_loss = abs(sum(loss_pnls)) if loss_pnls else 0.0

        final = equity_curve[-1] if equity_curve else initial_capital

        # Profit factor
        profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else 999.0

        # Win rate
        win_rate = len(winners) / total if total > 0 else 0.0

        # Avg R:R on winners
        avg_rr = 0.0
        if winners:
            rrs = []
            for t in winners:
                risk = abs(t.entry_price - t.signal.sl)
                if risk > 0:
                    rrs.append(t.pnl_points / risk)
            avg_rr = float(np.mean(rrs)) if rrs else 0.0

        # Expectancy
        expectancy = float(np.mean(all_pnls)) if all_pnls else 0.0

        # Avg winning / losing trade
        avg_win = float(np.mean(win_pnls)) if win_pnls else 0.0
        avg_loss = float(np.mean(loss_pnls)) if loss_pnls else 0.0

        # Largest win / loss
        largest_win = max(win_pnls) if win_pnls else 0.0
        largest_loss = min(loss_pnls) if loss_pnls else 0.0

        # Consecutive wins / losses
        max_con_wins, max_con_losses = self._consecutive_streaks(trades)

        # Max drawdown
        dd_pct, dd_usd = self._max_drawdown(equity_curve)

        # Sharpe ratio (annualised from daily returns)
        sharpe = self._sharpe_ratio(equity_curve, equity_curve_times)

        # Monthly returns
        monthly = self._monthly_returns(trades, initial_capital, equity_curve)

        return BacktestResult(
            strategy_name=trades[0].signal.strategy_name if trades else "",
            symbol=symbol,
            timeframe=timeframe,
            start_date=start_date,
            end_date=end_date,
            initial_capital=initial_capital,
            final_capital=final,
            total_pnl_usd=final - initial_capital,
            total_trades=total,
            winning_trades=len(winners),
            losing_trades=len(losers),
            win_rate=win_rate,
            profit_factor=profit_factor,
            sharpe_ratio=sharpe,
            max_drawdown_pct=dd_pct,
            max_drawdown_usd=dd_usd,
            avg_rr=avg_rr,
            expectancy=expectancy,
            avg_winning_trade=avg_win,
            avg_losing_trade=avg_loss,
            largest_win=largest_win,
            largest_loss=largest_loss,
            consecutive_wins_max=max_con_wins,
            consecutive_losses_max=max_con_losses,
            equity_curve=equity_curve,
            equity_curve_times=equity_curve_times,
            monthly_returns=monthly,
            trades=trades,
            circuit_breaker_triggered=cb_triggered,
            circuit_breaker_at_trade=cb_at_trade,
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _max_drawdown(equity_curve: List[float]) -> tuple[float, float]:
        if len(equity_curve) < 2:
            return 0.0, 0.0
        peak = equity_curve[0]
        max_dd_pct = 0.0
        max_dd_usd = 0.0
        for eq in equity_curve:
            if eq > peak:
                peak = eq
            dd_usd = peak - eq
            dd_pct = dd_usd / peak if peak > 0 else 0.0
            if dd_pct > max_dd_pct:
                max_dd_pct = dd_pct
                max_dd_usd = dd_usd
        return max_dd_pct, max_dd_usd

    @staticmethod
    def _sharpe_ratio(equity_curve: List[float], times: List[datetime]) -> float:
        if len(equity_curve) < 3 or len(times) < 2:
            return 0.0

        # Group equity changes by date to get daily returns
        daily: dict[str, float] = {}
        # equity_curve[0] = initial, equity_curve[1..] correspond to times[0..]
        for i, t in enumerate(times):
            day = t.strftime("%Y-%m-%d")
            eq_before = equity_curve[i]
            eq_after = equity_curve[i + 1]
            ret = (eq_after - eq_before) / eq_before if eq_before > 0 else 0.0
            daily[day] = daily.get(day, 0.0) + ret

        returns = list(daily.values())
        if len(returns) < 2:
            return 0.0
        mean = float(np.mean(returns))
        std = float(np.std(returns, ddof=1))
        if std == 0:
            return 0.0
        return (mean / std) * np.sqrt(252)

    @staticmethod
    def _consecutive_streaks(trades: List[TradeResult]) -> tuple[int, int]:
        max_w = 0
        max_l = 0
        cur_w = 0
        cur_l = 0
        for t in trades:
            if t.pnl_usd > 0:
                cur_w += 1
                cur_l = 0
            else:
                cur_l += 1
                cur_w = 0
            max_w = max(max_w, cur_w)
            max_l = max(max_l, cur_l)
        return max_w, max_l

    @staticmethod
    def _monthly_returns(
        trades: List[TradeResult],
        initial_capital: float,
        equity_curve: List[float],
    ) -> dict[str, float]:
        if not trades:
            return {}

        monthly_pnl: dict[str, float] = defaultdict(float)
        monthly_start_eq: dict[str, float] = {}

        running_eq = initial_capital
        for t in trades:
            key = t.exit_time.strftime("%Y-%m")
            if key not in monthly_start_eq:
                monthly_start_eq[key] = running_eq
            monthly_pnl[key] += t.pnl_usd
            running_eq += t.pnl_usd

        result: dict[str, float] = {}
        for key in sorted(monthly_pnl.keys()):
            start = monthly_start_eq[key]
            result[key] = monthly_pnl[key] / start if start > 0 else 0.0
        return result
