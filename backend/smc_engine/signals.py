"""
Signal generation and validation.

Aggregates all SMC components into a trade signal when all conditions are met.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Literal, Optional

from config import settings
from smc_engine.bias import BiasResult
from smc_engine.sweeps import LiquiditySweep
from smc_engine.structure import MSS, BOS
from smc_engine.confluences import FVG, OrderBlock, PremiumDiscount, HTFPOIAlignment
from smc_engine.liquidity import LiquidityLevel, nearest_bsl_above, nearest_ssl_below

SignalDirection = Literal["LONG", "SHORT"]
SignalQuality = Literal["A+", "A", "B", "C"]


@dataclass
class TradeSignal:
    signal_id: str
    signal_timestamp: datetime
    direction: SignalDirection
    state: str  # SetupState

    # Trade parameters
    entry_price: float
    stop_loss: float
    take_profit_1: float
    take_profit_2: Optional[float]
    rr_ratio: float
    contracts: float
    risk_amount_usd: float

    # SMC chain
    htf_bias: dict
    sweep: LiquiditySweep
    mss: MSS
    bos: BOS

    # Confluences
    fvg: Optional[FVG]
    order_block: Optional[OrderBlock]
    premium_discount: Optional[PremiumDiscount]
    htf_poi: Optional[HTFPOIAlignment]
    active_confluences: List[str]
    confluence_count: int
    signal_quality_score: float  # 0-10

    # Session
    session: str
    session_priority: str

    # AI enrichment (populated later)
    technical_score: Optional[float] = None
    technical_validation: Optional[str] = None
    technical_recommendation: Optional[str] = None
    technical_reasoning: Optional[str] = None
    news_sentiment: Optional[str] = None
    news_risk_level: Optional[str] = None
    news_recommendation: Optional[str] = None
    news_summary: Optional[str] = None
    high_impact_news: Optional[list] = None
    final_decision: Optional[str] = None

    expired: bool = False
    expiry_reason: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "signal_id": self.signal_id,
            "signal_timestamp": self.signal_timestamp.isoformat(),
            "direction": self.direction,
            "state": self.state,
            "entry_price": self.entry_price,
            "stop_loss": self.stop_loss,
            "take_profit_1": self.take_profit_1,
            "take_profit_2": self.take_profit_2,
            "rr_ratio": self.rr_ratio,
            "contracts": self.contracts,
            "risk_amount_usd": self.risk_amount_usd,
            "htf_bias": self.htf_bias,
            "sweep": self.sweep.to_dict(),
            "mss": self.mss.to_dict(),
            "bos": self.bos.to_dict(),
            "fvg": self.fvg.to_dict() if self.fvg else None,
            "order_block": self.order_block.to_dict() if self.order_block else None,
            "premium_discount": self.premium_discount.to_dict() if self.premium_discount else None,
            "htf_poi": self.htf_poi.to_dict() if self.htf_poi else None,
            "active_confluences": self.active_confluences,
            "confluence_count": self.confluence_count,
            "signal_quality_score": self.signal_quality_score,
            "session": self.session,
            "session_priority": self.session_priority,
            "technical_score": self.technical_score,
            "technical_validation": self.technical_validation,
            "technical_recommendation": self.technical_recommendation,
            "technical_reasoning": self.technical_reasoning,
            "news_sentiment": self.news_sentiment,
            "news_risk_level": self.news_risk_level,
            "news_recommendation": self.news_recommendation,
            "news_summary": self.news_summary,
            "high_impact_news": self.high_impact_news,
            "final_decision": self.final_decision,
            "expired": self.expired,
            "expiry_reason": self.expiry_reason,
        }


def generate_signal(
    htf_bias: dict,
    sweep: LiquiditySweep,
    mss: MSS,
    bos: BOS,
    fvg: Optional[FVG],
    order_block: Optional[OrderBlock],
    premium_discount: Optional[PremiumDiscount],
    htf_poi: Optional[HTFPOIAlignment],
    liquidity_levels: List[LiquidityLevel],
    current_price: float,
    session: str,
    session_priority: str,
    account_size: float = settings.ACCOUNT_SIZE,
    risk_pct: float = settings.RISK_PER_TRADE_PCT,
    min_rr: float = settings.MIN_RR_RATIO,
    min_confluences: int = settings.MIN_CONFLUENCES,
) -> Optional[TradeSignal]:
    """
    Generate a trade signal if all SMC conditions are met.
    Returns None if any condition fails.
    """
    import uuid
    from config import SetupState

    # ── 1. Validate HTF bias is directional ──────────────────────────────────
    active_direction = htf_bias.get("active_direction", "NEUTRAL")
    if active_direction == "NEUTRAL":
        return None

    direction: SignalDirection = "LONG" if active_direction == "BULLISH" else "SHORT"

    # ── 2. Validate sweep matches bias direction ──────────────────────────────
    if direction == "LONG" and sweep.sweep_type != "SSL_SWEEP":
        return None
    if direction == "SHORT" and sweep.sweep_type != "BSL_SWEEP":
        return None

    # ── 3. Validate MSS (BOS optional) match direction ───────────────────────
    expected_mss = "BULLISH" if direction == "LONG" else "BEARISH"
    if mss.direction != expected_mss:
        return None
    if bos is not None and bos.direction != expected_mss:
        return None

    # ── 4. Count active confluences ───────────────────────────────────────────
    # filter_confluences: hard structural confluences used for min_confluences gate
    # P/D is a zone-quality check, not a structural confluence — excluded from filter count
    active_confluences = []
    filter_confluences = []
    confluence_weights = []

    if fvg and fvg.status in ("OPEN", "MITIGATED"):
        active_confluences.append("FVG")
        filter_confluences.append("FVG")
        confluence_weights.append(2.5)

    if order_block and order_block.status in ("INTACT", "TESTED"):
        active_confluences.append("ORDER_BLOCK")
        filter_confluences.append("ORDER_BLOCK")
        confluence_weights.append(2.5)

    if premium_discount and premium_discount.is_active:
        active_confluences.append("PREMIUM_DISCOUNT")
        # P/D is not counted toward min_confluences — it is present on nearly every valid setup
        confluence_weights.append(2.0)

    if htf_poi and htf_poi.is_active:
        active_confluences.append("HTF_POI")
        filter_confluences.append("HTF_POI")
        confluence_weights.append(3.0)

    if bos is not None:
        active_confluences.append("BOS_CONFIRMED")
        filter_confluences.append("BOS_CONFIRMED")
        confluence_weights.append(3.5)

    if len(filter_confluences) < min_confluences:
        return None

    # ── 5. Calculate entry price ──────────────────────────────────────────────
    entry_price = _calculate_entry(fvg, order_block, direction)
    if entry_price is None:
        return None

    # ── 6. Verify price is in the entry zone (not chasing) ───────────────────
    zone_tolerance = entry_price * settings.SIGNAL_EXPIRY_PCT
    if abs(current_price - entry_price) > zone_tolerance * 3:
        # Price too far from entry zone
        pass  # Still generate signal, but state = WAITING_FOR_ENTRY

    # ── 7. Calculate stop loss ────────────────────────────────────────────────
    # Anchor SL to the sweep extreme (the candle that grabbed liquidity) — this
    # is the true invalidation point. Add a ~20-pt buffer (~0.08%) so normal
    # post-sweep volatility doesn't knock us out prematurely.
    sl_buffer = settings.SL_BUFFER_PCT
    if direction == "LONG":
        stop_loss = sweep.extreme_price * (1 - sl_buffer)
    else:
        stop_loss = sweep.extreme_price * (1 + sl_buffer)

    # ── 8. Calculate take profits ─────────────────────────────────────────────
    # TP must satisfy minimum RR — find the nearest BSL/SSL that does
    min_reward_pts = abs(entry_price - stop_loss) * min_rr

    if direction == "LONG":
        min_tp_price = entry_price + min_reward_pts
        viable = sorted(
            [l for l in liquidity_levels if l.side == "BSL" and l.status == "INTACT" and l.price >= min_tp_price],
            key=lambda l: l.price,
        )
        if not viable:
            return None  # no genuine liquidity target at required R:R — skip signal
        tp1_level = viable[0]
        take_profit_1 = tp1_level.price
        # TP2: next BSL above TP1 (extension target)
        tp2_candidates = [l for l in viable[1:] if l.price > take_profit_1]
        tp2_price = tp2_candidates[0].price if tp2_candidates else None
    else:
        min_tp_price = entry_price - min_reward_pts
        viable = sorted(
            [l for l in liquidity_levels if l.side == "SSL" and l.status == "INTACT" and l.price <= min_tp_price],
            key=lambda l: l.price, reverse=True,
        )
        if not viable:
            return None  # no genuine liquidity target at required R:R — skip signal
        tp1_level = viable[0]
        take_profit_1 = tp1_level.price
        # TP2: next SSL below TP1 (extension target)
        tp2_candidates = [l for l in viable[1:] if l.price < take_profit_1]
        tp2_price = tp2_candidates[0].price if tp2_candidates else None

    take_profit_2 = float(tp2_price) if tp2_price is not None else None

    # ── 9. Calculate RR ───────────────────────────────────────────────────────
    if direction == "LONG":
        risk_points = entry_price - stop_loss
        reward_points = take_profit_1 - entry_price
    else:
        risk_points = stop_loss - entry_price
        reward_points = entry_price - take_profit_1

    if risk_points <= 0 or reward_points <= 0:
        return None

    rr_ratio = reward_points / risk_points
    if rr_ratio < min_rr:
        return None

    # ── 10. Position sizing ───────────────────────────────────────────────────
    risk_amount = account_size * (risk_pct / 100)
    # 1 NQ contract = $20 per point
    contracts = risk_amount / (risk_points * settings.NQ_POINT_VALUE)

    # ── 11. Signal quality score ──────────────────────────────────────────────
    base_score = sum(confluence_weights)
    # Bonus for session priority
    if session_priority == "HIGH":
        base_score += 1.0
    # Bonus for RR
    if rr_ratio >= 3.0:
        base_score += 0.5
    signal_quality_score = min(base_score, 10.0)

    # ── 12. Minimum quality gate ──────────────────────────────────────────────
    # Score: FVG alone = 2.5, OB alone = 2.5, P/D = 2.0, HTF_POI = 3.0, BOS = 3.5
    # HIGH session bonus +1.0. FVG+P/D in HIGH session = 5.5 → passes (5.0 threshold).
    if signal_quality_score < settings.MIN_SIGNAL_SCORE:
        return None

    # ── 14. Determine initial state ───────────────────────────────────────────
    price_in_zone = (
        (fvg and fvg.contains(current_price)) or
        (order_block and order_block.contains(current_price))
    )
    state = SetupState.SIGNAL_ACTIVE if price_in_zone else SetupState.WAITING_FOR_ENTRY

    return TradeSignal(
        signal_id=str(uuid.uuid4()),
        signal_timestamp=datetime.utcnow(),
        direction=direction,
        state=state,
        entry_price=round(entry_price, 2),
        stop_loss=round(stop_loss, 2),
        take_profit_1=round(take_profit_1, 2),
        take_profit_2=round(take_profit_2, 2) if take_profit_2 else None,
        rr_ratio=round(rr_ratio, 2),
        contracts=round(contracts, 2),
        risk_amount_usd=round(risk_amount, 2),
        htf_bias=_bias_to_dict(htf_bias),
        sweep=sweep,
        mss=mss,
        bos=bos,
        fvg=fvg,
        order_block=order_block,
        premium_discount=premium_discount,
        htf_poi=htf_poi,
        active_confluences=active_confluences,
        confluence_count=len(active_confluences),
        signal_quality_score=round(signal_quality_score, 1),
        session=session,
        session_priority=session_priority,
    )


def _calculate_entry(
    fvg: Optional[FVG],
    order_block: Optional[OrderBlock],
    direction: str,
) -> Optional[float]:
    """Determine the limit-order entry price from confluences."""
    if fvg and order_block and fvg.status in ("OPEN", "MITIGATED") and order_block.status in ("INTACT", "TESTED"):
        overlap_high = min(fvg.fvg_high, order_block.ob_high)
        overlap_low = max(fvg.fvg_low, order_block.ob_low)
        if overlap_high > overlap_low:
            return (overlap_high + overlap_low) / 2
        return fvg.fvg_midpoint
    elif fvg and fvg.status in ("OPEN", "MITIGATED"):
        return fvg.fvg_midpoint
    elif order_block and order_block.status in ("INTACT", "TESTED"):
        return order_block.entry_price()
    return None


def _bias_to_dict(htf_bias: dict) -> dict:
    """Convert bias objects to serializable dict."""
    result = {"active_direction": htf_bias.get("active_direction")}
    for tf in ("daily", "weekly", "monthly"):
        bias = htf_bias.get(tf)
        if bias is None:
            result[tf] = None
        elif hasattr(bias, "direction"):
            result[tf] = {
                "direction": bias.direction,
                "last_swing_high": bias.last_swing_high,
                "last_swing_low": bias.last_swing_low,
                "bias_start_date": bias.bias_start_date.isoformat() if bias.bias_start_date else None,
            }
        else:
            result[tf] = bias
    return result


def check_signal_expiry(
    signal: TradeSignal,
    current_price: float,
    expiry_pct: float = settings.SIGNAL_EXPIRY_PCT,
) -> TradeSignal:
    """
    Mark signal as expired if price has moved past the entry zone
    by more than expiry_pct without triggering.
    """
    if signal.expired or signal.state not in ("WAITING_FOR_ENTRY", "SIGNAL_ACTIVE"):
        return signal

    threshold = signal.entry_price * expiry_pct

    if signal.direction == "LONG" and current_price > signal.entry_price + threshold:
        signal.expired = True
        signal.expiry_reason = "PRICE_MOVED_PAST_ENTRY"
    elif signal.direction == "SHORT" and current_price < signal.entry_price - threshold:
        signal.expired = True
        signal.expiry_reason = "PRICE_MOVED_PAST_ENTRY"

    return signal
