/**
 * Page 4 — Signal History (/signals)
 *
 * Layout:
 *   Top  : filter bar (strategy, symbol, source, direction, status)
 *   Body : paginated table from /api/backtest/signals
 */

import { useEffect, useState } from 'react'
import { Search, RefreshCw, TrendingUp, TrendingDown } from 'lucide-react'
import clsx from 'clsx'
import { listSignalsFromDB } from '../utils/api'
import { formatDatetime, formatPrice, formatUSD } from '../utils/format'
import { STRATEGY_META, ALL_STRATEGIES } from '../types'
import type { StoredSignal, Strategy } from '../types'

const PAGE_SIZE = 50

const STATUS_COLORS: Record<string, string> = {
  active:      'bg-accent/20 text-accent',
  triggered:   'bg-warn/20 text-warn',
  tp1_hit:     'bg-bull/20 text-bull',
  tp2_hit:     'bg-bull/30 text-bull',
  sl_hit:      'bg-bear/20 text-bear',
  invalidated: 'bg-surface-3 text-text-muted',
  expired:     'bg-surface-3 text-text-muted',
}

export default function SignalHistory() {
  const [signals, setSignals] = useState<StoredSignal[]>([])
  const [loading, setLoading] = useState(true)
  const [page, setPage] = useState(0)

  // Filters
  const [filterStrategy, setFilterStrategy] = useState<string>('ALL')
  const [filterSource, setFilterSource] = useState<string>('ALL')
  const [filterDirection, setFilterDirection] = useState<string>('ALL')
  const [filterStatus, setFilterStatus] = useState<string>('ALL')
  const [filterSymbol, setFilterSymbol] = useState<string>('')

  const fetchSignals = async () => {
    setLoading(true)
    try {
      const params: Record<string, any> = { limit: 200 }
      if (filterStrategy !== 'ALL') params.strategy = filterStrategy
      if (filterSource !== 'ALL') params.source = filterSource
      const r = await listSignalsFromDB(params)
      setSignals(r.data || [])
      setPage(0)
    } catch {
      setSignals([])
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { fetchSignals() }, [filterStrategy, filterSource])

  // Client-side filtering for direction, status, symbol
  const filtered = signals.filter(s => {
    if (filterDirection !== 'ALL' && s.direction !== filterDirection) return false
    if (filterStatus !== 'ALL' && s.status !== filterStatus) return false
    if (filterSymbol.trim()) {
      const q = filterSymbol.trim().toUpperCase()
      if (!s.symbol.toUpperCase().includes(q)) return false
    }
    return true
  })

  const paginated = filtered.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE)
  const totalPages = Math.ceil(filtered.length / PAGE_SIZE)

  const selectClass = 'bg-surface border border-border rounded-lg px-2 py-1.5 text-xs text-text-primary focus:border-accent focus:outline-none'

  return (
    <div className="flex flex-col h-full overflow-hidden">
      {/* Filter bar */}
      <div className="shrink-0 bg-surface border-b border-border px-3 md:px-4 py-2 flex items-center gap-2 md:gap-3 flex-wrap">
        {/* Strategy */}
        <select value={filterStrategy} onChange={e => setFilterStrategy(e.target.value)} className={selectClass}>
          <option value="ALL">All Strategies</option>
          {ALL_STRATEGIES.map(s => (
            <option key={s} value={s}>{STRATEGY_META[s as Strategy].label}</option>
          ))}
        </select>

        {/* Source */}
        <select value={filterSource} onChange={e => setFilterSource(e.target.value)} className={selectClass}>
          <option value="ALL">All Sources</option>
          <option value="live">Live</option>
          <option value="backtest">Backtest</option>
        </select>

        {/* Direction */}
        <select value={filterDirection} onChange={e => setFilterDirection(e.target.value)} className={selectClass}>
          <option value="ALL">Both Directions</option>
          <option value="LONG">Long only</option>
          <option value="SHORT">Short only</option>
        </select>

        {/* Status */}
        <select value={filterStatus} onChange={e => setFilterStatus(e.target.value)} className={selectClass}>
          <option value="ALL">All Statuses</option>
          <option value="active">Active</option>
          <option value="triggered">Triggered</option>
          <option value="tp1_hit">TP1 Hit</option>
          <option value="tp2_hit">TP2 Hit</option>
          <option value="sl_hit">SL Hit</option>
          <option value="invalidated">Invalidated</option>
          <option value="expired">Expired</option>
        </select>

        {/* Symbol search */}
        <div className="relative">
          <Search size={12} className="absolute left-2 top-1/2 -translate-y-1/2 text-text-muted" />
          <input
            type="text"
            placeholder="Symbol…"
            value={filterSymbol}
            onChange={e => setFilterSymbol(e.target.value)}
            className="bg-surface border border-border rounded-lg pl-6 pr-3 py-1.5 text-xs text-text-primary focus:border-accent focus:outline-none w-24"
          />
        </div>

        <button onClick={fetchSignals} className="flex items-center gap-1 text-xs text-text-muted hover:text-text-secondary ml-auto">
          <RefreshCw size={12} className={loading ? 'animate-spin' : ''} />
          Refresh
        </button>

        <span className="text-[10px] text-text-muted">{filtered.length} signal{filtered.length !== 1 ? 's' : ''}</span>
      </div>

      {/* Table */}
      <div className="flex-1 overflow-auto overflow-x-auto">
        {loading ? (
          <div className="flex items-center justify-center h-full text-text-muted text-sm">
            <RefreshCw size={14} className="animate-spin mr-2" /> Loading…
          </div>
        ) : filtered.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-full text-text-muted gap-2">
            <div className="text-sm">No signals found</div>
            <div className="text-xs">Adjust filters or run live analysis / a backtest</div>
          </div>
        ) : (
          <table className="w-full text-xs" style={{ minWidth: '600px' }}>
            <thead className="sticky top-0 bg-surface-2 border-b border-border z-10">
              <tr>
                {['Time', 'Strategy', 'Symbol', 'TF', 'Direction', 'Entry', 'SL', 'TP1', 'RR', 'Score', 'Status', 'Source', 'P&L'].map(h => (
                  <th key={h} className="px-3 py-2.5 text-left text-text-muted font-medium whitespace-nowrap">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {paginated.map(s => {
                const meta = s.strategy in STRATEGY_META ? STRATEGY_META[s.strategy as Strategy] : null
                return (
                  <tr key={s.id} className="border-b border-border/40 hover:bg-surface-2 transition-colors">
                    <td className="px-3 py-2 text-text-muted font-mono whitespace-nowrap">{formatDatetime(s.timestamp)}</td>
                    <td className="px-3 py-2">
                      {meta && (
                        <span
                          className="text-[10px] font-bold px-1.5 py-0.5 rounded whitespace-nowrap"
                          style={{ backgroundColor: `${meta.color}44`, color: meta.activeColor }}
                        >
                          {meta.shortLabel}
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 font-mono text-text-secondary">{s.symbol}</td>
                    <td className="px-3 py-2 text-text-muted">{s.timeframe}</td>
                    <td className="px-3 py-2">
                      <span className={clsx('flex items-center gap-0.5 font-semibold w-fit', s.direction === 'LONG' ? 'text-bull' : 'text-bear')}>
                        {s.direction === 'LONG' ? <TrendingUp size={10} /> : <TrendingDown size={10} />}
                        {s.direction}
                      </span>
                    </td>
                    <td className="px-3 py-2 font-mono text-text-primary">{formatPrice(s.entry_price)}</td>
                    <td className="px-3 py-2 font-mono text-bear">{formatPrice(s.stop_loss)}</td>
                    <td className="px-3 py-2 font-mono text-bull">{formatPrice(s.take_profit_1)}</td>
                    <td className="px-3 py-2 font-mono text-text-secondary">{s.risk_reward?.toFixed(1)}R</td>
                    <td className="px-3 py-2 text-text-muted">{s.confluence_score}</td>
                    <td className="px-3 py-2">
                      <span className={clsx('text-[10px] px-2 py-0.5 rounded-full font-semibold uppercase', STATUS_COLORS[s.status] ?? 'bg-surface-3 text-text-muted')}>
                        {s.status.replace('_', ' ')}
                      </span>
                    </td>
                    <td className="px-3 py-2">
                      <span className={clsx('text-[10px] px-1.5 py-0.5 rounded font-medium', s.source === 'live' ? 'bg-accent/15 text-accent' : 'bg-surface-3 text-text-muted')}>
                        {s.source}
                      </span>
                    </td>
                    <td className="px-3 py-2">
                      {s.pnl != null ? (
                        <span className={clsx('font-mono font-semibold', s.pnl >= 0 ? 'text-bull' : 'text-bear')}>
                          {s.pnl >= 0 ? '+' : ''}{formatUSD(s.pnl)}
                        </span>
                      ) : '—'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        )}
      </div>

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="shrink-0 border-t border-border px-4 py-2 flex items-center gap-3">
          <button
            onClick={() => setPage(p => Math.max(0, p - 1))}
            disabled={page === 0}
            className="text-xs px-3 py-1.5 rounded-lg bg-surface-2 text-text-secondary disabled:opacity-40 hover:bg-surface-3 transition-colors"
          >
            ← Prev
          </button>
          <span className="text-xs text-text-muted">
            Page {page + 1} of {totalPages}
          </span>
          <button
            onClick={() => setPage(p => Math.min(totalPages - 1, p + 1))}
            disabled={page >= totalPages - 1}
            className="text-xs px-3 py-1.5 rounded-lg bg-surface-2 text-text-secondary disabled:opacity-40 hover:bg-surface-3 transition-colors"
          >
            Next →
          </button>
        </div>
      )}
    </div>
  )
}
