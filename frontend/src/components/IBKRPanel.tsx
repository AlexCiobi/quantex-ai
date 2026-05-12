import { useEffect, useState } from 'react'
import { X } from 'lucide-react'
import clsx from 'clsx'
import { useAppStore } from '../store/appStore'
import { connectIBKR, disconnectIBKR, getIBKRPositions, closePosition } from '../utils/api'
import { formatPrice, formatUSD } from '../utils/format'

export default function IBKRPanel() {
  const { ibkrStatus, ibkrPositions, accountPnl, setIBKRStatus, setIBKRPositions, setAccountPnl } = useAppStore()
  const [connecting, setConnecting] = useState(false)
  const [closing, setClosing] = useState(false)

  useEffect(() => {
    if (!ibkrStatus.connected) return
    const load = async () => {
      try {
        const res = await getIBKRPositions()
        setIBKRPositions(res.data.positions)
        setAccountPnl(res.data.account_pnl)
      } catch {}
    }
    load()
    const interval = setInterval(load, 5000)
    return () => clearInterval(interval)
  }, [ibkrStatus.connected])

  const handleConnect = async () => {
    setConnecting(true)
    try {
      const res = await connectIBKR()
      setIBKRStatus(res.data)
    } catch {}
    setConnecting(false)
  }

  const handleDisconnect = async () => {
    try {
      const res = await disconnectIBKR()
      setIBKRStatus(res.data)
      setIBKRPositions([])
    } catch {}
  }

  const handleClosePosition = async () => {
    setClosing(true)
    try {
      await closePosition()
    } catch {}
    setClosing(false)
  }

  const totalUnrealized = ibkrPositions.reduce((sum, p) => sum + (p.unrealized_pnl_usd || 0), 0)

  return (
    <div className="bg-surface rounded-xl border border-border p-3">
      {/* Header */}
      <div className="flex items-center justify-between mb-2.5">
        <div className="flex items-center gap-2">
          <span className={clsx(
            'w-[6px] h-[6px] rounded-full',
            ibkrStatus.connected ? 'bg-bull' : 'bg-text-muted',
          )} />
          <span className="text-[10px] text-text-muted font-medium uppercase tracking-[0.1em]">IBKR</span>
          {ibkrStatus.connected && (
            <span className={clsx(
              'text-[10px] font-medium',
              ibkrStatus.paper_mode ? 'text-warn' : 'text-bear',
            )}>
              {ibkrStatus.paper_mode ? 'PAPER' : 'LIVE'}
            </span>
          )}
        </div>

        {ibkrStatus.connected ? (
          <button
            onClick={handleDisconnect}
            className="text-[10px] text-text-muted hover:text-bear transition-all duration-150"
          >
            Disconnect
          </button>
        ) : (
          <button
            onClick={handleConnect}
            disabled={connecting}
            className="text-[10px] text-accent hover:text-accent-hover transition-all duration-150"
          >
            {connecting ? 'Connecting...' : 'Connect'}
          </button>
        )}
      </div>

      {ibkrStatus.connected && (
        <>
          {/* Account info */}
          <div className="grid grid-cols-2 gap-2 mb-2.5">
            <div className="border border-border rounded-lg p-2">
              <div className="text-[9px] text-text-muted uppercase tracking-wider mb-0.5">Net Liq</div>
              <div className="font-mono text-[11px] text-text-primary">
                {accountPnl.NetLiquidation ? formatUSD(accountPnl.NetLiquidation) : '—'}
              </div>
            </div>
            <div className="border border-border rounded-lg p-2">
              <div className="text-[9px] text-text-muted uppercase tracking-wider mb-0.5">Unrealized</div>
              <div className={clsx('font-mono text-[11px] font-medium',
                totalUnrealized > 0 ? 'text-bull' : totalUnrealized < 0 ? 'text-bear' : 'text-text-primary'
              )}>
                {totalUnrealized !== 0 ? formatUSD(totalUnrealized) : '—'}
              </div>
            </div>
          </div>

          {/* Positions */}
          {ibkrPositions.length > 0 ? (
            <div className="space-y-1.5">
              <div className="text-[9px] text-text-muted uppercase tracking-wider mb-1">Positions</div>
              {ibkrPositions.map((pos, i) => (
                <div key={i} className="border border-border rounded-lg p-2 flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className={clsx(
                      'text-[8px]',
                      pos.direction === 'LONG' ? 'text-bull' : 'text-bear',
                    )}>
                      {pos.direction === 'LONG' ? '\u25B2' : '\u25BC'}
                    </span>
                    <div>
                      <div className="text-[11px] font-medium text-text-primary font-mono">{pos.symbol} ×{Math.abs(pos.quantity)}</div>
                      <div className="text-[10px] text-text-muted font-mono">Avg {formatPrice(pos.avg_cost)}</div>
                    </div>
                  </div>
                  <div className={clsx('font-mono text-[11px] font-medium',
                    (pos.unrealized_pnl_usd || 0) >= 0 ? 'text-bull' : 'text-bear'
                  )}>
                    {pos.unrealized_pnl_usd != null ? formatUSD(pos.unrealized_pnl_usd) : '—'}
                  </div>
                </div>
              ))}

              <button
                onClick={handleClosePosition}
                disabled={closing}
                className="w-full mt-1 flex items-center justify-center gap-1.5 py-1.5 rounded-lg text-bear text-[10px] font-medium transition-all duration-150 border border-bear/20 hover:border-bear/40"
              >
                <X size={10} />
                {closing ? 'Closing...' : 'Close All'}
              </button>
            </div>
          ) : (
            <div className="text-center text-[10px] text-text-muted py-2">No open positions</div>
          )}
        </>
      )}

      {!ibkrStatus.connected && (
        <div className="text-center text-[10px] text-text-muted py-1">
          Connect to TWS or IB Gateway
        </div>
      )}
    </div>
  )
}
