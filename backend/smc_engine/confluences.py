"""
Entry Confluence Detection.

4 confluences:
1. Fair Value Gap (FVG)
2. Order Block (OB)
3. Premium / Discount Zone
4. HTF Point of Interest (POI) Alignment
"""

from dataclasses import dataclass
from datetime import datetime
from typing import List, Literal, Optional, Tuple

import pandas as pd

from smc_engine.structure import BOS, MSS
from smc_engine.sweeps import LiquiditySweep

FVGType = Literal["BULLISH", "BEARISH"]
OBType = Literal["BULLISH", "BEARISH"]
FVGStatus = Literal["OPEN", "MITIGATED", "CLOSED"]
OBStatus = Literal["INTACT", "TESTED", "BROKEN"]
Zone = Literal["DISCOUNT", "PREMIUM", "EQUILIBRIUM"]


# ─── Fair Value Gap ──────────────────────────────────────────────────────────

@dataclass
class FVG:
    fvg_type: FVGType
    fvg_high: float
    fvg_low: float
    fvg_midpoint: float
    formation_time: datetime
    status: FVGStatus = "OPEN"
    is_active: bool = False     # True when price returns into the zone

    def contains(self, price: float) -> bool:
        return self.fvg_low <= price <= self.fvg_high

    def to_dict(self) -> dict:
        return {
            "fvg_type": self.fvg_type,
            "fvg_high": self.fvg_high,
            "fvg_low": self.fvg_low,
            "fvg_midpoint": self.fvg_midpoint,
            "formation_time": self.formation_time.isoformat(),
            "status": self.status,
            "is_active": self.is_active,
        }


def detect_fvgs(df: pd.DataFrame, direction: Optional[str] = None) -> List[FVG]:
    """
    Detect all Fair Value Gaps in the DataFrame.

    Bullish FVG: candle[i-1].high < candle[i+1].low  (gap above — price shot up)
    Bearish FVG: candle[i-1].low > candle[i+1].high  (gap below — price shot down)

    Zero lookahead: we detect FVG at close of candle i+1 (when the pattern is complete).
    """
    fvgs = []
    highs = df["high"].values
    lows = df["low"].values
    times = df.index.tolist()

    for i in range(1, len(df) - 1):
        # Bullish FVG
        if lows[i] > highs[i - 1]:  # gap between candle[i-1].high and candle[i+1].low... wait
            pass  # handled below

    # Re-implement using the spec's indexing:
    # candle[1] = middle candle (the impulse candle)
    # candle[-1] = candle before (i-1)
    # candle[+1] = candle after (i+1) — this is when we DETECT it
    for i in range(1, len(df) - 1):
        prev_high = highs[i - 1]
        prev_low = lows[i - 1]
        next_high = highs[i + 1]
        next_low = lows[i + 1]
        detection_time = times[i + 1]  # we know at close of i+1

        # Bullish FVG: gap up — previous candle high < next candle low
        if prev_high < next_low:
            if direction is None or direction == "BULLISH":
                fvg_low = prev_high
                fvg_high = next_low
                fvgs.append(FVG(
                    fvg_type="BULLISH",
                    fvg_high=float(fvg_high),
                    fvg_low=float(fvg_low),
                    fvg_midpoint=float((fvg_high + fvg_low) / 2),
                    formation_time=detection_time,
                ))

        # Bearish FVG: gap down — previous candle low > next candle high
        if prev_low > next_high:
            if direction is None or direction == "BEARISH":
                fvg_high = prev_low
                fvg_low = next_high
                fvgs.append(FVG(
                    fvg_type="BEARISH",
                    fvg_high=float(fvg_high),
                    fvg_low=float(fvg_low),
                    fvg_midpoint=float((fvg_high + fvg_low) / 2),
                    formation_time=detection_time,
                ))

    return fvgs


def update_fvg_status(fvgs: List[FVG], df: pd.DataFrame) -> List[FVG]:
    """Update FVG statuses based on subsequent price action."""
    for fvg in fvgs:
        if fvg.status == "CLOSED":
            continue
        future = df[df.index > fvg.formation_time]
        if future.empty:
            continue

        for ts, row in future.iterrows():
            if fvg.fvg_type == "BULLISH":
                if row["low"] <= fvg.fvg_low:
                    fvg.status = "CLOSED"
                    break
                elif row["low"] <= fvg.fvg_midpoint:
                    fvg.status = "MITIGATED"
                    fvg.is_active = True
                elif fvg.fvg_low <= row["close"] <= fvg.fvg_high:
                    fvg.is_active = True
            elif fvg.fvg_type == "BEARISH":
                if row["high"] >= fvg.fvg_high:
                    fvg.status = "CLOSED"
                    break
                elif row["high"] >= fvg.fvg_midpoint:
                    fvg.status = "MITIGATED"
                    fvg.is_active = True
                elif fvg.fvg_low <= row["close"] <= fvg.fvg_high:
                    fvg.is_active = True

    return fvgs


def get_active_fvg(
    fvgs: List[FVG],
    current_price: float,
    direction: str,
) -> Optional[FVG]:
    """
    Find the most relevant FVG for limit-order entry.
    For BULLISH: find the highest OPEN/MITIGATED bullish FVG below current price (pullback target).
    For BEARISH: find the lowest OPEN/MITIGATED bearish FVG above current price.
    """
    candidates = [
        f for f in fvgs
        if f.fvg_type == direction
        and f.status in ("OPEN", "MITIGATED")
    ]
    if not candidates:
        return None
    if direction == "BULLISH":
        below = [f for f in candidates if f.fvg_high <= current_price]
        if below:
            return max(below, key=lambda f: f.fvg_high)  # closest below price
        # If no FVG below, take the most recent one
        return max(candidates, key=lambda f: f.formation_time)
    else:
        above = [f for f in candidates if f.fvg_low >= current_price]
        if above:
            return min(above, key=lambda f: f.fvg_low)  # closest above price
        return max(candidates, key=lambda f: f.formation_time)


# ─── Order Block ─────────────────────────────────────────────────────────────

@dataclass
class OrderBlock:
    ob_type: OBType
    ob_high: float
    ob_low: float
    ob_50pct: float
    formation_time: datetime
    status: OBStatus = "INTACT"
    is_active: bool = False
    # Refined zone (if FVG inside OB)
    refined_high: Optional[float] = None
    refined_low: Optional[float] = None

    def contains(self, price: float) -> bool:
        low = self.refined_low if self.refined_low else self.ob_low
        high = self.refined_high if self.refined_high else self.ob_high
        return low <= price <= high

    def entry_price(self) -> float:
        if self.refined_low and self.refined_high:
            return (self.refined_low + self.refined_high) / 2
        return self.ob_50pct

    def to_dict(self) -> dict:
        return {
            "ob_type": self.ob_type,
            "ob_high": self.ob_high,
            "ob_low": self.ob_low,
            "ob_50pct": self.ob_50pct,
            "formation_time": self.formation_time.isoformat(),
            "status": self.status,
            "is_active": self.is_active,
            "refined_high": self.refined_high,
            "refined_low": self.refined_low,
        }


def detect_order_blocks(
    df: pd.DataFrame,
    mss: MSS,
    fvgs: Optional[List[FVG]] = None,
) -> List[OrderBlock]:
    """
    Detect Order Blocks relative to an MSS event.

    Bullish OB: last BEARISH candle before the bullish impulse that caused MSS
    Bearish OB: last BULLISH candle before the bearish impulse that caused MSS
    """
    obs = []
    sweep_time = mss.reference_sweep.sweep_candle_time
    mss_time = mss.mss_candle_time

    # Get candles in the impulse window (between sweep and MSS)
    impulse_df = df[(df.index >= sweep_time) & (df.index <= mss_time)]
    if impulse_df.empty:
        return []

    if mss.direction == "BULLISH":
        # Find last bearish candle (close < open) in impulse
        bearish_candles = impulse_df[impulse_df["close"] < impulse_df["open"]]
        if bearish_candles.empty:
            return []
        ob_candle = bearish_candles.iloc[-1]
        ob_time = bearish_candles.index[-1]

        ob = OrderBlock(
            ob_type="BULLISH",
            ob_high=float(ob_candle["high"]),
            ob_low=float(ob_candle["low"]),
            ob_50pct=float((ob_candle["high"] + ob_candle["low"]) / 2),
            formation_time=ob_time,
        )

    elif mss.direction == "BEARISH":
        bullish_candles = impulse_df[impulse_df["close"] > impulse_df["open"]]
        if bullish_candles.empty:
            return []
        ob_candle = bullish_candles.iloc[-1]
        ob_time = bullish_candles.index[-1]

        ob = OrderBlock(
            ob_type="BEARISH",
            ob_high=float(ob_candle["high"]),
            ob_low=float(ob_candle["low"]),
            ob_50pct=float((ob_candle["high"] + ob_candle["low"]) / 2),
            formation_time=ob_time,
        )
    else:
        return []

    # Refinement: if FVG inside OB, narrow to FVG portion
    if fvgs:
        for fvg in fvgs:
            if (fvg.formation_time >= ob.formation_time and
                    fvg.fvg_low >= ob.ob_low and fvg.fvg_high <= ob.ob_high):
                ob.refined_low = fvg.fvg_low
                ob.refined_high = fvg.fvg_high
                break

    obs.append(ob)
    return obs


def update_ob_status(obs: List[OrderBlock], df: pd.DataFrame) -> List[OrderBlock]:
    """Update OB status based on subsequent price action."""
    for ob in obs:
        if ob.status == "BROKEN":
            continue
        future = df[df.index > ob.formation_time]
        for ts, row in future.iterrows():
            if ob.contains(row["close"]):
                ob.status = "TESTED"
                ob.is_active = True
            if ob.ob_type == "BULLISH" and row["close"] < ob.ob_low:
                ob.status = "BROKEN"
                ob.is_active = False
                break
            elif ob.ob_type == "BEARISH" and row["close"] > ob.ob_high:
                ob.status = "BROKEN"
                ob.is_active = False
                break
    return obs


# ─── Premium / Discount Zone ─────────────────────────────────────────────────

@dataclass
class PremiumDiscount:
    range_high: float
    range_low: float
    equilibrium: float
    current_price: float
    current_zone: Zone
    is_active: bool = False

    def to_dict(self) -> dict:
        return {
            "range_high": self.range_high,
            "range_low": self.range_low,
            "equilibrium": self.equilibrium,
            "current_price": self.current_price,
            "current_zone": self.current_zone,
            "is_active": self.is_active,
        }


def detect_premium_discount(
    sweep: LiquiditySweep,
    bos,  # BOS | None
    current_price: float,
    trade_direction: str,
) -> PremiumDiscount:
    """
    Calculate premium/discount zone. If BOS is not yet confirmed, use sweep extreme as range.
    """
    if bos is not None:
        if trade_direction in ("BULLISH", "LONG"):
            range_high = bos.bos_level
            range_low = sweep.extreme_price
        else:
            range_high = sweep.extreme_price
            range_low = bos.bos_level
    else:
        # No BOS yet — use distance from sweep extreme to current price as range
        if trade_direction in ("BULLISH", "LONG"):
            range_high = current_price
            range_low = sweep.extreme_price
        else:
            range_high = sweep.extreme_price
            range_low = current_price

    if range_high <= range_low:
        return PremiumDiscount(
            range_high=float(range_high),
            range_low=float(range_low),
            equilibrium=float((range_high + range_low) / 2),
            current_price=float(current_price),
            current_zone="EQUILIBRIUM",
            is_active=False,
        )

    equilibrium = (range_high + range_low) / 2
    eq_buffer = (range_high - range_low) * 0.05

    if current_price < equilibrium - eq_buffer:
        zone: Zone = "DISCOUNT"
    elif current_price > equilibrium + eq_buffer:
        zone = "PREMIUM"
    else:
        zone = "EQUILIBRIUM"

    is_active = False
    if trade_direction in ("BULLISH", "LONG"):
        is_active = zone == "DISCOUNT"
    elif trade_direction in ("BEARISH", "SHORT"):
        is_active = zone == "PREMIUM"

    return PremiumDiscount(
        range_high=float(range_high),
        range_low=float(range_low),
        equilibrium=float(equilibrium),
        current_price=float(current_price),
        current_zone=zone,
        is_active=is_active,
    )


# ─── HTF POI Alignment ───────────────────────────────────────────────────────

@dataclass
class HTFPOIAlignment:
    htf_poi_type: str
    htf_poi_high: float
    htf_poi_low: float
    alignment_percentage: float
    is_active: bool = False

    def to_dict(self) -> dict:
        return {
            "htf_poi_type": self.htf_poi_type,
            "htf_poi_high": self.htf_poi_high,
            "htf_poi_low": self.htf_poi_low,
            "alignment_percentage": self.alignment_percentage,
            "is_active": self.is_active,
        }


def detect_htf_poi_alignment(
    ltf_entry_high: float,
    ltf_entry_low: float,
    htf_fvgs: List[FVG],
    htf_obs: List[OrderBlock],
    htf_key_levels: List[dict],
    min_alignment_pct: float = 50.0,
) -> Optional[HTFPOIAlignment]:
    """
    Check if the LTF entry zone meaningfully overlaps with an HTF POI.

    Uses geometric mean of overlap-relative-to-LTF and overlap-relative-to-HTF.
    This prevents huge HTF zones (e.g. 200-pt daily FVG) from trivially giving
    100% alignment with a tiny 5m FVG, which was causing HTF_POI to be always
    active and making the min_confluences filter ineffective.
    """
    ltf_range = ltf_entry_high - ltf_entry_low
    if ltf_range <= 0:
        return None

    best_alignment: Optional[HTFPOIAlignment] = None
    best_pct = 0.0

    def calc_overlap_pct(zone_high: float, zone_low: float) -> float:
        overlap_high = min(ltf_entry_high, zone_high)
        overlap_low = max(ltf_entry_low, zone_low)
        if overlap_high <= overlap_low:
            return 0.0
        overlap = overlap_high - overlap_low
        htf_range = zone_high - zone_low
        if htf_range <= 0:
            return 0.0
        pct_of_ltf = (overlap / ltf_range) * 100
        pct_of_htf = (overlap / htf_range) * 100
        # Geometric mean: both zones must meaningfully contain each other.
        # A tiny LTF zone inside a giant HTF zone scores poorly here (low pct_of_htf).
        return (pct_of_ltf * pct_of_htf) ** 0.5

    # Check HTF FVGs
    for fvg in htf_fvgs:
        if fvg.status == "CLOSED":
            continue
        pct = calc_overlap_pct(fvg.fvg_high, fvg.fvg_low)
        if pct > best_pct:
            best_pct = pct
            best_alignment = HTFPOIAlignment(
                htf_poi_type=f"HTF_FVG_{fvg.fvg_type}",
                htf_poi_high=fvg.fvg_high,
                htf_poi_low=fvg.fvg_low,
                alignment_percentage=pct,
                is_active=pct >= min_alignment_pct,
            )

    # Check HTF OBs
    for ob in htf_obs:
        if ob.status == "BROKEN":
            continue
        pct = calc_overlap_pct(ob.ob_high, ob.ob_low)
        if pct > best_pct:
            best_pct = pct
            best_alignment = HTFPOIAlignment(
                htf_poi_type=f"HTF_OB_{ob.ob_type}",
                htf_poi_high=ob.ob_high,
                htf_poi_low=ob.ob_low,
                alignment_percentage=pct,
                is_active=pct >= min_alignment_pct,
            )

    # Check HTF key levels (PDH, PDL, weekly highs/lows)
    for level in htf_key_levels:
        price = level.get("price", 0)
        level_range = price * 0.002  # 0.2% zone around key level
        pct = calc_overlap_pct(price + level_range, price - level_range)
        if pct > best_pct:
            best_pct = pct
            best_alignment = HTFPOIAlignment(
                htf_poi_type=f"HTF_{level.get('type', 'KEY_LEVEL')}",
                htf_poi_high=price + level_range,
                htf_poi_low=price - level_range,
                alignment_percentage=pct,
                is_active=pct >= min_alignment_pct,
            )

    return best_alignment
