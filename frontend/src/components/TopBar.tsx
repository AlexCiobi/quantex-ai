import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { TrendingUp, TrendingDown } from 'lucide-react'
import { useAppStore } from '../store/appStore'
import { useAuth } from '../contexts/AuthContext'
import { formatPrice, formatPct } from '../utils/format'
import { getCurrentPrice } from '../utils/api'
import clsx from 'clsx'

export default function TopBar() {
  const { currentPrice, priceChange, priceChangePct, session, ibkrStatus, wsConnected, setPrice } = useAppStore()
  const { user, signOut } = useAuth()
  const [dropdownOpen, setDropdownOpen] = useState(false)
  const dropdownRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    getCurrentPrice().then(r => {
      const d = r.data
      setPrice(d.price, d.change, d.change_pct, d.timestamp)
    }).catch(() => {})
  }, [])

  useEffect(() => {
    if (!dropdownOpen) return
    const handler = (e: MouseEvent) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target as Node)) {
        setDropdownOpen(false)
      }
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [dropdownOpen])

  const isUp = (priceChange ?? 0) >= 0
  const isActiveSession = session === 'NY_OPEN' || session === 'LONDON'

  const avatarLetter = user?.email?.[0]?.toUpperCase() ?? '?'
  const avatarUrl = user?.user_metadata?.avatar_url as string | undefined

  return (
    <header
      className="h-[44px] flex items-center px-4 gap-3 md:gap-5 shrink-0"
      style={{
        background: 'linear-gradient(180deg, #13151B 0%, #0A0B0E 100%)',
        borderBottom: '1px solid rgba(255,255,255,0.07)',
      }}
    >
      {/* Logo — desktop only */}
      <div className="hidden md:flex items-center mr-1">
        <img src="/logo.png" alt="Quantex AI" style={{ height: '30px', width: '30px', objectFit: 'contain', borderRadius: '4px' }} />
      </div>

      {/* Price */}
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

      {/* Session */}
      <div className="hidden md:flex items-center gap-1.5">
        <div
          className={clsx('w-[6px] h-[6px] rounded-full', isActiveSession ? 'live-dot' : '')}
          style={{ backgroundColor: isActiveSession ? '#00C896' : '#3B82F6' }}
        />
        <span className="text-[11px] text-text-secondary font-medium">{session}</span>
      </div>

      <div className="flex-1" />

      {/* IBKR + WS */}
      <div className="hidden md:flex items-center gap-3">
        <div className="flex items-center gap-1.5">
          <div
            className="w-[6px] h-[6px] rounded-full"
            style={{ backgroundColor: ibkrStatus.connected ? '#00C896' : '#3B82F6' }}
          />
          <span className={clsx('text-[11px] font-medium', ibkrStatus.connected ? 'text-text-secondary' : 'text-text-muted')}>
            IBKR {ibkrStatus.connected ? (ibkrStatus.paper_mode ? 'PAPER' : 'LIVE') : 'OFF'}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <div
            className={clsx('w-[6px] h-[6px] rounded-full', wsConnected ? 'live-dot' : '')}
            style={{ backgroundColor: wsConnected ? '#00C896' : '#4B5563' }}
          />
          <span className={clsx('text-[11px] font-medium', wsConnected ? 'text-accent' : 'text-text-muted')}>
            {wsConnected ? 'LIVE' : 'OFF'}
          </span>
        </div>
      </div>

      {/* Mobile WS dot */}
      <div className="flex md:hidden items-center gap-1.5">
        <div
          className={clsx('w-[6px] h-[6px] rounded-full', wsConnected ? 'live-dot' : '')}
          style={{ backgroundColor: wsConnected ? '#00C896' : '#4B5563' }}
        />
      </div>

      {/* User avatar / sign-in */}
      {user ? (
        <div ref={dropdownRef} style={{ position: 'relative' }}>
          <button
            onClick={() => setDropdownOpen(o => !o)}
            style={{
              width: '34px', height: '34px',
              borderRadius: '50%',
              border: '1.5px solid rgba(255,255,255,0.12)',
              cursor: 'pointer',
              overflow: 'hidden',
              padding: 0,
              background: '#00C896',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              flexShrink: 0,
            }}
          >
            {avatarUrl ? (
              <img src={avatarUrl} alt="avatar" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
            ) : (
              <span style={{ fontSize: '14px', fontWeight: 700, color: '#0A0B0E', lineHeight: 1 }}>
                {avatarLetter}
              </span>
            )}
          </button>

          {dropdownOpen && (
            <div style={{
              position: 'absolute',
              top: 'calc(100% + 8px)',
              right: 0,
              minWidth: '200px',
              background: '#1A1D24',
              border: '1px solid rgba(255,255,255,0.1)',
              borderRadius: '10px',
              padding: '8px 0',
              zIndex: 200,
            }}>
              <div style={{ padding: '10px 16px', fontSize: '12px', color: '#8B92A5', borderBottom: '1px solid rgba(255,255,255,0.07)' }}>
                {user.email}
              </div>
              <button
                onClick={() => setDropdownOpen(false)}
                style={{
                  width: '100%', padding: '10px 16px',
                  fontSize: '14px', color: '#FFFFFF',
                  background: 'none', border: 'none',
                  cursor: 'pointer', textAlign: 'left',
                }}
                onMouseEnter={e => (e.currentTarget.style.background = 'rgba(255,255,255,0.05)')}
                onMouseLeave={e => (e.currentTarget.style.background = 'none')}
              >
                Account Settings
              </button>
              <button
                onClick={() => { setDropdownOpen(false); signOut() }}
                style={{
                  width: '100%', padding: '10px 16px',
                  fontSize: '14px', color: '#FF4560',
                  background: 'none', border: 'none',
                  cursor: 'pointer', textAlign: 'left',
                }}
                onMouseEnter={e => (e.currentTarget.style.background = 'rgba(255,0,0,0.05)')}
                onMouseLeave={e => (e.currentTarget.style.background = 'none')}
              >
                Sign out
              </button>
            </div>
          )}
        </div>
      ) : (
        <Link
          to="/login"
          style={{
            border: '1px solid rgba(255,255,255,0.15)',
            background: 'transparent',
            color: '#FFFFFF',
            padding: '7px 14px',
            borderRadius: '8px',
            fontSize: '13px',
            textDecoration: 'none',
            flexShrink: 0,
          }}
        >
          Sign in
        </Link>
      )}
    </header>
  )
}
