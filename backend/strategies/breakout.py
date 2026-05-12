"""Consolidation-range breakout strategy with volume confirmation."""

from __future__ import annotations

from datetime import datetime
from typing import List

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from strategies.models import Signal


class BreakoutStrategy(BaseStrategy):

    @classmethod
    def default_config(cls) -> dict:
        return {
            "consolidation_candles": 15,
            "min_range_atr_mult": 0.3,
            "max_range_atr_mult": 2.5,
            "volume_surge_mult": 1.5,
            "require_volume_surge": False,
            "atr_period": 14,
            "sl_atr_mult": 0.5,
        }

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        cfg = self.config
        df = df.copy()
        df["atr"] = self._atr(df, cfg["atr_period"])
        return df

    def _has_volume_data(self, df: pd.DataFrame) -> bool:
        """Check if volume data is usable (not all zeros or NaN)."""
        if "volume" not in df.columns:
            return False
        vol = df["volume"]
        if vol.isna().all():
            return False
        if vol.sum() == 0:
            return False
        return True

    def _consolidation_quality(self, window: pd.DataFrame, atr: float) -> bool:
        """At least 60% of candles must have bodies < 0.5 * ATR."""
        bodies = (window["close"] - window["open"]).abs()
        threshold = 0.5 * atr
        qualifying = (bodies < threshold).sum()
        required = len(window) * 0.6
        return qualifying >= required

    def generate_signals(self, df: pd.DataFrame) -> List[Signal]:
        df = self.calculate_indicators(df)
        cfg = self.config
        signals: List[Signal] = []
        n_cons = cfg["consolidation_candles"]
        has_vol = self._has_volume_data(df)

        min_rows = n_cons + cfg["atr_period"] + 2
        if len(df) < min_rows:
            return signals

        for i in range(n_cons + 1, len(df)):
            atr = df["atr"].iat[i]
            if pd.isna(atr) or atr <= 0:
                continue

            window = df.iloc[i - n_cons: i]
            range_high = window["high"].max()
            range_low = window["low"].min()
            range_size = range_high - range_low

            # Range must be real consolidation
            if range_size < cfg["min_range_atr_mult"] * atr:
                continue
            if range_size > cfg["max_range_atr_mult"] * atr:
                continue

            # Fix 5: consolidation quality check
            if not self._consolidation_quality(window, atr):
                continue

            # Volume data
            vol_ratio = 0.0
            if has_vol:
                avg_vol = window["volume"].mean()
                cur_vol = df["volume"].iat[i]
                vol_ratio = cur_vol / avg_vol if avg_vol > 0 else 0

            cur_close = df["close"].iat[i]

            # If require_volume_surge is True, gate entry on volume
            if cfg["require_volume_surge"] and vol_ratio < cfg["volume_surge_mult"]:
                vol_gate = False
            else:
                vol_gate = True

            # --- LONG breakout ---
            if cur_close > range_high and vol_gate:
                score = 30
                reasons: list[str] = []

                # Fix 1: limit entry at range_high + 0.25
                entry = range_high + 0.25

                # Fix 3: SL = range_low - 0.5 * ATR
                sl = range_low - cfg["sl_atr_mult"] * atr
                sl_distance = abs(entry - sl)

                # Fix 2: tighter TP targets (1R, 2R, 3R)
                tp1 = entry + 1.0 * sl_distance
                tp2 = entry + 2.0 * sl_distance
                tp3 = entry + 3.0 * sl_distance

                # Volume scoring (bonus only, not gate)
                vol_status = "skipped (no data)"
                if has_vol:
                    if vol_ratio >= cfg["volume_surge_mult"]:
                        score += 25
                        vol_status = f"surge {vol_ratio:.1f}x"
                        if vol_ratio > 2.0:
                            vol_status = f"strong surge {vol_ratio:.1f}x (>2x)"
                    else:
                        vol_status = f"normal {vol_ratio:.1f}x"

                if range_size < 1.0 * atr:
                    score += 25

                # Clean breakout: 3 candles closed below range high
                pre = df.iloc[max(0, i - 3): i]
                if len(pre) == 3 and (pre["close"] < range_high).all():
                    score += 20

                # Fix 7: detailed reason string
                reasons = [
                    f"LONG breakout above {range_high:.2f}",
                    f"range [{range_low:.2f} - {range_high:.2f}]",
                    f"ATR={atr:.2f}",
                    f"volume: {vol_status}",
                    f"SL dist={sl_distance:.2f}pts",
                    f"TP1={tp1:.2f} TP2={tp2:.2f} TP3={tp3:.2f}",
                ]

                ts = df["timestamp"].iat[i] if "timestamp" in df.columns else datetime.utcnow()

                signals.append(Signal(
                    strategy_name="breakout",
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
                ))

            # --- SHORT breakout ---
            elif cur_close < range_low and vol_gate:
                score = 30

                # Fix 1: limit entry at range_low - 0.25
                entry = range_low - 0.25

                # Fix 3: SL = range_high + 0.5 * ATR
                sl = range_high + cfg["sl_atr_mult"] * atr
                sl_distance = abs(entry - sl)

                # Fix 2: tighter TP targets (1R, 2R, 3R)
                tp1 = entry - 1.0 * sl_distance
                tp2 = entry - 2.0 * sl_distance
                tp3 = entry - 3.0 * sl_distance

                # Volume scoring (bonus only)
                vol_status = "skipped (no data)"
                if has_vol:
                    if vol_ratio >= cfg["volume_surge_mult"]:
                        score += 25
                        vol_status = f"surge {vol_ratio:.1f}x"
                        if vol_ratio > 2.0:
                            vol_status = f"strong surge {vol_ratio:.1f}x (>2x)"
                    else:
                        vol_status = f"normal {vol_ratio:.1f}x"

                if range_size < 1.0 * atr:
                    score += 25

                pre = df.iloc[max(0, i - 3): i]
                if len(pre) == 3 and (pre["close"] > range_low).all():
                    score += 20

                # Fix 7: detailed reason string
                reasons = [
                    f"SHORT breakdown below {range_low:.2f}",
                    f"range [{range_low:.2f} - {range_high:.2f}]",
                    f"ATR={atr:.2f}",
                    f"volume: {vol_status}",
                    f"SL dist={sl_distance:.2f}pts",
                    f"TP1={tp1:.2f} TP2={tp2:.2f} TP3={tp3:.2f}",
                ]

                ts = df["timestamp"].iat[i] if "timestamp" in df.columns else datetime.utcnow()

                signals.append(Signal(
                    strategy_name="breakout",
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
                ))

        return signals
