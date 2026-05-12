"""News-sentiment + technical skeleton strategy.

# TODO: integrate NewsService for real sentiment_score when available
"""

from __future__ import annotations

from datetime import datetime
from typing import List

import numpy as np
import pandas as pd

from strategies.base import BaseStrategy
from strategies.models import Signal

# Placeholder until real sentiment pipeline is wired
_PLACEHOLDER_SENTIMENT = 0.7


class NewsSentimentStrategy(BaseStrategy):
    # TODO: integrate NewsService for real sentiment_score when available

    @classmethod
    def default_config(cls) -> dict:
        return {
            "ema_period": 50,
            "rsi_period": 14,
            "rsi_bullish_min": 45,
            "atr_period": 14,
            "sl_atr_mult": 2.0,
            "sentiment_score_min": 0.6,
        }

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        cfg = self.config
        df = df.copy()
        df["ema"] = df["close"].ewm(span=cfg["ema_period"], adjust=False).mean()
        df["atr"] = self._atr(df, cfg["atr_period"])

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

        min_rows = cfg["ema_period"] + cfg["atr_period"] + 6
        if len(df) < min_rows:
            return signals

        sentiment = _PLACEHOLDER_SENTIMENT

        for i in range(cfg["ema_period"] + 5, len(df)):
            atr = df["atr"].iat[i]
            if pd.isna(atr) or atr <= 0:
                continue

            # Use previous candle for decision (lookahead prevention)
            ema = df["ema"].iat[i - 1]
            rsi = df["rsi"].iat[i - 1]
            prev_close = df["close"].iat[i - 1]

            if pd.isna(rsi):
                continue

            cur_close = df["close"].iat[i]

            # --- LONG ---
            long_score = 0
            long_reasons: list[str] = []

            if prev_close > ema:
                long_score += 33
                long_reasons.append(f"Price above EMA50 ({prev_close:.2f} > {ema:.2f})")
            if rsi >= cfg["rsi_bullish_min"]:
                long_score += 33
                long_reasons.append(f"RSI {rsi:.1f} >= {cfg['rsi_bullish_min']}")
            if sentiment >= cfg["sentiment_score_min"]:
                long_score += 33
                long_reasons.append(f"Sentiment {sentiment:.1f} (placeholder)")

            if long_score >= 99:
                lowest_5 = df["low"].iloc[max(0, i - 5): i].min()
                entry = cur_close
                sl = lowest_5 - cfg["sl_atr_mult"] * atr
                tp1, tp2, tp3 = self._rr_targets(entry, sl)
                ts = df["timestamp"].iat[i] if "timestamp" in df.columns else datetime.utcnow()

                signals.append(Signal(
                    strategy_name="news_sentiment",
                    direction="LONG",
                    entry=round(entry, 4),
                    sl=round(sl, 4),
                    tp1=round(tp1, 4),
                    tp2=round(tp2, 4),
                    tp3=round(tp3, 4),
                    confluence_score=min(long_score, 99),
                    reason="; ".join(long_reasons),
                    timestamp=ts,
                    timeframe=cfg.get("timeframe", "5m"),
                    symbol=cfg.get("symbol", "NQ1!"),
                ))

            # --- SHORT ---
            short_score = 0
            short_reasons: list[str] = []

            if prev_close < ema:
                short_score += 33
                short_reasons.append(f"Price below EMA50 ({prev_close:.2f} < {ema:.2f})")
            rsi_bearish_max = 100 - cfg["rsi_bullish_min"]
            if rsi <= rsi_bearish_max:
                short_score += 33
                short_reasons.append(f"RSI {rsi:.1f} <= {rsi_bearish_max}")
            if sentiment >= cfg["sentiment_score_min"]:
                short_score += 33
                short_reasons.append(f"Sentiment {sentiment:.1f} (placeholder)")

            if short_score >= 99:
                highest_5 = df["high"].iloc[max(0, i - 5): i].max()
                entry = cur_close
                sl = highest_5 + cfg["sl_atr_mult"] * atr
                tp1, tp2, tp3 = self._rr_targets(entry, sl)
                ts = df["timestamp"].iat[i] if "timestamp" in df.columns else datetime.utcnow()

                signals.append(Signal(
                    strategy_name="news_sentiment",
                    direction="SHORT",
                    entry=round(entry, 4),
                    sl=round(sl, 4),
                    tp1=round(tp1, 4),
                    tp2=round(tp2, 4),
                    tp3=round(tp3, 4),
                    confluence_score=min(short_score, 99),
                    reason="; ".join(short_reasons),
                    timestamp=ts,
                    timeframe=cfg.get("timeframe", "5m"),
                    symbol=cfg.get("symbol", "NQ1!"),
                ))

        return signals
