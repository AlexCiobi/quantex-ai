import { useState, useRef, useEffect } from 'react'
import { Upload, FileText, X, CheckCircle, AlertTriangle, ChevronDown, ChevronUp } from 'lucide-react'
import axios from 'axios'

interface CsvInfo {
  rows: number
  from: string
  to: string
  span_days: number
}

function FileDropZone({
  label,
  role,
  info,
  onUploaded,
  onCleared,
}: {
  label: string
  role: 'ltf' | 'htf'
  info: CsvInfo | null
  onUploaded: (info: CsvInfo) => void
  onCleared: () => void
}) {
  const [dragging, setDragging] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)

  const upload = async (file: File) => {
    setLoading(true)
    setError(null)
    const form = new FormData()
    form.append('file', file)
    try {
      const r = await axios.post(`/api/backtest/upload-csv?role=${role}`, form, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      onUploaded(r.data)
    } catch (e: any) {
      setError(e?.response?.data?.detail || 'Upload failed')
    } finally {
      setLoading(false)
    }
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setDragging(false)
    const file = e.dataTransfer.files[0]
    if (file) upload(file)
  }

  const handleClear = async () => {
    await axios.delete(`/api/backtest/upload-csv?role=${role}`).catch(() => {})
    onCleared()
    setError(null)
  }

  if (info) {
    return (
      <div className="flex items-center gap-3 border border-bull/20 rounded-lg px-3 py-2">
        <CheckCircle size={12} className="text-bull shrink-0" />
        <div className="flex-1 min-w-0">
          <div className="text-[11px] font-medium text-bull">{label}</div>
          <div className="text-[10px] text-text-muted truncate font-mono">
            {info.rows.toLocaleString()} candles · {info.span_days}d
          </div>
        </div>
        <button onClick={handleClear} className="text-text-muted hover:text-bear transition-all duration-150">
          <X size={11} />
        </button>
      </div>
    )
  }

  return (
    <div>
      <div className="text-[10px] text-text-muted uppercase tracking-[0.1em] mb-1.5">{label}</div>
      <div
        onClick={() => inputRef.current?.click()}
        onDragOver={e => { e.preventDefault(); setDragging(true) }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={`flex flex-col items-center justify-center gap-1.5 border border-dashed rounded-lg px-4 py-4 cursor-pointer transition-all duration-150 ${
          dragging ? 'border-accent bg-accent/[0.03]' : 'border-border hover:border-border-hover'
        }`}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".csv,.txt,.tsv"
          className="hidden"
          onChange={e => { const f = e.target.files?.[0]; if (f) upload(f) }}
        />
        {loading
          ? <div className="text-[11px] text-text-muted animate-pulse">Parsing...</div>
          : <>
              <Upload size={14} className="text-text-muted" />
              <div className="text-[10px] text-text-muted text-center">
                Drop CSV or click to browse
              </div>
            </>
        }
      </div>
      {error && (
        <div className="mt-1 flex items-start gap-1 text-[10px] text-bear">
          <AlertTriangle size={9} className="shrink-0 mt-0.5" />
          {error}
        </div>
      )}
    </div>
  )
}

export default function CsvUpload() {
  const [open, setOpen] = useState(false)
  const [ltfInfo, setLtfInfo] = useState<CsvInfo | null>(null)
  const [htfInfo, setHtfInfo] = useState<CsvInfo | null>(null)

  useEffect(() => {
    axios.get('/api/backtest/csv-status').then(r => {
      if (r.data.ltf) setLtfInfo(r.data.ltf)
      if (r.data.htf) setHtfInfo(r.data.htf)
    }).catch(() => {})
  }, [])

  return (
    <div className="bg-surface rounded-[10px] border border-[rgba(255,255,255,0.1)] hover:border-[rgba(255,255,255,0.2)] overflow-hidden transition-all duration-150">
      <button
        onClick={() => setOpen(o => !o)}
        className="w-full flex items-center justify-between px-4 py-2.5 hover:bg-[rgba(255,255,255,0.02)] transition-all duration-150"
      >
        <div className="flex items-center gap-3">
          <span className="text-[11px] font-medium text-text-secondary uppercase tracking-[0.1em]">Import CSV</span>
          {ltfInfo ? (
            <span className="flex items-center gap-1 text-[10px] text-bull">
              <CheckCircle size={10} /> {ltfInfo.span_days}d loaded
            </span>
          ) : (
            <span className="text-[10px] text-text-muted">Upload OHLCV — unlimited lookback</span>
          )}
        </div>
        {open ? <ChevronUp size={12} className="text-text-muted" /> : <ChevronDown size={12} className="text-text-muted" />}
      </button>

      {open && (
        <div className="px-4 pb-4 border-t border-border pt-3 space-y-3">
          <div className="border border-border rounded-lg p-3 text-[10px] text-text-muted space-y-1 leading-relaxed">
            <div className="font-medium text-text-secondary text-[11px] mb-1.5 flex items-center gap-1.5">
              <FileText size={11} /> Export from TradingView
            </div>
            <div>1. Load <span className="text-text-primary font-mono">NQ1!</span> chart at desired timeframe</div>
            <div>2. Scroll back to load history</div>
            <div>3. Right-click → <span className="text-text-primary">"Export chart data..."</span></div>
            <div>4. Upload the CSV below</div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <FileDropZone
              label="Entry TF (required)"
              role="ltf"
              info={ltfInfo}
              onUploaded={setLtfInfo}
              onCleared={() => setLtfInfo(null)}
            />
            <FileDropZone
              label="HTF daily (optional)"
              role="htf"
              info={htfInfo}
              onUploaded={setHtfInfo}
              onCleared={() => setHtfInfo(null)}
            />
          </div>

          <div className="text-[10px] text-text-muted">
            CSV takes priority over Yahoo Finance. Date pickers still filter the range.
          </div>
        </div>
      )}
    </div>
  )
}
