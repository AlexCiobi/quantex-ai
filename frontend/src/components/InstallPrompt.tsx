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
      background: '#111318',
      border: '1px solid rgba(0,200,150,0.4)',
      borderRadius: '14px', padding: '16px 20px',
      display: 'flex', alignItems: 'center', gap: '14px',
      boxShadow: '0 8px 32px rgba(0,0,0,0.4)',
      maxWidth: '340px', width: 'calc(100% - 32px)'
    }}>
      <div style={{
        width: '40px', height: '40px', flexShrink: 0,
        background: '#00C896', borderRadius: '10px',
        display: 'flex', alignItems: 'center',
        justifyContent: 'center',
        fontSize: '20px', fontWeight: 800, color: '#0A0B0E'
      }}>Q</div>
      <div style={{ flex: 1 }}>
        <div style={{ color: '#fff', fontSize: '14px',
          fontWeight: 600, marginBottom: '2px' }}>
          Add to Home Screen
        </div>
        <div style={{ color: '#8B92A5', fontSize: '12px' }}>
          Install Quantex for quick access
        </div>
      </div>
      <div style={{ display: 'flex', gap: '8px' }}>
        <button onClick={() => setVisible(false)} style={{
          background: 'transparent',
          border: '1px solid rgba(255,255,255,0.1)',
          borderRadius: '8px', color: '#8B92A5',
          padding: '6px 10px', fontSize: '12px', cursor: 'pointer'
        }}>Later</button>
        <button onClick={async () => {
          await prompt.prompt()
          setVisible(false)
        }} style={{
          background: '#00C896', border: 'none',
          borderRadius: '8px', color: '#0A0B0E',
          padding: '6px 12px', fontSize: '12px',
          fontWeight: 700, cursor: 'pointer'
        }}>Install</button>
      </div>
    </div>
  )
}
