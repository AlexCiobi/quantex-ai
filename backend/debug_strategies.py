"""
Phase 1 Diagnostic Script — SmartFlow AI Strategy Debug

Runs each strategy backtest with all filters zeroed out to find
exactly where trades are being lost in the pipeline.

Usage:
    cd backend && source venv/bin/activate && python debug_strategies.py
"""

from __future__ import annotations

import sys
import os
import warnings
warnings.filterwarnings("ignore")

# ── Path setup ────────────────────────────────────────────────────────────────
sys.path.insert(0, os.path.dirname(__file__))

import uuid
import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any

import numpy as np
import pandas as pd
import yfinance as yf

logging.basicConfig(level=logging.WARNING)  # suppress engine noise

# ── Data loading ──────────────────────────────────────────────────────────────

def load_eurusd_h1(start="2024-07-01", end="2024-12-31") -> pd.DataFrame:
    """Download EURUSD H1 from yfinance and normalise to engine format."""
    print(f"  Downloading EURUSD H1 {start}→{end} via yfinance...")
    df = yf.download("EURUSD=X", start=start, end=end, interval="1h",
                     progress=False, auto_adjust=True)
    if df.empty:
        raise RuntimeError("yfinance returned empty DataFrame for EURUSD=X 1h")

    # Flatten multi-level columns if present
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0].lower() for c in df.columns]
    else:
        df.columns = [c.lower() for c in df.columns]

    df = df.rename(columns={"open": "open", "high": "high", "low": "low",
                             "close": "close", "volume": "volume"})
    df = df[["open", "high", "low", "close", "volume"]].copy()
    df = df.dropna(subset=["open", "high", "low", "close"])

    # Ensure UTC timezone
    if df.index.tzinfo is None:
        df.index = df.index.tz_localize("UTC")
    else:
        df.index = df.index.tz_convert("UTC")

    print(f"  Loaded {len(df)} H1 candles  |  index={df.index[0]}…{df.index[-1]}")
    print(f"  Volume stats: min={df['volume'].min():.0f}  max={df['volume'].max():.0f}  "
          f"mean={df['volume'].mean():.0f}  zeros={( df['volume']==0).sum()}")
    print(f"  OHLC NaN counts: {df[['open','high','low','close']].isna().sum().to_dict()}")
    print(f"  Sample (first 2 rows):")
    print(df.head(2).to_string())
    return df


def load_eurusd_d1(start="2022-01-01", end="2024-12-31") -> pd.DataFrame:
    """Download EURUSD Daily from yfinance — used as HTF."""
    df = yf.download("EURUSD=X", start=start, end=end, interval="1d",
                     progress=False, auto_adjust=True)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0].lower() for c in df.columns]
    else:
        df.columns = [c.lower() for c in df.columns]
    df = df[["open", "high", "low", "close", "volume"]].dropna(subset=["close"]).copy()
    if df.index.tzinfo is None:
        df.index = df.index.tz_localize("UTC")
    else:
        df.index = df.index.tz_convert("UTC")
    return df


# ── Helpers ───────────────────────────────────────────────────────────────────

SEP = "=" * 70


def section(title: str):
    print(f"\n{SEP}\n  {title}\n{SEP}")


def subsection(title: str):
    print(f"\n  ── {title} ──")


# ── Strategy 1: BREAKOUT ──────────────────────────────────────────────────────

def diag_breakout(ltf_df: pd.DataFrame, htf_df: pd.DataFrame):
    section("BREAKOUT STRATEGY DIAGNOSIS")

    from data.data_processor import add_session_labels, add_candle_metadata
    from strategy_engine.continuation.indicators import add_all_indicators
    from strategy_engine.breakout.signals import BreakoutConfig, generate_breakout_signal
    from strategy_engine.breakout.levels import detect_range, check_breakout
    from smc_engine.sessions import get_session

    # Add indicators — same as engine does
    print("\n  Preparing data (adding indicators)...")
    ema_periods = (20, 200)
    ltf = add_all_indicators(
        add_session_labels(add_candle_metadata(ltf_df.copy())),
        ema_periods=ema_periods, rsi_period=14,
    )
    htf = add_all_indicators(add_candle_metadata(htf_df.copy()),
                              ema_periods=ema_periods, rsi_period=14)

    print(f"  LTF columns: {list(ltf.columns)}")
    print(f"  'volume_sma_20' present: {'volume_sma_20' in ltf.columns}")
    print(f"  'adx' present:           {'adx' in ltf.columns}")

    # ── Config — maximally permissive ────────────────────────────────────────
    cfg_loose = BreakoutConfig(
        symbol="EURUSD", ltf="1h", htf="1D",
        date_from=datetime(2024, 7, 1),
        date_to  =datetime(2024, 12, 31),
        account_size=100_000, risk_pct=1.0, point_value=1.0,
        ema_fast=20, ema_slow=200, rsi_period=14,
        rsi_overbought=100.0, rsi_oversold=0.0,           # disabled
        range_min_candles=5, range_max_candles=50,         # very loose
        range_atr_mult=10.0, min_range_atr_mult=0.0,      # very loose
        min_breakout_pct=0.0,
        require_body_close=False,
        require_volume_spike=False,
        volume_spike_mult=0.0,
        require_retest=False,
        retest_candle_timeout=999,
        require_htf_alignment=False,
        min_rr=0.0,
        min_confluence_score=0.0,
        use_signal_gates=False,
        session_filter=["LONDON", "NY_OPEN", "NY_PM", "ASIA", "PRE_MARKET", "LC_CLOSE"],
        max_trades_per_day=999,
        max_trade_candles=0,
        htf_lookback=100, volume_sma_period=20,
    )

    # ── Config — normal (default) ────────────────────────────────────────────
    cfg_normal = BreakoutConfig(
        symbol="EURUSD", ltf="1h", htf="1D",
        date_from=datetime(2024, 7, 1),
        date_to  =datetime(2024, 12, 31),
        account_size=100_000, risk_pct=1.0, point_value=1.0,
    )

    min_req = max(cfg_loose.ema_slow, cfg_loose.range_max_candles) + 10
    total = len(ltf)
    print(f"\n  Total LTF candles:     {total}")
    print(f"  min_required warmup:   {min_req}")
    print(f"  Candles available for signal generation: {total - min_req}")

    # ── Candle loop — LOOSE config ────────────────────────────────────────────
    counters = dict(
        in_loop=0,
        range_found=0,
        breakout_found=0,
        signal_generated=0,
        htf_ok=0,
        rsi_ok=0,
        body_close_ok=0,
        volume_ok=0,
    )
    first_signals: List[Dict] = []
    range_fail_reasons: Dict[str, int] = {}

    for i in range(min_req, total):
        ts = ltf.index[i]
        candle = ltf.iloc[i]
        session, session_priority = get_session(ts)
        counters["in_loop"] += 1

        ltf_win = ltf.iloc[:i + 1]
        htf_win = htf[htf.index < ts].iloc[-100:]

        if len(htf_win) < 5:
            continue

        # Check range
        rr = detect_range(ltf_win, min_candles=5, max_candles=50,
                          atr_mult=10.0, min_range_atr_mult=0.0)
        if rr is None:
            range_fail_reasons["no_range"] = range_fail_reasons.get("no_range", 0) + 1
            continue
        if not rr.is_tight:
            range_fail_reasons["not_tight"] = range_fail_reasons.get("not_tight", 0) + 1
            continue
        counters["range_found"] += 1

        # Check breakout
        bo = check_breakout(ltf_win, rr, min_breakout_pct=0.0, volume_spike_mult=0.0)
        if bo is None:
            continue
        counters["breakout_found"] += 1

        # Check individual filters at THIS stage
        if bo.body_close:
            counters["body_close_ok"] += 1
        vol = float(candle.get("volume", 0))
        vol_sma = float(candle.get("volume_sma_20", 0))
        if vol_sma > 0 and vol > vol_sma * 2.0:
            counters["volume_ok"] += 1

        rsi = float(candle.get("rsi", 50))
        if 0 <= rsi <= 100:
            counters["rsi_ok"] += 1

        # Full signal (loose)
        sig = generate_breakout_signal(
            ltf_window=ltf_win, htf_window=htf_win, config=cfg_loose,
            current_price=float(candle["close"]),
            session=session, session_priority=session_priority,
        )
        if sig is not None:
            counters["signal_generated"] += 1
            if len(first_signals) < 5:
                first_signals.append({
                    "ts": ts, "dir": sig.direction,
                    "entry": sig.entry_price, "rr": sig.rr_ratio,
                    "score": sig.confluence_score,
                    "confluences": sig.active_confluences,
                    "range_h": rr.range_height, "atr": rr.atr_at_range,
                    "body_close": bo.body_close, "vol_spike": bo.volume_spike,
                })

    subsection("LOOSE config results (min_confluence=0, min_rr=0, no gates)")
    print(f"    Candles iterated:          {counters['in_loop']}")
    print(f"    Ranges detected:           {counters['range_found']}")
    print(f"    Breakouts detected:        {counters['breakout_found']}")
    print(f"    body_close=True breakouts: {counters['body_close_ok']}")
    print(f"    volume_spike=True:         {counters['volume_ok']}")
    print(f"    Signals generated:         {counters['signal_generated']}")
    print(f"  Range failure reasons: {range_fail_reasons}")

    if first_signals:
        subsection("First 5 raw signals (loose config)")
        for s in first_signals:
            print(f"    {s['ts']} | {s['dir']:5s} | entry={s['entry']:.5f} | "
                  f"RR={s['rr']:.2f} | score={s['score']:.0f} | "
                  f"body_close={s['body_close']} | vol={s['vol_spike']} | "
                  f"range_h={s['range_h']:.5f} atr={s['atr']:.5f} | "
                  f"{s['confluences']}")
    else:
        print("    !! NO signals generated even with all filters disabled !!")

    # ── Now count what NORMAL config kills ────────────────────────────────────
    subsection("Filter funnel (loose → normal)")
    print(f"    range_min_candles 5→25 (normal): kills most ranges")
    print(f"    require_body_close True: kills {counters['breakout_found'] - counters['body_close_ok']} breakouts")
    print(f"    require_volume_spike True (2x): kills {counters['breakout_found'] - counters['volume_ok']} breakouts")
    print(f"    require_htf_alignment True: additional cuts")
    print(f"    min_confluence_score=45: additional cuts")

    # Quick run with range_min=25 to show the impact
    cnt_tight25 = 0
    for i in range(min_req, total):
        ltf_win = ltf.iloc[:i + 1]
        rr = detect_range(ltf_win, min_candles=25, max_candles=25,
                          atr_mult=2.0, min_range_atr_mult=0.5)
        if rr is not None and rr.is_tight:
            cnt_tight25 += 1
    print(f"\n    Ranges surviving range_min=range_max=25: {cnt_tight25}")


# ── Strategy 2: SMC ───────────────────────────────────────────────────────────

def diag_smc(ltf_df: pd.DataFrame, htf_df: pd.DataFrame):
    section("SMC STRATEGY DIAGNOSIS")

    from data.data_processor import add_session_labels, add_candle_metadata
    from smc_engine.sweeps import detect_sweeps
    from smc_engine.structure import detect_mss
    from smc_engine.sessions import get_session
    from smc_engine.signals import generate_signal

    print("\n  Preparing data...")
    ltf = add_session_labels(add_candle_metadata(ltf_df.copy()))
    htf = add_candle_metadata(htf_df.copy())

    # Count sweeps and MSS without any filters
    total = len(ltf)
    min_req = 50  # SMC needs some warmup

    sweep_count = 0
    mss_count   = 0
    signal_count = 0
    first_sweeps = []
    first_signals = []

    for i in range(min_req, total):
        ts     = ltf.index[i]
        candle = ltf.iloc[i]
        session, session_priority = get_session(ts)

        ltf_win = ltf.iloc[max(0, i - 200):i + 1]

        # Raw sweep detection
        try:
            sweeps = detect_sweeps(ltf_win)
        except Exception:
            sweeps = []
        if sweeps:
            sweep_count += len(sweeps)
            if len(first_sweeps) < 5:
                for sw in sweeps[:2]:
                    first_sweeps.append({
                        "ts": ts, "direction": getattr(sw, "direction", "?"),
                        "level": getattr(sw, "sweep_level", getattr(sw, "level", "?")),
                    })

        # MSS after sweep
        try:
            mss_list = detect_mss(ltf_win)
            if mss_list:
                mss_count += len(mss_list)
        except Exception:
            pass

    print(f"\n  Total LTF candles: {total}")
    print(f"  Candles iterated:  {total - min_req}")
    print(f"  Total sweeps detected (cumulative per-candle): {sweep_count}")
    print(f"  Total MSS detected (cumulative per-candle):    {mss_count}")

    if first_sweeps:
        subsection("Sample sweeps detected")
        for sw in first_sweeps[:5]:
            print(f"    {sw['ts']} | dir={sw['direction']} | level={sw['level']}")

    # Now run the engine with very loose config
    from backtest.engine import BacktestEngine, BacktestConfig
    from config import settings
    cfg_loose = BacktestConfig(
        symbol="EURUSD", ltf="1h", htf="1D",
        date_from=datetime(2024, 7, 1),
        date_to  =datetime(2024, 12, 31),
        account_size=100_000, risk_pct=1.0,
        min_rr=0.0, min_confluences=1,
        session_filter=["LONDON", "NY_OPEN", "NY_PM", "ASIA", "PRE_MARKET", "LC_CLOSE"],
        htf_lookback=60, max_trade_candles=0,
        trade_cooldown_hours=0.0,
        use_signal_gates=False,
    )
    engine = BacktestEngine(cfg_loose)
    result = engine.run(ltf, htf)
    subsection(f"Engine run (loose config): {len(result.trades)} trades")
    if result.trades:
        wins = sum(1 for t in result.trades if (t.pnl_usd or 0) > 0)
        print(f"    Win rate: {wins/len(result.trades)*100:.1f}%")
        print(f"    Signals in result: {result.metrics.get('total_signals', '?')}")

    # Normal config
    cfg_normal = BacktestConfig(
        symbol="EURUSD", ltf="1h", htf="1D",
        date_from=datetime(2024, 7, 1),
        date_to  =datetime(2024, 12, 31),
        account_size=100_000, risk_pct=1.0,
    )
    engine2 = BacktestEngine(cfg_normal)
    result2 = engine2.run(ltf, htf)
    subsection(f"Engine run (NORMAL config): {len(result2.trades)} trades")
    if result2.trades:
        wins2 = sum(1 for t in result2.trades if (t.pnl_usd or 0) > 0)
        print(f"    Win rate: {wins2/len(result2.trades)*100:.1f}%")


# ── Strategy 3: CONTINUATION ──────────────────────────────────────────────────

def diag_continuation(ltf_df: pd.DataFrame, htf_df: pd.DataFrame):
    section("CONTINUATION STRATEGY DIAGNOSIS")

    from data.data_processor import add_session_labels, add_candle_metadata
    from strategy_engine.continuation.indicators import add_all_indicators
    from strategy_engine.continuation.signals import (
        ContinuationConfig, generate_continuation_signal
    )
    from strategy_engine.continuation.trend import detect_trend
    from strategy_engine.continuation.pullback import detect_pullback
    from smc_engine.sessions import get_session

    ema_periods = (20, 50, 200)
    print("\n  Preparing data (adding indicators)...")
    ltf = add_all_indicators(
        add_session_labels(add_candle_metadata(ltf_df.copy())),
        ema_periods=ema_periods, rsi_period=14,
    )
    htf = add_all_indicators(add_candle_metadata(htf_df.copy()),
                              ema_periods=ema_periods, rsi_period=14)

    print(f"  'adx' in ltf.columns: {'adx' in ltf.columns}")

    # ── Loose config ─────────────────────────────────────────────────────────
    cfg_loose = ContinuationConfig(
        symbol="EURUSD", ltf="1h", htf="1D",
        date_from=datetime(2024, 7, 1),
        date_to  =datetime(2024, 12, 31),
        account_size=100_000, risk_pct=1.0, point_value=1.0,
        ema_fast=20, ema_mid=50, ema_slow=200,
        min_adx=0.0, min_sustained_adx_candles=0,
        require_full_ltf_ema_alignment=False,
        rsi_long_min=0.0, rsi_long_max=100.0,
        rsi_short_min=0.0, rsi_short_max=100.0,
        rsi_overbought=100.0, rsi_oversold=0.0,
        require_macd_confirmation=False,
        volume_spike_mult=0.0,
        ema_touch_tolerance=0.05,   # very wide — 5%
        fib_touch_tolerance=0.05,
        swing_lookback=100, pullback_candles=15,
        min_rr=0.0, min_confluence_score=0.0, tp_swing_lookback=30,
        session_filter=["LONDON", "NY_OPEN", "NY_PM", "ASIA", "PRE_MARKET", "LC_CLOSE"],
        max_trades_per_day=999, max_trade_candles=0, htf_lookback=100,
        use_signal_gates=False,
    )

    total = len(ltf)
    min_req = 220  # need ema_slow=200 to stabilise

    counters = dict(
        iterated=0,
        htf_trend_bullbear=0,
        ltf_trend_aligned=0,
        pullback_found=0,
        signal_generated=0,
    )
    first_signals = []

    for i in range(min_req, total):
        ts     = ltf.index[i]
        candle = ltf.iloc[i]
        session, session_priority = get_session(ts)
        counters["iterated"] += 1

        ltf_win = ltf.iloc[max(0, i - 300):i + 1]
        htf_win = htf[htf.index < ts].iloc[-100:]

        if len(htf_win) < 10:
            continue

        # Check HTF trend
        try:
            htf_trend = detect_trend(htf_win)
        except Exception:
            continue
        if htf_trend.direction in ("BULLISH", "BEARISH"):
            counters["htf_trend_bullbear"] += 1
        else:
            continue

        # Check LTF trend aligned with HTF
        try:
            ltf_trend = detect_trend(ltf_win)
        except Exception:
            continue
        if ltf_trend.direction == htf_trend.direction:
            counters["ltf_trend_aligned"] += 1
        else:
            continue

        # Check pullback
        try:
            pullback = detect_pullback(ltf_win, htf_trend.direction,
                                       ema_touch_tolerance=0.05,
                                       fib_touch_tolerance=0.05,
                                       swing_lookback=100)
        except Exception:
            continue
        if pullback is not None:
            counters["pullback_found"] += 1
        else:
            continue

        # Full signal (loose)
        sig = generate_continuation_signal(
            ltf_window=ltf_win, htf_window=htf_win, config=cfg_loose,
            current_price=float(candle["close"]),
            session=session, session_priority=session_priority,
        )
        if sig is not None:
            counters["signal_generated"] += 1
            if len(first_signals) < 5:
                first_signals.append({
                    "ts": ts, "dir": sig.direction,
                    "entry": sig.entry_price, "rr": sig.rr_ratio,
                    "score": sig.confluence_score,
                    "confluences": sig.active_confluences,
                    "pullback_level": pullback.level,
                })

    subsection("LOOSE config results")
    print(f"    Candles iterated:            {counters['iterated']}")
    print(f"    HTF trend bullish/bearish:   {counters['htf_trend_bullbear']}")
    print(f"    LTF trend aligned with HTF:  {counters['ltf_trend_aligned']}")
    print(f"    Pullback detected:           {counters['pullback_found']}")
    print(f"    Signals generated:           {counters['signal_generated']}")

    if first_signals:
        subsection("First 5 signals (loose)")
        for s in first_signals:
            print(f"    {s['ts']} | {s['dir']:5s} | entry={s['entry']:.5f} | "
                  f"RR={s['rr']:.2f} | score={s['score']:.0f} | "
                  f"pullback={s['pullback_level']} | {s['confluences']}")
    else:
        print("    !! NO signals even with loose config !!")

    # Run engine with loose config
    from backtest.continuation_engine import ContinuationBacktestEngine
    engine = ContinuationBacktestEngine(cfg_loose)
    result = engine.run(ltf, htf)
    subsection(f"Engine (loose): {len(result.trades)} trades")

    # Run engine with normal config
    cfg_normal = ContinuationConfig(
        symbol="EURUSD", ltf="1h", htf="1D",
        date_from=datetime(2024, 7, 1),
        date_to  =datetime(2024, 12, 31),
        account_size=100_000, risk_pct=1.0, point_value=1.0,
    )
    engine2 = ContinuationBacktestEngine(cfg_normal)
    result2 = engine2.run(ltf, htf)
    subsection(f"Engine (NORMAL): {len(result2.trades)} trades")


# ── Strategy 4: SUPPLY & DEMAND ───────────────────────────────────────────────

def diag_supply_demand(ltf_df: pd.DataFrame, htf_df: pd.DataFrame):
    section("SUPPLY & DEMAND STRATEGY DIAGNOSIS")

    from data.data_processor import add_session_labels, add_candle_metadata
    from strategy_engine.supply_demand.signals import (
        SupplyDemandConfig, generate_supply_demand_signal
    )
    from strategy_engine.supply_demand.zones import detect_zones, get_zone_at_price, _calc_atr
    from smc_engine.sessions import get_session

    print("\n  Preparing data...")
    ltf = add_session_labels(add_candle_metadata(ltf_df.copy()))
    htf = add_candle_metadata(htf_df.copy())

    # ── Loose config ─────────────────────────────────────────────────────────
    cfg_loose = SupplyDemandConfig(
        symbol="EURUSD", ltf="1h", htf="1D",
        date_from=datetime(2024, 7, 1),
        date_to  =datetime(2024, 12, 31),
        account_size=100_000, risk_pct=1.0, point_value=1.0,
        min_base_candles=1, max_base_candles=5,
        min_move_atr_mult=0.5,          # very loose
        max_base_body_atr_mult=2.0,     # very loose
        zone_tolerance_atr_mult=2.0,    # very wide tolerance
        atr_period=14,
        sl_buffer_atr_mult=0.25,
        min_confluence_score=0.0,       # disabled
        session_filter=["LONDON", "NY_OPEN", "NY_PM", "ASIA", "PRE_MARKET", "LC_CLOSE"],
        be_trigger_r=1.5, trail_trigger_r=2.5,
        use_signal_gates=False,
        zone_lookback=200, htf_lookback=60, max_trade_candles=0,
    )

    total = len(ltf)
    min_req = 30

    counters = dict(
        iterated=0,
        zones_found_any=0,
        zone_at_price=0,
        fresh_zone=0,
        signal_generated=0,
    )
    first_signals = []
    zone_counts_per_candle = []

    for i in range(min_req, min(total, min_req + 500)):  # sample first 500 candles
        ts     = ltf.index[i]
        candle = ltf.iloc[i]
        session, session_priority = get_session(ts)
        counters["iterated"] += 1

        ltf_win = ltf.iloc[max(0, i - 200):i + 1]
        htf_win = htf[htf.index < ts].iloc[-60:]

        if len(htf_win) < 5:
            continue

        # Zone detection
        zones = detect_zones(ltf_win, min_base_candles=1, max_base_candles=5,
                             min_move_atr_mult=0.5, max_base_body_atr_mult=2.0,
                             atr_period=14)
        zone_counts_per_candle.append(len(zones))
        if zones:
            counters["zones_found_any"] += 1

        atr_s  = _calc_atr(ltf_win, 14)
        curr_atr = float(atr_s.iloc[-1]) if len(atr_s) > 0 else 0.0001
        price = float(candle["close"])

        zone = get_zone_at_price(zones, price, curr_atr, 2.0)
        if zone is not None:
            counters["zone_at_price"] += 1
            if zone.is_fresh:
                counters["fresh_zone"] += 1

        sig = generate_supply_demand_signal(
            ltf_window=ltf_win, htf_window=htf_win, config=cfg_loose,
            current_price=price, session=session, session_priority=session_priority,
        )
        if sig is not None:
            counters["signal_generated"] += 1
            if len(first_signals) < 5:
                first_signals.append({
                    "ts": ts, "dir": sig.direction,
                    "entry": sig.entry_price, "rr": sig.rr_ratio,
                    "score": sig.confluence_score,
                    "confluences": sig.active_confluences,
                    "fresh": sig.zone_is_fresh,
                })

    avg_zones = np.mean(zone_counts_per_candle) if zone_counts_per_candle else 0
    subsection("LOOSE config results (first 500 candles sampled)")
    print(f"    Candles iterated:          {counters['iterated']}")
    print(f"    Avg zones per candle:      {avg_zones:.1f}")
    print(f"    Candles with any zone:     {counters['zones_found_any']}")
    print(f"    Zone at current price:     {counters['zone_at_price']}")
    print(f"    Fresh zone at price:       {counters['fresh_zone']}")
    print(f"    Signals generated:         {counters['signal_generated']}")

    if first_signals:
        subsection("First 5 signals (loose)")
        for s in first_signals:
            print(f"    {s['ts']} | {s['dir']:5s} | entry={s['entry']:.5f} | "
                  f"RR={s['rr']:.2f} | score={s['score']:.0f} | "
                  f"fresh={s['fresh']} | {s['confluences']}")
    else:
        print("    !! NO signals — signal function returning None for all candles !!")

    # Run engine with loose config
    from backtest.supply_demand_engine import SupplyDemandBacktestEngine
    engine = SupplyDemandBacktestEngine(cfg_loose)
    result = engine.run(ltf, htf)
    subsection(f"Engine (loose): {len(result.trades)} trades")

    # Normal config
    cfg_normal = SupplyDemandConfig(
        symbol="EURUSD", ltf="1h", htf="1D",
        date_from=datetime(2024, 7, 1),
        date_to  =datetime(2024, 12, 31),
        account_size=100_000, risk_pct=1.0,
    )
    engine2 = SupplyDemandBacktestEngine(cfg_normal)
    result2 = engine2.run(ltf, htf)
    subsection(f"Engine (NORMAL): {len(result2.trades)} trades")


# ── Strategy 5: NEWS ──────────────────────────────────────────────────────────

def diag_news(ltf_df: pd.DataFrame, htf_df: pd.DataFrame):
    section("NEWS STRATEGY DIAGNOSIS")

    from data.data_processor import add_session_labels, add_candle_metadata
    from strategy_engine.news.signals import NewsConfig, generate_news_signal
    from strategy_engine.news.events import NewsEvent, compute_surprise, ALL_HIGH_IMPACT_EVENTS
    from backtest.news_engine import NewsBacktestEngine

    print("\n  Preparing data...")
    ltf = add_session_labels(add_candle_metadata(ltf_df.copy()))
    htf = add_candle_metadata(htf_df.copy())

    # ── Print available events in test period ────────────────────────────────
    test_start = datetime(2024, 7, 1)
    test_end   = datetime(2024, 12, 31)

    subsection("HIGH impact events in ALL_HIGH_IMPACT_EVENTS (2024-07-01 → 2024-12-31)")
    period_events = [
        e for e in ALL_HIGH_IMPACT_EVENTS
        if test_start <= e.timestamp <= test_end
    ]
    print(f"    Total events in period: {len(period_events)}")
    for e in period_events[:20]:
        surprise = compute_surprise(e)
        surprise_str = f"{surprise*100:.1f}%" if surprise is not None else "N/A (no actual/forecast)"
        print(f"    {e.timestamp.strftime('%Y-%m-%d %H:%M')} | {e.event_name} | "
              f"actual={e.actual} forecast={e.forecast} | surprise={surprise_str}")
    if len(period_events) > 20:
        print(f"    ... and {len(period_events)-20} more")

    if len(period_events) == 0:
        print("    !! NO EVENTS in test period — this is why there are no trades !!")
        print("    Check ALL_HIGH_IMPACT_EVENTS date ranges in strategy_engine/news/events.py")

    # ── Loose config ─────────────────────────────────────────────────────────
    cfg_loose = NewsConfig(
        symbol="EURUSD", ltf="1h", htf="1D",
        date_from=datetime(2024, 7, 1),
        date_to  =datetime(2024, 12, 31),
        account_size=100_000, risk_pct=1.0,
        post_news_entry_candle=1,
        post_news_window_candles=24,   # wider window
        min_reaction_atr_mult=0.0,     # disabled
        atr_period=14,
        require_retest=False,
        retest_tolerance_atr_mult=2.0,
        sl_buffer_atr_mult=0.25,
        min_confluence_score=0.0,      # disabled
        session_filter=["NY_OPEN", "LONDON", "NY_PM", "PRE_MARKET", "ASIA", "LC_CLOSE"],
        be_trigger_r=1.5, trail_trigger_r=2.5,
        news_events=period_events,
        ltf_lookback=200, htf_lookback=60, max_trade_candles=0,
        use_signal_gates=False,
        min_deviation_pct=0.0,          # disabled
    )

    engine = NewsBacktestEngine(cfg_loose)
    result = engine.run(ltf, htf)
    subsection(f"Engine (loose config, events supplied): {len(result.trades)} trades")

    # Normal config
    cfg_normal = NewsConfig(
        symbol="EURUSD", ltf="1h", htf="1D",
        date_from=datetime(2024, 7, 1),
        date_to  =datetime(2024, 12, 31),
        account_size=100_000, risk_pct=1.0,
        news_events=period_events,
    )
    engine2 = NewsBacktestEngine(cfg_normal)
    result2 = engine2.run(ltf, htf)
    subsection(f"Engine (NORMAL config, events supplied): {len(result2.trades)} trades")
    if result2.trades:
        wins = sum(1 for t in result2.trades if (t.pnl_usd or 0) > 0)
        print(f"    Win rate: {wins/len(result2.trades)*100:.1f}%")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print("\n" + SEP)
    print("  SMARTFLOW AI — PHASE 1 STRATEGY DIAGNOSTIC")
    print(f"  Period: 2024-07-01 → 2024-12-31 | Symbol: EURUSD H1")
    print(SEP)

    # ── Load data once ────────────────────────────────────────────────────────
    print("\n[DATA LOADING]")
    ltf_df = load_eurusd_h1(start="2024-07-01", end="2024-12-31")
    htf_df = load_eurusd_d1(start="2022-01-01", end="2024-12-31")  # extra HTF history
    print(f"  HTF daily candles: {len(htf_df)}")

    # ── Run diagnostics ───────────────────────────────────────────────────────
    try:
        diag_breakout(ltf_df, htf_df)
    except Exception as e:
        print(f"  !! BREAKOUT DIAG ERROR: {e}")
        import traceback; traceback.print_exc()

    try:
        diag_smc(ltf_df, htf_df)
    except Exception as e:
        print(f"  !! SMC DIAG ERROR: {e}")
        import traceback; traceback.print_exc()

    try:
        diag_continuation(ltf_df, htf_df)
    except Exception as e:
        print(f"  !! CONTINUATION DIAG ERROR: {e}")
        import traceback; traceback.print_exc()

    try:
        diag_supply_demand(ltf_df, htf_df)
    except Exception as e:
        print(f"  !! SUPPLY_DEMAND DIAG ERROR: {e}")
        import traceback; traceback.print_exc()

    try:
        diag_news(ltf_df, htf_df)
    except Exception as e:
        print(f"  !! NEWS DIAG ERROR: {e}")
        import traceback; traceback.print_exc()

    print(f"\n{SEP}\n  DIAGNOSTIC COMPLETE\n{SEP}\n")


if __name__ == "__main__":
    main()
