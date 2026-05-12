"""Supply/demand zone strategy — identify zones from impulse moves, trade on return."""

from __future__ import annotations

from datetime import datetime
from typing import List, NamedTuple

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from strategies.models import Signal


class _Zone(NamedTuple):
    zone_high: float
    zone_low: float
    impulse_size: float
    formed_idx: int
    touches: int


class SupplyDemandStrategy(BaseStrategy):

    @classmethod
    def default_config(cls) -> dict:
        return {
            "zone_lookback": 50,
            "min_impulse_atr_mult": 2.0,
            "zone_freshness_max": 3,
            "atr_period": 14,
            "sl_atr_mult": 0.5,
        }

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        cfg = self.config
        df = df.copy()
        df["atr"] = self._atr(df, cfg["atr_period"])
        df["body"] = (df["close"] - df["open"]).abs()
        return df

    def generate_signals(self, df: pd.DataFrame) -> List[Signal]:
        df = self.calculate_indicators(df)
        cfg = self.config
        signals: List[Signal] = []

        min_rows = cfg["zone_lookback"] + cfg["atr_period"] + 2
        if len(df) < min_rows:
            return signals

        for i in range(cfg["zone_lookback"] + 1, len(df)):
            atr = df["atr"].iat[i]
            if pd.isna(atr) or atr <= 0:
                continue

            # Scan for demand and supply zones
            sig = self._check_demand(df, i, cfg, atr)
            if sig is not None:
                signals.append(sig)

            sig = self._check_supply(df, i, cfg, atr)
            if sig is not None:
                signals.append(sig)

        return signals

    def _find_demand_zones(self, df: pd.DataFrame, end_idx: int, cfg: dict, atr: float) -> List[_Zone]:
        """Find demand zones in the lookback window ending before end_idx."""
        zones: List[_Zone] = []
        start = max(0, end_idx - cfg["zone_lookback"])

        for j in range(start, end_idx - 1):
            body = df["body"].iat[j]
            local_atr = df["atr"].iat[j]
            if pd.isna(local_atr) or local_atr <= 0:
                continue

            # Small-body consolidation candle
            if body > 0.3 * local_atr:
                continue

            # Impulse up after consolidation
            impulse = df["close"].iat[j + 1] - df["close"].iat[j]
            if impulse < cfg["min_impulse_atr_mult"] * local_atr:
                continue

            zone_high = df["high"].iat[j]
            zone_low = df["low"].iat[j]

            # Count touches
            touches = 0
            for k in range(j + 2, end_idx):
                if df["low"].iat[k] <= zone_high:
                    touches += 1

            if touches <= cfg["zone_freshness_max"]:
                zones.append(_Zone(zone_high, zone_low, impulse, j, touches))

        return zones

    def _find_supply_zones(self, df: pd.DataFrame, end_idx: int, cfg: dict, atr: float) -> List[_Zone]:
        """Find supply zones (mirror of demand)."""
        zones: List[_Zone] = []
        start = max(0, end_idx - cfg["zone_lookback"])

        for j in range(start, end_idx - 1):
            body = df["body"].iat[j]
            local_atr = df["atr"].iat[j]
            if pd.isna(local_atr) or local_atr <= 0:
                continue

            if body > 0.3 * local_atr:
                continue

            # Impulse down after consolidation
            impulse = df["close"].iat[j] - df["close"].iat[j + 1]
            if impulse < cfg["min_impulse_atr_mult"] * local_atr:
                continue

            zone_high = df["high"].iat[j]
            zone_low = df["low"].iat[j]

            touches = 0
            for k in range(j + 2, end_idx):
                if df["high"].iat[k] >= zone_low:
                    touches += 1

            if touches <= cfg["zone_freshness_max"]:
                zones.append(_Zone(zone_high, zone_low, impulse, j, touches))

        return zones

    def _check_demand(self, df: pd.DataFrame, i: int, cfg: dict, atr: float) -> Signal | None:
        """LONG signal when price enters a valid demand zone."""
        cur_low = df["low"].iat[i]
        cur_close = df["close"].iat[i]

        zones = self._find_demand_zones(df, i, cfg, atr)
        if not zones:
            return None

        for zone in zones:
            if cur_low <= zone.zone_high and cur_close >= zone.zone_low:
                score = 50
                reasons = [f"Demand zone {zone.zone_low:.2f}-{zone.zone_high:.2f}"]

                if zone.touches == 0:
                    score += 20
                    reasons.append("First touch of zone")
                local_atr = df["atr"].iat[zone.formed_idx]
                if not pd.isna(local_atr) and zone.impulse_size >= 3.0 * local_atr:
                    score += 20
                    reasons.append(f"Strong impulse ({zone.impulse_size:.2f} >= 3x ATR)")

                # HTF alignment placeholder
                reasons.append(f"Zone touched {zone.touches} time(s)")

                entry = zone.zone_high
                sl = zone.zone_low - cfg["sl_atr_mult"] * atr
                tp1, tp2, tp3 = self._rr_targets(entry, sl)
                ts = df["timestamp"].iat[i] if "timestamp" in df.columns else datetime.utcnow()

                return Signal(
                    strategy_name="supply_demand",
                    direction="LONG",
                    entry=round(entry, 4),
                    sl=round(sl, 4),
                    tp1=round(tp1, 4),
                    tp2=round(tp2, 4),
                    tp3=round(tp3, 4),
                    confluence_score=min(score, 100),
                    reason="; ".join(reasons),
                    timestamp=ts,
                    timeframe=cfg.get("timeframe", "5m"),
                    symbol=cfg.get("symbol", "NQ1!"),
                )

        return None

    def _check_supply(self, df: pd.DataFrame, i: int, cfg: dict, atr: float) -> Signal | None:
        """SHORT signal when price enters a valid supply zone."""
        cur_high = df["high"].iat[i]
        cur_close = df["close"].iat[i]

        zones = self._find_supply_zones(df, i, cfg, atr)
        if not zones:
            return None

        for zone in zones:
            if cur_high >= zone.zone_low and cur_close <= zone.zone_high:
                score = 50
                reasons = [f"Supply zone {zone.zone_low:.2f}-{zone.zone_high:.2f}"]

                if zone.touches == 0:
                    score += 20
                    reasons.append("First touch of zone")
                local_atr = df["atr"].iat[zone.formed_idx]
                if not pd.isna(local_atr) and zone.impulse_size >= 3.0 * local_atr:
                    score += 20
                    reasons.append(f"Strong impulse ({zone.impulse_size:.2f} >= 3x ATR)")

                reasons.append(f"Zone touched {zone.touches} time(s)")

                entry = zone.zone_low
                sl = zone.zone_high + cfg["sl_atr_mult"] * atr
                tp1, tp2, tp3 = self._rr_targets(entry, sl)
                ts = df["timestamp"].iat[i] if "timestamp" in df.columns else datetime.utcnow()

                return Signal(
                    strategy_name="supply_demand",
                    direction="SHORT",
                    entry=round(entry, 4),
                    sl=round(sl, 4),
                    tp1=round(tp1, 4),
                    tp2=round(tp2, 4),
                    tp3=round(tp3, 4),
                    confluence_score=min(score, 100),
                    reason="; ".join(reasons),
                    timestamp=ts,
                    timeframe=cfg.get("timeframe", "5m"),
                    symbol=cfg.get("symbol", "NQ1!"),
                )

        return None
