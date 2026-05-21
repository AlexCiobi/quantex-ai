import { Navigate } from 'react-router-dom'
import { useAuth } from '../contexts/AuthContext'

const Spinner = () => (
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

export default function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { session, loading, hasAccess } = useAuth()

  if (loading) return <Spinner />
  if (!session) return <Navigate to="/login" replace />
  if (!hasAccess) return <Navigate to="/no-subscription" replace />

  return <>{children}</>
}
