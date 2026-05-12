"""EMA-trend + RSI pullback continuation strategy."""

from __future__ import annotations

from datetime import datetime
from typing import List

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from strategies.models import Signal


class ContinuationStrategy(BaseStrategy):

    @classmethod
    def default_config(cls) -> dict:
        return {
            "ema_fast": 20,
            "ema_slow": 50,
            "ema_trend": 200,
            "rsi_period": 14,
            "rsi_pullback_min": 40,
            "rsi_pullback_max": 55,
            "atr_period": 14,
            "sl_atr_mult": 1.5,
        }

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        cfg = self.config
        df = df.copy()
        df["ema_fast"] = df["close"].ewm(span=cfg["ema_fast"], adjust=False).mean()
        df["ema_slow"] = df["close"].ewm(span=cfg["ema_slow"], adjust=False).mean()
        df["ema_trend"] = df["close"].ewm(span=cfg["ema_trend"], adjust=False).mean()
        df["atr"] = self._atr(df, cfg["atr_period"])

        # RSI
        delta = df["close"].diff()
        gain = delta.clip(lower=0)
        loss = -delta.clip(upper=0)
        avg_gain = gain.ewm(span=cfg["rsi_period"], adjust=False).mean()
        avg_loss = loss.ewm(span=cfg["rsi_period"], adjust=False).mean()
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        # When avg_loss is 0 (all gains), RSI = 100; when avg_gain is 0, RSI = 0
        rsi = rsi.fillna(100).clip(0, 100)
        df["rsi"] = rsi

        return df

    def generate_signals(self, df: pd.DataFrame) -> List[Signal]:
        df = self.calculate_indicators(df)
        cfg = self.config
        signals: List[Signal] = []

        min_rows = max(cfg["ema_trend"], cfg["atr_period"]) + 11
        if len(df) < min_rows:
            return signals

        for direction in ("LONG", "SHORT"):
            signals.extend(self._scan(df, direction, cfg))

        return signals

    def _scan(self, df: pd.DataFrame, direction: str, cfg: dict) -> List[Signal]:
        signals: List[Signal] = []

        for i in range(cfg["ema_trend"] + 10, len(df)):
            atr = df["atr"].iat[i]
            if pd.isna(atr) or atr <= 0:
                continue

            # Use shifted values — decision based on completed candle
            ema_f = df["ema_fast"].iat[i - 1]
            ema_s = df["ema_slow"].iat[i - 1]
            ema_t = df["ema_trend"].iat[i - 1]
            ema_t_old = df["ema_trend"].iat[i - 11]
            rsi = df["rsi"].iat[i - 1]
            close = df["close"].iat[i - 1]

            if pd.isna(rsi):
                continue

            score = 0
            reasons: list[str] = []

            if direction == "LONG":
                if ema_t > ema_t_old:
                    score += 20
                    reasons.append(f"EMA200 rising ({ema_t:.2f})")
                if ema_f > ema_s > ema_t:
                    score += 20
                    reasons.append(f"EMAs aligned (20={ema_f:.2f} > 50={ema_s:.2f} > 200={ema_t:.2f})")
                if cfg["rsi_pullback_min"] <= rsi <= cfg["rsi_pullback_max"]:
                    score += 20
                    reasons.append(f"RSI pullback ({rsi:.1f})")
                if abs(close - ema_f) <= 0.5 * atr:
                    score += 20
                    reasons.append(f"Price near EMA20 (diff={abs(close - ema_f):.2f})")

                # Entry on current candle close
                cur_close = df["close"].iat[i]
                if score >= 80:
                    score += 20  # 5th condition: we have 4, add bonus
                    entry = cur_close
                    sl = ema_s - cfg["sl_atr_mult"] * atr
                    tp1, tp2, tp3 = self._rr_targets(entry, sl)
                    ts = df["timestamp"].iat[i] if "timestamp" in df.columns else datetime.utcnow()
                    signals.append(Signal(
                        strategy_name="continuation",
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

            else:  # SHORT
                if ema_t < ema_t_old:
                    score += 20
                    reasons.append(f"EMA200 falling ({ema_t:.2f})")
                if ema_f < ema_s < ema_t:
                    score += 20
                    reasons.append(f"EMAs aligned (20={ema_f:.2f} < 50={ema_s:.2f} < 200={ema_t:.2f})")
                rsi_short_min = 100 - cfg["rsi_pullback_max"]
                rsi_short_max = 100 - cfg["rsi_pullback_min"]
                if rsi_short_min <= rsi <= rsi_short_max:
                    score += 20
                    reasons.append(f"RSI pullback ({rsi:.1f})")
                if abs(close - ema_f) <= 0.5 * atr:
                    score += 20
                    reasons.append(f"Price near EMA20 (diff={abs(close - ema_f):.2f})")

                cur_close = df["close"].iat[i]
                if score >= 80:
                    score += 20
                    entry = cur_close
                    sl = ema_s + cfg["sl_atr_mult"] * atr
                    tp1, tp2, tp3 = self._rr_targets(entry, sl)
                    ts = df["timestamp"].iat[i] if "timestamp" in df.columns else datetime.utcnow()
                    signals.append(Signal(
                        strategy_name="continuation",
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
