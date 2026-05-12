"""
Signal generation for the Trade Continuation strategy.

generate_continuation_signal() is the SINGLE source of truth called by both:
  - ContinuationBacktestEngine (candle-by-candle historical simulation)
  - Live scanner (on each new candle close)

Zero lookahead: the function only reads data in ltf_window and htf_window
up to and including the current candle.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field, replace as dc_replace
from datetime import datetime
from typing import List, Literal, Optional

import pandas as pd

from strategy_engine.continuation.trend import TrendResult, detect_trend
from strategy_engine.continuation.pullback import (
    PullbackResult, detect_pullback, PullbackLevel, ReversalPattern,
)


# ── Config ────────────────────────────────────────────────────────────────────

@dataclass
class ContinuationConfig:
    """All parameters that control signal generation and backtesting."""
    symbol: str = "NQ1!"
    exchange: str = "CME_MINI"
    ltf: str = "1h"
    htf: str = "1D"
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None

    # Account
    account_size: float = 100_000.0
    risk_pct: float = 1.0           # % of account risked per trade
    point_value: float = 20.0       # USD per point (NQ = $20, ES = $50)

    # EMA periods
    ema_fast: int = 20
    ema_mid: int = 50
    ema_slow: int = 200

    # ADX trend-strength filter
    min_adx: float = 0.0                # disabled — trend captured by EMA stack and pullback detection
    min_sustained_adx_candles: int = 0  # ADX must be > min_adx for last N candles (0 = disabled)

    # Require full EMA stack on LTF (EMA20 > EMA50 > EMA200) as hard gate
    require_full_ltf_ema_alignment: bool = False

    # Require HTF to have a clear direction (not NEUTRAL) — prevents LTF-driven signals
    # against the macro trend when HTF is choppy
    require_htf_trend: bool = False

    # Momentum filters
    rsi_period: int = 14
    rsi_long_min: float = 25.0      # RSI floor for LONG entry (lowered: allow deeper oversold bounce)
    rsi_long_max: float = 72.0      # RSI ceiling for LONG entry
    rsi_short_min: float = 28.0     # RSI floor for SHORT entry
    rsi_short_max: float = 75.0     # RSI ceiling for SHORT entry (raised: allow overbought pullbacks)
    rsi_overbought: float = 80.0    # Hard block — never enter LONG above this
    rsi_oversold: float = 20.0      # Hard block — never enter SHORT below this
    require_macd_confirmation: bool = False  # MACD rises during SHORT pullback bounces — would block valid entries

    # Volume
    volume_sma_period: int = 20
    volume_spike_mult: float = 1.30  # volume spike threshold at entry (bonus, not required)

    # Pullback detection
    ema_touch_tolerance: float = 0.008   # ±0.8% of EMA price (~160pts at NQ 20k — ~3× ATR)
    fib_touch_tolerance: float = 0.005   # ±0.5% of price (~100pts at NQ 20k)
    swing_lookback: int = 100            # candles to find swing high/low for Fibonacci
    pullback_candles: int = 15           # candles back for SL placement (15 = 75 min on 5m)

    # Signal quality
    min_rr: float = 1.5
    min_confluence_score: float = 40.0  # lowered: allow more signals through; quality via HTF+structure
    tp_swing_lookback: int = 30         # candles to look for next swing high/low (TP1)

    # Backtest
    session_filter: List[str] = field(
        default_factory=lambda: ["LONDON", "NY_OPEN", "NY_PM"]
    )
    max_trades_per_day: int = 2          # allow up to 2 quality setups per day
    max_trade_candles:  int = 0          # disabled — let trades resolve naturally (WIN/LOSS/BE only)
    htf_lookback: int = 100             # HTF candles to include for trend detection

    # Trailing stop / breakeven (mirrors SMC engine)
    be_trigger_r: float = 2.0           # R multiple at which SL moves to breakeven (> min_rr so TP1 fires first)
    trail_trigger_r: float = 3.0        # R multiple at which SL trails to +1R

    # Signal gate system
    use_signal_gates: bool = True


# ── Signal dataclass ──────────────────────────────────────────────────────────

@dataclass
class ContinuationSignal:
    signal_id: str
    strategy: str = "CONTINUATION"
    timestamp: datetime = field(default_factory=datetime.utcnow)
    direction: str = "LONG"

    # Trade levels
    entry_price: float = 0.0
    stop_loss: float = 0.0
    take_profit_1: float = 0.0
    take_profit_2: Optional[float] = None
    rr_ratio: float = 0.0

    # Indicators at signal time
    ema_20: float = 0.0
    ema_50: float = 0.0
    ema_200: float = 0.0
    rsi: float = 0.0
    macd_hist: float = 0.0
    stoch_k: float = 0.0

    # Trend quality
    ltf_trend_strength: float = 0.0
    htf_trend_strength: float = 0.0
    ltf_is_fully_aligned: bool = False
    htf_is_fully_aligned: bool = False

    # Pullback
    pullback_level: PullbackLevel = "NONE"
    pullback_depth_pct: float = 0.0
    reversal_pattern: ReversalPattern = "NONE"
    volume_declining_on_pullback: bool = False
    volume_spike_on_entry: bool = False

    # Confluences
    active_confluences: List[str] = field(default_factory=list)
    confluence_score: float = 0.0   # 0–100

    # Position sizing
    contracts: float = 0.0
    risk_amount_usd: float = 0.0

    # Context
    session: str = ""
    session_priority: str = ""

    def to_dict(self) -> dict:
        return {
            "signal_id": self.signal_id,
            "strategy": self.strategy,
            "timestamp": self.timestamp.isoformat(),
            "direction": self.direction,
            "entry_price": self.entry_price,
            "stop_loss": self.stop_loss,
            "take_profit_1": self.take_profit_1,
            "take_profit_2": self.take_profit_2,
            "rr_ratio": self.rr_ratio,
            "ema_20": self.ema_20,
            "ema_50": self.ema_50,
            "ema_200": self.ema_200,
            "rsi": self.rsi,
            "macd_hist": self.macd_hist,
            "stoch_k": self.stoch_k,
            "ltf_trend_strength": self.ltf_trend_strength,
            "htf_trend_strength": self.htf_trend_strength,
            "pullback_level": self.pullback_level,
            "pullback_depth_pct": self.pullback_depth_pct,
            "reversal_pattern": self.reversal_pattern,
            "volume_declining_on_pullback": self.volume_declining_on_pullback,
            "volume_spike_on_entry": self.volume_spike_on_entry,
            "active_confluences": self.active_confluences,
            "confluence_score": self.confluence_score,
            "contracts": self.contracts,
            "risk_amount_usd": self.risk_amount_usd,
            "session": self.session,
            "session_priority": self.session_priority,
        }


# ── Core signal function (called by BOTH backtest and live) ───────────────────

def generate_continuation_signal(
    ltf_window: pd.DataFrame,
    htf_window: pd.DataFrame,
    config: ContinuationConfig,
    current_price: float,
    session: str,
    session_priority: str,
) -> Optional[ContinuationSignal]:
    """
    Attempt to generate a Trade Continuation signal.

    Both DataFrames must already have all indicator columns added via
    strategy_engine.continuation.indicators.add_all_indicators().

    Returns None if any required condition fails.
    """
    # ── Guard: minimum data ───────────────────────────────────────────────────
    if len(ltf_window) < config.ema_slow + 10 or len(htf_window) < 10:
        return None

    current = ltf_window.iloc[-1]

    # ── 1. LTF trend ─────────────────────────────────────────────────────────
    ltf_trend = detect_trend(ltf_window)

    # ── 2. HTF trend (HTF takes precedence — allows pullbacks against LTF) ───
    htf_trend = detect_trend(htf_window)
    if htf_trend.direction == "NEUTRAL":
        if ltf_trend.direction == "NEUTRAL":
            return None
        # When HTF is NEUTRAL, use EMA_50 as a bias filter to avoid trading against macro trend.
        # Only allow LONG if HTF price is above EMA_50; only SHORT if below.
        if ltf_trend.direction == "LONG" and not htf_trend.price_above_ema_50:
            return None
        if ltf_trend.direction == "SHORT" and htf_trend.price_above_ema_50:
            return None
        direction = ltf_trend.direction
        trend_for_pullback = ltf_trend
    else:
        direction = htf_trend.direction
        # Build a merged trend object: LTF EMA values (for pullback detection)
        # but HTF direction (so detect_pullback looks for the right pattern).
        trend_for_pullback = dc_replace(ltf_trend, direction=direction)

    # ── 3a. HTF trend gate ───────────────────────────────────────────────────
    # Only trade when HTF has a clear direction — prevents LTF-driven signals against macro trend
    if config.require_htf_trend and htf_trend.direction == "NEUTRAL":
        return None

    # ── 3b. Full LTF EMA alignment hard gate ─────────────────────────────────
    if config.require_full_ltf_ema_alignment:
        if not (ltf_trend.is_fully_aligned and ltf_trend.direction == direction):
            return None

    # ── 3c. ADX trend-strength filter ────────────────────────────────────────
    if config.min_adx > 0:
        adx_val = float(current.get("adx", 0.0))
        if adx_val < config.min_adx:
            return None
        # Sustained ADX check: must be above threshold for last N candles
        if config.min_sustained_adx_candles > 0 and "adx" in ltf_window.columns:
            sustained_window = ltf_window["adx"].iloc[-config.min_sustained_adx_candles:]
            if len(sustained_window) >= config.min_sustained_adx_candles:
                if (sustained_window < config.min_adx).any():
                    return None

    # ── 3. Pullback detection ─────────────────────────────────────────────────
    pullback = detect_pullback(
        ltf_window,
        trend_for_pullback,
        ema_tolerance=config.ema_touch_tolerance,
        fib_tolerance=config.fib_touch_tolerance,
        swing_lookback=config.swing_lookback,
        pullback_window=config.pullback_candles,
    )
    if pullback is None or not pullback.is_valid:
        return None

    # ── 3c. Require recognised pullback level (Fib or EMA touch) ─────────────
    if pullback.level not in ("FIB_38", "FIB_50", "FIB_62", "EMA_20", "EMA_50"):
        return None
    # Additionally require EMA_20 or EMA_50 touch as primary confirmation
    # (Fib levels are valid but EMA touch provides stronger confluence)

    # ── 4. RSI filter ─────────────────────────────────────────────────────────
    rsi = float(current.get("rsi", 50.0))
    if direction == "LONG":
        if rsi >= config.rsi_overbought or rsi < 25.0:
            return None
        if not (config.rsi_long_min <= rsi <= config.rsi_long_max):
            return None
    else:
        if rsi <= config.rsi_oversold or rsi > 75.0:
            return None
        if not (config.rsi_short_min <= rsi <= config.rsi_short_max):
            return None

    # ── 5. MACD confirmation ──────────────────────────────────────────────────
    macd_hist     = float(current.get("macd_hist", 0.0))
    prev_macd_hist = float(ltf_window.iloc[-2].get("macd_hist", 0.0)) if len(ltf_window) > 1 else 0.0
    hist_rising = macd_hist > prev_macd_hist
    hist_falling = macd_hist < prev_macd_hist

    if config.require_macd_confirmation:
        if direction == "LONG"  and not (macd_hist > 0 or hist_rising):
            return None
        if direction == "SHORT" and not (macd_hist < 0 or hist_falling):
            return None

    # ── 6. Entry price ────────────────────────────────────────────────────────
    # Market entry at close of confirmation candle
    entry_price = float(current["close"])

    # ── 7. Stop loss ──────────────────────────────────────────────────────────
    sl = _calculate_stop_loss(ltf_window, direction, config.pullback_candles)
    if sl is None:
        return None
    risk_points = abs(entry_price - sl)
    _atr_cont = float(current.get("atr", 0)) or float((ltf_window["high"] - ltf_window["low"]).mean())
    # ATR-relative minimum — works for both Futures (large point values) and Forex (small)
    if _atr_cont > 0 and risk_points < _atr_cont * 0.05:
        return None

    # ── 8. Take profit ────────────────────────────────────────────────────────
    tp1 = _calculate_tp1(ltf_window, direction, entry_price, risk_points, config)
    tp2 = _calculate_tp2(htf_window, direction, entry_price, risk_points, config)

    rr = abs(tp1 - entry_price) / risk_points
    if rr < config.min_rr:
        return None

    # ── 9. Confluence scoring ─────────────────────────────────────────────────
    confluences, score = _score_confluences(
        direction, ltf_trend, htf_trend, pullback,
        rsi, macd_hist, hist_rising, hist_falling, current, config,
    )
    if score < config.min_confluence_score:
        return None

    # ── 10. Position sizing ───────────────────────────────────────────────────
    risk_usd   = config.account_size * (config.risk_pct / 100)
    contracts  = risk_usd / (risk_points * config.point_value)

    # ── Volume spike (bonus, not blocking) ────────────────────────────────────
    vol_sma = float(current.get("volume_sma_20", current["volume"]))
    volume_spike = float(current["volume"]) > config.volume_spike_mult * vol_sma

    stoch_k = float(current.get("stoch_k", 50.0))
    ema_20  = float(current.get("ema_20",  entry_price))
    ema_50  = float(current.get("ema_50",  entry_price))
    ema_200 = float(current.get("ema_200", entry_price))

    return ContinuationSignal(
        signal_id=str(uuid.uuid4()),
        direction=direction,
        entry_price=round(entry_price, 4),
        stop_loss=round(sl, 4),
        take_profit_1=round(tp1, 4),
        take_profit_2=round(tp2, 4) if tp2 is not None else None,
        rr_ratio=round(rr, 2),
        ema_20=round(ema_20, 4),
        ema_50=round(ema_50, 4),
        ema_200=round(ema_200, 4),
        rsi=round(rsi, 1),
        macd_hist=round(macd_hist, 6),
        stoch_k=round(stoch_k, 1),
        ltf_trend_strength=round(ltf_trend.strength, 1),
        htf_trend_strength=round(htf_trend.strength, 1),
        ltf_is_fully_aligned=ltf_trend.is_fully_aligned,
        htf_is_fully_aligned=htf_trend.is_fully_aligned,
        pullback_level=pullback.level,
        pullback_depth_pct=round(pullback.pullback_depth_pct * 100, 2),
        reversal_pattern=pullback.reversal_pattern,
        volume_declining_on_pullback=pullback.volume_declining,
        volume_spike_on_entry=volume_spike,
        active_confluences=confluences,
        confluence_score=round(score, 1),
        contracts=round(contracts, 2),
        risk_amount_usd=round(risk_usd, 2),
        session=session,
        session_priority=session_priority,
    )


# ── Trade level helpers ───────────────────────────────────────────────────────

def _calculate_stop_loss(
    df: pd.DataFrame,
    direction: str,
    pullback_candles: int,
) -> Optional[float]:
    """
    SL below the recent swing low (LONG) or above swing high (SHORT).
    Uses the most extreme price in the last pullback_candles candles,
    plus a 1-tick buffer (1 × ATR(14) × 0.05 to avoid noise).
    """
    window = df.iloc[-pullback_candles:]
    atr = float(df.iloc[-1].get("atr", 0)) or float((df["high"] - df["low"]).mean())
    buffer = atr * 0.10  # small buffer below swing extreme

    if direction == "LONG":
        swing_low = float(window["low"].min())
        sl = swing_low - buffer
        entry = float(df.iloc[-1]["close"])
        if sl >= entry:
            return None  # SL must be below entry
        return sl

    else:  # SHORT
        swing_high = float(window["high"].max())
        sl = swing_high + buffer
        entry = float(df.iloc[-1]["close"])
        if sl <= entry:
            return None
        return sl


def _calculate_tp1(
    df: pd.DataFrame,
    direction: str,
    entry_price: float,
    risk_points: float,
    config: ContinuationConfig,
) -> float:
    """
    TP1 = next swing high/low in the trend direction, at minimum config.min_rr.

    Looks for a swing extreme in the last tp_swing_lookback candles that
    satisfies minimum RR.  Falls back to entry ± min_rr × risk.
    """
    min_tp = (
        entry_price + risk_points * config.min_rr
        if direction == "LONG"
        else entry_price - risk_points * config.min_rr
    )

    window = df.tail(config.tp_swing_lookback)

    if direction == "LONG":
        # Nearest swing high above minimum TP (use min not max — more achievable target)
        candidates = window["high"][window["high"] > min_tp]
        if not candidates.empty:
            return float(candidates.min())
        return min_tp

    else:
        candidates = window["low"][window["low"] < min_tp]
        if not candidates.empty:
            return float(candidates.max())
        return min_tp


def _calculate_tp2(
    htf_window: pd.DataFrame,
    direction: str,
    entry_price: float,
    risk_points: float,
    config: ContinuationConfig,
) -> Optional[float]:
    """
    TP2 = next significant HTF swing level beyond TP1.
    Returns None if no suitable level is found.
    """
    min_tp2 = (
        entry_price + risk_points * config.min_rr * 1.5
        if direction == "LONG"
        else entry_price - risk_points * config.min_rr * 1.5
    )

    if direction == "LONG":
        candidates = htf_window["high"][htf_window["high"] > min_tp2]
        return float(candidates.max()) if not candidates.empty else None
    else:
        candidates = htf_window["low"][htf_window["low"] < min_tp2]
        return float(candidates.min()) if not candidates.empty else None


# ── Confluence scoring ────────────────────────────────────────────────────────

def _score_confluences(
    direction: str,
    ltf_trend: TrendResult,
    htf_trend: TrendResult,
    pullback: PullbackResult,
    rsi: float,
    macd_hist: float,
    hist_rising: bool,
    hist_falling: bool,
    current,
    config: ContinuationConfig,
) -> tuple[List[str], float]:
    """
    Score confluences 0–100 and return a list of active confluence names.

    Scoring rubric (total possible = 100):
      25 — full EMA alignment (LTF + HTF both stacked)
      15 — partial alignment (LTF only fully stacked)
      15 — pullback to EMA (stronger than Fibonacci)
      10 — pullback to Fibonacci level
      15 — reversal pattern (engulfing/pin bar > inside bar)
      10 — RSI in optimal zone
      10 — MACD confirmation
       5 — volume declining on pullback
       5 — volume spike on entry
      10 — HH/HL structure
       5 — High-priority session bonus
    """
    confluences: List[str] = []
    score = 0.0

    # EMA alignment
    if ltf_trend.is_fully_aligned and htf_trend.is_fully_aligned:
        confluences.append("FULL_EMA_STACK_BOTH_TF")
        score += 25
    elif ltf_trend.is_fully_aligned:
        confluences.append("FULL_EMA_STACK_LTF")
        score += 15
    elif htf_trend.is_fully_aligned:
        confluences.append("FULL_EMA_STACK_HTF")
        score += 10

    # Pullback level
    if pullback.level in ("EMA_20", "EMA_50"):
        confluences.append(f"PULLBACK_{pullback.level}")
        score += 15
    elif pullback.level in ("FIB_38", "FIB_50", "FIB_62"):
        confluences.append(f"PULLBACK_{pullback.level}")
        score += 10
        # FIB_50/FIB_62 are stronger retracements
        if pullback.level in ("FIB_50", "FIB_62"):
            score += 3

    # Reversal pattern
    if pullback.reversal_pattern in ("BULLISH_ENGULFING", "BEARISH_ENGULFING"):
        confluences.append(pullback.reversal_pattern)
        score += 15
    elif pullback.reversal_pattern in ("BULLISH_PIN_BAR", "BEARISH_PIN_BAR"):
        confluences.append(pullback.reversal_pattern)
        score += 12
    elif pullback.reversal_pattern in (
        "BULLISH_INSIDE_BAR_BREAK", "BEARISH_INSIDE_BAR_BREAK"
    ):
        confluences.append(pullback.reversal_pattern)
        score += 8

    # RSI
    if direction == "LONG" and 45 <= rsi <= 60:
        confluences.append("RSI_OPTIMAL_ZONE")
        score += 10
    elif direction == "SHORT" and 40 <= rsi <= 55:
        confluences.append("RSI_OPTIMAL_ZONE")
        score += 10
    elif direction == "LONG" and config.rsi_long_min <= rsi <= config.rsi_long_max:
        score += 5
    elif direction == "SHORT" and config.rsi_short_min <= rsi <= config.rsi_short_max:
        score += 5

    # MACD
    if direction == "LONG" and hist_rising:
        confluences.append("MACD_RISING_HISTOGRAM")
        score += 10
    elif direction == "SHORT" and hist_falling:
        confluences.append("MACD_FALLING_HISTOGRAM")
        score += 10

    # Volume
    if pullback.volume_declining:
        confluences.append("VOLUME_DECLINING_ON_PULLBACK")
        score += 5

    vol_sma = float(current.get("volume_sma_20", current["volume"]))
    if float(current["volume"]) > config.volume_spike_mult * vol_sma:
        confluences.append("VOLUME_SPIKE_ON_ENTRY")
        score += 5

    # Structure
    if direction == "LONG" and ltf_trend.is_hh_hl:
        confluences.append("HH_HL_STRUCTURE")
        score += 10
    elif direction == "SHORT" and ltf_trend.is_lh_ll:
        confluences.append("LH_LL_STRUCTURE")
        score += 10

    return confluences, min(score, 100.0)
