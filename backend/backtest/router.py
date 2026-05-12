"""API router for the new BacktestExecutor — POST /run, GET /history, GET /{id}."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, desc, text
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db, AsyncSessionLocal
from strategies import get_strategy
from services.backtest_data_service import BacktestDataService
from backtest.executor import BacktestExecutor
from backtest.models import BacktestResult

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/backtest/v2", tags=["backtest-v2"])

VALID_TIMEFRAMES = {"5m", "15m", "1H", "4H", "D"}


# -- Request / Response schemas ------------------------------------------------

class BacktestRunRequest(BaseModel):
    strategy: str
    symbol: str = "NQ1!"
    start_date: date
    end_date: date
    timeframe: str = "15m"
    initial_capital: float = 10_000.0
    risk_per_trade: float = 0.01
    params: dict = {}


# -- Helpers -------------------------------------------------------------------

def _serialize_result(r: BacktestResult) -> dict:
    """Convert BacktestResult to a JSON-safe dict."""
    import numpy as _np

    def _safe(v):
        if isinstance(v, _np.floating):
            return float(v)
        if isinstance(v, _np.integer):
            return int(v)
        if isinstance(v, datetime):
            return v.isoformat()
        if isinstance(v, float) and (v != v or abs(v) == float("inf")):
            return None
        return v

    trades_json = []
    for t in r.trades:
        trades_json.append({
            "strategy_name": t.signal.strategy_name,
            "direction": t.signal.direction,
            "entry_time": t.entry_time.isoformat() if t.entry_time else None,
            "exit_time": t.exit_time.isoformat() if t.exit_time else None,
            "exit_type": t.exit_type,
            "entry_price": _safe(t.entry_price),
            "exit_price": _safe(t.exit_price),
            "pnl_points": _safe(t.pnl_points),
            "pnl_usd": _safe(t.pnl_usd),
            "position_size": _safe(t.position_size),
            "mae": _safe(t.mae),
            "mfe": _safe(t.mfe),
            "confluence_score": t.signal.confluence_score,
            "reason": t.signal.reason,
        })

    return {
        "strategy_name": r.strategy_name,
        "symbol": r.symbol,
        "timeframe": r.timeframe,
        "start_date": r.start_date.isoformat() if r.start_date else None,
        "end_date": r.end_date.isoformat() if r.end_date else None,
        "initial_capital": _safe(r.initial_capital),
        "final_capital": _safe(r.final_capital),
        "total_pnl_usd": _safe(r.total_pnl_usd),
        "total_trades": r.total_trades,
        "winning_trades": r.winning_trades,
        "losing_trades": r.losing_trades,
        "win_rate": _safe(r.win_rate),
        "profit_factor": _safe(r.profit_factor),
        "sharpe_ratio": _safe(r.sharpe_ratio),
        "max_drawdown_pct": _safe(r.max_drawdown_pct),
        "max_drawdown_usd": _safe(r.max_drawdown_usd),
        "avg_rr": _safe(r.avg_rr),
        "expectancy": _safe(r.expectancy),
        "avg_winning_trade": _safe(r.avg_winning_trade),
        "avg_losing_trade": _safe(r.avg_losing_trade),
        "largest_win": _safe(r.largest_win),
        "largest_loss": _safe(r.largest_loss),
        "consecutive_wins_max": r.consecutive_wins_max,
        "consecutive_losses_max": r.consecutive_losses_max,
        "equity_curve": [_safe(e) for e in r.equity_curve],
        "equity_curve_times": [t.isoformat() if isinstance(t, datetime) else t for t in r.equity_curve_times],
        "monthly_returns": {k: _safe(v) for k, v in r.monthly_returns.items()},
        "circuit_breaker_triggered": r.circuit_breaker_triggered,
        "circuit_breaker_at_trade": r.circuit_breaker_at_trade,
        "claude_analysis": "",
        "trades": trades_json,
    }


# -- Endpoints -----------------------------------------------------------------

@router.post("/run")
async def run_backtest(req: BacktestRunRequest, db: AsyncSession = Depends(get_db)):
    """Run a backtest and return full results."""
    if req.timeframe not in VALID_TIMEFRAMES:
        raise HTTPException(400, f"Invalid timeframe '{req.timeframe}'. Valid: {sorted(VALID_TIMEFRAMES)}")

    # Fetch data
    svc = BacktestDataService(db)
    start_dt = datetime.combine(req.start_date, datetime.min.time())
    end_dt = datetime.combine(req.end_date, datetime.max.time())
    try:
        df = await svc.get_ohlcv(req.symbol, req.timeframe, start_dt, end_dt)
    except ValueError as e:
        raise HTTPException(400, str(e))

    if df.empty:
        raise HTTPException(400, "No OHLCV data returned for the requested range.")

    # Run strategy
    strategy = get_strategy(req.strategy, req.params)
    executor = BacktestExecutor(strategy)
    result = executor.run(
        df=df,
        symbol=req.symbol,
        timeframe=req.timeframe,
        initial_capital=req.initial_capital,
        risk_per_trade=req.risk_per_trade,
    )

    # Persist to DB
    serialized = _serialize_result(result)
    await db.execute(text(
        """INSERT INTO executor_backtest_runs
           (strategy_name, params_json, symbol, timeframe, start_date, end_date, results_json, claude_analysis)
           VALUES (:sn, :pj, :sym, :tf, :sd, :ed, :rj, '')"""
    ), {
        "sn": req.strategy,
        "pj": json.dumps(req.params),
        "sym": req.symbol,
        "tf": req.timeframe,
        "sd": req.start_date.isoformat(),
        "ed": req.end_date.isoformat(),
        "rj": json.dumps(serialized),
    })
    await db.commit()

    return serialized


@router.get("/history")
async def backtest_history(db: AsyncSession = Depends(get_db)):
    """Return last 20 runs (summary only, no trades list)."""
    rows = await db.execute(text(
        """SELECT id, strategy_name, symbol, timeframe, start_date, end_date,
                  results_json, created_at
           FROM executor_backtest_runs
           ORDER BY created_at DESC LIMIT 20"""
    ))
    results = []
    for row in rows.fetchall():
        rj = json.loads(row[6]) if row[6] else {}
        results.append({
            "id": row[0],
            "strategy_name": row[1],
            "symbol": row[2],
            "timeframe": row[3],
            "start_date": row[4],
            "end_date": row[5],
            "win_rate": rj.get("win_rate"),
            "profit_factor": rj.get("profit_factor"),
            "total_pnl_usd": rj.get("total_pnl_usd"),
            "total_trades": rj.get("total_trades"),
            "created_at": row[7].isoformat() if row[7] else None,
        })
    return results


@router.get("/{run_id}")
async def get_backtest_detail(run_id: int, db: AsyncSession = Depends(get_db)):
    """Return full BacktestResult for a single run including trades."""
    row = await db.execute(text(
        "SELECT results_json FROM executor_backtest_runs WHERE id = :id"
    ), {"id": run_id})
    result = row.fetchone()
    if not result:
        raise HTTPException(404, "Backtest run not found")
    return json.loads(result[0])
