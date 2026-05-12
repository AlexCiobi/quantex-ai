import { useState } from 'react'
import {
  TrendingUp, TrendingDown, Target, Shield, Zap,
  CheckCircle, XCircle, AlertTriangle, Clock, Send
} from 'lucide-react'
import clsx from 'clsx'
import type { TradeSignal } from '../types'
import { formatPrice, formatRR, formatUSD, formatDatetime } from '../utils/format'
import { placeOrder } from '../utils/api'

interface SignalCardProps {
  signal: TradeSignal
  onOrderPlaced?: (orderId: number) => void
}

const DECISION_STYLES: Record<string, { text: string }> = {
  'ENTER':              { text: 'text-bull' },
  'ENTER WITH CAUTION': { text: 'text-warn' },
  'HOLD — NEWS RISK':   { text: 'text-bear' },
  'WAIT':               { text: 'text-text-secondary' },
  'INVALID':            { text: 'text-bear' },
}

function ConfluenceBar({ score }: { score: number }) {
  const pct = Math.min(100, Math.max(0, score * 10))
  const color = pct >= 70 ? '#00C896' : pct >= 40 ? '#F59E0B' : '#FF4560'
  return (
    <div className="w-full h-[3px] bg-surface-2 rounded-full overflow-hidden">
      <div
        className="h-full rounded-full transition-all duration-150"
        style={{ width: `${pct}%`, backgroundColor: color }}
      />
    </div>
  )
}

export default function SignalCard({ signal, onOrderPlaced }: SignalCardProps) {
  const [placing, setPlacing] = useState(false)
  const [placed, setPlaced] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const decision = signal.final_decision || 'WAIT'
  const style = DECISION_STYLES[decision] || DECISION_STYLES['WAIT']
  const canEnter = decision === 'ENTER' || decision === 'ENTER WITH CAUTION'

  const handlePlaceOrder = async () => {
    if (!canEnter || placing || placed) return
    setPlacing(true)
    setError(null)
    try {
      const res = await placeOrder(signal.signal_id)
      setPlaced(true)
      onOrderPlaced?.(res.data.order_id)
    } catch (e: any) {
      setError(e.response?.data?.detail || 'Failed to place order')
    } finally {
      setPlacing(false)
    }
  }

  return (
    <div className="rounded-xl border border-border hover:border-border-hover p-4 transition-all duration-150 bg-surface">
      {/* Header */}
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <span className="text-[10px] text-text-muted uppercase tracking-[0.1em]">{signal.strategy || 'SMC'}</span>
        </div>
        <span className={clsx('text-[11px] font-medium', style.text)}>{decision}</span>
      </div>

      {/* Direction */}
      <div className="mb-3">
        <span className={clsx('text-[20px] font-bold', signal.direction === 'LONG' ? 'text-bull' : 'text-bear')}>
          {signal.direction === 'LONG' ? '\u25B2 ' : '\u25BC '}{signal.direction}
        </span>
        <span className="text-text-muted text-[12px] ml-2">NQ1!</span>
      </div>

      {/* Price Levels — 3 column grid */}
      <div className="grid grid-cols-3 gap-3 mb-3">
        <div>
          <div className="text-[10px] text-text-muted uppercase tracking-wider mb-0.5">Entry</div>
          <div className="font-mono text-[13px] text-text-primary font-medium">{formatPrice(signal.entry_price)}</div>
        </div>
        <div>
          <div className="text-[10px] text-text-muted uppercase tracking-wider mb-0.5">Stop</div>
          <div className="font-mono text-[13px] text-bear font-medium">{formatPrice(signal.stop_loss)}</div>
        </div>
        <div>
          <div className="text-[10px] text-text-muted uppercase tracking-wider mb-0.5">TP1</div>
          <div className="font-mono text-[13px] text-bull font-medium">{formatPrice(signal.take_profit_1)}</div>
        </div>
      </div>

      {/* Stats row */}
      <div className="flex gap-4 mb-3 text-[11px]">
        <span className="text-text-muted">RR <span className="text-text-primary font-mono font-medium">{formatRR(signal.rr_ratio)}</span></span>
        <span className="text-text-muted">Risk <span className="text-text-primary font-mono">{formatUSD(signal.risk_amount_usd)}</span></span>
      </div>

      {/* Confluence bar */}
      <div className="mb-3">
        <div className="flex items-center justify-between mb-1">
          <span className="text-[10px] text-text-muted uppercase tracking-wider">Confluence</span>
          <span className="text-[10px] font-mono text-text-secondary">{signal.signal_quality_score}/10</span>
        </div>
        <ConfluenceBar score={signal.signal_quality_score} />
      </div>

      {/* Confluence tags */}
      {signal.active_confluences.length > 0 && (
        <div className="flex flex-wrap gap-1 mb-3">
          {signal.active_confluences.map(c => (
            <span key={c} className="text-[10px] px-1.5 py-0.5 text-text-secondary border border-border rounded font-medium">
              {c.replace('_', ' ')}
            </span>
          ))}
        </div>
      )}

      {/* AI Analysis */}
      {(signal.technical_reasoning || signal.news_summary) && (
        <div className="space-y-2 mb-3">
          {signal.technical_reasoning && (
            <div className="bg-surface-2 rounded-lg p-2.5">
              <div className="text-[10px] text-text-muted uppercase tracking-wider mb-1">Technical</div>
              <p className="text-[11px] text-text-secondary leading-relaxed">{signal.technical_reasoning}</p>
            </div>
          )}
          {signal.news_summary && (
            <div className="bg-surface-2 rounded-lg p-2.5">
              <div className="flex items-center justify-between mb-1">
                <div className="text-[10px] text-text-muted uppercase tracking-wider">News</div>
                <span className={clsx('text-[10px] font-medium',
                  signal.news_sentiment === 'BULLISH' ? 'text-bull' :
                  signal.news_sentiment === 'BEARISH' ? 'text-bear' : 'text-text-secondary'
                )}>
                  {signal.news_sentiment} · {signal.news_risk_level}
                </span>
              </div>
              <p className="text-[11px] text-text-secondary leading-relaxed">{signal.news_summary}</p>
            </div>
          )}
        </div>
      )}

      {/* Session + timestamp */}
      <div className="flex items-center justify-between text-[10px] text-text-muted mb-3">
        <span>{signal.session} · {signal.session_priority}</span>
        <span className="font-mono">{formatDatetime(signal.signal_timestamp)}</span>
      </div>

      {/* Place Order button */}
      {canEnter && !placed && (
        <button
          onClick={handlePlaceOrder}
          disabled={placing}
          className={clsx(
            'w-full py-2.5 rounded-lg font-semibold text-[12px] transition-all duration-150 relative overflow-hidden',
            'bg-accent hover:bg-accent-hover text-bg',
            placing && 'opacity-70 cursor-not-allowed'
          )}
        >
          {placing ? 'Running...' : `SEND ORDER — ${signal.direction} ${signal.contracts.toFixed(1)} NQ`}
          {placing && (
            <div className="absolute bottom-0 left-0 h-[2px] bg-bg/30 animate-[shimmer_1.5s_ease-in-out_infinite]" style={{ width: '100%' }} />
          )}
        </button>
      )}

      {placed && (
        <div className="w-full flex items-center justify-center gap-2 py-2.5 rounded-lg bg-bull/[0.08] text-bull text-[12px] font-medium">
          <CheckCircle size={14} />
          Order Sent
        </div>
      )}

      {error && (
        <div className="mt-2 text-[11px] text-bear text-center">{error}</div>
      )}
    </div>
  )
}
