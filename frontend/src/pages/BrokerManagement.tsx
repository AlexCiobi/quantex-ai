/**
 * Page 5 — Broker Management (/brokers)
 *
 * Layout:
 *   Top  : broker status cards (IBKR, Alpaca, MT5 coming soon)
 *   Body : IBKR detail panel + positions table + Alpaca config
 */

import { useEffect, useState } from 'react'
import { Wifi, WifiOff, TrendingUp, TrendingDown, X, RefreshCw, Building2 } from 'lucide-react'
import clsx from 'clsx'
import IBKRPanel from '../components/IBKRPanel'
import AlpacaConfig from '../components/AlpacaConfig'
import { useAppStore } from '../store/appStore'
import { getIBKRStatus, getIBKRPositions, getIBKROrders, connectIBKR, disconnectIBKR, closePosition, placeOrder } from '../utils/api'
import { formatPrice, formatUSD, formatDatetime } from '../utils/format'

// ── Broker status card ────────────────────────────────────────────────────────

interface StatusCardProps {
  name: string
  connected: boolean
  badge?: string
  badgeColor?: string
  subtitle?: string
  onConnect?: () => void
  onDisconnect?: () => void
  connecting?: boolean
  children?: React.ReactNode
}

function BrokerStatusCard({ name, connected, badge, badgeColor, subtitle, onConnect, onDisconnect, connecting, children }: StatusCardProps) {
  return (
    <div className={clsx(
      'bg-surface rounded-xl border p-4 flex flex-col gap-3',
      connected ? 'border-bull/30' : 'border-border',
    )}>
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          {connected
            ? <Wifi size={16} className="text-bull" />
            : <WifiOff size={16} className="text-text-muted" />
          }
          <span className="text-sm font-semibold text-text-primary">{name}</span>
          {badge && (
            <span
              className="text-[10px] font-bold px-2 py-0.5 rounded-full"
              style={badgeColor ? { backgroundColor: `${badgeColor}33`, color: badgeColor } : undefined}
            >
              {badge}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          {connected && onDisconnect && (
            <button onClick={onDisconnect} className="text-xs text-bear hover:text-bear/80 transition-colors">
              Disconnect
            </button>
          )}
          {!connected && onConnect && (
            <button
              onClick={onConnect}
              disabled={connecting}
              className="text-xs px-3 py-1.5 bg-accent hover:bg-accent-hover text-bg rounded-lg transition-all disabled:opacity-60 font-bold"
            >
              {connecting ? 'Connecting…' : 'Connect'}
            </button>
          )}
        </div>
      </div>
      {subtitle && <div className="text-[11px] text-text-muted">{subtitle}</div>}
      {children}
    </div>
  )
}

// ── Order row ─────────────────────────────────────────────────────────────────

interface IBKROrder {
  order_id: number
  symbol: string
  action: string
  quantity: number
  order_type: string
  status: string
  limit_price?: number
  aux_price?: number
}

// ── Main component ────────────────────────────────────────────────────────────

export default function BrokerManagement() {
  const { ibkrStatus, ibkrPositions, accountPnl, setIBKRStatus, setIBKRPositions, setAccountPnl } = useAppStore()
  const [connecting, setConnecting] = useState(false)
  const [orders, setOrders] = useState<IBKROrder[]>([])
  const [ordersLoading, setOrdersLoading] = useState(false)
  const [closing, setClosing] = useState<string | null>(null)

  const loadPositionsAndOrders = async () => {
    if (!ibkrStatus.connected) return
    try {
      const [posRes, ordRes] = await Promise.all([getIBKRPositions(), getIBKROrders()])
      setIBKRPositions(posRes.data.positions || [])
      setAccountPnl(posRes.data.account_pnl || {})
      setOrders(ordRes.data.orders || [])
    } catch {}
  }

  useEffect(() => {
    loadPositionsAndOrders()
    const id = setInterval(loadPositionsAndOrders, 5000)
    return () => clearInterval(id)
  }, [ibkrStatus.connected])

  const handleConnect = async () => {
    setConnecting(true)
    try {
      const r = await connectIBKR()
      setIBKRStatus(r.data)
    } catch {}
    setConnecting(false)
  }

  const handleDisconnect = async () => {
    try {
      const r = await disconnectIBKR()
      setIBKRStatus(r.data)
      setIBKRPositions([])
      setOrders([])
    } catch {}
  }

  const handleCloseAll = async () => {
    setClosing('all')
    try { await closePosition() } catch {}
    setClosing(null)
    loadPositionsAndOrders()
  }

  const totalUnrealized = ibkrPositions.reduce((sum, p) => sum + (p.unrealized_pnl_usd || 0), 0)
  const netLiq = accountPnl.NetLiquidation
  const availFunds = accountPnl.AvailableFunds

  return (
    <div className="p-3 md:p-4 h-full overflow-y-auto space-y-3 md:space-y-4 max-w-5xl">
      <div className="text-sm font-semibold text-text-primary">Broker Management</div>

      {/* Broker cards row */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 md:gap-4">
        {/* IBKR */}
        <BrokerStatusCard
          name="Interactive Brokers"
          connected={ibkrStatus.connected}
          badge={ibkrStatus.connected ? (ibkrStatus.paper_mode ? 'PAPER' : 'LIVE') : undefined}
          badgeColor={ibkrStatus.paper_mode ? '#f59e0b' : '#ef4444'}
          subtitle={ibkrStatus.connected
            ? `${ibkrStatus.host}:${ibkrStatus.port} · ${ibkrPositions.length} position${ibkrPositions.length !== 1 ? 's' : ''}`
            : `TWS/Gateway at ${ibkrStatus.host}:${ibkrStatus.port}`}
          onConnect={handleConnect}
          onDisconnect={handleDisconnect}
          connecting={connecting}
        >
          {ibkrStatus.connected && (
            <div className="grid grid-cols-3 gap-2 text-center">
              <div className="bg-surface-2 rounded-lg p-2">
                <div className="text-[10px] text-text-muted mb-0.5">Net Liq</div>
                <div className="text-xs font-mono text-text-primary">{netLiq ? formatUSD(netLiq) : '—'}</div>
              </div>
              <div className="bg-surface-2 rounded-lg p-2">
                <div className="text-[10px] text-text-muted mb-0.5">Available</div>
                <div className="text-xs font-mono text-text-primary">{availFunds ? formatUSD(availFunds) : '—'}</div>
              </div>
              <div className="bg-surface-2 rounded-lg p-2">
                <div className="text-[10px] text-text-muted mb-0.5">Unrealized</div>
                <div className={clsx('text-xs font-mono font-semibold',
                  totalUnrealized > 0 ? 'text-bull' : totalUnrealized < 0 ? 'text-bear' : 'text-text-primary'
                )}>
                  {totalUnrealized !== 0 ? formatUSD(totalUnrealized) : '—'}
                </div>
              </div>
            </div>
          )}
        </BrokerStatusCard>

        {/* Alpaca placeholder */}
        <BrokerStatusCard
          name="Alpaca Markets"
          connected={false}
          subtitle="Data-only — historical bars for backtesting"
        />

        {/* MT5 coming soon */}
        <div className="bg-surface rounded-xl border border-border p-4 opacity-40">
          <div className="flex items-center gap-2 mb-2">
            <Building2 size={16} className="text-text-muted" />
            <span className="text-sm font-semibold text-text-primary">MT5</span>
            <span className="text-[10px] bg-surface-2 text-text-muted px-2 py-0.5 rounded-full">Coming soon</span>
          </div>
          <div className="text-[11px] text-text-muted">MetaTrader 5 bridge integration</div>
        </div>
      </div>

      {/* IBKR positions */}
      {ibkrStatus.connected && (
        <div className="bg-surface rounded-xl border border-border overflow-hidden">
          <div className="flex items-center justify-between px-4 py-3 border-b border-border">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold text-text-primary">Open Positions</span>
              <span className="text-[10px] text-text-muted bg-surface-2 px-2 py-0.5 rounded-full">
                {ibkrPositions.length}
              </span>
            </div>
            <div className="flex items-center gap-3">
              <button onClick={loadPositionsAndOrders} className="text-xs text-text-muted hover:text-text-secondary flex items-center gap-1">
                <RefreshCw size={11} /> Refresh
              </button>
              {ibkrPositions.length > 0 && (
                <button
                  onClick={handleCloseAll}
                  disabled={closing === 'all'}
                  className="flex items-center gap-1.5 text-xs px-3 py-1.5 bg-bear/10 hover:bg-bear/20 text-bear border border-bear/30 rounded-lg font-semibold transition-colors"
                >
                  <X size={11} />
                  {closing === 'all' ? 'Closing…' : 'Close All'}
                </button>
              )}
            </div>
          </div>

          {ibkrPositions.length === 0 ? (
            <div className="text-center py-8 text-text-muted text-sm">No open positions</div>
          ) : (
            <div className="overflow-x-auto">
            <table className="w-full text-xs" style={{ minWidth: '600px' }}>
              <thead>
                <tr className="border-b border-border bg-surface-2">
                  {['Symbol', 'Direction', 'Qty', 'Avg Cost', 'Market Price', 'Market Value', 'Unrealized P&L'].map(h => (
                    <th key={h} className="px-4 py-2.5 text-left text-text-muted font-medium whitespace-nowrap">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {ibkrPositions.map((pos, i) => (
                  <tr key={i} className="border-b border-border/40 hover:bg-surface-2 transition-colors">
                    <td className="px-4 py-3 font-mono font-semibold text-text-primary">{pos.symbol}</td>
                    <td className="px-4 py-3">
                      <span className={clsx('flex items-center gap-1 font-semibold w-fit', pos.direction === 'LONG' ? 'text-bull' : 'text-bear')}>
                        {pos.direction === 'LONG' ? <TrendingUp size={11} /> : <TrendingDown size={11} />}
                        {pos.direction}
                      </span>
                    </td>
                    <td className="px-4 py-3 font-mono text-text-secondary">{Math.abs(pos.quantity)}</td>
                    <td className="px-4 py-3 font-mono text-text-secondary">{formatPrice(pos.avg_cost)}</td>
                    <td className="px-4 py-3 font-mono text-text-secondary">{pos.market_price ? formatPrice(pos.market_price) : '—'}</td>
                    <td className="px-4 py-3 font-mono text-text-secondary">{pos.market_value ? formatUSD(pos.market_value) : '—'}</td>
                    <td className="px-4 py-3">
                      {pos.unrealized_pnl_usd != null ? (
                        <span className={clsx('font-mono font-semibold', pos.unrealized_pnl_usd >= 0 ? 'text-bull' : 'text-bear')}>
                          {pos.unrealized_pnl_usd >= 0 ? '+' : ''}{formatUSD(pos.unrealized_pnl_usd)}
                        </span>
                      ) : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          )}
        </div>
      )}

      {/* IBKR orders */}
      {ibkrStatus.connected && orders.length > 0 && (
        <div className="bg-surface rounded-xl border border-border overflow-hidden">
          <div className="px-4 py-3 border-b border-border">
            <span className="text-sm font-semibold text-text-primary">
              Pending Orders <span className="text-text-muted font-normal">({orders.length})</span>
            </span>
          </div>
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-border">
                {['Order ID', 'Symbol', 'Action', 'Qty', 'Type', 'Limit', 'Status'].map(h => (
                  <th key={h} className="px-4 py-2.5 text-left text-text-muted font-medium">{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {orders.map(o => (
                <tr key={o.order_id} className="border-b border-border/40 hover:bg-surface-2 transition-colors">
                  <td className="px-4 py-2.5 font-mono text-text-muted">{o.order_id}</td>
                  <td className="px-4 py-2.5 font-mono font-semibold text-text-primary">{o.symbol}</td>
                  <td className={clsx('px-4 py-2.5 font-semibold', o.action === 'BUY' ? 'text-bull' : 'text-bear')}>{o.action}</td>
                  <td className="px-4 py-2.5 font-mono text-text-secondary">{o.quantity}</td>
                  <td className="px-4 py-2.5 text-text-muted">{o.order_type}</td>
                  <td className="px-4 py-2.5 font-mono text-text-secondary">{o.limit_price ? formatPrice(o.limit_price) : '—'}</td>
                  <td className="px-4 py-2.5">
                    <span className={clsx('text-[10px] px-2 py-0.5 rounded-full font-semibold uppercase',
                      o.status === 'Submitted' ? 'bg-accent/20 text-accent' :
                      o.status === 'Filled' ? 'bg-bull/20 text-bull' :
                      o.status === 'Cancelled' ? 'bg-surface-3 text-text-muted' :
                      'bg-warn/20 text-warn'
                    )}>
                      {o.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* Alpaca config */}
      <AlpacaConfig />
    </div>
  )
}
