"""
BaseBacktestEngine — shared machinery for all SmartFlow backtest engines.

Extracted from the three concrete engines (SMC, Continuation, Breakout) to
eliminate code duplication.  Concrete engines inherit from this class and
only implement `run()`.

Shared functionality:
  - Progress callback  (_report / _report_progress alias)
  - Trade management   (_check_trade_exit, _close_trade)
  - Date range filter  (_apply_date_filter)
  - Empty result factory (_empty_result)
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Callable, Dict, List, Optional

import pandas as pd

from backtest.types import BacktestResult, BacktestTrade
from config import settings


class BaseBacktestEngine(ABC):
    """
    Abstract base for SMC, Continuation, and Breakout backtest engines.

    Concrete subclasses must:
      - Set self.config to a config dataclass that carries:
          be_trigger_r    (optional — falls back to settings.BE_TRIGGER_R)
          trail_trigger_r (optional — falls back to be_trigger_r + 1.0)
          point_value     (optional — falls back to settings.NQ_POINT_VALUE)
      - Set self.run_id = str(uuid.uuid4())
      - Implement run(ltf_df, htf_df) -> BacktestResult
    """

    # Subclasses set this for DB tagging ("SMC" | "CONTINUATION" | "BREAKOUT")
    strategy_name: str = "UNKNOWN"

    # ── Progress callback ──────────────────────────────────────────────────────

    def set_progress_callback(self, cb: Callable[[float, str], None]) -> None:
        self._progress_callback = cb

    def _report(self, pct: float, msg: str) -> None:
        if getattr(self, "_progress_callback", None):
            self._progress_callback(pct, msg)

    # Alias so the SMC engine (which calls _report_progress) also works
    _report_progress = _report

    # ── Date filter ───────────────────────────────────────────────────────────

    @staticmethod
    def _apply_date_filter(
        df: pd.DataFrame,
        date_from: Optional[datetime],
        date_to: Optional[datetime],
    ) -> pd.DataFrame:
        """
        Slice df to [date_from, date_to].

        Handles both tz-naive and tz-aware datetime inputs safely — avoids
        the pandas ValueError when passing a tz-aware datetime with tz=.
        """
        if date_from:
            ts = pd.Timestamp(date_from)
            ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
            df = df[df.index >= ts]
        if date_to:
            ts = pd.Timestamp(date_to)
            ts = ts.tz_localize("UTC") if ts.tzinfo is None else ts.tz_convert("UTC")
            df = df[df.index <= ts]
        return df

    # ── Daily drawdown circuit breaker ────────────────────────────────────────

    @staticmethod
    def _daily_loss_exceeded(
        all_trades: list,
        ts,
        account_size: float,
        max_daily_loss_pct: float = 1.0,
    ) -> bool:
        """
        Return True if losses on `ts.date()` already exceed max_daily_loss_pct
        of the initial account size.  Used to skip new entries on bad days.
        """
        if max_daily_loss_pct <= 0:
            return False
        today_str = ts.strftime("%Y-%m-%d")
        daily_loss = sum(
            (t.pnl_usd or 0.0)
            for t in all_trades
            if t.entry_time.strftime("%Y-%m-%d") == today_str and (t.pnl_usd or 0.0) < 0
        )
        limit = account_size * (max_daily_loss_pct / 100.0)
        return abs(daily_loss) >= limit

    @staticmethod
    def _weekly_loss_exceeded(
        all_trades: list,
        ts,
        account_size: float,
        max_weekly_loss_pct: float = 3.0,
    ) -> bool:
        """
        Return True if cumulative losses this calendar week already exceed
        max_weekly_loss_pct of the initial account.  Prevents consecutive
        losing-day spirals from compounding into large drawdowns.
        """
        if max_weekly_loss_pct <= 0:
            return False
        # Monday of the current week
        week_start = ts - pd.Timedelta(days=ts.weekday())
        weekly_loss = sum(
            (t.pnl_usd or 0.0)
            for t in all_trades
            if t.entry_time >= week_start and (t.pnl_usd or 0.0) < 0
        )
        limit = account_size * (max_weekly_loss_pct / 100.0)
        return abs(weekly_loss) >= limit

    # ── Trade management ──────────────────────────────────────────────────────

    def _check_trade_exit(
        self, trade: BacktestTrade, candle, ts: datetime
    ) -> Optional[str]:
        """
        Check SL, TP1, and trailing stop for the current candle.

        Returns "WIN" | "LOSS" | "BREAKEVEN" | None.
        Mutates trade.stop_loss in-place for BE / trailing moves.

        BE trigger  : config.be_trigger_r    (default settings.BE_TRIGGER_R = 1.5)
        Trail trigger: config.trail_trigger_r (default be_r + 1.0 = 2.5)
        """
        risk = abs(trade.entry_price - trade.stop_loss)
        if risk == 0:
            # SL is at entry — check if BE was already applied (initial SL was away from entry)
            # If so and price hits the SL level, return BREAKEVEN.
            # If initial SL was also at entry (degenerate trade), nothing to do.
            initial_sl = trade.initial_stop_loss
            if initial_sl is not None and abs(initial_sl - trade.entry_price) > 0:
                if trade.direction == "LONG" and candle["low"] <= trade.stop_loss:
                    return "BREAKEVEN"
                if trade.direction == "SHORT" and candle["high"] >= trade.stop_loss:
                    return "BREAKEVEN"
            return None

        be_r    = getattr(self.config, "be_trigger_r",    settings.BE_TRIGGER_R)
        trail_r = getattr(self.config, "trail_trigger_r", be_r + 1.0)

        if trade.direction == "LONG":
            be_trigger    = trade.entry_price + risk * be_r
            trail_trigger = trade.entry_price + risk * trail_r

            # Trailing / BE moves (applied before exit checks)
            if candle["high"] >= trail_trigger and trade.stop_loss < trade.entry_price + risk:
                trade.stop_loss = trade.entry_price + risk     # lock +1R

            elif candle["high"] >= be_trigger and trade.stop_loss < trade.entry_price:
                trade.stop_loss = trade.entry_price            # move to BE

            # SL checked FIRST (worst-case: if both SL and TP hit, assume SL)
            if candle["low"] <= trade.stop_loss:
                if trade.stop_loss > trade.entry_price:
                    return "WIN"
                return "LOSS" if trade.stop_loss < trade.entry_price else "BREAKEVEN"

            # TP1 only if SL was NOT hit
            if candle["high"] >= trade.take_profit_1:
                return "WIN"

        else:  # SHORT
            be_trigger    = trade.entry_price - risk * be_r
            trail_trigger = trade.entry_price - risk * trail_r

            # Trailing / BE moves
            if candle["low"] <= trail_trigger and trade.stop_loss > trade.entry_price - risk:
                trade.stop_loss = trade.entry_price - risk

            elif candle["low"] <= be_trigger and trade.stop_loss > trade.entry_price:
                trade.stop_loss = trade.entry_price

            # SL checked FIRST (worst-case)
            if candle["high"] >= trade.stop_loss:
                if trade.stop_loss < trade.entry_price:
                    return "WIN"
                return "LOSS" if trade.stop_loss > trade.entry_price else "BREAKEVEN"

            # TP1 only if SL was NOT hit
            if candle["low"] <= trade.take_profit_1:
                return "WIN"

        return None

    def _close_trade(
        self,
        trade: BacktestTrade,
        result: str,
        candle,
        ts: datetime,
        all_trades: List[BacktestTrade],
    ) -> BacktestTrade:
        """
        Finalise a trade: set exit price, compute PnL, append to all_trades.

        Uses config.point_value (if present) or falls back to settings.NQ_POINT_VALUE.
        """
        point_value = getattr(self.config, "point_value", settings.NQ_POINT_VALUE)

        trade.exit_time = ts
        trade.result    = result

        if result == "WIN":
            if trade.stop_loss > trade.entry_price and trade.stop_loss < trade.take_profit_1:
                trade.exit_price = trade.stop_loss    # trailing stop WIN
            else:
                trade.exit_price = trade.take_profit_1
        elif result == "BREAKEVEN":
            trade.exit_price = trade.entry_price
        elif result == "TIMEOUT":
            trade.exit_price = float(candle["close"])   # exit at current close
        else:
            trade.exit_price = trade.stop_loss

        if trade.direction == "LONG":
            pnl_points = trade.exit_price - trade.entry_price
        else:
            pnl_points = trade.entry_price - trade.exit_price

        trade.pnl_points = round(pnl_points, 4)
        trade.pnl_usd    = round(pnl_points * trade.contracts * point_value, 2)

        # Always use the INITIAL stop loss for RR — the current SL may have moved to BE/trail
        initial_sl = trade.initial_stop_loss if trade.initial_stop_loss is not None else trade.stop_loss
        risk_points = abs(trade.entry_price - initial_sl)
        if risk_points > 0:
            trade.achieved_rr = round(pnl_points / risk_points, 2)

        all_trades.append(trade)
        return trade

    # ── Empty result factory ──────────────────────────────────────────────────

    def _empty_result(self, started_at: datetime) -> BacktestResult:
        return BacktestResult(
            run_id       = self.run_id,
            config       = self.config,        # type: ignore[arg-type]
            trades       = [],
            signals      = [],
            metrics      = {"total_signals": 0, "total_trades": 0, "account_blown": False},
            equity_curve = [],
            started_at   = started_at,
            completed_at = datetime.utcnow(),
        )

    # ── Abstract ──────────────────────────────────────────────────────────────

    @abstractmethod
    def run(self, ltf_df: pd.DataFrame, htf_df: pd.DataFrame) -> BacktestResult:
        """Execute the backtest. Must be implemented by each concrete engine."""
        ...
