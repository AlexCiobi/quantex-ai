"""
Supply & Demand Zone detection for SmartFlow AI.

Zones are identified by the classic S&D pattern:
  DBR (Drop-Base-Rally)  → DEMAND zone
  RBD (Rally-Base-Drop)  → SUPPLY zone

The "base" is the consolidation area just before the explosive departure move.
The explosive candle must have a body exceeding min_move_atr_mult × ATR.

Zero-lookahead guarantee: detect_zones() starts its scan at index len(df)-2,
so the current (last) candle is never used as a zone origin.  It is safe to
pass ltf_window that includes the current candle.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, List, Optional

import pandas as pd


# ── Zone dataclass ────────────────────────────────────────────────────────────

@dataclass
class Zone:
    """A detected Supply or Demand zone."""
    zone_id: str
    zone_type: str          # "DEMAND" | "SUPPLY"
    pattern: str            # "DBR" | "RBD"
    proximal: float         # near edge (closest to current price at time of test)
    distal: float           # far edge (beyond which zone is considered broken)
    origin_time: Any        # pandas Timestamp of explosive departure candle
    base_candles: int       # number of base candles in the zone
    move_atr_mult: float    # departure strength (body / ATR)
    is_fresh: bool          # True = price has not touched zone since creation
    touch_count: int        # times price entered zone after creation
    atr_at_creation: float
    zone_height: float      # abs(proximal - distal), always positive


# ── ATR helper ────────────────────────────────────────────────────────────────

def _calc_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Wilder ATR."""
    high       = df["high"]
    low        = df["low"]
    prev_close = df["close"].shift(1)
    tr = pd.concat(
        [high - low, (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return tr.ewm(com=period - 1, adjust=False).mean()


# ── Zone detection ────────────────────────────────────────────────────────────

def detect_zones(
    df: pd.DataFrame,
    min_base_candles: int = 1,
    max_base_candles: int = 5,
    min_move_atr_mult: float = 1.5,
    max_base_body_atr_mult: float = 0.5,
    atr_period: int = 14,
    max_zones: int = 20,
) -> List[Zone]:
    """
    Detect supply and demand zones from an OHLCV dataframe.

    Scans from the most recent candle backwards (skipping the last candle for
    zero-lookahead safety).  Returns zones sorted by recency (most recent first).

    Algorithm for each explosive candle found at index i:
      1. body > min_move_atr_mult × ATR[i]
      2. Scan back for consecutive base candles (body ≤ max_base_body_atr_mult × ATR)
      3. min_base_candles ≤ base_count ≤ max_base_candles
      4. Explosive candle closes beyond the base high/low (genuine departure)
      5. Freshness: count how many post-zone candles re-entered the base
      6. Broken zones (price closed beyond distal after creation) are excluded
    """
    min_len = atr_period + max_base_candles + 2
    if len(df) < min_len:
        return []

    atr    = _calc_atr(df, atr_period)
    zones: List[Zone] = []

    # Skip the last candle (current bar, possibly incomplete)
    for i in range(len(df) - 2, atr_period + max_base_candles - 1, -1):
        if len(zones) >= max_zones:
            break

        candle = df.iloc[i]
        body   = abs(float(candle["close"]) - float(candle["open"]))
        atr_i  = float(atr.iloc[i])

        if atr_i == 0:
            continue

        is_bullish_exp = body > min_move_atr_mult * atr_i and candle["close"] > candle["open"]
        is_bearish_exp = body > min_move_atr_mult * atr_i and candle["close"] < candle["open"]

        if not (is_bullish_exp or is_bearish_exp):
            continue

        # ── Scan back for consecutive base candles ─────────────────────────
        base_indices: List[int] = []
        for j in range(i - 1, max(i - max_base_candles - 1, atr_period - 1), -1):
            bc      = df.iloc[j]
            bc_body = abs(float(bc["close"]) - float(bc["open"]))
            bc_atr  = float(atr.iloc[j])
            if bc_atr > 0 and bc_body <= max_base_body_atr_mult * bc_atr:
                base_indices.append(j)
            else:
                break   # non-base candle ends the search

        if len(base_indices) < min_base_candles:
            continue

        # ── Zone boundaries from base candles ──────────────────────────────
        base_slice = df.iloc[min(base_indices): max(base_indices) + 1]
        zone_high  = float(base_slice["high"].max())
        zone_low   = float(base_slice["low"].min())

        if is_bullish_exp:
            # Demand zone: explosive candle must close above base high
            if float(candle["close"]) <= zone_high:
                continue
            zone_type = "DEMAND"
            pattern   = "DBR"
            proximal  = zone_high   # near edge (price approaches from above)
            distal    = zone_low    # far edge
        else:
            # Supply zone: explosive candle must close below base low
            if float(candle["close"]) >= zone_low:
                continue
            zone_type = "SUPPLY"
            pattern   = "RBD"
            proximal  = zone_low    # near edge (price approaches from below)
            distal    = zone_high   # far edge

        # ── Freshness & broken check from candles after departure ──────────
        post = df.iloc[i + 1:]

        if zone_type == "DEMAND":
            broken  = bool((post["close"] < distal).any())
            touches = int((post["low"] <= proximal).sum())
        else:
            broken  = bool((post["close"] > distal).any())
            touches = int((post["high"] >= proximal).sum())

        if broken:
            continue    # zone mitigated — discard

        zones.append(Zone(
            zone_id         = str(uuid.uuid4()),
            zone_type       = zone_type,
            pattern         = pattern,
            proximal        = round(proximal, 4),
            distal          = round(distal, 4),
            origin_time     = df.index[i],
            base_candles    = len(base_indices),
            move_atr_mult   = round(body / atr_i, 2),
            is_fresh        = (touches == 0),
            touch_count     = touches,
            atr_at_creation = round(atr_i, 4),
            zone_height     = round(zone_high - zone_low, 4),
        ))

    return zones


# ── Zone lookup ───────────────────────────────────────────────────────────────

def get_zone_at_price(
    zones: List[Zone],
    current_price: float,
    atr: float,
    tolerance_atr_mult: float = 0.5,
) -> Optional[Zone]:
    """
    Return the best zone near current_price (fresh preferred, then strongest).

    For DEMAND: price is at or slightly above proximal (approaching from above).
    For SUPPLY: price is at or slightly below proximal (approaching from below).

    "Near" = within tolerance_atr_mult × ATR of the proximal line.
    """
    if not zones or atr == 0:
        return None

    tolerance  = atr * tolerance_atr_mult
    candidates: List[Zone] = []

    for zone in zones:
        if zone.zone_type == "DEMAND":
            # Price at or above zone proximal but not below distal
            if zone.distal <= current_price <= zone.proximal + tolerance:
                candidates.append(zone)
        else:   # SUPPLY
            # Price at or below zone proximal but not above distal
            if zone.proximal - tolerance <= current_price <= zone.distal:
                candidates.append(zone)

    if not candidates:
        return None

    # Fresh zones first; among equal freshness prefer strongest departure
    candidates.sort(key=lambda z: (not z.is_fresh, -z.move_atr_mult))
    return candidates[0]
