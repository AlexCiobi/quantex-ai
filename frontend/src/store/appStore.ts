import { create } from 'zustand'
import type {
  TradeSignal, IBKRStatus, IBKRPosition, NewsHeadline,
  EconomicEvent, SetupState, BacktestResult, StrategyOrAll,
} from '../types'

const LS_STRATEGY_KEY = 'smartflow:selectedStrategy'

function loadStrategy(): StrategyOrAll {
  try {
    const v = localStorage.getItem(LS_STRATEGY_KEY)
    if (v && ['ALL', 'SMC', 'CONTINUATION', 'BREAKOUT', 'SUPPLY_DEMAND', 'NEWS'].includes(v)) {
      return v as StrategyOrAll
    }
  } catch {}
  return 'ALL'
}

interface AppState {
  // Market
  currentPrice: number | null
  priceChange: number | null
  priceChangePct: number | null
  session: string
  sessionPriority: string
  lastPriceUpdate: string | null

  // Live analysis
  setupState: SetupState
  activeSignal: TradeSignal | null
  wsConnected: boolean

  // IBKR
  ibkrStatus: IBKRStatus
  ibkrPositions: IBKRPosition[]
  accountPnl: Record<string, number>

  // News
  headlines: NewsHeadline[]
  economicEvents: EconomicEvent[]
  minutesToNextNews: number | null

  // Backtest
  backtestRunId: string | null
  backtestProgress: number
  backtestMessage: string
  backtestResult: BacktestResult | null
  backtestRunning: boolean

  // Strategy selection (persisted to localStorage)
  selectedStrategy: StrategyOrAll

  // Settings
  settings: Record<string, any>

  // Actions
  setPrice: (price: number, change: number, changePct: number, ts: string) => void
  setSession: (session: string, priority: string) => void
  setSetupState: (state: SetupState) => void
  setActiveSignal: (signal: TradeSignal | null) => void
  setWsConnected: (connected: boolean) => void
  setIBKRStatus: (status: IBKRStatus) => void
  setIBKRPositions: (positions: IBKRPosition[]) => void
  setAccountPnl: (pnl: Record<string, number>) => void
  setHeadlines: (headlines: NewsHeadline[]) => void
  setEconomicEvents: (events: EconomicEvent[], minutesToNext: number | null) => void
  setBacktestRunId: (id: string | null) => void
  setBacktestProgress: (progress: number, message: string) => void
  setBacktestResult: (result: BacktestResult | null) => void
  setBacktestRunning: (running: boolean) => void
  setSelectedStrategy: (strategy: StrategyOrAll) => void
  setSettings: (settings: Record<string, any>) => void
}

export const useAppStore = create<AppState>((set) => ({
  currentPrice: null,
  priceChange: null,
  priceChangePct: null,
  session: 'UNKNOWN',
  sessionPriority: 'LOW',
  lastPriceUpdate: null,
  setupState: 'WAITING_FOR_SWEEP',
  activeSignal: null,
  wsConnected: false,
  ibkrStatus: { connected: false, paper_mode: true, host: '127.0.0.1', port: 7497 },
  ibkrPositions: [],
  accountPnl: {},
  headlines: [],
  economicEvents: [],
  minutesToNextNews: null,
  backtestRunId: null,
  backtestProgress: 0,
  backtestMessage: '',
  backtestResult: null,
  backtestRunning: false,
  selectedStrategy: loadStrategy(),
  settings: {},

  setPrice: (price, change, changePct, ts) =>
    set({ currentPrice: price, priceChange: change, priceChangePct: changePct, lastPriceUpdate: ts }),
  setSession: (session, priority) => set({ session, sessionPriority: priority }),
  setSetupState: (state) => set({ setupState: state }),
  setActiveSignal: (signal) => set({ activeSignal: signal }),
  setWsConnected: (connected) => set({ wsConnected: connected }),
  setIBKRStatus: (status) => set({ ibkrStatus: status }),
  setIBKRPositions: (positions) => set({ ibkrPositions: positions }),
  setAccountPnl: (pnl) => set({ accountPnl: pnl }),
  setHeadlines: (headlines) => set({ headlines }),
  setEconomicEvents: (events, minutesToNext) => set({ economicEvents: events, minutesToNextNews: minutesToNext }),
  setBacktestRunId: (id) => set({ backtestRunId: id }),
  setBacktestProgress: (progress, message) => set({ backtestProgress: progress, backtestMessage: message }),
  setBacktestResult: (result) => set({ backtestResult: result }),
  setBacktestRunning: (running) => set({ backtestRunning: running }),
  setSelectedStrategy: (strategy) => {
    try { localStorage.setItem(LS_STRATEGY_KEY, strategy) } catch {}
    set({ selectedStrategy: strategy })
  },
  setSettings: (settings) => set({ settings }),
}))
