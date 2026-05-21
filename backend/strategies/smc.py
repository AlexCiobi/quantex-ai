"""Smart Money Concepts (SMC) strategy — liquidity sweep + BOS + confluences."""

from __future__ import annotations

from datetime import datetime
from typing import List

import pandas as pd

from strategies.base import BaseStrategy
from strategies.models import Signal


class SMCStrategy(BaseStrategy):

    @classmethod
    def default_config(cls) -> dict:
        return {
            "swing_lookback": 10,
            "sweep_lookback": 5,   # candles to look back for the liquidity sweep
            "fvg_min_gap_atr": 0.3,
            "ob_lookback": 5,
            "min_confluence": 1,   # 1 of: FVG, OB, momentum
            "atr_period": 14,
            "sl_atr_mult": 1.0,
        }

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        cfg = self.config
        df = df.copy()
        df["atr"] = self._atr(df, cfg["atr_period"])
        return df

    def generate_signals(self, df: pd.DataFrame) -> List[Signal]:
        df = self.calculate_indicators(df)
        cfg = self.config
        signals: List[Signal] = []

        min_rows = cfg["swing_lookback"] + cfg.get("sweep_lookback", 5) + cfg["atr_period"] + 5
        if len(df) < min_rows:
            return signals

        for i in range(min_rows, len(df)):
            atr_val = df["atr"].iat[i]
            if pd.isna(atr_val) or atr_val <= 0:
                continue

            sig = self._check_long(df, i, cfg, atr_val)
            if sig is not None:
                signals.append(sig)
                continue  # one signal per candle

            sig = self._check_short(df, i, cfg, atr_val)
            if sig is not None:
                signals.append(sig)

        return signals

    # ------------------------------------------------------------------
    # LONG: sweep below swing_low in recent candles + BOS above swing_high now
    # ------------------------------------------------------------------

    def _check_long(self, df: pd.DataFrame, i: int, cfg: dict, atr: float) -> Signal | None:
        swing_lb = cfg["swing_lookback"]
        sweep_lb = cfg.get("sweep_lookback", 5)

        # 1. Older window defines structure (swing range)
        struct_start = max(0, i - swing_lb - sweep_lb)
        struct_end   = i - sweep_lb
        if struct_end - struct_start < 3:
            return None

        structure  = df.iloc[struct_start:struct_end]
        swing_low  = structure["low"].min()
        swing_high = structure["high"].max()

        if swing_high - swing_low < atr * 0.3:
            return None

        # 2. Liquidity sweep in recent candles (before current)
        sweep_win = df.iloc[max(0, i - sweep_lb): i]
        sweep_found = any(
            row["low"] < swing_low and row["close"] > swing_low
            for _, row in sweep_win.iterrows()
        )
        if not sweep_found:
            return None

        # 3. BOS: current candle closes above swing high
        cur_close = df["close"].iat[i]
        cur_open  = df["open"].iat[i]

        if cur_close <= swing_high:
            return None

        # 4. Confluences
        confluences = 0
        reasons: list[str] = []

        # a) Bullish FVG between candle[i-2] high and candle[i] low
        if i >= 2:
            gap_low  = df["high"].iat[i - 2]
            gap_high = df["low"].iat[i]
            if gap_high > gap_low and (gap_high - gap_low) > cfg["fvg_min_gap_atr"] * atr:
                confluences += 1
                reasons.append("Bullish FVG")

        # b) Most recent bearish candle in ob_lookback acts as demand OB
        ob_low = None
        ob_start = max(0, i - cfg["ob_lookback"])
        for j in range(i - 1, ob_start - 1, -1):
            if df["close"].iat[j] < df["open"].iat[j]:
                ob_high_j = df["high"].iat[j]
                ob_low_j  = df["low"].iat[j]
                confluences += 1
                ob_low = ob_low_j
                reasons.append(f"Bullish OB ({ob_low_j:.2f}-{ob_high_j:.2f})")
                break

        # c) Bullish momentum
        if cur_close > cur_open:
            confluences += 1
            reasons.append("Bullish momentum")

        if confluences < cfg["min_confluence"]:
            return None

        # 5. Entry, SL, TP
        entry    = cur_close
        sl_base  = ob_low if ob_low is not None else swing_low
        sl       = sl_base - cfg["sl_atr_mult"] * atr

        if entry <= sl:
            return None

        score = min(40 + 20 * confluences, 100)
        tp1, tp2, tp3 = self._rr_targets(entry, sl)

        reason = (
            f"Liquidity sweep below {swing_low:.2f}, "
            f"BOS above {swing_high:.2f}. "
            f"Confluences: {', '.join(reasons) if reasons else 'none'}."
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
    # SHORT: sweep above swing_high in recent candles + BOS below swing_low now
    # ------------------------------------------------------------------

    def _check_short(self, df: pd.DataFrame, i: int, cfg: dict, atr: float) -> Signal | None:
        swing_lb = cfg["swing_lookback"]
        sweep_lb = cfg.get("sweep_lookback", 5)

        struct_start = max(0, i - swing_lb - sweep_lb)
        struct_end   = i - sweep_lb
        if struct_end - struct_start < 3:
            return None

        structure  = df.iloc[struct_start:struct_end]
        swing_low  = structure["low"].min()
        swing_high = structure["high"].max()

        if swing_high - swing_low < atr * 0.3:
            return None

        # 2. Liquidity sweep above swing_high in recent candles
        sweep_win = df.iloc[max(0, i - sweep_lb): i]
        sweep_found = any(
            row["high"] > swing_high and row["close"] < swing_high
            for _, row in sweep_win.iterrows()
        )
        if not sweep_found:
            return None

        # 3. BOS: current candle closes below swing low
        cur_close = df["close"].iat[i]
        cur_open  = df["open"].iat[i]

        if cur_close >= swing_low:
            return None

        # 4. Confluences
        confluences = 0
        reasons: list[str] = []

        # a) Bearish FVG between candle[i-2] low and candle[i] high
        if i >= 2:
            gap_high = df["low"].iat[i - 2]
            gap_low  = df["high"].iat[i]
            if gap_high > gap_low and (gap_high - gap_low) > cfg["fvg_min_gap_atr"] * atr:
                confluences += 1
                reasons.append("Bearish FVG")

        # b) Most recent bullish candle in ob_lookback acts as supply OB
        ob_high = None
        ob_start = max(0, i - cfg["ob_lookback"])
        for j in range(i - 1, ob_start - 1, -1):
            if df["close"].iat[j] > df["open"].iat[j]:
                ob_high_j = df["high"].iat[j]
                ob_low_j  = df["low"].iat[j]
                confluences += 1
                ob_high = ob_high_j
                reasons.append(f"Bearish OB ({ob_low_j:.2f}-{ob_high_j:.2f})")
                break

        # c) Bearish momentum
        if cur_close < cur_open:
            confluences += 1
            reasons.append("Bearish momentum")

        if confluences < cfg["min_confluence"]:
            return None

        entry   = cur_close
        sl_base = ob_high if ob_high is not None else swing_high
        sl      = sl_base + cfg["sl_atr_mult"] * atr

        if sl <= entry:
            return None

        score = min(40 + 20 * confluences, 100)
        tp1, tp2, tp3 = self._rr_targets(entry, sl)

        reason = (
            f"Liquidity sweep above {swing_high:.2f}, "
            f"BOS below {swing_low:.2f}. "
            f"Confluences: {', '.join(reasons) if reasons else 'none'}."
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
