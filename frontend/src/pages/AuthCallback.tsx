import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { supabase } from '../lib/supabase'
import { createCheckoutSession } from '../services/paymentsService'

export default function AuthCallback() {
  const navigate = useNavigate()
  const [checkoutError, setCheckoutError] = useState<string | null>(null)

  useEffect(() => {
    const run = async () => {
      // Give Supabase a moment to process the OAuth hash before calling getSession
      await new Promise(r => setTimeout(r, 300))

      const { data: { session }, error } = await supabase.auth.getSession()
      if (error || !session) {
        navigate('/login?error=auth_failed')
        return
      }

      const pendingPlan = localStorage.getItem('pending_plan')
      if (pendingPlan) {
        localStorage.removeItem('pending_plan')
        try {
          await createCheckoutSession(pendingPlan)
          // createCheckoutSession sets window.location.href — execution stops here on success
        } catch (err: any) {
          console.error('[AuthCallback] createCheckoutSession failed:', err)
          setCheckoutError(err.message || 'Could not start checkout. Please try again.')
        }
        return
      }

      navigate('/dashboard')
    }
    run()
  }, [navigate])

  if (checkoutError) {
    return (
      <div style={{
        display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
        height: '100vh', background: '#04020f', gap: '16px', padding: '24px',
      }}>
        <div style={{
          background: 'rgba(239,68,68,0.1)', border: '1px solid rgba(239,68,68,0.3)',
          borderRadius: '12px', padding: '20px 28px', maxWidth: '400px', textAlign: 'center',
        }}>
          <div style={{ fontSize: '14px', color: '#fca5a5', marginBottom: '16px' }}>
            {checkoutError}
          </div>
          <button
            onClick={() => navigate('/pricing')}
            style={{
              background: 'linear-gradient(135deg, #a78bfa 0%, #ec4899 100%)',
              color: '#fff', fontWeight: 600, fontSize: '13px',
              padding: '10px 24px', borderRadius: '8px', border: 'none', cursor: 'pointer',
            }}
          >
            Back to Pricing
          </button>
        </div>
      </div>
    )
  }

  return (
    <div style={{
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      height: '100vh', background: '#04020f',
    }}>
      <div style={{
        width: '32px', height: '32px',
        border: '3px solid rgba(255,255,255,0.06)',
        borderTop: '3px solid #a78bfa',
        borderRadius: '50%',
        animation: 'spin 0.8s linear infinite',
      }} />
      <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
    </div>
  )
}
