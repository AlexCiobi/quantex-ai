import { useState } from 'react'
import { Link } from 'react-router-dom'
import { supabase } from '../lib/supabase'

const GOOGLE_SVG = (
  <svg width="18" height="18" viewBox="0 0 18 18">
    <path fill="#4285F4" d="M17.64 9.2c0-.637-.057-1.251-.164-1.84H9v3.481h4.844c-.209 1.125-.843 2.078-1.796 2.716v2.259h2.908c1.702-1.567 2.684-3.875 2.684-6.615z"/>
    <path fill="#34A853" d="M9 18c2.43 0 4.467-.806 5.956-2.184l-2.908-2.259c-.806.54-1.837.86-3.048.86-2.344 0-4.328-1.584-5.036-3.711H.957v2.332A8.997 8.997 0 0 0 9 18z"/>
    <path fill="#FBBC05" d="M3.964 10.706A5.41 5.41 0 0 1 3.682 9c0-.593.102-1.17.282-1.706V4.962H.957A8.996 8.996 0 0 0 0 9c0 1.452.348 2.827.957 4.038l3.007-2.332z"/>
    <path fill="#EA4335" d="M9 3.58c1.321 0 2.508.454 3.44 1.345l2.582-2.58C13.463.891 11.426 0 9 0A8.997 8.997 0 0 0 .957 4.962L3.964 7.294C4.672 5.163 6.656 3.58 9 3.58z"/>
  </svg>
)

const APPLE_SVG = (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="white">
    <path d="M18.71 19.5c-.83 1.24-1.71 2.45-3.05 2.47-1.34.03-1.77-.79-3.29-.79-1.53 0-2 .77-3.27.82-1.31.05-2.3-1.32-3.14-2.53C4.25 17 2.94 12.45 4.7 9.39c.87-1.52 2.43-2.48 4.12-2.51 1.28-.02 2.5.87 3.29.87.78 0 2.26-1.07 3.8-.91.65.03 2.47.26 3.64 1.98-.09.06-2.17 1.28-2.15 3.81.03 3.02 2.65 4.03 2.68 4.04-.03.07-.42 1.44-1.38 2.83M13 3.5c.73-.83 1.94-1.46 2.94-1.5.13 1.17-.34 2.35-1.04 3.19-.69.85-1.83 1.51-2.95 1.42-.15-1.15.41-2.35 1.05-3.11z"/>
  </svg>
)

const MICROSOFT_SVG = (
  <svg width="18" height="18" viewBox="0 0 21 21">
    <rect x="1" y="1" width="9" height="9" fill="#F25022"/>
    <rect x="11" y="1" width="9" height="9" fill="#7FBA00"/>
    <rect x="1" y="11" width="9" height="9" fill="#00A4EF"/>
    <rect x="11" y="11" width="9" height="9" fill="#FFB900"/>
  </svg>
)

const inputStyle: React.CSSProperties = {
  width: '100%',
  background: 'rgba(4,2,15,0.7)',
  border: '1px solid rgba(167,139,250,0.2)',
  borderRadius: '10px',
  color: '#f8fafc',
  padding: '12px 14px',
  fontSize: '14px',
  outline: 'none',
  boxSizing: 'border-box',
  transition: 'border-color 0.2s',
}

const oauthStyle: React.CSSProperties = {
  background: 'rgba(13,8,33,0.6)',
  border: '1px solid rgba(167,139,250,0.18)',
  borderRadius: '10px',
  color: '#f8fafc',
  height: '44px',
  width: '100%',
  fontSize: '14px',
  fontWeight: 500,
  cursor: 'pointer',
  display: 'flex',
  alignItems: 'center',
  justifyContent: 'center',
  gap: '10px',
  transition: 'border-color 0.2s, background 0.2s',
}

export default function SignupPage() {
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState(false)
  const [loading, setLoading] = useState(false)

  const handleOAuth = async (provider: 'google' | 'apple' | 'azure') => {
    await supabase.auth.signInWithOAuth({
      provider,
      options: { redirectTo: window.location.origin + '/auth/callback' },
    })
  }

  const handleSignup = async (e: React.FormEvent) => {
    e.preventDefault()
    setError(null)
    if (password.length < 8) { setError('Password must be at least 8 characters'); return }
    setLoading(true)
    const { error: err } = await supabase.auth.signUp({
      email,
      password,
      options: { data: { full_name: name } },
    })
    setLoading(false)
    if (err) { setError(err.message); return }
    setSuccess(true)
  }

  return (
    <div style={{
      minHeight: '100vh',
      background: '#08051a',
      backgroundImage: `
        radial-gradient(ellipse at 25% 20%, rgba(124,58,237,0.18) 0%, transparent 50%),
        radial-gradient(ellipse at 75% 80%, rgba(236,72,153,0.12) 0%, transparent 50%)
      `,
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      padding: '24px',
    }}>
      <div style={{
        width: '100%', maxWidth: '400px',
        background: 'rgba(10,6,28,0.9)',
        backdropFilter: 'blur(20px)',
        border: '1px solid rgba(167,139,250,0.22)',
        borderRadius: '20px',
        padding: '40px',
        boxShadow: '0 0 0 1px rgba(236,72,153,0.06), 0 24px 64px rgba(0,0,0,0.6), 0 0 80px rgba(124,58,237,0.08)',
      }}>
        {/* Logo */}
        <div style={{ display: 'flex', justifyContent: 'center', marginBottom: '24px' }}>
          <img
            src="/quantex-logo-new.png"
            alt="Quantex AI"
            style={{ width: '76px', height: '76px', objectFit: 'contain' }}
          />
        </div>

        <h1 style={{ fontSize: '22px', fontWeight: 700, color: '#f8fafc', textAlign: 'center', margin: '0 0 8px', letterSpacing: '-0.01em' }}>
          Create your account
        </h1>
        <p style={{ fontSize: '14px', color: '#6b7280', textAlign: 'center', margin: '0 0 28px' }}>
          Start your 7-day free trial — no card required
        </p>

        {success ? (
          <div style={{
            padding: '24px 20px',
            background: 'rgba(167,139,250,0.07)',
            border: '1px solid rgba(167,139,250,0.2)',
            borderRadius: '14px',
            textAlign: 'center',
          }}>
            <div style={{ fontSize: '28px', marginBottom: '12px' }}>✉️</div>
            <div style={{ fontSize: '15px', fontWeight: 600, marginBottom: '8px', background: 'linear-gradient(135deg, #a78bfa, #ec4899)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent' }}>
              Check your email
            </div>
            <div style={{ fontSize: '13px', color: '#6b7280', lineHeight: 1.6 }}>
              We sent a confirmation link to{' '}
              <strong style={{ color: '#f8fafc' }}>{email}</strong>
            </div>
          </div>
        ) : (
          <>
            {/* OAuth */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', marginBottom: '24px' }}>
              {[
                { provider: 'google' as const, icon: GOOGLE_SVG, label: 'Continue with Google' },
                { provider: 'apple' as const, icon: APPLE_SVG, label: 'Continue with Apple' },
                { provider: 'azure' as const, icon: MICROSOFT_SVG, label: 'Continue with Microsoft' },
              ].map(({ provider, icon, label }) => (
                <button
                  key={provider}
                  onClick={() => handleOAuth(provider)}
                  style={oauthStyle}
                  onMouseEnter={e => {
                    (e.currentTarget as HTMLButtonElement).style.borderColor = 'rgba(167,139,250,0.4)'
                    ;(e.currentTarget as HTMLButtonElement).style.background = 'rgba(124,58,237,0.08)'
                  }}
                  onMouseLeave={e => {
                    (e.currentTarget as HTMLButtonElement).style.borderColor = 'rgba(167,139,250,0.18)'
                    ;(e.currentTarget as HTMLButtonElement).style.background = 'rgba(13,8,33,0.6)'
                  }}
                >
                  {icon} {label}
                </button>
              ))}
            </div>

            {/* Divider */}
            <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '24px' }}>
              <div style={{ flex: 1, height: '1px', background: 'rgba(167,139,250,0.1)' }} />
              <span style={{ fontSize: '12px', color: '#4B5563' }}>or</span>
              <div style={{ flex: 1, height: '1px', background: 'rgba(167,139,250,0.1)' }} />
            </div>

            {/* Email form */}
            <form onSubmit={handleSignup} style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
              <input
                type="text"
                placeholder="Full name"
                value={name}
                onChange={e => setName(e.target.value)}
                required
                style={inputStyle}
                onFocus={e => { (e.currentTarget as HTMLInputElement).style.borderColor = 'rgba(167,139,250,0.5)' }}
                onBlur={e => { (e.currentTarget as HTMLInputElement).style.borderColor = 'rgba(167,139,250,0.2)' }}
              />
              <input
                type="email"
                placeholder="Email"
                value={email}
                onChange={e => setEmail(e.target.value)}
                required
                style={inputStyle}
                onFocus={e => { (e.currentTarget as HTMLInputElement).style.borderColor = 'rgba(167,139,250,0.5)' }}
                onBlur={e => { (e.currentTarget as HTMLInputElement).style.borderColor = 'rgba(167,139,250,0.2)' }}
              />
              <input
                type="password"
                placeholder="Password (min 8 characters)"
                value={password}
                onChange={e => setPassword(e.target.value)}
                required
                minLength={8}
                style={inputStyle}
                onFocus={e => { (e.currentTarget as HTMLInputElement).style.borderColor = 'rgba(167,139,250,0.5)' }}
                onBlur={e => { (e.currentTarget as HTMLInputElement).style.borderColor = 'rgba(167,139,250,0.2)' }}
              />
              {error && (
                <div style={{
                  fontSize: '13px', color: '#f87171', padding: '10px 14px',
                  background: 'rgba(248,113,113,0.08)', border: '1px solid rgba(248,113,113,0.2)', borderRadius: '8px',
                }}>
                  {error}
                </div>
              )}
              <button
                type="submit"
                disabled={loading}
                style={{
                  background: loading
                    ? 'rgba(167,139,250,0.35)'
                    : 'linear-gradient(135deg, #a78bfa 0%, #ec4899 100%)',
                  color: '#fff',
                  fontWeight: 700,
                  width: '100%',
                  height: '46px',
                  borderRadius: '10px',
                  fontSize: '14px',
                  cursor: loading ? 'not-allowed' : 'pointer',
                  border: 'none',
                  marginTop: '4px',
                  letterSpacing: '0.01em',
                  boxShadow: loading ? 'none' : '0 0 24px rgba(167,139,250,0.35), 0 0 8px rgba(236,72,153,0.2)',
                  transition: 'box-shadow 0.2s, opacity 0.2s',
                }}
              >
                {loading ? 'Creating account…' : 'Create account'}
              </button>
              <p style={{ fontSize: '11px', color: '#4B5563', textAlign: 'center', margin: '4px 0 0' }}>
                By creating an account you agree to our Terms of Service.
              </p>
            </form>
          </>
        )}

        <p style={{ textAlign: 'center', fontSize: '13px', color: '#6b7280', marginTop: '24px', marginBottom: 0 }}>
          Already have an account?{' '}
          <Link to="/login" style={{ color: '#c4b5fd', textDecoration: 'none', fontWeight: 600 }}>
            Sign in →
          </Link>
        </p>
      </div>
    </div>
  )
}
