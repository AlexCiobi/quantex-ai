import { useEffect, useRef, useCallback } from 'react'
import {
  createChart, IChartApi, ISeriesApi,
  SeriesMarker, Time, LineStyle, CrosshairMode,
} from 'lightweight-charts'
import type { Candle, TradeSignal, FVG, OrderBlock } from '../types'

interface ChartProps {
  candles: Candle[]
  signal?: TradeSignal | null
  fvgs?: FVG[]
  orderBlocks?: OrderBlock[]
  width?: number
  height?: number
  className?: string
}

export default function Chart({
  candles,
  signal,
  fvgs = [],
  orderBlocks = [],
  height = 500,
  className = '',
}: ChartProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<IChartApi | null>(null)
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null)
  const volumeSeriesRef = useRef<ISeriesApi<'Histogram'> | null>(null)

  const initChart = useCallback(() => {
    if (!containerRef.current) return
    const container = containerRef.current

    const chart = createChart(container, {
      width: container.clientWidth,
      height,
      layout: {
        background: { color: '#04020f' },
        textColor: '#6b7280',
        fontSize: 11,
        fontFamily: 'JetBrains Mono, monospace',
      },
      grid: {
        vertLines: { color: 'rgba(255,255,255,0.05)', style: LineStyle.Dotted },
        horzLines: { color: 'rgba(255,255,255,0.05)', style: LineStyle.Dotted },
      },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: '#a78bfa', labelBackgroundColor: '#a78bfa' },
        horzLine: { color: '#a78bfa', labelBackgroundColor: '#a78bfa' },
      },
      rightPriceScale: {
        borderColor: 'rgba(167,139,250,0.1)',
        textColor: '#6b7280',
      },
      timeScale: {
        borderColor: 'rgba(255,255,255,0.07)',
        timeVisible: true,
        secondsVisible: false,
        fixLeftEdge: true,
      },
    })

    const candleSeries = chart.addCandlestickSeries({
      upColor: '#38bdf8',
      downColor: '#f87171',
      borderUpColor: '#38bdf8',
      borderDownColor: '#f87171',
      wickUpColor: '#38bdf8',
      wickDownColor: '#f87171',
    })

    const volumeSeries = chart.addHistogramSeries({
      priceFormat: { type: 'volume' },
      priceScaleId: 'volume',
    })
    chart.priceScale('volume').applyOptions({
      scaleMargins: { top: 0.8, bottom: 0 },
    })

    chartRef.current = chart
    candleSeriesRef.current = candleSeries
    volumeSeriesRef.current = volumeSeries

    const ro = new ResizeObserver(() => {
      chart.applyOptions({ width: container.clientWidth })
    })
    ro.observe(container)

    return () => {
      ro.disconnect()
      chart.remove()
    }
  }, [height])

  useEffect(() => {
    const cleanup = initChart()
    return cleanup
  }, [initChart])

  // Update candle data
  useEffect(() => {
if (!candleSeriesRef.current || !volumeSeriesRef.current || !candles.length) return

    const candleData = candles.map(c => ({
      time: c.time as Time,
      open: c.open,
      high: c.high,
      low: c.low,
      close: c.close,
    }))

    const volumeData = candles.map(c => ({
      time: c.time as Time,
      value: c.volume,
      color: c.close >= c.open ? 'rgba(56,189,248,0.3)' : 'rgba(248,113,113,0.3)',
    }))

    candleSeriesRef.current.setData(candleData)
    volumeSeriesRef.current.setData(volumeData)

    // Add signal markers
    if (signal) {
      const markers: SeriesMarker<Time>[] = []
      const entryTime = Math.floor(new Date(signal.signal_timestamp).getTime() / 1000) as Time

      markers.push({
        time: entryTime,
        position: signal.direction === 'LONG' ? 'belowBar' : 'aboveBar',
        color: signal.direction === 'LONG' ? '#38bdf8' : '#f87171',
        shape: signal.direction === 'LONG' ? 'arrowUp' : 'arrowDown',
        text: `${signal.direction} @ ${signal.entry_price.toFixed(2)}`,
        size: 2,
      })

      candleSeriesRef.current.setMarkers(markers)
    }

  }, [candles, signal])

  // Add price lines for active signal
  useEffect(() => {
    if (!candleSeriesRef.current || !signal) return

    // Entry line
    const entryLine = candleSeriesRef.current.createPriceLine({
      price: signal.entry_price,
      color: '#a78bfa',
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      axisLabelVisible: true,
      title: `Entry ${signal.entry_price.toFixed(2)}`,
    })

    // Stop loss line
    const slLine = candleSeriesRef.current.createPriceLine({
      price: signal.stop_loss,
      color: '#FF4560',
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      axisLabelVisible: true,
      title: `SL ${signal.stop_loss.toFixed(2)}`,
    })

    // TP1 line
    const tp1Line = candleSeriesRef.current.createPriceLine({
      price: signal.take_profit_1,
      color: '#38bdf8',
      lineWidth: 1,
      lineStyle: LineStyle.Dashed,
      axisLabelVisible: true,
      title: `TP1 ${signal.take_profit_1.toFixed(2)}`,
    })

    return () => {
      candleSeriesRef.current?.removePriceLine(entryLine)
      candleSeriesRef.current?.removePriceLine(slLine)
      candleSeriesRef.current?.removePriceLine(tp1Line)
    }
  }, [signal])

  return <div ref={containerRef} className={`tv-chart ${className}`} style={{ height }} />
}
