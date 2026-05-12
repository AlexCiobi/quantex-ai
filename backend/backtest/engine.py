"""
Backtesting Engine — Zero Lookahead Bias.

Processes candle by candle, only using data available at each candle's close.

BacktestEngine now inherits from BaseBacktestEngine (STEP 4 unification):
  - _check_trade_exit / _close_trade / _empty_result / _apply_date_filter
    are provided by the base class.  The per-engine duplicates were removed.
  - _report_progress is an alias of _report in the base class.
"""

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, Dict, List, Optional

import pandas as pd

from config import settings, SetupState
from data.data_processor import add_session_labels, add_candle_metadata
from smc_engine.bias import detect_multi_tf_bias, BiasResult
from smc_engine.liquidity import detect_all_liquidity, LiquidityLevel
from smc_engine.sweeps import detect_sweeps, LiquiditySweep
from smc_engine.structure import detect_mss, detect_bos, MSS, BOS
from smc_engine.confluences import (
    detect_fvgs, detect_order_blocks, detect_premium_discount,
    detect_htf_poi_alignment, update_fvg_status, update_ob_status,
    get_active_fvg, FVG, OrderBlock
)
from smc_engine.signals import generate_signal, check_signal_expiry, TradeSignal
from smc_engine.sessions import get_session
from backtest.metrics import calculate_metrics
from backtest.types import BacktestTrade, BacktestResult   # noqa: F401  (re-exported for callers)
from backtest.base_engine import BaseBacktestEngine

logger = logging.getLogger(__name__)


@dataclass
class BacktestConfig:
    symbol: str = "NQ1!"
    exchange: str = "CME_MINI"
    ltf: str = "5m"
    htf: str = "1D"
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
    account_size: float = settings.ACCOUNT_SIZE
    risk_pct: float = settings.RISK_PER_TRADE_PCT
    min_rr: float = settings.MIN_RR_RATIO
    min_confluences: int = 2  # Require at least 2 confluences (FVG + one more)
    session_filter: List[str] = field(default_factory=lambda: ["LONDON", "NY_OPEN", "NY_PM"])
    htf_lookback: int = 60   # HTF candles for bias (60 trading days ≈ 3 months, more responsive)
    max_trade_candles: int = 48  # force-close after N candles (0 = disabled)
    trade_cooldown_hours: float = 8.0  # minimum hours between trades
    use_signal_gates: bool = True


class BacktestEngine(BaseBacktestEngine):
    """SMC strategy backtest engine."""

    strategy_name = "SMC"

    def __init__(self, config: BacktestConfig):
        self.config = config
        self.run_id = str(uuid.uuid4())
        self._progress_callback: Optional[Callable[[float, str], None]] = None

    def run(
        self,
        ltf_df: pd.DataFrame,
        htf_df: pd.DataFrame,
        weekly_df: Optional[pd.DataFrame] = None,
    ) -> BacktestResult:
        """
        Main backtest loop. Processes LTF data candle by candle.

        ltf_df: entry timeframe OHLCV
        htf_df: daily OHLCV
        weekly_df: weekly OHLCV (optional)
        """
        started_at = datetime.utcnow()
        self._report_progress(0, "Preparing data...")

        # Add metadata
        ltf_df = add_session_labels(add_candle_metadata(ltf_df))
        htf_df = add_candle_metadata(htf_df)

        # Weekly df intentionally not auto-built — daily bias alone is used.
        # Weekly resampling causes excessive NEUTRAL bias on daily/weekly disagreements.

        # Filter to date range
        ltf_df = self._apply_date_filter(ltf_df, self.config.date_from, self.config.date_to)

        total_candles = len(ltf_df)
        all_signals: List[TradeSignal] = []
        all_trades: List[BacktestTrade] = []
        equity_curve: List[Dict] = []
        equity = self.config.account_size

        # Active state tracking
        current_sweep: Optional[LiquiditySweep] = None
        current_mss: Optional[MSS] = None
        current_bos: Optional[BOS] = None
        active_signal: Optional[TradeSignal] = None
        active_trade: Optional[BacktestTrade] = None
        active_trade_entry_idx: Optional[int] = None
        setup_state = SetupState.WAITING_FOR_SWEEP
        prev_session: Optional[str] = None
        last_bias: Optional[dict] = None
        last_trade_close_time: Optional[datetime] = None

        self._report_progress(5, "Starting candle-by-candle analysis...")

        # Debug counters
        dbg_in_session = 0
        dbg_with_bias = 0
        dbg_sweep_found = 0
        dbg_mss_found = 0
        dbg_bos_found = 0
        dbg_signal_attempted = 0
        dbg_signal_generated = 0

        for i, (ts, candle) in enumerate(ltf_df.iterrows()):
            # Progress reporting
            if i % 100 == 0:
                pct = 5 + (i / total_candles) * 85
                self._report_progress(pct, f"Processing candle {i}/{total_candles}...")

            # ── Data available at candle i close ──────────────────────────────
            # Only use ltf_df.iloc[:i+1] (no future data)
            window = ltf_df.iloc[max(0, i - settings.ROLLING_CANDLE_WINDOW): i + 1]
            htf_window = htf_df[htf_df.index < ts].iloc[-self.config.htf_lookback:]

            if len(window) < 20 or htf_window.empty:
                continue

            current_price = float(candle["close"])
            session, session_priority = get_session(ts)

            # ── Daily reset — fresh start at London open each trading day ─────
            # Resets only at LONDON (new day) or returning from untraded session.
            # This preserves continuity within a day: London→NY_OPEN→NY_PM.
            if session != prev_session:
                new_day = session == "LONDON"
                came_from_gap = prev_session is not None and prev_session not in self.config.session_filter
                if (new_day or came_from_gap) and active_trade is None:
                    setup_state = SetupState.WAITING_FOR_SWEEP
                    current_sweep = current_mss = current_bos = None
                    active_signal = None
                    # Keep last_bias across days — avoids skipping first candles
                    # of each session when HTF is temporarily NEUTRAL
                prev_session = session

            # Skip non-traded sessions
            if session not in self.config.session_filter:
                # Still manage open trades
                if active_trade:
                    active_trade = self._manage_trade(active_trade, candle, ts, all_trades, equity_curve, equity)
                    if active_trade is None:
                        equity = equity_curve[-1]["equity"] if equity_curve else equity
                        active_trade_entry_idx = None
                continue

            dbg_in_session += 1

            # ── Trade cooldown check ──────────────────────────────────────────
            _in_cooldown = (
                last_trade_close_time is not None
                and self.config.trade_cooldown_hours > 0
                and (ts - last_trade_close_time).total_seconds()
                    < self.config.trade_cooldown_hours * 3600
            )

            # ── Signal gates (Regime + Session UTC check) ─────────────────────
            if self.config.use_signal_gates:
                from strategy_engine.gates import apply_pre_signal_gates
                _ltf_win = ltf_df.iloc[max(0, i - settings.ROLLING_CANDLE_WINDOW): i + 1]
                _gates = apply_pre_signal_gates(
                    _ltf_win, ts, current_price,
                    symbol_type="FUTURES",
                    last_trade_close_time=last_trade_close_time,
                    run_regime=True,
                    run_session=True,
                    run_news_blackout=False,
                    run_cooldown=False,  # SMC has its own cooldown via _in_cooldown
                )
                if not _gates.all_passed:
                    continue

            # ── Manage existing open trade ────────────────────────────────────
            if active_trade:
                if (
                    self.config.max_trade_candles > 0
                    and active_trade_entry_idx is not None
                    and (i - active_trade_entry_idx) >= self.config.max_trade_candles
                ):
                    result = "TIMEOUT"
                else:
                    result = self._check_trade_exit(active_trade, candle, ts)
                if result:
                    active_trade = self._close_trade(active_trade, result, candle, ts, all_trades)
                    equity += active_trade.pnl_usd or 0
                    equity_curve.append({"timestamp": ts.isoformat(), "equity": equity})
                    last_trade_close_time = ts
                    active_trade = None
                    active_trade_entry_idx = None
                    active_signal = None

                    # ── Account blown check ───────────────────────────────
                    if equity <= 0:
                        logger.warning(f"Account blown at {ts} — equity dropped to {equity:.2f}")
                        metrics = calculate_metrics(all_trades, self.config.account_size)
                        metrics["total_signals"] = len(all_signals)
                        metrics["account_blown"] = True
                        metrics["account_blown_at"] = ts.isoformat()
                        self._report_progress(100, "Account blown — all funds lost.")
                        return BacktestResult(
                            run_id=self.run_id,
                            config=self.config,
                            trades=all_trades,
                            signals=all_signals,
                            metrics=metrics,
                            equity_curve=equity_curve,
                            started_at=started_at,
                            completed_at=ts,
                            account_blown=True,
                            account_blown_at=ts,
                        )

                    # Keep sweep context if still valid — look for re-entry
                    if current_sweep and current_mss:
                        setup_state = SetupState.MSS_CONFIRMED
                    else:
                        setup_state = SetupState.WAITING_FOR_SWEEP
                        current_sweep = current_mss = current_bos = None
                continue  # Don't look for new setups while in a trade

            # ── HTF Bias ──────────────────────────────────────────────────────
            if len(htf_window) < 10:
                continue

            weekly_window = None
            if weekly_df is not None:
                weekly_window = weekly_df[weekly_df.index < ts].iloc[-52:]

            bias = detect_multi_tf_bias(htf_window, weekly_window)
            if bias["active_direction"] == "NEUTRAL":
                # Carry forward last confirmed bias rather than skipping entirely
                if last_bias is None:
                    continue
                bias = last_bias
            else:
                last_bias = bias

            dbg_with_bias += 1
            bias_dir = bias["active_direction"]

            # ── State machine ─────────────────────────────────────────────────
            if setup_state == SetupState.WAITING_FOR_SWEEP:
                liquidity = detect_all_liquidity(window)
                sweeps = detect_sweeps(window, liquidity)
                if sweeps:
                    if bias_dir == "BULLISH":
                        matching = [s for s in sweeps if s.sweep_type == "SSL_SWEEP"]
                    else:
                        matching = [s for s in sweeps if s.sweep_type == "BSL_SWEEP"]
                    if matching:
                        current_sweep = matching[-1]
                        setup_state = SetupState.SWEEP_DETECTED
                        dbg_sweep_found += 1

            elif setup_state == SetupState.SWEEP_DETECTED:
                if current_sweep:
                    candles_since_sweep = len(window[window.index > current_sweep.sweep_candle_time])

                    # Look for fresher sweep after 10 candles
                    if candles_since_sweep > 10:
                        fresh_liquidity = detect_all_liquidity(window)
                        fresh_sweeps = detect_sweeps(window, fresh_liquidity)
                        if bias_dir == "BULLISH":
                            fresh_matching = [s for s in fresh_sweeps if s.sweep_type == "SSL_SWEEP"
                                              and s.sweep_candle_time > current_sweep.sweep_candle_time]
                        else:
                            fresh_matching = [s for s in fresh_sweeps if s.sweep_type == "BSL_SWEEP"
                                              and s.sweep_candle_time > current_sweep.sweep_candle_time]
                        if fresh_matching:
                            current_sweep = fresh_matching[-1]
                            dbg_sweep_found += 1

                    # Check for MSS (optional quality boost — not required)
                    mss = detect_mss(window, current_sweep)
                    if mss:
                        expected_dir = "BULLISH" if bias_dir == "BULLISH" else "BEARISH"
                        if mss.direction == expected_dir:
                            current_mss = mss
                            setup_state = SetupState.MSS_CONFIRMED
                            dbg_mss_found += 1

                    # After 3 candles since sweep, try signal directly (no MSS required)
                    if candles_since_sweep >= 3 and setup_state == SetupState.SWEEP_DETECTED:
                        dbg_signal_attempted += 1
                        # Create a minimal MSS stub so generate_signal can run.
                        # Use `ts` (current candle) as mss_candle_time so that
                        # detect_order_blocks can find candles in the sweep→now window.
                        from smc_engine.structure import MSS as _MSS
                        stub_mss = current_mss or _MSS(
                            direction="BULLISH" if bias_dir == "BULLISH" else "BEARISH",
                            mss_candle_time=ts,
                            mss_level=current_sweep.swept_level,
                            mss_candle_close=float(candle["close"]),
                            reference_sweep=current_sweep,
                        )
                        signal = self._try_generate_signal(
                            window, htf_window, bias,
                            current_sweep, stub_mss, None,
                            current_price, session, session_priority,
                        )
                        if signal:
                            signal = check_signal_expiry(signal, current_price)
                            if not signal.expired:
                                all_signals.append(signal)
                                dbg_signal_generated += 1
                                _today = ts.strftime("%Y-%m-%d")
                                _day_trades = sum(1 for t in all_trades if t.entry_time.strftime("%Y-%m-%d") == _today)
                                if _day_trades < 3 and not _in_cooldown:
                                    if signal.active_confluences == ["SWEEP"]:
                                        active_trade = self._open_trade(signal, candle, ts)
                                        active_trade_entry_idx = i
                                        setup_state = SetupState.TRADE_OPEN
                                    else:
                                        active_signal = signal
                                        setup_state = SetupState.WAITING_FOR_ENTRY

            elif setup_state == SetupState.MSS_CONFIRMED:
                if current_mss:
                    dbg_signal_attempted += 1
                    signal = self._try_generate_signal(
                        window, htf_window, bias,
                        current_sweep, current_mss, None,
                        current_price, session, session_priority,
                    )
                    if signal:
                        signal = check_signal_expiry(signal, current_price)
                        if not signal.expired:
                            all_signals.append(signal)
                            dbg_signal_generated += 1
                            _today = ts.strftime("%Y-%m-%d")
                            _day_trades = sum(1 for t in all_trades if t.entry_time.strftime("%Y-%m-%d") == _today)
                            if _day_trades < 3:
                                if signal.active_confluences == ["SWEEP"]:
                                    active_trade = self._open_trade(signal, candle, ts)
                                    active_trade_entry_idx = i
                                    setup_state = SetupState.TRADE_OPEN
                                else:
                                    active_signal = signal
                                    setup_state = SetupState.WAITING_FOR_ENTRY

                    bos = detect_bos(window, current_mss)
                    if bos:
                        expected_dir = "BULLISH" if bias_dir == "BULLISH" else "BEARISH"
                        if bos.direction == expected_dir:
                            current_bos = bos
                            if setup_state != SetupState.WAITING_FOR_ENTRY:
                                setup_state = SetupState.BOS_CONFIRMED
                            dbg_bos_found += 1

            elif setup_state == SetupState.BOS_CONFIRMED:
                if current_mss and current_sweep:
                    dbg_signal_attempted += 1
                    signal = self._try_generate_signal(
                        window, htf_window, bias,
                        current_sweep, current_mss, current_bos,
                        current_price, session, session_priority,
                    )
                    if signal:
                        signal = check_signal_expiry(signal, current_price)
                        if not signal.expired:
                            all_signals.append(signal)
                            dbg_signal_generated += 1
                            _today = ts.strftime("%Y-%m-%d")
                            _day_trades = sum(1 for t in all_trades if t.entry_time.strftime("%Y-%m-%d") == _today)
                            if _day_trades < 3:
                                if signal.active_confluences == ["SWEEP"]:
                                    active_trade = self._open_trade(signal, candle, ts)
                                    active_trade_entry_idx = i
                                    setup_state = SetupState.TRADE_OPEN
                                else:
                                    active_signal = signal
                                    setup_state = SetupState.WAITING_FOR_ENTRY

            elif setup_state == SetupState.WAITING_FOR_ENTRY:
                if active_signal and active_signal.expired:
                    active_signal = None
                    if current_sweep and current_mss:
                        setup_state = SetupState.MSS_CONFIRMED
                    else:
                        setup_state = SetupState.WAITING_FOR_SWEEP
                        current_sweep = current_mss = current_bos = None

                elif active_signal and not active_signal.expired:
                    _max_per_day = 3
                    today_str = ts.strftime("%Y-%m-%d")
                    _today_count = sum(1 for t in all_trades if t.entry_time.strftime("%Y-%m-%d") == today_str)
                    _daily_limit_hit  = self._daily_loss_exceeded(all_trades, ts, self.config.account_size, max_daily_loss_pct=1.0)
                    _weekly_limit_hit = self._weekly_loss_exceeded(all_trades, ts, self.config.account_size, max_weekly_loss_pct=3.0)
                    if _today_count < _max_per_day and not _in_cooldown and not _daily_limit_hit and not _weekly_limit_hit:
                        active_signal = check_signal_expiry(active_signal, current_price)
                        if not active_signal.expired:
                            triggered = self._check_entry_triggered(active_signal, candle)
                            if triggered:
                                active_trade = self._open_trade(active_signal, candle, ts)
                                active_trade_entry_idx = i
                                setup_state = SetupState.TRADE_OPEN

            elif setup_state == SetupState.TRADE_OPEN:
                # Trade is managed at the top of the loop. If we reach here it means
                # active_trade is None (closed in a non-session candle without resetting
                # the state). Reset so we can look for new sweeps immediately.
                setup_state = SetupState.WAITING_FOR_SWEEP
                current_sweep = current_mss = current_bos = None
                active_signal = None

            # Reset if sweep is too old — scaled to timeframe
            # 1h+: 24 candles; shorter TFs: ~6 hours (72 candles at 5m) — full session window
            # Don't reset if a valid signal is already waiting for entry (let it live)
            _ltf_minutes = int(self.config.ltf.replace("m", "").replace("h", "")) * (60 if "h" in self.config.ltf else 1)
            _staleness_candles = 24 if _ltf_minutes >= 60 else max(12, min(72, 360 // _ltf_minutes))
            _has_live_signal = (
                setup_state == SetupState.WAITING_FOR_ENTRY
                and active_signal is not None
                and not active_signal.expired
            )
            if current_sweep and not _has_live_signal and setup_state not in (SetupState.WAITING_FOR_SWEEP,):
                candles_since_sweep = len(window[window.index > current_sweep.sweep_candle_time])
                if candles_since_sweep > _staleness_candles:
                    setup_state = SetupState.WAITING_FOR_SWEEP
                    current_sweep = current_mss = current_bos = None
                    active_signal = None

        logger.info(
            f"Backtest debug — in_session={dbg_in_session}, with_bias={dbg_with_bias}, "
            f"sweeps={dbg_sweep_found}, mss={dbg_mss_found}, bos={dbg_bos_found}, "
            f"signal_attempted={dbg_signal_attempted}, signal_generated={dbg_signal_generated}"
        )

        self._report_progress(95, "Calculating statistics...")

        metrics = calculate_metrics(all_trades, self.config.account_size)
        metrics["total_signals"] = len(all_signals)
        metrics["account_blown"] = False

        self._report_progress(100, "Backtest complete.")

        return BacktestResult(
            run_id=self.run_id,
            config=self.config,
            trades=all_trades,
            signals=all_signals,
            metrics=metrics,
            equity_curve=equity_curve,
            started_at=started_at,
            completed_at=datetime.utcnow(),
        )

    def _try_generate_signal(
        self,
        window: pd.DataFrame,
        htf_window: pd.DataFrame,
        bias: dict,
        sweep: LiquiditySweep,
        mss: MSS,
        bos: BOS,
        current_price: float,
        session: str,
        session_priority: str,
    ) -> Optional[TradeSignal]:
        """Attempt to generate a trade signal from current context."""
        direction = "BULLISH" if bias["active_direction"] == "BULLISH" else "BEARISH"

        # Detect confluences — FVGs from the reaction zone (up to 10 candles before sweep
        # or any time after, so we capture the initial displacement move)
        fvgs = detect_fvgs(window, direction)
        _ltf_m = int(self.config.ltf.replace("m","").replace("h","")) * (60 if "h" in self.config.ltf else 1)
        _pre_sweep_window = pd.Timedelta(minutes=_ltf_m * 10)
        fvgs = [f for f in fvgs if f.formation_time >= sweep.sweep_candle_time - _pre_sweep_window]
        fvgs = update_fvg_status(fvgs, window)
        active_fvg = get_active_fvg(fvgs, current_price, direction)

        obs = detect_order_blocks(window, mss, fvgs)
        obs = update_ob_status(obs, window)
        active_ob = next((ob for ob in obs if ob.status in ("INTACT", "TESTED")), None)

        # Use entry estimate (FVG/OB midpoint) to check if the ENTRY is in discount/premium,
        # not current_price (which is already above the zone after MSS fires).
        entry_price_est = (
            active_fvg.fvg_midpoint if active_fvg
            else (active_ob.entry_price() if active_ob else current_price)
        )
        pd_zone = detect_premium_discount(sweep, bos, entry_price_est, direction)

        # HTF confluences
        htf_fvgs = detect_fvgs(htf_window, direction)
        htf_obs = detect_order_blocks(htf_window, mss, htf_fvgs) if len(htf_window) > 10 else []

        entry_high = active_fvg.fvg_high if active_fvg else (active_ob.ob_high if active_ob else current_price * 1.001)
        entry_low = active_fvg.fvg_low if active_fvg else (active_ob.ob_low if active_ob else current_price * 0.999)

        htf_poi = detect_htf_poi_alignment(
            entry_high, entry_low,
            htf_fvgs, htf_obs, [],
        )

        liquidity = detect_all_liquidity(window)

        signal = generate_signal(
            htf_bias=bias,
            sweep=sweep,
            mss=mss,
            bos=bos,
            fvg=active_fvg,
            order_block=active_ob,
            premium_discount=pd_zone,
            htf_poi=htf_poi,
            liquidity_levels=liquidity,
            current_price=current_price,
            session=session,
            session_priority=session_priority,
            account_size=self.config.account_size,
            risk_pct=self.config.risk_pct,
            min_rr=self.config.min_rr,
            min_confluences=self.config.min_confluences,
        )

        # ── Fallback: sweep-based entry when FVG/OB signal fails ─────────────
        # Always attempt sweep entry when generate_signal returns None.
        # The FVG/OB-based signal may fail for many reasons (RR, confluences,
        # mitigated zones) even when valid FVGs exist in the window. The sweep
        # entry uses a different SL anchor (sweep extreme) and may succeed.
        if signal is None:
            signal = self._build_sweep_entry_signal(
                sweep, mss, bias, liquidity,
                current_price, session, session_priority,
            )

        return signal

    def _build_sweep_entry_signal(
        self,
        sweep: LiquiditySweep,
        mss: MSS,
        bias: dict,
        liquidity_levels,
        current_price: float,
        session: str,
        session_priority: str,
    ) -> Optional[TradeSignal]:
        """
        Fallback signal when no FVG/OB is available.
        Entry = current price (market entry). SL = sweep extreme ± buffer.
        Confluence = [SWEEP] — sweep structure alone qualifies.
        """
        from smc_engine.signals import TradeSignal as _TS
        from config import SetupState
        sig_dir: str = "LONG" if bias["active_direction"] == "BULLISH" else "SHORT"

        sl_buf = settings.SL_BUFFER_PCT
        if sig_dir == "LONG":
            sl = sweep.extreme_price * (1 - sl_buf)
            if sl >= current_price:
                return None
        else:
            sl = sweep.extreme_price * (1 + sl_buf)
            if sl <= current_price:
                return None

        risk = abs(current_price - sl)
        if risk < 0.5:
            return None

        min_reward = risk * self.config.min_rr
        if sig_dir == "LONG":
            viable = [l for l in liquidity_levels if l.side == "BSL" and l.status == "INTACT" and l.price >= current_price + min_reward]
            tp1 = min(viable, key=lambda l: l.price).price if viable else current_price + min_reward
        else:
            viable = [l for l in liquidity_levels if l.side == "SSL" and l.status == "INTACT" and l.price <= current_price - min_reward]
            tp1 = max(viable, key=lambda l: l.price).price if viable else current_price - min_reward

        rr = abs(tp1 - current_price) / risk
        if rr < self.config.min_rr:
            return None

        risk_usd = self.config.account_size * (self.config.risk_pct / 100)
        contracts = risk_usd / (risk * settings.NQ_POINT_VALUE)

        return _TS(
            signal_id=str(uuid.uuid4()),
            signal_timestamp=datetime.utcnow(),
            direction=sig_dir,
            state=SetupState.WAITING_FOR_ENTRY,
            entry_price=round(current_price, 2),
            stop_loss=round(sl, 2),
            take_profit_1=round(tp1, 2),
            take_profit_2=None,
            rr_ratio=round(rr, 2),
            contracts=round(contracts, 2),
            risk_amount_usd=round(risk_usd, 2),
            htf_bias={"active_direction": bias["active_direction"]},
            sweep=sweep,
            mss=mss,
            bos=None,
            fvg=None,
            order_block=None,
            premium_discount=None,
            htf_poi=None,
            active_confluences=["SWEEP"],
            confluence_count=1,
            signal_quality_score=2.5,
            session=session,
            session_priority=session_priority,
        )

    @staticmethod
    def _check_entry_triggered(signal: TradeSignal, candle) -> bool:
        """Check if a candle reached the entry limit price."""
        if signal.direction == "LONG":
            return candle["low"] <= signal.entry_price
        else:
            return candle["high"] >= signal.entry_price

    @staticmethod
    def _open_trade(signal: TradeSignal, candle, ts: datetime) -> BacktestTrade:
        return BacktestTrade(
            trade_id=str(uuid.uuid4()),
            direction=signal.direction,
            entry_price=signal.entry_price,
            stop_loss=signal.stop_loss,
            initial_stop_loss=signal.stop_loss,   # required for BE/trail logic in base_engine
            take_profit_1=signal.take_profit_1,
            take_profit_2=signal.take_profit_2,
            planned_rr=signal.rr_ratio,
            contracts=signal.contracts,
            entry_time=ts,
            session=signal.session,
            confluences_used=signal.active_confluences,
            signal=signal,
        )

    # _check_trade_exit and _close_trade are inherited from BaseBacktestEngine.
    # SMC uses settings.BE_TRIGGER_R / NQ_POINT_VALUE because BacktestConfig
    # does not define be_trigger_r / point_value — the base class falls back
    # to those settings automatically via getattr().

    def _manage_trade(self, trade, candle, ts, all_trades, equity_curve, equity):
        """Manage trade during filtered sessions — still check for exit."""
        result = self._check_trade_exit(trade, candle, ts)
        if result:
            trade = self._close_trade(trade, result, candle, ts, all_trades)
            new_equity = equity + (trade.pnl_usd or 0)
            equity_curve.append({"timestamp": ts.isoformat(), "equity": new_equity})
            return None
        return trade
