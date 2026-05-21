"""
News & Sentiment signal generation for SmartFlow AI.

``generate_news_signal()`` is the single source of truth for both the
live scanner and ``NewsBacktestEngine`` — zero-lookahead contract.

Signal type: POST_NEWS_CONTINUATION
────────────────────────────────────
1. A high-impact news event occurs at time T (the *reaction candle*).
2. The reaction candle body must exceed ``min_reaction_atr_mult × ATR(14)``.
3. Starting at candle T+post_news_entry_candle, up to T+post_news_window_candles:
   - If ``require_retest=True``:  price must have pulled back to ≈ pre-news
     level AND current candle must be bouncing in the reaction direction.
   - If ``require_retest=False``: price must not have fully reversed past the
     pre-news level + 1×ATR.
4. Sentiment must not *contradict* the reaction direction.
5. Confluence score must meet ``min_confluence_score``.

Zero-lookahead: ``ltf_window`` ends at the *current* candle (inclusive).
The event reaction candle is always at ``ltf_window.iloc[-(candles_after_event+1)]``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from config import settings
from strategy_engine.news.events import NewsEvent, compute_surprise
from strategy_engine.news.sentiment import SentimentResult, score_event_rule_based


# ── Config ────────────────────────────────────────────────────────────────────

@dataclass
class NewsConfig:
    """Configuration for the News & Sentiment strategy."""

    symbol: str = "NQ1!"
    ltf: str = "5m"
    htf: str = "1D"
    date_from: Optional[datetime] = None
    date_to:   Optional[datetime] = None
    account_size: float = settings.ACCOUNT_SIZE
    risk_pct:     float = settings.RISK_PER_TRADE_PCT
    min_rr:       float = 1.5

    # ── News timing ──────────────────────────────────────────────────────────
    post_news_entry_candle:   int = 1   # first candle to check after reaction
    post_news_window_candles: int = 24  # last candle to check (2h at 5m = 24 candles; 3h window had too many stale entries)

    # ── Reaction strength ────────────────────────────────────────────────────
    min_reaction_atr_mult: float = 0.1  # event body must be ≥ this × ATR (very lenient: jobless claims have small moves)
    atr_period: int = 14

    # ── Retest mode ─────────────────────────────────────────────────────────
    # Retest mode waits for price to pull back to the pre-news level before entering.
    # This creates entries close to the event candle open (tight SL) instead of
    # entering far away from the SL anchor (which produces wide risk and impossible TPs).
    require_retest: bool = True                 # True = wait for level retest (better RR)
    retest_tolerance_atr_mult: float = 2.0      # tolerance around pre-news level (2.0×ATR — allows near-momentum for strong reactions)

    # ── Risk management ──────────────────────────────────────────────────────
    sl_buffer_atr_mult: float = 0.5             # extra buffer beyond event candle wick (was 0.25 — too tight for NQ noise)
    min_confluence_score: float = 30.0  # MODERATE_REACTION+PRIME_SESSION (35) or STRONG_REACTION alone (30) qualifies

    # ── Session filter ───────────────────────────────────────────────────────
    # PRE_MARKET is included because NFP releases at 8:30 AM ET, which falls
    # between LONDON (ends 8:00 AM ET) and NY_OPEN (starts 9:30 AM ET).
    session_filter: List[str] = field(
        default_factory=lambda: ["NY_OPEN", "LONDON", "NY_PM", "PRE_MARKET"]
    )

    # ── Trade management (used by BaseBacktestEngine via getattr) ────────────
    be_trigger_r:    float = 1.5   # move SL to BE when 1.5R in profit (was 2.0 — too late, lost protected profits)
    trail_trigger_r: float = 2.5   # lock +1R profit when 2.5R in profit (was 3.0)
    point_value:     float = settings.NQ_POINT_VALUE

    # ── Event list (populated by backtest engine) ────────────────────────────
    news_events: List[NewsEvent] = field(default_factory=list)

    # ── Backtest window sizes ─────────────────────────────────────────────────
    ltf_lookback: int = 200
    htf_lookback: int = 60
    max_trade_candles: int = 24  # force-close after 24 candles (2h) — was 12 which cut trades before TP

    # Signal gate system
    use_signal_gates: bool = True

    # ── Surprise filter ───────────────────────────────────────────────────────
    min_deviation_pct: float = 0.05  # normalised surprise must be ≥ this (5%); 0 = disabled; skipped when no data


# ── Signal ────────────────────────────────────────────────────────────────────

@dataclass
class NewsSignal:
    """A single News & Sentiment trading signal."""

    signal_id: str
    direction: str              # "LONG" | "SHORT"
    entry_price: float
    stop_loss: float
    take_profit_1: float
    take_profit_2: Optional[float]
    rr_ratio: float
    confluence_score: float
    active_confluences: List[str]
    session: str
    timestamp: Any              # pandas Timestamp

    # ── News context ─────────────────────────────────────────────────────────
    news_event_name: str
    sentiment_score: float
    sentiment_direction: str    # "LONG" | "SHORT" | "WAIT"
    signal_type: str = "POST_NEWS_CONTINUATION"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "signal_id":           self.signal_id,
            "direction":           self.direction,
            "entry_price":         self.entry_price,
            "stop_loss":           self.stop_loss,
            "take_profit_1":       self.take_profit_1,
            "take_profit_2":       self.take_profit_2,
            "rr_ratio":            self.rr_ratio,
            "confluence_score":    self.confluence_score,
            "active_confluences":  self.active_confluences,
            "session":             self.session,
            "news_event_name":     self.news_event_name,
            "sentiment_score":     self.sentiment_score,
            "sentiment_direction": self.sentiment_direction,
            "signal_type":         self.signal_type,
        }


# ── Internal helpers ──────────────────────────────────────────────────────────

_SESSION_PRIORITY_MAP: dict = {"HIGH": 3, "MEDIUM": 1, "LOW": 0}


def _priority_int(session_priority) -> int:
    """Convert string or int session priority to integer (HIGH=3, MEDIUM=1, LOW=0)."""
    if isinstance(session_priority, int):
        return session_priority
    return _SESSION_PRIORITY_MAP.get(str(session_priority).upper(), 0)


def _calc_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Exponentially-weighted Average True Range."""
    high       = df["high"]
    low        = df["low"]
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return tr.ewm(com=period - 1, adjust=False).mean()


def _htf_bias(htf_window: pd.DataFrame, ema_period: int = 20) -> str:
    """
    Determine HTF directional bias via EMA slope + price position.

    Returns "BULLISH" | "BEARISH" | "NEUTRAL".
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


def _score_confluences(
    direction: str,
    event_body_size: float,
    current_atr: float,
    sentiment: SentimentResult,
    htf_b: str,
    session_priority: int,
) -> Tuple[float, List[str]]:
    """
    Score confluences for a news continuation signal.  Maximum = 100 points.

      STRONG_REACTION    +30  (event body ≥ 2×ATR)
      MODERATE_REACTION  +15  (event body ≥ 1.5×ATR but < 2×ATR)
      SENTIMENT_ALIGNED  +25  (rule-based sentiment matches reaction direction)
      SENTIMENT_NEUTRAL  +10  (sentiment unavailable — no forecast data)
      HTF_ALIGNED        +25  (HTF trend matches reaction direction)
      PRIME_SESSION      +20  (session_priority ≥ 2 = LONDON / NY_OPEN / NY_PM)
    """
    score:  float      = 0.0
    active: List[str]  = []

    # Reaction strength
    if event_body_size >= current_atr * 2.0:
        score  += 30.0
        active.append("STRONG_REACTION")
    elif event_body_size >= current_atr * 1.5:
        score  += 15.0
        active.append("MODERATE_REACTION")

    # Sentiment
    if sentiment.trade_bias == direction:
        score  += 25.0
        active.append("SENTIMENT_ALIGNED")
    elif sentiment.trade_bias == "WAIT":
        score  += 10.0
        active.append("SENTIMENT_NEUTRAL")
    # If sentiment opposes direction the signal is blocked upstream — no points here.

    # HTF alignment
    if (direction == "LONG"  and htf_b == "BULLISH") or \
       (direction == "SHORT" and htf_b == "BEARISH"):
        score  += 25.0
        active.append("HTF_ALIGNED")

    # Session (accepts both int and string priority from get_session())
    if _priority_int(session_priority) >= 2:
        score  += 20.0
        active.append("PRIME_SESSION")

    return score, active


# ── Public API ────────────────────────────────────────────────────────────────

def generate_news_signal(
    ltf_window: pd.DataFrame,
    htf_window: pd.DataFrame,
    config: NewsConfig,
    current_price: float,
    session: str,
    session_priority: int,
    active_event: Optional[NewsEvent] = None,
    candles_after_event: int = 0,
) -> Optional[NewsSignal]:
    """
    Generate a POST_NEWS_CONTINUATION signal for the current bar.

    Parameters
    ──────────
    ltf_window          : DataFrame ending at the current (inclusive) candle.
    htf_window          : HTF data with index < current timestamp.
    config              : ``NewsConfig`` instance.
    current_price       : Close of the current candle.
    session             : Session name string (e.g. "NY_OPEN").
    session_priority    : 0=ASIA, 1=LC_CLOSE, 2=LONDON, 2=NY_PM, 3=NY_OPEN.
    active_event        : The ``NewsEvent`` whose reaction candle is
                          ``candles_after_event`` bars back.
    candles_after_event : How many candles have elapsed since the reaction
                          candle (0 = reaction candle is the current candle).

    Returns None when any filter fails.
    """
    # ── Guards ────────────────────────────────────────────────────────────────
    if active_event is None:
        return None
    if active_event.impact.upper() not in ("HIGH", "3"):
        return None
    if candles_after_event < config.post_news_entry_candle:
        return None
    if candles_after_event > config.post_news_window_candles:
        return None
    if config.session_filter and session not in config.session_filter:
        return None

    min_len = config.atr_period + candles_after_event + 2
    if len(ltf_window) < min_len:
        return None

    # ── Surprise / deviation filter ───────────────────────────────────────────
    if config.min_deviation_pct > 0:
        surprise = compute_surprise(active_event)
        if surprise is not None and abs(surprise) < config.min_deviation_pct:
            return None  # too small a beat/miss — likely already priced in

    # ── ATR ───────────────────────────────────────────────────────────────────
    atr_vals    = _calc_atr(ltf_window, config.atr_period)
    current_atr = float(atr_vals.iloc[-1])
    if current_atr == 0:
        return None

    # ── Reaction candle ───────────────────────────────────────────────────────
    # reaction candle = ltf_window.iloc[-(candles_after_event + 1)]
    event_idx = -(candles_after_event + 1)
    if abs(event_idx) > len(ltf_window):
        return None

    event_candle    = ltf_window.iloc[event_idx]
    event_body      = float(event_candle["close"]) - float(event_candle["open"])
    event_body_size = abs(event_body)

    # Reaction must be large enough
    if event_body_size < current_atr * config.min_reaction_atr_mult:
        return None

    reaction_direction = "LONG" if event_body > 0 else "SHORT"

    # ── Sentiment scoring ─────────────────────────────────────────────────────
    sentiment = score_event_rule_based(active_event)

    # Sentiment must not actively oppose the reaction
    if sentiment.trade_bias not in ("LONG", "SHORT", "WAIT"):
        return None
    if sentiment.trade_bias != "WAIT" and sentiment.trade_bias != reaction_direction:
        return None  # sentiment contradicts price reaction — skip

    direction = reaction_direction

    # ── Price position check ──────────────────────────────────────────────────
    pre_news_level = float(event_candle["open"])   # price just before event
    current_candle = ltf_window.iloc[-1]

    if config.require_retest:
        # Price must have pulled back close to pre-news level
        tolerance = current_atr * config.retest_tolerance_atr_mult
        if abs(current_price - pre_news_level) > tolerance:
            return None
        # AND current candle must be bouncing back in reaction direction
        current_body = float(current_candle["close"]) - float(current_candle["open"])
        if direction == "LONG"  and current_body <= 0:
            return None
        if direction == "SHORT" and current_body >= 0:
            return None
    else:
        # Momentum mode: ensure price hasn't fully reversed past pre-news level
        reversal_threshold = current_atr
        if direction == "LONG"  and current_price < pre_news_level - reversal_threshold:
            return None
        if direction == "SHORT" and current_price > pre_news_level + reversal_threshold:
            return None

    # ── Entry / SL / TP ───────────────────────────────────────────────────────
    sl_buffer = current_atr * config.sl_buffer_atr_mult

    if direction == "LONG":
        entry_price   = float(current_candle["close"])
        stop_loss     = float(event_candle["low"]) - sl_buffer
    else:
        entry_price   = float(current_candle["close"])
        stop_loss     = float(event_candle["high"]) + sl_buffer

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

    # ── Confluences ───────────────────────────────────────────────────────────
    htf_b         = _htf_bias(htf_window)
    score, active = _score_confluences(
        direction, event_body_size, current_atr,
        sentiment, htf_b, session_priority,
    )

    if score < config.min_confluence_score:
        return None

    return NewsSignal(
        signal_id          = str(uuid.uuid4()),
        direction          = direction,
        entry_price        = round(entry_price, 2),
        stop_loss          = round(stop_loss, 2),
        take_profit_1      = round(take_profit_1, 2),
        take_profit_2      = round(take_profit_2, 2),
        rr_ratio           = rr_ratio,
        confluence_score   = round(score, 1),
        active_confluences = active,
        session            = session,
        timestamp          = ltf_window.index[-1],
        news_event_name    = active_event.event_name,
        sentiment_score    = sentiment.score,
        sentiment_direction= sentiment.trade_bias,
        signal_type        = "POST_NEWS_CONTINUATION",
    )
