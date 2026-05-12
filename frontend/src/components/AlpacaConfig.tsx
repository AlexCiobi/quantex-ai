import { useState, useEffect } from 'react'
import { ChevronDown, ChevronUp, CheckCircle, XCircle, Loader, ExternalLink, Trash2 } from 'lucide-react'
import axios from 'axios'

interface AlpacaStatus {
  configured: boolean
  api_key_preview: string
}

interface TestResult {
  ok: boolean
  futures: boolean
  message: string
  symbol?: string
}

export default function AlpacaConfig() {
  const [open, setOpen] = useState(false)
  const [status, setStatus] = useState<AlpacaStatus | null>(null)
  const [apiKey, setApiKey] = useState('')
  const [apiSecret, setApiSecret] = useState('')
  const [testing, setTesting] = useState(false)
  const [result, setResult] = useState<TestResult | null>(null)

  useEffect(() => {
    axios.get('/api/settings/alpaca').then(r => setStatus(r.data)).catch(() => {})
  }, [])

  const handleSave = async () => {
    if (!apiKey.trim() || !apiSecret.trim()) return
    setTesting(true)
    setResult(null)
    try {
      const r = await axios.post('/api/settings/alpaca', { api_key: apiKey.trim(), api_secret: apiSecret.trim() })
      setResult(r.data)
      if (r.data.ok) {
        setStatus({ configured: true, api_key_preview: apiKey.trim().slice(0, 8) + '...' })
        setApiKey('')
        setApiSecret('')
      }
    } catch {
      setResult({ ok: false, futures: false, message: 'Request failed. Is the backend running?' })
    } finally {
      setTesting(false)
    }
  }

  const handleClear = async () => {
    await axios.delete('/api/settings/alpaca').catch(() => {})
    setStatus({ configured: false, api_key_preview: '' })
    setResult(null)
  }

  return (
    <div className="bg-surface rounded-xl border border-border overflow-hidden">
      <button
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center justify-between px-4 py-3 text-sm hover:bg-surface-2 transition-colors"
      >
        <div className="flex items-center gap-3">
          <span className="font-semibold text-text-primary">Alpaca Data Source</span>
          {status?.configured ? (
            <span className="flex items-center gap-1 text-xs text-bull">
              <CheckCircle size={11} /> Connected — longer backtests enabled
            </span>
          ) : (
            <span className="text-xs text-text-muted">Optional — enables 5m backtests beyond 60 days</span>
          )}
        </div>
        {open ? <ChevronUp size={14} className="text-text-muted" /> : <ChevronDown size={14} className="text-text-muted" />}
      </button>

      {open && (
        <div className="px-4 pb-4 border-t border-border pt-4 space-y-3">
          {/* Instructions */}
          <div className="text-xs text-text-muted leading-relaxed">
            Alpaca Markets provides free historical NQ futures data going back years.
            Create a free paper-trading account, generate API keys, and paste them below.
            <a
              href="https://alpaca.markets"
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-accent hover:underline ml-1"
            >
              alpaca.markets <ExternalLink size={10} />
            </a>
          </div>

          {status?.configured ? (
            <div className="flex items-center gap-3 bg-bull/10 border border-bull/30 rounded-lg px-3 py-2">
              <CheckCircle size={14} className="text-bull shrink-0" />
              <div className="flex-1">
                <div className="text-xs font-semibold text-bull">Alpaca connected</div>
                <div className="text-[10px] text-text-muted">Key: {status.api_key_preview}</div>
              </div>
              <button
                onClick={handleClear}
                className="text-xs text-bear hover:text-bear/80 flex items-center gap-1"
              >
                <Trash2 size={11} /> Remove
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-xs text-text-muted mb-1 block">API Key ID</label>
                <input
                  type="text"
                  value={apiKey}
                  onChange={e => setApiKey(e.target.value)}
                  placeholder="PKxxxxxxxxxxxxxx"
                  className="w-full bg-surface border border-border rounded-lg px-3 py-2 text-sm text-text-primary font-mono focus:border-accent focus:outline-none placeholder:text-text-muted/50"
                />
              </div>
              <div>
                <label className="text-xs text-text-muted mb-1 block">API Secret Key</label>
                <input
                  type="password"
                  value={apiSecret}
                  onChange={e => setApiSecret(e.target.value)}
                  placeholder="••••••••••••••••"
                  className="w-full bg-surface border border-border rounded-lg px-3 py-2 text-sm text-text-primary font-mono focus:border-accent focus:outline-none"
                />
              </div>
            </div>
          )}

          {!status?.configured && (
            <button
              onClick={handleSave}
              disabled={testing || !apiKey.trim() || !apiSecret.trim()}
              className="flex items-center gap-2 px-4 py-2 bg-accent hover:bg-accent-hover text-bg rounded-lg text-sm font-bold disabled:opacity-50 transition-all"
            >
              {testing ? <><Loader size={13} className="animate-spin" /> Testing...</> : 'Save & Test Connection'}
            </button>
          )}

          {/* Test result */}
          {result && (
            <div className={`flex items-start gap-2 rounded-lg px-3 py-2 text-xs border ${
              result.ok && result.futures
                ? 'bg-bull/10 border-bull/30 text-bull'
                : result.ok
                ? 'bg-warn/10 border-warn/30 text-warn'
                : 'bg-bear/10 border-bear/30 text-bear'
            }`}>
              {result.ok && result.futures
                ? <CheckCircle size={13} className="shrink-0 mt-0.5" />
                : result.ok
                ? <XCircle size={13} className="shrink-0 mt-0.5 text-warn" />
                : <XCircle size={13} className="shrink-0 mt-0.5" />
              }
              <span className="text-text-primary">{result.message}</span>
            </div>
          )}

          {/* Guide steps */}
          {!status?.configured && (
            <div className="text-[10px] text-text-muted space-y-0.5 border-t border-border pt-3">
              <div className="font-semibold text-text-secondary mb-1">How to get free API keys:</div>
              <div>1. Go to <span className="text-accent">alpaca.markets</span> → Sign up (free, no credit card)</div>
              <div>2. Switch to <span className="font-semibold">Paper Trading</span> account</div>
              <div>3. Click your profile → <span className="font-semibold">API Keys</span> → Generate new key</div>
              <div>4. Copy the Key ID and Secret Key and paste above</div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
