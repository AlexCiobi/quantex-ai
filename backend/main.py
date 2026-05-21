"""
SmartFlow AI — FastAPI Backend
WebSocket + REST API for live analysis, backtesting, and IBKR integration.
"""

import asyncio
import json
import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Dict, List, Optional, Set

import pandas as pd
import uvicorn
from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect, BackgroundTasks, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from config import settings, SetupState
from database import init_db, get_db
from data.tv_fetcher import get_fetcher, fetch_async
from data.economic_calendar import get_calendar
from ai_engine.signal_builder import build_final_signal
from broker.ibkr_connector import get_connector
from broker.order_manager import (
    place_bracket_order, close_position_market,
    cancel_all_pending_orders, get_open_orders
)
from broker.position_tracker import get_positions, get_account_pnl
from backtest.engine import BacktestEngine, BacktestConfig
from backtest.continuation_engine import ContinuationBacktestEngine
from backtest.breakout_engine import BreakoutBacktestEngine
from backtest.supply_demand_engine import SupplyDemandBacktestEngine
from backtest.news_engine import NewsBacktestEngine
from backtest.reporter import generate_report
from strategy_engine.continuation.signals import ContinuationConfig
from strategy_engine.breakout.signals import BreakoutConfig
from strategy_engine.supply_demand.signals import SupplyDemandConfig
from strategy_engine.news.signals import NewsConfig
from strategy_engine.news.events import NewsEvent, NFP_EVENTS, ALL_HIGH_IMPACT_EVENTS
from database import AsyncSessionLocal
from db.backtest_repository import BacktestRunRepository
from db.signal_repository import SignalRepository
from smc_engine.sessions import get_session
from backtest.router import router as backtest_v2_router
from routers.live_analysis import router as live_router
from routers.payments import router as payments_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

# ── Active WebSocket connections ──────────────────────────────────────────────
active_connections: Set[WebSocket] = set()

# ── In-memory live state ──────────────────────────────────────────────────────
live_state: Dict = {
    "setup_state": SetupState.WAITING_FOR_SWEEP,
    "active_signal": None,
    "last_price": None,
    "last_update": None,
    "ibkr_status": {"connected": False},
}

# ── Background tasks ──────────────────────────────────────────────────────────
_live_polling_task: Optional[asyncio.Task] = None
_backtest_tasks: Dict[str, dict] = {}


def _sanitize(obj):
    """Recursively convert numpy types and NaN/Inf to JSON-safe values."""
    import numpy as _np
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize(v) for v in obj]
    if isinstance(obj, _np.floating):
        v = float(obj)
        return None if (v != v or v == float('inf') or v == float('-inf')) else v
    if isinstance(obj, _np.integer):
        return int(obj)
    if isinstance(obj, float) and (obj != obj or obj == float('inf') or obj == float('-inf')):
        return None
    return obj


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("SmartFlow AI starting up...")
    await init_db()
    yield
    logger.info("SmartFlow AI shutting down...")
    if _live_polling_task:
        _live_polling_task.cancel()
    connector = get_connector()
    if connector.is_connected:
        await connector.disconnect()


app = FastAPI(
    title="SmartFlow AI",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173", "http://localhost:5174", "http://localhost:5175", "http://localhost:3000",
        "https://quantexai-app.netlify.app",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(backtest_v2_router)
app.include_router(live_router, prefix="/live", tags=["live"])
app.include_router(payments_router, prefix="/payments", tags=["payments"])


# ── WebSocket broadcast ────────────────────────────────────────────────────────

async def broadcast(event_type: str, data: dict):
    """Broadcast a message to all connected WebSocket clients."""
    if not active_connections:
        return
    message = json.dumps({"type": event_type, "data": data, "timestamp": datetime.utcnow().isoformat()})
    disconnected = set()
    for ws in list(active_connections):
        try:
            await ws.send_text(message)
        except Exception:
            disconnected.add(ws)
    active_connections.difference_update(disconnected)


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    active_connections.add(websocket)
    logger.info(f"WebSocket client connected. Total: {len(active_connections)}")
    try:
        # Send current state immediately
        await websocket.send_text(json.dumps({
            "type": "INIT",
            "data": live_state,
            "timestamp": datetime.utcnow().isoformat(),
        }))
        while True:
            # Keep connection alive, handle pings
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        active_connections.discard(websocket)
        logger.info(f"WebSocket client disconnected. Total: {len(active_connections)}")


# ── Market Data Routes ─────────────────────────────────────────────────────────

@app.get("/api/market/candles")
async def get_candles(
    symbol: str = "NQ1!",
    exchange: str = "CME_MINI",
    timeframe: str = "5m",
    n_bars: int = 500,
):
    try:
        df = await fetch_async(symbol=symbol, exchange=exchange, timeframe=timeframe, n_bars=n_bars)
        from data.data_processor import to_serializable
        return {"symbol": symbol, "timeframe": timeframe, "candles": to_serializable(df)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/market/price")
async def get_current_price():
    try:
        df = await fetch_async(n_bars=5, force_refresh=True)
        last = df.iloc[-1]
        prev = df.iloc[-2]
        price = float(last["close"])
        change = price - float(prev["close"])
        return {
            "price": price,
            "change": round(change, 2),
            "change_pct": round(change / float(prev["close"]) * 100, 3),
            "timestamp": df.index[-1].isoformat(),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/market/session")
async def get_current_session():
    session, priority = get_session(datetime.utcnow())
    return {"session": session, "priority": priority}


# ── Live Analysis Routes ───────────────────────────────────────────────────────

@app.post("/api/live/start")
async def start_live_analysis(background_tasks: BackgroundTasks):
    global _live_polling_task
    if _live_polling_task and not _live_polling_task.done():
        return {"status": "already_running"}
    _live_polling_task = asyncio.create_task(_live_analysis_loop())
    return {"status": "started"}


@app.post("/api/live/stop")
async def stop_live_analysis():
    global _live_polling_task
    if _live_polling_task:
        _live_polling_task.cancel()
        _live_polling_task = None
    return {"status": "stopped"}


@app.get("/api/live/state")
async def get_live_state():
    return live_state


@app.get("/api/live/signals")
async def get_recent_signals(limit: int = 20):
    # In production this would query the DB; for now return from memory
    signal = live_state.get("active_signal")
    return {"signals": [signal] if signal else [], "total": 1 if signal else 0}


# ── News Routes ────────────────────────────────────────────────────────────────

@app.get("/api/news/headlines")
async def get_news_headlines(limit: int = 20):
    calendar = get_calendar()
    headlines = await calendar.get_news_headlines(limit=limit)
    return {"headlines": headlines}


@app.get("/api/news/calendar")
async def get_economic_calendar():
    calendar = get_calendar()
    events = await calendar.get_upcoming_events(hours_ahead=8)
    earnings = await calendar.get_earnings_today()
    minutes_to_next = await calendar.minutes_to_next_high_impact()
    return {
        "events": events,
        "earnings": earnings,
        "minutes_to_next_high_impact": minutes_to_next,
    }


# ── Alpaca Settings Routes ─────────────────────────────────────────────────────

_alpaca_keys: dict = {
    "api_key": settings.ALPACA_API_KEY,
    "api_secret": settings.ALPACA_API_SECRET,
}


class AlpacaKeysRequest(BaseModel):
    api_key: str
    api_secret: str


@app.get("/api/settings/alpaca")
async def get_alpaca_settings():
    """Return whether Alpaca keys are configured (never expose the secret)."""
    configured = bool(_alpaca_keys.get("api_key") and _alpaca_keys.get("api_secret"))
    return {"configured": configured, "api_key_preview": _alpaca_keys.get("api_key", "")[:8] + "..." if configured else ""}


@app.post("/api/settings/alpaca")
async def save_alpaca_settings(request: AlpacaKeysRequest):
    """Save and test Alpaca API keys (in-memory; persisted to .env if writable)."""
    from data.alpaca_fetcher import test_connection
    result = test_connection(request.api_key, request.api_secret)
    if result["ok"]:
        _alpaca_keys["api_key"] = request.api_key
        _alpaca_keys["api_secret"] = request.api_secret
        # Persist to .env
        try:
            env_path = ".env"
            lines = []
            try:
                with open(env_path, "r") as f:
                    lines = f.readlines()
            except FileNotFoundError:
                pass
            keys_set = {"ALPACA_API_KEY": False, "ALPACA_API_SECRET": False}
            new_lines = []
            for line in lines:
                if line.startswith("ALPACA_API_KEY="):
                    new_lines.append(f"ALPACA_API_KEY={request.api_key}\n")
                    keys_set["ALPACA_API_KEY"] = True
                elif line.startswith("ALPACA_API_SECRET="):
                    new_lines.append(f"ALPACA_API_SECRET={request.api_secret}\n")
                    keys_set["ALPACA_API_SECRET"] = True
                else:
                    new_lines.append(line)
            if not keys_set["ALPACA_API_KEY"]:
                new_lines.append(f"ALPACA_API_KEY={request.api_key}\n")
            if not keys_set["ALPACA_API_SECRET"]:
                new_lines.append(f"ALPACA_API_SECRET={request.api_secret}\n")
            with open(env_path, "w") as f:
                f.writelines(new_lines)
        except Exception as e:
            logger.warning(f"Could not persist Alpaca keys to .env: {e}")
    return result


@app.delete("/api/settings/alpaca")
async def clear_alpaca_settings():
    _alpaca_keys["api_key"] = ""
    _alpaca_keys["api_secret"] = ""
    return {"ok": True}


# ── TradingView Credentials ────────────────────────────────────────────────────

_tv_credentials: dict = {
    "username": settings.TV_USERNAME,
    "password": settings.TV_PASSWORD,
}


class TVCredentialsRequest(BaseModel):
    username: str
    password: str


@app.get("/api/settings/tradingview")
async def get_tv_settings():
    configured = bool(_tv_credentials.get("username") and _tv_credentials.get("password"))
    preview = _tv_credentials.get("username", "") if configured else ""
    return {"configured": configured, "username_preview": preview}


@app.post("/api/settings/tradingview")
async def save_tv_settings(request: TVCredentialsRequest):
    """Save TradingView credentials and do a quick connectivity test."""
    from data.tv_fetcher import get_fetcher
    fetcher = get_fetcher()
    try:
        loop = asyncio.get_event_loop()

        def _test():
            fetcher._username_override = request.username
            fetcher._password_override = request.password
            fetcher._tv = None
            try:
                from tvdatafeed import Interval as _Interval
            except ImportError:
                from tvDatafeed import Interval as _Interval
            tv = fetcher._get_tv()
            df = tv.get_hist(symbol="NQ1!", exchange="CME_MINI",
                             interval=_Interval.in_daily, n_bars=10)
            fetcher._username_override = ""
            fetcher._password_override = ""
            fetcher._tv = None  # reset so normal settings apply next time
            return df is not None and not df.empty

        ok = await asyncio.wait_for(loop.run_in_executor(None, _test), timeout=30.0)
        if ok:
            _tv_credentials["username"] = request.username
            _tv_credentials["password"] = request.password
            return {"ok": True, "message": "Connected to TradingView. NQ1! data available."}
        else:
            return {"ok": False, "message": "Login succeeded but no NQ1! data returned. Check symbol access."}
    except Exception as e:
        return {"ok": False, "message": f"Connection failed: {str(e)[:120]}"}


@app.delete("/api/settings/tradingview")
async def clear_tv_settings():
    _tv_credentials["username"] = ""
    _tv_credentials["password"] = ""
    settings.__dict__["TV_USERNAME"] = ""
    settings.__dict__["TV_PASSWORD"] = ""
    fetcher = get_fetcher()
    fetcher._tv = None
    return {"ok": True}


# ── CSV Data Upload ─────────────────────────────────────────────────────────────

# In-memory store: run_id → DataFrame (cleared after backtest completes)
_csv_store: dict = {}  # key "ltf" or "htf" → DataFrame


@app.post("/api/backtest/upload-csv")
async def upload_csv(file: UploadFile = File(...), role: str = "ltf"):
    """
    Upload an OHLCV CSV file for use as backtest data.
    role = "ltf" (entry timeframe) or "htf" (higher timeframe, optional).
    Returns info about the uploaded data.
    """
    from data.csv_loader import load_csv
    if role not in ("ltf", "htf"):
        raise HTTPException(status_code=400, detail="role must be 'ltf' or 'htf'")
    try:
        content = await file.read()
        df = load_csv(content)
        _csv_store[role] = df
        span_days = (df.index[-1] - df.index[0]).days
        return {
            "ok": True,
            "rows": len(df),
            "from": df.index[0].isoformat(),
            "to": df.index[-1].isoformat(),
            "span_days": span_days,
            "role": role,
        }
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.delete("/api/backtest/upload-csv")
async def clear_csv(role: str = "ltf"):
    _csv_store.pop(role, None)
    return {"ok": True}


@app.get("/api/backtest/csv-status")
async def csv_status():
    result = {}
    for role, df in _csv_store.items():
        result[role] = {
            "rows": len(df),
            "from": df.index[0].isoformat(),
            "to": df.index[-1].isoformat(),
            "span_days": (df.index[-1] - df.index[0]).days,
        }
    return result


# ── Backtesting Routes ─────────────────────────────────────────────────────────

class BacktestRequest(BaseModel):
    ltf: str = "5m"
    htf: str = "1D"
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    account_size: float = 100000
    risk_pct: float = 1.5
    min_rr: float = 2.0
    min_confluences: int = 2
    session_filter: List[str] = ["LONDON", "NY_OPEN"]


@app.post("/api/backtest/run")
async def run_backtest(request: BacktestRequest):
    """Start a backtest run. Returns run_id for progress tracking."""
    run_id = str(uuid.uuid4())

    config = BacktestConfig(
        ltf=request.ltf,
        htf=request.htf,
        date_from=datetime.fromisoformat(request.date_from) if request.date_from else None,
        date_to=datetime.fromisoformat(request.date_to) if request.date_to else None,
        account_size=request.account_size,
        risk_pct=request.risk_pct,
        min_rr=request.min_rr,
        min_confluences=request.min_confluences,
        session_filter=request.session_filter,
    )

    _backtest_tasks[run_id] = {"status": "PENDING", "progress": 0, "message": "Queued..."}

    asyncio.create_task(_run_backtest_task(run_id, config))
    return {"run_id": run_id, "status": "started"}


@app.get("/api/backtest/progress/{run_id}")
async def get_backtest_progress(run_id: str):
    if run_id not in _backtest_tasks:
        raise HTTPException(status_code=404, detail="Run not found")
    return _backtest_tasks[run_id]


@app.get("/api/backtest/result/{run_id}")
async def get_backtest_result(run_id: str):
    task = _backtest_tasks.get(run_id)
    if not task:
        raise HTTPException(status_code=404, detail="Run not found")
    if task["status"] == "FAILED":
        raise HTTPException(status_code=500, detail=task.get("error", "Backtest failed"))
    if task["status"] != "COMPLETED":
        raise HTTPException(status_code=202, detail=f"Run not complete: {task['status']}")
    return task.get("result")


# ── Strategy-specific backtest routes (Continuation & Breakout) ────────────────

class ContinuationBacktestRequest(BaseModel):
    ltf: str = "1h"
    htf: str = "1D"
    date_from: Optional[str] = None
    date_to:   Optional[str] = None
    account_size: float = 100_000.0
    risk_pct:     float = 1.0
    min_rr:       float = 2.0
    min_confluence_score: float = 40.0
    require_macd_confirmation: bool = False  # MACD rises during SHORT pullback bounces — blocks valid entries
    session_filter: List[str] = ["LONDON", "NY_OPEN", "NY_PM"]


class BreakoutBacktestRequest(BaseModel):
    ltf: str = "1h"
    htf: str = "1D"
    date_from: Optional[str] = None
    date_to:   Optional[str] = None
    account_size: float = 100_000.0
    risk_pct:     float = 1.0
    min_rr:       float = 2.0
    min_confluence_score: float = 25.0
    require_htf_alignment: bool = True
    require_volume_spike:  bool = False
    session_filter: List[str] = ["LONDON", "NY_OPEN", "NY_PM", "PRE_MARKET"]


class SupplyDemandBacktestRequest(BaseModel):
    ltf: str = "5m"
    htf: str = "1D"
    date_from: Optional[str] = None
    date_to:   Optional[str] = None
    account_size: float = 100_000.0
    risk_pct:     float = 1.0
    min_rr:       float = 2.0
    min_confluence_score: float = 25.0
    min_move_atr_mult: float = 1.5
    sl_buffer_atr_mult: float = 0.25
    session_filter: List[str] = ["LONDON", "NY_OPEN", "NY_PM"]


async def _run_strategy_backtest_task(
    run_id: str,
    strategy: str,
    engine,
    ltf: str,
    htf: str,
    date_from_str: str,
    date_to_str: str,
    date_from_dt,
    date_to_dt,
) -> None:
    """Background task: fetch data, run an engine, save result to DB, update task dict."""
    _backtest_tasks[run_id] = {"status": "RUNNING", "progress": 0, "message": "Starting…"}

    def _progress(pct, msg):
        _backtest_tasks[run_id]["progress"] = pct
        _backtest_tasks[run_id]["message"]  = msg

    engine.set_progress_callback(_progress)

    try:
        import yfinance as yf
        from datetime import timezone as _tz

        loop = asyncio.get_event_loop()
        YF_TF_MAP = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1h", "4h": "1h", "1D": "1d", "1W": "1wk"}
        ltf_interval = YF_TF_MAP.get(ltf, "5m")
        htf_interval = YF_TF_MAP.get(htf, "1d")

        # ── LTF data: CSV → yfinance ──────────────────────────────────────────
        _backtest_tasks[run_id]["message"] = "Loading price data…"
        ltf_df = pd.DataFrame()

        if "ltf" in _csv_store and not _csv_store["ltf"].empty:
            ltf_df = _csv_store["ltf"].copy()
            if date_from_dt:
                ltf_df = ltf_df[ltf_df.index >= pd.Timestamp(date_from_dt, tz="UTC")]
            if date_to_dt:
                ltf_df = ltf_df[ltf_df.index <= pd.Timestamp(date_to_dt, tz="UTC")]

        if ltf_df.empty:
            _backtest_tasks[run_id]["message"] = "Downloading LTF data from Yahoo Finance…"
            def _dl_ltf():
                # yfinance 5m/15m data is only available for the last 59 calendar days
                _start = date_from_str
                if ltf_interval in ("5m", "15m", "1m"):
                    from datetime import datetime as _dt, timedelta as _td
                    _limit = (_dt.utcnow() - _td(days=59)).strftime("%Y-%m-%d")
                    if _start < _limit:
                        _start = _limit
                df = yf.download("NQ=F", start=_start, end=date_to_str,
                                 interval=ltf_interval, progress=False, auto_adjust=True)
                if df.empty:
                    raise ValueError("No LTF data returned from yfinance")
                df.columns = [c[0].lower() if isinstance(c, tuple) else c.lower() for c in df.columns]
                df.index = pd.to_datetime(df.index, utc=True)
                df.index.name = "datetime"
                return df[["open", "high", "low", "close", "volume"]].dropna()
            ltf_df = await asyncio.wait_for(loop.run_in_executor(None, _dl_ltf), timeout=60.0)

        if ltf_df.empty:
            raise ValueError("No LTF data available. Upload a CSV or check your date range.")

        # ── HTF data: CSV → yfinance ──────────────────────────────────────────
        _backtest_tasks[run_id]["message"] = "Loading HTF data…"
        htf_df = pd.DataFrame()

        if "htf" in _csv_store and not _csv_store["htf"].empty:
            htf_df = _csv_store["htf"].copy()

        if htf_df.empty:
            htf_period = "2y" if (date_to_dt - date_from_dt).days > 365 else "1y"
            def _dl_htf():
                df = yf.download("NQ=F", period=htf_period, interval=htf_interval,
                                 progress=False, auto_adjust=True)
                if df.empty:
                    raise ValueError("No HTF data returned from yfinance")
                df.columns = [c[0].lower() if isinstance(c, tuple) else c.lower() for c in df.columns]
                df.index = pd.to_datetime(df.index, utc=True)
                df.index.name = "datetime"
                return df[["open", "high", "low", "close", "volume"]].dropna()
            htf_df = await asyncio.wait_for(loop.run_in_executor(None, _dl_htf), timeout=60.0)

        logger.info(f"{strategy} backtest: LTF {len(ltf_df)} rows, HTF {len(htf_df)} rows")

        # ── Run engine ────────────────────────────────────────────────────────
        _backtest_tasks[run_id]["message"] = "Running backtest…"
        result = await loop.run_in_executor(None, lambda: engine.run(ltf_df, htf_df))

        # ── Persist to DB ─────────────────────────────────────────────────────
        async with AsyncSessionLocal() as session:
            repo = BacktestRunRepository(session)
            await repo.save(result, strategy=strategy)
            await session.commit()

        # ── Serialize full result (same shape as generate_report / SMC) ───────
        cfg = result.config
        serialized = _sanitize({
            "run_id":        result.run_id,
            "config": {
                "ltf":          getattr(cfg, "ltf", ltf),
                "htf":          getattr(cfg, "htf", htf),
                "account_size": getattr(cfg, "account_size", 100_000),
                "risk_pct":     getattr(cfg, "risk_pct", 1.0),
                "min_rr":       getattr(cfg, "min_rr", 2.0),
            },
            "metrics":       result.metrics,
            "equity_curve":  result.equity_curve,
            "trades": [
                {
                    "trade_id":        t.trade_id,
                    "direction":       t.direction,
                    "entry_price":     t.entry_price,
                    "exit_price":      t.exit_price,
                    "stop_loss":       t.stop_loss,
                    "take_profit_1":   t.take_profit_1,
                    "take_profit_2":   t.take_profit_2,
                    "planned_rr":      t.planned_rr,
                    "achieved_rr":     t.achieved_rr,
                    "contracts":       t.contracts,
                    "pnl_points":      t.pnl_points,
                    "pnl_usd":         t.pnl_usd,
                    "result":          t.result,
                    "entry_time":      t.entry_time.isoformat() if t.entry_time else None,
                    "exit_time":       t.exit_time.isoformat()  if t.exit_time  else None,
                    "session":         t.session,
                    "confluences_used": t.confluences_used,
                }
                for t in result.trades
            ],
            "signals_count": len(result.signals),
            "started_at":    result.started_at.isoformat(),
            "completed_at":  result.completed_at.isoformat() if result.completed_at else None,
        })

        _backtest_tasks[run_id] = {
            "status":   "COMPLETED",
            "progress": 100,
            "message":  "Done",
            "result":   serialized,
            "run_id":   result.run_id,
        }
        logger.info(f"{strategy} backtest {run_id} COMPLETED: {len(result.trades)} trades")

    except Exception as exc:
        logger.exception(f"Strategy backtest failed: {exc}")
        _backtest_tasks[run_id] = {
            "status": "FAILED", "progress": 0, "message": str(exc), "error": str(exc)
        }


@app.post("/api/backtest/continuation/run")
async def run_continuation_backtest(request: ContinuationBacktestRequest):
    """Run a Continuation strategy backtest. Saves result to DB."""
    run_id = str(uuid.uuid4())
    from datetime import timedelta
    date_from_dt = datetime.fromisoformat(request.date_from) if request.date_from else (datetime.utcnow() - timedelta(days=28))
    date_to_dt   = datetime.fromisoformat(request.date_to)   if request.date_to   else datetime.utcnow()

    config = ContinuationConfig(
        ltf=request.ltf, htf=request.htf,
        date_from=date_from_dt,
        date_to  =date_to_dt,
        account_size=request.account_size,
        risk_pct    =request.risk_pct,
        min_rr      =request.min_rr,
        min_confluence_score     =request.min_confluence_score,
        require_macd_confirmation=request.require_macd_confirmation,
        session_filter=request.session_filter,
    )
    engine = ContinuationBacktestEngine(config)
    _backtest_tasks[run_id] = {"status": "PENDING", "progress": 0, "message": "Queued…"}
    asyncio.create_task(_run_strategy_backtest_task(
        run_id, "CONTINUATION", engine,
        request.ltf, request.htf,
        date_from_dt.strftime("%Y-%m-%d"), date_to_dt.strftime("%Y-%m-%d"),
        date_from_dt, date_to_dt,
    ))
    return {"run_id": run_id, "status": "started"}


@app.post("/api/backtest/breakout/run")
async def run_breakout_backtest(request: BreakoutBacktestRequest):
    """Run a Breakout strategy backtest. Saves result to DB."""
    run_id = str(uuid.uuid4())
    from datetime import timedelta
    date_from_dt = datetime.fromisoformat(request.date_from) if request.date_from else (datetime.utcnow() - timedelta(days=28))
    date_to_dt   = datetime.fromisoformat(request.date_to)   if request.date_to   else datetime.utcnow()

    config = BreakoutConfig(
        ltf=request.ltf, htf=request.htf,
        date_from=date_from_dt,
        date_to  =date_to_dt,
        account_size=request.account_size,
        risk_pct    =request.risk_pct,
        min_rr      =request.min_rr,
        min_confluence_score =request.min_confluence_score,
        require_htf_alignment=request.require_htf_alignment,
        require_volume_spike =request.require_volume_spike,
        session_filter=request.session_filter,
    )
    engine = BreakoutBacktestEngine(config)
    _backtest_tasks[run_id] = {"status": "PENDING", "progress": 0, "message": "Queued…"}
    asyncio.create_task(_run_strategy_backtest_task(
        run_id, "BREAKOUT", engine,
        request.ltf, request.htf,
        date_from_dt.strftime("%Y-%m-%d"), date_to_dt.strftime("%Y-%m-%d"),
        date_from_dt, date_to_dt,
    ))
    return {"run_id": run_id, "status": "started"}


@app.post("/api/backtest/supply-demand/run")
async def run_supply_demand_backtest(request: SupplyDemandBacktestRequest):
    """Run a Supply & Demand Zones strategy backtest. Saves result to DB."""
    run_id = str(uuid.uuid4())
    from datetime import timedelta
    date_from_dt = datetime.fromisoformat(request.date_from) if request.date_from else (datetime.utcnow() - timedelta(days=28))
    date_to_dt   = datetime.fromisoformat(request.date_to)   if request.date_to   else datetime.utcnow()

    config = SupplyDemandConfig(
        ltf=request.ltf, htf=request.htf,
        date_from=date_from_dt,
        date_to  =date_to_dt,
        account_size         =request.account_size,
        risk_pct             =request.risk_pct,
        min_rr               =request.min_rr,
        min_confluence_score =request.min_confluence_score,
        min_move_atr_mult    =request.min_move_atr_mult,
        sl_buffer_atr_mult   =request.sl_buffer_atr_mult,
        session_filter       =request.session_filter,
    )
    engine = SupplyDemandBacktestEngine(config)
    _backtest_tasks[run_id] = {"status": "PENDING", "progress": 0, "message": "Queued…"}
    asyncio.create_task(_run_strategy_backtest_task(
        run_id, "SUPPLY_DEMAND", engine,
        request.ltf, request.htf,
        date_from_dt.strftime("%Y-%m-%d"), date_to_dt.strftime("%Y-%m-%d"),
        date_from_dt, date_to_dt,
    ))
    return {"run_id": run_id, "status": "started"}


class NewsBacktestRequest(BaseModel):
    ltf: str = "5m"
    htf: str = "1D"
    date_from: Optional[str] = None
    date_to:   Optional[str] = None
    account_size: float = 100_000.0
    risk_pct:     float = 1.5
    min_rr:       float = 2.0
    min_confluence_score:   float = 30.0
    min_reaction_atr_mult:  float = 0.1
    require_retest:         bool  = True
    post_news_entry_candle:   int = 1
    post_news_window_candles: int = 24
    use_builtin_nfp_events:   bool = True
    session_filter: List[str] = ["NY_OPEN", "LONDON", "NY_PM", "PRE_MARKET"]


@app.post("/api/backtest/news/run")
async def run_news_backtest(request: NewsBacktestRequest):
    """Run a News & Sentiment strategy backtest. Saves result to DB."""
    run_id = str(uuid.uuid4())
    from datetime import timedelta
    date_from_dt = datetime.fromisoformat(request.date_from) if request.date_from else (datetime.utcnow() - timedelta(days=28))
    date_to_dt   = datetime.fromisoformat(request.date_to)   if request.date_to   else datetime.utcnow()

    events = ALL_HIGH_IMPACT_EVENTS if request.use_builtin_nfp_events else []

    config = NewsConfig(
        ltf=request.ltf, htf=request.htf,
        date_from=date_from_dt,
        date_to  =date_to_dt,
        account_size             = request.account_size,
        risk_pct                 = request.risk_pct,
        min_rr                   = request.min_rr,
        min_confluence_score     = request.min_confluence_score,
        min_reaction_atr_mult    = request.min_reaction_atr_mult,
        require_retest           = request.require_retest,
        post_news_entry_candle   = request.post_news_entry_candle,
        post_news_window_candles = request.post_news_window_candles,
        session_filter           = request.session_filter,
        news_events              = events,
    )
    engine = NewsBacktestEngine(config)
    _backtest_tasks[run_id] = {"status": "PENDING", "progress": 0, "message": "Queued…"}
    asyncio.create_task(_run_strategy_backtest_task(
        run_id, "NEWS", engine,
        request.ltf, request.htf,
        date_from_dt.strftime("%Y-%m-%d"), date_to_dt.strftime("%Y-%m-%d"),
        date_from_dt, date_to_dt,
    ))
    return {"run_id": run_id, "status": "started"}


# ── Backtest DB query routes ───────────────────────────────────────────────────

@app.get("/api/backtest/runs")
async def list_backtest_runs(
    strategy: Optional[str] = None,
    symbol:   Optional[str] = None,
    limit: int = 20,
    db=Depends(get_db),
):
    """List recent backtest runs from the database."""
    repo  = BacktestRunRepository(db)
    runs  = await repo.list_recent(strategy=strategy, symbol=symbol, limit=limit)
    return [r.to_summary_dict() for r in runs]


@app.get("/api/backtest/runs/{run_id}")
async def get_backtest_run(run_id: str, db=Depends(get_db)):
    """Fetch a full backtest run (including trades) from the database."""
    repo = BacktestRunRepository(db)
    run  = await repo.get_by_run_id(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Backtest run not found in DB")
    return run.to_full_dict()


@app.get("/api/backtest/signals")
async def list_signals(
    strategy: Optional[str] = None,
    symbol:   Optional[str] = None,
    source:   Optional[str] = None,
    backtest_run_id: Optional[str] = None,
    limit: int = 50,
    db=Depends(get_db),
):
    """List signals from the database."""
    repo    = SignalRepository(db)
    signals = await repo.list_recent(
        strategy=strategy, symbol=symbol, source=source,
        backtest_run_id=backtest_run_id, limit=limit,
    )
    return [s.to_dict() for s in signals]


# ── IBKR Routes ────────────────────────────────────────────────────────────────

@app.get("/api/ibkr/status")
async def ibkr_status():
    connector = get_connector()
    return connector.get_status()


@app.post("/api/ibkr/connect")
async def ibkr_connect(host: str = None, port: int = None, client_id: int = None, paper: bool = None):
    connector = get_connector()
    success = await connector.connect(host=host, port=port, client_id=client_id, paper=paper)
    status = connector.get_status()
    live_state["ibkr_status"] = status
    await broadcast("IBKR_STATUS", status)
    if not success:
        raise HTTPException(status_code=503, detail="Failed to connect to IBKR")
    return status


@app.post("/api/ibkr/disconnect")
async def ibkr_disconnect():
    connector = get_connector()
    await connector.disconnect()
    status = connector.get_status()
    live_state["ibkr_status"] = status
    return status


@app.post("/api/ibkr/order/place")
async def place_order(signal_id: str):
    """
    Place a bracket order for the active signal.
    This is the ONLY way orders are sent — requires explicit API call (user click).
    """
    active_signal_data = live_state.get("active_signal")
    if not active_signal_data:
        raise HTTPException(status_code=404, detail="No active signal")
    if active_signal_data.get("signal_id") != signal_id:
        raise HTTPException(status_code=400, detail="Signal ID mismatch")

    # Reconstruct signal from dict — in production use full object
    # For now, use the cached signal object from live state
    signal_obj = live_state.get("_active_signal_obj")
    if not signal_obj:
        raise HTTPException(status_code=404, detail="Signal object not found")

    result = await place_bracket_order(signal_obj)
    if not result.success:
        raise HTTPException(status_code=500, detail=result.message)

    # Update signal with IBKR order ID
    active_signal_data["ibkr_order_id"] = result.order_id
    await broadcast("ORDER_PLACED", {"signal_id": signal_id, "order_id": result.order_id})
    return {"success": True, "order_id": result.order_id, "message": result.message}


@app.post("/api/ibkr/position/close")
async def close_position():
    """Close all NQ positions with market order."""
    result = await close_position_market()
    if not result.success:
        raise HTTPException(status_code=500, detail=result.message)
    await broadcast("POSITION_CLOSED", {"message": result.message})
    return {"success": True, "message": result.message}


@app.get("/api/ibkr/positions")
async def get_ibkr_positions():
    positions = await get_positions()
    pnl = await get_account_pnl()
    return {"positions": positions, "account_pnl": pnl}


@app.get("/api/ibkr/orders")
async def get_ibkr_orders():
    orders = await get_open_orders()
    return {"orders": orders}


# ── Settings Routes ────────────────────────────────────────────────────────────

class SettingsUpdate(BaseModel):
    account_size: Optional[float] = None
    risk_pct: Optional[float] = None
    min_rr: Optional[float] = None
    entry_tf: Optional[str] = None
    htf_tf: Optional[str] = None
    min_confluences: Optional[int] = None
    news_sensitivity: Optional[str] = None
    session_filter: Optional[List[str]] = None
    ibkr_host: Optional[str] = None
    ibkr_port: Optional[int] = None
    paper_mode: Optional[bool] = None
    sound_alerts: Optional[bool] = None
    anthropic_api_key: Optional[str] = None
    finnhub_api_key: Optional[str] = None


@app.get("/api/settings")
async def get_settings():
    return {
        "account_size": settings.ACCOUNT_SIZE,
        "risk_pct": settings.RISK_PER_TRADE_PCT,
        "min_rr": settings.MIN_RR_RATIO,
        "entry_tf": settings.ENTRY_TIMEFRAME,
        "htf_tf": settings.HTF_TIMEFRAME,
        "min_confluences": settings.MIN_CONFLUENCES,
        "news_sensitivity": settings.NEWS_SENSITIVITY,
        "ibkr_host": settings.IBKR_HOST,
        "ibkr_port": settings.IBKR_PORT,
        "paper_mode": settings.IBKR_PAPER_MODE,
    }


@app.put("/api/settings")
async def update_settings(update: SettingsUpdate):
    # In production, persist to DB; for now update settings object
    for key, value in update.model_dump(exclude_none=True).items():
        attr_map = {
            "account_size": "ACCOUNT_SIZE",
            "risk_pct": "RISK_PER_TRADE_PCT",
            "min_rr": "MIN_RR_RATIO",
            "entry_tf": "ENTRY_TIMEFRAME",
            "htf_tf": "HTF_TIMEFRAME",
            "min_confluences": "MIN_CONFLUENCES",
            "news_sensitivity": "NEWS_SENSITIVITY",
            "ibkr_host": "IBKR_HOST",
            "ibkr_port": "IBKR_PORT",
            "paper_mode": "IBKR_PAPER_MODE",
        }
        if key in attr_map:
            setattr(settings, attr_map[key], value)
        elif key == "anthropic_api_key":
            setattr(settings, "ANTHROPIC_API_KEY", value)
        elif key == "finnhub_api_key":
            setattr(settings, "FINNHUB_API_KEY", value)
    return {"status": "updated"}


# ── Signal History ─────────────────────────────────────────────────────────────

@app.get("/api/signals/history")
async def get_signal_history(limit: int = 50, offset: int = 0):
    # Returns from DB in production
    return {"signals": [], "total": 0}


# ── Live Strategy Signal Scanners (same config as backtest) ────────────────────

@app.get("/api/signals/breakout/scan")
async def scan_breakout_signal(
    ltf: str = "1h",
    htf: str = "1D",
    min_rr: float = 2.0,
    min_confluence_score: float = 25.0,
):
    """
    Scan for a current Breakout signal using the same logic and config as the backtest.
    Returns the latest signal or null if no setup is detected.
    """
    from data.data_processor import add_session_labels, add_candle_metadata
    from strategy_engine.continuation.indicators import add_all_indicators
    from strategy_engine.breakout.signals import generate_breakout_signal
    from smc_engine.sessions import get_session

    try:
        YF_TF_MAP = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1h", "4h": "1h", "1D": "1d"}
        ltf_df = await fetch_async(timeframe=YF_TF_MAP.get(ltf, "1h"), n_bars=300)
        htf_df = await fetch_async(timeframe=YF_TF_MAP.get(htf, "1d"), n_bars=200)

        if ltf_df is None or ltf_df.empty or htf_df is None or htf_df.empty:
            return {"signal": None, "reason": "No data available"}

        config = BreakoutConfig(
            ltf=ltf, htf=htf,
            min_rr=min_rr,
            min_confluence_score=min_confluence_score,
        )
        ema_periods = (config.ema_fast, 50, config.ema_slow)
        ltf_df = add_all_indicators(
            add_session_labels(add_candle_metadata(ltf_df)),
            ema_periods=ema_periods, rsi_period=config.rsi_period,
        )
        htf_df = add_all_indicators(
            add_candle_metadata(htf_df),
            ema_periods=ema_periods, rsi_period=config.rsi_period,
        )

        ts = ltf_df.index[-1]
        session, session_priority = get_session(ts)
        current_price = float(ltf_df.iloc[-1]["close"])

        signal = generate_breakout_signal(
            ltf_window=ltf_df,
            htf_window=htf_df.iloc[-config.htf_lookback:],
            config=config,
            current_price=current_price,
            session=session,
            session_priority=session_priority,
        )

        return {
            "signal": signal.to_dict() if signal else None,
            "session": session,
            "current_price": current_price,
            "timestamp": ts.isoformat(),
        }
    except Exception as e:
        logger.exception(f"Breakout scan error: {e}")
        return {"signal": None, "reason": str(e)}


@app.get("/api/signals/continuation/scan")
async def scan_continuation_signal(
    ltf: str = "1h",
    htf: str = "1D",
    min_rr: float = 2.0,
    min_confluence_score: float = 40.0,
):
    """
    Scan for a current Continuation signal using the same logic and config as the backtest.
    Returns the latest signal or null if no setup is detected.
    """
    from data.data_processor import add_session_labels, add_candle_metadata
    from strategy_engine.continuation.indicators import add_all_indicators
    from strategy_engine.continuation.signals import generate_continuation_signal
    from smc_engine.sessions import get_session

    try:
        YF_TF_MAP = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1h", "4h": "1h", "1D": "1d"}
        ltf_df = await fetch_async(timeframe=YF_TF_MAP.get(ltf, "1h"), n_bars=300)
        htf_df = await fetch_async(timeframe=YF_TF_MAP.get(htf, "1d"), n_bars=200)

        if ltf_df is None or ltf_df.empty or htf_df is None or htf_df.empty:
            return {"signal": None, "reason": "No data available"}

        config = ContinuationConfig(
            ltf=ltf, htf=htf,
            min_rr=min_rr,
            min_confluence_score=min_confluence_score,
            require_macd_confirmation=False,
        )
        ema_periods = (config.ema_fast, config.ema_mid, config.ema_slow)
        ltf_df = add_all_indicators(
            add_session_labels(add_candle_metadata(ltf_df)),
            ema_periods=ema_periods, rsi_period=config.rsi_period,
        )
        htf_df = add_all_indicators(
            add_candle_metadata(htf_df),
            ema_periods=ema_periods, rsi_period=config.rsi_period,
        )

        ts = ltf_df.index[-1]
        session, session_priority = get_session(ts)
        current_price = float(ltf_df.iloc[-1]["close"])

        signal = generate_continuation_signal(
            ltf_window=ltf_df,
            htf_window=htf_df.iloc[-config.htf_lookback:],
            config=config,
            current_price=current_price,
            session=session,
            session_priority=session_priority,
        )

        return {
            "signal": signal.to_dict() if signal else None,
            "session": session,
            "current_price": current_price,
            "timestamp": ts.isoformat(),
        }
    except Exception as e:
        logger.exception(f"Continuation scan error: {e}")
        return {"signal": None, "reason": str(e)}


# ── Health Check ───────────────────────────────────────────────────────────────

@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "version": "1.0.0",
        "timestamp": datetime.utcnow().isoformat(),
    }


# ── Background Tasks ──────────────────────────────────────────────────────────

async def _live_analysis_loop():
    """
    Main live analysis polling loop.
    LTF: poll every 30 seconds
    HTF: poll every 5 minutes
    """
    from data.data_processor import add_session_labels, add_candle_metadata
    from smc_engine.bias import detect_multi_tf_bias
    from smc_engine.liquidity import detect_all_liquidity
    from smc_engine.sweeps import detect_sweeps
    from smc_engine.structure import detect_mss, detect_bos
    from smc_engine.confluences import (
        detect_fvgs, detect_order_blocks, detect_premium_discount,
        detect_htf_poi_alignment, update_fvg_status, update_ob_status, get_active_fvg
    )
    from smc_engine.signals import generate_signal, check_signal_expiry
    from smc_engine.sessions import get_session

    logger.info("Live analysis loop started")

    setup_state = SetupState.WAITING_FOR_SWEEP
    current_sweep = None
    current_mss = None
    current_bos = None
    active_signal = None
    htf_df = None
    htf_last_fetch = None
    htf_fetch_interval = 300  # 5 minutes

    ltf = settings.ENTRY_TIMEFRAME
    htf = settings.HTF_TIMEFRAME

    while True:
        try:
            now = datetime.utcnow()

            # Fetch HTF every 5 minutes
            if htf_last_fetch is None or (now - htf_last_fetch).total_seconds() >= htf_fetch_interval:
                htf_df = await fetch_async(timeframe=htf, n_bars=200, force_refresh=True)
                htf_df = add_candle_metadata(htf_df)
                htf_last_fetch = now
                logger.debug(f"HTF data refreshed: {len(htf_df)} bars")

            # Fetch LTF
            ltf_df = await fetch_async(timeframe=ltf, n_bars=settings.ROLLING_CANDLE_WINDOW, force_refresh=True)
            ltf_df = add_session_labels(add_candle_metadata(ltf_df))

            if ltf_df.empty or htf_df is None or htf_df.empty:
                await asyncio.sleep(30)
                continue

            last_candle = ltf_df.iloc[-1]
            current_price = float(last_candle["close"])
            session, priority = get_session(now)

            live_state["last_price"] = current_price
            live_state["last_update"] = now.isoformat()
            live_state["setup_state"] = setup_state

            # Broadcast price update
            await broadcast("PRICE_UPDATE", {
                "price": current_price,
                "session": session,
                "priority": priority,
                "setup_state": setup_state,
            })

            # Run SMC analysis
            bias = detect_multi_tf_bias(htf_df)

            if bias["active_direction"] != "NEUTRAL":
                liquidity = detect_all_liquidity(ltf_df)

                if setup_state == SetupState.WAITING_FOR_SWEEP:
                    sweeps = detect_sweeps(ltf_df, liquidity)
                    if sweeps:
                        current_sweep = sweeps[-1]
                        setup_state = SetupState.SWEEP_DETECTED
                        await broadcast("SETUP_UPDATE", {"state": setup_state, "sweep": current_sweep.to_dict()})

                elif setup_state == SetupState.SWEEP_DETECTED and current_sweep:
                    mss = detect_mss(ltf_df, current_sweep)
                    if mss:
                        current_mss = mss
                        setup_state = SetupState.MSS_CONFIRMED
                        await broadcast("SETUP_UPDATE", {"state": setup_state, "mss": mss.to_dict()})

                elif setup_state == SetupState.MSS_CONFIRMED and current_mss:
                    bos = detect_bos(ltf_df, current_mss)
                    if bos:
                        current_bos = bos
                        setup_state = SetupState.BOS_CONFIRMED
                        await broadcast("SETUP_UPDATE", {"state": setup_state, "bos": bos.to_dict()})

                elif setup_state in (SetupState.BOS_CONFIRMED, SetupState.WAITING_FOR_ENTRY):
                    if current_bos and current_mss and current_sweep:
                        direction = "BULLISH" if bias["active_direction"] == "BULLISH" else "BEARISH"
                        fvgs = update_fvg_status(detect_fvgs(ltf_df, direction), ltf_df)
                        active_fvg = get_active_fvg(fvgs, current_price, direction)
                        obs = update_ob_status(detect_order_blocks(ltf_df, current_mss, fvgs), ltf_df)
                        active_ob = next((o for o in obs if o.is_active), None)
                        pd_zone = detect_premium_discount(current_sweep, current_bos, current_price, direction)
                        htf_fvgs = detect_fvgs(htf_df, direction)
                        htf_obs = detect_order_blocks(htf_df, current_mss, htf_fvgs) if active_fvg or active_ob else []
                        e_high = active_fvg.fvg_high if active_fvg else (active_ob.ob_high if active_ob else current_price)
                        e_low = active_fvg.fvg_low if active_fvg else (active_ob.ob_low if active_ob else current_price)
                        htf_poi = detect_htf_poi_alignment(e_high, e_low, htf_fvgs, htf_obs, [])

                        if not active_signal:
                            signal = generate_signal(
                                htf_bias=bias,
                                sweep=current_sweep, mss=current_mss, bos=current_bos,
                                fvg=active_fvg, order_block=active_ob,
                                premium_discount=pd_zone, htf_poi=htf_poi,
                                liquidity_levels=liquidity,
                                current_price=current_price,
                                session=session, session_priority=priority,
                            )
                            if signal:
                                setup_state = SetupState.SIGNAL_ACTIVE
                                # Run AI analysis
                                calendar = get_calendar()
                                mins_to_news = await calendar.minutes_to_next_high_impact()
                                signal = await build_final_signal(signal, mins_to_news)
                                active_signal = signal
                                live_state["active_signal"] = signal.to_dict()
                                live_state["_active_signal_obj"] = signal
                                await broadcast("NEW_SIGNAL", signal.to_dict())
                        else:
                            # Check expiry
                            active_signal = check_signal_expiry(active_signal, current_price)
                            if active_signal.expired:
                                live_state["active_signal"] = None
                                live_state["_active_signal_obj"] = None
                                active_signal = None
                                setup_state = SetupState.WAITING_FOR_SWEEP
                                current_sweep = current_mss = current_bos = None
                                await broadcast("SIGNAL_EXPIRED", {"reason": "PRICE_MOVED_PAST_ENTRY"})

            live_state["setup_state"] = setup_state

        except asyncio.CancelledError:
            logger.info("Live analysis loop cancelled")
            break
        except Exception as e:
            logger.error(f"Live analysis loop error: {e}", exc_info=True)
            await broadcast("ERROR", {"message": str(e)})

        await asyncio.sleep(settings.LTF_POLL_INTERVAL)


async def _run_backtest_task(run_id: str, config: BacktestConfig):
    """Run a backtest in the background and store results."""
    _backtest_tasks[run_id]["status"] = "RUNNING"

    event_loop = asyncio.get_event_loop()

    def progress_cb(pct: float, message: str):
        _backtest_tasks[run_id]["progress"] = pct
        _backtest_tasks[run_id]["message"] = message
        asyncio.run_coroutine_threadsafe(
            broadcast("BACKTEST_PROGRESS", {"run_id": run_id, "progress": pct, "message": message}),
            event_loop
        )

    try:
        from datetime import timezone as _tz
        import yfinance as yf

        loop = asyncio.get_event_loop()
        date_from_dt = config.date_from or (datetime.utcnow() - __import__("datetime").timedelta(days=28))
        date_to_dt = config.date_to or datetime.utcnow()
        date_from_str = date_from_dt.strftime("%Y-%m-%d")
        date_to_str = date_to_dt.strftime("%Y-%m-%d")

        alpaca_key = _alpaca_keys.get("api_key", "")
        alpaca_secret = _alpaca_keys.get("api_secret", "")
        use_alpaca = bool(alpaca_key and alpaca_secret)

        tv_username = _tv_credentials.get("username", "")
        tv_password = _tv_credentials.get("password", "")
        use_tv = bool(tv_username and tv_password)

        YF_TF_MAP = {"1m": "1m", "5m": "5m", "15m": "15m", "1h": "1h", "4h": "1h", "1D": "1d", "1W": "1wk"}
        ltf_interval = YF_TF_MAP.get(config.ltf, "5m")
        htf_interval = YF_TF_MAP.get(config.htf, "1d")

        # ── LTF data ──────────────────────────────────────────────────────────
        _backtest_tasks[run_id]["message"] = "Loading price data..."
        ltf_df = pd.DataFrame()
        data_source = "yfinance"

        # Priority 1: uploaded CSV
        if "ltf" in _csv_store and not _csv_store["ltf"].empty:
            ltf_df = _csv_store["ltf"].copy()
            # Filter to requested date range
            if config.date_from:
                cutoff = pd.Timestamp(config.date_from, tz="UTC")
                ltf_df = ltf_df[ltf_df.index >= cutoff]
            if config.date_to:
                cutoff = pd.Timestamp(config.date_to, tz="UTC")
                ltf_df = ltf_df[ltf_df.index <= cutoff]
            if not ltf_df.empty:
                data_source = "csv"
                logger.info(f"Using uploaded CSV: {len(ltf_df)} rows")

        # Priority 2: TradingView (if CSV not loaded and credentials configured)
        if ltf_df.empty and use_tv:
            _backtest_tasks[run_id]["message"] = "Downloading NQ data from TradingView..."
            from data.tv_fetcher import get_fetcher as _get_tv_fetcher
            _tv_fetcher = _get_tv_fetcher()
            def _tv_ltf():
                return _tv_fetcher.fetch_range(
                    symbol="NQ1!", exchange="CME_MINI", timeframe=config.ltf,
                    date_from=date_from_dt, date_to=date_to_dt,
                    username=tv_username, password=tv_password,
                )
            try:
                ltf_df = await asyncio.wait_for(loop.run_in_executor(None, _tv_ltf), timeout=120.0)
                if not ltf_df.empty:
                    data_source = "tradingview"
                    logger.info(f"TradingView LTF: {len(ltf_df)} rows")
                else:
                    logger.warning("TradingView returned no LTF data, falling back to yfinance")
                    ltf_df = pd.DataFrame()
            except Exception as tv_err:
                logger.warning(f"TradingView fetch failed: {tv_err}, falling back to yfinance")
                ltf_df = pd.DataFrame()

        # Priority 3: Alpaca (if CSV and TV not loaded)
        if ltf_df.empty and use_alpaca:
            _backtest_tasks[run_id]["message"] = "Downloading NQ data from Alpaca..."
            from data.alpaca_fetcher import fetch_nq_bars
            start_utc = date_from_dt.replace(tzinfo=_tz.utc) if date_from_dt.tzinfo is None else date_from_dt
            end_utc = date_to_dt.replace(tzinfo=_tz.utc) if date_to_dt.tzinfo is None else date_to_dt

            def _alpaca_ltf():
                df, sym = fetch_nq_bars(alpaca_key, alpaca_secret, config.ltf, start_utc, end_utc)
                return df

            ltf_df = await asyncio.wait_for(loop.run_in_executor(None, _alpaca_ltf), timeout=120.0)
            if not ltf_df.empty:
                data_source = "alpaca"
                logger.info(f"Alpaca LTF: {len(ltf_df)} rows")
            else:
                logger.warning("Alpaca returned no LTF data, falling back to yfinance")

        if ltf_df.empty:
            # Fall back to yfinance
            _backtest_tasks[run_id]["message"] = "Downloading LTF data from Yahoo Finance..."
            def _download_ltf():
                df = yf.download("NQ=F", start=date_from_str, end=date_to_str, interval=ltf_interval, progress=False, auto_adjust=True)
                if df.empty:
                    raise ValueError("No LTF data returned from yfinance")
                df.columns = [c[0].lower() if isinstance(c, tuple) else c.lower() for c in df.columns]
                df.index = pd.to_datetime(df.index, utc=True)
                df.index.name = "datetime"
                return df[["open", "high", "low", "close", "volume"]].dropna()
            ltf_df = await asyncio.wait_for(loop.run_in_executor(None, _download_ltf), timeout=60.0)

        if ltf_df.empty:
            raise ValueError(
                "No LTF data available. "
                "For longer backtests: connect your TradingView account or upload a CSV file."
            )

        logger.info(f"LTF ({data_source}): {len(ltf_df)} rows, {ltf_df.index[0]} to {ltf_df.index[-1]}")

        # ── HTF data ─────────────────────────────────────────────────────────
        _backtest_tasks[run_id]["message"] = "Downloading HTF data..."
        if "htf" in _csv_store and not _csv_store["htf"].empty:
            htf_df = _csv_store["htf"].copy()
            logger.info(f"Using uploaded HTF CSV: {len(htf_df)} rows")
            engine = BacktestEngine(config)
            engine.run_id = run_id
            engine.set_progress_callback(progress_cb)
            result = await loop.run_in_executor(None, lambda: engine.run(ltf_df, htf_df))
            logger.info(f"Engine done: {len(result.trades)} trades")
            report = generate_report(result)
            _backtest_tasks[run_id]["result"] = _sanitize(report)
            _backtest_tasks[run_id]["progress"] = 100
            _backtest_tasks[run_id]["status"] = "COMPLETED"
            await broadcast("BACKTEST_COMPLETE", {"run_id": run_id, "metrics": report["metrics"]})
            return

        htf_period = "2y" if (date_to_dt - date_from_dt).days > 365 else "1y"
        def _download_htf():
            df = yf.download("NQ=F", period=htf_period, interval=htf_interval, progress=False, auto_adjust=True)
            if df.empty:
                raise ValueError("No HTF data returned from yfinance")
            df.columns = [c[0].lower() if isinstance(c, tuple) else c.lower() for c in df.columns]
            df.index = pd.to_datetime(df.index, utc=True)
            df.index.name = "datetime"
            return df[["open", "high", "low", "close", "volume"]].dropna()
        htf_df = await asyncio.wait_for(loop.run_in_executor(None, _download_htf), timeout=60.0)
        logger.info(f"HTF: {len(htf_df)} rows")

        engine = BacktestEngine(config)
        engine.run_id = run_id
        engine.set_progress_callback(progress_cb)

        result = await loop.run_in_executor(None, lambda: engine.run(ltf_df, htf_df))
        logger.info(f"Engine done: {len(result.trades)} trades, {len(result.signals)} signals")
        report = generate_report(result)
        logger.info(f"Report generated, keys: {list(report.keys())}")

        # Sanitize numpy/NaN before storing — both progress and result endpoints read this
        _backtest_tasks[run_id]["result"] = _sanitize(report)
        _backtest_tasks[run_id]["progress"] = 100
        _backtest_tasks[run_id]["status"] = "COMPLETED"
        logger.info(f"Backtest {run_id} COMPLETED")

        await broadcast("BACKTEST_COMPLETE", {"run_id": run_id, "metrics": report["metrics"]})

    except Exception as e:
        logger.error(f"Backtest task failed: {e}", exc_info=True)
        _backtest_tasks[run_id]["status"] = "FAILED"
        _backtest_tasks[run_id]["error"] = str(e)
        await broadcast("BACKTEST_ERROR", {"run_id": run_id, "error": str(e)})


if __name__ == "__main__":
    uvicorn.run("main:app", host=settings.HOST, port=settings.PORT, reload=settings.DEBUG)
