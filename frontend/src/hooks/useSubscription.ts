import { useEffect, useState } from 'react'
import { supabase } from '../lib/supabase'
import { useAuth } from '../contexts/AuthContext'

export interface SubscriptionInfo {
  status: string | null
  plan: string | null
  isActive: boolean
  isLoading: boolean
}

export function useSubscription(): SubscriptionInfo {
  const { user } = useAuth()
  const [status, setStatus] = useState<string | null>(null)
  const [plan, setPlan] = useState<string | null>(null)
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    if (!user) {
      setStatus(null)
      setPlan(null)
      setIsLoading(false)
      return
    }

    let cancelled = false

    supabase
      .from('profiles')
      .select('subscription_status, subscription_plan')
      .eq('id', user.id)
      .single()
      .then(({ data }) => {
        if (cancelled) return
        setStatus(data?.subscription_status ?? null)
        setPlan(data?.subscription_plan ?? null)
        setIsLoading(false)
      })

    return () => { cancelled = true }
  }, [user])

  return { status, plan, isActive: status === 'active', isLoading }
}
