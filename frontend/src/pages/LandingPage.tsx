import { useState, useRef, useEffect } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'
import { useSubscription } from '../hooks/useSubscription'

const PLAN_LABELS: Record<string, string> = {
  starter: 'Starter', pro: 'Pro', elite: 'Elite', institutional: 'Institutional',
}
const PLAN_COLORS: Record<string, string> = {
  starter: '#60a5fa', pro: '#a78bfa', elite: '#f472b6', institutional: '#fbbf24',
}

const STATS = [
  { num: '73.2%', label: 'Win Rate' },
  { num: '4.11',  label: 'Profit Factor' },
  { num: '5',     label: 'Strategies' },
  { num: '1:3.2', label: 'Avg R:R' },
]

const STRATEGIES = [
  { key: 'SMC',   label: 'Smart Money Concepts',  color: '#a78bfa', delay: '0s' },
  { key: 'BREAK', label: 'Breakout',               color: '#f472b6', delay: '0.4s' },
  { key: 'CONT',  label: 'Trend Continuation',     color: '#60a5fa', delay: '0.8s' },
  { key: 'S&D',   label: 'Supply & Demand',         color: '#38bdf8', delay: '1.2s' },
  { key: 'NEWS',  label: 'News & Sentiment',        color: '#fbbf24', delay: '1.6s' },
]

const BIG_LANDING = typeof window !== 'undefined' && window.location.hostname === 'localhost'
  ? 'http://localhost:8080'
  : 'https://quantexai.netlify.app'

export default function LandingPage() {
  const { user, signOut } = useAuth()
  const { isActive, plan, isLoading: subLoading } = useSubscription()
  const navigate = useNavigate()
  const [dropdownOpen, setDropdownOpen] = useState(false)
  const [ctaLoading, setCtaLoading] = useState(false)
  const dropRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!dropdownOpen) return
    const handler = (e: MouseEvent) => {
      if (dropRef.current && !dropRef.current.contains(e.target as Node)) setDropdownOpen(false)
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [dropdownOpen])

  const handleOpenPlatform = () => {
    if (!user) { navigate('/login'); return }
    if (subLoading) return
    setCtaLoading(true)
    if (isActive) { navigate('/dashboard'); return }
    window.location.href = `${BIG_LANDING}/pricing.html`
  }

  const avatarLetter = user?.email?.[0]?.toUpperCase() ?? '?'
  const planLabel = plan ? (PLAN_LABELS[plan] ?? plan) : null
  const planColor = plan ? (PLAN_COLORS[plan] ?? '#a78bfa') : '#a78bfa'

  return (
    <div style={{ background: '#04020f', minHeight: '100vh', position: 'relative', overflowX: 'hidden' }}>
      <style>{`
        @keyframes nebulaA {
          0%,100% { opacity:.18; transform:scale(1) translate(0,0); }
          50%      { opacity:.25; transform:scale(1.08) translate(1%,-1.5%); }
        }
        @keyframes nebulaB {
          0%,100% { opacity:.13; transform:scale(1) translate(0,0); }
          50%      { opacity:.18; transform:scale(0.95) translate(-1%,1%); }
        }
        @keyframes scanLine {
          0%   { top:-2px; opacity:.6; }
          100% { top:100vh; opacity:0; }
        }
        @keyframes fadeUp {
          from { opacity:0; transform:translateY(28px); }
          to   { opacity:1; transform:translateY(0); }
        }
        @keyframes fadeIn { from{opacity:0} to{opacity:1} }
        @keyframes pulse {
          0%,100% { opacity:1; box-shadow:0 0 6px #a78bfa; }
          50%      { opacity:.5; box-shadow:0 0 2px #a78bfa; }
        }
        @keyframes ctaGlow {
          0%,100% { box-shadow:0 0 28px rgba(167,139,250,.4),0 0 8px rgba(236,72,153,.25); }
          50%      { box-shadow:0 0 48px rgba(167,139,250,.6),0 0 18px rgba(236,72,153,.4); }
        }
        @keyframes float {
          0%,100% { transform:translateY(0); }
          50%      { transform:translateY(-7px); }
        }
        @keyframes particleDrift {
          0%   { transform:translateY(0) translateX(0); opacity:.4; }
          50%  { opacity:.8; }
          100% { transform:translateY(-120px) translateX(20px); opacity:0; }
        }
        .q-nebula-a {
          position:fixed;width:80vw;height:80vw;
          top:-25%;left:-15%;z-index:0;pointer-events:none;
          background:radial-gradient(ellipse,rgba(124,58,237,.18) 0%,transparent 70%);
          animation:nebulaA 14s ease-in-out infinite;
        }
        .q-nebula-b {
          position:fixed;width:65vw;height:65vw;
          bottom:-20%;right:-10%;z-index:0;pointer-events:none;
          background:radial-gradient(ellipse,rgba(236,72,153,.14) 0%,transparent 70%);
          animation:nebulaB 18s ease-in-out infinite;
        }
        .q-nebula-c {
          position:fixed;width:40vw;height:40vw;
          top:50%;left:50%;transform:translate(-50%,-50%);z-index:0;pointer-events:none;
          background:radial-gradient(ellipse,rgba(124,58,237,.06) 0%,transparent 70%);
          animation:nebulaA 22s ease-in-out infinite reverse;
        }
        .q-scan {
          position:fixed;left:0;right:0;height:1px;z-index:0;pointer-events:none;
          background:linear-gradient(90deg,transparent,rgba(167,139,250,.15),transparent);
          animation:scanLine 10s linear infinite;
        }
        .q-fadein { animation:fadeUp 0.65s ease-out both; }
        .q-cta-btn {
          animation:ctaGlow 3.5s ease-in-out infinite;
          transition:transform 0.15s ease,filter 0.15s ease,opacity 0.2s;
        }
        .q-cta-btn:hover:not(:disabled) { transform:translateY(-3px) scale(1.02); filter:brightness(1.12); }
        .q-float { animation:float ease-in-out infinite; }
        .q-nav-link { transition:color 0.15s; }
        .q-nav-link:hover { color:#c4b5fd !important; }
        .q-secondary-btn {
          transition:border-color 0.15s, background 0.15s;
        }
        .q-secondary-btn:hover { border-color:rgba(167,139,250,.5)!important; background:rgba(167,139,250,.05)!important; }
        .q-drop-item {
          display:block;width:100%;text-align:left;
          padding:9px 12px;font-size:13px;background:none;border:none;
          cursor:pointer;border-radius:8px;
          transition:background 0.15s;
        }
        .q-drop-item:hover { background:rgba(167,139,250,.1); }
        .q-stat-card { transition:background 0.2s; }
        .q-stat-card:hover { background:rgba(167,139,250,.08)!important; }
        .q-strategy-pill {
          transition:border-color 0.2s,background 0.2s,transform 0.2s;
        }
        .q-strategy-pill:hover {
          transform:translateY(-4px);
          background:rgba(167,139,250,.08)!important;
        }
      `}</style>

      {/* Animated nebula blobs */}
      <div className="q-nebula-a" />
      <div className="q-nebula-b" />
      <div className="q-nebula-c" />
      <div className="q-scan" />

      {/* ── Navbar ──────────────────────────────────────────────── */}
      <header style={{
        position: 'fixed', top: 0, left: 0, right: 0, height: '60px',
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        padding: '0 32px',
        background: 'rgba(4,2,15,0.75)', backdropFilter: 'blur(20px)',
        borderBottom: '1px solid rgba(167,139,250,0.08)',
        zIndex: 100,
        animation: 'fadeIn 0.5s ease-out both',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <img src="/quantex-logo-new.png" alt="Quantex AI" style={{ width: '34px', height: '34px', objectFit: 'contain' }} />
          <span style={{ fontWeight: 700, fontSize: '15px', color: '#f8fafc', letterSpacing: '0.02em' }}>Quantex AI</span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '20px' }}>
          <Link to="/pricing" className="q-nav-link" style={{ fontSize: '13px', color: '#6b7280', textDecoration: 'none', fontWeight: 500 }}>
            Pricing
          </Link>
          <a href={BIG_LANDING} className="q-nav-link" style={{ fontSize: '13px', color: '#6b7280', textDecoration: 'none', fontWeight: 500 }}>
            About
          </a>

          {user ? (
            /* ── Logged-in state ── */
            <div ref={dropRef} style={{ position: 'relative' }}>
              <button
                onClick={() => setDropdownOpen(o => !o)}
                title={user.email ?? 'Profile'}
                style={{
                  width: '34px', height: '34px', borderRadius: '50%',
                  background: 'linear-gradient(135deg, #7c3aed, #a78bfa)',
                  border: '1.5px solid rgba(167,139,250,0.5)',
                  cursor: 'pointer', display: 'flex', alignItems: 'center', justifyContent: 'center',
                  fontSize: '13px', fontWeight: 700, color: '#fff',
                  boxShadow: '0 0 14px rgba(167,139,250,0.35)',
                }}
              >
                {avatarLetter}
              </button>

              {dropdownOpen && (
                <div style={{
                  position: 'absolute', top: 'calc(100% + 10px)', right: 0,
                  minWidth: '220px',
                  background: 'rgba(8,5,22,0.97)', backdropFilter: 'blur(20px)',
                  border: '1px solid rgba(167,139,250,0.2)',
                  borderRadius: '14px', padding: '8px',
                  boxShadow: '0 12px 48px rgba(0,0,0,0.65)',
                  zIndex: 200,
                  animation: 'fadeUp 0.15s ease-out both',
                }}>
                  {/* Email */}
                  <div style={{ padding: '8px 12px 10px', fontSize: '11px', color: '#6b7280', borderBottom: '1px solid rgba(167,139,250,0.1)', marginBottom: '6px', wordBreak: 'break-all' }}>
                    {user.email}
                  </div>

                  {/* Subscription badge */}
                  {planLabel ? (
                    <div style={{ padding: '7px 12px 9px', borderBottom: '1px solid rgba(167,139,250,0.08)', marginBottom: '6px', display: 'flex', alignItems: 'center', gap: '8px' }}>
                      <span style={{ width: '7px', height: '7px', borderRadius: '50%', background: planColor, display: 'inline-block', flexShrink: 0, boxShadow: `0 0 6px ${planColor}` }} />
                      <span style={{ fontSize: '12px', color: planColor, fontWeight: 600 }}>{planLabel} Plan</span>
                      <span style={{ marginLeft: 'auto', fontSize: '10px', color: '#22c55e', fontWeight: 600 }}>Active ✓</span>
                    </div>
                  ) : !subLoading ? (
                    <div style={{ padding: '7px 12px 9px', borderBottom: '1px solid rgba(167,139,250,0.08)', marginBottom: '6px' }}>
                      <span style={{ fontSize: '12px', color: '#6b7280' }}>No active subscription</span>
                    </div>
                  ) : null}

                  {/* Go to dashboard */}
                  {isActive && (
                    <button
                      className="q-drop-item"
                      onClick={() => { setDropdownOpen(false); navigate('/dashboard') }}
                      style={{ color: '#c4b5fd' }}
                    >
                      Open Platform →
                    </button>
                  )}
                  {!isActive && !subLoading && (
                    <button
                      className="q-drop-item"
                      onClick={() => { setDropdownOpen(false); window.location.href = `${BIG_LANDING}/pricing.html` }}
                      style={{ color: '#a78bfa' }}
                    >
                      View Plans →
                    </button>
                  )}
                  <button
                    className="q-drop-item"
                    onClick={() => { setDropdownOpen(false); signOut() }}
                    style={{ color: '#9ca3af' }}
                  >
                    Sign out
                  </button>
                </div>
              )}
            </div>
          ) : (
            /* ── Logged-out state ── */
            <Link to="/login" style={{
              padding: '7px 18px',
              background: 'linear-gradient(135deg, #a78bfa 0%, #ec4899 100%)',
              borderRadius: '8px', color: '#fff', fontSize: '13px', fontWeight: 600,
              textDecoration: 'none',
              boxShadow: '0 0 16px rgba(167,139,250,0.3)',
            }}>
              Sign in
            </Link>
          )}
        </div>
      </header>

      {/* ── Hero ─────────────────────────────────────────────────── */}
      <section style={{
        minHeight: '100vh', display: 'flex', flexDirection: 'column',
        alignItems: 'center', justifyContent: 'center',
        padding: '100px 24px 60px', textAlign: 'center',
        position: 'relative', zIndex: 1,
      }}>
        {/* Live pill */}
        <div className="q-fadein" style={{ animationDelay: '0.05s',
          display: 'inline-flex', alignItems: 'center', gap: '8px',
          background: 'rgba(167,139,250,0.07)', border: '1px solid rgba(167,139,250,0.22)',
          borderRadius: '20px', padding: '5px 16px', marginBottom: '32px',
        }}>
          <span style={{
            width: '7px', height: '7px', borderRadius: '50%', background: '#a78bfa',
            display: 'inline-block', flexShrink: 0,
            animation: 'pulse 2s ease-in-out infinite',
          }} />
          <span style={{ fontSize: '12px', color: '#a78bfa', fontWeight: 500, letterSpacing: '0.02em' }}>
            Live · Futures · Forex · Indices
          </span>
        </div>

        {/* Headline */}
        <h1 className="q-fadein" style={{ animationDelay: '0.15s',
          fontSize: 'clamp(36px, 6.5vw, 68px)', fontWeight: 800,
          lineHeight: 1.07, letterSpacing: '-0.028em',
          color: '#f8fafc', maxWidth: '720px', marginBottom: '22px',
        }}>
          Institutional{' '}
          <span style={{
            background: 'linear-gradient(135deg, #a78bfa 0%, #ec4899 100%)',
            WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent', backgroundClip: 'text',
          }}>
            AI signals
          </span>
          <br />for every market
        </h1>

        {/* Subtitle */}
        <p className="q-fadein" style={{ animationDelay: '0.25s',
          fontSize: '17px', color: '#6b7280', lineHeight: 1.68,
          maxWidth: '480px', marginBottom: '42px',
        }}>
          5 battle-tested strategies scanning in parallel every minute. ATR-calibrated risk and circuit breaker protection on every signal.
        </p>

        {/* CTAs */}
        <div className="q-fadein" style={{ animationDelay: '0.35s',
          display: 'flex', gap: '12px', flexWrap: 'wrap', justifyContent: 'center',
          marginBottom: '64px',
        }}>
          <button
            onClick={handleOpenPlatform}
            disabled={(subLoading && !!user) || ctaLoading}
            className="q-cta-btn"
            style={{
              padding: '14px 38px',
              background: 'linear-gradient(135deg, #a78bfa 0%, #ec4899 100%)',
              color: '#fff', fontWeight: 700, fontSize: '15px',
              borderRadius: '10px', border: 'none',
              cursor: (subLoading && !!user) || ctaLoading ? 'wait' : 'pointer',
              opacity: (subLoading && !!user) || ctaLoading ? 0.7 : 1,
              letterSpacing: '0.01em',
            }}
          >
            {ctaLoading ? 'Loading…' : 'Open Platform →'}
          </button>
          <a
            href={BIG_LANDING}
            className="q-secondary-btn"
            style={{
              padding: '14px 28px',
              background: 'transparent', color: '#c4b5fd',
              fontWeight: 500, fontSize: '15px',
              borderRadius: '10px', border: '1px solid rgba(167,139,250,0.25)',
              textDecoration: 'none',
            }}
          >
            Learn more
          </a>
        </div>

        {/* Stats row */}
        <div className="q-fadein" style={{ animationDelay: '0.48s',
          display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)',
          border: '1px solid rgba(167,139,250,0.12)',
          borderRadius: '16px', overflow: 'hidden',
          maxWidth: '560px', width: '100%',
          background: 'rgba(8,5,22,0.7)', backdropFilter: 'blur(16px)',
        }}>
          {STATS.map(({ num, label }, i) => (
            <div key={label} className="q-stat-card" style={{
              padding: '22px 12px', textAlign: 'center',
              borderRight: i < 3 ? '1px solid rgba(167,139,250,0.08)' : 'none',
              cursor: 'default',
            }}>
              <div style={{ fontFamily: 'monospace', fontSize: '24px', fontWeight: 700, color: '#a78bfa', lineHeight: 1 }}>{num}</div>
              <div style={{ fontSize: '10px', color: '#4b5563', textTransform: 'uppercase', letterSpacing: '0.1em', marginTop: '7px' }}>{label}</div>
            </div>
          ))}
        </div>
      </section>

      {/* ── Strategy pills ───────────────────────────────────────── */}
      <section style={{ padding: '0 24px 100px', position: 'relative', zIndex: 1 }}>
        <p style={{ textAlign: 'center', fontSize: '10px', color: '#374151', textTransform: 'uppercase', letterSpacing: '0.12em', marginBottom: '20px' }}>
          5 strategies · all running in parallel
        </p>
        <div style={{ display: 'flex', gap: '12px', justifyContent: 'center', flexWrap: 'wrap', maxWidth: '900px', margin: '0 auto' }}>
          {STRATEGIES.map(({ key, label, color, delay }) => (
            /* Outer: fade in once. Inner: float continuously after fade completes. */
            <div key={key} className="q-fadein" style={{ animationDelay: delay }}>
              <div
                className="q-strategy-pill"
                style={{
                  animation: `float ${3.5 + STRATEGIES.findIndex(s => s.key === key) * 0.4}s ease-in-out infinite`,
                  animationDelay: delay,
                  background: 'rgba(8,5,22,0.65)',
                  border: `1px solid ${color}28`,
                  borderLeft: `3px solid ${color}`,
                  borderRadius: '10px',
                  padding: '14px 18px',
                  backdropFilter: 'blur(10px)',
                  minWidth: '155px', cursor: 'default',
                }}
              >
                <div style={{ fontSize: '10px', fontWeight: 700, color, letterSpacing: '0.1em', textTransform: 'uppercase', marginBottom: '5px' }}>{key}</div>
                <div style={{ fontSize: '12px', color: '#6b7280', lineHeight: 1.4 }}>{label}</div>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* ── Bottom CTA strip ─────────────────────────────────────── */}
      <div style={{
        borderTop: '1px solid rgba(167,139,250,0.06)',
        padding: '40px 24px',
        textAlign: 'center',
        position: 'relative', zIndex: 1,
        display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '16px',
      }}>
        <p style={{ fontSize: '13px', color: '#4b5563', margin: 0 }}>
          Payments secured by Stripe · Cancel anytime · For educational purposes only
        </p>
        <div style={{ display: 'flex', gap: '20px', justifyContent: 'center' }}>
          <Link to="/pricing" style={{ fontSize: '12px', color: '#6b7280', textDecoration: 'none' }}>Pricing</Link>
          <a href={BIG_LANDING} style={{ fontSize: '12px', color: '#6b7280', textDecoration: 'none' }}>Landing Page</a>
          <Link to="/login" style={{ fontSize: '12px', color: '#6b7280', textDecoration: 'none' }}>Sign In</Link>
        </div>
      </div>
    </div>
  )
}
