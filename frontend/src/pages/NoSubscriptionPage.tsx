import { useAuth } from '../contexts/AuthContext'

const LOCK_SVG = (
  <svg width="48" height="48" viewBox="0 0 24 24" fill="none" style={{ margin: '0 auto 20px', display: 'block' }}>
    <rect x="5" y="11" width="14" height="10" rx="2" stroke="#a78bfa" strokeWidth="1.5"/>
    <path d="M8 11V7a4 4 0 0 1 8 0v4" stroke="#a78bfa" strokeWidth="1.5" strokeLinecap="round"/>
  </svg>
)

export default function NoSubscriptionPage() {
  const { signOut } = useAuth()

  return (
    <div style={{
      minHeight: '100vh',
      background: 'linear-gradient(135deg, #04020f 0%, #0d0821 50%, #04020f 100%)',
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      padding: '24px',
    }}>
      <div style={{
        width: '100%', maxWidth: '400px',
        background: 'rgba(13,8,33,0.85)',
        backdropFilter: 'blur(12px)',
        border: '1px solid rgba(167,139,250,0.2)',
        borderRadius: '16px',
        padding: '40px',
        textAlign: 'center',
        boxShadow: '0 8px 32px rgba(0,0,0,0.5)',
      }}>
        {LOCK_SVG}
        <h1 style={{ fontSize: '20px', fontWeight: 700, color: '#f8fafc', margin: '0 0 12px' }}>
          Subscription required
        </h1>
        <p style={{ fontSize: '14px', color: '#6b7280', lineHeight: 1.6, margin: '0 0 28px' }}>
          Your account doesn't have an active Quantex plan.
          Choose a plan to unlock the full platform.
        </p>
        <button
          onClick={() => window.open('https://quantexai.netlify.app/pricing', '_self')}
          style={{
            background: 'linear-gradient(135deg, #a78bfa, #7c3aed)',
            color: '#fff', fontWeight: 700,
            width: '100%', height: '44px', borderRadius: '10px',
            fontSize: '14px', cursor: 'pointer', border: 'none',
            marginBottom: '16px',
            boxShadow: '0 0 20px rgba(167,139,250,0.3)',
          }}
        >
          View Plans →
        </button>
        <button
          onClick={signOut}
          style={{
            background: 'none', border: 'none',
            color: '#6b7280', fontSize: '13px',
            cursor: 'pointer', padding: '4px',
          }}
        >
          Sign out
        </button>
      </div>
    </div>
  )
}
