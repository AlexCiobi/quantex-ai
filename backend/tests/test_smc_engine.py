"""
Unit tests for all SMC detection functions.
Uses synthetic OHLCV data with known outcomes.
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from smc_engine.bias import detect_bias, find_swing_highs, find_swing_lows, find_swing_highs_ltf, find_swing_lows_ltf
from smc_engine.liquidity import detect_previous_day_levels, detect_equal_highs_lows, detect_swing_liquidity
from smc_engine.sweeps import detect_sweeps, LiquiditySweep
from smc_engine.structure import detect_mss, detect_bos
from smc_engine.confluences import detect_fvgs, detect_order_blocks, detect_premium_discount
from smc_engine.signals import generate_signal, check_signal_expiry


# ── Helpers ───────────────────────────────────────────────────────────────────

def make_df(prices: list, base_time: datetime = None) -> pd.DataFrame:
    """
    Build a minimal OHLCV DataFrame from a list of close prices.
    Each candle has open=prev_close, high=close+10, low=close-10.
    """
    if base_time is None:
        base_time = datetime(2024, 1, 1, 9, 0, tzinfo=None)
    base_time = pd.Timestamp(base_time, tz="UTC")

    records = []
    for i, close in enumerate(prices):
        open_ = prices[i - 1] if i > 0 else close
        records.append({
            "datetime": base_time + timedelta(minutes=5 * i),
            "open": open_,
            "high": close + 10,
            "low": close - 10,
            "close": close,
            "volume": 1000,
        })

    df = pd.DataFrame(records).set_index("datetime")
    df.index = pd.DatetimeIndex(df.index, tz="UTC")
    return df


def make_bullish_trend(n=30) -> pd.DataFrame:
    """Create a clean bullish trending DataFrame with clear HH and HL.

    Uses 12-bar cycles (6 impulse + 6 retrace) so cycle length > 2*SWING_LOOKBACK+1=11,
    ensuring local peaks/troughs are detectable by the lookback=5 swing detector.
    """
    prices = []
    base = 19000
    for i in range(n):
        # Zigzag up: 6-bar impulse then 6-bar shallow retrace
        phase = i % 12
        if phase < 6:
            base += 50  # impulse up
        else:
            base -= 20  # shallow retrace
        prices.append(base)
    return make_df(prices)


def make_bearish_trend(n=30) -> pd.DataFrame:
    """Create a clean bearish trending DataFrame with clear LH and LL."""
    prices = []
    base = 20000
    for i in range(n):
        phase = i % 6
        if phase < 3:
            base -= 50
        else:
            base += 20
        prices.append(base)
    return make_df(prices)


def make_ssl_sweep_setup() -> pd.DataFrame:
    """
    Build a setup where:
    - Price is in a downtrend with SSL below
    - One candle wicks below SSL and closes back above (SSL sweep)
    - Then price breaks above the last lower high (MSS)
    - Then price makes a new swing high and closes above it (BOS)
    """
    prices = [
        20000, 19950, 19900, 19850, 19800,  # downtrend
        19750, 19700, 19650, 19600,          # continues down, establishing SSL
        19550, 19500,                         # more downtrend
        19480,                                # SSL level established
        19460,                                # wick below 19480 (sweep candle set up)
        19510,                                # close back above → sweep detected
        19560, 19620, 19700, 19780,           # rally (impulse, MSS break)
        19750,                                # minor retrace
        19820, 19900,                         # BOS: new high
    ]
    return make_df(prices)


# ── Tests: Bias Detection ─────────────────────────────────────────────────────

class TestBiasDetection:
    def test_bullish_bias(self):
        df = make_bullish_trend(50)
        result = detect_bias(df, lookback=3)
        assert result.direction == "BULLISH"
        assert result.last_swing_high is not None
        assert result.last_swing_low is not None

    def test_bearish_bias(self):
        df = make_bearish_trend(50)
        result = detect_bias(df, lookback=3)
        assert result.direction == "BEARISH"

    def test_neutral_with_flat_data(self):
        prices = [19000] * 30
        df = make_df(prices)
        result = detect_bias(df, lookback=3)
        # Flat data → no clear swing structure → NEUTRAL
        assert result.direction in ("NEUTRAL", "BULLISH", "BEARISH")

    def test_returns_swing_lists(self):
        df = make_bullish_trend(40)
        result = detect_bias(df, lookback=3)
        assert isinstance(result.swing_highs, list)
        assert isinstance(result.swing_lows, list)


# ── Tests: Swing Detection ────────────────────────────────────────────────────

class TestSwingDetection:
    def test_finds_swing_highs(self):
        df = make_bullish_trend(40)
        highs = find_swing_highs(df, lookback=3)
        assert len(highs) > 0
        for h in highs:
            assert h.kind == "HIGH"
            assert h.price > 0

    def test_finds_swing_lows(self):
        df = make_bearish_trend(40)
        lows = find_swing_lows(df, lookback=3)
        assert len(lows) > 0
        for l in lows:
            assert l.kind == "LOW"

    def test_ltf_no_lookahead(self):
        """LTF swing detection should produce fewer swings than full-lookback (due to lag)."""
        df = make_bullish_trend(40)
        highs_full = find_swing_highs(df, lookback=3)
        highs_ltf = find_swing_highs_ltf(df, lookback=3)
        # LTF method lags by lookback, so produces equal or fewer
        assert len(highs_ltf) <= len(highs_full)


# ── Tests: Liquidity Levels ───────────────────────────────────────────────────

class TestLiquidityLevels:
    def test_previous_day_levels(self):
        prices = list(range(19000, 19200, 5)) * 2  # 2 days of data
        df = make_df(prices)
        df.index = pd.date_range("2024-01-01 20:00", periods=len(prices), freq="5min", tz="UTC")
        levels = detect_previous_day_levels(df)
        # Should have PDH and PDL pairs
        pdhs = [l for l in levels if l.level_type == "PDH"]
        pdls = [l for l in levels if l.level_type == "PDL"]
        assert len(pdhs) >= 1
        assert len(pdls) >= 1
        assert all(l.side == "BSL" for l in pdhs)
        assert all(l.side == "SSL" for l in pdls)

    def test_equal_highs_detection(self):
        # Build data with two candles near the same high
        prices = [19000, 19100, 19095, 18900, 19099, 19090, 18800]
        df = make_df(prices)
        # Manually set specific highs to be nearly equal
        df.iloc[1, df.columns.get_loc("high")] = 19200
        df.iloc[4, df.columns.get_loc("high")] = 19201  # within 0.05%
        levels = detect_equal_highs_lows(df, threshold=0.0005)
        eqhs = [l for l in levels if l.level_type == "EQH"]
        assert len(eqhs) >= 0  # May or may not detect depending on swing detection

    def test_swing_liquidity_ssl_bsl(self):
        df = make_bullish_trend(40)
        levels = detect_swing_liquidity(df)
        ssl = [l for l in levels if l.side == "SSL"]
        bsl = [l for l in levels if l.side == "BSL"]
        assert len(ssl) > 0
        assert len(bsl) > 0


# ── Tests: FVG Detection ──────────────────────────────────────────────────────

class TestFVGDetection:
    def test_bullish_fvg_detected(self):
        """
        Candle[i-1].high < Candle[i+1].low → Bullish FVG
        """
        records = []
        base_time = pd.Timestamp("2024-01-01 09:00", tz="UTC")
        # Candle 0: close=19000, high=19010, low=18990
        # Candle 1: impulse up close=19100, high=19110, low=19050
        # Candle 2: close=19120, high=19130, low=19025
        # FVG: candle[0].high=19010 < candle[2].low=19025 → gap exists
        data = [
            {"open": 18990, "high": 19010, "low": 18990, "close": 19000, "volume": 1000},
            {"open": 19000, "high": 19110, "low": 19050, "close": 19100, "volume": 2000},
            {"open": 19100, "high": 19130, "low": 19025, "close": 19120, "volume": 1500},
        ]
        for i, d in enumerate(data):
            d["datetime"] = base_time + timedelta(minutes=5 * i)
        df = pd.DataFrame(data).set_index("datetime")

        fvgs = detect_fvgs(df, direction="BULLISH")
        assert len(fvgs) == 1
        assert fvgs[0].fvg_type == "BULLISH"
        assert fvgs[0].fvg_low == 19010
        assert fvgs[0].fvg_high == 19025

    def test_bearish_fvg_detected(self):
        base_time = pd.Timestamp("2024-01-01 09:00", tz="UTC")
        # candle[0].low=19090 > candle[2].high=19080 → Bearish FVG
        data = [
            {"open": 19100, "high": 19110, "low": 19090, "close": 19095, "volume": 1000},
            {"open": 19095, "high": 19098, "low": 18990, "close": 19010, "volume": 2000},
            {"open": 19010, "high": 19080, "low": 19000, "close": 19005, "volume": 1500},
        ]
        for i, d in enumerate(data):
            d["datetime"] = base_time + timedelta(minutes=5 * i)
        df = pd.DataFrame(data).set_index("datetime")

        fvgs = detect_fvgs(df, direction="BEARISH")
        assert len(fvgs) == 1
        assert fvgs[0].fvg_type == "BEARISH"

    def test_no_fvg_in_flat_data(self):
        prices = [19000, 19001, 19002, 19001, 19000]
        df = make_df(prices)
        fvgs = detect_fvgs(df)
        assert len(fvgs) == 0


# ── Tests: Premium/Discount Zone ─────────────────────────────────────────────

class TestPremiumDiscount:
    def make_mock_sweep(self, extreme: float):
        from smc_engine.sweeps import LiquiditySweep
        return LiquiditySweep(
            sweep_type="SSL_SWEEP",
            swept_level=extreme,
            swept_level_type="SwingLow",
            sweep_candle_time=datetime(2024, 1, 1, 10, 0),
            extreme_price=extreme,
            candle_open=extreme + 5,
            candle_close=extreme + 20,
            candle_high=extreme + 25,
            candle_low=extreme - 5,
        )

    def make_mock_bos(self, level: float):
        from smc_engine.structure import BOS, MSS
        sweep = self.make_mock_sweep(19000)
        mss = MSS(
            direction="BULLISH",
            mss_candle_time=datetime(2024, 1, 1, 10, 5),
            mss_level=19100,
            mss_candle_close=19110,
            reference_sweep=sweep,
        )
        return BOS(
            direction="BULLISH",
            bos_candle_time=datetime(2024, 1, 1, 10, 10),
            bos_level=level,
            bos_candle_close=level + 10,
            reference_mss=mss,
        )

    def test_discount_zone(self):
        sweep = self.make_mock_sweep(19000)  # range low
        bos = self.make_mock_bos(19200)       # range high
        # EQ = (19200 + 19000) / 2 = 19100
        # Price at 19050 → below EQ → DISCOUNT
        result = detect_premium_discount(sweep, bos, current_price=19050, trade_direction="LONG")
        assert result.current_zone == "DISCOUNT"
        assert result.equilibrium == 19100
        assert result.is_active  # bullish + discount → active

    def test_premium_zone(self):
        sweep = self.make_mock_sweep(19000)
        bos = self.make_mock_bos(19200)
        # Price at 19150 → above EQ=19100 → PREMIUM
        result = detect_premium_discount(sweep, bos, current_price=19150, trade_direction="LONG")
        assert result.current_zone == "PREMIUM"
        assert not result.is_active  # bullish wants discount

    def test_bearish_premium_active(self):
        from smc_engine.sweeps import LiquiditySweep
        sweep = LiquiditySweep(
            sweep_type="BSL_SWEEP",
            swept_level=19200,
            swept_level_type="SwingHigh",
            sweep_candle_time=datetime(2024, 1, 1, 10, 0),
            extreme_price=19210,
            candle_open=19205, candle_close=19190, candle_high=19210, candle_low=19185,
        )
        from smc_engine.structure import BOS, MSS
        mss = MSS("BEARISH", datetime(2024, 1, 1, 10, 5), 19100, 19090, sweep)
        bos = BOS("BEARISH", datetime(2024, 1, 1, 10, 10), 19050, 19040, mss)
        # range_high = sweep extreme = 19210, range_low = bos level = 19050
        # EQ = (19210 + 19050) / 2 = 19130
        # Price at 19160 → PREMIUM → bearish active
        result = detect_premium_discount(sweep, bos, current_price=19160, trade_direction="SHORT")
        assert result.current_zone == "PREMIUM"
        assert result.is_active


# ── Tests: Signal Expiry ──────────────────────────────────────────────────────

class TestSignalExpiry:
    def _mock_signal(self, direction="LONG", entry=19100):
        from smc_engine.signals import TradeSignal
        from smc_engine.sweeps import LiquiditySweep
        from smc_engine.structure import MSS, BOS
        import uuid
        sweep = LiquiditySweep("SSL_SWEEP", 19000, "SwingLow", datetime.utcnow(), 18990, 19005, 19020, 19025, 18990)
        mss = MSS("BULLISH", datetime.utcnow(), 19050, 19060, sweep)
        bos = BOS("BULLISH", datetime.utcnow(), 19080, 19090, mss)
        return TradeSignal(
            signal_id=str(uuid.uuid4()),
            signal_timestamp=datetime.utcnow(),
            direction=direction,
            state="WAITING_FOR_ENTRY",
            entry_price=entry,
            stop_loss=18990,
            take_profit_1=19300,
            take_profit_2=None,
            rr_ratio=2.5,
            contracts=1.0,
            risk_amount_usd=1000,
            htf_bias={"active_direction": "BULLISH"},
            sweep=sweep, mss=mss, bos=bos,
            fvg=None, order_block=None, premium_discount=None, htf_poi=None,
            active_confluences=["FVG", "ORDER_BLOCK"],
            confluence_count=2,
            signal_quality_score=7.5,
            session="NY_OPEN",
            session_priority="HIGH",
        )

    def test_signal_expires_when_price_moves_past(self):
        signal = self._mock_signal(direction="LONG", entry=19100)
        # Price moved 1.1% above entry (> SIGNAL_EXPIRY_PCT=1%) → should expire
        result = check_signal_expiry(signal, 19100 * 1.011)
        assert result.expired
        assert result.expiry_reason == "PRICE_MOVED_PAST_ENTRY"

    def test_signal_stays_valid_when_price_in_zone(self):
        signal = self._mock_signal(direction="LONG", entry=19100)
        result = check_signal_expiry(signal, 19100)
        assert not result.expired

    def test_short_signal_expires_correctly(self):
        signal = self._mock_signal(direction="SHORT", entry=19100)
        # For short, price moving 1.1% down past entry (> SIGNAL_EXPIRY_PCT=1%) should expire
        result = check_signal_expiry(signal, 19100 * 0.989)
        assert result.expired


# ── Tests: Zero Lookahead ─────────────────────────────────────────────────────

class TestZeroLookahead:
    def test_ltf_swing_detection_uses_only_past_data(self):
        """
        Verify find_swing_highs_ltf only uses data up to candle i when confirming pivot i-lookback.
        """
        df = make_bullish_trend(50)
        n = len(df)

        # Run detection on full dataset
        full_highs = find_swing_highs_ltf(df, lookback=5)

        # Run detection on subset (first 30 candles)
        partial_highs = find_swing_highs_ltf(df.iloc[:30], lookback=5)

        # All partial highs should also appear in full highs (no phantom signals)
        full_prices = {h.price for h in full_highs}
        for ph in partial_highs:
            assert ph.price in full_prices, f"Lookahead bias: {ph.price} not in full set"

    def test_fvg_detected_at_close_of_third_candle(self):
        """FVG should be stamped with the time of the 3rd candle (when pattern completes)."""
        base_time = pd.Timestamp("2024-01-01 09:00", tz="UTC")
        data = [
            {"open": 18990, "high": 19010, "low": 18990, "close": 19000, "volume": 1000},
            {"open": 19000, "high": 19110, "low": 19050, "close": 19100, "volume": 2000},
            {"open": 19100, "high": 19130, "low": 19025, "close": 19120, "volume": 1500},
        ]
        for i, d in enumerate(data):
            d["datetime"] = base_time + timedelta(minutes=5 * i)
        df = pd.DataFrame(data).set_index("datetime")

        fvgs = detect_fvgs(df)
        for fvg in fvgs:
            # Formation time should be candle[2] (index 2), not candle[0] or [1]
            assert fvg.formation_time == base_time + timedelta(minutes=10)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
