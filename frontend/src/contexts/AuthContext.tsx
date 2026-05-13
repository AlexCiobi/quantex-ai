import { createContext, useContext, useEffect, useState, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import type { User, Session } from '@supabase/supabase-js'
import { supabase } from '../lib/supabase'

interface AuthContextType {
  user: User | null
  session: Session | null
  loading: boolean
  hasAccess: boolean
  signOut: () => Promise<void>
}

const AuthContext = createContext<AuthContextType>({
  user: null,
  session: null,
  loading: true,
  hasAccess: false,
  signOut: async () => {},
})

export function useAuth() {
  return useContext(AuthContext)
}

async function checkSubscription(userId: string): Promise<boolean> {
  try {
    const { data } = await supabase
      .from('subscriptions')
      .select('status, current_period_end')
      .eq('user_id', userId)
      .single()
    return (
      data?.status === 'active' &&
      new Date(data.current_period_end) > new Date()
    )
  } catch {
    return false
  }
}

const Spinner = () => (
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

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const navigate = useNavigate()
  const [user, setUser] = useState<User | null>(null)
  const [session, setSession] = useState<Session | null>(null)
  const [loading, setLoading] = useState(true)
  const [hasAccess, setHasAccess] = useState(false)

  const refreshAccess = useCallback(async (u: User | null) => {
    if (!u) { setHasAccess(false); return }
    const access = await checkSubscription(u.id)
    setHasAccess(access)
  }, [])

  useEffect(() => {
    supabase.auth.getSession().then(async ({ data: { session: s } }) => {
      setSession(s)
      setUser(s?.user ?? null)
      await refreshAccess(s?.user ?? null)
      setLoading(false)
    })

    const { data: { subscription } } = supabase.auth.onAuthStateChange(
      async (_event, s) => {
        setSession(s)
        setUser(s?.user ?? null)
        await refreshAccess(s?.user ?? null)
        setLoading(false)
      }
    )
    return () => subscription.unsubscribe()
  }, [refreshAccess])

  const signOut = useCallback(async () => {
    await supabase.auth.signOut()
    setUser(null)
    setSession(null)
    setHasAccess(false)
    navigate('/login')
  }, [navigate])

  if (loading) return <Spinner />

  return (
    <AuthContext.Provider value={{ user, session, loading, hasAccess, signOut }}>
      {children}
    </AuthContext.Provider>
  )
}
