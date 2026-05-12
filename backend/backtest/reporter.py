"""
Backtest report generator — converts BacktestResult to API-friendly JSON.
"""

from typing import Dict, List
from backtest.engine import BacktestResult, BacktestTrade


def generate_report(result: BacktestResult) -> Dict:
    """Convert a BacktestResult to a fully serializable dict for the API."""
    metrics = result.metrics.copy()
    metrics["total_signals"] = len(result.signals)
    metrics["total_trades"] = len(result.trades)

    return {
        "run_id": result.run_id,
        "config": {
            "symbol": result.config.symbol,
            "ltf": result.config.ltf,
            "htf": result.config.htf,
            "date_from": result.config.date_from.isoformat() if result.config.date_from else None,
            "date_to": result.config.date_to.isoformat() if result.config.date_to else None,
            "account_size": result.config.account_size,
            "risk_pct": result.config.risk_pct,
            "min_rr": result.config.min_rr,
            "min_confluences": result.config.min_confluences,
        },
        "metrics": metrics,
        "equity_curve": result.equity_curve,
        "trades": [_trade_to_dict(t) for t in result.trades],
        "signals_count": len(result.signals),
        "started_at": result.started_at.isoformat(),
        "completed_at": result.completed_at.isoformat() if result.completed_at else None,
        "duration_seconds": (
            (result.completed_at - result.started_at).total_seconds()
            if result.completed_at else None
        ),
    }


def _trade_to_dict(trade: BacktestTrade) -> Dict:
    return {
        "trade_id": trade.trade_id,
        "direction": trade.direction,
        "entry_price": trade.entry_price,
        "exit_price": trade.exit_price,
        "stop_loss": trade.stop_loss,
        "take_profit_1": trade.take_profit_1,
        "take_profit_2": trade.take_profit_2,
        "planned_rr": trade.planned_rr,
        "achieved_rr": trade.achieved_rr,
        "contracts": trade.contracts,
        "pnl_points": trade.pnl_points,
        "pnl_usd": trade.pnl_usd,
        "result": trade.result,
        "entry_time": trade.entry_time.isoformat() if trade.entry_time else None,
        "exit_time": trade.exit_time.isoformat() if trade.exit_time else None,
        "session": trade.session,
        "confluences_used": trade.confluences_used,
    }
