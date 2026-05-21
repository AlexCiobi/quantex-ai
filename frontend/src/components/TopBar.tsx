import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { TrendingUp, TrendingDown } from 'lucide-react'
import { useAppStore } from '../store/appStore'
import { useAuth } from '../contexts/AuthContext'
import { formatPrice, formatPct } from '../utils/format'
import { getCurrentPrice } from '../utils/api'
import clsx from 'clsx'

export default function TopBar() {
  const { currentPrice, priceChange, priceChangePct, session, wsConnected, setPrice } = useAppStore()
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

  const wsOn = wsConnected

  return (
    <header
      className="h-[44px] flex items-center px-4 gap-3 md:gap-5 shrink-0 relative z-10"
      style={{
        background: 'rgba(13, 8, 33, 0.85)',
        backdropFilter: 'blur(12px)',
        WebkitBackdropFilter: 'blur(12px)',
        borderBottom: '1px solid rgba(167, 139, 250, 0.1)',
      }}
    >
      {/* Logo — desktop only */}
      <div className="hidden md:flex items-center mr-1">
        <img src="/quantex-logo-new.png" alt="Quantex AI" style={{ height: '36px', width: '36px', objectFit: 'contain' }} />
      </div>

      {/* Price */}
      <div className="flex items-center gap-3">
        <div>
          <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: '#a78bfa' }}>
            EUR/USD
          </div>
          <div className="font-mono text-[18px] font-semibold leading-tight" style={{ color: '#f8fafc' }}>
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
          style={{ backgroundColor: isActiveSession ? '#a78bfa' : '#a78bfa' }}
        />
        <span className="text-[11px] font-medium" style={{ color: '#c4b5fd' }}>{session}</span>
      </div>

      <div className="flex-1" />

      {/* WS status pill */}
      <div className="hidden md:flex items-center gap-2">
        <span className={clsx('status-pill', wsOn ? 'status-pill-on' : 'status-pill-off')}>
          <span
            className={clsx('w-[5px] h-[5px] rounded-full shrink-0', wsOn ? 'live-dot' : '')}
            style={{ backgroundColor: wsOn ? '#a78bfa' : '#f87171' }}
          />
          {wsOn ? 'LIVE' : 'OFF'}
        </span>
      </div>

      {/* Mobile WS dot */}
      <div className="flex md:hidden items-center gap-1.5">
        <div
          className={clsx('w-[6px] h-[6px] rounded-full', wsConnected ? 'live-dot' : '')}
          style={{ backgroundColor: wsConnected ? '#a78bfa' : '#6b7280' }}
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
              border: '1.5px solid rgba(167,139,250,0.4)',
              cursor: 'pointer',
              overflow: 'hidden',
              padding: 0,
              background: 'linear-gradient(135deg, #7c3aed, #a78bfa)',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              flexShrink: 0,
              boxShadow: '0 0 12px rgba(167,139,250,0.3)',
            }}
          >
            {avatarUrl ? (
              <img src={avatarUrl} alt="avatar" style={{ width: '100%', height: '100%', objectFit: 'cover' }} />
            ) : (
              <span style={{ fontSize: '14px', fontWeight: 700, color: '#fff', lineHeight: 1 }}>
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
              background: 'rgba(13,8,33,0.95)',
              backdropFilter: 'blur(12px)',
              border: '1px solid rgba(167,139,250,0.2)',
              borderRadius: '12px',
              padding: '8px 0',
              zIndex: 200,
              boxShadow: '0 8px 32px rgba(0,0,0,0.5)',
            }}>
              <div style={{ padding: '10px 16px', fontSize: '12px', color: '#c4b5fd', borderBottom: '1px solid rgba(167,139,250,0.1)' }}>
                {user.email}
              </div>
              <button
                onClick={() => setDropdownOpen(false)}
                style={{
                  width: '100%', padding: '10px 16px',
                  fontSize: '14px', color: '#f8fafc',
                  background: 'none', border: 'none',
                  cursor: 'pointer', textAlign: 'left',
                }}
                onMouseEnter={e => (e.currentTarget.style.background = 'rgba(167,139,250,0.08)')}
                onMouseLeave={e => (e.currentTarget.style.background = 'none')}
              >
                Account Settings
              </button>
              <button
                onClick={() => { setDropdownOpen(false); signOut() }}
                style={{
                  width: '100%', padding: '10px 16px',
                  fontSize: '14px', color: '#f87171',
                  background: 'none', border: 'none',
                  cursor: 'pointer', textAlign: 'left',
                }}
                onMouseEnter={e => (e.currentTarget.style.background = 'rgba(248,113,113,0.08)')}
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
            border: '1px solid rgba(167,139,250,0.3)',
            background: 'transparent',
            color: '#c4b5fd',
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
