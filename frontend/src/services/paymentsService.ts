import { supabase } from '../lib/supabase'

const API_BASE = import.meta.env.VITE_API_URL || (import.meta.env.PROD ? 'https://quantexai-api.onrender.com' : 'http://localhost:8000')

export async function createCheckoutSession(plan: string): Promise<void> {
  const { data: { session } } = await supabase.auth.getSession()

  if (!session) {
    window.location.href = `/login?redirect=pricing`
    return
  }

  const resp = await fetch(`${API_BASE}/payments/create-checkout-session`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Authorization': `Bearer ${session.access_token}`,
    },
    body: JSON.stringify({ plan, user_id: session.user.id }),
  })

  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: 'Unknown error' }))
    const msg = err.detail || `HTTP ${resp.status}`
    console.error('[paymentsService] Backend error:', msg, '— status:', resp.status)
    throw new Error(msg)
  }

  const body = await resp.json()
  const { checkout_url } = body
  if (!checkout_url) {
    console.error('[paymentsService] Missing checkout_url in response:', body)
    throw new Error('No checkout URL returned from server')
  }
  window.location.href = checkout_url
}
