import { useState, useEffect } from 'react'
import { ChevronDown, ChevronUp, CheckCircle, XCircle, Trash2 } from 'lucide-react'
import axios from 'axios'

interface TVStatus {
  configured: boolean
  username_preview: string
}

interface TestResult {
  ok: boolean
  message: string
}

export default function TradingViewConfig() {
  const [open, setOpen] = useState(false)
  const [status, setStatus] = useState<TVStatus | null>(null)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [testing, setTesting] = useState(false)
  const [result, setResult] = useState<TestResult | null>(null)

  useEffect(() => {
    axios.get('/api/settings/tradingview').then(r => setStatus(r.data)).catch(() => {})
  }, [])

  const handleSave = async () => {
    if (!username.trim() || !password.trim()) return
    setTesting(true)
    setResult(null)
    try {
      const r = await axios.post('/api/settings/tradingview', {
        username: username.trim(),
        password: password.trim(),
      })
      setResult(r.data)
      if (r.data.ok) {
        setStatus({ configured: true, username_preview: username.trim() })
        setUsername('')
        setPassword('')
      }
    } catch {
      setResult({ ok: false, message: 'Request failed. Is the backend running?' })
    } finally {
      setTesting(false)
    }
  }

  const handleClear = async () => {
    await axios.delete('/api/settings/tradingview').catch(() => {})
    setStatus({ configured: false, username_preview: '' })
    setResult(null)
  }

  const inputClass =
    'w-full bg-transparent border border-transparent rounded-lg px-3 py-2 text-[12px] font-mono text-text-primary ' +
    'focus:border-accent focus:outline-none transition-all duration-150 hover:border-border ' +
    'placeholder:text-text-muted/40'

  return (
    <div className="bg-surface rounded-[10px] border border-[rgba(255,255,255,0.1)] hover:border-[rgba(255,255,255,0.2)] overflow-hidden transition-all duration-150">
      <button
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center justify-between px-4 py-2.5 hover:bg-[rgba(255,255,255,0.02)] transition-all duration-150"
      >
        <div className="flex items-center gap-3">
          <span className="text-[11px] font-medium text-text-secondary uppercase tracking-[0.1em]">TradingView Data</span>
          {status?.configured ? (
            <span className="flex items-center gap-1 text-[10px] text-bull">
              <CheckCircle size={10} /> Connected
            </span>
          ) : (
            <span className="text-[10px] text-text-muted">Optional — enables extended history</span>
          )}
        </div>
        {open ? <ChevronUp size={12} className="text-text-muted" /> : <ChevronDown size={12} className="text-text-muted" />}
      </button>

      {open && (
        <div className="px-4 pb-4 border-t border-border pt-3 space-y-3">
          <div className="text-[11px] text-text-muted leading-relaxed">
            Connect your TradingView account to access years of historical 5m and 15m NQ futures data.
            A free account gives ~1,500 bars. Pro/Premium gives up to 20,000 bars.
          </div>

          {status?.configured ? (
            <div className="flex items-center gap-3 border border-bull/20 rounded-lg px-3 py-2">
              <CheckCircle size={12} className="text-bull shrink-0" />
              <div className="flex-1">
                <div className="text-[11px] font-medium text-bull">Connected</div>
                <div className="text-[10px] text-text-muted font-mono">{status.username_preview}</div>
              </div>
              <button
                onClick={handleClear}
                className="text-[10px] text-text-muted hover:text-bear flex items-center gap-1 transition-all duration-150"
              >
                <Trash2 size={10} /> Remove
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-[10px] text-text-muted uppercase tracking-[0.1em] mb-1.5 block">Username</label>
                <input
                  type="text"
                  value={username}
                  onChange={e => setUsername(e.target.value)}
                  placeholder="your_username"
                  className={inputClass}
                />
              </div>
              <div>
                <label className="text-[10px] text-text-muted uppercase tracking-[0.1em] mb-1.5 block">Password</label>
                <input
                  type="password"
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  placeholder="••••••••••"
                  className={inputClass}
                />
              </div>
            </div>
          )}

          {!status?.configured && (
            <button
              onClick={handleSave}
              disabled={testing || !username.trim() || !password.trim()}
              className="flex items-center gap-2 px-4 py-2 bg-accent hover:bg-accent-hover text-bg rounded-lg text-[11px] font-semibold disabled:opacity-40 transition-all duration-150"
            >
              {testing ? 'Connecting...' : 'Connect'}
            </button>
          )}

          {result && (
            <div className={`flex items-start gap-2 rounded-lg px-3 py-2 text-[11px] border ${
              result.ok
                ? 'border-bull/20 text-bull'
                : 'border-bear/20 text-bear'
            }`}>
              {result.ok
                ? <CheckCircle size={11} className="shrink-0 mt-0.5" />
                : <XCircle size={11} className="shrink-0 mt-0.5" />
              }
              <span className="text-text-secondary">{result.message}</span>
            </div>
          )}

          <div className="text-[10px] text-text-muted space-y-0.5 border-t border-border pt-3">
            <div className="font-medium text-text-secondary mb-1">Bar limits by plan:</div>
            <div>Free ~1,500 · Pro ~5,000 · Pro+ ~10,000 · Premium ~20,000</div>
          </div>
        </div>
      )}
    </div>
  )
}
