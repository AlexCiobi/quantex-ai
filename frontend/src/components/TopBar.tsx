import { useEffect } from 'react'
import { TrendingUp, TrendingDown } from 'lucide-react'
import { useAppStore } from '../store/appStore'
import { formatPrice, formatPct } from '../utils/format'
import { getCurrentPrice } from '../utils/api'
import clsx from 'clsx'

export default function TopBar() {
  const { currentPrice, priceChange, priceChangePct, session, ibkrStatus, wsConnected, setPrice } = useAppStore()

  useEffect(() => {
    getCurrentPrice().then(r => {
      const d = r.data
      setPrice(d.price, d.change, d.change_pct, d.timestamp)
    }).catch(() => {})
  }, [])

  const isUp = (priceChange ?? 0) >= 0

  return (
    <header className="h-[44px] bg-surface border-b border-border flex items-center px-4 gap-3 md:gap-5 shrink-0">
      {/* Logo — hidden on mobile (shown in bottom nav context) */}
      <div className="hidden md:flex items-center gap-2.5 mr-1">
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" className="text-accent">
          <path d="M3 17l6-6 4 4 8-8" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"/>
          <path d="M17 7h4v4" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"/>
        </svg>
        <span className="font-semibold text-[14px] text-text-primary tracking-wide">Quantex AI</span>
      </div>

      {/* Price — always visible */}
      <div className="flex items-center gap-3">
        <div>
          <div className="text-[10px] text-text-muted font-medium uppercase tracking-wider">NQ1!</div>
          <div className="font-mono text-[18px] font-semibold text-text-primary leading-tight">
            {currentPrice ? formatPrice(currentPrice) : '—'}
          </div>
        </div>
        {priceChange != null && (
          <div className={clsx('flex items-center gap-1 text-[12px] font-mono', isUp ? 'text-bull' : 'text-bear')}>
            {isUp ? <TrendingUp size={12} /> : <TrendingDown size={12} />}
            <span>{formatPct(priceChangePct)}</span>
          </div>
        )}
      </div>

      {/* Session — hidden on mobile */}
      <div className="hidden md:flex items-center gap-1.5">
        <div className={clsx(
          'w-[6px] h-[6px] rounded-full',
          session === 'NY_OPEN' || session === 'LONDON' ? 'bg-accent live-dot' : 'bg-text-muted',
        )} />
        <span className="text-[11px] text-text-secondary font-medium">{session}</span>
      </div>

      {/* Spacer */}
      <div className="flex-1" />

      {/* IBKR + WS Status — hidden on mobile */}
      <div className="hidden md:flex items-center gap-3">
        <div className="flex items-center gap-1.5">
          <div className={clsx(
            'w-[6px] h-[6px] rounded-full',
            ibkrStatus.connected ? 'bg-bull' : 'bg-bear',
          )} />
          <span className={clsx(
            'text-[11px] font-medium',
            ibkrStatus.connected ? 'text-text-secondary' : 'text-text-muted',
          )}>
            IBKR {ibkrStatus.connected ? (ibkrStatus.paper_mode ? 'PAPER' : 'LIVE') : 'OFF'}
          </span>
        </div>

        <div className="flex items-center gap-1.5">
          <div className={clsx(
            'w-[6px] h-[6px] rounded-full',
            wsConnected ? 'bg-accent live-dot' : 'bg-text-muted',
          )} />
          <span className={clsx(
            'text-[11px] font-medium',
            wsConnected ? 'text-accent' : 'text-text-muted',
          )}>
            {wsConnected ? 'LIVE' : 'OFF'}
          </span>
        </div>
      </div>

      {/* Mobile: just WS dot */}
      <div className="flex md:hidden items-center gap-1.5">
        <div className={clsx(
          'w-[6px] h-[6px] rounded-full',
          wsConnected ? 'bg-accent live-dot' : 'bg-text-muted',
        )} />
      </div>
    </header>
  )
}
