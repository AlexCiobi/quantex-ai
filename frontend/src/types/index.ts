// ── Core Types ────────────────────────────────────────────────────────────────

export interface Candle {
  time: number
  open: number
  high: number
  low: number
  close: number
  volume: number
}

export type BiasDirection = 'BULLISH' | 'BEARISH' | 'NEUTRAL'
export type SignalDirection = 'LONG' | 'SHORT'
export type SetupState =
  | 'WAITING_FOR_SWEEP'
  | 'SWEEP_DETECTED'
  | 'MSS_CONFIRMED'
  | 'BOS_CONFIRMED'
  | 'WAITING_FOR_ENTRY'
  | 'SIGNAL_ACTIVE'
  | 'TRADE_OPEN'
  | 'TRADE_CLOSED'

export type FinalDecision =
  | 'ENTER'
  | 'ENTER WITH CAUTION'
  | 'HOLD — NEWS RISK'
  | 'WAIT'
  | 'INVALID'
  | 'DO NOT ENTER — NEWS IMMINENT 🔴'

// ── Strategy System ───────────────────────────────────────────────────────────

export type Strategy = 'SMC' | 'CONTINUATION' | 'BREAKOUT' | 'SUPPLY_DEMAND' | 'NEWS'
export type StrategyOrAll = Strategy | 'ALL'

/** Brand identity colors for each strategy, used consistently everywhere. */
export const STRATEGY_META: Record<Strategy, {
  label: string
  shortLabel: string
  /** Dark base color for bg/border (hex) */
  color: string
  /** Bright variant for text/active state on dark bg (hex) */
  activeColor: string
}> = {
  SMC:           { label: 'SMC',          shortLabel: 'SMC',    color: '#185FA5', activeColor: '#60a5fa' },
  CONTINUATION:  { label: 'Continuation', shortLabel: 'Cont.',  color: '#3B6D11', activeColor: '#4ade80' },
  BREAKOUT:      { label: 'Breakout',     shortLabel: 'Break.', color: '#854F0B', activeColor: '#fbbf24' },
  SUPPLY_DEMAND: { label: 'S&D Zones',    shortLabel: 'S&D',    color: '#534AB7', activeColor: '#a78bfa' },
  NEWS:          { label: 'News',         shortLabel: 'News',   color: '#0e5a7a', activeColor: '#38bdf8' },
}

export const ALL_STRATEGIES: Strategy[] = ['SMC', 'CONTINUATION', 'BREAKOUT', 'SUPPLY_DEMAND', 'NEWS']

// ── SMC Types ─────────────────────────────────────────────────────────────────

export interface LiquiditySweep {
  sweep_type: 'SSL_SWEEP' | 'BSL_SWEEP'
  swept_level: number
  swept_level_type: string
  sweep_candle_time: string
  extreme_price: number
}

export interface MSS {
  direction: string
  mss_candle_time: string
  mss_level: number
  mss_candle_close: number
}

export interface BOS {
  direction: string
  bos_candle_time: string
  bos_level: number
  bos_candle_close: number
}

export interface FVG {
  fvg_type: 'BULLISH' | 'BEARISH'
  fvg_high: number
  fvg_low: number
  fvg_midpoint: number
  formation_time: string
  status: 'OPEN' | 'MITIGATED' | 'CLOSED'
  is_active: boolean
}

export interface OrderBlock {
  ob_type: 'BULLISH' | 'BEARISH'
  ob_high: number
  ob_low: number
  ob_50pct: number
  formation_time: string
  status: 'INTACT' | 'TESTED' | 'BROKEN'
  is_active: boolean
  refined_high?: number
  refined_low?: number
}

export interface PremiumDiscount {
  range_high: number
  range_low: number
  equilibrium: number
  current_price: number
  current_zone: 'DISCOUNT' | 'PREMIUM' | 'EQUILIBRIUM'
  is_active: boolean
}

export interface HTFPOIAlignment {
  htf_poi_type: string
  htf_poi_high: number
  htf_poi_low: number
  alignment_percentage: number
  is_active: boolean
}

// ── Signal ────────────────────────────────────────────────────────────────────

export interface TradeSignal {
  signal_id: string
  signal_timestamp: string
  strategy?: string
  direction: SignalDirection
  state: SetupState
  entry_price: number
  stop_loss: number
  take_profit_1: number
  take_profit_2?: number
  rr_ratio: number
  contracts: number
  risk_amount_usd: number
  htf_bias: Record<string, any>
  sweep: LiquiditySweep
  mss: MSS
  bos: BOS
  fvg?: FVG
  order_block?: OrderBlock
  premium_discount?: PremiumDiscount
  htf_poi?: HTFPOIAlignment
  active_confluences: string[]
  confluence_count: number
  signal_quality_score: number
  session: string
  session_priority: string
  technical_score?: number
  technical_validation?: string
  technical_recommendation?: string
  technical_reasoning?: string
  news_sentiment?: string
  news_risk_level?: string
  news_recommendation?: string
  news_summary?: string
  high_impact_news?: any[]
  final_decision?: FinalDecision
  expired: boolean
  expiry_reason?: string
}

/** Signal stored in PostgreSQL — from live or backtest runs. */
export interface StoredSignal {
  id: string
  timestamp: string
  strategy: string
  symbol: string
  timeframe: string
  direction: 'LONG' | 'SHORT'
  entry_price: number
  stop_loss: number
  take_profit_1: number
  take_profit_2?: number
  confluence_score: number
  confluence_details: string[]
  ai_analysis?: string
  risk_reward: number
  status: string          // active | triggered | tp1_hit | tp2_hit | sl_hit | invalidated | expired
  source: 'live' | 'backtest'
  backtest_run_id?: string
  closed_at?: string
  closed_price?: number
  pnl?: number
  created_at: string
}

// ── Backtest ──────────────────────────────────────────────────────────────────

export interface BacktestMetrics {
  total_signals: number
  total_trades: number
  wins: number
  losses: number
  breakevens: number
  win_rate: number
  avg_rr_achieved: number
  profit_factor: number
  max_consecutive_losses: number
  max_drawdown_pct: number
  max_drawdown_points: number
  sharpe_ratio: number
  total_pnl_points: number
  total_pnl_usd: number
  gross_profit_usd: number
  gross_loss_usd: number
  best_session: string | null
  best_day_of_week: string | null
  account_blown: boolean
  account_blown_at: string | null
}

export interface BacktestTrade {
  trade_id: string
  direction: string
  entry_price: number
  exit_price?: number
  stop_loss: number
  take_profit_1: number
  take_profit_2?: number
  planned_rr: number
  achieved_rr?: number
  contracts: number
  pnl_points?: number
  pnl_usd?: number
  result?: string
  entry_time: string
  exit_time?: string
  session: string
  confluences_used: string[]
}

export interface BacktestResult {
  run_id: string
  config: Record<string, any>
  metrics: BacktestMetrics
  equity_curve: Array<{ timestamp: string; equity: number }>
  trades: BacktestTrade[]
  signals_count: number
  started_at: string
  completed_at?: string
  duration_seconds?: number
}

/** Summary row from GET /api/backtest/runs (DB). */
export interface BacktestRunSummary {
  run_id: string
  strategy: string
  symbol: string
  timeframe: string
  start_date: string
  end_date: string
  total_trades: number | null
  win_rate: number | null
  profit_factor: number | null
  max_drawdown_pct: number | null
  total_pnl: number | null
  sharpe_ratio: number | null
  created_at: string
  notes: string | null
}

/** Full run from GET /api/backtest/runs/{run_id} (DB). */
export interface BacktestRunFull extends BacktestRunSummary {
  parameters: Record<string, any>
  avg_rr: number | null
  sortino_ratio: number | null
  calmar_ratio: number | null
  best_trade_pnl: number | null
  worst_trade_pnl: number | null
  avg_holding_time_hours: number | null
  monthly_breakdown: Record<string, { pnl: number; wins: number; losses: number }> | null
  equity_curve: Array<{ timestamp: string; equity: number }> | null
  max_drawdown_usd: number | null
}


// ── News ──────────────────────────────────────────────────────────────────────

export interface NewsHeadline {
  headline: string
  summary: string
  source: string
  url: string
  datetime?: number | string
  is_high_impact: boolean
}

export interface EconomicEvent {
  event: string
  time: string
  country: string
  impact: string
  actual?: string
  estimate?: string
  previous?: string
}

// ── Live Analysis (multi-strategy) ───────────────────────────────────────────

/** Signal emitted by /live/ws/{client_id} — unified format for all 5 strategies. */
export interface LiveSignal {
  id: string
  type: 'signal' | 'heartbeat' | 'connected' | 'error' | 'progress'
  step?: string
  strategy?: Strategy
  symbol?: string
  direction?: SignalDirection
  entry_price?: number
  stop_loss?: number
  take_profit_1?: number
  take_profit_2?: number
  risk_reward?: number
  timeframe?: string
  timestamp: string
  confidence?: number          // 0-1 (normalised)
  session?: string
  active_confluences?: string[]
  // heartbeat / connected / error extras
  strategies_checked?: string[]
  client_id?: string
  config?: Record<string, any>
  message?: string
}

export interface LiveConfig {
  symbol: string
  timeframe: string
  htf: string
  enabled_strategies: Strategy[]
  risk_pct: number
  session_filter: string[]
  min_rr: number
  min_confidence: number
  poll_interval: number
}

// ── WebSocket Events ──────────────────────────────────────────────────────────

export type WSEventType =
  | 'INIT'
  | 'PRICE_UPDATE'
  | 'SETUP_UPDATE'
  | 'NEW_SIGNAL'
  | 'SIGNAL_EXPIRED'
  | 'ORDER_PLACED'
  | 'POSITION_CLOSED'
  | 'BACKTEST_PROGRESS'
  | 'BACKTEST_COMPLETE'
  | 'BACKTEST_ERROR'
  | 'ERROR'

export interface WSMessage {
  type: WSEventType
  data: any
  timestamp: string
}
