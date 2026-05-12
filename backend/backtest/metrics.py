"""
Backtesting performance metrics calculation.
"""

from typing import Dict, List, Optional
import numpy as np


def calculate_metrics(trades: list, initial_equity: float) -> Dict:
    """
    Calculate all backtesting performance metrics from a list of BacktestTrade objects.
    """
    if not trades:
        return _empty_metrics()

    total_trades = len(trades)

    # Treat TIMEOUT trades by PnL outcome (a profitable timeout is still a win)
    timeouts = [t for t in trades if t.result == "TIMEOUT"]
    wins = [t for t in trades if t.result == "WIN" or
            (t.result == "TIMEOUT" and t.pnl_usd is not None and t.pnl_usd > 0)]
    losses = [t for t in trades if t.result == "LOSS" or
              (t.result == "TIMEOUT" and t.pnl_usd is not None and t.pnl_usd < 0)]
    breakevens = [t for t in trades if t.result == "BREAKEVEN" or
                  (t.result == "TIMEOUT" and t.pnl_usd is not None and t.pnl_usd == 0)]

    win_count = len(wins)
    loss_count = len(losses)
    be_count = len(breakevens)
    timeout_count = len(timeouts)

    win_rate = (win_count / total_trades * 100) if total_trades > 0 else 0

    # RR metrics
    rr_values = [t.achieved_rr for t in trades if t.achieved_rr is not None]
    avg_rr = float(np.mean(rr_values)) if rr_values else 0

    # PnL (use all profitable vs all losing trades, including timeouts)
    gross_profit = sum(t.pnl_usd for t in wins if t.pnl_usd is not None)
    gross_loss = abs(sum(t.pnl_usd for t in losses if t.pnl_usd is not None))
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else float("inf")

    total_pnl_usd = sum(t.pnl_usd for t in trades if t.pnl_usd is not None)
    total_pnl_points = sum(t.pnl_points for t in trades if t.pnl_points is not None)

    # Max consecutive losses
    max_consec_losses = _max_consecutive_losses(trades)

    # Drawdown
    max_dd_pct, max_dd_points = _calculate_drawdown(trades, initial_equity)

    # Sharpe ratio (simplified — daily returns)
    sharpe = _calculate_sharpe(trades)

    # Session analysis
    best_session = _best_session(trades)

    # Day of week analysis
    best_day = _best_day_of_week(trades)

    return {
        "total_signals": None,  # filled by engine
        "total_trades": total_trades,
        "wins": win_count,
        "losses": loss_count,
        "breakevens": be_count,
        "timeouts": timeout_count,
        "win_rate": round(win_rate, 1),
        "avg_rr_achieved": round(avg_rr, 2),
        "profit_factor": round(profit_factor, 2) if profit_factor != float("inf") else 999.0,
        "max_consecutive_losses": max_consec_losses,
        "max_drawdown_pct": round(max_dd_pct, 2),
        "max_drawdown_points": round(max_dd_points, 2),
        "sharpe_ratio": round(sharpe, 3),
        "total_pnl_points": round(total_pnl_points, 2),
        "total_pnl_usd": round(total_pnl_usd, 2),
        "gross_profit_usd": round(gross_profit, 2),
        "gross_loss_usd": round(gross_loss, 2),
        "best_session": best_session,
        "best_day_of_week": best_day,
    }


def _max_consecutive_losses(trades: list) -> int:
    max_consec = 0
    current = 0
    for t in trades:
        is_loss = t.result == "LOSS" or (t.result == "TIMEOUT" and t.pnl_usd is not None and t.pnl_usd < 0)
        if is_loss:
            current += 1
            max_consec = max(max_consec, current)
        else:
            current = 0
    return max_consec


def _calculate_drawdown(trades: list, initial_equity: float):
    """Calculate max drawdown in % (from peak) and NQ points."""
    equity = initial_equity
    peak = initial_equity
    max_dd_usd = 0
    max_dd_peak = initial_equity  # peak at which the max drawdown started
    max_dd_points = 0

    for t in trades:
        if t.pnl_usd is not None:
            equity += t.pnl_usd
        if equity > peak:
            peak = equity
        dd_usd = peak - equity
        if dd_usd > max_dd_usd:
            max_dd_usd = dd_usd
            max_dd_peak = peak
        if t.pnl_points and t.pnl_points < 0:
            if abs(t.pnl_points) > max_dd_points:
                max_dd_points = abs(t.pnl_points)

    # Standard definition: drawdown % = drop from peak / peak value
    max_dd_pct = (max_dd_usd / max_dd_peak * 100) if max_dd_peak > 0 else 0
    return max_dd_pct, max_dd_points


def _calculate_sharpe(trades: list, risk_free_rate: float = 0.0) -> float:
    """Simplified Sharpe ratio based on trade PnL."""
    if len(trades) < 2:
        return 0.0
    pnls = [t.pnl_usd for t in trades if t.pnl_usd is not None]
    if not pnls:
        return 0.0
    returns = np.array(pnls)
    mean_return = np.mean(returns)
    std_return = np.std(returns, ddof=1)
    if std_return == 0:
        return 0.0
    return float((mean_return - risk_free_rate) / std_return)


def _best_session(trades: list) -> Optional[str]:
    if not trades:
        return None
    session_pnl: Dict[str, float] = {}
    for t in trades:
        s = t.session or "UNKNOWN"
        session_pnl[s] = session_pnl.get(s, 0) + (t.pnl_usd or 0)
    if not session_pnl:
        return None
    return max(session_pnl, key=session_pnl.get)


def _best_day_of_week(trades: list) -> Optional[str]:
    if not trades:
        return None
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    day_pnl: Dict[str, float] = {}
    for t in trades:
        if t.entry_time:
            day = days[t.entry_time.weekday()]
            day_pnl[day] = day_pnl.get(day, 0) + (t.pnl_usd or 0)
    if not day_pnl:
        return None
    return max(day_pnl, key=day_pnl.get)


def _empty_metrics() -> Dict:
    return {
        "total_signals": 0,
        "total_trades": 0,
        "wins": 0,
        "losses": 0,
        "breakevens": 0,
        "timeouts": 0,
        "win_rate": 0,
        "avg_rr_achieved": 0,
        "profit_factor": 0,
        "max_consecutive_losses": 0,
        "max_drawdown_pct": 0,
        "max_drawdown_points": 0,
        "sharpe_ratio": 0,
        "total_pnl_points": 0,
        "total_pnl_usd": 0,
        "gross_profit_usd": 0,
        "gross_loss_usd": 0,
        "best_session": None,
        "best_day_of_week": None,
    }
