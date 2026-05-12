import { useEffect, useRef, useCallback } from 'react'
import { useAppStore } from '../store/appStore'
import type { WSMessage, TradeSignal } from '../types'

const PROD_WS_URL = 'wss://quantexai-api.onrender.com/ws'
const WS_URL = import.meta.env.VITE_WS_URL || (import.meta.env.PROD ? PROD_WS_URL : 'ws://localhost:8000/ws')

export function useWebSocket() {
  const wsRef = useRef<WebSocket | null>(null)
  const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const {
    setPrice, setSession, setSetupState, setActiveSignal,
    setWsConnected, setIBKRStatus, setBacktestProgress, setBacktestResult, setBacktestRunning,
  } = useAppStore()

  const handleMessage = useCallback((msg: WSMessage) => {
    const { type, data } = msg

    switch (type) {
      case 'INIT':
        if (data.last_price) setPrice(data.last_price, 0, 0, data.last_update || '')
        if (data.setup_state) setSetupState(data.setup_state)
        if (data.active_signal) setActiveSignal(data.active_signal as TradeSignal)
        if (data.ibkr_status) setIBKRStatus(data.ibkr_status)
        break

      case 'PRICE_UPDATE':
        setPrice(data.price, data.change ?? 0, data.change_pct ?? 0, msg.timestamp)
        setSession(data.session, data.priority)
        if (data.setup_state) setSetupState(data.setup_state)
        break

      case 'NEW_SIGNAL':
        setActiveSignal(data as TradeSignal)
        // Browser notification
        if ('Notification' in window && Notification.permission === 'granted') {
          new Notification('Quantex AI — New Signal', {
            body: `${data.direction} NQ @ ${data.entry_price} | RR: ${data.rr_ratio} | ${data.final_decision}`,
            icon: '/favicon.ico',
          })
        }
        break

      case 'SIGNAL_EXPIRED':
        setActiveSignal(null)
        break

      case 'SETUP_UPDATE':
        if (data.state) setSetupState(data.state)
        break

      case 'IBKR_STATUS':
        setIBKRStatus(data)
        break

      case 'BACKTEST_PROGRESS':
        setBacktestProgress(data.progress, data.message)
        break

      case 'BACKTEST_COMPLETE':
        // Don't stop the runner here — the HTTP polling will fetch the full result
        // and call setBacktestRunning(false) once it has the data
        setBacktestProgress(100, 'Complete')
        break

      case 'BACKTEST_ERROR':
        setBacktestRunning(false)
        break
    }
  }, [setPrice, setSession, setSetupState, setActiveSignal, setWsConnected, setIBKRStatus, setBacktestProgress, setBacktestResult, setBacktestRunning])

  const connect = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) return

    const ws = new WebSocket(WS_URL)
    wsRef.current = ws

    ws.onopen = () => {
      setWsConnected(true)
      // Start ping interval
      const ping = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) ws.send('ping')
      }, 30000)
      ws.onclose = () => {
        clearInterval(ping)
        setWsConnected(false)
        reconnectTimer.current = setTimeout(connect, 3000)
      }
    }

    ws.onmessage = (e) => {
      try {
        const msg: WSMessage = JSON.parse(e.data)
        if (e.data !== 'pong') handleMessage(msg)
      } catch {}
    }

    ws.onerror = () => {
      ws.close()
    }
  }, [handleMessage, setWsConnected])

  useEffect(() => {
    connect()
    // Request notification permission
    if ('Notification' in window && Notification.permission === 'default') {
      Notification.requestPermission()
    }
    return () => {
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current)
      wsRef.current?.close()
    }
  }, [connect])
}
