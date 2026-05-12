"""
Signal generation for the Breakout strategy.

generate_breakout_signal() is the SINGLE source of truth called by both:
  - BreakoutBacktestEngine (candle-by-candle historical simulation)
  - Live scanner (on each new candle close)

Zero lookahead: the function only reads data in ltf_window and htf_window
up to and including the current candle.

Strategy logic:
  1. Detect a consolidation range in the prior N candles
  2. Confirm the current candle breaks above/below that range
  3. Require HTF EMA alignment (optional)
  4. RSI and volume filters
  5. SL = opposite range boundary + ATR buffer
  6. TP1 = measured move (range height projected from broken level)
  7. Confluence scoring → minimum score required
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Literal, Optional, Tuple

import pandas as pd

from strategy_engine.continuation.indicators import add_all_indicators
from strategy_engine.continuation.trend import detect_trend
from strategy_engine.breakout.levels import (
    RangeResult, BreakoutCheck,
    detect_range, check_breakout, get_prev_session_levels,
)


# ── Config ────────────────────────────────────────────────────────────────────

@dataclass
class BreakoutConfig:
    """All parameters that control breakout signal generation and backtesting."""
    symbol: str   = "NQ1!"
    exchange: str = "CME_MINI"
    ltf: str      = "1h"
    htf: str      = "1D"
    date_from: Optional[datetime] = None
    date_to:   Optional[datetime] = None

    # Account
    account_size: float = 100_000.0
    risk_pct:     float = 1.0        # % of account risked per trade
    point_value:  float = 20.0       # USD per point (NQ=$20, ES=$50)

    # EMA periods (used by add_all_indicators)
    ema_fast: int = 20
    ema_slow: int = 200

    # Momentum
    rsi_period:    int   = 14
    rsi_overbought: float = 80.0     # block LONG entries above this (relaxed: strong breakouts naturally hit 70-78)
    rsi_oversold:   float = 20.0     # block SHORT entries below this

    # Range detection
    range_min_candles: int   = 6     # minimum candles to form a valid range
    range_max_candles: int   = 50    # maximum lookback for range
    range_atr_mult:    float = 4.0   # range height must be ≤ ATR × this
    min_range_atr_mult: float = 0.0  # range height must be ≥ ATR × this (0 = disabled)

    # Breakout confirmation
    min_breakout_pct:   float = 0.0005  # close must be ≥ 0.05% beyond range boundary
    require_body_close: bool  = False   # require body (not just wick) to close beyond; off for Forex where wicks dominate
    require_volume_spike: bool = False  # require volume spike (off by default — volume=0 on Forex)
    volume_spike_mult:  float = 2.0    # volume > volume_sma × this → spike
    body_spike_mult:    float = 0.5    # body > ATR × this → proxy for volume spike when vol=0

    # Retest entry (wait for price to return and confirm the broken level as S/R)
    require_retest: bool = False        # enter on breakout close — retest often never comes in NQ trends
    retest_candle_timeout: int = 20     # candles to wait for retest before cancelling
    retest_fallback_mult:  float = 1.5  # if price moves > this × range_height without retest: enter

    # HTF alignment
    require_htf_alignment: bool = True

    # Signal quality
    min_rr:               float = 1.5
    min_confluence_score: float = 25.0  # BOS(15)+RSI_zone(10)=25; BOS(15)+PRIME_SESSION(10)=25

    # Trade management (mirrors SMC / Continuation engine)
    be_trigger_r:    float = 1.5   # move SL to BE at 1.5R
    trail_trigger_r: float = 3.0

    # Signal gate system
    use_signal_gates: bool = True

    # Backtest
    session_filter:      List[str] = field(
        default_factory=lambda: ["LONDON", "NY_OPEN", "NY_PM", "PRE_MARKET"]
    )
    max_trades_per_day:  int = 4    # allow London + PRE_MARKET + NY_OPEN + NY_PM (one per session)
    max_trade_candles:   int = 200  # force-close after 200 candles
    htf_lookback:        int = 100
    volume_sma_period:   int = 20


# ── Signal dataclass ──────────────────────────────────────────────────────────

@dataclass
class BreakoutSignal:
    signal_id: str
    strategy:  str      = "BREAKOUT"
    timestamp: datetime = field(default_factory=datetime.utcnow)
    direction: str      = "LONG"

    # Trade levels
    entry_price:   float         = 0.0
    stop_loss:     float         = 0.0
    take_profit_1: float         = 0.0
    take_profit_2: Optional[float] = None
    rr_ratio:      float         = 0.0

    # Range info
    range_high:    float = 0.0
    range_low:     float = 0.0
    range_height:  float = 0.0
    range_candles: int   = 0
    broken_level:  float = 0.0
    breakout_pct:  float = 0.0   # % beyond broken level

    # Indicators at signal
    rsi:           float = 0.0
    atr:           float = 0.0
    ema_fast:      float = 0.0
    ema_slow:      float = 0.0
    htf_direction: str   = "NEUTRAL"

    # Filters
    body_close:     bool  = False
    volume_spike:   bool  = False
    htf_aligned:    bool  = False

    # Confluence
    active_confluences: List[str] = field(default_factory=list)
    confluence_score:   float     = 0.0

    # Position sizing
    contracts:       float = 0.0
    risk_amount_usd: float = 0.0

    # Context
    session:          str = ""
    session_priority: int = 0

    def to_dict(self) -> dict:
        return {
            "signal_id":      self.signal_id,
            "strategy":       self.strategy,
            "timestamp":      self.timestamp.isoformat() if self.timestamp else None,
            "direction":      self.direction,
            "entry_price":    self.entry_price,
            "stop_loss":      self.stop_loss,
            "take_profit_1":  self.take_profit_1,
            "take_profit_2":  self.take_profit_2,
            "rr_ratio":       self.rr_ratio,
            "range_high":     self.range_high,
            "range_low":      self.range_low,
            "range_height":   self.range_height,
            "range_candles":  self.range_candles,
            "broken_level":   self.broken_level,
            "breakout_pct":   self.breakout_pct,
            "rsi":            self.rsi,
            "body_close":     self.body_close,
            "volume_spike":   self.volume_spike,
            "htf_aligned":    self.htf_aligned,
            "confluence_score": self.confluence_score,
            "active_confluences": self.active_confluences,
            "contracts":      self.contracts,
            "session":        self.session,
        }


# ── Main signal function ──────────────────────────────────────────────────────

def generate_breakout_signal(
    ltf_window: pd.DataFrame,
    htf_window: pd.DataFrame,
    config: BreakoutConfig,
    current_price: float,
    session: str,
    session_priority: int,
) -> Optional[BreakoutSignal]:
    """
    Generate a breakout signal for the current candle (ltf_window.iloc[-1]).

    Two detection paths (tried in order):
      1. Range consolidation breakout — tight ATR-relative range then candle closes beyond it
      2. BOS (Break of Structure) — previous session high/low used as key level

    Both DataFrames must already have all indicator columns added via
    strategy_engine.continuation.indicators.add_all_indicators().
    """
    # ── Guard: minimum data ──────────────────────────────────────────────────
    min_required = max(config.ema_slow, config.range_max_candles) + 10
    if len(ltf_window) < min_required or len(htf_window) < 5:
        return None

    current = ltf_window.iloc[-1]

    # ── Path 1: Consolidation range breakout ─────────────────────────────────
    range_result = detect_range(
        ltf_window,
        min_candles         = config.range_min_candles,
        max_candles         = config.range_max_candles,
        atr_mult            = config.range_atr_mult,
        min_range_atr_mult  = config.min_range_atr_mult,
    )
    breakout = None
    if range_result and range_result.is_tight:
        breakout = check_breakout(
            ltf_window,
            range_result,
            min_breakout_pct  = config.min_breakout_pct,
            volume_spike_mult = config.volume_spike_mult,
        )
        if breakout and config.require_body_close and not breakout.body_close:
            breakout = None

    # ── Path 2: BOS — break of previous session high/low ─────────────────────
    bos_direction:     Optional[str]   = None
    bos_broken_level:  float           = 0.0
    bos_sl:            float           = 0.0
    bos_range_height:  float           = 0.0

    if breakout is None:
        prev_high, prev_low = get_prev_session_levels(ltf_window)
        if prev_high is not None and prev_low is not None:
            close_px   = float(current["close"])
            atr_val    = float(current.get("atr", float(current["high"]) - float(current["low"])))
            atr_val    = max(atr_val, 1.0)
            prev_range = prev_high - prev_low
            if prev_range > 0 and prev_range <= atr_val * 5.0:  # skip if prev session was a crash/spike day
                min_brk = prev_high * config.min_breakout_pct
                buf     = atr_val * 0.25
                if close_px > prev_high + min_brk:
                    bos_direction    = "LONG"
                    bos_broken_level = prev_high
                    bos_sl           = prev_high - atr_val * 0.5   # tight SL just below broken level
                    bos_range_height = prev_range
                elif close_px < prev_low - min_brk:
                    bos_direction    = "SHORT"
                    bos_broken_level = prev_low
                    bos_sl           = prev_low + atr_val * 0.5    # tight SL just above broken level
                    bos_range_height = prev_range

    # ── Nothing detected ─────────────────────────────────────────────────────
    if breakout is None and bos_direction is None:
        return None

    # ── Determine direction and entry mode ────────────────────────────────────
    using_bos = breakout is None
    direction = bos_direction if using_bos else breakout.direction  # type: ignore[assignment]

    # Optional: require volume spike (range path only)
    if not using_bos and config.require_volume_spike:
        vol     = float(current.get("volume", 0))
        vol_sma = float(current.get("volume_sma_20", 0))
        if vol_sma > 0 and not breakout.volume_spike:  # type: ignore[union-attr]
            return None
        elif vol_sma == 0 or vol == 0:
            body    = abs(float(current["close"]) - float(current["open"]))
            atr_b   = float(current.get("atr", float(current["high"]) - float(current["low"])))
            if atr_b > 0 and body < atr_b * config.body_spike_mult:
                return None

    # ── HTF trend alignment ───────────────────────────────────────────────────
    htf_trend   = detect_trend(htf_window)
    htf_aligned = htf_trend.direction == direction
    if config.require_htf_alignment:
        if htf_trend.direction == "NEUTRAL":
            if direction == "LONG"  and not htf_trend.price_above_ema_50:
                return None
            if direction == "SHORT" and htf_trend.price_above_ema_50:
                return None
        elif htf_trend.direction != direction:
            return None


    # ── RSI filter ────────────────────────────────────────────────────────────
    rsi = float(current.get("rsi", 50.0))
    if direction == "LONG"  and rsi >= config.rsi_overbought:
        return None
    if direction == "SHORT" and rsi <= config.rsi_oversold:
        return None

    # ── Trade levels ──────────────────────────────────────────────────────────
    # Honest entry: use candle close (no lookahead — signal fires at close)
    entry_price = float(current["close"])

    if using_bos:
        atr        = float(current.get("atr", bos_range_height * 0.1)) or bos_range_height * 0.1
        sl         = bos_sl
        ref_range  = bos_range_height
        broken_lvl = bos_broken_level
        body_close = abs(float(current["close"]) - float(current["open"])) > atr * 0.3
        vol_spike  = False
    else:
        atr        = range_result.atr_at_range  # type: ignore[union-attr]
        buffer     = atr * 0.50                 # 0.5*ATR SL buffer
        ref_range  = range_result.range_height  # type: ignore[union-attr]
        broken_lvl = breakout.broken_level      # type: ignore[union-attr]
        body_close = breakout.body_close        # type: ignore[union-attr]
        vol_spike  = breakout.volume_spike      # type: ignore[union-attr]
        if direction == "LONG":
            sl = range_result.range_low - buffer    # type: ignore[union-attr]
        else:
            sl = range_result.range_high + buffer   # type: ignore[union-attr]

    if direction == "LONG" and sl >= entry_price:
        return None
    if direction == "SHORT" and sl <= entry_price:
        return None

    risk_points = abs(entry_price - sl)
    atr_check   = atr if atr > 0 else risk_points
    if risk_points < atr_check * 0.05:
        return None

    # ── Take profits — R-multiple targets based on config.min_rr ────────────
    tp1_mult = max(config.min_rr, 1.5)          # TP1 = at least min_rr
    tp2_mult = tp1_mult * 2.0                    # TP2 = 2x TP1
    if direction == "LONG":
        tp1 = entry_price + risk_points * tp1_mult
        tp2 = entry_price + risk_points * tp2_mult
    else:
        tp1 = entry_price - risk_points * tp1_mult
        tp2 = entry_price - risk_points * tp2_mult

    rr = abs(tp1 - entry_price) / risk_points

    # ── Confluence scoring ────────────────────────────────────────────────────
    dummy_range = RangeResult(
        range_high   = (entry_price + ref_range if direction == "LONG" else entry_price),
        range_low    = (entry_price if direction == "LONG" else entry_price - ref_range),
        range_height = ref_range,
        range_candles= 0,
        range_midpoint= entry_price,
        atr_at_range  = atr,
        is_tight      = not using_bos,  # BOS is not a "tight range"
    )
    dummy_bo = BreakoutCheck(
        is_breakout  = True,
        direction    = direction,  # type: ignore[arg-type]
        broken_level = broken_lvl,
        breakout_pct = abs(entry_price - broken_lvl) / max(broken_lvl, 1e-6),
        body_close   = body_close,
        volume_spike = vol_spike,
    )

    confluences, score = _score_confluences(
        direction, htf_trend, htf_aligned, dummy_range, dummy_bo, rsi, current, config,
    )
    # BOS signals get a baseline +15 for structural clarity
    if using_bos:
        score += 15.0
        confluences.append("BOS_SESSION_LEVEL")

    if score < config.min_confluence_score:
        return None

    # ── Position sizing ───────────────────────────────────────────────────────
    risk_usd  = config.account_size * (config.risk_pct / 100)
    contracts = risk_usd / (risk_points * config.point_value)

    ema_fast_val = float(current.get(f"ema_{config.ema_fast}", entry_price))
    ema_slow_val = float(current.get(f"ema_{config.ema_slow}", entry_price))

    return BreakoutSignal(
        signal_id     = str(uuid.uuid4()),
        direction     = direction,
        entry_price   = round(entry_price, 4),
        stop_loss     = round(sl,          4),
        take_profit_1 = round(tp1,         4),
        take_profit_2 = round(tp2,         4),
        rr_ratio      = round(rr,          2),
        range_high    = round(dummy_range.range_high,   4),
        range_low     = round(dummy_range.range_low,    4),
        range_height  = round(ref_range,               4),
        range_candles = dummy_range.range_candles,
        broken_level  = round(broken_lvl,              4),
        breakout_pct  = round(dummy_bo.breakout_pct * 100, 3),
        rsi           = round(rsi,        1),
        atr           = round(atr,        4),
        ema_fast      = round(ema_fast_val, 4),
        ema_slow      = round(ema_slow_val, 4),
        htf_direction = htf_trend.direction,
        body_close    = body_close,
        volume_spike  = vol_spike,
        htf_aligned   = htf_aligned,
        active_confluences = confluences,
        confluence_score   = round(min(score, 100.0), 1),
        contracts          = round(contracts, 2),
        risk_amount_usd    = round(risk_usd,  2),
        session            = session,
        session_priority   = session_priority,
    )


# ── Confluence scoring ────────────────────────────────────────────────────────

def _score_confluences(
    direction: str,
    htf_trend,
    htf_aligned: bool,
    range_result: RangeResult,
    breakout: BreakoutCheck,
    rsi: float,
    current,
    config: BreakoutConfig,
) -> Tuple[List[str], float]:
    """
    Score confluences 0–100.

    Points:
      25 — HTF EMA alignment (direction matches HTF trend)
      20 — Volume spike on breakout candle
      15 — Tight range (range_height ≤ ATR × 1.0 — very clean consolidation)
      15 — Body close beyond broken level (clean close, not wick)
      10 — Strong breakout (>0.5% beyond level)
      10 — RSI in the right zone (40–70 for LONG, 30–60 for SHORT)
       5 — HTF fully aligned (all EMAs stacked)
    """
    confluences: List[str] = []
    score = 0.0

    # HTF alignment
    if htf_aligned:
        confluences.append("HTF_ALIGNED")
        score += 25
        if htf_trend.is_fully_aligned:
            confluences.append("HTF_FULLY_ALIGNED")
            score += 5

    # Volume spike
    if breakout.volume_spike:
        confluences.append("VOLUME_SPIKE")
        score += 20

    # Range quality — tiered by compactness
    atr = range_result.atr_at_range
    if atr > 0 and range_result.range_height <= atr * 1.0:
        confluences.append("TIGHT_RANGE")
        score += 15
    elif atr > 0 and range_result.range_height <= atr * 1.5:
        confluences.append("MODERATE_RANGE")
        score += 8
    elif atr > 0 and range_result.range_height <= atr * 4.0:
        # Valid consolidation even if wide (common for Forex H1) — partial credit
        confluences.append("WIDE_RANGE")
        score += 5

    # Body close
    if breakout.body_close:
        confluences.append("BODY_CLOSE_BEYOND_LEVEL")
        score += 15

    # Strong breakout (>0.5% beyond level)
    if breakout.breakout_pct >= 0.005:
        confluences.append("STRONG_BREAKOUT")
        score += 10

    # RSI zone
    if direction == "LONG"  and 40 <= rsi <= 70:
        confluences.append("RSI_LONG_ZONE")
        score += 10
    elif direction == "SHORT" and 30 <= rsi <= 60:
        confluences.append("RSI_SHORT_ZONE")
        score += 10

    return confluences, min(score, 100.0)
