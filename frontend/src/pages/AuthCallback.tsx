import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { supabase } from '../lib/supabase'

export default function AuthCallback() {
  const navigate = useNavigate()

  useEffect(() => {
    const run = async () => {
      const { data: { session }, error } = await supabase.auth.getSession()
      if (error || !session) {
        navigate('/login?error=auth_failed')
        return
      }
      try {
        const { data } = await supabase
          .from('subscriptions')
          .select('status, current_period_end')
          .eq('user_id', session.user.id)
          .single()
        const hasAccess =
          data?.status === 'active' &&
          new Date(data.current_period_end) > new Date()
        navigate(hasAccess ? '/dashboard' : '/no-subscription')
      } catch {
        navigate('/no-subscription')
      }
    }
    run()
  }, [navigate])

  return (
    <div style={{
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      height: '100vh', background: '#0A0B0E',
    }}>
      <div style={{
        width: '32px', height: '32px',
        border: '3px solid rgba(255,255,255,0.06)',
        borderTop: '3px solid #00C896',
        borderRadius: '50%',
        animation: 'spin 0.8s linear infinite',
      }} />
      <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
    </div>
  )
}
