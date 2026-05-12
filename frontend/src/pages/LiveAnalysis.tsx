/**
 * Page 2 — Live Analysis (/live)
 */

import { useEffect, useState } from 'react'
import { RefreshCw, Zap } from 'lucide-react'
import clsx from 'clsx'
import Chart from '../components/Chart'
import SignalCard from '../components/SignalCard'
import IBKRPanel from '../components/IBKRPanel'
import StrategySelector from '../components/StrategySelector'
import { useAppStore } from '../store/appStore'
import { getCandles, listSignalsFromDB } from '../utils/api'
import { formatPrice, formatDatetime } from '../utils/format'
import { STRATEGY_META, ALL_STRATEGIES } from '../types'
import type { Candle, StoredSignal, Strategy, StrategyOrAll } from '../types'

const SYMBOLS = ['NQ1!', 'ES1!', 'EURUSD', 'GBPUSD', 'BTCUSDT', 'ETHUSDT']
const TIMEFRAMES = ['1m', '5m', '15m', '1h', '4h', '1D']

// ── Signal list item ──────────────────────────────────────────────────────────

function LiveSignalRow({ signal }: { signal: StoredSignal }) {
  const meta = signal.strategy in STRATEGY_META
    ? STRATEGY_META[signal.strategy as Strategy]
    : null

  const statusColor: Record<string, string> = {
    active: 'text-accent',
    triggered: 'text-warn',
    tp1_hit: 'text-bull',
    tp2_hit: 'text-bull',
    sl_hit: 'text-bear',
    invalidated: 'text-text-muted',
  }

  return (
    <div className="bg-surface rounded-xl border border-border hover:border-border-hover p-2.5 transition-all duration-150">
      <div className="flex items-center justify-between mb-1.5">
        <div className="flex items-center gap-2">
          {meta && (
            <span className="text-[10px] text-text-muted uppercase tracking-[0.1em]">
              {meta.shortLabel}
            </span>
          )}
          <span className={clsx(
            'text-[12px] font-bold flex items-center gap-1',
            signal.direction === 'LONG' ? 'text-bull' : 'text-bear',
          )}>
            <span className="text-[8px]">{signal.direction === 'LONG' ? '\u25B2' : '\u25BC'}</span>
            {signal.direction}
          </span>
          <span className="text-[11px] font-mono text-text-muted">{signal.symbol}</span>
        </div>
        <span className="text-[10px] text-text-muted">{signal.timeframe}</span>
      </div>

      <div className="grid grid-cols-3 gap-2 text-[11px]">
        <div>
          <div className="text-text-muted text-[9px] uppercase tracking-wider">Entry</div>
          <div className="font-mono text-text-primary">{formatPrice(signal.entry_price)}</div>
        </div>
        <div>
          <div className="text-text-muted text-[9px] uppercase tracking-wider">SL</div>
          <div className="font-mono text-bear">{formatPrice(signal.stop_loss)}</div>
        </div>
        <div>
          <div className="text-text-muted text-[9px] uppercase tracking-wider">TP1</div>
          <div className="font-mono text-bull">{formatPrice(signal.take_profit_1)}</div>
        </div>
      </div>

      <div className="flex items-center justify-between mt-1.5">
        <span className="text-[10px] text-text-muted font-mono">{formatDatetime(signal.timestamp)}</span>
        <span className={clsx(
          'text-[10px] font-medium uppercase',
          statusColor[signal.status] ?? 'text-text-muted',
        )}>
          {signal.status.replace('_', ' ')}
        </span>
      </div>
    </div>
  )
}

// ── Main component ────────────────────────────────────────────────────────────

export default function LiveAnalysis() {
  const { activeSignal, selectedStrategy } = useAppStore()
  const [symbol, setSymbol] = useState('NQ1!')
  const [timeframe, setTimeframe] = useState('5m')
  const [candles, setCandles] = useState<Candle[]>([])
  const [signals, setSignals] = useState<StoredSignal[]>([])
  const [loadingChart, setLoadingChart] = useState(false)
  const [loadingSignals, setLoadingSignals] = useState(false)

  const fetchCandles = async () => {
    setLoadingChart(true)
    try {
      const r = await getCandles(symbol, timeframe, 500)
      setCandles(r.data.candles || [])
    } catch {
      setCandles([])
    } finally {
      setLoadingChart(false)
    }
  }

  const fetchSignals = async (strategy: StrategyOrAll) => {
    setLoadingSignals(true)
    try {
      const params: Record<string, any> = { limit: 30, source: 'live' }
      if (strategy !== 'ALL') params.strategy = strategy
      const r = await listSignalsFromDB(params)
      setSignals(r.data || [])
    } catch {
      setSignals([])
    } finally {
      setLoadingSignals(false)
    }
  }

  useEffect(() => { fetchCandles() }, [symbol, timeframe])
  useEffect(() => { fetchSignals(selectedStrategy) }, [selectedStrategy])

  useEffect(() => {
    const id = setInterval(() => fetchSignals(selectedStrategy), 15000)
    return () => clearInterval(id)
  }, [selectedStrategy])

  const badges: Partial<Record<StrategyOrAll, string | number>> = { ALL: signals.length }
  ALL_STRATEGIES.forEach(s => {
    badges[s] = signals.filter(sig => sig.strategy === s).length
  })

  return (
    <div className="flex flex-col h-full overflow-hidden">
      {/* Top controls */}
      <div className="shrink-0 bg-surface border-b border-border px-3 md:px-4 py-2 flex items-center gap-2 md:gap-3 overflow-x-auto">
        <select
          value={symbol}
          onChange={e => setSymbol(e.target.value)}
          className="bg-transparent border border-border rounded-lg px-2 py-1.5 text-[11px] text-text-primary font-mono shrink-0 focus:border-accent focus:outline-none transition-all duration-150"
        >
          {SYMBOLS.map(s => <option key={s} value={s}>{s}</option>)}
        </select>

        <div className="flex items-center gap-1 shrink-0 overflow-x-auto">
          {TIMEFRAMES.map(tf => (
            <button
              key={tf}
              onClick={() => setTimeframe(tf)}
              className={clsx(
                'px-2 py-1 rounded-lg text-[11px] font-mono font-medium transition-all duration-150',
                timeframe === tf
                  ? 'bg-surface-2 text-text-primary border border-border-hover'
                  : 'text-text-muted hover:text-text-secondary border border-transparent',
              )}
            >
              {tf}
            </button>
          ))}
        </div>

        {loadingChart && <RefreshCw size={11} className="animate-spin text-text-muted shrink-0" />}

        <StrategySelector showAll context="live" badges={badges} compact className="flex-1 min-w-0 hidden md:flex" />
      </div>

      {/* Body — stacks on mobile */}
      <div className="flex-1 overflow-hidden flex flex-col lg:flex-row">
        {/* Chart */}
        <div className="flex-1 min-w-0 p-2 md:p-3 overflow-y-auto">
          <Chart
            candles={candles}
            signal={activeSignal}
            height={typeof window !== 'undefined' && window.innerWidth < 768 ? 200 : 520}
          />
        </div>

        {/* Right panel — full width on mobile */}
        <div className="w-full lg:w-[260px] shrink-0 border-t lg:border-t-0 lg:border-l border-border flex flex-col overflow-hidden">
          {/* Live signals */}
          <div className="flex-1 overflow-y-auto p-3 flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <div className="text-[10px] text-text-muted font-medium uppercase tracking-[0.1em]">
                Live Signals
                <span className="text-text-muted ml-1">({signals.length})</span>
              </div>
              {loadingSignals && <RefreshCw size={10} className="animate-spin text-text-muted" />}
            </div>

            {activeSignal && (selectedStrategy === 'ALL' || selectedStrategy === 'SMC') && (
              <SignalCard signal={activeSignal} />
            )}

            {signals.map(s => (
              <LiveSignalRow key={s.id} signal={s} />
            ))}

            {!loadingSignals && signals.length === 0 && !activeSignal && (
              <div className="flex flex-col items-center justify-center py-12 text-text-muted">
                <Zap size={18} className="mb-2 opacity-20" />
                <div className="text-[11px]">No live signals yet</div>
              </div>
            )}
          </div>

          {/* IBKR */}
          <div className="shrink-0 border-t border-border p-3">
            <IBKRPanel />
          </div>
        </div>
      </div>
    </div>
  )
}
