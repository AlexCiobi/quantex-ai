import clsx from 'clsx'
import type { BacktestMetrics } from '../types'
import { formatUSD, formatPct, formatPoints } from '../utils/format'

interface MetricBoxProps {
  label: string
  value: string | number
  sub?: string
  color?: string
}

function MetricBox({ label, value, sub, color }: MetricBoxProps) {
  return (
    <div
      className="rounded-xl p-3 md:p-4 transition-all duration-200 cursor-default"
      style={{
        background: 'rgba(13,8,33,0.75)',
        backdropFilter: 'blur(8px)',
        border: '1px solid rgba(167,139,250,0.12)',
        boxShadow: '0 4px 24px rgba(0,0,0,0.3)',
      }}
      onMouseEnter={e => {
        (e.currentTarget as HTMLElement).style.borderColor = 'rgba(167,139,250,0.3)'
        ;(e.currentTarget as HTMLElement).style.boxShadow = '0 0 16px rgba(167,139,250,0.1), 0 4px 24px rgba(0,0,0,0.3)'
      }}
      onMouseLeave={e => {
        (e.currentTarget as HTMLElement).style.borderColor = 'rgba(167,139,250,0.12)'
        ;(e.currentTarget as HTMLElement).style.boxShadow = '0 4px 24px rgba(0,0,0,0.3)'
      }}
    >
      <div className="text-[10px] md:text-[11px] uppercase tracking-[0.08em] mb-1.5 md:mb-2" style={{ color: '#6b7280' }}>{label}</div>
      <div className={clsx('font-mono font-bold leading-none text-[20px] md:text-metric', color || 'text-text-primary')}>{value}</div>
      {sub && <div className="text-[10px] md:text-[11px] mt-1 md:mt-1.5" style={{ color: '#6b7280' }}>{sub}</div>}
    </div>
  )
}

interface BacktestDashboardProps {
  metrics: BacktestMetrics
}

export default function BacktestDashboard({ metrics }: BacktestDashboardProps) {
  const winRateColor = metrics.win_rate >= 55 ? 'text-bull' : metrics.win_rate >= 45 ? 'text-warn' : 'text-bear'
  const pfColor = metrics.profit_factor >= 1.5 ? 'text-bull' : metrics.profit_factor >= 1.0 ? 'text-warn' : 'text-bear'
  const pnlColor = metrics.total_pnl_usd >= 0 ? 'text-bull' : 'text-bear'

  return (
    <div className="space-y-3">
      {metrics.account_blown && (
        <div className="flex items-center gap-3 bg-bear/[0.08] border border-bear/20 rounded-lg px-4 py-3">
          <div className="w-2 h-2 rounded-full bg-bear shrink-0" />
          <div>
            <div className="text-bear font-semibold text-[12px] uppercase tracking-wide">Account Blown</div>
            <div className="text-bear/60 text-[11px] mt-0.5">
              Equity reached $0. Backtest stopped early.
              {metrics.account_blown_at && (
                <> Blown at: {new Date(metrics.account_blown_at).toLocaleString()}</>
              )}
            </div>
          </div>
        </div>
      )}
    <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-2 md:gap-3">
      <MetricBox label="Total Trades" value={metrics.total_trades} sub={`${metrics.wins}W / ${metrics.losses}L / ${metrics.breakevens}BE · ${metrics.total_signals ?? '?'} signals`} />
      <MetricBox label="Win Rate" value={`${metrics.win_rate}%`} color={winRateColor} />
      <MetricBox label="Profit Factor" value={metrics.profit_factor >= 999 ? '∞' : metrics.profit_factor.toFixed(2)} color={pfColor} />
      <MetricBox label="Avg RR" value={`${metrics.avg_rr_achieved.toFixed(2)}R`} />

      <MetricBox
        label="Total P&L"
        value={metrics.total_pnl_usd >= 0 ? `+${formatUSD(metrics.total_pnl_usd)}` : formatUSD(metrics.total_pnl_usd)}
        sub={`${metrics.total_pnl_points >= 0 ? '+' : ''}${metrics.total_pnl_points.toFixed(1)} pts`}
        color={pnlColor}
      />
      <MetricBox label="Max Drawdown" value={`${metrics.max_drawdown_pct.toFixed(1)}%`} sub={`${metrics.max_drawdown_points.toFixed(0)} pts max`} color="text-bear" />
      <MetricBox label="Max Consec. Losses" value={metrics.max_consecutive_losses} color={metrics.max_consecutive_losses >= 5 ? 'text-bear' : 'text-text-primary'} />
      <MetricBox label="Sharpe Ratio" value={metrics.sharpe_ratio.toFixed(3)} color={metrics.sharpe_ratio >= 1 ? 'text-bull' : metrics.sharpe_ratio >= 0 ? 'text-warn' : 'text-bear'} />

      <MetricBox label="Gross Profit" value={`+${formatUSD(metrics.gross_profit_usd)}`} color="text-bull" />
      <MetricBox label="Gross Loss" value={`-${formatUSD(metrics.gross_loss_usd)}`} color="text-bear" />
      <MetricBox label="Best Session" value={metrics.best_session || '—'} color="text-text-secondary" />
      <MetricBox label="Best Day" value={metrics.best_day_of_week || '—'} color="text-text-secondary" />
    </div>
    </div>
  )
}
