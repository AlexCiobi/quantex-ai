"""
Signal Gate System for SmartFlow AI.

Five-gate filter applied to ALL strategies before signal generation.
Each gate returns a GateResult indicating pass/fail with a reason.

Gate 1 — MARKET REGIME:  ADX(14) > 20, normalized ATR > 0.08% of price
Gate 2 — SESSION:        Institutional-volume hours only (UTC-based)
Gate 3 — NEWS BLACKOUT:  Block around HIGH-impact events (non-news strategies only)
Gate 4 — COOLDOWN:       6h per-symbol cooldown after any trade
Gate 5 — RR PRE-QUAL:    Reject if TP/SL < 2.0 (post-signal validation)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

import pandas as pd


# ── Result dataclasses ────────────────────────────────────────────────────────

@dataclass
class GateResult:
    """Outcome of a single gate check."""
    passed: bool
    gate:   str         # gate identifier
    reason: str = ""    # why it failed (empty if passed)


@dataclass
class GatesCheckResult:
    """Aggregated outcome from apply_pre_signal_gates()."""
    all_passed: bool
    results:    List[GateResult] = field(default_factory=list)

    def first_failure(self) -> Optional[GateResult]:
        return next((r for r in self.results if not r.passed), None)

    def failure_reasons(self) -> List[str]:
        return [r.reason for r in self.results if not r.passed]


# ── Gate implementations ───────────────────────────────────────────────────────

class SignalGate:
    """
    Static gate methods.  Call apply_pre_signal_gates() to run all at once.
    """

    # ── Gate 1: Market Regime ─────────────────────────────────────────────────

    @staticmethod
    def market_regime(
        df: pd.DataFrame,
        current_price: float,
        min_adx: float = 20.0,
        min_norm_atr: float = 0.0008,
    ) -> GateResult:
        """
        PASS only in trending, liquid markets:
          ADX(14) > min_adx  AND  ATR(14) / price > min_norm_atr
        """
        if len(df) < 20:
            return GateResult(False, "MARKET_REGIME", "Insufficient data")

        # ATR — use pre-computed column if available
        if "atr" in df.columns:
            atr = float(df["atr"].iloc[-1])
        else:
            prev_close = df["close"].shift(1)
            tr = pd.concat(
                [df["high"] - df["low"],
                 (df["high"] - prev_close).abs(),
                 (df["low"]  - prev_close).abs()],
                axis=1,
            ).max(axis=1)
            atr = float(tr.ewm(com=13, adjust=False).mean().iloc[-1])

        if current_price <= 0:
            return GateResult(False, "MARKET_REGIME", "Invalid current price")

        norm_atr = atr / current_price

        # ADX — use pre-computed column if available
        if "adx" in df.columns:
            adx = float(df["adx"].iloc[-1])
        else:
            adx = _compute_adx(df, period=14)

        if adx < min_adx:
            return GateResult(
                False, "MARKET_REGIME",
                f"ADX {adx:.1f} < {min_adx} (market ranging)",
            )
        if norm_atr < min_norm_atr:
            return GateResult(
                False, "MARKET_REGIME",
                f"Norm ATR {norm_atr:.5f} < {min_norm_atr} (dead market)",
            )
        return GateResult(True, "MARKET_REGIME")

    # ── Gate 2: Session ────────────────────────────────────────────────────────

    @staticmethod
    def session(
        ts: pd.Timestamp,
        symbol_type: str = "FUTURES",
    ) -> GateResult:
        """
        PASS only during institutional-volume hours (all times UTC):
          FUTURES: Pre-market + Regular  12:00–20:00 UTC
          FOREX:   London + Overlap + NY  07:00–17:00 UTC
          CRYPTO:  High-volume window     08:00–22:00 UTC
        """
        ts_utc = ts.tz_convert("UTC") if ts.tzinfo else ts

        hour    = ts_utc.hour
        minute  = ts_utc.minute
        decimal = hour + minute / 60.0

        # Forex: block Friday after 19:00 UTC
        if symbol_type == "FOREX" and ts_utc.weekday() == 4 and decimal >= 19.0:
            return GateResult(False, "SESSION", "Friday after 19:00 UTC (FOREX)")

        if symbol_type == "FUTURES":
            in_session = 12.0 <= decimal < 20.0
        elif symbol_type == "FOREX":
            in_session = 7.0 <= decimal < 17.0
        elif symbol_type == "CRYPTO":
            in_session = 8.0 <= decimal < 22.0
        else:
            in_session = True

        if not in_session:
            return GateResult(
                False, "SESSION",
                f"UTC {hour:02d}:{minute:02d} outside {symbol_type} session",
            )
        return GateResult(True, "SESSION")

    # ── Gate 3: News Blackout ─────────────────────────────────────────────────

    @staticmethod
    def news_blackout(
        ts: pd.Timestamp,
        news_events,
        pre_block_min: int = 20,
        post_block_min: int = 15,
        fomc_pre_min:  int = 60,
        fomc_post_min: int = 30,
    ) -> GateResult:
        """
        BLOCK signals within blackout windows of HIGH-impact events:
          Standard HIGH: block pre_block_min before and post_block_min after
          FOMC/Fed:      block fomc_pre_min before and fomc_post_min after
        """
        if not news_events:
            return GateResult(True, "NEWS_BLACKOUT")

        ts_utc = ts.tz_convert("UTC") if ts.tzinfo else ts.tz_localize("UTC")

        _FOMC_KEYWORDS = ("FOMC", "FED FUNDS", "INTEREST RATE", "POWELL", "FEDERAL RESERVE")

        for event in news_events:
            if event.impact.upper() not in ("HIGH", "3"):
                continue

            evt_ts = pd.Timestamp(event.timestamp)
            if evt_ts.tzinfo is None:
                evt_ts = evt_ts.tz_localize("UTC")
            else:
                evt_ts = evt_ts.tz_convert("UTC")

            is_fomc = any(kw in event.event_name.upper() for kw in _FOMC_KEYWORDS)
            pre_td  = pd.Timedelta(minutes=fomc_pre_min  if is_fomc else pre_block_min)
            post_td = pd.Timedelta(minutes=fomc_post_min if is_fomc else post_block_min)

            if evt_ts - pre_td <= ts_utc <= evt_ts + post_td:
                return GateResult(
                    False, "NEWS_BLACKOUT",
                    f"Blackout window: {event.event_name} @ {evt_ts}",
                )

        return GateResult(True, "NEWS_BLACKOUT")

    # ── Gate 4: Cooldown ──────────────────────────────────────────────────────

    @staticmethod
    def cooldown(
        ts: pd.Timestamp,
        last_trade_close_time: Optional[pd.Timestamp],
        cooldown_hours: float = 6.0,
    ) -> GateResult:
        """
        PASS if no previous trade OR elapsed hours since last close >= cooldown_hours.
        """
        if last_trade_close_time is None or cooldown_hours <= 0:
            return GateResult(True, "COOLDOWN")

        elapsed = (ts - last_trade_close_time).total_seconds() / 3600.0
        if elapsed < cooldown_hours:
            return GateResult(
                False, "COOLDOWN",
                f"Cooldown: {elapsed:.1f}h < {cooldown_hours}h since last trade",
            )
        return GateResult(True, "COOLDOWN")

    # ── Gate 5: RR Pre-qualification (post-signal) ────────────────────────────

    @staticmethod
    def rr_prequalification(
        entry:      float,
        stop_loss:  float,
        take_profit: float,
        min_rr: float = 2.0,
    ) -> GateResult:
        """
        PASS only if |TP - entry| / |entry - SL| >= min_rr.
        Called after signal generation, not before.
        """
        risk   = abs(entry - stop_loss)
        reward = abs(take_profit - entry)

        if risk <= 0:
            return GateResult(False, "RR_PREQUALIFICATION", "Zero risk (SL == entry)")

        rr = reward / risk
        if rr < min_rr:
            return GateResult(
                False, "RR_PREQUALIFICATION",
                f"RR {rr:.2f} < {min_rr}",
            )
        return GateResult(True, "RR_PREQUALIFICATION")


# ── Convenience wrapper ───────────────────────────────────────────────────────

def apply_pre_signal_gates(
    df:                    pd.DataFrame,
    ts:                    pd.Timestamp,
    current_price:         float,
    symbol_type:           str                       = "FUTURES",
    last_trade_close_time: Optional[pd.Timestamp]   = None,
    news_events                                      = None,
    min_adx:               float                    = 20.0,
    min_norm_atr:          float                    = 0.0008,
    cooldown_hours:        float                    = 6.0,
    run_regime:            bool                     = True,
    run_session:           bool                     = True,
    run_news_blackout:     bool                     = False,
    run_cooldown:          bool                     = True,
) -> GatesCheckResult:
    """
    Run Gates 1–4 in order (fail-fast: stops at first failure).
    Gate 5 (RR) is called separately after signal generation.

    Returns GatesCheckResult with all_passed=True only when every enabled gate passes.
    """
    results: List[GateResult] = []

    if run_regime:
        r = SignalGate.market_regime(df, current_price, min_adx, min_norm_atr)
        results.append(r)
        if not r.passed:
            return GatesCheckResult(False, results)

    if run_session:
        r = SignalGate.session(ts, symbol_type)
        results.append(r)
        if not r.passed:
            return GatesCheckResult(False, results)

    if run_news_blackout and news_events:
        r = SignalGate.news_blackout(ts, news_events)
        results.append(r)
        if not r.passed:
            return GatesCheckResult(False, results)

    if run_cooldown:
        r = SignalGate.cooldown(ts, last_trade_close_time, cooldown_hours)
        results.append(r)
        if not r.passed:
            return GatesCheckResult(False, results)

    return GatesCheckResult(True, results)


# ── Internal ADX helper (no pandas dependency) ────────────────────────────────

def _compute_adx(df: pd.DataFrame, period: int = 14) -> float:
    """Wilder-smoothed ADX — returns scalar for current candle."""
    if len(df) < period + 2:
        return 0.0

    highs  = df["high"].values
    lows   = df["low"].values
    closes = df["close"].values
    n      = len(df)

    tr_list, plus_dm, minus_dm = [], [], []
    for i in range(1, n):
        hl  = highs[i]  - lows[i]
        hpc = abs(highs[i]  - closes[i - 1])
        lpc = abs(lows[i]   - closes[i - 1])
        tr_list.append(max(hl, hpc, lpc))

        up   = highs[i] - highs[i - 1]
        down = lows[i - 1] - lows[i]
        plus_dm.append(up   if up   > down and up   > 0 else 0.0)
        minus_dm.append(down if down > up   and down > 0 else 0.0)

    if len(tr_list) < period:
        return 0.0

    def _wilder(data, p):
        acc = [sum(data[:p])]
        for v in data[p:]:
            acc.append(acc[-1] * (p - 1) / p + v)
        return acc

    tr_s = _wilder(tr_list,  period)
    pd_s = _wilder(plus_dm,  period)
    md_s = _wilder(minus_dm, period)

    dx_vals = []
    for tr_, pd_, md_ in zip(tr_s, pd_s, md_s):
        if tr_ > 0:
            pdi = 100 * pd_ / tr_
            mdi = 100 * md_ / tr_
            sm  = pdi + mdi
            dx_vals.append(100 * abs(pdi - mdi) / sm if sm > 0 else 0.0)
        else:
            dx_vals.append(0.0)

    if len(dx_vals) < period:
        return float(dx_vals[-1]) if dx_vals else 0.0

    adx_vals = _wilder(dx_vals, period)
    return float(adx_vals[-1]) if adx_vals else 0.0
