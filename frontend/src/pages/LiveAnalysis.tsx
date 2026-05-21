/**
 * Page — Live Analysis (/live)
 *
 * WebSocket connection to /live/ws/{clientId} drives real-time signals
 * from all 5 strategies. The legacy /ws connection (managed by appStore)
 * continues to supply the SMC active signal to the Chart component.
 */

import { useCallback, useEffect, useRef, useState } from 'react'
import { ChevronDown, ChevronUp, RefreshCw, Settings, Wifi, WifiOff, Zap } from 'lucide-react'
import clsx from 'clsx'
import Chart from '../components/Chart'
import StrategySelector from '../components/StrategySelector'
import { useAppStore } from '../store/appStore'
import { getCandles, getLiveSignalHistory, saveLiveConfig } from '../utils/api'
import { formatPrice, formatDatetime } from '../utils/format'
import { STRATEGY_META, ALL_STRATEGIES } from '../types'
import type { Candle, LiveSignal, LiveConfig, Strategy, StrategyOrAll } from '../types'

// ── Constants ─────────────────────────────────────────────────────────────────

const PROD_API_URL = 'https://quantexai-api.onrender.com'
const API_BASE = import.meta.env.VITE_API_URL || (import.meta.env.PROD ? PROD_API_URL : 'http://localhost:8000')
const WS_BASE  = API_BASE.replace(/^http/, 'ws')

const SYMBOLS    = ['NQ1!', 'ES1!', 'EURUSD', 'GBPUSD', 'BTCUSDT', 'ETHUSDT']
const TIMEFRAMES = ['1m', '5m', '15m', '1h', '4h', '1D']
const SESSIONS   = ['LONDON', 'NY_OPEN', 'NY_PM', 'PRE_MARKET', 'ASIA']

const DEFAULT_CONFIG: LiveConfig = {
  symbol:             'NQ1!',
  timeframe:          '5m',
  htf:                '1D',
  enabled_strategies: ['SMC', 'CONTINUATION', 'BREAKOUT', 'SUPPLY_DEMAND', 'NEWS'],
  risk_pct:           1.5,
  session_filter:     ['LONDON', 'NY_OPEN', 'NY_PM'],
  min_rr:             1.5,
  min_confidence:     0,
  poll_interval:      60,
}

// ── Colour helpers ────────────────────────────────────────────────────────────

function strategyColor(strategy: string): string {
  const meta = STRATEGY_META[strategy as Strategy]
  return meta?.activeColor ?? '#94a3b8'
}

function strategyLabel(strategy: string): string {
  const meta = STRATEGY_META[strategy as Strategy]
  return meta?.shortLabel ?? strategy
}

// ── WebSocket hook ────────────────────────────────────────────────────────────

type WsStatus = 'connecting' | 'connected' | 'disconnected' | 'error'

interface UseLiveWsResult {
  status:  WsStatus
  signals: LiveSignal[]
  lastHeartbeat: string | null
}

function useLiveWs(
  clientId: string,
  reconnectKey: number,
  onSignal: (sig: LiveSignal) => void,
  onProgress?: (step: string) => void,
): UseLiveWsResult {
  const [status, setStatus]   = useState<WsStatus>('connecting')
  const [signals, setSignals] = useState<LiveSignal[]>([])
  const [lastHeartbeat, setLastHeartbeat] = useState<string | null>(null)
  const wsRef      = useRef<WebSocket | null>(null)
  const retryRef   = useRef(0)
  const timerRef   = useRef<ReturnType<typeof setTimeout> | null>(null)

  const connect = useCallback(() => {
    if (wsRef.current) {
      wsRef.current.onopen = wsRef.current.onclose = wsRef.current.onerror = wsRef.current.onmessage = null
      wsRef.current.close()
    }
    setStatus('connecting')
    const url = `${WS_BASE}/live/ws/${clientId}`
    const ws  = new WebSocket(url)
    wsRef.current = ws

    ws.onopen = () => {
      setStatus('connected')
      retryRef.current = 0
    }

    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data) as LiveSignal
        if (msg.type === 'heartbeat') {
          setLastHeartbeat(msg.timestamp)
        } else if (msg.type === 'signal') {
          setSignals(prev => [msg, ...prev].slice(0, 100))
          onSignal(msg)
        } else if (msg.type === 'progress' && msg.step) {
          onProgress?.(msg.step)
        }
        // 'connected' and 'error' messages are informational
      } catch {
        // ignore malformed frames
      }
    }

    ws.onclose = () => {
      setStatus('disconnected')
      const attempt = retryRef.current
      if (attempt >= 5) return
      retryRef.current = attempt + 1
      const delay = Math.min(1000 * 2 ** attempt, 30_000)
      timerRef.current = setTimeout(connect, delay)
    }

    ws.onerror = () => setStatus('error')
  }, [clientId, reconnectKey]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    connect()
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current)
      wsRef.current?.close()
    }
  }, [connect])

  return { status, signals, lastHeartbeat }
}

// ── Analysis checklist ────────────────────────────────────────────────────────

const STEP_LABELS: Record<string, string> = {
  fetching_candles:    'Fetching candle data',
  preprocessing:       'Preprocessing data',
  running_smc:         'Running SMC strategy',
  running_continuation:'Running Continuation strategy',
  running_breakout:    'Running Breakout strategy',
  running_supply_demand:'Running Supply & Demand strategy',
  running_news:        'Running News & Sentiment strategy',
  applying_filters:    'Applying quality filters',
  checking_duplicates: 'Checking for duplicates',
  complete:            'Analysis complete',
}

const STRATEGY_STEP: Record<string, string> = {
  SMC:          'running_smc',
  CONTINUATION: 'running_continuation',
  BREAKOUT:     'running_breakout',
  SUPPLY_DEMAND:'running_supply_demand',
  NEWS:         'running_news',
}

function AnalysisChecklist({
  enabledStrategies,
  completedSteps,
  cycleComplete,
  countdown,
  wsStatus,
}: {
  enabledStrategies: string[]
  completedSteps: Set<string>
  cycleComplete: boolean
  countdown: number | null
  wsStatus: WsStatus
}) {
  const orderedSteps = [
    'fetching_candles',
    'preprocessing',
    ...enabledStrategies.map(s => STRATEGY_STEP[s]).filter(Boolean),
    'applying_filters',
    'checking_duplicates',
    'complete',
  ]

  const isVisible = wsStatus === 'connected' || completedSteps.size > 0

  if (!isVisible) return null

  if (cycleComplete) {
    return (
      <div style={{
        background: 'rgba(34,197,94,0.06)',
        border: '1px solid rgba(34,197,94,0.2)',
        borderRadius: '10px',
        padding: '8px 12px',
        marginBottom: '10px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        flexShrink: 0,
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
          <span style={{ color: '#22c55e', fontSize: '12px' }}>✓</span>
          <span style={{ fontSize: '11px', color: '#86efac' }}>Analysis complete</span>
        </div>
        {countdown !== null && (
          <span style={{ fontSize: '10px', color: '#6b7280', fontFamily: 'monospace' }}>
            Next scan in {countdown}s
          </span>
        )}
      </div>
    )
  }

  const inProgressStep = orderedSteps.find(s => !completedSteps.has(s))

  return (
    <div style={{
      background: 'rgba(13,8,33,0.5)',
      border: '1px solid rgba(167,139,250,0.12)',
      borderRadius: '10px',
      padding: '10px 12px',
      marginBottom: '10px',
      flexShrink: 0,
    }}>
      <div style={{
        fontSize: '9px', color: '#4b5563',
        textTransform: 'uppercase', letterSpacing: '0.1em',
        marginBottom: '8px',
      }}>
        Analysis Progress
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
        {orderedSteps.map(step => {
          const isDone       = completedSteps.has(step)
          const isInProgress = step === inProgressStep
          return (
            <div
              key={step}
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: '8px',
                padding: '3px 6px',
                borderRadius: '5px',
                borderLeft: isInProgress
                  ? '2px solid rgba(167,139,250,0.55)'
                  : '2px solid transparent',
                background: isInProgress ? 'rgba(124,58,237,0.07)' : 'transparent',
                transition: 'all 0.2s ease',
              }}
            >
              {isDone ? (
                <span style={{ color: '#22c55e', fontSize: '11px', width: '12px', flexShrink: 0, lineHeight: 1 }}>✓</span>
              ) : isInProgress ? (
                <span style={{
                  width: '10px', height: '10px',
                  border: '1.5px solid rgba(167,139,250,0.25)',
                  borderTop: '1.5px solid #a78bfa',
                  borderRadius: '50%',
                  animation: 'spin 0.7s linear infinite',
                  display: 'inline-block',
                  flexShrink: 0,
                }} />
              ) : (
                <span style={{
                  width: '10px', height: '10px', borderRadius: '50%',
                  background: 'rgba(107,114,128,0.2)',
                  flexShrink: 0, display: 'inline-block',
                }} />
              )}
              <span style={{
                fontSize: '11px',
                color: isDone ? '#6b7280' : isInProgress ? '#c4b5fd' : '#374151',
                transition: 'color 0.2s',
              }}>
                {STEP_LABELS[step] ?? step}
              </span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

// ── Connection status dot ─────────────────────────────────────────────────────

function StatusDot({ status }: { status: WsStatus }) {
  return (
    <div className="flex items-center gap-1.5">
      <span
        className={clsx(
          'w-2 h-2 rounded-full flex-shrink-0',
          status === 'connected'    && 'bg-bull animate-pulse',
          status === 'connecting'   && 'bg-warn animate-pulse',
          status === 'disconnected' && 'bg-text-muted',
          status === 'error'        && 'bg-bear',
        )}
      />
      <span className="text-[10px] text-text-muted capitalize">{status}</span>
    </div>
  )
}

// ── Live signal card ──────────────────────────────────────────────────────────

function LiveSignalCard({ signal, isNew }: { signal: LiveSignal; isNew: boolean }) {
  const color = strategyColor(signal.strategy ?? '')
  const label = strategyLabel(signal.strategy ?? '')

  return (
    <div
      className={clsx(
        'bg-surface rounded-xl border border-border p-3 transition-all duration-300',
        isNew ? 'opacity-0 -translate-y-2' : 'opacity-100 translate-y-0',
      )}
      style={{ borderLeftColor: color, borderLeftWidth: 3 }}
    >
      {/* Header */}
      <div className="flex items-center justify-between mb-2">
        <div className="flex items-center gap-2">
          <span
            className="text-[10px] font-bold uppercase tracking-widest px-1.5 py-0.5 rounded"
            style={{ color, backgroundColor: `${color}22` }}
          >
            {label}
          </span>
          <span className={clsx(
            'text-[12px] font-bold',
            signal.direction === 'LONG' ? 'text-bull' : 'text-bear',
          )}>
            {signal.direction === 'LONG' ? '▲' : '▼'} {signal.direction}
          </span>
        </div>
        <div className="flex items-center gap-2">
          {signal.session && (
            <span className="text-[9px] text-text-muted uppercase bg-surface-2 px-1.5 py-0.5 rounded">
              {signal.session}
            </span>
          )}
          <span className="text-[9px] text-text-muted font-mono">{signal.timeframe}</span>
        </div>
      </div>

      {/* Price grid */}
      <div className="grid grid-cols-3 gap-2 text-[11px] mb-2">
        <div>
          <div className="text-[9px] text-text-muted uppercase tracking-wider mb-0.5">Entry</div>
          <div className="font-mono text-text-primary">{formatPrice(signal.entry_price ?? 0)}</div>
        </div>
        <div>
          <div className="text-[9px] text-text-muted uppercase tracking-wider mb-0.5">SL</div>
          <div className="font-mono text-bear">{formatPrice(signal.stop_loss ?? 0)}</div>
        </div>
        <div>
          <div className="text-[9px] text-text-muted uppercase tracking-wider mb-0.5">TP1</div>
          <div className="font-mono text-bull">{formatPrice(signal.take_profit_1 ?? 0)}</div>
        </div>
      </div>

      {/* Footer */}
      <div className="flex items-center justify-between">
        <span className="text-[10px] text-text-muted font-mono">{formatDatetime(signal.timestamp)}</span>
        <div className="flex items-center gap-2">
          {signal.risk_reward !== undefined && signal.risk_reward !== null && (
            <span className="text-[10px] text-text-secondary font-mono">
              {signal.risk_reward.toFixed(1)}R
            </span>
          )}
          {signal.confidence !== undefined && signal.confidence !== null && (
            <span className="text-[10px] text-text-muted">
              {Math.round(signal.confidence * 100)}%
            </span>
          )}
        </div>
      </div>

      {/* Confluences */}
      {signal.active_confluences && signal.active_confluences.length > 0 && (
        <div className="flex flex-wrap gap-1 mt-1.5">
          {signal.active_confluences.map(c => (
            <span key={c} className="text-[9px] text-text-muted bg-surface-2 px-1 py-0.5 rounded">
              {c}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

// ── History signal row (compact) ──────────────────────────────────────────────

function HistoryRow({ signal }: { signal: LiveSignal }) {
  const color = strategyColor(signal.strategy ?? '')
  const label = strategyLabel(signal.strategy ?? '')
  return (
    <div className="flex items-center gap-2 py-1.5 border-b border-border last:border-0 text-[11px]">
      <span className="w-10 text-[9px] font-bold uppercase" style={{ color }}>{label}</span>
      <span className={clsx('font-bold w-8', signal.direction === 'LONG' ? 'text-bull' : 'text-bear')}>
        {signal.direction === 'LONG' ? '▲' : '▼'}
      </span>
      <span className="font-mono text-text-primary flex-1">{formatPrice(signal.entry_price ?? 0)}</span>
      <span className="text-text-muted font-mono text-[9px]">{formatDatetime(signal.timestamp)}</span>
    </div>
  )
}

// ── Config panel ──────────────────────────────────────────────────────────────

function ConfigPanel({
  clientId,
  config,
  onApply,
}: {
  clientId: string
  config: LiveConfig
  onApply: (cfg: LiveConfig) => void
}) {
  const [local, setLocal] = useState<LiveConfig>(config)
  const [saving, setSaving] = useState(false)

  const toggleStrategy = (s: Strategy) => {
    setLocal(prev => ({
      ...prev,
      enabled_strategies: prev.enabled_strategies.includes(s)
        ? prev.enabled_strategies.filter(x => x !== s)
        : [...prev.enabled_strategies, s],
    }))
  }

  const toggleSession = (s: string) => {
    setLocal(prev => ({
      ...prev,
      session_filter: prev.session_filter.includes(s)
        ? prev.session_filter.filter(x => x !== s)
        : [...prev.session_filter, s],
    }))
  }

  const handleApply = async () => {
    setSaving(true)
    try {
      await saveLiveConfig(clientId, local)
      onApply(local)
    } catch {
      // ignore — onApply still updates local state
      onApply(local)
    } finally {
      setSaving(false)
    }
  }

  const inputClass = 'bg-surface-2 border border-border rounded-lg px-2 py-1 text-[11px] text-text-primary w-full focus:border-accent focus:outline-none'

  return (
    <div className="flex flex-col gap-3 text-[11px]">
      {/* Symbol + Timeframe */}
      <div className="grid grid-cols-2 gap-2">
        <div>
          <div className="text-[9px] text-text-muted uppercase mb-1">Symbol</div>
          <select value={local.symbol} onChange={e => setLocal(p => ({ ...p, symbol: e.target.value }))} className={inputClass}>
            {SYMBOLS.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
        </div>
        <div>
          <div className="text-[9px] text-text-muted uppercase mb-1">Timeframe</div>
          <select value={local.timeframe} onChange={e => setLocal(p => ({ ...p, timeframe: e.target.value }))} className={inputClass}>
            {TIMEFRAMES.map(tf => <option key={tf} value={tf}>{tf}</option>)}
          </select>
        </div>
      </div>

      {/* Risk % + Min R:R */}
      <div className="grid grid-cols-2 gap-2">
        <div>
          <div className="text-[9px] text-text-muted uppercase mb-1">Risk %</div>
          <input
            type="number" step="0.1" min="0.1" max="2"
            value={local.risk_pct}
            onChange={e => setLocal(p => ({ ...p, risk_pct: +e.target.value }))}
            className={inputClass}
          />
        </div>
        <div>
          <div className="text-[9px] text-text-muted uppercase mb-1">Min R:R</div>
          <input
            type="number" step="0.1" min="1"
            value={local.min_rr}
            onChange={e => setLocal(p => ({ ...p, min_rr: +e.target.value }))}
            className={inputClass}
          />
        </div>
      </div>

      {/* Strategies */}
      <div>
        <div className="text-[9px] text-text-muted uppercase mb-1.5">Strategies</div>
        <div className="flex flex-wrap gap-1.5">
          {ALL_STRATEGIES.map(s => {
            const active = local.enabled_strategies.includes(s)
            const meta   = STRATEGY_META[s]
            return (
              <button
                key={s}
                onClick={() => toggleStrategy(s)}
                className={clsx(
                  'px-2 py-1 rounded-lg text-[10px] font-medium border transition-all duration-150',
                  active
                    ? 'border-current'
                    : 'border-border text-text-muted hover:border-border-hover',
                )}
                style={active ? { color: meta.activeColor, backgroundColor: `${meta.color}33` } : undefined}
              >
                {meta.shortLabel}
              </button>
            )
          })}
        </div>
      </div>

      {/* Session filter */}
      <div>
        <div className="text-[9px] text-text-muted uppercase mb-1.5">Sessions</div>
        <div className="flex flex-wrap gap-1.5">
          {SESSIONS.map(s => {
            const active = local.session_filter.includes(s)
            return (
              <button
                key={s}
                onClick={() => toggleSession(s)}
                className={clsx(
                  'px-2 py-1 rounded-lg text-[10px] border transition-all duration-150',
                  active
                    ? 'bg-accent/20 border-accent text-accent'
                    : 'border-border text-text-muted hover:border-border-hover',
                )}
              >
                {s}
              </button>
            )
          })}
        </div>
      </div>

      <button
        onClick={handleApply}
        disabled={saving}
        className="w-full py-1.5 rounded-lg bg-accent text-[11px] font-semibold text-white hover:bg-accent/90 transition-all disabled:opacity-50"
      >
        {saving ? 'Saving…' : 'Save & Apply'}
      </button>
    </div>
  )
}

// ── Main component ────────────────────────────────────────────────────────────

export default function LiveAnalysis() {
  const { activeSignal, selectedStrategy } = useAppStore()

  // Stable client_id for this browser session
  const clientIdRef = useRef(
    sessionStorage.getItem('live_client_id') ?? (() => {
      const id = crypto.randomUUID()
      sessionStorage.setItem('live_client_id', id)
      return id
    })(),
  )
  const clientId = clientIdRef.current

  // reconnectKey increment forces a new WS connection (after config apply)
  const [reconnectKey,  setReconnectKey]  = useState(0)
  const [config,        setConfig]        = useState<LiveConfig>(DEFAULT_CONFIG)
  const [showConfig,    setShowConfig]    = useState(false)
  const [newSignalIds,  setNewSignalIds]  = useState<Set<string>>(new Set())
  const [history,       setHistory]       = useState<LiveSignal[]>([])
  const [loadingHistory,setLoadingHistory]= useState(false)
  const [candles,       setCandles]       = useState<Candle[]>([])
  const [symbol,        setSymbol]        = useState('NQ1!')
  const [timeframe,     setTimeframe]     = useState('5m')

  // Checklist state
  const [completedSteps, setCompletedSteps] = useState<Set<string>>(new Set())
  const [cycleComplete,  setCycleComplete]  = useState(false)
  const [countdown,      setCountdown]      = useState<number | null>(null)
  const countdownRef = useRef<ReturnType<typeof setInterval> | null>(null)

  // Reset checklist when WS reconnects
  useEffect(() => {
    setCompletedSteps(new Set())
    setCycleComplete(false)
    setCountdown(null)
    if (countdownRef.current) { clearInterval(countdownRef.current); countdownRef.current = null }
  }, [reconnectKey])

  useEffect(() => () => { if (countdownRef.current) clearInterval(countdownRef.current) }, [])

  const handleProgress = useCallback((step: string) => {
    if (step === 'fetching_candles') {
      // New cycle starting — reset everything
      if (countdownRef.current) { clearInterval(countdownRef.current); countdownRef.current = null }
      setCompletedSteps(new Set(['fetching_candles']))
      setCycleComplete(false)
      setCountdown(null)
    } else if (step === 'complete') {
      setCompletedSteps(prev => new Set([...prev, 'complete']))
      setCycleComplete(true)
      const interval = _client_configs_poll_interval_ref.current
      setCountdown(interval)
      countdownRef.current = setInterval(() => {
        setCountdown(prev => {
          if (prev === null || prev <= 1) {
            if (countdownRef.current) { clearInterval(countdownRef.current); countdownRef.current = null }
            return null
          }
          return prev - 1
        })
      }, 1000)
    } else {
      setCompletedSteps(prev => new Set([...prev, step]))
    }
  }, [])

  // Keep a ref to the current poll_interval so the countdown closure stays fresh
  const _client_configs_poll_interval_ref = useRef(config.poll_interval)
  useEffect(() => { _client_configs_poll_interval_ref.current = config.poll_interval }, [config.poll_interval])

  // Notify animation: after 400ms mark signal as no longer "new"
  const handleNewSignal = useCallback((sig: LiveSignal) => {
    setNewSignalIds(prev => new Set([...prev, sig.id]))
    setTimeout(() => setNewSignalIds(prev => { const n = new Set(prev); n.delete(sig.id); return n }), 50)
  }, [])

  const { status, signals, lastHeartbeat } = useLiveWs(clientId, reconnectKey, handleNewSignal, handleProgress)

  // Chart candles
  useEffect(() => {
    getCandles(symbol, timeframe, 500)
      .then(r => setCandles(r.data.candles || []))
      .catch(() => setCandles([]))
  }, [symbol, timeframe])

  // Signal history from DB
  const fetchHistory = useCallback(() => {
    setLoadingHistory(true)
    getLiveSignalHistory(50)
      .then(r => setHistory((r.data.signals || []) as LiveSignal[]))
      .catch(() => {})
      .finally(() => setLoadingHistory(false))
  }, [])

  useEffect(() => {
    fetchHistory()
    const id = setInterval(fetchHistory, 30_000)
    return () => clearInterval(id)
  }, [fetchHistory])

  // Strategy filter for the live feed
  const filteredSignals = selectedStrategy === 'ALL'
    ? signals
    : signals.filter(s => s.strategy === selectedStrategy)

  const badges: Partial<Record<StrategyOrAll, string | number>> = { ALL: signals.length }
  ALL_STRATEGIES.forEach(s => { badges[s] = signals.filter(sig => sig.strategy === s).length })

  const handleConfigApply = (newCfg: LiveConfig) => {
    setConfig(newCfg)
    setSymbol(newCfg.symbol)
    setTimeframe(newCfg.timeframe)
    setShowConfig(false)
    setReconnectKey(k => k + 1)
  }

  return (
    <div className="flex flex-col h-full overflow-hidden">
      {/* ── Top controls ─────────────────────────────────────────────────── */}
      <div className="shrink-0 bg-surface border-b border-border px-3 md:px-4 py-2 flex items-center gap-2 md:gap-3 overflow-x-auto">
        {/* Symbol */}
        <select
          value={symbol}
          onChange={e => setSymbol(e.target.value)}
          className="bg-transparent border border-border rounded-lg px-2 py-1.5 text-[11px] text-text-primary font-mono shrink-0 focus:border-accent focus:outline-none transition-all"
        >
          {SYMBOLS.map(s => <option key={s} value={s}>{s}</option>)}
        </select>

        {/* Timeframe buttons */}
        <div className="flex items-center gap-1 shrink-0">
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

        {/* Strategy selector */}
        <StrategySelector showAll context="live" badges={badges} compact className="flex-1 min-w-0 hidden md:flex" />

        {/* WS status */}
        <StatusDot status={status} />

        {/* Config toggle */}
        <button
          onClick={() => setShowConfig(v => !v)}
          className="shrink-0 p-1.5 rounded-lg border border-border text-text-muted hover:border-border-hover hover:text-text-primary transition-all"
          title="Configure live analysis"
        >
          <Settings size={13} />
        </button>
      </div>

      {/* ── Config panel (collapsible) ────────────────────────────────────── */}
      {showConfig && (
        <div className="shrink-0 bg-surface border-b border-border px-4 py-3">
          <div className="flex items-center justify-between mb-3">
            <span className="text-[11px] font-semibold text-text-primary uppercase tracking-widest">
              Live Analysis Settings
            </span>
            <button onClick={() => setShowConfig(false)} className="text-text-muted hover:text-text-primary">
              <ChevronUp size={14} />
            </button>
          </div>
          <ConfigPanel clientId={clientId} config={config} onApply={handleConfigApply} />
        </div>
      )}

      {/* ── Body ─────────────────────────────────────────────────────────── */}
      <div className="flex-1 overflow-hidden flex flex-col lg:flex-row">
        {/* Chart */}
        <div className="flex-1 min-w-0 p-2 md:p-3 overflow-y-auto">
          <Chart
            candles={candles}
            signal={activeSignal}
            height={typeof window !== 'undefined' && window.innerWidth < 768 ? 200 : 480}
          />
        </div>

        {/* Right panel */}
        <div className="w-full lg:w-[280px] shrink-0 border-t lg:border-t-0 lg:border-l border-border flex flex-col overflow-hidden">

          {/* ── Live feed ──────────────────────────────────────────────────── */}
          <div className="flex-1 overflow-y-auto p-3 flex flex-col gap-2 min-h-0">
            <AnalysisChecklist
              enabledStrategies={config.enabled_strategies}
              completedSteps={completedSteps}
              cycleComplete={cycleComplete}
              countdown={countdown}
              wsStatus={status}
            />
            <div className="flex items-center justify-between">
              <div className="text-[10px] text-text-muted font-medium uppercase tracking-[0.1em]">
                Live Signals
                <span className="ml-1 text-text-muted">({filteredSignals.length})</span>
              </div>
              {lastHeartbeat && (
                <span className="text-[9px] text-text-muted font-mono">
                  {new Date(lastHeartbeat).toLocaleTimeString()}
                </span>
              )}
            </div>

            {filteredSignals.length === 0 && (
              <div className="flex flex-col items-center justify-center py-10 text-text-muted">
                <div className="relative mb-3">
                  <div className="w-8 h-8 rounded-full border border-text-muted/30 flex items-center justify-center">
                    <Zap size={14} className="opacity-30" />
                  </div>
                  {status === 'connected' && (
                    <span className="absolute inset-0 rounded-full border border-accent animate-ping opacity-20" />
                  )}
                </div>
                <div className="text-[11px]">
                  {status === 'connected' ? 'Scanning markets…' : 'Connecting…'}
                </div>
              </div>
            )}

            {filteredSignals.map(sig => (
              <LiveSignalCard
                key={sig.id}
                signal={sig}
                isNew={newSignalIds.has(sig.id)}
              />
            ))}
          </div>

          {/* Divider */}
          <div className="shrink-0 border-t border-border mx-3" />

          {/* ── History ────────────────────────────────────────────────────── */}
          <div className="shrink-0 max-h-48 overflow-y-auto p-3">
            <div className="flex items-center justify-between mb-2">
              <span className="text-[10px] text-text-muted font-medium uppercase tracking-[0.1em]">
                Recent Signals
              </span>
              {loadingHistory
                ? <RefreshCw size={10} className="animate-spin text-text-muted" />
                : <button onClick={fetchHistory} className="text-text-muted hover:text-text-primary">
                    <RefreshCw size={10} />
                  </button>
              }
            </div>

            {history.length === 0 && !loadingHistory && (
              <div className="text-[10px] text-text-muted text-center py-2">No history yet</div>
            )}

            {history.map(sig => (
              <HistoryRow key={sig.id} signal={sig} />
            ))}
          </div>

        </div>
      </div>
    </div>
  )
}
