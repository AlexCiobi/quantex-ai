"""
Supply & Demand signal generation for SmartFlow AI.

generate_supply_demand_signal() is the single source of truth for both the
live scanner and SupplyDemandBacktestEngine — zero-lookahead contract.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from config import settings
from strategy_engine.supply_demand.zones import (
    Zone,
    _calc_atr,
    detect_zones,
    get_zone_at_price,
)


# ── Config ────────────────────────────────────────────────────────────────────

@dataclass
class SupplyDemandConfig:
    symbol: str = "NQ1!"
    ltf: str = "5m"
    htf: str = "1D"
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
    account_size: float = settings.ACCOUNT_SIZE
    risk_pct: float = settings.RISK_PER_TRADE_PCT
    min_rr: float = 1.5

    # Zone detection
    min_base_candles: int = 1
    max_base_candles: int = 5
    min_move_atr_mult: float = 1.0
    max_base_body_atr_mult: float = 0.8
    zone_tolerance_atr_mult: float = 0.8
    atr_period: int = 14

    # Entry & risk management
    sl_buffer_atr_mult: float = 0.25        # buffer beyond distal for SL
    min_confluence_score: float = 40.0      # requires at minimum zone freshness + one confirming factor

    session_filter: List[str] = field(
        default_factory=lambda: ["LONDON", "NY_OPEN", "NY_PM"]
    )

    # Trade management (used by BaseBacktestEngine via getattr)
    be_trigger_r: float = 2.0    # TP1 at 1.5R fires before BE trigger at 2.0R
    trail_trigger_r: float = 3.0
    point_value: float = settings.NQ_POINT_VALUE

    # Signal gate system
    use_signal_gates: bool = True

    # Backtest window sizes
    zone_lookback: int = 200
    htf_lookback: int = 60
    max_trade_candles: int = 200  # force-close after N candles (0 = disabled)
    max_trades_per_day: int = 2   # allow up to 2 zone trades per day


# ── Signal ────────────────────────────────────────────────────────────────────

@dataclass
class SupplyDemandSignal:
    signal_id: str
    direction: str              # "LONG" | "SHORT"
    entry_price: float
    stop_loss: float
    take_profit_1: float
    take_profit_2: Optional[float]
    rr_ratio: float
    zone_type: str              # "DEMAND" | "SUPPLY"
    zone_proximal: float
    zone_distal: float
    zone_is_fresh: bool
    zone_move_atr_mult: float
    confluence_score: float
    active_confluences: List[str]
    session: str
    timestamp: Any

    def to_dict(self) -> Dict[str, Any]:
        return {
            "signal_id":          self.signal_id,
            "direction":          self.direction,
            "entry_price":        self.entry_price,
            "stop_loss":          self.stop_loss,
            "take_profit_1":      self.take_profit_1,
            "take_profit_2":      self.take_profit_2,
            "rr_ratio":           self.rr_ratio,
            "zone_type":          self.zone_type,
            "zone_proximal":      self.zone_proximal,
            "zone_distal":        self.zone_distal,
            "zone_is_fresh":      self.zone_is_fresh,
            "zone_move_atr_mult": self.zone_move_atr_mult,
            "confluence_score":   self.confluence_score,
            "active_confluences": self.active_confluences,
            "session":            self.session,
        }


# ── HTF bias ──────────────────────────────────────────────────────────────────

def _htf_bias(htf_window: pd.DataFrame, ema_period: int = 20) -> str:
    """
    Determine HTF directional bias.

    Returns "BULLISH" | "BEARISH" | "NEUTRAL".
    Bullish  = EMA rising AND price above EMA.
    Bearish  = EMA falling AND price below EMA.
    Neutral  = mixed signals.
    """
    if htf_window is None or len(htf_window) < ema_period:
        return "NEUTRAL"

    ema        = htf_window["close"].ewm(span=ema_period, adjust=False).mean()
    last_close = float(htf_window["close"].iloc[-1])
    last_ema   = float(ema.iloc[-1])
    prev_ema   = float(ema.iloc[-2]) if len(ema) >= 2 else last_ema

    ema_rising  = last_ema > prev_ema
    price_above = last_close > last_ema

    if ema_rising and price_above:
        return "BULLISH"
    if not ema_rising and not price_above:
        return "BEARISH"
    return "NEUTRAL"


# ── RSI ───────────────────────────────────────────────────────────────────────

def _calc_rsi(close: pd.Series, period: int = 14) -> float:
    """Return the most recent RSI value (0–100)."""
    if len(close) < period + 1:
        return 50.0
    delta    = close.diff()
    gain     = delta.clip(lower=0)
    loss     = (-delta).clip(lower=0)
    avg_gain = gain.ewm(com=period - 1, adjust=False).mean()
    avg_loss = loss.ewm(com=period - 1, adjust=False).mean()
    rs       = avg_gain / avg_loss.replace(0, np.nan)
    rsi      = 100 - (100 / (1 + rs))
    rsi      = rsi.where(avg_loss != 0, 100.0)
    rsi      = rsi.fillna(50.0)
    return float(rsi.iloc[-1])


# ── Confluence scoring ────────────────────────────────────────────────────────

def _score_confluences(
    zone: Zone,
    htf_b: str,
    rsi: float,
    session: str,
    session_priority: str,
) -> Tuple[float, List[str]]:
    """
    Score confluences for a zone signal.  Maximum = 100 points.

      HTF aligned      +30   (HTF bias matches zone direction)
      Fresh zone       +25   (first touch of zone)
      Strong departure +15   (move_atr_mult ≥ 2.0)
      RSI extreme      +15   (< 35 for demand; > 65 for supply)
      Prime session    +15   (session_priority ≥ 2)
    """
    score  = 0.0
    active: List[str] = []
    direction = "LONG" if zone.zone_type == "DEMAND" else "SHORT"

    if (direction == "LONG"  and htf_b == "BULLISH") or \
       (direction == "SHORT" and htf_b == "BEARISH"):
        score  += 30.0
        active.append("HTF_ALIGNED")

    if zone.is_fresh:
        score  += 25.0
        active.append("FRESH_ZONE")
    elif zone.touch_count == 1:
        score  += 10.0
        active.append("ONE_TOUCH_ZONE")

    if zone.move_atr_mult >= 2.0:
        score  += 15.0
        active.append("STRONG_DEPARTURE")

    if direction == "LONG"  and rsi < 35.0:
        score  += 15.0
        active.append("RSI_OVERSOLD")
    elif direction == "SHORT" and rsi > 65.0:
        score  += 15.0
        active.append("RSI_OVERBOUGHT")

    if session_priority in ("HIGH", "MEDIUM"):
        score  += 15.0
        active.append("PRIME_SESSION")

    return score, active


# ── Signal generation ─────────────────────────────────────────────────────────

def generate_supply_demand_signal(
    ltf_window: pd.DataFrame,
    htf_window: pd.DataFrame,
    config: SupplyDemandConfig,
    current_price: float,
    session: str,
    session_priority: int,
) -> Optional[SupplyDemandSignal]:
    """
    Generate a Supply & Demand signal for the current bar.

    Zero-lookahead: ltf_window ends at the current candle's close.
    detect_zones() internally skips the last candle, preventing future data leaks.

    Returns None when:
      - Session not in session_filter
      - Not enough data for zone detection
      - No zone near current price
      - Computed RR < config.min_rr
      - Confluence score < config.min_confluence_score
    """
    # ── Session gate ──────────────────────────────────────────────────────
    if config.session_filter and session not in config.session_filter:
        return None

    min_len = config.atr_period + config.max_base_candles + 2
    if len(ltf_window) < min_len:
        return None

    # ── Zone detection ────────────────────────────────────────────────────
    zones = detect_zones(
        ltf_window,
        min_base_candles       = config.min_base_candles,
        max_base_candles       = config.max_base_candles,
        min_move_atr_mult      = config.min_move_atr_mult,
        max_base_body_atr_mult = config.max_base_body_atr_mult,
        atr_period             = config.atr_period,
    )
    if not zones:
        return None

    # ── ATR for tolerance & SL buffer ─────────────────────────────────────
    atr_series  = _calc_atr(ltf_window, config.atr_period)
    current_atr = float(atr_series.iloc[-1])
    if current_atr == 0:
        return None

    # ── HTF bias — hard gate: only trade in alignment with HTF bias ───────────
    htf_b = _htf_bias(htf_window)
    # Block demand/long entries when HTF is clearly bearish (price falling, EMA declining)
    # Block supply/short entries when HTF is clearly bullish
    # NEUTRAL is allowed — zone provides own structure
    # This prevents trading demand zones in a strong downtrend where zones fail

    # ── Find zone at price ────────────────────────────────────────────────
    zone = get_zone_at_price(
        zones,
        current_price,
        current_atr,
        config.zone_tolerance_atr_mult,
    )
    if zone is None:
        return None

    # ── HTF direction gate ────────────────────────────────────────────────────
    zone_direction = "LONG" if zone.zone_type == "DEMAND" else "SHORT"
    if htf_b == "BEARISH" and zone_direction == "LONG":
        return None  # don't enter demand/long in a confirmed bearish HTF environment
    if htf_b == "BULLISH" and zone_direction == "SHORT":
        return None  # don't enter supply/short in a confirmed bullish HTF environment

    # ── Zone freshness gate — allow up to 1 prior touch that held cleanly ────
    # touch_count > 1 means zone has been tested multiple times → weakened
    if zone.touch_count > 1:
        return None

    # ── Entry / SL / TP ───────────────────────────────────────────────────
    sl_buffer = current_atr * config.sl_buffer_atr_mult

    if zone.zone_type == "DEMAND":
        direction   = "LONG"
        entry_price = zone.proximal
        stop_loss   = zone.distal - sl_buffer
    else:
        direction   = "SHORT"
        entry_price = zone.proximal
        stop_loss   = zone.distal + sl_buffer

    risk = abs(entry_price - stop_loss)
    if risk == 0:
        return None

    if direction == "LONG":
        take_profit_1 = entry_price + risk * config.min_rr
        take_profit_2 = entry_price + risk * (config.min_rr + 1.0)
    else:
        take_profit_1 = entry_price - risk * config.min_rr
        take_profit_2 = entry_price - risk * (config.min_rr + 1.0)

    rr_ratio = round(abs(take_profit_1 - entry_price) / risk, 2)
    if rr_ratio < config.min_rr:
        return None

    # ── Confluences ───────────────────────────────────────────────────────
    rsi           = _calc_rsi(ltf_window["close"], config.atr_period)
    score, active = _score_confluences(zone, htf_b, rsi, session, session_priority)

    if score < config.min_confluence_score:
        return None

    return SupplyDemandSignal(
        signal_id          = str(uuid.uuid4()),
        direction          = direction,
        entry_price        = round(entry_price, 2),
        stop_loss          = round(stop_loss, 2),
        take_profit_1      = round(take_profit_1, 2),
        take_profit_2      = round(take_profit_2, 2),
        rr_ratio           = rr_ratio,
        zone_type          = zone.zone_type,
        zone_proximal      = zone.proximal,
        zone_distal        = zone.distal,
        zone_is_fresh      = zone.is_fresh,
        zone_move_atr_mult = zone.move_atr_mult,
        confluence_score   = round(score, 1),
        active_confluences = active,
        session            = session,
        timestamp          = ltf_window.index[-1],
    )
