import { useAuth } from '../contexts/AuthContext'

const LOCK_SVG = (
  <svg width="48" height="48" viewBox="0 0 24 24" fill="none" style={{ margin: '0 auto 20px', display: 'block' }}>
    <rect x="5" y="11" width="14" height="10" rx="2" stroke="#8B92A5" strokeWidth="1.5"/>
    <path d="M8 11V7a4 4 0 0 1 8 0v4" stroke="#8B92A5" strokeWidth="1.5" strokeLinecap="round"/>
  </svg>
)

export default function NoSubscriptionPage() {
  const { signOut } = useAuth()

  return (
    <div style={{
      minHeight: '100vh', background: '#0A0B0E',
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      padding: '24px',
    }}>
      <div style={{
        width: '100%', maxWidth: '400px',
        background: '#111318',
        border: '1px solid rgba(255,255,255,0.08)',
        borderRadius: '16px',
        padding: '40px',
        textAlign: 'center',
      }}>
        {LOCK_SVG}
        <h1 style={{ fontSize: '20px', fontWeight: 700, color: '#FFFFFF', margin: '0 0 12px' }}>
          Subscription required
        </h1>
        <p style={{ fontSize: '14px', color: '#8B92A5', lineHeight: 1.6, margin: '0 0 28px' }}>
          Your account doesn't have an active Quantex plan.
          Choose a plan to unlock the full platform.
        </p>
        <button
          onClick={() => window.open('https://quantexai.netlify.app/pricing', '_self')}
          style={{
            background: '#00C896', color: '#0A0B0E', fontWeight: 700,
            width: '100%', height: '44px', borderRadius: '10px',
            fontSize: '14px', cursor: 'pointer', border: 'none',
            marginBottom: '16px',
          }}
        >
          View Plans →
        </button>
        <button
          onClick={signOut}
          style={{
            background: 'none', border: 'none',
            color: '#8B92A5', fontSize: '13px',
            cursor: 'pointer', padding: '4px',
          }}
        >
          Sign out
        </button>
      </div>
    </div>
  )
}
