/**
 * Page 3 — Backtesting (/backtest)
 *
 * Layout:
 *   Top  : StrategySelector (no ALL)
 *   Body : config panel | results tabs | DB history section
 */

import { useState, useEffect, useRef } from 'react'
import { Play, AlertTriangle, Clock, TrendingUp, ChevronDown, ChevronRight } from 'lucide-react'
import clsx from 'clsx'
import BacktestDashboard from '../components/BacktestDashboard'
import EquityCurve from '../components/EquityCurve'
import TradeLog from '../components/TradeLog'
import TradingViewConfig from '../components/TradingViewConfig'
import CsvUpload from '../components/CsvUpload'
import StrategySelector from '../components/StrategySelector'
import { useAppStore } from '../store/appStore'
import {
  runBacktest, runContinuationBacktest, runBreakoutBacktest,
  runSupplyDemandBacktest, runNewsBacktest,
  getBacktestProgress, listBacktestRuns, getBacktestRunFromDB,
} from '../utils/api'
import { formatDate, formatUSD } from '../utils/format'
import { STRATEGY_META } from '../types'
import type { Strategy, BacktestRunSummary, BacktestResult } from '../types'

// ── Constants ─────────────────────────────────────────────────────────────────

const STRATEGY_DOT_COLOR: Record<string, string> = {
  SMC: '#a78bfa',
  CONTINUATION: '#3B82F6',
  BREAKOUT: '#F59E0B',
  SUPPLY_DEMAND: '#A855F7',
  NEWS: '#F97316',
}

const MAX_LOOKBACK: Record<string, number> = {
  '1m': 7, '5m': 60, '15m': 60, '1h': 730, '4h': 730, '1D': 3650, '1W': 3650,
}

const DEFAULT_DAYS: Record<string, number> = {
  '1m': 5, '5m': 60, '15m': 60, '1h': 180, '4h': 365, '1D': 730, '1W': 1460,
}

function daysAgo(n: number) {
  return new Date(Date.now() - n * 86400000).toISOString().slice(0, 10)
}

const SYMBOLS = ['NQ1!', 'ES1!', 'EURUSD', 'GBPUSD', 'BTCUSDT', 'ETHUSDT']

// ── Common form fields ────────────────────────────────────────────────────────

interface BaseForm {
  symbol: string
  ltf: string
  htf: string
  date_from: string
  date_to: string
  account_size: number
  risk_pct: number
  min_rr: number
}

function makeBase(ltf = '5m'): BaseForm {
  return {
    symbol: 'NQ1!',
    ltf,
    htf: '1D',
    date_from: daysAgo(DEFAULT_DAYS[ltf] ?? 28),
    date_to: new Date().toISOString().slice(0, 10),
    account_size: 100000,
    risk_pct: 1.5,
    min_rr: 2.0,
  }
}

// ── Input helpers ─────────────────────────────────────────────────────────────

const inputClass =
  'w-full rounded-lg px-3 py-2.5 md:py-2 text-[12px] font-mono text-text-primary ' +
  'focus:outline-none transition-all duration-150 ' +
  'placeholder:text-text-muted'

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <div>
      <label className="text-[10px] uppercase tracking-[0.1em] mb-1.5 block" style={{ color: '#a78bfa' }}>{label}</label>
      <div style={{ background: 'rgba(4,2,15,0.8)', border: '1px solid rgba(167,139,250,0.2)', borderRadius: '8px' }}
        className="focus-within:ring-2 focus-within:ring-[rgba(167,139,250,0.15)] transition-all duration-150"
        onFocusCapture={e => (e.currentTarget.style.borderColor = '#a78bfa')}
        onBlurCapture={e => (e.currentTarget.style.borderColor = 'rgba(167,139,250,0.2)')}
      >
        {children}
      </div>
      {hint && <div className="text-[9px] text-text-muted mt-0.5">{hint}</div>}
    </div>
  )
}

// ── DB History row ────────────────────────────────────────────────────────────

function HistoryRow({
  run, onLoad,
}: {
  run: BacktestRunSummary
  onLoad: (runId: string) => void
}) {
  const meta = run.strategy in STRATEGY_META ? STRATEGY_META[run.strategy as Strategy] : null
  const wr = run.win_rate != null ? `${run.win_rate.toFixed(1)}%` : '—'
  const pnl = run.total_pnl != null ? formatUSD(run.total_pnl) : '—'

  return (
    <tr
      className="border-b border-border/50 hover:bg-[rgba(255,255,255,0.02)] cursor-pointer transition-all duration-150"
      onClick={() => onLoad(run.run_id)}
    >
      <td className="px-3 py-2 whitespace-nowrap">
        {meta && (
          <span className="text-[10px] text-text-muted uppercase tracking-[0.1em]">
            {meta.shortLabel}
          </span>
        )}
      </td>
      <td className="px-3 py-2 font-mono text-[11px] text-text-secondary">{run.symbol}</td>
      <td className="px-3 py-2 text-[11px] text-text-muted">{run.timeframe}</td>
      <td className="px-3 py-2 text-[11px] text-text-muted whitespace-nowrap font-mono">
        {formatDate(run.start_date)} – {formatDate(run.end_date)}
      </td>
      <td className="px-3 py-2 text-[11px] text-text-secondary text-right font-mono">{run.total_trades ?? '—'}</td>
      <td className={clsx('px-3 py-2 text-[11px] font-mono text-right', run.win_rate != null && run.win_rate >= 50 ? 'text-bull' : 'text-bear')}>{wr}</td>
      <td className={clsx('px-3 py-2 text-[11px] font-mono text-right', run.total_pnl != null && run.total_pnl >= 0 ? 'text-bull' : 'text-bear')}>{pnl}</td>
      <td className="px-3 py-2 text-[11px] text-text-muted whitespace-nowrap font-mono">{formatDate(run.created_at)}</td>
    </tr>
  )
}

// ── Main component ────────────────────────────────────────────────────────────

export default function Backtesting() {
  const {
    backtestRunId, backtestProgress, backtestMessage, backtestResult, backtestRunning,
    setBacktestRunId, setBacktestProgress, setBacktestResult, setBacktestRunning, selectedStrategy,
  } = useAppStore()

  const [form, setForm] = useState<BaseForm>(makeBase())
  const [smcMinConf, setSmcMinConf] = useState(2)
  const [smcSessions, setSmcSessions] = useState(['LONDON', 'NY_OPEN'])

  // Strategy to run — exclude 'ALL'
  const strategy: Strategy = (selectedStrategy === 'ALL' ? 'SMC' : selectedStrategy) as Strategy

  const [activePresetDays, setActivePresetDays] = useState<number | null>(null)
  const [runError, setRunError] = useState<string | null>(null)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [historyRuns, setHistoryRuns] = useState<BacktestRunSummary[]>([])
  const [historyLoading, setHistoryLoading] = useState(false)
  const [activeTab, setActiveTab] = useState<'metrics' | 'equity' | 'trades'>('metrics')

  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const maxDays = MAX_LOOKBACK[form.ltf] ?? 60
  const selectedDays = Math.round((new Date(form.date_to).getTime() - new Date(form.date_from).getTime()) / 86400000)
  const rangeWarning = selectedDays > maxDays

  // Adapt dates when LTF changes
  const handleLtfChange = (ltf: string) => {
    const days = DEFAULT_DAYS[ltf] ?? 28
    setForm(f => ({ ...f, ltf, date_from: daysAgo(days) }))
  }

  const setPreset = (days: number) => {
    const capped = Math.min(days, maxDays)
    setForm(f => ({ ...f, date_from: daysAgo(capped), date_to: new Date().toISOString().slice(0, 10) }))
    setActivePresetDays(days)
  }

  // Poll progress
  useEffect(() => {
    if (!backtestRunId || !backtestRunning) return
    let errorCount = 0
    pollRef.current = setInterval(async () => {
      try {
        const prog = await getBacktestProgress(backtestRunId)
        const data = prog.data
        errorCount = 0
        if (data?.progress !== undefined) setBacktestProgress(data.progress, data.message || '')
        if (data?.status === 'COMPLETED' && data?.result) {
          setBacktestResult(data.result)
          setBacktestRunning(false)
          if (pollRef.current) clearInterval(pollRef.current)
        } else if (data?.status === 'FAILED') {
          setRunError(data.message || data.error || 'Backtest failed')
          setBacktestRunning(false)
          if (pollRef.current) clearInterval(pollRef.current)
        }
      } catch {
        if (++errorCount >= 5) {
          setRunError('Lost connection to server')
          setBacktestRunning(false)
          if (pollRef.current) clearInterval(pollRef.current)
        }
      }
    }, 2000)
    return () => { if (pollRef.current) clearInterval(pollRef.current) }
  }, [backtestRunId, backtestRunning])

  const handleRun = async () => {
    setBacktestRunId(null)
    setBacktestResult(null)
    setRunError(null)
    setBacktestProgress(0, 'Starting...')
    setBacktestRunning(true)
    try {
      const base = { ...form }
      let res
      if (strategy === 'SMC') {
        res = await runBacktest({ ...base, min_confluences: smcMinConf, session_filter: smcSessions })
      } else if (strategy === 'CONTINUATION') {
        res = await runContinuationBacktest(base)
      } else if (strategy === 'BREAKOUT') {
        res = await runBreakoutBacktest(base)
      } else if (strategy === 'SUPPLY_DEMAND') {
        res = await runSupplyDemandBacktest(base)
      } else {
        res = await runNewsBacktest(base)
      }
      setBacktestRunId(res.data.run_id)
    } catch (err: any) {
      const msg = err?.response?.data?.detail || err?.message || 'Failed to start backtest'
      setRunError(msg)
      setBacktestRunning(false)
    }
  }

  // Load DB history
  const loadHistory = async () => {
    setHistoryLoading(true)
    try {
      const params: Record<string, any> = { limit: 50 }
      if (strategy !== 'ALL' as any) params.strategy = strategy
      const r = await listBacktestRuns(params)
      setHistoryRuns(r.data || [])
    } catch {
      setHistoryRuns([])
    } finally {
      setHistoryLoading(false)
    }
  }

  useEffect(() => {
    if (historyOpen) loadHistory()
  }, [historyOpen, strategy])

  // Load a saved run into results
  const loadSavedRun = async (runId: string) => {
    try {
      const r = await getBacktestRunFromDB(runId)
      const full = r.data
      const result: BacktestResult = {
        run_id: full.run_id,
        config: full.parameters || {},
        metrics: {
          total_signals: full.total_trades || 0,
          total_trades: full.total_trades || 0,
          wins: Math.round((full.win_rate || 0) * (full.total_trades || 0)),
          losses: 0,
          breakevens: 0,
          win_rate: full.win_rate || 0,
          avg_rr_achieved: full.avg_rr || 0,
          profit_factor: full.profit_factor || 0,
          max_consecutive_losses: 0,
          max_drawdown_pct: full.max_drawdown_pct || 0,
          max_drawdown_points: 0,
          sharpe_ratio: full.sharpe_ratio || 0,
          total_pnl_points: 0,
          total_pnl_usd: full.total_pnl || 0,
          gross_profit_usd: 0,
          gross_loss_usd: 0,
          best_session: null,
          best_day_of_week: null,
          account_blown: false,
          account_blown_at: null,
        },
        equity_curve: full.equity_curve || [],
        trades: [],
        signals_count: full.total_trades || 0,
        started_at: full.created_at,
        completed_at: full.created_at,
      }
      setBacktestResult(result)
      setActiveTab('metrics')
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch {}
  }

  const meta = STRATEGY_META[strategy]

  return (
    <div className="flex flex-col h-full overflow-y-auto">
      <div className="p-3 md:p-4 space-y-3">
        {/* Strategy selector */}
        <div className="glass-card p-3 fade-in">
          <StrategySelector context="backtest" showAll={false} compact className="" />
        </div>

        {/* Data sources */}
        <TradingViewConfig />
        <CsvUpload />

        {/* Config panel */}
        <div className="glass-card p-4 fade-in fade-in-d1">
          <div
            className="flex items-center gap-2 mb-4 pl-3"
            style={{ borderLeft: '3px solid #a78bfa' }}
          >
            <span
              className="w-[6px] h-[6px] rounded-full shrink-0"
              style={{ backgroundColor: STRATEGY_DOT_COLOR[strategy] ?? '#a78bfa', filter: `drop-shadow(0 0 4px ${STRATEGY_DOT_COLOR[strategy] ?? '#a78bfa'})` }}
            />
            <div className="text-[11px] font-bold text-text-primary uppercase tracking-[0.12em]">
              {meta.label} — Configuration
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 md:gap-4">
            <Field label="Symbol">
              <select value={form.symbol} onChange={e => setForm(f => ({ ...f, symbol: e.target.value }))} className={inputClass}>
                {SYMBOLS.map(s => <option key={s} value={s}>{s}</option>)}
              </select>
            </Field>
            <Field label="Entry TF" hint={`Max ${maxDays >= 365 ? Math.round(maxDays / 365) + 'y' : maxDays + 'd'}`}>
              <select value={form.ltf} onChange={e => handleLtfChange(e.target.value)} className={inputClass}>
                {['1m', '5m', '15m', '1h'].map(tf => <option key={tf} value={tf}>{tf}</option>)}
              </select>
            </Field>
            <Field label="HTF Bias">
              <select value={form.htf} onChange={e => setForm(f => ({ ...f, htf: e.target.value }))} className={inputClass}>
                {['4h', '1D', '1W'].map(tf => <option key={tf} value={tf}>{tf}</option>)}
              </select>
            </Field>
            <Field label="Account ($)">
              <input type="number" value={form.account_size} onChange={e => setForm(f => ({ ...f, account_size: +e.target.value }))} className={inputClass} />
            </Field>
            <Field label="Risk %">
              <input type="number" step="0.1" value={form.risk_pct} onChange={e => setForm(f => ({ ...f, risk_pct: +e.target.value }))} className={inputClass} />
            </Field>
            <Field label="Min RR">
              <input type="number" step="0.1" value={form.min_rr} onChange={e => setForm(f => ({ ...f, min_rr: +e.target.value }))} className={inputClass} />
            </Field>
            <Field label="From">
              <input type="date" value={form.date_from} onChange={e => setForm(f => ({ ...f, date_from: e.target.value }))} className={inputClass} />
            </Field>
            <Field label="To">
              <input type="date" value={form.date_to} onChange={e => setForm(f => ({ ...f, date_to: e.target.value }))} className={inputClass} />
            </Field>
          </div>

          {/* SMC-specific params */}
          {strategy === 'SMC' && (
            <div className="mt-4 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3 md:gap-4">
              <Field label="Min Confluences">
                <select value={smcMinConf} onChange={e => setSmcMinConf(+e.target.value)} className={inputClass}>
                  <option value={1}>1 — FVG only</option>
                  <option value={2}>2 — FVG + OB / HTF / BOS</option>
                  <option value={3}>3 — FVG + BOS + 1 more</option>
                  <option value={4}>4 — All: FVG+BOS+OB+HTF</option>
                </select>
              </Field>
              <div className="col-span-3">
                <label className="text-[10px] text-text-muted uppercase tracking-[0.1em] mb-1.5 block">Session Filter</label>
                <div className="flex flex-wrap gap-3">
                  {['LONDON', 'NY_OPEN', 'NY_PM', 'ASIA'].map(s => (
                    <label key={s} className="flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={smcSessions.includes(s)}
                        onChange={e => setSmcSessions(prev =>
                          e.target.checked ? [...prev, s] : prev.filter(x => x !== s)
                        )}
                        className="accent-accent"
                      />
                      <span className="text-[11px] text-text-secondary">{s}</span>
                    </label>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* Date presets */}
          <div className="mt-3 flex items-center gap-2 flex-wrap">
            <span className="text-[10px] text-text-muted uppercase tracking-[0.1em]">Quick</span>
            {[{ label: '1W', days: 7 }, { label: '1M', days: 30 }, { label: '3M', days: 90 }, { label: '6M', days: 180 }, { label: '1Y', days: 365 }, { label: '2Y', days: 730 }].map(({ label, days }) => (
              <button
                key={label}
                onClick={() => setPreset(days)}
                disabled={days > maxDays}
                style={
                  days > maxDays
                    ? { background: 'transparent', border: '1px solid rgba(167,139,250,0.2)', borderRadius: '6px', color: '#6b7280', padding: '3px 10px', fontSize: '12px', cursor: 'not-allowed', opacity: 0.3, fontFamily: 'monospace' }
                    : activePresetDays === days
                      ? { background: 'rgba(167,139,250,0.2)', border: '1px solid #a78bfa', borderRadius: '6px', color: '#f8fafc', padding: '3px 10px', fontSize: '12px', cursor: 'pointer', fontFamily: 'monospace' }
                      : { background: 'transparent', border: '1px solid rgba(167,139,250,0.2)', borderRadius: '6px', color: '#c4b5fd', padding: '3px 10px', fontSize: '12px', cursor: 'pointer', fontFamily: 'monospace' }
                }
              >
                {label}
              </button>
            ))}
            <span className="text-[10px] text-text-muted font-mono ml-1">{selectedDays}d</span>
          </div>

          {rangeWarning && (
            <div className="mt-3 flex items-center gap-2 text-[11px] text-warn border border-warn/20 rounded-lg px-3 py-2">
              <AlertTriangle size={12} className="shrink-0" />
              <span>{form.ltf} data is only available for the last {maxDays} days. Switch to 1h for up to 2 years.</span>
            </div>
          )}

          <div className="mt-4 flex items-center gap-4">
            <button
              onClick={handleRun}
              disabled={backtestRunning}
              className={clsx(
                'relative flex items-center justify-center gap-2 px-6 py-2.5 rounded-[10px] font-semibold text-[12px] transition-all duration-200 overflow-hidden text-white',
                !backtestRunning && 'btn-glow-pulse hover:brightness-110 active:translate-y-0',
                backtestRunning && 'opacity-70 cursor-not-allowed',
              )}
              style={{ background: 'linear-gradient(135deg, #a78bfa, #7c3aed)', border: 'none', transform: backtestRunning ? undefined : undefined }}
            >
              {backtestRunning ? (
                <>
                  Running...
                  <div
                    className="absolute bottom-0 left-0 h-[2px] transition-all duration-300"
                    style={{ width: `${backtestProgress}%`, background: 'rgba(255,255,255,0.4)' }}
                  />
                </>
              ) : (
                <><Play size={12} /> Run {meta.shortLabel} Backtest</>
              )}
            </button>

            {backtestRunning && (
              <div className="flex-1">
                <div className="flex items-center justify-between text-[10px] text-text-muted mb-1 font-mono">
                  <span>{backtestMessage}</span>
                  <span>{Math.round(backtestProgress)}%</span>
                </div>
                <div className="w-full rounded-full h-[3px]" style={{ background: 'rgba(167,139,250,0.15)' }}>
                  <div className="h-[3px] rounded-full transition-all duration-300" style={{ width: `${backtestProgress}%`, background: 'linear-gradient(90deg, #7c3aed, #a78bfa)' }} />
                </div>
              </div>
            )}
          </div>

          {runError && (
            <div className="mt-3 flex items-start gap-2 border border-bear/20 rounded-lg px-3 py-2">
              <AlertTriangle size={12} className="text-bear shrink-0 mt-0.5" />
              <span className="text-[11px] text-bear">{runError}</span>
            </div>
          )}
        </div>

        {/* Results */}
        {backtestResult && (
          <div className="glass-card overflow-hidden fade-in fade-in-d2">
            {/* Tabs */}
            <div className="flex" style={{ borderBottom: '1px solid rgba(167,139,250,0.15)' }}>
              {(['metrics', 'equity', 'trades'] as const).map(tab => (
                <button
                  key={tab}
                  onClick={() => setActiveTab(tab)}
                  className={clsx(
                    'px-5 py-2.5 text-[11px] font-medium capitalize transition-all duration-150',
                    activeTab === tab
                      ? 'border-b-2'
                      : 'hover:text-text-secondary',
                  )}
                  style={activeTab === tab
                    ? { color: '#a78bfa', borderBottomColor: '#a78bfa' }
                    : { color: '#6b7280' }
                  }
                >
                  {tab === 'equity' ? 'Equity Curve' : tab === 'trades' ? `Trades (${backtestResult.trades.length})` : 'Metrics'}
                </button>
              ))}
              <div className="ml-auto flex items-center px-4 gap-3">
                <span className={clsx('text-[11px] font-mono font-medium', backtestResult.metrics.total_pnl_usd >= 0 ? 'text-bull' : 'text-bear')}>
                  {backtestResult.metrics.total_pnl_usd >= 0 ? '+' : ''}{formatUSD(backtestResult.metrics.total_pnl_usd)}
                </span>
                <span className="text-[10px] text-text-muted font-mono">
                  WR {backtestResult.metrics.win_rate.toFixed(1)}%
                </span>
              </div>
            </div>

            <div className="p-4">
              {activeTab === 'metrics' && <BacktestDashboard metrics={backtestResult.metrics} />}
              {activeTab === 'equity' && backtestResult.equity_curve?.length > 0 && (
                <EquityCurve
                  data={backtestResult.equity_curve}
                  initialEquity={backtestResult.config?.account_size || 100000}
                  height={220}
                />
              )}
              {activeTab === 'trades' && <TradeLog trades={backtestResult.trades} />}
            </div>
          </div>
        )}

        {/* DB History */}
        <div className="glass-card overflow-hidden fade-in fade-in-d3">
          <button
            onClick={() => setHistoryOpen(o => !o)}
            className="w-full flex items-center justify-between px-4 py-2.5 transition-all duration-150"
            style={{ background: 'transparent' }}
            onMouseEnter={e => (e.currentTarget.style.background = 'rgba(167,139,250,0.05)')}
            onMouseLeave={e => (e.currentTarget.style.background = 'transparent')}
          >
            <div className="flex items-center gap-2">
              <Clock size={12} className="text-text-muted" />
              <span className="text-[11px] font-medium text-text-secondary uppercase tracking-[0.1em]">Run History</span>
              {historyRuns.length > 0 && (
                <span className="text-[10px] text-text-muted font-mono">
                  {historyRuns.length}
                </span>
              )}
            </div>
            {historyOpen ? <ChevronDown size={12} className="text-text-muted" /> : <ChevronRight size={12} className="text-text-muted" />}
          </button>

          {historyOpen && (
            <div className="border-t border-border">
              {historyLoading ? (
                <div className="flex items-center justify-center py-8 text-text-muted text-[11px]">
                  Loading history...
                </div>
              ) : historyRuns.length === 0 ? (
                <div className="text-center py-8 text-text-muted text-[11px]">No runs yet</div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-[11px]">
                    <thead>
                      <tr className="border-b border-border">
                        {['Strategy', 'Symbol', 'TF', 'Period', 'Trades', 'Win%', 'P&L', 'Date'].map(h => (
                          <th key={h} className="px-3 py-2 text-left text-[10px] text-text-muted font-medium uppercase tracking-wider whitespace-nowrap">{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {historyRuns.map(run => (
                        <HistoryRow key={run.run_id} run={run} onLoad={loadSavedRun} />
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
