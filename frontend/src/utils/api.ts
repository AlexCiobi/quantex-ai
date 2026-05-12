import axios from 'axios'

const PROD_API_URL = 'https://quantexai-api.onrender.com'

const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || (import.meta.env.PROD ? PROD_API_URL : 'http://localhost:8000'),
  timeout: 30000,
})

export default api

// ── Market ────────────────────────────────────────────────────────────────────
export const getCandles = (symbol = 'NQ1!', timeframe = '5m', nBars = 500) =>
  api.get('/api/market/candles', { params: { symbol, timeframe, n_bars: nBars } })

export const getCurrentPrice = () => api.get('/api/market/price')
export const getCurrentSession = () => api.get('/api/market/session')

// ── Live ──────────────────────────────────────────────────────────────────────
export const startLiveAnalysis = () => api.post('/api/live/start')
export const stopLiveAnalysis  = () => api.post('/api/live/stop')
export const getLiveState      = () => api.get('/api/live/state')
export const getLiveSignals    = (limit = 20) => api.get('/api/live/signals', { params: { limit } })

// ── News ──────────────────────────────────────────────────────────────────────
export const getNewsHeadlines    = (limit = 20) => api.get('/api/news/headlines', { params: { limit } })
export const getEconomicCalendar = () => api.get('/api/news/calendar')

// ── Backtest — SMC (original) ─────────────────────────────────────────────────
export const runBacktest         = (params: object) => api.post('/api/backtest/run', params)
export const getBacktestProgress = (runId: string)  => api.get(`/api/backtest/progress/${runId}`)
export const getBacktestResult   = (runId: string)  => api.get(`/api/backtest/result/${runId}`)

// ── Backtest — strategy-specific ──────────────────────────────────────────────
export const runContinuationBacktest = (params: object) => api.post('/api/backtest/continuation/run', params)
export const runBreakoutBacktest     = (params: object) => api.post('/api/backtest/breakout/run', params)
export const runSupplyDemandBacktest = (params: object) => api.post('/api/backtest/supply-demand/run', params)
export const runNewsBacktest         = (params: object) => api.post('/api/backtest/news/run', params)

// ── Backtest — DB history ────────────────────────────────────────────────────
export const listBacktestRuns = (params?: {
  strategy?: string
  symbol?: string
  limit?: number
}) => api.get('/api/backtest/runs', { params })

export const getBacktestRunFromDB = (runId: string) => api.get(`/api/backtest/runs/${runId}`)

// ── Signals DB ────────────────────────────────────────────────────────────────
export const listSignalsFromDB = (params?: {
  strategy?: string
  symbol?: string
  source?: string
  backtest_run_id?: string
  limit?: number
}) => api.get('/api/backtest/signals', { params })

// Legacy endpoint — kept for backward compatibility
export const getSignalHistory = (limit = 50, _offset = 0) =>
  api.get('/api/backtest/signals', { params: { limit } })

// ── CSV upload ────────────────────────────────────────────────────────────────
export const uploadCsv = (file: File, role: 'ltf' | 'htf') => {
  const fd = new FormData()
  fd.append('file', file)
  return api.post('/api/backtest/upload-csv', fd, { params: { role } })
}
export const clearCsv    = (role: 'ltf' | 'htf') => api.delete('/api/backtest/upload-csv', { params: { role } })
export const getCsvStatus = () => api.get('/api/backtest/csv-status')

// ── IBKR ──────────────────────────────────────────────────────────────────────
export const getIBKRStatus  = () => api.get('/api/ibkr/status')
export const connectIBKR    = (params?: object) => api.post('/api/ibkr/connect', null, { params })
export const disconnectIBKR = () => api.post('/api/ibkr/disconnect')
export const getIBKRPositions = () => api.get('/api/ibkr/positions')
export const getIBKROrders    = () => api.get('/api/ibkr/orders')
export const placeOrder       = (signalId: string) => api.post('/api/ibkr/order/place', null, { params: { signal_id: signalId } })
export const closePosition    = () => api.post('/api/ibkr/position/close')

// ── Settings ──────────────────────────────────────────────────────────────────
export const getSettings    = () => api.get('/api/settings')
export const updateSettings = (data: object) => api.put('/api/settings', data)

// ── Alpaca ────────────────────────────────────────────────────────────────────
export const getAlpacaSettings   = () => api.get('/api/settings/alpaca')
export const saveAlpacaSettings  = (data: object) => api.post('/api/settings/alpaca', data)
export const clearAlpacaSettings = () => api.delete('/api/settings/alpaca')

// ── TradingView ───────────────────────────────────────────────────────────────
export const getTVSettings   = () => api.get('/api/settings/tradingview')
export const saveTVSettings  = (data: object) => api.post('/api/settings/tradingview', data)
export const clearTVSettings = () => api.delete('/api/settings/tradingview')
