"""Smart Money Concepts (SMC) strategy — liquidity sweep + MSS + BOS + confluences."""

from __future__ import annotations

from datetime import datetime
from typing import List

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from strategies.models import Signal


class SMCStrategy(BaseStrategy):

    @classmethod
    def default_config(cls) -> dict:
        return {
            "swing_lookback": 10,
            "fvg_min_gap_atr": 0.3,
            "ob_lookback": 5,
            "min_confluence": 2,
            "atr_period": 14,
            "sl_atr_mult": 1.0,
        }

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        cfg = self.config
        df = df.copy()
        df["atr"] = self._atr(df, cfg["atr_period"])

        lookback = cfg["swing_lookback"]
        df["swing_low"] = df["low"].rolling(lookback, min_periods=lookback).min().shift(1)
        df["swing_high"] = df["high"].rolling(lookback, min_periods=lookback).max().shift(1)
        return df

    def generate_signals(self, df: pd.DataFrame) -> List[Signal]:
        df = self.calculate_indicators(df)
        cfg = self.config
        signals: List[Signal] = []

        if len(df) < cfg["swing_lookback"] + cfg["atr_period"] + 5:
            return signals

        # Vectorise detection helpers — then iterate only over candidate rows
        prev_close = df["close"].shift(1)
        prev_high = df["high"].shift(1)
        prev_low = df["low"].shift(1)

        for direction in ("LONG", "SHORT"):
            signals.extend(self._scan_direction(df, direction, cfg, prev_close, prev_high, prev_low))

        return signals

    def _scan_direction(
        self,
        df: pd.DataFrame,
        direction: str,
        cfg: dict,
        prev_close: pd.Series,
        prev_high: pd.Series,
        prev_low: pd.Series,
    ) -> List[Signal]:
        signals: List[Signal] = []
        lookback = cfg["swing_lookback"]
        n = len(df)

        for i in range(lookback + 5, n):
            atr_val = df["atr"].iat[i]
            if pd.isna(atr_val) or atr_val <= 0:
                continue

            if direction == "LONG":
                sig = self._check_long(df, i, cfg, atr_val)
            else:
                sig = self._check_short(df, i, cfg, atr_val)

            if sig is not None:
                signals.append(sig)

        return signals

    # ------------------------------------------------------------------
    # LONG
    # ------------------------------------------------------------------

    def _check_long(self, df: pd.DataFrame, i: int, cfg: dict, atr: float) -> Signal | None:
        lookback = cfg["swing_lookback"]
        # Swing range from lookback window EXCLUDING the MSS candle (i-1)
        window = df.iloc[max(0, i - lookback): i - 1]
        if len(window) < 2:
            return None

        swing_low = window["low"].min()
        swing_high = window["high"].max()

        # Step 1 — Liquidity sweep: wick below swing low, close above
        cur_low = df["low"].iat[i]
        cur_close = df["close"].iat[i]
        if not (cur_low < swing_low and cur_close > swing_low):
            return None

        # Step 2 — MSS: previous candle closed above most-recent swing high
        prev_close_val = df["close"].iat[i - 1]
        if not (prev_close_val > swing_high):
            return None

        # Step 3 — BOS: current close above swing high (confirms)
        if not (cur_close > swing_high):
            return None

        # Step 4 — Confluences
        confluences = 0
        reasons: list[str] = []

        # a) Bullish FVG
        fvg_entry = None
        if i >= 2:
            gap_low = df["high"].iat[i - 2]
            gap_high = df["low"].iat[i]
            gap_size = gap_high - gap_low
            if gap_size > cfg["fvg_min_gap_atr"] * atr:
                confluences += 1
                fvg_entry = (gap_low + gap_high) / 2
                reasons.append(f"Bullish FVG ({gap_low:.2f}-{gap_high:.2f})")

        # b) Order Block
        ob_entry = None
        ob_low = None
        ob_start = max(0, i - cfg["ob_lookback"])
        for j in range(i - 1, ob_start - 1, -1):
            if df["close"].iat[j] < df["open"].iat[j]:  # bearish candle
                ob_high = df["high"].iat[j]
                ob_low_j = df["low"].iat[j]
                if cur_close >= ob_low_j and cur_low <= ob_high:
                    confluences += 1
                    ob_entry = (ob_high + ob_low_j) / 2
                    ob_low = ob_low_j
                    reasons.append(f"Bullish OB ({ob_low_j:.2f}-{ob_high:.2f})")
                    break

        # c) Discount zone
        swing_range = swing_high - swing_low
        mid_point = swing_low + swing_range * 0.5
        if cur_close < mid_point:
            confluences += 1
            reasons.append(f"Discount zone (price {cur_close:.2f} < midpoint {mid_point:.2f})")

        if confluences < cfg["min_confluence"]:
            return None

        # Step 5 — Entry
        entry = fvg_entry if fvg_entry is not None else (ob_entry if ob_entry is not None else cur_close)

        # Step 6 — SL
        sl_base = ob_low if ob_low is not None else swing_low
        sl = sl_base - cfg["sl_atr_mult"] * atr

        # Step 7 — Score & targets
        score = min(40 + 20 * confluences, 100)
        tp1, tp2, tp3 = self._rr_targets(entry, sl)

        reason = (
            f"Liquidity sweep below {swing_low:.2f}, "
            f"MSS above {swing_high:.2f}, BOS confirmed. "
            f"Confluences: {', '.join(reasons)}."
        )

        ts = df["timestamp"].iat[i] if "timestamp" in df.columns else datetime.utcnow()

        return Signal(
            strategy_name="smc",
            direction="LONG",
            entry=round(entry, 4),
            sl=round(sl, 4),
            tp1=round(tp1, 4),
            tp2=round(tp2, 4),
            tp3=round(tp3, 4),
            confluence_score=score,
            reason=reason,
            timestamp=ts,
            timeframe=cfg.get("timeframe", "5m"),
            symbol=cfg.get("symbol", "NQ1!"),
        )

    # ------------------------------------------------------------------
    # SHORT (mirror of LONG)
    # ------------------------------------------------------------------

    def _check_short(self, df: pd.DataFrame, i: int, cfg: dict, atr: float) -> Signal | None:
        lookback = cfg["swing_lookback"]
        # Exclude MSS candle (i-1) from swing calculation
        window = df.iloc[max(0, i - lookback): i - 1]
        if len(window) < 2:
            return None

        swing_low = window["low"].min()
        swing_high = window["high"].max()

        # Step 1 — Liquidity sweep above swing high
        cur_high = df["high"].iat[i]
        cur_close = df["close"].iat[i]
        if not (cur_high > swing_high and cur_close < swing_high):
            return None

        # Step 2 — MSS: prev candle closed below swing low
        prev_close_val = df["close"].iat[i - 1]
        if not (prev_close_val < swing_low):
            return None

        # Step 3 — BOS
        if not (cur_close < swing_low):
            return None

        # Step 4 — Confluences
        confluences = 0
        reasons: list[str] = []

        # a) Bearish FVG
        fvg_entry = None
        if i >= 2:
            gap_high = df["low"].iat[i - 2]
            gap_low = df["high"].iat[i]
            gap_size = gap_high - gap_low
            if gap_size > cfg["fvg_min_gap_atr"] * atr:
                confluences += 1
                fvg_entry = (gap_low + gap_high) / 2
                reasons.append(f"Bearish FVG ({gap_low:.2f}-{gap_high:.2f})")

        # b) Order Block (bullish candle before bearish impulse)
        ob_entry = None
        ob_high = None
        ob_start = max(0, i - cfg["ob_lookback"])
        for j in range(i - 1, ob_start - 1, -1):
            if df["close"].iat[j] > df["open"].iat[j]:  # bullish candle
                ob_high_j = df["high"].iat[j]
                ob_low_j = df["low"].iat[j]
                if cur_close <= ob_high_j and cur_high >= ob_low_j:
                    confluences += 1
                    ob_entry = (ob_high_j + ob_low_j) / 2
                    ob_high = ob_high_j
                    reasons.append(f"Bearish OB ({ob_low_j:.2f}-{ob_high_j:.2f})")
                    break

        # c) Premium zone
        swing_range = swing_high - swing_low
        mid_point = swing_low + swing_range * 0.5
        if cur_close > mid_point:
            confluences += 1
            reasons.append(f"Premium zone (price {cur_close:.2f} > midpoint {mid_point:.2f})")

        if confluences < cfg["min_confluence"]:
            return None

        entry = fvg_entry if fvg_entry is not None else (ob_entry if ob_entry is not None else cur_close)
        sl_base = ob_high if ob_high is not None else swing_high
        sl = sl_base + cfg["sl_atr_mult"] * atr

        score = min(40 + 20 * confluences, 100)
        tp1, tp2, tp3 = self._rr_targets(entry, sl)

        reason = (
            f"Liquidity sweep above {swing_high:.2f}, "
            f"MSS below {swing_low:.2f}, BOS confirmed. "
            f"Confluences: {', '.join(reasons)}."
        )

        ts = df["timestamp"].iat[i] if "timestamp" in df.columns else datetime.utcnow()

        return Signal(
            strategy_name="smc",
            direction="SHORT",
            entry=round(entry, 4),
            sl=round(sl, 4),
            tp1=round(tp1, 4),
            tp2=round(tp2, 4),
            tp3=round(tp3, 4),
            confluence_score=score,
            reason=reason,
            timestamp=ts,
            timeframe=cfg.get("timeframe", "5m"),
            symbol=cfg.get("symbol", "NQ1!"),
        )
