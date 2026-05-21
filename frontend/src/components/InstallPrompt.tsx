import { useEffect, useState } from 'react'

export default function InstallPrompt() {
  const [prompt, setPrompt] = useState<any>(null)
  const [visible, setVisible] = useState(false)

  useEffect(() => {
    const handler = (e: any) => {
      e.preventDefault()
      setPrompt(e)
      setVisible(true)
    }
    window.addEventListener('beforeinstallprompt', handler)
    return () => window.removeEventListener('beforeinstallprompt', handler)
  }, [])

  if (!visible || !prompt) return null

  return (
    <div style={{
      position: 'fixed', bottom: '80px', left: '50%',
      transform: 'translateX(-50%)', zIndex: 999,
      background: 'rgba(13,8,33,0.95)',
      border: '1px solid rgba(167,139,250,0.3)',
      borderRadius: '14px', padding: '16px 20px',
      display: 'flex', alignItems: 'center', gap: '14px',
      boxShadow: '0 8px 32px rgba(0,0,0,0.5), 0 0 20px rgba(167,139,250,0.1)',
      backdropFilter: 'blur(12px)',
      maxWidth: '340px', width: 'calc(100% - 32px)'
    }}>
      <div style={{
        width: '40px', height: '40px', flexShrink: 0,
        background: 'linear-gradient(135deg, #7c3aed, #a78bfa)',
        borderRadius: '10px',
        display: 'flex', alignItems: 'center',
        justifyContent: 'center',
        fontSize: '20px', fontWeight: 800, color: '#fff'
      }}>Q</div>
      <div style={{ flex: 1 }}>
        <div style={{ color: '#f8fafc', fontSize: '14px',
          fontWeight: 600, marginBottom: '2px' }}>
          Add to Home Screen
        </div>
        <div style={{ color: '#6b7280', fontSize: '12px' }}>
          Install Quantex for quick access
        </div>
      </div>
      <div style={{ display: 'flex', gap: '8px' }}>
        <button onClick={() => setVisible(false)} style={{
          background: 'transparent',
          border: '1px solid rgba(167,139,250,0.2)',
          borderRadius: '8px', color: '#6b7280',
          padding: '6px 10px', fontSize: '12px', cursor: 'pointer'
        }}>Later</button>
        <button onClick={async () => {
          await prompt.prompt()
          setVisible(false)
        }} style={{
          background: 'linear-gradient(135deg, #a78bfa, #7c3aed)', border: 'none',
          borderRadius: '8px', color: '#fff',
          padding: '6px 12px', fontSize: '12px',
          fontWeight: 700, cursor: 'pointer'
        }}>Install</button>
      </div>
    </div>
  )
}
