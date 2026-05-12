import { Link } from 'react-router-dom'
import { Shield, Zap, BarChart2, TrendingUp, Activity, BookOpen, Radio } from 'lucide-react'

const STATS = [
  { num: '73.2%', label: 'Win Rate' },
  { num: '4.11',  label: 'Profit Factor' },
  { num: '5',     label: 'Strategies' },
  { num: '1:3.2', label: 'Avg R:R' },
]

const FEATURES = [
  {
    icon: Activity,
    title: '5 Strategies Running Simultaneously',
    body: 'SMC, Continuation, Breakout, Supply & Demand, and News — all scanning in parallel every minute, ranked by confluence score so only the highest-probability setups reach you.',
  },
  {
    icon: Shield,
    title: 'ATR-Calibrated Risk on Every Signal',
    body: 'Every signal ships with an ATR-based SL and TP targeting minimum 1:2 R:R. Weekly loss circuit breaker at 3%, portfolio drawdown circuit at 15%.',
  },
  {
    icon: Zap,
    title: 'WebSocket-Powered Live Scanner',
    body: 'Signals generated in real time via WebSocket feed. Integrates with Interactive Brokers for direct execution in paper or live mode.',
  },
]

const STRATEGIES = [
  {
    key: 'SMC',
    label: 'Smart Money Concepts',
    tagline: 'EMA 50/200 trend + RSI pullback entry',
    color: '#60a5fa',
    borderColor: '#60a5fa',
    stat: { label: 'Profit Factor', value: '4.11' },
  },
  {
    key: 'CONT',
    label: 'Continuation',
    tagline: 'Trend momentum with session filters',
    color: '#4ade80',
    borderColor: '#4ade80',
    stat: { label: 'Win Rate', value: '47.3%' },
  },
  {
    key: 'BREAK',
    label: 'Breakout',
    tagline: 'Range volatility + volume confirmation',
    color: '#fbbf24',
    borderColor: '#fbbf24',
    stat: { label: 'Timeframes', value: '5m / 1h' },
  },
  {
    key: 'SD',
    label: 'Supply & Demand',
    tagline: 'Zone-based reversals with HTF bias',
    color: '#a78bfa',
    borderColor: '#a78bfa',
    stat: { label: 'Win Rate', value: '61.1%' },
  },
  {
    key: 'NEWS',
    label: 'News Catalyst',
    tagline: 'Post-event momentum within 36 candles',
    color: '#34d399',
    borderColor: '#34d399',
    stat: { label: 'Win Rate', value: '50.0%' },
  },
]

const SECTION_LABEL: React.CSSProperties = {
  fontSize: '11px',
  fontWeight: 700,
  letterSpacing: '0.12em',
  color: '#8B92A5',
  textTransform: 'uppercase',
  marginBottom: '12px',
}

const DIVIDER: React.CSSProperties = {
  width: '100%',
  height: '1px',
  background: 'rgba(255,255,255,0.06)',
  margin: '0',
}

export default function LandingPage() {
  return (
    <div
      style={{
        background: '#0A0B0E',
        minHeight: '100vh',
        backgroundImage: `
          radial-gradient(ellipse at 15% 40%, rgba(0,200,150,0.04) 0%, transparent 55%),
          radial-gradient(ellipse at 85% 15%, rgba(59,130,246,0.04) 0%, transparent 55%)
        `,
      }}
    >
      {/* ── Navbar ───────────────────────────────────────────────────────── */}
      <header
        style={{
          position: 'fixed',
          top: 0, left: 0, right: 0,
          height: '60px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          padding: '0 32px',
          borderBottom: '1px solid rgba(255,255,255,0.07)',
          background: 'linear-gradient(180deg, #13151B 0%, rgba(10,11,14,0.98) 100%)',
          backdropFilter: 'blur(12px)',
          zIndex: 50,
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <div style={{
            width: '32px', height: '32px',
            background: 'rgba(0,200,150,0.1)',
            border: '1px solid rgba(0,200,150,0.25)',
            borderRadius: '8px',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            flexShrink: 0,
          }}>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none">
              <path d="M3 17l6-6 4 4 8-8" stroke="#00C896" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"/>
              <path d="M17 7h4v4" stroke="#00C896" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"/>
            </svg>
          </div>
          <span style={{ fontWeight: 700, fontSize: '15px', color: '#FFFFFF', letterSpacing: '0.02em' }}>
            Quantex AI
          </span>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <Link to="/login" style={{
            padding: '7px 18px',
            border: '1px solid rgba(255,255,255,0.15)',
            borderRadius: '8px',
            color: '#FFFFFF',
            fontSize: '13px',
            fontWeight: 500,
            textDecoration: 'none',
          }}>
            Sign in
          </Link>
          <Link to="/login" style={{
            width: '36px', height: '36px',
            borderRadius: '50%',
            background: '#1A1D24',
            border: '1px solid rgba(255,255,255,0.1)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
          }}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none">
              <circle cx="12" cy="8" r="4" stroke="#8B92A5" strokeWidth="1.5"/>
              <path d="M4 20c0-4 3.6-7 8-7s8 3 8 7" stroke="#8B92A5" strokeWidth="1.5" strokeLinecap="round"/>
            </svg>
          </Link>
        </div>
      </header>

      {/* ── Hero ─────────────────────────────────────────────────────────── */}
      <section style={{
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        minHeight: '100vh',
        padding: '80px 24px 48px',
        textAlign: 'center',
      }}>
        {/* Live badge */}
        <div style={{
          display: 'inline-flex', alignItems: 'center', gap: '6px',
          background: 'rgba(0,200,150,0.08)',
          border: '1px solid rgba(0,200,150,0.25)',
          borderRadius: '20px',
          padding: '5px 14px',
          marginBottom: '28px',
        }}>
          <span style={{ fontSize: '7px', color: '#00C896' }}>●</span>
          <span style={{ fontSize: '12px', color: '#00C896', fontWeight: 500 }}>Live on NQ Futures</span>
        </div>

        <h1 style={{
          fontSize: 'clamp(32px, 5vw, 52px)',
          fontWeight: 800,
          color: '#FFFFFF',
          maxWidth: '640px',
          lineHeight: 1.12,
          marginBottom: '20px',
          letterSpacing: '-0.02em',
        }}>
          Institutional-grade{' '}
          <span style={{ borderBottom: '3px solid #00C896', paddingBottom: '3px' }}>AI trading</span>
          {' '}signals
        </h1>

        <p style={{
          fontSize: '17px',
          color: '#8B92A5',
          maxWidth: '500px',
          lineHeight: 1.65,
          marginBottom: '36px',
        }}>
          5 battle-tested strategies. Real-time signals. Circuit breaker protection.
          Built for traders who don't leave things to chance.
        </p>

        <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap', justifyContent: 'center' }}>
          <Link to="/dashboard" style={{
            padding: '13px 30px',
            background: '#00C896',
            color: '#0A0B0E',
            fontWeight: 700,
            fontSize: '14px',
            borderRadius: '10px',
            textDecoration: 'none',
            border: '1px solid transparent',
          }}>
            Open Platform
          </Link>
          <a href="#strategies" style={{
            padding: '13px 30px',
            background: 'transparent',
            color: '#FFFFFF',
            fontWeight: 500,
            fontSize: '14px',
            borderRadius: '10px',
            textDecoration: 'none',
            border: '1px solid rgba(255,255,255,0.18)',
          }}>
            See strategies ↓
          </a>
        </div>

        {/* Stats row */}
        <div style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(4, 1fr)',
          border: '1px solid rgba(255,255,255,0.07)',
          borderRadius: '14px',
          overflow: 'hidden',
          maxWidth: '620px',
          width: '100%',
          marginTop: '56px',
        }}>
          {STATS.map(({ num, label }, i) => (
            <div key={label} style={{
              padding: '20px 16px',
              textAlign: 'center',
              borderRight: i < 3 ? '1px solid rgba(255,255,255,0.07)' : 'none',
            }}>
              <div style={{
                fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
                fontSize: '28px',
                fontWeight: 700,
                color: '#00C896',
                lineHeight: 1,
              }}>
                {num}
              </div>
              <div style={{
                fontSize: '11px',
                color: '#8B92A5',
                textTransform: 'uppercase',
                letterSpacing: '0.08em',
                marginTop: '7px',
              }}>
                {label}
              </div>
            </div>
          ))}
        </div>
      </section>

      <div style={DIVIDER} />

      {/* ── Features ─────────────────────────────────────────────────────── */}
      <section style={{ maxWidth: '1100px', margin: '0 auto', padding: '80px 32px' }}>
        <p style={SECTION_LABEL}>Platform</p>
        <h2 style={{
          fontSize: 'clamp(24px, 3vw, 36px)',
          fontWeight: 700,
          color: '#FFFFFF',
          marginBottom: '48px',
          letterSpacing: '-0.01em',
          maxWidth: '500px',
          lineHeight: 1.2,
        }}>
          Everything you need to trade with an edge
        </h2>

        <div style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))',
          gap: '20px',
        }}>
          {FEATURES.map(({ icon: Icon, title, body }) => (
            <div key={title} style={{
              background: '#0F1115',
              border: '1px solid rgba(255,255,255,0.07)',
              borderRadius: '14px',
              padding: '28px',
            }}>
              <div style={{
                width: '40px', height: '40px',
                background: 'rgba(0,200,150,0.08)',
                border: '1px solid rgba(0,200,150,0.2)',
                borderRadius: '10px',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                marginBottom: '20px',
              }}>
                <Icon size={18} color="#00C896" />
              </div>
              <div style={{ fontSize: '15px', fontWeight: 600, color: '#FFFFFF', marginBottom: '10px', lineHeight: 1.3 }}>
                {title}
              </div>
              <div style={{ fontSize: '13px', color: '#6B7280', lineHeight: 1.65 }}>
                {body}
              </div>
            </div>
          ))}
        </div>
      </section>

      <div style={DIVIDER} />

      {/* ── Strategies ───────────────────────────────────────────────────── */}
      <section id="strategies" style={{ maxWidth: '1100px', margin: '0 auto', padding: '80px 32px' }}>
        <p style={SECTION_LABEL}>Signal Engines</p>
        <h2 style={{
          fontSize: 'clamp(24px, 3vw, 36px)',
          fontWeight: 700,
          color: '#FFFFFF',
          marginBottom: '12px',
          letterSpacing: '-0.01em',
        }}>
          5 strategies. All running in parallel.
        </h2>
        <p style={{ fontSize: '14px', color: '#8B92A5', marginBottom: '40px', maxWidth: '480px', lineHeight: 1.6 }}>
          Backtested on a 56-day NQ futures crash window (-21%). Each strategy is independently tuned with its own session filters, confluence scoring, and risk parameters.
        </p>

        <div style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))',
          gap: '16px',
        }}>
          {STRATEGIES.map(({ key, label, tagline, color, borderColor, stat }) => (
            <div key={key} style={{
              background: '#111318',
              border: '1px solid rgba(255,255,255,0.07)',
              borderRadius: '12px',
              borderLeft: `3px solid ${borderColor}`,
              padding: '20px 20px 20px 18px',
              display: 'flex',
              flexDirection: 'column',
              gap: '8px',
            }}>
              <div style={{
                fontSize: '10px',
                fontWeight: 700,
                color,
                letterSpacing: '0.1em',
                textTransform: 'uppercase',
              }}>
                {key}
              </div>
              <div style={{ fontSize: '14px', fontWeight: 600, color: '#FFFFFF', lineHeight: 1.3 }}>
                {label}
              </div>
              <div style={{ fontSize: '12px', color: '#6B7280', lineHeight: 1.5, flexGrow: 1 }}>
                {tagline}
              </div>
              <div style={{
                marginTop: '8px',
                paddingTop: '12px',
                borderTop: '1px solid rgba(255,255,255,0.06)',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
              }}>
                <span style={{ fontSize: '10px', color: '#4B5563', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
                  {stat.label}
                </span>
                <span style={{ fontSize: '14px', fontWeight: 700, color, fontFamily: "'JetBrains Mono', monospace" }}>
                  {stat.value}
                </span>
              </div>
            </div>
          ))}
        </div>
      </section>

      <div style={DIVIDER} />

      {/* ── Risk section ─────────────────────────────────────────────────── */}
      <section style={{ maxWidth: '1100px', margin: '0 auto', padding: '80px 32px' }}>
        <div style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))',
          gap: '20px',
        }}>
          {[
            { label: 'Risk per trade', value: '1%', desc: 'Fixed ATR-sized position on every signal. Never more than 2%.' },
            { label: 'ATR stop-loss', value: '2×ATR', desc: 'Stop-loss and take-profit calculated from current volatility, not arbitrary pips.' },
            { label: 'Weekly circuit breaker', value: '3%', desc: 'Scanner halts automatically if cumulative weekly losses exceed 3% of account.' },
            { label: 'Max drawdown guard', value: '15%', desc: 'Portfolio-level circuit breaker shuts down all strategies to protect capital.' },
          ].map(({ label, value, desc }) => (
            <div key={label} style={{
              background: '#0F1115',
              border: '1px solid rgba(255,255,255,0.07)',
              borderRadius: '12px',
              padding: '24px',
            }}>
              <div style={{ fontSize: '11px', color: '#4B5563', textTransform: 'uppercase', letterSpacing: '0.1em', marginBottom: '6px' }}>
                {label}
              </div>
              <div style={{
                fontFamily: "'JetBrains Mono', monospace",
                fontSize: '26px',
                fontWeight: 700,
                color: '#00C896',
                marginBottom: '8px',
              }}>
                {value}
              </div>
              <div style={{ fontSize: '12px', color: '#6B7280', lineHeight: 1.6 }}>
                {desc}
              </div>
            </div>
          ))}
        </div>
      </section>

      <div style={DIVIDER} />

      {/* ── Dashboard preview ────────────────────────────────────────────── */}
      <section style={{ maxWidth: '1100px', margin: '0 auto', padding: '80px 32px' }}>
        <p style={SECTION_LABEL}>Platform Preview</p>
        <h2 style={{
          fontSize: 'clamp(22px, 3vw, 32px)',
          fontWeight: 700,
          color: '#FFFFFF',
          marginBottom: '32px',
          letterSpacing: '-0.01em',
        }}>
          Built for speed. Designed for clarity.
        </h2>
        <div style={{ position: 'relative' }}>
          <div style={{
            background: '#111318',
            border: '1px solid rgba(255,255,255,0.07)',
            borderRadius: '16px',
            height: '320px',
            overflow: 'hidden',
            opacity: 0.7,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
          }}>
            <div style={{ textAlign: 'center' }}>
              <BarChart2 size={32} color="#1A1D24" style={{ margin: '0 auto 12px' }} />
              <div style={{ color: '#4B5563', fontSize: '13px' }}>Dashboard Preview</div>
            </div>
          </div>
          <div style={{
            position: 'absolute',
            bottom: 0, left: 0, right: 0,
            height: '140px',
            background: 'linear-gradient(to bottom, transparent, #0A0B0E)',
            borderRadius: '0 0 16px 16px',
          }} />
        </div>
      </section>

      {/* ── CTA footer ───────────────────────────────────────────────────── */}
      <section style={{
        borderTop: '1px solid rgba(255,255,255,0.06)',
        padding: '72px 32px',
        textAlign: 'center',
      }}>
        <div style={{
          display: 'inline-flex', alignItems: 'center', gap: '6px',
          background: 'rgba(0,200,150,0.08)',
          border: '1px solid rgba(0,200,150,0.2)',
          borderRadius: '20px',
          padding: '4px 14px',
          marginBottom: '24px',
        }}>
          <Radio size={10} color="#00C896" />
          <span style={{ fontSize: '11px', color: '#00C896', fontWeight: 500 }}>Free to use — no subscription required</span>
        </div>
        <h2 style={{
          fontSize: 'clamp(24px, 4vw, 40px)',
          fontWeight: 800,
          color: '#FFFFFF',
          marginBottom: '16px',
          letterSpacing: '-0.02em',
        }}>
          Start trading with an edge today
        </h2>
        <p style={{ fontSize: '15px', color: '#8B92A5', marginBottom: '36px', maxWidth: '400px', margin: '0 auto 36px', lineHeight: 1.6 }}>
          Open the platform, connect your IBKR account, and let the scanner run.
        </p>
        <Link to="/dashboard" style={{
          display: 'inline-block',
          padding: '14px 36px',
          background: '#00C896',
          color: '#0A0B0E',
          fontWeight: 700,
          fontSize: '15px',
          borderRadius: '10px',
          textDecoration: 'none',
        }}>
          Open Platform →
        </Link>

        <div style={{
          marginTop: '64px',
          paddingTop: '32px',
          borderTop: '1px solid rgba(255,255,255,0.06)',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '12px',
          maxWidth: '900px',
          margin: '64px auto 0',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <div style={{
              width: '24px', height: '24px',
              background: 'rgba(0,200,150,0.1)',
              border: '1px solid rgba(0,200,150,0.2)',
              borderRadius: '6px',
              display: 'flex', alignItems: 'center', justifyContent: 'center',
            }}>
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none">
                <path d="M3 17l6-6 4 4 8-8" stroke="#00C896" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"/>
                <path d="M17 7h4v4" stroke="#00C896" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"/>
              </svg>
            </div>
            <span style={{ fontSize: '13px', fontWeight: 600, color: '#FFFFFF' }}>Quantex AI</span>
          </div>
          <span style={{ fontSize: '12px', color: '#4B5563' }}>
            NQ Futures · Institutional Strategies · ATR Risk Management
          </span>
          <span style={{ fontSize: '12px', color: '#4B5563' }}>
            For educational purposes only. Not financial advice.
          </span>
        </div>
      </section>
    </div>
  )
}
