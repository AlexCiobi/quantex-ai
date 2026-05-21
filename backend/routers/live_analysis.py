"""
live_analysis.py — multi-strategy live signal generation router.

WebSocket /live/ws/{client_id}  : per-client signal stream (all 5 strategies)
GET  /live/signals/history       : last 50 persisted live signals from DB
POST /live/config                : save per-client configuration (in-memory)

Each WebSocket connection gets its own:
  - polling loop (asyncio.Task)
  - SMC state machine (stateful sweep → MSS → BOS → signal)
  - config (symbol, timeframe, enabled strategies, risk %)
  - dedup cache (prevents duplicate signals within 4-candle window)

Continuation, Breakout, Supply/Demand, and News strategies are stateless:
they run fresh on the latest N candles each poll.

The signal generators are imported DIRECTLY from the same modules used by
the backtesting engines — no logic is duplicated here.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Deque, Dict, List, Optional, Tuple

import pandas as pd
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from config import settings, SetupState
from data.tv_fetcher import fetch_async
from data.data_processor import add_session_labels, add_candle_metadata
from smc_engine.sessions import get_session
from database import AsyncSessionLocal
from db.signal_repository import SignalRepository

logger = logging.getLogger(__name__)

router = APIRouter()

# ── Per-client registries ─────────────────────────────────────────────────────

# client_id → running background task
_client_tasks: Dict[str, asyncio.Task] = {}

# client_id → ClientConfig (updated by POST /live/config)
_client_configs: Dict[str, "ClientConfig"] = {}

# client_id → deque of (strategy, symbol, direction, datetime) for dedup
_recent_signals: Dict[str, Deque[Tuple[str, str, str, datetime]]] = {}


# ── Configuration ─────────────────────────────────────────────────────────────

@dataclass
class ClientConfig:
    symbol: str = "NQ1!"
    timeframe: str = "5m"
    htf: str = "1D"
    enabled_strategies: List[str] = field(
        default_factory=lambda: ["SMC", "CONTINUATION", "BREAKOUT", "SUPPLY_DEMAND", "NEWS"]
    )
    risk_pct: float = 1.5
    session_filter: List[str] = field(
        default_factory=lambda: ["LONDON", "NY_OPEN", "NY_PM"]
    )
    min_rr: float = 1.5
    # min_confidence 0 = disabled; otherwise 0-1 range
    min_confidence: float = 0.0
    poll_interval: int = 60


# ── SMC per-client state ──────────────────────────────────────────────────────

@dataclass
class _SMCState:
    setup_state: SetupState = SetupState.WAITING_FOR_SWEEP
    current_sweep: Any = None
    current_mss: Any = None
    current_bos: Any = None
    active_signal: Any = None


# ── Quality gate ──────────────────────────────────────────────────────────────

def _quality_ok(sig: dict, config: ClientConfig) -> bool:
    """True if signal passes minimum R:R, confidence, and session filters."""
    rr = sig.get("rr_ratio") or sig.get("risk_reward")
    if rr is None or float(rr) < config.min_rr:
        return False

    raw_conf = sig.get("confluence_score") or sig.get("confidence") or sig.get("signal_quality_score")
    if raw_conf is not None and config.min_confidence > 0:
        rc = float(raw_conf)
        # SMC = 0-10, others = 0-100; normalise to 0-1
        norm = rc / 10.0 if rc <= 10.0 else rc / 100.0
        if norm < config.min_confidence:
            return False

    session = sig.get("session", "")
    if config.session_filter and session and session not in config.session_filter:
        return False

    return True


def _is_duplicate(client_id: str, strategy: str, symbol: str,
                   direction: str, now: datetime, candle_mins: int = 5) -> bool:
    """True if same strategy+symbol+direction was sent in the last 4 candles."""
    cache = _recent_signals.setdefault(client_id, deque(maxlen=500))
    window = timedelta(minutes=4 * candle_mins)
    return any(
        s == strategy and sym == symbol and d == direction and (now - ts) <= window
        for s, sym, d, ts in cache
    )


def _record_signal(client_id: str, strategy: str, symbol: str,
                    direction: str, now: datetime) -> None:
    _recent_signals.setdefault(client_id, deque(maxlen=500)).append(
        (strategy, symbol, direction, now)
    )


# ── Unified signal serialiser ─────────────────────────────────────────────────

def _to_live_signal(sig: dict, strategy: str, symbol: str, timeframe: str) -> dict:
    """Map any strategy signal dict to the unified live WebSocket format."""
    rr  = sig.get("rr_ratio") or sig.get("risk_reward")
    raw = sig.get("confluence_score") or sig.get("confidence") or sig.get("signal_quality_score")
    if raw is not None:
        r = float(raw)
        conf_norm = round(r / 10.0 if r <= 10.0 else r / 100.0, 3)
    else:
        conf_norm = None

    ts = sig.get("timestamp") or sig.get("signal_timestamp")
    if ts is None:
        ts = datetime.utcnow().isoformat()
    elif not isinstance(ts, str):
        try:
            ts = ts.isoformat()
        except Exception:
            ts = str(ts)

    return {
        "id":                sig.get("signal_id", str(uuid.uuid4())),
        "type":              "signal",
        "strategy":          strategy,
        "symbol":            symbol,
        "direction":         sig.get("direction", ""),
        "entry_price":       sig.get("entry_price"),
        "stop_loss":         sig.get("stop_loss"),
        "take_profit_1":     sig.get("take_profit_1"),
        "take_profit_2":     sig.get("take_profit_2"),
        "risk_reward":       float(rr) if rr is not None else None,
        "timeframe":         timeframe,
        "timestamp":         ts,
        "confidence":        conf_norm,
        "session":           sig.get("session", ""),
        "active_confluences": sig.get("active_confluences", []),
    }


# ── Per-strategy scanners ─────────────────────────────────────────────────────

async def _scan_smc(
    ltf_df: pd.DataFrame,
    htf_df: pd.DataFrame,
    config: ClientConfig,
    state: _SMCState,
) -> Optional[dict]:
    """
    Advance the SMC state machine by one step on the current candle.
    Returns a signal dict only when a new signal is first generated.
    State is mutated in-place between calls.
    """
    from smc_engine.bias import detect_multi_tf_bias
    from smc_engine.liquidity import detect_all_liquidity
    from smc_engine.sweeps import detect_sweeps
    from smc_engine.structure import detect_mss, detect_bos
    from smc_engine.confluences import (
        detect_fvgs, detect_order_blocks, detect_premium_discount,
        detect_htf_poi_alignment, update_fvg_status, update_ob_status, get_active_fvg,
    )
    from smc_engine.signals import generate_signal, check_signal_expiry

    try:
        bias = detect_multi_tf_bias(htf_df)
        if bias["active_direction"] == "NEUTRAL":
            return None

        current_price = float(ltf_df.iloc[-1]["close"])
        ts = ltf_df.index[-1]
        session, priority = get_session(ts.to_pydatetime().replace(tzinfo=None))
        liquidity = detect_all_liquidity(ltf_df)

        if state.setup_state == SetupState.WAITING_FOR_SWEEP:
            sweeps = detect_sweeps(ltf_df, liquidity)
            if sweeps:
                state.current_sweep = sweeps[-1]
                state.setup_state = SetupState.SWEEP_DETECTED
            return None

        if state.setup_state == SetupState.SWEEP_DETECTED:
            if state.current_sweep:
                mss = detect_mss(ltf_df, state.current_sweep)
                if mss:
                    state.current_mss = mss
                    state.setup_state = SetupState.MSS_CONFIRMED
            return None

        if state.setup_state == SetupState.MSS_CONFIRMED:
            if state.current_mss:
                bos = detect_bos(ltf_df, state.current_mss)
                if bos:
                    state.current_bos = bos
                    state.setup_state = SetupState.BOS_CONFIRMED
            return None

        if state.setup_state in (SetupState.BOS_CONFIRMED, SetupState.SIGNAL_ACTIVE):
            if not (state.current_bos and state.current_mss and state.current_sweep):
                state.setup_state = SetupState.WAITING_FOR_SWEEP
                return None

            # Check expiry of existing signal
            if state.active_signal:
                state.active_signal = check_signal_expiry(state.active_signal, current_price)
                if state.active_signal.expired:
                    state.active_signal = None
                    state.current_sweep = state.current_mss = state.current_bos = None
                    state.setup_state = SetupState.WAITING_FOR_SWEEP
                return None

            direction = "BULLISH" if bias["active_direction"] == "BULLISH" else "BEARISH"
            fvgs      = update_fvg_status(detect_fvgs(ltf_df, direction), ltf_df)
            active_fvg = get_active_fvg(fvgs, current_price, direction)
            obs        = update_ob_status(detect_order_blocks(ltf_df, state.current_mss, fvgs), ltf_df)
            active_ob  = next((o for o in obs if o.is_active), None)
            pd_zone    = detect_premium_discount(
                state.current_sweep, state.current_bos, current_price, direction
            )
            htf_fvgs = detect_fvgs(htf_df, direction)
            htf_obs  = detect_order_blocks(htf_df, state.current_mss, htf_fvgs) if (active_fvg or active_ob) else []
            e_high   = active_fvg.fvg_high if active_fvg else (active_ob.ob_high if active_ob else current_price)
            e_low    = active_fvg.fvg_low  if active_fvg else (active_ob.ob_low  if active_ob else current_price)
            htf_poi  = detect_htf_poi_alignment(e_high, e_low, htf_fvgs, htf_obs, [])

            signal = generate_signal(
                htf_bias=bias,
                sweep=state.current_sweep, mss=state.current_mss, bos=state.current_bos,
                fvg=active_fvg, order_block=active_ob,
                premium_discount=pd_zone, htf_poi=htf_poi,
                liquidity_levels=liquidity,
                current_price=current_price,
                session=session, session_priority=priority,
                min_rr=config.min_rr,
                min_confluences=2,
            )
            if signal:
                state.active_signal = signal
                state.setup_state = SetupState.SIGNAL_ACTIVE
                d = signal.to_dict()
                d.setdefault("timestamp", d.get("signal_timestamp", datetime.utcnow().isoformat()))
                # Normalise score to 0-100 range for unified serialiser
                d["confluence_score"] = signal.signal_quality_score * 10.0
                return d

    except Exception as exc:
        logger.debug(f"SMC scan error: {exc}")
    return None


async def _scan_continuation(
    ltf_df: pd.DataFrame, htf_df: pd.DataFrame, config: ClientConfig
) -> Optional[dict]:
    from strategy_engine.continuation.signals import generate_continuation_signal, ContinuationConfig
    from strategy_engine.continuation.indicators import add_all_indicators

    try:
        cfg = ContinuationConfig(ltf=config.timeframe, htf=config.htf, risk_pct=config.risk_pct, min_rr=config.min_rr)
        ema_periods = (cfg.ema_fast, cfg.ema_mid, cfg.ema_slow)
        ltf_ind = add_all_indicators(
            add_session_labels(add_candle_metadata(ltf_df.copy())),
            ema_periods=ema_periods, rsi_period=cfg.rsi_period,
        )
        htf_ind = add_all_indicators(
            add_candle_metadata(htf_df.copy()),
            ema_periods=ema_periods, rsi_period=cfg.rsi_period,
        )
        ts = ltf_ind.index[-1]
        session, priority = get_session(ts.to_pydatetime().replace(tzinfo=None))
        current_price = float(ltf_ind.iloc[-1]["close"])
        signal = generate_continuation_signal(
            ltf_window=ltf_ind,
            htf_window=htf_ind.iloc[-cfg.htf_lookback:],
            config=cfg,
            current_price=current_price,
            session=session, session_priority=priority,
        )
        return signal.to_dict() if signal else None
    except Exception as exc:
        logger.debug(f"Continuation scan error: {exc}")
        return None


async def _scan_breakout(
    ltf_df: pd.DataFrame, htf_df: pd.DataFrame, config: ClientConfig
) -> Optional[dict]:
    from strategy_engine.breakout.signals import generate_breakout_signal, BreakoutConfig
    from strategy_engine.continuation.indicators import add_all_indicators

    try:
        cfg = BreakoutConfig(ltf=config.timeframe, htf=config.htf, risk_pct=config.risk_pct, min_rr=config.min_rr)
        ema_periods = (cfg.ema_fast, 50, cfg.ema_slow)
        ltf_ind = add_all_indicators(
            add_session_labels(add_candle_metadata(ltf_df.copy())),
            ema_periods=ema_periods, rsi_period=cfg.rsi_period,
        )
        htf_ind = add_all_indicators(
            add_candle_metadata(htf_df.copy()),
            ema_periods=ema_periods, rsi_period=cfg.rsi_period,
        )
        ts = ltf_ind.index[-1]
        session, priority = get_session(ts.to_pydatetime().replace(tzinfo=None))
        current_price = float(ltf_ind.iloc[-1]["close"])
        signal = generate_breakout_signal(
            ltf_window=ltf_ind,
            htf_window=htf_ind.iloc[-cfg.htf_lookback:],
            config=cfg,
            current_price=current_price,
            session=session, session_priority=priority,
        )
        return signal.to_dict() if signal else None
    except Exception as exc:
        logger.debug(f"Breakout scan error: {exc}")
        return None


async def _scan_supply_demand(
    ltf_df: pd.DataFrame, htf_df: pd.DataFrame, config: ClientConfig
) -> Optional[dict]:
    from strategy_engine.supply_demand.signals import generate_supply_demand_signal, SupplyDemandConfig

    try:
        cfg = SupplyDemandConfig(ltf=config.timeframe, htf=config.htf, risk_pct=config.risk_pct, min_rr=config.min_rr)
        ts = ltf_df.index[-1]
        session, priority = get_session(ts.to_pydatetime().replace(tzinfo=None))
        current_price = float(ltf_df.iloc[-1]["close"])
        signal = generate_supply_demand_signal(
            ltf_window=ltf_df.iloc[-200:],
            htf_window=htf_df.iloc[-cfg.htf_lookback:],
            config=cfg,
            current_price=current_price,
            session=session, session_priority=priority,
        )
        return signal.to_dict() if signal else None
    except Exception as exc:
        logger.debug(f"Supply/Demand scan error: {exc}")
        return None


async def _scan_news(
    ltf_df: pd.DataFrame, htf_df: pd.DataFrame, config: ClientConfig
) -> Optional[dict]:
    from strategy_engine.news.signals import generate_news_signal, NewsConfig
    from strategy_engine.news.events import ALL_HIGH_IMPACT_EVENTS

    try:
        cfg = NewsConfig(
            ltf=config.timeframe, htf=config.htf,
            risk_pct=config.risk_pct,
            min_rr=config.min_rr,
            news_events=ALL_HIGH_IMPACT_EVENTS,
        )

        ts = ltf_df.index[-1]
        session, priority = get_session(ts.to_pydatetime().replace(tzinfo=None))
        current_price = float(ltf_df.iloc[-1]["close"])

        # Determine candle duration in minutes
        tf = config.timeframe
        candle_mins = int(tf.replace("m", "").replace("h", "")) * (60 if "h" in tf else 1)
        window_mins = cfg.post_news_window_candles * candle_mins

        active_event = None
        candles_after = 0
        for ev in sorted(ALL_HIGH_IMPACT_EVENTS, key=lambda e: e.event_time, reverse=True):
            ev_ts = pd.Timestamp(ev.event_time)
            if ev_ts.tzinfo is None:
                ev_ts = ev_ts.tz_localize("UTC")
            else:
                ev_ts = ev_ts.tz_convert("UTC")
            delta_mins = (ts - ev_ts).total_seconds() / 60.0
            if ev_ts > ts:
                continue
            if delta_mins > window_mins:
                break
            if 0 <= delta_mins <= window_mins and ev.impact.upper() in ("HIGH", "3"):
                candles_after = int(delta_mins / candle_mins)
                active_event = ev
                break

        if active_event is None:
            return None

        signal = generate_news_signal(
            ltf_window=ltf_df.iloc[-cfg.ltf_lookback:],
            htf_window=htf_df.iloc[-cfg.htf_lookback:],
            config=cfg,
            current_price=current_price,
            session=session, session_priority=priority,
            active_event=active_event,
            candles_after_event=candles_after,
        )
        return signal.to_dict() if signal else None
    except Exception as exc:
        logger.debug(f"News scan error: {exc}")
        return None


# Strategy key → (DB strategy name, scanner coroutine function)
_STRATEGY_MAP: Dict[str, tuple] = {
    "SMC":          ("SMC",          _scan_smc),
    "CONTINUATION": ("CONTINUATION", _scan_continuation),
    "BREAKOUT":     ("BREAKOUT",     _scan_breakout),
    "SUPPLY_DEMAND":("SUPPLY_DEMAND",_scan_supply_demand),
    "NEWS":         ("NEWS",         _scan_news),
}


# ── Main per-client polling loop ──────────────────────────────────────────────

_STRATEGY_PROGRESS = {
    "SMC":          "running_smc",
    "CONTINUATION": "running_continuation",
    "BREAKOUT":     "running_breakout",
    "SUPPLY_DEMAND":"running_supply_demand",
    "NEWS":         "running_news",
}

async def _send_progress(websocket: WebSocket, step: str) -> None:
    await websocket.send_text(json.dumps({"type": "progress", "step": step}))


async def _client_live_loop(websocket: WebSocket, client_id: str) -> None:
    """
    Runs inside an asyncio Task for each connected WebSocket client.
    Polls all enabled strategies every config.poll_interval seconds.
    """
    smc_state = _SMCState()
    htf_df: Optional[pd.DataFrame] = None
    htf_last_fetch: Optional[datetime] = None
    HTF_REFRESH_SEC = 300  # re-fetch HTF every 5 minutes

    while True:
        try:
            config = _client_configs.get(client_id, ClientConfig())
            now    = datetime.utcnow()

            # ── HTF data (cached, refreshed every 5 min) ──────────────────────
            if htf_df is None or htf_last_fetch is None or (now - htf_last_fetch).total_seconds() >= HTF_REFRESH_SEC:
                htf_df = await fetch_async(
                    symbol=config.symbol, timeframe=config.htf, n_bars=200, force_refresh=True
                )
                htf_df = add_candle_metadata(htf_df)
                htf_last_fetch = now

            # ── LTF data ──────────────────────────────────────────────────────
            ltf_df = await fetch_async(
                symbol=config.symbol, timeframe=config.timeframe, n_bars=300, force_refresh=True
            )
            # Progress: candle fetch complete
            await _send_progress(websocket, "fetching_candles")

            if ltf_df.empty or htf_df.empty:
                await websocket.send_text(json.dumps({
                    "type": "heartbeat", "timestamp": now.isoformat(), "reason": "no_data",
                }))
                await asyncio.sleep(config.poll_interval)
                continue

            ltf_df = add_session_labels(add_candle_metadata(ltf_df))
            # Progress: preprocessing complete
            await _send_progress(websocket, "preprocessing")

            found_signals: list[dict] = []

            for strategy_key in config.enabled_strategies:
                if strategy_key not in _STRATEGY_MAP:
                    continue
                db_strategy, scanner_fn = _STRATEGY_MAP[strategy_key]

                # SMC requires persistent state; others are stateless
                if strategy_key == "SMC":
                    sig_dict = await scanner_fn(ltf_df, htf_df, config, smc_state)
                else:
                    sig_dict = await scanner_fn(ltf_df, htf_df, config)

                # Progress: this strategy's scan is done (regardless of result)
                step = _STRATEGY_PROGRESS.get(strategy_key)
                if step:
                    await _send_progress(websocket, step)

                if sig_dict is None:
                    continue

                # Quality gates
                if not _quality_ok(sig_dict, config):
                    continue

                direction = sig_dict.get("direction", "")
                tf = config.timeframe
                candle_mins = int(tf.replace("m", "").replace("h", "")) * (60 if "h" in tf else 1)
                if _is_duplicate(client_id, strategy_key, config.symbol, direction, now, candle_mins):
                    continue

                _record_signal(client_id, strategy_key, config.symbol, direction, now)

                payload = _to_live_signal(sig_dict, strategy_key, config.symbol, config.timeframe)

                # Persist to DB
                try:
                    async with AsyncSessionLocal() as db_session:
                        repo = SignalRepository(db_session)
                        await repo.save(
                            signal_dict=sig_dict,
                            strategy=db_strategy,
                            symbol=config.symbol,
                            source="LIVE",
                            signal_timestamp=now,
                        )
                        await db_session.commit()
                except Exception as db_err:
                    logger.warning(f"Signal DB save failed ({strategy_key}): {db_err}")

                found_signals.append(payload)

            # Progress: post-loop filter + dedup steps (applied per-signal above) then complete
            await _send_progress(websocket, "applying_filters")
            await _send_progress(websocket, "checking_duplicates")
            await _send_progress(websocket, "complete")

            # Send signals (or heartbeat if none found)
            for payload in found_signals:
                await websocket.send_text(json.dumps(payload, default=str))

            if not found_signals:
                await websocket.send_text(json.dumps({
                    "type": "heartbeat",
                    "timestamp": now.isoformat(),
                    "strategies_checked": config.enabled_strategies,
                }))

        except WebSocketDisconnect:
            break
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.error(f"Live loop error [{client_id}]: {exc}", exc_info=True)
            try:
                await websocket.send_text(json.dumps({"type": "error", "message": str(exc)}))
            except Exception:
                break

        await asyncio.sleep(_client_configs.get(client_id, ClientConfig()).poll_interval)


# ── WebSocket endpoint ────────────────────────────────────────────────────────

@router.websocket("/ws/{client_id}")
async def live_ws(websocket: WebSocket, client_id: str):
    """
    Per-client WebSocket.  Starts a background polling loop on connect;
    cancels it cleanly on disconnect.
    """
    await websocket.accept()
    logger.info(f"Live WS connected: {client_id}")

    # Ensure config exists for this client
    if client_id not in _client_configs:
        _client_configs[client_id] = ClientConfig()

    # Cancel any stale task (e.g. from previous page load with same client_id)
    existing = _client_tasks.get(client_id)
    if existing and not existing.done():
        existing.cancel()

    # Send initial handshake with current config
    cfg = _client_configs[client_id]
    await websocket.send_text(json.dumps({
        "type": "connected",
        "client_id": client_id,
        "config": {
            "symbol":              cfg.symbol,
            "timeframe":           cfg.timeframe,
            "enabled_strategies":  cfg.enabled_strategies,
            "risk_pct":            cfg.risk_pct,
            "session_filter":      cfg.session_filter,
            "poll_interval":       cfg.poll_interval,
        },
        "timestamp": datetime.utcnow().isoformat(),
    }))

    task = asyncio.create_task(_client_live_loop(websocket, client_id))
    _client_tasks[client_id] = task

    try:
        await task
    except (asyncio.CancelledError, WebSocketDisconnect):
        pass
    finally:
        task.cancel()
        _client_tasks.pop(client_id, None)
        logger.info(f"Live WS disconnected: {client_id}")


# ── REST: signal history ──────────────────────────────────────────────────────

@router.get("/signals/history")
async def get_signal_history(limit: int = 50):
    """Return the last N live signals persisted to the database."""
    async with AsyncSessionLocal() as db_session:
        repo = SignalRepository(db_session)
        rows = await repo.list_recent(source="LIVE", limit=min(limit, 200))
    return {
        "signals": [
            {
                "id":           r.id,
                "strategy":     r.strategy,
                "symbol":       r.symbol,
                "direction":    r.direction,
                "entry_price":  r.entry_price,
                "stop_loss":    r.stop_loss,
                "take_profit_1":r.take_profit_1,
                "take_profit_2":r.take_profit_2,
                "risk_reward":  r.rr_ratio,
                "session":      r.session,
                "confidence":   round(r.confluence_score / 100.0, 3) if r.confluence_score else None,
                "active_confluences": r.active_confluences or [],
                "timestamp": (
                    r.signal_timestamp.isoformat()
                    if r.signal_timestamp
                    else r.created_at.isoformat()
                ),
                "timeframe": (r.signal_data or {}).get("timeframe", ""),
            }
            for r in rows
        ],
        "total": len(rows),
    }


# ── REST: config ──────────────────────────────────────────────────────────────

class LiveConfigRequest(BaseModel):
    symbol:              str        = "NQ1!"
    timeframe:           str        = "5m"
    htf:                 str        = "1D"
    enabled_strategies:  List[str]  = ["SMC", "CONTINUATION", "BREAKOUT", "SUPPLY_DEMAND", "NEWS"]
    risk_pct:            float      = 1.5
    session_filter:      List[str]  = ["LONDON", "NY_OPEN", "NY_PM"]
    min_rr:              float      = 1.5
    min_confidence:      float      = 0.0
    poll_interval:       int        = 60


@router.post("/config")
async def set_live_config(client_id: str, request: LiveConfigRequest):
    """
    Persist the live-analysis configuration for a given client.
    The polling loop picks up the updated config on its next iteration.
    """
    _client_configs[client_id] = ClientConfig(
        symbol=request.symbol,
        timeframe=request.timeframe,
        htf=request.htf,
        enabled_strategies=request.enabled_strategies,
        risk_pct=request.risk_pct,
        session_filter=request.session_filter,
        min_rr=request.min_rr,
        min_confidence=request.min_confidence,
        poll_interval=request.poll_interval,
    )
    return {"status": "ok", "client_id": client_id}
