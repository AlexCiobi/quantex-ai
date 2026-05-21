import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Check } from 'lucide-react'
import { useAuth } from '../contexts/AuthContext'
import { useSubscription } from '../hooks/useSubscription'
import { createCheckoutSession } from '../services/paymentsService'

const PLANS = [
  {
    key: 'starter',
    label: 'Starter',
    price: '$97',
    period: '/mo',
    tagline: 'Signal access for new traders',
    color: '#60a5fa',
    features: [
      '1 strategy included: Breakout',
      'Up to 2 signals per day',
      'Access to Quantex Discord (general + signals channels)',
      'Backtesting data (last 1 month)',
      'Basic performance statistics',
      'Email support',
    ],
  },
  {
    key: 'pro',
    label: 'Pro',
    price: '$197',
    period: '/mo',
    tagline: 'All 5 strategies + full analytics',
    color: '#a78bfa',
    featured: true,
    features: [
      '3 strategies: Breakout, SMC, Continuation',
      'Unlimited signals',
      'Private Discord Pro channels',
      'Backtesting data (last 6 months)',
      'Real-time alerts via email and Discord',
      'Priority support',
    ],
  },
  {
    key: 'elite',
    label: 'Elite',
    price: '$297',
    period: '/mo',
    tagline: 'Full access for serious traders',
    color: '#f472b6',
    features: [
      'All 5 strategies: Breakout, SMC, Continuation, Supply & Demand, News & Sentiment',
      'Unlimited signals',
      'VIP Discord channel + weekly group sessions',
      'Full backtesting history',
      'Advanced risk management dashboard',
      '1-on-1 onboarding call',
      '24/7 support',
    ],
  },
  {
    key: 'institutional',
    label: 'Institutional',
    price: '$497',
    period: '/mo',
    tagline: 'Multi-account + API access',
    color: '#fbbf24',
    features: [
      'Everything in Elite',
      'Manage up to 5 accounts simultaneously',
      'Customizable strategy parameters per account',
      'Dedicated account manager',
      'Monthly strategy review call',
      'API access for data export',
      'Custom reports and business invoicing',
    ],
  },
]

export default function Pricing() {
  const { user } = useAuth()
  const { isActive, isLoading: subLoading } = useSubscription()
  const navigate = useNavigate()
  const [loadingPlan, setLoadingPlan] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  async function handleSubscribe(planKey: string) {
    if (!user) {
      localStorage.setItem('pending_plan', planKey)
      navigate('/login')
      return
    }
    if (isActive) {
      navigate('/dashboard')
      return
    }
    setError(null)
    setLoadingPlan(planKey)
    try {
      await createCheckoutSession(planKey)
    } catch (err: any) {
      setError(err.message || 'Something went wrong. Please try again.')
      setLoadingPlan(null)
    }
  }

  return (
    <div style={{ background: '#04020f', minHeight: '100vh', position: 'relative' }}>
      {/* Fixed nebula background — violet top-left, pink right */}
      <div style={{
        position: 'fixed',
        inset: 0,
        zIndex: 0,
        pointerEvents: 'none',
        background: `
          radial-gradient(ellipse at 15% 20%, rgba(124,58,237,0.18) 0%, transparent 50%),
          radial-gradient(ellipse at 88% 30%, rgba(236,72,153,0.12) 0%, transparent 50%),
          radial-gradient(ellipse at 50% 85%, rgba(124,58,237,0.06) 0%, transparent 40%)
        `,
      }} />

      {/* Navbar */}
      <header style={{
        position: 'fixed',
        top: 0, left: 0, right: 0,
        height: '60px',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        padding: '0 32px',
        borderBottom: '1px solid rgba(167,139,250,0.1)',
        background: 'rgba(13,8,33,0.9)',
        backdropFilter: 'blur(12px)',
        zIndex: 50,
      }}>
        <Link to="/" style={{ display: 'flex', alignItems: 'center', gap: '8px', textDecoration: 'none' }}>
          <img src="/quantex-logo-new.png" alt="Quantex" style={{ width: '36px', height: '36px', objectFit: 'contain' }} />
          <span style={{ fontWeight: 700, fontSize: '15px', color: '#f8fafc', letterSpacing: '0.02em' }}>
            Quantex AI
          </span>
        </Link>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          {user ? (
            <Link to="/dashboard" style={{
              padding: '7px 18px',
              background: 'linear-gradient(135deg, #a78bfa, #7c3aed)',
              borderRadius: '8px',
              color: '#fff',
              fontSize: '13px',
              fontWeight: 600,
              textDecoration: 'none',
            }}>
              Dashboard
            </Link>
          ) : (
            <Link to="/login" style={{
              padding: '7px 18px',
              border: '1px solid rgba(167,139,250,0.3)',
              borderRadius: '8px',
              color: '#c4b5fd',
              fontSize: '13px',
              fontWeight: 500,
              textDecoration: 'none',
            }}>
              Sign in
            </Link>
          )}
        </div>
      </header>

      {/* Content */}
      <div style={{ maxWidth: '1100px', margin: '0 auto', padding: '100px 24px 80px', position: 'relative', zIndex: 1 }}>
        {/* Header — staggered fade-in */}
        <div style={{ textAlign: 'center', marginBottom: '56px' }}>
          <div className="q-fadein" style={{
            display: 'inline-block',
            fontSize: '11px', fontWeight: 700, letterSpacing: '0.12em',
            color: '#a78bfa', textTransform: 'uppercase' as const, marginBottom: '16px',
            animationDelay: '0s',
          }}>
            Pricing
          </div>
          <h1 className="q-fadein" style={{
            fontSize: 'clamp(28px, 4vw, 42px)',
            fontWeight: 800,
            color: '#f8fafc',
            lineHeight: 1.15,
            letterSpacing: '-0.02em',
            marginBottom: '16px',
            animationDelay: '0.1s',
          }}>
            Start trading smarter today
          </h1>
          <p className="q-fadein" style={{
            fontSize: '16px', color: '#6b7280', maxWidth: '420px', margin: '0 auto', lineHeight: 1.65,
            animationDelay: '0.2s',
          }}>
            All plans include live signals, risk management, and circuit breaker protection.
          </p>
        </div>

        {/* Active subscription banner */}
        {isActive && (
          <div style={{
            display: 'flex', alignItems: 'center', justifyContent: 'space-between',
            background: 'rgba(167,139,250,0.1)',
            border: '1px solid rgba(167,139,250,0.3)',
            borderRadius: '12px',
            padding: '16px 24px',
            marginBottom: '40px',
          }}>
            <span style={{ color: '#c4b5fd', fontSize: '14px', fontWeight: 500 }}>
              You already have an active subscription.
            </span>
            <Link to="/dashboard" style={{
              padding: '8px 18px',
              background: 'linear-gradient(135deg, #a78bfa, #7c3aed)',
              borderRadius: '8px',
              color: '#fff',
              fontSize: '13px',
              fontWeight: 600,
              textDecoration: 'none',
            }}>
              Manage Subscription
            </Link>
          </div>
        )}

        {/* Error banner */}
        {error && (
          <div style={{
            background: 'rgba(239,68,68,0.1)',
            border: '1px solid rgba(239,68,68,0.3)',
            borderRadius: '10px',
            padding: '12px 20px',
            marginBottom: '32px',
            color: '#fca5a5',
            fontSize: '13px',
          }}>
            {error}
          </div>
        )}

        {/* Plan cards */}
        <div style={{
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))',
          gap: '20px',
        }}>
          {PLANS.map((plan, idx) => (
            <div
              key={plan.key}
              className="q-card q-fadein"
              style={{
                background: plan.featured ? 'rgba(124,58,237,0.12)' : 'rgba(13,8,33,0.75)',
                border: `1px solid ${plan.featured ? 'rgba(167,139,250,0.4)' : 'rgba(167,139,250,0.12)'}`,
                borderRadius: '16px',
                padding: '28px 24px',
                display: 'flex',
                flexDirection: 'column',
                gap: '20px',
                position: 'relative',
                backdropFilter: 'blur(8px)',
                boxShadow: plan.featured ? '0 0 40px rgba(124,58,237,0.15)' : 'none',
                animationDelay: `${idx * 0.1 + 0.15}s`,
              }}
            >
              {plan.featured && (
                <div
                  className="q-badge-float"
                  style={{
                    position: 'absolute',
                    top: '-12px',
                    left: '50%',
                    background: 'linear-gradient(135deg, #a78bfa, #7c3aed)',
                    color: '#fff',
                    fontSize: '10px',
                    fontWeight: 700,
                    letterSpacing: '0.08em',
                    textTransform: 'uppercase' as const,
                    padding: '4px 14px',
                    borderRadius: '20px',
                    whiteSpace: 'nowrap' as const,
                  }}
                >
                  Most Popular
                </div>
              )}

              <div>
                <div style={{
                  display: 'inline-block',
                  fontSize: '11px', fontWeight: 700, letterSpacing: '0.1em',
                  textTransform: 'uppercase' as const,
                  color: plan.color,
                  marginBottom: '8px',
                }}>
                  {plan.label}
                </div>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: '2px', marginBottom: '6px' }}>
                  <span style={{ fontSize: '32px', fontWeight: 800, color: '#f8fafc', letterSpacing: '-0.02em' }}>
                    {plan.price}
                  </span>
                  <span style={{ fontSize: '14px', color: '#6b7280' }}>{plan.period}</span>
                </div>
                <p style={{ fontSize: '13px', color: '#6b7280', lineHeight: 1.5 }}>{plan.tagline}</p>
              </div>

              <ul style={{ listStyle: 'none', padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: '10px', flex: 1 }}>
                {plan.features.map(f => (
                  <li key={f} style={{ display: 'flex', alignItems: 'flex-start', gap: '10px' }}>
                    <Check size={14} style={{ color: plan.color, flexShrink: 0, marginTop: '2px' }} />
                    <span style={{ fontSize: '13px', color: '#9ca3af', lineHeight: 1.5 }}>{f}</span>
                  </li>
                ))}
              </ul>

              <button
                className="q-btn"
                onClick={() => handleSubscribe(plan.key)}
                disabled={!!loadingPlan || subLoading}
                style={{
                  padding: '12px 20px',
                  background: plan.featured
                    ? 'linear-gradient(135deg, #a78bfa, #7c3aed)'
                    : 'rgba(167,139,250,0.1)',
                  border: plan.featured
                    ? '1px solid transparent'
                    : `1px solid ${plan.color}40`,
                  borderRadius: '10px',
                  color: plan.featured ? '#fff' : plan.color,
                  fontSize: '14px',
                  fontWeight: 600,
                  cursor: loadingPlan || subLoading ? 'not-allowed' : 'pointer',
                  opacity: loadingPlan && loadingPlan !== plan.key ? 0.5 : 1,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: '8px',
                }}
              >
                {loadingPlan === plan.key ? (
                  <>
                    <span style={{
                      width: '14px', height: '14px',
                      border: '2px solid rgba(255,255,255,0.3)',
                      borderTop: '2px solid #fff',
                      borderRadius: '50%',
                      animation: 'spin 0.7s linear infinite',
                      display: 'inline-block',
                    }} />
                    Redirecting…
                  </>
                ) : isActive ? (
                  'Manage Subscription'
                ) : plan.key === 'institutional' ? (
                  'Start Institutional Plan'
                ) : (
                  'Subscribe'
                )}
              </button>
            </div>
          ))}
        </div>

        {/* Footer note */}
        <p style={{ textAlign: 'center', marginTop: '40px', fontSize: '12px', color: '#4b5563' }}>
          Payments are processed securely by Stripe. Cancel anytime.
        </p>
      </div>

      <style>{`
        @keyframes spin { to { transform: rotate(360deg); } }

        @keyframes fadeUp {
          from { opacity: 0; transform: translateY(20px); }
          to   { opacity: 1; transform: translateY(0);    }
        }

        @keyframes floatBadge {
          0%, 100% { transform: translateX(-50%) translateY(0px);  }
          50%       { transform: translateX(-50%) translateY(-6px); }
        }

        /* Stagger fade-in: animationDelay set per-element as inline style */
        .q-fadein {
          animation: fadeUp 0.5s ease-out both;
        }

        /* Card hover: scale + glow */
        .q-card {
          transition: transform 0.2s ease, box-shadow 0.2s ease;
        }
        .q-card:hover {
          transform: scale(1.02) !important;
          box-shadow: 0 0 24px rgba(167,139,250,0.3) !important;
        }

        /* Button hover: lift + brighten */
        .q-btn {
          transition: filter 0.15s ease, transform 0.15s ease, opacity 0.2s !important;
        }
        .q-btn:hover:not(:disabled) {
          filter: brightness(1.1) !important;
          transform: translateY(-2px) !important;
        }

        /* Floating badge on Pro card */
        .q-badge-float {
          animation: floatBadge 4s ease-in-out infinite;
        }
      `}</style>
    </div>
  )
}
