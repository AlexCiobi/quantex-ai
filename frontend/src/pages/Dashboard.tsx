/**
 * Page 1 — Main Dashboard (/)
 */

import { useEffect, useState, useRef } from 'react'
import { useSearchParams } from 'react-router-dom'
import { Play, Square, TrendingUp, TrendingDown, Minus, Zap, X } from 'lucide-react'
import clsx from 'clsx'
import StrategySelector from '../components/StrategySelector'
import SignalCard from '../components/SignalCard'
import NewsFeed from '../components/NewsFeed'
import { useAppStore } from '../store/appStore'
import {
  startLiveAnalysis, stopLiveAnalysis, listSignalsFromDB,
} from '../utils/api'
import { formatPrice, formatUSD, formatPct } from '../utils/format'
import { STRATEGY_META, ALL_STRATEGIES } from '../types'
import type { StoredSignal, Strategy, StrategyOrAll } from '../types'

// ── Metric card ───────────────────────────────────────────────────────────

function MetricCard({
  label, value, sub, positive,
}: { label: string; value: string; sub?: string; positive?: boolean }) {
  return (
    <div
      className="rounded-xl p-3 md:p-4 flex flex-col gap-1 min-w-0 transition-all duration-200 cursor-default"
      style={{ background: 'rgba(13,8,33,0.75)', backdropFilter: 'blur(8px)', border: '1px solid rgba(167,139,250,0.12)', boxShadow: '0 4px 24px rgba(0,0,0,0.3)' }}
      onMouseEnter={e => {
        (e.currentTarget as HTMLElement).style.borderColor = 'rgba(167,139,250,0.3)'
        ;(e.currentTarget as HTMLElement).style.boxShadow = '0 0 16px rgba(167,139,250,0.1), 0 4px 24px rgba(0,0,0,0.3)'
      }}
      onMouseLeave={e => {
        (e.currentTarget as HTMLElement).style.borderColor = 'rgba(167,139,250,0.12)'
        ;(e.currentTarget as HTMLElement).style.boxShadow = '0 4px 24px rgba(0,0,0,0.3)'
      }}
    >
      <div className="text-[10px] md:text-[11px] uppercase tracking-[0.1em]" style={{ color: '#6b7280' }}>{label}</div>
      <div className={clsx(
        'font-bold font-mono leading-tight text-[20px] md:text-metric',
        positive === true ? 'text-bull' : positive === false ? 'text-bear' : 'text-text-primary',
      )}>
        {value}
      </div>
      {sub && <div className="text-[10px]" style={{ color: '#6b7280' }}>{sub}</div>}
    </div>
  )
}

// ── Market bias ──────────────────────────────────────────────────────────

function BiasPill({ bias }: { bias: string }) {
  return (
    <span className={clsx(
      'text-[10px] font-medium',
      bias === 'BULLISH' ? 'text-bull' :
      bias === 'BEARISH' ? 'text-bear' :
      'text-text-muted',
    )}>
      {bias === 'BULLISH' ? '\u25B2' : bias === 'BEARISH' ? '\u25BC' : '\u2013'} {bias}
    </span>
  )
}

const ASSETS = ['NQ', 'ES', 'EURUSD', 'GBPUSD', 'BTC', 'ETH']

function MarketBiasPanel({ signals }: { signals: StoredSignal[] }) {
  const biasByAsset: Record<string, string> = {}
  ASSETS.forEach(asset => {
    const assetSignals = signals.filter(s =>
      s.symbol.replace('1!', '').replace('USDT', '').startsWith(asset)
    )
    if (!assetSignals.length) {
      biasByAsset[asset] = 'NEUTRAL'
      return
    }
    const last = assetSignals[0]
    biasByAsset[asset] = last.direction === 'LONG' ? 'BULLISH' : 'BEARISH'
  })

  return (
    <div className="rounded-xl p-3" style={{ background: 'rgba(13,8,33,0.75)', backdropFilter: 'blur(8px)', border: '1px solid rgba(167,139,250,0.12)', boxShadow: '0 4px 24px rgba(0,0,0,0.3)' }}>
      <div className="text-[10px] uppercase tracking-[0.1em] font-medium mb-2.5" style={{ color: '#6b7280' }}>Market Bias</div>
      <div className="space-y-2">
        {ASSETS.map(asset => (
          <div key={asset} className="flex items-center justify-between">
            <span className="text-[11px] text-text-secondary font-mono w-16">{asset}</span>
            <BiasPill bias={biasByAsset[asset] || 'NEUTRAL'} />
          </div>
        ))}
      </div>
    </div>
  )
}

// ── Signal status badge ───────────────────────────────────────────────────

function StatusBadge({ status }: { status: string }) {
  const colorMap: Record<string, string> = {
    active: 'text-accent',
    triggered: 'text-warn',
    tp1_hit: 'text-bull',
    tp2_hit: 'text-bull',
    sl_hit: 'text-bear',
    invalidated: 'text-text-muted',
  }
  return (
    <span className={clsx('text-[10px] font-medium uppercase', colorMap[status] ?? 'text-text-muted')}>
      {status.replace('_', ' ')}
    </span>
  )
}

// ── Stored-signal card ────────────────────────────────────────────────────

function StoredSignalCard({ signal }: { signal: StoredSignal }) {
  const meta = signal.strategy in STRATEGY_META
    ? STRATEGY_META[signal.strategy as Strategy]
    : null

  return (
    <div
      className="rounded-xl p-3 transition-all duration-200"
      style={{ background: 'rgba(13,8,33,0.75)', backdropFilter: 'blur(8px)', border: '1px solid rgba(167,139,250,0.12)', boxShadow: '0 4px 24px rgba(0,0,0,0.3)' }}
      onMouseEnter={e => {
        (e.currentTarget as HTMLElement).style.borderColor = 'rgba(167,139,250,0.3)'
        ;(e.currentTarget as HTMLElement).style.boxShadow = '0 0 16px rgba(167,139,250,0.1), 0 4px 24px rgba(0,0,0,0.3)'
      }}
      onMouseLeave={e => {
        (e.currentTarget as HTMLElement).style.borderColor = 'rgba(167,139,250,0.12)'
        ;(e.currentTarget as HTMLElement).style.boxShadow = '0 4px 24px rgba(0,0,0,0.3)'
      }}
    >
      <div className="flex items-center justify-between mb-2">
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
          <span className="text-[11px] text-text-muted font-mono">{signal.symbol}</span>
          <span className="text-[10px] text-text-muted">{signal.timeframe}</span>
        </div>
        <StatusBadge status={signal.status} />
      </div>

      <div className="grid grid-cols-3 gap-3 text-[11px]">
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

      <div className="flex items-center gap-3 mt-2">
        <span className="text-[10px] text-text-muted font-mono">RR {signal.risk_reward?.toFixed(1)}R</span>
        <span className="text-[10px] text-text-muted font-mono">Score {signal.confluence_score}</span>
        {signal.pnl !== undefined && signal.pnl !== null && (
          <span className={clsx(
            'text-[10px] font-medium ml-auto font-mono',
            signal.pnl >= 0 ? 'text-bull' : 'text-bear',
          )}>
            {signal.pnl >= 0 ? '+' : ''}{formatUSD(signal.pnl)}
          </span>
        )}
      </div>
    </div>
  )
}

// ── News ticker ───────────────────────────────────────────────────────────

function NewsTicker() {
  const { headlines } = useAppStore()
  const tickerRef = useRef<HTMLDivElement>(null)

  if (!headlines.length) return null

  const items = [...headlines, ...headlines]

  return (
    <div className="h-7 bg-surface border-t border-border flex items-center overflow-hidden shrink-0">
      <div className="text-[9px] font-bold text-text-muted px-3 border-r border-border whitespace-nowrap shrink-0 uppercase tracking-wider">
        News
      </div>
      <div className="flex-1 overflow-hidden" ref={tickerRef}>
        <div className="flex gap-8 animate-[ticker_60s_linear_infinite] whitespace-nowrap">
          {items.map((h, i) => (
            <span
              key={i}
              className={clsx(
                'text-[10px] shrink-0',
                h.is_high_impact ? 'text-warn font-medium' : 'text-text-muted',
              )}
            >
              {h.headline}
            </span>
          ))}
        </div>
      </div>
    </div>
  )
}

// ── Main component ────────────────────────────────────────────────────────

export default function Dashboard() {
  const { activeSignal, selectedStrategy, currentPrice, priceChange, priceChangePct } = useAppStore()
  const [searchParams, setSearchParams] = useSearchParams()
  const [showPaymentBanner, setShowPaymentBanner] = useState(searchParams.get('payment') === 'success')
  const [liveRunning, setLiveRunning] = useState(false)
  const [signals, setSignals] = useState<StoredSignal[]>([])
  const [loadingSignals, setLoadingSignals] = useState(true)

  const fetchSignals = async (strategy: StrategyOrAll) => {
    setLoadingSignals(true)
    try {
      const params: Record<string, any> = { limit: 50, source: 'live' }
      if (strategy !== 'ALL') params.strategy = strategy
      const res = await listSignalsFromDB(params)
      setSignals(res.data || [])
    } catch {
      setSignals([])
    } finally {
      setLoadingSignals(false)
    }
  }

  useEffect(() => { fetchSignals(selectedStrategy) }, [selectedStrategy])

  useEffect(() => {
    const id = setInterval(() => fetchSignals(selectedStrategy), 30000)
    return () => clearInterval(id)
  }, [selectedStrategy])

  useEffect(() => {
    if (showPaymentBanner) {
      // Remove ?payment=success from URL without triggering a navigation
      const next = new URLSearchParams(searchParams)
      next.delete('payment')
      setSearchParams(next, { replace: true })
    }
  }, [])  // eslint-disable-line react-hooks/exhaustive-deps

  const toggleLive = async () => {
    if (liveRunning) {
      await stopLiveAnalysis()
      setLiveRunning(false)
    } else {
      await startLiveAnalysis()
      setLiveRunning(true)
    }
  }

  const activeCount = signals.filter(s => s.status === 'active').length
  const closedSignals = signals.filter(s => ['tp1_hit', 'tp2_hit', 'sl_hit'].includes(s.status))
  const wins = closedSignals.filter(s => ['tp1_hit', 'tp2_hit'].includes(s.status)).length
  const winRate = closedSignals.length ? (wins / closedSignals.length) * 100 : 0
  const todayPnl = signals.filter(s => {
    const ts = new Date(s.timestamp)
    const today = new Date()
    return ts.toDateString() === today.toDateString() && s.pnl !== undefined
  }).reduce((sum, s) => sum + (s.pnl ?? 0), 0)
  const totalPnl = signals.reduce((sum, s) => sum + (s.pnl ?? 0), 0)
  const triggered = signals.filter(s => s.status !== 'active').length
  const ratio = signals.length ? ((triggered / signals.length) * 100).toFixed(0) : '0'

  const badges: Partial<Record<StrategyOrAll, string | number>> = { ALL: signals.length }
  ALL_STRATEGIES.forEach(s => {
    badges[s] = signals.filter(sig => sig.strategy === s).length
  })

  return (
    <div className="flex flex-col h-full overflow-hidden">
      {/* Payment success banner */}
      {showPaymentBanner && (
        <div style={{
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          background: 'rgba(167,139,250,0.12)',
          borderBottom: '1px solid rgba(167,139,250,0.3)',
          padding: '10px 20px',
          flexShrink: 0,
        }}>
          <span style={{ fontSize: '13px', fontWeight: 500, color: '#c4b5fd' }}>
            Your subscription is now active. Welcome to Quantex AI.
          </span>
          <button
            onClick={() => setShowPaymentBanner(false)}
            style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#6b7280', padding: '2px' }}
          >
            <X size={16} />
          </button>
        </div>
      )}
      {/* Top controls bar */}
      <div className="shrink-0 px-3 md:px-4 py-2 flex items-center gap-2 md:gap-3 overflow-x-auto" style={{ background: 'rgba(13,8,33,0.85)', borderBottom: '1px solid rgba(167,139,250,0.1)' }}>
        <button
          onClick={toggleLive}
          style={liveRunning
            ? { background: 'rgba(248,113,113,0.08)', color: '#f87171', border: '1px solid rgba(248,113,113,0.2)' }
            : { background: 'linear-gradient(135deg, #a78bfa, #7c3aed)', color: '#fff', border: 'none', boxShadow: '0 0 12px rgba(167,139,250,0.35)' }
          }
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-[11px] font-semibold transition-all duration-150 shrink-0"
        >
          {liveRunning
            ? <><Square size={11} /> Stop</>
            : <><Play size={11} /> Start Live</>}
        </button>
        {liveRunning && <span className="live-dot w-[6px] h-[6px] rounded-full shrink-0" style={{ backgroundColor: '#a78bfa' }} />}
        <StrategySelector showAll context="live" badges={badges} compact className="flex-1 min-w-0" />
      </div>

      {/* Metric cards — 2 cols mobile, 3 cols tablet, 5 cols desktop */}
      <div className="shrink-0 grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-2 px-3 md:px-4 py-2">
        <MetricCard label="Active Signals" value={String(activeCount)} sub="today" />
        <MetricCard
          label="Win Rate (30d)"
          value={`${winRate.toFixed(0)}%`}
          sub={`${closedSignals.length} closed`}
          positive={winRate >= 50}
        />
        <MetricCard
          label="P&L Today"
          value={todayPnl >= 0 ? `+${formatUSD(todayPnl)}` : formatUSD(todayPnl)}
          positive={todayPnl > 0 ? true : todayPnl < 0 ? false : undefined}
        />
        <MetricCard
          label="Total P&L"
          value={totalPnl >= 0 ? `+${formatUSD(totalPnl)}` : formatUSD(totalPnl)}
          positive={totalPnl > 0 ? true : totalPnl < 0 ? false : undefined}
        />
        <MetricCard label="Trigger Rate" value={`${ratio}%`} sub={`${triggered}/${signals.length} triggered`} />
      </div>

      {/* Body: signals feed + right panel — stacks on mobile */}
      <div className="flex-1 overflow-hidden flex flex-col lg:flex-row gap-0">
        <div className="flex-1 overflow-y-auto px-3 md:px-4 pb-3 min-w-0">
          <div className="text-[10px] text-text-muted font-medium mb-2 flex items-center justify-between uppercase tracking-[0.1em]">
            <span>
              {selectedStrategy === 'ALL' ? 'All Strategies' : STRATEGY_META[selectedStrategy as Strategy]?.label}
              {' '} — {signals.length} signal{signals.length !== 1 ? 's' : ''}
            </span>
            {loadingSignals && <span className="text-[9px] text-text-muted normal-case tracking-normal">Refreshing…</span>}
          </div>

          {!loadingSignals && signals.length === 0 && (
            <div className="flex flex-col items-center justify-center py-16 text-text-muted">
              <Zap size={20} className="mb-2 opacity-20" />
              <div className="text-[12px]">No live signals yet</div>
              <div className="text-[11px] mt-1 text-text-muted">Start Live Analysis to generate signals</div>
            </div>
          )}

          <div className="space-y-2">
            {activeSignal && selectedStrategy === 'SMC' && (
              <SignalCard signal={activeSignal} />
            )}
            {signals.map(s => <StoredSignalCard key={s.id} signal={s} />)}
          </div>
        </div>

        {/* Right panel — full width below on mobile, fixed width on desktop */}
        <div className="w-full lg:w-[260px] shrink-0 flex flex-col gap-3 p-3 overflow-y-auto" style={{ borderTop: '1px solid rgba(167,139,250,0.1)' }}>
          <MarketBiasPanel signals={signals} />
          <div className="flex-1 min-h-0">
            <NewsFeed />
          </div>
        </div>
      </div>

      <NewsTicker />
    </div>
  )
}
