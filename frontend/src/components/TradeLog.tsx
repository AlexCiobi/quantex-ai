import { useState } from 'react'
import clsx from 'clsx'
import type { BacktestTrade } from '../types'
import { formatPrice, formatPoints, formatUSD, formatRR, formatDatetime } from '../utils/format'

interface TradeLogProps {
  trades: BacktestTrade[]
}

type Filter = 'ALL' | 'LONG' | 'SHORT' | 'WIN' | 'LOSS' | 'BE'

export default function TradeLog({ trades }: TradeLogProps) {
  const [filter, setFilter] = useState<Filter>('ALL')
  const [page, setPage] = useState(0)
  const PAGE_SIZE = 20

  const filtered = trades.filter(t => {
    if (filter === 'ALL') return true
    if (filter === 'LONG') return t.direction === 'LONG'
    if (filter === 'SHORT') return t.direction === 'SHORT'
    if (filter === 'WIN') return t.result === 'WIN'
    if (filter === 'LOSS') return t.result === 'LOSS'
    if (filter === 'BE') return t.result === 'BREAKEVEN'
    return true
  })

  const paged = filtered.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE)
  const totalPages = Math.ceil(filtered.length / PAGE_SIZE)

  return (
    <div className="bg-surface rounded-xl border border-border overflow-hidden">
      {/* Filters */}
      <div className="flex items-center gap-1.5 px-4 py-2.5 border-b border-border">
        <span className="text-[10px] text-text-muted uppercase tracking-wider mr-2">Filter</span>
        {(['ALL', 'LONG', 'SHORT', 'WIN', 'LOSS', 'BE'] as Filter[]).map(f => (
          <button
            key={f}
            onClick={() => { setFilter(f); setPage(0) }}
            className={clsx(
              'text-[11px] px-2.5 py-1 rounded transition-all duration-150 font-medium',
              filter === f
                ? 'bg-accent text-bg'
                : 'text-text-muted hover:text-text-secondary hover:bg-surface-2'
            )}
          >
            {f}
          </button>
        ))}
        <span className="ml-auto text-[11px] text-text-muted font-mono">{filtered.length} trades</span>
      </div>

      {/* Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-[11px]" style={{ minWidth: '600px' }}>
          <thead>
            <tr className="border-b border-border bg-surface-2">
              {['Date', 'Dir', 'Entry', 'Exit', 'SL', 'TP', 'RR Plan', 'RR Got', 'PnL (pts)', 'PnL ($)', 'Result', 'Session', 'Confluences'].map(h => (
                <th key={h} className="px-3 py-2 text-left text-[10px] text-text-muted font-medium uppercase tracking-wider whitespace-nowrap">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {paged.map(t => {
              const isWin = t.result === 'WIN'
              const isLoss = t.result === 'LOSS'
              return (
                <tr
                  key={t.trade_id}
                  className={clsx(
                    'border-b border-border/50 hover:bg-[rgba(255,255,255,0.02)] transition-all duration-150 h-[44px]',
                    isWin && 'border-l-[3px] border-l-bull',
                    isLoss && 'border-l-[3px] border-l-bear',
                  )}
                >
                  <td className="px-3 py-2 text-text-secondary font-mono whitespace-nowrap">{formatDatetime(t.entry_time)}</td>
                  <td className="px-3 py-2">
                    <span className={clsx('font-medium flex items-center gap-1', t.direction === 'LONG' ? 'text-bull' : 'text-bear')}>
                      <span className="text-[8px]">{t.direction === 'LONG' ? '\u25B2' : '\u25BC'}</span>
                      {t.direction}
                    </span>
                  </td>
                  <td className="px-3 py-2 font-mono text-text-primary">{formatPrice(t.entry_price)}</td>
                  <td className="px-3 py-2 font-mono text-text-secondary">{t.exit_price ? formatPrice(t.exit_price) : '—'}</td>
                  <td className="px-3 py-2 font-mono text-bear">{formatPrice(t.stop_loss)}</td>
                  <td className="px-3 py-2 font-mono text-bull">{formatPrice(t.take_profit_1)}</td>
                  <td className="px-3 py-2 font-mono text-text-secondary">{formatRR(t.planned_rr)}</td>
                  <td className="px-3 py-2 font-mono text-text-primary">{t.achieved_rr != null ? formatRR(t.achieved_rr) : '—'}</td>
                  <td className={clsx('px-3 py-2 font-mono font-medium',
                    (t.pnl_points || 0) > 0 ? 'text-bull' : (t.pnl_points || 0) < 0 ? 'text-bear' : 'text-text-secondary'
                  )}>
                    {t.pnl_points != null ? formatPoints(t.pnl_points) : '—'}
                  </td>
                  <td className={clsx('px-3 py-2 font-mono font-medium',
                    (t.pnl_usd || 0) > 0 ? 'text-bull' : (t.pnl_usd || 0) < 0 ? 'text-bear' : 'text-text-secondary'
                  )}>
                    {t.pnl_usd != null ? formatUSD(t.pnl_usd) : '—'}
                  </td>
                  <td className="px-3 py-2">
                    <span className={clsx('text-[10px] font-semibold',
                      t.result === 'WIN' ? 'text-bull' :
                      t.result === 'LOSS' ? 'text-bear' :
                      'text-text-muted'
                    )}>
                      {t.result || '—'}
                    </span>
                  </td>
                  <td className="px-3 py-2 text-text-muted">{t.session}</td>
                  <td className="px-3 py-2 text-text-muted">{t.confluences_used.join(', ')}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      {/* Pagination */}
      {totalPages > 1 && (
        <div className="flex items-center justify-center gap-3 py-2.5 border-t border-border">
          <button
            onClick={() => setPage(p => Math.max(0, p - 1))}
            disabled={page === 0}
            className="text-[11px] px-3 py-1 rounded text-text-secondary hover:bg-surface-2 disabled:opacity-30 transition-all duration-150"
          >
            Prev
          </button>
          <span className="text-[11px] text-text-muted font-mono">{page + 1} / {totalPages}</span>
          <button
            onClick={() => setPage(p => Math.min(totalPages - 1, p + 1))}
            disabled={page >= totalPages - 1}
            className="text-[11px] px-3 py-1 rounded text-text-secondary hover:bg-surface-2 disabled:opacity-30 transition-all duration-150"
          >
            Next
          </button>
        </div>
      )}
    </div>
  )
}
